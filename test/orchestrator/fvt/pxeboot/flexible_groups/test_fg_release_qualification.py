# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-INPUT-001.3, CG-INPUT-001.5
# ****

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

"""Single-build release qualification and cadence pipeline tests (ER-MAIN-003).

Mapped test cases:
- TC-FVT-013: Minimum release suite on one build (AC-013, FR-6.3)
- TC-FVT-020: Pipeline-level evidence on both GitLab modes (AC-025, FR-10.3)
"""

import pytest

from fvt.result import verify_pxeboot
from library.functions import (
    TestLogger,
    check_fg_pipeline_evidence_dual_gitlab,
    check_fg_release_qualification_single_build,
)
from library.vars import TEST_CASES as TC


@pytest.mark.buildstream
@pytest.mark.fg_release_matrix
@pytest.mark.fvt
@pytest.mark.order(42710)
def test_fg_release_qualification_single_build(host):
    """TC-FVT-013: Verify minimum release suite passes on a single qualifying build."""
    tc = TC["fg_release_qualification_single_build"]
    verify_pxeboot(
        TestLogger(tc["title"], tc["id"]), tc, host, check_fg_release_qualification_single_build
    )


@pytest.mark.buildstream
@pytest.mark.fg_release_matrix
@pytest.mark.fvt
@pytest.mark.order(42711)
def test_fg_pipeline_evidence_dual_gitlab(host):
    """TC-FVT-020: Verify pipeline-level evidence on both hosted and external GitLab modes."""
    tc = TC["fg_pipeline_evidence_dual_gitlab"]
    verify_pxeboot(
        TestLogger(tc["title"], tc["id"]), tc, host, check_fg_pipeline_evidence_dual_gitlab
    )
