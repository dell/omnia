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

"""Unit tests for the Kafka local-storage gate rules.

ER-ORCH-011-telemetry-kafka-wiring:
    TC-UT-006  capacity gate (FR-3.3), boundary at equality
    TC-UT-007  placement and topology rules (FR-4.2)
    FR-4.4     missing-disk errors name every failing node; no fallback
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = REPO_ROOT / "src/telemetry/plugins/module_utils/kafka_local_storage.py"
DATA_DIR = Path(__file__).resolve().parent / "data" / "kafka_local_storage"
GIB = 1024 ** 3
LABEL_KEY = "omnia.dell.com/kafka-storage"
CAPACITY_KEY = "capacity.topolvm.io/omnia-kafka-vg"
STATUS_OK = "ok"
MAP_PATH = "/share/local_disk_mapping/disk-map.approved.json"


def _load_rules():
    """Import the production module by path (it has no Ansible imports)."""
    spec = importlib.util.spec_from_file_location("kafka_local_storage", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["kafka_local_storage"] = module
    spec.loader.exec_module(module)
    return module


rules = _load_rules()


def _node(name: str, free_bytes: int | None, address: str = "") -> dict[str, Any]:
    """Build a Kubernetes Node object as returned by kubectl -o json."""
    annotations = {} if free_bytes is None else {CAPACITY_KEY: str(free_bytes)}
    addresses = [{"type": "InternalIP", "address": address or name}]
    return {
        "metadata": {"name": name, "labels": {LABEL_KEY: "true"}, "annotations": annotations},
        "status": {"addresses": addresses},
    }


def _row(node: str, enabled: bool = True) -> dict[str, Any]:
    """Build an approved-map kafka row."""
    row = {
        "node": node, "entry": "kafka_disk", "purpose": "kafka",
        "disk_id": f"SERIAL-{node}", "disk_identity": "serial",
        "disk_type": "ssd", "model": None,
    }
    if not enabled:
        row["enabled"] = False
    return row


def _gate(
    nodes: list[dict[str, Any]],
    *,
    size: str = "8Gi",
    opt_in: bool = False,
    rows: list[dict[str, Any]] | None = None,
    statuses: dict[str, dict[str, Any]] | None = None,
    storage_class_exists: bool = True,
    map_error: str = "",
):
    """Run the gate with every labelled node prepared unless overridden."""
    names = [node["metadata"]["name"] for node in nodes]
    if rows is None and not map_error:
        rows = [_row(name) for name in names]
    if statuses is None:
        statuses = {name: {"result": STATUS_OK} for name in names}
    return rules.evaluate_gate(rules.GateInput(
        persistence_size=size,
        two_node_opt_in=opt_in,
        storage_class_exists=storage_class_exists,
        labelled_nodes=nodes,
        map_rows=None if map_error else rows,
        map_error=map_error,
        statuses=statuses,
        map_path=MAP_PATH,
    ))


def _three_nodes(free_bytes: int) -> list[dict[str, Any]]:
    return [_node(f"10.0.0.{index}", free_bytes) for index in (1, 2, 3)]


# ---------------------------------------------------------------------------
# TC-UT-006: capacity gate (FR-3.3)
# ---------------------------------------------------------------------------

def test_capacity_equal_to_requirement_passes():
    """GIVEN free space equal to N x persistence_size WHEN the gate runs THEN it passes."""
    result = _gate(_three_nodes(2 * 8 * GIB))
    assert result.passed, result.errors
    assert result.topology.pods_per_node == 2
    assert all(node["required_bytes"] == 16 * GIB for node in result.nodes)


def test_capacity_one_byte_below_requirement_fails_naming_node_and_sizes():
    """GIVEN free space one byte below WHEN the gate runs THEN it fails naming node and sizes."""
    nodes = _three_nodes(16 * GIB)
    nodes[1] = _node("10.0.0.2", 16 * GIB - 1)
    result = _gate(nodes)
    assert not result.passed
    assert len(result.errors) == 1
    message = result.errors[0]
    assert message.startswith("node 10.0.0.2:")
    assert "16Gi" in message and "16.00Gi free" in message
    assert result.topology is None


def test_capacity_short_node_reports_required_and_free_sizes():
    """FR-3.3 scenario: 10Gi free against 16Gi required names the node and both sizes."""
    nodes = _three_nodes(20 * GIB)
    nodes[2] = _node("10.0.0.3", 10 * GIB)
    result = _gate(nodes)
    assert result.errors == [
        "node 10.0.0.3: 'omnia-kafka-vg' has 10Gi free but 2 Kafka PVCs of 8Gi "
        "need 16Gi. Use a larger Kafka disk or lower persistence_size."
    ]


def test_two_node_opt_in_requires_four_pvcs_per_node():
    """N = 4 for the 2-node opt-in: 32Gi passes and one byte less fails."""
    passing = _gate([_node("a", 32 * GIB), _node("b", 32 * GIB)], opt_in=True)
    assert passing.passed, passing.errors
    assert passing.topology.pods_per_node == 4

    failing = _gate([_node("a", 32 * GIB), _node("b", 32 * GIB - 1)], opt_in=True)
    assert [error.split(":")[0] for error in failing.errors] == ["node b"]
    assert "4 Kafka PVCs of 8Gi need 32Gi" in failing.errors[0]


def test_missing_capacity_annotation_reports_missing_volume_group():
    """A labelled node that TopoLVM does not report fails as a missing volume group."""
    nodes = _three_nodes(16 * GIB)
    nodes[0] = _node("10.0.0.1", None)
    result = _gate(nodes)
    assert len(result.errors) == 1
    assert "node 10.0.0.1: volume group 'omnia-kafka-vg' is not reported" in result.errors[0]


@pytest.mark.parametrize(
    ("size", "expected"),
    [("1Ki", 1024), ("8Gi", 8 * GIB), ("2Ti", 2 * 1024 * GIB)],
)
def test_parse_size_accepts_binary_quantities(size, expected):
    """persistence_size uses the schema's binary units."""
    assert rules.parse_size(size) == expected


