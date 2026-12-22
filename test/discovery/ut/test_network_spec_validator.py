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
"""Unit tests for network_spec_validator (L2 semantic validation).

Covers FR-2.1: admin_addr_mode, ipv6_subnet, ipv6_netmask_bits,
primary_oim_admin_ipv6 cross-field rules aligned with ER-ORCH-013.
"""

# pylint: disable=missing-function-docstring,redefined-outer-name

import importlib
import logging
import sys
import types
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]
VALIDATION_ROOT = (
    REPO_ROOT
    / "src/discovery/plugins/module_utils/discovery_validation"
)
LOGGER = logging.getLogger(__name__)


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

    msgs_spec = importlib.util.spec_from_file_location(
        f"{pkg_name}.messages.discovery_messages",
        VALIDATION_ROOT / "messages" / "discovery_messages.py",
    )
    msgs_mod = importlib.util.module_from_spec(msgs_spec)
    msgs_mod.__package__ = f"{pkg_name}.messages"
    sys.modules[f"{pkg_name}.messages.discovery_messages"] = msgs_mod
    msgs_spec.loader.exec_module(msgs_mod)

    val_spec = importlib.util.spec_from_file_location(
        f"{pkg_name}.validators.network_spec_validator",
        VALIDATION_ROOT / "validators" / "network_spec_validator.py",
    )
    val_mod = importlib.util.module_from_spec(val_spec)
    val_mod.__package__ = f"{pkg_name}.validators"
    sys.modules[f"{pkg_name}.validators.network_spec_validator"] = val_mod
    val_spec.loader.exec_module(val_mod)


_bootstrap_validation_package()

from discovery_validation.validators.network_spec_validator import (  # noqa: E402
    validate,
    validate_mechanism_modes,
)


def _make_network_spec(admin_overrides=None):
    """Build a minimal network_spec dict with optional admin overrides."""
    admin = {
        "oim_nic_name": "eno1",
        "subnet": "172.16.107.0",
        "netmask_bits": "24",
        "primary_oim_admin_ip": "172.16.107.254",
        "primary_oim_bmc_ip": "",
        "router": "172.16.107.254",
        "dynamic_range": "172.16.107.201-172.16.107.250",
        "dns": [],
        "ntp_servers": [],
        "additional_subnets": [],
    }
    if admin_overrides:
        admin.update(admin_overrides)
    return {"Networks": [{"admin_network": admin}]}


# ─── IPv4-only mode (default) passes without IPv6 fields ─────────────────────


def test_ipv4_only_no_ipv6_fields_passes():
    errors = []
    validate(_make_network_spec(), errors, LOGGER)
    assert not errors


def test_ipv4_only_explicit_mode_passes():
    errors = []
    validate(_make_network_spec({"admin_addr_mode": "ipv4-only"}), errors, LOGGER)
    assert not errors


# ─── dual-stack valid configuration ──────────────────────────────────────────


def test_dual_stack_valid_passes():
    errors = []
    validate(
        _make_network_spec({
            "admin_addr_mode": "dual-stack",
            "ipv6_subnet": "fd00::",
            "ipv6_netmask_bits": "64",
            "primary_oim_admin_ipv6": "fd00::150",
        }),
        errors, LOGGER,
    )
    assert not errors


def test_dual_stack_global_unicast_passes():
    errors = []
    validate(
        _make_network_spec({
            "admin_addr_mode": "dual-stack",
            "ipv6_subnet": "2600:1f18::",
            "ipv6_netmask_bits": "64",
            "primary_oim_admin_ipv6": "2600:1f18::150",
        }),
        errors, LOGGER,
    )
    assert not errors


def test_dual_stack_prefix_120_passes():
    errors = []
    validate(
        _make_network_spec({
            "admin_addr_mode": "dual-stack",
            "ipv6_subnet": "fd00::",
            "ipv6_netmask_bits": "120",
            "primary_oim_admin_ipv6": "fd00::a0",
        }),
        errors, LOGGER,
    )
    assert not errors


