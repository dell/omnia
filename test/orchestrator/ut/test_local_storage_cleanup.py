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
- FR-5.1: Etcd teardown wipes control-plane volume groups after Kafka teardown.
- FR-5.1: Shared K8s API reachability check enables idempotent re-runs.
- FR-5.1: HAProxy mode detects multi-subnet deployment and overrides VIP with real CP node.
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


def _get_worker_teardown_tasks(cleanup_local_storage_tasks):
    """Navigate to the worker teardown block inside Execute teardown tasks."""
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
    execute_block = next(
        (
            t
            for t in process_block.get("block", [])
            if t.get("name") == "Kafka Local Storage | Execute teardown tasks"
        ),
        None,
    )
    assert execute_block is not None
    outer_tasks = execute_block.get("block", [])
    worker_block = next(
        (
            t
            for t in outer_tasks
            if t.get("name") == "Kafka Local Storage | Execute worker teardown when workers found"
        ),
        None,
    )
    assert worker_block is not None
    return outer_tasks, worker_block.get("block", [])


def test_cleanup_local_storage_deletes_storageclass_and_label(
    cleanup_local_storage_tasks,
):
    """TC-UT-009: Teardown removes omnia-kafka-local storageClass and node labels."""
    _outer, worker_tasks = _get_worker_teardown_tasks(cleanup_local_storage_tasks)

    task_names = [t.get("name", "") for t in worker_tasks]
    assert any("Delete StorageClass" in name for name in task_names)
    assert any("Remove node label" in name for name in task_names)
    assert any("Uninstall TopoLVM release" in name for name in task_names)
    assert any("Wipe Kafka volume groups" in name for name in task_names)
    assert any("Verify volume groups wiped" in name for name in task_names)


def test_teardown_discovers_workers_before_label_removal(
    cleanup_local_storage_tasks,
):
    """TC-UT-009: Worker discovery occurs before node labels are removed."""
    outer_tasks, worker_tasks = _get_worker_teardown_tasks(cleanup_local_storage_tasks)

    # Discovery and warn/skip happen in the outer Execute teardown block
    outer_names = [t.get("name", "") for t in outer_tasks]
    discovery_idx = next(
        i for i, name in enumerate(outer_names) if "Discover Kafka-labelled nodes" in name
    )
    worker_block_idx = next(
        i for i, name in enumerate(outer_names)
        if "Execute worker teardown when workers found" in name
    )
    assert discovery_idx < worker_block_idx, "Worker discovery must precede worker teardown block"

    # Label removal is inside the worker teardown block
    worker_names = [t.get("name", "") for t in worker_tasks]
    assert any("Remove node label" in name for name in worker_names)


def test_teardown_truthful_failure_handling(
    cleanup_local_storage_tasks,
):
    """TC-UT-009: Teardown tasks fail on non-zero exit code and do not broadly suppress errors."""
    _outer, worker_tasks = _get_worker_teardown_tasks(cleanup_local_storage_tasks)

    wipe_task = next(
        t for t in worker_tasks if "Wipe Kafka volume groups" in t.get("name", "")
    )
    assert wipe_task.get("failed_when") == "_vg_wipe_res.rc != 0"

    verify_task = next(
        t for t in worker_tasks if "Verify volume groups wiped" in t.get("name", "")
    )
    assert verify_task.get("failed_when") == "_vg_verify_res.rc == 0"


# ---------------------------------------------------------------------------
# Shared infrastructure structural tests (API check, shared disk map)
# ---------------------------------------------------------------------------


def test_api_reachability_check_exists(cleanup_local_storage_tasks):
    """TC-UT-009: K8s API reachability check is present for idempotent re-runs."""
    api_check = next(
        (t for t in cleanup_local_storage_tasks
         if "Check whether the K8s API server is reachable" in t.get("name", "")),
        None,
    )
    assert api_check is not None, "API reachability check task must exist"
    assert api_check.get("failed_when") is False, "API check must not fail on unreachable"


def test_api_availability_recorded_as_fact(cleanup_local_storage_tasks):
    """TC-UT-009: API availability is recorded as a set_fact for downstream gating."""
    record_task = next(
        (t for t in cleanup_local_storage_tasks
         if "Record API server availability" in t.get("name", "")),
        None,
    )
    assert record_task is not None
    set_fact = record_task.get("ansible.builtin.set_fact", {})
    assert "_k8s_api_available" in set_fact


def test_shared_disk_map_read_exists(cleanup_local_storage_tasks):
    """TC-UT-009: Shared disk map read exists before Kafka and etcd sections."""
    shared_read = next(
        (t for t in cleanup_local_storage_tasks
         if "Read approved disk map (shared by Kafka and etcd teardown)" in t.get("name", "")),
        None,
    )
    assert shared_read is not None, "Shared disk map read task must exist"
    assert shared_read.get("failed_when") is False, "Shared read must not fail when map is absent"


def test_shared_disk_map_read_precedes_kafka_and_etcd(cleanup_local_storage_tasks):
    """TC-UT-009: Shared disk map read is before both Kafka and etcd teardown."""
    names = [t.get("name", "") for t in cleanup_local_storage_tasks]
    shared_idx = next(
        i for i, n in enumerate(names) if "Read approved disk map" in n
    )
    kafka_idx = next(
        i for i, n in enumerate(names) if "Ordering safety guard" in n
    )
    etcd_process_idx = next(
        i for i, n in enumerate(names)
        if n == "Etcd Local Storage | Process local storage teardown"
    )
    assert shared_idx < kafka_idx, "Shared disk map read must precede Kafka ordering guard"
    assert shared_idx < etcd_process_idx, "Shared disk map read must precede etcd teardown"


