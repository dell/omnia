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
Discovery — Dual-Stack Output Verification Tests (ER-DISC-001).

Reads the **real** discovery output (PXE mapping CSV, discovery report CSV,
network_spec.yml addr_mode, discovery_status.yml mechanism) and validates
the IPv6 columns and statuses per the ER test plan.

DISCOVERY_FVT_EXECUTE_V041: TC-FVT-008 — ADMIN_IPV6/BMC_IPV6 columns in header
DISCOVERY_FVT_EXECUTE_V042: TC-FVT-005 — ADMIN_IPV6 derived from BMC_IPV4
DISCOVERY_FVT_EXECUTE_V043: TC-FVT-007 — Discovery report ADMIN_IPV6_STATUS
DISCOVERY_FVT_EXECUTE_V044: TC-FVT-012 — BMC_IPV6 column per mechanism
"""

import pytest

from library.functions import (
    TestLogger,
    check_ipv6_columns_in_mapping,
    check_admin_ipv6_derivation,
    check_discovery_report_ipv6_status,
    check_bmc_ipv6_column,
)
from library.messages import (
    TEST_NAMES,
    TEST_LOG_MSGS as LOG,
)
from library.vars.test_case_vars import TEST_CASES as TC


@pytest.mark.functional
@pytest.mark.order(40141)
def test_ipv6_columns_in_mapping(host):
    """DISCOVERY_FVT_EXECUTE_V041: TC-FVT-008 — Verify PXE mapping header
    has canonical ADMIN_IPV4, BMC_IPV4, ADMIN_IPV6 and BMC_IPV6 columns,
    and legacy ADMIN_IP/BMC_IP are absent."""
    tc = TC["ipv6_columns_in_mapping"]
    tl = TestLogger(TEST_NAMES["ipv6_columns_in_mapping"], tc["id"])
    result = check_ipv6_columns_in_mapping(host)

    if result["success"]:
        tl.passed(LOG["ipv6_columns_ok"], result["details"])
    else:
        tl.failed(
            LOG["ipv6_columns_missing"].format(error=result["error"]),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(40142)
def test_admin_ipv6_derivation(host):
    """DISCOVERY_FVT_EXECUTE_V042: TC-FVT-005 — Verify ADMIN_IPV6 derived
    from BMC_IPV6 using the formula (ipv6_subnet + last 16 bits of BMC_IPV6)
    in dual-stack mode, or empty in ipv4-only mode."""
    tc = TC["admin_ipv6_derivation"]
    tl = TestLogger(TEST_NAMES["admin_ipv6_derivation"], tc["id"])
    result = check_admin_ipv6_derivation(host)

    addr_mode = result.get("addr_mode", "unknown")
    if result["success"]:
        tl.passed(
            LOG["admin_ipv6_derivation_ok"].format(
                addr_mode=addr_mode, details=result["details"]
            ),
            result["details"],
        )
    else:
        tl.failed(
            LOG["admin_ipv6_derivation_failed"].format(
                addr_mode=addr_mode, error=result["error"]
            ),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(40143)
def test_discovery_report_ipv6_status(host):
    """DISCOVERY_FVT_EXECUTE_V043: TC-FVT-007 — Verify discovery report
    has ADMIN_IPV4, ADMIN_IPV6, ADMIN_IPV6_STATUS columns and each row
    has a valid status per addr_mode."""
    tc = TC["discovery_report_ipv6_status"]
    tl = TestLogger(TEST_NAMES["discovery_report_ipv6_status"], tc["id"])
    result = check_discovery_report_ipv6_status(host)

    addr_mode = result.get("addr_mode", "unknown")
    if result["success"]:
        tl.passed(
            LOG["report_ipv6_status_ok"].format(
                addr_mode=addr_mode, count="all"
            ),
            result["details"],
        )
    else:
        tl.failed(
            LOG["report_ipv6_status_failed"].format(error=result["error"]),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(40144)
def test_bmc_ipv6_column(host):
    """DISCOVERY_FVT_EXECUTE_V044: TC-FVT-012 — Verify BMC_IPV6 column:
    - OME: populated if OME reports IPv6, empty otherwise
    - iDRAC: populated in dual-stack mode, empty in ipv4-only mode
    BMC_IPV4 must remain in a separate column."""
    tc = TC["bmc_ipv6_column"]
    tl = TestLogger(TEST_NAMES["bmc_ipv6_column"], tc["id"])
    result = check_bmc_ipv6_column(host)

    mechanism = result.get("mechanism", "unknown")
    addr_mode = result.get("addr_mode", "unknown")
    if result["success"]:
        tl.passed(
            LOG["bmc_ipv6_ok"].format(
                mechanism=mechanism,
                addr_mode=addr_mode,
                populated=result.get("populated_count", 0),
                empty=result.get("empty_count", 0),
            ),
            result["details"],
        )
    else:
        tl.failed(
            LOG["bmc_ipv6_failed"].format(error=result["error"]),
            result["details"],
        )

    assert result["success"], result["error"]
