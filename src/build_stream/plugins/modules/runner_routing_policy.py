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
# Applicable rules used: CG-INPUT-001.10, CG-LOGGING-001.2
# ****

# pylint: disable=import-error,no-name-in-module
"""Ansible module: resolve the Runner mode and canonical tag policy (ER-BSM-005 FR-1).

Pure computation, no side effects. Fails with sanitized, position-only errors so
setup stops before any GitLab or OIM mutation.
"""

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.external_gitlab.runner_routing import (
    normalize_tags,
    policy_summary,
    resolve_runner_mode,
)

DOCUMENTATION = r'''
---
module: runner_routing_policy
short_description: Resolve gitlab_runner_mode and normalize gitlab_runner_tags
options:
  gitlab_mode: {description: hosted or external., type: str, required: true}
  runner_mode: {description: gitlab_runner_mode (blank = default)., type: str, default: ""}
  tags: {description: Configured gitlab_runner_tags., type: raw, default: []}
author:
  - Dell Omnia Team
'''

EXAMPLES = r'''
- name: Resolve the Runner routing policy
  runner_routing_policy:
    gitlab_mode: external
    runner_mode: "{{ gitlab_runner_mode | default('') }}"
    tags: "{{ gitlab_runner_tags | default([]) }}"
  register: _egl_policy
'''

RETURN = r'''
policy:
  description: gitlab_mode, runner_mode, tags, tag_count, run_untagged and fingerprint.
  returned: success
  type: dict
'''


def build_policy(gitlab_mode, runner_mode, tags):
    """Return (policy, errors); hosted mode neither requires nor consumes tags."""
    mode, mode_error = resolve_runner_mode(gitlab_mode, runner_mode)
    errors = [mode_error] if mode_error else []
    if not mode and not mode_error:
        errors.append("gitlab_mode must be 'hosted' or 'external'")
    canonical = ()
    if gitlab_mode == "external":
        canonical, tag_errors = normalize_tags(tags)
        errors.extend(tag_errors)
    return (policy_summary(gitlab_mode, mode, canonical) if not errors else {}), errors


def run_module():
    """Module entry point."""
    module = AnsibleModule(
        argument_spec={
            "gitlab_mode": {"type": "str", "required": True},
            "runner_mode": {"type": "str", "default": ""},
            "tags": {"type": "raw", "default": []},
        },
        supports_check_mode=True,
    )
    params = module.params
    policy, errors = build_policy(params["gitlab_mode"], params["runner_mode"], params["tags"])
    if errors:
        module.fail_json(
            msg="Runner routing configuration is invalid: " + "; ".join(errors), errors=errors
        )
    module.exit_json(changed=False, policy=policy)


def main():
    """Main entry point."""
    run_module()


if __name__ == "__main__":
    main()