def test_pxe_mapping_read_exists(cleanup_local_storage_tasks):
    """TC-UT-009: PXE mapping CSV read exists for functional group node discovery."""
    pxe_read = next(
        (t for t in cleanup_local_storage_tasks
         if "Read PXE mapping CSV" in t.get("name", "")),
        None,
    )
    assert pxe_read is not None, "PXE mapping CSV read task must exist"
    assert pxe_read.get("failed_when") is False, "PXE read must not fail when CSV is absent"


def test_pxe_mapping_read_precedes_kafka_and_etcd(cleanup_local_storage_tasks):
    """TC-UT-009: PXE mapping CSV read is before both Kafka and etcd teardown."""
    names = [t.get("name", "") for t in cleanup_local_storage_tasks]
    pxe_idx = next(
        i for i, n in enumerate(names) if "Read PXE mapping CSV" in n
    )
    kafka_idx = next(
        i for i, n in enumerate(names) if "Ordering safety guard" in n
    )
    etcd_process_idx = next(
        i for i, n in enumerate(names)
        if n == "Etcd Local Storage | Process local storage teardown"
    )
    assert pxe_idx < kafka_idx, "PXE mapping read must precede Kafka ordering guard"
    assert pxe_idx < etcd_process_idx, "PXE mapping read must precede etcd teardown"


def test_kafka_node_parsing_excludes_pxe_mapping(cleanup_local_storage_tasks):
    """TC-UT-009: Kafka worker node parsing does NOT use PXE mapping (too broad; enabled:false workers)."""
    outer_tasks, _worker_tasks = _get_worker_teardown_tasks(cleanup_local_storage_tasks)
    parse_task = next(
        (t for t in outer_tasks
         if "Parse Kafka worker nodes" in t.get("name", "")),
        None,
    )
    assert parse_task is not None, "Kafka worker node parsing task must exist"
    set_fact_val = str(parse_task.get("ansible.builtin.set_fact", {}).get("_kafka_worker_nodes", ""))
    assert "_pxe_mapping_raw" not in set_fact_val, (
        "Kafka must NOT use PXE mapping (would include workers without Kafka disks)"
    )


def test_etcd_node_parsing_includes_pxe_mapping(cleanup_local_storage_tasks):
    """TC-UT-009: Etcd PXE discovery task exists and feeds into control-plane node parsing."""
    outer_tasks, _cp_tasks = _get_etcd_teardown_tasks(cleanup_local_storage_tasks)
    # Check that the separate PXE discovery task exists
    pxe_discover_task = next(
        (t for t in outer_tasks
         if "Discover control-plane nodes from PXE mapping CSV" in t.get("name", "")),
        None,
    )
    assert pxe_discover_task is not None, "Etcd PXE discovery task must exist"
    pxe_fact = pxe_discover_task.get("ansible.builtin.set_fact", {})
    assert "_etcd_pxe_nodes" in pxe_fact, "PXE discovery must set _etcd_pxe_nodes"
    pxe_val = str(pxe_fact.get("_etcd_pxe_nodes", ""))
    assert "_pxe_mapping_raw" in pxe_val, "PXE discovery must read from _pxe_mapping_raw"
    assert "functional_group_prefix" in str(pxe_discover_task.get("vars", {})), (
        "PXE discovery must use functional_group_prefix for pattern matching"
    )

    # Check that the parse task references _etcd_pxe_nodes
    parse_task = next(
        (t for t in outer_tasks
         if "Parse etcd control-plane nodes" in t.get("name", "")),
        None,
    )
    assert parse_task is not None, "Etcd control-plane node parsing task must exist"
    parse_val = str(parse_task.get("ansible.builtin.set_fact", {}).get("_etcd_control_nodes", ""))
    assert "_etcd_pxe_nodes" in parse_val, (
        "Etcd control-plane node parsing must include _etcd_pxe_nodes from PXE discovery"
    )


def test_haproxy_mode_detection_exists(cleanup_local_storage_tasks):
    """TC-UT-009: HAProxy mode detection task exists and reads cluster markers."""
    task = next(
        (t for t in cleanup_local_storage_tasks
         if "Detect HAProxy mode from cluster markers" in t.get("name", "")),
        None,
    )
    assert task is not None, "HAProxy mode detection task must exist"
    shell_content = str(task.get("ansible.builtin.shell", ""))
    assert "advertisement_mode" in shell_content, "Must check advertisement_mode in marker files"
    assert "bgp" in shell_content, "Must detect bgp as the HAProxy indicator"


def test_haproxy_cp_node_uses_pxe_mapping(cleanup_local_storage_tasks):
    """TC-UT-009: HAProxy CP node selection uses PXE mapping CSV, not marker file glob."""
    task = next(
        (t for t in cleanup_local_storage_tasks
         if "Find a real control-plane node IP for HAProxy mode" in t.get("name", "")),
        None,
    )
    assert task is not None, "HAProxy CP node selection task must exist"
    task_expr = str(task)
    assert "service_kube_control_plane" in task_expr, (
        "Must filter PXE mapping for service_kube_control_plane groups to guarantee "
        "a real control-plane node is selected (not a worker)"
    )
    assert "_pxe_mapping_raw" in task_expr, (
        "Must use the PXE mapping CSV as the data source"
    )


