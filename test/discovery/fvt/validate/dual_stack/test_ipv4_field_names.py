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
"""FVT — Story #5: IPv4-Only Output and Field Names (FR-4.1, FR-5.1, AC-004).

Verifies ER-DISC-001 Story #5 acceptance criteria:
CSV column renames (ADMIN_IP->ADMIN_IPV4, BMC_IP->BMC_IPV4), deprecated
alias acceptance with warnings, and alias conflict detection.

Test case IDs:
- DISCOVERY_FVT_VALIDATE_V019: TC-FVT-008 -- CSV column rename
- DISCOVERY_FVT_VALIDATE_V020: TC-FVT-008 -- Deprecated alias accepted
- DISCOVERY_FVT_VALIDATE_V021: TC-FVT-008 -- Alias conflict detection
- DISCOVERY_FVT_VALIDATE_V022: TC-FVT-008 -- Network spec alias
"""

import csv
import importlib
import importlib.util
import io
import logging
import sys
import tempfile
import types
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[5]
SRC_DIR = REPO_ROOT / "src" / "discovery"
VALIDATION_ROOT = SRC_DIR / "plugins" / "module_utils" / "discovery_validation"
sys.path.insert(0, str(REPO_ROOT / "test" / "discovery"))

from library.vars.test_case_vars import TEST_CASES as TC  # noqa: E402
from library.messages.discovery_msgs import TEST_LOG_MSGS as LOG  # noqa: E402

LOGGER = logging.getLogger(__name__)


# ── Bootstrap validation package ─────────────────────────────────────────────

def _bootstrap_validation_package():
    """Register the discovery_validation package tree in sys.modules."""
    pkg_name = "discovery_validation"
    if pkg_name in sys.modules:
        return
    root_pkg = types.ModuleType(pkg_name)
    root_pkg.__path__ = [str(VALIDATION_ROOT)]
    root_pkg.__package__ = pkg_name
    sys.modules[pkg_name] = root_pkg
    for sub in ("core", "messages", "validators"):
        sub_path = VALIDATION_ROOT / sub
        sub_full = f"{pkg_name}.{sub}"
        sub_pkg = types.ModuleType(sub_full)
        sub_pkg.__path__ = [str(sub_path)]
        sub_pkg.__package__ = sub_full
        sys.modules[sub_full] = sub_pkg
        setattr(root_pkg, sub, sub_pkg)
    for mod_name, mod_path in [
        ("messages.discovery_messages", "messages/discovery_messages.py"),
        ("core.validation_engine", "core/validation_engine.py"),
        ("validators.discovery_config_validator", "validators/discovery_config_validator.py"),
        ("validators.network_spec_validator", "validators/network_spec_validator.py"),
    ]:
        full = f"{pkg_name}.{mod_name}"
        spec = importlib.util.spec_from_file_location(full, VALIDATION_ROOT / mod_path)
        mod = importlib.util.module_from_spec(spec)
        mod.__package__ = f"{pkg_name}.{mod_name.rsplit('.', 1)[0]}"
        sys.modules[full] = mod
        spec.loader.exec_module(mod)


_bootstrap_validation_package()

from discovery_validation.validators.discovery_config_validator import (  # noqa: E402
    validate as validate_discovery_config,
)
from discovery_validation.validators.network_spec_validator import (  # noqa: E402
    validate as validate_network_spec,
)

# Load flow module standalone
_flow_spec = importlib.util.spec_from_file_location(
    "discovery_validation_flow_fvt",
    VALIDATION_ROOT / "discovery_validation_flow.py",
)
flow = importlib.util.module_from_spec(_flow_spec)
_flow_spec.loader.exec_module(flow)

# Load PXE mapping module to get the header
_pxe_spec = importlib.util.spec_from_file_location(
    "generate_pxe_mapping_fvt",
    SRC_DIR / "plugins" / "modules" / "generate_pxe_mapping.py",
)
pxe = importlib.util.module_from_spec(_pxe_spec)
_pxe_spec.loader.exec_module(pxe)


class TestLogger:
    """Minimal FVT logger for structured output."""

    def __init__(self, title, tc_id):
        self.title = title
        self.tc_id = tc_id

    def log_result(self, success, msg):
        status = "PASS" if success else "FAIL"
        LOGGER.info("[%s] %s | %s — %s", self.tc_id, status, self.title, msg)


# ===========================================================================
# V019: CSV column renames (FR-4.1 / AC-004)
# ===========================================================================

