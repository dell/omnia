#!/usr/bin/python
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

"""Ansible module to generate PXE mapping file from discovered server inventory."""

import csv
import ipaddress
import os
import re

from ansible.module_utils.basic import AnsibleModule
try:
    from ansible.module_utils.discovery_csv_sanitizer import sanitize_csv_value as _sanitize_csv_value
except ImportError:
    # Fallback for direct imports outside Ansible (e.g. unit tests).
    import importlib.util as _ilu
    import pathlib as _pl
    _san_path = _pl.Path(__file__).resolve().parent.parent / "module_utils" / "discovery_csv_sanitizer.py"
    _san_spec = _ilu.spec_from_file_location("discovery_csv_sanitizer", str(_san_path))
    _san_mod = _ilu.module_from_spec(_san_spec)
    _san_spec.loader.exec_module(_san_mod)
    _sanitize_csv_value = _san_mod.sanitize_csv_value

DOCUMENTATION = r'''
---
module: generate_pxe_mapping
short_description: Generate PXE mapping file from server inventory
description:
    - This module generates a PXE mapping CSV file from discovered server
      inventory data collected from OME.
options:
    servers:
        description: List of server dictionaries with inventory details
        required: true
        type: list
    output_file:
        description: Path to the output PXE mapping CSV file
        required: true
        type: str
    functional_group:
        description: Functional group name for all servers
        required: false
        type: str
        default: compute_node
    group_name:
        description: Group name for all servers
        required: false
        type: str
        default: grp0
    hostname_prefix:
        description: Prefix for generated hostnames
        required: false
        type: str
        default: nid
    hostname_start:
        description: Starting number for hostname generation
        required: false
        type: int
        default: 1
    hostname_padding:
        description: Number of digits for hostname padding (must be 3 for orchestrator NID support: nid000-nid999)
        required: false
        type: int
        default: 3
    ib_subnet:
        description: InfiniBand IPv4 subnet (e.g. 192.168.2.0) used to derive IB_IPV4 from BMC IP last two octets
        required: false
        type: str
        default: ""
    ipv6_subnet:
        description: >
            InfiniBand IPv6 subnet (e.g. fd00:1b::) used to derive IB_IPV6
            from the last 16 bits of BMC_IPV6.
        required: false
        type: str
        default: ""
    ib_ipv6_netmask_bits:
        description: >
            IB IPv6 prefix length. When set, a derived IB_IPV6 outside the
            prefix is left empty.
        required: false
        type: str
        default: ""
    ib_addr_mode:
        description: >
            IB address mode (ipv4-only, dual-stack or ipv6-only). IB_IPV6 is
            derived from BMC_IPV6, so any mode other than ipv4-only takes
            effect only when admin_addr_mode is dual-stack; otherwise IB
            addresses are derived as ipv4-only.
        required: false
        type: str
        default: "ipv4-only"
    admin_subnet:
        description: Admin network subnet (e.g. 172.16.0.0) - first two octets combined with last two octets of iDRAC IP to derive ADMIN_IP
        required: false
        type: str
        default: ""
    admin_addr_mode:
        description: >
            Admin address mode. "dual-stack" enables ADMIN_IPV6 derivation;
            "ipv4-only" (default) leaves ADMIN_IPV6 empty.
        required: false
        type: str
        default: "ipv4-only"
    admin_ipv6_subnet:
        description: >
            Admin IPv6 subnet (e.g. fd00::) used to derive ADMIN_IPV6 from
            the last 16 bits of BMC_IPV6.  Only used when admin_addr_mode is
            "dual-stack".
        required: false
        type: str
        default: ""
    admin_ipv6_netmask_bits:
        description: >
            Admin IPv6 prefix length. When set, a derived ADMIN_IPV6 outside
            the prefix is left empty.
        required: false
        type: str
        default: ""
    primary_oim_admin_ipv6:
        description: >
            OIM admin IPv6 address (e.g. fd00::150).  ADMIN_IPV6 values that
            collide with this address are cleared.
        required: false
        type: str
        default: ""
    os_type:
        description: Target OS type used to inject OS identity into unversioned functional groups
        required: false
        type: str
        default: "rhel"
    os_version:
        description: Target OS version used to inject OS identity into unversioned functional groups
        required: false
        type: str
        default: "10_0"
    omit_invalid_groups:
        description: Whether to omit servers with invalid functional group names instead of falling back
        required: false
        type: bool
        default: false
    discovery_mechanism:
        description: Discovery mechanism (ome, omrs or idrac). Controls how FUNCTIONAL_GROUP_NAME and GROUP_NAME are resolved.
        required: false
        type: str
        default: "ome"
author:
    - Dell Inc.
'''

