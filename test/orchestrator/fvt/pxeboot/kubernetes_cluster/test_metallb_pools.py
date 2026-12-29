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

"""MetalLB external pool and BGP session check lab verification (ER-ORCH-012).

Story: ER-ORCH-012-pool-rendering-and-bgp-session-check
Validates:
  TC-FVT-037  One IPAddressPool per pool entry, all listed in the advertisement
  TC-FVT-033  Every planned BGP session of every speaker is established
  TC-FVT-024  Only control-plane nodes announce flat-mode services when workers are elsewhere
"""

import pytest
from library.functions import (
    TestLogger,
    check_metallb_bgp_session_plan,
    check_metallb_l2_announcers,
    check_metallb_pools,
)
from library.vars import TEST_CASES as TC

from fvt.result import verify_pxeboot


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40931)
def test_metallb_pools(host):
    """One IPAddressPool per pool entry, listed in the advertisement of the mode.

    Covers ER-ORCH-012 TC-FVT-037 in flat and multi-subnet mode: the live pools
    are the pools declared in omnia_config.yml with their addresses and
    autoAssign, and the L2Advertisement or BGPAdvertisement lists every pool.
    """
    tc = TC["metallb_pools"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_metallb_pools)


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40932)
def test_metallb_bgp_session_plan(host):
    """Every planned BGP session of every speaker is established.

    Covers ER-ORCH-012 TC-FVT-033: the published session plan lists every
    speaker with its ToR address and the FRR daemon of each speaker reports the
    session as Established. Skipped on flat clusters.
    """
    tc = TC["metallb_bgp_session_plan"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_metallb_bgp_session_plan)


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40933)
def test_metallb_l2_announcers(host):
    """Only control-plane nodes announce flat-mode services when workers are elsewhere.

    Covers ER-ORCH-012 TC-FVT-024 (AC-024): with the control planes in one
    subnet and workers in other subnets, every L2Advertisement is limited to
    control-plane nodes and every LoadBalancer service is announced from one.
    Skipped on multi-subnet clusters and when all nodes share the subnet.
    """
    tc = TC["metallb_l2_announcers"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_metallb_l2_announcers)