def test_haproxy_vip_override_exists(cleanup_local_storage_tasks):
    """TC-UT-009: VIP override task replaces cleanup_kube_vip with real CP node in HAProxy mode."""
    override_task = next(
        (t for t in cleanup_local_storage_tasks
         if "Override VIP with real CP node" in t.get("name", "")),
        None,
    )
    assert override_task is not None, "HAProxy VIP override task must exist"
    when_conds = override_task.get("when", [])
    assert any("haproxy" in str(c) for c in when_conds), (
        "VIP override must only trigger in HAProxy mode"
    )
    fact = override_task.get("ansible.builtin.set_fact", {})
    assert "cleanup_kube_vip" in fact, "Override must set cleanup_kube_vip"


def test_pxe_read_precedes_haproxy_detection(cleanup_local_storage_tasks):
    """TC-UT-009: PXE mapping CSV is read before HAProxy detection so CP node selection can use it."""
    names = [t.get("name", "") for t in cleanup_local_storage_tasks]
    pxe_idx = next(
        i for i, n in enumerate(names)
        if "Read PXE mapping CSV for node discovery" in n
    )
    detect_idx = next(
        i for i, n in enumerate(names)
        if "Detect HAProxy mode" in n
    )
    assert pxe_idx < detect_idx, (
        "PXE mapping read must precede HAProxy detection"
    )


def test_haproxy_detection_precedes_add_host(cleanup_local_storage_tasks):
    """TC-UT-009: HAProxy detection and VIP override run before add_host for control plane."""
    names = [t.get("name", "") for t in cleanup_local_storage_tasks]
    detect_idx = next(
        i for i, n in enumerate(names)
        if "Detect HAProxy mode" in n
    )
    add_host_idx = next(
        i for i, n in enumerate(names)
        if "Add control plane to in-memory inventory" in n
    )
    assert detect_idx < add_host_idx, (
        "HAProxy detection must precede add_host so the overridden IP is used"
    )


def test_kafka_kubectl_tasks_gated_on_api_available(cleanup_local_storage_tasks):
    """TC-UT-009: Kafka kubectl/helm tasks are skipped when K8s API is unreachable."""
    _outer, worker_tasks = _get_worker_teardown_tasks(cleanup_local_storage_tasks)
    api_gated_tasks = [
        "Delete StorageClass",
        "Remove node label",
        "Uninstall TopoLVM",
        "Delete TopoLVM namespace",
    ]
    for keyword in api_gated_tasks:
        task = next(
            (t for t in worker_tasks if keyword in t.get("name", "")),
            None,
        )
        assert task is not None, f"Task containing '{keyword}' must exist"
        when_conds = task.get("when", [])
        assert any(
            "_k8s_api_available" in str(cond) for cond in when_conds
        ), f"Task '{keyword}' must be gated on _k8s_api_available"


# ---------------------------------------------------------------------------
# Etcd structural / contract tests
# ---------------------------------------------------------------------------


def test_etcd_entry_identification_exists(cleanup_local_storage_tasks):
    """TC-UT-009: Etcd local storage entries are identified from storage_config."""
    identify_task = next(
        (t for t in cleanup_local_storage_tasks
         if t.get("name") == "Etcd Local Storage | Identify declared etcd local storage entries"),
        None,
    )
    assert identify_task is not None
    set_fact = identify_task.get("ansible.builtin.set_fact", {})
    assert "_cleanup_etcd_disk_entries" in set_fact
    assert "'etcd'" in set_fact["_cleanup_etcd_disk_entries"]


def test_etcd_teardown_ordered_after_kafka(cleanup_local_storage_tasks):
    """TC-UT-009: Etcd teardown block appears after Kafka teardown in the task list."""
    names = [t.get("name", "") for t in cleanup_local_storage_tasks]
    kafka_process_idx = next(
        i for i, n in enumerate(names)
        if n == "Kafka Local Storage | Process local storage teardown"
    )
    etcd_process_idx = next(
        i for i, n in enumerate(names)
        if n == "Etcd Local Storage | Process local storage teardown"
    )
    assert kafka_process_idx < etcd_process_idx, (
        "Etcd teardown must run after Kafka teardown (Kafka needs the API server)"
    )


def _get_etcd_teardown_tasks(cleanup_local_storage_tasks):
    """Navigate to the etcd control-plane teardown block."""
    process_block = next(
        (t for t in cleanup_local_storage_tasks
         if t.get("name") == "Etcd Local Storage | Process local storage teardown"),
        None,
    )
    assert process_block is not None
    execute_block = next(
        (t for t in process_block.get("block", [])
         if t.get("name") == "Etcd Local Storage | Execute teardown tasks"),
        None,
    )
    assert execute_block is not None
    outer_tasks = execute_block.get("block", [])
    cp_block = next(
        (t for t in outer_tasks
         if t.get("name") == "Etcd Local Storage | Execute control-plane teardown when nodes found"),
        None,
    )
    assert cp_block is not None
    return outer_tasks, cp_block.get("block", [])