EXAMPLES = r'''
- name: Generate PXE mapping file
  generate_pxe_mapping:
    servers: "{{ discovered_servers }}"
    output_file: "/path/to/pxe_mapping_file.csv"
    functional_group: "compute_node"
    group_name: "grp0"
    hostname_prefix: "nid"
    hostname_start: 1
    hostname_padding: 3
    ib_subnet: "192.168.2.0"
    ipv6_subnet: "fd00:1b::"
'''

RETURN = r'''
file_path:
    description: Path to the generated PXE mapping file
    type: str
    returned: always
server_count:
    description: Number of servers written to the mapping file
    type: int
    returned: always
rejected_servers:
    description: List of servers whose OME groups were invalid, with truthful rejection evidence
    type: list
    returned: always
omitted_servers:
    description: List of servers omitted from output due to invalid functional group when omit_invalid_groups is true
    type: list
    returned: always
'''


DEFAULT_FUNCTIONAL_GROUP = "slurm_node_rhel_10_0_aarch64"

# "magellan" was the former name of the "idrac" mechanism and is not accepted.
IDRAC_MECHANISMS = ("idrac",)
PARENT_TAG_SOURCE_PREFIX = "service_kube_node_"

# Supported architectures in functional group names
SUPPORTED_ARCHITECTURES = ("x86_64", "aarch64")

# Pattern to detect architecture suffix (e.g. _x86_64 or _aarch64)
_ARCH_PATTERN = re.compile(r"_(?P<arch>x86_64|aarch64)$")

PREDEFINED_ROLE_PREFIXES = (
    "service_kube_",
    "slurm_",
    "login_node_",
    "login_compiler_node_",
    "os_",
)
FLEXIBLE_ROLE_PREFIX = "fg_"

KNOWN_OTHER_ARCHS = {
    "ppc64le",
    "ppc64",
    "arm",
    "arm64",
    "aarch32",
    "riscv64",
    "riscv",
    "i386",
    "i686",
    "x86",
    "s390x",
    "noarch",
}

# Versioned flexible group pattern: fg_<label>_<os>_<version>_<arch>
_FLEXIBLE_GROUP_VERSIONED_PATTERN = re.compile(
    r"^fg_(?P<label>[a-zA-Z0-9_-]+)_(?P<os>[a-z]+)_"
    r"(?P<version>[0-9]+(?:_[0-9]+)*)_(?P<arch>x86_64|aarch64)$"
)

# Unversioned flexible group pattern: fg_<label>_<arch>
_FLEXIBLE_GROUP_UNVERSIONED_PATTERN = re.compile(
    r"^fg_(?P<label>[a-zA-Z0-9_-]+)_(?P<arch>x86_64|aarch64)$"
)

# Predefined role versioned pattern
_PREDEFINED_GROUP_VERSIONED_PATTERN = re.compile(
    r"^(?P<role>[a-zA-Z0-9_-]+)_(?P<os>rhel|rocky|ubuntu|sles)_"
    r"(?P<version>[0-9]+(?:_[0-9]+)*)_(?P<arch>x86_64|aarch64)$"
)

# Predefined role unversioned pattern
_PREDEFINED_GROUP_UNVERSIONED_PATTERN = re.compile(
    r"^(?P<role>[a-zA-Z0-9_-]+)_(?P<arch>x86_64|aarch64)$"
)

# Roles that receive PARENT_SERVICE_TAG (set to a service_kube_node
# service tag from the same Scalable Unit).
# Note: In Omnia 2.3, PARENT_SERVICE_TAG is optional for all groups.
CHILD_ROLE_PREFIXES = ("slurm_node_",)


