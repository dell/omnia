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


def test_orchestrator_parity_samples_and_roles():
    """The samples match Orchestrator and the roles read the canonical subnet name."""
    orchestrator = yaml.safe_load((SRC_DIR / "orchestrator" / "input" / "network_spec.yml").read_text("utf-8"))
    assert _l1_error(orchestrator) == ""
    assert _l2(orchestrator) == ([], [])

    discovery = yaml.safe_load((SRC_DIR / "discovery" / "input" / "network_spec.yml").read_text("utf-8"))
    admin = discovery["Networks"][0]["admin_network"]
    assert _l1_error(discovery) == ""
    assert set(_NEW_TO_OLD) <= set(admin)
    assert not set(_NEW_TO_OLD.values()) & set(admin)
    assert _l2(discovery) == ([], [])

    import jinja2
    cases = [({"ipv4_subnet": "172.16.107.0"}, "172.16.107.0"), ({"subnet": "172.16.0.0"}, "172.16.0.0"), ({}, "")]
    for role in ("ome_discovery", "magellan_discovery"):
        path = SRC_DIR / "discovery" / "roles" / role / "tasks" / "generate_pxe_mapping.yml"
        tasks = yaml.safe_load(path.read_text("utf-8"))
        task = next(t for t in tasks if "admin_subnet" in t.get("ansible.builtin.set_fact", {}))
        expression = task["ansible.builtin.set_fact"]["admin_subnet"]
        for admin, expected in cases:
            rendered = jinja2.Environment().from_string(expression).render(_admin_cfg=admin)
            assert rendered.strip() == expected, (role, admin)


def test_admin_network_names_and_aliases():
    """Canonical names, deprecated aliases, conflicts and additional_subnets entries."""
    assert _l1_error(_spec(_NEW_ADMIN)) == ""
    assert _l2(_spec(_NEW_ADMIN)) == ([], [])

    old_spec = _spec(_OLD_ADMIN)
    assert _l1_error(old_spec) == ""
    errors, warnings = _l2(old_spec)
    assert not errors
    assert len(warnings) == len(_NEW_TO_OLD)
    for new, old in _NEW_TO_OLD.items():
        assert any(f"'{old}' is deprecated; use '{new}'" in w for w in warnings)
    admin = old_spec["Networks"][0]["admin_network"]
    assert admin["ipv4_subnet"] == "172.16.107.0"      # old names are promoted
    assert admin["ipv4_router"] == "172.16.107.254"

    different = {
        "ipv4_subnet": "10.1.0.0", "ipv4_netmask_bits": "16", "primary_oim_admin_ipv4": "10.1.0.1",
        "ipv4_router": "10.1.0.2", "ipv4_dynamic_range": "10.1.0.10-10.1.0.20",
    }
    for new, other in different.items():
        admin = {**_NEW_ADMIN, _NEW_TO_OLD[new]: other}
        errors, _ = _l2(_spec(admin))
        assert len(errors) == 1, new
        assert f"'{_NEW_TO_OLD[new]}' and '{new}' are both set with different values" in errors[0]
    errors, warnings = _l2(_spec({**_NEW_ADMIN, "subnet": "172.16.107.0"}))
    assert not errors and len(warnings) == 1       # same value: warning only
    for new in _NEW_TO_OLD:                        # a missing field is rejected by the schema
        admin = copy.deepcopy(_NEW_ADMIN)
        del admin[new]
        assert _l1_error(_spec(admin)) != "", new

    new_entry = {
        "ipv4_subnet": "172.17.0.0", "ipv4_netmask_bits": "24",
        "ipv4_router": "172.17.0.1", "ipv4_dynamic_range": "172.17.0.10-172.17.0.20",
    }
    spec = _spec({**_NEW_ADMIN, "additional_subnets": [new_entry]})
    assert _l1_error(spec) == ""
    assert _l2(spec) == ([], [])

    old_entry = {
        "subnet": "172.17.0.0", "netmask_bits": "24",
        "router": "172.17.0.1", "dynamic_range": "172.17.0.10-172.17.0.20",
    }
    spec = _spec({**_NEW_ADMIN, "additional_subnets": [old_entry]})
    assert _l1_error(spec) == ""
    errors, warnings = _l2(spec)
    assert not errors and len(warnings) == 4
    assert any("additional_subnets[0].subnet" in w and "ipv4_subnet" in w for w in warnings)

    conflict = {**new_entry, "subnet": "172.18.0.0"}
    errors, _ = _l2(_spec({**_NEW_ADMIN, "additional_subnets": [conflict]}))
    assert len(errors) == 1 and "additional_subnets[0].subnet" in errors[0]

    nameless = {k: v for k, v in new_entry.items() if k != "ipv4_subnet"}
    assert _l1_error(_spec({**_NEW_ADMIN, "additional_subnets": [nameless]})) != ""