def test_etcd_teardown_honors_preserve_flag(cleanup_local_storage_tasks):
    """TC-UT-009: Etcd teardown is conditional on preserve flag being false."""
    process_block = next(
        (t for t in cleanup_local_storage_tasks
         if t.get("name") == "Etcd Local Storage | Process local storage teardown"),
        None,
    )
    assert process_block is not None
    execute_block = next(
        (t for t in process_block.get("block", [])
         if t.get("name") == "Etcd Local Storage | Execute teardown tasks"),
        None,
    )
    assert execute_block is not None
    when_conds = execute_block.get("when", [])
    assert any(
        "not (_local_storage_preserve | bool)" in cond for cond in when_conds
    )


def test_etcd_fail_closed_when_no_vip(cleanup_local_storage_tasks):
    """TC-UT-009: Etcd teardown fails closed when VIP cannot be resolved."""
    outer_tasks, _cp_tasks = _get_etcd_teardown_tasks(cleanup_local_storage_tasks)
    fail_task = next(
        (t for t in outer_tasks
         if "Fail closed when kube_vip cannot be resolved" in t.get("name", "")),
        None,
    )
    assert fail_task is not None
    fail_msg = fail_task.get("ansible.builtin.fail", {}).get("msg", "")
    assert "k8s_cleanup_etcd_no_vip_fail_msg" in fail_msg


def test_etcd_teardown_contains_wipe_and_verify(cleanup_local_storage_tasks):
    """TC-UT-009: Etcd teardown wipes etcd VGs and verifies removal."""
    _outer, cp_tasks = _get_etcd_teardown_tasks(cleanup_local_storage_tasks)
    task_names = [t.get("name", "") for t in cp_tasks]
    assert any("Wipe etcd volume groups" in name for name in task_names)
    assert any("Verify volume groups wiped" in name for name in task_names)
    assert any("Remove cluster markers" in name for name in task_names)


def test_etcd_wipe_truthful_failure_handling(cleanup_local_storage_tasks):
    """TC-UT-009: Etcd wipe fails on non-zero exit; verify fails when VG still exists."""
    _outer, cp_tasks = _get_etcd_teardown_tasks(cleanup_local_storage_tasks)

    wipe_task = next(
        t for t in cp_tasks if "Wipe etcd volume groups" in t.get("name", "")
    )
    assert wipe_task.get("failed_when") == "_etcd_vg_wipe_res.rc != 0"

    verify_task = next(
        t for t in cp_tasks if "Verify volume groups wiped" in t.get("name", "")
    )
    assert verify_task.get("failed_when") == "_etcd_vg_verify_res.rc == 0"


def test_etcd_cluster_markers_use_localhost(cleanup_local_storage_tasks):
    """TC-UT-009: Etcd cluster marker removal delegates to localhost, not VIP.

    After the etcd wipe the cluster is dead and the VIP is unreachable.
    The NFS share with cluster markers is mounted locally on the OIM.
    """
    _outer, cp_tasks = _get_etcd_teardown_tasks(cleanup_local_storage_tasks)
    marker_task = next(
        (t for t in cp_tasks if "Remove cluster markers" in t.get("name", "")),
        None,
    )
    assert marker_task is not None
    assert marker_task.get("delegate_to") == "localhost", (
        "Etcd marker removal must delegate to localhost (VIP is dead post-wipe)"
    )


def test_etcd_control_plane_discovery_before_teardown(cleanup_local_storage_tasks):
    """TC-UT-009: Control-plane node parsing precedes the teardown block."""
    outer_tasks, _cp_tasks = _get_etcd_teardown_tasks(cleanup_local_storage_tasks)
    outer_names = [t.get("name", "") for t in outer_tasks]
    parse_idx = next(
        i for i, name in enumerate(outer_names)
        if "Parse etcd control-plane nodes" in name
    )
    cp_block_idx = next(
        i for i, name in enumerate(outer_names)
        if "Execute control-plane teardown when nodes found" in name
    )
    assert parse_idx < cp_block_idx, "Node parsing must precede control-plane teardown block"


def test_etcd_wipe_stops_kubelet_and_crio(cleanup_local_storage_tasks):
    """TC-UT-009: Etcd wipe script stops kubelet and crio before LVM teardown."""
    _outer, cp_tasks = _get_etcd_teardown_tasks(cleanup_local_storage_tasks)
    wipe_task = next(
        t for t in cp_tasks if "Wipe etcd volume groups" in t.get("name", "")
    )
    shell_script = wipe_task.get("ansible.builtin.shell", "")
    assert "systemctl stop kubelet crio" in shell_script


def test_kube_vip_resolves_for_kafka_or_etcd(cleanup_local_storage_tasks):
    """TC-UT-009: kube_vip resolution triggers when either Kafka or etcd entries exist."""
    vip_task = next(
        (t for t in cleanup_local_storage_tasks
         if t.get("name") == "Kafka Local Storage | Resolve kube_vip from omnia_config"),
        None,
    )
    assert vip_task is not None
    when_conds = vip_task.get("when", [])
    # The when should include both kafka and etcd
    combined = " ".join(str(c) for c in when_conds)
    assert "_cleanup_kafka_disk_entries" in combined
    assert "_cleanup_etcd_disk_entries" in combined


# ---------------------------------------------------------------------------
# Behavioral planner simulation with stubbed cluster state
# ---------------------------------------------------------------------------

