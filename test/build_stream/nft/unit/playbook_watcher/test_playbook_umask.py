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

# pylint: disable=redefined-outer-name,protected-access,unused-argument,missing-function-docstring

"""Unit tests for the umask of the playbooks the watcher starts.

The systemd unit runs the watcher with UMask=0002 so its own files in the shared
setgid directories stay group-writable. Playbooks of every domain run through the
watcher, so the process that runs them must use 0022: what a playbook creates
without an explicit mode must not become group-writable.
"""

import importlib.util
import os
import stat
from pathlib import Path

import pytest

WATCHER_PATH = (
    Path(__file__).parents[5] / "src" / "build_stream" / "app"
    / "playbook-watcher" / "playbook_watcher_service.py"
)
UNIT_TEMPLATE = (
    Path(__file__).parents[5] / "src" / "build_stream" / "roles" / "deploy_bsm"
    / "templates" / "playbook_watcher.service.j2"
)

pytestmark = pytest.mark.unit


@pytest.fixture(scope="module")
def watcher():
    spec = importlib.util.spec_from_file_location("playbook_umask_test_watcher", WATCHER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def service_umask():
    """Run the test with the umask of the systemd unit."""
    previous = os.umask(0o002)
    yield
    os.umask(previous)


def _run(watcher, tmp_path, script):
    return watcher._run_playbook_with_redaction(
        ["sh", "-c", script], str(tmp_path), {"PATH": os.environ["PATH"]}, 30,
        tmp_path / "stage.log",
    )


def _mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def test_playbook_umask_is_not_group_writable(watcher):
    assert watcher.PLAYBOOK_UMASK == 0o022


def test_playbook_creates_files_without_group_write(watcher, tmp_path, service_umask):
    assert _run(watcher, tmp_path, "touch made_file; mkdir made_dir") == 0
    assert _mode(tmp_path / "made_file") == 0o644
    assert _mode(tmp_path / "made_dir") == 0o755


def test_watcher_own_files_keep_the_service_umask(watcher, tmp_path, service_umask):
    own = tmp_path / "watcher_file"
    own.touch()
    assert _run(watcher, tmp_path, "true") == 0
    assert _mode(own) == 0o664
    assert os.umask(0o002) == 0o002


def test_explicit_modes_of_a_playbook_are_unchanged(watcher, tmp_path, service_umask):
    assert _run(watcher, tmp_path, "mkdir d && chmod 2770 d") == 0
    assert _mode(tmp_path / "d") == 0o2770


def test_unit_keeps_the_service_umask_for_the_watcher_itself():
    unit = UNIT_TEMPLATE.read_text(encoding="utf-8")
    assert "UMask=0002" in unit
    assert "PLAYBOOK_UMASK" in unit
