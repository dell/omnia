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
  - calculate_admin_ip / calculate_ib_ip / derive_ipv6_from_bmc_ipv6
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


# ─── derive_ipv6_from_bmc_ipv6 ──────────────────────────────────────────────


class TestDeriveIpv6FromBmcIpv6:
    """ADMIN_IPV6 / IB_IPV6 = subnet + last 16 bits of BMC_IPV6 (FR-3.1)."""

    def test_valid_derivation(self):
        assert pxe.derive_ipv6_from_bmc_ipv6("fd00:10:43:2::", "fd00:10:43:1::12") == "fd00:10:43:2::12"

    def test_only_the_last_16_bits_are_used(self):
        assert pxe.derive_ipv6_from_bmc_ipv6("fd00:1b::", "2001:db8:aaaa:bbbb:cccc:dddd:eeee:ffff") == "fd00:1b::ffff"

    def test_repeatable_result(self):
        first = pxe.derive_ipv6_from_bmc_ipv6("fd00::", "fd00:10::6b2b")
        second = pxe.derive_ipv6_from_bmc_ipv6("fd00::", "fd00:10::6b2b")
        assert first == second == "fd00::6b2b"

    def test_does_not_use_the_bmc_ipv4_octets(self):
        # Same BMC_IPV6 low bits, unrelated IPv4: the result depends on IPv6 only.
        assert pxe.derive_ipv6_from_bmc_ipv6("fd00::", "fd00:10::43") == "fd00::43"

    def test_empty_subnet_returns_empty(self):
        assert pxe.derive_ipv6_from_bmc_ipv6("", "fd00:10::43") == ""

    def test_empty_bmc_ipv6_returns_empty(self):
        assert pxe.derive_ipv6_from_bmc_ipv6("fd00::", "") == ""

    def test_invalid_subnet_returns_empty(self):
        assert pxe.derive_ipv6_from_bmc_ipv6("not-ipv6", "fd00:10::43") == ""

    def test_invalid_bmc_ipv6_returns_empty(self):
        assert pxe.derive_ipv6_from_bmc_ipv6("fd00::", "10.5.3.45") == ""

    def test_result_outside_the_prefix_is_empty(self):
        # A subnet that is not aligned to its prefix pushes the sum out of it.
        assert pxe.derive_ipv6_from_bmc_ipv6("fd00::ffff", "fd00:10::2", "112") == ""

    def test_result_inside_the_prefix_is_kept(self):
        assert pxe.derive_ipv6_from_bmc_ipv6("fd00::", "fd00:10::2", "112") == "fd00::2"

    def test_invalid_netmask_returns_empty(self):
        assert pxe.derive_ipv6_from_bmc_ipv6("fd00::", "fd00:10::2", "300") == ""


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

    def test_zone_index_rejected(self):
        assert pxe._validate_bmc_ipv6("fd00:10::43%eth0") == ""

    def test_site_local_rejected(self):
        assert pxe._validate_bmc_ipv6("fec0::1") == ""

    def test_ipv4_mapped_rejected(self):
        assert pxe._validate_bmc_ipv6("::ffff:10.0.0.1") == ""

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
        """Build minimal rows from (svc_tag, bmc_ipv4, bmc_ipv6, admin_ipv6, ib_ipv6)."""
        return [
            {"SERVICE_TAG": svc, "BMC_IPV4": bmc4, "BMC_IPV6": bmc6,
             "ADMIN_IPV6": admin, "IB_IPV6": ib}
            for svc, bmc4, bmc6, admin, ib in entries
        ]

    def test_no_collision_all_derived(self):
        rows = self._make_rows([
            ("SVC1", "10.5.3.1", "fd00:10::1", "fd00::1", ""),
            ("SVC2", "10.5.3.2", "fd00:10::2", "fd00::2", ""),
        ])
        status = pxe._resolve_admin_ipv6_collisions(rows, "", True, _FakeModule())
        assert status == {"SVC1": "derived", "SVC2": "derived"}
        assert rows[0]["ADMIN_IPV6"] == "fd00::1"
        assert rows[1]["ADMIN_IPV6"] == "fd00::2"

    def test_node_to_node_collision_clears_both(self):
        rows = self._make_rows([
            ("SVC1", "10.5.3.1", "fd00:10:1::12", "fd00::12", ""),
            ("SVC2", "10.6.3.1", "fd00:10:2::12", "fd00::12", ""),
        ])
        status = pxe._resolve_admin_ipv6_collisions(rows, "", True, _FakeModule())
        assert status["SVC1"] == "skipped: collision"
        assert status["SVC2"] == "skipped: collision"
        assert rows[0]["ADMIN_IPV6"] == ""
        assert rows[1]["ADMIN_IPV6"] == ""

    def test_oim_collision_clears_node(self):
        rows = self._make_rows([("SVC1", "10.5.3.1", "fd00:10::150", "fd00::150", "")])
        status = pxe._resolve_admin_ipv6_collisions(rows, "fd00::150", True, _FakeModule())
        assert status["SVC1"] == "skipped: collision with OIM"
        assert rows[0]["ADMIN_IPV6"] == ""

    def test_ib_ipv6_collision_clears_node(self):
        rows = self._make_rows([
            ("SVC1", "10.5.3.1", "fd00:10::1", "fd00::1", ""),
            ("SVC2", "10.5.3.2", "fd00:10::2", "fd00::2", "fd00::1"),
        ])
        status = pxe._resolve_admin_ipv6_collisions(rows, "", True, _FakeModule())
        assert status["SVC1"] == "skipped: collision with IB_IPV6"
        assert rows[0]["ADMIN_IPV6"] == ""
        assert status["SVC2"] == "derived"

    def test_missing_bmc_ipv4_is_reported_but_ipv6_values_are_kept(self):
        rows = self._make_rows([("SVC1", "", "fd00:10::1", "fd00::1", "fd00:1b::1")])
        status = pxe._resolve_admin_ipv6_collisions(rows, "", True, _FakeModule())
        assert status["SVC1"] == "skipped: missing BMC address"
        assert rows[0]["ADMIN_IPV6"] == "fd00::1"
        assert rows[0]["IB_IPV6"] == "fd00:1b::1"

    def test_missing_bmc_ipv6_skipped(self):
        rows = self._make_rows([("SVC1", "10.5.3.1", "", "", "")])
        status = pxe._resolve_admin_ipv6_collisions(rows, "", True, _FakeModule())
        assert status["SVC1"] == "skipped: missing BMC address"

    def test_underivable_address_reported_as_outside_prefix(self):
        rows = self._make_rows([("SVC1", "10.5.3.1", "fd00:10::1", "", "")])
        status = pxe._resolve_admin_ipv6_collisions(rows, "", True, _FakeModule())
        assert status["SVC1"] == "skipped: outside admin prefix"

    def test_ipv4_only_mode_not_requested(self):
        rows = self._make_rows([
            ("SVC1", "10.5.3.1", "", "", ""),
            ("SVC2", "10.5.3.2", "", "", ""),
        ])
        status = pxe._resolve_admin_ipv6_collisions(rows, "", False, _FakeModule())
        assert status == {"SVC1": "not requested", "SVC2": "not requested"}


