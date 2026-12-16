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

"""
Ansible module that pins container images in a Kubernetes manifest or Helm
values file by tag and digest (name:tag@sha256:...) from the catalog.

Only ``image: <name>:<tag>`` lines whose image has a catalog digest change;
the registry, tag and every other line are kept as they are.
"""

import os
import re
import tempfile

from ansible.module_utils.basic import AnsibleModule

DOCUMENTATION = r'''
---
module: pin_manifest_images
short_description: Pin manifest image references by tag and catalog digest
description:
  - Rewrites C(image) lines of the form C(name:tag) to C(name:tag@sha256:digest)
    using the catalog image references built by orchestrator_setup.
  - An image is matched by its exact C(name:tag). With I(match_across_registries), the
    same repository path and tag under another registry also matches when exactly one
    catalog digest fits.
  - Images without a catalog digest keep their tag and are reported in C(unpinned).
  - A line that already has a digest different from the catalog is left unchanged and
    reported in C(conflicting).
options:
  pull_policy:
    description:
      - When set, an C(imagePullPolicy) with this value is added after each pinned image
        whose container has none. An existing C(imagePullPolicy) is never changed.
    type: str
    choices: [IfNotPresent, Always, Never]
  match_across_registries:
    description:
      - Also match an image by repository path and tag under another registry, when
        exactly one catalog digest fits. Use it only for images pulled through the Pulp
        mirror, which serves the catalog digest for every registry it mirrors.
    type: bool
    default: false
  path:
    description: File to pin in place. Mutually exclusive with I(src).
    type: path
  src:
    description: Source file to read. The pinned content is written to I(dest).
    type: path
  dest:
    description: Destination file when I(src) is used.
    type: path
  mode:
    description: File mode for the written file.
    type: raw
  image_refs:
    description: Map of C(name:tag) to C(name:tag) or C(name:tag@sha256:digest).
    type: dict
    required: true
author:
  - Dell Omnia Team
'''

EXAMPLES = r'''
- name: Pin Calico manifest images by tag and digest
  pin_manifest_images:
    path: /opt/omnia/k8s_mount/calico/calico-v3.32.1.yml
    image_refs: "{{ hostvars['localhost']['catalog_image_refs'] }}"
'''

RETURN = r'''
pinned:
  description: Image references (name:tag) that were pinned.
  type: list
  returned: always
unpinned:
  description: Image references (name:tag) without a catalog digest; left by tag.
  type: list
  returned: always
conflicting:
  description: Image references (name:tag) whose existing digest differs from the catalog; left unchanged.
  type: list
  returned: always
'''

IMAGE_LINE = re.compile(
    r'^(?P<prefix>\s*(?:-\s+)?image:\s*)(?P<quote>["\']?)'
    r'(?P<name>[A-Za-z0-9.-]+(?::[0-9]+)?(?:/[A-Za-z0-9._-]+)+):(?P<tag>[A-Za-z0-9._-]+)'
    r'(?:@(?P<digest>sha256:[0-9a-f]{64}))?(?P=quote)\s*$')


def _repo_path(name):
    """Return the repository path of an image name without its registry host."""
    first, _, rest = name.partition('/')
    if rest and ('.' in first or ':' in first or first == 'localhost'):
        return rest
    return name


def _digest_index(image_refs):
    """Index catalog digests by exact name:tag and by registry-less path:tag."""
    exact, by_path = {}, {}
    for key, ref in (image_refs or {}).items():
        if '@' not in ref or ':' not in key:
            continue
        digest = ref.rsplit('@', 1)[1]
        exact[key] = digest
        name, tag = key.rsplit(':', 1)
        by_path.setdefault(f"{_repo_path(name)}:{tag}", set()).add(digest)
    return exact, by_path


POLICY_LINE = re.compile(r'^(?P<lead>\s*(?:-\s+)?)imagePullPolicy:')
ITEM_START = re.compile(r'^\s*-\s+')


