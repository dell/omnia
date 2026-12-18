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
Discovery — Magellan Validation Tests.

These tests verify Magellan-specific discovery outputs: admin inventory
expansion, Redfish configuration, direct iDRAC collection, credential
handling, group mapping and location-based XNAME derivation.

They run only when discovery_mechanism is "idrac" (or the deprecated "magellan") in test_config.yml
and are skipped for OME/OMRS.

Test Cases:
- DISCOVERY_FVT_EXECUTE_V025: Verify expanded admin inventory written
- DISCOVERY_FVT_EXECUTE_V026: Verify blank cells carry forward
- DISCOVERY_FVT_EXECUTE_V027: Verify each entry receives distinct IP
- DISCOVERY_FVT_EXECUTE_V028: Verify slots assigned per (ROW, RACK)
- DISCOVERY_FVT_EXECUTE_V029: Verify bmc_redfish_config.csv parsed
- DISCOVERY_FVT_EXECUTE_V030: Verify each server has correct service tag
- DISCOVERY_FVT_EXECUTE_V031: Verify MAC addresses populated
- DISCOVERY_FVT_EXECUTE_V032: Verify no credentials in output files
- DISCOVERY_FVT_EXECUTE_V033: Verify credential file encrypted after run
- DISCOVERY_FVT_EXECUTE_V034: Verify GROUP_NAME from admin inventory
- DISCOVERY_FVT_EXECUTE_V035: Verify XNAMEs derived from location data
- DISCOVERY_FVT_EXECUTE_V036: Verify status records magellan mechanism

