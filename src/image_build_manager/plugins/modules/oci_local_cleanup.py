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
# Applicable rules used: CG-CONFIG-001.5, CG-INPUT-001.5, CG-INPUT-001.3,
# CG-DESER-001.1, CG-SECRETS-001.5
# ****

"""Delete the tags a run wrote from the local registry, never by digest alone."""

import json
import subprocess

from ansible.module_utils.basic import AnsibleModule

DOCUMENTATION = r"""
---
module: oci_local_cleanup
short_description: Remove a run's tags from the local registry
version_added: "2.3.0"
description:
  - Removes each tag by name with C(regctl tag rm), only while it still resolves to the digest the run recorded.
    A tag that another run repointed is kept.
  - Removes a manifest with C(regctl manifest rm) only when no remaining tag of the repository resolves to it.
  - Then removes the repository's links to the config and layers that only the removed manifest used, with
    C(regctl blob delete). Garbage collection removes the data but not the links, and a later push would
    then skip those blobs. Links still used by a remaining manifest are kept.
  - With C(all_tags) every tag of the repository is removed, which is used for the shared base image.
  - Errors are reported in C(errors) and never fail the module.
options:
  regctl_bin:
    description: Path to the regctl binary.
    type: str
    required: true
  repo:
    description: Local repository, for example C(registry:5000/node/rhel-slurm).
    type: str
    required: true
  tags:
    description: Tags this run wrote.
    type: list
    elements: str
    default: []
  digest:
    description: Digest this run recorded for its tags. Required unless C(all_tags).
    type: str
    default: ""
  all_tags:
    description: Remove every tag of the repository, ignoring C(tags) and C(digest).
    type: bool
    default: false
  timeout_seconds:
    description: Timeout in seconds for each regctl operation.
    type: int
    default: 60
author:
  - Omnia Team
"""

EXAMPLES = r"""
- name: Remove the run's tags
  omnia.image_build.oci_local_cleanup:
    regctl_bin: /usr/local/bin/regctl
    repo: "registry:5000/node/rhel-slurm"
    tags: ["10.0", "2.3.0.0"]
    digest: "sha256:abc"
"""

RETURN = r"""
removed_tags:
  description: Tags removed.
  returned: always
  type: list
kept_tags:
  description: Tags kept because another run repointed them.
  returned: always
  type: list
manifests_removed:
  description: Digests whose manifest was removed.
  returned: always
  type: list
links_removed:
  description: Config and layer digests whose link to the repository was removed.
  returned: always
  type: list
all_removed:
  description: True when every requested tag is gone and no error occurred.
  returned: always
  type: bool
errors:
  description: Failed operations, with return codes only.
  returned: always
  type: list
"""


