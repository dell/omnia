# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-INPUT-001.3, CG-INPUT-001.5, CG-CONFIG-001.5,
#   CG-API-001.7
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
    MINIMUM_RELEASE_SUITE_MEMBERS,
    REQUIRED_FG_TESTS,
    GitLabModeRunEvidence,
    ImmutableCadenceEvidenceArtifact,
    SuiteMemberResult,
    evaluate_dual_gitlab_cadence_evidence,
    evaluate_single_build_release_qualification,
    verify_airgap_network_trace,
)


def _valid_stages() -> dict[str, str]:
    return {
        "initialization": "passed",
        "parse-catalog": "passed",
        "configure-local-repository": "passed",
        "build-images": "passed",
        "deploy": "passed",
        "restart": "passed",
        "validate": "passed",
        "summary": "passed",
    }


def _passing_fg_test_results() -> dict[str, str]:
    return {t: "passed" for t in REQUIRED_FG_TESTS}


class TestTCFVT020DualGitLabCadenceEvidence:
    """TC-FVT-020: Pipeline-level evidence on hosted and external GitLab modes."""

    def test_pipeline_cadence_evidence_both_modes_succeed(self):
        """Scenario: Every stage passes in both runs and all required FG tests pass."""
        hosted = GitLabModeRunEvidence(
            mode="hosted",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.hosted.local",
            project_path="group/catalog-hosted",
            pipeline_id="pipe-hosted-101",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": len(REQUIRED_FG_TESTS), "passed": len(REQUIRED_FG_TESTS)},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )
        external = GitLabModeRunEvidence(
            mode="external",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.external.local",
            project_path="group/catalog-external",
            pipeline_id="pipe-ext-202",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": len(REQUIRED_FG_TESTS), "passed": len(REQUIRED_FG_TESTS)},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )

        valid, findings, summary = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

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
            instance_url="https://gitlab.hosted.local",
            project_path="group/catalog-hosted",
            pipeline_id="pipe-hosted-102",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )

        valid, findings, summary = evaluate_dual_gitlab_cadence_evidence(
            hosted, None, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert summary["status"] == "not_verified"
        assert summary["external_evidenced"] is False
        assert any("External GitLab project does not exist" in f for f in findings)

    def test_pipeline_cadence_evidence_missing_external_runner_fails_safely(self):
        """Scenario: External runner not registered/active -> release evidence incomplete."""
        hosted = GitLabModeRunEvidence(
            mode="hosted",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.hosted.local",
            project_path="group/catalog-hosted",
            pipeline_id="pipe-hosted-103",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )
        external = GitLabModeRunEvidence(
            mode="external",
            project_exists=True,
            runner_registered=False,
            runner_active=False,
            instance_url="https://gitlab.external.local",
            project_path="group/catalog-external",
            pipeline_id="pipe-ext-203",
            candidate_build_id="build_v1.9",
        )

        valid, findings, summary = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert summary["status"] == "not_verified"
        assert summary["external_evidenced"] is False
        assert any("External GitLab runner is not registered" in f for f in findings)

    def test_pipeline_cadence_evidence_failed_stage_detected(self):
        """Failure in any stage from initialize to summary is reported."""
        stages = _valid_stages()
        stages["deploy"] = "failed"

        hosted = GitLabModeRunEvidence(
            mode="hosted",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.hosted.local",
            project_path="group/catalog-hosted",
            pipeline_id="pipe-hosted-104",
            candidate_build_id="build_v1.9",
            stages=stages,
            validate_summary={"total": 10, "failed": 0},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )
        external = GitLabModeRunEvidence(
            mode="external",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.external.local",
            project_path="group/catalog-external",
            pipeline_id="pipe-ext-204",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )

        valid, findings, summary = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert summary["status"] == "failed"
        assert any("Stage 'deploy' failed" in f for f in findings)

    def test_pipeline_cadence_missing_instance_or_project_rejected(self):
        """Review item: blank instance_url or project_path is rejected as incomplete identity."""
        hosted = GitLabModeRunEvidence(
            mode="hosted",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="",
            project_path="group/catalog-hosted",
            pipeline_id="pipe-1",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )
        external = GitLabModeRunEvidence(
            mode="external",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.external.local",
            project_path="",
            pipeline_id="pipe-2",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert any("Incomplete run identity" in f for f in findings)

    def test_pipeline_cadence_same_instance_rejected_for_independent_qualification(self):
        """Review item: two projects on the same server demonstrate simulation, not independent."""
        hosted = GitLabModeRunEvidence(
            mode="hosted",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.same.local",
            project_path="group/catalog-hosted",
            pipeline_id="pipe-100",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )
        external = GitLabModeRunEvidence(
            mode="external",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.same.local",
            project_path="group/catalog-external",
            pipeline_id="pipe-200",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert any("requires a distinct GitLab instance" in f for f in findings)

    def test_pipeline_cadence_all_skipped_fg_tests_fails(self):
        """Review item: all skipped FG tests without recorded passes must not pass."""
        skipped_results = {t: "skipped" for t in REQUIRED_FG_TESTS}
        hosted = GitLabModeRunEvidence(
            mode="hosted",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.hosted.local",
            project_path="group/catalog-hosted",
            pipeline_id="pipe-101",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={
                "total": len(REQUIRED_FG_TESTS), "failed": 0, "skipped": len(REQUIRED_FG_TESTS)
            },
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=skipped_results,
        )
        external = GitLabModeRunEvidence(
            mode="external",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.external.local",
            project_path="group/catalog-external",
            pipeline_id="pipe-202",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={
                "total": len(REQUIRED_FG_TESTS), "failed": 0, "skipped": len(REQUIRED_FG_TESTS)
            },
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=skipped_results,
        )

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert any("did not pass: status='skipped'" in f for f in findings)

    def test_pipeline_cadence_missing_required_fg_test_outcome_fails(self):
        """Review item: missing recorded outcome for a required FG test fails qualification."""
        incomplete_results = _passing_fg_test_results()
        del incomplete_results[REQUIRED_FG_TESTS[0]]

        hosted = GitLabModeRunEvidence(
            mode="hosted",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.hosted.local",
            project_path="group/catalog-hosted",
            pipeline_id="pipe-101",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=incomplete_results,
        )
        external = GitLabModeRunEvidence(
            mode="external",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.external.local",
            project_path="group/catalog-external",
            pipeline_id="pipe-202",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert any("has no recorded outcome" in f for f in findings)

    def test_pipeline_cadence_candidate_mismatch_rejected(self):
        """Review item: artifact bound to different candidate is rejected."""
        hosted = GitLabModeRunEvidence(
            mode="hosted",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.hosted.local",
            project_path="group/catalog-hosted",
            pipeline_id="pipe-101",
            candidate_build_id="build_v1.8",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )
        external = GitLabModeRunEvidence(
            mode="external",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.external.local",
            project_path="group/catalog-external",
            pipeline_id="pipe-202",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert any("does not match expected 'build_v1.9'" in f for f in findings)

    def test_pipeline_cadence_missing_expected_candidate_rejected(self):
        """Review item: missing or blank expected candidate build ID is rejected."""
        hosted = GitLabModeRunEvidence(
            mode="hosted",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.hosted.local",
            project_path="group/catalog-hosted",
            pipeline_id="pipe-101",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )
        external = GitLabModeRunEvidence(
            mode="external",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.external.local",
            project_path="group/catalog-external",
            pipeline_id="pipe-202",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id=""
        )

        assert valid is False
        assert any("Expected candidate build ID must be provided" in f for f in findings)

    def test_pipeline_cadence_external_fg_test_failure_rejected(self):
        """Review item: one-sided failed external test outcome is rejected."""
        external_results = _passing_fg_test_results()
        external_results[REQUIRED_FG_TESTS[0]] = "failed"

        hosted = GitLabModeRunEvidence(
            mode="hosted",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.hosted.local",
            project_path="group/catalog-hosted",
            pipeline_id="pipe-101",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=_passing_fg_test_results(),
        )
        external = GitLabModeRunEvidence(
            mode="external",
            project_exists=True,
            runner_registered=True,
            runner_active=True,
            instance_url="https://gitlab.external.local",
            project_path="group/catalog-external",
            pipeline_id="pipe-202",
            candidate_build_id="build_v1.9",
            stages=_valid_stages(),
            validate_summary={"total": 10},
            fg_tests_present=True,
            fg_tests=list(REQUIRED_FG_TESTS),
            fg_test_results=external_results,
        )

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert any("did not pass: status='failed'" in f for f in findings)


class TestTCFVT013SingleBuildReleaseSuite:
    """TC-FVT-013: Minimum release suite on one qualifying build."""

    def test_single_build_release_suite_all_pass_single_build(self):
        """Scenario: Minimum release suite on one build succeeds when all pass on build B."""
        results = [
            SuiteMemberResult(m, "build_B", "passed")
            for m in MINIMUM_RELEASE_SUITE_MEMBERS
        ]

        report = evaluate_single_build_release_qualification(
            results, candidate_build_id="build_B"
        )

        assert report.accepted is True
        assert report.qualifying_build_id == "build_B"
        assert not report.findings
        assert len(report.members_passed) == len(MINIMUM_RELEASE_SUITE_MEMBERS)
        assert len(report.attempts) == len(MINIMUM_RELEASE_SUITE_MEMBERS)

    def test_single_build_release_suite_split_builds_fails_safely(self):
        """Scenario: Two members passed on build A and rest on build B -> suite is not accepted."""
        results = [
            SuiteMemberResult(m, "build_B", "passed")
            for m in MINIMUM_RELEASE_SUITE_MEMBERS
        ]
        results[0] = SuiteMemberResult(MINIMUM_RELEASE_SUITE_MEMBERS[0], "build_A", "passed")
        results[1] = SuiteMemberResult(MINIMUM_RELEASE_SUITE_MEMBERS[1], "build_A", "passed")

        report = evaluate_single_build_release_qualification(
            results, candidate_build_id="build_B"
        )

        assert report.accepted is False
        assert report.qualifying_build_id is None
        assert any("multiple builds" in f for f in report.findings)
        assert any("rolling green" in f for f in report.findings)

    def test_single_build_release_suite_missing_members_fails(self):
        """Suite missing required members (for example the hybrid run) fails qualification."""
        results = [
            SuiteMemberResult(m, "build_B", "passed")
            for m in MINIMUM_RELEASE_SUITE_MEMBERS[:2]
        ]

        report = evaluate_single_build_release_qualification(
            results, candidate_build_id="build_B"
        )

        assert report.accepted is False
        assert "fr6_1_hybrid_deployment" in report.members_missing

    def test_single_build_row_order_independence(self):
        """Review item: duplicate pass on another build fails regardless of row order."""
        base_a = [
            SuiteMemberResult(m, "build_A", "passed")
            for m in MINIMUM_RELEASE_SUITE_MEMBERS
        ]
        extra_b = SuiteMemberResult(MINIMUM_RELEASE_SUITE_MEMBERS[0], "build_B", "passed")

        order_b_first = [extra_b] + base_a
        order_b_last = base_a + [extra_b]

        report_first = evaluate_single_build_release_qualification(
            order_b_first, candidate_build_id="build_A"
        )
        report_last = evaluate_single_build_release_qualification(
            order_b_last, candidate_build_id="build_A"
        )

        assert report_first.accepted is False
        assert report_last.accepted is False
        assert report_first.qualifying_build_id is None
        assert report_last.qualifying_build_id is None

    def test_single_build_missing_candidate_id_fails(self):
        """Review item: missing or blank candidate build ID is rejected."""
        results = [
            SuiteMemberResult(m, "build_B", "passed")
            for m in MINIMUM_RELEASE_SUITE_MEMBERS
        ]

        report = evaluate_single_build_release_qualification(results, candidate_build_id="")

        assert report.accepted is False
        assert any("Candidate build ID must be an explicit" in f for f in report.findings)

    def test_single_build_blank_build_id_rejected(self):
        """Review item: result entry with blank build ID fails qualification."""
        results = [
            SuiteMemberResult(m, "build_B", "passed")
            for m in MINIMUM_RELEASE_SUITE_MEMBERS
        ]
        results[0] = SuiteMemberResult(MINIMUM_RELEASE_SUITE_MEMBERS[0], "   ", "passed")

        report = evaluate_single_build_release_qualification(
            results, candidate_build_id="build_B"
        )

        assert report.accepted is False
        assert any("empty or blank build_id" in f for f in report.findings)

    def test_single_build_attempt_history_and_conflicting_statuses(self):
        """Review item: retries do not erase failures and attempt history is preserved."""
        results = [
            SuiteMemberResult(m, "build_B", "passed")
            for m in MINIMUM_RELEASE_SUITE_MEMBERS
        ]
        failed_attempt = SuiteMemberResult(
            MINIMUM_RELEASE_SUITE_MEMBERS[0], "build_B", "failed"
        )
        results.append(failed_attempt)

        report = evaluate_single_build_release_qualification(
            results, candidate_build_id="build_B"
        )

        assert report.accepted is False
        assert MINIMUM_RELEASE_SUITE_MEMBERS[0] in report.members_failed
        assert any("conflicting attempt statuses" in f for f in report.findings)
        assert len(report.attempts[MINIMUM_RELEASE_SUITE_MEMBERS[0]]) == 2

    def test_immutable_cadence_evidence_artifact_structure(self):
        """Review item: structured artifact binds candidate, checkout, and trace coverage."""
        artifact = ImmutableCadenceEvidenceArtifact(
            candidate_build_id="build_v1.9",
            test_checkout="a187e273b",
            hosted_run={"pipeline_id": "100", "status": "success"},
            external_run={"pipeline_id": "200", "status": "success"},
            trace_coverage={"build": True, "deploy": True, "validate": True},
        )
        assert artifact.candidate_build_id == "build_v1.9"
        assert artifact.trace_coverage["validate"] is True

        json_str = artifact.to_json()
        assert "build_v1.9" in json_str
        loaded = ImmutableCadenceEvidenceArtifact.from_json(json_str)
        assert loaded.candidate_build_id == "build_v1.9"
        assert loaded.test_checkout == "a187e273b"
        assert loaded.hosted_run["pipeline_id"] == "100"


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
            {"host": "omnia-oim.internal.local", "port": 2225},
            {"host": "unauthorized-external-mirror.net", "port": 80},
        ]
        allowed = ["local-repo.customer.net"]

        compliant, findings = verify_airgap_network_trace(calls, allowed)

        assert compliant is False
        assert any("Pulp endpoint" in f for f in findings)
        assert any("unconfigured external network call" in f for f in findings)

    def test_airgap_substring_injection_rejected(self):
        """Review item: substring matches like repo.example.other.test are rejected."""
        allowed = ["repo.example"]
        bad_subdomain = [{"host": "repo.example.other.test", "port": 443}]
        bad_url_path = [{"url": "https://other.test/repo.example"}]

        comp1, findings1 = verify_airgap_network_trace(bad_subdomain, allowed)
        comp2, findings2 = verify_airgap_network_trace(bad_url_path, allowed)

        assert comp1 is False
        assert any("unconfigured external network call" in f for f in findings1)
        assert comp2 is False
        assert any("unconfigured external network call" in f for f in findings2)

    def test_airgap_missing_destination_rejected(self):
        """Review item: record with no destination must fail verification."""
        allowed = ["repo.example"]
        empty_record = [{"notes": "diagnostic probe with no target"}]

        compliant, findings = verify_airgap_network_trace(empty_record, allowed)

        assert compliant is False
        assert any("missing destination" in f.lower() for f in findings)

    def test_airgap_port_mismatch_rejected(self):
        """Review item: destination host matching but port differing is rejected."""
        allowed = ["repo.example:443"]
        calls = [{"host": "repo.example", "port": 8080}]

        compliant, findings = verify_airgap_network_trace(calls, allowed)

        assert compliant is False
        assert any("unconfigured external network call" in f for f in findings)

    def test_airgap_missing_capture_fails_vs_zero_calls_passes(self):
        """Review item: missing capture (None) fails; complete zero-call capture ([]) passes."""
        allowed = ["repo.example"]

        comp_missing, find_missing = verify_airgap_network_trace(None, allowed)
        comp_zero, find_zero = verify_airgap_network_trace([], allowed)

        assert comp_missing is False
        assert any("Network capture is missing" in f for f in find_missing)
        assert comp_zero is True
        assert not find_zero

    def test_airgap_ipv6_normalization_and_explicit_port(self):
        """Review item: raw IPv6 and bracketed IPv6 with explicit port are normalized."""
        allowed = ["[2001:db8::1]:443", "[2001:db8::2]:8443"]
        calls = [
            {"host": "2001:db8:0:0:0:0:0:1", "port": 443},
            {"host": "[2001:db8::2]", "port": 8443},
        ]

        compliant, findings = verify_airgap_network_trace(calls, allowed)

        assert compliant is True
        assert not findings

    def test_airgap_malformed_destination_port_fails_safely(self):
        """Review item: malformed URL port or host port must fail without unhandled exception."""
        allowed = ["repo.example"]
        calls = [
            {"url": "https://repo.example:not_a_port/path"},
            {"host": "repo.example", "port": "invalid_port"},
        ]

        compliant, findings = verify_airgap_network_trace(calls, allowed)

        assert compliant is False
        assert any("Malformed port" in f for f in findings)