@pytest.mark.parametrize("size", ["8G", "8", "Gi", "-1Gi", "8 Gi", ""])
def test_parse_size_rejects_other_values(size):
    """Values outside the schema pattern are rejected, never guessed."""
    with pytest.raises(ValueError):
        rules.parse_size(size)


def test_invalid_persistence_size_fails_the_gate():
    """An unparseable persistence_size stops the gate instead of skipping capacity."""
    result = _gate(_three_nodes(16 * GIB), size="lots")
    assert not result.passed
    assert "persistence_size 'lots'" in result.errors[0]


def test_format_size_is_exact_for_whole_gib():
    """Format size is exact for whole gib."""
    assert rules.format_size(16 * GIB) == "16Gi"
    assert rules.format_size(468818329600) == "436.62Gi"


# ---------------------------------------------------------------------------
# TC-UT-007: placement and topology (FR-4.2)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("count", [3, 4, 5])
def test_three_or_more_nodes_use_required_anti_affinity(count):
    """3, 4 and more Kafka-labelled nodes produce hard anti-affinity and 3+3 pods."""
    topology, error = rules.resolve_topology(count, two_node_opt_in=False)
    assert error == ""
    assert topology.anti_affinity == rules.ANTI_AFFINITY_REQUIRED
    assert topology.pods_per_node == 2
    assert (topology.broker_replicas, topology.controller_replicas) == (3, 3)
    assert (topology.replication_factor, topology.min_insync_replicas) == (3, 2)


def test_two_nodes_with_opt_in_use_preferred_anti_affinity_and_warn():
    """2 nodes with the opt-in flag: preferred anti-affinity, 2 + 1 placement, warning."""
    result = _gate([_node("a", 64 * GIB), _node("b", 64 * GIB)], opt_in=True)
    assert result.passed, result.errors
    assert result.topology.anti_affinity == rules.ANTI_AFFINITY_PREFERRED
    assert (result.topology.replication_factor, result.topology.min_insync_replicas) == (3, 2)
    assert result.warnings == [rules.TWO_NODE_WARNING]
    assert "controller quorum" in rules.TWO_NODE_WARNING
    assert "stop producers" in rules.TWO_NODE_WARNING


def test_two_nodes_without_opt_in_are_refused():
    """2 nodes without the flag are rejected with the opt-in message."""
    result = _gate([_node("a", 64 * GIB), _node("b", 64 * GIB)])
    assert not result.passed
    assert result.errors == [
        "2 nodes carry the Kafka label; 2 nodes require "
        "telemetry_sinks.kafka.two_node_opt_in: true, and at least 3 nodes are recommended."
    ]


