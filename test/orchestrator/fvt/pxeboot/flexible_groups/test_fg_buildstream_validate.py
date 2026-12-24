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

"""BuildStream validate-stage flexible group integration tests (ER-MAIN-003, FR-10.1).

Mapped test cases:
- TC-FVT-018: FG validation in the BuildStream validate stage (AC-022)
"""

import pytest

from fvt.result import verify_pxeboot
from library.functions import (
    TestLogger,
    check_fg_buildstream_validate,
)
from library.vars import TEST_CASES as TC


@pytest.mark.buildstream
@pytest.mark.fg_lifecycle
@pytest.mark.fvt
@pytest.mark.order(42709)
def test_fg_buildstream_validate(host):
    """TC-FVT-018: Verify flexible group validation in BuildStream validate stage."""
    tc = TC["fg_buildstream_validate"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_fg_buildstream_validate)
