# Copyright 2025 Dell Inc. or its subsidiaries. All Rights Reserved.
#
#  Licensed under the Apache License, Version 2.0 (the "License");
#  you may not use this file except in compliance with the License.
#  You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.

# pylint: disable=import-error,no-name-in-module,line-too-long

#!/usr/bin/python
"""Ansible module to validate BMC group data from CSV."""

DOCUMENTATION = r'''
---
module: validate_bmc_group_data
short_description: Validate BMC group data CSV structure and content
version_added: "2.3.0"
description:
  - Validates BMC group data entries parsed from a CSV file.
  - Checks that headers match the expected columns (C(BMC_IP),
    C(GROUP_NAME), C(PARENT)), all IP addresses are well-formed,
    and external IPs (not in omniadb) do not have PARENT or GROUP_NAME set.
  - C(BMC_IPV4) is accepted in place of C(BMC_IP), and an optional
    C(BMC_IPV6) column may carry the iDRAC IPv6 address. Rows with only an
    IPv6 address are mapped by that address.
  - Returns a structured dictionary mapping parent service tags to
    their child BMC IPs, plus a C(MGMT_node) key for standalone entries.
options:
  nodes_bmc_ips:
    description: List of known BMC IPs from the Omnia database.
    type: list
    elements: str
    required: true
  bmc_group_data:
    description: >
      Raw CSV lines (including header) from the BMC group data file.
    type: list
    elements: str
    required: true
  bmc_group_data_headers:
    description: Expected header columns as a list of strings.
    type: list
    elements: str
    required: true
  bmc_group_data_file:
    description: Path to the BMC group data file (used in error messages).
    type: str
    required: false
author:
  - Dell Technologies (@dell)
'''

EXAMPLES = r'''
- name: Validate BMC group data
  omnia.telemetry.validate_bmc_group_data:
    nodes_bmc_ips: "{{ nodes_bmc_ips }}"
    bmc_group_data: "{{ bmc_csv_lines }}"
    bmc_group_data_headers:
      - BMC_IP
      - GROUP_NAME
      - PARENT
    bmc_group_data_file: "{{ bmc_group_data_path }}"
  register: validation_result

- name: Display validated BMC IP mapping
  ansible.builtin.debug:
    var: validation_result.bmc_ips
'''

RETURN = r'''
changed:
  description: Always false (validation-only module).
  type: bool
  returned: always
  sample: false
bmc_dict_list:
  description: List of parsed BMC entries as dictionaries.
  type: list
  elements: dict
  returned: success
  sample:
    - BMC_IP: "192.168.1.10"
      GROUP_NAME: "group1"
      PARENT: "SVC-TAG-001"
bmc_ips:
  description: >
    Dictionary mapping parent service tags to lists of child BMC IPs,
    plus a C(MGMT_node) key for entries without a parent.
  type: dict
  returned: success
  sample:
    SVC-TAG-001: ["192.168.1.10"]
    MGMT_node: ["192.168.1.20"]
msg:
  description: Validation status message.
  type: str
  returned: always
'''

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.bmc_address import (
    BMC_IPV4_COLUMNS,
    BMC_IPV6_COLUMN,
    canonical_ipv4,
    canonical_ipv6,
)

# Columns that may appear in addition to the expected headers.
OPTIONAL_COLUMNS = {BMC_IPV6_COLUMN, *BMC_IPV4_COLUMNS}


def is_valid_ip(ip) -> bool:
    """
    This function checks if the given IPv4 address is valid.
    Parameters:
        ip (str): IP address to be validated.
    Returns:
        bool: True if IP address is valid, False otherwise.
    """
    return canonical_ipv4(ip) is not None


def headers_match(headers, expected_headers) -> bool:
    """
    Return True when every expected header is present (BMC_IP may be given as
    BMC_IPV4) and the only additional columns are BMC_IPV4/BMC_IP/BMC_IPV6.
    """
    present = set(headers)
    for expected in expected_headers:
        accepted = set(BMC_IPV4_COLUMNS) if expected in BMC_IPV4_COLUMNS else {expected}
        if not accepted & present:
            return False
    return not present - set(expected_headers) - OPTIONAL_COLUMNS

