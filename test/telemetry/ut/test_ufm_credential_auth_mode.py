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

"""Unit tests for UFM and VAST credential prompt conditions.

Validates that the credential prompt conditions for UFM and VAST respect
the auth_mode setting: credentials should only be prompted when
metrics_enabled is true AND auth_mode is 'basic' (the default).
When auth_mode is 'none', credentials must not be prompted even if
metrics are enabled.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from jinja2 import Environment

REPO_ROOT = Path(__file__).resolve().parents[3]
CRED_VARS_PATH = (
    REPO_ROOT
    / "src"
    / "telemetry"
    / "roles"
    / "collect_telemetry_credentials"
    / "vars"
    / "main.yml"
)
VMSCRAPE_TEMPLATE_PATH = (
    REPO_ROOT
    / "src"
    / "telemetry"
    / "roles"
    / "deploy_victoria"
    / "metrics"
    / "templates"
    / "victoria-operator-vmscrape.yaml.j2"
)


def _load_cred_rules() -> list[dict]:
    """Load the conditional_mandatory rules from the credential vars."""
    data = yaml.safe_load(CRED_VARS_PATH.read_text(encoding="utf-8"))
    return data["telemetry_cred_config"]["conditional_mandatory"]


def _eval_condition(condition: str, telemetry_config: dict) -> bool:
    """Evaluate a Jinja2 condition string against the given config."""
    env = Environment()
    env.filters["bool"] = lambda v: bool(v) if not isinstance(v, bool) else v
    rendered = env.from_string(condition).render(telemetry_config=telemetry_config)
    return rendered.strip().lower() == "true"


def _find_rule(rules: list[dict], field_name: str) -> dict:
    """Find a credential rule by its username or password field name."""
    for rule in rules:
        if rule.get("username") == field_name or rule.get("password") == field_name:
            return rule
    pytest.fail(f"Credential rule for '{field_name}' not found in vars")


# ------------------------------------------------------------------ #
#  UFM credential prompt tests                                        #
# ------------------------------------------------------------------ #

class TestUfmCredentialAuthMode:
    """Verify UFM credential prompts respect auth_mode."""

    def _config(self, metrics_enabled: bool, auth_mode: str) -> dict:
        return {
            "telemetry_sources": {"ufm": {"metrics_enabled": metrics_enabled}},
            "ufm_configuration": {"auth_mode": auth_mode},
        }

    def test_ufm_username_not_prompted_when_auth_mode_none(self):
        """auth_mode=none should not prompt for ufm_username."""
        rules = _load_cred_rules()
        rule = _find_rule(rules, "ufm_username")
        result = _eval_condition(rule["condition"], self._config(True, "none"))
        assert result is False, (
            "ufm_username should NOT be prompted when auth_mode=none"
        )

    def test_ufm_password_not_prompted_when_auth_mode_none(self):
        """auth_mode=none should not prompt for ufm_password."""
        rules = _load_cred_rules()
        rule = _find_rule(rules, "ufm_password")
        result = _eval_condition(rule["condition"], self._config(True, "none"))
        assert result is False, (
            "ufm_password should NOT be prompted when auth_mode=none"
        )

    def test_ufm_username_prompted_when_auth_mode_basic(self):
        """auth_mode=basic should prompt for ufm_username."""
        rules = _load_cred_rules()
        rule = _find_rule(rules, "ufm_username")
        result = _eval_condition(rule["condition"], self._config(True, "basic"))
        assert result is True, (
            "ufm_username SHOULD be prompted when auth_mode=basic"
        )

    def test_ufm_password_prompted_when_auth_mode_basic(self):
        """auth_mode=basic should prompt for ufm_password."""
        rules = _load_cred_rules()
        rule = _find_rule(rules, "ufm_password")
        result = _eval_condition(rule["condition"], self._config(True, "basic"))
        assert result is True, (
            "ufm_password SHOULD be prompted when auth_mode=basic"
        )

    def test_ufm_defaults_to_basic_when_auth_mode_omitted(self):
        """When auth_mode is not set, default to basic and prompt."""
        rules = _load_cred_rules()
        rule = _find_rule(rules, "ufm_username")
        cfg = {"telemetry_sources": {"ufm": {"metrics_enabled": True}},
               "ufm_configuration": {}}
        result = _eval_condition(rule["condition"], cfg)
        assert result is True, (
            "ufm_username SHOULD be prompted when auth_mode is omitted (defaults to basic)"
        )

    def test_ufm_not_prompted_when_metrics_disabled(self):
        """metrics_enabled=false should not prompt regardless of auth_mode."""
        rules = _load_cred_rules()
        rule = _find_rule(rules, "ufm_username")
        result = _eval_condition(rule["condition"], self._config(False, "basic"))
        assert result is False, (
            "ufm_username should NOT be prompted when metrics_enabled=false"
        )


# ------------------------------------------------------------------ #
#  VAST credential prompt tests (same pattern fix)                     #
# ------------------------------------------------------------------ #

class TestVastCredentialAuthMode:
    """Verify VAST credential prompts respect auth_mode."""

    def _config(self, metrics_enabled: bool, auth_mode: str) -> dict:
        return {
            "telemetry_sources": {"vast": {"metrics_enabled": metrics_enabled}},
            "vast_configuration": {"auth_mode": auth_mode},
        }

    def test_vast_username_not_prompted_when_auth_mode_none(self):
        """auth_mode=none should not prompt for vast_username."""
        rules = _load_cred_rules()
        rule = _find_rule(rules, "vast_username")
        result = _eval_condition(rule["condition"], self._config(True, "none"))
        assert result is False, (
            "vast_username should NOT be prompted when auth_mode=none"
        )

    def test_vast_password_not_prompted_when_auth_mode_none(self):
        """auth_mode=none should not prompt for vast_password."""
        rules = _load_cred_rules()
        rule = _find_rule(rules, "vast_password")
        result = _eval_condition(rule["condition"], self._config(True, "none"))
        assert result is False, (
            "vast_password should NOT be prompted when auth_mode=none"
        )

    def test_vast_username_prompted_when_auth_mode_basic(self):
        """auth_mode=basic should prompt for vast_username."""
        rules = _load_cred_rules()
        rule = _find_rule(rules, "vast_username")
        result = _eval_condition(rule["condition"], self._config(True, "basic"))
        assert result is True, (
            "vast_username SHOULD be prompted when auth_mode=basic"
        )

    def test_vast_defaults_to_basic_when_auth_mode_omitted(self):
        """When auth_mode is not set, default to basic and prompt."""
        rules = _load_cred_rules()
        rule = _find_rule(rules, "vast_username")
        cfg = {"telemetry_sources": {"vast": {"metrics_enabled": True}},
               "vast_configuration": {}}
        result = _eval_condition(rule["condition"], cfg)
        assert result is True, (
            "vast_username SHOULD be prompted when auth_mode is omitted"
        )

    def test_vast_not_prompted_when_metrics_disabled(self):
        """metrics_enabled=false should not prompt regardless of auth_mode."""
        rules = _load_cred_rules()
        rule = _find_rule(rules, "vast_username")
        result = _eval_condition(rule["condition"], self._config(False, "basic"))
        assert result is False, (
            "vast_username should NOT be prompted when metrics_enabled=false"
        )


# ------------------------------------------------------------------ #
#  Consistency: credential condition matches vmscrape auth gate        #
# ------------------------------------------------------------------ #

class TestCredentialVmscrapeConsistency:
    """Verify credential prompt conditions match the vmscrape template auth gates."""

    def test_vmscrape_uses_same_auth_mode_default_as_credentials(self):
        """The vmscrape template must default auth_mode to 'basic', same as credentials."""
        vmscrape = VMSCRAPE_TEMPLATE_PATH.read_text(encoding="utf-8")
        # UFM auth gate
        assert "ufm_configuration.auth_mode | default('basic') == 'basic'" in vmscrape, (
            "vmscrape must gate UFM basicAuth on auth_mode defaulting to basic"
        )
        # VAST auth gate
        assert "vast_configuration.auth_mode | default('basic') == 'basic'" in vmscrape, (
            "vmscrape must gate VAST basicAuth on auth_mode defaulting to basic"
        )

    def test_credential_conditions_contain_auth_mode_check(self):
        """Every UFM/VAST credential rule must check auth_mode, not just metrics_enabled."""
        rules = _load_cred_rules()
        for field in ("ufm_username", "ufm_password", "vast_username", "vast_password"):
            rule = _find_rule(rules, field)
            assert "auth_mode" in rule["condition"], (
                f"Credential rule for '{field}' must check auth_mode in its condition"
            )
