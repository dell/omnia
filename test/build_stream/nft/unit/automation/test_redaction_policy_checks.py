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

"""Unit tests of the redaction policy FVT checks (probes run on src/build_stream/app)."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("omnia_auto", reason="FVT toolchain (omnia_auto plugin) is not installed")

# pylint: disable=wrong-import-position
from library.functions import redaction_policy_func as rpf

pytestmark = pytest.mark.unit

APP_DIR = Path(__file__).parents[5] / "src" / "build_stream" / "app"
OK_UNITS = {rpf.BSM_SERVICE: "active", rpf.BSM_PLAYBOOK_WATCHER_SERVICE: "active"}


def _result(rc=0, stdout="", stderr=""):
    return SimpleNamespace(rc=rc, stdout=stdout, stderr=stderr)


def _install_config(data_path, text="redaction:\n  additional_secret_key_names: [vault_pass]\n"):
    """Write the project build_stream_config.yml the live probe reads."""
    config = data_path / "build_stream" / "input" / "project_default" / "build_stream_config.yml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(text, encoding="utf-8")


def _use_app(monkeypatch, data_path, app_dir):
    """Run container probes with ``app_dir`` as the BuildStream app directory."""
    def fake_run_cmd(_host, cmd_key, **params):
        if cmd_key == "container_python":
            env = {**os.environ, "OMNIA_DATA_PATH": str(data_path), "PYTHONPATH": str(app_dir)}
            done = subprocess.run([sys.executable, "-c", params["code"]], cwd=app_dir, env=env,
                                  capture_output=True, text=True, check=False)
            return _result(done.returncode, done.stdout, done.stderr)
        if cmd_key == "systemctl_is_active":
            return _result(stdout=OK_UNITS[params["unit"]])
        return _result(stdout="started\nready\n")
    monkeypatch.setattr(rpf, "run_cmd", fake_run_cmd)


@pytest.fixture(name="local_container")
def local_container_fixture(monkeypatch, tmp_path):
    """Run probes with the repo's app code, like ``podman exec`` in the container."""
    _install_config(tmp_path)
    _use_app(monkeypatch, tmp_path, APP_DIR)


@pytest.mark.parametrize("check", [
    rpf.verify_baseline_shipped, rpf.verify_services_use_policy, rpf.verify_live_policy,
    rpf.verify_invalid_additions_isolated, rpf.verify_fail_closed,
    rpf.verify_audit_logs_use_policy,
])
def test_checks_pass_against_the_shipped_code(local_container, check):
    """Every check passes with the repo's policy code and baseline file."""
    del local_container
    result = check(None, {}, lambda _message: None)
    assert result["success"], result["failures"]
    assert result["fields"]


def test_live_probe_reports_one_output_per_probe_line(local_container):
    """The live probe redacts every synthetic probe line."""
    del local_container
    probe = rpf.run_probe(None, rpf.LIVE_POLICY_PROBE)
    assert probe["ok"]
    assert len(probe["data"]["probes"]) == len(rpf.PROBE_LINES)


def test_run_probe_reports_a_failed_probe_without_stdout():
    """A probe that prints no result line fails with the last stderr line."""
    run = rpf.run_cmd
    try:
        rpf.run_cmd = lambda *_a, **_k: _result(1, "noise", "Traceback\nImportError: boom")
        probe = rpf.run_probe(None, "x")
    finally:
        rpf.run_cmd = run
    assert not probe["ok"] and "ImportError: boom" in probe["error"] and "rc=1" in probe["error"]


def test_audit_check_fails_when_a_secret_reaches_the_log(monkeypatch):
    """A leaked synthetic value in the job log fails the audit check."""
    leaked = {"job_log": "password=hunter2-fvt <REDACTED_IP> <REDACTED_EMAIL>",  # gitleaks:allow
              "events_log": "password=***REDACTED*** <REDACTED>=x"}  # gitleaks:allow
    monkeypatch.setattr(rpf, "run_cmd", lambda *_a, **_k: _result(
        stdout=f"{rpf.RESULT_PREFIX}{json.dumps(leaked)}"))
    result = rpf.verify_audit_logs_use_policy(None, {}, lambda _message: None)
    assert not result["success"]
    text = " ".join(result["failures"])
    assert "hunter..." in text
    assert "<REDACTED>" in text and "password=***REDACTED***" in text  # gitleaks:allow


