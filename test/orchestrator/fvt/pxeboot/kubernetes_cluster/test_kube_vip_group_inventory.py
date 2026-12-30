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

"""kube_vip_group inventory FVT (ER-ORCH-012).

Story: ER-ORCH-012-haproxy-verification-and-telemetry-alias
ER test-plan case:
  TC-FVT-036  kube_vip_group is blank in multi-subnet mode and holds the VIP in flat mode
"""

import pytest
from library.functions import TestLogger, check_kube_vip_group_inventory
from library.vars import TEST_CASES as TC

from fvt.result import verify_pxeboot


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40934)
def test_kube_vip_group_inventory(host):
    """The generated inventory publishes no stale VIP in multi-subnet mode.

    Covers ER-ORCH-012 TC-FVT-036 (AC-023): in multi-subnet mode kube_vip_group
    is written with a blank address while omnia_config.yml may still hold a
    virtual_ip_address, and the control-plane groups list every control plane.
    In flat mode kube_vip_group holds the floating VIP. Read-only.
    """
    tc = TC["kube_vip_group_inventory"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kube_vip_group_inventory)
