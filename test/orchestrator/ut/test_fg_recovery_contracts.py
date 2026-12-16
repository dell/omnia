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

"""Unit contract tests for flexible group recovery validation (TC-UT-005).

Covers:
- Parent ER-MAIN-003 FR-4.1 (AC-010): Recovery validation hook and safe failure paths
- Parent ER-MAIN-003 FR-5.1 (AC-009): Structured test output without mutating Orchestrator state
"""

import pytest

from library.functions.fg_recovery_func import (
    RecoveryValidationOutcome,
    evaluate_recovery_validation,
)
from library.functions.fg_validation_func import NodeValidationRecord


def _dummy_stages(status: str = "passed", finding: str = "") -> dict:
    """Create sample stage dictionary for node validation testing."""
    findings = [finding] if finding else []
    return {
        "packages": {"result": status, "findings": findings},
        "services": {"result": status, "findings": []},
        "cloud_init": {"result": status, "findings": []},
        "functional": {"result": status, "findings": []},
    }


def _node(
    hostname: str, fg: str, status: str = "passed", finding: str = ""
) -> NodeValidationRecord:
    """Create a NodeValidationRecord for testing."""
    return NodeValidationRecord(
        hostname=hostname,
        service_tag=f"TAG_{hostname}",
        functional_group=fg,
        stages=_dummy_stages(status, finding),
    )


