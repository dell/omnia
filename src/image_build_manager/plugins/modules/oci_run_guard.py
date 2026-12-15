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
# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-CONFIG-001.5, CG-INPUT-001.5, CG-INPUT-001.3
# ****

"""Register an Image Build Manager run and report the other active runs."""

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.oci_cleanup import (
    collect_when_idle,
    other_active_runs,
    register_run,
    unregister_run,
)

DOCUMENTATION = r"""
---
module: oci_run_guard
short_description: Owner files for active Image Build Manager runs
version_added: "2.3.0"
description:
  - C(present) writes the owner file of this run (mode 0600).
  - C(absent) removes it.
  - C(check) lists the other runs whose owner file is younger than C(max_age_seconds).
  - C(collect) runs C(gc_command) only when no other run is active. The check and the command run under
    the owner lock, which C(present) also takes, so a run cannot register between them.
  - A malformed owner file counts as an active run, so an uncertain state skips garbage collection.
options:
  state:
    description: Action to take.
    type: str
    choices: [present, absent, check, collect]
    required: true
  owner_dir:
    description: Directory holding one owner file per run.
    type: path
    required: true
  run_id:
    description: Identifier of this run. Letters, digits, dot, underscore and hyphen, up to 64 characters.
    type: str
    required: true
  max_age_seconds:
    description: Age after which a leftover owner file is treated as stale.
    type: int
    default: 7800
  gc_command:
    description: Command as an argument list for C(collect). Run without a shell.
    type: list
    elements: str
    default: []
author:
  - Omnia Team
"""

EXAMPLES = r"""
- name: Register this run
  omnia.image_build.oci_run_guard:
    state: present
    owner_dir: /opt/omnia/image_build_manager/runs
    run_id: abc123
"""

RETURN = r"""
active_runs:
  description: Other active runs, returned for state check.
  returned: state is check
  type: list
  elements: str
active:
  description: True when another run is active.
  returned: state is check
  type: bool
ran:
  description: True when the collection command ran.
  returned: state is collect
  type: bool
gc_rc:
  description: Return code of the collection command, None when it was skipped.
  returned: state is collect
  type: int
gc_stderr:
  description: Last characters of the collection command's stderr.
  returned: state is collect
  type: str
"""


def main():
    """Run the requested guard action."""
    module = AnsibleModule(
        argument_spec={
            "state": {"type": "str", "required": True,
                      "choices": ["present", "absent", "check", "collect"]},
            "owner_dir": {"type": "path", "required": True},
            "run_id": {"type": "str", "required": True},
            "max_age_seconds": {"type": "int", "default": 7800},
            "gc_command": {"type": "list", "elements": "str", "default": []},
        },
        supports_check_mode=False,
    )
    params = module.params
    try:
        if params["state"] == "present":
            register_run(params["owner_dir"], params["run_id"])
            module.exit_json(changed=True)
        if params["state"] == "absent":
            module.exit_json(changed=unregister_run(params["owner_dir"], params["run_id"]))
        if params["state"] == "collect":
            if not params["gc_command"]:
                module.fail_json(msg="gc_command is required for state collect")
            ran, rc, err = collect_when_idle(params["owner_dir"], params["run_id"],
                                             params["max_age_seconds"], params["gc_command"])
            module.exit_json(changed=ran, ran=ran, gc_rc=rc, gc_stderr=err)
        active = other_active_runs(params["owner_dir"], params["run_id"], params["max_age_seconds"])
    except ValueError as err:
        module.fail_json(msg=str(err))
    module.exit_json(changed=False, active_runs=active, active=bool(active))


if __name__ == "__main__":
    main()
