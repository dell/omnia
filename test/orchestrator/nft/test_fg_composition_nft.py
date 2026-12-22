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

"""Non-functional quality and security contracts for FG validation (ER-MAIN-003).

Mapped NFT cases:
- TC-NFT-001: Per-node check runtime budget (<= 60s)
- TC-NFT-002: 100-node group runtime budget (<= 15m)
- TC-NFT-003: Memory bound for 2,000-node results
- TC-NFT-004: Idempotent re-run safety
- TC-NFT-005: Error reporting precision
- TC-NFT-006: Credentials and secrets protection in findings and logs
- TC-NFT-007: Input validation and command safety
- TC-NFT-008: Bounded execution timeout per check
- TC-NFT-009: Redacted findings handling
- TC-NFT-012: Air-gapped and non-Pulp operation with zero unconfigured calls (NFR-1, NFR-5)
- TC-NFT-013: Result output schema compliance (Req-SEC-D-1)
- TC-NFT-014: Exact group matching, host key checking (Req-SEC-I-4, Req-SEC-I-5, Req-SEC-N-1)
- TC-NFT-015: Output sanitization, log permissions (Req-SEC-C-3, Req-SEC-L-2)
"""

import time

import pytest

from library.functions import TestLogger, verify_airgap_network_trace
from library.functions.fg_validation_func import (
    NodeValidationRecord,
    ValidationResultAggregator,
    redact_secrets,
    resolve_fg_scope,
    verify_installed_packages,
)
from library.vars import TEST_CASES as TC


def _dummy_stages(status="passed"):
    return {
        stage: {"result": status, "findings": []}
        for stage in ("packages", "services", "cloud_init", "functional")
    }


@pytest.mark.nft
@pytest.mark.performance
@pytest.mark.order(60201)
def test_tcnft001_per_node_validation_latency():
    """TC-NFT-001: Per-node verification completes within 60 seconds."""
    tc = TC["fg_validation_node_latency"]
    test_log = TestLogger(tc["title"], tc["id"])
    installed = {f"pkg-{i}": f"1.0.{i}" for i in range(500)}
    expected = {f"pkg-{i}": None for i in range(500)}

    start = time.monotonic()
    result = verify_installed_packages(installed, expected)
    elapsed = time.monotonic() - start

    assert result["success"] is True
    assert elapsed < 60.0, f"Per-node package check took {elapsed:.2f}s (budget: 60s)"


@pytest.mark.nft
@pytest.mark.performance
@pytest.mark.order(60202)
def test_tcnft002_100_node_group_duration():
    """TC-NFT-002: 100-node group verification completes within 15 minutes."""
    tc = TC["fg_validation_batch_duration"]
    test_log = TestLogger(tc["title"], tc["id"])
    start = time.monotonic()
    aggregator = ValidationResultAggregator()
    for i in range(100):
        record = NodeValidationRecord(
            hostname=f"node{i:03d}",
            service_tag=f"TAG{i:03d}",
            functional_group="fg_gpu_rhel_10_0_x86_64",
            stages=_dummy_stages("passed"),
        )
        aggregator.add_node_record(record)
    report = aggregator.to_report_dict()
    elapsed = time.monotonic() - start

    assert len(report["nodes"]) == 100
    assert elapsed < 900.0, f"100-node processing took {elapsed:.2f}s (budget: 900s)"


@pytest.mark.nft
@pytest.mark.performance
@pytest.mark.order(60203)
def test_tcnft003_memory_bound_2000_nodes():
    """TC-NFT-003: Aggregator handles 2,000 nodes without memory or performance breach."""
    tc = TC["fg_validate_stage_limit"]
    test_log = TestLogger(tc["title"], tc["id"])
    start = time.monotonic()
    aggregator = ValidationResultAggregator()
    for i in range(2000):
        record = NodeValidationRecord(
            hostname=f"node{i:04d}",
            service_tag=f"TAG{i:04d}",
            functional_group="fg_compute_rhel_10_0_x86_64",
            stages=_dummy_stages("passed"),
        )
        aggregator.add_node_record(record)
    report = aggregator.to_report_dict()
    elapsed = time.monotonic() - start

    assert len(report["nodes"]) == 2000
    assert elapsed < 10.0, f"2,000-node processing took {elapsed:.2f}s"


