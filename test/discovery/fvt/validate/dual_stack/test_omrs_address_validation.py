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
Discovery Validate -- OMRS Console Address Validation Tests.

Verifies ER-DISC-001 Story #2 (FR-1.2 / AC-001) acceptance criteria
by validating the REAL omrs_host from discovery_config.yml and verifying
URL bracketing for the OMRS /api/v1 prefix.

Test Cases (mapped to ER test plan, 1 test per TC):
- DISCOVERY_FVT_VALIDATE_V008: TC-FVT-013 -- Real omrs_host from
  discovery_config.yml accepted by L2 validator (skips if not configured).
- DISCOVERY_FVT_VALIDATE_V009: TC-FVT-013 -- Invalid OMRS console address
  rejected before connection (synthetic -- validator logic test).
- DISCOVERY_FVT_VALIDATE_V010: TC-FVT-013 -- OMRS IPv6 URL uses brackets
  with /api/v1 prefix (synthetic -- code-path test).
"""

import pytest

from library.functions import (
    TestLogger,
    check_console_address_rejected,
    check_omrs_ipv6_url_bracketed,
    check_real_omrs_console_address,
)
from library.messages import (
    TEST_NAMES,
    TEST_LOG_MSGS as LOG,
)
from library.vars.test_case_vars import TEST_CASES as TC


# =====================================================================
# TC-FVT-013 / V008: Real OMRS console address validated (FR-1.2)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20215)
def test_omrs_console_address_accepted(host):
    """DISCOVERY_FVT_VALIDATE_V008: Real omrs_host from discovery_config validated."""
    tc = TC["omrs_console_address_accepted"]
    tl = TestLogger(TEST_NAMES["omrs_console_address_accepted"], tc["id"])

    result = check_real_omrs_console_address(host)
    if result.get("skipped"):
        tl.passed(result["details"])
        pytest.skip(result["details"])

    if result["success"]:
        tl.passed(LOG["omrs_address_accepted_ok"].format(
            value=result["details"]))
    else:
        tl.failed(result["error"])

    assert result["success"], result["error"]


# =====================================================================
# TC-FVT-013 / V009: Invalid OMRS console address rejected (FR-1.2)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20219)
def test_omrs_console_address_invalid_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V009: link-local, loopback, multicast, invalid rejected for omrs_ip."""
    tc = TC["omrs_console_address_invalid_rejected"]
    tl = TestLogger(
        TEST_NAMES["omrs_console_address_invalid_rejected"], tc["id"]
    )

    cases = [
        ("fe80::101", "link-local"),
        ("127.0.0.1", "loopback"),
        ("::1", "loopback"),
        ("ff02::2", "multicast"),
        ("not a host", "not a valid"),
    ]
    failures = []
    for value, keyword in cases:
        result = check_console_address_rejected(
            value, expected_keyword=keyword, mechanism="omrs"
        )
        if not result["success"]:
            failures.append(f"'{value}' not rejected: {result['error']}")

    if failures:
        msg = "; ".join(failures)
        tl.failed(msg)
        assert False, msg
    else:
        tl.passed(LOG["omrs_address_invalid_ok"].format(
            value="all invalid addresses", errors="all rejected"))


# =====================================================================
# TC-FVT-013 / V010: OMRS IPv6 URL bracketing (FR-1.2 / AC-001)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20224)
def test_omrs_ipv6_url_bracketing(host):
    """DISCOVERY_FVT_VALIDATE_V010: IPv6 bracketed, IPv4/hostname not bracketed."""
    tc = TC["omrs_ipv6_url_bracketed"]
    tl = TestLogger(TEST_NAMES["omrs_ipv6_url_bracketed"], tc["id"])

    cases = [
        ("fd00::101", "https://[fd00::101]", "https://[fd00::101]/api/v1"),
        ("192.168.1.101", "https://192.168.1.101", "https://192.168.1.101/api/v1"),
        ("omrs.omnia.test", "https://omrs.omnia.test", "https://omrs.omnia.test/api/v1"),
    ]
    failures = []
    for ip, exp_base, exp_api in cases:
        result = check_omrs_ipv6_url_bracketed(
            ip=ip, expected_base=exp_base, expected_api=exp_api
        )
        if not result["success"]:
            failures.append(f"'{ip}': {result['error']}")

    if failures:
        msg = "; ".join(failures)
        tl.failed(msg)
        assert False, msg
    else:
        tl.passed(LOG["omrs_ipv6_url_ok"].format(
            url="all 3 URL forms correct"))
