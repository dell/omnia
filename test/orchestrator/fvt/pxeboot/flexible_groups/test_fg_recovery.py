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

"""Flexible functional group recovery validation tests (ER-MAIN-003, FR-4.1).

Mapped test cases:
- TC-FVT-009: Recovery validation run on groups touched by ER-ORCH-009 recovery
"""

import pytest

from fvt.result import verify_pxeboot
from library.functions import (
    TestLogger,
    check_fg_recovery_validation,
)
from library.vars import TEST_CASES as TC


@pytest.mark.buildstream
@pytest.mark.fg_lifecycle
@pytest.mark.fvt
@pytest.mark.order(42708)
def test_fg_recovery_validation(host):
    """TC-FVT-009: Verify flexible group validation after ER-ORCH-009 recovery."""
    tc = TC["fg_recovery_validation"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_fg_recovery_validation)
