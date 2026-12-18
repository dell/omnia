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
Discovery Validate -- iDRAC BMC_IPV6 Tests.

Verifies ER-DISC-001 Story #3 (FR-1.3 / AC-001) acceptance criteria
by reading the REAL PXE mapping from the target host output directory.

The iDRAC mechanism (formerly Magellan) reads BMC_IPV6 from the Redfish
EthernetInterfaces. In dual-stack mode the column is populated and
ADMIN_IPV6 / IB_IPV6 are derived from it; in ipv4-only mode the IPv6
columns are empty.

Test Cases (mapped to ER test plan, 1 test per TC):
- DISCOVERY_FVT_VALIDATE_V011: TC-FVT-014 -- iDRAC BMC_IPV6, ADMIN_IPV6
  and IB_IPV6 follow admin_addr_mode (skips if mechanism is not idrac).
- DISCOVERY_FVT_VALIDATE_V012: TC-FVT-014 -- Real PXE mapping header
  includes ADMIN_IPV6 and BMC_IPV6 in canonical order with 15 columns.
"""

import pytest

from library.functions import (
    TestLogger,
    check_real_idrac_bmc_ipv6,
    check_real_canonical_header,
)
from library.messages import (
    TEST_NAMES,
    TEST_LOG_MSGS as LOG,
)
from library.vars.test_case_vars import TEST_CASES as TC


# =====================================================================
# TC-FVT-014 / V011: Real iDRAC BMC_IPV6 check (FR-1.3 / AC-001)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20227)
def test_idrac_bmc_ipv6(host):
    """DISCOVERY_FVT_VALIDATE_V011: Real PXE mapping BMC_IPV6 follows admin_addr_mode for iDRAC."""
    tc = TC["idrac_bmc_ipv6"]
    tl = TestLogger(TEST_NAMES["idrac_bmc_ipv6"], tc["id"])

    result = check_real_idrac_bmc_ipv6(host)
    if result.get("skipped"):
        tl.passed(result["details"])
        pytest.skip(result["details"])

    if result["success"]:
        tl.passed(LOG["idrac_bmc_ipv6_ok"].format(service_tag="all"))
    else:
        tl.failed(result["error"])

    assert result["success"], result["error"]


# =====================================================================
# TC-FVT-014 / V012: Real canonical header layout (FR-3.3 / AC-005)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20230)
def test_canonical_header_layout(host):
    """DISCOVERY_FVT_VALIDATE_V012: Real PXE mapping header has correct layout."""
    tc = TC["magellan_canonical_header_layout"]
    tl = TestLogger(TEST_NAMES["magellan_canonical_header_layout"], tc["id"])

    result = check_real_canonical_header(host)

    if result["success"]:
        tl.passed(LOG["magellan_header_layout_ok"])
    else:
        tl.failed(result["error"])

    assert result["success"], result["error"]