class TestCsvColumnRename:
    """TC-FVT-008: Verify PXE mapping uses ADMIN_IPV4/BMC_IPV4 column names."""

    tc = TC["csv_column_rename_ipv4"]

    def test_admin_ipv4_in_header(self):
        """ADMIN_IPV4 must be in the PXE mapping header."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        ok = "ADMIN_IPV4" in pxe.PXE_MAPPING_HEADERS
        tl.log_result(ok, LOG["csv_column_admin_ipv4_ok"])
        assert ok, "ADMIN_IPV4 not in PXE_MAPPING_HEADERS"

    def test_bmc_ipv4_in_header(self):
        """BMC_IPV4 must be in the PXE mapping header."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        ok = "BMC_IPV4" in pxe.PXE_MAPPING_HEADERS
        tl.log_result(ok, LOG["csv_column_bmc_ipv4_ok"])
        assert ok, "BMC_IPV4 not in PXE_MAPPING_HEADERS"

    def test_legacy_admin_ip_absent(self):
        """Legacy ADMIN_IP must NOT appear in the header."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        ok = "ADMIN_IP" not in pxe.PXE_MAPPING_HEADERS
        tl.log_result(ok, LOG["csv_column_legacy_absent"].format(column="ADMIN_IP"))
        assert ok, "Legacy ADMIN_IP still in PXE_MAPPING_HEADERS"

    def test_legacy_bmc_ip_absent(self):
        """Legacy BMC_IP must NOT appear in the header."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        ok = "BMC_IP" not in pxe.PXE_MAPPING_HEADERS
        tl.log_result(ok, LOG["csv_column_legacy_absent"].format(column="BMC_IP"))
        assert ok, "Legacy BMC_IP still in PXE_MAPPING_HEADERS"


# ===========================================================================
# V020: Deprecated alias accepted with warning (FR-5.1 / AC-004)
# ===========================================================================

class TestDeprecatedAliasAccepted:
    """TC-FVT-008: Verify deprecated ome_ip accepted with deprecation warning."""

    tc = TC["deprecated_ome_ip_alias_accepted"]

    def test_ome_ip_accepted_no_errors(self):
        """Config with only ome_ip produces no errors."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        errors = []
        warnings = []
        validate_discovery_config({"ome_ip": "10.0.0.1"}, errors, LOGGER, warnings=warnings)
        ok = not errors
        tl.log_result(ok, LOG["deprecated_alias_warning_ok"].format(alias="ome_ip"))
        assert ok, f"Unexpected errors: {errors}"

    def test_ome_ip_produces_deprecation_warning(self):
        """Config with only ome_ip emits a deprecation warning."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        errors = []
        warnings = []
        validate_discovery_config({"ome_ip": "10.0.0.1"}, errors, LOGGER, warnings=warnings)
        ok = any("ome_ip" in w and "deprecated" in w.lower() for w in warnings)
        tl.log_result(ok, LOG["deprecated_alias_warning_ok"].format(alias="ome_ip"))
        assert ok, f"No deprecation warning found in: {warnings}"

    def test_omrs_ip_produces_deprecation_warning(self):
        """Config with only omrs_ip emits a deprecation warning."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        errors = []
        warnings = []
        validate_discovery_config(
            {"discovery_mechanism": "omrs", "omrs_ip": "10.0.0.2"},
            errors, LOGGER, warnings=warnings,
        )
        ok = not errors and any("omrs_ip" in w and "deprecated" in w.lower() for w in warnings)
        tl.log_result(ok, LOG["deprecated_alias_warning_ok"].format(alias="omrs_ip"))
        assert ok, f"Errors: {errors}, Warnings: {warnings}"

    def test_flow_deprecated_alias_accepted(self):
        """The validation flow also accepts the deprecated alias."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        errors, warnings = flow.validate_discovery_config({"ome_ip": "10.0.0.1"}, LOGGER)
        ok = not errors and any("ome_ip" in w for w in warnings)
        tl.log_result(ok, LOG["deprecated_alias_warning_ok"].format(alias="ome_ip"))
        assert ok, f"Errors: {errors}, Warnings: {warnings}"


# ===========================================================================
# V021: Alias conflict detection (FR-5.1 / AC-004)
# ===========================================================================

