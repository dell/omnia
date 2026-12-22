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
"""Unit tests for discovery_config.json schema validation."""

# Pytest injects fixtures by reusing fixture function names as test arguments,
# and descriptive test names make per-test docstrings redundant.
# pylint: disable=missing-function-docstring,redefined-outer-name

import copy
import importlib.util
import json
import logging
import sys
from pathlib import Path

import pytest

try:
    import jsonschema
    HAS_JSONSCHEMA = True
except ImportError:
    HAS_JSONSCHEMA = False

REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_DIR = (
    REPO_ROOT
    / "src/discovery/plugins/module_utils/discovery_validation/schema"
)
LOGGER = logging.getLogger(__name__)


def _load_schema(name):
    """Load a JSON schema file from the schema directory."""
    schema_path = SCHEMA_DIR / name
    return json.loads(schema_path.read_text(encoding="utf-8"))


def _validate(data, schema_name):
    """Validate data against a JSON schema; return list of error strings."""
    if not HAS_JSONSCHEMA:
        pytest.skip("jsonschema not installed")
    schema = _load_schema(schema_name)
    validator = jsonschema.Draft7Validator(schema)
    return [e.message for e in validator.iter_errors(data)]


# ─── Schema file existence ──────────────────────────────────────────────────


class TestDiscoveryConfigSchemaFile:
    """Validate the schema file itself."""

    def test_schema_file_exists(self):
        assert (SCHEMA_DIR / "discovery_config.json").exists()

    def test_schema_is_valid_json(self):
        data = json.loads(
            (SCHEMA_DIR / "discovery_config.json").read_text(encoding="utf-8")
        )
        assert isinstance(data, dict)

    def test_schema_has_draft_declaration(self):
        data = _load_schema("discovery_config.json")
        assert "$schema" in data

    def test_schema_requires_ome_host_or_ome_ip(self):
        """ome_host (or deprecated ome_ip) is required for the default (ome) mechanism.

        The requirement is conditional on discovery_mechanism, so it lives in
        the first allOf branch as an anyOf (canonical or alias).
        """
        data = _load_schema("discovery_config.json")
        ome_branch = data["allOf"][0]
        # then.anyOf accepts either ome_host or ome_ip
        any_of = ome_branch["then"]["anyOf"]
        required_keys = {alt["required"][0] for alt in any_of}
        assert "ome_host" in required_keys
        assert "ome_ip" in required_keys
        assert "ome_host" not in data.get("required", [])

    def test_credential_rules_file_exists(self):
        assert (SCHEMA_DIR / "credential_rules.json").exists()

    def test_credential_rules_is_valid_json(self):
        data = json.loads(
            (SCHEMA_DIR / "credential_rules.json").read_text(encoding="utf-8")
        )
        assert isinstance(data, dict)


# ─── discovery_config.json validation ────────────────────────────────────────


@pytest.fixture
def valid_config():
    """Return a minimal valid discovery config (canonical field name)."""
    return {
        "ome_host": "192.168.1.100",
    }


def test_valid_config_passes(valid_config):
    assert not _validate(valid_config, "discovery_config.json")


def test_ome_host_required():
    errors = _validate({}, "discovery_config.json")
    # Schema requires ome_host or ome_ip (anyOf); empty config fails
    assert errors


def test_ome_host_rejects_empty_string(valid_config):
    config = copy.deepcopy(valid_config)
    config["ome_host"] = ""
    errors = _validate(config, "discovery_config.json")
    assert errors


@pytest.mark.parametrize(
    "valid_address",
    [
        "10.0.0.1",
        "192.168.1.100",
        "172.16.0.1",
        "255.255.255.255",
        "ome.example.com",
        "fd00::100",
    ],
)
def test_ome_host_accepts_valid_addresses(valid_config, valid_address):
    config = copy.deepcopy(valid_config)
    config["ome_host"] = valid_address
    assert not _validate(config, "discovery_config.json")


