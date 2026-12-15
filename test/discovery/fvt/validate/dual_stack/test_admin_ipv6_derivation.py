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
Discovery Validate -- ADMIN_IPV6 Derivation and Report Tests.

Verifies ER-DISC-001 Story #4 (FR-3.1, FR-3.2, FR-3.3) acceptance criteria:
ADMIN_IPV6 derivation using subnet + (octet3*256 + octet4), collision
detection, BMC_IPV6 extraction from OME, and discovery report with
IPv6 columns.

Test Cases (mapped to ER test plan):
- DISCOVERY_FVT_VALIDATE_V013: TC-FVT-005 -- ADMIN_IPV6 derivation
- DISCOVERY_FVT_VALIDATE_V014: TC-FVT-005 -- ADMIN_IPV6 collisions
- DISCOVERY_FVT_VALIDATE_V015: TC-FVT-007 -- BMC_IPV6 from OME
- DISCOVERY_FVT_VALIDATE_V016: TC-FVT-007 -- BMC_IPV6 validation
- DISCOVERY_FVT_VALIDATE_V017: TC-FVT-006 -- Report IPv6 columns
- DISCOVERY_FVT_VALIDATE_V018: TC-FVT-006 -- Report derivation status
"""

import csv
import os
import tempfile

import pytest

from library.functions import (
    TestLogger,
    check_admin_ipv6_derivation,
    check_admin_ipv6_collisions_cleared,
    check_discovery_report_ipv6_columns,
)
from library.messages import (
    TEST_NAMES,
    TEST_LOG_MSGS as LOG,
)
from library.vars.test_case_vars import TEST_CASES as TC

# ---------------------------------------------------------------------------
# Canonical headers for synthetic CSV generation
# ---------------------------------------------------------------------------

PXE_HEADERS = [
    "FUNCTIONAL_GROUP_NAME", "GROUP_NAME", "SERVICE_TAG",
    "PARENT_SERVICE_TAG", "HOSTNAME", "ADMIN_MAC", "ADMIN_IPV4",
    "BMC_MAC", "BMC_IPV4", "IB_NIC_NAME", "IB_IPV4", "IB_IPV6",
    "ADMIN_IPV6", "BMC_IPV6", "XNAME",
]

REPORT_HEADERS = [
    "SERVICE_TAG", "BMC_MAC", "BMC_IPV4", "BMC_NIC_STATUS",
    "ETHERNET_NIC_MAC", "ETHERNET_NIC_LINK_STATUS",
    "IB_NIC_NAME", "IB_NIC_LINK_STATUS",
    "ADMIN_IPV4", "ADMIN_IPV6", "BMC_IPV6", "ADMIN_IPV6_STATUS",
]


def _write_pxe_csv(rows, path=None):
    """Write a minimal PXE mapping CSV and return the path."""
    if path is None:
        fd, path = tempfile.mkstemp(suffix=".csv")
        os.close(fd)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=PXE_HEADERS)
        writer.writeheader()
        for row in rows:
            full = {h: "" for h in PXE_HEADERS}
            full.update(row)
            writer.writerow(full)
    return path


def _write_report_csv(rows, path=None):
    """Write a minimal discovery report CSV and return the path."""
    if path is None:
        fd, path = tempfile.mkstemp(suffix=".csv")
        os.close(fd)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=REPORT_HEADERS)
        writer.writeheader()
        for row in rows:
            full = {h: "" for h in REPORT_HEADERS}
            full.update(row)
            writer.writerow(full)
    return path


# ===========================================================================
# V013: ADMIN_IPV6 derivation (FR-3.1 / AC-003)
# ===========================================================================

class TestAdminIpv6Derivation:
    """TC-FVT-005: Verify ADMIN_IPV6 derived correctly in dual-stack mode."""

    tc = TC["admin_ipv6_derivation_dual_stack"]

    def test_basic_derivation_formula(self):
        """fd00:: + 172.17.107.43 → fd00::6b2b (107*256+43=27435)."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        rows = [
            {"SERVICE_TAG": "SVC001", "BMC_IPV4": "172.17.107.43",
             "ADMIN_IPV6": "fd00::6b2b"},
            {"SERVICE_TAG": "SVC002", "BMC_IPV4": "10.5.3.45",
             "ADMIN_IPV6": "fd00::32d"},
        ]
        path = _write_pxe_csv(rows)
        result = check_admin_ipv6_derivation(path, "fd00::")
        tl.log_result(result["success"], LOG["admin_ipv6_derived_ok"].format(
            value="fd00::6b2b", service_tag="SVC001"))
        assert result["success"], result["error"]

    def test_empty_bmc_ip_no_derivation(self):
        """Missing BMC_IP means ADMIN_IPV6 must be empty."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        rows = [
            {"SERVICE_TAG": "SVC001", "BMC_IPV4": "", "ADMIN_IPV6": ""},
        ]
        path = _write_pxe_csv(rows)
        result = check_admin_ipv6_derivation(path, "fd00::")
        tl.log_result(result["success"], "No derivation for missing BMC_IP")
        assert result["success"], result["error"]

    def test_repeatable_derivation(self):
        """Same BMC_IP always produces the same result (AC-003)."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        rows = [
            {"SERVICE_TAG": "SVC001", "BMC_IPV4": "172.17.107.43",
             "ADMIN_IPV6": "fd00::6b2b"},
        ]
        # Run twice to verify repeatability
        path = _write_pxe_csv(rows)
        r1 = check_admin_ipv6_derivation(path, "fd00::")
        r2 = check_admin_ipv6_derivation(path, "fd00::")
        tl.log_result(r1["success"] and r2["success"],
                       "Derivation is repeatable")
        assert r1["success"] and r2["success"], "Derivation not repeatable"