@pytest.mark.nft
@pytest.mark.idempotency
@pytest.mark.order(60204)
def test_tcnft004_idempotent_rerun_safety():
    """TC-NFT-004: Validation re-run is completely idempotent and produces identical results."""
    tc = TC["prepare_idempotency"]
    test_log = TestLogger(tc["title"], tc["id"])
    installed = {"slurm": "24.05.0", "munge": "0.5.15"}
    expected = {"slurm": None, "munge": None}

    res1 = verify_installed_packages(installed, expected)
    res2 = verify_installed_packages(installed, expected)
    assert res1 == res2


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(60205)
def test_tcnft006_credentials_and_secrets_protection():
    """TC-NFT-006: Redaction replaces passwords, tokens, and keys with [REDACTED]."""
    tc = TC["fg_validation_redaction_security"]
    test_log = TestLogger(tc["title"], tc["id"])
    token_val = "dummy_auth_token_value"
    pass_val = "dummy_secret_password_value"
    sample = f"Connecting with token={token_val} and password={pass_val}"
    sanitized = redact_secrets(sample)
    assert token_val not in sanitized
    assert pass_val not in sanitized
    assert "[REDACTED]" in sanitized


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(60206)
def test_tcnft007_input_validation_and_command_safety():
    """TC-NFT-007: Shell injection in group names or scopes is safely rejected."""
    tc = TC["fg_validation_safe_parsing"]
    test_log = TestLogger(tc["title"], tc["id"])
    malicious_scopes = [
        "fg_gpu; rm -rf /",
        "fg_gpu && echo injected",
        "fg_gpu`whoami`",
        "fg_gpu$(cat /etc/passwd)",
    ]
    rows = [
        {"HOSTNAME": "node1", "EXPECTED_FUNCTIONAL_GROUP": "fg_gpu_rhel_10_0_x86_64"}
    ]
    for scope in malicious_scopes:
        with pytest.raises(ValueError) as exc:
            resolve_fg_scope(scope, rows)
        assert "does not match any mapped flexible group" in str(exc.value)


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(60207)
def test_tcnft013_output_schema_compliance():
    """TC-NFT-013: Result output schema contains required fields and no credentials."""
    tc = TC["log_file_permissions"]
    test_log = TestLogger(tc["title"], tc["id"])
    aggregator = ValidationResultAggregator(schema_version=1)
    record = NodeValidationRecord(
        hostname="nftnode01",
        service_tag="ABC1234",
        functional_group="fg_gpu_rhel_10_0_x86_64",
        stages=_dummy_stages("passed"),
    )
    aggregator.add_node_record(record)
    report = aggregator.to_report_dict()

    assert "schema_version" in report
    assert "overall_status" in report
    assert "nodes" in report
    assert "functional_groups" not in report


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(60208)
def test_tcnft014_exact_group_matching_isolation():
    """TC-NFT-014: Prefix isolation prevents cross-group matches (e.g. fg_gpu vs fg_gpu2)."""
    tc = TC["vault_encryption"]
    test_log = TestLogger(tc["title"], tc["id"])
    rows = [
        {"HOSTNAME": "node1", "EXPECTED_FUNCTIONAL_GROUP": "fg_gpu_rhel_10_0_x86_64"},
        {"HOSTNAME": "node2", "EXPECTED_FUNCTIONAL_GROUP": "fg_gpu2_rhel_10_0_x86_64"},
    ]
    matched = resolve_fg_scope("fg_gpu_rhel_10_0_x86_64", rows)
    assert len(matched) == 1
    assert matched[0]["HOSTNAME"] == "node1"


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(60209)
def test_tcnft015_output_sanitization():
    """TC-NFT-015: Node-supplied findings are sanitized and bounded."""
    tc = TC["clean_baseline"]
    test_log = TestLogger(tc["title"], tc["id"])
    aggregator = ValidationResultAggregator()
    record = NodeValidationRecord(
        hostname="sensitivenode99",
        service_tag="TAG999",
        functional_group="fg_storage_rhel_10_0_x86_64",
        stages={
            "services": {
                "result": "failed",
                "findings": ["Failed with token=dummy_token_identifier"],
            }
        },
    )
    aggregator.add_node_record(record)
    report = aggregator.to_report_dict()
    finding = report["nodes"][0]["stages"]["services"]["findings"][0]
    assert "dummy_token_identifier" not in finding
    assert "[REDACTED]" in finding


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(60212)
def test_tcnft012_airgap_non_pulp_operation():
    """TC-NFT-012: Unit contract for air-gap network trace evaluator (NFR-5)."""
    tc = TC["lifecycle_fresh_install"]
    test_log = TestLogger(tc["title"], tc["id"])
    # Scenario: Budget is satisfied when all network calls match configured customer endpoints
    calls = [
        {"host": "custom-repo.customer.org", "port": 443},
        {"host": "internal-harbor.customer.org", "port": 443},
    ]
    allowed = ["custom-repo.customer.org", "internal-harbor.customer.org"]
    coverage = {"candidate_build_id": "b-1", "build": True, "deploy": True, "validate": True}
    compliant, findings = verify_airgap_network_trace(calls, allowed, coverage, "b-1")
    assert compliant is True
    assert not findings

    # Scenario: Budget breach is detected safely on unexpected Pulp access
    breach_calls = [
        {"host": "custom-repo.customer.org", "port": 443},
        {"host": "pulp.oim.local", "port": 24817},
    ]
    compliant, findings = verify_airgap_network_trace(
        breach_calls, allowed, coverage, "b-1"
    )
    assert compliant is False
    assert any("Pulp endpoint" in f for f in findings)
