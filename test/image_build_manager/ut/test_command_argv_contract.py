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
# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-INPUT-001.3
# ****

"""Regression tests for SEC-05 (command variables must not be string-interpolated).

Verifies that, in the compute image build tasks:
- Every ansible.builtin.command task passes its arguments as an argv list
- Templated values are never embedded in a command string (CWE-78)
"""

import re
from pathlib import Path

import pytest
import yaml

_SRC_ROOT = Path(__file__).resolve().parents[3] / "src" / "image_build_manager"
_TASKS_DIR = _SRC_ROOT / "roles" / "build_os_images" / "tasks"
_COMPUTE_TASK_FILES = [
    _TASKS_DIR / "build_compute_image_aarch64.yml",
    _TASKS_DIR / "build_compute_image_x86_64.yml",
]


def _iter_tasks(tasks: list[dict]):
    for task in tasks:
        if "block" in task:
            yield from _iter_tasks(task["block"])
        else:
            yield task


_SINGLE_EXPR = re.compile(r"\{\{\s*\w+\s*\}\}")


def _is_argv(argv) -> bool:
    """True for an argv list, or a single template expression that renders to one."""
    return isinstance(argv, list) or (isinstance(argv, str) and _SINGLE_EXPR.fullmatch(argv) is not None)


def _command_tasks(path: Path) -> list[dict]:
    with open(path, "r", encoding="utf-8") as f:
        tasks = list(_iter_tasks(yaml.safe_load(f)))
    found = [t for t in tasks if "ansible.builtin.command" in t]
    assert found, f"{path.name}: no ansible.builtin.command tasks found"
    return found


@pytest.mark.parametrize("path", _COMPUTE_TASK_FILES, ids=lambda p: p.name)
def test_command_tasks_use_argv_list(path: Path) -> None:
    """Command tasks must pass arguments as an argv list, never a string."""
    for task in _command_tasks(path):
        args = task["ansible.builtin.command"]
        assert isinstance(args, dict) and _is_argv(args.get("argv")), (
            f"{path.name}: task '{task.get('name')}' must use an argv list"
        )


@pytest.mark.parametrize("path", _COMPUTE_TASK_FILES, ids=lambda p: p.name)
def test_command_tasks_do_not_template_command_strings(path: Path) -> None:
    """No command string may contain a templated value (SEC-05 / CWE-78)."""
    for task in _command_tasks(path):
        args = task["ansible.builtin.command"]
        if isinstance(args, str):
            assert "{{" not in args, f"{path.name}: task '{task.get('name')}' templates a command string"
        elif isinstance(args, dict) and isinstance(args.get("cmd"), str):
            assert "{{" not in args["cmd"], f"{path.name}: task '{task.get('name')}' templates a command string"


@pytest.mark.parametrize("path", _COMPUTE_TASK_FILES, ids=lambda p: p.name)
def test_s3_backup_argv_keeps_source_and_destination_separate(path: Path) -> None:
    """The S3 backup passes source and destination as separate argv elements."""
    backup = [t for t in _command_tasks(path) if "Backup" in str(t.get("name", ""))]
    assert len(backup) == 1, f"{path.name}: expected exactly one S3 backup command task"
    argv = backup[0]["ansible.builtin.command"]["argv"]
    assert argv == ["s3cmd", "cp", "--recursive", "{{ _s3_src }}", "{{ _s3_dst }}"]