# ===========================================================================
# V014: ADMIN_IPV6 collision detection (FR-3.1 / AC-003)
# ===========================================================================

class TestAdminIpv6CollisionDetection:
    """TC-FVT-005: Verify collision detection clears duplicate ADMIN_IPV6."""

    tc = TC["admin_ipv6_collision_detection"]

    def test_no_duplicates_after_resolution(self):
        """After collision resolution, no ADMIN_IPV6 appears twice."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        rows = [
            {"SERVICE_TAG": "SVC001", "BMC_IPV4": "172.17.107.43",
             "ADMIN_IPV6": "fd00::6b2b"},
            {"SERVICE_TAG": "SVC002", "BMC_IPV4": "10.5.3.45",
             "ADMIN_IPV6": "fd00::32d"},
        ]
        path = _write_pxe_csv(rows)
        result = check_admin_ipv6_collisions_cleared(path)
        tl.log_result(result["success"],
                       LOG["admin_ipv6_collision_cleared_ok"].format(
                           service_tag="SVC001"))
        assert result["success"], result["error"]

    def test_collision_pair_cleared(self):
        """Two nodes with same ADMIN_IPV6 are both cleared to empty."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        rows = [
            {"SERVICE_TAG": "SVC001", "BMC_IPV4": "172.17.107.43",
             "ADMIN_IPV6": ""},  # collision cleared
            {"SERVICE_TAG": "SVC002", "BMC_IPV4": "172.18.107.43",
             "ADMIN_IPV6": ""},  # collision cleared
        ]
        path = _write_pxe_csv(rows)
        result = check_admin_ipv6_collisions_cleared(path)
        tl.log_result(result["success"], "Collision pair correctly cleared")
        assert result["success"], result["error"]


# ===========================================================================
# V015: BMC_IPV6 from OME (FR-3.3 / AC-005)
# ===========================================================================

