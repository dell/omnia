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

"""Cluster bootstrap and multi-rack resilience FVT cases (ER-ORCH-012).

Story: ER-ORCH-012-external-ip-range-validation (additional coverage)
       TC-FVT-002 and TC-FVT-032 were unowned; added here.
Validates:
  TC-FVT-002  Full cluster bootstrap: all control-plane nodes join; workers join;
              hostname node names match ``kubectl get nodes`` output.
  TC-FVT-032  Whole-rack failure: power off one rack, verify API and service IPs
              stay reachable from surviving racks, etcd keeps quorum.
"""

import pytest
from library.functions import (
    TestLogger,
    check_cluster_bootstrap,
    check_whole_rack_failure_post_evidence,
    check_whole_rack_failure_resilience,
)
from library.vars import TEST_CASES as TC

from fvt.result import verify_pxeboot


# ---------------------------------------------------------------------------
# TC-FVT-002: Full cluster bootstrap
# ---------------------------------------------------------------------------


@pytest.mark.buildstream
@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(40920)
def test_cluster_bootstrap(host):
    """All control-plane and worker nodes join; hostname names match ``kubectl get nodes``.

    Covers ER-ORCH-012 TC-FVT-002: a fresh PXE boot of all configured nodes
    results in every mapped Kubernetes node appearing in ``kubectl get nodes``
    with a Ready status, and the Kubernetes node name matches the HOSTNAME
    column from the PXE mapping (hostname-based cluster identity via
    OpenCHAMI DNS).
    """
    tc = TC["cluster_bootstrap"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_cluster_bootstrap)


# ---------------------------------------------------------------------------
# TC-FVT-032: Whole-rack failure — pre-condition verification
# ---------------------------------------------------------------------------


@pytest.mark.multi_subnet_destructive
@pytest.mark.kubernetes
@pytest.mark.multi_rack
@pytest.mark.order(40921)
def test_whole_rack_failure_resilience(host):
    """Verify pre-conditions for whole-rack failure resilience (TC-FVT-032).

    Covers ER-ORCH-012 TC-FVT-032 (phase 1): verifies that the cluster is
    configured for multi-rack resilience:
    - Control-plane nodes are distributed across at least 2 racks.
    - etcd is healthy on all members.
    - Kubernetes API server is reachable from every rack.
    - Any LoadBalancer service IPs are reachable from every rack.

    This test is DESTRUCTIVE and must be authorized with ``--markers multi_subnet_destructive``.
    After this test passes, the lab operator powers off one rack and runs
    ``test_whole_rack_failure_post_evidence`` to collect post-failure evidence.
    Skipped on flat or single-rack clusters.
    """
    tc = TC["whole_rack_failure_resilience"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_whole_rack_failure_resilience)


# ---------------------------------------------------------------------------
# TC-FVT-032: Whole-rack failure — post-failure evidence (phase 2)
# ---------------------------------------------------------------------------


@pytest.mark.multi_subnet_destructive
@pytest.mark.kubernetes
@pytest.mark.multi_rack
@pytest.mark.order(40922)
def test_whole_rack_failure_post_evidence(host):
    """Collect evidence after one rack is powered off (TC-FVT-032 phase 2).

    Covers ER-ORCH-012 TC-FVT-032 (phase 2): run this test AFTER the lab
    operator has physically powered off one rack to verify:
    - etcd retains quorum and all surviving members become healthy within 5 min.
    - Kubernetes API server responds on surviving-rack nodes.

    This test is DESTRUCTIVE and must be authorized with ``--markers destructive``.
    It is intended to be run immediately after ``test_whole_rack_failure_resilience``
    and after the rack power-off action has been performed.
    """
    tc = TC["whole_rack_failure_post_evidence"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_whole_rack_failure_post_evidence)