@pytest.mark.parametrize("count", [0, 1])
def test_fewer_than_two_nodes_are_refused(count):
    """0 or 1 Kafka-labelled node is rejected, stating the count and the minimum."""
    nodes = [_node(f"n{index}", 64 * GIB) for index in range(count)]
    result = _gate(nodes, opt_in=True)
    assert not result.passed
    assert any(
        error.startswith(f"{count} node(s) carry the Kafka label")
        and "at least 2 are required" in error
        for error in result.errors
    )


def test_three_nodes_warn_that_there_is_no_spare():
    """Three nodes warn that there is no spare."""
    result = _gate(_three_nodes(16 * GIB))
    assert result.warnings == [rules.NO_SPARE_WARNING]


def test_four_nodes_pass_without_warning():
    """Four nodes pass without warning."""
    nodes = [_node(f"10.0.0.{index}", 16 * GIB) for index in range(1, 5)]
    result = _gate(nodes)
    assert result.passed and result.warnings == []
    assert result.topology.node_count == 4


def test_opt_in_with_three_nodes_is_ignored_with_a_warning():
    """Opt in with three nodes is ignored with a warning."""
    result = _gate(_three_nodes(16 * GIB), opt_in=True)
    assert result.topology.anti_affinity == rules.ANTI_AFFINITY_REQUIRED
    assert any("two_node_opt_in is ignored" in warning for warning in result.warnings)


# ---------------------------------------------------------------------------
# FR-4.4: missing-disk error, no fallback
# ---------------------------------------------------------------------------

def test_missing_storage_class_fails_without_fallback():
    """No Kafka StorageClass: fail, say no local storage was prepared, no fallback."""
    result = _gate(_three_nodes(16 * GIB), storage_class_exists=False)
    assert not result.passed
    message = result.errors[0]
    assert message.startswith("kafka_on_local_disk is true but no Kafka local storage was prepared")
    assert "StorageClass 'omnia-kafka-local' does not exist" in message
    assert "not deployed on the default StorageClass" in message


def test_no_kafka_disk_declared_fails():
    """GIVEN no purpose kafka disk WHEN the gate runs THEN it fails and names the map."""
    result = _gate([], storage_class_exists=False, rows=[])
    assert "no enabled purpose 'kafka' row" in result.errors[0]
    assert "does not exist" in result.errors[0]


def test_unreadable_map_fails_before_node_checks():
    """Unreadable map fails before node checks."""
    result = _gate(_three_nodes(16 * GIB), map_error=f"approved disk map {MAP_PATH} does not exist")
    assert len(result.errors) == 1
    assert "does not exist" in result.errors[0]


def test_labelled_node_without_map_row_is_named():
    """Labelled node without map row is named."""
    nodes = _three_nodes(16 * GIB)
    rows = [_row("10.0.0.1"), _row("10.0.0.2")]
    result = _gate(nodes, rows=rows)
    assert result.errors == [
        f"node 10.0.0.3: carries the Kafka label but has no enabled purpose 'kafka' row "
        f"in {MAP_PATH}. Remove the label or add the node to the kafka entry in "
        "storage_config.yml."
    ]


def test_disabled_map_row_is_not_a_kafka_node():
    """A row with enabled: false (node_overrides) does not make a node eligible."""
    nodes = _three_nodes(16 * GIB)
    rows = [_row("10.0.0.1"), _row("10.0.0.2"), _row("10.0.0.3", enabled=False)]
    result = _gate(nodes, rows=rows)
    assert len(result.errors) == 1 and result.errors[0].startswith("node 10.0.0.3:")


@pytest.mark.parametrize("status", ["failed", "disabled", "unreadable"])
def test_status_other_than_ok_is_named(status):
    """GIVEN node D labelled but its status is not ok THEN the gate names node D."""
    nodes = [_node(f"10.0.0.{index}", 16 * GIB) for index in range(1, 5)]
    statuses = {f"10.0.0.{index}": {"result": STATUS_OK} for index in range(1, 4)}
    statuses["10.0.0.4"] = {
        "result": status,
        "reason": "disk not found",
        "action": "Attach the disk.",
    }
    result = _gate(nodes, statuses=statuses)
    assert len(result.errors) == 1
    assert result.errors[0] == (
        f"node 10.0.0.4: Kafka disk status is '{status}', expected 'ok' "
        "(disk not found). Attach the disk."
    )


