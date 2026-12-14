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

"""Local storage teardown contracts (ER-ORCH-011 Story 6, TC-UT-009).

Covers:
- FR-5.1: Ordering guard refuses Orchestrator cleanup when Kafka PVCs still exist.
- FR-5.1: Preserve flag (preserve-sink-volumes: true) skips destructive disk removal.
- FR-5.1: Full teardown removes StorageClass, node labels, TopoLVM, and Volume Groups.
- FR-5.2: Export-safe local path skips PowerScale/Isilon REST API export deletions.
"""

# pylint: disable=redefined-outer-name,missing-function-docstring

from __future__ import annotations

from pathlib import Path
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
ORCH_ROLES = REPO_ROOT / "src" / "orchestrator" / "roles"
TELEMETRY_ROLES = REPO_ROOT / "src" / "telemetry" / "roles"
K8S_CLEANUP_TASKS = ORCH_ROLES / "cleanup" / "components" / "k8s" / "tasks"
TELEMETRY_CLEANUP_KAFKA = TELEMETRY_ROLES / "cleanup" / "tasks" / "kafka.yml"

GUARD_BLOCK_NAME = "Kafka Local Storage | Ordering safety guard (FR-5.1)"


@pytest.fixture
def pre_cleanup_tasks():
    """Load K8s pre_cleanup.yml tasks."""
    path = K8S_CLEANUP_TASKS / "pre_cleanup.yml"
    assert path.exists(), f"pre_cleanup.yml not found at {path}"
    with open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


