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

# pylint: disable=protected-access

"""Unit tests for the atomic write of uploaded playbook inputs.

The API container is unprivileged and the watcher keeps uploaded inputs
root-owned and not group-writable, so an upload must replace the file rather
than rewrite it in place.
"""

import os
import stat

import pytest

from orchestrator.upload.use_cases import upload_files as upload_module

pytestmark = pytest.mark.unit

write = upload_module.UploadFilesUseCase._write_to_directory


def test_upload_replaces_the_file_instead_of_rewriting_it(tmp_path):
    """A new inode proves the existing (possibly read-only) file was replaced."""
    target = tmp_path / "pxe_mapping_file.csv"
    target.write_text("old")
    os.chmod(target, 0o440)
    inode = target.stat().st_ino

    write(tmp_path, "pxe_mapping_file.csv", b"new")

    assert target.read_bytes() == b"new"
    assert target.stat().st_ino != inode


def test_uploaded_file_is_not_world_or_group_writable(tmp_path):
    """New files are 0640 so the validator-facing mode is safe from the start."""
    write(tmp_path, "network_spec.yml", b"data")

    assert stat.S_IMODE((tmp_path / "network_spec.yml").stat().st_mode) == 0o640


def test_creates_missing_directory_and_leaves_no_temp_file(tmp_path):
    """The directory is created and only the final file remains."""
    directory = tmp_path / "orchestrator" / "input"

    write(directory, "omnia_config.yml", b"data")

    assert [p.name for p in directory.iterdir()] == ["omnia_config.yml"]


def test_failed_write_keeps_the_old_file_and_cleans_up(tmp_path, monkeypatch):
    """If the replace fails the previous content survives and no temp file is left."""
    target = tmp_path / "storage_config.yml"
    target.write_text("old")

    def boom(*_args):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)

    with pytest.raises(OSError, match="disk full"):
        write(tmp_path, "storage_config.yml", b"new")

    assert target.read_text() == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["storage_config.yml"]
