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

"""Integration matrix combinations verification tests (ER-MAIN-003, FR-6.1).

Mapped test case:
- TC-FVT-011: Integration matrix combinations (AC-011)
"""

import pytest

from fvt.result import verify_pxeboot
from library.functions import (
    TestLogger,
    check_fg_active_deployment_cell,
    check_fg_integration_matrix,
)
from library.vars import TEST_CASES as TC


@pytest.mark.buildstream
@pytest.mark.fg_release_matrix
@pytest.mark.fvt
@pytest.mark.order(42710)
def test_fg_integration_matrix(host):
    """TC-FVT-011: Verify integration matrix combinations across modes and architectures."""
    tc = TC["fg_integration_matrix"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_fg_integration_matrix)


@pytest.mark.fg_environment
@pytest.mark.fvt
@pytest.mark.order(42712)
def test_fg_active_deployment_cell(host):
    """TC-FVT-011 (live cell): Verify the deployed combination and architecture on the build."""
    tc = TC["fg_active_deployment_cell"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_fg_active_deployment_cell)
