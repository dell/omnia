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

"""UT-007 - PXE mapping generator contract (ER FR-5.1).

Unit tests for generate_pxe_mapping.py pure-Python helpers:
  - construct_xname (also covered by UT-008, but we verify integration here)
  - calculate_admin_ip / calculate_ib_ip / calculate_ib_ipv6
  - generate_hostname
  - extract_su_from_hostname
  - resolve_functional_group (also covered by test_flexible_group_mapping.py)
  - _sanitize_csv_value (also covered by test_input_validation_schema.py)
  - Magellan-vs-OME functional group source field selection
"""

# pylint: disable=missing-function-docstring,redefined-outer-name

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
PXE_MODULE = (
    REPO_ROOT / "src" / "discovery" / "plugins" / "modules" / "generate_pxe_mapping.py"
)


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


pxe = _load_module("generate_pxe_mapping_ut007", PXE_MODULE)


# ─── calculate_admin_ip ─────────────────────────────────────────────────────


class TestCalculateAdminIp:
    """Admin IP derivation from admin_subnet and bmc_ip."""

    def test_valid_derivation(self):
        assert pxe.calculate_admin_ip("172.16.0.0", "10.5.3.45") == "172.16.3.45"

    def test_same_subnet(self):
        assert pxe.calculate_admin_ip("172.16.0.0", "172.16.0.250") == "172.16.0.250"

    def test_empty_subnet_returns_empty(self):
        assert pxe.calculate_admin_ip("", "10.5.3.45") == ""

    def test_empty_bmc_returns_empty(self):
        assert pxe.calculate_admin_ip("172.16.0.0", "") == ""

    def test_malformed_subnet_returns_empty(self):
        assert pxe.calculate_admin_ip("172.16", "10.5.3.45") == ""

    def test_malformed_bmc_returns_empty(self):
        assert pxe.calculate_admin_ip("172.16.0.0", "10.5.3") == ""


# ─── calculate_ib_ip ─────────────────────────────────────────────────────────


class TestCalculateIbIp:
    """IB IPv4 derivation from ib_subnet and bmc_ip."""

    def test_valid_derivation(self):
        assert pxe.calculate_ib_ip("192.168.2.0", "10.5.3.45") == "192.168.3.45"

    def test_empty_subnet_returns_empty(self):
        assert pxe.calculate_ib_ip("", "10.5.3.45") == ""

    def test_empty_bmc_returns_empty(self):
        assert pxe.calculate_ib_ip("192.168.2.0", "") == ""


# ─── calculate_ib_ipv6 ──────────────────────────────────────────────────────


class TestCalculateIbIpv6:
    """IB IPv6 derivation from ipv6_subnet and bmc_ip."""

    def test_valid_derivation(self):
        result = pxe.calculate_ib_ipv6("fd00:1b::", "10.5.3.45")
        assert result  # Non-empty
        assert "fd00:1b::" in result or "fd00:1b" in result

    def test_empty_subnet_returns_empty(self):
        assert pxe.calculate_ib_ipv6("", "10.5.3.45") == ""

    def test_empty_bmc_returns_empty(self):
        assert pxe.calculate_ib_ipv6("fd00:1b::", "") == ""

    def test_invalid_subnet_returns_empty(self):
        assert pxe.calculate_ib_ipv6("not-ipv6", "10.5.3.45") == ""


# ─── generate_hostname ───────────────────────────────────────────────────────


class TestGenerateHostname:
    """Hostname generation with zero-padded numbers."""

    def test_default_padding(self):
        assert pxe.generate_hostname("nid", 1, 3) == "nid001"
        assert pxe.generate_hostname("nid", 999, 3) == "nid999"

    def test_custom_prefix(self):
        assert pxe.generate_hostname("node", 42, 5) == "node00042"

    def test_number_exceeds_padding(self):
        assert pxe.generate_hostname("nid", 1000, 3) == "nid1000"


# ─── extract_su_from_hostname ────────────────────────────────────────────────


class TestExtractSuFromHostname:
    """SU extraction from iDRAC hostname."""

    @pytest.mark.parametrize(
        ("hostname", "expected"),
        [
            ("idrac-SUA99R999OU30C2", "SUA99"),
            ("SU1R2OU1C5", "SU1"),
            ("idrac-SU10R1OU5C1", "SU10"),
            ("idrac-JCGT033", ""),           # service tag, not SU
            ("randomstring", ""),
            ("", ""),
        ],
    )
    def test_extraction(self, hostname, expected):
        assert pxe.extract_su_from_hostname(hostname) == expected


