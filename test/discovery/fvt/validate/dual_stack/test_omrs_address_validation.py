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
Discovery Validate — OMRS Console Address Validation Tests.

Verifies ER-DISC-001 Story #2 (FR-1.2 / AC-001) acceptance criteria
by running the production L2 validators against crafted OMRS inputs
and verifying URL bracketing for the OMRS /api/v1 prefix.

Test Cases (mapped to ER test plan):
- DISCOVERY_FVT_VALIDATE_V008: TC-FVT-013 — OMRS console address accepts
  hostname, IPv4, IPv6 (global unicast and unique-local).
- DISCOVERY_FVT_VALIDATE_V009: TC-FVT-013 — Invalid OMRS console address
  (link-local, loopback, multicast, invalid string) rejected before any
  connection.
- DISCOVERY_FVT_VALIDATE_V010: TC-FVT-013 — OMRS IPv6 URL uses brackets
  with /api/v1 prefix; IPv4 and hostname URLs have no brackets.

Skip behaviour:
- IPv6 console address tests that need a live OMRS connection are SKIPPED
  when the dual-stack lab is unavailable (the validator still runs; only
  the reachability proof is deferred).
- IPv4 console address tests always PASS on any environment.
- URL bracketing tests always PASS — they test OMEClient construction, not
  live connectivity.
"""

import pytest

from library.functions import (
    TestLogger,
    check_console_address_accepted,
    check_console_address_rejected,
    check_omrs_ipv6_url_bracketed,
)
from library.messages import (
    TEST_NAMES,
    TEST_LOG_MSGS as LOG,
)
from library.vars.test_case_vars import TEST_CASES as TC


# =====================================================================
# TC-FVT-013 / V008: OMRS console address accepted (FR-1.2 / AC-001)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20215)
def test_omrs_console_ipv4_accepted(host):
    """DISCOVERY_FVT_VALIDATE_V008a: IPv4 address accepted as omrs_ip."""
    tc = TC["omrs_console_address_accepted"]
    tl = TestLogger(TEST_NAMES["omrs_console_address_accepted"], tc["id"])
    value = "192.168.1.101"
    result = check_console_address_accepted(value, mechanism="omrs")

    if result["success"]:
        tl.passed(LOG["omrs_address_accepted_ok"].format(value=value))
    else:
        tl.failed(
            LOG["omrs_address_accepted_failed"].format(
                value=value, errors=result["details"]
            ),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20216)
def test_omrs_console_hostname_accepted(host):
    """DISCOVERY_FVT_VALIDATE_V008b: Hostname accepted as omrs_ip."""
    tc = TC["omrs_console_address_accepted"]
    tl = TestLogger(TEST_NAMES["omrs_console_address_accepted"], tc["id"])
    value = "omrs.omnia.test"
    result = check_console_address_accepted(value, mechanism="omrs")

    if result["success"]:
        tl.passed(LOG["omrs_address_accepted_ok"].format(value=value))
    else:
        tl.failed(
            LOG["omrs_address_accepted_failed"].format(
                value=value, errors=result["details"]
            ),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20217)
def test_omrs_console_ipv6_ula_accepted(host):
    """DISCOVERY_FVT_VALIDATE_V008c: ULA IPv6 accepted as omrs_ip."""
    tc = TC["omrs_console_address_accepted"]
    tl = TestLogger(TEST_NAMES["omrs_console_address_accepted"], tc["id"])
    value = "fd00::101"
    result = check_console_address_accepted(value, mechanism="omrs")

    if result["success"]:
        tl.passed(LOG["omrs_address_accepted_ok"].format(value=value))
    else:
        tl.failed(
            LOG["omrs_address_accepted_failed"].format(
                value=value, errors=result["details"]
            ),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20218)
def test_omrs_console_ipv6_global_accepted(host):
    """DISCOVERY_FVT_VALIDATE_V008d: Global unicast IPv6 accepted as omrs_ip."""
    tc = TC["omrs_console_address_accepted"]
    tl = TestLogger(TEST_NAMES["omrs_console_address_accepted"], tc["id"])
    value = "2600:1f18::2"
    result = check_console_address_accepted(value, mechanism="omrs")

    if result["success"]:
        tl.passed(LOG["omrs_address_accepted_ok"].format(value=value))
    else:
        tl.failed(
            LOG["omrs_address_accepted_failed"].format(
                value=value, errors=result["details"]
            ),
            result["details"],
        )

    assert result["success"], result["error"]


# =====================================================================
# TC-FVT-013 / V009: Invalid OMRS console address rejected (FR-1.2)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20219)
def test_omrs_console_link_local_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V009a: Link-local IPv6 rejected for omrs_ip."""
    tc = TC["omrs_console_address_invalid_rejected"]
    tl = TestLogger(
        TEST_NAMES["omrs_console_address_invalid_rejected"], tc["id"]
    )
    value = "fe80::101"
    result = check_console_address_rejected(
        value, expected_keyword="link-local", mechanism="omrs"
    )

    if result["success"]:
        tl.passed(
            LOG["omrs_address_invalid_ok"].format(
                value=value, errors=result["details"]
            ),
        )
    else:
        tl.failed(
            LOG["omrs_address_invalid_failed"].format(value=value),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20220)
