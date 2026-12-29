# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
# pylint: disable=import-error,no-name-in-module,too-many-arguments,unused-argument
# pylint: disable=too-many-locals,too-many-branches,too-many-statements,too-many-lines
# pylint: disable=too-many-positional-arguments,line-too-long
"""
This module contains functions for validating telemetry configuration.
"""
import ipaddress
import os
import re
import subprocess

import yaml
from ansible.module_utils.input_validation.messages import en_us_validation_msg
from ansible.module_utils.input_validation.core.validation_utils import create_error_msg
from ansible.module_utils.input_validation.validators import powerscale_telemetry_validation


_SSH_OPTIONS = (
    "-o", "StrictHostKeyChecking=no",
    "-o", "UserKnownHostsFile=/dev/null",
    "-o", "ConnectTimeout=10",
    "-o", "BatchMode=yes",
)
_REMOTE_DIRECTORY_CHECK = 'IFS= read -r mount_path && test -d "$mount_path"'
# <name>:<tag>@sha256:<64 hex>; name may include a registry host[:port] and path.
_PINNED_IMAGE_RE = re.compile(
    r"^[a-z0-9]+(?:[._-][a-z0-9]+)*(?::[0-9]+)?(?:/[a-z0-9]+(?:(?:[._]|__|-+)[a-z0-9]+)*)+"
    r":[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}@sha256:[a-f0-9]{64}$"
)


def _image_digest_errors(images):
    """Return (field, value) pairs for images in the manifest that are not digest-pinned."""
    invalid = []
    if not isinstance(images, dict):
        return invalid
    for group, entries in images.items():
        if not isinstance(entries, dict):
            continue
        for key, ref in entries.items():
            if ref in (None, ""):
                continue
            ref_str = str(ref)
            tag = ref_str.split("@", 1)[0].rsplit(":", 1)[-1]
            if not _PINNED_IMAGE_RE.match(ref_str) or tag == "latest":
                invalid.append((f"images.{group}.{key}", ref))
    return invalid


def _canonical_ipv4(value):
    """Return a canonical IPv4 string, or an empty string when invalid."""
    if not isinstance(value, str):
        return ""
    components = value.strip().split(".")
    if len(components) != 4:
        return ""
    canonical_components = []
    for component in components:
        if (
            not component
            or len(component) > 3
            or not component.isascii()
            or not component.isdigit()
        ):
            return ""
        number = int(component)
        if number > 255:
            return ""
        canonical_components.append(str(number))
    return ".".join(canonical_components)


def _validated_mount_path(value):
    """Return a safe absolute mount path, or an empty string when invalid."""
    if not isinstance(value, str) or not value or not os.path.isabs(value):
        return ""
    if any(character in value for character in ("\x00", "\r", "\n")):
        return ""
    return value


def _validated_project_name(value):
    """Return a safe project name, or an empty string when invalid.
    
    Prevents path traversal attacks by rejecting names containing:
    - Path separators (/, \)
    - Parent directory references (..)
    - Null bytes or control characters
    - Names must be 1-255 characters
    - Must start with alphanumeric
    """
    if not isinstance(value, str) or not value:
        return ""
    if len(value) > 255:
        return ""
    # Must start with alphanumeric
    if not value[0].isalnum():
        return ""
    # Reject path traversal sequences and separators
    if any(seq in value for seq in ("..", "/", "\\", "\x00", "\r", "\n")):
        return ""
    # Only allow alphanumeric, underscore, hyphen, and dot
    if not all(c.isalnum() or c in ("_", "-", ".") for c in value):
        return ""
    return value


def _validated_data_path(value):
    """Return a safe absolute data path, or an empty string when invalid.
    
    Prevents path traversal attacks by ensuring:
    - Path is absolute (starts with /)
    - No null bytes or control characters
    - No path traversal sequences
    """
    if not isinstance(value, str) or not value:
        return ""
    # Must be absolute path
    if not os.path.isabs(value):
        return ""
    # Reject control characters and path traversal
    if any(char in value for char in ("\x00", "\r", "\n")):
        return ""
    if ".." in value:
        return ""
    return value


def _inventory_kube_vip(inventory_data):
    """Return the inventory kube VIP and a safely shaped children mapping."""
    if not isinstance(inventory_data, dict):
        return "", {}
    all_group = inventory_data.get("all", {})
    if not isinstance(all_group, dict):
        return "", {}
    children = all_group.get("children", {})
    if not isinstance(children, dict):
        return "", {}
    kube_vip_group = children.get("kube_vip_group", {})
    if not isinstance(kube_vip_group, dict):
        return "", children
    hosts = kube_vip_group.get("hosts", {})
    if not isinstance(hosts, dict) or not hosts:
        return "", children
    first_host_name = next(iter(hosts))
    first_host_data = hosts.get(first_host_name, {})
    if isinstance(first_host_data, dict) and "ansible_host" in first_host_data:
        return first_host_data["ansible_host"], children
    return first_host_name, children


