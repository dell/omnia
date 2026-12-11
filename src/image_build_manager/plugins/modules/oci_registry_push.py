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

"""Copy one tag of a local OCI image to the external registry with retry and tag policy."""

import subprocess
import time

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.oci_push import (
    REMEDIATIONS,
    backoff_delay,
    classify_error,
    is_transient,
    tag_action,
)

DOCUMENTATION = r"""
---
module: oci_registry_push
short_description: Push one OCI tag to the external registry and verify the digest
version_added: "2.3.0"
description:
  - Copies one tag from the local registry to the external registry with C(regctl image copy).
  - Retries HTTP 429, 5xx and timeouts with exponential backoff. Other failures are not retried.
  - Applies C(tag_policy). With C(fail_if_exists) a tag that already holds the local digest is left as is,
    and a tag that holds a different digest fails the push. The OS-version tag is never blocked.
  - Reads the remote digest back and fails when it differs from the local digest.
  - Failure messages hold the error class, the target reference and one remediation. They never hold regctl output.
options:
  regctl_bin:
    description: Path to the regctl binary.
    required: true
    type: str
  source_ref:
    description: Local reference to copy from, repository and tag.
    required: true
    type: str
  target_ref:
    description: External reference to copy to, repository and tag.
    required: true
    type: str
  tag_policy:
    description: Behavior for a tag the registry already holds.
    type: str
    choices: [overwrite, fail_if_exists]
    default: overwrite
  os_version_tag:
    description: True when the tag is the OS-version tag, which is always repointed.
    type: bool
    default: false
  retry_count:
    description: Retries after the first attempt for transient failures.
    type: int
    default: 2
  timeout_seconds:
    description: Timeout in seconds for each regctl operation.
    type: int
    default: 300
  backoff_seconds:
    description: Delay after the first failed attempt. It doubles for each further attempt.
    type: int
    default: 2
author:
  - Omnia Team
"""

EXAMPLES = r"""
- name: Push the release tag
  omnia.image_build.oci_registry_push:
    regctl_bin: /usr/local/bin/regctl
    source_ref: "registry:5000/node/rhel-slurm:2.3.0.0"
    target_ref: "harbor.example.com/omnia/node/rhel-slurm:2.3.0.0"
    tag_policy: fail_if_exists
    retry_count: 2
"""

RETURN = r"""
digest:
  description: Digest of the pushed tag, equal to the local digest.
  returned: success
  type: str
action:
  description: C(pushed), or C(skipped) when the tag already held the local digest.
  returned: success
  type: str
attempts:
  description: Number of regctl copy attempts made.
  returned: success
  type: int
"""

PUSH_FAILED_MSG = "OCI push failed (class: {error_class}) for {target}. {remediation}"
TAG_EXISTS_MSG = (
    "OCI push refused (class: tag_exists) for {target}: tag_policy is fail_if_exists. {remediation}"
)


def _regctl(bin_path, args, timeout):
    """Run one regctl command without a shell.

    Args:
        bin_path: Path to the regctl binary.
        args: regctl arguments.
        timeout: Timeout in seconds.

    Returns:
        A tuple of return code, stdout and stderr. A timeout returns code 124.
    """
    try:
        proc = subprocess.run(
            [bin_path, *args], capture_output=True, text=True, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    return proc.returncode, proc.stdout, proc.stderr


def _fail(module, error_class, target):
    """Fail the module with the fixed message of an error class."""
    template = TAG_EXISTS_MSG if error_class == "tag_exists" else PUSH_FAILED_MSG
    module.fail_json(
        msg=template.format(
            error_class=error_class, target=target, remediation=REMEDIATIONS[error_class]
        ),
        error_class=error_class,
    )


def _local_digest(module, params):
    """Return the digest of the local image or fail with its error class."""
    code, out, err = _regctl(
        params["regctl_bin"], ["image", "digest", params["source_ref"]], params["timeout_seconds"]
    )
    if code != 0:
        _fail(module, classify_error(err), params["source_ref"])
    return out.strip()


def _remote_digest(params):
    """Return the digest the target tag resolves to, or an empty string."""
    code, out, _ = _regctl(
        params["regctl_bin"], ["image", "digest", params["target_ref"]], params["timeout_seconds"]
    )
    return out.strip() if code == 0 else ""


def _copy_with_retry(module, params):
    """Copy the tag, retrying transient failures with exponential backoff.

    Args:
        module: The running AnsibleModule.
        params: The module parameters.

    Returns:
        The number of attempts made.
    """
    attempts = params["retry_count"] + 1
    for attempt in range(attempts):
        code, _, err = _regctl(
            params["regctl_bin"],
            ["image", "copy", params["source_ref"], params["target_ref"]],
            params["timeout_seconds"],
        )
        if code == 0:
            return attempt + 1
        error_class = classify_error(err)
        if not is_transient(error_class) or attempt == attempts - 1:
            _fail(module, error_class, params["target_ref"])
        time.sleep(backoff_delay(attempt, params["backoff_seconds"]))
    return attempts


def main():
    """Push one tag and verify the remote digest."""
    module = AnsibleModule(
        argument_spec={
            "regctl_bin": {"type": "str", "required": True},
            "source_ref": {"type": "str", "required": True},
            "target_ref": {"type": "str", "required": True},
            "tag_policy": {
                "type": "str", "default": "overwrite", "choices": ["overwrite", "fail_if_exists"]
            },
            "os_version_tag": {"type": "bool", "default": False},
            "retry_count": {"type": "int", "default": 2},
            "timeout_seconds": {"type": "int", "default": 300},
            "backoff_seconds": {"type": "int", "default": 2},
        },
        supports_check_mode=False,
    )
    params = module.params
    local = _local_digest(module, params)
    action = tag_action(
        params["tag_policy"], params["os_version_tag"], _remote_digest(params), local
    )
    if action == "fail":
        _fail(module, "tag_exists", params["target_ref"])
    if action == "skip":
        module.exit_json(changed=False, digest=local, action="skipped", attempts=0)
    attempts = _copy_with_retry(module, params)
    if _remote_digest(params) != local:
        _fail(module, "digest_mismatch", params["target_ref"])
    module.exit_json(changed=True, digest=local, action="pushed", attempts=attempts)


if __name__ == "__main__":
    main()
