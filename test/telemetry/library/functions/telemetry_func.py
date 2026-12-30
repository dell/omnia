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

"""
Telemetry — Common Verification Functions.

Shared utilities used by ALL telemetry source/sink modules:
  - kube_vip resolution and command execution
  - Telemetry config loading and source/sink enablement checks
  - VictoriaMetrics / VictoriaLogs endpoint resolution and queries
  - Target connectivity and environment checks

Module-specific functions live in separate files:
  - powerscale_func.py  — PowerScale isilon-creds, metrics, syslog
  - ufm_func.py         — UFM external service, VMServiceScrape, metrics
"""

import base64
import ipaddress
import json
import re
import time
import urllib.parse

import yaml

from omnia_auto import (
    run_on_host,
    log,
    read_remote_env,
    read_yaml_key,
    resolve_domain_data_path,
    resolve_domain_input_path,
)

from ..vars.common_vars import (
    CMDS,
    DOMAIN_NAME,
    ENV_TELEMETRY_DATA_PATH,
    ENV_OMNIA_DATA_PATH,
    ENV_OMNIA_PROJECT_NAME,
    TELEMETRY_CONFIG_FILE,
    TELEMETRY_NAMESPACE,
    KUBE_VIP_PRIMARY_GROUP_PREFIX,
    KUBE_VIP_CONTROL_PLANE_GROUP_PREFIX,
    KUBE_VIP_PROBE_SSH_MARKER,
    KUBE_VIP_PROBE_CONNECT_TIMEOUT,
    KUBE_VIP_PROBE_TIMEOUT,
    SSH_CONNECTION_FAILURE_RC,
    SVC_VMSELECT,
    SVC_VLSELECT,
    SVC_PORT_NAME_HTTP,
    KAFKA_EXTERNAL_BOOTSTRAP_SVC,
)

# Module-level cache for kube_vip IP
_kube_vip_ip_cache = None
# True when the cached kube_vip is a control plane chosen from the fallback
# chain (no floating VIP), so it may be swapped if that node goes down.
_kube_vip_from_chain = False  # pylint: disable=invalid-name
# Hostnames used when an inventory host has no ansible_host; anything else is
# never interpolated into an SSH command.
_SAFE_HOSTNAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")

# Retry settings for iDRAC service tag discovery
_IDRAC_VM_POLL_ATTEMPTS = 12
_IDRAC_VM_POLL_INTERVAL_SECONDS = 10


# -------------------------------------------------------------------------
# Config & Input Path Resolution
# -------------------------------------------------------------------------

def _get_input_path(host):
    """Resolve the telemetry input directory on the OIM host.

    Returns:
        str: Absolute path to telemetry input directory on the OIM.
    """
    return resolve_domain_input_path(
        host,
        DOMAIN_NAME,
        ENV_OMNIA_DATA_PATH,
        ENV_OMNIA_PROJECT_NAME,
        domain_data_path_var=ENV_TELEMETRY_DATA_PATH,
    )


def get_output_path(host):
    """Resolve the telemetry output directory on the OIM host.

    Uses ``TELEMETRY_DATA_PATH`` when non-empty. Otherwise returns
    ``<OMNIA_DATA_PATH>/telemetry/output/<OMNIA_PROJECT_NAME>``.

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        str: Absolute path to telemetry output directory on the OIM.
    """
    data_path = resolve_domain_data_path(
        host,
        DOMAIN_NAME,
        ENV_OMNIA_DATA_PATH,
        domain_data_path_var=ENV_TELEMETRY_DATA_PATH,
    )
    project = read_remote_env(host, ENV_OMNIA_PROJECT_NAME)
    output_path = f"{data_path}/output/{project}"
    log(f"Resolved remote output path: {output_path}", "INFO")
    return output_path


