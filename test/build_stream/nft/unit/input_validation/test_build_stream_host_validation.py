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

"""Schema (L1) and semantic (L2) checks of the host fields (ER-BSM-006 FR-2.1, FR-7.1, FR-7.2)."""

import importlib.util
import json
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.unit

VALIDATION_DIR = (
    Path(__file__).resolve().parents[5] / "src" / "build_stream" / "plugins"
    / "module_utils" / "input_validation"
)
SCHEMA_JSON = VALIDATION_DIR / "schema" / "build_stream_config.json"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(name="validator")
def fixture_validator(monkeypatch):
    """Load the L2 validator with the Ansible module_utils import path stubbed."""
    messages = _load_module("bsm_messages_host", VALIDATION_DIR / "messages" / "build_stream_messages.py")
    check = _load_module("bsm_redaction_host", VALIDATION_DIR / "validators" / "redaction_pattern_check.py")
    host_rule = _load_module("bsm_host_rule_host", VALIDATION_DIR / "validators" / "host_rule.py")
    packages = {
        "ansible.module_utils.input_validation": types.ModuleType("input_validation"),
        "ansible.module_utils.input_validation.messages": types.ModuleType("messages"),
        "ansible.module_utils.input_validation.validators": types.ModuleType("validators"),
    }
    packages["ansible.module_utils.input_validation.messages"].build_stream_messages = messages
    packages["ansible.module_utils.input_validation.validators"].redaction_pattern_check = check
    packages["ansible.module_utils.input_validation.validators"].host_rule = host_rule
    for name, module in packages.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setitem(
        sys.modules, "ansible.module_utils.input_validation.validators.redaction_pattern_check", check,
    )
    return _load_module("bsm_validator_host", VALIDATION_DIR / "validators" / "build_stream_config_validator.py")


def _config(**extra) -> dict:
    config = {
        "enable_build_stream": True,
        "build_stream_host": "172.16.107.254",
        "build_stream_port": 8010,
        "gitlab_mode": "hosted",
        "gitlab_host": "172.16.107.60",
    }
    config.update(extra)
    return config


class TestBuildStreamHost:
    """FR-7.1 and FR-7.2 in the L2 validator."""

    @pytest.mark.parametrize("value", ["bsm.omnia.test", "172.16.107.254", "203.0.113.20", "fd00::150"])
    def test_valid_forms_pass(self, validator, value):
        """GIVEN a hostname, IPv4 or IPv6 build_stream_host THEN validation passes."""
        assert validator.validate(_config(build_stream_host=value)) == []

    @pytest.mark.parametrize("value", ["[fd00::150]", "fe80::1", "127.0.0.1", "bsm_host.local",
                                       "{{ lookup('x') }}"])
    def test_invalid_forms_fail_with_the_rule_message(self, validator, value):
        """GIVEN an invalid build_stream_host THEN one error names the field, value and rule."""
        errors = validator.validate(_config(build_stream_host=value))
        assert len(errors) == 1
        assert errors[0].startswith(f"build_stream_host '{value}' is invalid")

    def test_missing_value_fails(self, validator):
        """GIVEN no build_stream_host THEN validation fails asking for it."""
        config = _config()
        del config["build_stream_host"]
        errors = validator.validate(config)
        assert any(error.startswith("build_stream_host is required") for error in errors)

    def test_removed_name_fails_naming_both_fields_and_the_value(self, validator):
        """GIVEN only build_stream_host_ip THEN validation fails before any change."""
        config = _config(build_stream_host_ip="172.16.107.254")
        del config["build_stream_host"]
        errors = validator.validate(config)
        assert any("build_stream_host_ip is removed" in error
                   and "Move its value '172.16.107.254' to build_stream_host" in error
                   for error in errors)

    def test_both_names_fail_whatever_their_values(self, validator):
        """GIVEN both names with the same value THEN validation still fails naming both."""
        errors = validator.validate(_config(build_stream_host_ip="172.16.107.254"))
        assert len(errors) == 1 and "Both fields are set" in errors[0]

    def test_blank_removed_name_is_ignored(self, validator):
        """GIVEN an empty build_stream_host_ip line left in the file THEN it is not an error."""
        assert validator.validate(_config(build_stream_host_ip="")) == []


