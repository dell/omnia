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


@pytest.fixture(name="local_container")
def local_container_fixture(monkeypatch, tmp_path):
    """Run probes with the repo's app code, like ``podman exec`` in the container."""
    def fake_run_cmd(_host, cmd_key, **params):
        if cmd_key == "container_python":
            env = {**os.environ, "OMNIA_DATA_PATH": str(tmp_path), "PYTHONPATH": str(APP_DIR)}
            done = subprocess.run([sys.executable, "-c", params["code"]], cwd=APP_DIR, env=env,
                                  capture_output=True, text=True, check=False)
            return _result(done.returncode, done.stdout, done.stderr)
        if cmd_key == "systemctl_is_active":
            return _result(stdout=OK_UNITS[params["unit"]])
        return _result(stdout="started\nready\n")
    monkeypatch.setattr(rpf, "run_cmd", fake_run_cmd)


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
    assert "hunter2" in text or "hunter" in text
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