def load_telemetry_config_from_target(host):
    """Read and parse telemetry_config.yml from OIM host.

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        dict: Parsed YAML content, or empty dict on failure.
    """
    input_path = _get_input_path(host)
    file_path = f"{input_path}/{TELEMETRY_CONFIG_FILE}"
    cmd = CMDS["cat_file"].format(path=file_path)
    result = run_on_host(host, cmd)
    if result.rc != 0 or not result.stdout.strip():
        return {}
    try:
        return yaml.safe_load(result.stdout) or {}
    except yaml.YAMLError:
        return {}


# -------------------------------------------------------------------------
# kube_vip Resolution & Remote Execution
# -------------------------------------------------------------------------

def _safe_node_address(value):
    """Return an IPv4/IPv6 address or plain hostname, else an empty string."""
    if value is None:
        return ""
    text = str(value).strip()
    if not text or text.lower() in ("none", "null"):
        return ""
    try:
        return str(ipaddress.ip_address(text))
    except ValueError:
        return text if _SAFE_HOSTNAME.match(text) else ""


def _inventory_children(inventory):
    """Return all.children from a parsed inventory, or an empty dict."""
    all_group = inventory.get("all") if isinstance(inventory, dict) else None
    children = all_group.get("children") if isinstance(all_group, dict) else None
    return children if isinstance(children, dict) else {}


def _group_hosts(group):
    """Return the hosts mapping of an inventory group, or an empty dict."""
    hosts = group.get("hosts") if isinstance(group, dict) else None
    return hosts if isinstance(hosts, dict) else {}


def _host_address(name, host_vars):
    """Return a host's ansible_host when present, else its inventory name."""
    if isinstance(host_vars, dict) and "ansible_host" in host_vars:
        return host_vars["ansible_host"]
    return name


def kube_vip_from_inventory(inventory):
    """Return the kube_vip_group address, or "" when blank or absent.

    A blank address is how the orchestrator marks clusters without a floating
    VIP (multi-subnet, node-local HAProxy API endpoint).
    """
    hosts = _group_hosts(_inventory_children(inventory).get("kube_vip_group"))
    if not hosts:
        return ""
    name, host_vars = next(iter(hosts.items()))
    return _safe_node_address(_host_address(name, host_vars))


def control_plane_candidates(inventory):
    """Return control-plane addresses: primary group first, then the rest.

    Inventory order is kept within each group and duplicates are dropped.
    """
    children = _inventory_children(inventory)
    candidates = []
    # Two passes so a node listed in both groups keeps primary priority.
    for want_primary in (True, False):
        for group_name, group in children.items():
            name_text = str(group_name)
            if (not name_text.startswith(KUBE_VIP_CONTROL_PLANE_GROUP_PREFIX)
                    or name_text.startswith(KUBE_VIP_PRIMARY_GROUP_PREFIX) != want_primary):
                continue
            for name, host_vars in _group_hosts(group).items():
                address = _safe_node_address(_host_address(name, host_vars))
                if address and address not in candidates:
                    candidates.append(address)
    return candidates


def _probe_kube_vip_candidate(host, address):
    """Probe one control plane from the OIM.

    Returns:
        tuple: (ssh_ok, api_ok). api_ok means kubectl on that node reached a
        ready API server.
    """
    cmd = CMDS["probe_kube_vip_candidate"].format(
        ip=address,
        timeout=KUBE_VIP_PROBE_TIMEOUT,
        connect_timeout=KUBE_VIP_PROBE_CONNECT_TIMEOUT,
    )
    lines = [line.strip() for line in (run_on_host(host, cmd).stdout or "").splitlines()]
    ssh_ok = KUBE_VIP_PROBE_SSH_MARKER in lines
    return ssh_ok, ssh_ok and "ok" in lines