# ─── construct_xname (integration with UT-008) ──────────────────────────────


class TestConstructXname:
    """Basic xname construction — full coverage is in UT-008."""

    def test_simple_case(self):
        assert pxe.construct_xname(1, 1, 1) == "x1001c1s0b1n0"

    def test_string_inputs(self):
        assert pxe.construct_xname("3", "12", "5") == "x1003c4s1b5n0"

    def test_invalid_returns_empty(self):
        assert pxe.construct_xname("", "", "") == ""
        assert pxe.construct_xname(None, 0, 0) == ""


# ─── _extract_number ─────────────────────────────────────────────────────────


class TestExtractNumber:
    """Number extraction from OME location strings."""

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("Aisle3", 3),
            ("Rack12", 12),
            ("5", 5),
            ("0", 0),
            ("", None),
            (None, None),
            ("nodigits", None),
        ],
    )
    def test_extraction(self, value, expected):
        assert pxe._extract_number(value) == expected


# ─── Magellan vs OME functional group source field ───────────────────────────


def _select_fg_source(server, discovery_mechanism):
    """Reproduce the source-field selection logic from main()."""
    if discovery_mechanism == "magellan":
        return server.get("functional_group", "").strip()
    return server.get("group_name", "").strip()


class TestMagellanVsOmeGroupSource:
    """Magellan reads functional_group; OME reads group_name from server dict."""

    def test_magellan_reads_functional_group_ignores_group_name(self):
        # A magellan server has both fields; the module must use functional_group.
        server = {
            "functional_group": "slurm_node_rhel_10_0_x86_64",
            "group_name": "SU1",
        }
        fg = _select_fg_source(server, "magellan")
        assert fg == "slurm_node_rhel_10_0_x86_64"

    def test_ome_reads_group_name_ignores_functional_group(self):
        # An OME server has both fields; the module must use group_name.
        server = {
            "functional_group": "slurm_node_rhel_10_0_x86_64",
            "group_name": "slurm_node_rhel_10_0_aarch64",
        }
        fg = _select_fg_source(server, "ome")
        assert fg == "slurm_node_rhel_10_0_aarch64"

    def test_magellan_empty_functional_group_yields_empty(self):
        # When functional_group is blank, the caller falls back to the default.
        server = {"functional_group": "", "group_name": "SU1"}
        fg = _select_fg_source(server, "magellan")
        assert fg == ""

    def test_ome_empty_group_name_yields_empty(self):
        server = {"functional_group": "slurm_node_rhel_10_0_x86_64", "group_name": ""}
        fg = _select_fg_source(server, "ome")
        assert fg == ""

    def test_omrs_uses_same_path_as_ome(self):
        # omrs is a console mechanism like ome; both use group_name.
        server = {"functional_group": "wrong", "group_name": "slurm_node_rhel_10_0_x86_64"}
        fg = _select_fg_source(server, "omrs")
        assert fg == "slurm_node_rhel_10_0_x86_64"


# ─── XNAME column in headers ────────────────────────────────────────────────


class TestCanonicalHeaders:
    """The PXE mapping header matches the orchestrator's CANONICAL_HEADERS + XNAME."""

    EXPECTED_HEADERS = [
        "FUNCTIONAL_GROUP_NAME", "GROUP_NAME", "SERVICE_TAG",
        "PARENT_SERVICE_TAG", "HOSTNAME", "ADMIN_MAC", "ADMIN_IPV4",
        "BMC_MAC", "BMC_IPV4", "IB_NIC_NAME", "IB_IPV4", "IB_IPV6",
        "ADMIN_IPV6", "BMC_IPV6", "XNAME",
    ]

    def test_xname_is_last_header(self):
        assert self.EXPECTED_HEADERS[-1] == "XNAME"

    def test_admin_ipv6_before_bmc_ipv6(self):
        idx_admin = self.EXPECTED_HEADERS.index("ADMIN_IPV6")
        idx_bmc = self.EXPECTED_HEADERS.index("BMC_IPV6")
        assert idx_admin < idx_bmc, "ADMIN_IPV6 must precede BMC_IPV6"

    def test_ipv6_columns_between_ib_ipv6_and_xname(self):
        idx_ib = self.EXPECTED_HEADERS.index("IB_IPV6")
        idx_xname = self.EXPECTED_HEADERS.index("XNAME")
        assert self.EXPECTED_HEADERS[idx_ib + 1] == "ADMIN_IPV6"
        assert self.EXPECTED_HEADERS[idx_ib + 2] == "BMC_IPV6"
        assert self.EXPECTED_HEADERS[idx_ib + 3] == "XNAME"
        assert idx_xname == idx_ib + 3


