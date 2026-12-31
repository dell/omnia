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

#!/usr/bin/python
"""Ansible module to update BMC group entry in CSV file."""

DOCUMENTATION = r'''
---
module: update_bmc_group_entry
short_description: Add, delete, or verify BMC entries in a group CSV file
version_added: "2.3.0"
description:
  - Manages BMC group entries stored in a CSV file with columns
    C(BMC_IP) (or C(BMC_IPV4)), C(GROUP_NAME), and C(PARENT). An optional
    C(BMC_IPV6) column and other extra columns are preserved.
  - IPv6 BMC addresses are bracketed in Redfish URLs.
  - Supports three operations selected via boolean flags —
    add (default), delete (C(delete=true)), or verify (C(verify_bmc=true)).
  - For add and verify operations, checks BMC reachability and Redfish
    authentication before recording the entry.
options:
  csv_path:
    description: >
      Absolute path to the BMC group entries CSV file.
      Created automatically if it does not exist.
      Should be derived from C(telemetry_data_path) at the playbook level.
    type: str
    required: true
  nodes:
    description: >
      List of node dictionaries with keys C(bmc_ip), C(group_name), C(parent).
      For verify, a node may also carry C(fallback_bmc_ip), the IPv4 address
      verified when the selected (IPv6) C(bmc_ip) fails.
    type: list
    elements: dict
    default: []
  bmc_username:
    description: BMC username for Redfish reachability check.
    type: str
    required: false
  bmc_password:
    description: BMC password for Redfish reachability check.
    type: str
    required: false
  delete:
    description: When true, deletes the specified BMC entries instead of adding.
    type: bool
    default: false
  verify_bmc:
    description: When true, only verifies reachability without modifying the CSV.
    type: bool
    default: false
author:
  - Dell Technologies (@dell)
'''

EXAMPLES = r'''
- name: Add BMC entries to group file
  omnia.telemetry.update_bmc_group_entry:
    csv_path: "{{ telemetry_data_path }}/bmc_group_entries.csv"
    nodes: "{{ bmc_nodes }}"
    bmc_username: "{{ bmc_username }}"
    bmc_password: "{{ bmc_password }}"

- name: Delete BMC entries
  omnia.telemetry.update_bmc_group_entry:
    csv_path: "{{ telemetry_data_path }}/bmc_group_entries.csv"
    nodes: "{{ nodes_to_remove }}"
    delete: true

- name: Verify BMC reachability
  omnia.telemetry.update_bmc_group_entry:
    nodes: "{{ bmc_nodes }}"
    bmc_username: "{{ bmc_username }}"
    bmc_password: "{{ bmc_password }}"
    verify_bmc: true
'''

RETURN = r'''
changed:
  description: Whether any entries were added, deleted, or verified.
  type: bool
  returned: always
added:
  description: List of BMC IPs successfully added.
  type: list
  elements: str
  returned: always
  sample: ["192.168.1.10"]
deleted:
  description: List of BMC IPs successfully deleted.
  type: list
  elements: str
  returned: always
  sample: []
invalid_creds:
  description: BMC IPs that returned HTTP 401 (invalid credentials).
  type: list
  elements: str
  returned: always
unreachable_bmc:
  description: BMC IPs that could not be reached.
  type: list
  elements: str
  returned: always
redfish_disabled:
  description: BMC IPs where Redfish API returned HTTP 404.
  type: list
  elements: str
  returned: always
verified_bmc:
  description: BMC IPs that passed reachability verification.
  type: list
  elements: str
  returned: when verify_bmc is true
address_fallback:
  description: >
    Nodes whose selected address failed verification while their
    C(fallback_bmc_ip) passed, as C(bmc_ip), C(fallback_bmc_ip) and the HTTP
    C(code) of the failed address (500 for connection errors).
  type: list
  elements: dict
  returned: always
  sample: [{"bmc_ip": "2001:db8::12", "fallback_bmc_ip": "10.42.1.12", "code": 500}]
'''

import csv
import os
import requests
from requests.auth import HTTPBasicAuth
from ansible.module_utils.basic import AnsibleModule
# pylint: disable=import-error,no-name-in-module
from ansible.module_utils.bmc_address import (
    BMC_IPV6_COLUMN,
    DEFAULT_FIELDNAMES,
    BMC_IPV4_COLUMNS,
    canonical_ipv6,
    format_url_host,
    read_bmc_rows,
    resolve_header,
)
# pylint: enable=import-error,no-name-in-module
from requests import packages
from requests.exceptions import (
    ConnectionError as RequestsConnectionError,
    ConnectTimeout,
    HTTPError,
    Timeout,
    RequestException
)
packages.urllib3.disable_warnings()

CSV_FORMULA_PREFIXES = ('=', '+', '-', '@')