def test_ome_host_rejects_non_string_type(valid_config):
    config = copy.deepcopy(valid_config)
    config["ome_host"] = 192168
    errors = _validate(config, "discovery_config.json")
    assert errors


def test_config_allows_additional_properties(valid_config):
    config = copy.deepcopy(valid_config)
    config["custom_field"] = "extra_value"
    assert not _validate(config, "discovery_config.json")


def test_deprecated_ome_ip_still_accepted_by_schema():
    """Deprecated alias ome_ip is accepted as valid by the L1 schema."""
    assert not _validate({"ome_ip": "192.168.1.100"}, "discovery_config.json")


# ─── discovery_mechanism (ome | omrs) ────────────────────────────────────


def test_discovery_mechanism_defaults_to_ome(valid_config):
    """A config without discovery_mechanism is treated as ome."""
    assert "discovery_mechanism" not in valid_config
    assert not _validate(valid_config, "discovery_config.json")
    # Empty config must fail (ome_host or ome_ip required)
    assert _validate({}, "discovery_config.json")


@pytest.mark.parametrize(
    "config",
    [
        {"discovery_mechanism": "ome", "ome_host": "192.168.1.100"},
        {"discovery_mechanism": "omrs", "omrs_host": "192.168.1.101"},
    ],
)
def test_discovery_mechanism_accepts_supported_values(config):
    assert not _validate(config, "discovery_config.json")


@pytest.mark.parametrize("mechanism", ["", "OME", "OMRS", "oem", None, 1])
def test_discovery_mechanism_rejects_unsupported_values(valid_config, mechanism):
    config = copy.deepcopy(valid_config)
    config["discovery_mechanism"] = mechanism
    assert _validate(config, "discovery_config.json")


def test_omrs_requires_omrs_host():
    config = {"discovery_mechanism": "omrs", "ome_host": "192.168.1.100"}
    errors = _validate(config, "discovery_config.json")
    # omrs mechanism requires omrs_host or omrs_ip
    assert errors


def test_omrs_does_not_require_ome_host():
    config = {
        "discovery_mechanism": "omrs",
        "omrs_host": "192.168.1.101",
        "ome_host": "",
    }
    assert not _validate(config, "discovery_config.json")


def test_ome_does_not_require_omrs_host():
    config = {
        "discovery_mechanism": "ome",
        "ome_host": "192.168.1.100",
        "omrs_host": "",
    }
    assert not _validate(config, "discovery_config.json")


INACTIVE_MALFORMED_VALUES = ["not-an-ip", "999.999.999.999", "192.168.1", "::1", 12345]


@pytest.mark.parametrize("stale_ome_host", INACTIVE_MALFORMED_VALUES)
def test_omrs_ignores_malformed_inactive_ome_host(stale_ome_host):
    config = {
        "discovery_mechanism": "omrs",
        "omrs_host": "192.168.1.101",
        "ome_host": stale_ome_host,
    }
    assert not _validate(config, "discovery_config.json")


@pytest.mark.parametrize("stale_omrs_host", INACTIVE_MALFORMED_VALUES)
def test_ome_ignores_malformed_inactive_omrs_host(stale_omrs_host):
    config = {
        "discovery_mechanism": "ome",
        "ome_host": "192.168.1.100",
        "omrs_host": stale_omrs_host,
    }
    assert not _validate(config, "discovery_config.json")


def test_default_mechanism_ignores_malformed_omrs_host():
    config = {"ome_host": "192.168.1.100", "omrs_host": "not-an-ip"}
    assert not _validate(config, "discovery_config.json")


def test_selected_empty_address_is_still_rejected_when_inactive_is_valid():
    omrs = {"discovery_mechanism": "omrs", "omrs_host": "", "ome_host": "192.168.1.100"}
    ome = {"discovery_mechanism": "ome", "ome_host": "", "omrs_host": "192.168.1.101"}
    assert _validate(omrs, "discovery_config.json")
    assert _validate(ome, "discovery_config.json")


