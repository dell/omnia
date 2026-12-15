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