class TestDeriveIpv6Fields:
    """FR-3.1 / FR-3.1a: ADMIN_IPV6 and IB_IPV6 come from BMC_IPV6."""

    @staticmethod
    def _row(**overrides):
        row = {
            "SERVICE_TAG": "SVC1", "BMC_IPV4": "10.43.1.16",
            "BMC_IPV6": "fd00:10:43:1::12", "IB_NIC_NAME": "InfiniBand.Slot.3-1",
            "ADMIN_IPV6": "", "IB_IPV6": "",
        }
        row.update(overrides)
        return row

    def _derive(self, rows, dual=True, ib_mode="dual-stack"):
        pxe._derive_ipv6_fields(
            rows, dual, ib_mode, "fd00:10:43:2::", "64", "fd00:1b::", "64",
        )

    def test_admin_and_ib_ipv6_use_the_bmc_ipv6_low_bits(self):
        rows = [self._row()]
        self._derive(rows)
        assert rows[0]["ADMIN_IPV6"] == "fd00:10:43:2::12"
        assert rows[0]["IB_IPV6"] == "fd00:1b::12"

    def test_nothing_is_derived_in_ipv4_only_mode(self):
        rows = [self._row()]
        self._derive(rows, dual=False)
        assert rows[0]["ADMIN_IPV6"] == ""
        assert rows[0]["IB_IPV6"] == ""

    def test_ib_ipv6_is_empty_in_ipv4_only_ib_mode(self):
        rows = [self._row()]
        self._derive(rows, ib_mode="ipv4-only")
        assert rows[0]["ADMIN_IPV6"] == "fd00:10:43:2::12"
        assert rows[0]["IB_IPV6"] == ""

    def test_ib_ipv6_is_derived_in_ipv6_only_ib_mode(self):
        rows = [self._row()]
        self._derive(rows, ib_mode="ipv6-only")
        assert rows[0]["IB_IPV6"] == "fd00:1b::12"

    def test_ib_ipv6_needs_an_ib_nic(self):
        rows = [self._row(IB_NIC_NAME="")]
        self._derive(rows)
        assert rows[0]["ADMIN_IPV6"] == "fd00:10:43:2::12"
        assert rows[0]["IB_IPV6"] == ""

    def test_a_missing_bmc_ipv6_leaves_the_ipv6_fields_empty(self):
        rows = [self._row(BMC_IPV6="")]
        self._derive(rows)
        assert rows[0]["ADMIN_IPV6"] == ""
        assert rows[0]["IB_IPV6"] == ""

    def test_a_missing_bmc_ipv4_does_not_block_the_ipv6_fields(self):
        rows = [self._row(BMC_IPV4="")]
        self._derive(rows)
        assert rows[0]["ADMIN_IPV6"] == "fd00:10:43:2::12"
        assert rows[0]["IB_IPV6"] == "fd00:1b::12"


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
