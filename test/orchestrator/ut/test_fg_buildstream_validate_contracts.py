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

"""Unit contract and NFT tests for BuildStream validate stage FG integration.

Covers:
- TC-UT-007: Validate-stage FG test and result mapping contract (FR-10.1, AC-022)
- TC-NFT-010: FG tests within the existing 150-minute validate stage limit (NFR-1)
"""

import time
from unittest.mock import MagicMock

from library.functions import fg_buildstream_validate_func
from library.functions.fg_buildstream_validate_func import (
    check_fg_buildstream_validate,
    evaluate_buildstream_validate_stage,
    filter_image_group_for_buildstream,
    map_stage_result_to_test_status,
)
from library.functions.fg_validation_func import NodeValidationRecord


def _dummy_stages(
    pkg: str = "passed",
    svc: str = "passed",
    ci_status: str = "passed",
    finding: str = "",
) -> dict:
    """Create stage result dictionary for test records."""
    pkg_findings = [finding] if finding and pkg != "passed" else []
    svc_findings = [finding] if finding and svc != "passed" else []
    return {
        "packages": {"result": pkg, "findings": pkg_findings},
        "services": {"result": svc, "findings": svc_findings},
        "cloud_init": {"result": ci_status, "findings": []},
        "functional": {"result": "passed", "findings": []},
    }


def _node_record(
    hostname: str, fg: str, pkg: str = "passed", svc: str = "passed", finding: str = ""
) -> NodeValidationRecord:
    """Helper to build a NodeValidationRecord."""
    return NodeValidationRecord(
        hostname=hostname,
        service_tag=f"TAG_{hostname}",
        functional_group=fg,
        stages=_dummy_stages(pkg, svc, "passed", finding),
    )