def resolve_functional_group(
    group_name: str,
    os_type: str = "rhel",
    os_version: str = "10_0",
) -> tuple[bool, str, str]:
    """Validate and resolve functional group identity.

    Supports:
    - Predefined groups (e.g. slurm_node_rhel_10_2_x86_64 or unversioned slurm_node_x86_64)
    - Flexible groups with mandatory 'fg_' prefix:
      - Already versioned: fg_<label>_<os>_<version>_<arch> (preserved as-is)
      - Unversioned: fg_<label>_<arch> (injects os_type and os_version)
    - Rejects invalid prefixes (non-predefined groups without 'fg_' prefix)
    - Rejects invalid or missing architecture suffixes (must be x86_64 or aarch64)

    Args:
        group_name: OME group name candidate.
        os_type: Target OS type (e.g. 'rhel').
        os_version: Target OS version (e.g. '10_0' or '10.0').

    Returns:
        Tuple of (is_valid, resolved_group_name, error_reason).
    """
    if not group_name:
        return False, "", "Functional group name is empty"

    os_type = (os_type or "rhel").strip().lower()
    os_version = (os_version or "10_0").strip().replace(".", "_")

    # 1. Flexible functional group (mandatory 'fg_' prefix)
    if group_name.startswith(FLEXIBLE_ROLE_PREFIX):
        # Check if already versioned: fg_<label>_<os>_<version>_<arch>
        match_versioned = _FLEXIBLE_GROUP_VERSIONED_PATTERN.match(group_name)
        if match_versioned:
            return True, group_name, ""

        # Check if unversioned: fg_<label>_<arch>
        match_unversioned = _FLEXIBLE_GROUP_UNVERSIONED_PATTERN.match(group_name)
        if match_unversioned:
            arch = match_unversioned.group("arch")
            label = match_unversioned.group("label")
            resolved = f"fg_{label}_{os_type}_{os_version}_{arch}"
            return True, resolved, ""

        # Failed both patterns: inspect reason for failure
        tokens = group_name.split("_")
        last_token = tokens[-1].lower() if tokens else ""
        if last_token in KNOWN_OTHER_ARCHS:
            return (
                False,
                "",
                f"Unsupported architecture suffix '{tokens[-1]}' in flexible group '{group_name}'; "
                f"must be one of {list(SUPPORTED_ARCHITECTURES)}",
            )
        return (
            False,
            "",
            f"Flexible group '{group_name}' is missing required architecture suffix; "
            f"must end with '_x86_64' or '_aarch64'",
        )

    # 2. Predefined functional group
    if any(group_name.startswith(p) for p in PREDEFINED_ROLE_PREFIXES):
        match_pre_ver = _PREDEFINED_GROUP_VERSIONED_PATTERN.match(group_name)
        if match_pre_ver:
            return True, group_name, ""

        match_pre_unver = _PREDEFINED_GROUP_UNVERSIONED_PATTERN.match(group_name)
        if match_pre_unver:
            arch = match_pre_unver.group("arch")
            role = match_pre_unver.group("role")
            resolved = f"{role}_{os_type}_{os_version}_{arch}"
            return True, resolved, ""

        tokens = group_name.split("_")
        last_token = tokens[-1].lower() if tokens else ""
        if last_token in KNOWN_OTHER_ARCHS:
            return (
                False,
                "",
                f"Unsupported architecture suffix '{tokens[-1]}' "
                f"in predefined group '{group_name}'",
            )
        return (
            False,
            "",
            f"Predefined group '{group_name}' is missing required architecture suffix",
        )

    # 3. Not predefined and does not have fg_ prefix
    return (
        False,
        "",
        f"Group '{group_name}' is missing mandatory 'fg_' prefix for flexible functional groups",
    )


def _is_supported_functional_group(group_name: str) -> bool:
    """Check if an OME group name matches a supported Omnia role pattern.

    In Omnia 2.3, functional groups MUST follow:
    - Predefined role: <predefined_prefix>_<os>_<version>_<arch>
    - Flexible role: fg_<label>_<os>_<version>_<arch>

    Args:
        group_name: The functional group name to validate.

    Returns:
        True if the group name matches a valid versioned pattern, False otherwise.
    """
    if not group_name:
        return False
    is_valid, resolved, _ = resolve_functional_group(group_name)
    return is_valid and resolved == group_name


def extract_su_from_hostname(bmc_hostname: str) -> str:
    """
    Extract Scalable Unit (SU) identifier from iDRAC/BMC hostname.
    Supported formats:
      idrac-SUA99R999OU30C2  ->  SUA99
      SU1R2OU1C5             ->  SU1
      idrac-JCGT033          ->  '' (service tag pattern, not an SU hostname)
    The lookahead (?=R\\d+) ensures only genuine SU hostnames match;
    service-tag-only hostnames like idrac-JCGT033 are ignored.
    Returns empty string when no SU pattern is found; caller defaults to grp0.
    """
    if not bmc_hostname:
        return ""
    match = re.search(r'(SU[A-Z]?\d+)(?=R\d+)', bmc_hostname, re.IGNORECASE)
    if match:
        return match.group(1).upper()
    return ""


def calculate_admin_ip(admin_subnet: str, bmc_ip: str) -> str:
    """
    Derive admin IP from admin_subnet and BMC IP.
    First two octets come from admin_subnet, last two from bmc_ip.
    Example: admin_subnet=172.16.0.0, bmc_ip=172.16.0.250 -> 172.16.0.250

    Returns an empty string when the inputs are missing or when the
    derived address is not a valid IPv4 address.
    """
    if not admin_subnet or not bmc_ip:
        return ""

    subnet_octets = admin_subnet.split('.')
    bmc_octets = bmc_ip.split('.')
    if len(subnet_octets) != 4 or len(bmc_octets) != 4:
        return ""

    candidate = f"{subnet_octets[0]}.{subnet_octets[1]}.{bmc_octets[2]}.{bmc_octets[3]}"

    # Validate that the derived value is a well-formed IPv4 address.
    # This prevents shell metacharacters or malformed data from propagating
    # into downstream consumers (e.g. /etc/hosts generation).
    try:
        ipaddress.IPv4Address(candidate)
    except (ipaddress.AddressValueError, ValueError):
        return ""

    return candidate


