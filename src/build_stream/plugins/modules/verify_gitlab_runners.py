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
# Applicable rules used: CG-CERT-001.1, CG-API-001.4, CG-API-001.10,
# CG-LOGGING-001.2, CG-SECRETS-001.5
# ****

# pylint: disable=import-error,no-name-in-module
"""Ansible module: strict all-tags online Runner preflight (ER-BSM-005 FR-3, AC-002/003).

Read-only. Succeeds only when at least one online project-available Runner
carries every configured tag (any online Runner for the empty policy). The
token is never logged or returned; diagnostics hold counts, tags and phases.
"""

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.external_gitlab.runner_discovery import (
    DiscoveryError,
    RunnerDiscovery,
    verify,
)
from ansible.module_utils.external_gitlab.runner_routing import fingerprint, normalize_tags

DOCUMENTATION = r'''
---
module: verify_gitlab_runners
short_description: Verify an online project Runner carries every configured tag
options:
  url: {description: HTTPS URL of the external GitLab., type: str, required: true}
  token: {description: Personal access token., type: str, required: true, no_log: true}
  project_id: {description: GitLab project ID., type: str, required: true}
  tags: {description: Canonical tags (empty = untagged)., type: list, elements: str, default: []}
  ca_cert_path: {description: Optional PEM CA bundle., type: str, default: ""}
  deadline: {description: Total time budget in seconds., type: int, default: 60}
author:
  - Dell Omnia Team
'''

EXAMPLES = r'''
- name: Verify an eligible Runner
  verify_gitlab_runners:
    url: https://gitlab.example.com
    token: "{{ gitlab_api_token }}"
    project_id: "42"
    tags: [on-prem, hpc-cluster]
'''

RETURN = r'''
eligible_count: {description: Online Runners carrying every tag., returned: always, type: int}
eligible_ids: {description: Their non-secret Runner IDs., returned: always, type: list}
online_count: {description: Online project Runners (any tags)., returned: always, type: int}
missing_tags: {description: Tags no online Runner carries., returned: always, type: list}
requests: {description: API requests issued., returned: always, type: int}
'''

REMEDIATION = {
    "tls": (
        "The GitLab certificate is not trusted; set gitlab_ca_cert_path to the CA that signs it."
    ),
    "redirect": (
        "GitLab answered with a redirect; set gitlab_external_url to the final HTTPS URL."
    ),
    "unauthorized": (
        "gitlab_api_token was rejected or lacks access; use an active token of a project "
        "Maintainer."
    ),
    "unsupported": (
        "The project Runner API is not available; check the project ID and GitLab version."
    ),
    "malformed": "GitLab returned an unexpected Runner list; no Runner was treated as eligible.",
    "inventory_too_large": (
        "More project Runners than the supported inventory; remove unused Runners."
    ),
}
DEFAULT_REMEDIATION = (
    "GitLab did not answer within the preflight budget; check OIM-to-GitLab connectivity."
)


def mismatch_message(result, tags):
    """Explain why no Runner matched, naming tags but never secret data."""
    if not tags:
        return (
            "No online Runner is available to the project. Register a Runner for the "
            "project and ensure it is online."
        )
    missing = result["missing_tags"]
    detail = (
        f"no online Runner carries tag(s) {', '.join(missing)}"
        if missing
        else "each tag is carried by some online Runner, but none carries all of them"
    )
    return (
        f"No online project Runner carries every configured tag ({', '.join(tags)}): "
        f"{detail}. Online project Runners observed: {result['online_count']}. Add the "
        "missing tags to a Runner that can reach the BSM API, or change gitlab_runner_tags. "
        "CI files were not synchronized."
    )


def run_module():
    """Module entry point."""
    module = AnsibleModule(
        argument_spec={
            "url": {"type": "str", "required": True},
            "token": {"type": "str", "required": True, "no_log": True},
            "project_id": {"type": "str", "required": True},
            "tags": {"type": "list", "elements": "str", "default": []},
            "ca_cert_path": {"type": "str", "default": ""},
            "deadline": {"type": "int", "default": 60},
        },
        supports_check_mode=True,
    )
    params = module.params
    tags, errors = normalize_tags(params["tags"])
    if errors or list(tags) != list(params["tags"]):
        module.fail_json(msg="The Runner routing policy passed to preflight is not canonical.")
    discovery = RunnerDiscovery(
        params["url"], params["token"], params["ca_cert_path"], deadline=params["deadline"]
    )
    try:
        result = verify(discovery, params["project_id"], tags)
    except DiscoveryError as exc:
        status = f", HTTP {exc.status}" if exc.status else ""
        module.fail_json(
            msg=(
                f"Runner preflight failed closed at the {exc.phase} ({exc.kind}{status}). "
                f"{REMEDIATION.get(exc.kind, DEFAULT_REMEDIATION)} CI files were not synchronized."
            ),
            failure_class=exc.kind,
            status=exc.status,
            requests=discovery.requests,
        )
    result.update(requests=discovery.requests, fingerprint=fingerprint(tags))
    if not result["eligible_count"]:
        module.fail_json(
            msg=mismatch_message(result, list(tags)), failure_class="no_match", **result
        )
    module.exit_json(changed=False, **result)


def main():
    """Main entry point."""
    run_module()


if __name__ == "__main__":
    main()
