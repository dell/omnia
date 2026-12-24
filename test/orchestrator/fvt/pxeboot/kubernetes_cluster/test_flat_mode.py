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

"""Flat-mode (control planes in one subnet) FVT checks (ER-ORCH-012).

Story: ER-ORCH-012-flat-network-regression-verification
ER test-plan cases:
  TC-FVT-007  Flat deployment keeps L2/kube-vip
  TC-FVT-011  Flat-mode VIP as IPv4 address and certificate
"""

import pytest
from library.functions import (
    TestLogger,
    check_flat_mode_resources,
    check_flat_vip_certificate,
)
from library.vars import TEST_CASES as TC

from fvt.result import verify_pxeboot


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40936)
def test_flat_mode_resources(host):
    """A flat cluster has address pools and an L2Advertisement and no BGP resources.

    Covers ER-ORCH-012 TC-FVT-007 (AC-006), read-only. Skipped on a
    multi-subnet cluster.
    """
    tc = TC["flat_mode_resources"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_flat_mode_resources)


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40937)
def test_flat_vip_certificate(host):
    """The kube-vip VIP answers on 6443 and its certificate is valid for the VIP address.

    Covers ER-ORCH-012 TC-FVT-011 (AC-010), read-only. Skipped on a
    multi-subnet cluster, which has no VIP.
    """
    tc = TC["flat_vip_certificate"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_flat_vip_certificate)