def select_control_plane(host, candidates, exclude=()):
    """Pick the control plane that stands in for kube_vip.

    Preference: first candidate where SSH and kubectl both work, then the
    first SSH-reachable one, then the first candidate (so failures name a
    real node). Probing stops at the first fully working candidate.

    Args:
        host: Testinfra host connection to the OIM.
        candidates: Ordered control-plane addresses.
        exclude: Addresses known to be down; tried only after all others.

    Returns:
        str: Chosen address, or "" when there are no candidates.
    """
    ordered = ([c for c in candidates if c not in exclude]
               + [c for c in candidates if c in exclude])
    first_ssh = ""
    for address in ordered:
        ssh_ok, api_ok = _probe_kube_vip_candidate(host, address)
        log(f"kube_vip candidate {address}: ssh={'ok' if ssh_ok else 'failed'}, "
            f"kubectl={'ok' if api_ok else 'failed'}", "INFO")
        if api_ok:
            return address
        if ssh_ok and not first_ssh:
            first_ssh = address
    if first_ssh:
        log(f"No control plane has a working kubectl; using SSH-reachable {first_ssh}",
            "WARN")
        return first_ssh
    if ordered:
        log(f"No control plane answered on SSH ({', '.join(ordered)}); "
            f"using {ordered[0]}", "WARN")
        return ordered[0]
    return ""


def _cluster_inventory_path(host):
    """Return the cluster inventory path from telemetry_config.yml or the default."""
    input_path = _get_input_path(host)
    config_path = f"{input_path}/{TELEMETRY_CONFIG_FILE}"
    cmd = CMDS["read_telemetry_config_field"].format(
        config_path=config_path, field="cluster_inventory",
    )
    result = run_on_host(host, cmd)
    configured = (result.stdout or "").strip() if result.rc == 0 else ""
    if configured and configured.lower() not in ("none", "null"):
        return configured
    # Default: $OMNIA_DATA_PATH/orchestrator/output/$OMNIA_PROJECT_NAME/orchestrator_inventory.yml
    omnia_data_path = read_remote_env(host, ENV_OMNIA_DATA_PATH) or "/opt/omnia"
    project = read_remote_env(host, ENV_OMNIA_PROJECT_NAME) or "project_default"
    inventory_path = f"{omnia_data_path}/orchestrator/output/{project}/orchestrator_inventory.yml"
    log(f"cluster_inventory is empty; using default: {inventory_path}", "INFO")
    return inventory_path


def _read_cluster_inventory(host):
    """Read and parse the cluster inventory on the OIM; {} on failure."""
    inventory_path = _cluster_inventory_path(host)
    result = run_on_host(host, CMDS["cat_file"].format(path=inventory_path))
    if result.rc != 0 or not (result.stdout or "").strip():
        log(f"Cannot read cluster inventory {inventory_path}", "WARN")
        return {}
    try:
        inventory = yaml.safe_load(result.stdout)
    except yaml.YAMLError as error:
        log(f"Cannot parse cluster inventory {inventory_path}: {error}", "WARN")
        return {}
    return inventory if isinstance(inventory, dict) else {}


def resolve_kube_vip_ip(host, exclude=()):
    """Resolve the node that kube_vip commands run on.

    Reads cluster_inventory path from telemetry_config.yml (or uses default if empty),
    then uses the kube_vip_group ansible_host. When that address is blank or
    the group is absent (no floating VIP, e.g. multi-subnet clusters), a
    control plane is chosen: service_kube_control_plane_first_* first, then
    the other service_kube_control_plane_* hosts, preferring one where
    kubectl works.

    Default cluster_inventory: $OMNIA_DATA_PATH/orchestrator/output/$OMNIA_PROJECT_NAME/orchestrator_inventory.yml

    Args:
        host: Testinfra host connection to the OIM.
        exclude: Control planes known to be down; used by the failover in
            run_on_kube_vip.

    Returns:
        str: kube_vip address, or empty string if not resolvable.
    """
    global _kube_vip_ip_cache, _kube_vip_from_chain  # pylint: disable=global-statement
    if _kube_vip_ip_cache:
        return _kube_vip_ip_cache

    inventory = _read_cluster_inventory(host)
    vip = kube_vip_from_inventory(inventory)
    if vip:
        _kube_vip_ip_cache, _kube_vip_from_chain = vip, False
        log(f"Resolved kube_vip IP: {vip}", "INFO")
        return vip

    candidates = control_plane_candidates(inventory)
    if not candidates:
        log("Cannot resolve kube_vip: no kube_vip_group address and no "
            "service_kube_control_plane_* hosts in the cluster inventory", "WARN")
        return ""
    log(f"No kube_vip_group address; trying control planes: {', '.join(candidates)}",
        "INFO")
    chosen = select_control_plane(host, candidates, exclude)
    _kube_vip_ip_cache, _kube_vip_from_chain = chosen, True
    log(f"Resolved kube_vip IP: {chosen} (control plane, no floating VIP)", "INFO")
    return chosen


