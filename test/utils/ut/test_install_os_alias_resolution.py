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

"""
ER-UTIL-002 FR-3.1 (TC-UT-005, AC-005): install_os_config address aliases.

``target_bmc_ip`` / ``target_admin_ip`` are deprecated aliases of
``target_bmc_ipv4`` / ``target_admin_ipv4``.  Covers the Python alias resolver,
the facts the role sets for downstream roles, and the role's conflict and
deprecation behaviour (run through ansible-playbook).
"""

# pylint: disable=missing-function-docstring,redefined-outer-name,protected-access

import importlib.util
import os
import shutil
import subprocess
import sys
import types
from pathlib import Path
from unittest import mock

import jinja2
import pytest
import yaml

SRC_DIR = Path(__file__).resolve().parents[3] / "src" / "utils"
VALIDATOR_PATH = (
    SRC_DIR / "plugins" / "module_utils" / "input_validation" / "validators"
    / "install_os_config_validator.py"
)
ROLE_DIR = SRC_DIR / "roles" / "validate_install_os_config"


@pytest.fixture(scope="module")
def validator():
    """Load the production validator with ansible.module_utils mapped to the repo tree."""
    mu_dir = str(SRC_DIR / "plugins" / "module_utils")
    ansible_pkg = types.ModuleType("ansible")
    ansible_pkg.__path__ = []
    mu_pkg = types.ModuleType("ansible.module_utils")
    mu_pkg.__path__ = [mu_dir]
    ansible_pkg.module_utils = mu_pkg
    fake = {"ansible": ansible_pkg, "ansible.module_utils": mu_pkg}
    with mock.patch.dict(sys.modules, fake):
        spec = importlib.util.spec_from_file_location("install_os_config_validator_ut", VALIDATOR_PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        # keep a handle to the messages the validator resolved
        module.msg_module = module.msg
    return module


# ─── _resolve_alias ──────────────────────────────────────────────────────────


def _resolve(validator, config, new="target_bmc_ipv4", old="target_bmc_ip"):
    errors = []
    value = validator._resolve_alias(config, new, old, errors)
    return value, errors


def test_canonical_name_is_used(validator):
    assert _resolve(validator, {"target_bmc_ipv4": "10.0.0.1"}) == ("10.0.0.1", [])


def test_deprecated_name_alone_is_used(validator):
    assert _resolve(validator, {"target_bmc_ip": "10.0.0.1"}) == ("10.0.0.1", [])


def test_neither_name_gives_an_empty_value(validator):
    assert _resolve(validator, {}) == ("", [])


def test_empty_canonical_name_falls_back_to_the_deprecated_name(validator):
    config = {"target_bmc_ipv4": "", "target_bmc_ip": "10.0.0.1"}
    assert _resolve(validator, config) == ("10.0.0.1", [])


def test_both_names_with_the_same_value_are_accepted(validator):
    config = {"target_bmc_ipv4": "10.0.0.1", "target_bmc_ip": " 10.0.0.1 "}
    assert _resolve(validator, config) == ("10.0.0.1", [])


def test_both_names_with_different_values_fail_naming_both_fields(validator):
    config = {"target_bmc_ipv4": "10.0.0.1", "target_bmc_ip": "10.0.0.2"}
    value, errors = _resolve(validator, config)
    assert value == "10.0.0.1"
    assert len(errors) == 1
    assert "'target_bmc_ip'" in errors[0] and "'target_bmc_ipv4'" in errors[0]


def test_admin_alias_pair_behaves_the_same(validator):
    pair = ("target_admin_ipv4", "target_admin_ip")
    assert _resolve(validator, {"target_admin_ip": "10.1.0.5"}, *pair) == ("10.1.0.5", [])
    value, errors = _resolve(
        validator, {"target_admin_ipv4": "10.1.0.5", "target_admin_ip": "10.1.0.6"}, *pair,
    )
    assert value == "10.1.0.5"
    assert "'target_admin_ip'" in errors[0] and "'target_admin_ipv4'" in errors[0]


# ─── validators built on the resolver ────────────────────────────────────────


def _errors(function, config):
    errors = []
    function(config, errors)
    return errors


@pytest.mark.parametrize("config", [
    {"target_bmc_ipv4": "10.0.0.1"},
    {"target_bmc_ip": "10.0.0.1"},
])
def test_bmc_address_is_valid_under_either_name(validator, config):
    assert _errors(validator._validate_target_bmc_ip, config) == []


def test_bmc_address_is_required_under_one_of_the_names(validator):
    errors = _errors(validator._validate_target_bmc_ip, {})
    assert errors == [validator.msg.TARGET_BMC_IP_REQUIRED_MSG]


def test_bmc_address_conflict_is_reported_once(validator):
    config = {"target_bmc_ipv4": "10.0.0.1", "target_bmc_ip": "10.0.0.2"}
    errors = _errors(validator._validate_target_bmc_ip, config)
    assert len(errors) == 1
    assert "target_bmc_ip" in errors[0] and "target_bmc_ipv4" in errors[0]


@pytest.mark.parametrize("name", ["target_bmc_ipv4", "target_bmc_ip"])
def test_bmc_address_format_is_checked_under_either_name(validator, name):
    errors = _errors(validator._validate_target_bmc_ip, {name: "not-an-ip"})
    assert errors == [validator.msg.TARGET_BMC_IP_INVALID_MSG]


def test_admin_address_is_optional_accepts_either_name_and_rejects_conflicts(validator):
    check = validator._validate_target_admin_ip
    assert _errors(check, {}) == []
    assert _errors(check, {"target_admin_ipv4": "10.1.0.5"}) == []
    assert _errors(check, {"target_admin_ip": "10.1.0.5"}) == []
    conflict = {"target_admin_ipv4": "10.1.0.5", "target_admin_ip": "10.1.0.6"}
    assert len(_errors(check, conflict)) == 1
    assert _errors(check, {"target_admin_ip": "10.1.0"}) == [
        validator.msg.TARGET_ADMIN_IP_INVALID_MSG
    ]


def test_full_validation_accepts_the_deprecated_names(validator, tmp_path):
    iso = tmp_path / "source.iso"
    iso.write_bytes(b"x")
    config = {
        "source_iso_path": str(iso),
        "custom_iso_path": "nfs.example:/export/custom.iso",
        "target_bmc_ip": "10.0.0.1",
        "target_admin_ip": "10.1.0.5",
        "kickstart_delivery_method": "embedded",
    }
    assert validator.validate(config) == []
    config["target_bmc_ipv4"] = "10.0.0.9"
    assert any("target_bmc_ip" in e for e in validator.validate(config))


# ─── facts set for downstream roles ──────────────────────────────────────────


@pytest.fixture(scope="module")
def fact_expressions():
    with open(ROLE_DIR / "tasks" / "main.yml", encoding="utf-8") as handle:
        tasks = yaml.safe_load(handle)
    task = next(t for t in tasks if t.get("name") == "Set install_os facts from config")
    facts = task["ansible.builtin.set_fact"]
    return {"target_bmc_ip": facts["target_bmc_ip"], "target_admin_ip": facts["target_admin_ip"]}


def _fact(expression, config):
    return jinja2.Environment().from_string(expression).render(install_os_config=config).strip()


@pytest.mark.parametrize(("fact", "new", "old"), [
    ("target_bmc_ip", "target_bmc_ipv4", "target_bmc_ip"),
    ("target_admin_ip", "target_admin_ipv4", "target_admin_ip"),
])
def test_downstream_fact_resolves_either_name(fact_expressions, fact, new, old):
    expression = fact_expressions[fact]
    assert _fact(expression, {new: "10.0.0.1"}) == "10.0.0.1"
    assert _fact(expression, {old: "10.0.0.2"}) == "10.0.0.2"
    # the shipped template has an empty canonical name: the old name must still win
    assert _fact(expression, {new: "", old: "10.0.0.2"}) == "10.0.0.2"
    assert _fact(expression, {new: "10.0.0.1", old: "10.0.0.2"}) == "10.0.0.1"
    assert _fact(expression, {}) == ""


# ─── role behaviour through ansible-playbook ─────────────────────────────────

PLAYBOOK = """\
- hosts: localhost
  connection: local
  gather_facts: false
  tags: always
  vars:
    input_project_dir: {input_dir}
  roles:
    - validate_install_os_config
"""

needs_ansible = pytest.mark.skipif(
    shutil.which("ansible-playbook") is None, reason="ansible-playbook not installed"
)


def _run_role(tmp_path, config, tags="deploy"):
    input_dir = tmp_path / "input"
    input_dir.mkdir()
    (input_dir / "install_os_config.yml").write_text(yaml.safe_dump(config), encoding="utf-8")
    playbook = tmp_path / "validate.yml"
    playbook.write_text(PLAYBOOK.format(input_dir=input_dir), encoding="utf-8")
    env = dict(os.environ, ANSIBLE_LOG_PATH=os.devnull, ANSIBLE_STDOUT_CALLBACK="default")
    proc = subprocess.run(
        ["ansible-playbook", str(playbook), "--tags", tags],
        cwd=SRC_DIR, env=env, capture_output=True, text=True, check=False, timeout=120,
    )
    return proc.returncode, " ".join((proc.stdout + proc.stderr).split())


@needs_ansible
def test_role_fails_on_conflicting_bmc_names(tmp_path):
    code, output = _run_role(tmp_path, {
        "target_bmc_ipv4": "10.0.0.1", "target_bmc_ip": "10.0.0.2",
    })
    assert code != 0
    assert "has both 'target_bmc_ip' and 'target_bmc_ipv4' with different values" in output


@needs_ansible
def test_role_warns_when_only_the_deprecated_bmc_name_is_used(tmp_path):
    # No custom_iso_path on purpose: the role stops at its custom_iso_path check,
    # after the alias step and before it would try to mount an NFS share.
    _, output = _run_role(tmp_path, {
        "target_bmc_ipv4": "", "target_bmc_ip": "10.0.0.1",
    })
    assert "DEPRECATION WARNING: 'target_bmc_ip' is deprecated" in output
    assert "with different values" not in output
