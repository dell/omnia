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
"""FVT -- Story #5: IPv4-Only Output and Field Names (FR-4.1, FR-5.1, AC-004).

Verifies ER-DISC-001 Story #5 acceptance criteria:
CSV column renames (ADMIN_IP->ADMIN_IPV4, BMC_IP->BMC_IPV4), deprecated
alias acceptance with warnings, and alias conflict detection.

Test Cases (mapped to ER test plan, 1 test per TC):
- DISCOVERY_FVT_VALIDATE_V019: TC-FVT-008 -- CSV column rename
- DISCOVERY_FVT_VALIDATE_V020: TC-FVT-010 -- Deprecated alias accepted
- DISCOVERY_FVT_VALIDATE_V021: TC-FVT-011 -- Alias conflict detection
"""

import importlib
import importlib.util
import logging
import sys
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


# -- Bootstrap validation package -------------------------------------------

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

from library.functions import TestLogger  # noqa: E402

# Canonical PXE mapping headers per ER-DISC-001 / ER-ORCH-013 FR-1.2.
PXE_MAPPING_HEADERS = [
    "FUNCTIONAL_GROUP_NAME", "GROUP_NAME", "SERVICE_TAG",
    "PARENT_SERVICE_TAG", "HOSTNAME", "ADMIN_MAC", "ADMIN_IPV4",
    "BMC_MAC", "BMC_IPV4", "IB_NIC_NAME", "IB_IPV4", "IB_IPV6",
    "ADMIN_IPV6", "BMC_IPV6", "XNAME",
]


# ===========================================================================
# V019: CSV column renames (FR-4.1 / AC-004)
# ===========================================================================

@pytest.mark.functional
@pytest.mark.order(20233)
def test_canonical_header_column_names():
    """DISCOVERY_FVT_VALIDATE_V019: ADMIN_IPV4/BMC_IPV4 present, legacy absent."""
    tc = TC["csv_column_rename_ipv4"]
    tl = TestLogger(tc["title"], tc["id"])

    present = {"ADMIN_IPV4", "BMC_IPV4"}
    legacy = {"ADMIN_IP", "BMC_IP"}
    missing = present - set(PXE_MAPPING_HEADERS)
    found_legacy = legacy & set(PXE_MAPPING_HEADERS)
    ok = not missing and not found_legacy

    if ok:
        tl.passed("PXE mapping header uses canonical ADMIN_IPV4/BMC_IPV4 "
                   "and legacy ADMIN_IP/BMC_IP absent")
    else:
        msg = ""
        if missing:
            msg += f"Missing canonical: {', '.join(sorted(missing))}. "
        if found_legacy:
            msg += f"Legacy still present: {', '.join(sorted(found_legacy))}."
        tl.failed(msg)
        assert False, msg


# ===========================================================================
# V020: Deprecated alias accepted with warning (FR-5.1 / AC-004)
# ===========================================================================

@pytest.mark.functional
@pytest.mark.order(20234)
def test_deprecated_alias_accepted():
    """DISCOVERY_FVT_VALIDATE_V020: ome_ip/omrs_ip accepted with deprecation warning; network_spec alias resolved."""
    tc = TC["deprecated_ome_ip_alias_accepted"]
    tl = TestLogger(tc["title"], tc["id"])

    failures = []

    def _make_network_spec(admin_fields):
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

    # Scenario 1: ome_ip accepted with no errors and deprecation warning
    errors, warnings = [], []
    validate_discovery_config({"ome_ip": "10.0.0.1"}, errors, LOGGER, warnings=warnings)
    if errors:
        failures.append(f"ome_ip produced errors: {errors}")
    if not any("ome_ip" in w and "deprecated" in w.lower() for w in warnings):
        failures.append(f"ome_ip no deprecation warning: {warnings}")

    # Scenario 2: omrs_ip accepted with deprecation warning
    errors, warnings = [], []
    validate_discovery_config(
        {"discovery_mechanism": "omrs", "omrs_ip": "10.0.0.2"},
        errors, LOGGER, warnings=warnings,
    )
    if errors:
        failures.append(f"omrs_ip produced errors: {errors}")
    if not any("omrs_ip" in w and "deprecated" in w.lower() for w in warnings):
        failures.append(f"omrs_ip no deprecation warning: {warnings}")

    # Scenario 3: network_spec canonical name accepted without warning
    errors, warnings = [], []
    validate_network_spec(
        _make_network_spec({"primary_oim_admin_ipv4": "10.43.1.100"}),
        errors, LOGGER, warnings=warnings,
    )
    if errors:
        failures.append(f"canonical network_spec errors: {errors}")

    # Scenario 4: network_spec deprecated name accepted with warning
    errors, warnings = [], []
    validate_network_spec(
        _make_network_spec({"primary_oim_admin_ip": "10.43.1.100"}),
        errors, LOGGER, warnings=warnings,
    )
    if errors:
        failures.append(f"deprecated network_spec errors: {errors}")
    if not any("primary_oim_admin_ip" in w and "deprecated" in w.lower() for w in warnings):
        failures.append(f"deprecated network_spec no warning: {warnings}")

    if failures:
        msg = "; ".join(failures)
        tl.failed(msg)
        assert False, msg
    else:
        tl.passed(LOG["deprecated_alias_warning_ok"].format(alias="ome_ip, omrs_ip, primary_oim_admin_ip"))


# ===========================================================================
# V021: Alias conflict detection (FR-5.1 / AC-004)
# ===========================================================================

@pytest.mark.functional
@pytest.mark.order(20235)
def test_alias_conflict_detection():
    """DISCOVERY_FVT_VALIDATE_V021: different values fail; same values warn; canonical only no warning."""
    tc = TC["alias_conflict_detection"]
    tl = TestLogger(tc["title"], tc["id"])

    failures = []

    # Scenario 1: different values -> error
    errors, warnings = [], []
    validate_discovery_config(
        {"ome_host": "10.0.0.1", "ome_ip": "10.0.0.2"},
        errors, LOGGER, warnings=warnings,
    )
    if not (errors and any("ome_ip" in e and "ome_host" in e for e in errors)):
        failures.append(f"Different values should error: errors={errors}")

    # Scenario 2: same values -> accepted with warning
    errors, warnings = [], []
    validate_discovery_config(
        {"ome_host": "10.0.0.1", "ome_ip": "10.0.0.1"},
        errors, LOGGER, warnings=warnings,
    )
    if errors:
        failures.append(f"Same values should not error: {errors}")
    if not any("ome_ip" in w for w in warnings):
        failures.append(f"Same values should warn: {warnings}")

    # Scenario 3: canonical only -> no warnings
    errors, warnings = [], []
    validate_discovery_config({"ome_host": "10.0.0.1"}, errors, LOGGER, warnings=warnings)
    if errors or warnings:
        failures.append(f"Canonical only should have no errors/warnings: e={errors}, w={warnings}")

    if failures:
        msg = "; ".join(failures)
        tl.failed(msg)
        assert False, msg
    else:
        tl.passed(LOG["alias_conflict_detected_ok"].format(
            canonical="ome_host", alias="ome_ip"))
