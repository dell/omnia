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
        row = fields.normalize_row(OLD_ROW)
        assert row["ADMIN_IPV4"] == "10.40.7.101"
        assert row["BMC_IPV4"] == "172.17.1.104"
        assert "ADMIN_IP" not in row and "BMC_IP" not in row

    def test_missing_optional_columns_are_added_empty(self):
        row = fields.normalize_row(OLD_ROW)
        for name in fields.OPTIONAL_COLUMNS:
            assert row[name] == ""

    def test_legacy_ib_ip_maps_to_ib_ipv4(self):
        row = fields.normalize_row({**OLD_ROW, "IB_NIC_NAME": "", "IB_IP": "192.168.0.11"})
        assert row["IB_IPV4"] == "192.168.0.11"
        assert "IB_IP" not in row

    def test_canonical_row_is_unchanged(self):
        assert fields.normalize_row(NEW_ROW) == NEW_ROW

    def test_trailing_xname_is_kept(self):
        row = fields.normalize_row({**NEW_ROW, "XNAME": "x1000c0s0b0n0"})
        assert row["XNAME"] == "x1000c0s0b0n0"

    def test_values_are_trimmed(self):
        assert fields.normalize_row(OLD_ROW)["ADMIN_IPV4"] == "10.40.7.101"

    @pytest.mark.parametrize("old,new", sorted(fields.DEPRECATED_ALIASES.items()))
    def test_mixed_old_and_new_name_fails_naming_both(self, old, new):
        row = {**NEW_ROW, old: "1.2.3.4", new: "1.2.3.4"}
        with pytest.raises(fields.MappingHeaderError) as exc:
            fields.normalize_row(row)
        assert old in str(exc.value) and new in str(exc.value)


class TestHeaders:
    """Header helpers used by validators and readers."""

    def test_canonical_header_from_old_header(self):
        old = ["HOSTNAME", "ADMIN_MAC", "ADMIN_IP", "BMC_MAC", "BMC_IP"]
        assert fields.canonical_header(old) == ["HOSTNAME", "ADMIN_MAC", "ADMIN_IPV4", "BMC_MAC", "BMC_IPV4"]

    def test_canonical_header_rejects_mixed_header(self):
        with pytest.raises(fields.MappingHeaderError):
            fields.canonical_header(["ADMIN_IP", "ADMIN_IPV4"])

    def test_deprecated_columns_listed_in_header_order(self):
        assert fields.deprecated_columns(["BMC_IP", "HOSTNAME", "ADMIN_IP"]) == ["BMC_IP", "ADMIN_IP"]

    def test_canonical_header_constant_ends_with_admin_then_bmc_ipv6(self):
        assert fields.CANONICAL_HEADERS[-2:] == ("ADMIN_IPV6", "BMC_IPV6")


