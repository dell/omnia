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

"""Read-only helpers for Kafka-on-local-disk FVT (ER-ORCH-011-telemetry-kafka-wiring).

Every helper runs ``kubectl get`` on the kube_vip through the existing
``run_on_kube_vip`` path and returns parsed data; none changes the cluster.
Assertions stay in the tests.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from omnia_auto import read_yaml_key

from ..vars.common_vars import TELEMETRY_NAMESPACE
from .telemetry_func import load_telemetry_config_from_target, run_on_kube_vip

KAFKA_LOCAL_STORAGE_CLASS = "omnia-kafka-local"
KAFKA_NODE_LABEL = "omnia.dell.com/kafka-storage=true"
KAFKA_CLUSTER_SELECTOR = "strimzi.io/cluster=kafka"
KAFKA_POOL_LABEL = "strimzi.io/pool-name"
KAFKA_POOLS = ("controller", "broker")
KAFKA_POD_ID = 1001
CFG_KEY_LOCAL_DISK = "telemetry_sinks.kafka.kafka_on_local_disk"
CFG_KEY_OPT_IN = "telemetry_sinks.kafka.two_node_opt_in"


def _kubectl_json(host: Any, args: str) -> dict[str, Any]:
    """Run ``kubectl get <args> -o json`` on the kube_vip and parse the result."""
    result = run_on_kube_vip(host, f"kubectl get {args} -o json")
    if result.rc != 0 or not result.stdout.strip():
        return {"items": []}
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        return {"items": []}


def kafka_local_settings(host: Any) -> dict[str, bool]:
    """Return the switch and opt-in values from the target telemetry_config.yml."""
    config = load_telemetry_config_from_target(host)
    return {
        "kafka_on_local_disk": read_yaml_key(config, CFG_KEY_LOCAL_DISK, default=False) is True,
        "two_node_opt_in": read_yaml_key(config, CFG_KEY_OPT_IN, default=False) is True,
    }


def labelled_node_names(host: Any) -> list[str]:
    """Return the names of nodes that carry the Kafka label."""
    data = _kubectl_json(host, f"nodes --selector {KAFKA_NODE_LABEL}")
    return sorted(item["metadata"]["name"] for item in data.get("items", []))


def _pool_from_name(name: str) -> str:
    """Return the pool from a Strimzi PVC name such as ``data-0-kafka-broker-0``."""
    return next((pool for pool in KAFKA_POOLS if f"-kafka-{pool}-" in name), "")


def telemetry_pvcs(host: Any) -> list[dict[str, Any]]:
    """Return every PVC in the telemetry namespace with its class and phase."""
    data = _kubectl_json(host, f"pvc --namespace {TELEMETRY_NAMESPACE}")
    pvcs = []
    for item in data.get("items", []):
        labels = item.get("metadata", {}).get("labels", {}) or {}
        pvcs.append({
            "name": item["metadata"]["name"],
            "kafka": labels.get("strimzi.io/cluster") == "kafka",
            "pool": labels.get(KAFKA_POOL_LABEL) or _pool_from_name(item["metadata"]["name"]),
            "storage_class": item.get("spec", {}).get("storageClassName") or "",
            "phase": item.get("status", {}).get("phase", ""),
        })
    return pvcs


def kafka_pods(host: Any) -> list[dict[str, Any]]:
    """Return Kafka broker and controller pods with node, pool and security data."""
    data = _kubectl_json(
        host, f"pods --namespace {TELEMETRY_NAMESPACE} --selector {KAFKA_CLUSTER_SELECTOR}"
    )
    pods = []
    for item in data.get("items", []):
        labels = item.get("metadata", {}).get("labels", {}) or {}
        if labels.get(KAFKA_POOL_LABEL) not in KAFKA_POOLS:
            continue
        spec = item.get("spec", {})
        statuses = item.get("status", {}).get("containerStatuses", []) or []
        pods.append({
            "name": item["metadata"]["name"],
            "pool": labels[KAFKA_POOL_LABEL],
            "node": spec.get("nodeName", ""),
            "ready": bool(statuses) and all(status.get("ready") for status in statuses),
            "security_context": spec.get("securityContext", {}) or {},
            "container_contexts": [
                container.get("securityContext", {}) or {}
                for container in spec.get("containers", [])
            ],
            "host_path": any("hostPath" in volume for volume in spec.get("volumes", []) or []),
        })
    return pods


def kafka_node_pools(host: Any) -> dict[str, dict[str, Any]]:
    """Return the KafkaNodePool specs keyed by pool name."""
    data = _kubectl_json(host, f"kafkanodepools --namespace {TELEMETRY_NAMESPACE}")
    return {item["metadata"]["name"]: item.get("spec", {}) for item in data.get("items", [])}


def pools_by_node(pods: list[dict[str, Any]]) -> dict[tuple[str, str], int]:
    """Count pods per (pool, node) pair."""
    counts: dict[tuple[str, str], int] = {}
    for pod in pods:
        key = (pod["pool"], pod["node"])
        counts[key] = counts.get(key, 0) + 1
    return counts


def uses_group_zero(pod: dict[str, Any]) -> bool:
    """Return True when the pod or a container runs with group 0."""
    contexts = [pod["security_context"], *pod["container_contexts"]]
    if any(context.get("runAsGroup") == 0 or context.get("fsGroup") == 0 for context in contexts):
        return True
    return 0 in (pod["security_context"].get("supplementalGroups") or [])


# ── Kafka Performance Helpers (ER-ORCH-011-kafka-performance-test) ───────────

KAFKA_CLIENT_POD = "kafka-client"
KAFKA_BOOTSTRAP_SERVER = "kafka-kafka-bootstrap.telemetry.svc.cluster.local:9093"


def ensure_kafka_client_pod(host: Any) -> bool:
    """Ensure kafka-client pod is running with mTLS certificates mounted."""
    status_cmd = (
        f"kubectl get pod {KAFKA_CLIENT_POD} --namespace {TELEMETRY_NAMESPACE} "
        "-o jsonpath='{.status.phase}'"
    )
    result = run_on_kube_vip(host, status_cmd)
    if result.rc == 0 and result.stdout.strip() == "Running":
        check_cfg = (
            f"kubectl exec -n {TELEMETRY_NAMESPACE} {KAFKA_CLIENT_POD} -- "
            "test -f /tmp/client.properties"
        )
        if run_on_kube_vip(host, check_cfg).rc == 0:
            return True

    del_cmd = (
        f"kubectl delete pod {KAFKA_CLIENT_POD} --namespace {TELEMETRY_NAMESPACE} "
        "--ignore-not-found=true --force --grace-period=0"
    )
    run_on_kube_vip(host, del_cmd)

    manifest = f"""apiVersion: v1
