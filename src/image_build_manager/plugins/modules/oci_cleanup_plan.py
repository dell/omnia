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
# Applicable rules used: CG-CONFIG-001.5, CG-INPUT-001.5
# ****

"""Plan and record the deletion of a run's local OCI images."""

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.oci_cleanup import apply_outcome, plan

DOCUMENTATION = r"""
---
module: oci_cleanup_plan
short_description: Decide which local OCI images a run deletes
version_added: "2.3.0"
description:
  - Applies the behavior matrix of C(delete_local_registry_images_after_build) to the recorded OCI results.
  - Without C(outcomes) it returns one decision per functional group, retention warnings and whether the shared base image may go.
  - With C(outcomes) it returns the OCI results with C(retained) set and C(reference) removed for deleted images.
options:
  delete_flag:
    description: Value of C(delete_local_registry_images_after_build).
    type: bool
    default: false
  external_enabled:
    description: True when C(external_oci_registry) is set.
    type: bool
    default: false
  results:
    description: The recorded OCI results keyed by functional group.
    type: dict
    required: true
  outcomes:
    description: Per functional group, True when every tag was removed from the local registry.
    type: dict
    default: {}
author:
  - Omnia Team
"""

EXAMPLES = r"""
- name: Plan the local deletion
  omnia.image_build.oci_cleanup_plan:
    delete_flag: true
    external_enabled: true
    results: "{{ oci_publish_results }}"
"""

RETURN = r"""
decisions:
  description: Decision per functional group.
  returned: always
  type: dict
retention_warnings:
  description: Retention warnings to show the operator. Not named C(warnings), which Ansible reserves for module results.
  returned: always
  type: list
delete_base:
  description: True when every group is deleted, so the shared base image may be deleted.
  returned: always
  type: bool
results:
  description: Updated OCI results, returned when outcomes are given.
  returned: when outcomes is not empty
  type: dict
"""


def main():
    """Return the plan, or the updated results when outcomes are given."""
    module = AnsibleModule(
        argument_spec={
            "delete_flag": {"type": "bool", "default": False},
            "external_enabled": {"type": "bool", "default": False},
            "results": {"type": "dict", "required": True},
            "outcomes": {"type": "dict", "default": {}},
        },
        supports_check_mode=True,
    )
    params = module.params
    planned = plan(params["delete_flag"], params["external_enabled"], params["results"])
    out = dict(planned)
    if params["outcomes"]:
        out["results"] = {
            fg: apply_outcome(res, planned["decisions"][fg], bool(params["outcomes"].get(fg)))
            for fg, res in params["results"].items()
        }
    module.exit_json(changed=False, **out)


if __name__ == "__main__":
    main()
