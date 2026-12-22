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

"""Ansible module to generate BMC discovery report from discovered server inventory.

FR-3.2 (ER-DISC-001): The report shows ADMIN_IP, ADMIN_IPV6, BMC_IPV6 and
a derivation status per node when PXE mapping data is provided.
"""

import csv
import os
from typing import Any, Dict, List, Tuple
from ansible.module_utils.basic import AnsibleModule

DOCUMENTATION = r'''
---
module: generate_discovery_report
short_description: Generate BMC discovery report from server inventory
description:
    - This module generates a BMC discovery report CSV file from discovered
      server inventory data collected from OME.
    - The report includes service tag, BMC details, ethernet NIC details,
      InfiniBand NIC details with link statuses, and (when provided)
      ADMIN_IP, ADMIN_IPV6, BMC_IPV6 and ADMIN_IPV6 derivation status.
options:
    servers:
        description: List of server dictionaries with inventory details
        required: true
        type: list
    output_file:
        description: Path to the output discovery report CSV file
        required: true
        type: str
    pxe_mapping_rows:
        description: >
            Optional list of PXE mapping row dicts (from generate_pxe_mapping).
            When provided, ADMIN_IP, ADMIN_IPV6 and BMC_IPV6 are added to
            the report by matching SERVICE_TAG.
        required: false
        type: list
        default: []
    admin_ipv6_status:
        description: >
            Optional dict mapping SERVICE_TAG to ADMIN_IPV6 derivation status
            (derived, not requested, skipped: collision, etc.).
        required: false
        type: dict
        default: {}
'''

EXAMPLES = r'''
- name: Generate BMC discovery report
  generate_discovery_report:
    servers: "{{ discovered_servers }}"
    output_file: "/opt/omnia/discovery/bmc_discovery_report_20260601T120000.csv"

- name: Generate BMC discovery report with PXE mapping data (FR-3.2)
  generate_discovery_report:
    servers: "{{ discovered_servers }}"
    output_file: "{{ discovery_report_output_file }}"
    pxe_mapping_rows: "{{ pxe_mapping_result.pxe_mapping_rows | default([]) }}"
    admin_ipv6_status: "{{ pxe_mapping_result.admin_ipv6_status | default({}) }}"
'''

RETURN = r'''
report_file:
    description: Path to the generated report file
    type: str
    returned: success
server_count:
    description: Number of servers written to the report
    type: int
    returned: success
'''

# CSV headers for the discovery report (FR-3.2: includes IPv6 columns)
REPORT_HEADERS = [
    "SERVICE_TAG",
    "BMC_MAC",
    "BMC_IPV4",
    "BMC_NIC_STATUS",
    "ETHERNET_NIC_MAC",
    "ETHERNET_NIC_LINK_STATUS",
    "IB_NIC_NAME",
    "IB_NIC_LINK_STATUS",
    "ADMIN_IPV4",
    "ADMIN_IPV6",
    "BMC_IPV6",
    "ADMIN_IPV6_STATUS",
]


def generate_report(
    servers: List[Dict[str, Any]],
    output_file: str,
    pxe_mapping_rows: List[Dict[str, str]] = None,
    admin_ipv6_status: Dict[str, str] = None,
) -> Tuple[str, int]:
    """Generate the BMC discovery report CSV file.

    Args:
        servers: List of server dictionaries from OME inventory.
        output_file: Path to the output CSV file.
        pxe_mapping_rows: Optional PXE mapping rows keyed by SERVICE_TAG.
        admin_ipv6_status: Optional derivation status per SERVICE_TAG.

    Returns:
        Tuple of (report_file_path, server_count).
    """
    # Build a lookup from SERVICE_TAG -> PXE mapping row for O(1) access.
    pxe_lookup: Dict[str, Dict[str, str]] = {}
    if pxe_mapping_rows:
        for pxe_row in pxe_mapping_rows:
            svc = pxe_row.get("SERVICE_TAG", "")
            if svc:
                pxe_lookup[svc] = pxe_row
    status_lookup = admin_ipv6_status or {}

    output_dir = os.path.dirname(output_file)
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    server_count = 0
    with open(output_file, 'w', newline='', encoding='utf-8') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(REPORT_HEADERS)

        for server in servers:
            svc_tag = server.get('service_tag', '')
            pxe_row = pxe_lookup.get(svc_tag, {})
            row = [
                svc_tag,
                server.get('idrac_mac', ''),
                server.get('idrac_ip', ''),
                server.get('idrac_link_status', ''),
                server.get('first_nic_mac', ''),
                server.get('first_nic_link_status', ''),
                server.get('ib_nic_name', ''),
                server.get('ib_nic_link_status', ''),
                pxe_row.get('ADMIN_IPV4', ''),
                pxe_row.get('ADMIN_IPV6', ''),
                pxe_row.get('BMC_IPV6', ''),
                status_lookup.get(svc_tag, ''),
            ]
            writer.writerow(row)
            server_count += 1

    return output_file, server_count


def main() -> None:
    """Main function for the Ansible module."""
    module = AnsibleModule(
        argument_spec=dict(
            servers=dict(type='list', required=True),
            output_file=dict(type='str', required=True),
            pxe_mapping_rows=dict(type='list', required=False, default=[]),
            admin_ipv6_status=dict(type='dict', required=False, default={}),
        ),
        supports_check_mode=False
    )

    servers = module.params['servers']
    output_file = module.params['output_file']
    pxe_mapping_rows = module.params['pxe_mapping_rows'] or []
    admin_ipv6_status = module.params['admin_ipv6_status'] or {}

    try:
        report_file, server_count = generate_report(
            servers, output_file, pxe_mapping_rows, admin_ipv6_status,
        )
        module.exit_json(
            changed=True,
            report_file=report_file,
            server_count=server_count,
            msg="Discovery report generated with {} servers".format(server_count)
        )
    except Exception as e:
        module.fail_json(
            msg="Failed to generate discovery report: {}".format(str(e))
        )


if __name__ == '__main__':
    main()
