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

"""validate_host_value module: the host rule in playbook checks (ER-BSM-006 FR-2.1)."""

import contextlib
import importlib.util
import socket
import sys
import types
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

PLUGINS = Path(__file__).resolve().parents[5] / "src" / "build_stream" / "plugins"
MODULE_PATH = PLUGINS / "modules" / "validate_host_value.py"
HOST_RULE_PATH = PLUGINS / "module_utils" / "input_validation" / "validators" / "host_rule.py"


class ModuleExit(Exception):
    """exit_json was called; args holds its keyword arguments."""


class ModuleFail(Exception):
    """fail_json was called; args holds its keyword arguments."""


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(name="run")
def fixture_run(monkeypatch):
    """Run the module with the given arguments; return ('exit'|'fail', result)."""
    params = {}

    class FakeModule:  # pylint: disable=too-few-public-methods
        """The parts of AnsibleModule the module uses."""

        def __init__(self, argument_spec, supports_check_mode):
            assert supports_check_mode
            self.params = {key: spec.get("default") for key, spec in argument_spec.items()}
            self.params.update(params)

        def exit_json(self, **result):
            raise ModuleExit(result)

        def fail_json(self, **result):
            raise ModuleFail(result)

    basic = types.ModuleType("ansible.module_utils.basic")
    basic.AnsibleModule = FakeModule
    validators = types.ModuleType("ansible.module_utils.input_validation.validators")
    validators.host_rule = _load(HOST_RULE_PATH, "bsm_host_rule_for_module")
    monkeypatch.setitem(sys.modules, "ansible.module_utils.basic", basic)
    monkeypatch.setitem(sys.modules, "ansible.module_utils.input_validation.validators", validators)
    module = _load(MODULE_PATH, "validate_host_value_under_test")

    def run(**args):
        params.clear()
        params.update(args)
        try:
            module.run_module()
        except ModuleExit as done:
            return "exit", done.args[0]
        except ModuleFail as failed:
            return "fail", failed.args[0]
        raise AssertionError("the module neither exited nor failed")

    return run


def test_empty_value_is_accepted_when_allowed(run):
    """GIVEN allow_empty and an empty value THEN the module passes with no kind."""
    assert run(field="gitlab_host", value="", allow_empty=True) == ("exit", {"changed": False, "kind": ""})


@pytest.mark.parametrize("value", ["", "[fd00::150]", "fe80::1", "fd00::1%eth0", "bsm_host.local"])
def test_rejected_forms_fail_with_the_shared_message(run, value):
    """GIVEN an invalid value (or an empty one without allow_empty) THEN the message names the field and value."""
    state, result = run(field="gitlab_host", value=value)
    assert state == "fail" and result["msg"].startswith(f"gitlab_host '{value}' is invalid:")


def test_unreachable_host_fails(run, monkeypatch):
    """GIVEN reachable_port and no TCP answer THEN the module fails and names the port."""
    def refuse(*_args, **_kwargs):
        raise OSError("connection refused")
    monkeypatch.setattr(socket, "create_connection", refuse)
    state, result = run(field="gitlab_host", value="192.0.2.10", reachable_port=22, timeout=0.1)
    assert state == "fail" and "not reachable from the OIM on port 22" in result["msg"]
    assert result["kind"] == "ipv4"


def test_reachable_host_passes(run, monkeypatch):
    """GIVEN reachable_port and a TCP answer THEN the module passes with the value's kind."""
    monkeypatch.setattr(socket, "create_connection", lambda *_args, **_kwargs: contextlib.nullcontext())
    assert run(field="gitlab_host", value="fd00::60", reachable_port=22) == ("exit", {"changed": False, "kind": "ipv6"})
