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


@pytest.mark.parametrize("mechanism", ["ome", "omrs"])
def test_console_mechanisms_reject_admin_dual_stack(mechanism):
    errors, _ = _modes(_spec_with_modes("dual-stack"), mechanism)
    assert len(errors) == 1
    assert f"discovery_mechanism is '{mechanism}'" in errors[0]
    assert "use discovery_mechanism 'idrac'" in errors[0]


@pytest.mark.parametrize("admin_mode", [None, "ipv4-only"])
@pytest.mark.parametrize("mechanism", ["ome", "omrs", "idrac"])
def test_ipv4_only_admin_mode_is_valid_for_every_mechanism(mechanism, admin_mode):
    errors, warnings = _modes(_spec_with_modes(admin_mode), mechanism)
    assert not errors
    assert not warnings


def test_idrac_accepts_admin_dual_stack_with_any_ib_mode():
    for ib_mode in ("ipv4-only", "dual-stack", "ipv6-only"):
        errors, warnings = _modes(_spec_with_modes("dual-stack", ib_mode), "idrac")
        assert not errors
        assert not warnings


@pytest.mark.parametrize("ib_mode", ["dual-stack", "ipv6-only"])
@pytest.mark.parametrize("mechanism", ["ome", "omrs", "idrac"])
def test_ib_ipv6_without_admin_dual_stack_warns(mechanism, ib_mode):
    errors, warnings = _modes(_spec_with_modes("ipv4-only", ib_mode), mechanism)
    assert not errors
    assert len(warnings) == 1
    assert f"ib_addr_mode '{ib_mode}' requires admin_addr_mode 'dual-stack'" in warnings[0]
    assert "IB_IPV6 will be empty" in warnings[0]


def test_absent_admin_mode_counts_as_ipv4_only_for_the_ib_rule():
    _, warnings = _modes(_spec_with_modes(None, "dual-stack"), "idrac")
    assert len(warnings) == 1


def test_mode_rules_ignore_a_non_dict_spec():
    errors, warnings = _modes(None, "ome")
    assert not errors and not warnings


# ─── IB network IPv6 rules (same as Orchestrator) ────────────────────────────


def _ib_errors(**ib):
    errors = []
    validate({"Networks": [{"ib_network": ib}]}, errors, LOGGER)
    return errors


_IB_V6 = {"ipv6_subnet": "fd00:1b::", "ipv6_netmask_bits": "64"}


@pytest.mark.parametrize("mode", ["dual-stack", "ipv6-only"])
def test_ib_ipv6_fields_valid_for_a_mode_that_needs_them(mode):
    assert not _ib_errors(ib_addr_mode=mode, **_IB_V6)


@pytest.mark.parametrize("mode", ["dual-stack", "ipv6-only"])
def test_ib_ipv6_fields_required_for_dual_stack_and_ipv6_only(mode):
    errors = _ib_errors(ib_addr_mode=mode)
    assert len(errors) == 1
    assert f"required when ib_addr_mode is '{mode}'" in errors[0]


def test_ib_ipv6_subnet_without_netmask_is_an_error():
    errors = _ib_errors(ipv6_subnet="fd00:1b::")
    assert len(errors) == 1
    assert "ipv6_netmask_bits is required when ipv6_subnet is set" in errors[0]


def test_ib_ipv6_netmask_without_subnet_is_an_error():
    errors = _ib_errors(ipv6_netmask_bits="64")
    assert len(errors) == 1
    assert "ipv6_subnet is required when ipv6_netmask_bits is set" in errors[0]


def test_ib_ipv6_subnet_must_be_an_ipv6_network():
    errors = _ib_errors(ipv6_subnet="192.168.0.0", ipv6_netmask_bits="24")
    assert len(errors) == 1
    assert "not a valid IPv6 network" in errors[0]