class StubCluster:
    """Simulate the deterministic execution flow of cleanup_local_storage.yml.

    Models the full Kafka + etcd teardown pipeline including API reachability,
    shared disk map read, ordering, and idempotent re-run behaviour.
    """

    def __init__(
        self,
        active_pvcs: list[str] | None = None,
        disk_map_rows: list[dict] | None = None,
        labelled_nodes: list[str] | None = None,
        control_plane_nodes: list[str] | None = None,
        node_overrides: list[dict] | None = None,
        vg_wipe_success: bool = True,
        etcd_vg_wipe_success: bool = True,
        api_reachable: bool = True,
        disk_map_file_exists: bool = True,
        pxe_etcd_nodes: list[str] | None = None,
        api_mode: str = "vip",
    ):
        self.active_pvcs = active_pvcs or []
        self.disk_map_rows = disk_map_rows
        self.labelled_nodes = labelled_nodes or []
        self.control_plane_nodes = control_plane_nodes or []
        self.node_overrides = node_overrides or []
        self.vg_wipe_success = vg_wipe_success
        self.etcd_vg_wipe_success = etcd_vg_wipe_success
        self.api_reachable = api_reachable
        self.disk_map_file_exists = disk_map_file_exists
        self.pxe_etcd_nodes = pxe_etcd_nodes or []
        self.api_mode = api_mode
        self.actions: list[str] = []

    def evaluate_cleanup(
        self,
        has_kafka_storage_entry: bool,
        preserve: bool,
    ) -> tuple[bool, str]:
        """Simulate Kafka-only cleanup (backward-compatible API)."""
        return self.evaluate_full_cleanup(
            has_kafka_storage_entry=has_kafka_storage_entry,
            has_etcd_storage_entry=False,
            preserve=preserve,
        )[:2]

    def evaluate_full_cleanup(
        self,
        has_kafka_storage_entry: bool,
        has_etcd_storage_entry: bool,
        preserve: bool,
    ) -> tuple[bool, str, dict]:
        """Simulate the full Kafka + etcd cleanup pipeline.

        Returns (success, message, details) where details contains:
          - kafka_result: str
          - etcd_result: str
          - api_checked: bool
          - cluster_alive_after: bool
        """
        details: dict = {
            "kafka_result": "skipped",
            "etcd_result": "skipped",
            "api_checked": False,
            "cluster_alive_after": self.api_reachable,
            "api_mode": self.api_mode,
            "vip_overridden": self.api_mode == "haproxy",
        }

        if not has_kafka_storage_entry and not has_etcd_storage_entry:
            return True, "skipped (no local storage declared)", details

        # Preserve mode skips all destructive teardown
        if preserve:
            details["kafka_result"] = "preserved" if has_kafka_storage_entry else "skipped"
            details["etcd_result"] = "preserved" if has_etcd_storage_entry else "skipped"
            return True, "preserved (volumes and VG kept)", details

        # --- Shared infrastructure ---
        # Read disk map (shared by both Kafka and etcd)
        effective_disk_map = (
            self.disk_map_rows
            if self.disk_map_file_exists and self.disk_map_rows is not None
            else None
        )

        # API reachability check
        details["api_checked"] = True

        # --- Kafka teardown ---
        if has_kafka_storage_entry:
            kafka_ok, kafka_msg = self._evaluate_kafka(
                effective_disk_map, preserve=False,
            )
            details["kafka_result"] = kafka_msg
            if not kafka_ok:
                return False, kafka_msg, details

        # --- Etcd teardown (runs AFTER Kafka) ---
        if has_etcd_storage_entry:
            etcd_ok, etcd_msg = self._evaluate_etcd(effective_disk_map)
            details["etcd_result"] = etcd_msg
            if not etcd_ok:
                return False, etcd_msg, details
            # Etcd wipe kills the cluster
            details["cluster_alive_after"] = False

        return True, "success", details

    def _evaluate_kafka(
        self,
        effective_disk_map: list[dict] | None,
        preserve: bool,
    ) -> tuple[bool, str]:
        """Simulate Kafka portion of cleanup."""
        # Ordering guard (only when API is available)
        if self.api_reachable and len(self.active_pvcs) > 0:
            return False, "refused: active PVCs exist on omnia-kafka-local"

        # Discover worker nodes (Kafka does NOT use PXE mapping — too broad
        # because not all workers in the functional group have Kafka disks)
        workers = []
        if effective_disk_map is not None:
            workers.extend(
                r["node"] for r in effective_disk_map if r.get("purpose") == "kafka"
            )
        if self.api_reachable:
            workers.extend(self.labelled_nodes)
        unique_workers = sorted(list(set(w for w in workers if w)))

        if not unique_workers:
            # Warn and skip (idempotent) — not a failure
            self.actions.append("kafka_warn_no_workers")
            return True, "kafka: warned and skipped (no workers found)"

        if self.api_reachable:
            self.actions.append("delete_storageclass")
            self.actions.append("remove_labels")
            self.actions.append("uninstall_topolvm")
            self.actions.append("delete_namespace")

        if not self.vg_wipe_success:
            return False, "failed: volume group wipe failed on worker"

        for w in unique_workers:
            self.actions.append(f"wipe_vg_{w}")
            self.actions.append(f"verify_vg_wiped_{w}")

        self.actions.append("remove_nfs_mapping")
        self.actions.append("remove_kafka_markers")
        return True, "kafka: success"

    def _evaluate_etcd(
        self,
        effective_disk_map: list[dict] | None,
    ) -> tuple[bool, str]:
        """Simulate etcd portion of cleanup."""
        # Discover control-plane nodes from all sources
        cp_nodes = []
        if effective_disk_map is not None:
            cp_nodes.extend(
                r["node"] for r in effective_disk_map if r.get("purpose") == "etcd"
            )
        if self.api_reachable:
            cp_nodes.extend(self.control_plane_nodes)
        # node_overrides always available
        cp_nodes.extend(o.get("node", "") for o in self.node_overrides)
        # PXE mapping discovery (functional_group_prefix -> CSV)
        cp_nodes.extend(self.pxe_etcd_nodes)
        unique_cp = sorted(list(set(n for n in cp_nodes if n)))

        if not unique_cp:
            self.actions.append("etcd_warn_no_nodes")
            return True, "etcd: warned and skipped (no control-plane nodes found)"

        self.actions.append("etcd_stop_kubelet_crio")

        if not self.etcd_vg_wipe_success:
            return False, "failed: etcd volume group wipe failed on control-plane"

        for n in unique_cp:
            self.actions.append(f"etcd_wipe_vg_{n}")
            self.actions.append(f"etcd_verify_vg_wiped_{n}")

        self.actions.append("remove_etcd_markers")
        return True, "etcd: success"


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


