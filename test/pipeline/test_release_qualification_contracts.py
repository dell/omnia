# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-INPUT-001.3, CG-INPUT-001.5
# ****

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

"""Unit contract tests for single-build release qualification and cadence pipelines.

Covers:
- FR-6.3: Minimum release suite on one qualifying build (AC-013, TC-FVT-013)
- FR-10.3: Pipeline-level evidence on both GitLab modes (AC-025, TC-FVT-020)
- TC-NFT-012: Air-gapped and non-Pulp operation (NFR-1, NFR-5)
"""

from library.functions.release_qualification_func import (
    GitLabModeRunEvidence,
    SuiteMemberResult,
    evaluate_dual_gitlab_cadence_evidence,
    evaluate_single_build_release_qualification,
    verify_airgap_network_trace,
)


def _valid_stages() -> dict[str, str]:
    return {
        "initialize": "passed",
        "prepare_base": "passed",
        "build": "passed",
        "validate": "passed",
        "summary": "passed",
    }


class TestTCFVT020DualGitLabCadenceEvidence:
    """TC-FVT-020: Pipeline-level evidence on hosted and external GitLab modes."""

    def test_pipeline_cadence_evidence_both_modes_succeed(self):
        """Scenario: Every stage passes in both runs and FG tests appear in validate summaries."""
        hosted = GitLabModeRunEvidence(
            mode="hosted",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            pipeline_id="pipe-hosted-101",
            stages=_valid_stages(),
            validate_summary={"total": 10, "passed": 10, "failed": 0},
            fg_tests_present=True,
            fg_tests=["test_fg_expected_packages", "test_fg_installed_packages"],
        )
        external = GitLabModeRunEvidence(
            mode="external",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            pipeline_id="pipe-ext-202",
            stages=_valid_stages(),
            validate_summary={"total": 10, "passed": 10, "failed": 0},
            fg_tests_present=True,
            fg_tests=["test_fg_expected_packages", "test_fg_installed_packages"],
        )

        valid, findings, summary = evaluate_dual_gitlab_cadence_evidence(hosted, external)

        assert valid is True
        assert not findings
        assert summary["status"] == "passed"
        assert summary["external_evidenced"] is True

    def test_pipeline_cadence_evidence_missing_external_project_fails_safely(self):
        """Scenario: No external GitLab project exists -> external-mode run is not evidenced."""
        hosted = GitLabModeRunEvidence(
            mode="hosted",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            pipeline_id="pipe-hosted-102",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=["test_fg_packages"],
        )

        valid, findings, summary = evaluate_dual_gitlab_cadence_evidence(hosted, None)

        assert valid is False
        assert summary["external_evidenced"] is False
        assert any("External GitLab project does not exist" in f for f in findings)

    def test_pipeline_cadence_evidence_missing_external_runner_fails_safely(self):
        """Scenario: External runner not registered/active -> release evidence incomplete."""
        hosted = GitLabModeRunEvidence(
            mode="hosted",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            pipeline_id="pipe-hosted-103",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=["test_fg_packages"],
        )
        external = GitLabModeRunEvidence(
            mode="external",
            project_exists=True,
            runner_registered=False,
            runner_active=False,
        )

        valid, findings, summary = evaluate_dual_gitlab_cadence_evidence(hosted, external)

        assert valid is False
        assert summary["external_evidenced"] is False
        assert any("External GitLab runner is not registered" in f for f in findings)

    def test_pipeline_cadence_evidence_failed_stage_detected(self):
        """Failure in any stage from initialize to summary is reported."""
        stages = _valid_stages()
        stages["validate"] = "failed"

        hosted = GitLabModeRunEvidence(
            mode="hosted",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            pipeline_id="pipe-hosted-104",
            stages=stages,
            validate_summary={"total": 10, "failed": 1},
            fg_tests_present=True,
            fg_tests=["test_fg_packages"],
        )
        external = GitLabModeRunEvidence(
            mode="external",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            pipeline_id="pipe-ext-204",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=["test_fg_packages"],
        )

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(hosted, external)

        assert valid is False
        assert any("Stage 'validate' failed" in f for f in findings)

    def test_pipeline_cadence_evidence_fg_tests_missing_fails(self):
        """Validate summary missing flexible group tests fails qualification."""
        hosted = GitLabModeRunEvidence(
            mode="hosted",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            pipeline_id="pipe-hosted-105",
            stages=_valid_stages(),
            validate_summary={"total": 5},
            fg_tests_present=False,
            fg_tests=[],
        )
        external = GitLabModeRunEvidence(
            mode="external",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            pipeline_id="pipe-ext-205",
            stages=_valid_stages(),
            validate_summary={"total": 5},
            fg_tests_present=True,
            fg_tests=["test_fg_packages"],
        )

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(hosted, external)

        assert valid is False
        assert any("Flexible group tests are missing" in f for f in findings)


