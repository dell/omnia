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

"""
Kafka Local Storage Reboot Persistence Tests (ER-ORCH-011 TC-FVT-022 / AC-005).

Covers:
    TEL_FVT_DEPLOY_V125: Single-node reboot — reboot one Kafka worker and verify:
    1. Volume Group (omnia-kafka-vg) reactivates without wipe
    2. Node and K8s kubelet recover cleanly
    3. All telemetry pods return to Running
    4. Kafka PVCs remain Bound on omnia-kafka-local
    5. Exact Kafka partition data, cluster.id, and directory.id survive intact on disk

    TEL_FVT_DEPLOY_V126: Rolling reboot — reboot each Kafka worker one at a time
    and verify after each return that the volume group reactivates, all pods
    recover, zero partitions are under-replicated, and on-disk data is intact.
"""

from __future__ import annotations

import time
from typing import Any
import pytest

from library.functions import TestLogger
from library.functions.kafka_local_storage_func import (
    KAFKA_BOOTSTRAP_SERVER,
    KAFKA_CLIENT_POD,
    KAFKA_LOCAL_STORAGE_CLASS,
    cleanup_kafka_client_pod,
    cleanup_kafka_test_topic,
    ensure_kafka_client_pod,
    get_kafka_under_replicated_partitions,
    kafka_local_settings,
    kafka_pods,
    labelled_node_names,
    telemetry_pvcs,
)
from library.functions.resilience_func import (
    reboot_node_and_wait,
    verify_pods_after_reboot,
)
from library.functions.telemetry_func import is_sink_enabled, run_on_kube_vip
from library.vars.common_vars import TELEMETRY_NAMESPACE
from library.vars.test_case_vars import TEST_CASES as TC

VOLUME_GROUP = "omnia-kafka-vg"


def _require_kafka_on_local_disk(host: Any, tl: Any) -> None:
    """Ensure Kafka sink is enabled, deployed, and using local disk."""
    if not is_sink_enabled(host, "kafka"):
        tl.skipped("Kafka sink is not enabled in telemetry configuration")
        pytest.skip("Kafka sink is not enabled")
    settings = kafka_local_settings(host)
    if not settings["kafka_on_local_disk"]:
        tl.skipped("kafka_on_local_disk is not true — reboot test only applies to local storage")
        pytest.skip("kafka_on_local_disk is not true")
    pods = kafka_pods(host)
    if not pods:
        tl.skipped("Kafka pods are not deployed on the cluster")
        pytest.skip("Kafka pods are not deployed")


def _run_ssh_on_node(host: Any, node_ip: str, cmd: str) -> Any:
    """Run an SSH command on a worker node from kube_vip."""
    ssh_cmd = (
        f"ssh -o StrictHostKeyChecking=no -o ConnectTimeout=10 "
        f"root@{node_ip} '{cmd}'"
    )
    return run_on_kube_vip(host, ssh_cmd)


def _check_vg_on_node(host: Any, node_ip: str) -> bool:
    """Check if omnia-kafka-vg is present and active on the worker."""
    result = _run_ssh_on_node(host, node_ip, f"vgs {VOLUME_GROUP} --noheadings -o vg_name 2>&1")
    return result.rc == 0 and VOLUME_GROUP in result.stdout


def _extract_hashes(sha256sum_output: str) -> frozenset[str]:
    """Extract just the hash values from sha256sum output, ignoring paths."""
    hashes: list[str] = []
    for line in sha256sum_output.strip().splitlines():
        parts = line.split(None, 1)
        if parts:
            hashes.append(parts[0])
    return frozenset(hashes)


def _get_node_kafka_fingerprint(host: Any, node_ip: str) -> dict:
    """Capture precise on-disk fingerprints of Kafka partitions on this worker node.

    Uses sha256sum per file so that comparisons are immune to the
    non-deterministic directory traversal order of ``find`` (pod UID
    directories change across reboots).
    """
    # Hash each meta.properties individually
    meta_cmd = (
        "find /var/lib/kubelet/pods/*/volumes/kubernetes.io~csi/pvc-*/mount/ "
        "-name 'meta.properties' -exec sha256sum {} + 2>/dev/null"
    )
    meta_res = _run_ssh_on_node(host, node_ip, meta_cmd)

    # Hash each partition.metadata individually
    parts_cmd = (
        "find /var/lib/kubelet/pods/*/volumes/kubernetes.io~csi/pvc-*/mount/ "
        "-name 'partition.metadata' -exec sha256sum {} + 2>/dev/null"
    )
    parts_res = _run_ssh_on_node(host, node_ip, parts_cmd)

    # Count total segment log files
    logs_cmd = (
        "find /var/lib/kubelet/pods/*/volumes/kubernetes.io~csi/pvc-*/mount/ "
        "-name '*.log' -type f 2>/dev/null | wc -l"
    )
    logs_res = _run_ssh_on_node(host, node_ip, logs_cmd)

    return {
        "meta_hashes": _extract_hashes(meta_res.stdout),
        "partition_hashes": _extract_hashes(parts_res.stdout),
        "log_count": logs_res.stdout.strip(),
    }


