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
"""Unit tests for PXE mapping column aliases (ER-ORCH-013 FR-1.2, FR-10.1).

Covers the mapping-reader part of TC-UT-015: canonical and old headers are
read by name, old names map to the new names, and a header that mixes an old
and a new name for the same column fails.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from ansible.errors import AnsibleFilterError

PLUGINS_ROOT = Path(__file__).resolve().parents[3] / "src" / "orchestrator" / "plugins"
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

# pylint: disable=wrong-import-position
from filter import pxe_mapping as pxe_mapping_filter  # noqa: E402
from module_utils.orchestrator_validation import pxe_mapping_fields as fields  # noqa: E402

pytestmark = pytest.mark.unit

OLD_ROW = {
    "FUNCTIONAL_GROUP_NAME": "slurm_node_x86_64",
    "GROUP_NAME": "grp1",
    "SERVICE_TAG": "1B4M8F3",
    "PARENT_SERVICE_TAG": "",
    "HOSTNAME": "slurm-node1",
    "ADMIN_MAC": "bc:97:e1:f0:88:60",
    "ADMIN_IP": " 10.40.7.101 ",
    "BMC_MAC": "b0:7b:25:d8:53:04",
    "BMC_IP": "172.17.1.104",
}

NEW_ROW = {
    "FUNCTIONAL_GROUP_NAME": "slurm_node_x86_64",
    "GROUP_NAME": "grp1",
    "SERVICE_TAG": "1B4M8F3",
    "PARENT_SERVICE_TAG": "",
    "HOSTNAME": "slurm-node1",
    "ADMIN_MAC": "bc:97:e1:f0:88:60",
    "ADMIN_IPV4": "10.40.7.101",
    "BMC_MAC": "b0:7b:25:d8:53:04",
    "BMC_IPV4": "172.17.1.104",
    "IB_NIC_NAME": "",
    "IB_IPV4": "",
    "IB_IPV6": "",
    "ADMIN_IPV6": "fd00:40:7::101",
    "BMC_IPV6": "fd00:10:43:1::12",
}


class TestNormalizeRow:
    """Old and canonical rows produce the same canonical keys."""

    def test_old_names_map_to_new_names(self):
        """Old ADMIN_IP and BMC_IP columns are exposed under the new IPv4 names."""
        row = fields.normalize_row(OLD_ROW)
        assert row["ADMIN_IPV4"] == "10.40.7.101"
        assert row["BMC_IPV4"] == "172.17.1.104"
        assert "ADMIN_IP" not in row and "BMC_IP" not in row

    def test_missing_optional_columns_are_added_empty(self):
        """Optional columns absent from the input are added as empty strings."""
        row = fields.normalize_row(OLD_ROW)
        for name in fields.OPTIONAL_COLUMNS:
            assert row[name] == ""

    def test_legacy_ib_ip_maps_to_ib_ipv4(self):
        """The legacy IB_IP column maps to IB_IPV4."""
        row = fields.normalize_row({**OLD_ROW, "IB_NIC_NAME": "", "IB_IP": "192.168.0.11"})
        assert row["IB_IPV4"] == "192.168.0.11"
        assert "IB_IP" not in row

    def test_canonical_row_is_unchanged(self):
        """A canonical row comes back unchanged."""
        assert fields.normalize_row(NEW_ROW) == NEW_ROW

    def test_trailing_xname_is_kept(self):
        """An extra XNAME column is preserved."""
        row = fields.normalize_row({**NEW_ROW, "XNAME": "x1000c0s0b0n0"})
        assert row["XNAME"] == "x1000c0s0b0n0"

    def test_values_are_trimmed(self):
        """Surrounding whitespace is removed from IPv4 values."""
        assert fields.normalize_row(OLD_ROW)["ADMIN_IPV4"] == "10.40.7.101"

    @pytest.mark.parametrize("old,new", sorted(fields.DEPRECATED_ALIASES.items()))
    def test_mixed_old_and_new_name_fails_naming_both(self, old, new):
        """Having both the old and the new name for one column raises, naming both."""
        row = {**NEW_ROW, old: "1.2.3.4", new: "1.2.3.4"}
        with pytest.raises(fields.MappingHeaderError) as exc:
            fields.normalize_row(row)
        assert old in str(exc.value) and new in str(exc.value)


class TestHeaders:
    """Header helpers used by validators and readers."""

    def test_canonical_header_from_old_header(self):
        """An old header maps to the canonical header with the new IPv4 names."""
        old = ["HOSTNAME", "ADMIN_MAC", "ADMIN_IP", "BMC_MAC", "BMC_IP"]
        assert fields.canonical_header(old) == [
            "HOSTNAME", "ADMIN_MAC", "ADMIN_IPV4", "BMC_MAC", "BMC_IPV4",
        ]

    def test_canonical_header_rejects_mixed_header(self):
        """A header with both ADMIN_IP and ADMIN_IPV4 raises MappingHeaderError."""
        with pytest.raises(fields.MappingHeaderError):
            fields.canonical_header(["ADMIN_IP", "ADMIN_IPV4"])

    def test_deprecated_columns_listed_in_header_order(self):
        """Deprecated columns are reported in the order they appear in the header."""
        assert fields.deprecated_columns(["BMC_IP", "HOSTNAME", "ADMIN_IP"]) == [
            "BMC_IP", "ADMIN_IP",
        ]

    def test_canonical_header_constant_ends_with_admin_then_bmc_ipv6(self):
        """The canonical header ends with ADMIN_IPV6 and then BMC_IPV6."""
        assert fields.CANONICAL_HEADERS[-2:] == ("ADMIN_IPV6", "BMC_IPV6")


class TestNormalizeShapes:
    """The filter keeps the shape of every reader's input."""

    def test_list_of_rows(self):
        """A list of rows is returned as a list with normalized keys."""
        result = pxe_mapping_filter.normalize_pxe_mapping([OLD_ROW])
        assert isinstance(result, list) and result[0]["ADMIN_IPV4"] == "10.40.7.101"

    def test_keyed_dict(self):
        """A dict keyed by MAC is returned with normalized row values."""
        result = pxe_mapping_filter.normalize_pxe_mapping({OLD_ROW["ADMIN_MAC"]: OLD_ROW})
        assert result[OLD_ROW["ADMIN_MAC"]]["BMC_IPV4"] == "172.17.1.104"

    def test_read_csv_result_with_list_and_dict(self):
        """A read_csv result with both list and dict members normalizes both."""
        raw = {"changed": False, "list": [OLD_ROW], "dict": {OLD_ROW["ADMIN_MAC"]: OLD_ROW}}
        result = pxe_mapping_filter.normalize_pxe_mapping(raw)
        assert result["changed"] is False
        assert result["list"][0]["ADMIN_IPV4"] == "10.40.7.101"
        assert result["dict"][OLD_ROW["ADMIN_MAC"]]["ADMIN_IPV4"] == "10.40.7.101"

    def test_skipped_read_csv_result_passes_through(self):
        """A skipped read_csv result is returned unchanged."""
        skipped = {
            "changed": False,
            "skipped": True,
            "skip_reason": "Conditional result was False",
        }
        assert pxe_mapping_filter.normalize_pxe_mapping(skipped) == skipped

    def test_input_is_not_modified(self):
        """The filter does not mutate the rows it is given."""
        original = dict(OLD_ROW)
        pxe_mapping_filter.normalize_pxe_mapping([OLD_ROW])
        assert OLD_ROW == original

    def test_mixed_header_raises_filter_error(self):
        """A mixed old/new row raises AnsibleFilterError naming both columns."""
        with pytest.raises(AnsibleFilterError, match="ADMIN_IP and ADMIN_IPV4"):
            pxe_mapping_filter.normalize_pxe_mapping([{**NEW_ROW, "ADMIN_IP": "10.40.7.101"}])

    def test_unsupported_type_raises_filter_error(self):
        """A value that is not rows or a dict raises AnsibleFilterError."""
        with pytest.raises(AnsibleFilterError):
            pxe_mapping_filter.normalize_pxe_mapping("not rows")

    def test_deprecated_columns_reported_for_old_file(self):
        """An old-format file reports both deprecated column names."""
        result = pxe_mapping_filter.pxe_mapping_deprecated_columns({"list": [OLD_ROW]})
        assert result == ["ADMIN_IP", "BMC_IP"]

    def test_no_deprecated_columns_for_canonical_or_empty_file(self):
        """A canonical or empty file reports no deprecated columns."""
        assert pxe_mapping_filter.pxe_mapping_deprecated_columns([NEW_ROW]) == []
        assert pxe_mapping_filter.pxe_mapping_deprecated_columns({"list": [], "dict": {}}) == []

    def test_filter_module_exposes_both_filters(self):
        """FilterModule registers the four PXE mapping filters."""
        names = pxe_mapping_filter.FilterModule().filters()
        assert set(names) == {
            "normalize_pxe_mapping",
            "pxe_bmc_endpoints",
            "pxe_ipv6_allowed",
            "pxe_mapping_deprecated_columns",
        }