def test_behavioral_warn_and_skip_when_neither_map_nor_labels_found():
    """TC-UT-009 Behavioral: Teardown warns and skips if no workers can be found (idempotent)."""
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=None,
        labelled_nodes=[],
    )
    success, msg, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=True, has_etcd_storage_entry=False, preserve=False,
    )
    assert success, "Should succeed (warn-and-skip) when no workers found"
    assert "warned and skipped" in details["kafka_result"]
    assert "kafka_warn_no_workers" in cluster.actions
    # No destructive VG wipes should run
    destructive = [a for a in cluster.actions if "wipe_vg" in a]
    assert len(destructive) == 0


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


# ---------------------------------------------------------------------------
# Etcd behavioral tests
# ---------------------------------------------------------------------------


def test_behavioral_etcd_full_teardown_wipes_control_plane():
    """TC-UT-009 Behavioral: Full cleanup wipes both Kafka workers and etcd control-plane."""
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=[
            {"node": "10.60.0.104", "purpose": "kafka"},
            {"node": "10.60.0.102", "purpose": "etcd"},
        ],
    )
    success, msg, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=True, has_etcd_storage_entry=True, preserve=False,
    )
    assert success
    assert "success" in msg
    assert "wipe_vg_10.60.0.104" in cluster.actions
    assert "etcd_wipe_vg_10.60.0.102" in cluster.actions
    assert "etcd_stop_kubelet_crio" in cluster.actions
    assert "remove_etcd_markers" in cluster.actions
    assert details["cluster_alive_after"] is False


def test_behavioral_etcd_preserve_mode_skips_wipe():
    """TC-UT-009 Behavioral: Preserve mode skips both Kafka and etcd teardown."""
    cluster = StubCluster(
        disk_map_rows=[
            {"node": "10.60.0.104", "purpose": "kafka"},
            {"node": "10.60.0.102", "purpose": "etcd"},
        ],
    )
    success, msg, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=True, has_etcd_storage_entry=True, preserve=True,
    )
    assert success
    assert "preserved" in msg
    assert details["kafka_result"] == "preserved"
    assert details["etcd_result"] == "preserved"
    assert len(cluster.actions) == 0, "No destructive actions in preserve mode"
    assert details["cluster_alive_after"] is True


def test_behavioral_etcd_only_no_kafka():
    """TC-UT-009 Behavioral: Etcd-only cleanup when no Kafka entries declared."""
    cluster = StubCluster(
        disk_map_rows=[{"node": "10.60.0.102", "purpose": "etcd"}],
    )
    success, msg, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=False, has_etcd_storage_entry=True, preserve=False,
    )
    assert success
    assert details["kafka_result"] == "skipped"
    assert "etcd: success" in details["etcd_result"]
    assert "etcd_wipe_vg_10.60.0.102" in cluster.actions
    assert "delete_storageclass" not in cluster.actions


def test_behavioral_etcd_ordering_kafka_before_etcd():
    """TC-UT-009 Behavioral: Kafka actions appear before etcd actions in the action log."""
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=[
            {"node": "10.60.0.104", "purpose": "kafka"},
            {"node": "10.60.0.102", "purpose": "etcd"},
        ],
    )
    success, _, _ = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=True, has_etcd_storage_entry=True, preserve=False,
    )
    assert success
    # Kafka wipe must appear before etcd wipe
    kafka_wipe_idx = cluster.actions.index("wipe_vg_10.60.0.104")
    etcd_wipe_idx = cluster.actions.index("etcd_wipe_vg_10.60.0.102")
    assert kafka_wipe_idx < etcd_wipe_idx, (
        "Kafka worker wipe must precede etcd control-plane wipe"
    )


def test_behavioral_etcd_wipe_failure_halts_pipeline():
    """TC-UT-009 Behavioral: Etcd VG wipe failure halts before marker removal."""
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=[
            {"node": "10.60.0.104", "purpose": "kafka"},
            {"node": "10.60.0.102", "purpose": "etcd"},
        ],
        etcd_vg_wipe_success=False,
    )
    success, msg, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=True, has_etcd_storage_entry=True, preserve=False,
    )
    assert not success
    assert "etcd volume group wipe failed" in msg
    assert "remove_etcd_markers" not in cluster.actions
    # Kafka should have completed successfully
    assert "wipe_vg_10.60.0.104" in cluster.actions


