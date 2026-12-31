# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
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

#!/usr/bin/python
"""Ansible module to parse bmc_group_data.csv and select one address per BMC."""

import os
from ansible.module_utils.basic import AnsibleModule
# pylint: disable=import-error,no-name-in-module
from ansible.module_utils.bmc_address import (
    BMC_IPV6_COLUMN,
    parse_bmc_entries,
    parent_tags_from_text,
    select_bmc_addresses,
)
# pylint: enable=import-error,no-name-in-module

DOCUMENTATION = r'''
---
module: parse_bmc_group_data
short_description: Parse the BMC inventory CSV and select IPv6 or IPv4 per BMC
version_added: "2.3.0"
description:
  - Parses C(bmc_group_data.csv) by header. The IPv4 column is C(BMC_IPV4)
    or the legacy C(BMC_IP); C(GROUP_NAME) and C(PARENT) are required; an
    optional C(BMC_IPV6) column carries the iDRAC IPv6 address. Unknown extra
    columns, blank lines and C(#) comment lines are ignored.
  - Validates and canonicalises addresses. The module fails before any
    selection when a value is invalid. The message names the line, the
    column, the value and the check that failed, and C(invalid_entries) lists
    the same details.
  - Selects one address per BMC. IPv6 is used only when C(evaluate_ipv6) and
    C(cluster_ipv6_capable) are true, the address is listed in
    C(ipv6_reachable) and it is not listed in C(ipv6_validation_failed);
    otherwise the IPv4 address is used.
  - The selection decides the single address that is stored for the BMC in
    the iDRAC telemetry database, so a BMC never has an IPv4 and an IPv6
    record at the same time.
options:
  csv_path:
    description: Absolute path to the BMC group data CSV file.
    type: path
    required: true
  evaluate_ipv6:
    description: Whether IPv6 selection has been evaluated for this run.
    type: bool
    default: false
  cluster_ipv6_capable:
    description: Whether the service cluster has IPv6 pod networking.
    type: bool
    default: false
  ipv6_reachable:
    description: IPv6 BMC addresses proved reachable from the pod network.
    type: list
    elements: str
    default: []
  ipv6_validation_failed:
    description:
      - IPv6 BMC addresses whose authenticated validation failed while the
        IPv4 address of the same BMC passed. These BMCs use IPv4 with reason
        C(ipv6_validation_failed).
    type: list
    elements: str
    default: []
author:
  - Dell Technologies (@dell)
'''

EXAMPLES = r'''
- name: Parse BMC inventory (IPv4 selection, used for the pod layout)
  parse_bmc_group_data:
    csv_path: "{{ bmc_group_data_filename }}"
  register: bmc_group_data_parsed
  delegate_to: localhost

- name: Select IPv6 first with IPv4 fallback
  parse_bmc_group_data:
    csv_path: "{{ bmc_group_data_filename }}"
    evaluate_ipv6: true
    cluster_ipv6_capable: "{{ idrac_cluster_ipv6_capable }}"
    ipv6_reachable: "{{ idrac_ipv6_reachable }}"
  register: bmc_address_selection
  delegate_to: localhost

- name: Reselect after IPv6 validation failed for some BMCs
  parse_bmc_group_data:
    csv_path: "{{ bmc_group_data_filename }}"
    evaluate_ipv6: true
    cluster_ipv6_capable: "{{ idrac_cluster_ipv6_capable }}"
    ipv6_reachable: "{{ idrac_ipv6_reachable }}"
    ipv6_validation_failed: "{{ idrac_ipv6_validation_failed }}"
  register: bmc_address_selection
  delegate_to: localhost
'''

RETURN = r'''
bmc_ips_dict:
  description: Selected BMC addresses keyed by PARENT, plus C(MGMT_node) for entries without a parent.
  type: dict
  returned: always
  sample: {"MGMT_node": ["10.42.1.11"], "ABCDEF": ["2001:db8::12"]}
parent_tags:
  description: Sorted unique PARENT values of rows that carry any address (drives the pod layout).
  type: list
  elements: str
  returned: always
ipv6_candidates:
  description: Valid IPv6 BMC addresses found in the file, in file order.
  type: list
  elements: str
  returned: always
address_selection:
  description: Per-BMC selection with ipv4, ipv6, selected, family, reason, group_name and parent.
  type: list
  elements: dict
  returned: always
unselected:
  description: Selection entries for which no address could be used.
  type: list
  elements: dict
  returned: always
invalid_entries:
  description: Address values that failed validation, with line, column, value and reason. Returned on failure.
  type: list
  elements: dict
  returned: on failure
'''

IPV6_CHECK = (
    "must be a global (2000::/3) or unique-local (fc00::/7) IPv6 address "
    "without a zone ID"
)
IPV4_CHECK = (
    "must be a usable IPv4 address (loopback, unspecified, link-local, multicast "
    "and reserved addresses are rejected) or an RFC 1123 hostname"
)


def describe_invalid(item):
    """Return a message naming the line, column, value and check of an invalid entry."""
    check = IPV6_CHECK if item["column"] == BMC_IPV6_COLUMN else IPV4_CHECK
    return f"line {item['line']} {item['column']}='{item['value']}' ({check})"


def main() -> None:
    """Parse the BMC inventory and select one address per BMC."""
    module_args = {
        "csv_path": {"type": "path", "required": True},
        "evaluate_ipv6": {"type": "bool", "default": False},
        "cluster_ipv6_capable": {"type": "bool", "default": False},
        "ipv6_reachable": {"type": "list", "elements": "str", "default": []},
        "ipv6_validation_failed": {"type": "list", "elements": "str", "default": []},
    }
    module = AnsibleModule(argument_spec=module_args, supports_check_mode=True)
    csv_path = module.params["csv_path"]
    entries, invalid_entries, parent_tags = [], [], []

    if not os.path.isfile(csv_path):
        module.fail_json(msg=f"BMC group data file not found: {csv_path}")
    try:
        with open(csv_path, mode="r", encoding="utf-8-sig") as csv_file:
            text = csv_file.read()
        _, entries, invalid_entries = parse_bmc_entries(text)
        parent_tags = parent_tags_from_text(text)
    except (OSError, UnicodeDecodeError) as exc:
        module.fail_json(
            msg=f"Failed to read BMC group data file {csv_path}: {type(exc).__name__}: {exc}"
        )
    except ValueError as exc:
        module.fail_json(msg=f"Invalid BMC group data file {csv_path}: {exc}")

    if invalid_entries:
        module.fail_json(
            msg=f"Invalid BMC address(es) in {csv_path}: "
                + "; ".join(describe_invalid(item) for item in invalid_entries),
            invalid_entries=invalid_entries,
        )

    selection = select_bmc_addresses(
        entries,
        evaluate_ipv6=module.params["evaluate_ipv6"],
        cluster_ipv6_capable=module.params["cluster_ipv6_capable"],
        ipv6_reachable=module.params["ipv6_reachable"],
        ipv6_validation_failed=module.params["ipv6_validation_failed"],
    )
    ipv6_candidates = list(dict.fromkeys(entry["ipv6"] for entry in entries if entry["ipv6"]))

    module.exit_json(
        changed=False,
        bmc_ips_dict=selection["bmc_ips_dict"],
        parent_tags=parent_tags,
        ipv6_candidates=ipv6_candidates,
        address_selection=selection["selection"],
        unselected=selection["unselected"],
    )


if __name__ == "__main__":
    main()