@pytest.fixture
def cleanup_local_storage_tasks():
    """Load cleanup_local_storage.yml tasks."""
    path = K8S_CLEANUP_TASKS / "cleanup_local_storage.yml"
    assert path.exists(), f"cleanup_local_storage.yml not found at {path}"
    with open(path, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


@pytest.fixture
def telemetry_kafka_cleanup_tasks():
    """Load telemetry cleanup kafka.yml tasks."""
    assert TELEMETRY_CLEANUP_KAFKA.exists()
    with open(TELEMETRY_CLEANUP_KAFKA, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def test_ordering_guard_queries_kafka_local_pvcs(cleanup_local_storage_tasks):
    """TC-UT-009: Ordering guard queries PVCs for omnia-kafka-local storageClass."""
    guard_block = next(
        (task for task in cleanup_local_storage_tasks if task.get("name") == GUARD_BLOCK_NAME),
        None,
    )
    assert guard_block is not None
    block_tasks = guard_block.get("block", [])
    query_task = next(
        (t for t in block_tasks if "Query active Kafka PVCs" in t.get("name", "")),
        None,
    )
    assert query_task is not None
    assert "omnia-kafka-local" in query_task.get("ansible.builtin.command", "")


def test_ordering_guard_only_active_when_preserve_is_false(cleanup_local_storage_tasks):
    """TC-UT-009 Contract (Warning 1): Guard is only active when preserve mode is disabled."""
    guard_block = next(
        (task for task in cleanup_local_storage_tasks if task.get("name") == GUARD_BLOCK_NAME),
        None,
    )
    assert guard_block is not None
    when_conds = guard_block.get("when", [])
    assert any("not (_local_storage_preserve | bool)" in cond for cond in when_conds)


def test_ordering_guard_fails_when_pvcs_present(cleanup_local_storage_tasks):
    """TC-UT-009: Ordering guard fails with actionable message when PVCs are active."""
    guard_block = next(
        (task for task in cleanup_local_storage_tasks if task.get("name") == GUARD_BLOCK_NAME),
        None,
    )
    assert guard_block is not None
    fail_task = next(
        (
            t
            for t in guard_block.get("block", [])
            if "Refuse cleanup when Kafka PVCs still exist" in t.get("name", "")
        ),
        None,
    )
    assert fail_task is not None
    fail_msg = fail_task.get("ansible.builtin.fail", {}).get("msg", "")
    assert "k8s_cleanup_kafka_active_pvc_fail_msg" in fail_msg


def test_cleanup_local_storage_honors_preserve_flag(
    cleanup_local_storage_tasks,
):
    """TC-UT-009: Local storage teardown is conditional on preserve flag being false."""
    process_block = next(
        (
            t
            for t in cleanup_local_storage_tasks
            if t.get("name")
            == "Kafka Local Storage | Process local storage teardown"
        ),
        None,
    )
    assert process_block is not None
    teardown_block = next(
        (
            t
            for t in process_block.get("block", [])
            if t.get("name") == "Kafka Local Storage | Execute teardown tasks"
        ),
        None,
    )
    assert teardown_block is not None
    when_conditions = teardown_block.get("when", [])
    assert any(
        "not (_local_storage_preserve | bool)" in cond
        for cond in when_conditions
    )


def test_cleanup_local_storage_deletes_storageclass_and_label(
    cleanup_local_storage_tasks,
):
    """TC-UT-009: Teardown removes omnia-kafka-local storageClass and node labels."""
    process_block = next(
        (
            t
            for t in cleanup_local_storage_tasks
            if t.get("name")
            == "Kafka Local Storage | Process local storage teardown"
        ),
        None,
    )
    assert process_block is not None
    teardown_tasks = next(
        (
            t
            for t in process_block.get("block", [])
            if t.get("name") == "Kafka Local Storage | Execute teardown tasks"
        ),
        None,
    ).get("block", [])

    task_names = [t.get("name", "") for t in teardown_tasks]
    assert any("Delete StorageClass" in name for name in task_names)
    assert any("Remove node label" in name for name in task_names)
    assert any("Uninstall TopoLVM release" in name for name in task_names)
    assert any("Wipe Kafka volume groups" in name for name in task_names)
    assert any("Verify volume groups wiped" in name for name in task_names)


def test_teardown_discovers_workers_before_label_removal(
    cleanup_local_storage_tasks,
):
    """TC-UT-009: Worker discovery occurs before node labels are removed."""
    process_block = next(
        (
            t
            for t in cleanup_local_storage_tasks
            if t.get("name")
            == "Kafka Local Storage | Process local storage teardown"
        ),
        None,
    )
    assert process_block is not None
    teardown_tasks = next(
        (
            t
            for t in process_block.get("block", [])
            if t.get("name") == "Kafka Local Storage | Execute teardown tasks"
        ),
        None,
    ).get("block", [])

    task_names = [t.get("name", "") for t in teardown_tasks]
    discovery_idx = next(
        i for i, name in enumerate(task_names) if "Discover Kafka-labelled nodes" in name
    )
    label_removal_idx = next(
        i for i, name in enumerate(task_names) if "Remove node label" in name
    )
    fail_closed_idx = next(
        i for i, name in enumerate(task_names) if "Fail closed when no worker nodes identified" in name
    )
    assert discovery_idx < label_removal_idx, "Worker discovery must precede label removal"
    assert fail_closed_idx < label_removal_idx, "Fail-closed check must precede label removal"


def test_teardown_truthful_failure_handling(
    cleanup_local_storage_tasks,
):
    """TC-UT-009: Teardown tasks fail on non-zero exit code and do not broadly suppress errors."""
    process_block = next(
        (
            t
            for t in cleanup_local_storage_tasks
            if t.get("name")
            == "Kafka Local Storage | Process local storage teardown"
        ),
        None,
    )
    assert process_block is not None
    teardown_tasks = next(
        (
            t
            for t in process_block.get("block", [])
            if t.get("name") == "Kafka Local Storage | Execute teardown tasks"
        ),
        None,
    ).get("block", [])

    wipe_task = next(
        t for t in teardown_tasks if "Wipe Kafka volume groups" in t.get("name", "")
    )
    assert wipe_task.get("failed_when") == "_vg_wipe_res.rc != 0"

    verify_task = next(
        t for t in teardown_tasks if "Verify volume groups wiped" in t.get("name", "")
    )
    assert verify_task.get("failed_when") == "_vg_verify_res.rc == 0"


# ---------------------------------------------------------------------------
# Behavioral planner simulation with stubbed cluster state
# ---------------------------------------------------------------------------

class StubCluster:
    def __init__(
        self,
        active_pvcs: list[str] | None = None,
        disk_map_rows: list[dict] | None = None,
        labelled_nodes: list[str] | None = None,
        vg_wipe_success: bool = True,
    ):
        self.active_pvcs = active_pvcs or []
        self.disk_map_rows = disk_map_rows
        self.labelled_nodes = labelled_nodes or []
        self.vg_wipe_success = vg_wipe_success
        self.actions: list[str] = []

    def evaluate_cleanup(
        self,
        has_kafka_storage_entry: bool,
        preserve: bool,
    ) -> tuple[bool, str]:
        """Simulate the deterministic execution flow of cleanup_local_storage.yml."""
        if not has_kafka_storage_entry:
            return True, "skipped (no kafka local storage declared)"

        # Preserve mode skips destructive teardown and does not halt on active PVCs
        if preserve:
            return True, "preserved (volumes and VG kept)"

        # Ordering guard check (active when not preserve)
        if len(self.active_pvcs) > 0:
            return False, "refused: active PVCs exist on omnia-kafka-local"

        # 3. Teardown: discover worker nodes
        workers = []
        if self.disk_map_rows is not None:
            workers.extend(
                r["node"] for r in self.disk_map_rows if r.get("purpose") == "kafka"
            )
        workers.extend(self.labelled_nodes)
        unique_workers = sorted(list(set(w for w in workers if w)))

        # Fail-closed check when no workers identified
        if not unique_workers:
            return False, "failed: no worker nodes identified from map or labels"

        self.actions.append("delete_storageclass")
        self.actions.append("remove_labels")
        self.actions.append("uninstall_topolvm")
        self.actions.append("delete_namespace")

        # 4. Wipe worker VGs
        if not self.vg_wipe_success:
            return False, "failed: volume group wipe failed on worker"

        for w in unique_workers:
            self.actions.append(f"wipe_vg_{w}")
            self.actions.append(f"verify_vg_wiped_{w}")

        self.actions.append("remove_nfs_mapping")
        return True, "success"


def test_behavioral_ordering_guard_refuses_when_pvcs_present():
    """TC-UT-009 Behavioral: Ordering guard halts before any teardown actions."""
    cluster = StubCluster(active_pvcs=["quicktest-pvc"])
    success, msg = cluster.evaluate_cleanup(has_kafka_storage_entry=True, preserve=False)
    assert not success
    assert "refused: active PVCs exist" in msg
    assert len(cluster.actions) == 0, "No destructive actions should run"


def test_behavioral_preserve_mode_skips_destructive_teardown():
    """TC-UT-009 Behavioral: Preserve mode skips all destructive actions with 0 PVCs."""
    cluster = StubCluster(active_pvcs=[])
    success, msg = cluster.evaluate_cleanup(has_kafka_storage_entry=True, preserve=True)
    assert success
    assert "preserved" in msg
    assert len(cluster.actions) == 0, "No destructive actions should run in preserve mode"


def test_behavioral_preserve_mode_succeeds_even_when_pvcs_present():
    """TC-UT-009 Behavioral (Warning 1): Preserve mode succeeds and does not halt even if PVCs exist."""
    cluster = StubCluster(active_pvcs=["data-0-kafka-broker-0", "data-0-kafka-controller-3"])
    success, msg = cluster.evaluate_cleanup(has_kafka_storage_entry=True, preserve=True)
    assert success
    assert "preserved" in msg
    assert len(cluster.actions) == 0, "No destructive actions should run in preserve mode"


def test_behavioral_missing_map_uses_label_fallback():
    """TC-UT-009 Behavioral: When disk map is missing, active labels discover workers."""
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=None,
        labelled_nodes=["10.60.0.104", "10.60.0.105"],
    )
    success, msg = cluster.evaluate_cleanup(has_kafka_storage_entry=True, preserve=False)
    assert success
    assert "wipe_vg_10.60.0.104" in cluster.actions
    assert "wipe_vg_10.60.0.105" in cluster.actions
    assert "remove_nfs_mapping" in cluster.actions


def test_behavioral_fail_closed_when_neither_map_nor_labels_found():
    """TC-UT-009 Behavioral: Teardown fails closed if no workers can be found."""
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=None,
        labelled_nodes=[],
    )
    success, msg = cluster.evaluate_cleanup(has_kafka_storage_entry=True, preserve=False)
    assert not success
    assert "no worker nodes identified" in msg
    assert len(cluster.actions) == 0, "No teardown actions should execute if no workers found"


