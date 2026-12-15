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
# Applicable rules used: CG-CONFIG-001.5
# ****

"""Warn when the local registry volume is low on free space."""

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.registry_space import evaluate

DOCUMENTATION = r"""
---
module: registry_free_space_check
short_description: Warn when the local registry volume is low on space
version_added: "2.3.0"
description:
  - Reads the free space of the filesystem that holds the local registry data.
  - Reports a warning when it is below C(min_free_gib). It never fails the run.
options:
  path:
    description: Registry data path, or a parent of it that exists.
    required: true
    type: path
  min_free_gib:
    description: Minimum free space in GiB.
    type: int
    default: 20
author:
  - Omnia Team
"""

EXAMPLES = r"""
- name: Check the local registry volume
  omnia.image_build.registry_free_space_check:
    path: /opt/omnia/registry/data
    min_free_gib: 20
"""

RETURN = r"""
free_gib:
  description: Free space in GiB, null when it could not be read.
  returned: always
  type: float
below_minimum:
  description: True when the free space is below the minimum.
  returned: always
  type: bool
warning:
  description: Warning text, empty when the space is sufficient.
  returned: always
  type: str
"""


def main():
    """Evaluate the free space and report it without failing."""
    module = AnsibleModule(
        argument_spec={
            "path": {"type": "path", "required": True},
            "min_free_gib": {"type": "int", "default": 20},
        },
        supports_check_mode=True,
    )
    module.exit_json(
        changed=False, **evaluate(module.params["path"], module.params["min_free_gib"])
    )


if __name__ == "__main__":
    main()