def calculate_ib_ip(ib_subnet: str, bmc_ip: str) -> str:
    """
    Derive IB IP from ib_subnet and the last two octets of bmc_ip.
    Example: ib_subnet=192.168.2.0, bmc_ip=10.5.3.45 -> 192.168.3.45

    Returns an empty string when the inputs are missing or when the
    derived address is not a valid IPv4 address.
    """
    if not ib_subnet or not bmc_ip:
        return ""

    subnet_octets = ib_subnet.split('.')
    bmc_octets = bmc_ip.split('.')
    if len(subnet_octets) != 4 or len(bmc_octets) != 4:
        return ""

    candidate = f"{subnet_octets[0]}.{subnet_octets[1]}.{bmc_octets[2]}.{bmc_octets[3]}"

    try:
        ipaddress.IPv4Address(candidate)
    except (ipaddress.AddressValueError, ValueError):
        return ""

    return candidate


def derive_ipv6_from_bmc_ipv6(ipv6_subnet: str, bmc_ipv6: str, netmask_bits: str = "") -> str:
    """
    Derive an IPv6 address from a prefix and the last 16 bits of BMC_IPV6.

    Example: ipv6_subnet=fd00:10:43:2::, bmc_ipv6=fd00:10:43:1::12
    -> fd00:10:43:2::12

    Returns an empty string when an input is missing or invalid, or when
    netmask_bits is given and the result falls outside the prefix.
    """
    if not ipv6_subnet or not bmc_ipv6:
        return ""
    try:
        prefix_addr = ipaddress.IPv6Address(ipv6_subnet)
        host_part = int(ipaddress.IPv6Address(bmc_ipv6)) & 0xFFFF
        candidate = prefix_addr + host_part
        if netmask_bits:
            network = ipaddress.IPv6Network(f"{ipv6_subnet}/{netmask_bits}", strict=False)
            if candidate not in network:
                return ""
    except (ipaddress.AddressValueError, ipaddress.NetmaskValueError, ValueError):
        return ""
    return str(candidate)


def construct_xname(row_val, rack_val, uslot_val):
    """Construct an xname from physical location fields.

    The xname format is x{cabinet}c{chassis}s{slot}b{bmc}n{node}:
      - cabinet = 1000 + row
      - chassis = rack % 8
      - slot    = rack // 8
      - bmc     = uslot
      - node    = 0

    Valid ranges:
      - row:   0 - 8999   (cabinet becomes 1000 - 9999)
      - rack:  0 - 2047   (chassis 0-7, slot 0-255)
      - uslot: 0 - 255

    Returns the xname string, or empty string if inputs are invalid.
    """
    try:
        row = int(row_val)
        rack = int(rack_val)
        uslot = int(uslot_val)
    except (ValueError, TypeError):
        return ""

    if not (0 <= row <= 8999 and 0 <= rack <= 2047 and 0 <= uslot <= 255):
        return ""

    cabinet = 1000 + row
    chassis = rack % 8
    slot = rack // 8
    return f"x{cabinet}c{chassis}s{slot}b{uslot}n0"


def _extract_number(value: str):
    """Extract the first integer from a string, or return None.

    Handles OME location values like 'Aisle3' -> 3, 'Rack12' -> 12,
    or plain integers like '5' -> 5.
    """
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    match = re.search(r'\d+', s)
    if match:
        return int(match.group())
    return None


def generate_hostname(prefix: str, number: int, padding: int) -> str:
    """Generate hostname with zero-padded number."""
    return f"{prefix}{str(number).zfill(padding)}"


def _validate_bmc_ipv6(raw_addr: str) -> str:
    """Validate a BMC IPv6 address: accept global unicast or unique-local only.

    Returns the normalised address string, or empty string if invalid
    (link-local, loopback, multicast, malformed).

    Python's ``is_global`` misclassifies multicast as global and
    documentation-range (2001:db8::/32) as non-global, so we check the
    2000::/3 and fc00::/7 ranges explicitly.
    """
    if "%" in raw_addr:
        return ""
    try:
        addr = ipaddress.IPv6Address(raw_addr)
    except (ipaddress.AddressValueError, ValueError):
        return ""
    # Reject link-local, loopback, multicast, unspecified first.
    if addr.is_link_local or addr.is_loopback or addr.is_multicast or addr.is_unspecified:
        return ""
    # Accept global unicast (2000::/3) or unique-local (fc00::/7).
    _GLOBAL_UNICAST = ipaddress.IPv6Network("2000::/3")
    _UNIQUE_LOCAL = ipaddress.IPv6Network("fc00::/7")
    if addr in _GLOBAL_UNICAST or addr in _UNIQUE_LOCAL:
        return str(addr)
    return ""


