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

"""Kafka-on-local-disk rules for Telemetry (ER-ORCH-011-telemetry-kafka-wiring).

Telemetry owns the decision to place Kafka on the Orchestrator Kafka
StorageClass. Before any KafkaNodePool is applied it checks, from data only
(no Orchestrator role import, HLD section 8):

* the Kafka StorageClass exists (FR-4.4);
* every node labelled ``omnia.dell.com/kafka-storage=true`` has an enabled
  ``purpose: kafka`` row in the approved disk map and an ``ok`` status
  (FR-4.4);
* the Kafka-labelled node count selects a supported topology (FR-4.2);
* the TopoLVM-reported free space of ``omnia-kafka-vg`` on every labelled node
  is at least N x ``persistence_size`` (FR-3.3).

Free space is the TopoLVM Node annotation ``capacity.topolvm.io/<device
class>``. TopoLVM already subtracts its ``spare-gb`` reserve from that value,
so it is the space a PVC can actually use.

The module has no Ansible imports so that it can be unit tested directly.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from typing import Any

# Cross-domain contract with Orchestrator (HLD sections 4.2 and 8).
KAFKA_STORAGE_CLASS = "omnia-kafka-local"
KAFKA_NODE_LABEL_KEY = "omnia.dell.com/kafka-storage"
KAFKA_NODE_LABEL_VALUE = "true"
KAFKA_VOLUME_GROUP = "omnia-kafka-vg"
TOPOLVM_CAPACITY_PREFIX = "capacity.topolvm.io/"
MAP_SUBDIRECTORY = "kafka_disk_mapping"
MAP_FILE_NAME = "disk-map.approved.json"
STATUS_OK = "ok"
PURPOSE_KAFKA = "kafka"

ANTI_AFFINITY_REQUIRED = "required"
ANTI_AFFINITY_PREFERRED = "preferred"

# Strimzi values derived from the Kafka-labelled node count (ER FR-4.2 table).
# They are the same for every supported topology and are not user-configurable.
POOL_REPLICAS = 3
REPLICATION_FACTOR = 3
MIN_INSYNC_REPLICAS = 2
PODS_PER_NODE_STANDARD = 2
PODS_PER_NODE_TWO_NODE = 4
MIN_NODES = 2
PRODUCTION_NODES = 3
RECOMMENDED_NODES = 4

_SIZE_PATTERN = re.compile(r"^([0-9]{1,15})(Ki|Mi|Gi|Ti|Pi|Ei)$")
_UNIT_POWER = {"Ki": 1, "Mi": 2, "Gi": 3, "Ti": 4, "Pi": 5, "Ei": 6}
_GIB = 1024 ** 3

TWO_NODE_WARNING = (
    "Kafka runs on 2 Kafka-labelled nodes with two_node_opt_in: 3 brokers and "
    "3 controllers are placed 2 + 1. Losing the node with two controllers stops "
    "the controller quorum, and losing either node can stop producers, until the "
    "node returns. This topology is for PoC use only."
)
NO_SPARE_WARNING = (
    "Kafka runs on 3 Kafka-labelled nodes, so there is no spare: a failed node "
    "leaves its broker Pending until another node is labelled. 4 Kafka-labelled "
    "nodes are recommended."
)


@dataclass
class Topology:
    """Kafka placement derived from the Kafka-labelled node count."""

    node_count: int
    pods_per_node: int
    anti_affinity: str
    broker_replicas: int = POOL_REPLICAS
    controller_replicas: int = POOL_REPLICAS
    replication_factor: int = REPLICATION_FACTOR
    min_insync_replicas: int = MIN_INSYNC_REPLICAS

    def as_dict(self) -> dict[str, Any]:
        """Return the topology as a plain dictionary for Ansible facts."""
        return {
            "node_count": self.node_count,
            "pods_per_node": self.pods_per_node,
            "anti_affinity": self.anti_affinity,
            "broker_replicas": self.broker_replicas,
            "controller_replicas": self.controller_replicas,
            "replication_factor": self.replication_factor,
            "min_insync_replicas": self.min_insync_replicas,
        }


@dataclass
class GateResult:
    """Outcome of the Kafka local-storage gate."""

    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    topology: Topology | None = None
    nodes: list[dict[str, Any]] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """Return True when no check failed."""
        return not self.errors


@dataclass
class GateInput:
    """Everything the gate needs, already read from the cluster and NFS."""

    persistence_size: str
    two_node_opt_in: bool
    storage_class_exists: bool
    labelled_nodes: list[dict[str, Any]]
    map_rows: list[dict[str, Any]] | None
    map_error: str
    statuses: dict[str, dict[str, Any]]
    map_path: str = ""
    storage_class: str = KAFKA_STORAGE_CLASS
    volume_group: str = KAFKA_VOLUME_GROUP


# ---------------------------------------------------------------------------
# Sizes
# ---------------------------------------------------------------------------

def parse_size(size: str) -> int:
    """Convert a Kubernetes binary quantity such as ``8Gi`` to bytes.

    Args:
        size: Quantity in the ``telemetry_config.json`` form ``<n><Ki..Ei>``.

    Returns:
        The size in bytes.

    Raises:
        ValueError: When the value is not a supported binary quantity.
    """
    match = _SIZE_PATTERN.match(str(size).strip())
    if not match:
        raise ValueError(
            f"persistence_size '{size}' is not a binary quantity such as '8Gi'."
        )
    return int(match.group(1)) * (1024 ** _UNIT_POWER[match.group(2)])


def format_size(size_bytes: int) -> str:
    """Return a readable GiB value, exact when the size is a whole GiB."""
    if size_bytes % _GIB == 0:
        return f"{size_bytes // _GIB}Gi"
    return f"{size_bytes / _GIB:.2f}Gi"


# ---------------------------------------------------------------------------
# Topology (FR-4.2)
# ---------------------------------------------------------------------------

def resolve_topology(node_count: int, two_node_opt_in: bool) -> tuple[Topology | None, str]:
    """Return the Kafka topology for a Kafka-labelled node count.

    Args:
        node_count: Number of nodes labelled ``omnia.dell.com/kafka-storage=true``.
        two_node_opt_in: Value of ``telemetry_sinks.kafka.two_node_opt_in``.

    Returns:
        ``(topology, "")`` for a supported count, or ``(None, message)``.
    """
    if node_count < MIN_NODES:
        return None, (
            f"{node_count} node(s) carry the Kafka label "
            f"{KAFKA_NODE_LABEL_KEY}={KAFKA_NODE_LABEL_VALUE}; at least "
            f"{MIN_NODES} are required ({PRODUCTION_NODES} for production, "
            f"{RECOMMENDED_NODES} recommended)."
        )
    if node_count == MIN_NODES:
        if not two_node_opt_in:
            return None, (
                f"{MIN_NODES} nodes carry the Kafka label; {MIN_NODES} nodes require "
                "telemetry_sinks.kafka.two_node_opt_in: true, and at least "
                f"{PRODUCTION_NODES} nodes are recommended."
            )
        return Topology(node_count, PODS_PER_NODE_TWO_NODE, ANTI_AFFINITY_PREFERRED), ""
    return Topology(node_count, PODS_PER_NODE_STANDARD, ANTI_AFFINITY_REQUIRED), ""


def topology_warnings(topology: Topology, two_node_opt_in: bool) -> list[str]:
    """Return the non-blocking warnings for a supported topology."""
    if topology.node_count == MIN_NODES:
        return [TWO_NODE_WARNING]
    warnings = []
    if topology.node_count == PRODUCTION_NODES:
        warnings.append(NO_SPARE_WARNING)
    if two_node_opt_in:
        warnings.append(
            f"two_node_opt_in is ignored because {topology.node_count} nodes carry "
            "the Kafka label."
        )
    return warnings


# ---------------------------------------------------------------------------
# Approved disk map and per-node status (FR-2.5, FR-2.7)
# ---------------------------------------------------------------------------

def map_digest(rows: list[dict[str, Any]]) -> str:
    """Return the approved-map checksum in the form Orchestrator writes it."""
    canonical = json.dumps(rows, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_map(map_path: str) -> tuple[list[dict[str, Any]] | None, str]:
    """Read and verify the approved disk map.

    Args:
        map_path: Path of ``disk-map.approved.json``.

    Returns:
        ``(rows, "")`` when the map is readable and its checksum matches,
        otherwise ``(None, reason)``.
    """
    if not os.path.isfile(map_path):
        return None, f"approved disk map {map_path} does not exist"
    try:
        with open(map_path, "r", encoding="utf-8") as map_file:
            data = json.load(map_file)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return None, f"approved disk map {map_path} is unreadable ({exc.__class__.__name__})"
    rows = data.get("rows") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        return None, f"approved disk map {map_path} has no list of rows"
    if data.get("checksum") != map_digest(rows):
        return None, f"approved disk map {map_path} checksum does not match its rows"
    return rows, ""


def load_status(status_dir: str, node: str) -> dict[str, Any] | None:
    """Return ``status-<node>.json`` from the map folder, or None when absent."""
    path = os.path.join(status_dir, f"status-{node}.json")
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as status_file:
            data = json.load(status_file)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {"result": "unreadable", "reason": f"{path} is not valid JSON"}
    return data if isinstance(data, dict) else {"result": "unreadable", "reason": path}


def enabled_kafka_rows(rows: list[dict[str, Any]] | None) -> dict[str, dict[str, Any]]:
    """Index enabled ``purpose: kafka`` rows by node (admin IP)."""
    indexed: dict[str, dict[str, Any]] = {}
    for row in rows or []:
        if row.get("purpose") != PURPOSE_KAFKA or row.get("enabled") is False:
            continue
        indexed[str(row.get("node", ""))] = row
    return indexed


# ---------------------------------------------------------------------------
# Kubernetes Node objects
# ---------------------------------------------------------------------------

def node_identity(node: dict[str, Any]) -> tuple[str, list[str]]:
    """Return the Node name and every name the disk map may use for it.

    The approved map keys rows by admin IP. A Node is matched by its name and
    by its InternalIP addresses, so clusters that register nodes by hostname
    are still matched.
    """
    name = str(node.get("metadata", {}).get("name", ""))
    keys = [name]
    for address in node.get("status", {}).get("addresses", []) or []:
        if address.get("type") == "InternalIP" and address.get("address"):
            keys.append(str(address["address"]))
    return name, keys


def node_free_bytes(node: dict[str, Any], volume_group: str) -> int | None:
    """Return the TopoLVM free bytes for ``volume_group`` on a Node, or None."""
    annotations = node.get("metadata", {}).get("annotations", {}) or {}
    raw = annotations.get(f"{TOPOLVM_CAPACITY_PREFIX}{volume_group}")
    if raw is None or not str(raw).isdigit():
        return None
    return int(raw)


# ---------------------------------------------------------------------------
# Gate
# ---------------------------------------------------------------------------

def _prerequisite_errors(gate_input: GateInput, kafka_rows: dict[str, Any]) -> list[str]:
    """Return the cluster-wide reasons why no Kafka local storage is usable."""
    reasons = []
    if not gate_input.storage_class_exists:
        reasons.append(f"StorageClass '{gate_input.storage_class}' does not exist")
    if gate_input.map_error:
        reasons.append(gate_input.map_error)
    elif not kafka_rows:
        reasons.append(
            f"approved disk map {gate_input.map_path} has no enabled purpose 'kafka' row"
        )
    if not reasons:
        return []
    return [
        "kafka_on_local_disk is true but no Kafka local storage was prepared: "
        + "; ".join(reasons)
        + ". Declare a purpose 'kafka' entry in storage_config.yml and run "
        "Orchestrator, or set kafka_on_local_disk: false. Kafka is not deployed "
        "on the default StorageClass."
    ]


def _row_and_status_error(
    name: str, keys: list[str], gate_input: GateInput, kafka_rows: dict[str, Any]
) -> str:
    """Return the map or status error for one labelled node, or ''."""
    if gate_input.map_rows is None:
        return ""
    map_key = next((key for key in keys if key in kafka_rows), "")
    if not map_key:
        return (
            f"node {name}: carries the Kafka label but has no enabled purpose "
            f"'kafka' row in {gate_input.map_path}. Remove the label or add the "
            "node to the kafka entry in storage_config.yml."
        )
    status = gate_input.statuses.get(map_key)
    if status is None:
        return (
            f"node {name}: no status-{map_key}.json in the disk map folder; its "
            "Kafka disk was never reported as prepared. Check the node's "
            "cloud-init log /var/log/local-disk-prep.log."
        )
    result = str(status.get("result", ""))
    if result != STATUS_OK:
        reason = status.get("reason") or "no reason recorded"
        action = status.get("action") or "Check /var/log/local-disk-prep.log on the node."
        return (
            f"node {name}: Kafka disk status is '{result}', expected '{STATUS_OK}' "
            f"({reason}). {action}"
        )
    return ""


def _capacity_error(
    name: str, node: dict[str, Any], gate_input: GateInput, required: int, pods: int
) -> str:
    """Return the volume-group or free-space error for one node, or ''."""
    free = node_free_bytes(node, gate_input.volume_group)
    if free is None:
        return (
            f"node {name}: volume group '{gate_input.volume_group}' is not reported "
            f"by TopoLVM (Node annotation {TOPOLVM_CAPACITY_PREFIX}"
            f"{gate_input.volume_group} is missing). Check that the volume group "
            "exists on the node and that the topolvm-node pod is Ready."
        )
    if free < required:
        return (
            f"node {name}: '{gate_input.volume_group}' has {format_size(free)} free "
            f"but {pods} Kafka PVCs of {gate_input.persistence_size} need "
            f"{format_size(required)}. Use a larger Kafka disk or lower "
            "persistence_size."
        )
    return ""


def evaluate_gate(gate_input: GateInput) -> GateResult:
    """Run every Kafka local-storage check and collect all failures.

    Args:
        gate_input: Cluster, map and status data gathered by the caller.

    Returns:
        The gate result. ``errors`` lists every failing check so that one run
        names every failing node (FR-4.4).
    """
    result = GateResult()
    kafka_rows = enabled_kafka_rows(gate_input.map_rows)
    result.errors.extend(_prerequisite_errors(gate_input, kafka_rows))

    try:
        pvc_bytes = parse_size(gate_input.persistence_size)
    except ValueError as exc:
        result.errors.append(str(exc))
        return result

    count = len(gate_input.labelled_nodes)
    topology, topology_error = resolve_topology(count, gate_input.two_node_opt_in)
    if topology_error:
        result.errors.append(topology_error)
    pods = topology.pods_per_node if topology else _fallback_pods(count)
    required = pods * pvc_bytes

    for node in sorted(gate_input.labelled_nodes, key=lambda item: node_identity(item)[0]):
        name, keys = node_identity(node)
        node_errors = [
            message
            for message in (
                _row_and_status_error(name, keys, gate_input, kafka_rows),
                _capacity_error(name, node, gate_input, required, pods),
            )
            if message
        ]
        result.errors.extend(node_errors)
        result.nodes.append({
            "name": name,
            "free_bytes": node_free_bytes(node, gate_input.volume_group),
            "required_bytes": required,
            "ok": not node_errors,
        })

    if topology and not result.errors:
        result.topology = topology
        result.warnings.extend(topology_warnings(topology, gate_input.two_node_opt_in))
    return result


def _fallback_pods(node_count: int) -> int:
    """Return the per-node pod count used for capacity when N is unsupported."""
    if node_count == MIN_NODES:
        return PODS_PER_NODE_TWO_NODE
    return PODS_PER_NODE_STANDARD


def collect_statuses(map_dir: str, rows: list[dict[str, Any]] | None) -> dict[str, dict[str, Any]]:
    """Read the status file of every node that has an enabled kafka row."""
    statuses: dict[str, dict[str, Any]] = {}
    for node in enabled_kafka_rows(rows):
        status = load_status(map_dir, node)
        if status is not None:
            statuses[node] = status
    return statuses