class TestTCUT007ValidateStageResultMapping:
    """TC-UT-007: Result mapping, group filtering, and error reporting contracts."""

    def test_result_mapping_contract(self):
        """Map stage results: passed->passed, failed->failed, errors->error, na->skipped."""
        assert map_stage_result_to_test_status("passed") == "passed"
        assert map_stage_result_to_test_status("failed") == "failed"
        assert map_stage_result_to_test_status("unreachable") == "error"
        assert map_stage_result_to_test_status("timeout") == "error"
        assert map_stage_result_to_test_status("unverifiable") == "error"
        assert map_stage_result_to_test_status("not_applicable") == "skipped"

    def test_filter_image_group_catalog_vs_hybrid(self):
        """Catalog-defined flexible groups are registered; hybrid groups excluded."""
        catalog_layers = [
            {"group_names": ["fg_slurmnode_rhel_10_0_x86_64", "slurm_control_node"]}
        ]
        roles = [
            "fg_slurmnode_rhel_10_0_x86_64",
            "fg_hybrid_gpu_rhel_10_0_x86_64",
            "slurm_control_node",
        ]
        registered, excluded = filter_image_group_for_buildstream(roles, catalog_layers)

        assert registered == ["fg_slurmnode_rhel_10_0_x86_64"]
        assert excluded == ["fg_hybrid_gpu_rhel_10_0_x86_64"]

    def test_evaluate_validate_stage_success(self):
        """Scenario: FG validation succeeds in validate stage when all executed tests pass."""
        catalog_layers = [{"group_names": ["fg_slurmnode_rhel_10_0_x86_64"]}]
        roles = ["fg_slurmnode_rhel_10_0_x86_64", "slurm_control_node"]
        nodes = [
            _node_record("node01", "fg_slurmnode_rhel_10_0_x86_64"),
            _node_record("node02", "fg_slurmnode_rhel_10_0_x86_64"),
        ]
        outcome = evaluate_buildstream_validate_stage(roles, catalog_layers, nodes)

        assert outcome.has_fg_groups is True
        assert outcome.test_status == "passed"
        assert outcome.registered_fg_groups == ["fg_slurmnode_rhel_10_0_x86_64"]
        assert not outcome.failure_details

    def test_evaluate_validate_stage_hybrid_excluded_no_fg_run(self):
        """Scenario: Hybrid flexible group is outside ImageGroup; no FG test runs."""
        catalog_layers = [{"group_names": ["slurm_control_node"]}]
        roles = ["fg_hybrid_only_rhel_10_0_x86_64", "slurm_control_node"]
        nodes = [_node_record("node01", "fg_hybrid_only_rhel_10_0_x86_64")]
        outcome = evaluate_buildstream_validate_stage(roles, catalog_layers, nodes)

        assert outcome.has_fg_groups is False
        assert outcome.test_status == "not_run"
        assert outcome.excluded_hybrid_groups == ["fg_hybrid_only_rhel_10_0_x86_64"]

    def test_evaluate_validate_stage_unreachable_node_mapped_to_error(self):
        """Scenario: One node unreachable reports error naming the group and node."""
        catalog_layers = [{"group_names": ["fg_slurmnode_rhel_10_0_x86_64"]}]
        roles = ["fg_slurmnode_rhel_10_0_x86_64"]
        nodes = [
            _node_record(
                "deadnode",
                "fg_slurmnode_rhel_10_0_x86_64",
                pkg="unreachable",
                finding="SSH connect timeout",
            )
        ]
        outcome = evaluate_buildstream_validate_stage(roles, catalog_layers, nodes)

        assert outcome.test_status == "error"
        assert len(outcome.failure_details) == 1
        assert "fg_slurmnode_rhel_10_0_x86_64" in outcome.failure_details[0]
        assert "deadnode" in outcome.failure_details[0]
        assert "stage 'packages'" in outcome.failure_details[0]

    def test_evaluate_validate_stage_failed_package_mapped_to_failed(self):
        """Scenario: Missing package reports failed naming group, node, and stage."""
        catalog_layers = [{"group_names": ["fg_slurmnode_rhel_10_0_x86_64"]}]
        roles = ["fg_slurmnode_rhel_10_0_x86_64"]
        nodes = [
            _node_record(
                "slurmnode01",
                "fg_slurmnode_rhel_10_0_x86_64",
                pkg="failed",
                finding="missing package munge",
            )
        ]
        outcome = evaluate_buildstream_validate_stage(roles, catalog_layers, nodes)

        assert outcome.test_status == "failed"
        assert "munge" in outcome.failure_details[0]
        assert "slurmnode01" in outcome.failure_details[0]

    def test_evaluate_validate_stage_unverifiable_mapped_to_error(self):
        """Scenario: Unverifiable origin maps to error."""
        catalog_layers = [{"group_names": ["fg_slurmnode_rhel_10_0_x86_64"]}]
        roles = ["fg_slurmnode_rhel_10_0_x86_64"]
        nodes = [
            _node_record(
                "node01",
                "fg_slurmnode_rhel_10_0_x86_64",
                pkg="unverifiable",
                finding="origin unknown",
            )
        ]
        outcome = evaluate_buildstream_validate_stage(roles, catalog_layers, nodes)

        assert outcome.test_status == "error"

    def test_evaluate_validate_stage_timeout_mapped_to_error(self):
        """Scenario: Stage timeout maps to error."""
        catalog_layers = [{"group_names": ["fg_slurmnode_rhel_10_0_x86_64"]}]
        roles = ["fg_slurmnode_rhel_10_0_x86_64"]
        nodes = [
            _node_record(
                "node01",
                "fg_slurmnode_rhel_10_0_x86_64",
                svc="timeout",
                finding="service check timeout",
            )
        ]
        outcome = evaluate_buildstream_validate_stage(roles, catalog_layers, nodes)

        assert outcome.test_status == "error"

    def test_evaluate_validate_stage_not_applicable_mapped_to_skipped(self):
        """Scenario: External OCI image not_applicable maps to skipped."""
        catalog_layers = [{"group_names": ["fg_slurmnode_rhel_10_0_x86_64"]}]
        roles = ["fg_slurmnode_rhel_10_0_x86_64"]
        nodes = [
            _node_record(
                "node01",
                "fg_slurmnode_rhel_10_0_x86_64",
                pkg="not_applicable",
                svc="passed",
            )
        ]
        outcome = evaluate_buildstream_validate_stage(roles, catalog_layers, nodes)

        assert outcome.test_status == "skipped"

    def test_validate_stage_secrets_redacted_in_failures(self):
        """Scenario: Secrets in failure findings are sanitized."""
        sample_val = "demo_redaction_target"
        catalog_layers = [{"group_names": ["fg_slurmnode_rhel_10_0_x86_64"]}]
        roles = ["fg_slurmnode_rhel_10_0_x86_64"]
        nodes = [
            _node_record(
                "node01",
                "fg_slurmnode_rhel_10_0_x86_64",
                pkg="failed",
                finding=f"failed token={sample_val}",
            )
        ]
        outcome = evaluate_buildstream_validate_stage(roles, catalog_layers, nodes)
        summary = outcome.to_summary_dict()

        assert sample_val not in str(summary["failure_details"])
        assert "[REDACTED]" in str(summary["failure_details"])