def _regctl(params, args):
    """Run one regctl command without a shell and return (return code, stdout)."""
    try:
        proc = subprocess.run(
            [params["regctl_bin"], *args], capture_output=True, text=True,
            timeout=params["timeout_seconds"], check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, ""
    return proc.returncode, proc.stdout


def _digest(params, tag):
    """Return the digest a tag resolves to, or an empty string."""
    code, out = _regctl(params, ["image", "digest", f"{params['repo']}:{tag}"])
    return out.strip() if code == 0 else ""


def _tags(params):
    """Return every tag of the repository, or None when the list cannot be read."""
    code, out = _regctl(params, ["tag", "ls", params["repo"]])
    return out.split() if code == 0 else None


def _manifest_blobs(params, digest):
    """Return the config and layer digests of a manifest, or None when it cannot be read."""
    ref = f"{params['repo']}@{digest}"
    code, out = _regctl(params, ["manifest", "get", ref, "--format", "{{json .}}"])
    if code != 0:
        return None
    try:
        doc = json.loads(out)
        return {doc["config"]["digest"], *(layer["digest"] for layer in doc["layers"])}
    except (ValueError, KeyError, TypeError):
        return None


def _read_blobs(params, digests):
    """Map each manifest digest to its blobs, or return None when any manifest cannot be read."""
    blobs = {}
    for digest in digests:
        found = _manifest_blobs(params, digest)
        if found is None:
            return None
        blobs[digest] = found
    return blobs


def _remove_tags(params, targets):
    """Remove the tags that still resolve to the recorded digest.

    Return the removed tags, the kept tags, the errors and the digests the removed tags freed.
    """
    removed, kept, errors, freed = [], [], [], set()
    for tag in targets:
        current = _digest(params, tag)
        if not current:
            continue
        if not params["all_tags"] and current != params["digest"]:
            kept.append(tag)
            continue
        code, _ = _regctl(params, ["tag", "rm", f"{params['repo']}:{tag}"])
        if code == 0:
            removed.append(tag)
            freed.add(current)
        else:
            errors.append(f"tag rm {tag}: rc={code}")
    return removed, kept, errors, freed


def _unlink_blobs(params, blobs):
    """Remove the repository's links to the given blobs. Return the removed links and errors."""
    removed, errors = [], []
    for blob in sorted(blobs):
        code, _ = _regctl(params, ["blob", "delete", params["repo"], blob])
        if code == 0:
            removed.append(blob)
        else:
            errors.append(f"blob delete {blob[:19]}: rc={code}")
    return removed, errors


def _remove_manifests(params, freed):
    """Remove manifests nothing references any more, then the repository's links only they used.

    Links that a remaining manifest still uses are kept. Nothing is removed when a manifest
    cannot be read. Return the removed manifests, the removed links, the errors that leave the
    images in place, and the link errors.
    """
    if (remaining := _tags(params)) is None:
        return [], [], ["tag ls: could not read the tags, manifests are kept"], []
    still_used = {_digest(params, tag) for tag in remaining} - {""}
    candidates = sorted(freed - still_used)
    blobs = _read_blobs(params, sorted(still_used | set(candidates)))
    if blobs is None:
        return [], [], ["manifest get: a manifest could not be read, nothing removed"], []
    keep = set().union(*(blobs[digest] for digest in still_used))
    manifests, unlink, errors = [], set(), []
    for digest in candidates:
        code, _ = _regctl(params, ["manifest", "rm", f"{params['repo']}@{digest}"])
        if code == 0:
            manifests.append(digest)
            unlink |= blobs[digest]
        else:
            errors.append(f"manifest rm {digest}: rc={code}")
            keep |= blobs[digest]
    links, link_errors = _unlink_blobs(params, unlink - keep)
    return manifests, links, errors, link_errors


def run_cleanup(params):
    """Remove the requested tags, the manifests nothing references any more, and their unused links.

    Args:
        params: The module parameters.

    Returns:
        A dict with ``removed_tags``, ``kept_tags``, ``manifests_removed``, ``links_removed``,
        ``all_removed`` and ``errors``.
    """
    targets = list(params["tags"])
    if params["all_tags"]:
        targets = _tags(params)
        if targets is None:
            return {"removed_tags": [], "kept_tags": [], "manifests_removed": [],
                    "links_removed": [], "all_removed": False,
                    "errors": ["tag ls: could not read the tags"]}
    removed, kept, errors, freed = _remove_tags(params, targets)
    manifests, links, image_errors, link_errors = _remove_manifests(params, freed)
    return {
        "removed_tags": removed, "kept_tags": kept, "manifests_removed": manifests,
        "links_removed": links, "all_removed": not errors and not image_errors and not kept,
        "errors": errors + image_errors + link_errors,
    }


def main():
    """Run the cleanup and report the outcome."""
    module = AnsibleModule(
        argument_spec={
            "regctl_bin": {"type": "str", "required": True},
            "repo": {"type": "str", "required": True},
            "tags": {"type": "list", "elements": "str", "default": []},
            "digest": {"type": "str", "default": ""},
            "all_tags": {"type": "bool", "default": False},
            "timeout_seconds": {"type": "int", "default": 60},
        },
        supports_check_mode=False,
    )
    params = module.params
    if not params["all_tags"] and not params["digest"]:
        module.fail_json(msg="digest is required unless all_tags is set")
    result = run_cleanup(params)
    module.exit_json(changed=bool(result["removed_tags"]), **result)


if __name__ == "__main__":
    main()
