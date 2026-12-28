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

# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-SECRETS-001.5, CG-SECRETS-001.7, CG-CERT-001.1,
# CG-CICD-001.2, CG-LOGGING-001.2
# ****

# pylint: disable=import-error,no-name-in-module
"""Ansible module: create or reconcile the Omnia OIM Runner record (ER-BSM-005 FR-2).

The caller must run this task with ``no_log: true``: on creation the result holds
the one-time Runner authentication token, which the caller writes only into the
0600 Runner configuration.
"""

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.external_gitlab.gitlab_client import GitLabApiError, GitLabClient
from ansible.module_utils.external_gitlab.runner_record import (
    RecordError,
    desired_attributes,
    reconcile,
)
from ansible.module_utils.external_gitlab.runner_routing import normalize_tags

DOCUMENTATION = r'''
---
module: oim_runner_record
short_description: Create or reconcile the journal-owned OIM GitLab Runner record
options:
  url: {description: HTTPS URL of the external GitLab., type: str, required: true}
  token: {description: Personal access token., type: str, required: true, no_log: true}
  ca_cert_path: {description: Optional PEM CA bundle., type: str, default: ""}
  project_id: {description: Project ID., type: str, required: true}
  description: {description: Runner description., type: str, required: true}
  tags: {description: Canonical routing tags., type: list, elements: str, default: []}
  access_level:
    description: Runner access level.
    type: str
    default: ref_protected
    choices: [ref_protected]
  owned_ids: {description: Journal-owned Runner IDs., type: list, elements: int, default: []}
  local_token:
    description: Token of the existing local configuration (empty when absent).
    type: str
    default: ""
    no_log: true
author:
  - Dell Omnia Team
'''

EXAMPLES = r'''
- name: Reconcile the OIM Runner record
  oim_runner_record:
    url: https://gitlab.example.com
    token: "{{ gitlab_api_token }}"
    project_id: "42"
    description: Omnia OIM Runner
    tags: [on-prem]
    owned_ids: [17]
  no_log: true
'''

RETURN = r'''
runner_id: {description: Owned Runner ID., returned: success, type: int}
action: {description: created, reconciled or unchanged., returned: success, type: str}
token: {description: One-time token (only when created)., returned: success, type: str}
previous: {description: Attributes before a reconciliation., returned: success, type: dict}
deleted_ids: {description: Owned Runner IDs removed (token lost)., returned: success, type: list}
stale_ids: {description: Owned Runner IDs absent from GitLab., returned: success, type: list}
'''


def run_module():
    """Module entry point."""
    module = AnsibleModule(
        argument_spec={
            "url": {"type": "str", "required": True},
            "token": {"type": "str", "required": True, "no_log": True},
            "ca_cert_path": {"type": "str", "default": ""},
            "project_id": {"type": "str", "required": True},
            "description": {"type": "str", "required": True},
            "tags": {"type": "list", "elements": "str", "default": []},
            "access_level": {
                "type": "str",
                "default": "ref_protected",
                "choices": ["ref_protected"],
            },
            "owned_ids": {"type": "list", "elements": "int", "default": []},
            "local_token": {"type": "str", "default": "", "no_log": True},
        },
        supports_check_mode=False,
    )
    params = module.params
    tags, errors = normalize_tags(params["tags"])
    if errors or list(tags) != list(params["tags"]) or not params["project_id"].isdigit():
        module.fail_json(msg="The OIM Runner record inputs are not canonical.")
    client = GitLabClient(params["url"], params["token"], params["ca_cert_path"] or None)
    desired = desired_attributes(params["description"], tags, params["access_level"], True)
    try:
        result = reconcile(
            client, params["project_id"], desired, params["owned_ids"], params["local_token"]
        )
    except RecordError as exc:
        module.fail_json(msg=str(exc), failure_class=str(exc))
    except GitLabApiError as exc:
        module.fail_json(msg=f"OIM Runner record API call failed: {exc}", status=exc.status)
    module.exit_json(
        changed=result["action"] != "unchanged" or bool(result["deleted_ids"]), **result
    )


def main():
    """Main entry point."""
    run_module()


if __name__ == "__main__":
    main()
