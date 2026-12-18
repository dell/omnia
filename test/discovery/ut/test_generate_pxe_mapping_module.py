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

"""Unit tests for the PXE mapping generator module (TC-UT-007).

The address and XNAME helpers are checked at their boundaries, and the module
entry point runs with a stub of ``AnsibleModule`` and a real output file: the
group resolution, the Scalable Unit and parent service tag assignment, the XNAME
rejection of duplicates, the file permissions and the failure paths.
"""

# Pytest injects fixtures by reusing fixture function names as test arguments,
# and descriptive test names make per-test docstrings redundant.
# pylint: disable=missing-function-docstring,missing-class-docstring,redefined-outer-name,protected-access,too-few-public-methods,too-many-public-methods

import csv
import importlib.util
import stat
from pathlib import Path

import pytest

from ut.ansible_stub import ModuleExit, StubModule

MODULE_PATH = (
    Path(__file__).resolve().parents[3]
    / "src" / "discovery" / "plugins" / "modules" / "generate_pxe_mapping.py"
)
_spec = importlib.util.spec_from_file_location("generate_pxe_mapping_coverage", str(MODULE_PATH))
pxe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pxe)


# ─── Functional group resolution ─────────────────────────────────────────────


class TestResolveFunctionalGroup:
    @pytest.mark.parametrize(
        ("name", "valid", "expected"),
        [
            ("slurm_node_rhel_10_0_x86_64", True, "slurm_node_rhel_10_0_x86_64"),
            ("slurm_node_x86_64", True, "slurm_node_rhel_10_2_x86_64"),
            ("fg_gpu_rhel_10_0_aarch64", True, "fg_gpu_rhel_10_0_aarch64"),
            ("fg_gpu_aarch64", True, "fg_gpu_rhel_10_2_aarch64"),
        ],
    )
    def test_valid_groups_are_resolved_with_the_os_identity(self, name, valid, expected):
        result = pxe.resolve_functional_group(name, os_type="RHEL", os_version="10.2")
        assert result == (valid, expected, "")

    @pytest.mark.parametrize(
        ("name", "reason"),
        [
            ("", "is empty"),
            ("fg_gpu_ppc64le", "Unsupported architecture suffix 'ppc64le' in flexible group"),
            ("fg_gpu_unknown", "Flexible group 'fg_gpu_unknown' is missing required architecture"),
            ("slurm_node_s390x", "Unsupported architecture suffix 's390x' in predefined group"),
            ("slurm_node_rhel_10_0", "Predefined group 'slurm_node_rhel_10_0' is missing required"),
            ("custom_group", "missing mandatory 'fg_' prefix"),
        ],
    )
    def test_invalid_groups_are_rejected_with_a_reason(self, name, reason):
        valid, resolved, error = pxe.resolve_functional_group(name)
        assert valid is False
        assert resolved == ""
        assert reason in error

    def test_supported_group_check_requires_the_group_to_be_unchanged(self):
        assert pxe._is_supported_functional_group("slurm_node_rhel_10_0_x86_64") is True
        assert pxe._is_supported_functional_group("slurm_node_x86_64") is False
        assert pxe._is_supported_functional_group("") is False
        assert pxe._is_supported_functional_group("custom") is False


# ─── Value helpers ───────────────────────────────────────────────────────────