def reset_kube_vip_cache():
    """Forget the resolved kube_vip so the next call resolves it again."""
    global _kube_vip_ip_cache, _kube_vip_from_chain  # pylint: disable=global-statement
    _kube_vip_ip_cache, _kube_vip_from_chain = None, False


def get_kube_vip_host(host):
    """Get a testinfra-compatible host that runs commands on the kube_vip.

    Since kubectl must run on the kube_vip node, this wraps commands
    in ssh from OIM to kube_vip. Returns the OIM host with a command
    prefix function that SSHs into kube_vip.

    For local execution on OIM, the kube_vip IP is resolved and commands
    are run via ssh to that IP.

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        Testinfra host object connected to the kube_vip node.
    """
    import testinfra
    kube_vip_ip = resolve_kube_vip_ip(host)
    if not kube_vip_ip:
        log("kube_vip IP not resolved; using OIM host directly", "WARN")
        return host

    # Connect to kube_vip via paramiko SSH
    return testinfra.get_host(
        f"paramiko://{kube_vip_ip}",
        ssh_config=None,
    )


def run_on_kube_vip(host, cmd):
    """Run a command on the kube_vip node via SSH from the OIM.

    Uses base64 encoding to transport the command safely over SSH,
    avoiding shell quoting issues with jsonpath expressions and
    other special characters.

    Args:
        host: Testinfra host connection to the OIM.
        cmd: Command string to execute on kube_vip.

    Returns:
        Command result object with .rc, .stdout, .stderr.
    """
    kube_vip_ip = resolve_kube_vip_ip(host)
    if not kube_vip_ip:
        log("kube_vip IP not resolved; running on OIM", "WARN")
        return run_on_host(host, cmd)

    result = _ssh_kube_vip(host, kube_vip_ip, cmd)
    if result.rc != SSH_CONNECTION_FAILURE_RC or not _kube_vip_from_chain:
        return result

    # The chosen control plane went away (e.g. rebooted). A floating VIP is
    # never swapped, so its outage stays visible; a stand-in control plane is.
    log(f"kube_vip control plane {kube_vip_ip} unreachable; re-resolving", "WARN")
    reset_kube_vip_cache()
    replacement = resolve_kube_vip_ip(host, exclude=(kube_vip_ip,))
    if not replacement or replacement == kube_vip_ip:
        return result
    log(f"Retrying on control plane {replacement}", "INFO")
    return _ssh_kube_vip(host, replacement, cmd)


def _ssh_kube_vip(host, kube_vip_ip, cmd):
    """Run ``cmd`` on ``kube_vip_ip`` via SSH from the OIM."""
    b64_cmd = base64.b64encode(cmd.encode("utf-8")).decode("ascii")
    ssh_cmd = (
        f"ssh -o StrictHostKeyChecking=no -o LogLevel=ERROR "
        f"root@{kube_vip_ip} "
        f"\"echo {b64_cmd} | base64 -d | bash\""
    )
    return run_on_host(host, ssh_cmd)


# -------------------------------------------------------------------------
# Source / Sink Enablement Checks
# -------------------------------------------------------------------------

def is_source_enabled(host, source_name):
    """Check if a telemetry source is enabled.

    Uses ``read_yaml_key`` to look up
    ``telemetry_sources.<source_name>.metrics_enabled``.

    Args:
        host: Testinfra host connection to the OIM.
        source_name: Source name (e.g. 'idrac', 'ldms', 'powerscale').

    Returns:
        bool: True if source has metrics_enabled: true.
    """
    config = load_telemetry_config_from_target(host)
    key = f"telemetry_sources.{source_name}.metrics_enabled"
    return read_yaml_key(config, key, default=False)