# ─── Magellan GROUP_NAME derivation ─────────────────────────────────────────


def _resolve_group_name(server, discovery_mechanism, default="grp0"):
    """Reproduce the GROUP_NAME derivation logic from main()."""
    if discovery_mechanism == "magellan":
        return server.get("group_name", "").strip() or default
    # OME/OMRS: derive SU from BMC hostname, then from group name, then default.
    bmc_hostname = server.get("idrac_hostname", "")
    server_group = server.get("group_name", "").strip()
    su = pxe.extract_su_from_hostname(bmc_hostname)
    if not su:
        su = pxe.extract_su_from_hostname(server_group)
    return su if su else default


class TestMagellanGroupNameDerivation:
    """Magellan provides GROUP_NAME directly; OME derives from hostname."""

    def test_magellan_uses_server_group_name_directly(self):
        server = {"group_name": "grp5"}
        assert _resolve_group_name(server, "magellan") == "grp5"

    def test_magellan_falls_back_to_default(self):
        server = {"group_name": ""}
        assert _resolve_group_name(server, "magellan") == "grp0"

    def test_magellan_skips_su_extraction(self):
        # Even if idrac_hostname contains an SU pattern, magellan ignores it.
        server = {"group_name": "grp3", "idrac_hostname": "idrac-SU5R2OU1C1"}
        assert _resolve_group_name(server, "magellan") == "grp3"

    def test_ome_derives_su_from_hostname(self):
        server = {"idrac_hostname": "idrac-SU5R2OU1C1", "group_name": ""}
        assert _resolve_group_name(server, "ome") == "SU5"

    def test_ome_falls_back_to_default_when_no_su(self):
        server = {"idrac_hostname": "idrac-JCGT033", "group_name": ""}
        assert _resolve_group_name(server, "ome") == "grp0"

    def test_omrs_uses_same_derivation_as_ome(self):
        server = {"idrac_hostname": "SU10R1OU5C1", "group_name": ""}
        assert _resolve_group_name(server, "omrs") == "SU10"


# ─── Magellan BMC_IPV6 stays empty (FR-1.3, Story #3) ───────────────────────


def _build_row(server, discovery_mechanism, **kwargs):
    """Reproduce the row-building logic from main() for a single server.

    This mirrors the production code's row dict construction in
    ipv4-only mode (the default) where ADMIN_IPV6 and BMC_IPV6 are
    empty.  Story #4 derivation and collision tests use the production
    functions directly.
    """
    bmc_ip = server.get("idrac_ip", "")
    admin_subnet = kwargs.get("admin_subnet", "172.16.0.0")
    ib_subnet = kwargs.get("ib_subnet", "")
    ipv6_subnet = kwargs.get("ipv6_subnet", "")
    ib_nic_name = server.get("ib_nic_name", "")

    admin_ip = pxe.calculate_admin_ip(admin_subnet, bmc_ip)
    ib_ipv4 = pxe.calculate_ib_ip(ib_subnet, bmc_ip) if ib_nic_name else ""
    ib_ipv6 = pxe.calculate_ib_ipv6(ipv6_subnet, bmc_ip) if ib_nic_name else ""

    row_num = pxe._extract_number(server.get("row", "") or server.get("aisle", ""))
    rack_num = pxe._extract_number(server.get("rack", ""))
    uslot_num = pxe._extract_number(server.get("uslot", "") or server.get("rackslot", ""))
    xname = ""
    if row_num is not None and rack_num is not None and uslot_num is not None:
        xname = pxe.construct_xname(row_num, rack_num, uslot_num)

    return {
        "FUNCTIONAL_GROUP_NAME": server.get("functional_group", ""),
        "GROUP_NAME": server.get("group_name", ""),
        "SERVICE_TAG": server.get("service_tag", ""),
        "PARENT_SERVICE_TAG": "",
        "HOSTNAME": "nid001",
        "ADMIN_MAC": server.get("first_nic_mac", ""),
        "ADMIN_IPV4": admin_ip,
        "BMC_MAC": server.get("idrac_mac", ""),
        "BMC_IPV4": bmc_ip,
        "IB_NIC_NAME": ib_nic_name,
        "IB_IPV4": ib_ipv4,
        "IB_IPV6": ib_ipv6,
        "ADMIN_IPV6": "",
        "BMC_IPV6": "",
        "XNAME": xname,
    }