kind: Pod
metadata:
  name: {KAFKA_CLIENT_POD}
  namespace: {TELEMETRY_NAMESPACE}
  labels:
    app: {KAFKA_CLIENT_POD}
spec:
  nodeSelector:
    node-role.kubernetes.io/control-plane: ""
  tolerations:
  - key: "node-role.kubernetes.io/control-plane"
    operator: "Exists"
    effect: "NoSchedule"
  containers:
  - name: {KAFKA_CLIENT_POD}
    image: quay.io/strimzi/kafka:1.2.0-kafka-4.3.1
    command: ["/bin/bash", "-c", "sleep 86400"]
    volumeMounts:
    - name: kafkapump-user-certs
      mountPath: /certs/user
      readOnly: true
    - name: kafka-cluster-ca-cert
      mountPath: /certs/cluster-ca
      readOnly: true
  volumes:
  - name: kafkapump-user-certs
    secret:
      secretName: kafkapump
  - name: kafka-cluster-ca-cert
    secret:
      secretName: kafka-cluster-ca-cert
  restartPolicy: Never
"""
    apply_cmd = f"cat <<'EOF' | kubectl apply -f -\n{manifest}\nEOF"
    run_on_kube_vip(host, apply_cmd)

    # Wait up to 30s for pod to reach Running state
    for _ in range(6):
        res = run_on_kube_vip(host, status_cmd)
        if res.rc == 0 and res.stdout.strip() == "Running":
            break
        time.sleep(5)

    # Configure client.properties with PKCS12 SSL credentials
    setup_cfg = f"""kubectl exec -n {TELEMETRY_NAMESPACE} {KAFKA_CLIENT_POD} -- /bin/bash -c '
KEY_PASS=$(cat /certs/user/user.password)
TRUST_PASS=$(cat /certs/cluster-ca/ca.password)
cat <<EOF > /tmp/client.properties
security.protocol=SSL
ssl.truststore.type=PKCS12
ssl.truststore.location=/certs/cluster-ca/ca.p12
ssl.truststore.password=$TRUST_PASS
ssl.keystore.type=PKCS12
ssl.keystore.location=/certs/user/user.p12
ssl.keystore.password=$KEY_PASS
ssl.endpoint.identification.algorithm=
bootstrap.servers={KAFKA_BOOTSTRAP_SERVER}
EOF
'"""
    cfg_res = run_on_kube_vip(host, setup_cfg)
    return cfg_res.rc == 0


def get_kafka_under_replicated_partitions(host: Any) -> int:
    """Return the count of currently under-replicated partitions in Kafka."""
    ensure_kafka_client_pod(host)
    cmd = (
        f"kubectl exec -n {TELEMETRY_NAMESPACE} {KAFKA_CLIENT_POD} -- /bin/bash -c '"
        f"/opt/kafka/bin/kafka-topics.sh --bootstrap-server {KAFKA_BOOTSTRAP_SERVER} "
        "--command-config /tmp/client.properties --describe --under-replicated-partitions'"
    )
    result = run_on_kube_vip(host, cmd)
    if result.rc != 0:
        return -1
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    return len(lines)


