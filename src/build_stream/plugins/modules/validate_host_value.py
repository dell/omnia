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
"""Ansible module: apply the one host-field rule in playbook checks (ER-BSM-006 FR-2.1).

Accepts a DNS hostname, an IPv4 address or an IPv6 address (global unicast or
unique-local, unbracketed) and fails with the same message as the schema
validation and the cadence scheduler.
"""

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.input_validation.validators import host_rule

DOCUMENTATION = r'''
---
module: validate_host_value
short_description: Validate a Build Stream host field (hostname, IPv4 or IPv6)
options:
  field:
    description: Field name used in the message.
    type: str
    required: true
  value:
    description: Value to check.
    type: raw
    required: true
  allow_empty:
    description: Accept an empty value.
    type: bool
    default: false
  reachable_port:
    description:
      - When set, the value must also resolve and accept a TCP connection on this port
        from the host running the module (FR-2.1 reachability before any change).
    type: int
  timeout:
    description: Seconds to wait for each TCP connection when reachable_port is set.
    type: float
    default: 5
'''

EXAMPLES = r'''
- name: Accept a hostname, IPv4 or IPv6 gitlab_host
  validate_host_value:
    field: gitlab_host
    value: "{{ gitlab_host }}"

- name: Also require the host to accept TCP connections on port 22 from this machine
  validate_host_value:
    field: gitlab_host
    value: "{{ gitlab_host }}"
    reachable_port: 22
'''

RETURN = r'''
kind:
  description: hostname, ipv4, ipv6, or empty for an accepted empty value.
  type: str
  returned: success
'''


def run_module():
    """Entry point."""
    module = AnsibleModule(
        argument_spec={
            "field": {"type": "str", "required": True},
            "value": {"type": "raw", "required": True},
            "allow_empty": {"type": "bool", "default": False},
            "reachable_port": {"type": "int"},
            "timeout": {"type": "float", "default": 5},
        },
        supports_check_mode=True,
    )
    field, value = module.params["field"], module.params["value"]
    if module.params["allow_empty"] and (value is None or value == ""):
        module.exit_json(changed=False, kind="")
    kind, message = host_rule.check_host(field, value)
    if kind is None:
        module.fail_json(msg=message)
    port = module.params["reachable_port"]
    if port:
        message = host_rule.unreachable_message(field, value, kind, port, module.params["timeout"])
        if message:
            module.fail_json(msg=message, kind=kind)
    module.exit_json(changed=False, kind=kind)


def main():
    """Module main."""
    run_module()


if __name__ == "__main__":
    main()
