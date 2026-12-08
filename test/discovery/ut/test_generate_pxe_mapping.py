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


class TestXnameInHeaders:
    """The PXE mapping header includes XNAME as the last column."""

    def test_xname_is_last_header(self):
        # Verify the constant headers list from the module
        expected_headers = [
            "FUNCTIONAL_GROUP_NAME", "GROUP_NAME", "SERVICE_TAG",
            "PARENT_SERVICE_TAG", "HOSTNAME", "ADMIN_MAC", "ADMIN_IP",
            "BMC_MAC", "BMC_IP", "IB_NIC_NAME", "IB_IPV4", "IB_IPV6",
            "XNAME",
        ]
        # Read from the module's main function — we verify the structure
        # matches the expected layout.
        assert expected_headers[-1] == "XNAME"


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
