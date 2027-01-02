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

"""Contract tests for the console connectivity precheck task file.

Only the console mechanisms (ome, omrs) have a console to reach. Every check
must sit under one guard that names those mechanisms, so a mechanism without a
console (magellan today, idrac on the dual-stack branch) skips all of them and
a task added later cannot escape the guard.
"""

# Pytest injects fixtures by reusing fixture function names as test arguments,
# and descriptive test names make per-test docstrings redundant.
# pylint: disable=missing-function-docstring,redefined-outer-name

from pathlib import Path

import jinja2
import pytest
import yaml

TASKS_FILE = (
    Path(__file__).resolve().parents[3] / "src" / "discovery" / "roles"
    / "discovery_common" / "tasks" / "check_ome_connectivity.yml"
)
CONSOLE_MECHANISMS = ("ome", "omrs")
NO_CONSOLE_MECHANISMS = ("magellan", "idrac")


@pytest.fixture(scope="module")
def tasks():
    return yaml.safe_load(TASKS_FILE.read_text(encoding="utf-8"))


def _is_true(expression, mechanism):
    template = jinja2.Environment().from_string("{{ " + expression + " }}")
    return template.render(discovery_mechanism=mechanism) == "True"


def _guard_block(tasks):
    blocks = [task for task in tasks if "block" in task]
    assert len(blocks) == 1
    return blocks[0]


def _status_task(tasks):
    status = [task for task in tasks if "block" not in task]
    assert len(status) == 1
    return status[0]


def test_every_console_check_is_inside_the_guard_block(tasks):
    assert len(tasks) == 2
    assert len(_guard_block(tasks)["block"]) == 6
    assert all("when" not in task for task in _guard_block(tasks)["block"])


@pytest.mark.parametrize("mechanism", CONSOLE_MECHANISMS)
def test_console_mechanisms_run_the_checks(tasks, mechanism):
    assert _is_true(_guard_block(tasks)["when"], mechanism)
    assert not _is_true(_status_task(tasks)["when"], mechanism)


@pytest.mark.parametrize("mechanism", NO_CONSOLE_MECHANISMS)
def test_mechanisms_without_console_skip_the_checks(tasks, mechanism):
    assert not _is_true(_guard_block(tasks)["when"], mechanism)
    assert _is_true(_status_task(tasks)["when"], mechanism)


def test_status_is_recorded_when_the_checks_are_skipped(tasks):
    fact = _status_task(tasks)["ansible.builtin.set_fact"]
    assert fact["discovery_ome_connectivity_status"].startswith("not applicable")
