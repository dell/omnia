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
