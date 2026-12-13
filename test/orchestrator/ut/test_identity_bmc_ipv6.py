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
"""SMD identity input checks with iDRAC IPv6 (ER-ORCH-013 FR-1.5, FR-10.1).

The PXE boot utility resolves node identities before any iDRAC call. A row
may carry BMC_IPV4, BMC_IPV6 or both; old column names stay readable.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PLUGINS_ROOT = Path(__file__).resolve().parents[3] / "src" / "orchestrator" / "plugins"
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

# pylint: disable=wrong-import-position
from module_utils.openchami import identity  # noqa: E402

pytestmark = pytest.mark.unit

validate = identity.SMDIdentityResolver._validate_input  # pylint: disable=protected-access

MAC_A = "aa:bb:cc:dd:ee:01"
MAC_B = "aa:bb:cc:dd:ee:02"
BMC_MAC_A = "aa:bb:cc:dd:ff:01"
BMC_MAC_B = "aa:bb:cc:dd:ff:02"


def node(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    tag, admin, bmc4="", bmc6="", mac=MAC_A, bmc_mac=BMC_MAC_A
):
    """Return a normalized mapping row."""
    return {"SERVICE_TAG": tag, "ADMIN_MAC": mac, "BMC_MAC": bmc_mac,
            "ADMIN_IPV4": admin, "BMC_IPV4": bmc4, "BMC_IPV6": bmc6}


def test_rows_with_ipv6_only_bmc_are_accepted():
    """Rows that carry only a BMC_IPV6 address pass validation."""
    validate([
        node("T1", "10.40.7.101", bmc6="fd00:10:43:1::12"),
        node("T2", "10.40.7.102", bmc6="fd00:10:43:1::13", mac=MAC_B, bmc_mac=BMC_MAC_B),
    ])


def test_row_without_any_bmc_address_fails():
    """A row with neither BMC_IPV4 nor BMC_IPV6 is rejected."""
    with pytest.raises(identity.IdentityError, match="BMC_IPV4 or BMC_IPV6"):
        validate([node("T1", "10.40.7.101")])


def test_duplicate_bmc_ipv6_in_canonical_form_fails():
    """Two rows with the same IPv6 address in different notation are a conflict."""
    with pytest.raises(identity.IdentityConflict, match="BMC_IPV6"):
        validate([
            node("T1", "10.40.7.101", bmc6="fd00:10:43:1::12"),
            node("T2", "10.40.7.102", bmc6="fd00:10:43:1:0:0:0:12",
                 mac=MAC_B, bmc_mac=BMC_MAC_B),
        ])


def test_old_column_names_are_read():
    """Legacy ADMIN_IP and BMC_IP headers are read as the new IPv4 names."""
    row = {"SERVICE_TAG": "T1", "ADMIN_MAC": MAC_A, "BMC_MAC": BMC_MAC_A,
           "ADMIN_IP": "10.40.7.101", "BMC_IP": "172.17.1.104"}
    validate([row, {**row, "SERVICE_TAG": "T2", "ADMIN_MAC": MAC_B,
                    "BMC_MAC": BMC_MAC_B, "ADMIN_IP": "10.40.7.102",
                    "BMC_IP": "172.17.1.105"}])
    with pytest.raises(identity.IdentityConflict, match="BMC_IPV4"):
        validate([row, {**row, "SERVICE_TAG": "T2", "ADMIN_MAC": MAC_B,
                        "BMC_MAC": BMC_MAC_B, "ADMIN_IP": "10.40.7.102"}])
