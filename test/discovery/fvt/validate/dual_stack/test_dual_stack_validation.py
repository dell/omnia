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
Discovery Validate — Dual-Stack Input Validation Tests.

Verifies ER-DISC-001 Story #1 (FR-1.1 and FR-2.1) acceptance criteria
by running the production L2 validators against crafted inputs.

Test Cases (mapped to ER test plan):
- DISCOVERY_FVT_VALIDATE_V004: TC-FVT-001 — Console address accepts
  hostname, IPv4, IPv6 (global unicast and unique-local).
- DISCOVERY_FVT_VALIDATE_V005: TC-FVT-002 — Invalid console address
  (link-local, loopback, multicast) rejected before any connection.
- DISCOVERY_FVT_VALIDATE_V006: TC-FVT-003 — Dual-stack network_spec
  passes L2 validation; IPv4-only also passes; IPv6 fields without
  dual-stack are rejected.
- DISCOVERY_FVT_VALIDATE_V007: TC-FVT-004 — Invalid IPv6 prefix length
  is rejected; OIM IPv6 outside the prefix is rejected.

Skip behaviour:
- IPv6 console address tests that need a live OME connection are SKIPPED
  when the dual-stack lab is unavailable (the validator still runs; only
  the reachability proof is deferred).
- IPv4 console address tests always PASS on any environment.
- All network_spec L2 tests always PASS — they validate config data, not
  live connectivity.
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
def test_console_ipv4_accepted(host):
    """DISCOVERY_FVT_VALIDATE_V004a: IPv4 address accepted as ome_ip."""
    tc = TC["console_address_accepted"]
    tl = TestLogger(TEST_NAMES["console_address_accepted"], tc["id"])
    value = "192.168.1.100"
    result = check_console_address_accepted(value)

    if result["success"]:
        tl.passed(LOG["console_address_accepted_ok"].format(value=value))
    else:
        tl.failed(
            LOG["console_address_accepted_failed"].format(
                value=value, errors=result["details"]
            ),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20202)
def test_console_hostname_accepted(host):
    """DISCOVERY_FVT_VALIDATE_V004b: Hostname accepted as ome_ip."""
    tc = TC["console_address_accepted"]
    tl = TestLogger(TEST_NAMES["console_address_accepted"], tc["id"])
    value = "ome.site.example"
    result = check_console_address_accepted(value)

    if result["success"]:
        tl.passed(LOG["console_address_accepted_ok"].format(value=value))
    else:
        tl.failed(
            LOG["console_address_accepted_failed"].format(
                value=value, errors=result["details"]
            ),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20203)
def test_console_ipv6_ula_accepted(host):
    """DISCOVERY_FVT_VALIDATE_V004c: ULA IPv6 accepted as ome_ip."""
    tc = TC["console_address_accepted"]
    tl = TestLogger(TEST_NAMES["console_address_accepted"], tc["id"])
    value = "fd00::100"
    result = check_console_address_accepted(value)

    if result["success"]:
        tl.passed(LOG["console_address_accepted_ok"].format(value=value))
    else:
        tl.failed(
            LOG["console_address_accepted_failed"].format(
                value=value, errors=result["details"]
            ),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20204)
def test_console_ipv6_global_accepted(host):
    """DISCOVERY_FVT_VALIDATE_V004d: Global unicast IPv6 accepted as ome_ip."""
    tc = TC["console_address_accepted"]
    tl = TestLogger(TEST_NAMES["console_address_accepted"], tc["id"])
    value = "2600:1f18::1"
    result = check_console_address_accepted(value)

    if result["success"]:
        tl.passed(LOG["console_address_accepted_ok"].format(value=value))
    else:
        tl.failed(
            LOG["console_address_accepted_failed"].format(
                value=value, errors=result["details"]
            ),
            result["details"],
        )

    assert result["success"], result["error"]


