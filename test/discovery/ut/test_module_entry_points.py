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

"""Unit tests for the validation modules and their shared engine (TC-UT-002, TC-UT-003, TC-UT-005).

The credential rules run from the shipped ``credential_rules.json``, the BMC
Redfish configuration module and the validation engine helpers run with real files
in a temporary directory, and every module entry point runs with a stub of
``AnsibleModule``.
"""

# Pytest injects fixtures by reusing fixture function names as test arguments,
# and descriptive test names make per-test docstrings redundant.
# pylint: disable=missing-function-docstring,missing-class-docstring,redefined-outer-name,protected-access,too-few-public-methods,too-many-public-methods

import importlib.util
import json
import logging
import sys
import types
from pathlib import Path

import pytest

from ut.ansible_stub import ModuleExit, StubModule

SRC_DIR = Path(__file__).resolve().parents[3] / "src" / "discovery"
MODULES = SRC_DIR / "plugins" / "modules"
MODULE_UTILS = SRC_DIR / "plugins" / "module_utils"
VALIDATION_ROOT = MODULE_UTILS / "discovery_validation"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_engine():
    """Load the validation engine with its relative imports resolved."""
    package = "discovery_validation_coverage"
    root = types.ModuleType(package)
    root.__path__ = [str(VALIDATION_ROOT)]
    sys.modules[package] = root
    for sub in ("core", "messages"):
        sub_module = types.ModuleType(f"{package}.{sub}")
        sub_module.__path__ = [str(VALIDATION_ROOT / sub)]
        sys.modules[f"{package}.{sub}"] = sub_module
    load_messages = importlib.util.spec_from_file_location(
        f"{package}.messages.discovery_messages",
        VALIDATION_ROOT / "messages" / "discovery_messages.py",
    )
    messages = importlib.util.module_from_spec(load_messages)
    sys.modules[f"{package}.messages.discovery_messages"] = messages
    load_messages.loader.exec_module(messages)
    engine_spec = importlib.util.spec_from_file_location(
        f"{package}.core.validation_engine",
        VALIDATION_ROOT / "core" / "validation_engine.py",
    )
    engine_module = importlib.util.module_from_spec(engine_spec)
    sys.modules[f"{package}.core.validation_engine"] = engine_module
    engine_spec.loader.exec_module(engine_module)
    return engine_module


engine = load_engine()
credentials = load("validate_credentials_coverage", MODULES / "validate_credentials.py")
bmc_config = load(
    "validate_bmc_redfish_config_coverage", MODULES / "validate_bmc_redfish_config.py"
)


def run(module, entry, params, monkeypatch):
    monkeypatch.setattr(module, "AnsibleModule", lambda **_kwargs: StubModule(params))
    with pytest.raises(ModuleExit) as exited:
        entry()
    return exited.value


# ─── Validation engine helpers ───────────────────────────────────────────────


class TestEngineHelpers:
    @pytest.mark.parametrize(
        ("address", "expected"),
        [("10.0.0.1", True), ("fd00::1", False), ("999.1.1.1", False), ("host", False)],
    )
    def test_only_ipv4_addresses_are_valid(self, address, expected):
        assert engine.is_valid_ipv4(address) is expected

    def test_yaml_is_loaded_or_nothing(self, tmp_path):
        good = tmp_path / "good.yml"
        good.write_text("a: 1\n", encoding="utf-8")
        bad = tmp_path / "bad.yml"
        bad.write_text("a: [unclosed\n", encoding="utf-8")
        assert engine.load_yaml_file(str(good)) == {"a": 1}
        assert engine.load_yaml_file(str(bad)) is None
        assert engine.load_yaml_file(str(tmp_path / "missing.yml")) is None

    def test_json_schema_is_loaded_or_nothing(self, tmp_path):
        good = tmp_path / "good.json"
        good.write_text('{"type": "object"}', encoding="utf-8")
        bad = tmp_path / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        assert engine.load_json_schema(str(good)) == {"type": "object"}
        assert engine.load_json_schema(str(bad)) is None
        assert engine.load_json_schema(str(tmp_path / "missing.json")) is None

    def test_validators_collect_their_errors(self):
        def first(data, errors, _logger):
            errors.append(f"first saw {data['k']}")

        def second(_data, _errors, _logger):
            return None

        assert engine.run_validation("cfg.yml", {"k": 1}, [first, second]) == ["first saw 1"]

    def test_a_crashing_validator_becomes_an_error_and_is_logged(self, caplog):
        def broken(_data, _errors, _logger):
            raise RuntimeError("boom")

        logger = logging.getLogger("engine-test")
        with caplog.at_level(logging.ERROR, logger="engine-test"):
            errors = engine.run_validation("cfg.yml", {}, [broken], logger)
        assert len(errors) == 1
        assert "cfg.yml" in errors[0] and "broken" in errors[0] and "boom" in errors[0]
        assert "boom" in caplog.text

    def test_a_crashing_validator_without_a_logger_still_reports(self):
        def broken(_data, _errors, _logger):
            raise RuntimeError("boom")

        assert len(engine.run_validation("cfg.yml", {}, [broken])) == 1