# ─── dual-stack missing fields ───────────────────────────────────────────────


def test_dual_stack_missing_ipv6_subnet_fails():
    errors = []
    validate(
        _make_network_spec({
            "admin_addr_mode": "dual-stack",
            "ipv6_netmask_bits": "64",
            "primary_oim_admin_ipv6": "fd00::150",
        }),
        errors, LOGGER,
    )
    assert errors
    assert any("ipv6_subnet" in e and "required" in e.lower() for e in errors)


def test_dual_stack_missing_netmask_bits_fails():
    errors = []
    validate(
        _make_network_spec({
            "admin_addr_mode": "dual-stack",
            "ipv6_subnet": "fd00::",
            "primary_oim_admin_ipv6": "fd00::150",
        }),
        errors, LOGGER,
    )
    assert errors
    assert any("ipv6_netmask_bits" in e and "required" in e.lower() for e in errors)


def test_dual_stack_missing_oim_ipv6_fails():
    errors = []
    validate(
        _make_network_spec({
            "admin_addr_mode": "dual-stack",
            "ipv6_subnet": "fd00::",
            "ipv6_netmask_bits": "64",
        }),
        errors, LOGGER,
    )
    assert errors
    assert any("primary_oim_admin_ipv6" in e and "required" in e.lower() for e in errors)


def test_dual_stack_all_ipv6_fields_missing_fails():
    errors = []
    validate(
        _make_network_spec({"admin_addr_mode": "dual-stack"}),
        errors, LOGGER,
    )
    assert len(errors) == 3


# ─── IPv6 fields without dual-stack rejected ─────────────────────────────────


def test_ipv6_subnet_without_dual_stack_rejected():
    errors = []
    validate(
        _make_network_spec({"ipv6_subnet": "fd00::"}),
        errors, LOGGER,
    )
    assert errors
    assert any("ipv4-only" in e for e in errors)


def test_ipv6_netmask_without_dual_stack_rejected():
    errors = []
    validate(
        _make_network_spec({"ipv6_netmask_bits": "64"}),
        errors, LOGGER,
    )
    assert errors
    assert any("ipv4-only" in e for e in errors)


def test_oim_ipv6_without_dual_stack_rejected():
    errors = []
    validate(
        _make_network_spec({"primary_oim_admin_ipv6": "fd00::150"}),
        errors, LOGGER,
    )
    assert errors
    assert any("ipv4-only" in e for e in errors)


def test_all_ipv6_fields_without_dual_stack_rejected():
    errors = []
    validate(
        _make_network_spec({
            "ipv6_subnet": "fd00::",
            "ipv6_netmask_bits": "64",
            "primary_oim_admin_ipv6": "fd00::150",
        }),
        errors, LOGGER,
    )
    assert len(errors) == 3


# ─── OIM IPv6 outside prefix rejected ────────────────────────────────────────


def test_oim_ipv6_outside_prefix_rejected():
    errors = []
    validate(
        _make_network_spec({
            "admin_addr_mode": "dual-stack",
            "ipv6_subnet": "fd00::",
            "ipv6_netmask_bits": "64",
            "primary_oim_admin_ipv6": "fd01::150",
        }),
        errors, LOGGER,
    )
    assert errors
    assert any("not within" in e.lower() for e in errors)


# ─── Edge cases ──────────────────────────────────────────────────────────────


def test_none_values_treated_as_empty():
    errors = []
    validate(
        _make_network_spec({
            "ipv6_subnet": None,
            "ipv6_netmask_bits": None,
            "primary_oim_admin_ipv6": None,
        }),
        errors, LOGGER,
    )
    assert not errors


def test_non_dict_config_data_no_crash():
    errors = []
    validate("not a dict", errors, LOGGER)
    assert not errors


def test_missing_networks_key_no_crash():
    errors = []
    validate({"other_key": "value"}, errors, LOGGER)
    assert not errors


# ─── Mechanism vs addressing-mode rules ──────────────────────────────────────


