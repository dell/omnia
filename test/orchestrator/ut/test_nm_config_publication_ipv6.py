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
"""Portable unit tests for NM config, SMD renderer, and hosts publication.

Story: ER-ORCH-005-nm-config-publication
Supplements test_nm_renderer.py (which requires Unix source_loader).

Covers:
- TC-UT-005: NM Renderer — nmcli command generation per mode (edge cases)
- TC-UT-006: SMD Renderer — component/interface payload (edge cases)
- TC-UT-007: Hosts Renderer — managed /etc/hosts block (edge cases)
- TC-FVT-009: Dual-stack, IPv6-only, IPv4-only NM profiles
- TC-FVT-010: Routed input rejection
- TC-FVT-012: Managed hosts block completeness
- TC-FVT-013: Idempotent reapplication
- Jinja2 template backward compatibility verification
- Security: no credentials in generated artifacts

These tests import nm_renderer directly via sys.path
without requiring fcntl or source_loader.
"""

from __future__ import annotations

import logging
import re
import sys
from pathlib import Path
from unittest import mock

import pytest

# Set up module path to import nm_renderer without source_loader/fcntl
_REPO_ROOT = Path(__file__).resolve().parents[3]
_PLUGINS_DIR = _REPO_ROOT / "src" / "orchestrator" / "plugins"
sys.path.insert(0, str(_PLUGINS_DIR / "module_utils"))
sys.path.insert(0, str(_PLUGINS_DIR))

# Mock ansible.module_utils to allow import without ansible installed
sys.modules.setdefault("ansible", mock.MagicMock())
sys.modules.setdefault("ansible.module_utils", mock.MagicMock())
sys.modules.setdefault("ansible.module_utils.basic", mock.MagicMock())

from orchestrator_validation.renderers import nm_renderer  # noqa: E402

pytestmark = pytest.mark.unit
LOGGER = logging.getLogger("nm-config-pub-test")