def _derive_ipv6_fields(rows, is_dual_stack, ib_mode, admin_ipv6_subnet,
                        admin_netmask_bits, ib_ipv6_subnet, ib_netmask_bits):
    """Derive ADMIN_IPV6 and IB_IPV6 from BMC_IPV6 (FR-3.1, FR-3.1a).

    Both fields use the last 16 bits of BMC_IPV6 and are derived only in
    dual-stack admin mode, for rows that have a BMC_IPV6.  The IPv6 fields
    do not depend on BMC_IPV4, and ADMIN_IPV4 / IB_IPV4 do not depend on
    BMC_IPV6: each address family derives from its own BMC address.
    IB_IPV6 additionally needs an IB NIC and an IB mode of dual-stack or
    ipv6-only.
    """
    if not is_dual_stack:
        return
    for row in rows:
        if not row["BMC_IPV6"]:
            continue
        row["ADMIN_IPV6"] = derive_ipv6_from_bmc_ipv6(
            admin_ipv6_subnet, row["BMC_IPV6"], admin_netmask_bits,
        )
        if row["IB_NIC_NAME"] and ib_mode in ("dual-stack", "ipv6-only"):
            row["IB_IPV6"] = derive_ipv6_from_bmc_ipv6(
                ib_ipv6_subnet, row["BMC_IPV6"], ib_netmask_bits,
            )


def _resolve_admin_ipv6_collisions(rows, primary_oim_admin_ipv6,
                                   is_dual_stack, module):
    """Detect and clear ADMIN_IPV6 collisions; return derivation status dict.

    Status values per node (keyed by SERVICE_TAG):
    - "not requested": admin_addr_mode is ipv4-only
    - "skipped: missing BMC address": BMC_IPV4 or BMC_IPV6 is missing.  The
      row needs the operator's attention; every field that can still be
      derived from the address that is present is kept.
    - "skipped: outside admin prefix": the derived address could not be placed
    - "skipped: collision": two rows derived the same ADMIN_IPV6
    - "skipped: collision with OIM": equals primary_oim_admin_ipv6
    - "skipped: collision with IB_IPV6": equals some row's IB_IPV6
    - "derived"
    """
    status = {}

    if not is_dual_stack:
        for row in rows:
            status[row["SERVICE_TAG"]] = "not requested"
        return status

    # Collect all IB_IPV6 values for cross-collision check.
    ib_ipv6_set = {row["IB_IPV6"] for row in rows if row["IB_IPV6"]}

    # First pass: assign initial status.
    for row in rows:
        svc = row["SERVICE_TAG"]
        if not row["BMC_IPV4"] or not row["BMC_IPV6"]:
            status[svc] = "skipped: missing BMC address"
        elif not row["ADMIN_IPV6"]:
            status[svc] = "skipped: outside admin prefix"
        else:
            status[svc] = "derived"

    # Check OIM collision.
    if primary_oim_admin_ipv6:
        for row in rows:
            if row["ADMIN_IPV6"] and row["ADMIN_IPV6"] == primary_oim_admin_ipv6:
                svc = row["SERVICE_TAG"]
                module.warn(
                    f"ADMIN_IPV6 '{row['ADMIN_IPV6']}' for {svc} "
                    f"collides with primary_oim_admin_ipv6; clearing"
                )
                row["ADMIN_IPV6"] = ""
                status[svc] = "skipped: collision with OIM"

    # Check IB_IPV6 collision.
    for row in rows:
        if row["ADMIN_IPV6"] and row["ADMIN_IPV6"] in ib_ipv6_set:
            svc = row["SERVICE_TAG"]
            module.warn(
                f"ADMIN_IPV6 '{row['ADMIN_IPV6']}' for {svc} "
                f"collides with an IB_IPV6 value; clearing"
            )
            row["ADMIN_IPV6"] = ""
            status[svc] = "skipped: collision with IB_IPV6"

    # Check node-to-node collision (two rows produce the same ADMIN_IPV6).
    seen: dict[str, list[int]] = {}
    for idx, row in enumerate(rows):
        val = row["ADMIN_IPV6"]
        if val:
            seen.setdefault(val, []).append(idx)
    for val, indices in seen.items():
        if len(indices) > 1:
            tags = [rows[i]["SERVICE_TAG"] for i in indices]
            module.warn(
                f"ADMIN_IPV6 '{val}' collision among {tags}; clearing all"
            )
            for i in indices:
                rows[i]["ADMIN_IPV6"] = ""
                status[rows[i]["SERVICE_TAG"]] = "skipped: collision"

    return status


def _resolve_bmc_ipv6_duplicates(rows, module):
    """Clear duplicate BMC_IPV6 values across the file (FR-3.3).

    If two rows have the same BMC_IPV6, both are cleared and a warning
    is emitted.
    """
    seen: dict[str, list[int]] = {}
    for idx, row in enumerate(rows):
        val = row["BMC_IPV6"]
        if val:
            seen.setdefault(val, []).append(idx)
    for val, indices in seen.items():
        if len(indices) > 1:
            tags = [rows[i]["SERVICE_TAG"] for i in indices]
            module.warn(
                f"BMC_IPV6 '{val}' duplicate among {tags}; clearing all"
            )
            for i in indices:
                rows[i]["BMC_IPV6"] = ""