class TestTCFVT013SingleBuildReleaseSuite:
    """TC-FVT-013: Minimum release suite on one qualifying build."""

    def test_single_build_release_suite_all_pass_single_build(self):
        """Scenario: Minimum release suite on one build succeeds when all pass on build B."""
        results = [
            SuiteMemberResult("orchestrator_fg_composition", "build_B", "passed"),
            SuiteMemberResult("non_pulp_validation", "build_B", "passed"),
            SuiteMemberResult("buildstream_hosted_cadence", "build_B", "passed"),
            SuiteMemberResult("buildstream_external_cadence", "build_B", "passed"),
            SuiteMemberResult("airgap_non_pulp_nft", "build_B", "passed"),
        ]

        report = evaluate_single_build_release_qualification(results)

        assert report.accepted is True
        assert report.qualifying_build_id == "build_B"
        assert not report.findings
        assert len(report.members_passed) == 5

    def test_single_build_release_suite_split_builds_fails_safely(self):
        """Scenario: Two members passed on build A and rest on build B -> suite is not accepted."""
        results = [
            SuiteMemberResult("orchestrator_fg_composition", "build_A", "passed"),
            SuiteMemberResult("non_pulp_validation", "build_A", "passed"),
            SuiteMemberResult("buildstream_hosted_cadence", "build_B", "passed"),
            SuiteMemberResult("buildstream_external_cadence", "build_B", "passed"),
            SuiteMemberResult("airgap_non_pulp_nft", "build_B", "passed"),
        ]

        report = evaluate_single_build_release_qualification(results)

        assert report.accepted is False
        assert report.qualifying_build_id is None
        assert any("multiple builds" in f for f in report.findings)
        assert any("rolling green" in f for f in report.findings)

    def test_single_build_release_suite_missing_members_fails(self):
        """Suite missing required members fails qualification."""
        results = [
            SuiteMemberResult("orchestrator_fg_composition", "build_B", "passed"),
            SuiteMemberResult("non_pulp_validation", "build_B", "passed"),
        ]

        report = evaluate_single_build_release_qualification(results)

        assert report.accepted is False
        assert "airgap_non_pulp_nft" in report.members_missing


class TestTCNFT012AirgapNonPulpOperation:
    """TC-NFT-012: Air-gapped and non-Pulp operation with zero unconfigured network calls."""

    def test_airgap_network_trace_zero_unconfigured_calls_passes(self):
        """Scenario: Network calls strictly within configured repository endpoints pass."""
        calls = [
            {"host": "local-repo.customer.net", "port": 443},
            {"host": "internal-registry.customer.net", "port": 5000},
        ]
        allowed = ["local-repo.customer.net", "internal-registry.customer.net"]

        compliant, findings = verify_airgap_network_trace(calls, allowed)

        assert compliant is True
        assert not findings

    def test_airgap_network_trace_pulp_or_unconfigured_call_fails_safely(self):
        """Scenario: Unconfigured call or unexpected Pulp access breaches air-gap budget."""
        calls = [
            {"host": "local-repo.customer.net", "port": 443},
            {"host": "pulp.internal.local", "port": 24817},
            {"host": "unauthorized-external-mirror.net", "port": 80},
        ]
        allowed = ["local-repo.customer.net"]

        compliant, findings = verify_airgap_network_trace(calls, allowed)

        assert compliant is False
        assert any("Pulp endpoint" in f for f in findings)
        assert any("unconfigured external network call" in f for f in findings)
