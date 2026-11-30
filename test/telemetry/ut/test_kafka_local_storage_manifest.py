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

"""Manifest, input and wiring tests for Kafka on local disks.

ER-ORCH-011-telemetry-kafka-wiring:
    TC-UT-007 (false path)  switch off renders the stored golden manifest
                            byte-for-byte (FR-4.1, also the unit half of TC-FVT-029)
    FR-4.1 / FR-4.2 / FR-4.3  switch on: class, label nodeAffinity, per-role
                            anti-affinity, UID/GID 1001, no node names, no hostPath
    FR-1.3 (TC-FVT-005)     switch and opt-in are Booleans defaulting to false
    Gate wiring             the gate runs first and is read-only

Templates are rendered with the real ``ansible.builtin.template`` module so
that whitespace handling matches production exactly.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess  # nosec B404 - fixed argv, no shell
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
TELEMETRY = REPO_ROOT / "src/telemetry"
ROLE = TELEMETRY / "roles/deploy_kafka"
TEMPLATE = ROLE / "templates/kafka.kafka.yaml.j2"
SCHEMA = TELEMETRY / "plugins/module_utils/input_validation/schema/telemetry_config.json"
INPUT_FILE = TELEMETRY / "input/telemetry_config.yml"
DATA_DIR = Path(__file__).resolve().parent / "data" / "kafka_local_storage"
GATE_TASKS_FILE = "local_storage_gate.yml"
LOCAL_CLASS = "omnia-kafka-local"
LABEL_KEY = "omnia.dell.com/kafka-storage"
CAPACITY_KEY = "capacity.topolvm.io/omnia-kafka-vg"
GIB = 1024 ** 3
POOLS = ("controller", "broker")

# Default variables of the current role (what a fresh install renders).
DEFAULT_VARS: dict[str, Any] = {
    "telemetry_config": {"telemetry_sinks": {"kafka": {"persistence_size": "8Gi"}}},
    "telemetry_registry": {"host": ""},
    "kafka_pod_fs_group": 1001,
    "kafka_log_retention_hours": 168,
    "kafka_log_segment_bytes": 1073741824,
    "kafka_log_retention_bytes": -1,
    "kafka_storage": {"entity_operator": {"user_operator": {"resources": {
        "requests": {"memory": "256Mi", "cpu": "100m"},
        "limits": {"memory": "512Mi", "cpu": "500m"},
    }}}},
}
LOCAL_VARS: dict[str, Any] = {
    "kafka_on_local_disk": True,
    "kafka_pod_run_as_user": 1001,
    "kafka_pod_run_as_group": 1001,
    "kafka_node_label_key": LABEL_KEY,
    "kafka_node_label_value": "true",
    "kafka_local_storage_class": LOCAL_CLASS,
}
VARIANTS: dict[str, dict[str, Any]] = {
    "default": {},
    "explicit_false": {"kafka_on_local_disk": False},
    "paused": {"kafka_cluster_id_restore_required": True},
    "local_required": {**LOCAL_VARS, "kafka_pod_anti_affinity": "required"},
    "local_preferred": {**LOCAL_VARS, "kafka_pod_anti_affinity": "preferred"},
    "local_no_mode": dict(LOCAL_VARS),
}

ANSIBLE_PLAYBOOK = shutil.which("ansible-playbook")
needs_ansible = pytest.mark.skipif(ANSIBLE_PLAYBOOK is None, reason="ansible-core is not installed")


def _run_playbook(playbook: Path, workdir: Path) -> subprocess.CompletedProcess:
    """Run a local playbook with the Telemetry module paths and no logging."""
    env = {
        **os.environ,
        "ANSIBLE_LOCALHOST_WARNING": "False",
        "ANSIBLE_INVENTORY_UNPARSED_WARNING": "False",
        "ANSIBLE_LIBRARY": str(TELEMETRY / "plugins/modules"),
        "ANSIBLE_MODULE_UTILS": str(TELEMETRY / "plugins/module_utils"),
        "ANSIBLE_LOG_PATH": "",
        "ANSIBLE_STDOUT_CALLBACK": "json",
        "ANSIBLE_LOCAL_TEMP": str(workdir / "tmp"),
        "ANSIBLE_REMOTE_TEMP": str(workdir / "tmp"),
    }
    return subprocess.run(  # nosec B603 - fixed argv
        [ANSIBLE_PLAYBOOK, "-i", "localhost,", "-c", "local", str(playbook)],
        cwd=workdir, env=env, capture_output=True, text=True, timeout=300, check=False,
    )


@pytest.fixture(name="rendered", scope="module")
def _rendered_fixture(tmp_path_factory) -> dict[str, str]:
    """Render kafka.kafka.yaml.j2 once per variant with the real template module."""
    workdir = tmp_path_factory.mktemp("kafka_render")
    tasks = []
    for name, extra in VARIANTS.items():
        tasks.append({
            "name": f"render {name}",
            "ansible.builtin.template": {
                "src": str(TEMPLATE),
                "dest": str(workdir / f"{name}.yaml"),
            },
            "vars": extra,
        })
    playbook = workdir / "render.yml"
    playbook.write_text(yaml.safe_dump([{
        "hosts": "localhost", "gather_facts": False, "vars": DEFAULT_VARS, "tasks": tasks,
    }]), encoding="utf-8")
    result = _run_playbook(playbook, workdir)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
    return {name: (workdir / f"{name}.yaml").read_text(encoding="utf-8") for name in VARIANTS}


def _pools(text: str) -> dict[str, dict[str, Any]]:
    docs = [doc for doc in yaml.safe_load_all(text) if doc]
    return {doc["metadata"]["name"]: doc for doc in docs if doc["kind"] == "KafkaNodePool"}


def _kafka_cr(text: str) -> dict[str, Any]:
    return next(doc for doc in yaml.safe_load_all(text) if doc and doc["kind"] == "Kafka")


# ---------------------------------------------------------------------------
# Switch off: byte-for-byte golden manifest (TC-UT-007 false path, FR-4.1)
# ---------------------------------------------------------------------------

@needs_ansible
@pytest.mark.parametrize("variant", ["default", "explicit_false"])
def test_switch_off_renders_the_golden_manifest(rendered, variant):
    """GIVEN kafka_on_local_disk false WHEN rendered THEN output equals the golden file."""
    golden = (DATA_DIR / "kafka.kafka.golden.yaml").read_text(encoding="utf-8")
    assert rendered[variant] == golden


@needs_ansible
def test_switch_off_keeps_the_conditional_pause_annotation(rendered):
    """The retained-volume pause annotation path is unchanged too."""
    golden = (DATA_DIR / "kafka.kafka.paused.golden.yaml").read_text(encoding="utf-8")
    assert rendered["paused"] == golden


@needs_ansible
def test_switch_off_has_no_class_affinity_or_run_as(rendered):
    """TC-FVT-029 unit half: no class field, no nodeAffinity, fsGroup 1001 only."""
    for pool in _pools(rendered["default"]).values():
        pod = pool["spec"]["template"]["pod"]
        assert pod["securityContext"] == {"fsGroup": 1001}
        assert "affinity" not in pod
        assert all("class" not in volume for volume in pool["spec"]["storage"]["volumes"])


# ---------------------------------------------------------------------------
# Switch on: FR-4.1 StorageClass, FR-4.2 placement, FR-4.3 security context
# ---------------------------------------------------------------------------

@needs_ansible
def test_switch_on_puts_every_kafka_volume_on_the_kafka_storage_class(rendered):
    """Switch on puts every kafka volume on the kafka storage class."""
    pools = _pools(rendered["local_required"])
    assert sorted(pools) == sorted(POOLS)
    for pool in pools.values():
        assert pool["spec"]["replicas"] == 3
        for volume in pool["spec"]["storage"]["volumes"]:
            assert volume["class"] == LOCAL_CLASS
            assert volume["type"] == "persistent-claim"
            assert volume["deleteClaim"] is False


@needs_ansible
def test_switch_on_places_pods_only_on_kafka_labelled_nodes(rendered):
    """Switch on places pods only on kafka labelled nodes."""
    for pool in _pools(rendered["local_required"]).values():
        node_affinity = pool["spec"]["template"]["pod"]["affinity"]["nodeAffinity"]
        terms = node_affinity["requiredDuringSchedulingIgnoredDuringExecution"]["nodeSelectorTerms"]
        assert terms == [{"matchExpressions": [
            {"key": LABEL_KEY, "operator": "In", "values": ["true"]},
        ]}]


@needs_ansible
@pytest.mark.parametrize("variant", ["local_required", "local_no_mode"])
def test_production_uses_required_anti_affinity_per_role(rendered, variant):
    """Hard anti-affinity per role on kubernetes.io/hostname; it is also the default."""
    for name, pool in _pools(rendered[variant]).items():
        anti = pool["spec"]["template"]["pod"]["affinity"]["podAntiAffinity"]
        assert list(anti) == ["requiredDuringSchedulingIgnoredDuringExecution"]
        (term,) = anti["requiredDuringSchedulingIgnoredDuringExecution"]
        assert term["topologyKey"] == "kubernetes.io/hostname"
        assert term["labelSelector"]["matchLabels"] == {
            "strimzi.io/cluster": "kafka", "strimzi.io/pool-name": name,
        }


@needs_ansible
def test_two_node_opt_in_uses_preferred_anti_affinity(rendered):
    """Two node opt in uses preferred anti affinity."""
    for name, pool in _pools(rendered["local_preferred"]).items():
        anti = pool["spec"]["template"]["pod"]["affinity"]["podAntiAffinity"]
        assert list(anti) == ["preferredDuringSchedulingIgnoredDuringExecution"]
        (term,) = anti["preferredDuringSchedulingIgnoredDuringExecution"]
        assert term["weight"] == 100
        assert (
            term["podAffinityTerm"]["labelSelector"]["matchLabels"]["strimzi.io/pool-name"]
            == name
        )


@needs_ansible
def test_switch_on_runs_as_1001_without_root_group_or_host_path(rendered):
    """FR-4.3: fsGroup, runAsUser and runAsGroup 1001; no group 0; no hostPath."""
    text = rendered["local_required"]
    for pool in _pools(text).values():
        pod = pool["spec"]["template"]["pod"]
        assert pod["securityContext"] == {"fsGroup": 1001, "runAsUser": 1001, "runAsGroup": 1001}
        assert "volumes" not in pod
    assert "hostPath" not in text


@needs_ansible
def test_switch_on_manifest_contains_no_node_names(rendered):
    """The manifest is static: no hostname lists, nodeName or nodeSelector values."""
    text = rendered["local_required"]
    for forbidden in ("nodeName", "nodeSelector:", "kubernetes.io/hostname: ", "10.60."):
        assert forbidden not in text
    for pool in _pools(text).values():
        anti_affinity_json = json.dumps(
            pool["spec"]["template"]["pod"]["affinity"]["podAntiAffinity"]
        )
        assert "values" not in anti_affinity_json


@needs_ansible
def test_replication_values_are_unchanged_on_both_paths(rendered):
    """RF 3 and min.insync.replicas 2 for every supported topology (FR-4.2)."""
    for variant in ("default", "local_required", "local_preferred"):
        config = _kafka_cr(rendered[variant])["spec"]["kafka"]["config"]
        assert config["default.replication.factor"] == 3
        assert config["min.insync.replicas"] == 2


# ---------------------------------------------------------------------------
# FR-1.3 / TC-FVT-005: switch and opt-in inputs
# ---------------------------------------------------------------------------

def _kafka_schema() -> dict[str, Any]:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    return schema["properties"]["telemetry_sinks"]["properties"]["kafka"]


def _kafka_input() -> dict[str, Any]:
    return yaml.safe_load(INPUT_FILE.read_text(encoding="utf-8"))["telemetry_sinks"]["kafka"]


@pytest.mark.parametrize("key", ["kafka_on_local_disk", "two_node_opt_in"])
def test_switch_keys_are_optional_booleans_defaulting_to_false(key):
    """Switch keys are optional booleans defaulting to false."""
    prop = _kafka_schema()["properties"][key]
    assert prop["type"] == "boolean"
    assert prop["default"] is False
    assert key not in _kafka_schema()["required"]


def test_shipped_input_keeps_kafka_on_the_default_storage_class():
    """Shipped input keeps kafka on the default storage class."""
    kafka = _kafka_input()
    assert kafka["kafka_on_local_disk"] is False
    assert kafka["two_node_opt_in"] is False
    jsonschema.validate(kafka, _kafka_schema())


def test_input_without_the_new_keys_is_still_valid():
    """Input without the new keys is still valid."""
    kafka = {
        k: v for k, v in _kafka_input().items()
        if k not in ("kafka_on_local_disk", "two_node_opt_in")
    }
    jsonschema.validate(kafka, _kafka_schema())


@pytest.mark.parametrize("key", ["kafka_on_local_disk", "two_node_opt_in"])
def test_non_boolean_switch_is_rejected_naming_key_and_type(key):
    """Non boolean switch is rejected naming key and type."""
    kafka = {**_kafka_input(), key: "yes"}
    errors = list(jsonschema.Draft7Validator(_kafka_schema()).iter_errors(kafka))
    assert len(errors) == 1
    assert list(errors[0].path) == [key]
    assert "'boolean'" in errors[0].message


# ---------------------------------------------------------------------------
# Gate wiring: runs first, only when switched on, and is read-only
# ---------------------------------------------------------------------------

def _tasks(name: str) -> list[dict[str, Any]]:
    return yaml.safe_load((ROLE / "tasks" / name).read_text(encoding="utf-8"))


def test_gate_is_the_first_task_and_only_runs_when_switched_on():
    """Gate is the first task and only runs when switched on."""
    first = _tasks("main.yml")[0]
    assert first["ansible.builtin.include_tasks"] == GATE_TASKS_FILE
    assert first["when"] == "kafka_on_local_disk | bool"


def test_gate_tasks_only_read_the_cluster():
    """Gate tasks only read the cluster."""
    gate = _tasks(GATE_TASKS_FILE)
    commands = [
        task["ansible.builtin.command"]["argv"]
        for task in gate if "ansible.builtin.command" in task
    ]
    assert commands and all(argv[:2] == ["kubectl", "get"] for argv in commands)
    assert all(
        task.get("changed_when") is False
        for task in gate if "ansible.builtin.command" in task
    )
    assert any("kafka_local_storage_gate" in task for task in gate)


def test_role_defaults_keep_the_switch_off():
    """Role defaults keep the switch off."""
    role_vars = yaml.safe_load((ROLE / "vars/main.yml").read_text(encoding="utf-8"))
    assert "default(false)" in role_vars["kafka_on_local_disk"]
    assert "default(false)" in role_vars["kafka_two_node_opt_in"]
    assert role_vars["kafka_local_storage_class"] == LOCAL_CLASS
    assert role_vars["kafka_node_label_key"] == LABEL_KEY
    assert role_vars["kafka_pod_run_as_user"] == 1001
    assert role_vars["kafka_pod_run_as_group"] == 1001


# ---------------------------------------------------------------------------
# Ansible module end to end (stubbed cluster data, real files)
# ---------------------------------------------------------------------------

def _write_map(map_dir: Path, nodes: list[str]) -> None:
    rows = [{
        "node": node, "entry": "kafka_disk", "purpose": "kafka", "disk_id": f"SERIAL{index}",
        "disk_identity": "serial", "disk_type": "ssd", "model": None,
    } for index, node in enumerate(nodes)]
    canonical = json.dumps(rows, sort_keys=True, separators=(",", ":"))
    checksum = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    (map_dir / "disk-map.approved.json").write_text(
        json.dumps({"checksum": checksum, "rows": rows}), encoding="utf-8")


def _module_task(
    map_dir: Path, free: dict[str, int], statuses: dict[str, str]
) -> list[dict[str, Any]]:
    for node, result in statuses.items():
        (map_dir / f"status-{node}.json").write_text(
            json.dumps({"result": result}), encoding="utf-8"
        )
    nodes = [{
        "metadata": {"name": node, "annotations": {CAPACITY_KEY: str(size)}},
        "status": {"addresses": [{"type": "InternalIP", "address": node}]},
    } for node, size in free.items()]
    return [{"hosts": "localhost", "gather_facts": False, "tasks": [{
        "name": "gate",
        "kafka_local_storage_gate": {
            "persistence_size": "8Gi", "map_dir": str(map_dir),
            "storage_class_exists": True, "nodes": nodes,
        },
    }]}]


def _module_result(workdir: Path, play: list[dict[str, Any]]) -> dict[str, Any]:
    playbook = workdir / "gate.yml"
    playbook.write_text(yaml.safe_dump(play), encoding="utf-8")
    output = _run_playbook(playbook, workdir).stdout
    report = json.loads(output[output.index("{"):])
    return report["plays"][0]["tasks"][0]["hosts"]["localhost"]


@needs_ansible
def test_module_passes_and_returns_the_topology(tmp_path):
    """Module passes and returns the topology."""
    names = ["192.0.2.1", "192.0.2.2", "192.0.2.3"]
    _write_map(tmp_path, names)
    play = _module_task(tmp_path, dict.fromkeys(names, 16 * GIB), dict.fromkeys(names, "ok"))
    result = _module_result(tmp_path, play)
    assert not result.get("failed"), result.get("msg")
    assert result["changed"] is False
    assert result["topology"]["anti_affinity"] == "required"
    assert result["topology"]["broker_replicas"] == 3


@needs_ansible
def test_module_fails_listing_every_failing_node(tmp_path):
    """Module fails listing every failing node."""
    names = ["192.0.2.1", "192.0.2.2", "192.0.2.3"]
    _write_map(tmp_path, names)
    free = {"192.0.2.1": 16 * GIB, "192.0.2.2": GIB, "192.0.2.3": 16 * GIB}
    statuses = {"192.0.2.1": "ok", "192.0.2.2": "ok", "192.0.2.3": "failed"}
    result = _module_result(tmp_path, _module_task(tmp_path, free, statuses))
    assert result["failed"] is True
    assert result["msg"].startswith(
        "Kafka local-storage check failed before any KafkaNodePool was applied"
    )
    assert [
        error.split(":")[0] for error in result["errors"]
    ] == ["node 192.0.2.2", "node 192.0.2.3"]
    assert result["topology"] == {}