@pytest.mark.parametrize("ib", [
    {},
    {"ib_addr_mode": "ipv4-only"},
    {"ib_addr_mode": "ipv4-only", **_IB_V6},     # ignored in ipv4-only
    dict(_IB_V6),                                # no mode: ignored
    {"ipv6_subnet": None, "ipv6_netmask_bits": None},
])
def test_ib_ipv6_fields_are_optional_when_the_mode_is_ipv4_only_or_absent(ib):
    assert not _ib_errors(**ib)


def test_ib_prefix_length_is_not_limited_to_64_to_120():
    # Orchestrator accepts any IPv6 prefix length for ib_network; Discovery
    # must not reject a file Orchestrator accepts.
    assert not _ib_errors(ib_addr_mode="dual-stack", ipv6_subnet="fd00:1b::",
                          ipv6_netmask_bits="48")


# ─── Admin-network names (same as Orchestrator, ER-ORCH-013 FR-10.1) ─────────

import copy  # noqa: E402
import json  # noqa: E402

import jsonschema  # noqa: E402
import yaml  # noqa: E402

SRC_DIR = REPO_ROOT / "src"
DISCOVERY_SCHEMA = json.loads(
    (VALIDATION_ROOT / "schema" / "network_spec.json").read_text("utf-8")
)

_NEW_ADMIN = {
    "oim_nic_name": "eno1",
    "ipv4_subnet": "172.16.107.0",
    "ipv4_netmask_bits": "24",
    "primary_oim_admin_ipv4": "172.16.107.254",
    "primary_oim_bmc_ipv4": "",
    "ipv4_router": "172.16.107.254",
    "ipv4_dynamic_range": "172.16.107.201-172.16.107.250",
}
_OLD_ADMIN = {
    "oim_nic_name": "eno1",
    "subnet": "172.16.107.0",
    "netmask_bits": "24",
    "primary_oim_admin_ip": "172.16.107.254",
    "primary_oim_bmc_ip": "",
    "router": "172.16.107.254",
    "dynamic_range": "172.16.107.201-172.16.107.250",
}
_NEW_TO_OLD = {
    "ipv4_subnet": "subnet",
    "ipv4_netmask_bits": "netmask_bits",
    "primary_oim_admin_ipv4": "primary_oim_admin_ip",
    "primary_oim_bmc_ipv4": "primary_oim_bmc_ip",
    "ipv4_router": "router",
    "ipv4_dynamic_range": "dynamic_range",
}


def _l1_error(spec):
    try:
        jsonschema.validate(spec, DISCOVERY_SCHEMA)
    except jsonschema.ValidationError as exc:
        return exc.message
    return ""


def _l2(spec):
    errors, warnings = [], []
    validate(spec, errors, LOGGER, warnings=warnings)
    return errors, warnings


def _spec(admin):
    return {"Networks": [{"admin_network": copy.deepcopy(admin)}]}


def test_the_orchestrator_sample_is_valid_for_discovery():
    """AC-002: a network_spec.yml valid for Orchestrator is valid for Discovery."""
    data = yaml.safe_load((SRC_DIR / "orchestrator" / "input" / "network_spec.yml").read_text("utf-8"))
    assert _l1_error(data) == ""
    errors, warnings = _l2(data)
    assert not errors
    assert not warnings


def test_the_discovery_sample_uses_the_canonical_names():
    data = yaml.safe_load((SRC_DIR / "discovery" / "input" / "network_spec.yml").read_text("utf-8"))
    admin = data["Networks"][0]["admin_network"]
    assert _l1_error(data) == ""
    assert set(_NEW_TO_OLD) <= set(admin)
    assert not set(_NEW_TO_OLD.values()) & set(admin)
    assert _l2(data) == ([], [])


def test_canonical_admin_names_pass_without_warnings():
    assert _l1_error(_spec(_NEW_ADMIN)) == ""
    assert _l2(_spec(_NEW_ADMIN)) == ([], [])


def test_old_admin_names_are_accepted_with_a_warning_for_each_field():
    spec = _spec(_OLD_ADMIN)
    assert _l1_error(spec) == ""
    errors, warnings = _l2(spec)
    assert not errors
    assert len(warnings) == len(_NEW_TO_OLD)
    for new, old in _NEW_TO_OLD.items():
        assert any(f"'{old}' is deprecated; use '{new}'" in w for w in warnings)


