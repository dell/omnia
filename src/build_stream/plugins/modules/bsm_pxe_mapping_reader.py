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

# pylint: disable=import-error,no-name-in-module
"""Ansible module: read the PXE mapping file for the Build Stream restart path (ER-BSM-006 FR-8.1)."""

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.node_registration import mapping_reader

DOCUMENTATION = r'''
---
module: bsm_pxe_mapping_reader
short_description: Read pxe_mapping_file.csv with the canonical or the old header
description:
  - Locates columns by name and maps ADMIN_IP and BMC_IP to ADMIN_IPV4 and BMC_IPV4.
  - Fails before any node is registered when the header has an old and a new name for
    one column, or when a row has no usable BMC_IPV4 address (named by service tag).
  - Never changes the system.
options:
  path:
    description: Path of pxe_mapping_file.csv.
    type: path
    required: true
'''

EXAMPLES = r'''
- name: Read the PXE mapping file
  bsm_pxe_mapping_reader:
    path: "{{ input_dir }}/pxe_mapping_file.csv"
  register: bsm_pxe_csv_data
'''

RETURN = r'''
list:
  description: Mapping rows keyed by canonical column names (BMC_IPV4, ADMIN_IPV4).
  type: list
  returned: success
header:
  description: Column names as written in the file (columns holds the canonical names in that order).
  type: list
  returned: always
'''


def main():
    """Entry point."""
    module = AnsibleModule(
        argument_spec={"path": {"type": "path", "required": True}},
        supports_check_mode=True,
    )
    path = module.params["path"]
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            text = handle.read()
    except OSError as exc:
        module.fail_json(msg=f"Cannot read {path}: {exc.strerror}")
    result = mapping_reader.read_mapping(text)
    if result["errors"]:
        module.fail_json(msg=" ".join(result["errors"]), header=result["header"],
                         columns=result["columns"])
    warning = mapping_reader.deprecation_warning(result["deprecated"])
    if warning:
        module.warn(warning)
    module.exit_json(changed=False, list=result["rows"], header=result["header"],
                     columns=result["columns"])


if __name__ == "__main__":
    main()
