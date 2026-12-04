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
Telemetry Deploy Sinks --- Kafka on local disks (ER-ORCH-011-telemetry-kafka-wiring).

Read-only post-deploy verification. Which tests run depends on
``telemetry_sinks.kafka.kafka_on_local_disk`` in the target
``telemetry_config.yml``: the local-path tests run when it is true, the
switch-off test runs when it is false.

Test cases:
    TEL_FVT_DEPLOY_V116 (TC-FVT-015): every Kafka PVC Bound on omnia-kafka-local
    TEL_FVT_DEPLOY_V117 (TC-FVT-016): pods only on Kafka-labelled nodes, per-role spread
    TEL_FVT_DEPLOY_V118 (TC-FVT-017): UID/GID 1001, no group 0, no hostPath
    TEL_FVT_DEPLOY_V119 (TC-FVT-024): non-Kafka PVCs keep the default StorageClass
    TEL_FVT_DEPLOY_V120 (TC-FVT-016): KafkaNodePools static (class + label, no node names)
    TEL_FVT_DEPLOY_V121 (TC-FVT-029): switch off, no class and no affinity
"""

import json

import pytest

from library.functions import TestLogger
from library.functions.telemetry_func import is_sink_enabled
from library.functions.kafka_local_storage_func import (
    KAFKA_LOCAL_STORAGE_CLASS,
    KAFKA_POD_ID,
    KAFKA_POOLS,
    kafka_local_settings,
    kafka_node_pools,
    kafka_pods,
    labelled_node_names,
    pools_by_node,
    telemetry_pvcs,
    uses_group_zero,
)
from library.vars.test_case_vars import TEST_CASES as TC

EXPECTED_PODS_PER_POOL = 3
TWO_NODES = 2


def _require_kafka(host, tl, local_disk):
    """Skip unless Kafka is enabled and the switch has the wanted value."""
    if not is_sink_enabled(host, "kafka"):
        tl.skipped("Kafka sink is not enabled in telemetry configuration")
        pytest.skip("Kafka sink is not enabled")
    settings = kafka_local_settings(host)
    if settings["kafka_on_local_disk"] is not local_disk:
        state = "true" if local_disk else "false"
        tl.skipped(f"kafka_on_local_disk is not {state}")
        pytest.skip(f"kafka_on_local_disk is not {state}")
    return settings


def _report(tl, problems, ok_message):
    if problems:
        for problem in problems:
            tl.failed(problem, "")
    else:
        tl.passed(ok_message, "")
    assert not problems, "; ".join(problems)


@pytest.mark.sink
@pytest.mark.sanity
@pytest.mark.functional
@pytest.mark.order(20)
def test_kafka_local_pvcs_bound(host):
    """TEL_FVT_DEPLOY_V116: every Kafka PVC is Bound on omnia-kafka-local."""
    tc = TC["kafka_local_pvcs_bound"]
    tl = TestLogger(tc["title"], tc["id"])
    _require_kafka(host, tl, local_disk=True)

    tl.check("Listing Kafka PVCs in the telemetry namespace")
    pvcs = [pvc for pvc in telemetry_pvcs(host) if pvc["kafka"]]
    problems = [
        f"PVC {pvc['name']} is {pvc['phase'] or 'unknown'} on '{pvc['storage_class']}'"
        for pvc in pvcs
        if pvc["storage_class"] != KAFKA_LOCAL_STORAGE_CLASS or pvc["phase"] != "Bound"
    ]
    for pool in KAFKA_POOLS:
        count = sum(1 for pvc in pvcs if pvc["pool"] == pool)
        if count != EXPECTED_PODS_PER_POOL:
            problems.append(f"{count} {pool} PVCs found, expected {EXPECTED_PODS_PER_POOL}")
    _report(tl, problems, f"{len(pvcs)} Kafka PVCs Bound on {KAFKA_LOCAL_STORAGE_CLASS}")


@pytest.mark.sink
@pytest.mark.sanity
@pytest.mark.functional
@pytest.mark.order(21)
def test_kafka_local_placement(host):
    """TEL_FVT_DEPLOY_V117: pods only on Kafka-labelled nodes; one per role per node."""
    tc = TC["kafka_local_placement"]
    tl = TestLogger(tc["title"], tc["id"])
    settings = _require_kafka(host, tl, local_disk=True)

    labelled = set(labelled_node_names(host))
    pods = kafka_pods(host)
    tl.check(f"Kafka-labelled nodes: {sorted(labelled)}; Kafka pods: {len(pods)}")
    problems = [
        f"pod {pod['name']} runs on unlabelled node {pod['node'] or '<unscheduled>'}"
        for pod in pods if pod["node"] not in labelled
    ]
    problems += [f"pod {pod['name']} is not Ready" for pod in pods if not pod["ready"]]
    for pool in KAFKA_POOLS:
        count = sum(1 for pod in pods if pod["pool"] == pool)
        if count != EXPECTED_PODS_PER_POOL:
            problems.append(f"{count} {pool} pods found, expected {EXPECTED_PODS_PER_POOL}")
    two_node = len(labelled) == TWO_NODES and settings["two_node_opt_in"]
    if not two_node:
        problems += [
            f"{count} {pool} pods share node {node}"
            for (pool, node), count in pools_by_node(pods).items() if count > 1
        ]
    _report(tl, problems, "Kafka pods placed on Kafka-labelled nodes as required")


@pytest.mark.sink
@pytest.mark.sanity
@pytest.mark.functional
@pytest.mark.order(22)
def test_kafka_local_security_context(host):
    """TEL_FVT_DEPLOY_V118: Kafka pods run as UID/GID 1001, no group 0, no hostPath."""
    tc = TC["kafka_local_security_context"]
    tl = TestLogger(tc["title"], tc["id"])
    _require_kafka(host, tl, local_disk=True)

    pods = kafka_pods(host)
    tl.check(f"Checking the security context of {len(pods)} Kafka pods")
    problems = []
    for pod in pods:
        context = pod["security_context"]
        wanted = {key: context.get(key) for key in ("fsGroup", "runAsUser", "runAsGroup")}
        if set(wanted.values()) != {KAFKA_POD_ID}:
            problems.append(f"pod {pod['name']} security context is {wanted}")
        if uses_group_zero(pod):
            problems.append(f"pod {pod['name']} uses group 0")
        if pod["host_path"]:
            problems.append(f"pod {pod['name']} mounts a hostPath volume")
    if not pods:
        problems.append("no Kafka pods found")
    _report(tl, problems, "Kafka pods run as 1001:1001 with fsGroup 1001")


@pytest.mark.sink
@pytest.mark.sanity
@pytest.mark.functional
@pytest.mark.order(23)
def test_kafka_local_non_kafka_pvcs(host):
    """TEL_FVT_DEPLOY_V119: only Kafka PVCs use the Kafka StorageClass."""
    tc = TC["kafka_local_non_kafka_pvcs"]
    tl = TestLogger(tc["title"], tc["id"])
    _require_kafka(host, tl, local_disk=True)

    others = [pvc for pvc in telemetry_pvcs(host) if not pvc["kafka"]]
    tl.check(f"Checking {len(others)} non-Kafka PVCs in the telemetry namespace")
    problems = [
        f"non-Kafka PVC {pvc['name']} uses {KAFKA_LOCAL_STORAGE_CLASS}"
        for pvc in others if pvc["storage_class"] == KAFKA_LOCAL_STORAGE_CLASS
    ]
    _report(tl, problems, "Non-Kafka PVCs stay on the default StorageClass")


@pytest.mark.sink
@pytest.mark.sanity
@pytest.mark.functional
@pytest.mark.order(24)
def test_kafka_local_node_pools_static(host):
    """TEL_FVT_DEPLOY_V120: pools use the class and label affinity, no node names."""
    tc = TC["kafka_local_node_pools_static"]
    tl = TestLogger(tc["title"], tc["id"])
    _require_kafka(host, tl, local_disk=True)

    pools = kafka_node_pools(host)
    nodes = labelled_node_names(host)
    problems = [f"KafkaNodePool {pool} not found" for pool in KAFKA_POOLS if pool not in pools]
    for name, spec in pools.items():
        classes = {volume.get("class") for volume in spec.get("storage", {}).get("volumes", [])}
        if classes != {KAFKA_LOCAL_STORAGE_CLASS}:
            problems.append(f"KafkaNodePool {name} volume classes are {sorted(map(str, classes))}")
        affinity = spec.get("template", {}).get("pod", {}).get("affinity", {})
        if "nodeAffinity" not in affinity or "podAntiAffinity" not in affinity:
            problems.append(f"KafkaNodePool {name} has no node affinity or anti-affinity")
        text = json.dumps(spec)
        problems += [
            f"KafkaNodePool {name} names node {node}"
            for node in nodes if f'"{node}"' in text
        ]
    _report(tl, problems, "KafkaNodePools are static and use the Kafka StorageClass")


@pytest.mark.sink
@pytest.mark.sanity
@pytest.mark.functional
@pytest.mark.order(25)
def test_kafka_switch_off_node_pools(host):
    """TEL_FVT_DEPLOY_V121: switch off, no class and no affinity on the pools."""
    tc = TC["kafka_switch_off_node_pools"]
    tl = TestLogger(tc["title"], tc["id"])
    _require_kafka(host, tl, local_disk=False)

    pools = kafka_node_pools(host)
    problems = [f"KafkaNodePool {pool} not found" for pool in KAFKA_POOLS if pool not in pools]
    for name, spec in pools.items():
        if any("class" in volume for volume in spec.get("storage", {}).get("volumes", [])):
            problems.append(f"KafkaNodePool {name} sets a StorageClass")
        if spec.get("template", {}).get("pod", {}).get("affinity"):
            problems.append(f"KafkaNodePool {name} sets affinity")
    _report(tl, problems, "KafkaNodePools keep today's switch-off manifest")
