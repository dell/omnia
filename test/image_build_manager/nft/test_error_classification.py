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
# Applicable rules used: CG-DOCKER-001.4, CG-DOCKER-001.2
# ****
"""TC-NFT-008: each registry fault yields exactly one error class with its remediation.

Three faults are injected with the real regctl binary against read-only endpoints:
a closed local port (connect), an invalid host name (dns) and a missing repository on
the local registry (not_found). The remaining classes use the error text regctl and
Harbor return for them. No network or registry configuration is changed.
"""

import os
import re
import shutil
import subprocess

import ansible.module_utils
import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
MODULE_UTILS_DIR = os.path.join(REPO_ROOT, "src", "image_build_manager", "plugins", "module_utils")
if MODULE_UTILS_DIR not in ansible.module_utils.__path__:
    ansible.module_utils.__path__.append(MODULE_UTILS_DIR)

# pylint: disable=wrong-import-position
from ansible.module_utils.oci_push import REMEDIATIONS, classify_error  # noqa: E402

REGCTL = shutil.which("regctl") or "/usr/local/bin/regctl"
CREDENTIAL = re.compile(r"password|secret|token", re.IGNORECASE)
INJECTED = {
    "auth": "unauthorized: authentication required (HTTP 401)",
    "forbidden": "denied: requested access to the resource is denied (HTTP 403)",
    "quota": "insufficient storage: quota exceeded (HTTP 507)",
    "immutable_tag": "tag is immutable: cannot overwrite (HTTP 412)",
    "timeout": (
        "Get https://registry.example.com/v2/: context deadline exceeded "
        "(Client.Timeout exceeded)"
    ),
}


def _regctl_stderr(*args):
    """Run regctl read-only and return its stderr, or skip when the binary is missing."""
    if not os.path.exists(REGCTL):
        pytest.skip("regctl is not installed")
    result = subprocess.run([REGCTL, *args], capture_output=True, text=True, timeout=60, check=False)
    assert result.returncode != 0, "the injected fault did not fail"
    return result.stderr + result.stdout


@pytest.mark.nft
@pytest.mark.parametrize("args, expected", [
    (("image", "digest", "127.0.0.1:1/omnia-fvt/missing:1"), "connect"),
    (("image", "digest", "omnia-fvt-no-such-host.invalid:5000/omnia-fvt/missing:1"), "dns"),
    (("image", "digest", "localhost:5000/omnia-fvt-missing/image:1"), "not_found"),
])
def test_real_fault_yields_one_class(args, expected):
    """A real regctl failure maps to exactly one class with a remediation and no credential."""
    text = _regctl_stderr(*args)
    error_class = classify_error(text)
    assert error_class == expected, f"{error_class!r} != {expected!r}: {text[:120]}"
    assert REMEDIATIONS[error_class]
    assert not CREDENTIAL.search(REMEDIATIONS[error_class])


@pytest.mark.nft
@pytest.mark.parametrize("expected, text", sorted(INJECTED.items()))
def test_injected_fault_yields_one_class(expected, text):
    """An injected fault text maps to exactly one class with a remediation."""
    error_class = classify_error(text)
    assert error_class == expected, f"{error_class!r} != {expected!r}"
    assert REMEDIATIONS[error_class]


@pytest.mark.nft
def test_unmatched_failure_is_reported_as_unknown():
    """A failure that matches no class is reported as unknown, without the text."""
    assert classify_error("something unexpected happened") == "unknown"
    assert REMEDIATIONS["unknown"] == "Check the registry logs."
