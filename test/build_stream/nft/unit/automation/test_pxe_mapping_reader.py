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

"""TC-UT-008: mapping-file reader of the node-registration roles (ER-BSM-006 FR-8.1)."""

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
ROWS = [
    "slurm_node_x86_64,grp1,ABC1,,cn01,aa:bb:cc:00:00:01,172.16.107.11,"
    "aa:bb:cc:00:01:01,172.17.107.11,,,,fd00::11,fd00::111",
    "slurm_node_x86_64,grp1,ABC2,,cn02,aa:bb:cc:00:00:02,172.16.107.12,"
    "aa:bb:cc:00:01:02,172.17.107.12,,,,,",
]
OLD = ("FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,HOSTNAME,"
       "ADMIN_MAC,ADMIN_IP,BMC_MAC,BMC_IP")
OLD_ROWS = [",".join(row.split(",")[:9]) for row in ROWS]


@pytest.fixture(name="reader", scope="module")
def fixture_reader():
    """Load the product mapping reader from the source tree."""
    spec = importlib.util.spec_from_file_location("bsm_mapping_reader", READER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _csv(header, rows):
    """Build CSV text from a header and rows."""
    return "\n".join([header] + rows) + "\n"


class TestReader:
    """Header forms, column lookup by name and the BMC_IPV4 key."""

    def test_canonical_header(self, reader):
        """The canonical header is read by name and keys on the IPv4 columns."""
        result = reader.read_mapping(_csv(CANONICAL, ROWS))
        assert result["errors"] == [] and result["deprecated"] == []
        assert [row["BMC_IPV4"] for row in result["rows"]] == ["172.17.107.11", "172.17.107.12"]
        assert result["header"] == result["columns"] == CANONICAL.split(",")

    def test_old_header_gives_the_same_addresses(self, reader):
        """ADMIN_IP and BMC_IP give the same rows as the canonical names, with a warning."""
        canonical = reader.read_mapping(_csv(CANONICAL, ROWS))
        old = reader.read_mapping(_csv(OLD, OLD_ROWS))
        assert old["errors"] == []
        assert old["deprecated"] == ["ADMIN_IP", "BMC_IP"]
        for key in ("BMC_IPV4", "ADMIN_IPV4", "SERVICE_TAG", "HOSTNAME"):
            assert [row[key] for row in old["rows"]] == [row[key] for row in canonical["rows"]]
        assert old["header"] == OLD.split(",") and "BMC_IP" not in old["columns"]
        warning = reader.deprecation_warning(old["deprecated"])
        assert "BMC_IP (use BMC_IPV4)" in warning and "ADMIN_IP (use ADMIN_IPV4)" in warning

    def test_columns_located_by_name(self, reader):
        """Reordered columns and the added IPv6 columns do not change the IPv4 keys."""
        header = "BMC_IPV6,BMC_IPV4,HOSTNAME,SERVICE_TAG,ADMIN_IPV6,ADMIN_IPV4"
        row = "fd00::31,172.17.0.9,cn09,TAG9,fd00::9,172.16.0.9"
        result = reader.read_mapping(_csv(header, [row]))
        assert result["errors"] == []
        assert (result["rows"][0]["BMC_IPV4"], result["rows"][0]["ADMIN_IPV4"]) == (
            "172.17.0.9", "172.16.0.9")

    @pytest.mark.parametrize(("header", "old", "new"), [
        (CANONICAL + ",BMC_IP", "BMC_IP", "BMC_IPV4"),
        (OLD + ",BMC_IPV4", "BMC_IP", "BMC_IPV4"),
        (OLD + ",ADMIN_IPV4", "ADMIN_IP", "ADMIN_IPV4"),
    ])
    def test_mixed_header_fails(self, reader, header, old, new):
        """An old and a new name for one column fail before any node is registered."""
        result = reader.read_mapping(_csv(header, []))
        text = " ".join(result["errors"])
        assert result["rows"] == [] and "no node was registered" in text
        assert f"both the {old} and the {new} column" in text

    def test_row_with_only_a_bmc_ipv6_stops(self, reader):
        """A row without a BMC IPv4 is named by service tag and stops the restart path."""
        row = ("slurm_node_x86_64,grp1,CN09TAG,,cn09,aa:bb:cc:00:00:09,172.16.107.19,"
               "aa:bb:cc:00:01:09,,,,,fd00::19,fd00::31")
        result = reader.read_mapping(_csv(CANONICAL, ROWS + [row]))
        assert len(result["errors"]) == 1
        message = result["errors"][0]
        assert "SERVICE_TAG CN09TAG (HOSTNAME cn09) has only BMC_IPV6 fd00::31" in message
        assert "Give each row a BMC_IPV4 address or remove it from the restart run" in message
        assert "ABC1" not in message
        wrong = reader.read_mapping(_csv(OLD, ["g,grp,TAGX,,cnx,aa,172.16.0.1,bb,fd00::1"]))
        assert "has BMC_IPV4 'fd00::1', which is not an IPv4 address" in wrong["errors"][0]

    def test_missing_column_empty_file_blank_lines_and_short_rows(self, reader):
        """Edge cases: no BMC column, empty file, blank lines and short rows."""
        no_bmc = reader.read_mapping(_csv("SERVICE_TAG,HOSTNAME", []))
        assert "has no BMC_IPV4 column" in no_bmc["errors"][0]
        assert reader.read_mapping("")["errors"] == ["pxe_mapping_file.csv is empty."]
        result = reader.read_mapping("SERVICE_TAG,BMC_IPV4,ADMIN_IPV4\nT1,10.0.0.1\n\n")
        assert result["errors"] == []
        assert result["rows"] == [{"SERVICE_TAG": "T1", "BMC_IPV4": "10.0.0.1", "ADMIN_IPV4": ""}]


def _all_text():
    """Return the text of every task file of the role by file name."""
    return {path.name: path.read_text(encoding="utf-8") for path in TASKS.glob("*.yml")}


class TestRoleWiring:
    """The roles read the file through the reader and key on the canonical names."""

    def test_effective_csv_uses_the_reader(self):
        """The effective CSV is built from the reader, not read_csv."""
        tasks = yaml.safe_load((TASKS / "generate_effective_csv.yml").read_text(encoding="utf-8"))
        read = next(task for task in tasks if task.get("name") == "Read PXE mapping file")
        assert "bsm_pxe_mapping_reader" in read and "community.general.read_csv" not in read
        assert read["bsm_pxe_mapping_reader"]["path"].endswith("/pxe_mapping_file.csv")

    def test_no_lookup_by_old_column_names(self):
        """No task reads a column by its deprecated name."""
        for name, text in _all_text().items():
            lines = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
            body = "\n".join(lines)
            for old in ("'BMC_IP'", "'ADMIN_IP'", "BMC_IP,", "BMC_IP }", "item.BMC_IP "):
                assert old not in body, f"{name} still reads {old}"

    def test_canonical_keys_and_input_header(self):
        """Effective CSV keeps the file header; results and restart state key on IPv4."""
        text = _all_text()
        assert "bsm_pxe_csv_data.header" in text["generate_effective_csv.yml"]
        assert "_csv_header | join(',')" in text["generate_effective_csv.yml"]
        assert "is match('^[0-9]{1,3}([.][0-9]{1,3}){3}$')" in text["write_node_results.yml"]
        assert "bmc_ip: BMC_IPV4" in text["update_restart_state.yml"]
