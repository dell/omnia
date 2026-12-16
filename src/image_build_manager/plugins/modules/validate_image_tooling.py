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

"""Fail the build when an image lacks the post-boot IPv6 network tooling (ER-IMG-001 FR-4.1)."""

# pylint: disable=import-error,no-name-in-module

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.build_image.image_tooling import (
    find_missing,
    format_message,
    os_family,
)

DOCUMENTATION = r'''
---
module: validate_image_tooling
short_description: Check the package groups for the post-boot IPv6 tooling
version_added: "2.3.0"
description:
  - Post-boot static IPv6 on the admin interface needs NetworkManager, nmcli and the cloud-init
    NetworkManager integration in every image (ER-ORCH-013, static assignment).
  - Checks the base packages and each functional group's packages against the package entries
    that provide each component for the OS family, and fails naming every image and component
    that is not provided.
  - An OS family without requirements is reported as not validated, never as passed.
options:
  base_packages:
    description: Base image package names.
    type: list
    elements: str
    required: true
  base_packages_by_version:
    description: Optional base package names per OS version (catalog mode); each is checked on its own.
    type: dict
    default: {}
  functional_groups:
    description: Mapping of functional group name to its package list (or a dict with packages).
    type: dict
    required: true
  requirements:
    description: Mapping of OS family to a list of components, each with the packages providing it.
    type: dict
    required: true
  os_type:
    description: Cluster OS type (rhel, rocky, almalinux, centos).
    type: str
    required: true
  package_source:
    description: Where the package lists come from, config or catalog (selects the hint).
    type: str
    default: config
author:
  - Dell Omnia Team
'''

EXAMPLES = r'''
- name: Validate the IPv6 tooling of every image
  validate_image_tooling:
    base_packages: "{{ base_image_packages }}"
    functional_groups: "{{ compute_images_dict }}"
    requirements: "{{ image_ipv6_tooling_requirements }}"
    os_type: "{{ cluster_os_type }}"
'''

RETURN = r'''
validated:
  description: Whether the OS family has requirements and they were checked.
  type: bool
  returned: always
missing:
  description: Image, component and accepted packages that are not provided.
  type: list
  returned: always
'''


def main():
    """Run the check."""
    module = AnsibleModule(
        argument_spec={
            "base_packages": {"type": "list", "elements": "str", "required": True},
            "base_packages_by_version": {"type": "dict", "default": {}},
            "functional_groups": {"type": "dict", "required": True},
            "requirements": {"type": "dict", "required": True},
            "os_type": {"type": "str", "required": True},
            "package_source": {"type": "str", "default": "config"},
        },
        supports_check_mode=True,
    )
    family = os_family(module.params["os_type"])
    requirements = module.params["requirements"].get(family) if family else None
    if not requirements:
        module.exit_json(
            changed=False,
            validated=False,
            missing=[],
            msg=(
                f"IPv6 tooling is not validated for OS type '{module.params['os_type']}': "
                "no requirements are defined for it"
            ),
        )
    missing = find_missing(
        module.params["base_packages"],
        module.params["functional_groups"],
        requirements,
        module.params["base_packages_by_version"],
    )
    if missing:
        module.fail_json(
            msg=format_message(missing, module.params["package_source"]),
            validated=True,
            missing=missing,
        )
    module.exit_json(
        changed=False,
        validated=True,
        missing=[],
        msg="Every image provides NetworkManager, nmcli and the cloud-init NM integration",
    )


if __name__ == "__main__":
    main()
