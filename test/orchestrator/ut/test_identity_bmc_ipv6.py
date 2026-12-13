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

from module_utils.openchami import identity  # noqa: E402

pytestmark = pytest.mark.unit

validate = identity.SMDIdentityResolver._validate_input  # pylint: disable=protected-access


def node(tag, admin, bmc4="", bmc6="", mac="aa:bb:cc:dd:ee:01", bmc_mac="aa:bb:cc:dd:ff:01"):
    """Return a normalized mapping row."""
    return {"SERVICE_TAG": tag, "ADMIN_MAC": mac, "BMC_MAC": bmc_mac,
            "ADMIN_IPV4": admin, "BMC_IPV4": bmc4, "BMC_IPV6": bmc6}


def test_rows_with_ipv6_only_bmc_are_accepted():
    validate([
        node("T1", "10.40.7.101", bmc6="fd00:10:43:1::12"),
        node("T2", "10.40.7.102", bmc6="fd00:10:43:1::13", mac="aa:bb:cc:dd:ee:02", bmc_mac="aa:bb:cc:dd:ff:02"),
    ])


def test_row_without_any_bmc_address_fails():
    with pytest.raises(identity.IdentityError, match="BMC_IPV4 or BMC_IPV6"):
        validate([node("T1", "10.40.7.101")])


def test_duplicate_bmc_ipv6_in_canonical_form_fails():
    with pytest.raises(identity.IdentityConflict, match="BMC_IPV6"):
        validate([
            node("T1", "10.40.7.101", bmc6="fd00:10:43:1::12"),
            node("T2", "10.40.7.102", bmc6="fd00:10:43:1:0:0:0:12",
                 mac="aa:bb:cc:dd:ee:02", bmc_mac="aa:bb:cc:dd:ff:02"),
        ])


def test_old_column_names_are_read():
    row = {"SERVICE_TAG": "T1", "ADMIN_MAC": "aa:bb:cc:dd:ee:01", "BMC_MAC": "aa:bb:cc:dd:ff:01",
           "ADMIN_IP": "10.40.7.101", "BMC_IP": "172.17.1.104"}
    validate([row, {**row, "SERVICE_TAG": "T2", "ADMIN_MAC": "aa:bb:cc:dd:ee:02",
                    "BMC_MAC": "aa:bb:cc:dd:ff:02", "ADMIN_IP": "10.40.7.102", "BMC_IP": "172.17.1.105"}])
    with pytest.raises(identity.IdentityConflict, match="BMC_IPV4"):
        validate([row, {**row, "SERVICE_TAG": "T2", "ADMIN_MAC": "aa:bb:cc:dd:ee:02",
                        "BMC_MAC": "aa:bb:cc:dd:ff:02", "ADMIN_IP": "10.40.7.102"}])