def test_behavioral_etcd_node_override_discovery():
    """TC-UT-009 Behavioral: Etcd discovers nodes from node_overrides when map is gone."""
    cluster = StubCluster(
        disk_map_rows=None,
        disk_map_file_exists=False,
        node_overrides=[{"node": "10.60.0.102"}, {"node": "10.60.0.103"}],
        api_reachable=False,
    )
    success, _, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=False, has_etcd_storage_entry=True, preserve=False,
    )
    assert success
    assert "etcd_wipe_vg_10.60.0.102" in cluster.actions
    assert "etcd_wipe_vg_10.60.0.103" in cluster.actions


def test_behavioral_etcd_warn_skip_when_no_nodes():
    """TC-UT-009 Behavioral: Etcd warns and skips when no control-plane nodes found."""
    cluster = StubCluster(
        disk_map_rows=None,
        disk_map_file_exists=False,
        api_reachable=False,
    )
    success, msg, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=False, has_etcd_storage_entry=True, preserve=False,
    )
    assert success, "Should succeed (warn and skip) when no etcd nodes found"
    assert "etcd_warn_no_nodes" in cluster.actions
    assert details["cluster_alive_after"] is False  # api_reachable was already False


# ---------------------------------------------------------------------------
# Idempotent re-run behavioral tests
# ---------------------------------------------------------------------------


def test_behavioral_idempotent_rerun_cluster_down():
    """TC-UT-009 Behavioral: Re-run after full teardown succeeds (cluster already down).

    Simulates: disk map deleted, API unreachable, no labels available.
    Both Kafka and etcd should warn-and-skip gracefully.
    """
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=None,
        disk_map_file_exists=False,
        labelled_nodes=[],
        control_plane_nodes=[],
        api_reachable=False,
    )
    success, msg, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=True, has_etcd_storage_entry=True, preserve=False,
    )
    assert success, f"Re-run must succeed, got: {msg}"
    assert details["api_checked"] is True
    assert "kafka_warn_no_workers" in cluster.actions
    assert "etcd_warn_no_nodes" in cluster.actions
    # No destructive actions should fire
    destructive = [a for a in cluster.actions if "wipe_vg" in a]
    assert len(destructive) == 0, "No VG wipes should run on re-run"


def test_behavioral_idempotent_rerun_with_node_overrides():
    """TC-UT-009 Behavioral: Re-run when disk map is gone but node_overrides exist.

    node_overrides from storage_config.yml are always available, so the etcd
    wipe block discovers nodes from them. The LVM wipe shell script uses
    `if vgs "$vg"` which is a no-op on already-wiped VGs.
    """
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=None,
        disk_map_file_exists=False,
        labelled_nodes=[],
        control_plane_nodes=[],
        node_overrides=[{"node": "10.60.0.102"}],
        api_reachable=False,
    )
    success, msg, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=True, has_etcd_storage_entry=True, preserve=False,
    )
    assert success
    # Kafka warns because no workers found
    assert "kafka_warn_no_workers" in cluster.actions
    # Etcd discovers via node_overrides and executes (idempotent via if vgs)
    assert "etcd_wipe_vg_10.60.0.102" in cluster.actions


def test_behavioral_api_down_skips_kubectl_but_wipes_disks():
    """TC-UT-009 Behavioral: When API is down, kubectl/helm tasks are skipped but disk wipe runs."""
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=[
            {"node": "10.60.0.104", "purpose": "kafka"},
            {"node": "10.60.0.102", "purpose": "etcd"},
        ],
        api_reachable=False,
    )
    success, msg, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=True, has_etcd_storage_entry=True, preserve=False,
    )
    assert success
    # kubectl/helm tasks should NOT be in actions
    assert "delete_storageclass" not in cluster.actions
    assert "remove_labels" not in cluster.actions
    assert "uninstall_topolvm" not in cluster.actions
    assert "delete_namespace" not in cluster.actions
    # But disk wipes should still run
    assert "wipe_vg_10.60.0.104" in cluster.actions
    assert "etcd_wipe_vg_10.60.0.102" in cluster.actions


def test_behavioral_cluster_alive_after_kafka_only():
    """TC-UT-009 Behavioral: Cluster stays alive when only Kafka is wiped (no etcd)."""
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=[{"node": "10.60.0.104", "purpose": "kafka"}],
    )
    success, _, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=True, has_etcd_storage_entry=False, preserve=False,
    )
    assert success
    assert details["cluster_alive_after"] is True, "Cluster should remain alive after Kafka-only wipe"


def test_behavioral_cluster_dead_after_etcd_wipe():
    """TC-UT-009 Behavioral: Cluster is dead after etcd wipe."""
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=[
            {"node": "10.60.0.104", "purpose": "kafka"},
            {"node": "10.60.0.102", "purpose": "etcd"},
        ],
    )
    success, _, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=True, has_etcd_storage_entry=True, preserve=False,
    )
    assert success
    assert details["cluster_alive_after"] is False, "Cluster must be dead after etcd wipe"


# ---------------------------------------------------------------------------
# PXE mapping discovery behavioral tests
# ---------------------------------------------------------------------------