def main() -> None:
    """Main function for the Ansible module."""
    module_args = {
        "servers": {"type": "list", "required": True},
        "output_file": {"type": "str", "required": True},
        "functional_group": {"type": "str", "required": False, "default": DEFAULT_FUNCTIONAL_GROUP},
        "group_name": {"type": "str", "required": False, "default": "grp0"},
        "hostname_prefix": {"type": "str", "required": False, "default": "nid"},
        "hostname_start": {"type": "int", "required": False, "default": 1},
        "hostname_padding": {"type": "int", "required": False, "default": 3},
        "ib_subnet": {"type": "str", "required": False, "default": ""},
        "ipv6_subnet": {"type": "str", "required": False, "default": ""},
        "ib_ipv6_netmask_bits": {"type": "str", "required": False, "default": ""},
        "ib_addr_mode": {"type": "str", "required": False, "default": "ipv4-only"},
        "admin_subnet": {"type": "str", "required": False, "default": ""},
        "admin_addr_mode": {"type": "str", "required": False, "default": "ipv4-only"},
        "admin_ipv6_subnet": {"type": "str", "required": False, "default": ""},
        "admin_ipv6_netmask_bits": {"type": "str", "required": False, "default": ""},
        "primary_oim_admin_ipv6": {"type": "str", "required": False, "default": ""},
        "os_type": {"type": "str", "required": False, "default": "rhel"},
        "os_version": {"type": "str", "required": False, "default": "10_0"},
        "omit_invalid_groups": {"type": "bool", "required": False, "default": False},
        "discovery_mechanism": {"type": "str", "required": False, "default": "ome"},
    }

    module = AnsibleModule(
        argument_spec=module_args,
        supports_check_mode=True
    )

    servers = module.params['servers']
    output_file = module.params['output_file']
    functional_group = module.params['functional_group']
    group_name = module.params['group_name']
    hostname_prefix = module.params['hostname_prefix']
    hostname_start = module.params['hostname_start']
    hostname_padding = module.params['hostname_padding']
    ib_subnet = module.params['ib_subnet']
    ipv6_subnet = module.params['ipv6_subnet']
    admin_subnet = module.params['admin_subnet']
    os_type = module.params['os_type'] or "rhel"
    os_version = module.params['os_version'] or "10_0"
    omit_invalid_groups = module.params['omit_invalid_groups']
    discovery_mechanism = module.params['discovery_mechanism']
    admin_addr_mode = module.params['admin_addr_mode'] or "ipv4-only"
    admin_ipv6_subnet = module.params['admin_ipv6_subnet'] or ""
    primary_oim_admin_ipv6 = module.params['primary_oim_admin_ipv6'] or ""
    if primary_oim_admin_ipv6:
        # Compare in canonical form: the derived ADMIN_IPV6 values are canonical, so the same
        # address written with upper case or leading zeros must still collide with the OIM.
        try:
            primary_oim_admin_ipv6 = str(ipaddress.IPv6Address(primary_oim_admin_ipv6.strip()))
        except ValueError:
            pass  # kept as given; the network_spec validator reports an invalid address
    admin_ipv6_netmask_bits = module.params['admin_ipv6_netmask_bits'] or ""
    ib_ipv6_netmask_bits = module.params['ib_ipv6_netmask_bits'] or ""
    configured_ib_mode = module.params['ib_addr_mode'] or "ipv4-only"
    is_dual_stack = admin_addr_mode == "dual-stack"
    is_idrac = discovery_mechanism in IDRAC_MECHANISMS
    # IB_IPV6 is derived from BMC_IPV6, so an IB mode other than ipv4-only only
    # takes effect when the admin mode is dual-stack; otherwise IB addresses
    # are derived as ipv4-only.
    ib_mode = configured_ib_mode if is_dual_stack else "ipv4-only"
    if ib_mode != configured_ib_mode:
        module.warn(
            f"ib_addr_mode '{configured_ib_mode}' requires admin_addr_mode "
            f"'dual-stack'; IB_IPV6 is left empty and IB addresses are "
            f"derived as 'ipv4-only'."
        )

    # CSV headers matching the orchestrator's CANONICAL_HEADERS + trailing XNAME.
    # ADMIN_IPV6 and BMC_IPV6 are present in the canonical layout per FR-3.1
    # and FR-3.3 of ER-DISC-001.  ADMIN_IPV6 and IB_IPV6 are derived from
    # BMC_IPV6 in dual-stack mode (FR-3.1); the iDRAC mechanism collects
    # BMC_IPV6 from Redfish in dual-stack mode (FR-1.3).
    headers = [
        "FUNCTIONAL_GROUP_NAME",
        "GROUP_NAME",
        "SERVICE_TAG",
        "PARENT_SERVICE_TAG",
        "HOSTNAME",
        "ADMIN_MAC",
        "ADMIN_IPV4",
        "BMC_MAC",
        "BMC_IPV4",
        "IB_NIC_NAME",
        "IB_IPV4",
        "IB_IPV6",
        "ADMIN_IPV6",
        "BMC_IPV6",
        "XNAME"
    ]

    if module.check_mode:
        module.exit_json(
            changed=True,
            file_path=output_file,
            server_count=len(servers),
            rejected_servers=[],
            omitted_servers=[],
            pxe_mapping_rows=[],
            admin_ipv6_status={},
        )

    try:
        # Ensure output directory exists
        output_dir = os.path.dirname(output_file)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir, mode=0o755)

        # Generate PXE mapping rows
        rows = []
        rejected_servers = []
        omitted_servers = []
        for idx, server in enumerate(servers):
            hostname_num = hostname_start + idx
            hostname = generate_hostname(hostname_prefix, hostname_num, hostname_padding)
            bmc_ip = server.get('idrac_ip', '')
            bmc_hostname = server.get('idrac_hostname', '')
            ib_nic_name = server.get('ib_nic_name', '')
            admin_ip = calculate_admin_ip(admin_subnet, bmc_ip)
            ib_ipv4 = (
                calculate_ib_ip(ib_subnet, bmc_ip)
                if ib_nic_name and ib_mode != "ipv6-only" else ""
            )

            # Select the functional-group SOURCE field based on discovery mechanism.
            # Magellan reads a dedicated FUNCTIONAL_GROUP column from admin_inventory.csv;
            # OME uses the device's static group name.
            if is_idrac:
                server_group = server.get('functional_group', '').strip()
            else:
                server_group = server.get('group_name', '').strip()

            fallback_fg = functional_group or DEFAULT_FUNCTIONAL_GROUP

            # Validate/resolve using the flexible functional-group model shared with OME:
            # predefined roles (e.g. slurm_node_rhel_10_0_x86_64) and flexible 'fg_' groups
            # (fg_<label>_<os>_<ver>_<arch> or fg_<label>_<arch>), with OS identity
            # injected into unversioned groups from os_type/os_version.
            if server_group:
                is_valid, resolved_group, error_reason = resolve_functional_group(
                    server_group, os_type=os_type, os_version=os_version
                )
                if not is_valid:
                    svc_tag = server.get('service_tag', 'unknown')
                    module.warn(
                        f"Device {svc_tag}: functional group '{server_group}' "
                        f"is not a valid functional group ({error_reason}). "
                        f"Adding to default functional group: {fallback_fg}"
                    )
                    rejection_entry = {
                        "service_tag": svc_tag,
                        "group_name": server_group,
                        "reason": error_reason,
                    }
                    rejected_servers.append(rejection_entry)
                    if omit_invalid_groups:
                        omitted_servers.append(rejection_entry)
                        continue
                    resolved_functional_group = fallback_fg
                else:
                    resolved_functional_group = resolved_group
            else:
                resolved_functional_group = fallback_fg

            # Derive GROUP_NAME (Scalable Unit).
            if is_idrac:
                # Magellan provides GROUP_NAME directly from admin_inventory.csv.
                resolved_group_name = server.get('group_name', '').strip() or group_name
            else:
                # OME: derive SU from BMC hostname first, then from the OME group name,
                # then fall back to the module default (grp0).
                su_name = extract_su_from_hostname(bmc_hostname)
                if not su_name:
                    su_name = extract_su_from_hostname(server_group)
                resolved_group_name = su_name if su_name else group_name

            # Compute XNAME from physical location if available (both OME and Magellan).
            # OME provides aisle/rack/rackslot; Magellan provides row/rack/uslot.
            # _extract_number handles both string labels ("Aisle3") and plain ints.
            row_num = _extract_number(server.get('row', '') or server.get('aisle', ''))
            rack_num = _extract_number(server.get('rack', ''))
            uslot_num = _extract_number(server.get('uslot', '') or server.get('rackslot', ''))
            xname = ""
            if row_num is not None and rack_num is not None and uslot_num is not None:
                xname = construct_xname(row_num, rack_num, uslot_num)

            # FR-3.3: BMC_IPV6 is the address the selected source reports (OME or
            # OMRS console inventory, or the iDRAC Redfish EthernetInterfaces).
            # The iDRAC mechanism records it only in dual-stack mode; in
            # ipv4-only mode the column is present and empty.
            bmc_ipv6 = ""
            if not is_idrac or is_dual_stack:
                raw_bmc_ipv6 = (server.get('bmc_ipv6') or '').strip()
                if raw_bmc_ipv6:
                    bmc_ipv6 = _validate_bmc_ipv6(raw_bmc_ipv6)

            row = {
                "FUNCTIONAL_GROUP_NAME": _sanitize_csv_value(resolved_functional_group),
                "GROUP_NAME": _sanitize_csv_value(resolved_group_name),
                "SERVICE_TAG": _sanitize_csv_value(server.get('service_tag', '')),
                "PARENT_SERVICE_TAG": "",
                "HOSTNAME": _sanitize_csv_value(hostname),
                "ADMIN_MAC": _sanitize_csv_value(server.get('first_nic_mac', '')),
                "ADMIN_IPV4": _sanitize_csv_value(admin_ip),
                "BMC_MAC": _sanitize_csv_value(server.get('idrac_mac', '')),
                "BMC_IPV4": _sanitize_csv_value(bmc_ip),
                "IB_NIC_NAME": _sanitize_csv_value(ib_nic_name),
                "IB_IPV4": _sanitize_csv_value(ib_ipv4),
                "IB_IPV6": "",
                "ADMIN_IPV6": "",
                "BMC_IPV6": _sanitize_csv_value(bmc_ipv6),
                "XNAME": _sanitize_csv_value(xname)
            }
            rows.append(row)

        # FR-3.3 post-pass: detect BMC_IPV6 duplicates across the file.
        _resolve_bmc_ipv6_duplicates(rows, module)

        # FR-3.1 / FR-3.1a: derive ADMIN_IPV6 and IB_IPV6 from BMC_IPV6.
        _derive_ipv6_fields(
            rows, is_dual_stack, ib_mode, admin_ipv6_subnet,
            admin_ipv6_netmask_bits, ipv6_subnet, ib_ipv6_netmask_bits,
        )

        # FR-3.1 post-pass: detect ADMIN_IPV6 collisions and record
        # derivation status per service tag.
        admin_ipv6_status = _resolve_admin_ipv6_collisions(
            rows, primary_oim_admin_ipv6, is_dual_stack, module,
        )

        # Build SU -> service_kube_node service tag map
        su_kube_node_map = {}
        for row in rows:
            if row["FUNCTIONAL_GROUP_NAME"].startswith(PARENT_TAG_SOURCE_PREFIX):
                su = row["GROUP_NAME"]
                if su and su not in su_kube_node_map:
                    su_kube_node_map[su] = row["SERVICE_TAG"]

        # Assign PARENT_SERVICE_TAG only to slurm_node roles,
        # using a service_kube_node service tag from the same GROUP_NAME
        for row in rows:
            if not any(
                row["FUNCTIONAL_GROUP_NAME"].startswith(p)
                for p in CHILD_ROLE_PREFIXES
            ):
                continue
            su = row["GROUP_NAME"]
            if su in su_kube_node_map:
                row["PARENT_SERVICE_TAG"] = su_kube_node_map[su]

        # Reject duplicate location-based XNAMEs naming the row (FR-6.1, AC-006).
        # Only non-empty XNAMEs are checked; rows without location data have
        # an empty XNAME and receive a sequential fallback in Orchestrator.
        seen_xnames: dict[str, int] = {}
        duplicate_errors: list[str] = []
        for idx, row in enumerate(rows, start=1):
            xname = row.get("XNAME", "")
            if not xname:
                continue
            if xname in seen_xnames:
                duplicate_errors.append(
                    f"Row {idx} (SERVICE_TAG={row['SERVICE_TAG']}): "
                    f"XNAME '{xname}' duplicates row {seen_xnames[xname]}"
                )
            else:
                seen_xnames[xname] = idx

        if duplicate_errors:
            module.fail_json(
                msg="Duplicate XNAME values in PXE mapping file — "
                    "two or more servers share the same physical location "
                    "(row/rack/slot):\n" + "\n".join(duplicate_errors)
            )

        # Write CSV file with secure permissions (0640: owner rw, group r, no other).
        # The file contains sensitive node inventory data (MAC addresses, BMC IPs,
        # IB addresses, service tags) and must not be world-readable.
        # Use fchmod after open so the mode is enforced even when the file
        # already exists (O_CREAT mode is only applied on creation).
        fd = os.open(output_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
        try:
            os.fchmod(fd, 0o640)
        except Exception:
            os.close(fd)
            raise
        with os.fdopen(fd, 'w', newline='') as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=headers)
            writer.writeheader()
            writer.writerows(rows)

        module.exit_json(
            changed=True,
            file_path=output_file,
            server_count=len(rows),
            rejected_servers=rejected_servers,
            omitted_servers=omitted_servers,
            pxe_mapping_rows=rows,
            admin_ipv6_status=admin_ipv6_status,
            msg=f"Successfully generated PXE mapping file with {len(rows)} servers"
        )

    except Exception as e:  # pylint: disable=broad-except
        module.fail_json(msg=f"Error generating PXE mapping file: {str(e)}")


if __name__ == '__main__':
    main()
