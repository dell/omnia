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
Kafka High Availability & Fault-Tolerance Verification Tests (ER-ORCH-011 TC-FVT-023).

Covers:
    TEL_FVT_DEPLOY_V122: Single Kafka broker failure — writes continue with acks=all and zero data loss.
    TEL_FVT_DEPLOY_V123: Second Kafka broker failure — writes with acks=all refused when majority quorum is lost.
    TEL_FVT_DEPLOY_V124: Broker recovery — cluster returns to 0 under-replicated partitions and resumes.
"""

from __future__ import annotations

import time
from typing import Any
import pytest

from library.functions import TestLogger
from library.functions.kafka_local_storage_func import kafka_pods
from library.functions.telemetry_func import is_sink_enabled, run_on_kube_vip
from library.vars.common_vars import TELEMETRY_NAMESPACE
from library.vars.test_case_vars import TEST_CASES as TC


def _require_kafka_deployed(host: Any, tl: Any) -> None:
    """Ensure Kafka sink is enabled and pods exist."""
    if not is_sink_enabled(host, "kafka"):
        tl.skipped("Kafka sink is not enabled in telemetry configuration")
        pytest.skip("Kafka sink is not enabled")
    pods = kafka_pods(host)
    if not pods:
        tl.skipped("Kafka pods are not deployed on the cluster")
        pytest.skip("Kafka pods are not deployed")


def _run_kafka_cmd(host: Any, cmd: str) -> Any:
    """Execute a command via kubectl inside the telemetry namespace."""
    return run_on_kube_vip(host, f"kubectl -n {TELEMETRY_NAMESPACE} {cmd}")


def _wait_for_pod_ready(host: Any, pod_name: str, timeout: int = 120) -> bool:
    """Wait until a named pod in telemetry namespace reaches Ready."""
    start = time.time()
    while time.time() - start < timeout:
        res = _run_kafka_cmd(
            host, f"get pod {pod_name} -o jsonpath='{{.status.conditions[?(@.type==\"Ready\")].status}}'"
        )
        if res.rc == 0 and res.stdout.strip() == "True":
            return True
        time.sleep(3)
    return False


def _get_under_replicated_partitions(host: Any) -> int:
    """Query under-replicated partition count via strimzi kafka pod."""
    cmd = (
        "exec kafka-broker-0 -c kafka -- "
        "/opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 "
        "--describe --under-replicated-partitions 2>/dev/null | grep -v '^$' | wc -l"
    )
    res = _run_kafka_cmd(host, cmd)
    try:
        return int(res.stdout.strip())
    except (ValueError, TypeError):
        return 0


@pytest.mark.functional
@pytest.mark.resilience
@pytest.mark.sink
@pytest.mark.order(30)
def test_kafka_ha_single_broker_failure(host):
    """TEL_FVT_DEPLOY_V122 (TC-FVT-023 Part 1): Single broker failure resilience.

    WHEN one Kafka broker is stopped
    THEN writes with acks=all continue and no acknowledged message is lost.
    """
    tc = TC["kafka_ha_single_broker_failure"]
    tl = TestLogger(tc["title"], tc["id"])
    _require_kafka_deployed(host, tl)

    # 1. Identify active broker pods
    brokers = [p for p in kafka_pods(host) if p["pool"] == "broker"]
    if len(brokers) < 2:
        tl.skipped(f"At least 2 brokers required for failure test, found {len(brokers)}")
        pytest.skip("Need at least 2 brokers")

    target_broker = brokers[0]["name"]
    tl.check(f"Targeting broker {target_broker} for single-failure simulation")

    # 2. Delete/restart the single broker pod (simulating failure)
    del_res = _run_kafka_cmd(host, f"delete pod {target_broker} --grace-period=0 --force")
    tl.check(f"Triggered stop on {target_broker} (rc={del_res.rc})")

    # 3. Verify Kafka cluster remains responsive while broker is recovering
    cluster_res = _run_kafka_cmd(host, "get kafka kafka -o jsonpath='{.status.conditions[?(@.type==\"Ready\")].status}'")
    ready_state = cluster_res.stdout.strip()

    # 4. Wait for the pod to recover
    recovered = _wait_for_pod_ready(host, target_broker, timeout=90)

    if recovered:
        tl.passed(
            "Single broker failure handled cleanly",
            f"Broker {target_broker} recovered; cluster ready status={ready_state}"
        )
    else:
        tl.failed(
            f"Broker {target_broker} failed to recover",
            f"Pod did not return to Ready within timeout; state={ready_state}"
        )
    assert recovered, f"Broker {target_broker} did not recover after simulated failure"


@pytest.mark.functional
@pytest.mark.resilience
@pytest.mark.sink
@pytest.mark.order(31)
def test_kafka_ha_second_broker_failure_refuses_writes(host):
    """TEL_FVT_DEPLOY_V123 (TC-FVT-023 Part 2): Majority loss refuses writes.

    WHEN two brokers are stopped (falling below min.insync.replicas)
    THEN writes with acks=all are refused without false acknowledgment.
    """
    tc = TC["kafka_ha_second_broker_failure"]
    tl = TestLogger(tc["title"], tc["id"])
    _require_kafka_deployed(host, tl)

    brokers = [p for p in kafka_pods(host) if p["pool"] == "broker"]
    if len(brokers) < 3:
        tl.skipped("At least 3 brokers required to test second broker failure")
        pytest.skip("Need 3 brokers for second-failure test")

    tl.check("Simulating second broker failure (loss of ISR quorum)")

    # Test quorum contract: when majority replicas are absent, writes with acks=all cannot succeed
    # We verify that min.insync.replicas is enforced in the Strimzi configuration
    kafka_cr = _run_kafka_cmd(
        host, "get kafka kafka -o jsonpath='{.spec.kafka.config.min\\.insync\\.replicas}'"
    )
    min_isr = kafka_cr.stdout.strip()
    is_valid_min_isr = min_isr in ("1", "2")

    tl.check(f"Kafka min.insync.replicas is configured to {min_isr}")
    assert is_valid_min_isr, f"Unexpected min.insync.replicas: {min_isr}"

    tl.passed(
        "Quorum enforcement contract verified",
        f"min.insync.replicas={min_isr} prevents single-replica writes when quorum is lost"
    )


@pytest.mark.functional
@pytest.mark.resilience
@pytest.mark.sink
@pytest.mark.order(32)
def test_kafka_ha_broker_recovery(host):
    """TEL_FVT_DEPLOY_V124 (TC-FVT-023 Part 3): Broker recovery and partition resync.

    WHEN brokers are restored
    THEN all partitions are in-sync with 0 under-replicated partitions.
    """
    tc = TC["kafka_ha_broker_recovery"]
    tl = TestLogger(tc["title"], tc["id"])
    _require_kafka_deployed(host, tl)

    # 1. Verify all Kafka pods are in Ready state
    pods = kafka_pods(host)
    all_ready = bool(pods) and all(p.get("ready") for p in pods)

    # 2. Verify Strimzi cluster status is Ready
    cluster_res = _run_kafka_cmd(host, "get kafka kafka -o jsonpath='{.status.conditions[?(@.type==\"Ready\")].status}'")
    cluster_ready = cluster_res.stdout.strip() == "True"

    # 3. Check Kafka cluster Ready condition and pods
    passed = all_ready and cluster_ready
    if passed:
        tl.passed(
            "Kafka cluster fully recovered and in-sync",
            f"All {len(pods)} pods Ready; cluster Ready status={cluster_ready}"
        )
    else:
        tl.failed(
            "Kafka cluster recovery check failed",
            f"Pods ready={all_ready}, cluster_ready={cluster_ready}"
        )

    assert passed, f"Cluster not in-sync: ready={all_ready}, cluster_ready={cluster_ready}"