class TestHelpers:
    @pytest.mark.parametrize("value", ["=SUM(1)", "+1", "-1", "@cmd", "\tx", "\rx"])
    def test_formula_prefixes_are_neutralized(self, value):
        assert pxe._sanitize_csv_value(value) == "'" + value

    def test_plain_and_empty_values_are_unchanged(self):
        assert pxe._sanitize_csv_value("node1") == "node1"
        assert pxe._sanitize_csv_value("") == ""

    @pytest.mark.parametrize(
        ("hostname", "expected"),
        [
            ("idrac-SUA99R999OU30C2", "SUA99"),
            ("SU1R2OU1C5", "SU1"),
            ("idrac-JCGT033", ""),
            ("", ""),
        ],
    )
    def test_scalable_unit_comes_from_the_hostname(self, hostname, expected):
        assert pxe.extract_su_from_hostname(hostname) == expected

    @pytest.mark.parametrize(
        ("subnet", "bmc", "expected"),
        [
            ("172.16.0.0", "10.5.3.45", "172.16.3.45"),
            ("", "10.5.3.45", ""),
            ("172.16.0.0", "", ""),
            ("172.16.0", "10.5.3.45", ""),
            ("172.16.0.0", "10.5.3", ""),
            ("172.16.0.0", "10.5.3.$(id)", ""),
            ("172.16.0.0", "10.5.3.999", ""),
        ],
    )
    def test_admin_and_infiniband_addresses_are_derived_and_validated(self, subnet, bmc, expected):
        assert pxe.calculate_admin_ip(subnet, bmc) == expected
        assert pxe.calculate_ib_ip(subnet, bmc) == expected

    @pytest.mark.parametrize(
        ("row", "rack", "uslot", "expected"),
        [
            (0, 0, 0, "x1000c0s0b0n0"),
            (3, 10, 5, "x1003c2s1b5n0"),
            (8999, 2047, 255, "x9999c7s255b255n0"),
            (9000, 0, 0, ""),
            (0, 2048, 0, ""),
            (0, 0, 256, ""),
            (-1, 0, 0, ""),
            ("x", 0, 0, ""),
            (None, 0, 0, ""),
        ],
    )
    def test_xname_is_built_only_from_values_in_range(self, row, rack, uslot, expected):
        assert pxe.construct_xname(row, rack, uslot) == expected

    @pytest.mark.parametrize(
        ("value", "expected"),
        [("Aisle3", 3), ("Rack12", 12), ("5", 5), (7, 7), ("", None), (None, None), ("abc", None)],
    )
    def test_numbers_are_taken_from_location_labels(self, value, expected):
        assert pxe._extract_number(value) == expected

    def test_hostnames_are_zero_padded(self):
        assert pxe.generate_hostname("nid", 7, 3) == "nid007"
        assert pxe.generate_hostname("n", 1234, 2) == "n1234"


# ─── Module entry point ──────────────────────────────────────────────────────


def server(tag, **extra):
    base = {
        "service_tag": tag, "idrac_ip": "10.5.3.45", "idrac_mac": "bb:bb", "first_nic_mac": "aa:aa",
    }
    base.update(extra)
    return base


@pytest.fixture
def run_module(monkeypatch, tmp_path):
    def run(servers, check_mode=False, output=None, **params):
        output_file = str(output or tmp_path / "out" / "mapping.csv")
        values = {
            "servers": servers,
            "output_file": output_file,
            "functional_group": pxe.DEFAULT_FUNCTIONAL_GROUP,
            "group_name": "grp0",
            "hostname_prefix": "nid",
            "hostname_start": 1,
            "hostname_padding": 3,
            "ib_subnet": "",
            "ipv6_subnet": "",
            "admin_subnet": "",
            "os_type": "rhel",
            "os_version": "10_0",
            "omit_invalid_groups": False,
            "discovery_mechanism": "ome",
            "admin_addr_mode": "ipv4-only",
            "admin_ipv6_subnet": "",
            "primary_oim_admin_ipv6": "",
            "admin_ipv6_netmask_bits": "",
            "ib_ipv6_netmask_bits": "",
            "ib_addr_mode": "ipv4-only",
        }
        values.update(params)
        module = StubModule(values, check_mode)
        monkeypatch.setattr(pxe, "AnsibleModule", lambda **_kwargs: module)
        with pytest.raises(ModuleExit) as exited:
            pxe.main()
        return exited.value, module, output_file

    return run


def read_rows(path):
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