def _has_pull_policy(source, index, column):
    """Return True when the list item of the image line at index has an imagePullPolicy.

    The scan stays inside the current list item: it stops at a lower indentation and,
    going up, at the ``- `` line that starts the item.
    """
    def _inside(line):
        return not line.strip() or len(line) - len(line.lstrip(' ')) >= column

    def _is_policy(line):
        return (match := POLICY_LINE.match(line)) is not None and len(match['lead']) == column

    def _starts_item(line):
        return (match := ITEM_START.match(line)) is not None and len(match.group()) == column

    pos = index + 1
    while pos < len(source) and _inside(source[pos]):
        if _is_policy(source[pos]):
            return True
        pos += 1
    pos = index
    while not _starts_item(source[pos]) and pos > 0 and (
            _inside(source[pos - 1]) or _starts_item(source[pos - 1])):
        pos -= 1
        if _is_policy(source[pos]):
            return True
    return False


def _lookup_digest(match, exact, by_path, across_registries):
    """Return the catalog digest for a matched image line, or None."""
    digest = exact.get(f"{match['name']}:{match['tag']}")
    if digest is None and across_registries:
        candidates = by_path.get(f"{_repo_path(match['name'])}:{match['tag']}", set())
        digest = next(iter(candidates)) if len(candidates) == 1 else None
    return digest


def pin_text(text, image_refs, pull_policy=None, match_across_registries=False):  # pylint: disable=too-many-locals
    """Return (pinned_text, pinned, unpinned, conflicting) for the given manifest text."""
    exact, by_path = _digest_index(image_refs)
    source = text.splitlines(keepends=True)
    lines, pinned, unpinned, conflicting = [], [], [], []
    for index, line in enumerate(source):
        body = line.rstrip('\r\n')
        if not (match := IMAGE_LINE.match(body)):
            lines.append(line)
            continue
        key = f"{match['name']}:{match['tag']}"
        digest = _lookup_digest(match, exact, by_path, match_across_registries)
        if digest is None:
            unpinned.append(key)
            lines.append(line)
            continue
        if match['digest'] and match['digest'] != digest:
            conflicting.append(key)
            lines.append(line)
            continue
        ending = line[len(body):] or '\n'
        lines.append(f"{match['prefix']}{match['quote']}{key}@{digest}{match['quote']}{ending}")
        pinned.append(key)
        column = body.index('image:')
        if pull_policy and not _has_pull_policy(source, index, column):
            lines.append(f"{' ' * column}imagePullPolicy: {pull_policy}{ending}")
    return ''.join(lines), pinned, unpinned, conflicting


def _read(path):
    with open(path, encoding='utf-8') as handle:
        return handle.read()


def _write(module, dest, content):
    directory = os.path.dirname(os.path.abspath(dest))
    fd, tmp_path = tempfile.mkstemp(dir=directory, prefix='.pin_manifest_images.')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(content)
        module.atomic_move(tmp_path, dest)
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def run_module():
    """Run the Ansible module."""
    module = AnsibleModule(
        argument_spec={
            'path': {'type': 'path'},
            'src': {'type': 'path'},
            'dest': {'type': 'path'},
            'mode': {'type': 'raw'},
            'pull_policy': {'type': 'str', 'choices': ['IfNotPresent', 'Always', 'Never']},
            'match_across_registries': {'type': 'bool', 'default': False},
            'image_refs': {'type': 'dict', 'required': True},
        },
        mutually_exclusive=[('path', 'src')],
        required_one_of=[('path', 'src')],
        required_together=[('src', 'dest')],
        supports_check_mode=True,
    )
    source = module.params['path'] or module.params['src']
    dest = module.params['path'] or module.params['dest']
    if not os.path.isfile(source):
        module.fail_json(msg=f"File not found: {source}")

    content, pinned, unpinned, conflicting = pin_text(
        _read(source), module.params['image_refs'], module.params['pull_policy'],
        module.params['match_across_registries'])
    for key in sorted(set(conflicting)):
        module.warn(f"{key} in {source} already has a digest that differs from the catalog; "
                    "left unchanged.")
    changed = not os.path.isfile(dest) or _read(dest) != content
    if changed and not module.check_mode:
        _write(module, dest, content)
    if module.params['mode'] is not None and os.path.exists(dest):
        changed = module.set_mode_if_different(dest, module.params['mode'], changed)

    module.exit_json(changed=changed, pinned=pinned, unpinned=sorted(set(unpinned)),
                     conflicting=sorted(set(conflicting)))


def main():
    """Main entry point."""
    run_module()


if __name__ == "__main__":
    main()
