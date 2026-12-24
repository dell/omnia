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

"""Existing-cluster mode guard FVT (ER-ORCH-012).

Story: ER-ORCH-012-flat-network-regression-verification
ER test-plan case:
  TC-FVT-016  Run against an existing cluster in a different mode fails closed
"""

import pytest
from library.functions import TestLogger, check_existing_cluster_mode_guard
from library.vars import TEST_CASES as TC

from fvt.result import verify_pxeboot


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40935)
def test_existing_cluster_mode_guard(host):
    """The guard accepts the recorded mode and would stop a run in the other mode.

    Covers ER-ORCH-012 TC-FVT-016 (AC-020), read-only: the cluster markers of
    every Kubernetes node are read from the Kubernetes NFS share and the
    product's guard decision is applied to them. The derived mode matches every
    marker, the opposite mode flags every initialized node, and a marker without
    a recorded mode proceeds as a legacy flat cluster. Skipped on a new
    deployment that has no marker yet.
    """
    tc = TC["existing_cluster_mode_guard"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_existing_cluster_mode_guard)