def is_metrics_enabled(host, source_name):
    """Check if a telemetry source has metrics collection enabled.

    Uses ``read_yaml_key`` to look up
    ``telemetry_sources.<source_name>.metrics_enabled``.

    Args:
        host: Testinfra host connection to the OIM.
        source_name: Source name (e.g. 'powerscale').

    Returns:
        bool: True if source has metrics_enabled: true.
    """
    config = load_telemetry_config_from_target(host)
    key = f"telemetry_sources.{source_name}.metrics_enabled"
    return read_yaml_key(config, key, default=True)


def is_logs_enabled(host, source_name):
    """Check if a telemetry source has logs collection enabled.

    Uses ``read_yaml_key`` to look up
    ``telemetry_sources.<source_name>.logs_enabled``.

    Args:
        host: Testinfra host connection to the OIM.
        source_name: Source name (e.g. 'powerscale').

    Returns:
        bool: True if source has logs_enabled: true.
    """
    config = load_telemetry_config_from_target(host)
    key = f"telemetry_sources.{source_name}.logs_enabled"
    return read_yaml_key(config, key, default=False)


def is_sink_enabled(host, sink_name):
    """Check if a telemetry sink is implicitly enabled.

    A sink is considered enabled if an enabled source targets it directly or
    an enabled Vector bridge requires it. This mirrors the sink support flags
    derived by ``roles/common/tasks/derive_sink_support_flags.yml``.

    Args:
        host: Testinfra host connection to the OIM.
        sink_name: Sink name (e.g. 'victoria_metrics', 'victoria_logs', 'kafka').

    Returns:
        bool: True if at least one enabled source or bridge requires this sink.
    """
    config = load_telemetry_config_from_target(host)
    sources = read_yaml_key(config, "telemetry_sources", default={})
    if not isinstance(sources, dict):
        sources = {}
    for src_cfg in sources.values():
        if not isinstance(src_cfg, dict):
            continue
        # Check both metrics_enabled and logs_enabled sources
        metrics_enabled = src_cfg.get("metrics_enabled", False)
        logs_enabled = src_cfg.get("logs_enabled", False)
        if not (metrics_enabled or logs_enabled):
            continue
        targets = src_cfg.get("collection_targets", [])
        if sink_name in targets:
            return True

    bridges = read_yaml_key(config, "telemetry_bridges", default={})
    if not isinstance(bridges, dict):
        return False

    vector_ome = bridges.get("vector_ome", {})
    if isinstance(vector_ome, dict):
        ome_metrics_enabled = bool(vector_ome.get("metrics_enabled", False))
        ome_logs_enabled = bool(vector_ome.get("logs_enabled", False))
        if sink_name == "kafka" and (ome_metrics_enabled or ome_logs_enabled):
            return True
        if sink_name == "victoria_metrics" and ome_metrics_enabled:
            return True
        if sink_name == "victoria_logs" and ome_logs_enabled:
            return True

    vector_ldms = bridges.get("vector_ldms", {})
    ldms = sources.get("ldms", {}) if isinstance(sources, dict) else {}
    ldms_bridge_enabled = (
        isinstance(vector_ldms, dict)
        and bool(vector_ldms.get("metrics_enabled", False))
        and isinstance(ldms, dict)
        and bool(ldms.get("metrics_enabled", False))
    )
    if ldms_bridge_enabled and sink_name in {"kafka", "victoria_metrics"}:
        return True

    return False


def is_bridge_enabled(host, bridge_name):
    """Check if a telemetry bridge is enabled.

    Checks if telemetry_bridges.<bridge_name>.metrics_enabled is true.
    For bridges that support both metrics and logs (e.g., vector_ome),
    you can check specific channels using is_bridge_channel_enabled().

    Args:
        host: Testinfra host connection to the OIM.
        bridge_name: Bridge name (e.g., 'vector_ldms', 'vector_ome').

    Returns:
        bool: True if the bridge is enabled.
    """
    config = load_telemetry_config_from_target(host)
    bridges = read_yaml_key(config, "telemetry_bridges", default={})
    if not isinstance(bridges, dict):
        return False
    bridge = bridges.get(bridge_name, {})
    if not isinstance(bridge, dict):
        return False
    return bool(bridge.get("metrics_enabled", False))