class TestMain:
    def test_check_mode_reports_the_count_and_writes_nothing(self, run_module):
        exited, _, output = run_module([server("A"), server("B")], check_mode=True)
        assert not exited.failed
        assert exited.result["server_count"] == 2
        assert exited.result["changed"] is True
        assert not Path(output).exists()

    def test_ome_servers_get_hostnames_addresses_su_and_xname(self, run_module):
        servers = [
            server(
                "TAG1",
                group_name="slurm_node_x86_64",
                idrac_hostname="idrac-SUA1R2OU3C4",
                ib_nic_name="InfiniBand.Slot.1-1",
                aisle="Aisle3", rack="Rack10", rackslot="5",
            ),
            server("TAG2", idrac_ip="10.5.3.46"),
        ]
        exited, _, output = run_module(
            servers,
            admin_subnet="172.16.0.0",
            ib_subnet="192.168.2.0",
            ipv6_subnet="fd00:1b::",
            os_version="10.2",
        )
        assert not exited.failed
        assert exited.result["server_count"] == 2
        rows = read_rows(output)
        first, second = rows
        assert first["FUNCTIONAL_GROUP_NAME"] == "slurm_node_rhel_10_2_x86_64"
        assert first["GROUP_NAME"] == "SUA1"
        assert first["HOSTNAME"] == "nid001"
        assert first["ADMIN_IPV4"] == "172.16.3.45"
        assert first["IB_IPV4"] == "192.168.3.45"
        assert first["IB_IPV6"] == ""
        assert first["XNAME"] == "x1003c2s1b5n0"
        assert second["FUNCTIONAL_GROUP_NAME"] == pxe.DEFAULT_FUNCTIONAL_GROUP
        assert second["GROUP_NAME"] == "grp0"
        assert second["HOSTNAME"] == "nid002"
        assert second["IB_IPV4"] == ""

    def test_the_file_is_not_readable_by_others(self, run_module):
        _, _, output = run_module([server("A")])
        assert stat.S_IMODE(Path(output).stat().st_mode) == 0o640

    def test_an_existing_file_gets_the_secure_mode_again(self, run_module, tmp_path):
        target = tmp_path / "existing.csv"
        target.write_text("old", encoding="utf-8")
        target.chmod(0o666)
        _, _, output = run_module([server("A")], output=target)
        assert stat.S_IMODE(Path(output).stat().st_mode) == 0o640

    def test_children_get_the_parent_service_tag_of_their_scalable_unit(self, run_module):
        servers = [
            server("KUBE", group_name="service_kube_node_x86_64", idrac_hostname="SU1R1OU1C1"),
            server("SLURM1", group_name="slurm_node_x86_64", idrac_hostname="SU1R1OU1C2"),
            server("SLURM2", group_name="slurm_node_x86_64", idrac_hostname="SU2R1OU1C2"),
        ]
        _, _, output = run_module(servers)
        by_tag = {row["SERVICE_TAG"]: row for row in read_rows(output)}
        assert by_tag["SLURM1"]["PARENT_SERVICE_TAG"] == "KUBE"
        assert by_tag["SLURM2"]["PARENT_SERVICE_TAG"] == ""
        assert by_tag["KUBE"]["PARENT_SERVICE_TAG"] == ""

    def test_an_invalid_group_falls_back_to_the_default_with_a_warning(self, run_module):
        exited, module, output = run_module([server("BAD", group_name="custom_group")])
        row = read_rows(output)[0]
        assert row["FUNCTIONAL_GROUP_NAME"] == pxe.DEFAULT_FUNCTIONAL_GROUP
        assert exited.result["rejected_servers"][0]["service_tag"] == "BAD"
        assert exited.result["omitted_servers"] == []
        assert any("BAD" in w and "fg_" in w for w in module.warnings)

    def test_an_invalid_group_can_be_omitted(self, run_module):
        servers = [server("BAD", group_name="custom_group"), server("GOOD", idrac_ip="10.5.3.46")]
        exited, _, output = run_module(servers, omit_invalid_groups=True)
        assert exited.result["server_count"] == 1
        assert exited.result["omitted_servers"][0]["service_tag"] == "BAD"
        assert [row["SERVICE_TAG"] for row in read_rows(output)] == ["GOOD"]

    def test_magellan_reads_the_group_and_unit_from_the_inventory_columns(self, run_module):
        servers = [
            server(
                "MAG1",
                functional_group="fg_gpu_x86_64",
                group_name="SU9",
                row="2", rack="1", uslot="4",
            )
        ]
        _, _, output = run_module(servers, discovery_mechanism="magellan")
        row = read_rows(output)[0]
        assert row["FUNCTIONAL_GROUP_NAME"] == "fg_gpu_rhel_10_0_x86_64"
        assert row["GROUP_NAME"] == "SU9"
        assert row["XNAME"] == "x1002c1s0b4n0"

    def test_magellan_without_a_group_uses_the_module_default(self, run_module):
        _, _, output = run_module([server("MAG1")], discovery_mechanism="magellan")
        assert read_rows(output)[0]["GROUP_NAME"] == "grp0"

    def test_duplicate_xnames_fail_naming_both_rows(self, run_module):
        located = {"aisle": "Aisle1", "rack": "Rack1", "rackslot": "1"}
        exited, _, output = run_module(
            [server("A", **located), server("B", idrac_ip="10.5.3.46", **located)]
        )
        assert exited.failed
        message = exited.result["msg"]
        assert "Duplicate XNAME values" in message
        assert "Row 2 (SERVICE_TAG=B)" in message and "duplicates row 1" in message
        assert not Path(output).exists()

    def test_formula_like_values_are_written_as_text(self, run_module):
        _, _, output = run_module([server("=1+1")])
        assert read_rows(output)[0]["SERVICE_TAG"] == "'=1+1"

    def test_a_failure_to_write_is_reported_without_a_traceback(self, run_module, tmp_path):
        blocker = tmp_path / "file"
        blocker.write_text("x", encoding="utf-8")
        exited, _, _ = run_module([server("A")], output=blocker / "sub" / "mapping.csv")
        assert exited.failed
        assert exited.result["msg"].startswith("Error generating PXE mapping file:")