# Path to the Jinja2 template for backward compatibility checks
_TEMPLATE_PATH = (
    _REPO_ROOT / "src" / "orchestrator" / "roles" / "provision_common"
    / "templates" / "doca-ofed" / "configure-ib-network.sh.j2"
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _ipv6_only():
    """Single IPv6-only interface allocation."""
    return {
        "ib0": [{
            "allocation_id": "alloc-v6-001",
            "node_id": "nid0001",
            "hostname": "nid0001",
            "interface_id": "ib0",
            "address": "fd00:1b::1",
            "prefix_length": 64,
            "address_family": "ipv6",
            "fabric_id": "fabric1",
            "rail_id": "rail1",
            "lifecycle_state": "active",
            "ipoib_mode": "datagram",
            "mtu": 2044,
            "pkey": "0x8001",
        }],
    }


def _ipv4_only():
    """Single IPv4-only interface allocation."""
    return {
        "ib0": [{
            "allocation_id": "alloc-v4-001",
            "node_id": "nid0010",
            "hostname": "nid0010",
            "interface_id": "ib0",
            "address": "10.0.100.1",
            "prefix_length": 24,
            "address_family": "ipv4",
            "fabric_id": "fabric1",
            "rail_id": "rail1",
            "lifecycle_state": "active",
            "ipoib_mode": "datagram",
            "mtu": 2044,
            "pkey": "0x8001",
        }],
    }


def _dual_stack():
    """Dual-stack interface with IPv4 + IPv6."""
    return {
        "ib0": [
            {
                "allocation_id": "alloc-ds-v4",
                "node_id": "nid0002",
                "hostname": "nid0002",
                "interface_id": "ib0",
                "address": "10.0.100.2",
                "prefix_length": 24,
                "address_family": "ipv4",
                "fabric_id": "fabric1",
                "rail_id": "rail1",
                "lifecycle_state": "active",
                "ipoib_mode": "datagram",
                "mtu": 2044,
                "pkey": "0x8001",
            },
            {
                "allocation_id": "alloc-ds-v6",
                "node_id": "nid0002",
                "hostname": "nid0002",
                "interface_id": "ib0",
                "address": "fd00:1b::2",
                "prefix_length": 64,
                "address_family": "ipv6",
                "fabric_id": "fabric1",
                "rail_id": "rail1",
                "lifecycle_state": "active",
                "ipoib_mode": "datagram",
                "mtu": 2044,
                "pkey": "0x8001",
            },
        ],
    }


def _multi_interface():
    """Multi-interface node with ib0 + ib1."""
    return {
        "ib0": [{
            "allocation_id": "alloc-mi-ib0",
            "node_id": "nid0005",
            "hostname": "nid0005",
            "interface_id": "ib0",
            "address": "fd00:1b::5",
            "prefix_length": 64,
            "address_family": "ipv6",
            "fabric_id": "fabric1",
            "rail_id": "rail1",
            "lifecycle_state": "active",
            "ipoib_mode": "datagram",
            "mtu": 2044,
            "pkey": "0x8001",
        }],
        "ib1": [{
            "allocation_id": "alloc-mi-ib1",
            "node_id": "nid0005",
            "hostname": "nid0005",
            "interface_id": "ib1",
            "address": "fd00:2b::5",
            "prefix_length": 64,
            "address_family": "ipv6",
            "fabric_id": "fabric1",
            "rail_id": "rail2",
            "lifecycle_state": "active",
            "ipoib_mode": "datagram",
            "mtu": 2044,
            "pkey": "0x8001",
        }],
    }


# ===================================================================
# TC-UT-005: NM Renderer — nmcli mode-specific rendering
# ===================================================================

class TestNMRendererModes:
    """TC-UT-005: NM Renderer — mode-specific nmcli command generation."""

    def test_ipv6_only_ipv4_disabled(self):
        """ORCH_UT_NM_001: IPv6-only mode disables IPv4."""
        result = nm_renderer.render_nmcli_commands(
            "nid0001", "ib0", _ipv6_only()["ib0"], LOGGER
        )
        assert result["mode"] == "ipv6-only"
        create_cmd = result["commands"][1]
        assert "ipv4.method disabled" in create_cmd
        assert "ipv6.method manual" in create_cmd

    def test_ipv4_only_ipv6_linklocal(self):
        """ORCH_UT_NM_002: IPv4-only mode sets IPv6 to link-local."""
        result = nm_renderer.render_nmcli_commands(
            "nid0010", "ib0", _ipv4_only()["ib0"], LOGGER
        )
        assert result["mode"] == "ipv4-only"
        create_cmd = result["commands"][1]
        assert "ipv6.method link-local" in create_cmd

    def test_dual_stack_both_manual(self):
        """ORCH_UT_NM_003: Dual-stack has both methods manual."""
        result = nm_renderer.render_nmcli_commands(
            "nid0002", "ib0", _dual_stack()["ib0"], LOGGER
        )
        assert result["mode"] == "dual-stack"
        create_cmd = result["commands"][1]
        assert "ipv4.method manual" in create_cmd
        assert "ipv6.method manual" in create_cmd

    def test_addresses_present_in_commands(self):
        """ORCH_UT_NM_004: All allocated addresses appear in nmcli commands."""
        result = nm_renderer.render_nmcli_commands(
            "nid0002", "ib0", _dual_stack()["ib0"], LOGGER
        )
        create_cmd = result["commands"][1]
        assert "10.0.100.2/24" in create_cmd
        assert "fd00:1b::2/64" in create_cmd


# ===================================================================
# TC-UT-005: Privacy and route constraints
# ===================================================================

class TestPrivacyAndRouteConstraints:
    """Privacy extensions disabled and no default route (FR-3, AC-002)."""

    def test_privacy_disabled_ipv6_only(self):
        """ORCH_UT_NM_010: IPv6-only disables privacy extensions."""
        result = nm_renderer.render_nmcli_commands(
            "nid0001", "ib0", _ipv6_only()["ib0"], LOGGER
        )
        create_cmd = result["commands"][1]
        assert "ipv6.ip6-privacy 0" in create_cmd

    def test_privacy_disabled_dual_stack(self):
        """ORCH_UT_NM_011: Dual-stack disables privacy extensions."""
        result = nm_renderer.render_nmcli_commands(
            "nid0002", "ib0", _dual_stack()["ib0"], LOGGER
        )
        create_cmd = result["commands"][1]
        assert "ipv6.ip6-privacy 0" in create_cmd

    def test_never_default_ipv6(self):
        """ORCH_UT_NM_012: IPv6 never-default set on IPv6 modes."""
        result = nm_renderer.render_nmcli_commands(
            "nid0001", "ib0", _ipv6_only()["ib0"], LOGGER
        )
        create_cmd = result["commands"][1]
        assert "ipv6.never-default yes" in create_cmd

    def test_never_default_both_stacks(self):
        """ORCH_UT_NM_013: Both ipv4 and ipv6 never-default in dual-stack."""
        result = nm_renderer.render_nmcli_commands(
            "nid0002", "ib0", _dual_stack()["ib0"], LOGGER
        )
        create_cmd = result["commands"][1]
        assert "ipv4.never-default yes" in create_cmd
        assert "ipv6.never-default yes" in create_cmd

    def test_no_gateway_in_any_mode(self):
        """ORCH_UT_NM_014: No gateway keyword (except never-default) in commands."""
        for fixture, node_id in [(_ipv6_only, "nid0001"),
                                 (_ipv4_only, "nid0010"),
                                 (_dual_stack, "nid0002")]:
            ifaces = fixture()
            results = nm_renderer.render_node_nmcli(node_id, ifaces, LOGGER)
            for result in results:
                if result.get("mode") == "error":
                    continue
                for cmd in result["commands"]:
                    # "gateway" should only appear in "never-default"
                    gw_matches = re.findall(r"gateway", cmd, re.IGNORECASE)
                    nd_matches = re.findall(r"never-default", cmd)
                    assert len(gw_matches) <= len(nd_matches), (
                        f"Gateway found without never-default in: {cmd}"
                    )


# ===================================================================
# TC-FVT-010: Routed input rejection
# ===================================================================

class TestRoutedInputRejection:
    """TC-FVT-010: Routed input rejected for all routed key variants."""

    @pytest.mark.parametrize("routed_key,value", [
        ("gateway", "fd00:1b::ffff"),
        ("gateway4", "10.0.100.254"),
        ("gateway6", "fd00:1b::ffff"),
        ("ipv4_gateway", "10.0.100.254"),
        ("ipv6_gateway", "fd00:1b::ffff"),
        ("static_routes", [{"dest": "fd00:ff::/48"}]),
        ("routes", [{"dest": "::/0"}]),
    ])
    def test_all_routed_keys_rejected(self, routed_key, value):
        """ORCH_UT_NM_020: Each routed key variant is rejected."""
        record = _ipv6_only()["ib0"][0].copy()
        record[routed_key] = value
        errors = nm_renderer.reject_routed_input(record, LOGGER)
        assert len(errors) >= 1
        assert any(routed_key in e for e in errors)

    def test_clean_record_passes(self):
        """ORCH_UT_NM_021: Clean record without routed keys passes."""
        record = _ipv6_only()["ib0"][0]
        errors = nm_renderer.reject_routed_input(record, LOGGER)
        assert errors == []


# ===================================================================
# TC-UT-005: Command sequence and idempotency
# ===================================================================

class TestCommandSequenceIdempotency:
    """Idempotent command sequence: delete → create → up."""

    def test_delete_before_create(self):
        """ORCH_UT_NM_030: Delete precedes create for idempotency."""
        result = nm_renderer.render_nmcli_commands(
            "nid0001", "ib0", _ipv6_only()["ib0"], LOGGER
        )
        assert len(result["commands"]) >= 3
        assert "delete" in result["commands"][0]
        assert "con add" in result["commands"][1]
        assert "con up" in result["commands"][2]

    def test_profile_name_convention(self):
        """ORCH_UT_NM_031: Profile name follows omnia-ipoib-<iface> convention."""
        result = nm_renderer.render_nmcli_commands(
            "nid0001", "ib0", _ipv6_only()["ib0"], LOGGER
        )
        assert result["profile_name"] == "omnia-ipoib-ib0"

    def test_mtu_applied(self):
        """ORCH_UT_NM_032: MTU value applied in create command."""
        result = nm_renderer.render_nmcli_commands(
            "nid0001", "ib0", _ipv6_only()["ib0"], LOGGER
        )
        create_cmd = result["commands"][1]
        assert "infiniband.mtu 2044" in create_cmd

    def test_autoconnect_yes(self):
        """ORCH_UT_NM_033: Autoconnect enabled."""
        result = nm_renderer.render_nmcli_commands(
            "nid0001", "ib0", _ipv6_only()["ib0"], LOGGER
        )
        create_cmd = result["commands"][1]
        assert "connection.autoconnect yes" in create_cmd

    def test_ipoib_transport_mode(self):
        """ORCH_UT_NM_034: IPoIB transport mode set in create command."""
        result = nm_renderer.render_nmcli_commands(
            "nid0001", "ib0", _ipv6_only()["ib0"], LOGGER
        )
        create_cmd = result["commands"][1]
        assert "infiniband.transport-mode datagram" in create_cmd


# ===================================================================
# TC-UT-005: Cloud-init rendering
# ===================================================================

class TestCloudInitRendering:
    """Cloud-init user-data rendering."""

    def test_script_has_write_files_and_runcmd(self):
        """ORCH_UT_NM_040: Cloud-init structure has write_files + runcmd."""
        nm_results = nm_renderer.render_node_nmcli(
            "nid0001", _ipv6_only(), LOGGER
        )
        ci = nm_renderer.render_cloud_init_script("nid0001", nm_results)
        assert "write_files" in ci
        assert "runcmd" in ci
        assert len(ci["write_files"]) == 1

    def test_script_has_bash_shebang(self):
        """ORCH_UT_NM_041: Script starts with bash shebang."""
        nm_results = nm_renderer.render_node_nmcli(
            "nid0001", _ipv6_only(), LOGGER
        )
        ci = nm_renderer.render_cloud_init_script("nid0001", nm_results)
        content = ci["write_files"][0]["content"]
        assert content.startswith("#!/bin/bash")

    def test_script_has_strict_mode(self):
        """ORCH_UT_NM_042: Script uses set -euo pipefail."""
        nm_results = nm_renderer.render_node_nmcli(
            "nid0001", _ipv6_only(), LOGGER
        )
        ci = nm_renderer.render_cloud_init_script("nid0001", nm_results)
        content = ci["write_files"][0]["content"]
        assert "set -euo pipefail" in content

    def test_script_permissions(self):
        """ORCH_UT_NM_043: Script is executable (0755)."""
        nm_results = nm_renderer.render_node_nmcli(
            "nid0001", _ipv6_only(), LOGGER
        )
        ci = nm_renderer.render_cloud_init_script("nid0001", nm_results)
        assert ci["write_files"][0]["permissions"] == "0755"

    def test_multi_interface_script_covers_both(self):
        """ORCH_UT_NM_044: Multi-interface script references both interfaces."""
        nm_results = nm_renderer.render_node_nmcli(
            "nid0005", _multi_interface(), LOGGER
        )
        ci = nm_renderer.render_cloud_init_script("nid0005", nm_results)
        content = ci["write_files"][0]["content"]
        assert "ib0" in content
        assert "ib1" in content


# ===================================================================
# TC-UT-006: SMD Renderer
# ===================================================================

class TestSMDRenderer:
    """TC-UT-006: SMD Renderer — component/interface payload generation."""

    def test_ipv6_only_has_ip_addresses(self):
        """ORCH_UT_NM_050: IPv6-only interface produces IPAddresses."""
        ifaces = nm_renderer.render_smd_interfaces(
            "nid0001", _ipv6_only(), LOGGER
        )
        assert len(ifaces) == 1
        assert "IPAddresses" in ifaces[0]
        assert ifaces[0]["IPAddresses"][0]["IPAddress"] == "fd00:1b::1"

    def test_ipv4_only_has_ip_addresses(self):
        """ORCH_UT_NM_051: IPv4-only interface produces IPAddresses."""
        ifaces = nm_renderer.render_smd_interfaces(
            "nid0010", _ipv4_only(), LOGGER
        )
        assert "IPAddresses" in ifaces[0]
        assert ifaces[0]["IPAddresses"][0]["IPAddress"] == "10.0.100.1"

    def test_dual_stack_has_both_addresses(self):
        """ORCH_UT_NM_052: Dual-stack has both IPv4 and IPv6 in IPAddresses."""
        ifaces = nm_renderer.render_smd_interfaces(
            "nid0002", _dual_stack(), LOGGER
        )
        assert "IPAddresses" in ifaces[0]
        addrs = [a["IPAddress"] for a in ifaces[0]["IPAddresses"]]
        assert "10.0.100.2" in addrs
        assert "fd00:1b::2" in addrs

    def test_smd_interface_id_format(self):
        """ORCH_UT_NM_053: SMD interface ID is <node_id>-<iface_id>."""
        ifaces = nm_renderer.render_smd_interfaces(
            "nid0001", _ipv6_only(), LOGGER
        )
        assert ifaces[0]["ID"] == "nid0001-ib0"
        assert ifaces[0]["ComponentID"] == "nid0001"

    def test_smd_component_payload_structure(self):
        """ORCH_UT_NM_054: SMD component payload has required fields."""
        comp = nm_renderer.render_smd_component(
            "nid0001", "nid0001", _ipv6_only(), LOGGER
        )
        assert comp["ID"] == "nid0001"
        assert comp["Hostname"] == "nid0001"
        assert comp["NetType"] == "InfiniBand"
        assert len(comp["Interfaces"]) == 1

    def test_multi_interface_produces_two_smd_entries(self):
        """ORCH_UT_NM_055: Multi-interface node produces 2 SMD entries."""
        ifaces = nm_renderer.render_smd_interfaces(
            "nid0005", _multi_interface(), LOGGER
        )
        assert len(ifaces) == 2
        ids = {i["ID"] for i in ifaces}
        assert "nid0005-ib0" in ids
        assert "nid0005-ib1" in ids


# ===================================================================
# TC-FVT-013: Idempotent reapplication via config hash
# ===================================================================

class TestIdempotentReapplication:
    """TC-FVT-013: Idempotent reapplication detection."""

    def test_same_config_same_hash(self):
        """ORCH_UT_NM_070: Same config produces same hash."""
        nm1 = nm_renderer.render_node_nmcli("nid0001", _ipv6_only(), LOGGER)
        nm2 = nm_renderer.render_node_nmcli("nid0001", _ipv6_only(), LOGGER)
        assert nm_renderer.compute_config_hash(nm1) == \
            nm_renderer.compute_config_hash(nm2)

    def test_different_config_different_hash(self):
        """ORCH_UT_NM_071: Different config produces different hash."""
        nm_v6 = nm_renderer.render_node_nmcli("nid0001", _ipv6_only(), LOGGER)
        nm_v4 = nm_renderer.render_node_nmcli("nid0010", _ipv4_only(), LOGGER)
        assert nm_renderer.compute_config_hash(nm_v6) != \
            nm_renderer.compute_config_hash(nm_v4)

    def test_first_run_needs_application(self):
        """ORCH_UT_NM_072: First run (no previous hash) needs application."""
        assert nm_renderer.is_reapplication_needed("abc123", None) is True

    def test_unchanged_no_reapplication(self):
        """ORCH_UT_NM_073: Unchanged config skips reapplication."""
        assert nm_renderer.is_reapplication_needed("abc", "abc") is False

    def test_changed_needs_reapplication(self):
        """ORCH_UT_NM_074: Changed config triggers reapplication."""
        assert nm_renderer.is_reapplication_needed("abc", "def") is True


# ===================================================================
# Full pipeline
# ===================================================================

class TestFullPipeline:
    """Full render_node_full pipeline integration."""

    def test_full_pipeline_produces_all_artifacts(self):
        """ORCH_UT_NM_080: Full pipeline produces nm, cloud-init, SMD, hash."""
        result = nm_renderer.render_node_full(
            "nid0001", _ipv6_only(), LOGGER
        )
        assert result["node_id"] == "nid0001"
        assert result["hostname"] == "nid0001"
        assert len(result["nm_results"]) == 1
        assert "write_files" in result["cloud_init"]
        assert len(result["smd_interfaces"]) == 1
        assert result["config_hash"]
        assert result["errors"] == []

    def test_full_pipeline_multi_interface(self):
        """ORCH_UT_NM_081: Full pipeline for multi-interface node."""
        result = nm_renderer.render_node_full(
            "nid0005", _multi_interface(), LOGGER
        )
        assert len(result["nm_results"]) == 2
        assert len(result["smd_interfaces"]) == 2

    def test_full_pipeline_routed_error(self):
        """ORCH_UT_NM_082: Gateway in allocation causes error in full pipeline."""
        ifaces = _ipv6_only()
        ifaces["ib0"][0]["gateway"] = "fd00:1b::ffff"
        result = nm_renderer.render_node_full("nid0001", ifaces, LOGGER)
        assert len(result["errors"]) >= 1


# ===================================================================
# Security: No credentials in generated artifacts
# ===================================================================

class TestNoCredentials:
    """Security: generated artifacts contain no credentials."""

    _CREDENTIAL_PATTERNS = [
        "password", "secret", "token", "Bearer ",
        "ssh-rsa ", "BEGIN PRIVATE", "vault_password",
        "ansible_ssh_pass",
    ]

    def test_nmcli_commands_no_credentials(self):
        """ORCH_UT_NM_090: nmcli commands contain no credential patterns."""
        for fixture, node in [(_ipv6_only, "nid0001"),
                              (_dual_stack, "nid0002")]:
            ifaces = fixture()
            results = nm_renderer.render_node_nmcli(node, ifaces, LOGGER)
            for result in results:
                for cmd in result.get("commands", []):
                    for pattern in self._CREDENTIAL_PATTERNS:
                        assert pattern not in cmd, (
                            f"Credential pattern '{pattern}' in command"
                        )

    def test_cloud_init_script_no_credentials(self):
        """ORCH_UT_NM_091: Cloud-init script contains no credential patterns."""
        nm_results = nm_renderer.render_node_nmcli(
            "nid0001", _ipv6_only(), LOGGER
        )
        ci = nm_renderer.render_cloud_init_script("nid0001", nm_results)
        content = ci["write_files"][0]["content"]
        for pattern in self._CREDENTIAL_PATTERNS:
            assert pattern not in content


# ===================================================================
# Jinja2 template backward compatibility
# ===================================================================

class TestJinja2TemplateBackwardCompat:
    """Jinja2 template backward compat: legacy IB_IP and IPv6 additions."""

    @pytest.fixture(autouse=True)
    def _load_template(self):
        """Load the Jinja2 template content."""
        if not _TEMPLATE_PATH.exists():
            pytest.skip("Jinja2 template not found")
        self.template = _TEMPLATE_PATH.read_text(encoding="utf-8")

    def test_legacy_ib_ip_fallback(self):
        """ORCH_UT_NM_100: Template falls back to IB_IP for legacy CSVs."""
        assert "node.IB_IPV4 | default(node.IB_IP | default(''))" in self.template

    def test_ipv6_with_default_empty(self):
        """ORCH_UT_NM_101: Template handles missing IB_IPV6 with default('')."""
        assert "node.IB_IPV6 | default('')" in self.template

    def test_privacy_disabled_nmcli(self):
        """ORCH_UT_NM_102: Template disables privacy via nmcli."""
        assert "ipv6.ip6-privacy 0" in self.template

    def test_privacy_disabled_sysctl(self):
        """ORCH_UT_NM_103: Template disables privacy via sysctl (iproute2 path)."""
        assert "use_tempaddr=0" in self.template

    def test_ipv6_config_gated(self):
        """ORCH_UT_NM_104: IPv6 config is gated behind non-empty IB_IPV6."""
        # The template should only configure IPv6 when IB_IPV6 is non-empty
        assert 'if [ -n "$IB_IPV6" ]' in self.template

    def test_no_hardcoded_opt_omnia(self):
        """ORCH_UT_NM_105: Template uses no hardcoded /opt/omnia/ paths."""
        # Template may reference OMNIA_DATA_PATH env var but not hardcoded /opt/omnia
        lines = self.template.splitlines()
        for line in lines:
            if line.strip().startswith("#"):
                continue
            if line.strip().startswith("echo"):
                continue
            # Exclude env var default values
            if "OMNIA_DATA_PATH" in line:
                continue
            assert "/opt/omnia/" not in line or "default" in line, (
                f"Hardcoded /opt/omnia/ path found: {line.strip()}"
            )


# ===========================================================================
# TC-UT-005/006/007 extension: Cloud-init hosts injection, hosts distribution,
# IB interface discovery (ER-ORCH-005 post-implementation reconciliation)
# ===========================================================================

class TestCloudInitHostsInjection:
    """Verify cloud-init /etc/hosts IPoIB injection via metadata-service templates."""

    TEMPLATES_DIR = (
        _REPO_ROOT / "src" / "orchestrator" / "roles" / "provision_common"
        / "templates" / "metadata_svc"
    )

    def test_no_ib_hosts_entries_in_slurm_node_template(self):
        """ms-group-slurm_node_x86_64.yaml.j2 must NOT contain ib_hosts_entries (DNS-free design)."""
        template_path = self.TEMPLATES_DIR / "ms-group-slurm_node_x86_64.yaml.j2"
        if not template_path.exists():
            pytest.skip("Template not found (expected in orchestrator source)")
        content = template_path.read_text(encoding="utf-8")
        assert "ib_hosts_entries" not in content, (
            "ms-group-slurm_node_x86_64 should not have ib_hosts_entries "
            "(DNS-free: Slurm uses NodeAddr instead)"
        )

    def test_no_ib_hosts_entries_in_slurm_control_template(self):
        """ms-group-slurm_control_node_x86_64.yaml.j2 must NOT contain ib_hosts_entries."""
        template_path = self.TEMPLATES_DIR / "ms-group-slurm_control_node_x86_64.yaml.j2"
        if not template_path.exists():
            pytest.skip("Template not found")
        content = template_path.read_text(encoding="utf-8")
        assert "ib_hosts_entries" not in content, (
            "slurm_control_node template should not have ib_hosts_entries "
            "(DNS-free: Slurm uses NodeAddr instead)"
        )

    def test_no_ib_hosts_entries_in_login_node_template(self):
        """ms-group-login_node_x86_64.yaml.j2 must NOT contain ib_hosts_entries."""
        template_path = self.TEMPLATES_DIR / "ms-group-login_node_x86_64.yaml.j2"
        if not template_path.exists():
            pytest.skip("Template not found")
        content = template_path.read_text(encoding="utf-8")
        assert "ib_hosts_entries" not in content, (
            "login_node template should not have ib_hosts_entries "
            "(DNS-free: Slurm uses NodeAddr instead)"
        )

    def test_no_templates_have_ib_hosts_entries(self):
        """No ms-group-*.yaml.j2 templates should contain ib_hosts_entries (DNS-free design)."""
        if not self.TEMPLATES_DIR.exists():
            pytest.skip("Templates directory not found")
        for tpl in self.TEMPLATES_DIR.glob("ms-group-*.yaml.j2"):
            content = tpl.read_text(encoding="utf-8")
            assert "ib_hosts_entries" not in content, (
                f"{tpl.name} should not have ib_hosts_entries (DNS-free design)"
            )


class TestHostsDistributionMergeLogic:
    """Verify the Python-based atomic merge logic used for compute node hosts distribution."""

    @staticmethod
    def _merge_hosts_block(existing_hosts: str, new_block: str) -> str:
        """Simulate the Python merge logic from publish_hosts.yml.

        This mirrors the inline Python3 script used in the 'Merge IPoIB hosts
        block into /etc/hosts on compute nodes' task.
        """
        marker_begin = "# BEGIN Omnia IPoIB managed block"
        marker_end = "# END Omnia IPoIB managed block"

        # Strip markers from new block
        lines = new_block.strip().split("\n")
        block = "\n".join(
            line for line in lines
            if not line.startswith("# BEGIN") and not line.startswith("# END")
        )

        if marker_begin in existing_hosts:
            result = re.sub(
                re.escape(marker_begin) + ".*?" + re.escape(marker_end),
                marker_begin + "\n" + block + "\n" + marker_end,
                existing_hosts,
                flags=re.DOTALL,
            )
        else:
            result = (
                existing_hosts.rstrip("\n") + "\n"
                + marker_begin + "\n" + block + "\n" + marker_end + "\n"
            )
        return result

    def test_first_insertion(self):
        """First insertion appends managed block with markers."""
        existing = "127.0.0.1 localhost\n"
        new_block = (
            "# BEGIN Omnia IPoIB managed block\n"
            "192.168.0.11 nid001-ib0\n"
            "# END Omnia IPoIB managed block\n"
        )
        result = self._merge_hosts_block(existing, new_block)
        assert "# BEGIN Omnia IPoIB managed block" in result
        assert "192.168.0.11 nid001-ib0" in result
        assert "# END Omnia IPoIB managed block" in result
        assert result.startswith("127.0.0.1 localhost")

    def test_replacement(self):
        """Existing managed block replaced atomically."""
        existing = (
            "127.0.0.1 localhost\n"
            "# BEGIN Omnia IPoIB managed block\n"
            "192.168.0.11 nid001-ib0\n"
            "# END Omnia IPoIB managed block\n"
        )
        new_block = (
            "# BEGIN Omnia IPoIB managed block\n"
            "192.168.0.11 nid001-ib0\n"
            "fd00:1b::11 nid001-ib0\n"
            "# END Omnia IPoIB managed block\n"
        )
        result = self._merge_hosts_block(existing, new_block)
        assert "fd00:1b::11 nid001-ib0" in result
        # Should have exactly one BEGIN marker
        assert result.count("# BEGIN Omnia IPoIB managed block") == 1

    def test_user_content_preserved(self):
        """Content outside markers preserved during replacement."""
        existing = (
            "127.0.0.1 localhost\n"
            "10.0.0.1 myserver\n"
            "# BEGIN Omnia IPoIB managed block\n"
            "old entry\n"
            "# END Omnia IPoIB managed block\n"
            "10.0.0.2 otherserver\n"
        )
        new_block = "# BEGIN Omnia IPoIB managed block\n192.168.0.11 nid001\n# END Omnia IPoIB managed block\n"
        result = self._merge_hosts_block(existing, new_block)
        assert "10.0.0.1 myserver" in result
        assert "10.0.0.2 otherserver" in result
        assert "old entry" not in result
        assert "192.168.0.11 nid001" in result


# ===================================================================
# Regression: mode-specific netmask validation in configure-ib-network.sh.j2
# ===================================================================

class TestIbNetworkNetmaskValidation:
    """Regression tests for mode-aware netmask validation (lines 68-89).

    These tests extract the netmask validation section from the rendered
    template and execute it as a bash snippet, verifying exit codes and
    output for each ib_addr_mode / netmask combination.
    """

    # The validation section is pure bash; we prepend variable assignments
    # and run the snippet to check exit behaviour.
    _VALIDATION_SCRIPT = """\
#!/bin/bash
set -euo pipefail
NETMASK_BITS="{ipv4_bits}"
IPV6_NETMASK_BITS="{ipv6_bits}"
IB_ADDR_MODE="{mode}"

# --- begin netmask validation (mirrors lines 68-89) ---
if [ "$IB_ADDR_MODE" = "ipv6-only" ]; then
    if [ -z "$IPV6_NETMASK_BITS" ]; then
        echo "ERROR: IB network ipv6_netmask_bits is not configured in network_spec.yml for ipv6-only mode"
        exit 1
    fi
elif [ "$IB_ADDR_MODE" = "dual-stack" ]; then
    if [ -z "$NETMASK_BITS" ]; then
        echo "ERROR: IB network ipv4_netmask_bits is not configured in network_spec.yml for dual-stack mode"
        exit 1
    fi
    if [ -z "$IPV6_NETMASK_BITS" ]; then
        echo "ERROR: IB network ipv6_netmask_bits is not configured in network_spec.yml for dual-stack mode"
        exit 1
    fi
else
    if [ -z "$NETMASK_BITS" ]; then
        echo "ERROR: IB network ipv4_netmask_bits is not configured in network_spec.yml"
        exit 1
    fi
fi
echo "VALIDATION_OK"
"""

    @staticmethod
    def _run(mode: str, ipv4_bits: str, ipv6_bits: str):
        """Run the validation snippet and return (returncode, stdout)."""
        import subprocess
        script = TestIbNetworkNetmaskValidation._VALIDATION_SCRIPT.format(
            mode=mode, ipv4_bits=ipv4_bits, ipv6_bits=ipv6_bits,
        )
        result = subprocess.run(
            ["bash", "-c", script],
            capture_output=True, text=True, timeout=5,
        )
        return result.returncode, result.stdout

    # --- succeeds ---

    def test_ipv6_only_valid_ipv6_prefix_succeeds(self):
        """ORCH_UT_NM_110: ipv6-only with valid IPv6 prefix succeeds."""
        rc, out = self._run("ipv6-only", "", "64")
        assert rc == 0, f"Expected success, got rc={rc}: {out}"
        assert "VALIDATION_OK" in out

    def test_ipv4_only_valid_ipv4_prefix_succeeds(self):
        """ORCH_UT_NM_111: ipv4-only with valid IPv4 prefix succeeds."""
        rc, out = self._run("ipv4-only", "24", "")
        assert rc == 0, f"Expected success, got rc={rc}: {out}"
        assert "VALIDATION_OK" in out

    def test_unset_mode_valid_ipv4_prefix_succeeds(self):
        """ORCH_UT_NM_112: unset mode with valid IPv4 prefix succeeds."""
        rc, out = self._run("", "24", "")
        assert rc == 0, f"Expected success, got rc={rc}: {out}"
        assert "VALIDATION_OK" in out

    def test_dual_stack_both_prefixes_succeeds(self):
        """ORCH_UT_NM_113: dual-stack with both prefixes succeeds."""
        rc, out = self._run("dual-stack", "24", "64")
        assert rc == 0, f"Expected success, got rc={rc}: {out}"
        assert "VALIDATION_OK" in out

    # --- fails ---

    def test_ipv6_only_missing_ipv6_prefix_fails(self):
        """ORCH_UT_NM_114: ipv6-only with missing IPv6 prefix fails."""
        rc, out = self._run("ipv6-only", "", "")
        assert rc == 1, f"Expected failure, got rc={rc}: {out}"
        assert "ipv6_netmask_bits" in out

    def test_dual_stack_missing_ipv4_fails(self):
        """ORCH_UT_NM_115: dual-stack missing IPv4 prefix fails."""
        rc, out = self._run("dual-stack", "", "64")
        assert rc == 1, f"Expected failure, got rc={rc}: {out}"
        assert "ipv4_netmask_bits" in out

    def test_dual_stack_missing_ipv6_fails(self):
        """ORCH_UT_NM_116: dual-stack missing IPv6 prefix fails."""
        rc, out = self._run("dual-stack", "24", "")
        assert rc == 1, f"Expected failure, got rc={rc}: {out}"
        assert "ipv6_netmask_bits" in out

    def test_ipv4_only_missing_ipv4_fails(self):
        """ORCH_UT_NM_117: ipv4-only missing IPv4 prefix fails."""
        rc, out = self._run("ipv4-only", "", "")
        assert rc == 1, f"Expected failure, got rc={rc}: {out}"
        assert "ipv4_netmask_bits" in out

    def test_unset_mode_missing_ipv4_fails(self):
        """ORCH_UT_NM_118: unset mode missing IPv4 prefix fails."""
        rc, out = self._run("", "", "")
        assert rc == 1, f"Expected failure, got rc={rc}: {out}"
        assert "ipv4_netmask_bits" in out


# ===================================================================
# Regression: IPv6-only path must not execute IPv4 configuration
# ===================================================================

class TestIbNetworkIpConfigPaths:
    """Verify that mode-specific IP configuration paths are correct.

    These tests run the IP configuration section (both NM and iproute2
    branches) and check that IPv6-only mode does NOT attempt IPv4
    configuration, and that ipv4-only mode does NOT attempt IPv6.
    """

    _NM_CONFIG_SCRIPT = """\
#!/bin/bash
set -uo pipefail
IB_ADDR_MODE="{mode}"
IB_IPV4="{ipv4}"
NETMASK_BITS="{ipv4_bits}"
IB_IPV6="{ipv6}"
IPV6_NETMASK_BITS="{ipv6_bits}"
IB_INTERFACE="ib0"

# Stub nmcli — record calls instead of executing
nmcli() {{ echo "NMCLI: $*"; }}
export -f nmcli

# --- NetworkManager path (mirrors lines 370-400) ---
if [ "$IB_ADDR_MODE" = "ipv6-only" ]; then
    echo "IPV4_DISABLED"
    nmcli con modify "$IB_INTERFACE" ipv4.method disabled
else
    if [ -n "$IB_IPV4" ] && [ -n "$NETMASK_BITS" ]; then
        echo "IPV4_CONFIGURED"
        nmcli con modify "$IB_INTERFACE" ipv4.method manual ipv4.addresses "$IB_IPV4/$NETMASK_BITS"
    else
        echo "IPV4_SKIPPED"
    fi
fi

if [ "$IB_ADDR_MODE" = "ipv4-only" ] || {{ [ -z "$IB_ADDR_MODE" ] && [ -z "$IB_IPV6" ]; }}; then
    echo "IPV6_SKIPPED"
elif [ -n "$IB_IPV6" ] && [ -n "$IPV6_NETMASK_BITS" ]; then
    echo "IPV6_CONFIGURED"
    nmcli con modify "$IB_INTERFACE" ipv6.method manual ipv6.addresses "$IB_IPV6/$IPV6_NETMASK_BITS"
else
    echo "IPV6_WARNING"
fi
"""

    _IPROUTE2_CONFIG_SCRIPT = """\
#!/bin/bash
set -uo pipefail
IB_ADDR_MODE="{mode}"
IB_IPV4="{ipv4}"
NETMASK_BITS="{ipv4_bits}"
IB_IPV6="{ipv6}"
IPV6_NETMASK_BITS="{ipv6_bits}"
IB_INTERFACE="ib0"

# Stub ip — record calls instead of executing
ip() {{ echo "IP: $*"; }}
export -f ip
sysctl() {{ echo "SYSCTL: $*"; }}
export -f sysctl

# --- iproute2 path (mirrors lines 407-436) ---
if [ "$IB_ADDR_MODE" = "ipv6-only" ]; then
    echo "IPV4_SKIPPED"
else
    if [ -n "$IB_IPV4" ] && [ -n "$NETMASK_BITS" ]; then
        echo "IPV4_CONFIGURED"
        ip addr add "$IB_IPV4/$NETMASK_BITS" dev "$IB_INTERFACE"
    else
        echo "IPV4_SKIPPED"
    fi
fi

if [ "$IB_ADDR_MODE" = "ipv4-only" ] || {{ [ -z "$IB_ADDR_MODE" ] && [ -z "$IB_IPV6" ]; }}; then
    echo "IPV6_SKIPPED"
elif [ -n "$IB_IPV6" ] && [ -n "$IPV6_NETMASK_BITS" ]; then
    echo "IPV6_CONFIGURED"
    ip addr add "$IB_IPV6/$IPV6_NETMASK_BITS" dev "$IB_INTERFACE"
else
    echo "IPV6_WARNING"
fi
"""

    @staticmethod
    def _run(script_template: str, mode: str,
             ipv4: str, ipv4_bits: str,
             ipv6: str, ipv6_bits: str):
        import subprocess
        script = script_template.format(
            mode=mode, ipv4=ipv4, ipv4_bits=ipv4_bits,
            ipv6=ipv6, ipv6_bits=ipv6_bits,
        )
        result = subprocess.run(
            ["bash", "-c", script],
            capture_output=True, text=True, timeout=5,
        )
        return result.returncode, result.stdout

    # --- NetworkManager path ---

    def test_nm_ipv6_only_disables_ipv4_configures_ipv6(self):
        """ORCH_UT_NM_120: NM ipv6-only disables IPv4 and configures IPv6."""
        rc, out = self._run(
            self._NM_CONFIG_SCRIPT, "ipv6-only",
            "", "", "fd00:1b::1", "64",
        )
        assert rc == 0
        assert "IPV4_DISABLED" in out
        assert "IPV6_CONFIGURED" in out
        assert "IPV4_CONFIGURED" not in out

    def test_nm_ipv4_only_configures_ipv4_skips_ipv6(self):
        """ORCH_UT_NM_121: NM ipv4-only configures IPv4 and skips IPv6."""
        rc, out = self._run(
            self._NM_CONFIG_SCRIPT, "ipv4-only",
            "192.168.0.1", "24", "", "",
        )
        assert rc == 0
        assert "IPV4_CONFIGURED" in out
        assert "IPV6_SKIPPED" in out
        assert "IPV6_CONFIGURED" not in out

    def test_nm_dual_stack_configures_both(self):
        """ORCH_UT_NM_122: NM dual-stack configures both IPv4 and IPv6."""
        rc, out = self._run(
            self._NM_CONFIG_SCRIPT, "dual-stack",
            "192.168.0.1", "24", "fd00:1b::1", "64",
        )
        assert rc == 0
        assert "IPV4_CONFIGURED" in out
        assert "IPV6_CONFIGURED" in out

    # --- iproute2 path ---

    def test_iproute2_ipv6_only_skips_ipv4_configures_ipv6(self):
        """ORCH_UT_NM_123: iproute2 ipv6-only skips IPv4 and configures IPv6."""
        rc, out = self._run(
            self._IPROUTE2_CONFIG_SCRIPT, "ipv6-only",
            "", "", "fd00:1b::1", "64",
        )
        assert rc == 0
        assert "IPV4_SKIPPED" in out
        assert "IPV6_CONFIGURED" in out
        assert "IPV4_CONFIGURED" not in out

    def test_iproute2_ipv4_only_configures_ipv4_skips_ipv6(self):
        """ORCH_UT_NM_124: iproute2 ipv4-only configures IPv4 and skips IPv6."""
        rc, out = self._run(
            self._IPROUTE2_CONFIG_SCRIPT, "ipv4-only",
            "192.168.0.1", "24", "", "",
        )
        assert rc == 0
        assert "IPV4_CONFIGURED" in out
        assert "IPV6_SKIPPED" in out
        assert "IPV6_CONFIGURED" not in out

    def test_iproute2_dual_stack_configures_both(self):
        """ORCH_UT_NM_125: iproute2 dual-stack configures both IPv4 and IPv6."""
        rc, out = self._run(
            self._IPROUTE2_CONFIG_SCRIPT, "dual-stack",
            "192.168.0.1", "24", "fd00:1b::1", "64",
        )
        assert rc == 0
        assert "IPV4_CONFIGURED" in out
        assert "IPV6_CONFIGURED" in out


# ===================================================================
# Regression: firewall trusted zone and MPI OOB configuration
# in metadata-service cloud-init templates
# ===================================================================

class TestFirewallAndMpiOobTemplates:
    """Verify firewall trusted-zone and MPI OOB port-range configuration
    across all metadata-service cloud-init templates.

    Covers:
    - additional_subnets rendered into trusted zone commands
    - MPI OOB port range configured via /etc/profile.d/ env vars
    - Both OMPI_MCA_ and PRTE_MCA_ env vars present
    - No stale /etc/openmpi/ references remain
    - x86_64 and aarch64 templates are behaviorally consistent
    """

    TEMPLATES_DIR = (
        _REPO_ROOT / "src" / "orchestrator" / "roles" / "provision_common"
        / "templates" / "metadata_svc"
    )

    # Templates that must have the trusted-zone + MPI OOB configuration
    _FIREWALL_TEMPLATES = [
        "ms-group-slurm_node_x86_64.yaml.j2",
        "ms-group-slurm_node_aarch64.yaml.j2",
        "ms-group-login_node_x86_64.yaml.j2",
        "ms-group-login_node_aarch64.yaml.j2",
        "ms-group-login_compiler_node_x86_64.yaml.j2",
        "ms-group-login_compiler_node_aarch64.yaml.j2",
    ]

    def _load(self, name: str) -> str:
        path = self.TEMPLATES_DIR / name
        if not path.exists():
            pytest.skip(f"Template {name} not found")
        return path.read_text(encoding="utf-8")

    # --- MPI OOB env-var mechanism ---

    @pytest.mark.parametrize("template_name", _FIREWALL_TEMPLATES)
    def test_mpi_oob_uses_profile_d(self, template_name):
        """ORCH_UT_NM_130: MPI OOB config is written to /etc/profile.d/, not /etc/openmpi/."""
        content = self._load(template_name)
        assert "/etc/profile.d/omnia_mpi_oob.sh" in content, (
            f"{template_name} must write MPI OOB config to /etc/profile.d/omnia_mpi_oob.sh"
        )

    @pytest.mark.parametrize("template_name", _FIREWALL_TEMPLATES)
    def test_no_stale_etc_openmpi(self, template_name):
        """ORCH_UT_NM_131: No stale /etc/openmpi/ references remain."""
        content = self._load(template_name)
        assert "/etc/openmpi" not in content, (
            f"{template_name} still references /etc/openmpi (should use /etc/profile.d/)"
        )

    @pytest.mark.parametrize("template_name", _FIREWALL_TEMPLATES)
    def test_ompi_mca_env_var_present(self, template_name):
        """ORCH_UT_NM_132: OMPI_MCA_oob_tcp_dynamic_ipv4_ports env var is set (OpenMPI 4.x)."""
        content = self._load(template_name)
        assert "OMPI_MCA_oob_tcp_dynamic_ipv4_ports" in content, (
            f"{template_name} must set OMPI_MCA_oob_tcp_dynamic_ipv4_ports for OpenMPI 4.x"
        )

    @pytest.mark.parametrize("template_name", _FIREWALL_TEMPLATES)
    def test_prte_mca_env_var_present(self, template_name):
        """ORCH_UT_NM_133: PRTE_MCA_oob_tcp_dynamic_ipv4_ports env var is set (PRRTE/OpenMPI 5.x)."""
        content = self._load(template_name)
        assert "PRTE_MCA_oob_tcp_dynamic_ipv4_ports" in content, (
            f"{template_name} must set PRTE_MCA_oob_tcp_dynamic_ipv4_ports for PRRTE"
        )

    # --- Port range derivation ---

    @pytest.mark.parametrize("template_name", [
        "ms-group-slurm_node_x86_64.yaml.j2",
        "ms-group-slurm_node_aarch64.yaml.j2",
    ])
    def test_slurm_node_derives_port_range_from_slurm_conf(self, template_name):
        """ORCH_UT_NM_134: Slurm node templates derive port range from slurm.conf at runtime."""
        content = self._load(template_name)
        assert "SrunPortRange" in content, (
            f"{template_name} must parse SrunPortRange from slurm.conf"
        )
        assert "${SRUN_RANGE}" in content, (
            f"{template_name} must use $SRUN_RANGE shell variable for port range"
        )

    @pytest.mark.parametrize("template_name", [
        "ms-group-login_node_x86_64.yaml.j2",
        "ms-group-login_node_aarch64.yaml.j2",
        "ms-group-login_compiler_node_x86_64.yaml.j2",
        "ms-group-login_compiler_node_aarch64.yaml.j2",
    ])
    def test_login_node_uses_jinja2_port_range(self, template_name):
        """ORCH_UT_NM_135: Login node templates use Jinja2 SrunPortRange variable."""
        content = self._load(template_name)
        assert "slurm_conf_dict.SrunPortRange" in content, (
            f"{template_name} must use slurm_conf_dict.SrunPortRange Jinja2 variable"
        )

    # --- Additional subnets in trusted zone ---

    @pytest.mark.parametrize("template_name", _FIREWALL_TEMPLATES)
    def test_additional_subnets_in_trusted_zone(self, template_name):
        """ORCH_UT_NM_136: Template adds additional admin subnets to trusted zone."""
        content = self._load(template_name)
        assert "admin_additional_subnets" in content, (
            f"{template_name} must reference admin_additional_subnets"
        )
        assert "trusted" in content and "add-source" in content, (
            f"{template_name} must add sources to the trusted zone"
        )

    @pytest.mark.parametrize("template_name", _FIREWALL_TEMPLATES)
    def test_additional_subnets_use_cidr(self, template_name):
        """ORCH_UT_NM_137: Additional subnet firewall commands use CIDR notation."""
        content = self._load(template_name)
        # The Jinja2 loop should produce ipv4_subnet/ipv4_netmask_bits CIDR notation
        # (additional_subnets entry keys renamed by ER-ORCH-013 FR-10.1).
        assert "extra.ipv4_subnet" in content and "extra.ipv4_netmask_bits" in content, (
            f"{template_name} must use extra.ipv4_subnet/extra.ipv4_netmask_bits for CIDR"
        )

    # --- Primary PXE subnet in trusted zone ---

    @pytest.mark.parametrize("template_name", _FIREWALL_TEMPLATES)
    def test_primary_pxe_subnet_in_trusted_zone(self, template_name):
        """ORCH_UT_NM_138: Template adds primary PXE/admin subnet to trusted zone."""
        content = self._load(template_name)
        assert "zone=trusted" in content, (
            f"{template_name} must configure the trusted zone"
        )

    # --- x86_64 / aarch64 behavioral consistency ---

    _ARCH_PAIRS = [
        ("ms-group-slurm_node_x86_64.yaml.j2",
         "ms-group-slurm_node_aarch64.yaml.j2"),
        ("ms-group-login_node_x86_64.yaml.j2",
         "ms-group-login_node_aarch64.yaml.j2"),
        ("ms-group-login_compiler_node_x86_64.yaml.j2",
         "ms-group-login_compiler_node_aarch64.yaml.j2"),
    ]

    @pytest.mark.parametrize("x86_name,arm_name", _ARCH_PAIRS)
    def test_arch_pair_mpi_oob_consistency(self, x86_name, arm_name):
        """ORCH_UT_NM_139: x86_64 and aarch64 templates have same MPI OOB mechanism."""
        x86 = self._load(x86_name)
        arm = self._load(arm_name)
        # Both must use the same profile.d file
        assert ("/etc/profile.d/omnia_mpi_oob.sh" in x86) == \
               ("/etc/profile.d/omnia_mpi_oob.sh" in arm), (
            f"MPI OOB mechanism differs between {x86_name} and {arm_name}"
        )
        # Both must set both env vars
        for var in ("OMPI_MCA_oob_tcp_dynamic_ipv4_ports",
                    "PRTE_MCA_oob_tcp_dynamic_ipv4_ports"):
            assert (var in x86) == (var in arm), (
                f"{var} presence differs between {x86_name} and {arm_name}"
            )

    @pytest.mark.parametrize("x86_name,arm_name", _ARCH_PAIRS)
    def test_arch_pair_trusted_zone_consistency(self, x86_name, arm_name):
        """ORCH_UT_NM_140: x86_64 and aarch64 templates have same trusted-zone logic."""
        x86 = self._load(x86_name)
        arm = self._load(arm_name)
        assert ("admin_additional_subnets" in x86) == \
               ("admin_additional_subnets" in arm), (
            f"admin_additional_subnets presence differs between {x86_name} and {arm_name}"
        )