def _spec_with_modes(admin_mode=None, ib_mode=None):
    admin = {"admin_addr_mode": admin_mode} if admin_mode else {}
    ib = {"ib_addr_mode": ib_mode} if ib_mode else {}
    return {"Networks": [{"admin_network": admin}, {"ib_network": ib}]}


def _modes(spec, mechanism):
    errors, warnings = [], []
    validate_mechanism_modes(spec, mechanism, errors, LOGGER, warnings=warnings)
    return errors, warnings


def test_mechanism_and_addressing_mode_rules():
    """Only idrac accepts admin dual-stack; an IB IPv6 mode needs a dual-stack admin."""
    for mechanism in ("ome", "omrs"):
        errors, _ = _modes(_spec_with_modes("dual-stack"), mechanism)
        assert len(errors) == 1
        assert f"discovery_mechanism is '{mechanism}'" in errors[0]
        assert "use discovery_mechanism 'idrac'" in errors[0]
    for mechanism in ("ome", "omrs", "idrac"):
        for admin_mode in (None, "ipv4-only"):
            assert _modes(_spec_with_modes(admin_mode), mechanism) == ([], [])
    for ib_mode in ("ipv4-only", "dual-stack", "ipv6-only"):
        assert _modes(_spec_with_modes("dual-stack", ib_mode), "idrac") == ([], [])

    for mechanism in ("ome", "omrs", "idrac"):
        for ib_mode in ("dual-stack", "ipv6-only"):
            errors, warnings = _modes(_spec_with_modes("ipv4-only", ib_mode), mechanism)
            assert not errors
            assert len(warnings) == 1
            assert f"ib_addr_mode '{ib_mode}' requires admin_addr_mode 'dual-stack'" in warnings[0]
            assert "IB_IPV6 will be empty" in warnings[0]
    # an absent admin mode counts as ipv4-only; a non-dict spec is ignored
    assert len(_modes(_spec_with_modes(None, "dual-stack"), "idrac")[1]) == 1
    assert _modes(None, "ome") == ([], [])


# ─── IB network IPv6 rules (same as Orchestrator) ────────────────────────────


def _ib_errors(**ib):
    errors = []
    validate({"Networks": [{"ib_network": ib}]}, errors, LOGGER)
    return errors


_IB_V6 = {"ipv6_subnet": "fd00:1b::", "ipv6_netmask_bits": "64"}


def test_ib_ipv6_fields():
    """IB IPv6 fields follow the same rules as Orchestrator."""
    valid = [
        {"ib_addr_mode": "dual-stack", **_IB_V6},
        {"ib_addr_mode": "ipv6-only", **_IB_V6},
        {},
        {"ib_addr_mode": "ipv4-only"},
        {"ib_addr_mode": "ipv4-only", **_IB_V6},      # ignored in ipv4-only
        dict(_IB_V6),                                 # no mode: ignored
        {"ipv6_subnet": None, "ipv6_netmask_bits": None},
        # Orchestrator accepts any prefix length for ib_network; Discovery must too
        {"ib_addr_mode": "dual-stack", "ipv6_subnet": "fd00:1b::", "ipv6_netmask_bits": "48"},
    ]
    for ib in valid:
        assert not _ib_errors(**ib), ib

    for mode in ("dual-stack", "ipv6-only"):
        errors = _ib_errors(ib_addr_mode=mode)
        assert len(errors) == 1
        assert f"required when ib_addr_mode is '{mode}'" in errors[0]
    cases = [
        ({"ipv6_subnet": "fd00:1b::"}, "ipv6_netmask_bits is required when ipv6_subnet is set"),
        ({"ipv6_netmask_bits": "64"}, "ipv6_subnet is required when ipv6_netmask_bits is set"),
        ({"ipv6_subnet": "192.168.0.0", "ipv6_netmask_bits": "24"}, "not a valid IPv6 network"),
    ]
    for ib, text in cases:
        errors = _ib_errors(**ib)
        assert len(errors) == 1, ib
        assert text in errors[0]