def is_sink_enabled_for_source(host, source_name, sink_name):
    """Check if a specific source targets a specific sink.

    Checks if the given source has the sink in its collection_targets
    and is enabled (either metrics_enabled or logs_enabled).

    Args:
        host: Testinfra host connection to the OIM.
        source_name: Source name (e.g. 'ome', 'sfm', 'vast', 'powerscale').
        sink_name: Sink name (e.g. 'victoria_metrics', 'victoria_logs', 'kafka').

    Returns:
        bool: True if the source is enabled and targets this sink.
    """
    from ..vars.common_vars import SOURCE_SINK_MAPPING

    # Validate source and sink combination
    if source_name not in SOURCE_SINK_MAPPING:
        return False
    if sink_name not in SOURCE_SINK_MAPPING.get(source_name, []):
        return False

    config = load_telemetry_config_from_target(host)
    sources = read_yaml_key(config, "telemetry_sources", default={})
    src_cfg = sources.get(source_name, {})

    if not isinstance(src_cfg, dict):
        return False

    # Check both metrics_enabled and logs_enabled for the specific source
    metrics_enabled = src_cfg.get("metrics_enabled", False)
    logs_enabled = src_cfg.get("logs_enabled", False)
    if not (metrics_enabled or logs_enabled):
        return False

    targets = src_cfg.get("collection_targets", [])
    return sink_name in targets


def check_target_connectivity(host):
    """Verify OIM target host is reachable.

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        dict with keys: success, details, error.
    """
    result = run_on_host(host, "echo ok")
    if result.rc == 0 and "ok" in result.stdout:
        return {
            "success": True,
            "details": "Target host is reachable",
            "error": "",
        }
    return {
        "success": False,
        "details": "",
        "error": f"Cannot reach target: rc={result.rc}",
    }


# -------------------------------------------------------------------------
# Service Endpoint Resolution (generic)
# -------------------------------------------------------------------------

def _get_svc_endpoint(host, svc_name, port_name=None):
    """Get a K8s service LoadBalancer IP and port dynamically.

    Reads the IP from ``status.loadBalancer.ingress[0].ip`` and the
    port from the named port spec (or the first port if *port_name*
    is ``None``).

    Args:
        host: Testinfra host (OIM).
        svc_name: K8s service name.
        port_name: Port name inside the service spec.  When ``None``
                   the first port is used.

    Returns:
        tuple: ``(ip, port)`` — both strings.  ``("", "")`` on failure.
    """
    ip_cmd = CMDS["kubectl_get_svc_lb_ip"].format(
        name=svc_name, namespace=TELEMETRY_NAMESPACE,
    )
    result = run_on_kube_vip(host, ip_cmd)
    ip = result.stdout.strip() if result.rc == 0 else ""

    if port_name:
        port_cmd = CMDS["kubectl_get_svc_port"].format(
            name=svc_name, namespace=TELEMETRY_NAMESPACE,
            port_name=port_name,
        )
    else:
        port_cmd = CMDS["kubectl_get_svc_first_port"].format(
            name=svc_name, namespace=TELEMETRY_NAMESPACE,
        )
    result = run_on_kube_vip(host, port_cmd)
    port = result.stdout.strip() if result.rc == 0 else ""

    return ip, port


# -------------------------------------------------------------------------
# Kafka — dynamic endpoint resolution
# -------------------------------------------------------------------------

def get_kafka_external_bootstrap(host):
    """Get the Kafka external bootstrap LoadBalancer IP and port.

    Reads from ``kubectl get svc kafka-kafka-external-bootstrap``
    in the telemetry namespace.

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        str: ``"<ip>:<port>"`` or empty string if not found.
    """
    ip, port = _get_svc_endpoint(host, KAFKA_EXTERNAL_BOOTSTRAP_SVC, None)
    if ip and port:
        return f"{ip}:{port}"
    return ""