def test_missing_status_file_is_named():
    """Missing status file is named."""
    nodes = _three_nodes(16 * GIB)
    statuses = {"10.0.0.1": {"result": STATUS_OK}, "10.0.0.2": {"result": STATUS_OK}}
    result = _gate(nodes, statuses=statuses)
    assert result.errors[0].startswith("node 10.0.0.3: no status-10.0.0.3.json")


def test_every_failing_node_is_listed():
    """One run names every failing node and check, not only the first."""
    nodes = [_node("10.0.0.1", 16 * GIB), _node("10.0.0.2", GIB), _node("10.0.0.3", None)]
    statuses = {"10.0.0.1": {"result": "failed"}, "10.0.0.2": {"result": STATUS_OK},
                "10.0.0.3": {"result": STATUS_OK}}
    result = _gate(nodes, statuses=statuses)
    assert [error.split(":")[0] for error in result.errors] == [
        "node 10.0.0.1", "node 10.0.0.2", "node 10.0.0.3",
    ]


def test_node_registered_by_hostname_matches_map_row_by_internal_ip():
    """Map rows use admin IPs; a Node named by hostname matches through InternalIP."""
    nodes = [_node(f"kafka-{index}", 16 * GIB, address=f"10.0.0.{index}") for index in (1, 2, 3)]
    rows = [_row(f"10.0.0.{index}") for index in (1, 2, 3)]
    statuses = {f"10.0.0.{index}": {"result": STATUS_OK} for index in (1, 2, 3)}
    result = _gate(nodes, rows=rows, statuses=statuses)
    assert result.passed, result.errors


# ---------------------------------------------------------------------------
# Approved disk map and status files (contract with Orchestrator)
# ---------------------------------------------------------------------------

def test_orchestrator_written_map_is_accepted(tmp_path):
    """A map written by Orchestrator verifies here."""
    map_path = tmp_path / rules.MAP_FILE_NAME
    shutil.copy(DATA_DIR / "disk-map.orchestrator-sample.json", map_path)
    rows, error = rules.load_map(str(map_path))
    assert error == ""
    assert sorted(rules.enabled_kafka_rows(rows)) == ["192.0.2.21", "192.0.2.22"]


def test_edited_map_is_accepted_for_disk_replacement(tmp_path):
    """Edited map (disk replacement) is accepted."""
    data = json.loads((DATA_DIR / "disk-map.orchestrator-sample.json").read_text(encoding="utf-8"))
    data["rows"][1]["disk_id"] = "REPLACEMENT_DISK"
    map_path = tmp_path / rules.MAP_FILE_NAME
    map_path.write_text(json.dumps(data), encoding="utf-8")
    rows, error = rules.load_map(str(map_path))
    assert error == ""
    assert any(row["disk_id"] == "REPLACEMENT_DISK" for row in rows)


@pytest.mark.parametrize(
    ("content", "reason"),
    [(None, "does not exist"), ("{not json", "unreadable"), ('{"rows": 5}', "no list of rows")],
)
def test_bad_map_files_are_rejected(tmp_path, content, reason):
    """Bad map files are rejected."""
    map_path = tmp_path / rules.MAP_FILE_NAME
    if content is not None:
        map_path.write_text(content, encoding="utf-8")
    rows, error = rules.load_map(str(map_path))
    assert rows is None and reason in error


def test_status_files_are_read_per_enabled_kafka_row(tmp_path):
    """Status files are read per enabled kafka row."""
    (tmp_path / "status-10.0.0.1.json").write_text(json.dumps({"result": "ok"}), encoding="utf-8")
    (tmp_path / "status-10.0.0.2.json").write_text("{broken", encoding="utf-8")
    rows = [_row("10.0.0.1"), _row("10.0.0.2"), _row("10.0.0.3"), _row("10.0.0.4", enabled=False)]
    statuses = rules.collect_statuses(str(tmp_path), rows)
    assert statuses["10.0.0.1"]["result"] == "ok"
    assert statuses["10.0.0.2"]["result"] == "unreadable"
    assert "10.0.0.3" not in statuses and "10.0.0.4" not in statuses
