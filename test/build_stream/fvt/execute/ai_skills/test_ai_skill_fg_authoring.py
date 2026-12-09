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

"""
Execute AI Skills — Flexible-group catalog authoring and validator-backed verification.

Covers:
- BSM_FVT_EXECUTE_V122: test_ai_skill_fg_authoring (TC-FVT-021, FR-11.1, AC-018)
- BSM_FVT_EXECUTE_V123: test_ai_skill_fg_validator_backed (TC-FVT-022, FR-11.2, AC-019)
"""

import tempfile
import pytest

from library.functions import (
    TestLogger,
    check_ai_skill_fg_authoring,
    check_ai_skill_fg_validator_backed,
    report_check,
)
from library.vars import TEST_CASES as TC

# pylint: disable=unused-argument


@pytest.mark.ai_skills
@pytest.mark.sanity
@pytest.mark.order(40208)
def test_ai_skill_fg_authoring(host):
    """Verify flexible-group catalog authoring skill (TC-FVT-021, FR-11.1, AC-018)."""
    tc = TC["ai_skill_fg_authoring"]
    tl = TestLogger(tc["title"], tc["id"])
    with tempfile.TemporaryDirectory() as workdir:
        res = check_ai_skill_fg_authoring(workdir)
        report_check(tl, res)
        assert res["success"], f"Step failed: {res.get('details')}"


@pytest.mark.ai_skills
@pytest.mark.sanity
@pytest.mark.order(40209)
def test_ai_skill_fg_validator_backed(host):
    """Verify validator-backed catalog output reporting (TC-FVT-022, FR-11.2, AC-019)."""
    tc = TC["ai_skill_fg_validator_backed"]
    tl = TestLogger(tc["title"], tc["id"])
    with tempfile.TemporaryDirectory() as workdir:
        res = check_ai_skill_fg_validator_backed(workdir)
        report_check(tl, res)
        assert res["success"], f"Step failed: {res.get('details')}"
