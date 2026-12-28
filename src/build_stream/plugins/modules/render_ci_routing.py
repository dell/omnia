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
# Applicable rules used: CG-INPUT-001.5, CG-INPUT-001.10, CG-PATH-001.1
# ****

# pylint: disable=import-error,no-name-in-module
"""Ansible module: render and validate the managed CI documents (ER-BSM-005 FR-4, FR-5).

Reads the CI templates, writes the rendered set into an empty private
directory and validates the complete set before the caller pushes anything.
On failure nothing is written, so the repository is never partially updated.
"""

import os

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.external_gitlab.ci_routing import RoutingError, render_all
from ansible.module_utils.external_gitlab.runner_routing import fingerprint, normalize_tags

DOCUMENTATION = r'''
---
module: render_ci_routing
short_description: Render the Runner routing tags into the managed GitLab CI documents
options:
  src_dir: {description: Directory holding the CI templates., type: path, required: true}
  files: {description: Plain CI file names to render., type: list, elements: str, required: true}
  dest_dir: {description: Existing empty directory owned by the caller., type: path, required: true}
  tags: {description: Canonical routing tags., type: list, elements: str, default: []}
author:
  - Dell Omnia Team
'''

EXAMPLES = r'''
- name: Render the CI documents
  render_ci_routing:
    src_dir: /opt/omnia/src/build_stream/roles/hosted_gitlab/files
    files: [.gitlab-ci.yml, .gitlab-ci-build.yml]
    dest_dir: "{{ _egl_ci_render_dir.path }}"
    tags: [on-prem]
'''

RETURN = r'''
fingerprint: {description: Policy digest holding no credential value., returned: success, type: str}
documents: {description: Per-document routing and job counts., returned: success, type: list}
'''


def _checked_name(name):
    """Allow plain file names only (no traversal)."""
    if not name or name != os.path.basename(name) or name in (".", ".."):
        raise RoutingError("CI file names must be plain file names")
    return name


def run_module():
    """Module entry point."""
    module = AnsibleModule(
        argument_spec={
            "src_dir": {"type": "path", "required": True},
            "files": {"type": "list", "elements": "str", "required": True},
            "dest_dir": {"type": "path", "required": True},
            "tags": {"type": "list", "elements": "str", "default": []},
        },
        supports_check_mode=False,
    )
    params = module.params
    tags, errors = normalize_tags(params["tags"])
    if errors or list(tags) != list(params["tags"]):
        module.fail_json(msg="The Runner routing policy passed to rendering is not canonical.")
    dest = os.path.realpath(params["dest_dir"])
    if not os.path.isdir(dest) or os.listdir(dest):
        module.fail_json(msg="dest_dir must be an existing empty directory.")
    try:
        sources = {}
        for name in params["files"]:
            path = os.path.join(params["src_dir"], _checked_name(name))
            with open(path, encoding="utf-8") as handle:
                sources[name] = handle.read()
        rendered, report = render_all(sources, tags)
    except (OSError, RoutingError) as exc:
        module.fail_json(msg=f"CI routing validation failed; nothing was synchronized: {exc}")
    for name, text in rendered.items():
        fd = os.open(os.path.join(dest, name), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
    module.exit_json(changed=True, fingerprint=fingerprint(tags), documents=report)


def main():
    """Main entry point."""
    run_module()


if __name__ == "__main__":
    main()
