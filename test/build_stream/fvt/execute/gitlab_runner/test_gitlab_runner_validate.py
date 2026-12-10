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

"""Execute GitLab Runner setup verification for BuildStream validate stage.

Covers ER-MAIN-003 FR-10.2, AC-023, TC-FVT-019:
Verifies runner connectivity, active online status, and custom CA trust
across hosted and external GitLab environments.
"""

import pytest

from library.functions import (
    TestLogger,
    check_gitlab_runner_validate_setup,
    report_check,
)
from library.vars import TEST_CASES as TC


@pytest.mark.sanity
@pytest.mark.order(40205)
def test_gitlab_runner_validate_setup(host):
    """Verify GitLab runner connectivity and CA trust for validate stage."""
    tc = TC["gitlab_runner_validate_setup"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_gitlab_runner_validate_setup(host)
    report_check(tl, result)
    assert result["success"], (
        f"{tc['title']} failed: {result.get('error', 'unknown error')}"
    )