def _check_ssh_reachability(host):
    """Run a fixed SSH no-op against a canonical IPv4 destination."""
    return subprocess.run(
        ["ssh", *_SSH_OPTIONS, "--", host, "true"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        shell=False,
        timeout=15,
    )


def _check_remote_directory(host, mount_path):
    """Check a remote path while transporting the path only as stdin data."""
    return subprocess.run(
        ["ssh", *_SSH_OPTIONS, "--", host, _REMOTE_DIRECTORY_CHECK],
        input=f"{mount_path}\n",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
        shell=False,
        timeout=15,
    )


POWERVAULT_HOSTNAME_RE = re.compile(
    r"^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$"
)


def _is_valid_powervault_endpoint(endpoint):
    """Return True for an IPv4/IPv6 address or a hostname (no scheme, port, or path)."""
    if not isinstance(endpoint, str) or not endpoint or len(endpoint) > 253:
        return False
    try:
        ipaddress.ip_address(endpoint)
        return True
    except ValueError:
        return bool(POWERVAULT_HOSTNAME_RE.match(endpoint))


def _validate_powervault_ca_cert_path(ca_cert_path, input_dir):
    """Validate the PowerVault CA certificate path.

    The file must be given as an absolute path without parent references, must
    not be a symlink (nor reached through one), must be a regular file inside
    the telemetry input directory, and must look like a PEM certificate.
    """
    key = "powervault_configuration.powervault_ca_cert_path"
    if not isinstance(ca_cert_path, str) or not ca_cert_path.strip():
        return [create_error_msg(
            key, ca_cert_path,
            "powervault_ca_cert_path is required when PowerVault telemetry is enabled. "
            "Provide the PEM CA certificate used to verify the PowerVault HTTPS certificate."
        )]
    path = ca_cert_path.strip()
    if not os.path.isabs(path) or ".." in path.split(os.sep):
        return [create_error_msg(key, path, "powervault_ca_cert_path must be an absolute path without '..'.")]
    if os.path.islink(path) or os.path.realpath(path) != os.path.abspath(path):
        return [create_error_msg(key, path, "powervault_ca_cert_path must not be a symlink or be reached through one.")]
    base = os.path.realpath(input_dir)
    if os.path.commonpath([base, os.path.realpath(path)]) != base or os.path.realpath(path) == base:
        return [create_error_msg(
            key, path, f"powervault_ca_cert_path must be inside the telemetry input directory {base}."
        )]
    if not os.path.isfile(path):
        return [create_error_msg(key, path, "powervault_ca_cert_path does not reference an existing regular file.")]
    try:
        with open(path, "r", encoding="utf-8") as cert_file:
            if "-----BEGIN CERTIFICATE-----" not in cert_file.read(8192):
                return [create_error_msg(key, path, "powervault_ca_cert_path is not a PEM-format certificate.")]
    except (OSError, UnicodeDecodeError):
        return [create_error_msg(key, path, "powervault_ca_cert_path could not be read as a PEM certificate.")]
    return []


def validate_telemetry_config(
    input_file_path, data, logger, module, omnia_base_dir, module_utils_base, project_name
) -> list:
    """
    Validates the telemetry configuration from telemetry_config.yml.

    This function validates the new three-layer telemetry configuration structure:
    - telemetry_sources (idrac, ldms, powerscale, ufm, vast, powervault, ome)
    - telemetry_bridges (vector_ldms, vector_ome)
    - telemetry_sinks (victoria_metrics, victoria_logs, kafka)

    Args:
        input_file_path: Path to telemetry_config.yml
        data: Parsed YAML data from telemetry_config.yml
        logger: Logger instance
        module: Ansible module instance
        omnia_base_dir: Base directory of Omnia installation
        module_utils_base: Base directory of module_utils
        project_name: Name of the project

    Returns:
        List of error messages (empty if validation passes)
    """
    errors = []

    # =========================================================================
    # L2: Validate cluster_inventory — file existence under telemetry input dir
    # Empty value is allowed — the playbook will resolve a default path:
    #   $OMNIA_DATA_PATH/orchestrator/output/$OMNIA_PROJECT_NAME/orchestrator_inventory.yml
    # =========================================================================
    cluster_inventory = data.get("cluster_inventory", "")
    if cluster_inventory:
        # Determine the telemetry input directory
        # module_utils_base = /path/to/omnia/src/telemetry/plugins/module_utils
        # telemetry_root = /path/to/omnia/src/telemetry (2 levels up)
        # telemetry_input_dir = /path/to/omnia/src/telemetry/input
        telemetry_root = os.path.dirname(os.path.dirname(module_utils_base))
        telemetry_input_dir = os.path.join(telemetry_root, "input")

        # Normalize the cluster_inventory path
        cluster_inv_path = cluster_inventory.strip()

        # Check if path is absolute or relative
        if not os.path.isabs(cluster_inv_path):
            # If relative, prepend telemetry input dir
            cluster_inv_full_path = os.path.join(telemetry_input_dir, cluster_inv_path)
        else:
            cluster_inv_full_path = cluster_inv_path

        # Validate file exists
        if not os.path.exists(cluster_inv_full_path):
            # Extract just the filename for the example
            example_filename = os.path.basename(cluster_inv_path)
            errors.append(create_error_msg(
                "cluster_inventory",
                cluster_inventory,
                f". Cluster inventory file not found as: {cluster_inv_full_path}. "
                f"Ensure the file exists under omnia/src/telemetry/input/ directory. "
                f"Example paths: '/omnia/src/telemetry/input/{example_filename}'"
            ))
            logger.error(f"cluster_inventory file not found: {cluster_inv_full_path}")
        elif not os.path.isfile(cluster_inv_full_path):
            errors.append(create_error_msg(
                "cluster_inventory",
                cluster_inventory,
                f"cluster_inventory path exists but is not a file: {cluster_inv_full_path}. "
                f"Provide a valid YAML inventory file path."
            ))
            logger.error(f"cluster_inventory is not a file: {cluster_inv_full_path}")
        else:
            # File exists and is a valid file - validation passed
            # Note: cluster_inventory can be an absolute path anywhere on the system
            # (e.g., $OMNIA_DATA_PATH/orchestrator/orchestrator.yml) - no directory restriction
            logger.info(f"cluster_inventory validated: {cluster_inv_full_path}")
    else:
        # Empty cluster_inventory is allowed — playbook resolves default from
        # $OMNIA_DATA_PATH/orchestrator/output/$OMNIA_PROJECT_NAME/orchestrator_inventory.yml
        logger.info(
            "cluster_inventory is empty — playbook will use default orchestrator output path"
        )

    # =========================================================================
    # L2: Validate kube_vip — extracted from cluster_inventory file
    # kube_vip is defined in cluster_inventory (kube_vip_group.hosts[0].ansible_host or hostname)
    # NOT in telemetry_config.yml directly
    # =========================================================================
    kube_vip = ""
    service_cluster_defined = False

    # Resolve cluster_inventory path: use provided value or apply default
    cluster_inv_full_path = None
    if cluster_inventory:
        cluster_inv_path = cluster_inventory.strip()
        if not os.path.isabs(cluster_inv_path):
            telemetry_root = os.path.dirname(os.path.dirname(module_utils_base))
            telemetry_input_dir = os.path.join(telemetry_root, "input")
            cluster_inv_full_path = os.path.join(telemetry_input_dir, cluster_inv_path)
        else:
            cluster_inv_full_path = cluster_inv_path
    else:
        # Apply default path when cluster_inventory is empty
        # Default: $OMNIA_DATA_PATH/orchestrator/output/$OMNIA_PROJECT_NAME/orchestrator_inventory.yml
        omnia_data_path = os.environ.get("OMNIA_DATA_PATH", "/opt/omnia")
        _raw_project = os.environ.get("OMNIA_PROJECT_NAME", "project_default")
        omnia_project_name = _validated_project_name(_raw_project)
        if not omnia_project_name:
            logger.warning("Invalid OMNIA_PROJECT_NAME; using project_default")
            omnia_project_name = "project_default"
        cluster_inv_full_path = os.path.join(
            omnia_data_path, "orchestrator", "output", omnia_project_name, "orchestrator_inventory.yml"
        )
        logger.info(
            f"cluster_inventory is empty — using default path: {cluster_inv_full_path}"
        )

    # Extract kube_vip from cluster_inventory
    if cluster_inv_full_path and os.path.exists(cluster_inv_full_path) and os.path.isfile(cluster_inv_full_path):
            try:
                with open(cluster_inv_full_path, "r", encoding="utf-8") as inv_file:
                    cluster_inv_data = yaml.safe_load(inv_file)
                # Extract kube_vip from cluster_inventory structure:
                # all.children.kube_vip_group.hosts.<hostname>.ansible_host or <hostname>
                # Check for service cluster nodes (service_kube_control_plane)
                kube_vip, children = _inventory_kube_vip(cluster_inv_data)
                if children:
                    if kube_vip:
                        logger.info(f"Extracted kube_vip '{kube_vip}' from cluster_inventory")
                    
                    # Check for service cluster nodes (service_kube_control_plane and service_kube_node)
                    service_kube_control_plane_found = False
                    service_kube_node_found = False
                    for group_name in children.keys():
                        if not isinstance(group_name, str):
                            continue
                        if group_name.startswith("service_kube_control_plane"):
                            service_kube_control_plane_found = True
                            group_data = children.get(group_name, {})
                            group_hosts = (
                                group_data.get("hosts", {})
                                if isinstance(group_data, dict) else {}
                            )
                            if group_hosts and len(group_hosts) > 0:
                                logger.info(f"Found service_kube_control_plane group: {group_name} with {len(group_hosts)} node(s)")
                            else:
                                logger.warning(f"service_kube_control_plane group '{group_name}' has no hosts")
                        elif group_name.startswith("service_kube_node"):
                            service_kube_node_found = True
                            group_data = children.get(group_name, {})
                            group_hosts = (
                                group_data.get("hosts", {})
                                if isinstance(group_data, dict) else {}
                            )
                            if group_hosts and len(group_hosts) > 0:
                                logger.info(f"Found service_kube_node group: {group_name} with {len(group_hosts)} node(s)")
                            else:
                                logger.warning(f"service_kube_node group '{group_name}' has no hosts")
                    
                    service_cluster_defined = service_kube_control_plane_found and service_kube_node_found
            except (yaml.YAMLError, OSError, KeyError, TypeError) as e:
                logger.warning(f"Failed to extract kube_vip from cluster_inventory: {e}")

    safe_kube_vip = _canonical_ipv4(kube_vip)
    if kube_vip:
        if not safe_kube_vip:
            errors.append(create_error_msg(
                "kube_vip",
                kube_vip,
                en_us_validation_msg.KUBE_VIP_INVALID_IPV4_MSG
            ))
        logger.info(f"kube_vip L2 validation checked: {kube_vip}")

        if safe_kube_vip:
            # Check SSH reachability of kube_vip
            try:
                reach_result = _check_ssh_reachability(safe_kube_vip)
                if reach_result.returncode != 0:
                    errors.append(create_error_msg(
                        "kube_vip",
                        kube_vip,
                        en_us_validation_msg.KUBE_VIP_SSH_UNREACHABLE_MSG
                    ))
                    logger.error(f"kube_vip '{kube_vip}' is not reachable via SSH")
                else:
                    logger.info(f"kube_vip '{kube_vip}' is reachable via SSH")
            except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError) as e:
                errors.append(create_error_msg(
                    "kube_vip",
                    kube_vip,
                    en_us_validation_msg.KUBE_VIP_SSH_UNREACHABLE_MSG
                ))
                logger.warning(f"SSH reachability check for kube_vip failed: {e}")

        # kube_vip validation complete

    # =========================================================================
    # Extract parameters from new three-layer structure
    # =========================================================================
    telemetry_sources = data.get("telemetry_sources", {})
    telemetry_bridges = data.get("telemetry_bridges", {})
    telemetry_sinks = data.get("telemetry_sinks", {})
    ldms_configurations = data.get("ldms_configurations", {})

    # Source feature flags
    idrac_source = telemetry_sources.get("idrac", {})
    ldms_source = telemetry_sources.get("ldms", {})
    powerscale_source = telemetry_sources.get("powerscale", {})
    ufm_source = telemetry_sources.get("ufm", {})
    vast_source = telemetry_sources.get("vast", {})
    powervault_source = telemetry_sources.get("powervault", {})

    ome_source = telemetry_sources.get("ome", {})

    idrac_telemetry_support = idrac_source.get("metrics_enabled", False)
    idrac_collection_targets = idrac_source.get("collection_targets", [])

    # iDRAC inventory is mandatory only when iDRAC telemetry is enabled.
    # Resolve relative paths from the directory containing telemetry_config.yml,
    # which is also where the default project input files are stored.
    idrac_configurations = data.get("idrac_telemetry_configurations", {})
    if not isinstance(idrac_configurations, dict):
        idrac_configurations = {}
    bmc_group_data_path = idrac_configurations.get("bmc_group_data_path", "")

    if idrac_telemetry_support:
        # Resolve default path if bmc_group_data_path is empty
        # Default: $OMNIA_DATA_PATH/orchestrator/output/$OMNIA_PROJECT_NAME/bmc_group_data.csv
        if not isinstance(bmc_group_data_path, str) or not bmc_group_data_path.strip():
            # Use default path from orchestrator output
            omnia_data_path = os.environ.get("OMNIA_DATA_PATH", "/opt/omnia").rstrip("/")
            _raw_project = os.environ.get("OMNIA_PROJECT_NAME", "project_default")
            project_name = _validated_project_name(_raw_project)
            if not project_name:
                logger.warning("Invalid OMNIA_PROJECT_NAME; using project_default")
                project_name = "project_default"
            configured_bmc_path = f"{omnia_data_path}/orchestrator/output/{project_name}/bmc_group_data.csv"
            logger.info(
                "bmc_group_data_path is empty, using default: %s", configured_bmc_path
            )
        else:
            configured_bmc_path = bmc_group_data_path.strip()

        # Resolve relative paths from the directory containing telemetry_config.yml
        if os.path.isabs(configured_bmc_path):
            resolved_bmc_path = configured_bmc_path
        else:
            resolved_bmc_path = os.path.join(
                os.path.dirname(input_file_path), configured_bmc_path
            )

        if not os.path.isfile(resolved_bmc_path):
            error_detail = (
                f"BMC group data file not found at: {resolved_bmc_path}\n\n"
                f"Solution:\n"
                f"1. Run the orchestrator to generate bmc_group_data.csv:\n"
                f"   ansible-playbook orchestrator.yml --tags execute\n"
                f"   This will create the file at the default location:\n"
                f"   $OMNIA_DATA_PATH/orchestrator/output/project_default/bmc_group_data.csv\n\n"
                f"2. OR provide the correct path in telemetry_config.yml:\n"
                f"   idrac_telemetry_configurations:\n"
                f"     bmc_group_data_path: \"/path/to/your/bmc_group_data.csv\"\n\n"
                f"3. OR set OMNIA_DATA_PATH and OMNIA_PROJECT_NAME environment variables:\n"
                f"   Then ensure the orchestrator has generated the file at:\n"
                f"   $OMNIA_DATA_PATH/orchestrator/output/$OMNIA_PROJECT_NAME/bmc_group_data.csv"
            )
            errors.append(create_error_msg(
                "idrac_telemetry_configurations.bmc_group_data_path",
                bmc_group_data_path if bmc_group_data_path.strip() else "(default)",
                error_detail
            ))
            logger.error(
                "bmc_group_data_path does not reference an existing file: %s\n%s",
                resolved_bmc_path,
                error_detail,
            )
        else:
            # Log when using default path
            if not bmc_group_data_path.strip():
                logger.warning(
                    "⚠️  bmc_group_data_path is empty in telemetry_config.yml\n"
                    "Using default path: %s\n"
                    "Proceeding with deployment...",
                    resolved_bmc_path
                )
            else:
                logger.info(
                    "bmc_group_data_path validated: %s", resolved_bmc_path
                )

    # Bridge feature flags
    vector_ldms = telemetry_bridges.get("vector_ldms", {})
    vector_ome = telemetry_bridges.get("vector_ome", {})

    # Sink configurations
    kafka_sink = telemetry_sinks.get("kafka", {})
    topic_partitions = kafka_sink.get("topic_partitions", {})

    # =========================================================================
    # Validate collection_targets per source type
    # =========================================================================
    # iDRAC: supports kafka and victoria_metrics (at least one required when enabled)
    idrac_targets = set(idrac_collection_targets)
    allowed_idrac_targets = {"kafka", "victoria_metrics"}
    invalid_idrac_targets = idrac_targets - allowed_idrac_targets
    if invalid_idrac_targets:
        errors.append(create_error_msg(
            "telemetry_sources.idrac.collection_targets",
            list(invalid_idrac_targets),
            f"Invalid collection targets for iDRAC. Only 'kafka' and 'victoria_metrics' are supported. Found: {invalid_idrac_targets}"
        ))
    
    # iDRAC only has metrics_enabled (no logs_enabled)
    if idrac_telemetry_support and not idrac_targets:
        errors.append(create_error_msg(
            "telemetry_sources.idrac.collection_targets",
            list(idrac_targets),
            "iDRAC collection_targets must not be empty when iDRAC telemetry is enabled. At least one target is required ('kafka' or 'victoria_metrics')."
        ))

    # LDMS: only supports kafka
    ldms_targets = set(ldms_source.get("collection_targets", []))
    if ldms_targets and ldms_targets != {"kafka"}:
        errors.append(create_error_msg(
            "telemetry_sources.ldms.collection_targets",
            list(ldms_targets),
            "LDMS only supports 'kafka' as collection target. Use Vector-LDMS bridge to route to victoria_metrics."
        ))

    # PowerScale: supports victoria_metrics and victoria_logs
    powerscale_targets = set(powerscale_source.get("collection_targets", []))
    allowed_powerscale_targets = {"victoria_metrics", "victoria_logs"}
    invalid_powerscale_targets = powerscale_targets - allowed_powerscale_targets
    if invalid_powerscale_targets:
        errors.append(create_error_msg(
            "telemetry_sources.powerscale.collection_targets",
            list(invalid_powerscale_targets),
            f"Invalid collection targets for PowerScale. Only 'victoria_metrics' and 'victoria_logs' are supported. Found: {invalid_powerscale_targets}"
        ))
    
    # Validate that required targets are present based on enabled features
    powerscale_metrics_enabled = powerscale_source.get("metrics_enabled", False)
    powerscale_logs_enabled = powerscale_source.get("logs_enabled", False)
    
    if powerscale_metrics_enabled and "victoria_metrics" not in powerscale_targets:
        errors.append(create_error_msg(
            "telemetry_sources.powerscale.collection_targets",
            list(powerscale_targets),
            "PowerScale collection_targets must include 'victoria_metrics' when metrics_enabled is true."
        ))
    
    if powerscale_logs_enabled and "victoria_logs" not in powerscale_targets:
        errors.append(create_error_msg(
            "telemetry_sources.powerscale.collection_targets",
            list(powerscale_targets),
            "PowerScale collection_targets must include 'victoria_logs' when logs_enabled is true."
        ))
    
    # Ensure at least one target is specified when any feature is enabled
    if (powerscale_metrics_enabled or powerscale_logs_enabled) and not powerscale_targets:
        errors.append(create_error_msg(
            "telemetry_sources.powerscale.collection_targets",
            list(powerscale_targets),
            "PowerScale collection_targets must not be empty when PowerScale telemetry is enabled. At least one target is required."
        ))

    # UFM: supports victoria_metrics and victoria_logs
    ufm_targets = set(ufm_source.get("collection_targets", []))
    allowed_ufm_targets = {"victoria_metrics", "victoria_logs"}
    invalid_ufm_targets = ufm_targets - allowed_ufm_targets
    if invalid_ufm_targets:
        errors.append(create_error_msg(
            "telemetry_sources.ufm.collection_targets",
            list(invalid_ufm_targets),
            f"Invalid collection targets for UFM. Only 'victoria_metrics' and 'victoria_logs' are supported. Found: {invalid_ufm_targets}"
        ))
    
    # Validate that required targets are present based on enabled features
    ufm_metrics_enabled = ufm_source.get("metrics_enabled", False)
    ufm_logs_enabled = ufm_source.get("logs_enabled", False)
    
    if ufm_metrics_enabled and "victoria_metrics" not in ufm_targets:
        errors.append(create_error_msg(
            "telemetry_sources.ufm.collection_targets",
            list(ufm_targets),
            "UFM collection_targets must include 'victoria_metrics' when metrics_enabled is true."
        ))
    
    if ufm_logs_enabled and "victoria_logs" not in ufm_targets:
        errors.append(create_error_msg(
            "telemetry_sources.ufm.collection_targets",
            list(ufm_targets),
            "UFM collection_targets must include 'victoria_logs' when logs_enabled is true."
        ))
    
    # Ensure at least one target is specified when any feature is enabled
    if (ufm_metrics_enabled or ufm_logs_enabled) and not ufm_targets:
        errors.append(create_error_msg(
            "telemetry_sources.ufm.collection_targets",
            list(ufm_targets),
            "UFM collection_targets must not be empty when UFM telemetry is enabled. At least one target is required."
        ))

    # VAST: supports victoria_metrics and victoria_logs
    vast_targets = set(vast_source.get("collection_targets", []))
    allowed_vast_targets = {"victoria_metrics", "victoria_logs"}
    invalid_vast_targets = vast_targets - allowed_vast_targets
    if invalid_vast_targets:
        errors.append(create_error_msg(
            "telemetry_sources.vast.collection_targets",
            list(invalid_vast_targets),
            f"Invalid collection targets for VAST. Only 'victoria_metrics' and 'victoria_logs' are supported. Found: {invalid_vast_targets}"
        ))
    
    # Validate that required targets are present based on enabled features
    vast_metrics_enabled = vast_source.get("metrics_enabled", False)
    vast_logs_enabled = vast_source.get("logs_enabled", False)
    
    if vast_metrics_enabled and "victoria_metrics" not in vast_targets:
        errors.append(create_error_msg(
            "telemetry_sources.vast.collection_targets",
            list(vast_targets),
            "VAST collection_targets must include 'victoria_metrics' when metrics_enabled is true."
        ))
    
    if vast_logs_enabled and "victoria_logs" not in vast_targets:
        errors.append(create_error_msg(
            "telemetry_sources.vast.collection_targets",
            list(vast_targets),
            "VAST collection_targets must include 'victoria_logs' when logs_enabled is true."
        ))
    
    # Ensure at least one target is specified when any feature is enabled
    if (vast_metrics_enabled or vast_logs_enabled) and not vast_targets:
        errors.append(create_error_msg(
            "telemetry_sources.vast.collection_targets",
            list(vast_targets),
            "VAST collection_targets must not be empty when VAST telemetry is enabled. At least one target is required."
        ))

    # OME: only supports kafka (OME does NOT push directly to VictoriaMetrics)
    ome_targets = set(ome_source.get("collection_targets", []))
    if ome_targets and ome_targets != {"kafka"}:
        errors.append(create_error_msg(
            "telemetry_sources.ome.collection_targets",
            list(ome_targets),
            "OME only supports 'kafka' as collection target. OME publishes to Kafka; "
            "Vector-OME bridge routes to victoria_metrics/victoria_logs."
        ))


    # =========================================================================
    # Validate Kafka topic_partitions (a dict containing the iDRAC and LDMS topics)
    # =========================================================================


    if topic_partitions and isinstance(topic_partitions, dict):
        allowed_topics = {"idrac", "ldms"}
        present_topics = set(topic_partitions.keys())

        # Validate topic names
        for topic_name in present_topics:
            if topic_name not in allowed_topics:
                errors.append(create_error_msg(
                    f"telemetry_sinks.kafka.topic_partitions.{topic_name}",
                    topic_name,
                    f"Invalid topic name '{topic_name}'. Only 'idrac' and 'ldms' are allowed as Kafka topic names."
                ))

        logger.info(f"Telemetry validation - Present topics: {present_topics}")

        # Validate required topics based on feature flags
        if idrac_telemetry_support and 'kafka' in idrac_collection_targets:
            if 'idrac' not in present_topics:
                errors.append(create_error_msg(
                    "telemetry_sinks.kafka.topic_partitions",
                    "missing 'idrac' topic",
                    "idrac topic is required when telemetry_sources.idrac.metrics_enabled is true and 'kafka' is in collection_targets"
                ))

        # If LDMS is enabled and kafka in collection_targets, ldms topic is required
        ldms_enabled = ldms_source.get("metrics_enabled", False)
        ldms_kafka_targets = set(ldms_source.get("collection_targets", []))
        if ldms_enabled and 'kafka' in ldms_kafka_targets and 'ldms' not in present_topics:
            errors.append(create_error_msg(
                "telemetry_sinks.kafka.topic_partitions",
                "missing 'ldms' topic",
                "ldms topic is required in topic_partitions when telemetry_sources.ldms.metrics_enabled "
                "is true and 'kafka' is in ldms collection_targets."
            ))
        elif ldms_enabled and 'kafka' in ldms_kafka_targets:
            logger.info(f"LDMS topic validation PASSED - 'ldms' found in present_topics: {present_topics}")

        # Validate partition values are positive integers
        for topic_name, partitions in topic_partitions.items():
            if not isinstance(partitions, int) or partitions < 1:
                errors.append(create_error_msg(
                    f"telemetry_sinks.kafka.topic_partitions.{topic_name}",
                    partitions,
                    f"Partition count for '{topic_name}' must be a positive integer (1-100)"
                ))

    # =========================================================================
    # Validate ldms_configurations.sampler_plugins
    # =========================================================================
    sampler_plugins = ldms_configurations.get("sampler_plugins")

    if sampler_plugins is None:
        errors.append(create_error_msg(
            "ldms_configurations.sampler_plugins",
            "null/None",
            "ldms_configurations.sampler_plugins is required and cannot be null. Please provide valid sampler configurations with plugin names."
        ))
    elif isinstance(sampler_plugins, list):
        if len(sampler_plugins) == 0:
            errors.append(create_error_msg(
                "ldms_configurations.sampler_plugins",
                "empty array []",
                "ldms_configurations.sampler_plugins cannot be an empty array. Please provide at least one valid sampler configuration with plugin names."
            ))
        else:
            for idx, sampler_config in enumerate(sampler_plugins):
                if not isinstance(sampler_config, dict):
                    continue

                plugin_name = sampler_config.get("plugin_name", "")
                if not plugin_name or (isinstance(plugin_name, str) and plugin_name.strip() == ""):
                    errors.append(create_error_msg(
                        f"ldms_configurations.sampler_plugins[{idx}].plugin_name",
                        f"'{plugin_name}'",
                        "plugin_name cannot be empty. Must be one of: meminfo, procstat2, vmstat, loadavg, slurm_sampler, procnetdev2"
                    ))

    # =========================================================================
    # Validate Vector bridge configurations
    # =========================================================================
    if vector_ome.get("metrics_enabled") or vector_ome.get("logs_enabled"):
        ome_identifier = vector_ome.get("ome_identifier", "")
        if not ome_identifier or (isinstance(ome_identifier, str) and ome_identifier.strip() == ""):
            errors.append(create_error_msg(
                "telemetry_bridges.vector_ome.ome_identifier",
                f"'{ome_identifier}'",
                "ome_identifier cannot be empty when Vector-OME is enabled."
            ))

    # =========================================================================
    # L2 Validation: Vector Bridge Prerequisites
    # =========================================================================
    # Vector-LDMS bridge can only be enabled when LDMS source is enabled
    vector_ldms_enabled = vector_ldms.get("metrics_enabled", False)
    vector_ome_metrics_enabled = vector_ome.get("metrics_enabled", False)
    vector_ome_logs_enabled = vector_ome.get("logs_enabled", False)
    ldms_source_enabled = ldms_source.get("metrics_enabled", False)

    # Validation 1: Vector-LDMS requires LDMS source to be enabled
    if vector_ldms_enabled and not ldms_source_enabled:
        errors.append(create_error_msg(
            "telemetry_bridges.vector_ldms.metrics_enabled",
            "true",
            en_us_validation_msg.VECTOR_LDMS_SOURCE_DISABLED_MSG
        ))
        logger.error(
            "Vector-LDMS bridge prerequisite validation FAILED: "
            f"vector_ldms.metrics_enabled={vector_ldms_enabled}, "
            f"ldms_source.metrics_enabled={ldms_source_enabled}"
        )
    elif vector_ldms_enabled and ldms_source_enabled:
        logger.info(
            "Vector-LDMS bridge prerequisite validation PASSED: "
            f"vector_ldms.metrics_enabled={vector_ldms_enabled}, "
            f"ldms_source.metrics_enabled={ldms_source_enabled}"
        )

    elif ldms_source_enabled and not vector_ldms_enabled:
        logger.info(
            "LDMS source is enabled without Vector-LDMS bridge: "
            f"ldms_source.metrics_enabled={ldms_source_enabled}, "
            f"vector_ldms.metrics_enabled={vector_ldms_enabled}. "
            "LDMS metrics will flow to Kafka only. "
            "To also route metrics to VictoriaMetrics, set telemetry_bridges.vector_ldms.metrics_enabled to true."
        )

    # # Validation 3: Verify Kafka collection target for LDMS
    # ldms_collection_targets = ldms_source.get("collection_targets", [])
    # if ldms_source_enabled and 'kafka' not in ldms_collection_targets:
    #     errors.append(create_error_msg(
    #         "telemetry_sources.ldms.collection_targets",
    #         str(ldms_collection_targets),
    #         "LDMS source requires 'kafka' in collection_targets. "
    #         "LDMS only supports Kafka-based collection."
    #     ))
    #     logger.error(
    #         f"LDMS collection_targets missing 'kafka': {ldms_collection_targets}"
    #     )

    # =========================================================================
    # OME source ↔ Vector-OME bridge independent validation
    # =========================================================================
    # Metrics and logs channels are validated independently:
    #   - vector_ome.metrics_enabled requires ome.metrics_enabled
    #   - vector_ome.logs_enabled requires ome.logs_enabled
    ome_metrics_enabled = ome_source.get("metrics_enabled", False)
    ome_logs_enabled = ome_source.get("logs_enabled", False)

    # Validation: Vector-OME metrics bridge requires OME metrics source
    if vector_ome_metrics_enabled and not ome_metrics_enabled:
        errors.append(create_error_msg(
            "telemetry_bridges.vector_ome.metrics_enabled",
            "true",
            "Vector-OME metrics bridge is enabled but telemetry_sources.ome.metrics_enabled is false. "
            "Either enable telemetry_sources.ome.metrics_enabled or disable "
            "telemetry_bridges.vector_ome.metrics_enabled."
        ))
        logger.error(
            "OME-VectorOME metrics dependency validation FAILED: "
            f"ome.metrics_enabled={ome_metrics_enabled}, "
            f"vector_ome.metrics_enabled={vector_ome_metrics_enabled}"
        )

    # Validation: Vector-OME logs bridge requires OME logs source
    if vector_ome_logs_enabled and not ome_logs_enabled:
        errors.append(create_error_msg(
            "telemetry_bridges.vector_ome.logs_enabled",
            "true",
            "Vector-OME logs bridge is enabled but telemetry_sources.ome.logs_enabled is false. "
            "Either enable telemetry_sources.ome.logs_enabled or disable "
            "telemetry_bridges.vector_ome.logs_enabled."
        ))
        logger.error(
            "OME-VectorOME logs dependency validation FAILED: "
            f"ome.logs_enabled={ome_logs_enabled}, "
            f"vector_ome.logs_enabled={vector_ome_logs_enabled}"
        )

    # Log Vector-OME bridge status
    if vector_ome_metrics_enabled or vector_ome_logs_enabled:
        logger.info(
            "Vector-OME bridge validation PASSED: "
            f"metrics_enabled={vector_ome_metrics_enabled}, "
            f"logs_enabled={vector_ome_logs_enabled}, "
            f"ome_source.metrics_enabled={ome_metrics_enabled}, "
            f"ome_source.logs_enabled={ome_logs_enabled}"
        )

    # =========================================================================
    # Validate additional_metric_remote_write_endpoints (victoria_metrics)
    # =========================================================================
    victoria_metrics_sink = telemetry_sinks.get("victoria_metrics", {})
    additional_metric_endpoints = victoria_metrics_sink.get(
        "additional_metric_remote_write_endpoints", []
    )
    if additional_metric_endpoints and isinstance(additional_metric_endpoints, list):
        if len(additional_metric_endpoints) > 5:
            logger.warning(
                f"More than 5 additional_metric_remote_write_endpoints "
                f"configured ({len(additional_metric_endpoints)}). "
                "This may impact performance."
            )
        for idx, endpoint in enumerate(additional_metric_endpoints):
            if not isinstance(endpoint, dict):
                continue
            url = endpoint.get("url", "")
            if not url or not isinstance(url, str):
                errors.append(create_error_msg(
                    f"telemetry_sinks.victoria_metrics.additional_metric_remote_write_endpoints[{idx}].url",
                    url,
                    en_us_validation_msg.ADDITIONAL_METRIC_ENDPOINTS_URL_EMPTY_MSG
                ))
            elif (not url.startswith("http://") and
                  not url.startswith("https://")):
                errors.append(create_error_msg(
                    f"telemetry_sinks.victoria_metrics.additional_metric_remote_write_endpoints[{idx}].url",
                    url,
                    en_us_validation_msg.ADDITIONAL_METRIC_ENDPOINTS_URL_INVALID_MSG
                ))

    # =========================================================================
    # Validate additional_log_write_endpoints (victoria_logs)
    # =========================================================================
    victoria_logs_sink = telemetry_sinks.get("victoria_logs", {})
    additional_log_endpoints = victoria_logs_sink.get(
        "additional_log_write_endpoints", []
    )
    if additional_log_endpoints and isinstance(additional_log_endpoints, list):
        if len(additional_log_endpoints) > 5:
            logger.warning(
                f"More than 5 additional_log_write_endpoints "
                f"configured ({len(additional_log_endpoints)}). "
                "This may impact performance."
            )
        for idx, endpoint in enumerate(additional_log_endpoints):
            if not isinstance(endpoint, dict):
                continue
            url = endpoint.get("url", "")
            if not url or not isinstance(url, str):
                errors.append(create_error_msg(
                    f"telemetry_sinks.victoria_logs.additional_log_write_endpoints[{idx}].url",
                    url,
                    en_us_validation_msg.ADDITIONAL_LOG_ENDPOINTS_URL_EMPTY_MSG
                ))
            elif (not url.startswith("http://") and
                  not url.startswith("https://")):
                errors.append(create_error_msg(
                    f"telemetry_sinks.victoria_logs.additional_log_write_endpoints[{idx}].url",
                    url,
                    en_us_validation_msg.ADDITIONAL_LOG_ENDPOINTS_URL_INVALID_MSG
                ))

    # =========================================================================
    # Validate PowerScale telemetry configuration (standalone design)
    # =========================================================================
    powerscale_enabled = powerscale_source.get("metrics_enabled", False)
    powerscale_logs_enabled = powerscale_source.get("logs_enabled", False)
    powerscale_configs = data.get("powerscale_configurations", {})
    powerscale_collection_targets = powerscale_source.get("collection_targets", [])

    # Build config_paths for PowerScale validation using runtime data path
    # Use the same directory as the input_file_path (telemetry_config.yml)
    telemetry_input_dir = os.path.dirname(input_file_path)
    telemetry_packages_file_path = os.path.join(telemetry_input_dir, "telemetry_packages.yml")
    is_service_cluster_defined = service_cluster_defined
    config_paths = {
        "service_k8s_json_path": os.path.join(telemetry_input_dir, "service_k8s.json"),
        "csi_driver_powerscale_json_path": os.path.join(telemetry_input_dir, "csi_driver_powerscale.json"),
    }

    if powerscale_enabled or powerscale_logs_enabled:
        # Use standalone PowerScale validation module
        powerscale_telemetry_validation.validate_powerscale_telemetry_config(
            data=data,
            powerscale_collection_targets=powerscale_collection_targets,
            is_service_cluster_defined=is_service_cluster_defined,
            config_paths=config_paths,
            logger=logger,
            errors=errors,
            telemetry_packages_file_path=telemetry_packages_file_path
        )


    # =========================================================================
    # Validate UFM telemetry configuration
    # =========================================================================
    ufm_metrics_enabled = ufm_source.get("metrics_enabled", False)
    ufm_logs_enabled = ufm_source.get("logs_enabled", False)
    ufm_detailed_config = data.get("ufm_configuration", {})

    if ufm_metrics_enabled or ufm_logs_enabled:
        # Check required UFM endpoint
        ufm_endpoint = ufm_detailed_config.get("ufm_endpoint", "")
        if not ufm_endpoint or (isinstance(ufm_endpoint, str) and ufm_endpoint.strip() == ""):
            errors.append(create_error_msg(
                "ufm_configuration.ufm_endpoint",
                ufm_endpoint,
                "ufm_endpoint is required when UFM telemetry is enabled. Provide the UFM appliance IP address or hostname."
            ))

        # Validate UFM metrics port if metrics enabled
        if ufm_metrics_enabled:
            ufm_metrics_port = ufm_detailed_config.get("ufm_metrics_port", 9001)
            if not isinstance(ufm_metrics_port, int) or ufm_metrics_port < 1 or ufm_metrics_port > 65535:
                errors.append(create_error_msg(
                    "ufm_configuration.ufm_metrics_port",
                    ufm_metrics_port,
                    "ufm_metrics_port must be an integer between 1 and 65535."
                ))

        # Validate TLS mode
        tls_mode = ufm_detailed_config.get("tls_mode", "self_signed")
        if tls_mode not in ["self_signed", "ca_signed"]:
            errors.append(create_error_msg(
                "ufm_configuration.tls_mode",
                tls_mode,
                "tls_mode must be 'self_signed' or 'ca_signed'."
            ))

        # Validate CA certificate path when tls_mode is ca_signed
        if tls_mode == "ca_signed":
            ca_cert_path = ufm_detailed_config.get("ufm_ca_cert_path", "")
            if not ca_cert_path or (isinstance(ca_cert_path, str) and ca_cert_path.strip() == ""):
                errors.append(create_error_msg(
                    "ufm_configuration.ufm_ca_cert_path",
                    ca_cert_path,
                    "ufm_ca_cert_path is required when tls_mode is 'ca_signed'. Provide path to CA certificate file."
                ))

        # Validate auth mode
        auth_mode = ufm_detailed_config.get("auth_mode", "basic")
        if auth_mode not in ["basic", "none"]:
            errors.append(create_error_msg(
                "ufm_configuration.auth_mode",
                auth_mode,
                "auth_mode must be 'basic' or 'none'."
            ))

    # =========================================================================
    # Validate VAST telemetry configuration
    # =========================================================================
    vast_metrics_enabled = vast_source.get("metrics_enabled", False)
    vast_logs_enabled = vast_source.get("logs_enabled", False)
    vast_detailed_config = data.get("vast_configuration", {})
    
    if vast_metrics_enabled or vast_logs_enabled:
        # Check required VAST endpoint
        vast_endpoint = vast_detailed_config.get("vast_endpoint", "")
        if not vast_endpoint or (isinstance(vast_endpoint, str) and vast_endpoint.strip() == ""):
            errors.append(create_error_msg(
                "vast_configuration.vast_endpoint",
                vast_endpoint,
                "vast_endpoint is required when VAST telemetry is enabled. Provide the VAST cluster IP address or hostname."
            ))
        
        # Validate VAST metrics port if metrics enabled
        if vast_metrics_enabled:
            vast_metrics_port = vast_detailed_config.get("vast_metrics_port", 443)
            if not isinstance(vast_metrics_port, int) or vast_metrics_port < 1 or vast_metrics_port > 65535:
                errors.append(create_error_msg(
                    "vast_configuration.vast_metrics_port",
                    vast_metrics_port,
                    "vast_metrics_port must be an integer between 1 and 65535."
                ))
        
        # Validate TLS mode
        tls_mode = vast_detailed_config.get("tls_mode", "self_signed")
        if tls_mode not in ["self_signed", "ca_signed"]:
            errors.append(create_error_msg(
                "vast_configuration.tls_mode",
                tls_mode,
                "tls_mode must be 'self_signed' or 'ca_signed'."
            ))
        
        # Validate CA certificate path when tls_mode is ca_signed
        if tls_mode == "ca_signed":
            ca_cert_path = vast_detailed_config.get("vast_ca_cert_path", "")
            if not ca_cert_path or (isinstance(ca_cert_path, str) and ca_cert_path.strip() == ""):
                errors.append(create_error_msg(
                    "vast_configuration.vast_ca_cert_path",
                    ca_cert_path,
                    "vast_ca_cert_path is required when tls_mode is 'ca_signed'. Provide path to CA certificate file."
                ))
        
        # Validate auth mode
        auth_mode = vast_detailed_config.get("auth_mode", "basic")
        if auth_mode not in ["basic", "none"]:
            errors.append(create_error_msg(
                "vast_configuration.auth_mode",
                auth_mode,
                "auth_mode must be 'basic' or 'none'."
            ))

    # =========================================================================
    # Validate PowerVault telemetry configuration
    # =========================================================================
    powervault_metrics_enabled = powervault_source.get("metrics_enabled", False)
    powervault_detailed_config = data.get("powervault_configuration", {}) or {}

    if powervault_metrics_enabled:
        powervault_targets = set(powervault_source.get("collection_targets", []))
        if "victoria_metrics" not in powervault_targets:
            errors.append(create_error_msg(
                "telemetry_sources.powervault.collection_targets",
                list(powervault_targets),
                "PowerVault collection_targets must include 'victoria_metrics' when metrics_enabled is true."
            ))

        powervault_endpoint = powervault_detailed_config.get("powervault_endpoint", "")
        if not powervault_endpoint or (isinstance(powervault_endpoint, str) and powervault_endpoint.strip() == ""):
            errors.append(create_error_msg(
                "powervault_configuration.powervault_endpoint",
                powervault_endpoint,
                "powervault_endpoint is required when PowerVault telemetry is enabled. Provide the PowerVault management IP address or hostname."
            ))
        elif not _is_valid_powervault_endpoint(powervault_endpoint):
            errors.append(create_error_msg(
                "powervault_configuration.powervault_endpoint",
                powervault_endpoint,
                "powervault_endpoint must be an IP address or hostname without scheme, port, or path."
            ))

        powervault_port = powervault_detailed_config.get("powervault_port", 443)
        if isinstance(powervault_port, bool) or not isinstance(powervault_port, int) or powervault_port < 1 or powervault_port > 65535:
            errors.append(create_error_msg(
                "powervault_configuration.powervault_port",
                powervault_port,
                "powervault_port must be an integer between 1 and 65535."
            ))

        api_requests = powervault_detailed_config.get("api_requests", [])
        if not isinstance(api_requests, list) or not api_requests:
            errors.append(create_error_msg(
                "powervault_configuration.api_requests",
                api_requests,
                "api_requests must contain at least one request when PowerVault telemetry is enabled."
            ))
        else:
            seen_names = set()
            for idx, request in enumerate(api_requests):
                req_name = request.get("name", "") if isinstance(request, dict) else ""
                if req_name in seen_names:
                    errors.append(create_error_msg(
                        f"powervault_configuration.api_requests[{idx}].name",
                        req_name,
                        "api_requests names must be unique."
                    ))
                seen_names.add(req_name)

        interval = str(powervault_detailed_config.get("scrape_interval", "60s"))
        timeout = str(powervault_detailed_config.get("scrape_timeout", "30s"))
        units = {"s": 1, "m": 60, "h": 3600}
        if interval[-1:] in units and timeout[-1:] in units and interval[:-1].isdigit() and timeout[:-1].isdigit():
            if int(timeout[:-1]) * units[timeout[-1]] > int(interval[:-1]) * units[interval[-1]]:
                errors.append(create_error_msg(
                    "powervault_configuration.scrape_timeout",
                    timeout,
                    "scrape_timeout must be less than or equal to scrape_interval."
                ))

        errors.extend(_validate_powervault_ca_cert_path(
            powervault_detailed_config.get("powervault_ca_cert_path", ""),
            os.path.dirname(os.path.abspath(input_file_path)),
        ))

    return errors


