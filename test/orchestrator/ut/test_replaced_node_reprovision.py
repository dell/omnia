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

"""Mock-input contracts for the PXE flag of a replaced node (issue 2325).

The two real tasks of ``validate_provisioning`` that decide which nodes need a fresh
PXE boot are run through ``ansible-playbook`` on mock facts. A replaced server keeps
its XNAME and hostname, so its per-node metadata does not change; its new identity
(new Service Tag and MACs) must still mark it ``reprovision_required``.
"""

# pylint: disable=missing-function-docstring

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

TASKS_FILE = (
    Path(__file__).resolve().parents[3]
    / "src" / "orchestrator" / "roles" / "validate_provisioning" / "tasks" / "main.yml"
)
DECISION_TASKS = (
    "Calculate persistent metadata application state",
    "Build complete reprovision-required node list",
)

pytestmark = pytest.mark.skipif(
    shutil.which("ansible-playbook") is None, reason="ansible-playbook not installed"
)

NID7, NID8, NID9 = "x1000c0s7b0n0", "x1000c0s8b0n0", "x1000c0s9b0n0"


def decide(tmp_path, **facts):
    """Run the real decision tasks on mock facts and return the three result lists."""
    all_tasks = yaml.safe_load(TASKS_FILE.read_text(encoding="utf-8"))
    by_name = {task.get("name"): task for task in all_tasks}
    tasks = [by_name[name] for name in DECISION_TASKS]
    out = tmp_path / "out.json"
    tasks.append({"ansible.builtin.copy": {
        "dest": str(out),
        "content": "{{ {'reprovision': reprovision_required_nodes, 'identity': identity_changed_nodes,"
                   " 'metadata': metadata_changed_this_run_nodes} | to_json }}",
    }})
    mock = {
        "expected_nodes": [NID7, NID8, NID9],
        "omnia_identity_created_xnames": [],
        "omnia_metadata_changed_xnames": [],
        "omnia_metadata_global_changed": False,
        "metadata_changed_hostname_xnames": [],
        "previous_orchestrator_status": {"nodes": []},
    }
    mock.update(facts)
    playbook = tmp_path / "run.yml"
    playbook.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "vars": mock, "tasks": tasks,
    }]), encoding="utf-8")
    env = dict(os.environ, ANSIBLE_LOG_PATH=os.devnull)
    proc = subprocess.run(
        ["ansible-playbook", str(playbook)], env=env, capture_output=True, text=True,
        check=False, timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(out.read_text(encoding="utf-8"))


def test_replaced_node_with_unchanged_metadata_needs_a_pxe_boot(tmp_path):
    # nid8 was replaced: its identity was created again, its InstanceInfo did not change
    result = decide(tmp_path, omnia_identity_created_xnames=[NID8])
    assert result["identity"] == [NID8]
    assert result["metadata"] == []
    assert result["reprovision"] == [NID8]


def test_nothing_changed_flags_no_node(tmp_path):
    assert decide(tmp_path)["reprovision"] == []


def test_metadata_change_still_flags_the_node(tmp_path):
    result = decide(tmp_path, omnia_metadata_changed_xnames=[NID7])
    assert result["reprovision"] == [NID7]


def test_an_already_pending_node_stays_pending(tmp_path):
    status = {"nodes": [
        {"xname": NID9, "reprovision_required": True},
        {"xname": NID7, "reprovision_required": False},
    ]}
    result = decide(tmp_path, previous_orchestrator_status=status)
    assert result["reprovision"] == [NID9]


def test_identity_metadata_and_pending_nodes_are_combined_without_duplicates(tmp_path):
    status = {"nodes": [{"xname": NID9, "reprovision_required": True}]}
    result = decide(
        tmp_path,
        omnia_identity_created_xnames=[NID8, NID7],
        omnia_metadata_changed_xnames=[NID7],
        previous_orchestrator_status=status,
    )
    assert sorted(result["reprovision"]) == sorted([NID7, NID8, NID9])
    assert len(result["reprovision"]) == 3


def test_a_global_metadata_change_flags_every_expected_node(tmp_path):
    result = decide(tmp_path, omnia_metadata_global_changed=True)
    assert sorted(result["reprovision"]) == sorted([NID7, NID8, NID9])


def test_a_node_that_is_not_mapped_any_more_is_not_flagged(tmp_path):
    result = decide(tmp_path, omnia_identity_created_xnames=["x1000c0s1b0n0", NID8])
    assert result["reprovision"] == [NID8]
