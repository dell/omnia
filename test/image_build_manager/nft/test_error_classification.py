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

Three faults are injected with the real regctl binary against read-only endpoints. The
remaining classes use the error text regctl and Harbor return for them. No network or
registry configuration is changed.
"""

import re

import pytest

from library.functions import TestLogger
from library.functions.nft_oci_func import (
    FAULT_TEXT,
    UNMATCHED_TEXT,
    classify,
    real_fault,
    regctl_available,
    remediation,
)
from library.vars import TEST_CASES as TC

CREDENTIAL = re.compile(r"password|secret|token", re.IGNORECASE)
REAL_FAULTS = [
    (("image", "digest", "127.0.0.1:1/omnia-fvt/missing:1"), "connect"),
    (("image", "digest", "omnia-fvt-no-such-host.invalid:5000/omnia-fvt/missing:1"), "dns"),
    (("image", "digest", "localhost:5000/omnia-fvt-missing/image:1"), "not_found"),
]


@pytest.mark.nft
@pytest.mark.resilience
@pytest.mark.order(511)
@pytest.mark.parametrize("args, expected", REAL_FAULTS)
def test_real_fault_yields_one_class(args, expected):
    """A real regctl fault maps to exactly one class, with a remediation and no credential word."""
    tc = TC["nft_error_classification"]
    tl = TestLogger(tc["title"], tc["id"])
    if not regctl_available():
        pytest.skip("podman or regctl is not installed")
    return_code, text = real_fault(args)
    error_class = classify(text)
    ok = return_code != 0 and error_class == expected and not CREDENTIAL.search(remediation(error_class))
    if ok:
        tl.passed(f"{args[-1]} -> {error_class}")
    else:
        tl.failed(f"{args[-1]} -> {error_class} (expected {expected}, rc={return_code})")
    assert ok, f"{error_class!r} != {expected!r}: {text[:120]}"


@pytest.mark.nft
@pytest.mark.resilience
@pytest.mark.order(512)
@pytest.mark.parametrize("expected, text", sorted(FAULT_TEXT.items()))
def test_injected_fault_yields_one_class(expected, text):
    """An injected fault text maps to exactly one class with a remediation."""
    tc = TC["nft_error_classification"]
    tl = TestLogger(tc["title"], tc["id"])
    error_class = classify(text)
    ok = error_class == expected and bool(remediation(error_class))
    if ok:
        tl.passed(f"{expected} -> {error_class}")
    else:
        tl.failed(f"{expected} -> {error_class}")
    assert ok, f"{error_class!r} != {expected!r}"


@pytest.mark.nft
@pytest.mark.resilience
@pytest.mark.order(513)
def test_unmatched_failure_is_reported_as_unknown():
    """A failure that matches no class is reported as unknown, with its text not echoed."""
    tc = TC["nft_error_classification"]
    tl = TestLogger(tc["title"], tc["id"])
    error_class = classify(UNMATCHED_TEXT)
    ok = error_class == "unknown" and remediation("unknown") == "Check the registry logs."
    if ok:
        tl.passed("unmatched failure -> unknown")
    else:
        tl.failed(f"unmatched failure -> {error_class}")
    assert ok, error_class