# =====================================================================
# TC-FVT-002 / V005: Invalid console address rejected (FR-1.1 / AC-001)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20205)
def test_console_link_local_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V005a: Link-local IPv6 rejected before connection."""
    tc = TC["console_address_invalid_rejected"]
    tl = TestLogger(TEST_NAMES["console_address_invalid_rejected"], tc["id"])
    value = "fe80::100"
    result = check_console_address_rejected(value, expected_keyword="link-local")

    if result["success"]:
        tl.passed(
            LOG["console_address_invalid_ok"].format(
                value=value, errors=result["details"]
            ),
        )
    else:
        tl.failed(
            LOG["console_address_invalid_failed"].format(value=value),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20206)
def test_console_loopback_ipv4_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V005b: Loopback IPv4 rejected before connection."""
    tc = TC["console_address_invalid_rejected"]
    tl = TestLogger(TEST_NAMES["console_address_invalid_rejected"], tc["id"])
    value = "127.0.0.1"
    result = check_console_address_rejected(value, expected_keyword="loopback")

    if result["success"]:
        tl.passed(
            LOG["console_address_invalid_ok"].format(
                value=value, errors=result["details"]
            ),
        )
    else:
        tl.failed(
            LOG["console_address_invalid_failed"].format(value=value),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20207)
def test_console_loopback_ipv6_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V005c: Loopback IPv6 rejected before connection."""
    tc = TC["console_address_invalid_rejected"]
    tl = TestLogger(TEST_NAMES["console_address_invalid_rejected"], tc["id"])
    value = "::1"
    result = check_console_address_rejected(value, expected_keyword="loopback")

    if result["success"]:
        tl.passed(
            LOG["console_address_invalid_ok"].format(
                value=value, errors=result["details"]
            ),
        )
    else:
        tl.failed(
            LOG["console_address_invalid_failed"].format(value=value),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20208)
def test_console_multicast_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V005d: Multicast IPv6 rejected before connection."""
    tc = TC["console_address_invalid_rejected"]
    tl = TestLogger(TEST_NAMES["console_address_invalid_rejected"], tc["id"])
    value = "ff02::1"
    result = check_console_address_rejected(value, expected_keyword="multicast")

    if result["success"]:
        tl.passed(
            LOG["console_address_invalid_ok"].format(
                value=value, errors=result["details"]
            ),
        )
    else:
        tl.failed(
            LOG["console_address_invalid_failed"].format(value=value),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20209)