Note: These tests are skipped if discovery_mechanism is not "idrac".
"""

import pytest

from library.functions import (
    TestLogger,
    get_discovery_mechanism,
    check_magellan_admin_inventory_validated,
    check_magellan_admin_inventory_carryforward,
    check_magellan_inventory_expansion_ips,
    check_magellan_inventory_expansion_slots,
    check_magellan_redfish_config_loaded,
    check_magellan_idrac_collection_service_tags,
    check_magellan_idrac_collection_mac_addresses,
    check_magellan_credential_no_leak,
    check_magellan_credential_re_encrypted,
    check_magellan_group_from_inventory,
    check_magellan_xname_location_based,
    check_discovery_status_mechanism,
)
from library.messages import (
    TEST_NAMES,
    TEST_LOG_MSGS as LOG,
)
from library.vars.test_case_vars import TEST_CASES as TC


def _skip_unless_magellan(tl):
    """Log skip and raise pytest.skip if mechanism is not idrac (formerly magellan)."""
    mechanism = get_discovery_mechanism()
    if mechanism != "idrac":
        msg = LOG["magellan_skipped"].format(mechanism=mechanism)
        tl.skipped(msg, f"Current mechanism: {mechanism}")
        pytest.skip(msg)


# ── Admin Inventory (FR-2.1, FR-2.2) ───────────────────────────────────────


@pytest.mark.functional
@pytest.mark.magellan
@pytest.mark.order(40301)
def test_admin_inventory_validated(host):
    """DISCOVERY_FVT_EXECUTE_V025: Verify expanded admin inventory written."""
    tc = TC["magellan_admin_inventory_validated"]
    tl = TestLogger(
        TEST_NAMES["magellan_admin_inventory_validated"], tc["id"]
    )
    _skip_unless_magellan(tl)
    result = check_magellan_admin_inventory_validated(host)

    if result["success"]:
        tl.passed(
            LOG["magellan_admin_inventory_ok"].format(
                count=result.get("row_count", 0)
            ),
            result["details"],
        )
    else:
        tl.failed(
            LOG["magellan_admin_inventory_missing"],
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.magellan
@pytest.mark.order(40302)
def test_admin_inventory_carryforward(host):
    """DISCOVERY_FVT_EXECUTE_V026: Verify blank cells carry forward."""
    tc = TC["magellan_admin_inventory_carryforward"]
    tl = TestLogger(
        TEST_NAMES["magellan_admin_inventory_carryforward"], tc["id"]
    )
    _skip_unless_magellan(tl)
    result = check_magellan_admin_inventory_carryforward(host)

    if result["success"]:
        tl.passed(
            LOG["magellan_carryforward_ok"].format(
                count=result.get("inherited_count", 0)
            ),
            result["details"],
        )
    else:
        tl.failed(
            LOG["magellan_carryforward_failed"].format(count=0),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.magellan
@pytest.mark.order(40303)
def test_inventory_expansion_ips(host):
    """DISCOVERY_FVT_EXECUTE_V027: Verify each entry receives distinct IP."""
    tc = TC["magellan_inventory_expansion_ips"]
    tl = TestLogger(
        TEST_NAMES["magellan_inventory_expansion_ips"], tc["id"]
    )
    _skip_unless_magellan(tl)
    result = check_magellan_inventory_expansion_ips(host)

    if result["success"]:
        tl.passed(
            LOG["magellan_expansion_ips_ok"].format(
                count=result.get("total", 0)
            ),
            result["details"],
        )
    else:
        tl.failed(
            LOG["magellan_expansion_ips_failed"].format(
                count=result.get("total", 0) - result.get("unique_ips", 0)
            ),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.magellan
@pytest.mark.order(40304)
def test_inventory_expansion_slots(host):
    """DISCOVERY_FVT_EXECUTE_V028: Verify slots assigned per (ROW, RACK)."""
    tc = TC["magellan_inventory_expansion_slots"]
    tl = TestLogger(
        TEST_NAMES["magellan_inventory_expansion_slots"], tc["id"]
    )
    _skip_unless_magellan(tl)
    result = check_magellan_inventory_expansion_slots(host)

    if result.get("skipped"):
        tl.skipped(
            LOG["magellan_expansion_slots_skipped"],
            result["details"],
        )
        pytest.skip(result["details"])

    if result["success"]:
        tl.passed(
            LOG["magellan_expansion_slots_ok"],
            result["details"],
        )
    else:
        tl.failed(
            LOG["magellan_expansion_slots_failed"].format(count=0),
            result["details"],
        )

    assert result["success"], result["error"]


# ── Redfish Configuration (FR-3.1) ─────────────────────────────────────────


@pytest.mark.functional
@pytest.mark.magellan
@pytest.mark.order(40305)
def test_redfish_config_loaded(host):
    """DISCOVERY_FVT_EXECUTE_V029: Verify bmc_redfish_config.csv parsed."""
    tc = TC["magellan_redfish_config_loaded"]
    tl = TestLogger(
        TEST_NAMES["magellan_redfish_config_loaded"], tc["id"]
    )
    _skip_unless_magellan(tl)
    result = check_magellan_redfish_config_loaded(host)

    if result["success"]:
        tl.passed(
            LOG["magellan_redfish_config_ok"].format(
                count=result.get("key_count", 0)
            ),
            result["details"],
        )
    else:
        tl.failed(
            LOG["magellan_redfish_config_failed"].format(
                missing=result.get("error", "")
            ),
            result["details"],
        )

    assert result["success"], result["error"]


# ── Direct iDRAC Collection (FR-4.1) ───────────────────────────────────────


@pytest.mark.functional
@pytest.mark.magellan
@pytest.mark.order(40306)
def test_idrac_collection_service_tags(host):
    """DISCOVERY_FVT_EXECUTE_V030: Verify each server has correct service tag."""
    tc = TC["magellan_idrac_collection_service_tags"]
    tl = TestLogger(
        TEST_NAMES["magellan_idrac_collection_service_tags"], tc["id"]
    )
    _skip_unless_magellan(tl)
    result = check_magellan_idrac_collection_service_tags(host)

    if result["success"]:
        tl.passed(
            LOG["magellan_service_tags_ok"].format(
                count=result.get("matched", 0)
            ),
            result["details"],
        )
    else:
        tl.failed(
            LOG["magellan_service_tags_failed"].format(
                count=result.get("mismatched", 0)
            ),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.magellan
@pytest.mark.order(40307)
def test_idrac_collection_mac_addresses(host):
    """DISCOVERY_FVT_EXECUTE_V031: Verify MAC addresses populated."""
    tc = TC["magellan_idrac_collection_mac_addresses"]
    tl = TestLogger(
        TEST_NAMES["magellan_idrac_collection_mac_addresses"], tc["id"]
    )
    _skip_unless_magellan(tl)
    result = check_magellan_idrac_collection_mac_addresses(host)

    if result["success"]:
        tl.passed(
            LOG["magellan_mac_ok"].format(
                count=result.get("valid_count", 0)
            ),
            result["details"],
        )
    else:
        tl.failed(
            LOG["magellan_mac_failed"].format(
                count=result.get("empty_count", 0)
            ),
            result["details"],
        )

    assert result["success"], result["error"]


# ── Credential Handling (FR-4.2) ───────────────────────────────────────────


@pytest.mark.functional
@pytest.mark.magellan
@pytest.mark.order(40308)
def test_credential_no_leak(host):
    """DISCOVERY_FVT_EXECUTE_V032: Verify no credentials in output files."""
    tc = TC["magellan_credential_no_leak"]
    tl = TestLogger(
        TEST_NAMES["magellan_credential_no_leak"], tc["id"]
    )
    _skip_unless_magellan(tl)
    result = check_magellan_credential_no_leak(host)

    if result["success"]:
        tl.passed(
            LOG["magellan_cred_no_leak_ok"].format(
                count=result.get("scanned_files", 0)
            ),
            result["details"],
        )
    else:
        tl.failed(
            LOG["magellan_cred_no_leak_failed"].format(
                files=", ".join(result.get("leaked_files", [])[:5])
            ),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.magellan
@pytest.mark.order(40309)
def test_credential_re_encrypted(host):
    """DISCOVERY_FVT_EXECUTE_V033: Verify credential file encrypted after run."""
    tc = TC["magellan_credential_re_encrypted"]
    tl = TestLogger(
        TEST_NAMES["magellan_credential_re_encrypted"], tc["id"]
    )
    _skip_unless_magellan(tl)
    result = check_magellan_credential_re_encrypted(host)

    if result["success"]:
        tl.passed(
            LOG["magellan_cred_encrypted_ok"],
            result["details"],
        )
    else:
        tl.failed(
            LOG["magellan_cred_encrypted_failed"],
            result["details"],
        )

    assert result["success"], result["error"]


# ── Outputs and Status (FR-5.1) ────────────────────────────────────────────


@pytest.mark.functional
@pytest.mark.magellan
@pytest.mark.order(40310)
def test_magellan_group_from_inventory(host):
    """DISCOVERY_FVT_EXECUTE_V034: Verify GROUP_NAME from admin inventory."""
    tc = TC["magellan_group_from_inventory"]
    tl = TestLogger(
        TEST_NAMES["magellan_group_from_inventory"], tc["id"]
    )
    _skip_unless_magellan(tl)
    result = check_magellan_group_from_inventory(host)

    if result["success"]:
        tl.passed(
            LOG["magellan_groups_ok"].format(
                count=result.get("total", 0)
            ),
            result["details"],
        )
    else:
        tl.failed(
            LOG["magellan_groups_failed"].format(
                count=result.get("mismatched", 0)
            ),
            result["details"],
        )

    assert result["success"], result["error"]


# ── XNAME Derivation (FR-6.1) ──────────────────────────────────────────────


@pytest.mark.functional
@pytest.mark.magellan
@pytest.mark.order(40311)
def test_magellan_xname_location_based(host):
    """DISCOVERY_FVT_EXECUTE_V035: Verify XNAMEs derived from location data."""
    tc = TC["magellan_xname_location_based"]
    tl = TestLogger(
        TEST_NAMES["magellan_xname_location_based"], tc["id"]
    )
    _skip_unless_magellan(tl)
    result = check_magellan_xname_location_based(host)

    if result.get("skipped"):
        tl.skipped(
            LOG["magellan_xname_location_skipped"],
            result["details"],
        )
        pytest.skip(result["details"])

    if result["success"]:
        tl.passed(
            LOG["magellan_xname_location_ok"].format(
                count=result.get("verified", 0)
            ),
            result["details"],
        )
    else:
        tl.failed(
            LOG["magellan_xname_location_failed"].format(
                count=result.get("failed", 0)
            ),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.magellan
@pytest.mark.order(40312)
def test_magellan_status_mechanism(host):
    """DISCOVERY_FVT_EXECUTE_V036: Verify status records magellan mechanism."""
    tc = TC["magellan_status_mechanism"]
    tl = TestLogger(
        TEST_NAMES["magellan_status_mechanism"], tc["id"]
    )
    _skip_unless_magellan(tl)
    result = check_discovery_status_mechanism(host)

    if result["success"]:
        mechanism = result.get("mechanism", "")
        if mechanism == "idrac":
            tl.passed(
                LOG["status_mechanism_ok"].format(mechanism=mechanism),
                result["details"],
            )
        else:
            tl.failed(
                LOG["status_mechanism_mismatch"].format(
                    actual=mechanism, expected="idrac"
                ),
                result["details"],
            )
            result["success"] = False
            result["error"] = (
                f"Expected discovery_mechanism=idrac, got {mechanism}"
            )
    else:
        tl.failed(
            LOG["status_mechanism_missing"],
            result["details"],
        )

    assert result["success"], result["error"]
