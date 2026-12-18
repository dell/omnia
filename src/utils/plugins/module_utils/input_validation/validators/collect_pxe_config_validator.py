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
Collect PXE configuration validator.

This module validates collect_pxe.yml for:
- Node address format validation for each functional group
  (DNS hostname, IPv4, or allowed IPv6 — FR-2.1, ER-UTIL-002)
- Valid functional group names

Functional group names follow Omnia's PXE-mapping naming convention, which
optionally inserts an OS name and version between the role and the
architecture (e.g. ``slurm_node_rhel_10_0_aarch64``), in addition to the
legacy bare form (``slurm_node_aarch64``). The OS name and version are not
fixed — new RHEL point releases, and other OS families, must keep validating
without code changes — so functional groups are matched by pattern instead of
a hardcoded set of exact strings. This mirrors the normalization regex used
by orchestrator's ``generate_functional_groups`` module.
"""
import ipaddress
import re
# Roles supported for log collection. "service_kube_control_plane_first"
# (the primary control-plane node) must be listed before
# "service_kube_control_plane" so the longer, more specific alternative is
# preferred.
FUNCTIONAL_GROUP_ROLES = (
    "service_kube_control_plane_first",
    "service_kube_control_plane",
    "service_kube_node",
    "slurm_control_node",
    "slurm_node",
    "login_node",
    "login_compiler_node",
)

SUPPORTED_ARCHITECTURES = ("x86_64", "aarch64")
SUPPORTED_OS_NAMES = ("rhel", "rocky", "ubuntu", "sles")

_ROLE_PATTERN = "|".join(FUNCTIONAL_GROUP_ROLES)
_ARCHITECTURE_PATTERN = "|".join(SUPPORTED_ARCHITECTURES)
_OS_NAME_PATTERN = "|".join(SUPPORTED_OS_NAMES)

# Optional "_<os>_<version segments>" suffix, e.g. "_rhel_10_0", inserted
# between the role and the architecture on versioned functional group names.
_OS_VERSION_SEGMENT = rf"(?:_(?:{_OS_NAME_PATTERN})(?:_[0-9]+)+)?"

FUNCTIONAL_GROUP_NAME_PATTERN = re.compile(
    rf"^(?:{_ROLE_PATTERN}){_OS_VERSION_SEGMENT}_(?:{_ARCHITECTURE_PATTERN})$"
)

FLEXIBLE_GROUP_NAME_PATTERN = re.compile(
    rf"^fg_(?P<label>[a-zA-Z0-9_-]+?){_OS_VERSION_SEGMENT}_(?:{_ARCHITECTURE_PATTERN})$"
)

# Representative legacy/base group names, used only for human-readable error
# messages (the actual validation is pattern-based; any OS/version variant of
# these is also accepted).
VALID_FUNCTIONAL_GROUPS = {
    f"{role}_{arch}"
    for role in FUNCTIONAL_GROUP_ROLES
    for arch in SUPPORTED_ARCHITECTURES
}


def extract_role_prefix(group_name):
    """Extract normalized role prefix from a functional group name.

    Returns:
    - Predefined role (e.g. slurm_node for slurm_node_rhel_10_0_aarch64)
    - Flexible role prefix (e.g. fg_webserver for fg_webserver_rhel_10_2_x86_64)
    """
    if not group_name:
        return ""
    if group_name.startswith("fg_"):
        match = FLEXIBLE_GROUP_NAME_PATTERN.match(group_name)
        if match:
            return f"fg_{match.group('label')}"
        if "_rhel_" in group_name:
            return group_name.split("_rhel_")[0]
        return group_name.rsplit("_", 1)[0]
    match = FUNCTIONAL_GROUP_NAME_PATTERN.match(group_name)
    if match:
        for role in FUNCTIONAL_GROUP_ROLES:
            if group_name.startswith(role):
                return role
    return group_name


def is_valid_functional_group(group_name):
    """Return True if group_name matches a supported role/OS-version/arch shape."""
    return bool(
        FUNCTIONAL_GROUP_NAME_PATTERN.match(group_name)
        or FLEXIBLE_GROUP_NAME_PATTERN.match(group_name)
    )


# RFC 1123 hostname: labels of 1-63 chars (alnum + hyphen, no leading or
# trailing hyphen), dot-separated.  Compiled once at import time.
_HOSTNAME_RE = re.compile(
    r"^(?!-)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.(?!-)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$"
)
# Values made only of digits and dots are malformed IPv4 literals, not hostnames.
_NUMERIC_DOTTED_RE = re.compile(r"[0-9.]+")


def _is_valid_hostname(value):
    """Return True if *value* is a valid RFC 1123 hostname.

    Values composed entirely of digits and dots (e.g. ``999.1.1.1``,
    ``10.0.0``) are rejected so that malformed IPv4 literals do not
    silently pass as hostnames.
    """
    if not value or len(value) > 253:
        return False
    if _NUMERIC_DOTTED_RE.fullmatch(value):
        return False
    return bool(_HOSTNAME_RE.match(value))


def _is_allowed_ipv6(value):
    """Return True if *value* is a global-unicast or unique-local IPv6 address.

    Only 2000::/3 (global unicast) and fc00::/7 (unique-local) are accepted.
    Link-local (fe80::), loopback (::1), multicast, unspecified, and all
    other ranges are rejected (ER-UTIL-002 FR-2.1).

    Zone identifiers (``%eth0``) are rejected — they are host-local scope
    markers and must not appear in inventory addresses.

    Python's ``is_private`` is too broad (includes link-local, loopback), so
    we check the prefix bytes directly.
    """
    stripped = value.strip()
    # Reject zone identifiers (e.g. fd00::43%eth0)
    if "%" in stripped:
        return False
    try:
        addr = ipaddress.IPv6Address(stripped)
    except (ipaddress.AddressValueError, ValueError):
        return False
    first_byte = addr.packed[0]
    # Global unicast: 2000::/3  ->  first byte 0x20..0x3F
    is_global_unicast = 0x20 <= first_byte <= 0x3F
    # Unique-local:   fc00::/7  ->  first byte 0xFC or 0xFD
    is_unique_local = first_byte in (0xFC, 0xFD)
    return is_global_unicast or is_unique_local


def _validate_node_addresses(config_data, errors, logger=None):
    """
    Validate node addresses in functional groups (FR-2.1, ER-UTIL-002).

    Rules:
    - Each address must be a valid DNS hostname (RFC 1123), IPv4 address,
      or IPv6 address (global unicast or unique-local only).
    - Reserved IPv4 addresses (127.0.0.1, 255.255.255.255) are not allowed.
    """
    for group_name, addr_list in config_data.items():
        if not isinstance(addr_list, list):
            continue

        for address in addr_list:
            if not isinstance(address, str):
                error = f"collect_pxe_config: {group_name} contains non-string value: {address}"
                errors.append(error)
                if logger:
                    logger.error(error)
                continue

            stripped = address.strip()

            # Try IPv4
            try:
                ipv4 = ipaddress.IPv4Address(stripped)
                # Check for reserved IPs
                if ipv4.is_loopback or ipv4.is_unspecified or stripped == "255.255.255.255":
                    error = (
                        f"collect_pxe_config: {group_name} contains reserved IP address: "
                        f"{address}"
                    )
                    errors.append(error)
                    if logger:
                        logger.error(error)
                continue  # Valid IPv4 (reserved check already done)
            except (ipaddress.AddressValueError, ValueError):
                pass

            # Try allowed IPv6
            if _is_allowed_ipv6(stripped):
                continue

            # Try hostname
            if _is_valid_hostname(stripped):
                continue

            # None of the forms matched
            error = (
                f"collect_pxe_config: {group_name} contains invalid node address: "
                f"{address}. Accepted forms are a DNS hostname (RFC 1123), "
                f"an IPv4 address, or an IPv6 address (global unicast or unique-local only)."
            )
            errors.append(error)
            if logger:
                logger.error(error)


def _validate_functional_groups(config_data, errors, logger=None):
    """
    Validate functional group names.

    Rules:
    - All keys must be valid functional group names (predefined or flexible fg_*)
    """
    for group_name in config_data.keys():
        if not is_valid_functional_group(group_name):
            valid_groups = ", ".join(sorted(VALID_FUNCTIONAL_GROUPS))
            error = (
                f"collect_pxe_config: Invalid functional group '{group_name}'. "
                f"Expected <role>_<arch> (predefined) or fg_<label>_<os>_<version>_<arch> (flexible), "
                f"optionally with an OS/version segment before the architecture "
                f"(e.g. '{next(iter(sorted(VALID_FUNCTIONAL_GROUPS)))}' or "
                f"'slurm_node_rhel_10_0_aarch64' or 'fg_webserver_rhel_10_2_x86_64'). "
                f"Valid predefined roles: {valid_groups}. Flexible groups must start with 'fg_'."
            )
            errors.append(error)
            if logger:
                logger.error(error)


def validate(config_data, logger=None):
    """
    Run all L2 validation rules on collect_pxe.yml data.

    Args:
        config_data (dict): Parsed collect_pxe.yml content.
        logger: Optional logger instance.

    Returns:
        list: List of error message strings (empty if valid).
    """
    errors = []
    _validate_functional_groups(config_data, errors, logger)
    _validate_node_addresses(config_data, errors, logger)
    return errors
