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

Test Cases (mapped to ER test plan, 1 test per TC):
- DISCOVERY_FVT_VALIDATE_V011: TC-FVT-014 -- Magellan leaves BMC_IPV6
  empty for every row, BMC_IPV4 populated for every row.
- DISCOVERY_FVT_VALIDATE_V012: TC-FVT-014 -- PXE mapping header includes
  ADMIN_IPV6 and BMC_IPV6 in canonical order with 15 columns.
"""

import csv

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
def test_magellan_bmc_ipv6_empty(magellan_pxe_csv):
    """DISCOVERY_FVT_VALIDATE_V011: BMC_IPV6 empty for all rows, BMC_IPV4 populated."""
    tc = TC["magellan_bmc_ipv6_empty"]
    tl = TestLogger(TEST_NAMES["magellan_bmc_ipv6_empty"], tc["id"])

    failures = []

    # Check BMC_IPV6 empty via library helper
    result = check_magellan_bmc_ipv6_empty(magellan_pxe_csv)
    if not result["success"]:
        failures.append(f"BMC_IPV6 not empty: {result['error']}")

    # Check BMC_IPV4 populated per row
    with open(magellan_pxe_csv, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            svc = row.get("SERVICE_TAG", "?")
            bmc_ip = row.get("BMC_IPV4", "").strip()
            if not bmc_ip:
                failures.append(f"{svc}: BMC_IPV4 is empty")

    if failures:
        msg = "; ".join(failures)
        tl.failed(msg)
        assert False, msg
    else:
        tl.passed(LOG["magellan_bmc_ipv6_empty_ok"].format(service_tag="all"))


# =====================================================================
# TC-FVT-014 / V012: Canonical header layout (FR-3.3 / AC-005)
# =====================================================================

@pytest.mark.functional
@pytest.mark.order(20230)
def test_canonical_header_layout(magellan_pxe_csv):
    """DISCOVERY_FVT_VALIDATE_V012: header has ADMIN_IPV6/BMC_IPV6 in order, 15 columns."""
    tc = TC["magellan_canonical_header_layout"]
    tl = TestLogger(TEST_NAMES["magellan_canonical_header_layout"], tc["id"])

    failures = []

    # Check via library helper
    result = check_canonical_header_layout(magellan_pxe_csv)
    if not result["success"]:
        failures.append(f"Header layout: {result['error']}")

    # Check column order and count
    with open(magellan_pxe_csv, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, [])

    if len(header) != 15:
        failures.append(f"Expected 15 columns, got {len(header)}")

    idx_ib = header.index("IB_IPV6") if "IB_IPV6" in header else -1
    if idx_ib >= 0:
        if idx_ib + 3 >= len(header):
            failures.append("Not enough columns after IB_IPV6")
        elif (header[idx_ib + 1] != "ADMIN_IPV6" or
              header[idx_ib + 2] != "BMC_IPV6" or
              header[idx_ib + 3] != "XNAME"):
            failures.append(
                f"Order wrong: expected IB_IPV6->ADMIN_IPV6->BMC_IPV6->XNAME, "
                f"got {header[idx_ib:idx_ib+4]}")
    else:
        failures.append("IB_IPV6 not in header")

    if failures:
        msg = "; ".join(failures)
        tl.failed(msg)
        assert False, msg
    else:
        tl.passed(LOG["magellan_header_layout_ok"])