def is_bmc_reachable_or_auth(ip, username, password, module) -> tuple:
    """
    Check if the BMC is reachable and if the credentials are valid.
    Returns True if reachable and authenticated, False otherwise.
    """
    url = f"https://{format_url_host(ip)}/redfish/v1/"
    try:
        response = requests.get(
            url,
            auth=HTTPBasicAuth(username, password),
            timeout=30,
            verify=False  # nosec - BMC uses self-signed certificates
        )

        if response.status_code == 200:
            return True, 200
        if response.status_code == 401:
            module.warn(f"BMC IP {ip} is reachable, but bmc credential is invalid.")
            return False, 401
        if response.status_code == 404:
            module.warn(f"BMC IP {ip} is reachable, but Redfish API not found (404).")
            return False, 404

        module.warn(f"BMC IP {ip} responded with unexpected status code: {response.status_code}")
        return False, response.status_code

    except ConnectTimeout:
        module.warn(f"BMC IP {ip} connection timed out. Not reachable.")
    except HTTPError as http_err:
        module.warn(f"BMC IP {ip} HTTP error occurred: {http_err}")
    except RequestsConnectionError:
        module.warn(f"BMC IP {ip} is unreachable (connection error).")
    except Timeout:
        module.warn(f"BMC IP {ip} request timed out.")
    except RequestException as req_err:
        module.warn(f"BMC IP {ip} encountered a request error: {req_err}")

    return False, 500  # Return 500 for general errors

def read_entries_csv(csv_path, module) -> tuple:
    """Read existing entries from the CSV file.

    Returns (entries, fieldnames, primary_column). Entries are keyed by the
    IPv4 column value, or by BMC_IPV6 for IPv6-only rows.
    """
    entries = {}
    fieldnames = list(DEFAULT_FIELDNAMES)
    primary_column = DEFAULT_FIELDNAMES[0]

    if os.path.exists(csv_path):
        try:
            with open(csv_path, mode='r', encoding='utf-8-sig') as csvfile:
                header, rows = read_bmc_rows(csvfile.read())
            if not header:
                return entries, fieldnames, primary_column
            primary_column, ipv6_column = resolve_header(header)
            fieldnames = header
            for row in rows:
                key = row.get(primary_column) or (row.get(ipv6_column) if ipv6_column else '')
                if not key:
                    module.fail_json(
                        msg=(f"CSV file at {csv_path} contains an entry with an empty "
                             f"'{primary_column}'.")
                    )
                entries[key] = {name: row.get(name, '') for name in header}
        except ValueError as e:
            module.fail_json(
                msg=f"CSV file at {csv_path} is missing required columns: {e}"
            )
        except csv.Error as e:
            module.fail_json(msg=f"Failed to parse CSV file at {csv_path}: {str(e)}")

    return entries, fieldnames, primary_column


def neutralise_csv_cell(value) -> str:
    """
    Neutralise a CSV cell that spreadsheets would read as a formula (SEC-22).
    A leading apostrophe is added to values starting with =, +, - or @, so
    the cell is stored as text. Values already starting with an apostrophe
    are unchanged, so repeated writes do not add more.
    """
    text = '' if value is None else str(value)
    return "'" + text if text.lstrip().startswith(CSV_FORMULA_PREFIXES) else text

def write_entries_csv(csv_path, entries, fieldnames=None) -> None:
    "Writing BMC with group details entries to the CSV file"
    columns = fieldnames or DEFAULT_FIELDNAMES
    os.makedirs(os.path.dirname(csv_path), exist_ok=True)
    with open(csv_path, mode='w', newline='', encoding='utf-8') as csvfile:
        writer = csv.writer(csvfile)  # nosec SEC-22: every cell goes through neutralise_csv_cell
        writer.writerow([neutralise_csv_cell(name) for name in columns])
        for entry in entries.values():
            writer.writerow([neutralise_csv_cell(entry.get(name, '')) for name in columns])

def find_entry_key(existing_entries, address):
    """Return the key of the row that holds address in any address column, else None.

    A dual-stack row is keyed by its IPv4 address but is also found by its
    IPv6 address, so one BMC never has two rows.
    """
    text = (address or '').strip()
    wanted = canonical_ipv6(text) if ':' in text else text
    if not wanted:
        return None
    for key, entry in existing_entries.items():
        for column in (*BMC_IPV4_COLUMNS, BMC_IPV6_COLUMN):
            value = (entry.get(column) or '').strip()
            if value and (canonical_ipv6(value) if ':' in value else value) == wanted:
                return key
    return None


def delete_bmc_entries(nodes, existing_entries, result) -> None:
    """
    Delete BMC entries from the existing entries based on the provided nodes.
    """
    for node in nodes:
        bmc_ip = node.get('bmc_ip')
        key = find_entry_key(existing_entries, bmc_ip)
        if key is not None:
            del existing_entries[key]
            result['deleted'].append(bmc_ip)
            result['changed'] = True

