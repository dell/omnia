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

Parent issue: #6125
Story: ER-ORCH-012-external-ip-range-validation (additional unowned coverage)
Validates:
  TC-NFT-001  Scale validation performance (NFR-1/AC-017):
              ``--tags validate`` completes ≤60s; large mapping accepted;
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
    """Scale validation: completes ≤60s; large mapping accepted; duplicate IP rejected.

    Covers ER-ORCH-012 TC-NFT-001 (NFR-1 / AC-017):
    (a) The ``--tags validate`` phase completes within the 60-second budget.
    (b) A mapping larger than the 50-node reference envelope is ACCEPTED
        (AC-017: no node-count ceiling; 50 nodes is a reference example, not a limit).
    (c) A mapping with a duplicate admin IP is rejected naming the duplicate.
    """
    tc = TC["multi_subnet_scale_validation"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_nft(test_log, tc, host, check_multi_subnet_scale_validation)


# ---------------------------------------------------------------------------
# TC-NFT-004: Control-plane etcd stability during restart
# ---------------------------------------------------------------------------


@pytest.mark.nft
@pytest.mark.multi_subnet_destructive
@pytest.mark.resilience
@pytest.mark.order(60031)
def test_etcd_stability_during_cp_restart(host):
    """TC-NFT-004: CP node reboot — node-local endpoint stays up; etcd healthy ≤5 min.

    Reboots one non-primary CP node; HAProxy endpoint on each worker rack must
    remain reachable throughout; etcd healthy within ETCD_HEALTH_WAIT_TIMEOUT_SECONDS.
    Requires ``--markers multi_subnet_destructive`` (dedicated opt-in marker,
    separate from @pytest.mark.destructive to avoid affecting existing cleanup FVTs).
    Skipped on flat clusters or clusters with fewer than 2 control-plane nodes.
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