def test_omrs_host_rejects_empty_string():
    config = {"discovery_mechanism": "omrs", "omrs_host": ""}
    assert _validate(config, "discovery_config.json")


@pytest.mark.parametrize(
    "valid_address",
    ["10.0.0.1", "192.168.1.101", "172.16.0.1", "10.20.30.40",
     "omrs.example.com", "fd00::101"],
)
def test_omrs_host_accepts_valid_addresses(valid_address):
    config = {"discovery_mechanism": "omrs", "omrs_host": valid_address}
    assert not _validate(config, "discovery_config.json")


# ─── credential_rules.json validation ───────────────────────────────────────


class TestCredentialRulesSchema:
    """Validate credential rule definitions."""

    def test_ome_username_rule_exists(self):
        rules = json.loads(
            (SCHEMA_DIR / "credential_rules.json").read_text(encoding="utf-8")
        )
        assert "ome_username" in rules

    def test_ome_password_rule_exists(self):
        rules = json.loads(
            (SCHEMA_DIR / "credential_rules.json").read_text(encoding="utf-8")
        )
        assert "ome_password" in rules

    def test_omrs_username_rule_exists(self):
        rules = json.loads(
            (SCHEMA_DIR / "credential_rules.json").read_text(encoding="utf-8")
        )
        assert "omrs_username" in rules

    def test_omrs_password_rule_exists(self):
        rules = json.loads(
            (SCHEMA_DIR / "credential_rules.json").read_text(encoding="utf-8")
        )
        assert "omrs_password" in rules

    def test_each_rule_has_min_length(self):
        rules = json.loads(
            (SCHEMA_DIR / "credential_rules.json").read_text(encoding="utf-8")
        )
        for name, rule in rules.items():
            assert "minLength" in rule, (
                f"Credential rule '{name}' missing minLength"
            )

    def test_each_rule_has_description(self):
        rules = json.loads(
            (SCHEMA_DIR / "credential_rules.json").read_text(encoding="utf-8")
        )
        for name, rule in rules.items():
            assert "description" in rule, (
                f"Credential rule '{name}' missing description"
            )


# ─── CSV formula injection sanitizer ────────────────────────────────────────

# Import _sanitize_csv_value from generate_pxe_mapping module
_PXE_MODULE_PATH = REPO_ROOT / "src/discovery/plugins/modules/generate_pxe_mapping.py"
_pxe_spec = importlib.util.spec_from_file_location("generate_pxe_mapping", str(_PXE_MODULE_PATH))
_pxe_mod = importlib.util.module_from_spec(_pxe_spec)
sys.modules["generate_pxe_mapping"] = _pxe_mod
_pxe_spec.loader.exec_module(_pxe_mod)
_sanitize_csv_value = _pxe_mod._sanitize_csv_value


class TestCSVSanitizer:
    """Validate that CSV formula injection characters are sanitized."""

    def test_csv_formula_injection_characters_are_sanitized(self):
        """Verify dangerous characters are prefixed and safe values are unchanged."""
        # Values starting with formula injection characters must be prefixed with '
        dangerous_inputs = {
            "=cmd|'/C calc'": "'=cmd|'/C calc'",
            "+12345": "'+12345",
            "-12345": "'-12345",
            "@SUM(A1:A10)": "'@SUM(A1:A10)",
            "\tvalue": "'\tvalue",
            "\rvalue": "'\rvalue",
        }
        for raw, expected in dangerous_inputs.items():
            result = _sanitize_csv_value(raw)
            assert result == expected, (
                f"Dangerous value {raw!r} was not sanitized: got {result!r}"
            )

        # Normal CSV values must remain unchanged
        safe_inputs = [
            "normal_value",
            "",
            "node01.example.com",
            "192.168.1.100",
            "00:11:22:33:44:55",
            "slurm_node_rhel_10_0_aarch64",
        ]
        for value in safe_inputs:
            result = _sanitize_csv_value(value)
            assert result == value, (
                f"Safe value {value!r} was modified: got {result!r}"
            )
