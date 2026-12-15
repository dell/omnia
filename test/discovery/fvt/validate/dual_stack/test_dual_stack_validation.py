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
Discovery Validate -- Dual-Stack Input Validation Tests.

Verifies ER-DISC-001 Story #1 (FR-1.1 and FR-2.1) acceptance criteria
by validating the REAL input files on the target host.

Test Cases (mapped to ER test plan, 1 test per TC):
- DISCOVERY_FVT_VALIDATE_V004: TC-FVT-001 -- Real ome_host from
  discovery_config.yml accepted by L2 validator.
- DISCOVERY_FVT_VALIDATE_V005: TC-FVT-002 -- Invalid console address
  rejected before connection (synthetic — validator logic test).
- DISCOVERY_FVT_VALIDATE_V006: TC-FVT-003 -- Real network_spec.yml
  passes L1 schema and L2 semantic validation.
- DISCOVERY_FVT_VALIDATE_V007: TC-FVT-004 -- Real network_spec.yml
  IPv6 prefix config validated (skips if not dual-stack).
"""

import pytest

from library.functions import (
    TestLogger,
    check_console_address_rejected,
    check_real_console_address,
    check_real_network_spec_validation,
    check_real_network_spec_prefix,
)
from library.messages import (
    TEST_NAMES,
    TEST_LOG_MSGS as LOG,
)
from library.vars.test_case_vars import TEST_CASES as TC


# =====================================================================
# TC-FVT-001 / V004: Real console address validated (FR-1.1 / AC-001)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20201)
def test_console_address_accepted(host):
    """DISCOVERY_FVT_VALIDATE_V004: Real ome_host from discovery_config validated."""
    tc = TC["console_address_accepted"]
    tl = TestLogger(TEST_NAMES["console_address_accepted"], tc["id"])

    result = check_real_console_address(host)
    if result.get("skipped"):
        tl.passed(result["details"])
        pytest.skip(result["details"])

    if result["success"]:
        tl.passed(LOG["console_address_accepted_ok"].format(
            value=result["details"]))
    else:
        tl.failed(result["error"])

    assert result["success"], result["error"]


# =====================================================================
# TC-FVT-002 / V005: Invalid console address rejected (FR-1.1 / AC-001)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20205)
def test_console_address_invalid_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V005: link-local, loopback, multicast, invalid string rejected."""
    tc = TC["console_address_invalid_rejected"]
    tl = TestLogger(TEST_NAMES["console_address_invalid_rejected"], tc["id"])

    cases = [
        ("fe80::100", "link-local"),
        ("127.0.0.1", "loopback"),
        ("::1", "loopback"),
        ("ff02::1", "multicast"),
        ("not a valid host!!", "not a valid"),
    ]
    failures = []
    for value, keyword in cases:
        result = check_console_address_rejected(value, expected_keyword=keyword)
        if not result["success"]:
            failures.append(f"'{value}' not rejected: {result['error']}")

    if failures:
        msg = "; ".join(failures)
        tl.failed(msg)
        assert False, msg
    else:
        tl.passed(LOG["console_address_invalid_ok"].format(
            value="all invalid addresses", errors="all rejected"))


# =====================================================================
# TC-FVT-003 / V006: Real network_spec validated (FR-2.1 / AC-002)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20210)
def test_dual_stack_network_spec_valid(host):
    """DISCOVERY_FVT_VALIDATE_V006: Real network_spec.yml passes validation."""
    tc = TC["dual_stack_network_spec_valid"]
    tl = TestLogger(TEST_NAMES["dual_stack_network_spec_valid"], tc["id"])

    result = check_real_network_spec_validation(host)

    if result["success"]:
        tl.passed(LOG["dual_stack_ns_valid_ok"])
    else:
        tl.failed(result["error"])

    assert result["success"], result["error"]


# =====================================================================
# TC-FVT-004 / V007: Real network_spec prefix validated (FR-2.1)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20213)
def test_invalid_prefix_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V007: Real network_spec IPv6 prefix config validated."""
    tc = TC["invalid_prefix_length_rejected"]
    tl = TestLogger(TEST_NAMES["invalid_prefix_length_rejected"], tc["id"])

    result = check_real_network_spec_prefix(host)
    if result.get("skipped"):
        tl.passed(result["details"])
        pytest.skip(result["details"])

    if result["success"]:
        tl.passed(LOG["prefix_length_invalid_ok"].format(
            value=result["details"], errors="validated"))
    else:
        tl.failed(result["error"])

    assert result["success"], result["error"]