# -------------------------------------------------------------------------
# VictoriaMetrics — dynamic endpoint + queries
# -------------------------------------------------------------------------

def get_vmselect_endpoint(host):
    """Get the VictoriaMetrics vmselect LoadBalancer IP and port.

    Reads from ``kubectl get svc`` — no hardcoded IPs or ports.

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        tuple: ``(ip, port)`` or ``("", "")`` if not found.
    """
    return _get_svc_endpoint(host, SVC_VMSELECT, SVC_PORT_NAME_HTTP)


def query_vm_metric_names(host):
    """Query VictoriaMetrics for all metric names.

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        list: Metric name strings, or empty list on failure.
    """
    ip, port = get_vmselect_endpoint(host)
    if not ip or not port:
        return []
    cmd = CMDS["vm_query_metric_names"].format(
        vmselect_ip=ip, vmselect_port=port,
    )
    result = run_on_kube_vip(host, cmd)
    if result.rc != 0 or not result.stdout.strip():
        return []
    try:
        data = json.loads(result.stdout)
        return data.get("data", [])
    except (json.JSONDecodeError, KeyError):
        return []


def query_vm_instant(host, query):
    """Run an instant query against VictoriaMetrics.

    Args:
        host: Testinfra host connection to the OIM.
        query: PromQL query string.

    Returns:
        list of result dicts, or empty list on failure.
    """
    ip, port = get_vmselect_endpoint(host)
    if not ip or not port:
        return []
    encoded_query = urllib.parse.quote(query)
    cmd = CMDS["vm_query_instant"].format(
        vmselect_ip=ip, vmselect_port=port, query=encoded_query,
    )
    result = run_on_kube_vip(host, cmd)
    if result.rc != 0 or not result.stdout.strip():
        return []
    try:
        data = json.loads(result.stdout)
        return data.get("data", {}).get("result", [])
    except (json.JSONDecodeError, KeyError):
        return []


# -------------------------------------------------------------------------
# iDRAC data in VictoriaMetrics — per service tag
# -------------------------------------------------------------------------

def verify_idrac_vm_data(host, service_tags):
    """Verify iDRAC telemetry data in VictoriaMetrics for service tags.

    Queries VictoriaMetrics for ``PowerEdge_*`` metrics labelled with
    each service tag to confirm data is flowing end-to-end.

    Args:
        host: Testinfra host connection to the OIM.
        service_tags: list of service tags to check (e.g. ["ABCD123"]).

    Returns:
        dict with keys: success, service_tag_results, found_tags,
        missing_tags, vmselect_ip, vmselect_port.
    """
    ip, port = get_vmselect_endpoint(host)
    if not ip or not port:
        return {"success": False, "error": "vmselect endpoint not found"}

    service_tag_results = []
    found_tags = []
    missing_tags = []

    for stag in service_tags:
        raw_query = f'{{__name__=~"PowerEdge_.*",ServiceTag="{stag}"}}'
        encoded_query = urllib.parse.quote(raw_query)
        curl_cmd = CMDS["vm_query_idrac_service_tag"].format(
            vmselect_ip=ip, vmselect_port=port,
            encoded_query=encoded_query,
        )
        result = run_on_kube_vip(host, curl_cmd)

        try:
            response = json.loads(result.stdout) if result.rc == 0 else {}
            result_data = response.get("data", {}).get("result", [])
        except json.JSONDecodeError:
            result_data = []

        has_data = len(result_data) > 0
        sample_metrics = []
        latest_timestamp = 0

        if has_data:
            for item in result_data[:5]:
                metric = item.get("metric", {})
                value = item.get("value", [])
                metric_name = metric.get("__name__", "")
                ts = int(float(value[0])) if len(value) > 0 else 0
                val = value[1] if len(value) > 1 else ""
                latest_timestamp = max(latest_timestamp, ts)
                sample_metrics.append({
                    "metric_name": metric_name,
                    "value": val,
                    "timestamp": ts,
                })

        service_tag_results.append({
            "service_tag": stag,
            "found": has_data,
            "metric_count": len(result_data),
            "latest_timestamp": latest_timestamp,
            "sample_metrics": sample_metrics,
        })
        if has_data:
            found_tags.append(stag)
        else:
            missing_tags.append(stag)

    return {
        "success": len(missing_tags) == 0 and len(found_tags) > 0,
        "vmselect_ip": ip,
        "vmselect_port": port,
        "service_tag_results": service_tag_results,
        "found_tags": found_tags,
        "missing_tags": missing_tags,
    }