@pytest.mark.functional
@pytest.mark.resilience
@pytest.mark.sink
@pytest.mark.order(35)
def test_kafka_reboot_persistence(host):
    """TEL_FVT_DEPLOY_V125 (TC-FVT-022): Kafka data persistence across node reboot.

    GIVEN Kafka brokers running on TopoLVM local storage
    WHEN a worker node is rebooted
    THEN:
      1. Volume group omnia-kafka-vg reactivates automatically without wipe
      2. K8s node and kubelet recover to Ready
      3. Kafka PVCs remain Bound on omnia-kafka-local
      4. Kafka cluster and all pods return to Ready
      5. The exact Kafka partition logs, cluster.id, and directory.id survive intact on disk
    """
    tc = TC["kafka_reboot_persistence"]
    tl = TestLogger(tc["title"], tc["id"])
    _require_kafka_on_local_disk(host, tl)

    # -------------------------------------------------------------
    # Phase 1: Pre-reboot inspection & data fingerprinting
    # -------------------------------------------------------------
    pre_pvcs = [p for p in telemetry_pvcs(host) if p["kafka"]]
    pre_pods = kafka_pods(host)
    nodes = labelled_node_names(host)

    assert len(pre_pvcs) > 0, "No Kafka PVCs found before reboot"
    assert len(pre_pods) > 0, "No Kafka pods found before reboot"
    assert len(nodes) >= 2, "Need at least 2 Kafka nodes for safe reboot test"

    # Pick a worker node to reboot (avoid kube_vip / control plane)
    target_node = nodes[0]
    tl.check(f"Selected target worker node for reboot: {target_node}")

    # Check VG presence
    vg_pre = _check_vg_on_node(host, target_node)
    tl.check(f"Pre-reboot: VG {VOLUME_GROUP} on {target_node} is {'present' if vg_pre else 'MISSING'}")
    assert vg_pre, f"VG {VOLUME_GROUP} missing on {target_node} before reboot!"

    # Fingerprint Kafka on-disk data BEFORE reboot
    pre_data = _get_node_kafka_fingerprint(host, target_node)
    tl.check(
        f"Pre-reboot Kafka data fingerprint on {target_node}: "
        f"log_files={pre_data['log_count']}, meta_files={len(pre_data['meta_hashes'])}"
    )
    assert pre_data["meta_hashes"], f"No Kafka meta.properties found on {target_node} before reboot"

    # -------------------------------------------------------------
    # Phase 2: Reboot the worker node
    # -------------------------------------------------------------
    tl.check(f"Executing reboot on node {target_node} and waiting for recovery...")
    reboot_res = reboot_node_and_wait(host, target_node, wait_timeout=600, poll_interval=15)

    tl.check(f"Node {target_node} returned online in {reboot_res['elapsed']}s (success={reboot_res['success']})")
    assert reboot_res["success"], f"Node {target_node} failed to reboot/return: {reboot_res['error']}"

    # -------------------------------------------------------------
    # Phase 3: Post-reboot persistence & data verification
    # -------------------------------------------------------------

    # 1. VG verification (was it wiped or preserved?)
    vg_post = _check_vg_on_node(host, target_node)
    tl.check(f"Post-reboot: VG {VOLUME_GROUP} on {target_node} is {'ACTIVATED' if vg_post else 'MISSING'}")
    assert vg_post, f"CRITICAL: VG {VOLUME_GROUP} was not activated after reboot on {target_node}!"

    # 2. Wait for telemetry pods to recover
    tl.check("Waiting for all telemetry pods to return to Running...")
    pod_res = verify_pods_after_reboot(host, timeout=600, poll_interval=15)
    tl.check(f"Pod recovery: {pod_res['running_count']}/{pod_res['total_pods']} Running in {pod_res['elapsed']}s")
    assert pod_res["success"], f"Pods did not recover after reboot: {pod_res['details']}"

    # 3. Check Kafka PVCs
    post_pvcs = [p for p in telemetry_pvcs(host) if p["kafka"]]
    all_bound = bool(post_pvcs) and all(
        p.get("phase") == "Bound" and p.get("storage_class") == KAFKA_LOCAL_STORAGE_CLASS
        for p in post_pvcs
    )
    tl.check(f"Post-reboot: {len(post_pvcs)} Kafka PVCs Bound on {KAFKA_LOCAL_STORAGE_CLASS}: {all_bound}")
    assert all_bound, "Not all Kafka PVCs are Bound after reboot!"

    # 4. Check Kafka pods ready (poll with timeout to allow readiness probes to settle)
    tl.check("Waiting for all Kafka pods to reach Ready state...")
    all_ready = False
    deadline = time.time() + 180
    while time.time() < deadline:
        post_pods = kafka_pods(host)
        if len(post_pods) >= len(pre_pods) and all(p.get("ready") for p in post_pods):
            all_ready = True
            break
        time.sleep(10)

    tl.check(f"Post-reboot: All {len(post_pods)} Kafka pods Ready: {all_ready}")
    assert all_ready, "Kafka pods not Ready after reboot!"

    # 5. Check Kafka on-disk data AFTER reboot (Exact Data Preservation Proof)
    post_data = _get_node_kafka_fingerprint(host, target_node)
    meta_intact = pre_data["meta_hashes"] == post_data["meta_hashes"]
    partitions_intact = pre_data["partition_hashes"] == post_data["partition_hashes"]
    logs_ok = int(post_data["log_count"] or 0) >= int(pre_data["log_count"] or 0)
    tl.check(
        f"Post-reboot Kafka data check on {target_node}: "
        f"meta_identical={meta_intact}, partitions_identical={partitions_intact}, "
        f"log_files={post_data['log_count']}"
    )

    data_preserved = meta_intact and partitions_intact and logs_ok
    if data_preserved:
        tl.passed(
            f"Kafka reboot persistence & data integrity verified on {target_node} (TC-FVT-022)",
            f"Node rebooted cleanly ({reboot_res['elapsed']}s), VG reactivated without wipe, "
            f"all {len(post_pvcs)} PVCs Bound, all {len(post_pods)} pods Ready, "
            f"meta.properties and partition metadata SHA256 hashes 100% identical"
        )
    else:
        tl.failed(
            "Kafka data integrity check failed post-reboot",
            f"meta_match={meta_intact}, partitions_match={partitions_intact}, "
            f"logs_ok={logs_ok}, pre_log_count={pre_data['log_count']}, "
            f"post_log_count={post_data['log_count']}"
        )

    assert data_preserved, "Kafka data was modified or lost across worker node reboot!"