class TestBmcEndpoint:
    """ER-ORCH-013 FR-1.5: PXE boot reaches the iDRAC over BMC_IPV6 first."""

    @pytest.mark.parametrize(
        "ipv4,ipv6,expected",
        [
            ("172.17.1.104", "fd00:10:43:1::12",
             {"endpoint": "fd00:10:43:1::12", "family": "ipv6",
              "fallback": "172.17.1.104", "host_key": "172.17.1.104"}),
            ("172.17.1.104", "",
             {"endpoint": "172.17.1.104", "family": "ipv4",
              "fallback": "", "host_key": "172.17.1.104"}),
            ("", "fd00:10:43:1::12",
             {"endpoint": "fd00:10:43:1::12", "family": "ipv6",
              "fallback": "", "host_key": "bmc-1B4M8F3"}),
            ("", "", {"endpoint": "", "family": "", "fallback": "", "host_key": ""}),
        ],
    )
    def test_address_choice(self, ipv4, ipv6, expected):
        """BMC_IPV6 is chosen when present, IPv4 otherwise, with the right host key."""
        row = {"SERVICE_TAG": "1B4M8F3", "BMC_IPV4": ipv4, "BMC_IPV6": ipv6}
        assert fields.bmc_endpoint(row) == expected

    def test_inventory_key_is_never_an_ipv6_literal(self):
        """The inventory host key never contains a colon, even for IPv6-only rows."""
        row = {"SERVICE_TAG": "T1", "BMC_IPV4": "", "BMC_IPV6": "fd00::12"}
        assert ":" not in fields.bmc_endpoint(row)["host_key"]

    def test_filter_adds_columns_and_keeps_rows(self):
        """The pxe_bmc_endpoints filter adds endpoint columns and does not mutate input."""
        rows = [
            {**NEW_ROW},
            {**NEW_ROW, "SERVICE_TAG": "T2", "BMC_IPV4": "", "BMC_IPV6": "fd00::14"},
        ]
        result = pxe_mapping_filter.pxe_bmc_endpoints(rows)
        assert result[0]["BMC_ENDPOINT"] == "fd00:10:43:1::12"
        assert result[0]["BMC_FALLBACK"] == "172.17.1.104"
        assert result[1]["BMC_HOST_KEY"] == "bmc-T2"
        assert result[1]["BMC_FAMILY"] == "ipv6"
        assert rows[0] == NEW_ROW

    def test_filter_rejects_non_list(self):
        """pxe_bmc_endpoints raises AnsibleFilterError for a non-list input."""
        with pytest.raises(AnsibleFilterError):
            pxe_mapping_filter.pxe_bmc_endpoints({"list": []})


class TestBmcIpv6Class:
    """ER-ORCH-013 FR-1.5 / AC-012: BMC_IPV6 is global unicast or unique-local."""

    @pytest.mark.parametrize(
        "value",
        ["fd00:10:43:1::12", "FD00::1", " fd00:10:43:1::12 ", "2001:db8::1", "2a00:1450::1"],
    )
    def test_accepted_classes(self, value):
        """Unique-local and global unicast addresses are accepted."""
        assert fields.is_global_or_ula(value) is True
        assert pxe_mapping_filter.pxe_ipv6_allowed(value) is True

    @pytest.mark.parametrize(
        "value",
        [
            "fe80::1", "fe80::1234:56ff:fe78:9abc", "::1", "::", "ff02::1", "ff05::2",
            "10.0.0.1", "not-an-address", "", "fd00::1/64",
        ],
    )
    def test_rejected_classes(self, value):
        """Link-local, loopback, multicast, unspecified and malformed values are rejected."""
        assert fields.is_global_or_ula(value) is False
        assert pxe_mapping_filter.pxe_ipv6_allowed(value) is False