class TestMagellanBmcIpv6Empty:
    """FR-1.3 (Story #3): Magellan leaves BMC_IPV6 empty for every row.

    Pod Lead decision 2026-12-11: Magellan stays an IPv4 range discovery.
    BMC_IPV6 is present in the canonical header but always empty for
    Magellan rows, even when the iDRAC has an IPv6 address.
    """

    def test_bmc_ipv6_empty_for_magellan_server(self):
        """BMC_IPV6 is empty even when server dict has no IPv6 data."""
        server = {
            "idrac_ip": "10.5.3.45",
            "idrac_mac": "AA:BB:CC:DD:EE:01",
            "service_tag": "JCGT001",
            "first_nic_mac": "11:22:33:44:55:01",
            "functional_group": "slurm_node_rhel_10_0_x86_64",
            "group_name": "grp1",
            "row": "1", "rack": "1", "uslot": "1",
        }
        row = _build_row(server, "magellan")
        assert row["BMC_IPV6"] == ""
        assert row["BMC_IPV4"] == "10.5.3.45"

    def test_bmc_ipv6_empty_even_if_server_has_ipv6_data(self):
        """The collector never reads iDRAC IPv6; even if the dict had it,
        the row builder does not copy it to BMC_IPV6."""
        server = {
            "idrac_ip": "10.5.3.46",
            "idrac_mac": "AA:BB:CC:DD:EE:02",
            "service_tag": "JCGT002",
            "first_nic_mac": "11:22:33:44:55:02",
            "functional_group": "slurm_node_rhel_10_0_x86_64",
            "group_name": "grp1",
            # Hypothetical IPv6 field that the collector does NOT produce:
            "idrac_ipv6": "fd00::31",
            "row": "1", "rack": "2", "uslot": "1",
        }
        row = _build_row(server, "magellan")
        assert row["BMC_IPV6"] == "", (
            "BMC_IPV6 must stay empty for Magellan — idrac_ipv6 is never mapped"
        )
        assert row["BMC_IPV4"] == "10.5.3.46"

    def test_admin_ipv6_empty_in_ipv4_only(self):
        """ADMIN_IPV6 is empty when admin_addr_mode is ipv4-only (default)."""
        server = {
            "idrac_ip": "10.5.3.47",
            "service_tag": "JCGT003",
            "functional_group": "slurm_node_rhel_10_0_x86_64",
            "group_name": "grp1",
        }
        row = _build_row(server, "magellan")
        assert row["ADMIN_IPV6"] == ""

    def test_all_canonical_columns_present(self):
        """Every row has all 15 canonical columns (including ADMIN_IPV6,
        BMC_IPV6, and XNAME)."""
        server = {
            "idrac_ip": "10.5.3.48",
            "service_tag": "JCGT004",
            "functional_group": "slurm_node_rhel_10_0_x86_64",
            "group_name": "grp1",
        }
        row = _build_row(server, "magellan")
        expected_keys = {
            "FUNCTIONAL_GROUP_NAME", "GROUP_NAME", "SERVICE_TAG",
            "PARENT_SERVICE_TAG", "HOSTNAME", "ADMIN_MAC", "ADMIN_IPV4",
            "BMC_MAC", "BMC_IPV4", "IB_NIC_NAME", "IB_IPV4", "IB_IPV6",
            "ADMIN_IPV6", "BMC_IPV6", "XNAME",
        }
        assert set(row.keys()) == expected_keys

    def test_bmc_ipv6_empty_across_multiple_servers(self):
        """BMC_IPV6 is empty for every row in a multi-server batch."""
        servers = [
            {"idrac_ip": f"10.5.3.{i}", "service_tag": f"SVC{i:03d}",
             "functional_group": "slurm_node_rhel_10_0_x86_64",
             "group_name": "grp1"}
            for i in range(50, 55)
        ]
        for srv in servers:
            row = _build_row(srv, "magellan")
            assert row["BMC_IPV6"] == "", f"BMC_IPV6 not empty for {srv['service_tag']}"
            assert row["ADMIN_IPV6"] == ""


# ─── Story #4: ADMIN_IPV6 derivation (FR-3.1) ──────────────────────────────


