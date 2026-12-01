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


def _sanitize_csv_value(value: str) -> str:
    """Prefix CSV values that could trigger formula injection in Excel.
    
    Excel interprets cells starting with =, +, -, @, tab, or carriage return
    as formulas. Prefixing with a single quote forces Excel to treat the cell
    as text, preventing formula injection.
    """
    if not value:
        return value
    if value[0] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + value
    return value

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
        description: InfiniBand IPv6 subnet (e.g. fd00:1b::) used to derive IB_IPV6 from BMC IP last two octets
        required: false
        type: str
        default: ""
    admin_subnet:
        description: Admin network subnet (e.g. 172.16.0.0) - first two octets combined with last two octets of iDRAC IP to derive ADMIN_IP
        required: false
        type: str
        default: ""
    discovery_mechanism:
        description: Discovery mechanism (ome or magellan). Controls how FUNCTIONAL_GROUP_NAME and GROUP_NAME are resolved.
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
'''


DEFAULT_FUNCTIONAL_GROUP = "slurm_node_rhel_10_0_aarch64"
PARENT_TAG_SOURCE_PREFIX = "service_kube_node_"

# Supported architectures in functional group names
SUPPORTED_ARCHITECTURES = ("x86_64", "aarch64")

# Pattern to detect architecture suffix (e.g. _x86_64 or _aarch64)
_ARCH_PATTERN = re.compile(r"_(?P<arch>x86_64|aarch64)$")

# Functional group pattern (Omnia 2.3):
# <any_prefix>_rhel_<major>_<minor>_<arch>
#
# This is the MANDATORY format for all functional groups in Omnia 2.3.
# - The prefix can be ANY string (e.g., slurm_node, os, sujal, custom_group)
# - The OS MUST be "rhel"
# - The OS version (major_minor) is REQUIRED
# - The architecture (x86_64 or aarch64) is REQUIRED
#
# Valid examples:
#   slurm_control_node_rhel_10_2_x86_64   OK
#   slurm_node_rhel_10_2_x86_64           OK
#   os_rhel_10_2_x86_64                   OK
#   sujal_rhel_10_0_x86_64                OK  (custom prefix allowed)
#   my_custom_group_rhel_9_4_aarch64      OK  (any prefix allowed)
#
# Invalid examples:
#   slurm_node_rocky_9_4_aarch64          INVALID (only rhel supported)
#   slurm_node_x86_64                     INVALID (missing _rhel_<version>_)
#   slurm_node                            INVALID (missing _rhel_<version>_<arch>)
#
# Pattern regex: ^.+_rhel_\d+_\d+_(x86_64|aarch64)$
_FUNCTIONAL_GROUP_PATTERN = re.compile(
    r'^(.+)_rhel_(\d+)_(\d+)_(x86_64|aarch64)$'
)

# Roles that receive PARENT_SERVICE_TAG (set to a service_kube_node
# service tag from the same Scalable Unit).
# Note: In Omnia 2.3, PARENT_SERVICE_TAG is optional for all groups.
CHILD_ROLE_PREFIXES = ("slurm_node_",)


def _is_supported_functional_group(group_name: str) -> bool:
    """Check if an OME group name matches a supported Omnia role pattern.

    In Omnia 2.3, functional groups MUST follow the pattern:
        <any_prefix>_rhel_<major>_<minor>_<arch>

    The prefix can be ANY string. The mandatory suffix is:
        _rhel_<major>_<minor>_(x86_64|aarch64)

    Valid examples:
        slurm_node_rhel_10_2_x86_64       OK
        os_rhel_10_2_x86_64               OK
        sujal_rhel_10_0_x86_64            OK (custom prefix)
        my_custom_group_rhel_9_4_aarch64  OK (any prefix)

    Invalid examples:
        slurm_node_x86_64                 INVALID (missing _rhel_<version>_)
        slurm_node_rocky_9_4_aarch64      INVALID (only rhel supported)

    Args:
        group_name: The functional group name to validate.

    Returns:
        True if the group name matches the pattern, False otherwise.
    """
    if not group_name:
        return False
    return bool(_FUNCTIONAL_GROUP_PATTERN.match(group_name))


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


def calculate_ib_ipv6(ipv6_subnet: str, bmc_ip: str) -> str:
    """
    Derive IB IPv6 from ipv6_subnet and the last two octets of bmc_ip.
    Example: ipv6_subnet=fd00:1b::, bmc_ip=10.5.3.45 -> fd00:1b::3:2d

    The host portion is formed by combining the third BMC octet as the
    penultimate 16-bit group and the fourth octet as the last group,
    then adding to the prefix address.

    Returns an empty string when the inputs are missing or when the
    derived address is not a valid IPv6 address.
    """
    if not ipv6_subnet or not bmc_ip:
        return ""

    bmc_octets = bmc_ip.split('.')
    if len(bmc_octets) != 4:
        return ""

    try:
        prefix_addr = ipaddress.IPv6Address(ipv6_subnet)
    except (ipaddress.AddressValueError, ValueError):
        return ""

    try:
        host_part = int(bmc_octets[2]) * 256 + int(bmc_octets[3])
        candidate = prefix_addr + host_part
        return str(candidate)
    except (ValueError, ipaddress.AddressValueError):
        return ""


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
        "admin_subnet": {"type": "str", "required": False, "default": ""},
        "discovery_mechanism": {"type": "str", "required": False, "default": "ome"},
    }

    module = AnsibleModule(
        argument_spec=module_args,
        supports_check_mode=True
    )

    servers = module.params['servers']
    output_file = module.params['output_file']
    group_name = module.params['group_name']
    hostname_prefix = module.params['hostname_prefix']
    hostname_start = module.params['hostname_start']
    hostname_padding = module.params['hostname_padding']
    ib_subnet = module.params['ib_subnet']
    ipv6_subnet = module.params['ipv6_subnet']
    admin_subnet = module.params['admin_subnet']
    discovery_mechanism = module.params['discovery_mechanism']

    # CSV headers as specified
    headers = [
        "FUNCTIONAL_GROUP_NAME",
        "GROUP_NAME",
        "SERVICE_TAG",
        "PARENT_SERVICE_TAG",
        "HOSTNAME",
        "ADMIN_MAC",
        "ADMIN_IP",
        "BMC_MAC",
        "BMC_IP",
        "IB_NIC_NAME",
        "IB_IPV4",
        "IB_IPV6",
        "XNAME"
    ]

    if module.check_mode:
        module.exit_json(changed=True, file_path=output_file, server_count=len(servers))

    try:
        # Ensure output directory exists
        output_dir = os.path.dirname(output_file)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir, mode=0o755)

        # Generate PXE mapping rows
        rows = []
        for idx, server in enumerate(servers):
            hostname_num = hostname_start + idx
            hostname = generate_hostname(hostname_prefix, hostname_num, hostname_padding)
            bmc_ip = server.get('idrac_ip', '')
            bmc_hostname = server.get('idrac_hostname', '')
            ib_nic_name = server.get('ib_nic_name', '')
            admin_ip = calculate_admin_ip(admin_subnet, bmc_ip)
            ib_ipv4 = calculate_ib_ip(ib_subnet, bmc_ip) if ib_nic_name else ""
            ib_ipv6 = calculate_ib_ipv6(ipv6_subnet, bmc_ip) if ib_nic_name else ""

            if discovery_mechanism == "magellan":
                # Magellan: functional_group and group_name are separate fields from admin_inventory.csv
                resolved_functional_group = server.get('functional_group', '').strip()
                if resolved_functional_group and not _is_supported_functional_group(resolved_functional_group):
                    svc_tag = server.get('service_tag', 'unknown')
                    module.warn(
                        f"Device {svc_tag}: functional group '{resolved_functional_group}' "
                        f"is not a valid Omnia 2.3 functional group. "
                        f"Required pattern: <prefix>_rhel_<major>_<minor>_(x86_64|aarch64). "
                        f"Adding to default functional group: {DEFAULT_FUNCTIONAL_GROUP}"
                    )
                    resolved_functional_group = DEFAULT_FUNCTIONAL_GROUP
                elif not resolved_functional_group:
                    resolved_functional_group = DEFAULT_FUNCTIONAL_GROUP
                resolved_group_name = server.get('group_name', '').strip() or group_name
            else:
                # OME: group_name IS the functional group (OME static group)
                server_group = server.get('group_name', '').strip()
                if server_group and not _is_supported_functional_group(server_group):
                    svc_tag = server.get('service_tag', 'unknown')
                    module.warn(
                        f"Device {svc_tag}: OME static group '{server_group}' "
                        f"is not a valid Omnia 2.3 functional group. "
                        f"Required pattern: <prefix>_rhel_<major>_<minor>_(x86_64|aarch64). "
                        f"Adding to default functional group: {DEFAULT_FUNCTIONAL_GROUP}"
                    )
                    server_group = ""
                resolved_functional_group = server_group if server_group else DEFAULT_FUNCTIONAL_GROUP
                su_name = extract_su_from_hostname(bmc_hostname)
                if not su_name:
                    su_name = extract_su_from_hostname(server_group)
                resolved_group_name = su_name if su_name else group_name

            # Compute XNAME from physical location if available.
            # OME provides aisle/rack/rackslot; Magellan provides row/rack/uslot.
            # _extract_number handles both string labels ("Aisle3") and plain ints.
            row_num = _extract_number(server.get('row', '') or server.get('aisle', ''))
            rack_num = _extract_number(server.get('rack', ''))
            uslot_num = _extract_number(server.get('uslot', '') or server.get('rackslot', ''))
            xname = ""
            if row_num is not None and rack_num is not None and uslot_num is not None:
                xname = construct_xname(row_num, rack_num, uslot_num)

            row = {
                "FUNCTIONAL_GROUP_NAME": _sanitize_csv_value(resolved_functional_group),
                "GROUP_NAME": _sanitize_csv_value(resolved_group_name),
                "SERVICE_TAG": _sanitize_csv_value(server.get('service_tag', '')),
                "PARENT_SERVICE_TAG": "",
                "HOSTNAME": _sanitize_csv_value(hostname),
                "ADMIN_MAC": _sanitize_csv_value(server.get('first_nic_mac', '')),
                "ADMIN_IP": _sanitize_csv_value(admin_ip),
                "BMC_MAC": _sanitize_csv_value(server.get('idrac_mac', '')),
                "BMC_IP": _sanitize_csv_value(bmc_ip),
                "IB_NIC_NAME": _sanitize_csv_value(ib_nic_name),
                "IB_IPV4": _sanitize_csv_value(ib_ipv4),
                "IB_IPV6": _sanitize_csv_value(ib_ipv6),
                "XNAME": _sanitize_csv_value(xname)
            }
            rows.append(row)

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
            msg=f"Successfully generated PXE mapping file with {len(rows)} servers"
        )

    except Exception as e:  # pylint: disable=broad-except
        module.fail_json(msg=f"Error generating PXE mapping file: {str(e)}")


if __name__ == '__main__':
    main()
