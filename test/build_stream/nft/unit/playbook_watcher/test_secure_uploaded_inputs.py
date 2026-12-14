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

# pylint: disable=redefined-outer-name,protected-access

"""Unit tests for securing API-uploaded playbook inputs before a root run.

The unprivileged API container uploads playbook inputs. Playbooks run as root
and some validators reject inputs that are not root-owned or that are
group-writable, so the watcher fixes ownership and mode right before every
playbook, without ever following links planted by the container.
"""

import importlib.util
import inspect
import os
import stat
from pathlib import Path

import pytest

WATCHER_PATH = (
    Path(__file__).parents[5] / "src" / "build_stream" / "app"
    / "playbook-watcher" / "playbook_watcher_service.py"
)
SPEC = importlib.util.spec_from_file_location("secure_inputs_test_watcher", WATCHER_PATH)
WATCHER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(WATCHER)

pytestmark = pytest.mark.unit

API_UID = 10001


@pytest.fixture
def data(tmp_path, monkeypatch):
    """A temporary OMNIA_DATA_PATH with the upload directories created."""
    monkeypatch.setattr(WATCHER, "OMNIA_DATA_PATH", str(tmp_path))
    monkeypatch.setenv("OMNIA_PROJECT_NAME", "p1")
    for relative in ("catalog", "orchestrator/input/p1", "repo_manager/input/p1",
                     "image_build_manager/input/p1", "build_stream/build_stream_root/input/p1"):
        (tmp_path / relative).mkdir(parents=True)
    return tmp_path


@pytest.fixture
def chowned(monkeypatch):
    """Report every file as owned by the API user and record fchown calls."""
    real_fstat = os.fstat

    def fake_fstat(fd):
        fields = list(real_fstat(fd))
        fields[4] = API_UID
        return os.stat_result(fields)

    calls = []
    monkeypatch.setattr(os, "fstat", fake_fstat)
    monkeypatch.setattr(os, "fchown", lambda fd, uid, gid: calls.append((uid, gid)))
    return calls


def _mode(path):
    return stat.S_IMODE(os.lstat(path).st_mode)


def _file(path, mode):
    path.write_text("x")
    os.chmod(path, mode)
    return path


@pytest.mark.parametrize(
    ("before", "after"),
    [(0o664, 0o640), (0o644, 0o640), (0o666, 0o640), (0o640, 0o640), (0o600, 0o600), (0o660, 0o640)],
)
def test_uploaded_input_loses_group_write_and_other_access(data, chowned, before, after):
    """The PXE mapping validator rejects group-write and any other access."""
    target = _file(data / "orchestrator/input/p1/pxe_mapping_file.csv", before)

    WATCHER.secure_uploaded_inputs()

    assert _mode(target) == after
    assert _mode(target) & (stat.S_IWGRP | stat.S_IRWXO) == 0


def test_api_owned_input_is_chowned_to_root_keeping_the_group(data, chowned):
    """Ownership moves to root (uid 0) and the group is left unchanged (-1)."""
    _file(data / "orchestrator/input/p1/pxe_mapping_file.csv", 0o644)

    WATCHER.secure_uploaded_inputs()

    assert chowned == [(0, -1)]


def test_root_owned_input_is_not_chowned(data, monkeypatch):
    """Files that are already root-owned are only mode-checked."""
    target = _file(data / "orchestrator/input/p1/network_spec.yml", 0o664)
    real_fstat = os.fstat

    def root_fstat(fd):
        fields = list(real_fstat(fd))
        fields[4] = 0
        return os.stat_result(fields)

    calls = []
    monkeypatch.setattr(os, "fstat", root_fstat)
    monkeypatch.setattr(os, "fchown", lambda *a: calls.append(a))

    WATCHER.secure_uploaded_inputs()

    assert not calls and _mode(target) == 0o640


def test_every_upload_directory_is_covered(data, chowned):
    """Catalog, all three domain input dirs and the shared input dir are secured."""
    targets = [
        _file(data / relative, 0o664) for relative in (
            "catalog/catalog_rhel.json", "orchestrator/input/p1/a.yml",
            "repo_manager/input/p1/b.yml", "image_build_manager/input/p1/c.yml",
            "build_stream/build_stream_root/input/p1/d.yml",
        )
    ]

    WATCHER.secure_uploaded_inputs()

    assert all(_mode(path) == 0o640 for path in targets)


def test_files_outside_the_upload_directories_are_untouched(data, chowned):
    """Nothing outside the known upload directories is modified."""
    (data / "other").mkdir()
    outside = _file(data / "other" / "keep.yml", 0o664)

    WATCHER.secure_uploaded_inputs()

    assert _mode(outside) == 0o664


def test_symlink_planted_by_the_container_is_not_followed(data, chowned, tmp_path_factory):
    """A link to another file must not get that file's mode or owner changed."""
    victim = _file(tmp_path_factory.mktemp("victim") / "secret", 0o666)
    os.symlink(victim, data / "orchestrator/input/p1/link.yml")

    WATCHER.secure_uploaded_inputs()

    assert _mode(victim) == 0o666
    assert not chowned


def test_hard_linked_file_is_skipped(data, chowned, tmp_path_factory):
    """A file with more than one hard link is never modified."""
    victim = _file(tmp_path_factory.mktemp("victim") / "secret", 0o666)
    os.link(victim, data / "orchestrator/input/p1/hard.yml")

    WATCHER.secure_uploaded_inputs()

    assert _mode(victim) == 0o666
    assert not chowned


def test_directories_and_missing_upload_dirs_are_ignored(data, chowned):
    """Sub-directories are skipped and absent upload directories do not fail."""
    (data / "orchestrator/input/p1/sub").mkdir()
    os.chmod(data / "orchestrator/input/p1/sub", 0o777)
    (data / "catalog").rmdir()

    WATCHER.secure_uploaded_inputs()

    assert _mode(data / "orchestrator/input/p1/sub") == 0o777


def test_invalid_project_name_falls_back_to_default_directory(data, chowned, monkeypatch):
    """An unsafe OMNIA_PROJECT_NAME cannot steer the watcher to another path."""
    monkeypatch.setenv("OMNIA_PROJECT_NAME", "../../etc")
    (data / "orchestrator/input/project_default").mkdir()
    target = _file(data / "orchestrator/input/project_default/x.yml", 0o664)

    WATCHER.secure_uploaded_inputs()

    assert _mode(target) == 0o640


def test_inputs_are_secured_before_the_playbook_is_launched():
    """execute_playbook secures the uploads before it builds and runs the command."""
    source = inspect.getsource(WATCHER.execute_playbook)
    assert "secure_uploaded_inputs()" in source
    assert source.index("secure_uploaded_inputs()") < source.index("_run_playbook_with_redaction")