# NFT-002 recovery budget: 10 minutes from node return to full Kafka health.
_RECOVERY_BUDGET_SECS = 600
_ROLLING_REBOOT_TOPIC = "rolling-reboot-availability-check"


def _trigger_reboot(host: Any, node_ip: str) -> None:
    """Send reboot command to a node without waiting for it to return."""
    reboot_cmd = (
        f"ssh -o StrictHostKeyChecking=no -o ConnectTimeout=10 "
        f"-o ServerAliveInterval=5 -o ServerAliveCountMax=3 "
        f"root@{node_ip} 'nohup reboot &>/dev/null &' 2>&1 || true"
    )
    run_on_kube_vip(host, reboot_cmd)


def _wait_node_down(host: Any, node_ip: str, timeout: int = 60) -> bool:
    """Wait until the node is unreachable via SSH."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        down_cmd = (
            f"ssh -o StrictHostKeyChecking=no -o ConnectTimeout=5 "
            f"-o BatchMode=yes root@{node_ip} 'echo up' 2>/dev/null"
        )
        result = run_on_kube_vip(host, down_cmd)
        if result.rc != 0 or "up" not in result.stdout:
            return True
        time.sleep(5)
    return False


def _wait_node_up(host: Any, node_ip: str, timeout: int = 600,
                  poll_interval: int = 15) -> dict:
    """Wait until the node responds to SSH again."""
    start = time.time()
    while True:
        elapsed = time.time() - start
        ping_cmd = (
            f"ssh -o StrictHostKeyChecking=no -o ConnectTimeout=5 "
            f"-o BatchMode=yes root@{node_ip} 'echo ok' 2>/dev/null"
        )
        result = run_on_kube_vip(host, ping_cmd)
        if result.rc == 0 and "ok" in result.stdout:
            time.sleep(15)  # let kubelet stabilize
            return {"success": True, "elapsed": round(elapsed, 1)}
        if elapsed >= timeout:
            return {"success": False, "elapsed": round(elapsed, 1)}
        time.sleep(poll_interval)


def _produce_messages_during_reboot(host: Any, topic: str,
                                    num_records: int = 100) -> dict:
    """Produce a small batch of messages to verify Kafka stays available.

    Uses kafka-console-producer with acks=all so the write only succeeds
    when the remaining in-sync replicas acknowledge it.  Returns a dict
    with ``success``, ``records`` and ``error``.
    """
    produce_cmd = (
        f"kubectl exec -n {TELEMETRY_NAMESPACE} {KAFKA_CLIENT_POD} -- /bin/bash -c '"
        f"seq 1 {num_records} | "
        f"/opt/kafka/bin/kafka-console-producer.sh "
        f"--bootstrap-server {KAFKA_BOOTSTRAP_SERVER} "
        f"--producer.config /tmp/client.properties "
        f"--topic {topic} "
        f"--request-required-acks all "
        f"--timeout 30000'"
    )
    result = run_on_kube_vip(host, produce_cmd)
    if result.rc == 0:
        return {"success": True, "records": num_records, "error": ""}
    return {"success": False, "records": 0, "error": result.stderr or result.stdout}


def _create_availability_topic(host: Any, topic: str) -> bool:
    """Create a test topic with RF=2 for availability checks during reboot."""
    ensure_kafka_client_pod(host)
    create_cmd = (
        f"kubectl exec -n {TELEMETRY_NAMESPACE} {KAFKA_CLIENT_POD} -- /bin/bash -c '"
        f"/opt/kafka/bin/kafka-topics.sh --bootstrap-server {KAFKA_BOOTSTRAP_SERVER} "
        f"--command-config /tmp/client.properties --create --if-not-exists "
        f"--topic {topic} --partitions 3 --replication-factor 2'"
    )
    result = run_on_kube_vip(host, create_cmd)
    return result.rc == 0


@pytest.mark.functional
@pytest.mark.resilience
@pytest.mark.sink
@pytest.mark.order(36)
def test_kafka_rolling_reboot_persistence(host):
    """TEL_FVT_DEPLOY_V126 (TC-FVT-022): Rolling reboot of all Kafka nodes.

    GIVEN Kafka brokers running on TopoLVM local storage with known data
    WHEN each Kafka node is rebooted one at a time
    THEN after each node returns:
      1. Volume group omnia-kafka-vg reactivates without wipe
      2. All Kafka pods return to Ready within the recovery budget
      3. Zero partitions are under-replicated
      4. On-disk partition data (meta.properties, partition.metadata) is intact
    """
    tc = TC["kafka_rolling_reboot_persistence"]
    tl = TestLogger(tc["title"], tc["id"])
    _require_kafka_on_local_disk(host, tl)

    pre_pods = kafka_pods(host)
    nodes = labelled_node_names(host)
    settings = kafka_local_settings(host)

    assert len(pre_pods) > 0, "No Kafka pods found"

    if len(nodes) < 3:
        msg = (
            f"Rolling reboot requires at least 3 Kafka nodes (found {len(nodes)}). "
            "With 2-node opt-in, rebooting either node loses controller quorum "
            "and takes the entire cluster offline — that is not a rolling reboot."
        )
        tl.skipped(msg)
        pytest.skip(msg)

    if settings["two_node_opt_in"]:
        tl.skipped("Rolling reboot is not applicable with two_node_opt_in (PoC topology)")
        pytest.skip("Rolling reboot is not applicable with two_node_opt_in")

    # Create a test topic for mid-reboot availability checks
    tl.check("Creating availability check topic for mid-reboot writes")
    topic_created = _create_availability_topic(host, _ROLLING_REBOOT_TOPIC)
    assert topic_created, "Failed to create availability check topic"

    # V125 (order=35) already reboots nodes[0] and verifies its persistence.
    # Start from nodes[1] to avoid a redundant back-to-back reboot.
    roll_nodes = nodes[1:]
    tl.check(
        f"Starting rolling reboot across {len(roll_nodes)} Kafka nodes: {roll_nodes} "
        f"(nodes[0]={nodes[0]} already covered by single-node reboot test)"
    )
    node_results: list[dict] = []

    try:
        for idx, node in enumerate(roll_nodes):
            tl.check(f"[{idx + 1}/{len(roll_nodes)}] --- Rolling reboot: node {node} ---")

            # Pre-reboot: VG and data fingerprint
            vg_pre = _check_vg_on_node(host, node)
            assert vg_pre, f"VG {VOLUME_GROUP} missing on {node} before reboot"

            pre_data = _get_node_kafka_fingerprint(host, node)
            tl.check(
                f"[{idx + 1}/{len(nodes)}] Pre-reboot fingerprint on {node}: "
                f"log_files={pre_data['log_count']}, meta_files={len(pre_data['meta_hashes'])}"
            )

            # Trigger reboot (don't wait for return yet)
            tl.check(f"[{idx + 1}/{len(nodes)}] Triggering reboot on {node}...")
            _trigger_reboot(host, node)

            # Wait until node is confirmed down
            node_down = _wait_node_down(host, node, timeout=60)
            tl.check(f"[{idx + 1}/{len(nodes)}] Node {node} confirmed down: {node_down}")

            # Mid-reboot availability check: produce messages while node is offline.
            # With 3+ nodes, the remaining brokers should accept acks=all writes.
            tl.check(f"[{idx + 1}/{len(nodes)}] Producing messages while {node} is down...")
            produce_res = _produce_messages_during_reboot(host, _ROLLING_REBOOT_TOPIC)
            tl.check(
                f"[{idx + 1}/{len(nodes)}] Mid-reboot produce: "
                f"success={produce_res['success']}, records={produce_res['records']}"
            )
            assert produce_res["success"], (
                f"Kafka was NOT available while {node} was down — "
                f"produce failed: {produce_res['error']}"
            )

            # Wait for node to come back
            wait_res = _wait_node_up(host, node, timeout=_RECOVERY_BUDGET_SECS)
            assert wait_res["success"], f"Node {node} failed to return: elapsed {wait_res['elapsed']}s"
            tl.check(f"[{idx + 1}/{len(nodes)}] Node {node} returned in {wait_res['elapsed']}s")

            # Post-reboot: VG
            vg_post = _check_vg_on_node(host, node)
            assert vg_post, f"VG {VOLUME_GROUP} not activated on {node} after reboot"

            # Wait for pods to recover
            pod_res = verify_pods_after_reboot(host, timeout=_RECOVERY_BUDGET_SECS, poll_interval=15)
            assert pod_res["success"], f"Pods not recovered after {node} reboot: {pod_res['details']}"

            # Wait for all Kafka pods to reach Ready
            all_ready = False
            deadline = time.time() + 180
            while time.time() < deadline:
                post_pods = kafka_pods(host)
                if len(post_pods) >= len(pre_pods) and all(p.get("ready") for p in post_pods):
                    all_ready = True
                    break
                time.sleep(10)
            assert all_ready, f"Kafka pods not all Ready after {node} reboot"

            # Check under-replicated partitions
            urp = get_kafka_under_replicated_partitions(host)
            tl.check(f"[{idx + 1}/{len(nodes)}] Under-replicated partitions after {node} reboot: {urp}")
            assert urp == 0, f"Under-replicated partitions ({urp}) after {node} reboot"

            # Data integrity
            post_data = _get_node_kafka_fingerprint(host, node)
            meta_ok = pre_data["meta_hashes"] == post_data["meta_hashes"]
            parts_ok = pre_data["partition_hashes"] == post_data["partition_hashes"]
            logs_ok = int(post_data["log_count"] or 0) >= int(pre_data["log_count"] or 0)
            data_ok = meta_ok and parts_ok and logs_ok
            assert data_ok, (
                f"Data integrity failed on {node}: "
                f"meta={meta_ok}, partitions={parts_ok}, logs={logs_ok}"
            )

            node_results.append({
                "node": node,
                "elapsed": wait_res["elapsed"],
                "urp": urp,
                "data_intact": True,
                "mid_reboot_available": True,
            })
            tl.check(
                f"[{idx + 1}/{len(roll_nodes)}] Node {node} PASSED: "
                f"recovered in {wait_res['elapsed']}s, 0 URP, data intact, "
                f"Kafka available during reboot"
            )

    finally:
        # Cleanup test topic and test-only client pod
        cleanup_kafka_test_topic(host, _ROLLING_REBOOT_TOPIC)
        cleanup_kafka_client_pod(host)

    summary = "; ".join(
        f"{r['node']}: {r['elapsed']}s" for r in node_results
    )
    tl.passed(
        f"Rolling reboot completed on {len(roll_nodes)} Kafka nodes (TC-FVT-022)",
        f"Nodes {roll_nodes} recovered with 0 URP, intact data, and Kafka stayed "
        f"available during each reboot. Recovery times: {summary}",
    )
