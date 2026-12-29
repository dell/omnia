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

"""Unit contract tests for integration matrix harness (TC-UT-006).

Covers:
- Parent ER-MAIN-003 FR-6.1 (AC-011): Integration matrix combinations
  (pure FG, mixed, hybrid across x86_64 and aarch64)
- Parent ER-MAIN-003 FR-6.3: Single-build evidence verification and mixed-build rejection
- HLD § 2.2: Integration harness component contract
"""

from unittest.mock import MagicMock

import pytest

from library.functions import fg_matrix_func
from library.functions.fg_matrix_func import (
    DEPLOYMENT_COMBINATIONS,
    MATRIX_STAGES,
    SUPPORTED_ARCHITECTURES,
    VERDICT_FAILED,
    VERDICT_NOT_EVIDENCED,
    VERDICT_PASSED,
    check_fg_active_deployment_cell,
    check_fg_integration_matrix,
    classify_deployment_combination,
    evaluate_integration_matrix_suite,
    evaluate_matrix_combination,
)


class TestTCUT006IntegrationHarnessContract:
    """TC-UT-006: Integration harness contract unit tests."""

    def test_single_build_evidence_collection_passes(self):
        """GIVEN single-build evidence collection across all matrix cells, THEN suite passes."""
        build_id = "build_candidate_20261214_01"
        stages = {st: VERDICT_PASSED for st in MATRIX_STAGES}
        runs = []
        for comb in DEPLOYMENT_COMBINATIONS:
            for arch in SUPPORTED_ARCHITECTURES:
                runs.append(
                    evaluate_matrix_combination(
                        combination=comb,
                        architecture=arch,
                        build_id=build_id,
                        environment_available=True,
                        stage_outcomes=stages,
                    )
                )

        outcome = evaluate_integration_matrix_suite(runs, expected_build_id=build_id)
        assert outcome.overall_status == "passed"
        assert outcome.evidence_complete is True
        assert outcome.candidate_build_id == build_id
        assert outcome.summary["passed"] == 6
        assert outcome.summary["failed"] == 0
        assert outcome.summary["not_evidenced"] == 0

    def test_mixed_build_evidence_rejected(self):
        """GIVEN results gathered across different builds, THEN suite is rejected."""
        stages = {st: VERDICT_PASSED for st in MATRIX_STAGES}
        runs = [
            evaluate_matrix_combination("pure_fg", "x86_64", "build_001", True, stages),
            evaluate_matrix_combination("pure_fg", "aarch64", "build_001", True, stages),
            evaluate_matrix_combination("mixed", "x86_64", "build_002", True, stages),
            evaluate_matrix_combination("mixed", "aarch64", "build_002", True, stages),
            evaluate_matrix_combination("hybrid", "x86_64", "build_001", True, stages),
            evaluate_matrix_combination("hybrid", "aarch64", "build_001", True, stages),
        ]

        outcome = evaluate_integration_matrix_suite(runs, expected_build_id="build_001")
        assert outcome.overall_status == "rejected"
        assert outcome.evidence_complete is False
        assert any("Mixed-build evidence detected" in f for f in outcome.findings)

    def test_missing_aarch64_environment_is_not_evidenced_and_evidence_incomplete(self):
        """GIVEN no aarch64 environment is available,
        THEN combinations are not evidenced and evidence incomplete."""
        build_id = "build_20261214_alpha"
        stages = {st: VERDICT_PASSED for st in MATRIX_STAGES}
        runs = []
        for comb in DEPLOYMENT_COMBINATIONS:
            # x86_64 available
            runs.append(evaluate_matrix_combination(comb, "x86_64", build_id, True, stages))
            # aarch64 unavailable
            runs.append(evaluate_matrix_combination(comb, "aarch64", build_id, False))

        outcome = evaluate_integration_matrix_suite(runs, expected_build_id=build_id)
        assert outcome.overall_status == "incomplete"
        assert outcome.evidence_complete is False
        assert outcome.summary["passed"] == 3
        assert outcome.summary["not_evidenced"] == 3

        aarch64_runs = [r for r in outcome.runs if r.architecture == "aarch64"]
        for r in aarch64_runs:
            assert r.verdict == VERDICT_NOT_EVIDENCED
            assert r.environment_available is False
            assert "not evidenced" in r.findings[0]

    def test_stage_failure_marks_cell_and_suite_failed(self):
        """GIVEN a failure in any workflow stage, THEN combination and suite are marked failed."""
        build_id = "build_test_01"
        stages = {
            "build": "passed",
            "publish": "passed",
            "provision": "failed",
            "boot": "passed",
            "cloud_init": "passed",
            "validation": "passed",
            "results": "passed",
        }
        run = evaluate_matrix_combination("pure_fg", "x86_64", build_id, True, stages)
        assert run.verdict == VERDICT_FAILED
        assert any("provision" in f and "failed" in f for f in run.findings)

        outcome = evaluate_integration_matrix_suite([run], expected_build_id=build_id)
        assert outcome.overall_status == "failed"
        assert outcome.evidence_complete is False

    def test_invalid_combination_or_architecture_raises(self):
        """GIVEN invalid matrix parameters, THEN ValueError is raised."""
        with pytest.raises(ValueError, match="Invalid combination"):
            evaluate_matrix_combination("invalid_mode", "x86_64", "b1")

        with pytest.raises(ValueError, match="Invalid architecture"):
            evaluate_matrix_combination("pure_fg", "riscv64", "b1")

    def test_classify_deployment_combination(self):
        """Test classification of pure_fg, mixed, and hybrid deployments."""
        cat_fgs = {"fg_slurmnode_rhel_10_2_x86_64", "fg_gpu_rhel_10_2_x86_64"}
        pg_fgs = {"fg_custom_rhel_10_2_x86_64"}

        # Pure FG: all roles are fg_
        assert classify_deployment_combination(
            ["fg_slurmnode_rhel_10_2_x86_64", "fg_gpu_rhel_10_2_x86_64"],
            cat_fgs,
        ) == "pure_fg"

        # Mixed: predefined + flexible, all flexible in catalog
        assert classify_deployment_combination(
            ["slurm_control_node", "login_node", "fg_slurmnode_rhel_10_2_x86_64"],
            cat_fgs,
        ) == "mixed"

        # Hybrid: predefined + flexible, with non-catalog flexible group
        assert classify_deployment_combination(
            ["slurm_control_node", "fg_custom_rhel_10_2_x86_64"],
            cat_fgs,
            pg_fgs,
        ) == "hybrid"

        # Hybrid via functional_groups_source: config
        assert classify_deployment_combination(
            ["slurm_control_node", "fg_slurmnode_rhel_10_2_x86_64"],
            cat_fgs,
            pg_fgs,
            functional_groups_source="config",
        ) == "hybrid"

    def test_unmeasured_stages_default_to_not_evidenced(self):
        """GIVEN no stage outcomes provided, THEN cell verdict is not_evidenced, not passed."""
        run = evaluate_matrix_combination(
            combination="pure_fg",
            architecture="x86_64",
            build_id="build_001",
            environment_available=True,
            stage_outcomes=None,
        )
        assert run.verdict == VERDICT_NOT_EVIDENCED
        assert all(res == VERDICT_NOT_EVIDENCED for res in run.stages.values())

    def test_classify_requires_pg_fgs_for_hybrid(self):
        """GIVEN a non-catalog flexible group not in pg_fgs, THEN it does not classify as hybrid."""
        cat_fgs = {"fg_slurmnode_rhel_10_2_x86_64"}
        pg_fgs = {"fg_custom_rhel_10_2_x86_64"}

        # Role fg_unknown is not in cat_fgs and not in pg_fgs -> predefined_only
        assert classify_deployment_combination(
            ["slurm_control_node", "fg_unknown_rhel_10_2_x86_64"],
            cat_fgs,
            pg_fgs,
        ) == "predefined_only"

    def test_check_fg_integration_matrix_no_deployment_data(self, monkeypatch):
        """GIVEN runtime context with no nodes, THEN integration matrix returns not evidenced."""
        monkeypatch.setattr(
            fg_matrix_func,
            "load_runtime_context",
            lambda host: {"rows": []},
        )
        result = check_fg_integration_matrix(MagicMock())
        assert result["success"] is False
        assert "not evidenced" in result["error"]

    def _no_build_id(self, monkeypatch):
        """Context with deployed rows but no build status and no build ID in the env."""
        monkeypatch.setattr(
            fg_matrix_func,
            "load_runtime_context",
            lambda host: {
                "rows": [
                    {
                        "HOSTNAME": "node1",
                        "EXPECTED_FUNCTIONAL_GROUP": "fg_slurmnode_rhel_10_2_x86_64",
                    }
                ]
            },
        )
        monkeypatch.setattr(fg_matrix_func, "_resolve_build_status", lambda host: None)
        monkeypatch.delenv("OMNIA_BUILD_ID", raising=False)
        monkeypatch.delenv("OMNIA_CANDIDATE_BUILD_ID", raising=False)

    def test_check_fg_integration_matrix_missing_build_id(self, monkeypatch):
        """GIVEN a release-gate run with no build ID, THEN evaluation fails as not evidenced."""
        self._no_build_id(monkeypatch)
        monkeypatch.setenv("OMNIA_RELEASE_GATE", "true")

        result = check_fg_integration_matrix(MagicMock())
        assert result["success"] is False
        assert not result["skipped"]
        assert "missing" in result["error"].lower() or "not evidenced" in result["error"].lower()

    @pytest.mark.parametrize("gate", [None, "false", ""])
    def test_check_fg_integration_matrix_missing_build_id_skips_outside_release_gate(
            self, monkeypatch, gate):
        """GIVEN no build ID and no release gate, THEN the matrix skips with the reason."""
        self._no_build_id(monkeypatch)
        if gate is None:
            monkeypatch.delenv("OMNIA_RELEASE_GATE", raising=False)
        else:
            monkeypatch.setenv("OMNIA_RELEASE_GATE", gate)

        result = check_fg_integration_matrix(MagicMock())
        reason = dict(result["details"]["fields"])["Reason"]
        assert result["success"] is True and result["skipped"] is True
        assert "build_status.yml has no build_id" in reason
        assert "OMNIA_RELEASE_GATE is not true" in reason

    def test_check_fg_integration_matrix_incomplete_matrix_fails(self, monkeypatch):
        """GIVEN incomplete matrix (no aarch64), THEN check_fg_integration_matrix fails."""
        monkeypatch.setattr(
            fg_matrix_func,
            "load_runtime_context",
            lambda host: {
                "rows": [
                    {
                        "HOSTNAME": "node1",
                        "ADMIN_IP": "10.0.0.1",
                        "EXPECTED_FUNCTIONAL_GROUP": "fg_slurmnode_rhel_10_2_x86_64",
                    }
                ]
            },
        )
        monkeypatch.setattr(
            fg_matrix_func,
            "_resolve_build_status",
            lambda host: {"overall_status": "success", "build_id": "b1"},
        )
        monkeypatch.setattr(fg_matrix_func, "_resolve_catalog", lambda host: {})
        monkeypatch.setattr(fg_matrix_func, "_resolve_package_groups", lambda host: {})
        monkeypatch.setattr(fg_matrix_func, "_resolve_image_build_config", lambda host: {})
        monkeypatch.setattr(
            fg_matrix_func,
            "_measure_active_stages",
            lambda *args: {st: VERDICT_PASSED for st in MATRIX_STAGES},
        )
        monkeypatch.setenv("OMNIA_AARCH64_AVAILABLE", "false")

        result = check_fg_integration_matrix(MagicMock())
        assert result["success"] is False
        assert "not evidenced" in result["error"] or "incomplete" in result["error"]

    def test_check_fg_integration_matrix_complete_matrix_passes(self, monkeypatch):
        """GIVEN complete matrix evidence on a single build, THEN evaluation succeeds."""
        monkeypatch.setattr(
            fg_matrix_func,
            "load_runtime_context",
            lambda host: {
                "rows": [
                    {
                        "HOSTNAME": "node1",
                        "ADMIN_IP": "10.0.0.1",
                        "EXPECTED_FUNCTIONAL_GROUP": "fg_slurmnode_rhel_10_2_x86_64",
                    }
                ]
            },
        )
        monkeypatch.setattr(
            fg_matrix_func,
            "_resolve_build_status",
            lambda host: {"overall_status": "success", "build_id": "b1"},
        )
        monkeypatch.setattr(fg_matrix_func, "_resolve_catalog", lambda host: {})
        monkeypatch.setattr(fg_matrix_func, "_resolve_package_groups", lambda host: {})
        monkeypatch.setattr(fg_matrix_func, "_resolve_image_build_config", lambda host: {})
        passing_stages = {st: VERDICT_PASSED for st in MATRIX_STAGES}

        # Provide full matrix evidence across combinations and architectures
        mock_evidence = {
            (comb, arch): {
                "combination": comb,
                "architecture": arch,
                "build_id": "b1",
                "stages": passing_stages,
            }
            for comb in DEPLOYMENT_COMBINATIONS
            for arch in SUPPORTED_ARCHITECTURES
        }
        monkeypatch.setattr(
            fg_matrix_func,
            "_load_matrix_evidence",
            lambda path: mock_evidence,
        )
        monkeypatch.setenv("OMNIA_MATRIX_RESULTS_FILE", "/mock/evidence.json")
        monkeypatch.setenv("OMNIA_AARCH64_AVAILABLE", "true")

        result = check_fg_integration_matrix(MagicMock())
        assert result["success"] is True
        assert result["error"] == ""

    @pytest.mark.parametrize(
        "invalid_status",
        ["timeout", "unreachable", "error", "PASSED", "", None],
    )
    def test_non_passing_stage_fails_closed(self, invalid_status):
        """GIVEN any stage status that is not strictly 'passed', THEN cell verdict is failed."""
        stages = {st: VERDICT_PASSED for st in MATRIX_STAGES}
        stages["provision"] = invalid_status
        run = evaluate_matrix_combination(
            combination="pure_fg",
            architecture="x86_64",
            build_id="build_001",
            environment_available=True,
            stage_outcomes=stages,
        )
        assert run.verdict == VERDICT_FAILED
        expected_status = str(invalid_status or "empty")
        assert any(
            "provision" in f and expected_status in f
            for f in run.findings
        )

    def test_check_fg_integration_matrix_detects_mixed_builds_across_active_roles(
        self, monkeypatch
    ):
        """GIVEN active deployment with conflicting build IDs across roles, THEN rejected."""
        monkeypatch.setattr(
            fg_matrix_func,
            "load_runtime_context",
            lambda host: {
                "rows": [
                    {
                        "HOSTNAME": "node1",
                        "ADMIN_IP": "10.0.0.1",
                        "EXPECTED_FUNCTIONAL_GROUP": "slurm_control_node_rhel_10_2_x86_64",
                    },
                    {
                        "HOSTNAME": "node2",
                        "ADMIN_IP": "10.0.0.2",
                        "EXPECTED_FUNCTIONAL_GROUP": "fg_custom_rhel_10_2_x86_64",
                    },
                ]
            },
        )
        mock_build_status = {
            "overall_status": "success",
            "build_id": "b1",
            "functional_group_images": [
                {
                    "x86_64": [
                        {
                            "functional_group": "slurm_control_node_rhel_10_2_x86_64",
                            "build_id": "build_A",
                        },
                        {
                            "functional_group": "fg_custom_rhel_10_2_x86_64",
                            "build_id": "build_B",
                        },
                    ]
                }
            ],
        }
        monkeypatch.setattr(
            fg_matrix_func, "_resolve_build_status", lambda host: mock_build_status
        )
        monkeypatch.setattr(
            fg_matrix_func,
            "_resolve_catalog",
            lambda host: {
                "functionallayer": [{"name": "fg_custom_rhel_10_2_x86_64"}]
            },
        )
        monkeypatch.setattr(fg_matrix_func, "_resolve_package_groups", lambda host: {})
        monkeypatch.setattr(fg_matrix_func, "_resolve_image_build_config", lambda host: {})
        monkeypatch.setattr(
            fg_matrix_func,
            "_measure_active_stages",
            lambda *args: {st: VERDICT_PASSED for st in MATRIX_STAGES},
        )

        result = check_fg_integration_matrix(MagicMock())
        assert result["success"] is False
        assert (
            "mixed-build" in result["error"].lower()
            or "not accepted" in result["error"].lower()
        )

    def test_catalog_document_wrapper_is_unwrapped_for_classification(self, monkeypatch):
        """GIVEN a catalog file shaped {"catalog": {...}}, THEN its fg_ layers classify as mixed."""
        monkeypatch.setattr(
            fg_matrix_func,
            "load_runtime_context",
            lambda host: {
                "rows": [
                    {"EXPECTED_FUNCTIONAL_GROUP": "slurm_node_rhel_10_2_x86_64"},
                    {"EXPECTED_FUNCTIONAL_GROUP": "fg_custom_rhel_10_2_x86_64"},
                ]
            },
        )
        monkeypatch.setattr(
            fg_matrix_func,
            "_resolve_build_status",
            lambda host: {"build_id": "b1", "functional_group_images": []},
        )
        monkeypatch.setattr(
            fg_matrix_func,
            "_resolve_catalog",
            lambda host: {
                "catalog": {"functionallayer": [{"name": "fg_custom_rhel_10_2_x86_64"}]}
            },
        )
        monkeypatch.setattr(fg_matrix_func, "_resolve_package_groups", lambda host: {})
        monkeypatch.setattr(fg_matrix_func, "_resolve_image_build_config", lambda host: {})
        monkeypatch.setattr(
            fg_matrix_func,
            "_measure_active_stages",
            lambda *args: {st: VERDICT_PASSED for st in MATRIX_STAGES},
        )

        result = check_fg_integration_matrix(MagicMock())
        fields = dict(result["details"]["fields"])
        assert fields["Active Deployment Combination"] == "mixed"