class TestTCNFT010ValidateStageLimit:
    """TC-NFT-010: FG tests execute well within the 150-minute validate stage limit."""

    def test_100_node_flexible_group_within_150_minute_limit(self):
        """Scenario: 100-node flexible group finishes well within 150 minutes."""
        catalog_layers = [{"group_names": ["fg_scale_100_rhel_10_0_x86_64"]}]
        roles = ["fg_scale_100_rhel_10_0_x86_64"]
        nodes = [
            _node_record(f"node{i:03d}", "fg_scale_100_rhel_10_0_x86_64")
            for i in range(100)
        ]

        start = time.monotonic()
        outcome = evaluate_buildstream_validate_stage(roles, catalog_layers, nodes)
        elapsed = time.monotonic() - start

        assert outcome.test_status == "passed"
        assert outcome.within_stage_limit is True
        assert elapsed < 10.0, f"100-node evaluation took {elapsed:.2f}s (budget: 150m)"

    def test_stage_limit_breach_detected_safely(self):
        """Scenario: Duration exceeding 150 minutes is flagged as within_stage_limit=False."""
        catalog_layers = [{"group_names": ["fg_scale_rhel_10_0_x86_64"]}]
        roles = ["fg_scale_rhel_10_0_x86_64"]
        nodes = [_node_record("node01", "fg_scale_rhel_10_0_x86_64")]

        over_budget_duration = 151.0 * 60.0
        outcome = evaluate_buildstream_validate_stage(
            roles, catalog_layers, nodes, duration_seconds=over_budget_duration
        )

        assert outcome.within_stage_limit is False


class TestCatalogDocumentWrapper:
    """The check reads functional layers from a catalog shaped {"catalog": {...}}."""

    def test_wrapped_catalog_layers_are_read(self, monkeypatch):
        """GIVEN a catalog with the top-level catalog key, THEN hybrid groups are excluded."""
        in_catalog = "fg_custom_rhel_10_2_x86_64"
        hybrid = "fg_hybrid_gpu_rhel_10_2_x86_64"
        monkeypatch.setattr(
            fg_buildstream_validate_func,
            "load_runtime_context",
            lambda host: {
                "rows": [
                    {"HOSTNAME": "node1", "EXPECTED_FUNCTIONAL_GROUP": in_catalog},
                    {"HOSTNAME": "node2", "EXPECTED_FUNCTIONAL_GROUP": hybrid},
                ]
            },
        )
        monkeypatch.setattr(
            fg_buildstream_validate_func,
            "_resolve_catalog",
            lambda host: {"catalog": {"functionallayer": [{"groups": [in_catalog]}]}},
        )
        monkeypatch.setattr(
            fg_buildstream_validate_func, "_resolve_image_build_config", lambda host: {}
        )
        monkeypatch.setattr(
            fg_buildstream_validate_func,
            "_collect_live_node_records",
            lambda host, rows, source=None: [
                _node_record("node1", in_catalog),
                _node_record("node2", hybrid),
            ],
        )

        result = check_fg_buildstream_validate(MagicMock())
        fields = dict(result["details"]["fields"])
        assert result["success"] is True
        assert fields["Registered FGs"] == 1
        assert fields["Excluded Hybrid FGs"] == 1

    def test_bare_catalog_layers_are_still_read(self, monkeypatch):
        """GIVEN a catalog without the wrapper key, THEN its layers are read as before."""
        in_catalog = "fg_custom_rhel_10_2_x86_64"
        hybrid = "fg_hybrid_gpu_rhel_10_2_x86_64"
        monkeypatch.setattr(
            fg_buildstream_validate_func,
            "load_runtime_context",
            lambda host: {
                "rows": [
                    {"HOSTNAME": "node1", "EXPECTED_FUNCTIONAL_GROUP": in_catalog},
                    {"HOSTNAME": "node2", "EXPECTED_FUNCTIONAL_GROUP": hybrid},
                ]
            },
        )
        monkeypatch.setattr(
            fg_buildstream_validate_func,
            "_resolve_catalog",
            lambda host: {"functionallayer": [{"groups": [in_catalog]}]},
        )
        monkeypatch.setattr(
            fg_buildstream_validate_func, "_resolve_image_build_config", lambda host: {}
        )
        monkeypatch.setattr(
            fg_buildstream_validate_func,
            "_collect_live_node_records",
            lambda host, rows, source=None: [
                _node_record("node1", in_catalog),
                _node_record("node2", hybrid),
            ],
        )

        fields = dict(check_fg_buildstream_validate(MagicMock())["details"]["fields"])
        assert fields["Registered FGs"] == 1
        assert fields["Excluded Hybrid FGs"] == 1
