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
  TC-FVT-039  The legacy pool first-pool and the service addresses are kept
"""

import pytest
from library.functions import (
    TestLogger,
    check_metallb_bgp_session_plan,
    check_metallb_legacy_pool_upgrade,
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
def test_metallb_legacy_pool_upgrade(host):
    """A legacy single range keeps first-pool and the service addresses.

    Covers ER-ORCH-012 TC-FVT-039: with only pod_external_ip_range set, exactly
    one pool named first-pool exists, the advertisement lists it and every
    LoadBalancer address lies in it. Skipped when the pool list is used.
    """
    tc = TC["metallb_legacy_pool_upgrade"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_metallb_legacy_pool_upgrade)