# ─── Credential rules ────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def rules():
    return credentials.load_rules(str(VALIDATION_ROOT / "schema" / "credential_rules.json"))


class TestCredentialRules:
    def test_rules_load_from_a_file(self, tmp_path):
        path = tmp_path / "rules.json"
        path.write_text(json.dumps({"f": {"minLength": 1, "maxLength": 2}}), encoding="utf-8")
        assert credentials.load_rules(str(path))["f"]["maxLength"] == 2

    def test_invalid_rules_raise_a_value_error(self, tmp_path):
        path = tmp_path / "rules.json"
        path.write_text("{bad", encoding="utf-8")
        with pytest.raises(ValueError):
            credentials.load_rules(str(path))

    def test_an_unknown_field_has_no_rule(self, rules):
        valid, message = credentials.validate_input("nothing", "x", rules)
        assert valid is False
        assert message == "Validation rules not found for 'nothing'"

    @pytest.mark.parametrize("field", ["ome_password", "omrs_password"])
    @pytest.mark.parametrize("value", ["", "x" * 129])
    def test_a_password_outside_the_length_range_names_the_range(self, field, value, rules):
        valid, message = credentials.validate_input(field, value, rules)
        assert valid is False
        assert message == f"'{field}' length must be between 1 and 128 characters"

    def test_a_username_with_an_invalid_format_is_rejected(self, rules):
        valid, message = credentials.validate_input("omrs_username", "bad;name", rules)
        assert valid is False
        assert "'omrs_username' format is invalid" in message

    def test_valid_values_pass(self, rules):
        assert credentials.validate_input("omrs_username", "admin", rules) == (
            True, "'omrs_username' is valid"
        )
        assert credentials.validate_input("omrs_password", "Polaris-Test_2026#Ab", rules)[0] is True


class TestCredentialModule:
    def params(self, field, value):
        return {
            "credential_field": field,
            "credential_input": value,
            "module_utils_path": str(MODULE_UTILS),
        }

    def test_a_valid_credential_passes_without_changes(self, monkeypatch):
        exited = run(
            credentials, credentials.main, self.params("omrs_username", "admin"), monkeypatch
        )
        assert not exited.failed
        assert exited.result == {"changed": False, "msg": "'omrs_username' is valid"}

    def test_an_invalid_credential_fails_without_echoing_the_value(self, monkeypatch):
        exited = run(
            credentials, credentials.main, self.params("omrs_username", "bad;name"), monkeypatch
        )
        assert exited.failed
        assert exited.result["msg"].startswith("Validation failed:")
        assert "bad;name" not in exited.result["msg"]

    def test_an_unknown_field_fails_naming_it(self, monkeypatch):
        exited = run(credentials, credentials.main, self.params("nope", "x"), monkeypatch)
        assert exited.failed
        assert "Validation rules not found for 'nope'" in exited.result["msg"]

    def test_missing_rules_are_reported(self, monkeypatch, tmp_path):
        params = dict(self.params("omrs_username", "admin"), module_utils_path=str(tmp_path))
        exited = run(credentials, credentials.main, params, monkeypatch)
        assert exited.failed
        assert exited.result["msg"].startswith("Failed to load rules:")


# ─── BMC Redfish configuration module ────────────────────────────────────────


class TestBmcConfigModule:
    REQUIRED = "\n".join(
        [
            "key,value",
            "vendor,Dell",
            "system_endpoint,/redfish/v1/Systems/1",
            "manager_endpoint,/redfish/v1/Managers/1",
            "service_tag_field,SKU",
        ]
    )

    def csv(self, tmp_path, text):
        path = tmp_path / "bmc.csv"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_a_missing_file_fails_naming_the_path(self, monkeypatch, tmp_path):
        missing = str(tmp_path / "none.csv")
        exited = run(bmc_config, bmc_config.main, {"csv_path": missing}, monkeypatch)
        assert exited.failed
        assert exited.result["msg"] == f"CSV file not found: {missing}"

    def test_an_invalid_file_fails_with_every_problem(self, monkeypatch, tmp_path):
        path = self.csv(tmp_path, "key,value\nvendor,Dell\nsystem_endpoint,no-slash\n")
        exited = run(bmc_config, bmc_config.main, {"csv_path": path}, monkeypatch)
        assert exited.failed
        assert "Missing required key" in exited.result["msg"]
        assert "must start with '/'" in exited.result["msg"]

    def test_a_malformed_row_fails_naming_the_row(self, monkeypatch, tmp_path):
        path = self.csv(tmp_path, "key,value\nvendor\n")
        exited = run(bmc_config, bmc_config.main, {"csv_path": path}, monkeypatch)
        assert exited.failed
        assert "Row 2: expected two columns, got 1" in exited.result["msg"]