# ─── iDRAC dual-stack mapping (FR-1.3, FR-3.1, FR-3.1a, FR-3.3) ───────────────

ADMIN_V6 = {
    "admin_subnet": "172.16.0.0",
    "ib_subnet": "192.168.2.0",
    "admin_ipv6_subnet": "fd00:10:43:2::",
    "admin_ipv6_netmask_bits": "64",
    "ipv6_subnet": "fd00:1b::",
    "ib_ipv6_netmask_bits": "64",
    "primary_oim_admin_ipv6": "fd00:10:43:2::150",
}


def idrac_server(tag, bmc_ipv4, bmc_ipv6="", **extra):
    return server(
        tag, idrac_ip=bmc_ipv4, bmc_ipv6=bmc_ipv6,
        ib_nic_name="InfiniBand.Slot.3-1", **extra,
    )


class TestIdracDualStack:
    """The iDRAC mechanism writes BMC_IPV6 and derives IPv6 fields from it."""

    @pytest.mark.parametrize("mechanism", ["idrac", "magellan"])
    def test_dual_stack_derives_each_family_from_its_own_bmc_address(self, run_module, mechanism):
        servers = [idrac_server("A", "10.43.1.16", "fd00:10:43:1::12")]
        exited, _, output = run_module(
            servers, discovery_mechanism=mechanism, admin_addr_mode="dual-stack",
            ib_addr_mode="dual-stack", **ADMIN_V6,
        )
        row = read_rows(output)[0]
        assert row["BMC_IPV4"] == "10.43.1.16"
        assert row["BMC_IPV6"] == "fd00:10:43:1::12"
        assert row["ADMIN_IPV4"] == "172.16.1.16"
        assert row["ADMIN_IPV6"] == "fd00:10:43:2::12"
        assert row["IB_IPV4"] == "192.168.1.16"
        assert row["IB_IPV6"] == "fd00:1b::12"
        assert exited.result["admin_ipv6_status"] == {"A": "derived"}

    def test_ipv4_only_leaves_every_ipv6_column_empty(self, run_module):
        servers = [idrac_server("A", "10.43.1.16", "fd00:10:43:1::12")]
        exited, _, output = run_module(servers, discovery_mechanism="idrac", **ADMIN_V6)
        row = read_rows(output)[0]
        assert row["BMC_IPV6"] == ""
        assert row["ADMIN_IPV6"] == ""
        assert row["IB_IPV6"] == ""
        assert row["ADMIN_IPV4"] == "172.16.1.16"
        assert row["IB_IPV4"] == "192.168.1.16"
        assert exited.result["admin_ipv6_status"] == {"A": "not requested"}

    def test_ib_ipv6_only_drops_ib_ipv4(self, run_module):
        servers = [idrac_server("A", "10.43.1.16", "fd00:10:43:1::12")]
        _, _, output = run_module(
            servers, discovery_mechanism="idrac", admin_addr_mode="dual-stack",
            ib_addr_mode="ipv6-only", **ADMIN_V6,
        )
        row = read_rows(output)[0]
        assert row["IB_IPV4"] == ""
        assert row["IB_IPV6"] == "fd00:1b::12"
        assert row["ADMIN_IPV6"] == "fd00:10:43:2::12"

    @pytest.mark.parametrize("ib_mode", ["dual-stack", "ipv6-only"])
    def test_ib_ipv6_needs_a_dual_stack_admin_mode(self, run_module, ib_mode):
        servers = [idrac_server("A", "10.43.1.16", "fd00:10:43:1::12")]
        _, module, output = run_module(
            servers, discovery_mechanism="idrac", ib_addr_mode=ib_mode, **ADMIN_V6,
        )
        row = read_rows(output)[0]
        assert row["IB_IPV6"] == ""
        assert row["IB_IPV4"] == "192.168.1.16"
        assert any("requires admin_addr_mode 'dual-stack'" in w for w in module.warnings)

    def test_a_missing_bmc_ipv6_skips_the_node(self, run_module):
        servers = [idrac_server("A", "10.43.1.16", "")]
        exited, _, output = run_module(
            servers, discovery_mechanism="idrac", admin_addr_mode="dual-stack",
            ib_addr_mode="dual-stack", **ADMIN_V6,
        )
        row = read_rows(output)[0]
        assert row["BMC_IPV6"] == ""
        assert row["ADMIN_IPV6"] == ""
        assert row["IB_IPV6"] == ""
        assert row["ADMIN_IPV4"] == "172.16.1.16"
        assert row["IB_IPV4"] == "192.168.1.16"
        assert exited.result["admin_ipv6_status"] == {"A": "skipped: missing BMC address"}

    def test_a_missing_bmc_ipv4_is_reported_and_only_the_ipv4_fields_are_empty(self, run_module):
        servers = [idrac_server("A", "", "fd00:10:43:1::12")]
        exited, _, output = run_module(
            servers, discovery_mechanism="idrac", admin_addr_mode="dual-stack",
            ib_addr_mode="dual-stack", **ADMIN_V6,
        )
        row = read_rows(output)[0]
        assert row["ADMIN_IPV4"] == ""
        assert row["IB_IPV4"] == ""
        assert row["ADMIN_IPV6"] == "fd00:10:43:2::12"
        assert row["IB_IPV6"] == "fd00:1b::12"
        assert exited.result["admin_ipv6_status"] == {"A": "skipped: missing BMC address"}

    def test_a_link_local_bmc_ipv6_is_not_written(self, run_module):
        servers = [idrac_server("A", "10.43.1.16", "fe80::1")]
        _, _, output = run_module(
            servers, discovery_mechanism="idrac", admin_addr_mode="dual-stack", **ADMIN_V6,
        )
        assert read_rows(output)[0]["BMC_IPV6"] == ""

    def test_equal_low_bits_collide_and_are_both_cleared(self, run_module):
        servers = [
            idrac_server("A", "10.43.1.16", "fd00:10:43:1::12"),
            idrac_server("B", "10.43.2.16", "fd00:10:43:9::12"),
        ]
        exited, _, output = run_module(
            servers, discovery_mechanism="idrac", admin_addr_mode="dual-stack", **ADMIN_V6,
        )
        assert [row["ADMIN_IPV6"] for row in read_rows(output)] == ["", ""]
        assert set(exited.result["admin_ipv6_status"].values()) == {"skipped: collision"}

    def test_the_same_bmc_ipv6_on_two_nodes_is_cleared(self, run_module):
        servers = [
            idrac_server("A", "10.43.1.16", "fd00:10:43:1::12"),
            idrac_server("B", "10.43.1.17", "fd00:10:43:1::12"),
        ]
        _, module, output = run_module(
            servers, discovery_mechanism="idrac", admin_addr_mode="dual-stack", **ADMIN_V6,
        )
        assert [row["BMC_IPV6"] for row in read_rows(output)] == ["", ""]
        assert any("duplicate" in w for w in module.warnings)

    def test_repeating_discovery_gives_the_same_result(self, run_module, tmp_path):
        servers = [idrac_server("A", "10.43.1.16", "fd00:10:43:1::12")]
        kwargs = dict(
            discovery_mechanism="idrac", admin_addr_mode="dual-stack",
            ib_addr_mode="dual-stack", **ADMIN_V6,
        )
        _, _, first = run_module(servers, output=tmp_path / "one.csv", **kwargs)
        _, _, second = run_module(servers, output=tmp_path / "two.csv", **kwargs)
        assert read_rows(first) == read_rows(second)


class TestConsoleMechanismsStayIpv4Only:
    """OME and OMRS are ipv4-only: the IPv6 derived columns stay empty."""

    @pytest.mark.parametrize("mechanism", ["ome", "omrs"])
    def test_ipv6_derived_columns_are_empty(self, run_module, mechanism):
        servers = [idrac_server("A", "10.43.1.16")]
        _, _, output = run_module(servers, discovery_mechanism=mechanism, **ADMIN_V6)
        row = read_rows(output)[0]
        assert row["ADMIN_IPV6"] == ""
        assert row["IB_IPV6"] == ""
        assert row["ADMIN_IPV4"] == "172.16.1.16"
        assert row["IB_IPV4"] == "192.168.1.16"

    def test_a_console_reported_bmc_ipv6_is_still_recorded(self, run_module):
        servers = [idrac_server("A", "10.43.1.16", "fd00:10::43")]
        _, _, output = run_module(servers, discovery_mechanism="ome", **ADMIN_V6)
        assert read_rows(output)[0]["BMC_IPV6"] == "fd00:10::43"