def test_old_names_are_promoted_to_the_canonical_names():
    spec = _spec(_OLD_ADMIN)
    _l2(spec)
    admin = spec["Networks"][0]["admin_network"]
    assert admin["ipv4_subnet"] == "172.16.107.0"
    assert admin["ipv4_router"] == "172.16.107.254"


@pytest.mark.parametrize("new", [n for n in _NEW_TO_OLD if n != "primary_oim_bmc_ipv4"])
def test_old_and_new_name_with_different_values_fail(new):
    admin = copy.deepcopy(_NEW_ADMIN)
    old = _NEW_TO_OLD[new]
    other = {
        "ipv4_subnet": "10.1.0.0", "ipv4_netmask_bits": "16",
        "primary_oim_admin_ipv4": "10.1.0.1", "ipv4_router": "10.1.0.2",
        "ipv4_dynamic_range": "10.1.0.10-10.1.0.20",
    }[new]
    admin[old] = other
    errors, _ = _l2(_spec(admin))
    assert len(errors) == 1
    assert f"'{old}' and '{new}' are both set with different values" in errors[0]


def test_old_and_new_name_with_the_same_value_only_warn():
    admin = {**_NEW_ADMIN, "subnet": "172.16.107.0"}
    errors, warnings = _l2(_spec(admin))
    assert not errors
    assert len(warnings) == 1


@pytest.mark.parametrize("new", sorted(_NEW_TO_OLD))
def test_a_missing_admin_field_is_rejected_by_the_schema(new):
    admin = copy.deepcopy(_NEW_ADMIN)
    del admin[new]
    assert _l1_error(_spec(admin)) != ""


def test_additional_subnets_accept_the_new_entry_names():
    entry = {
        "ipv4_subnet": "172.17.0.0", "ipv4_netmask_bits": "24",
        "ipv4_router": "172.17.0.1", "ipv4_dynamic_range": "172.17.0.10-172.17.0.20",
    }
    spec = _spec({**_NEW_ADMIN, "additional_subnets": [entry]})
    assert _l1_error(spec) == ""
    assert _l2(spec) == ([], [])


def test_additional_subnets_accept_the_old_entry_names_with_a_warning():
    entry = {
        "subnet": "172.17.0.0", "netmask_bits": "24",
        "router": "172.17.0.1", "dynamic_range": "172.17.0.10-172.17.0.20",
    }
    spec = _spec({**_NEW_ADMIN, "additional_subnets": [entry]})
    assert _l1_error(spec) == ""
    errors, warnings = _l2(spec)
    assert not errors
    assert len(warnings) == 4
    assert any("additional_subnets[0].subnet" in w and "ipv4_subnet" in w for w in warnings)


def test_additional_subnet_entry_conflict_names_the_entry():
    entry = {
        "ipv4_subnet": "172.17.0.0", "subnet": "172.18.0.0",
        "ipv4_netmask_bits": "24", "ipv4_router": "172.17.0.1",
        "ipv4_dynamic_range": "172.17.0.10-172.17.0.20",
    }
    errors, _ = _l2(_spec({**_NEW_ADMIN, "additional_subnets": [entry]}))
    assert len(errors) == 1
    assert "additional_subnets[0].subnet" in errors[0]


def test_an_additional_subnet_without_a_subnet_name_is_rejected():
    entry = {"ipv4_netmask_bits": "24", "ipv4_router": "172.17.0.1",
             "ipv4_dynamic_range": "172.17.0.10-172.17.0.20"}
    assert _l1_error(_spec({**_NEW_ADMIN, "additional_subnets": [entry]})) != ""


# ─── The roles read the canonical name first, then the old one ──────────────


def _admin_subnet_expression(role):
    path = SRC_DIR / "discovery" / "roles" / role / "tasks" / "generate_pxe_mapping.yml"
    tasks = yaml.safe_load(path.read_text("utf-8"))
    task = next(t for t in tasks if "admin_subnet" in t.get("ansible.builtin.set_fact", {}))
    return task["ansible.builtin.set_fact"]["admin_subnet"]


