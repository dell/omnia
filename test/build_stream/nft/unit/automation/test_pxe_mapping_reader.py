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

"""TC-UT-008: mapping-file reader of the node-registration roles (ER-BSM-006 FR-8.1).

Canonical (ADMIN_IPV4, BMC_IPV4) and old (ADMIN_IP, BMC_IP) headers resolve the
same addresses; a mixed header or a row without a BMC IPv4 address fails before
any node is registered; the roles key every lookup on BMC_IPV4.
"""

import importlib.util
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

BS = Path(__file__).resolve().parents[5] / "src" / "build_stream"
READER = BS / "plugins" / "module_utils" / "node_registration" / "mapping_reader.py"
TASKS = BS / "roles" / "pxe_buildstream_manager" / "tasks"

CANONICAL = ("FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,HOSTNAME,ADMIN_MAC,"
             "ADMIN_IPV4,BMC_MAC,BMC_IPV4,IB_NIC_NAME,IB_IPV4,IB_IPV6,ADMIN_IPV6,BMC_IPV6")
ROWS = ["slurm_node_x86_64,grp1,ABC1,,cn01,aa:bb:cc:00:00:01,172.16.107.11,aa:bb:cc:00:01:01,172.17.107.11,,,,"
        "fd00::11,fd00::111",
        "slurm_node_x86_64,grp1,ABC2,,cn02,aa:bb:cc:00:00:02,172.16.107.12,aa:bb:cc:00:01:02,172.17.107.12,,,,,"]
OLD = "FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,HOSTNAME,ADMIN_MAC,ADMIN_IP,BMC_MAC,BMC_IP"
OLD_ROWS = [",".join(row.split(",")[:9]) for row in ROWS]


