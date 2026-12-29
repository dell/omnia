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

"""Execute GitLab hosted and external parity verification for BuildStream validate stage.

Covers ER-MAIN-003 FR-10.2, AC-023, TC-FVT-019:
- Verifies equivalent console test summary and log query behavior across modes.
- Verifies validate stage result immutability when token expires post-start.
"""

import pytest

from library.functions import (
    TestLogger,
    check_gitlab_hosted_external_parity,
    check_gitlab_token_expiry_resilience,
    report_check,
)
from library.vars import TEST_CASES as TC


@pytest.mark.sanity
@pytest.mark.order(40206)
def test_gitlab_hosted_external_parity(host):
    """Verify hosted and external GitLab validate stage parity."""
    tc = TC["gitlab_hosted_external_parity"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_gitlab_hosted_external_parity(host)
    if result.get("blocked_reason"):
        pytest.skip(result["blocked_reason"])
    report_check(tl, result)
    assert result["success"], (
        f"{tc['title']} failed: {result.get('error', 'unknown error')}"
    )


@pytest.mark.sanity
@pytest.mark.order(40207)
def test_gitlab_token_expiry_resilience(host):
    """Verify validate stage result resilience on external GitLab token expiry."""
    tc = TC["gitlab_token_expiry_resilience"]
    tl = TestLogger(tc["title"], tc["id"])
    result = check_gitlab_token_expiry_resilience(host)
    if result.get("blocked_reason"):
        pytest.skip(result["blocked_reason"])
    report_check(tl, result)
    assert result["success"], (
        f"{tc['title']} failed: {result.get('error', 'unknown error')}"
    )
