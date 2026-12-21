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

"""Multi-subnet NFT cases for ER-ORCH-012.

Story: ER-ORCH-012-external-ip-range-validation (additional unowned coverage)
Validates:
  TC-NFT-001  Scale validation at the 50-node NFR-1 target:
              validation completes ≤60s; mapping >50 nodes is rejected;
              duplicate admin IP is rejected.
  TC-NFT-004  Control-plane etcd stability: one CP node restarts;
              node-local endpoint stays reachable on workers throughout;
              etcd healthy within 5 min.
  TC-NFT-007  No bootstrap token or credential in logs; every
              credential-handling Ansible task has ``no_log: true``.
"""

import pytest
from library.functions import (
    TestLogger,
    check_etcd_stability_during_cp_restart,
    check_multi_subnet_scale_validation,
    check_no_credentials_in_logs,
)
from library.vars import TEST_CASES as TC

from nft.result import verify_nft


# ---------------------------------------------------------------------------
# TC-NFT-001: Scale validation at the 50-node NFR-1 target
# ---------------------------------------------------------------------------


@pytest.mark.nft
@pytest.mark.scale
@pytest.mark.order(60030)
def test_multi_subnet_scale_validation(host):
    """Scale validation: completes ≤60s; mapping >50 nodes rejected; duplicate IP rejected.

    Covers ER-ORCH-012 TC-NFT-001:
    (a) The ``--tags validate`` phase completes within the 60-second NFR-1 budget.
    (b) A mapping with more than 50 Kubernetes nodes is rejected.
    (c) A mapping with a duplicate admin IP is rejected.
    """
    tc = TC["multi_subnet_scale_validation"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_nft(test_log, tc, host, check_multi_subnet_scale_validation)


# ---------------------------------------------------------------------------
# TC-NFT-004: Control-plane etcd stability during restart
# ---------------------------------------------------------------------------


@pytest.mark.nft
@pytest.mark.destructive
@pytest.mark.resilience
@pytest.mark.order(60031)
def test_etcd_stability_during_cp_restart(host):
    """CP node reboot: node-local endpoint stays up; etcd healthy ≤5 min.

    Covers ER-ORCH-012 TC-NFT-004: one non-primary control-plane node is
    rebooted; the node-local HAProxy endpoint on worker nodes in every rack
    remains reachable throughout; after the reboot etcd becomes healthy within
    ETCD_HEALTH_WAIT_TIMEOUT_SECONDS (300 s = 5 min).

    This test is DESTRUCTIVE (reboots a CP node) and requires the
    ``--markers destructive`` flag. It is skipped on flat clusters or clusters
    with fewer than 2 control-plane nodes.
    """
    tc = TC["etcd_stability_during_cp_restart"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_nft(test_log, tc, host, check_etcd_stability_during_cp_restart)


# ---------------------------------------------------------------------------
# TC-NFT-007: No credential in logs; no_log on credential tasks
# ---------------------------------------------------------------------------


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(60032)
def test_no_credentials_in_logs(host):
    """No bootstrap token or credential in logs; no_log on all credential tasks.

    Covers ER-ORCH-012 TC-NFT-007:
    (a) Static grep over deployed Ansible task files: every task that handles
        a credential key (password, token, secret, api_key, private_key) must
        carry ``no_log: true``.
    (b) Scan the Orchestrator log directory for lines matching credential
        patterns (bootstrap token, kubeadm --token, password in plain text).
    Both checks must pass for this case to pass.
    """
    tc = TC["no_credentials_in_logs"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_nft(test_log, tc, host, check_no_credentials_in_logs)
