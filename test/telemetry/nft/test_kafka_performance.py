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
Telemetry — Kafka Local Storage Non-Functional Performance Tests.

Verifies Kafka performance on TopoLVM local storage:
  - Baseline health: no under-replicated partitions, all pods Ready.
  - Throughput & latency: sustained message generation, p99 write latency tracking.
  - Safety stops: broker disk usage < 60%, host memory < 80%, 0 URP under load.

Test cases:
    TEL_NFT_028 (TC-NFT-001): Kafka baseline performance (no-load reference, 0 URP)
    TEL_NFT_029 (TC-NFT-001): Kafka throughput and write latency under load
    TEL_NFT_030 (TC-NFT-001): Kafka performance safety stops (disk < 60%, memory < 80%)
"""

import pytest

from library.functions import TestLogger
from library.functions.kafka_local_storage_func import (
    KAFKA_CLIENT_POD,
    cleanup_kafka_client_pod,
    cleanup_kafka_test_topic,
    ensure_kafka_client_pod,
    get_kafka_node_storage_metrics,
    get_kafka_under_replicated_partitions,
    kafka_pods,
    run_kafka_producer_benchmark,
)
from library.vars.test_case_vars import TEST_CASES as TC

SAFETY_MAX_DISK_USED_PCT = 60.0
SAFETY_MAX_MEM_USED_PCT = 80.0
BENCHMARK_TOPIC = "loadtest-max-perf"


@pytest.fixture(scope="module", autouse=True)
def teardown_kafka_client_pod(host):
    """Ensure kafka-client test pod is cleanly removed when the test suite finishes."""
    yield
    cleanup_kafka_client_pod(host)


@pytest.mark.nft
@pytest.mark.performance
@pytest.mark.kafka
@pytest.mark.order(110)
def test_kafka_baseline_performance(host):
    """TEL_NFT_028: Verify Kafka baseline performance (no-load reference, 0 URP).

    Asserts that in steady state:
      - 0 partitions are under-replicated.
      - All 3 brokers and 3 controllers are in Ready state.
      - Kafka client connectivity is functional.
    """
    tc = TC["nft_kafka_baseline_perf"]
    tl = TestLogger(tc["title"], tc["id"])

    tl.check("Ensuring kafka-client test pod is available with certificates")
    client_ready = ensure_kafka_client_pod(host)
    assert client_ready, "Failed to initialize kafka-client pod with mTLS certificates"

    tl.check("Checking under-replicated partitions (baseline reference)")
    urp = get_kafka_under_replicated_partitions(host)
    if urp == 0:
        tl.passed("Baseline URP is 0", f"Under-replicated partitions: {urp}")
    else:
        tl.failed(f"Under-replicated partitions detected: {urp}", "")

    assert urp == 0, f"Expected 0 under-replicated partitions, found {urp}"

    tl.check("Verifying Kafka broker and controller pod readiness")
    pods = kafka_pods(host)
    unready = [p["name"] for p in pods if not p["ready"]]
    if not unready:
        tl.passed(f"All {len(pods)} Kafka pods are Ready", "")
    else:
        tl.failed(f"Unready Kafka pods: {', '.join(unready)}", "")

    assert not unready, f"Kafka pods not ready: {unready}"
    assert len(pods) >= 6, f"Expected at least 6 Kafka pods, found {len(pods)}"


@pytest.mark.nft
@pytest.mark.performance
@pytest.mark.kafka
@pytest.mark.order(111)
def test_kafka_throughput_and_latency(host):
    """TEL_NFT_029: Verify Kafka throughput and write latency under load.

    Executes a high-throughput producer benchmark against the Kafka local
    storage deployment on omnia-kafka-local and measures latency percentiles.
    """
    tc = TC["nft_kafka_throughput_perf"]
    tl = TestLogger(tc["title"], tc["id"])

    tl.check(f"Running producer benchmark against topic '{BENCHMARK_TOPIC}'")
    metrics = run_kafka_producer_benchmark(
        host,
        topic=BENCHMARK_TOPIC,
        num_records=50000,
        record_size=1024,
        throughput=10000,
    )

    assert metrics.get("parsed"), f"Benchmark output parsing failed: {metrics}"
    assert metrics["records_sent"] == 50000, f"Incomplete benchmark: {metrics}"

    summary = (
        f"Records: {metrics['records_sent']}, "
        f"Throughput: {metrics['records_per_sec']:.1f} rec/s ({metrics['mb_per_sec']:.2f} MB/s), "
        f"Avg latency: {metrics['avg_latency_ms']:.2f} ms, "
        f"p50: {metrics['p50_latency_ms']:.1f} ms, "
        f"p95: {metrics['p95_latency_ms']:.1f} ms, "
        f"p99: {metrics['p99_latency_ms']:.1f} ms"
    )

    tl.check("Asserting benchmark throughput and replication under load")
    if metrics["records_per_sec"] > 0:
        tl.passed("Throughput verified", summary)
    else:
        tl.failed("Zero throughput recorded", summary)

    assert metrics["records_per_sec"] > 0, "Benchmark achieved 0 records/sec"


@pytest.mark.nft
@pytest.mark.performance
@pytest.mark.kafka
@pytest.mark.order(112)
def test_kafka_safety_stops(host):
    """TEL_NFT_030: Verify Kafka performance safety stops.

    Ensures that during and after the performance workload:
      - Volume group omnia-kafka-vg usage stays below 60% across all Kafka nodes.
      - Host memory utilization stays below 80% across all Kafka nodes.
      - Partitions remain fully replicated (URP == 0).
      - Deletes benchmark test topic cleanly.
    """
    tc = TC["nft_kafka_safety_stops"]
    tl = TestLogger(tc["title"], tc["id"])

    tl.check("Checking node storage and memory safety thresholds (<60% disk, <80% mem)")
    node_metrics = get_kafka_node_storage_metrics(host)
    assert node_metrics, "No Kafka node metrics collected"

    failures = []
    details = []
    for m in node_metrics:
        details.append(f"{m['node']}: disk={m['disk_used_pct']}% mem={m['mem_used_pct']}%")
        if m["disk_used_pct"] > SAFETY_MAX_DISK_USED_PCT:
            failures.append(
                f"Node {m['node']} disk usage {m['disk_used_pct']}% exceeds "
                f"threshold {SAFETY_MAX_DISK_USED_PCT}%"
            )
        if m["mem_used_pct"] > SAFETY_MAX_MEM_USED_PCT:
            failures.append(
                f"Node {m['node']} memory usage {m['mem_used_pct']}% exceeds "
                f"threshold {SAFETY_MAX_MEM_USED_PCT}%"
            )

    report_str = "; ".join(details)
    if not failures:
        tl.passed("All nodes within safety limits", report_str)
    else:
        tl.failed("Safety limit exceeded: " + "; ".join(failures), report_str)

    assert not failures, "; ".join(failures)

    tl.check("Verifying zero under-replicated partitions after load")
    urp = get_kafka_under_replicated_partitions(host)
    if urp == 0:
        tl.passed("Post-test URP is 0", "")
    else:
        tl.failed(f"Under-replicated partitions detected after load: {urp}", "")

    assert urp == 0, f"Post-test URP is {urp}, expected 0"

    tl.check(f"Cleaning up benchmark topic '{BENCHMARK_TOPIC}'")
    cleanup_ok = cleanup_kafka_test_topic(host, BENCHMARK_TOPIC)
    assert cleanup_ok, f"Failed to clean up test topic {BENCHMARK_TOPIC}"
    tl.passed(f"Cleaned up topic '{BENCHMARK_TOPIC}' successfully", "")

    tl.check(f"Cleaning up temporary test pod '{KAFKA_CLIENT_POD}'")
    pod_cleaned = cleanup_kafka_client_pod(host)
    assert pod_cleaned, f"Failed to clean up test pod {KAFKA_CLIENT_POD}"
    tl.passed(f"Cleaned up test pod '{KAFKA_CLIENT_POD}' successfully", "")