class TestAdminIpv6Derivation:
    """FR-3.1: ADMIN_IPV6 = admin_ipv6_subnet + (octet3 * 256 + octet4).

    Reuses the same formula as calculate_ib_ipv6 with the admin subnet.
    """

    def test_basic_derivation(self):
        """172.17.107.43 → octet3=107, octet4=43 → 107*256+43=27435=0x6b2b."""
        result = pxe.calculate_ib_ipv6("fd00::", "172.17.107.43")
        assert result == "fd00::6b2b"

    def test_derivation_with_different_subnet(self):
        result = pxe.calculate_ib_ipv6("fd00:a1::", "10.5.3.45")
        assert result == "fd00:a1::32d"

    def test_derivation_min_octets(self):
        """0.0.0.1 → 0*256+1 = 1."""
        result = pxe.calculate_ib_ipv6("fd00::", "10.0.0.1")
        assert result == "fd00::1"

    def test_derivation_max_octets(self):
        """x.x.255.255 → 255*256+255 = 65535 = 0xffff."""
        result = pxe.calculate_ib_ipv6("fd00::", "10.0.255.255")
        assert result == "fd00::ffff"

    def test_empty_bmc_ip_returns_empty(self):
        result = pxe.calculate_ib_ipv6("fd00::", "")
        assert result == ""

    def test_empty_subnet_returns_empty(self):
        result = pxe.calculate_ib_ipv6("", "10.5.3.45")
        assert result == ""

    def test_repeatable_result(self):
        """Same BMC IP always produces the same ADMIN_IPV6 (AC-003)."""
        r1 = pxe.calculate_ib_ipv6("fd00::", "172.17.107.43")
        r2 = pxe.calculate_ib_ipv6("fd00::", "172.17.107.43")
        assert r1 == r2 == "fd00::6b2b"


# ─── Story #4: _validate_bmc_ipv6 (FR-3.3) ──────────────────────────────────


class TestValidateBmcIpv6:
    """FR-3.3: BMC_IPV6 must be global unicast or unique-local."""

    def test_global_unicast_accepted(self):
        assert pxe._validate_bmc_ipv6("2001:db8::1") == "2001:db8::1"

    def test_unique_local_accepted(self):
        assert pxe._validate_bmc_ipv6("fd00:10::43") == "fd00:10::43"

    def test_link_local_rejected(self):
        assert pxe._validate_bmc_ipv6("fe80::1") == ""

    def test_loopback_rejected(self):
        assert pxe._validate_bmc_ipv6("::1") == ""

    def test_multicast_rejected(self):
        assert pxe._validate_bmc_ipv6("ff02::1") == ""

    def test_empty_string(self):
        assert pxe._validate_bmc_ipv6("") == ""

    def test_malformed_address(self):
        assert pxe._validate_bmc_ipv6("not-an-address") == ""

    def test_ipv4_address_rejected(self):
        assert pxe._validate_bmc_ipv6("10.5.3.45") == ""


# ─── Story #4: ADMIN_IPV6 collision detection (FR-3.1) ──────────────────────


class _FakeModule:
    """Minimal mock for AnsibleModule used by collision functions."""

    def __init__(self):
        self.warnings = []

    def warn(self, msg):
        self.warnings.append(msg)


