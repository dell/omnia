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
Image build configuration validator.

This module validates image_build_config.yml for:
- S3 provider/endpoint consistency
- aarch64 build host dependencies
- External OCI registry (Harbor) settings
- Async job timing constraints
- Functional groups source/list consistency
- Build concurrency settings
"""
import ipaddress
import os
import re

from ansible.module_utils.input_validation.messages import (  # pylint: disable=E0401
    image_build_messages as msg,
)

_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_ACCEPTED_IPV6_NETWORKS = (
    ipaddress.ip_network("2000::/3"),
    ipaddress.ip_network("fc00::/7"),
)


def _validate_s3_config(config_data, errors, logger=None):
    """
    Validate S3 configuration logic.

    Rules:
    - If provider is 'powerscale', endpoint_url is required and must not be empty.
    - If provider is 'minio', endpoint_url should not be set (auto-managed).
    """
    s3 = config_data.get("s3_configurations", {})
    provider = s3.get("provider", "")
    endpoint_url = s3.get("endpoint_url", "")

    if provider == "powerscale":
        if not endpoint_url or not endpoint_url.strip():
            errors.append(msg.S3_ENDPOINT_REQUIRED_POWERSCALE_MSG)
            if logger:
                logger.error(msg.S3_ENDPOINT_REQUIRED_POWERSCALE_MSG)

    if provider == "minio" and endpoint_url:
        if logger:
            logger.warning(msg.S3_ENDPOINT_NOT_SET_MINIO_MSG)


def _check_host_value(host: str) -> str:
    """Return why host cannot name a build host, or an empty string if valid."""
    try:
        addr = ipaddress.ip_address(host)
        if addr.version == 4:
            if addr.is_loopback:
                return "a loopback address is not accepted"
            if addr.is_unspecified:
                return "the unspecified address is not accepted"
            if addr.is_multicast or str(addr) == "255.255.255.255":
                return "a broadcast or multicast address is not accepted"
            if addr.is_reserved:
                return "a reserved IPv4 address is not accepted"
            return ""
        if addr.version == 6:
            if addr.ipv4_mapped is not None:
                return "an IPv4-mapped address is not accepted"
            if addr.is_unspecified:
                return "the unspecified address is not accepted"
            if addr.is_loopback:
                return "a loopback address is not accepted"
            if addr.is_link_local:
                return "a link-local address is not accepted"
            if addr.is_multicast:
                return "a multicast address is not accepted"
            if not any(addr in net for net in _ACCEPTED_IPV6_NETWORKS):
                return "only global unicast and unique-local IPv6 addresses are accepted"
            return ""
    except ValueError:
        pass

    if len(host) > 253:
        return "a hostname must not exceed 253 characters"
    if ".." in host:
        return "a hostname cannot contain empty labels"
    labels = host.split(".")
    if not all(_LABEL_RE.fullmatch(label) for label in labels):
        return "not a valid hostname, IPv4 address, or IPv6 address"
    return ""


def _validate_aarch64_config(config_data, errors, logger=None):
    """
    Validate aarch64 build configuration logic.

    Rules:
    - aarch64_inventory_host (new) and aarch64_inventory_host_ip (deprecated)
      are accepted. If both are set with different values, fail validation.
    - If only aarch64_inventory_host_ip is set, emit deprecation warning.
    - If aarch64_inventory_host is set, aarch64_ssh_user must also be set.
    - aarch64_inventory_host accepts a hostname, IPv4 or IPv6 address.
      Reserved addresses and invalid classes (link-local, loopback, etc.) are rejected.
    """
    new_val = config_data.get("aarch64_inventory_host", "")
    old_val = config_data.get("aarch64_inventory_host_ip", "")

    new_str = str(new_val).strip() if new_val is not None else ""
    old_str = str(old_val).strip() if old_val is not None else ""

    if new_str and old_str and new_str != old_str:
        errors.append(msg.AARCH64_ALIAS_CONFLICT_MSG)
        if logger:
            logger.error(msg.AARCH64_ALIAS_CONFLICT_MSG)

    if old_str and not new_str and logger:
        logger.warning(msg.AARCH64_ALIAS_DEPRECATED_WARN_MSG)

    host = new_str or old_str
    field_name = "aarch64_inventory_host" if new_str else "aarch64_inventory_host_ip"

    if host:
        ssh_user = config_data.get("aarch64_ssh_user", "")
        if not ssh_user or not str(ssh_user).strip():
            errors.append(msg.AARCH64_SSH_USER_REQUIRED_MSG)
            if logger:
                logger.error(msg.AARCH64_SSH_USER_REQUIRED_MSG)

        reason = _check_host_value(host)
        if reason:
            err = msg.aarch64_invalid_host_msg(field_name, host, reason)
            errors.append(err)
            if logger:
                logger.error(err)


def _is_disallowed_ipv6(addr: ipaddress.IPv6Address) -> bool:
    """Return True if the IPv6 address is outside the accepted unicast classes."""
    if addr.ipv4_mapped is not None or addr.is_unspecified or addr.is_loopback:
        return True
    if addr.is_link_local or addr.is_multicast or addr.is_site_local or addr.is_reserved:
        return True
    return not any(addr in net for net in _ACCEPTED_IPV6_NETWORKS)


def _is_disallowed_ipv4(addr: ipaddress.IPv4Address) -> bool:
    """Return True if the IPv4 address is in a disallowed range."""
    if addr.is_loopback or addr.is_unspecified or addr.is_reserved:
        return True
    return addr.is_multicast or str(addr) == "255.255.255.255"


def _validate_external_oci_registry(config_data, errors, logger=None):
    """
    Validate the optional external OCI registry section.

    Rules:
    - registry_host accepts a DNS hostname, IPv4 address or IPv6 address.
    - registry_host must not be given with brackets (e.g. "[fd00::90]").
    - IPv6 must be global unicast (2000::/3) or unique-local (fc00::/7).
    - registry_host must not contain empty labels ("..").
    - registry_protocol 'http' is accepted only with tls_verify false.
    - https with tls_verify false is accepted with a warning.
    - ca_cert_path, when set, must be an existing readable file.
    - Field types, enums and character sets are enforced by the L1 schema.
    """
    registry = config_data.get("external_oci_registry")
    if not registry:
        return

    host = str(registry.get("registry_host", "")).strip()
    if host.startswith("[") or host.endswith("]"):
        error = msg.external_oci_registry_host_bracketed_msg(host)
        errors.append(error)
        if logger:
            logger.error(error)
    elif ":" in host:
        try:
            addr = ipaddress.ip_address(host)
            if addr.version != 6:
                error = msg.external_oci_registry_host_invalid_msg(host)
                errors.append(error)
                if logger:
                    logger.error(error)
            elif _is_disallowed_ipv6(addr):
                error = msg.external_oci_registry_host_class_msg(host)
                errors.append(error)
                if logger:
                    logger.error(error)
        except ValueError:
            error = msg.external_oci_registry_host_invalid_msg(host)
            errors.append(error)
            if logger:
                logger.error(error)
    else:
        try:
            addr = ipaddress.ip_address(host)
            if addr.version == 4 and _is_disallowed_ipv4(addr):
                error = msg.external_oci_registry_host_invalid_msg(host)
                errors.append(error)
                if logger:
                    logger.error(error)
        except ValueError:
            if len(host) > 253 or ".." in host:
                error = msg.external_oci_registry_host_invalid_msg(host)
                errors.append(error)
                if logger:
                    logger.error(error)
            else:
                labels = host.split(".")
                if not all(_LABEL_RE.fullmatch(label) for label in labels):
                    error = msg.external_oci_registry_host_invalid_msg(host)
                    errors.append(error)
                    if logger:
                        logger.error(error)

    tls_verify = registry.get("tls_verify", True)
    if registry.get("registry_protocol") == "http" and tls_verify:
        errors.append(msg.EXTERNAL_OCI_HTTP_REQUIRES_NO_TLS_VERIFY_MSG)
        if logger:
            logger.error(msg.EXTERNAL_OCI_HTTP_REQUIRES_NO_TLS_VERIFY_MSG)
    elif not tls_verify and logger:
        logger.warning(msg.EXTERNAL_OCI_TLS_DISABLED_WARN_MSG)

    ca_cert_path = registry.get("ca_cert_path")
    if ca_cert_path and not (os.path.isfile(ca_cert_path) and os.access(ca_cert_path, os.R_OK)):
        error = msg.external_oci_ca_cert_invalid_msg(ca_cert_path)
        errors.append(error)
        if logger:
            logger.error(error)


def _validate_cleanup_flag(config_data, logger=None):
    """
    Warn when the local image cleanup flag is set without an external registry.

    Rules:
    - delete_local_registry_images_after_build true without external_oci_registry
      is accepted with a warning: the OCI image is not retained after the run.
    """
    if config_data.get("delete_local_registry_images_after_build") and not config_data.get(
        "external_oci_registry"
    ):
        if logger:
            logger.warning(msg.EXTERNAL_OCI_NOT_RETAINED_WARN_MSG)


def _validate_build_image_settings(config_data, errors, logger=None):
    """
    Validate build_image settings.

    Rules:
    - build_timeout must be >= 600 seconds (10 minutes minimum).
    """
    build_image = config_data.get("build_image", {})
    if not build_image:
        return

    build_timeout = build_image.get(
        "build_timeout", build_image.get("job_async", 7200)
    )

    if build_timeout < 600:
        error = msg.build_timeout_too_low_msg(build_timeout)
        errors.append(error)
        if logger:
            logger.error(error)


def _validate_functional_groups_source(config_data, errors, logger=None):
    """
    Validate functional_groups_source value.

    Rules:
    - functional_groups_source must be 'config' or 'catalog'.
    - In config mode, groups are derived from package_groups.yml keys (not from image_build_config.yml).
    - In catalog mode, groups are auto-detected from catalog layers.
    - The deprecated functional_groups[] list in image_build_config.yml is ignored.
    """
    source = config_data.get("functional_groups_source", "config")

    if source not in ("config", "catalog"):
        error = f"Invalid functional_groups_source: '{source}'. Must be 'config' or 'catalog'."
        errors.append(error)
        if logger:
            logger.error(error)

    fg_list = config_data.get("functional_groups", [])
    if fg_list and logger:
        logger.warning(
            "functional_groups[] in image_build_config.yml is deprecated and ignored. "
            "Groups are derived from package_groups.yml keys (config mode) or catalog layers (catalog mode)."
        )


def _validate_build_concurrency(config_data, errors, logger=None):
    """
    Validate build concurrency settings.

    Rules:
    - max_parallel must be 0 (unlimited) or a positive integer.
    """
    build_image = config_data.get("build_image", {})
    if not build_image:
        return

    max_parallel = build_image.get("max_parallel", 0)
    if not isinstance(max_parallel, int) or max_parallel < 0:
        errors.append(msg.MAX_PARALLEL_INVALID_MSG)
        if logger:
            logger.error(msg.MAX_PARALLEL_INVALID_MSG)


def validate(config_data, logger=None):
    """
    Run all L2 validation rules on image_build_config.yml data.

    Args:
        config_data (dict): Parsed image_build_config.yml content.
        logger: Optional logger instance.

    Returns:
        list: List of error message strings (empty if valid).
    """
    errors = []
    _validate_s3_config(config_data, errors, logger)
    _validate_aarch64_config(config_data, errors, logger)
    _validate_external_oci_registry(config_data, errors, logger)
    _validate_cleanup_flag(config_data, logger)
    _validate_build_image_settings(config_data, errors, logger)
    _validate_functional_groups_source(config_data, errors, logger)
    _validate_build_concurrency(config_data, errors, logger)
    return errors