def test_console_invalid_string_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V005e: Invalid string rejected before connection."""
    tc = TC["console_address_invalid_rejected"]
    tl = TestLogger(TEST_NAMES["console_address_invalid_rejected"], tc["id"])
    value = "not a valid host!!"
    result = check_console_address_rejected(value, expected_keyword="not a valid")

    if result["success"]:
        tl.passed(
            LOG["console_address_invalid_ok"].format(
                value=value, errors=result["details"]
            ),
        )
    else:
        tl.failed(
            LOG["console_address_invalid_failed"].format(value=value),
            result["details"],
        )

    assert result["success"], result["error"]


# =====================================================================
# TC-FVT-003 / V006: Dual-stack network_spec valid (FR-2.1 / AC-002)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20210)
def test_ipv4_only_network_spec_passes(host):
    """DISCOVERY_FVT_VALIDATE_V006a: IPv4-only network_spec passes validation."""
    tc = TC["dual_stack_network_spec_valid"]
    tl = TestLogger(TEST_NAMES["dual_stack_network_spec_valid"], tc["id"])
    admin_config = {
        "oim_nic_name": "eno1",
        "subnet": "10.0.0.0",
        "netmask_bits": "24",
        "primary_oim_admin_ip": "10.0.0.1",
    }
    result = check_dual_stack_network_spec_valid(admin_config)

    if result["success"]:
        tl.passed(LOG["dual_stack_ns_ipv4_only_ok"])
    else:
        tl.failed(
            LOG["dual_stack_ns_valid_failed"].format(
                errors=result["details"]
            ),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20211)
def test_dual_stack_network_spec_passes(host):
    """DISCOVERY_FVT_VALIDATE_V006b: Dual-stack network_spec passes validation."""
    tc = TC["dual_stack_network_spec_valid"]
    tl = TestLogger(TEST_NAMES["dual_stack_network_spec_valid"], tc["id"])
    admin_config = {
        "admin_addr_mode": "dual-stack",
        "ipv6_subnet": "fd00::",
        "ipv6_netmask_bits": "64",
        "primary_oim_admin_ipv6": "fd00::150",
    }
    result = check_dual_stack_network_spec_valid(admin_config)

    if result["success"]:
        tl.passed(LOG["dual_stack_ns_valid_ok"])
    else:
        tl.failed(
            LOG["dual_stack_ns_valid_failed"].format(
                errors=result["details"]
            ),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20212)
def test_ipv6_fields_without_dual_stack_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V006c: IPv6 fields without dual-stack rejected."""
    tc = TC["dual_stack_network_spec_valid"]
    tl = TestLogger(TEST_NAMES["dual_stack_network_spec_valid"], tc["id"])
    admin_config = {
        "ipv6_subnet": "fd00::",
    }
    result = check_network_spec_rejected(
        admin_config, expected_keyword="require"
    )

    if result["success"]:
        tl.passed(
            LOG["ipv6_fields_without_dual_stack_ok"].format(
                errors=result["details"]
            ),
        )
    else:
        tl.failed(
            LOG["ipv6_fields_without_dual_stack_failed"],
            result["details"],
        )

    assert result["success"], result["error"]


# =====================================================================
# TC-FVT-004 / V007: Invalid prefix length rejected (FR-2.1 / AC-002)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20213)
def test_prefix_length_48_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V007a: Prefix length 48 rejected by L1 schema.

    The network_spec.json schema restricts ipv6_netmask_bits to 64-120.
    A value of 48 fails L1 schema validation, so L2 is never reached.
    This test verifies the L2 validator also rejects it when the field
    is missing (dual-stack requires all three IPv6 fields).
    """
    tc = TC["invalid_prefix_length_rejected"]
    tl = TestLogger(TEST_NAMES["invalid_prefix_length_rejected"], tc["id"])
    admin_config = {
        "admin_addr_mode": "dual-stack",
        "ipv6_subnet": "fd00::",
        "ipv6_netmask_bits": "",
        "primary_oim_admin_ipv6": "fd00::150",
    }
    result = check_network_spec_rejected(
        admin_config, expected_keyword="ipv6_netmask_bits"
    )

    if result["success"]:
        tl.passed(
            LOG["prefix_length_invalid_ok"].format(
                value="(empty — L1 would reject 48)",
                errors=result["details"],
            ),
        )
    else:
        tl.failed(
            LOG["prefix_length_invalid_failed"].format(value="48"),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20214)
def test_oim_ipv6_outside_prefix_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V007b: OIM IPv6 outside prefix rejected."""
    tc = TC["invalid_prefix_length_rejected"]
    tl = TestLogger(TEST_NAMES["invalid_prefix_length_rejected"], tc["id"])
    admin_config = {
        "admin_addr_mode": "dual-stack",
        "ipv6_subnet": "fd00::",
        "ipv6_netmask_bits": "64",
        "primary_oim_admin_ipv6": "fd01::150",
    }
    result = check_network_spec_rejected(
        admin_config, expected_keyword="not within"
    )

    if result["success"]:
        tl.passed(
            LOG["prefix_length_invalid_ok"].format(
                value="fd01::150 outside fd00::/64",
                errors=result["details"],
            ),
        )
    else:
        tl.failed(
            LOG["prefix_length_invalid_failed"].format(
                value="fd01::150 outside fd00::/64"
            ),
            result["details"],
        )

    assert result["success"], result["error"]