def test_services_check_fails_on_inactive_unit_and_policy_error(monkeypatch):
    """An inactive service or a RedactionPolicyError journal line fails the check."""
    def fake(_host, cmd_key, **params):
        if cmd_key == "systemctl_is_active":
            return _result(stdout="failed" if params["unit"] == rpf.BSM_SERVICE else "active")
        return _result(stdout="ok\nRedactionPolicyError: redaction baseline file is missing\n")
    monkeypatch.setattr(rpf, "run_cmd", fake)
    result = rpf.verify_services_use_policy(None, {}, lambda _message: None)
    assert not result["success"]
    assert any("failed" in item for item in result["failures"])
    assert sum("RedactionPolicyError" in item for item in result["failures"]) == 2


def test_fail_closed_fails_when_the_schema_version_check_is_removed(monkeypatch, tmp_path):
    """The schema_version case must exercise the version check, not the key check."""
    app = tmp_path / "app"
    shutil.copytree(APP_DIR, app, ignore=shutil.ignore_patterns("__pycache__"))
    policy = app / "core" / "logs" / "redaction_policy.py"
    source = policy.read_text(encoding="utf-8")
    assert "or version != SCHEMA_VERSION" in source
    policy.write_text(source.replace("or version != SCHEMA_VERSION", ""), encoding="utf-8")
    _use_app(monkeypatch, tmp_path, app)
    result = rpf.verify_fail_closed(None, {}, lambda _message: None)
    assert not result["success"]
    assert any("unsupported schema_version" in item for item in result["failures"])


def test_live_policy_fails_without_the_installed_config(monkeypatch, tmp_path):
    """A wrong project path (no build_stream_config.yml) is a failure, not 'no additions'."""
    _use_app(monkeypatch, tmp_path, APP_DIR)
    result = rpf.verify_live_policy(None, {}, lambda _message: None)
    assert not result["success"]
    assert any("does not exist" in item for item in result["failures"])


def test_live_policy_counts_loaded_pattern_rules(monkeypatch, tmp_path):
    """Configured valid patterns must load; a rejected one is reported, not silently dropped."""
    _install_config(tmp_path, "redaction:\n  additional_secret_patterns:\n"
                    "    - {id: acme-token, pattern: 'acme-[A-Za-z0-9]{16}'}\n")
    _use_app(monkeypatch, tmp_path, APP_DIR)
    result = rpf.verify_live_policy(None, {}, lambda _message: None)
    assert result["success"], result["failures"]
    assert any("1 of 1 configured entries loaded" in value for _, value in result["fields"])


def test_live_policy_fails_when_configured_patterns_do_not_load(monkeypatch):
    """Zero extra rules for a configured pattern fails (the old '<=' check passed it)."""
    live = {"config": "/x/build_stream_config.yml", "config_exists": True, "operator_errors": [],
            "configured_patterns": 2, "extra_rules": 0,
            "probes": [expected for _, _, _, expected in rpf.PROBE_LINES],
            "key_name_probes": {}}
    monkeypatch.setattr(rpf, "run_cmd", lambda *_a, **_k: _result(
        stdout=f"{rpf.RESULT_PREFIX}{json.dumps(live)}"))
    result = rpf.verify_live_policy(None, {}, lambda _message: None)
    assert not result["success"]
    assert any("expected 2" in item for item in result["failures"])


def test_failures_do_not_echo_unredacted_output(monkeypatch):
    """A leaked synthetic value is reported by name only, never repeated in the failure."""
    leaked = "password=hunter2-fvt"  # gitleaks:allow
    live = {"config": "/x/build_stream_config.yml", "config_exists": True, "operator_errors": [],
            "configured_patterns": 0, "extra_rules": 0,
            "probes": [leaked] + [e for _, _, _, e in rpf.PROBE_LINES[1:]],
            "key_name_probes": {"vault_pass": "vault_pass: fvt-value-77"}}
    monkeypatch.setattr(rpf, "run_cmd", lambda *_a, **_k: _result(
        stdout=f"{rpf.RESULT_PREFIX}{json.dumps(live)}"))
    result = rpf.verify_live_policy(None, {}, lambda _message: None)
    assert not result["success"]
    text = " ".join(result["failures"]) + " ".join(value for _, value in result["fields"])
    assert "hunter2-fvt" not in text and "fvt-value-77" not in text
    assert "password: a secret fragment is still present" in text