class TestGitlabHost:
    """FR-2.1 in the L2 validator."""

    @pytest.mark.parametrize("value", ["gitlab.omnia.test", "172.16.107.60"])
    def test_valid_forms_pass(self, validator, value):
        """GIVEN a hostname or IPv4 gitlab_host THEN validation passes."""
        assert validator.validate(_config(gitlab_host=value)) == []

    @pytest.mark.parametrize("value", ["fd00::60", "2001:db8::60"])
    def test_hosted_ipv6_literal_is_rejected(self, validator, value):
        """GIVEN an IPv6 gitlab_host THEN hosted mode rejects it, naming the alternatives.

        GitLab Omnibus brackets the literal in external_url and renders it into
        gitlab.yml unquoted, where YAML reads host as a list.
        """
        errors = validator.validate(_config(gitlab_host=value))
        assert len(errors) == 1
        assert errors[0].startswith(f"gitlab_host '{value}' is invalid")
        assert "hostname" in errors[0] and "IPv4" in errors[0]

    @pytest.mark.parametrize("value", ["[fd00::60]", "fe80::1", "gitlab_host.local", "{{ lookup('x') }}"])
    def test_invalid_forms_fail(self, validator, value):
        """GIVEN an invalid gitlab_host THEN the shared rule message is reported."""
        errors = validator.validate(_config(gitlab_host=value))
        assert errors == [errors[0]] and errors[0].startswith(f"gitlab_host '{value}' is invalid")

    def test_same_host_warning_by_resolved_address(self, validator):
        """GIVEN both fields naming the same address THEN the same-host warning is logged."""
        logger = MagicMock()
        assert validator.validate(_config(gitlab_host="172.16.107.254"), logger) == []
        assert any("resolve to the same address" in str(call)
                   for call in logger.warning.call_args_list)

    def test_no_warning_for_different_hosts(self, validator):
        """GIVEN different addresses THEN no same-host warning is logged."""
        logger = MagicMock()
        validator.validate(_config(), logger)
        assert not any("same address" in str(call) for call in logger.warning.call_args_list)


class TestSchema:
    """L1 accepts the three forms; the detailed rule is reported by L2."""

    @pytest.fixture(name="schema_validator", scope="class")
    def fixture_schema_validator(self):
        jsonschema = pytest.importorskip("jsonschema")
        schema = json.loads(SCHEMA_JSON.read_text(encoding="utf-8"))
        return jsonschema.Draft7Validator(schema)

    @pytest.mark.parametrize("field", ["build_stream_host", "gitlab_host"])
    @pytest.mark.parametrize("value", ["bsm.omnia.test", "172.16.107.254", "fd00::150"])
    def test_forms_accepted(self, schema_validator, field, value):
        """GIVEN a hostname, IPv4 or IPv6 THEN the schema accepts it."""
        assert list(schema_validator.iter_errors(_config(**{field: value}))) == []

    @pytest.mark.parametrize("field", ["build_stream_host", "gitlab_host"])
    @pytest.mark.parametrize("value", ["[fd00::150]", "bsm_host.local", "{{ x }}", ""])
    def test_malformed_values_rejected(self, schema_validator, field, value):
        """GIVEN brackets, underscores, template syntax or an empty value THEN L1 rejects it."""
        assert list(schema_validator.iter_errors(_config(**{field: value})))

    def test_build_stream_host_is_required(self, schema_validator):
        """GIVEN an enabled config without build_stream_host THEN L1 reports it as required."""
        config = _config()
        del config["build_stream_host"]
        messages = [error.message for error in schema_validator.iter_errors(config)]
        assert any("'build_stream_host' is a required property" in text for text in messages)

    def test_removed_name_is_left_to_the_l2_message(self, schema_validator):
        """GIVEN build_stream_host_ip THEN L1 does not reject it, so L2 can name both fields."""
        assert list(schema_validator.iter_errors(_config(build_stream_host_ip="10.0.0.1"))) == []