def test_additional_subnet_ipv6_fields_accepted_and_ignored():
    """Discovery accepts the IPv6 fields of an additional subnet and neither uses nor checks them.

    The Orchestrator validates them (ER-ORCH-013 FR-11.1); Discovery accepts them so one
    network_spec.yml is valid in both domains, in every admin_addr_mode.
    """
    entry = {
        "ipv4_subnet": "172.17.0.0", "ipv4_netmask_bits": "24",
        "ipv4_router": "172.17.0.1", "ipv4_dynamic_range": "172.17.0.10-172.17.0.20",
        "ipv6_subnet": "fd00:41:14::", "ipv6_netmask_bits": "64", "ipv6_router": "fd00:41:14::1",
    }
    dual_stack = {
        "admin_addr_mode": "dual-stack", "ipv6_subnet": "fd00:41:13::",
        "ipv6_netmask_bits": "64", "primary_oim_admin_ipv6": "fd00:41:13::253",
    }
    overlapping = {**entry, "ipv6_subnet": "fd00:41:13::", "ipv6_router": "fd00:41:99::1"}
    for admin in (
        {**_NEW_ADMIN, "admin_addr_mode": "ipv4-only"},
        {**_NEW_ADMIN, **dual_stack},
        {**_NEW_ADMIN, **dual_stack, "additional_subnets": [overlapping]},
    ):
        admin = {**admin, "additional_subnets": admin.get("additional_subnets", [entry])}
        spec = _spec(admin)
        assert _l1_error(spec) == ""
        assert _l2(spec) == ([], [])
        kept = spec["Networks"][0]["admin_network"]["additional_subnets"]
        assert kept == admin["additional_subnets"]

    for bits in ("48", "121"):
        bad = {**entry, "ipv6_netmask_bits": bits}
        assert _l1_error(_spec({**_NEW_ADMIN, "additional_subnets": [bad]})) != ""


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


def test_addr_mode_values():
    """A mistyped admin_addr_mode or ib_addr_mode is rejected."""
    dual = {"ipv6_subnet": "fd00:10:43:2::", "ipv6_netmask_bits": "64",
            "primary_oim_admin_ipv6": "fd00:10:43:2::100"}
    for mode in (None, "", "ipv4-only"):
        assert _mode_errors(admin_mode=mode) == []
    for mode in ("dual-stack", " dual-stack "):
        assert _mode_errors(admin_mode=mode, **dual) == []
    for mode in ("dual_stack", "ip4-only", "DUAL-STACK", 5):
        errors = _mode_errors(admin_mode=mode)
        assert len(errors) == 1, mode
        assert f"admin_addr_mode '{mode}' is not valid" in errors[0]
        assert "ipv4-only, dual-stack" in errors[0]
    errors = _mode_errors(admin_mode="ipv6-only")
    assert len(errors) == 1
    assert "'ipv6-only' is not supported for the admin network" in errors[0]
    # a bad mode does not also trigger the IPv6-field error
    assert len(_mode_errors(admin_mode="dual_stack", ipv6_subnet="fd00:10:43:2::")) == 1

    for mode in (None, "", "ipv4-only"):
        assert _mode_errors(ib_mode=mode) == []
    for mode in ("dual-stack", "ipv6-only"):
        config = {"ib_addr_mode": mode, **_IB_V6}
        errors = []
        validate({"Networks": [{"ib_network": config}]}, errors, LOGGER)
        assert errors == []
    for mode in ("ip4-only", "dual_stack", "IPV4-ONLY"):
        errors = _mode_errors(ib_mode=mode)
        assert len(errors) == 1, mode
        assert f"ib_addr_mode '{mode}' is not valid" in errors[0]
        assert "ipv4-only, dual-stack, ipv6-only" in errors[0]
    assert len(_mode_errors(admin_mode="dual_stack", ib_mode="ip4-only")) == 2