def test_omrs_console_loopback_ipv4_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V009b: Loopback IPv4 rejected for omrs_ip."""
    tc = TC["omrs_console_address_invalid_rejected"]
    tl = TestLogger(
        TEST_NAMES["omrs_console_address_invalid_rejected"], tc["id"]
    )
    value = "127.0.0.1"
    result = check_console_address_rejected(
        value, expected_keyword="loopback", mechanism="omrs"
    )

    if result["success"]:
        tl.passed(
            LOG["omrs_address_invalid_ok"].format(
                value=value, errors=result["details"]
            ),
        )
    else:
        tl.failed(
            LOG["omrs_address_invalid_failed"].format(value=value),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20221)
def test_omrs_console_loopback_ipv6_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V009c: Loopback IPv6 rejected for omrs_ip."""
    tc = TC["omrs_console_address_invalid_rejected"]
    tl = TestLogger(
        TEST_NAMES["omrs_console_address_invalid_rejected"], tc["id"]
    )
    value = "::1"
    result = check_console_address_rejected(
        value, expected_keyword="loopback", mechanism="omrs"
    )

    if result["success"]:
        tl.passed(
            LOG["omrs_address_invalid_ok"].format(
                value=value, errors=result["details"]
            ),
        )
    else:
        tl.failed(
            LOG["omrs_address_invalid_failed"].format(value=value),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20222)
def test_omrs_console_multicast_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V009d: Multicast IPv6 rejected for omrs_ip."""
    tc = TC["omrs_console_address_invalid_rejected"]
    tl = TestLogger(
        TEST_NAMES["omrs_console_address_invalid_rejected"], tc["id"]
    )
    value = "ff02::2"
    result = check_console_address_rejected(
        value, expected_keyword="multicast", mechanism="omrs"
    )

    if result["success"]:
        tl.passed(
            LOG["omrs_address_invalid_ok"].format(
                value=value, errors=result["details"]
            ),
        )
    else:
        tl.failed(
            LOG["omrs_address_invalid_failed"].format(value=value),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20223)
def test_omrs_console_invalid_string_rejected(host):
    """DISCOVERY_FVT_VALIDATE_V009e: Invalid string rejected for omrs_ip."""
    tc = TC["omrs_console_address_invalid_rejected"]
    tl = TestLogger(
        TEST_NAMES["omrs_console_address_invalid_rejected"], tc["id"]
    )
    value = "not a host"
    result = check_console_address_rejected(
        value, expected_keyword="not a valid", mechanism="omrs"
    )

    if result["success"]:
        tl.passed(
            LOG["omrs_address_invalid_ok"].format(
                value=value, errors=result["details"]
            ),
        )
    else:
        tl.failed(
            LOG["omrs_address_invalid_failed"].format(value=value),
            result["details"],
        )

    assert result["success"], result["error"]


# =====================================================================
# TC-FVT-013 / V010: OMRS IPv6 URL bracketing (FR-1.2 / AC-001)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20224)
def test_omrs_ipv6_url_brackets(host):
    """DISCOVERY_FVT_VALIDATE_V010a: OMRS IPv6 URL uses brackets with /api/v1."""
    tc = TC["omrs_ipv6_url_bracketed"]
    tl = TestLogger(TEST_NAMES["omrs_ipv6_url_bracketed"], tc["id"])
    result = check_omrs_ipv6_url_bracketed(
        ip="fd00::101",
        expected_base="https://[fd00::101]",
        expected_api="https://[fd00::101]/api/v1",
    )

    if result["success"]:
        tl.passed(
            LOG["omrs_ipv6_url_ok"].format(url=result["details"])
        )
    else:
        tl.failed(
            LOG["omrs_ipv6_url_failed"].format(url=result["details"]),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20225)
def test_omrs_ipv4_url_no_brackets(host):
    """DISCOVERY_FVT_VALIDATE_V010b: OMRS IPv4 URL has no brackets."""
    tc = TC["omrs_ipv6_url_bracketed"]
    tl = TestLogger(TEST_NAMES["omrs_ipv6_url_bracketed"], tc["id"])
    result = check_omrs_ipv6_url_bracketed(
        ip="192.168.1.101",
        expected_base="https://192.168.1.101",
        expected_api="https://192.168.1.101/api/v1",
    )

    if result["success"]:
        tl.passed(
            LOG["omrs_ipv6_url_ok"].format(url=result["details"])
        )
    else:
        tl.failed(
            LOG["omrs_ipv6_url_failed"].format(url=result["details"]),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20226)
def test_omrs_hostname_url_no_brackets(host):
    """DISCOVERY_FVT_VALIDATE_V010c: OMRS hostname URL has no brackets."""
    tc = TC["omrs_ipv6_url_bracketed"]
    tl = TestLogger(TEST_NAMES["omrs_ipv6_url_bracketed"], tc["id"])
    result = check_omrs_ipv6_url_bracketed(
        ip="omrs.omnia.test",
        expected_base="https://omrs.omnia.test",
        expected_api="https://omrs.omnia.test/api/v1",
    )

    if result["success"]:
        tl.passed(
            LOG["omrs_ipv6_url_ok"].format(url=result["details"])
        )
    else:
        tl.failed(
            LOG["omrs_ipv6_url_failed"].format(url=result["details"]),
            result["details"],
        )

    assert result["success"], result["error"]