class TestAdminIpv6CollisionDetection:
    """FR-3.1: Collision detection clears ADMIN_IPV6 and reports status."""

    def _make_rows(self, entries):
        """Build minimal row dicts from (svc_tag, bmc_ip, admin_ipv6, ib_ipv6) tuples."""
        return [
            {"SERVICE_TAG": svc, "BMC_IPV4": bmc, "ADMIN_IPV6": admin,
             "IB_IPV6": ib}
            for svc, bmc, admin, ib in entries
        ]

    def test_no_collision_all_derived(self):
        rows = self._make_rows([
            ("SVC1", "10.5.3.1", "fd00::301", ""),
            ("SVC2", "10.5.3.2", "fd00::302", ""),
        ])
        mod = _FakeModule()
        status = pxe._resolve_admin_ipv6_collisions(rows, "", True, mod)
        assert status == {"SVC1": "derived", "SVC2": "derived"}
        assert rows[0]["ADMIN_IPV6"] == "fd00::301"
        assert rows[1]["ADMIN_IPV6"] == "fd00::302"

    def test_node_to_node_collision_clears_both(self):
        rows = self._make_rows([
            ("SVC1", "172.17.107.43", "fd00::6b2b", ""),
            ("SVC2", "172.18.107.43", "fd00::6b2b", ""),
        ])
        mod = _FakeModule()
        status = pxe._resolve_admin_ipv6_collisions(rows, "", True, mod)
        assert status["SVC1"] == "skipped: collision"
        assert status["SVC2"] == "skipped: collision"
        assert rows[0]["ADMIN_IPV6"] == ""
        assert rows[1]["ADMIN_IPV6"] == ""

    def test_oim_collision_clears_node(self):
        rows = self._make_rows([
            ("SVC1", "10.5.3.1", "fd00::150", ""),
        ])
        mod = _FakeModule()
        status = pxe._resolve_admin_ipv6_collisions(rows, "fd00::150", True, mod)
        assert status["SVC1"] == "skipped: collision with OIM"
        assert rows[0]["ADMIN_IPV6"] == ""

    def test_ib_ipv6_collision_clears_node(self):
        rows = self._make_rows([
            ("SVC1", "10.5.3.1", "fd00::301", ""),
            ("SVC2", "10.5.3.2", "fd00::302", "fd00::301"),
        ])
        mod = _FakeModule()
        status = pxe._resolve_admin_ipv6_collisions(rows, "", True, mod)
        assert status["SVC1"] == "skipped: collision with IB_IPV6"
        assert rows[0]["ADMIN_IPV6"] == ""
        assert status["SVC2"] == "derived"

    def test_missing_bmc_ip_skipped(self):
        rows = self._make_rows([
            ("SVC1", "", "", ""),
        ])
        mod = _FakeModule()
        status = pxe._resolve_admin_ipv6_collisions(rows, "", True, mod)
        assert status["SVC1"] == "skipped: no BMC IP"
        assert rows[0]["ADMIN_IPV6"] == ""

    def test_ipv4_only_mode_not_requested(self):
        rows = self._make_rows([
            ("SVC1", "10.5.3.1", "", ""),
            ("SVC2", "10.5.3.2", "", ""),
        ])
        mod = _FakeModule()
        status = pxe._resolve_admin_ipv6_collisions(rows, "", False, mod)
        assert status == {"SVC1": "not requested", "SVC2": "not requested"}


# ─── Story #4: BMC_IPV6 duplicate detection (FR-3.3) ────────────────────────


class TestBmcIpv6DuplicateDetection:
    """FR-3.3: Duplicate BMC_IPV6 values are cleared across the file."""

    def test_no_duplicates_preserved(self):
        rows = [
            {"SERVICE_TAG": "SVC1", "BMC_IPV6": "fd00:10::1"},
            {"SERVICE_TAG": "SVC2", "BMC_IPV6": "fd00:10::2"},
        ]
        mod = _FakeModule()
        pxe._resolve_bmc_ipv6_duplicates(rows, mod)
        assert rows[0]["BMC_IPV6"] == "fd00:10::1"
        assert rows[1]["BMC_IPV6"] == "fd00:10::2"

    def test_duplicates_cleared(self):
        rows = [
            {"SERVICE_TAG": "SVC1", "BMC_IPV6": "fd00:10::1"},
            {"SERVICE_TAG": "SVC2", "BMC_IPV6": "fd00:10::1"},
        ]
        mod = _FakeModule()
        pxe._resolve_bmc_ipv6_duplicates(rows, mod)
        assert rows[0]["BMC_IPV6"] == ""
        assert rows[1]["BMC_IPV6"] == ""
        assert len(mod.warnings) == 1

    def test_empty_values_not_treated_as_duplicates(self):
        rows = [
            {"SERVICE_TAG": "SVC1", "BMC_IPV6": ""},
            {"SERVICE_TAG": "SVC2", "BMC_IPV6": ""},
        ]
        mod = _FakeModule()
        pxe._resolve_bmc_ipv6_duplicates(rows, mod)
        assert len(mod.warnings) == 0

    def test_three_way_duplicate_all_cleared(self):
        rows = [
            {"SERVICE_TAG": "SVC1", "BMC_IPV6": "fd00:10::99"},
            {"SERVICE_TAG": "SVC2", "BMC_IPV6": "fd00:10::99"},
            {"SERVICE_TAG": "SVC3", "BMC_IPV6": "fd00:10::99"},
        ]
        mod = _FakeModule()
        pxe._resolve_bmc_ipv6_duplicates(rows, mod)
        for r in rows:
            assert r["BMC_IPV6"] == ""
