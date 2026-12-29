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

"""theme_result must fail the theme pipeline when the theme failed, after it kept the verdict.

Run from this folder: ``python3 -m pytest test_svt_ci.py``. Nothing reaches an OIM: the SSH
helper is replaced by a recorder.
"""

import json

import pytest

import svt_ci

THEME = "catalog_build"
RUN = {"run_id": "svt-1", "report_path": "reports/svt-1", "report_name": "report"}


@pytest.fixture(name="env")
def _env(monkeypatch, tmp_path):
    """Run theme_result in a temp folder; return the list of (command, stdin) sent to the OIM."""
    sent = []

    def remote(command, stdin=None, **_kwargs):
        sent.append((command, stdin))
        return 0, b""

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SVT_JOB_ORDER", "catalog_01,theme_result")
    monkeypatch.setattr(svt_ci, "STATE_DIR", str(tmp_path))
    monkeypatch.setattr(svt_ci, "remote", remote)
    monkeypatch.setattr(svt_ci, "_theme", lambda: THEME)
    monkeypatch.setattr(svt_ci, "_group_dir", lambda: "/group")
    monkeypatch.setattr(svt_ci, "_ci_dir", lambda: "/ci")
    monkeypatch.delenv("SVT_TARGET_IP", raising=False)
    return sent, tmp_path


def _run(monkeypatch, env, statuses, started=True):
    """Call theme_result with the job ``statuses``; return (rc, record written on the OIM)."""
    sent, path = env
    if started:
        (path / "run.json").write_text(json.dumps(RUN), encoding="utf-8")
    monkeypatch.setattr(svt_ci, "_job_statuses", lambda: statuses)
    rc = svt_ci.theme_result()
    records = [json.loads(stdin) for _, stdin in sent if stdin]
    return rc, records[0] if records else {}


def test_passed_theme_succeeds(monkeypatch, env):
    """Every stage passed: the job passes and the record says PASSED."""
    rc, record = _run(monkeypatch, env, {"catalog_01": "success"})
    assert rc == 0
    assert record["verdict"] == "PASSED" and not record["problems"]


@pytest.mark.parametrize("status", ["failed", "canceled"])
def test_failed_stage_fails_the_job(monkeypatch, env, status):
    """A failed or canceled stage fails the job, so the theme trigger does not show green."""
    rc, record = _run(monkeypatch, env, {"catalog_01": status})
    assert rc == 1
    assert record["verdict"] == "FAILED"
    assert record["problems"] == [f"catalog_01 {status}"]


def test_missing_run_fails_the_job(monkeypatch, env):
    """No SVT run was started: the job fails and says so."""
    rc, record = _run(monkeypatch, env, {"catalog_01": "success"}, started=False)
    assert rc == 1
    assert record["problems"] == ["no SVT run was started"]


def test_verdict_is_kept_before_the_job_fails(monkeypatch, env):
    """The record the cluster summary reads is written even though the job fails."""
    sent, _ = env
    rc, _ = _run(monkeypatch, env, {"catalog_01": "failed"})
    assert rc == 1
    assert any("theme_catalog_build.json" in command for command, _ in sent)
