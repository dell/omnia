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

"""Flexible functional group deployed-node validation tests (ER-MAIN-003).

Mapped test cases:
- TC-FVT-001: Expected package list derived from software definition (FR-1.1, AC-001)
- TC-FVT-005: Scoped validation (FR-3.1, AC-007)
- TC-FVT-006: Installed package verification (FR-3.2, AC-002, AC-003, AC-007, AC-008)
- TC-FVT-007: Service and cloud-init verification (FR-3.3, AC-008)
- TC-FVT-008: Unreachable and partial results (FR-3.4, AC-009)
- TC-FVT-010: Validation results and output structure (FR-5.1, AC-009)
- TC-FVT-014: Non-Pulp repositories (FR-7.1, AC-014)
"""

import pytest

from fvt.result import verify_pxeboot
from library.functions import (
    TestLogger,
    check_fg_expected_packages,
    check_fg_installed_packages,
    check_fg_non_pulp_repositories,
    check_fg_scoped_validation,
    check_fg_services_and_cloudinit,
    check_fg_unreachable_and_partial,
    check_fg_validation_results,
)
from library.vars import TEST_CASES as TC


@pytest.mark.buildstream
@pytest.mark.fg_lifecycle
@pytest.mark.fvt
@pytest.mark.order(42701)
def test_fg_expected_packages(host):
    """TC-FVT-001: Derive expected package list from software definition."""
    tc = TC["fg_expected_packages"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_fg_expected_packages)


@pytest.mark.buildstream
@pytest.mark.fg_lifecycle
@pytest.mark.fvt
@pytest.mark.order(42702)
def test_fg_scoped_validation(host):
    """TC-FVT-005: Verify scoped flexible group validation."""
    tc = TC["fg_scoped_validation"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_fg_scoped_validation)


@pytest.mark.buildstream
@pytest.mark.fg_lifecycle
@pytest.mark.fvt
@pytest.mark.order(42703)
def test_fg_installed_packages(host):
    """TC-FVT-006: Verify installed packages on flexible group nodes."""
    tc = TC["fg_installed_packages"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_fg_installed_packages)


@pytest.mark.buildstream
@pytest.mark.fg_lifecycle
@pytest.mark.fvt
@pytest.mark.order(42704)
def test_fg_services_and_cloudinit(host):
    """TC-FVT-007: Verify service health and cloud-init completion."""
    tc = TC["fg_services_and_cloudinit"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_fg_services_and_cloudinit)


@pytest.mark.buildstream
@pytest.mark.fg_lifecycle
@pytest.mark.fvt
@pytest.mark.order(42705)
def test_fg_unreachable_partial(host):
    """TC-FVT-008: Handle unreachable nodes with partial status."""
    tc = TC["fg_unreachable_partial"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_fg_unreachable_and_partial)


@pytest.mark.buildstream
@pytest.mark.fg_lifecycle
@pytest.mark.fvt
@pytest.mark.order(42706)
def test_fg_validation_results(host):
    """TC-FVT-010: Ensure validation results are structured and redacted."""
    tc = TC["fg_validation_results"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_fg_validation_results)


@pytest.mark.buildstream
@pytest.mark.fg_lifecycle
@pytest.mark.fvt
@pytest.mark.order(42707)
def test_fg_non_pulp_repositories(host):
    """TC-FVT-014: Verify validation independence from Pulp."""
    tc = TC["fg_non_pulp_repositories"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_fg_non_pulp_repositories)
