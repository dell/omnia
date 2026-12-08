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

# pylint: disable=redefined-outer-name,protected-access,unused-argument

"""Unit tests for the playbook-watcher queue sharing with the non-root API.

The API container runs as an unprivileged GID. ``QUEUE_SHARED_GID`` opens only
the queue directories the container must use; everything else stays root-only,
and the watcher must not reset those modes on restart.
"""

import importlib.util
import json
import os
import stat
from pathlib import Path

import pytest

WATCHER_PATH = (
    Path(__file__).parents[5] / "src" / "build_stream" / "app"
    / "playbook-watcher" / "playbook_watcher_service.py"
)

pytestmark = pytest.mark.unit

GID = 10001


def _load_watcher(monkeypatch, gid_value=None):
    """Load a fresh watcher module with QUEUE_SHARED_GID set to ``gid_value``."""
    if gid_value is None:
        monkeypatch.delenv("QUEUE_SHARED_GID", raising=False)
    else:
        monkeypatch.setenv("QUEUE_SHARED_GID", gid_value)
    spec = importlib.util.spec_from_file_location(
        "queue_shared_gid_test_watcher", WATCHER_PATH
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


@pytest.fixture
def queue(tmp_path, monkeypatch):
    """Point a freshly loaded watcher at a temporary queue and record chown."""

    def build(gid_value):
        watcher = _load_watcher(monkeypatch, gid_value)
        base = tmp_path / "playbook_queue"
        monkeypatch.setattr(watcher, "QUEUE_BASE", base)
        monkeypatch.setattr(watcher, "REQUESTS_DIR", base / "requests")
        monkeypatch.setattr(watcher, "RESULTS_DIR", base / "results")
        monkeypatch.setattr(watcher, "PROCESSING_DIR", base / "processing")
        monkeypatch.setattr(watcher, "ARCHIVE_DIR", base / "archive")
        monkeypatch.setattr(watcher, "HOST_LOG_BASE_DIR", tmp_path / "log")
        chowned = []
        monkeypatch.setattr(os, "chown", lambda p, u, g: chowned.append((Path(p), u, g)))
        monkeypatch.setattr(os, "fchown", lambda fd, u, g: chowned.append((fd, u, g)))
        return watcher, base, chowned

    return build


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("abc", None),
        ("-1", None),
        ("10001", GID),
        (" 10001 ", GID),
    ],
)
def test_queue_shared_gid_parsing(monkeypatch, raw, expected):
    """Only a plain non-negative integer enables sharing; anything else disables it."""
    assert _load_watcher(monkeypatch, raw).QUEUE_SHARED_GID == expected


def test_queue_stays_root_only_without_shared_gid(queue):
    """Without a shared GID every queue directory is 0700 and no chown happens."""
    watcher, base, chowned = queue(None)

    watcher.ensure_directories()

    for sub in ("", "requests", "results", "processing", "archive",
                "archive/requests", "archive/results"):
        assert _mode(base / sub) == 0o700, sub
    assert not chowned


def test_only_needed_directories_are_shared_with_the_api_group(queue):
    """requests/results/archive/results are 2770, base/archive 0710, the rest 0700."""
    watcher, base, chowned = queue(str(GID))

    watcher.ensure_directories()

    expected = {
        "": 0o710,
        "requests": 0o2770,
        "results": 0o2770,
        "archive": 0o710,
        "archive/results": 0o2770,
        "processing": 0o700,
        "archive/requests": 0o700,
    }
    for sub, mode in expected.items():
        assert _mode(base / sub) == mode, sub
    assert {path for path, _, _ in chowned} == {
        base, base / "requests", base / "results", base / "archive",
        base / "archive" / "results",
    }
    assert all(uid == -1 and gid == GID for _, uid, gid in chowned)


def test_restart_does_not_reset_shared_modes(queue):
    """Running ensure_directories again keeps the shared layout intact."""
    watcher, base, _ = queue(str(GID))

    watcher.ensure_directories()
    watcher.ensure_directories()

    assert _mode(base / "requests") == 0o2770
    assert _mode(base / "processing") == 0o700


@pytest.mark.parametrize(
    ("gid_value", "mode"), [(None, 0o600), (str(GID), 0o640)]
)
def test_result_file_mode_follows_shared_gid(queue, gid_value, mode):
    """Results are group-readable only when the API group is configured."""
    watcher, base, chowned = queue(gid_value)
    watcher.ensure_directories()

    assert watcher.write_result_file({"job_id": "job-1", "status": "success"}, "r.json")

    result = base / "results" / "r.json"
    assert _mode(result) == mode
    assert json.loads(result.read_text())["job_id"] == "job-1"
    result_chowns = [c for c in chowned if isinstance(c[0], int)]
    assert bool(result_chowns) == (gid_value is not None)
    assert all(gid == GID for _, _, gid in result_chowns)