def add_bmc_entries(nodes, existing_entries, bmc_creds, module, result,
                    fieldnames=None, primary_column='BMC_IP') -> None:
    """
    Add BMC entries to the existing entries based on the provided nodes.
    An IPv6 address is written to the BMC_IPV6 column when the file has one.
    """
    fieldnames = fieldnames or DEFAULT_FIELDNAMES
    for node in nodes:
        bmc_ip = node.get('bmc_ip')
        group = node.get('group_name', '')
        parent = node.get('parent', '')

        if bmc_ip and find_entry_key(existing_entries, bmc_ip) is None:
            is_valid, code = is_bmc_reachable_or_auth(bmc_ip, bmc_creds.get('username'),
                                                      bmc_creds.get('password'), module)
            if is_valid:
                address_column = (BMC_IPV6_COLUMN
                                  if ':' in bmc_ip and BMC_IPV6_COLUMN in fieldnames
                                  else primary_column)
                existing_entries[bmc_ip] = {
                    address_column: bmc_ip,
                    'GROUP_NAME': group,
                    'PARENT': parent
                }
                result['added'].append(bmc_ip)
            else:
                if code == 401:
                    result['invalid_creds'].append(bmc_ip)
                elif code == 404:
                    result['redfish_disabled'].append(bmc_ip)
                else:
                    result['unreachable_bmc'].append(bmc_ip)
            result['changed'] = True

def verify_bmc_entries(nodes, bmc_creds, module, result) -> None:
    """
    Verify reachability and authentication of BMC entries in the existing entries.

    A node may carry C(fallback_bmc_ip), the IPv4 address of a BMC whose
    selected address is IPv6. When the selected address fails, the fallback
    address is verified; if it passes, it is reported in verified_bmc and the
    pair is recorded in address_fallback, so the BMC is still collected over
    exactly one address. When both fail, the selected address is reported
    with its own failure, as before.
    """

    for node in nodes:
        bmc_ip = node.get('bmc_ip')
        is_valid, code = is_bmc_reachable_or_auth(bmc_ip, bmc_creds.get('username'),
                                                  bmc_creds.get('password'), module)
        if is_valid:
            result['verified_bmc'].append(bmc_ip)
            continue

        fallback_ip = node.get('fallback_bmc_ip') or ''
        if fallback_ip and fallback_ip != bmc_ip:
            fallback_valid, _ = is_bmc_reachable_or_auth(
                fallback_ip, bmc_creds.get('username'), bmc_creds.get('password'), module)
            if fallback_valid:
                module.warn(f"BMC IP {bmc_ip} failed validation (code {code}); "
                            f"using its IPv4 address {fallback_ip} instead.")
                result['verified_bmc'].append(fallback_ip)
                result['address_fallback'].append(
                    {'bmc_ip': bmc_ip, 'fallback_bmc_ip': fallback_ip, 'code': code})
                continue

        if code == 401:
            result['invalid_creds'].append(bmc_ip)
        elif code == 404:
            result['redfish_disabled'].append(bmc_ip)
        else:
            result['unreachable_bmc'].append(bmc_ip)
    result['changed'] = True


def main() -> None:
    "Main function for the custom ansible module - update_bmc_group_entry"
    module_args = {
        'csv_path': {'type': 'str', 'required': True},
        'nodes': {'type': 'list', 'elements': 'dict', 'required': False, 'default': []},
        'bmc_username': {'type': 'str', 'required': False, 'no_log': True},
        'bmc_password': {'type': 'str', 'required': False, 'no_log': True},
        'delete': {'type': 'bool', 'default': False, 'required': False},
        'verify_bmc': {'type': 'bool', 'default': False, 'required': False}
    }

    result = {'changed': False, 'added': [], 'deleted': [], 'invalid_creds': [],
              'unreachable_bmc': [], 'redfish_disabled': [], 'verified_bmc': [],
              'address_fallback': []}

    module = AnsibleModule(argument_spec=module_args, supports_check_mode=False)

    csv_path = module.params['csv_path']
    nodes = module.params['nodes']
    delete = module.params['delete']
    verify_bmc = module.params['verify_bmc']
    bmc_creds = {}
    bmc_creds['username'] = module.params.get('bmc_username')
    bmc_creds['password'] = module.params.get('bmc_password')

    # Validate username and password only if delete is False
    if not delete and (not bmc_creds.get('username') or not bmc_creds.get('password')):
        module.fail_json(msg="bmc_username and bmc_password are mandatory for add operation.")

    # Route every unexpected error through fail_json so no_log arguments are masked.
    try:
        if verify_bmc and not delete:
            # Verification does not use the CSV; only the given nodes are checked.
            verify_bmc_entries(nodes, bmc_creds, module, result)
            module.exit_json(**result)

        existing_entries, fieldnames, primary_column = read_entries_csv(csv_path, module)

        if delete:
            delete_bmc_entries(nodes, existing_entries, result)
            write_entries_csv(csv_path, existing_entries, fieldnames)
        else:
            add_bmc_entries(nodes, existing_entries, bmc_creds, module, result,
                            fieldnames, primary_column)
            write_entries_csv(csv_path, existing_entries, fieldnames)
    except Exception as exc:  # pylint: disable=broad-exception-caught
        module.fail_json(
            msg=f"Failed to update BMC group data in {csv_path}: {type(exc).__name__}: {exc}",
            **result
        )
    module.exit_json(**result)

if __name__ == '__main__':
    main()