def validate_telemetry_storage_config(
    input_file_path, data, logger, module, omnia_base_dir, module_utils_base, project_name
) -> list:
    """
    Validates the telemetry storage configuration from telemetry_storage_config.yml.

    This function performs L2 logic validation by checking if required storage sections
    exist based on what's enabled in telemetry_config.yml.

    Args:
        input_file_path: Path to telemetry_storage_config.yml
        data: Parsed YAML data from telemetry_storage_config.yml
        logger: Logger instance
        module: Ansible module instance
        omnia_base_dir: Base directory of Omnia installation
        module_utils_base: Base directory of module_utils
        project_name: Name of the project

    Returns:
        List of error messages (empty if validation passes)
    """
    errors = []

    # Load telemetry_config.yml to determine what storage sections are required
    input_dir = os.path.dirname(input_file_path)
    telemetry_config_path = os.path.join(input_dir, "telemetry_config.yml")

    if not os.path.exists(telemetry_config_path):
        logger.info("telemetry_config.yml not found, skipping cross-file validation")
        return errors

    try:
        with open(telemetry_config_path, 'r', encoding='utf-8') as f:
            telemetry_config = yaml.safe_load(f)
    except (yaml.YAMLError, IOError) as e:
        errors.append(create_error_msg(
            "telemetry_config.yml",
            "error reading file",
            f"Error reading telemetry_config.yml for cross-validation: {str(e)}"
        ))
        return errors

    if not telemetry_config:
        logger.info("telemetry_config.yml is empty, skipping cross-file validation")
        return errors

    # Extract sections from telemetry_config.yml
    telemetry_sources = telemetry_config.get("telemetry_sources", {})
    telemetry_bridges = telemetry_config.get("telemetry_bridges", {})
    powerscale_source = telemetry_sources.get("powerscale", {})

    # Determine which storage sections are required
    kafka_required = False
    victoria_metrics_required = False
    victoria_logs_required = False
    vector_required = False
    powerscale_metrics_required = False

    # Check collection targets for all sources
    for source_name, source_config in telemetry_sources.items():
        collection_targets = source_config.get("collection_targets", [])
        metrics_enabled = source_config.get("metrics_enabled", False)
        logs_enabled = source_config.get("logs_enabled", False)

        if metrics_enabled or logs_enabled:
            if "kafka" in collection_targets:
                kafka_required = True
                logger.info(f"Kafka required for {source_name} (metrics={metrics_enabled}, logs={logs_enabled})")

            if "victoria_metrics" in collection_targets:
                victoria_metrics_required = True
                logger.info(f"VictoriaMetrics required for {source_name} (metrics={metrics_enabled})")

            if "victoria_logs" in collection_targets:
                victoria_logs_required = True
                logger.info(f"VictoriaLogs required for {source_name} (logs={logs_enabled})")

    # Check Vector bridges
    vector_ldms_enabled = telemetry_bridges.get("vector_ldms", {}).get("metrics_enabled", False)
    vector_ome_metrics_enabled = telemetry_bridges.get("vector_ome", {}).get("metrics_enabled", False)
    vector_ome_logs_enabled = telemetry_bridges.get("vector_ome", {}).get("logs_enabled", False)
    if vector_ldms_enabled or vector_ome_metrics_enabled or vector_ome_logs_enabled:
        vector_required = True
        logger.info(f"Vector required (vector_ldms={vector_ldms_enabled}, vector_ome_metrics={vector_ome_metrics_enabled}, vector_ome_logs={vector_ome_logs_enabled})")

    # Check PowerScale metrics
    powerscale_metrics_enabled = powerscale_source.get("metrics_enabled", False)
    if powerscale_metrics_enabled:
        powerscale_metrics_required = True
        logger.info("PowerScale metrics required")

    # Validate required sections exist in telemetry_storage_config.yml (data parameter)
    storage_config = data

    if not storage_config:
        errors.append(create_error_msg(
            "telemetry_storage_config.yml",
            "empty or invalid",
            "telemetry_storage_config.yml is empty or invalid"
        ))
        return errors

    # Validate kafka_storage
    if kafka_required and not storage_config.get("kafka_storage"):
        errors.append(create_error_msg(
            "telemetry_storage_config.yml.kafka_storage",
            "not defined",
            en_us_validation_msg.KAFKA_STORAGE_REQUIRED_MSG
        ))
    elif kafka_required:
        logger.info("kafka_storage validation passed")

    # Validate victoria_cluster_storage
    if victoria_metrics_required and not storage_config.get("victoria_cluster_storage"):
        errors.append(create_error_msg(
            "telemetry_storage_config.yml.victoria_cluster_storage",
            "not defined",
            en_us_validation_msg.VICTORIA_METRICS_STORAGE_REQUIRED_MSG
        ))
    elif victoria_metrics_required:
        logger.info("victoria_cluster_storage validation passed")

    # Validate victoria_logs_cluster_storage
    if victoria_logs_required and not storage_config.get("victoria_logs_cluster_storage"):
        errors.append(create_error_msg(
            "telemetry_storage_config.yml.victoria_logs_cluster_storage",
            "not defined",
            en_us_validation_msg.VICTORIA_LOGS_STORAGE_REQUIRED_MSG
        ))
    elif victoria_logs_required:
        logger.info("victoria_logs_cluster_storage validation passed")

    # Validate vector_storage
    if vector_required and not storage_config.get("vector_storage"):
        errors.append(create_error_msg(
            "telemetry_storage_config.yml.vector_storage",
            "not defined",
            en_us_validation_msg.VECTOR_STORAGE_REQUIRED_MSG
        ))
    elif vector_required:
        logger.info("vector_storage validation passed")

    # Validate csm_metrics_powerscale_storage
    if powerscale_metrics_required and not storage_config.get("csm_metrics_powerscale_storage"):
        errors.append(create_error_msg(
            "telemetry_storage_config.yml.csm_metrics_powerscale_storage",
            "not defined",
            en_us_validation_msg.CSM_METRICS_POWERSCALE_STORAGE_REQUIRED_MSG
        ))
    elif powerscale_metrics_required:
        logger.info("csm_metrics_powerscale_storage validation passed")

    # csi_volume_exporter_storage is always required (always deployed)
    if not storage_config.get("csi_volume_exporter_storage"):
        errors.append(create_error_msg(
            "telemetry_storage_config.yml.csi_volume_exporter_storage",
            "not defined",
            en_us_validation_msg.CSI_VOLUME_EXPORTER_STORAGE_REQUIRED_MSG
        ))
    else:
        logger.info("csi_volume_exporter_storage validation passed")

    # Validate idrac_telemetry_storage when iDRAC metrics are enabled
    idrac_source = telemetry_sources.get("idrac", {})
    idrac_metrics_enabled = idrac_source.get("metrics_enabled", False)
    if idrac_metrics_enabled and not storage_config.get("idrac_telemetry_storage"):
        errors.append(create_error_msg(
            "telemetry_storage_config.yml.idrac_telemetry_storage",
            "not defined",
            en_us_validation_msg.IDRAC_TELEMETRY_STORAGE_REQUIRED_MSG
        ))
    elif idrac_metrics_enabled:
        logger.info("idrac_telemetry_storage validation passed")

    return errors