class TestAliasConflictDetection:
    """TC-FVT-008: Verify ome_host/ome_ip conflict detected when values differ."""

    tc = TC["alias_conflict_detection"]

    def test_different_values_fail(self):
        """ome_host and ome_ip with different values must fail."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        errors = []
        warnings = []
        validate_discovery_config(
            {"ome_host": "10.0.0.1", "ome_ip": "10.0.0.2"},
            errors, LOGGER, warnings=warnings,
        )
        ok = bool(errors) and any("ome_ip" in e and "ome_host" in e for e in errors)
        tl.log_result(ok, LOG["alias_conflict_detected_ok"].format(
            canonical="ome_host", alias="ome_ip"))
        assert ok, f"Expected conflict error, got: {errors}"

    def test_same_values_accepted_with_warning(self):
        """ome_host and ome_ip with same value accepted but warns."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        errors = []
        warnings = []
        validate_discovery_config(
            {"ome_host": "10.0.0.1", "ome_ip": "10.0.0.1"},
            errors, LOGGER, warnings=warnings,
        )
        ok = not errors and any("ome_ip" in w for w in warnings)
        tl.log_result(ok, LOG["deprecated_alias_warning_ok"].format(alias="ome_ip"))
        assert ok, f"Errors: {errors}, Warnings: {warnings}"

    def test_canonical_only_no_warning(self):
        """Using only the canonical name produces no warnings."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        errors = []
        warnings = []
        validate_discovery_config({"ome_host": "10.0.0.1"}, errors, LOGGER, warnings=warnings)
        ok = not errors and not warnings
        tl.log_result(ok, "Canonical name only — no warnings")
        assert ok, f"Unexpected errors/warnings: {errors}, {warnings}"


# ===========================================================================
# V022: Network spec alias resolution (FR-5.1 / AC-004)
# ===========================================================================

class TestNetworkSpecAlias:
    """TC-FVT-008: Verify primary_oim_admin_ipv4 alias from primary_oim_admin_ip."""

    tc = TC["network_spec_ipv4_alias"]

    @staticmethod
    def _make_network_spec(admin_fields):
        """Build a minimal network_spec with the given admin_network fields."""
        base = {
            "admin_addr_mode": "ipv4-only",
            "oim_nic_name": "eno8303",
            "subnet": "10.43.1.0",
            "netmask_bits": "24",
            "primary_oim_bmc_ip": "",
            "router": "10.43.1.1",
            "dynamic_range": "10.43.1.201-10.43.1.250",
            "dns": [],
            "ntp_servers": [],
            "additional_subnets": [],
        }
        base.update(admin_fields)
        return {"Networks": [{"admin_network": base}]}

    def test_canonical_name_accepted(self):
        """primary_oim_admin_ipv4 is accepted without warnings."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        spec = self._make_network_spec({"primary_oim_admin_ipv4": "10.43.1.100"})
        errors = []
        warnings = []
        validate_network_spec(spec, errors, LOGGER, warnings=warnings)
        ok = not errors and not any("primary_oim_admin_ip" in w for w in warnings)
        tl.log_result(ok, LOG["network_alias_resolved_ok"].format(
            alias="primary_oim_admin_ipv4", canonical="primary_oim_admin_ipv4"))
        assert ok, f"Errors: {errors}, Warnings: {warnings}"

    def test_deprecated_name_accepted_with_warning(self):
        """primary_oim_admin_ip is accepted with a deprecation warning."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        spec = self._make_network_spec({"primary_oim_admin_ip": "10.43.1.100"})
        errors = []
        warnings = []
        validate_network_spec(spec, errors, LOGGER, warnings=warnings)
        ok = not errors and any("primary_oim_admin_ip" in w and "deprecated" in w.lower() for w in warnings)
        tl.log_result(ok, LOG["network_alias_resolved_ok"].format(
            alias="primary_oim_admin_ip", canonical="primary_oim_admin_ipv4"))
        assert ok, f"Errors: {errors}, Warnings: {warnings}"

    def test_conflict_detected(self):
        """Both names with different values must fail."""
        tl = TestLogger(self.tc["title"], self.tc["id"])
        spec = self._make_network_spec({
            "primary_oim_admin_ipv4": "10.43.1.100",
            "primary_oim_admin_ip": "10.43.1.200",
        })
        errors = []
        warnings = []
        validate_network_spec(spec, errors, LOGGER, warnings=warnings)
        ok = bool(errors)
        tl.log_result(ok, LOG["alias_conflict_detected_ok"].format(
            canonical="primary_oim_admin_ipv4", alias="primary_oim_admin_ip"))
        assert ok, f"Expected conflict error, got: {errors}"