class TestTCUT005RecoveryValidationContract:
    """TC-UT-005: Recovery validation hook execution, safe failure, and immutability."""

    def test_recovery_validation_valid_succeeded_operation(self):
        """Scenario: Recovery validation succeeds when bounded recovery completed."""
        journal = {
            "run_id": "op_add_fg_gpu_101",
            "target_group": "fg_gpu_rhel_10_0_x86_64",
            "terminal_result": "succeeded",
        }
        nodes = [
            _node("node01", "fg_gpu_rhel_10_0_x86_64"),
            _node("node02", "fg_gpu_rhel_10_0_x86_64"),
        ]
        outcome = evaluate_recovery_validation("op_add_fg_gpu_101", journal, nodes)

        assert outcome.validated is True
        assert outcome.validation_status == "success"
        assert outcome.result_reference == "fg_recovery_op_add_fg_gpu_101_validated"
        assert outcome.transition_started is False
        assert outcome.orchestrator_status_unmodified is True
        assert len(outcome.nodes_evaluated) == 2

    def test_recovery_validation_recovery_required_terminal_state(self):
        """Scenario: Recovery validation succeeds for completed recovery_required."""
        journal = {
            "run_id": "op_rec_bounded_002",
            "target_group": "fg_compute_rhel_10_0_x86_64",
            "terminal_result": "recovery_required",
        }
        nodes = [_node("compute01", "fg_compute_rhel_10_0_x86_64")]
        outcome = evaluate_recovery_validation("op_rec_bounded_002", journal, nodes)

        assert outcome.validated is True
        assert outcome.validation_status == "success"
        assert outcome.transition_started is False

    def test_recovery_validation_fails_safely_when_package_missing(self):
        """Scenario: Required package missing blocks validated status and starts no transition."""
        journal = {
            "run_id": "op_rec_fail_003",
            "target_group": "fg_slurm_rhel_10_0_x86_64",
            "terminal_result": "recovery_required",
        }
        nodes = [
            _node(
                "slurmnode1",
                "fg_slurm_rhel_10_0_x86_64",
                status="failed",
                finding="missing package slurm-slurmd",
            )
        ]
        outcome = evaluate_recovery_validation("op_rec_fail_003", journal, nodes)

        assert outcome.validated is False
        assert outcome.validation_status == "failed"
        assert outcome.result_reference == "fg_recovery_op_rec_fail_003_failed"
        assert outcome.transition_started is False
        assert any("slurm-slurmd" in f for f in outcome.findings)

    def test_recovery_validation_fails_safely_when_service_unhealthy(self):
        """Scenario: Failed service check blocks validated status."""
        journal = {
            "run_id": "op_rec_fail_004",
            "target_group": "fg_gpu_rhel_10_0_x86_64",
            "terminal_result": "succeeded",
        }
        node_record = NodeValidationRecord(
            hostname="gpunode99",
            service_tag="TAG99",
            functional_group="fg_gpu_rhel_10_0_x86_64",
            stages={
                "packages": {"result": "passed", "findings": []},
                "services": {"result": "failed", "findings": ["service sshd failed"]},
                "cloud_init": {"result": "passed", "findings": []},
                "functional": {"result": "passed", "findings": []},
            },
        )
        outcome = evaluate_recovery_validation("op_rec_fail_004", journal, [node_record])

        assert outcome.validated is False
        assert outcome.validation_status == "failed"
        assert outcome.transition_started is False
        assert any("service sshd failed" in f for f in outcome.findings)

    def test_recovery_validation_fails_on_unreachable_node(self):
        """Scenario: Unreachable node blocks recovery validation."""
        journal = {
            "run_id": "op_rec_fail_005",
            "target_group": "fg_gpu_rhel_10_0_x86_64",
            "terminal_result": "succeeded",
        }
        node_record = NodeValidationRecord(
            hostname="deadnode",
            service_tag="TAG00",
            functional_group="fg_gpu_rhel_10_0_x86_64",
            stages={
                "packages": {"result": "unreachable", "findings": ["SSH connect failed"]},
                "services": {"result": "unreachable", "findings": []},
                "cloud_init": {"result": "unreachable", "findings": []},
                "functional": {"result": "unreachable", "findings": []},
            },
        )
        outcome = evaluate_recovery_validation("op_rec_fail_005", journal, [node_record])

        assert outcome.validated is False
        assert outcome.validation_status == "failed"
        assert outcome.transition_started is False

    def test_recovery_validation_rejects_non_terminal_operation(self):
        """Scenario: Incomplete or blocked operation cannot be validated."""
        journal = {
            "run_id": "op_blocked_006",
            "target_group": "fg_gpu_rhel_10_0_x86_64",
            "terminal_result": "blocked",
        }
        nodes = [_node("node01", "fg_gpu_rhel_10_0_x86_64")]
        outcome = evaluate_recovery_validation("op_blocked_006", journal, nodes)

        assert outcome.validated is False
        assert outcome.validation_status == "failed"
        assert "not in a valid recovery terminal state" in outcome.findings[0]

    def test_recovery_validation_requires_operation_id(self):
        """Scenario: Empty or whitespace operation identifier is rejected."""
        with pytest.raises(ValueError) as exc:
            evaluate_recovery_validation("   ", {}, [])
        assert "Operation identifier is required" in str(exc.value)

    def test_recovery_validation_status_immutability(self):
        """Scenario: Orchestrator status output must remain unchanged."""
        journal = {
            "run_id": "op_immut_007",
            "target_group": "fg_gpu_rhel_10_0_x86_64",
            "terminal_result": "succeeded",
        }
        nodes = [_node("node01", "fg_gpu_rhel_10_0_x86_64")]
        initial_status = "version: 1\nphases:\n  pxe: done\n"

        outcome_match = evaluate_recovery_validation(
            "op_immut_007",
            journal,
            nodes,
            status_content_before=initial_status,
            status_content_after=initial_status,
        )
        assert outcome_match.orchestrator_status_unmodified is True

        outcome_mismatch = evaluate_recovery_validation(
            "op_immut_007",
            journal,
            nodes,
            status_content_before=initial_status,
            status_content_after=initial_status + "\nmutation: bad\n",
        )
        assert outcome_mismatch.orchestrator_status_unmodified is False

    def test_recovery_validation_secrets_redacted_in_output(self):
        """Scenario: Credentials and tokens in findings are redacted."""
        test_val = "demo_sample_auth_value"
        node_record = NodeValidationRecord(
            hostname="node99",
            service_tag="TAG99",
            functional_group="fg_gpu_rhel_10_0_x86_64",
            stages={
                "packages": {
                    "result": "failed",
                    "findings": [f"Package check failed with token={test_val}"],
                },
                "services": {"result": "passed", "findings": []},
                "cloud_init": {"result": "passed", "findings": []},
                "functional": {"result": "passed", "findings": []},
            },
        )
        outcome = evaluate_recovery_validation("op_redact_008", {}, [node_record])
        out_dict = outcome.to_output_dict()

        assert test_val not in str(out_dict["findings"])
        assert "[REDACTED]" in str(out_dict["findings"])

    def test_recovery_validation_output_dict_schema(self):
        """Scenario: Test output is structured per-node/stage without per-fg rollups."""
        outcome = RecoveryValidationOutcome(
            operation_id="op_schema_009",
            target_group="fg_gpu_rhel_10_0_x86_64",
            validated=True,
            validation_status="success",
            result_reference="fg_recovery_op_schema_009_validated",
            nodes_evaluated=["node1", "node2"],
            findings=[],
        )
        out = outcome.to_output_dict()

        assert out["operation_id"] == "op_schema_009"
        assert out["target_group"] == "fg_gpu_rhel_10_0_x86_64"
        assert out["validated"] is True
        assert out["transition_started"] is False
        assert "nodes_evaluated" in out
        assert "functional_groups" not in out
