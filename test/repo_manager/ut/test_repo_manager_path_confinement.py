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

"""Unit tests for repo_manager path confinement (CG-102, 103, 104, 133, 134)."""

import os
from pathlib import Path
import pytest
import yaml

import source_loader  # noqa: F401

from plugins.modules import pulp_cleanup

REPO_ROOT = Path(__file__).resolve().parents[3]
LOAD_CONFIG_TASKS = (
    REPO_ROOT
    / "src"
    / "repo_manager"
    / "roles"
    / "repo_manager_setup"
    / "tasks"
    / "load_config.yml"
)


def _load_tasks(path: Path) -> list:
    with open(path, "r", encoding="utf-8") as f:
        docs = list(yaml.safe_load_all(f))
    tasks = []
    for doc in docs:
        if isinstance(doc, list):
            tasks.extend(doc)
        elif isinstance(doc, dict):
            tasks.append(doc)
    return tasks


class TestLoadConfigPathConfinement:
    """CG-102, CG-103: load_config.yml must reject system root directories."""

    def test_runtime_dir_denylist_includes_critical_roots(self):
        tasks = _load_tasks(LOAD_CONFIG_TASKS)
        validate_task = next(
            t for t in tasks if t.get("name") == "Validate resolved Repo Manager paths"
        )
        assert_conds = validate_task.get("ansible.builtin.assert", {}).get("that", [])
        denylist_cond = next(c for c in assert_conds if "repo_manager_runtime_dir" in c and "not in" in c)
        for root in ["/opt", "/var", "/etc", "/usr", "/root", "/home", "/tmp"]:
            assert root in denylist_cond, f"Expected {root} in runtime_dir denylist"

    def test_input_project_dir_denylist_includes_critical_roots(self):
        tasks = _load_tasks(LOAD_CONFIG_TASKS)
        validate_task = next(
            t for t in tasks if t.get("name") == "Validate resolved project input path"
        )
        assert_conds = validate_task.get("ansible.builtin.assert", {}).get("that", [])
        denylist_cond = next(c for c in assert_conds if "input_project_dir" in c and "not in" in c)
        for root in ["/opt", "/var", "/etc", "/usr", "/root", "/home", "/tmp"]:
            assert root in denylist_cond, f"Expected {root} in input_project_dir denylist"


class TestPulpCleanupBasePathConfinement:
    """CG-133: detect_file_types and detect_status_file_types must not scan root directories."""

    def test_detect_file_types_refuses_system_root(self):
        for root in ["/", "/opt", "/var", "/etc", "/usr", "/root", "/tmp"]:
            assert pulp_cleanup.detect_file_types("dummy", root) == []

    def test_detect_status_file_types_refuses_system_root(self):
        for root in ["/", "/opt", "/var", "/etc", "/usr", "/root", "/tmp"]:
            assert pulp_cleanup.detect_status_file_types("dummy", root) == []