@pytest.mark.parametrize("role", ["ome_discovery", "magellan_discovery"])
@pytest.mark.parametrize(("admin", "expected"), [
    ({"ipv4_subnet": "172.16.107.0"}, "172.16.107.0"),
    ({"subnet": "172.16.0.0"}, "172.16.0.0"),
    ({}, ""),
])
def test_roles_read_ipv4_subnet_with_a_legacy_fallback(role, admin, expected):
    import jinja2
    expression = _admin_subnet_expression(role)
    rendered = jinja2.Environment().from_string(expression).render(_admin_cfg=admin)
    assert rendered.strip() == expected


# ─── addressing-mode values ──────────────────────────────────────────────────
# The L1 schema check does not look inside Networks[], so the L2 validator is
# what rejects a mistyped mode instead of silently treating it as ipv4-only.


def _mode_errors(admin_mode=None, ib_mode=None, **admin_extra):
    admin = {**admin_extra}
    ib = {}
    if admin_mode is not None:
        admin["admin_addr_mode"] = admin_mode
    if ib_mode is not None:
        ib["ib_addr_mode"] = ib_mode
    errors = []
    validate({"Networks": [{"admin_network": admin}, {"ib_network": ib}]}, errors, LOGGER)
    return errors


@pytest.mark.parametrize("mode", [None, "", "ipv4-only", "dual-stack", " dual-stack "])
def test_valid_admin_addr_modes_are_accepted(mode):
    extra = {}
    if mode and mode.strip() == "dual-stack":
        extra = {"ipv6_subnet": "fd00:10:43:2::", "ipv6_netmask_bits": "64",
                 "primary_oim_admin_ipv6": "fd00:10:43:2::100"}
    assert _mode_errors(admin_mode=mode, **extra) == []


@pytest.mark.parametrize("mode", ["dual_stack", "dualstack", "ip4-only", "ipv4_only", "DUAL-STACK", "yes", 5])
def test_a_mistyped_admin_addr_mode_is_rejected(mode):
    errors = _mode_errors(admin_mode=mode)
    assert len(errors) == 1
    assert f"admin_addr_mode '{mode}' is not valid" in errors[0]
    assert "ipv4-only, dual-stack" in errors[0]


def test_ipv6_only_is_rejected_for_the_admin_network():
    errors = _mode_errors(admin_mode="ipv6-only")
    assert len(errors) == 1
    assert "'ipv6-only' is not supported for the admin network" in errors[0]


def test_an_invalid_admin_mode_does_not_add_a_second_ipv6_field_error():
    errors = _mode_errors(admin_mode="dual_stack", ipv6_subnet="fd00:10:43:2::")
    assert len(errors) == 1


@pytest.mark.parametrize("mode", [None, "", "ipv4-only", "dual-stack", "ipv6-only"])
def test_valid_ib_addr_modes_are_accepted(mode):
    ib = {}
    if mode in ("dual-stack", "ipv6-only"):
        ib = {"ipv6_subnet": "fd00:1b::", "ipv6_netmask_bits": "64"}
    errors = []
    config = {"ib_addr_mode": mode, **ib} if mode is not None else dict(ib)
    validate({"Networks": [{"ib_network": config}]}, errors, LOGGER)
    assert errors == []


@pytest.mark.parametrize("mode", ["ip4-only", "ipv4only", "dual_stack", "ipv6_only", "IPV4-ONLY"])
def test_a_mistyped_ib_addr_mode_is_rejected(mode):
    errors = _mode_errors(ib_mode=mode)
    assert len(errors) == 1
    assert f"ib_addr_mode '{mode}' is not valid" in errors[0]
    assert "ipv4-only, dual-stack, ipv6-only" in errors[0]


def test_both_mistyped_modes_are_reported_together():
    errors = _mode_errors(admin_mode="dual_stack", ib_mode="ip4-only")
    assert len(errors) == 2
