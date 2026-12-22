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
"""Ansible module: report a stale playbook-watcher environment (ER-BSM-006 FR-4.2)."""

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.build_stream_api import watcher_env

DOCUMENTATION = r'''
---
module: build_stream_watcher_env
short_description: Compare the deployed playbook-watcher OIM identity with omnia.env
description:
  - Parses the Environment of the deployed playbook-watcher unit.
  - Reports the watcher as stale when SYSTEM_OIM_HOSTNAME or SYSTEM_ADMIN_NIC_IPV6 differ from omnia.env.
  - Never changes the system and never fails; the caller decides how to report.
options:
  unit_environment:
    description: Output of C(systemctl show playbook-watcher.service -p Environment --value).
    type: str
    default: ""
  unit_loaded:
    description: False when the watcher unit is not deployed; the check is then skipped.
    type: bool
    default: true
  omnia_env_path:
    description: Path of omnia.env, which the watcher reads when it starts.
    type: path
    default: /etc/omnia/omnia.env
'''

EXAMPLES = r'''
- name: Check the playbook-watcher environment
  build_stream_watcher_env:
    unit_environment: "SYSTEM_OIM_HOSTNAME=oim.omnia.test SYSTEM_ADMIN_NIC_IPV6="
'''

RETURN = r'''
stale:
  description: True when the deployed watcher carries an identity that differs from omnia.env.
  type: bool
  returned: always
message:
  description: The report for a stale watcher (each differing key with both values), empty otherwise.
  type: str
  returned: always
'''


def main():
    """Entry point."""
    module = AnsibleModule(
        argument_spec={
            "unit_environment": {"type": "str", "default": ""},
            "unit_loaded": {"type": "bool", "default": True},
            "omnia_env_path": {"type": "path", "default": watcher_env.OMNIA_ENV_PATH},
        },
        supports_check_mode=True,
    )
    params = module.params
    differences = []
    expected = watcher_env.read_omnia_env(params["omnia_env_path"])
    if params["unit_loaded"] and expected is not None:
        differences = watcher_env.stale_keys(
            watcher_env.parse_unit_environment(params["unit_environment"]), expected)
    module.exit_json(changed=False, stale=bool(differences), message=watcher_env.stale_message(differences))


if __name__ == "__main__":
    main()