class TestNormalizeShapes:
    """The filter keeps the shape of every reader's input."""

    def test_list_of_rows(self):
        result = pxe_mapping_filter.normalize_pxe_mapping([OLD_ROW])
        assert isinstance(result, list) and result[0]["ADMIN_IPV4"] == "10.40.7.101"

    def test_keyed_dict(self):
        result = pxe_mapping_filter.normalize_pxe_mapping({OLD_ROW["ADMIN_MAC"]: OLD_ROW})
        assert result[OLD_ROW["ADMIN_MAC"]]["BMC_IPV4"] == "172.17.1.104"

    def test_read_csv_result_with_list_and_dict(self):
        raw = {"changed": False, "list": [OLD_ROW], "dict": {OLD_ROW["ADMIN_MAC"]: OLD_ROW}}
        result = pxe_mapping_filter.normalize_pxe_mapping(raw)
        assert result["changed"] is False
        assert result["list"][0]["ADMIN_IPV4"] == "10.40.7.101"
        assert result["dict"][OLD_ROW["ADMIN_MAC"]]["ADMIN_IPV4"] == "10.40.7.101"

    def test_skipped_read_csv_result_passes_through(self):
        skipped = {"changed": False, "skipped": True, "skip_reason": "Conditional result was False"}
        assert pxe_mapping_filter.normalize_pxe_mapping(skipped) == skipped

    def test_input_is_not_modified(self):
        original = dict(OLD_ROW)
        pxe_mapping_filter.normalize_pxe_mapping([OLD_ROW])
        assert OLD_ROW == original

    def test_mixed_header_raises_filter_error(self):
        with pytest.raises(AnsibleFilterError, match="ADMIN_IP and ADMIN_IPV4"):
            pxe_mapping_filter.normalize_pxe_mapping([{**NEW_ROW, "ADMIN_IP": "10.40.7.101"}])

    def test_unsupported_type_raises_filter_error(self):
        with pytest.raises(AnsibleFilterError):
            pxe_mapping_filter.normalize_pxe_mapping("not rows")

    def test_deprecated_columns_reported_for_old_file(self):
        assert pxe_mapping_filter.pxe_mapping_deprecated_columns({"list": [OLD_ROW]}) == ["ADMIN_IP", "BMC_IP"]

    def test_no_deprecated_columns_for_canonical_or_empty_file(self):
        assert pxe_mapping_filter.pxe_mapping_deprecated_columns([NEW_ROW]) == []
        assert pxe_mapping_filter.pxe_mapping_deprecated_columns({"list": [], "dict": {}}) == []

    def test_filter_module_exposes_both_filters(self):
        names = pxe_mapping_filter.FilterModule().filters()
        assert set(names) == {"normalize_pxe_mapping", "pxe_bmc_endpoints", "pxe_mapping_deprecated_columns"}


class TestBmcEndpoint:
    """ER-ORCH-013 FR-1.5: PXE boot reaches the iDRAC over BMC_IPV6 first."""

    @pytest.mark.parametrize(
        "ipv4,ipv6,expected",
        [
            ("172.17.1.104", "fd00:10:43:1::12",
             {"endpoint": "fd00:10:43:1::12", "family": "ipv6", "fallback": "172.17.1.104",
              "host_key": "172.17.1.104"}),
            ("172.17.1.104", "",
             {"endpoint": "172.17.1.104", "family": "ipv4", "fallback": "", "host_key": "172.17.1.104"}),
            ("", "fd00:10:43:1::12",
             {"endpoint": "fd00:10:43:1::12", "family": "ipv6", "fallback": "", "host_key": "bmc-1B4M8F3"}),
            ("", "", {"endpoint": "", "family": "", "fallback": "", "host_key": ""}),
        ],
    )
    def test_address_choice(self, ipv4, ipv6, expected):
        row = {"SERVICE_TAG": "1B4M8F3", "BMC_IPV4": ipv4, "BMC_IPV6": ipv6}
        assert fields.bmc_endpoint(row) == expected

    def test_inventory_key_is_never_an_ipv6_literal(self):
        row = {"SERVICE_TAG": "T1", "BMC_IPV4": "", "BMC_IPV6": "fd00::12"}
        assert ":" not in fields.bmc_endpoint(row)["host_key"]

    def test_filter_adds_columns_and_keeps_rows(self):
        rows = [{**NEW_ROW}, {**NEW_ROW, "SERVICE_TAG": "T2", "BMC_IPV4": "", "BMC_IPV6": "fd00::14"}]
        result = pxe_mapping_filter.pxe_bmc_endpoints(rows)
        assert result[0]["BMC_ENDPOINT"] == "fd00:10:43:1::12" and result[0]["BMC_FALLBACK"] == "172.17.1.104"
        assert result[1]["BMC_HOST_KEY"] == "bmc-T2" and result[1]["BMC_FAMILY"] == "ipv6"
        assert rows[0] == NEW_ROW

    def test_filter_rejects_non_list(self):
        with pytest.raises(AnsibleFilterError):
            pxe_mapping_filter.pxe_bmc_endpoints({"list": []})