def test_behavioral_partial_wipe_failure_halts_and_preserves_mapping():
    """TC-UT-009 Behavioral: Wipe failure halts before NFS mapping removal."""
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=[{"node": "10.60.0.104", "purpose": "kafka"}],
        vg_wipe_success=False,
    )
    success, msg = cluster.evaluate_cleanup(has_kafka_storage_entry=True, preserve=False)
    assert not success
    assert "volume group wipe failed" in msg
    assert "remove_nfs_mapping" not in cluster.actions, "NFS mapping must be preserved on failure"


def test_telemetry_cleanup_skips_isilon_exports_for_local_storage(
    telemetry_kafka_cleanup_tasks,
):
    """TC-UT-009 / FR-5.2: Telemetry cleanup bypasses remote Isilon API on local storage."""
    detect_task = next(
        (
            t
            for t in telemetry_kafka_cleanup_tasks
            if t.get("name") == "Kafka | Set local storage flag for Kafka PVs"
        ),
        None,
    )
    assert detect_task is not None
    set_fact = detect_task.get("ansible.builtin.set_fact", {})
    assert "omnia-kafka-local" in set_fact.get("_kafka_on_local_storage", "")

    delete_export_task = next(
        (
            t
            for t in telemetry_kafka_cleanup_tasks
            if t.get("name") == "Kafka | Delete Isilon NFS exports via API"
        ),
        None,
    )
    assert delete_export_task is not None
    when_conds = delete_export_task.get("when", [])
    assert any(
        "not (_kafka_on_local_storage | bool)" in cond for cond in when_conds
    )