def test_behavioral_pxe_discovers_etcd_nodes_without_overrides():
    """TC-UT-009 Behavioral: PXE mapping discovers all CP nodes including those without node_overrides."""
    # Simulates: 10.60.0.101 is in the functional group but has no node_override.
    # 10.60.0.102 and 10.60.0.103 are in node_overrides. All 3 must be wiped.
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=None,
        disk_map_file_exists=False,
        api_reachable=False,
        node_overrides=[{"node": "10.60.0.102"}, {"node": "10.60.0.103"}],
        pxe_etcd_nodes=["10.60.0.101", "10.60.0.102", "10.60.0.103"],
    )
    success, _, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=False, has_etcd_storage_entry=True, preserve=False,
    )
    assert success
    assert "etcd_wipe_vg_10.60.0.101" in cluster.actions, (
        "Node without override must be discovered via PXE mapping"
    )
    assert "etcd_wipe_vg_10.60.0.102" in cluster.actions
    assert "etcd_wipe_vg_10.60.0.103" in cluster.actions
    assert details["cluster_alive_after"] is False


def test_behavioral_kafka_skips_pxe_discovery():
    """TC-UT-009 Behavioral: Kafka does NOT use PXE mapping (would hit workers without Kafka disks)."""
    # With API down and disk map gone, Kafka has no source -> warns and skips.
    # This is correct: PXE would include workers that never had omnia-kafka-vg.
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=None,
        disk_map_file_exists=False,
        api_reachable=False,
    )
    success, _, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=True, has_etcd_storage_entry=False, preserve=False,
    )
    assert success
    assert "kafka_warn_no_workers" in cluster.actions
    wipe_actions = [a for a in cluster.actions if "wipe_vg" in a]
    assert len(wipe_actions) == 0, "No VG wipes should run without discovery sources"


def test_behavioral_pxe_deduplicates_with_other_sources():
    """TC-UT-009 Behavioral: PXE nodes are deduplicated with disk map and override nodes."""
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=[{"node": "10.60.0.102", "purpose": "etcd"}],
        api_reachable=False,
        node_overrides=[{"node": "10.60.0.103"}],
        pxe_etcd_nodes=["10.60.0.101", "10.60.0.102", "10.60.0.103"],
    )
    success, _, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=False, has_etcd_storage_entry=True, preserve=False,
    )
    assert success
    # All 3 should be wiped, but each only once (deduplicated)
    wipe_actions = [a for a in cluster.actions if "etcd_wipe_vg" in a]
    assert len(wipe_actions) == 3, "Each node wiped exactly once"
    assert "etcd_wipe_vg_10.60.0.101" in cluster.actions
    assert "etcd_wipe_vg_10.60.0.102" in cluster.actions
    assert "etcd_wipe_vg_10.60.0.103" in cluster.actions


def test_behavioral_pxe_idempotent_rerun_all_sources_down():
    """TC-UT-009 Behavioral: Re-run with API down, disk map gone, PXE CSV discovers etcd nodes."""
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=None,
        disk_map_file_exists=False,
        api_reachable=False,
        # PXE mapping provides etcd discovery; Kafka has no PXE source
        pxe_etcd_nodes=["10.60.0.101", "10.60.0.102", "10.60.0.103"],
    )
    success, _, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=True, has_etcd_storage_entry=True, preserve=False,
    )
    assert success
    # Kafka warns-and-skips (no sources), etcd uses PXE
    assert "kafka_warn_no_workers" in cluster.actions
    assert "etcd_wipe_vg_10.60.0.101" in cluster.actions
    assert "etcd_wipe_vg_10.60.0.102" in cluster.actions
    assert details["cluster_alive_after"] is False


# ---------------------------------------------------------------------------
# HAProxy mode behavioral tests
# ---------------------------------------------------------------------------


def test_behavioral_haproxy_mode_overrides_vip():
    """TC-UT-009 Behavioral: HAProxy mode overrides VIP with real CP node and kubectl works."""
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=[
            {"node": "10.60.0.104", "purpose": "kafka"},
        ],
        api_reachable=True,
        api_mode="haproxy",
    )
    success, _, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=True, has_etcd_storage_entry=False, preserve=False,
    )
    assert success
    assert details["api_mode"] == "haproxy"
    assert details["vip_overridden"] is True
    # In HAProxy mode, kubectl still works (delegated to real CP node)
    assert "delete_storageclass" in cluster.actions
    assert "wipe_vg_10.60.0.104" in cluster.actions


def test_behavioral_haproxy_mode_etcd_and_kafka():
    """TC-UT-009 Behavioral: HAProxy mode handles both Kafka and etcd cleanup correctly."""
    cluster = StubCluster(
        active_pvcs=[],
        disk_map_rows=[
            {"node": "10.60.0.104", "purpose": "kafka"},
            {"node": "10.60.0.102", "purpose": "etcd"},
        ],
        api_reachable=True,
        api_mode="haproxy",
        pxe_etcd_nodes=["10.60.0.101", "10.60.0.102", "10.60.0.103"],
    )
    success, _, details = cluster.evaluate_full_cleanup(
        has_kafka_storage_entry=True, has_etcd_storage_entry=True, preserve=False,
    )
    assert success
    assert details["vip_overridden"] is True
    # Kafka kubectl tasks ran (API reachable via real CP node)
    assert "delete_storageclass" in cluster.actions
    assert "wipe_vg_10.60.0.104" in cluster.actions
    # Etcd teardown ran
    assert "etcd_wipe_vg_10.60.0.101" in cluster.actions
    assert "etcd_wipe_vg_10.60.0.102" in cluster.actions
    assert "etcd_wipe_vg_10.60.0.103" in cluster.actions
    assert details["cluster_alive_after"] is False


# ---------------------------------------------------------------------------
# Telemetry Isilon export test (FR-5.2)
# ---------------------------------------------------------------------------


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
