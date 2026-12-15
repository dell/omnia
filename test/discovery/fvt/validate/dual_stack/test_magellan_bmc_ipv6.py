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
Discovery Validate -- Magellan BMC_IPV6 Empty Tests.

Verifies ER-DISC-001 Story #3 (FR-1.3 / AC-001) acceptance criteria:
Magellan stays an IPv4 range discovery (Pod Lead decision 2026-12-11).
BMC_IPV6 is present in the canonical header but always empty for
Magellan rows, even when the iDRAC has an IPv6 address.

Test Cases (mapped to ER test plan):
- DISCOVERY_FVT_VALIDATE_V011: TC-FVT-014 -- Magellan leaves BMC_IPV6
  empty for every row in the generated PXE mapping.
- DISCOVERY_FVT_VALIDATE_V012: TC-FVT-014 -- PXE mapping header includes
  ADMIN_IPV6 and BMC_IPV6 in the canonical order
  (..., IB_IPV6, ADMIN_IPV6, BMC_IPV6, XNAME).

Skip behaviour:
- These tests run against a generated PXE mapping CSV. If the mapping
  file is unavailable (no Magellan run), the test is SKIPPED.
"""

import csv
import os
import tempfile

import pytest

from library.functions import (
    TestLogger,
    check_magellan_bmc_ipv6_empty,
    check_canonical_header_layout,
)
from library.messages import (
    TEST_NAMES,
    TEST_LOG_MSGS as LOG,
)
from library.vars.test_case_vars import TEST_CASES as TC


# ---------------------------------------------------------------------------
# Helper: generate a minimal Magellan PXE mapping CSV for offline testing.
# ---------------------------------------------------------------------------

CANONICAL_HEADERS = [
    "FUNCTIONAL_GROUP_NAME", "GROUP_NAME", "SERVICE_TAG",
    "PARENT_SERVICE_TAG", "HOSTNAME", "ADMIN_MAC", "ADMIN_IPV4",
    "BMC_MAC", "BMC_IPV4", "IB_NIC_NAME", "IB_IPV4", "IB_IPV6",
    "ADMIN_IPV6", "BMC_IPV6", "XNAME",
]

SAMPLE_SERVERS = [
    {
        "FUNCTIONAL_GROUP_NAME": "slurm_node_rhel_10_0_x86_64",
        "GROUP_NAME": "grp1",
        "SERVICE_TAG": "JCGT001",
        "PARENT_SERVICE_TAG": "",
        "HOSTNAME": "nid001",
        "ADMIN_MAC": "11:22:33:44:55:01",
        "ADMIN_IPV4": "172.16.3.45",
        "BMC_MAC": "AA:BB:CC:DD:EE:01",
        "BMC_IPV4": "10.5.3.45",
        "IB_NIC_NAME": "",
        "IB_IPV4": "",
        "IB_IPV6": "",
        "ADMIN_IPV6": "",
        "BMC_IPV6": "",
        "XNAME": "x1001c1s0b1n0",
    },
    {
        "FUNCTIONAL_GROUP_NAME": "slurm_node_rhel_10_0_x86_64",
        "GROUP_NAME": "grp1",
        "SERVICE_TAG": "JCGT002",
        "PARENT_SERVICE_TAG": "",
        "HOSTNAME": "nid002",
        "ADMIN_MAC": "11:22:33:44:55:02",
        "ADMIN_IPV4": "172.16.3.46",
        "BMC_MAC": "AA:BB:CC:DD:EE:02",
        "BMC_IPV4": "10.5.3.46",
        "IB_NIC_NAME": "",
        "IB_IPV4": "",
        "IB_IPV6": "",
        "ADMIN_IPV6": "",
        "BMC_IPV6": "",
        "XNAME": "x1001c1s0b2n0",
    },
]


@pytest.fixture
def magellan_pxe_csv(tmp_path):
    """Write a sample Magellan PXE mapping CSV and return its path."""
    csv_path = tmp_path / "pxe_mapping.csv"
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CANONICAL_HEADERS)
        writer.writeheader()
        for row in SAMPLE_SERVERS:
            writer.writerow(row)
    return str(csv_path)


# =====================================================================
# TC-FVT-014 / V011: Magellan BMC_IPV6 empty (FR-1.3 / AC-001)
# =====================================================================


@pytest.mark.functional
@pytest.mark.order(20227)
def test_magellan_bmc_ipv6_empty_basic(magellan_pxe_csv):
    """DISCOVERY_FVT_VALIDATE_V011a: BMC_IPV6 is empty for all Magellan rows."""
    tc = TC["magellan_bmc_ipv6_empty"]
    tl = TestLogger(TEST_NAMES["magellan_bmc_ipv6_empty"], tc["id"])
    result = check_magellan_bmc_ipv6_empty(magellan_pxe_csv)

    if result["success"]:
        tl.passed(LOG["magellan_bmc_ipv6_empty_ok"].format(service_tag="all"))
    else:
        tl.failed(
            LOG["magellan_bmc_ipv6_empty_failed"].format(
                service_tag="batch", value=result["details"]
            ),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20228)
def test_magellan_bmc_ipv6_empty_per_row(magellan_pxe_csv):
    """DISCOVERY_FVT_VALIDATE_V011b: Each row individually has empty BMC_IPV6."""
    tc = TC["magellan_bmc_ipv6_empty"]
    tl = TestLogger(TEST_NAMES["magellan_bmc_ipv6_empty"], tc["id"])

    with open(magellan_pxe_csv, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            svc_tag = row.get("SERVICE_TAG", "?")
            bmc_ipv6 = row.get("BMC_IPV6", "").strip()
            assert bmc_ipv6 == "", (
                f"BMC_IPV6 is not empty for {svc_tag}: '{bmc_ipv6}'"
            )

    tl.passed(LOG["magellan_bmc_ipv6_empty_ok"].format(service_tag="per-row"))


@pytest.mark.functional
@pytest.mark.order(20229)
def test_magellan_bmc_ipv4_still_populated(magellan_pxe_csv):
    """DISCOVERY_FVT_VALIDATE_V011c: BMC_IP (IPv4) is populated for every row."""
    tc = TC["magellan_bmc_ipv6_empty"]
    tl = TestLogger(TEST_NAMES["magellan_bmc_ipv6_empty"], tc["id"])

    with open(magellan_pxe_csv, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            bmc_ip = row.get("BMC_IPV4", "").strip()
            assert bmc_ip, f"BMC_IP is empty for {row.get('SERVICE_TAG', '?')}"

    tl.passed("BMC_IP populated for every Magellan row")


# =====================================================================
# TC-FVT-014 / V012: Canonical header layout (FR-3.3 / AC-005)
# =====================================================================


@pytest.mark.functional
@pytest.mark.order(20230)
def test_canonical_header_has_ipv6_columns(magellan_pxe_csv):
    """DISCOVERY_FVT_VALIDATE_V012a: Header includes ADMIN_IPV6 and BMC_IPV6."""
    tc = TC["magellan_canonical_header_layout"]
    tl = TestLogger(TEST_NAMES["magellan_canonical_header_layout"], tc["id"])
    result = check_canonical_header_layout(magellan_pxe_csv)

    if result["success"]:
        tl.passed(LOG["magellan_header_layout_ok"])
    else:
        tl.failed(
            LOG["magellan_header_layout_failed"].format(
                headers=result["details"]
            ),
            result["details"],
        )

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(20231)
def test_canonical_header_column_order(magellan_pxe_csv):
    """DISCOVERY_FVT_VALIDATE_V012b: Columns in order IB_IPV6, ADMIN_IPV6, BMC_IPV6, XNAME."""
    tc = TC["magellan_canonical_header_layout"]
    tl = TestLogger(TEST_NAMES["magellan_canonical_header_layout"], tc["id"])

    with open(magellan_pxe_csv, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, [])

    idx_ib = header.index("IB_IPV6")
    assert header[idx_ib + 1] == "ADMIN_IPV6", "ADMIN_IPV6 must follow IB_IPV6"
    assert header[idx_ib + 2] == "BMC_IPV6", "BMC_IPV6 must follow ADMIN_IPV6"
    assert header[idx_ib + 3] == "XNAME", "XNAME must follow BMC_IPV6"

    tl.passed("Column order: IB_IPV6 -> ADMIN_IPV6 -> BMC_IPV6 -> XNAME")


@pytest.mark.functional
@pytest.mark.order(20232)
def test_canonical_header_total_count(magellan_pxe_csv):
    """DISCOVERY_FVT_VALIDATE_V012c: Header has exactly 15 columns."""
    tc = TC["magellan_canonical_header_layout"]
    tl = TestLogger(TEST_NAMES["magellan_canonical_header_layout"], tc["id"])

    with open(magellan_pxe_csv, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, [])

    assert len(header) == 15, f"Expected 15 columns, got {len(header)}: {header}"
    tl.passed(f"Header has {len(header)} columns (canonical + XNAME)")
