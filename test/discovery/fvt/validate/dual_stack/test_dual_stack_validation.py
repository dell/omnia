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
by running the production L2 validators against crafted inputs.

Test Cases (mapped to ER test plan, 1 test per TC):
- DISCOVERY_FVT_VALIDATE_V004: TC-FVT-001 -- Console accepts hostname,
  IPv4, IPv6 (global unicast and unique-local).
- DISCOVERY_FVT_VALIDATE_V005: TC-FVT-002 -- Invalid console address
  rejected before connection.
- DISCOVERY_FVT_VALIDATE_V006: TC-FVT-003 -- Dual-stack network_spec
  valid; IPv6 fields without dual-stack rejected.
- DISCOVERY_FVT_VALIDATE_V007: TC-FVT-004 -- Invalid IPv6 prefix rejected.
"""

import pytest

from library.functions import (
    TestLogger,
    check_console_address_accepted,
    check_console_address_rejected,
    check_dual_stack_network_spec_valid,
    check_network_spec_rejected,
)
from library.messages import (
    TEST_NAMES,
    TEST_LOG_MSGS as LOG,
)
from library.vars.test_case_vars import TEST_CASES as TC


# =====================================================================
# TC-FVT-001 / V004: Console address accepted (FR-1.1 / AC-001)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20201)
def test_console_address_accepted(host):
    """DISCOVERY_FVT_VALIDATE_V004: hostname, IPv4, IPv6 all accepted."""
    tc = TC["console_address_accepted"]
    tl = TestLogger(TEST_NAMES["console_address_accepted"], tc["id"])

    cases = [
        ("192.168.1.100", "IPv4"),
        ("ome.site.example", "hostname"),
        ("fd00::100", "ULA IPv6"),
        ("2600:1f18::1", "global IPv6"),
    ]
    failures = []
    for value, label in cases:
        result = check_console_address_accepted(value)
        if not result["success"]:
            failures.append(f"{label} '{value}': {result['error']}")

    if failures:
        msg = "; ".join(failures)
        tl.failed(msg)
        assert False, msg
    else:
        tl.passed(LOG["console_address_accepted_ok"].format(
            value=", ".join(v for v, _ in cases)))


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
# TC-FVT-003 / V006: Dual-stack network_spec valid (FR-2.1 / AC-002)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20210)
def test_dual_stack_network_spec_valid(host):
    """DISCOVERY_FVT_VALIDATE_V006: ipv4-only passes, dual-stack passes, ipv6-without-mode rejected."""
    tc = TC["dual_stack_network_spec_valid"]
    tl = TestLogger(TEST_NAMES["dual_stack_network_spec_valid"], tc["id"])

    failures = []

    # Scenario 1: IPv4-only passes
    ipv4_only = {
        "oim_nic_name": "eno1",
        "subnet": "10.0.0.0",
        "netmask_bits": "24",
        "primary_oim_admin_ip": "10.0.0.1",
    }
    r = check_dual_stack_network_spec_valid(ipv4_only)
    if not r["success"]:
        failures.append(f"IPv4-only should pass: {r['error']}")

    # Scenario 2: Dual-stack passes
    dual_stack = {
        "admin_addr_mode": "dual-stack",
        "ipv6_subnet": "fd00::",
        "ipv6_netmask_bits": "64",
        "primary_oim_admin_ipv6": "fd00::150",
    }
    r = check_dual_stack_network_spec_valid(dual_stack)
    if not r["success"]:
        failures.append(f"Dual-stack should pass: {r['error']}")

    # Scenario 3: IPv6 fields without dual-stack rejected
    no_mode = {"ipv6_subnet": "fd00::"}
    r = check_network_spec_rejected(no_mode, expected_keyword="require")
    if not r["success"]:
        failures.append(f"IPv6-without-mode should be rejected: {r['error']}")

    if failures:
        msg = "; ".join(failures)
        tl.failed(msg)
        assert False, msg
    else:
        tl.passed(LOG["dual_stack_ns_valid_ok"])


# =====================================================================
# TC-FVT-004 / V007: Invalid prefix length rejected (FR-2.1 / AC-002)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20213)
def test_invalid_prefix_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V007: empty prefix rejected; OIM IPv6 outside prefix rejected."""
    tc = TC["invalid_prefix_length_rejected"]
    tl = TestLogger(TEST_NAMES["invalid_prefix_length_rejected"], tc["id"])

    failures = []

    # Scenario 1: empty prefix length rejected
    r = check_network_spec_rejected(
        {
            "admin_addr_mode": "dual-stack",
            "ipv6_subnet": "fd00::",
            "ipv6_netmask_bits": "",
            "primary_oim_admin_ipv6": "fd00::150",
        },
        expected_keyword="ipv6_netmask_bits",
    )
    if not r["success"]:
        failures.append(f"Empty prefix should be rejected: {r['error']}")

    # Scenario 2: OIM IPv6 outside prefix rejected
    r = check_network_spec_rejected(
        {
            "admin_addr_mode": "dual-stack",
            "ipv6_subnet": "fd00::",
            "ipv6_netmask_bits": "64",
            "primary_oim_admin_ipv6": "fd01::150",
        },
        expected_keyword="not within",
    )
    if not r["success"]:
        failures.append(f"OIM outside prefix should be rejected: {r['error']}")

    if failures:
        msg = "; ".join(failures)
        tl.failed(msg)
        assert False, msg
    else:
        tl.passed(LOG["prefix_length_invalid_ok"].format(
            value="empty prefix + outside prefix",
            errors="both rejected"))