def validate_telemetry_packages(
    input_file_path, data, logger, module, omnia_base_dir, module_utils_base, project_name
) -> list:
    """
    Validates the telemetry packages configuration from telemetry_packages.yml.

    Performs L2 logic validation:
    - k8s_cluster_mount is non-empty
    - slurm_cluster_mount is non-empty
    - k8s_cluster_mount path exists on kube_vip host (cross-file check with telemetry_config.yml)
    - telemetry_registry.host format is correct when provided
    - registry cert_path / key_path files exist when provided
    - all non-empty package URLs start with http:// or https://

    Args:
        input_file_path: Path to telemetry_packages.yml
        data: Parsed YAML data from telemetry_packages.yml
        logger: Logger instance
        module: Ansible module instance
        omnia_base_dir: Base directory of Omnia installation
        module_utils_base: Base directory of module_utils
        project_name: Name of the project

    Returns:
        List of error messages (empty if validation passes)
    """
    errors = []

    if not data:
        logger.info("telemetry_packages.yml is empty, skipping L2 validation")
        return errors

    # =========================================================================
    # Validate k8s_cluster_mount
    # =========================================================================
    k8s_cluster_mount = data.get("k8s_cluster_mount", "")
    safe_k8s_cluster_mount = _validated_mount_path(k8s_cluster_mount)
    if not k8s_cluster_mount or (
        isinstance(k8s_cluster_mount, str)
        and k8s_cluster_mount.strip() == ""
    ):
        errors.append(create_error_msg(
            "k8s_cluster_mount",
            k8s_cluster_mount,
            en_us_validation_msg.K8S_CLUSTER_MOUNT_REQUIRED_MSG
        ))
    elif not safe_k8s_cluster_mount:
        errors.append(create_error_msg(
            "k8s_cluster_mount",
            k8s_cluster_mount,
            en_us_validation_msg.K8S_CLUSTER_MOUNT_INVALID_MSG
        ))
    else:
        logger.info(f"k8s_cluster_mount validation PASSED: {k8s_cluster_mount}")

        # Cross-file validation: check if k8s_cluster_mount exists on kube_vip
        input_dir = os.path.dirname(input_file_path)
        telemetry_config_path = os.path.join(input_dir, "telemetry_config.yml")

        if os.path.exists(telemetry_config_path):
            try:
                with open(
                    telemetry_config_path, "r", encoding="utf-8"
                ) as config_stream:
                    telemetry_config = yaml.safe_load(config_stream)

                kube_vip = (
                    telemetry_config.get("kube_vip", "")
                    if isinstance(telemetry_config, dict) else ""
                )
                cluster_inventory = (
                    telemetry_config.get("cluster_inventory", "")
                    if isinstance(telemetry_config, dict) else ""
                )
                
                # Resolve cluster_inventory path: use configured value or default
                cluster_inv_path = None
                if isinstance(cluster_inventory, str) and cluster_inventory.strip():
                    # Configured value
                    cluster_inv_path = cluster_inventory.strip()
                else:
                    # Empty or not set: use default orchestrator output path
                    # Default: $OMNIA_DATA_PATH/orchestrator/output/$OMNIA_PROJECT_NAME/orchestrator_inventory.yml
                    omnia_data_path = os.environ.get("OMNIA_DATA_PATH", "/opt/omnia").rstrip("/")
                    project_name = os.environ.get("OMNIA_PROJECT_NAME", "project_default")
                    
                    # Validate project name to prevent path traversal
                    safe_project_name = _validated_project_name(project_name)
                    if not safe_project_name:
                        logger.warning(
                            "OMNIA_PROJECT_NAME contains invalid characters: %s; "
                            "using default 'project_default'",
                            project_name,
                        )
                        safe_project_name = "project_default"
                    
                    # Validate OMNIA_DATA_PATH is absolute and safe
                    safe_data_path = _validated_data_path(omnia_data_path)
                    if not safe_data_path:
                        logger.warning(
                            "OMNIA_DATA_PATH is invalid or not absolute: %s; using the default data path",
                            omnia_data_path,
                        )
                        safe_data_path = "/opt/omnia"
                    omnia_data_path = safe_data_path
                    
                    cluster_inv_path = f"{omnia_data_path}/orchestrator/output/{safe_project_name}/orchestrator_inventory.yml"
                    logger.info(
                        "cluster_inventory is empty; using default path: %s",
                        cluster_inv_path,
                    )
                
                if (
                    (
                        not isinstance(kube_vip, str)
                        or not kube_vip.strip()
                    )
                    and cluster_inv_path
                ):
                    if not os.path.isabs(cluster_inv_path):
                        cluster_inv_full_path = os.path.join(
                            input_dir, cluster_inv_path,
                        )
                    else:
                        cluster_inv_full_path = cluster_inv_path

                    if os.path.isfile(cluster_inv_full_path):
                        try:
                            with open(
                                cluster_inv_full_path,
                                "r",
                                encoding="utf-8",
                            ) as inv_file:
                                cluster_inv_data = yaml.safe_load(inv_file)
                            kube_vip, _children = _inventory_kube_vip(
                                cluster_inv_data,
                            )
                            if kube_vip:
                                logger.info(
                                    "Extracted kube_vip '%s' from "
                                    "cluster_inventory for "
                                    "k8s_cluster_mount validation",
                                    kube_vip,
                                )
                        except (
                            yaml.YAMLError, OSError, KeyError, TypeError
                        ) as error:
                            logger.warning(
                                "Failed to extract kube_vip from "
                                "cluster_inventory: %s",
                                error,
                            )

                safe_kube_vip = _canonical_ipv4(kube_vip)
                if safe_kube_vip:
                    # First, verify kube_vip is reachable via SSH
                    logger.info(
                        "Pre-checking SSH reachability to kube_vip '%s' "
                        "before k8s_cluster_mount path validation",
                        safe_kube_vip,
                    )

                    try:
                        reach_result = _check_ssh_reachability(
                            safe_kube_vip,
                        )

                        if reach_result.returncode != 0:
                            logger.warning(
                                "kube_vip '%s' is not reachable via SSH; "
                                "skipping k8s_cluster_mount path check",
                                safe_kube_vip,
                            )
                            logger.info(
                                "k8s_cluster_mount path validation skipped "
                                "due to kube_vip SSH unreachability"
                            )
                        else:
                            logger.info(
                                "kube_vip '%s' is reachable; proceeding "
                                "with k8s_cluster_mount path check",
                                safe_kube_vip,
                            )

                            # Now check if k8s_cluster_mount path exists
                            try:
                                result = _check_remote_directory(
                                    safe_kube_vip,
                                    safe_k8s_cluster_mount,
                                )

                                if result.returncode != 0:
                                    errors.append(create_error_msg(
                                        "k8s_cluster_mount",
                                        k8s_cluster_mount,
                                        en_us_validation_msg.K8S_CLUSTER_MOUNT_PATH_NOT_FOUND_ON_KUBE_VIP_MSG
                                    ))
                                    logger.error(
                                        "k8s_cluster_mount path '%s' does "
                                        "not exist on kube_vip '%s'",
                                        safe_k8s_cluster_mount,
                                        safe_kube_vip,
                                    )
                                else:
                                    logger.info(
                                        "k8s_cluster_mount path '%s' exists "
                                        "on kube_vip '%s'",
                                        safe_k8s_cluster_mount,
                                        safe_kube_vip,
                                    )

                            except (
                                subprocess.TimeoutExpired,
                                subprocess.SubprocessError,
                                OSError,
                            ) as error:
                                logger.warning(
                                    "SSH check for k8s_cluster_mount path "
                                    "failed: %s",
                                    error,
                                )
                                errors.append(create_error_msg(
                                    "k8s_cluster_mount",
                                    k8s_cluster_mount,
                                    en_us_validation_msg.K8S_CLUSTER_MOUNT_SSH_CHECK_FAILED_MSG
                                ))

                    except (
                        subprocess.TimeoutExpired,
                        subprocess.SubprocessError,
                        OSError,
                    ) as error:
                        logger.warning(
                            "SSH reachability check for kube_vip failed: %s",
                            error,
                        )
                        logger.info(
                            "k8s_cluster_mount path validation skipped "
                            "due to kube_vip SSH check failure"
                        )
                else:
                    if kube_vip:
                        errors.append(create_error_msg(
                            "kube_vip",
                            kube_vip,
                            en_us_validation_msg.KUBE_VIP_INVALID_IPV4_MSG
                        ))
                    logger.warning(
                        "A valid kube_vip was not found in "
                        "cluster_inventory; skipping k8s_cluster_mount "
                        "path check"
                    )
                    errors.append(create_error_msg(
                        "k8s_cluster_mount",
                        k8s_cluster_mount,
                        en_us_validation_msg.K8S_CLUSTER_MOUNT_KUBE_VIP_NOT_FOUND_MSG
                    ))

            except (yaml.YAMLError, OSError) as error:
                logger.warning(
                    "Failed to load telemetry_config.yml for kube_vip "
                    "lookup: %s",
                    error,
                )
        else:
            logger.warning(
                "telemetry_config.yml not found at %s; skipping "
                "k8s_cluster_mount path check",
                telemetry_config_path,
            )

    # =========================================================================
    # Validate slurm_cluster_mount
    # =========================================================================
    slurm_cluster_mount = data.get("slurm_cluster_mount", "")
    if not slurm_cluster_mount or (isinstance(slurm_cluster_mount, str) and slurm_cluster_mount.strip() == ""):
        errors.append(create_error_msg(
            "slurm_cluster_mount",
            slurm_cluster_mount,
            en_us_validation_msg.SLURM_CLUSTER_MOUNT_REQUIRED_MSG
        ))
    else:
        logger.info(f"slurm_cluster_mount validation PASSED: {slurm_cluster_mount}")

    # =========================================================================
    # Validate install_mode
    # =========================================================================
    install_mode = data.get("install_mode", "offline")
    if install_mode not in ("offline", "online"):
        errors.append(create_error_msg(
            "install_mode",
            install_mode,
            "install_mode must be 'offline' or 'online'."
        ))
    else:
        logger.info(f"install_mode validation PASSED: {install_mode}")

    # =========================================================================
    # Validate repo_url (optional for offline mode — auto-derived from
    # SYSTEM_ADMIN_NIC_IPV4 when empty)
    # =========================================================================
    repo_url = data.get("repo_url", "")
    if install_mode == "offline":
        if repo_url and isinstance(repo_url, str) and repo_url.strip():
            if not (repo_url.startswith("http://") or repo_url.startswith("https://")):
                errors.append(create_error_msg(
                    "repo_url",
                    repo_url,
                    en_us_validation_msg.PACKAGE_URL_INVALID_MSG
                ))
            else:
                logger.info(f"repo_url validation PASSED: {repo_url}")
        else:
            logger.info(
                "repo_url is empty in offline mode — will auto-derive from "
                "SYSTEM_ADMIN_NIC_IPV4 and cluster OS version at runtime: "
                "https://<SYSTEM_ADMIN_NIC_IPV4>:2225/pulp/content/offline_repo/cluster/x86_64/rhel/<os_version>"
            )

    # =========================================================================
    # Validate container_registry format (when provided)
    # =========================================================================
    container_registry = data.get("container_registry", "")
    if container_registry and isinstance(container_registry, str) and container_registry.strip():
        logger.info(f"container_registry validation PASSED: {container_registry}")

    # =========================================================================
    # Validate every container image is pinned by digest (repo:tag@sha256:...)
    # =========================================================================
    image_errors = _image_digest_errors(data.get("images", {}))
    for field, ref in image_errors:
        errors.append(create_error_msg(
            field, ref, en_us_validation_msg.IMAGE_DIGEST_REQUIRED_MSG
        ))
    if not image_errors and data.get("images"):
        logger.info("images digest pinning validation PASSED")

    # =========================================================================
    # Validate helm_charts online_url format
    # =========================================================================
    helm_charts = data.get("helm_charts", {})
    if isinstance(helm_charts, dict):
        for chart_name, chart_data in helm_charts.items():
            if isinstance(chart_data, dict):
                online_url = chart_data.get("online_url", "")
                if online_url and isinstance(online_url, str) and online_url.strip():
                    if not (online_url.startswith("http://") or online_url.startswith("https://")):
                        errors.append(create_error_msg(
                            f"helm_charts.{chart_name}.online_url",
                            online_url,
                            en_us_validation_msg.PACKAGE_URL_INVALID_MSG
                        ))
                    else:
                        logger.info(f"helm_charts.{chart_name}.online_url validation PASSED")

    return errors


def validate(
    input_file_path,
    data,
    logger,
    module,
    omnia_base_dir,
    module_utils_base,
    project_name,
) -> list:
    """
    Dispatch L2 validation to the validator matching the telemetry input file.

    Args:
        input_file_path (str): Path to the telemetry input file.
        data (dict): Parsed YAML content of the input file.
        logger (Logger): Logger instance.
        module (AnsibleModule): Ansible module object.
        omnia_base_dir (str): Base directory of Omnia.
        module_utils_base (str): Base directory of module_utils.
        project_name (str): Name of the project.

    Returns:
        list: Validation errors (empty if valid or the file is unsupported).
    """
    validators = {
        "telemetry_config.yml": validate_telemetry_config,
        "telemetry_storage_config.yml": validate_telemetry_storage_config,
        "telemetry_packages.yml": validate_telemetry_packages,
    }
    validator = validators.get(input_file_path.split("/")[-1])
    if validator is None:
        logger.error("Unsupported telemetry input file: %s", input_file_path)
        return []
    return validator(
        input_file_path, data, logger, module, omnia_base_dir, module_utils_base, project_name
    )