class TestFgActiveDeploymentCell:
    """The live-cell check evaluates only the deployment that is running now."""

    @staticmethod
    def _patch(monkeypatch, roles, catalog_layers, source="catalog", build_id_env=None):
        for key in ("OMNIA_BUILD_ID", "OMNIA_CANDIDATE_BUILD_ID", "OMNIA_RELEASE_GATE"):
            monkeypatch.delenv(key, raising=False)
        if build_id_env:
            monkeypatch.setenv("OMNIA_BUILD_ID", build_id_env)
        monkeypatch.setattr(
            fg_matrix_func,
            "load_runtime_context",
            lambda host: {"rows": [{"EXPECTED_FUNCTIONAL_GROUP": r} for r in roles]},
        )
        monkeypatch.setattr(fg_matrix_func, "_resolve_build_status", lambda host: {})
        monkeypatch.setattr(
            fg_matrix_func,
            "_resolve_catalog",
            lambda host: {
                "catalog": {
                    "identifier": "cat-id",
                    "version": "1.0",
                    "functionallayer": [{"name": n} for n in catalog_layers],
                }
            },
        )
        monkeypatch.setattr(fg_matrix_func, "_resolve_package_groups", lambda host: {})
        monkeypatch.setattr(
            fg_matrix_func,
            "_resolve_image_build_config",
            lambda host: {"functional_groups_source": source},
        )
        monkeypatch.setattr(
            fg_matrix_func,
            "_measure_active_stages",
            lambda *args: {st: VERDICT_PASSED for st in MATRIX_STAGES},
        )

    def test_mixed_catalog_deployment_passes_without_other_cells(self, monkeypatch):
        """GIVEN a catalog-built mixed deployment, THEN only its own cell is evaluated."""
        self._patch(
            monkeypatch,
            ["slurm_node_rhel_10_2_x86_64", "fg_web_rhel_10_2_x86_64"],
            ["slurm_node_rhel_10_2_x86_64", "fg_web_rhel_10_2_x86_64"],
        )
        result = check_fg_active_deployment_cell(MagicMock())
        fields = dict(result["details"]["fields"])
        assert result["success"] is True
        assert fields["Active Deployment Combination"] == "mixed"
        assert fields["Candidate Build ID"] == "cat-id-v1.0"
        assert not any("aarch64" in key for key in fields)

    def test_predefined_only_deployment_skips(self, monkeypatch):
        """GIVEN no flexible group is deployed, THEN the check skips."""
        self._patch(monkeypatch, ["slurm_node_rhel_10_2_x86_64"], ["slurm_node_rhel_10_2_x86_64"])
        result = check_fg_active_deployment_cell(MagicMock())
        assert result["success"] is True
        assert result["skipped"] is True

    def test_config_mode_missing_build_id_skips(self, monkeypatch):
        """GIVEN a config-mode build with no build ID, THEN the check skips."""
        self._patch(
            monkeypatch,
            ["slurm_node_rhel_10_2_x86_64", "fg_web_rhel_10_2_x86_64"],
            [],
            source="config",
        )
        result = check_fg_active_deployment_cell(MagicMock())
        assert result["success"] is True
        assert result["skipped"] is True

    def test_config_mode_missing_build_id_fails_in_release_gate(self, monkeypatch):
        """GIVEN a release-gate run with no build ID, THEN the check fails as not evidenced."""
        self._patch(
            monkeypatch,
            ["slurm_node_rhel_10_2_x86_64", "fg_web_rhel_10_2_x86_64"],
            [],
            source="config",
        )
        monkeypatch.setenv("OMNIA_RELEASE_GATE", "true")
        result = check_fg_active_deployment_cell(MagicMock())
        assert result["success"] is False
        assert not result["skipped"]
        assert "Build identity is missing" in result["error"]
        assert "not evidenced" in result["error"]

    def test_empty_context_skips_outside_release_gate(self, monkeypatch):
        """GIVEN no deployed nodes and no release gate, THEN the check skips with the reason."""
        self._patch(monkeypatch, [], [])
        result = check_fg_active_deployment_cell(MagicMock())
        reason = dict(result["details"]["fields"])["Reason"]
        assert result["success"] is True and result["skipped"] is True
        assert "OMNIA_RELEASE_GATE is not true" in reason

    def test_empty_context_fails_in_release_gate(self, monkeypatch):
        """GIVEN no deployed nodes in a release-gate run, THEN the check fails as not evidenced."""
        self._patch(monkeypatch, [], [])
        monkeypatch.setenv("OMNIA_RELEASE_GATE", "true")
        result = check_fg_active_deployment_cell(MagicMock())
        assert result["success"] is False
        assert not result["skipped"]
        assert "not evidenced" in result["error"]

    def test_no_fg_rows_skips_in_release_gate(self, monkeypatch):
        """GIVEN no flexible group mapped in a release-gate run, THEN the check still skips."""
        self._patch(
            monkeypatch,
            ["slurm_node_rhel_10_2_x86_64"],
            ["slurm_node_rhel_10_2_x86_64"],
        )
        monkeypatch.setenv("OMNIA_RELEASE_GATE", "true")
        result = check_fg_active_deployment_cell(MagicMock())
        assert result["success"] is True and result["skipped"] is True

    def test_no_fg_rows_skips(self, monkeypatch):
        """GIVEN only predefined rows in context, THEN the check skips."""
        self._patch(
            monkeypatch,
            ["slurm_node_rhel_10_2_x86_64"],
            ["slurm_node_rhel_10_2_x86_64"],
        )
        result = check_fg_active_deployment_cell(MagicMock())
        assert result["success"] is True
        assert result["skipped"] is True
        assert "No flexible groups mapped" in dict(
            result["details"]["fields"]
        ).get("Reason", "")

    def test_mixed_build_evidence_rejected(self, monkeypatch):
        """GIVEN groups built on different builds, THEN the check fails."""
        for key in ("OMNIA_BUILD_ID", "OMNIA_CANDIDATE_BUILD_ID", "OMNIA_RELEASE_GATE"):
            monkeypatch.delenv(key, raising=False)
        monkeypatch.setattr(
            fg_matrix_func,
            "load_runtime_context",
            lambda host: {
                "rows": [
                    {"EXPECTED_FUNCTIONAL_GROUP": "slurm_node_rhel_10_2_x86_64"},
                    {"EXPECTED_FUNCTIONAL_GROUP": "fg_web_rhel_10_2_x86_64"},
                ]
            },
        )
        monkeypatch.setattr(
            fg_matrix_func,
            "_resolve_build_status",
            lambda host: {
                "build_id": "b1",
                "functional_group_images": [
                    {
                        "x86_64": [
                            {
                                "functional_group": "slurm_node_rhel_10_2_x86_64",
                                "build_id": "build_A",
                            },
                            {
                                "functional_group": "fg_web_rhel_10_2_x86_64",
                                "build_id": "build_B",
                            },
                        ]
                    }
                ],
            },
        )
        monkeypatch.setattr(
            fg_matrix_func,
            "_resolve_catalog",
            lambda host: {
                "catalog": {
                    "identifier": "cat-id",
                    "version": "1.0",
                    "functionallayer": [{"name": "fg_web_rhel_10_2_x86_64"}],
                }
            },
        )
        monkeypatch.setattr(fg_matrix_func, "_resolve_package_groups", lambda host: {})
        monkeypatch.setattr(
            fg_matrix_func,
            "_resolve_image_build_config",
            lambda host: {"functional_groups_source": "catalog"},
        )
        monkeypatch.setattr(
            fg_matrix_func,
            "_measure_active_stages",
            lambda *args: {st: VERDICT_PASSED for st in MATRIX_STAGES},
        )
        result = check_fg_active_deployment_cell(MagicMock())
        assert result["success"] is False
        assert "mixed-build" in result["error"].lower()

    def test_failing_stage_fails_cell(self, monkeypatch):
        """GIVEN a stage that fails, THEN the live-cell check fails."""
        self._patch(
            monkeypatch,
            ["slurm_node_rhel_10_2_x86_64", "fg_web_rhel_10_2_x86_64"],
            ["slurm_node_rhel_10_2_x86_64", "fg_web_rhel_10_2_x86_64"],
        )
        failing_stages = {st: VERDICT_PASSED for st in MATRIX_STAGES}
        failing_stages["provision"] = VERDICT_FAILED
        monkeypatch.setattr(
            fg_matrix_func,
            "_measure_active_stages",
            lambda *args: failing_stages,
        )
        result = check_fg_active_deployment_cell(MagicMock())
        assert result["success"] is False