@pytest.fixture(name="reader", scope="module")
def fixture_reader():
    spec = importlib.util.spec_from_file_location("bsm_mapping_reader", READER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _csv(header, rows):
    return "\n".join([header] + rows) + "\n"


class TestReader:
    """Header forms, column lookup by name and the BMC_IPV4 key."""

    def test_canonical_header(self, reader):
        result = reader.read_mapping(_csv(CANONICAL, ROWS))
        assert result["errors"] == [] and result["deprecated"] == []
        assert [row["BMC_IPV4"] for row in result["rows"]] == ["172.17.107.11", "172.17.107.12"]
        assert [row["ADMIN_IPV4"] for row in result["rows"]] == ["172.16.107.11", "172.16.107.12"]
        assert result["header"] == result["columns"] == CANONICAL.split(",")

    def test_old_header_gives_the_same_addresses(self, reader):
        canonical = reader.read_mapping(_csv(CANONICAL, ROWS))
        old = reader.read_mapping(_csv(OLD, OLD_ROWS))
        assert old["errors"] == []
        assert old["deprecated"] == ["ADMIN_IP", "BMC_IP"]
        for key in ("BMC_IPV4", "ADMIN_IPV4", "SERVICE_TAG", "HOSTNAME"):
            assert [row[key] for row in old["rows"]] == [row[key] for row in canonical["rows"]]
        assert old["header"] == OLD.split(",")
        assert "BMC_IPV4" in old["columns"] and "BMC_IP" not in old["columns"]
        warning = reader.deprecation_warning(old["deprecated"])
        assert "BMC_IP (use BMC_IPV4)" in warning and "ADMIN_IP (use ADMIN_IPV4)" in warning

    def test_columns_located_by_name(self, reader):
        """Reordered columns and the added IPv6 columns do not change the IPv4 keys."""
        header = "BMC_IPV6,BMC_IPV4,HOSTNAME,SERVICE_TAG,ADMIN_IPV6,ADMIN_IPV4"
        result = reader.read_mapping(_csv(header, ["fd00::31,172.17.0.9,cn09,TAG9,fd00::9,172.16.0.9"]))
        assert result["errors"] == []
        assert result["rows"][0]["BMC_IPV4"] == "172.17.0.9"
        assert result["rows"][0]["ADMIN_IPV4"] == "172.16.0.9"

    @pytest.mark.parametrize("header", [CANONICAL + ",BMC_IP", OLD + ",BMC_IPV4", OLD + ",ADMIN_IPV4"])
    def test_mixed_header_fails(self, reader, header):
        result = reader.read_mapping(_csv(header, []))
        assert result["rows"] == []
        text = " ".join(result["errors"])
        assert "no node was registered" in text
        old, new = ("ADMIN_IP", "ADMIN_IPV4") if header.endswith("ADMIN_IPV4") else ("BMC_IP", "BMC_IPV4")
        assert f"both the {old} and the {new} column" in text

    def test_row_with_only_a_bmc_ipv6_stops(self, reader):
        row = ("slurm_node_x86_64,grp1,CN09TAG,,cn09,aa:bb:cc:00:00:09,172.16.107.19,aa:bb:cc:00:01:09,,,,,"
               "fd00::19,fd00::31")
        result = reader.read_mapping(_csv(CANONICAL, ROWS + [row]))
        assert len(result["errors"]) == 1
        message = result["errors"][0]
        assert "SERVICE_TAG CN09TAG (HOSTNAME cn09) has only BMC_IPV6 fd00::31" in message
        assert "Give each row a BMC_IPV4 address or remove it from the restart run" in message
        assert "ABC1" not in message

    def test_ipv6_in_the_ipv4_column_is_not_used_as_a_key(self, reader):
        result = reader.read_mapping(_csv(OLD, ["g,grp,TAGX,,cnx,aa,172.16.0.1,bb,fd00::1"]))
        assert "has BMC_IPV4 'fd00::1', which is not an IPv4 address" in result["errors"][0]

    def test_missing_column_empty_file_blank_lines_and_short_rows(self, reader):
        assert "has no BMC_IPV4 column" in reader.read_mapping(_csv("SERVICE_TAG,HOSTNAME", []))["errors"][0]
        assert reader.read_mapping("")["errors"] == ["pxe_mapping_file.csv is empty."]
        result = reader.read_mapping("SERVICE_TAG,BMC_IPV4,ADMIN_IPV4\nT1,10.0.0.1\n\n")
        assert result["errors"] == []
        assert result["rows"] == [{"SERVICE_TAG": "T1", "BMC_IPV4": "10.0.0.1", "ADMIN_IPV4": ""}]


def _all_text():
    return {path.name: path.read_text(encoding="utf-8") for path in TASKS.glob("*.yml")}


class TestRoleWiring:
    """The roles read the file through the reader and key on the canonical names."""

    def test_effective_csv_uses_the_reader(self):
        tasks = yaml.safe_load((TASKS / "generate_effective_csv.yml").read_text(encoding="utf-8"))
        read = next(task for task in tasks if task.get("name") == "Read PXE mapping file")
        assert "bsm_pxe_mapping_reader" in read and "community.general.read_csv" not in read
        assert read["bsm_pxe_mapping_reader"]["path"].endswith("/pxe_mapping_file.csv")

    def test_no_lookup_by_old_column_names(self):
        for name, text in _all_text().items():
            body = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
            for old in ("'BMC_IP'", "'ADMIN_IP'", "BMC_IP,", "BMC_IP }", "item.BMC_IP "):
                assert old not in body, f"{name} still reads {old}"

    def test_canonical_keys_and_input_header(self):
        """Effective CSV keeps the file header; node results and restart state key on IPv4 columns."""
        text = _all_text()
        assert "bsm_pxe_csv_data.header" in text["generate_effective_csv.yml"]
        assert "_csv_header | join(',')" in text["generate_effective_csv.yml"]
        assert "is match('^[0-9]{1,3}([.][0-9]{1,3}){3}$')" in text["write_node_results.yml"]
        assert "bmc_ip: BMC_IPV4" in text["update_restart_state.yml"]