def validate_bmc_group_data(bmc_group_data, bmc_group_data_headers, bmc_group_data_file, nodes_bmc_ips) -> dict:
    """
    Validates BMC group data and returns the result along with the list of BMC IPs.

    Parameters:
        bmc_group_data (list): List of BMC group data entries.
        bmc_group_data_headers (list): List of expected headers in BMC group data.
        bmc_group_data_file (str): The file containing BMC group data.

    Returns:
        dict: A dictionary containing the validation result, list of BMC IPs and other relevant information.
    """
    invalid_bmc_group_data_file_msg = f"Invalid BMC group data file {bmc_group_data_file}. Please execute discovery_provision.yml to Generate valid BMC data file."
    if not bmc_group_data:
        raise ValueError("BMC group data is empty")
    headers = [header.strip() for header in bmc_group_data[0].split(',')]

    if not headers_match(headers, bmc_group_data_headers):
        raise ValueError(f"Failed. Invalid headers in BMC group data file. Expected: {bmc_group_data_headers}, Found: {headers}. {invalid_bmc_group_data_file_msg}")
    bmc_dict_list = []
    invalid_ip = []
    external_ip = []

    if not bmc_group_data[1:]:
        raise ValueError(f"Failed. No BMC entries found in BMC group data file {bmc_group_data_file}")

    for line in bmc_group_data[1:]:
        values = [value.strip() for value in line.split(',')]
        entry = dict(zip(headers, values))
        ipv4 = next((entry[column] for column in BMC_IPV4_COLUMNS if entry.get(column)), '')
        ipv6_raw = entry.get(BMC_IPV6_COLUMN, '')
        ipv6 = canonical_ipv6(ipv6_raw) if ipv6_raw else ''
        if ipv4 and not is_valid_ip(ipv4):
            invalid_ip.append(ipv4)
        if ipv6_raw and not ipv6:
            invalid_ip.append(ipv6_raw)
        if not ipv4 and not ipv6_raw:
            invalid_ip.append(ipv4)
        ip = ipv4 or ipv6 or ipv6_raw
        if ip not in nodes_bmc_ips and (not ipv6 or ipv6 not in nodes_bmc_ips):
            if entry.get('PARENT') or entry.get('GROUP_NAME'):
                external_ip.append(ip)
        entry['_address'] = ip
        bmc_dict_list.append(entry)

    if invalid_ip:
        raise ValueError(f"Failed. Invalid BMC_IP: {invalid_ip} found in {bmc_group_data_file}")

    if external_ip:
        raise ValueError(f"Failed. BMC_IP not found in omniadb: {external_ip}. For EXTERNAL IPs, 'PARENT' and 'GROUP_NAME' should not be set in {bmc_group_data_file}")

    result = {
        "changed": False,
        "bmc_dict_list": bmc_dict_list,
        "bmc_ips": {},
        "msg": ""
    }

    sn_bmc_ips = {}
    for entry in bmc_dict_list:
        parent = entry.get('PARENT')
        if parent:
            sn_bmc_ips.setdefault(parent, []).append(entry['_address'])

    mgmt_bmc_ips = [entry['_address'] for entry in bmc_dict_list if not entry.get('PARENT')]
    result['bmc_ips'] = {**sn_bmc_ips, 'MGMT_node': mgmt_bmc_ips}
    for entry in bmc_dict_list:
        del entry['_address']


    return result


def main() -> None:
    """
    Main function for the Ansible module.
    """
    module_args = {
        "nodes_bmc_ips": {"type": "list", "elements": "str", "required": True},
        "bmc_group_data": {"type": "list", "elements": "str", "required": True},
        "bmc_group_data_headers": {"type": "list", "elements": "str", "required": True},
        "bmc_group_data_file": {"type": "str", "required": False}
    }

    module = AnsibleModule(
        argument_spec=module_args,
        supports_check_mode=True
    )
    nodes_bmc_ips = module.params['nodes_bmc_ips']
    bmc_group_data = module.params['bmc_group_data']
    bmc_group_data_headers = module.params['bmc_group_data_headers']
    bmc_group_data_file = module.params['bmc_group_data_file']
    try:
        result = validate_bmc_group_data(bmc_group_data, bmc_group_data_headers, bmc_group_data_file, nodes_bmc_ips)
        module.exit_json(**result)
    except ValueError as e:
        module.fail_json(msg=f"BMC Group Data Validation failed: {str(e)}")

if __name__ == '__main__':
    main()
