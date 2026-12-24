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

"""Unit tests of the cleanup gate of the cluster pipeline (``failed_cleanups``).

A cleanup or cleanup test you retry is judged by its newest attempt. The jobs that ran after
its failed attempt carry the old ``failed`` status file in their artifacts, so the status
files alone would keep a passed retry blocked (and a stale pass would hide a failed retry).
"""

import json

import pytest

import pipeline_ci


@pytest.fixture(name="status_dir")
def _status_dir(tmp_path, monkeypatch):
    """Run in a temp folder; return a writer of the status files the jobs leave."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TOLERATE_FAILURES", "")

    def write(**jobs):
        folder = tmp_path / pipeline_ci.STATUS_DIR / "1633"
        folder.mkdir(parents=True, exist_ok=True)
        for name, status in jobs.items():
            (folder / f"{name}.json").write_text(
                json.dumps({"name": name, "status": status, "url": f"https://x/{name}"}),
                encoding="utf-8")

    return write


def _api(monkeypatch, **jobs):
    """Replace the GitLab API with the newest attempt of every job ({} = API not readable)."""
    monkeypatch.setattr(
        pipeline_ci, "_api_job_details",
        lambda: [{"name": name, "status": status} for name, status in jobs.items()])


def test_retry_that_passed_is_not_held_back_by_the_stale_status_file(status_dir, monkeypatch):
    """A failed test you retried and that passed no longer blocks the cleanup gate."""
    status_dir(test_cleanup_build_stream="failed", cleanup_build_stream="success")
    _api(monkeypatch, test_cleanup_build_stream="success", cleanup_build_stream="success")

    assert pipeline_ci.failed_cleanups() == []


def test_retry_that_failed_again_blocks_even_with_a_stale_pass(status_dir, monkeypatch):
    """A newest attempt that failed blocks, whatever an older status file says."""
    status_dir(test_cleanup_utils="success")
    _api(monkeypatch, test_cleanup_utils="failed")

    assert pipeline_ci.failed_cleanups() == ["test_cleanup_utils"]


def test_jobs_that_run_later_are_not_judged(status_dir, monkeypatch):
    """The API lists the later jobs too: a failed test_cleanup_omnia must not stop cleanup_omnia."""
    status_dir(cleanup_utils="success")
    _api(monkeypatch, cleanup_utils="success", cleanup_omnia="running", test_cleanup_omnia="failed")

    assert pipeline_ci.failed_cleanups() == []


def test_status_files_decide_when_the_api_cannot_be_read(status_dir, monkeypatch):
    """Without API access the behavior is the same as before: the status files decide."""
    status_dir(test_cleanup_discovery="failed", cleanup_discovery="success")
    _api(monkeypatch)

    assert pipeline_ci.failed_cleanups() == ["test_cleanup_discovery"]


def test_only_cleanup_jobs_count(status_dir, monkeypatch):
    """A failed domain job or test is not a failed cleanup."""
    status_dir(orchestrator="failed", test_orchestrator="failed", cleanup_omnia="success")
    _api(monkeypatch, orchestrator="failed", test_orchestrator="failed", cleanup_omnia="success")

    assert pipeline_ci.failed_cleanups() == []


def test_tolerated_failure_does_not_count(status_dir, monkeypatch):
    """A job named in TOLERATE_FAILURES may fail without blocking the install."""
    monkeypatch.setenv("TOLERATE_FAILURES", "test_cleanup_telemetry")
    status_dir(test_cleanup_telemetry="failed", test_cleanup_utils="failed")
    _api(monkeypatch, test_cleanup_telemetry="failed", test_cleanup_utils="failed")

    assert pipeline_ci.failed_cleanups() == ["test_cleanup_utils"]