def get_kafka_node_storage_metrics(host: Any) -> list[dict[str, Any]]:
    """Return storage and memory usage percentages for all Kafka-labelled nodes."""
    nodes = labelled_node_names(host)
    metrics = []
    for node in nodes:
        vg_cmd = "vgs omnia-kafka-vg --units g --noheadings -o vg_size,vg_free"
        vg_res = host.run(f"ssh -o StrictHostKeyChecking=no root@{node} '{vg_cmd}'")
        disk_pct = 0.0
        if vg_res.rc == 0 and vg_res.stdout.strip():
            parts = vg_res.stdout.strip().split()
            if len(parts) >= 2:
                try:
                    size = float(parts[0].replace("g", "").replace("G", ""))
                    free = float(parts[1].replace("g", "").replace("G", ""))
                    used = size - free
                    disk_pct = round((used / size) * 100, 2) if size > 0 else 0.0
                except (ValueError, ZeroDivisionError):
                    # Unparseable VG size output or zero size; leave disk_pct at default 0.0
                    disk_pct = 0.0

        mem_cmd = "free -m | awk '/Mem:/ {printf(\"%.2f\", ($3/$2)*100)}'"
        mem_res = host.run(f"ssh -o StrictHostKeyChecking=no root@{node} \"{mem_cmd}\"")
        mem_pct = 0.0
        if mem_res.rc == 0 and mem_res.stdout.strip():
            try:
                mem_pct = float(mem_res.stdout.strip())
            except ValueError:
                # Unparseable memory output; leave mem_pct at default 0.0
                mem_pct = 0.0

        metrics.append({
            "node": node,
            "disk_used_pct": disk_pct,
            "mem_used_pct": mem_pct,
        })
    return metrics


def run_kafka_producer_benchmark(
    host: Any,
    topic: str = "loadtest-max-perf",
    num_records: int = 50000,
    record_size: int = 1024,
    throughput: int = 10000,
) -> dict[str, Any]:
    """Execute kafka-producer-perf-test.sh and parse metrics."""
    ensure_kafka_client_pod(host)
    # Ensure test topic exists with 3 partitions and RF 2
    create_cmd = (
        f"kubectl exec -n {TELEMETRY_NAMESPACE} {KAFKA_CLIENT_POD} -- /bin/bash -c '"
        f"/opt/kafka/bin/kafka-topics.sh --bootstrap-server {KAFKA_BOOTSTRAP_SERVER} "
        f"--command-config /tmp/client.properties --create --if-not-exists "
        f"--topic {topic} --partitions 3 --replication-factor 2'"
    )
    run_on_kube_vip(host, create_cmd)

    bench_cmd = (
        f"kubectl exec -n {TELEMETRY_NAMESPACE} {KAFKA_CLIENT_POD} -- /bin/bash -c '"
        f"/opt/kafka/bin/kafka-producer-perf-test.sh --topic {topic} "
        f"--num-records {num_records} --record-size {record_size} "
        f"--throughput {throughput} --command-config /tmp/client.properties'"
    )
    result = run_on_kube_vip(host, bench_cmd)
    if result.rc != 0:
        return {"error": result.stderr or result.stdout, "rc": result.rc}

    matches = re.findall(
        r'(\d+)\s+records sent,\s+([\d.]+)\s+records/sec\s+\(([\d.]+)\s+MB/sec\),\s+'
        r'([\d.]+)\s+ms avg latency,\s+([\d.]+)\s+ms max latency(?:,\s+(\d+)\s+ms 50th)?'
        r'(?:,\s+(\d+)\s+ms 95th)?(?:,\s+(\d+)\s+ms 99th)?(?:,\s+([\d.]+)\s+ms 99\.9th)?',
        result.stdout
    )
    if not matches:
        return {"raw_output": result.stdout, "parsed": False}

    last_match = matches[-1]
    return {
        "parsed": True,
        "records_sent": int(last_match[0]),
        "records_per_sec": float(last_match[1]),
        "mb_per_sec": float(last_match[2]),
        "avg_latency_ms": float(last_match[3]),
        "max_latency_ms": float(last_match[4]),
        "p50_latency_ms": float(last_match[5]) if last_match[5] else 0.0,
        "p95_latency_ms": float(last_match[6]) if last_match[6] else 0.0,
        "p99_latency_ms": float(last_match[7]) if last_match[7] else 0.0,
        "p999_latency_ms": float(last_match[8]) if last_match[8] else 0.0,
    }


def cleanup_kafka_test_topic(host: Any, topic: str = "loadtest-max-perf") -> bool:
    """Delete the benchmark test topic from Kafka."""
    cmd = (
        f"kubectl exec -n {TELEMETRY_NAMESPACE} {KAFKA_CLIENT_POD} -- /bin/bash -c '"
        f"/opt/kafka/bin/kafka-topics.sh --bootstrap-server {KAFKA_BOOTSTRAP_SERVER} "
        f"--command-config /tmp/client.properties --delete --if-exists --topic {topic}'"
    )
    res = run_on_kube_vip(host, cmd)
    return res.rc == 0


def cleanup_kafka_client_pod(host: Any) -> bool:
    """Delete the temporary kafka-client test pod from the telemetry namespace."""
    cmd = (
        f"kubectl delete pod {KAFKA_CLIENT_POD} --namespace {TELEMETRY_NAMESPACE} "
        "--ignore-not-found=true --force --grace-period=0"
    )
    res = run_on_kube_vip(host, cmd)
    return res.rc == 0