def get_idrac_service_tags(host):
    """Get activated iDRAC service tags from the telemetry status/report.

    Reads the idrac_telemetry_report.yml or queries MySQL in idrac pods
    to retrieve the set of activated service tags.

    Falls back to querying VictoriaMetrics for distinct ServiceTag labels
    on PowerEdge_* metrics.

    Includes retry logic to wait for metrics to appear in VictoriaMetrics.

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        list: Service tag strings (e.g. ["ABCD123", "EFGH456"]).
    """
    # Query VictoriaMetrics for distinct ServiceTag values with retry logic
    for attempt in range(_IDRAC_VM_POLL_ATTEMPTS):
        results = query_vm_instant(host, 'count by (ServiceTag) ({__name__=~"PowerEdge_.*"})')
        tags = []
        for item in results:
            tag = item.get("metric", {}).get("ServiceTag", "")
            if tag:
                tags.append(tag)
        
        if tags:
            log(f"Found {len(tags)} iDRAC service tags on attempt {attempt + 1}/{_IDRAC_VM_POLL_ATTEMPTS}", "INFO")
            return tags
        
        if attempt < _IDRAC_VM_POLL_ATTEMPTS - 1:
            log(f"No iDRAC service tags found on attempt {attempt + 1}/{_IDRAC_VM_POLL_ATTEMPTS}, retrying in {_IDRAC_VM_POLL_INTERVAL_SECONDS}s", "INFO")
            time.sleep(_IDRAC_VM_POLL_INTERVAL_SECONDS)
    
    log(f"No iDRAC service tags found after {_IDRAC_VM_POLL_ATTEMPTS} attempts", "WARN")
    return []


# -------------------------------------------------------------------------
# VictoriaLogs — dynamic endpoint
# -------------------------------------------------------------------------

def get_vlselect_endpoint(host):
    """Get the VictoriaLogs vlselect LoadBalancer IP and port.

    Reads from ``kubectl get svc`` — no hardcoded IPs or ports.

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        tuple: ``(ip, port)`` or ``("", "")`` if not found.
    """
    return _get_svc_endpoint(host, SVC_VLSELECT, SVC_PORT_NAME_HTTP)


# -------------------------------------------------------------------------
# Environment Variable Checks
# -------------------------------------------------------------------------

def check_env_vars_present(host):
    """Verify all required omnia.env variables are set on OIM.

    Args:
        host: Testinfra host connection to the OIM.

    Returns:
        dict with keys: success, results (list), details, error.
    """
    required_vars = [
        "OMNIA_DATA_PATH",
        "OMNIA_PROJECT_NAME",
        "SYSTEM_ADMIN_NIC_IPV4",
        "SYSTEM_HOSTNAME",
        "SYSTEM_DOMAIN_NAME",
    ]
    results = []
    missing = []
    for var in required_vars:
        try:
            value = read_remote_env(host, var)
            results.append({"name": var, "found": True, "value": value})
        except ValueError:
            results.append({"name": var, "found": False, "value": ""})
            missing.append(var)

    details = "\n".join(
        f"  {r['name']}: {'set' if r['found'] else 'MISSING'}"
        for r in results
    )
    return {
        "success": len(missing) == 0,
        "results": results,
        "details": details,
        "error": f"Missing: {', '.join(missing)}" if missing else "",
    }
