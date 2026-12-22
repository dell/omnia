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

# pylint: disable=redefined-outer-name

"""Unit tests for Slurm backup cleanup path confinement and NFS server quoting.

CG-81/124-128/847/857-858/909: Verifies that:
1. The cleanup playbook confines local backup paths (rejects /, /tmp, symlinks).
2. NFS server names are safely quoted in shell grep commands (grep -F + quote).
3. Symlinked backup directories are excluded from cleanup.
"""

from pathlib import Path

import yaml
import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
CLEANUP_PLAYBOOK = (
    REPO_ROOT
    / "src"
    / "utils"
    / "playbooks"
    / "slurm_config_util"
    / "cleanup_slurm_config_backups.yml"
)
NFS_VALIDATION_TASKS = (
    REPO_ROOT
    / "src"
    / "utils"
    / "roles"
    / "validate_install_os_config"
    / "tasks"
    / "main.yml"
)


def _load_yaml_docs(path: Path) -> list:
    """Load all YAML documents from a file."""
    with open(path, "r", encoding="utf-8") as fh:
        return list(yaml.safe_load_all(fh))


def _flatten_tasks(tasks: list) -> list:
    """Recursively flatten block/rescue/always into a flat task list."""
    flat = []
    if not isinstance(tasks, list):
        return flat
    for task in tasks:
        if not isinstance(task, dict):
            continue
        flat.append(task)
        for key in ("block", "rescue", "always"):
            if key in task and isinstance(task[key], list):
                flat.extend(_flatten_tasks(task[key]))
    return flat


@pytest.fixture(scope="module")
def cleanup_tasks():
    """Return flattened tasks from the cleanup playbook."""
    docs = _load_yaml_docs(CLEANUP_PLAYBOOK)
    all_tasks = []
    for doc in docs:
        if isinstance(doc, list):
            for play in doc:
                if isinstance(play, dict):
                    all_tasks.extend(_flatten_tasks(play.get("tasks", [])))
                    all_tasks.extend(_flatten_tasks(play.get("pre_tasks", [])))
                    all_tasks.extend(_flatten_tasks(play.get("post_tasks", [])))
        elif isinstance(doc, dict):
            all_tasks.extend(_flatten_tasks(doc.get("tasks", [])))
            all_tasks.extend(_flatten_tasks(doc.get("pre_tasks", [])))
            all_tasks.extend(_flatten_tasks(doc.get("post_tasks", [])))
    return all_tasks


@pytest.fixture(scope="module")
def nfs_validation_tasks():
    """Return flattened tasks from NFS validation."""
    docs = _load_yaml_docs(NFS_VALIDATION_TASKS)
    all_tasks = []
    for doc in docs:
        if isinstance(doc, list):
            for item in doc:
                if isinstance(item, dict):
                    all_tasks.extend(_flatten_tasks([item]))
        elif isinstance(doc, dict):
            all_tasks.extend(_flatten_tasks(doc.get("tasks", [])))
    return all_tasks


class TestPathConfinement:
    """Verify local backup path confinement tasks exist."""

    def test_absolute_path_check_exists(self, cleanup_tasks):
        """Verify that the cleanup playbook checks that local path is absolute."""
        names = [t.get("name", "") for t in cleanup_tasks]
        assert any("not absolute" in n.lower() for n in names), (
            "Cleanup playbook must check that local backup path is absolute"
        )

    def test_canonical_path_resolution_exists(self, cleanup_tasks):
        """Verify that canonical path is resolved using realpath -m."""
        names = [t.get("name", "") for t in cleanup_tasks]
        assert any("canonical" in n.lower() or "realpath" in n.lower() for n in names), (
            "Cleanup playbook must resolve canonical path using realpath"
        )

    def test_system_critical_directory_rejection_exists(self, cleanup_tasks):
        """Verify that system-critical directories are rejected."""
        names = [t.get("name", "") for t in cleanup_tasks]
        assert any(
            "system-critical" in n.lower() or "critical directory" in n.lower()
            for n in names
        ), "Cleanup playbook must reject system-critical directories"

    def test_symlink_attack_check_exists(self, cleanup_tasks):
        """Verify that symlink attacks on local workspace are detected and blocked."""
        names = [t.get("name", "") for t in cleanup_tasks]
        assert any(
            "symlink" in n.lower()
            for n in names
            if "local backup workspace" in n.lower()
            or "backup workspace is a symlink" in n.lower()
        ), "Cleanup playbook must check for symlink attacks on local workspace"

    def test_symlinked_children_excluded_from_removal(self, cleanup_tasks):
        """Verify that the find/filter step excludes symlinked directories."""
        filter_tasks = [
            t for t in cleanup_tasks
            if t.get("name", "") and "legitimate" in t.get("name", "").lower()
        ]
        assert len(filter_tasks) >= 1, (
            "Cleanup playbook must filter backup directories to exclude symlinks"
        )


class TestNfsServerQuoting:
    """CG-81: NFS server name must be safely quoted in shell commands."""

    def test_nfs_grep_uses_fixed_string(self, nfs_validation_tasks):
        """grep -F prevents regex interpretation of NFS server name."""
        shell_tasks = [
            t for t in nfs_validation_tasks
            if "ansible.builtin.shell" in t
            and "nfs" in t.get("name", "").lower()
            and "mount" in str(t.get("ansible.builtin.shell", "")).lower()
        ]
        assert len(shell_tasks) >= 1, "Expected at least one NFS mount check shell task"
        for task in shell_tasks:
            shell_content = str(task.get("ansible.builtin.shell", ""))
            assert "grep -F" in shell_content, (
                f"NFS mount check must use 'grep -F' for fixed-string matching, "
                f"got: {shell_content}"
            )

    def test_nfs_server_uses_quote_filter(self, nfs_validation_tasks):
        """The _nfs_server variable must use the | quote Jinja filter."""
        shell_tasks = [
            t for t in nfs_validation_tasks
            if "ansible.builtin.shell" in t
            and "nfs" in t.get("name", "").lower()
            and "mount" in str(t.get("ansible.builtin.shell", "")).lower()
        ]
        for task in shell_tasks:
            shell_content = str(task.get("ansible.builtin.shell", ""))
            assert "quote" in shell_content, (
                f"NFS server variable must use | quote filter, got: {shell_content}"
            )
