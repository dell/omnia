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

"""The certificate vault key must not sit in the group-writable Build Stream input directory.

``deploy_bsm`` sets ``repo_manager/input/<project>`` to ``root:<gid> 2775`` so the API container
can upload files. ``generate_vault_key`` rejects a group-writable directory, so the key lives in
a private directory and a key left in the input directory by an earlier release is moved.
"""

import os
import stat

import pytest

import source_loader  # noqa: F401  # pylint: disable=unused-import

# pylint: disable=wrong-import-position,import-error
from ansible.module_utils.repo_manager import common_functions  # noqa: E402

KEY_NAME = ".local_repo_credentials_key"
INPUT_MODE_AFTER_DEPLOY_BSM = 0o2775
KEY_TEXT = "abcdefghijklmnopqrstuvwxyz012345\n"


@pytest.fixture(name="layout")
def fixture_layout(tmp_path):
    """Input directory as deploy_bsm leaves it, and the private data directory beside it."""
    input_dir = tmp_path / "repo_manager" / "input" / "project"
    input_dir.mkdir(parents=True)
    os.chmod(input_dir, INPUT_MODE_AFTER_DEPLOY_BSM)
    data_dir = tmp_path / "repo_manager" / ".data"
    return input_dir, data_dir


def _mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def test_key_in_group_writable_input_directory_is_rejected(layout):
    """This is the failure the review reproduced: the key cannot live in the input directory."""
    input_dir, _ = layout
    assert common_functions.generate_vault_key(str(input_dir / KEY_NAME)) is None


def test_key_in_private_data_directory_is_created_with_mode_0600(layout):
    """The key is created, with its directory, where nobody else can write."""
    _, data_dir = layout
    key_path = str(data_dir / KEY_NAME)

    assert common_functions.generate_vault_key(key_path) == key_path
    assert _mode(data_dir) == 0o700
    assert _mode(key_path) == 0o600
    assert len((data_dir / KEY_NAME).read_text(encoding="ascii").strip()) == 32


def test_existing_private_key_is_reused(layout):
    """A second call returns the same key."""
    _, data_dir = layout
    key_path = str(data_dir / KEY_NAME)
    common_functions.generate_vault_key(key_path)
    first = (data_dir / KEY_NAME).read_text(encoding="ascii")

    assert common_functions.generate_vault_key(key_path) == key_path
    assert (data_dir / KEY_NAME).read_text(encoding="ascii") == first


def test_legacy_key_is_moved_with_its_content(layout):
    """Certificates encrypted with the old key stay readable after the key moves."""
    input_dir, data_dir = layout
    legacy = input_dir / KEY_NAME
    legacy.write_text(KEY_TEXT, encoding="ascii")
    os.chmod(legacy, 0o600)
    key_path = str(data_dir / KEY_NAME)

    assert common_functions.migrate_legacy_vault_key(str(legacy), key_path) is True
    assert not legacy.exists()
    assert (data_dir / KEY_NAME).read_text(encoding="ascii") == KEY_TEXT
    assert _mode(key_path) == 0o600
    assert common_functions.generate_vault_key(key_path) == key_path


def test_existing_private_key_wins_over_legacy_key(layout):
    """A key that is already in the private directory is never replaced."""
    input_dir, data_dir = layout
    key_path = str(data_dir / KEY_NAME)
    common_functions.generate_vault_key(key_path)
    private = (data_dir / KEY_NAME).read_text(encoding="ascii")
    legacy = input_dir / KEY_NAME
    legacy.write_text(KEY_TEXT, encoding="ascii")
    os.chmod(legacy, 0o600)

    assert common_functions.migrate_legacy_vault_key(str(legacy), key_path) is False
    assert (data_dir / KEY_NAME).read_text(encoding="ascii") == private
    assert legacy.exists()


def test_nothing_to_move_when_there_is_no_legacy_key(layout):
    """A new deployment has no key in the input directory."""
    input_dir, data_dir = layout

    assert common_functions.migrate_legacy_vault_key(
        str(input_dir / KEY_NAME), str(data_dir / KEY_NAME)) is False
    assert not data_dir.exists()


def test_legacy_key_writable_by_the_group_is_not_trusted(layout):
    """A key the API container could have changed is not carried over."""
    input_dir, data_dir = layout
    legacy = input_dir / KEY_NAME
    legacy.write_text(KEY_TEXT, encoding="ascii")
    os.chmod(legacy, 0o660)

    with pytest.raises(PermissionError):
        common_functions.migrate_legacy_vault_key(str(legacy), str(data_dir / KEY_NAME))
    assert not (data_dir / KEY_NAME).exists()
    assert legacy.exists()


def test_legacy_key_symlink_is_not_followed(layout, tmp_path):
    """A symlink in the input directory cannot point the migration at another file."""
    input_dir, data_dir = layout
    target = tmp_path / "other"
    target.write_text(KEY_TEXT, encoding="ascii")
    os.chmod(target, 0o600)
    (input_dir / KEY_NAME).symlink_to(target)

    with pytest.raises(OSError):
        common_functions.migrate_legacy_vault_key(
            str(input_dir / KEY_NAME), str(data_dir / KEY_NAME))
    assert not (data_dir / KEY_NAME).exists()
