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
- FR-5.1: The Kubernetes API host is resolved from an ordered candidate list and probed; the floating
  address is never the only candidate.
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
PROBE_TASKS = K8S_CLEANUP_TASKS / "probe_api_host.yml"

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


def _by_name(tasks, fragment):
    return next((t for t in tasks if fragment in t.get("name", "")), None)


@pytest.fixture
def probe_tasks():
    """Load probe_api_host.yml tasks."""
    assert PROBE_TASKS.exists(), f"probe_api_host.yml not found at {PROBE_TASKS}"
    with open(PROBE_TASKS, encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def test_api_probe_is_included_per_candidate_in_order(cleanup_local_storage_tasks):
    """TC-UT-009: Candidates are probed one by one, stopping once one answered."""
    task = _by_name(cleanup_local_storage_tasks, "Probe the API host candidates in order")
    assert task is not None, "Candidate probe loop must exist"
    assert task.get("ansible.builtin.include_tasks") == "probe_api_host.yml"
    assert "_cleanup_api_hosts.candidates" in str(task.get("loop"))
    assert task.get("loop_control", {}).get("loop_var") == "_cleanup_candidate"
    when_conds = [str(c) for c in task.get("when", [])]
    assert any("dry_run" in c for c in when_conds)
    assert any("_local_storage_preserve" in c for c in when_conds)


def test_api_probe_is_read_only_and_survives_unreachable_hosts(probe_tasks):
    """TC-UT-009: The probe never fails the run: unreachable hosts and timeouts are caught."""
    block = probe_tasks[0]
    assert "not (_k8s_api_available | bool)" in str(block.get("when")), (
        "An include loop is expanded before it runs, so the block itself must skip the "
        "candidates after the first that answered"
    )
    assert "rescue" in block, "A timeout raises TimedOutException and needs a rescue"
    default_probe = _by_name(block["block"], "through the node's admin kubeconfig")
    assert default_probe is not None
    command = default_probe["ansible.builtin.command"]["cmd"]
    assert "get --raw=/readyz" in command
    assert default_probe.get("failed_when") is False
    assert default_probe.get("ignore_unreachable") is True
    assert default_probe.get("timeout")


def test_api_probe_falls_back_to_the_nodes_own_api_server(probe_tasks):
    """TC-UT-009: A floating address or local HAProxy that is down does not hide a live API server."""
    block = probe_tasks[0]["block"]
    direct = _by_name(block, "node's own API server directly")
    assert direct is not None
    command = direct["ansible.builtin.command"]["cmd"]
    assert "--server https://{{ _cleanup_candidate.host }}:6443" in command
    when_conds = [str(c) for c in direct.get("when", [])]
    assert any("control_plane" in c for c in when_conds), (
        "The direct probe applies to control-plane nodes only, never to the floating address"
    )
    record = _by_name(block, "Record the candidate that answered")
    facts = record["ansible.builtin.set_fact"]
    for key in ("cleanup_k8s_api_host", "_k8s_api_available",
                "_cleanup_kubectl_server_arg", "_cleanup_helm_server_arg"):
        assert key in facts, f"The answering candidate must set {key}"
    assert "--kube-apiserver" in str(facts["_cleanup_helm_server_arg"])


def test_api_result_is_initialised_before_probing(cleanup_local_storage_tasks):
    """TC-UT-009: The API result starts as unavailable so an empty candidate list skips kubectl/helm."""
    init = _by_name(cleanup_local_storage_tasks, "Initialise the API host result")
    assert init is not None
    facts = init["ansible.builtin.set_fact"]
    assert facts["_k8s_api_available"] is False
    assert facts["cleanup_k8s_api_host"] == ""
    names = [t.get("name", "") for t in cleanup_local_storage_tasks]
    assert names.index(init["name"]) < names.index(
        next(n for n in names if "Probe the API host candidates in order" in n)
    )


def test_unavailable_api_message_separates_a_live_cluster_from_a_finished_teardown(
    cleanup_local_storage_tasks,
):
    """TC-UT-009: With markers present the skipped cleanup is a warning that lists the hosts tried."""
    task = _by_name(cleanup_local_storage_tasks, "Report that no Kubernetes API host answered")
    assert task is not None
    msg = str(task["ansible.builtin.debug"]["msg"])
    assert "markers_found" in msg and "_cleanup_api_tried" in msg
    assert "NOT cleaned" in msg and "previous full teardown" in msg


def test_kubectl_and_helm_carry_the_server_override(cleanup_local_storage_tasks):
    """TC-UT-009: Every kubectl/helm command honours the override chosen by the probe."""
    text = (K8S_CLEANUP_TASKS / "cleanup_local_storage.yml").read_text(encoding="utf-8")
    commands = [
        line.strip() for line in text.splitlines()
        if line.strip().startswith(("kubectl ", "helm "))
    ]
    assert len(commands) >= 7, "kubectl and helm commands were not found"
    for command in commands:
        arg = "_cleanup_kubectl_server_arg" if command.startswith("kubectl") else "_cleanup_helm_server_arg"
        assert arg in command, f"{command[:60]} does not carry {arg}"


def test_floating_address_is_no_longer_the_api_host_variable(cleanup_local_storage_tasks):
    """TC-UT-009: Nothing is delegated to a variable named after the floating address."""
    text = (K8S_CLEANUP_TASKS / "cleanup_local_storage.yml").read_text(encoding="utf-8")
    assert "cleanup_kube_vip" not in text
    assert "delegate_to: \"{{ cleanup_k8s_api_host" in text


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


def test_resolver_receives_mapping_network_spec_markers_and_floating_address(
    cleanup_local_storage_tasks,
):
    """TC-UT-009: The candidate order is computed from the inputs, the markers and the configured address."""
    task = _by_name(cleanup_local_storage_tasks, "Resolve the Kubernetes API host candidates")
    assert task is not None, "API host resolver task must exist"
    args = task["resolve_cleanup_api_hosts"]
    assert "pxe_mapping_file_path" in str(args["mapping_path"])
    assert "network_spec.yml" in str(args["network_spec_path"])
    assert "cluster_state" in str(args["state_dir"])
    assert "_cleanup_configured_vip" in str(args["configured_vip"])
    assert "service_kube_control_plane" in str(args["control_plane_prefixes"])


def test_candidates_are_added_to_the_inventory_before_probing(cleanup_local_storage_tasks):
    """TC-UT-009: Every candidate is in the in-memory inventory before it is delegated to."""
    names = [t.get("name", "") for t in cleanup_local_storage_tasks]
    resolve_idx = next(i for i, n in enumerate(names) if "Resolve the Kubernetes API host candidates" in n)
    add_idx = next(i for i, n in enumerate(names) if "Add the API host candidates to the in-memory inventory" in n)
    probe_idx = next(i for i, n in enumerate(names) if "Probe the API host candidates in order" in n)
    assert resolve_idx < add_idx < probe_idx
    add_task = cleanup_local_storage_tasks[add_idx]
    assert "_cleanup_api_hosts.candidates" in str(add_task.get("loop"))
    assert add_task["ansible.builtin.add_host"]["groups"] == "_cleanup_control_plane"


def test_pxe_read_precedes_the_resolver(cleanup_local_storage_tasks):
    """TC-UT-009: The shared PXE read stays before the resolver so the etcd node discovery can reuse it."""
    names = [t.get("name", "") for t in cleanup_local_storage_tasks]
    pxe_idx = next(i for i, n in enumerate(names) if "Read PXE mapping CSV for node discovery" in n)
    resolve_idx = next(i for i, n in enumerate(names) if "Resolve the Kubernetes API host candidates" in n)
    assert pxe_idx < resolve_idx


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


def test_etcd_fail_closed_when_no_api_host(cleanup_local_storage_tasks):
    """TC-UT-009: Etcd teardown fails closed when no API host can be resolved."""
    outer_tasks, _cp_tasks = _get_etcd_teardown_tasks(cleanup_local_storage_tasks)
    fail_task = next(
        (t for t in outer_tasks
         if "Fail closed when no Kubernetes API host is resolved" in t.get("name", "")),
        None,
    )
    assert fail_task is not None
    fail_msg = fail_task.get("ansible.builtin.fail", {}).get("msg", "")
    assert "k8s_cleanup_etcd_no_api_host_fail_msg" in fail_msg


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


def test_api_host_resolution_triggers_for_kafka_or_etcd(cleanup_local_storage_tasks):
    """TC-UT-009: API host resolution triggers when either Kafka or etcd entries exist."""
    for fragment in ("Resolve the configured floating address", "Resolve the Kubernetes API host candidates"):
        task = _by_name(cleanup_local_storage_tasks, fragment)
        assert task is not None, fragment
        combined = " ".join(str(c) for c in task.get("when", []))
        assert "_cleanup_kafka_disk_entries" in combined, fragment
        assert "_cleanup_etcd_disk_entries" in combined, fragment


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


CLEANUP_VARS = ORCH_ROLES / "cleanup" / "vars" / "main.yml"


def _render_control_plane_prefixes(cleanup_local_storage_tasks, entries):
    """Render the resolver's control_plane_prefixes expression for the given disk entries."""
    import jinja2  # pylint: disable=import-outside-toplevel

    task = _by_name(cleanup_local_storage_tasks, "Resolve the Kubernetes API host candidates")
    expression = str(task["resolve_cleanup_api_hosts"]["control_plane_prefixes"])
    env = jinja2.Environment()
    env.filters["flatten"] = lambda seq: [
        item for part in seq for item in (part if isinstance(part, list) else [part])
    ]
    return yaml.safe_load(
        env.from_string(expression).render(_cleanup_etcd_disk_entries=entries)
    )


@pytest.mark.parametrize(
    ("entries", "expected"),
    [
        ([{"functional_group_prefix": ["a_cp", "b_cp"]}, {"name": "x"}], ["a_cp", "b_cp"]),
        ([{"functional_group_prefix": "c_cp"}, {"functional_group_prefix": None}], ["c_cp"]),
        ([{"name": "no-prefix"}], ["service_kube_control_plane"]),
        ([], ["service_kube_control_plane"]),
    ],
)
def test_control_plane_prefixes_tolerate_entries_without_a_prefix(
    cleanup_local_storage_tasks, entries, expected
):
    """TC-UT-009: An etcd entry without functional_group_prefix cannot break the resolver call."""
    assert _render_control_plane_prefixes(cleanup_local_storage_tasks, entries) == expected


def test_probe_reads_the_admin_kubeconfig_from_a_variable():
    """TC-UT-009: The admin kubeconfig path is one role variable, not a literal in the probe."""
    probe_text = PROBE_TASKS.read_text(encoding="utf-8")
    assert "/etc/kubernetes/admin.conf" not in probe_text
    assert probe_text.count("{{ k8s_cleanup_admin_kubeconfig }}") == 2
    with open(CLEANUP_VARS, encoding="utf-8") as handle:
        role_vars = yaml.safe_load(handle)
    assert role_vars["k8s_cleanup_admin_kubeconfig"] == "/etc/kubernetes/admin.conf"


def test_etcd_failure_message_explains_the_fail_closed_choice():
    """TC-UT-009: The message names both causes and says etcd, unlike Kafka, is not wiped."""
    with open(CLEANUP_VARS, encoding="utf-8") as handle:
        message = " ".join(yaml.safe_load(handle)["k8s_cleanup_etcd_no_api_host_fail_msg"].split())
    assert "every candidate was tried and none answered" in message
    assert "no control-plane node is in the PXE mapping" in message
    assert "unlike Kafka local storage, etcd is not wiped without an API answer" in message
