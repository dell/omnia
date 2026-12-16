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
"""SMD identity resolution of normalized mapping rows (ER-ORCH-013 FR-10.1).

The playbooks pass the mapping rows through ``normalize_pxe_mapping`` before
they reach ``openchami_reconcile`` (``resolve_identities``). That filter renames
``ADMIN_IP`` and ``BMC_IP`` to ``ADMIN_IPV4`` and ``BMC_IPV4``, so the resolver
must read the canonical names and still accept the old ones.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

PLUGINS_ROOT = Path(__file__).resolve().parents[3] / "src" / "orchestrator" / "plugins"
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

# pylint: disable=wrong-import-position
from filter.pxe_mapping import normalize_pxe_mapping  # noqa: E402
from module_utils.openchami import identity  # noqa: E402

pytestmark = pytest.mark.unit

BASE = {
    "SERVICE_TAG": "ABC123",
    "ADMIN_MAC": "B0:7B:25:D8:4A:F4",
    "BMC_MAC": "B8:CE:F6:57:89:D0",
}
OLD_ROW = {**BASE, "ADMIN_IP": "172.16.0.101", "BMC_IP": "172.16.0.201"}
NEW_ROW = {**BASE, "ADMIN_IPV4": "172.16.0.101", "BMC_IPV4": "172.16.0.201"}


class FakeSMD:  # pylint: disable=too-few-public-methods
    """SMD client stub with an empty inventory."""

    @staticmethod
    def interfaces():
        """Return no ethernet interfaces."""
        return []

    @staticmethod
    def components():
        """Return no components."""
        return []

    @staticmethod
    def hardware_inventory():
        """Return no hardware inventory."""
        return []


def resolve(rows):
    """Resolve identities for ``rows`` without writing to SMD."""
    return identity.SMDIdentityResolver(FakeSMD()).resolve_nodes(rows, check_mode=True)


@pytest.mark.parametrize("row", [OLD_ROW, NEW_ROW], ids=["old_header", "new_header"])
def test_normalized_rows_resolve(row):
    """The rows the playbooks hand to the resolver resolve for either header."""
    rows = normalize_pxe_mapping([copy.deepcopy(row)])
    assert "ADMIN_IP" not in rows[0] and "BMC_IP" not in rows[0]
    assert resolve(rows)["nodes"][0]["XNAME"] == "x1000c0s0b0n0"


def test_rows_with_old_names_still_resolve():
    """A caller that did not normalize the rows keeps working for one release."""
    assert resolve([copy.deepcopy(OLD_ROW)])["nodes"][0]["XNAME"] == "x1000c0s0b0n0"


def test_old_and_new_header_resolve_to_the_same_node():
    """Both headers produce the same identity for the same node."""
    old = resolve(normalize_pxe_mapping([copy.deepcopy(OLD_ROW)]))["nodes"][0]
    new = resolve(normalize_pxe_mapping([copy.deepcopy(NEW_ROW)]))["nodes"][0]
    assert old["XNAME"] == new["XNAME"]
    assert old["ADMIN_IPV4"] == new["ADMIN_IPV4"] == "172.16.0.101"


def test_duplicate_admin_address_is_reported_by_canonical_name():
    """A duplicate address names the canonical column."""
    second = {**BASE, "SERVICE_TAG": "DEF456", "ADMIN_MAC": "B0:7B:25:D8:4A:F5",
              "BMC_MAC": "B8:CE:F6:57:89:D1", "ADMIN_IP": "172.16.0.101",
              "BMC_IP": "172.16.0.202"}
    rows = normalize_pxe_mapping([copy.deepcopy(OLD_ROW), second])
    with pytest.raises(identity.IdentityConflict, match="Duplicate ADMIN_IPV4"):
        resolve(rows)


def test_row_without_an_ipv4_address_fails():
    """An empty required address is still rejected after normalization."""
    row = {**BASE, "ADMIN_IP": "172.16.0.101", "BMC_IP": ""}
    with pytest.raises(identity.IdentityError):
        resolve(normalize_pxe_mapping([row]))