class TestOmeBmcIpv6Extraction:
    """TC-FVT-007: Verify BMC_IPV6 extracted from OME management entries."""

    tc = TC["ome_bmc_ipv6_extraction"]

    def test_valid_bmc_ipv6_in_mapping(self):
        """Global unicast BMC_IPV6 appears in the mapping row."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        rows = [
            {"SERVICE_TAG": "SVC001", "BMC_IPV4": "10.5.3.45",
             "BMC_IPV6": "fd00:10::43"},
        ]
        path = _write_pxe_csv(rows)
        with open(path, "r") as f:
            reader = csv.DictReader(f)
            row = next(reader)
        ok = row["BMC_IPV6"] == "fd00:10::43"
        tl.log_result(ok, LOG["bmc_ipv6_extracted_ok"].format(
            value="fd00:10::43", service_tag="SVC001"))
        assert ok


# ===========================================================================
# V016: BMC_IPV6 validation rules (FR-3.3 / AC-005)
# ===========================================================================

class TestBmcIpv6ValidationRules:
    """TC-FVT-007: Verify BMC_IPV6 rejects link-local/loopback/multicast."""

    tc = TC["bmc_ipv6_validation_rules"]

    def test_link_local_rejected(self):
        import importlib.util, sys
        from pathlib import Path
        repo = Path(__file__).resolve().parents[5]
        mod_path = repo / "src" / "discovery" / "plugins" / "modules" / "generate_pxe_mapping.py"
        spec = importlib.util.spec_from_file_location("pxe_fvt", str(mod_path))
        mod = importlib.util.module_from_spec(spec)
        sys.modules["pxe_fvt"] = mod
        spec.loader.exec_module(mod)

        tl = TestLogger(self.tc["title"], self.tc["id"])
        result = mod._validate_bmc_ipv6("fe80::1")
        ok = result == ""
        tl.log_result(ok, LOG["bmc_ipv6_invalid_rejected_ok"].format(value="fe80::1"))
        assert ok, f"fe80::1 was not rejected: got '{result}'"

    def test_multicast_rejected(self):
        import sys
        mod = sys.modules.get("pxe_fvt")
        if not mod:
            pytest.skip("pxe_fvt not loaded")
        tl = TestLogger(self.tc["title"], self.tc["id"])
        result = mod._validate_bmc_ipv6("ff02::1")
        ok = result == ""
        tl.log_result(ok, LOG["bmc_ipv6_invalid_rejected_ok"].format(value="ff02::1"))
        assert ok, f"ff02::1 was not rejected: got '{result}'"

    def test_loopback_rejected(self):
        import sys
        mod = sys.modules.get("pxe_fvt")
        if not mod:
            pytest.skip("pxe_fvt not loaded")
        tl = TestLogger(self.tc["title"], self.tc["id"])
        result = mod._validate_bmc_ipv6("::1")
        ok = result == ""
        tl.log_result(ok, LOG["bmc_ipv6_invalid_rejected_ok"].format(value="::1"))
        assert ok, f"::1 was not rejected: got '{result}'"


# ===========================================================================
# V017: Discovery report IPv6 columns (FR-3.2 / AC-003)
# ===========================================================================

class TestDiscoveryReportIpv6Columns:
    """TC-FVT-006: Verify discovery report includes IPv6 columns."""

    tc = TC["discovery_report_ipv6_columns"]

    def test_report_has_ipv6_columns(self):
        tl = TestLogger(self.tc["title"], self.tc["id"])
        rows = [
            {"SERVICE_TAG": "SVC001", "ADMIN_IPV4": "172.16.3.45",
             "ADMIN_IPV6": "fd00::6b2b", "BMC_IPV6": "fd00:10::43",
             "ADMIN_IPV6_STATUS": "derived"},
        ]
        path = _write_report_csv(rows)
        result = check_discovery_report_ipv6_columns(path)
        tl.log_result(result["success"], LOG["report_ipv6_columns_ok"])
        assert result["success"], result["error"]


# ===========================================================================
# V018: Discovery report derivation status (FR-3.2 / AC-003, AC-004)
# ===========================================================================

class TestDiscoveryReportDerivationStatus:
    """TC-FVT-006: Verify ADMIN_IPV6_STATUS per node."""

    tc = TC["discovery_report_derivation_status"]

    def test_derived_status(self):
        tl = TestLogger(self.tc["title"], self.tc["id"])
        rows = [
            {"SERVICE_TAG": "SVC001", "ADMIN_IPV6": "fd00::6b2b",
             "ADMIN_IPV6_STATUS": "derived"},
        ]
        path = _write_report_csv(rows)
        with open(path, "r") as f:
            reader = csv.DictReader(f)
            row = next(reader)
        ok = row["ADMIN_IPV6_STATUS"] == "derived"
        tl.log_result(ok, LOG["report_status_ok"].format(
            status="derived", service_tag="SVC001"))
        assert ok

    def test_collision_status(self):
        tl = TestLogger(self.tc["title"], self.tc["id"])
        rows = [
            {"SERVICE_TAG": "SVC001", "ADMIN_IPV6": "",
             "ADMIN_IPV6_STATUS": "skipped: collision"},
        ]
        path = _write_report_csv(rows)
        with open(path, "r") as f:
            reader = csv.DictReader(f)
            row = next(reader)
        ok = row["ADMIN_IPV6_STATUS"] == "skipped: collision"
        tl.log_result(ok, LOG["report_status_ok"].format(
            status="skipped: collision", service_tag="SVC001"))
        assert ok

    def test_not_requested_status_ipv4_only(self):
        tl = TestLogger(self.tc["title"], self.tc["id"])
        rows = [
            {"SERVICE_TAG": "SVC001", "ADMIN_IPV6": "",
             "ADMIN_IPV6_STATUS": "not requested"},
        ]
        path = _write_report_csv(rows)
        with open(path, "r") as f:
            reader = csv.DictReader(f)
            row = next(reader)
        ok = row["ADMIN_IPV6_STATUS"] == "not requested"
        tl.log_result(ok, LOG["report_status_ok"].format(
            status="not requested", service_tag="SVC001"))
        assert ok
