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

"""Unit contract tests for cadence evidence: job-owned FG outcomes, instance identity, tested SHA.

Covers FR-10.3 / AC-025 / TC-FVT-020. The shared fixtures in fixtures/cadence_evidence_cases.json
are also evaluated by the orchestrator V733 gate, so both domains apply the same rules.
"""

import copy
import json
import os

import pytest

from library.functions.release_qualification_func import (
    REQUIRED_FG_TESTS,
    GitLabModeRunEvidence,
    ImmutableCadenceEvidenceArtifact,
    canonical_instance,
    evaluate_cadence_evidence_artifact,
    evaluate_dual_gitlab_cadence_evidence,
)

_FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures",
                         "cadence_evidence_cases.json")
with open(_FIXTURES, encoding="utf-8") as _handle:
    _SHARED = json.load(_handle)
_SHARED_CASES = _SHARED["cases"]


def materialise_case(fixtures, case):
    """Return the artifact for one shared case: a copy of base with set/delete paths applied."""
    artifact = copy.deepcopy(fixtures["base"])
    for path, value in case["set"]:
        node = artifact
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = copy.deepcopy(value)
    for path in case["delete"]:
        node = artifact
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]
    return artifact

TESTED_SHA = "0123456789abcdef0123456789abcdef01234567"


def _valid_stages() -> dict[str, str]:
    return {stage: "passed" for stage in (
        "initialization", "parse-catalog", "configure-local-repository", "build-images",
        "deploy", "restart", "validate", "summary")}


def _passing_fg_test_results() -> dict[str, str]:
    return {t: "passed" for t in REQUIRED_FG_TESTS}


def _mode(mode: str, instance: str, pipeline: str, **overrides) -> GitLabModeRunEvidence:
    values = {
        "mode": mode,
        "project_exists": True,
        "runner_registered": True,
        "runner_active": True,
        "instance_url": instance,
        "project_path": f"group/catalog-{mode}",
        "pipeline_id": pipeline,
        "candidate_build_id": "build_v1.9",
        "stages": _valid_stages(),
        "validate_summary": {"total": len(REQUIRED_FG_TESTS), "failed": 0,
                             "test_results": _passing_fg_test_results()},
        "fg_tests_present": True,
        "fg_tests": list(REQUIRED_FG_TESTS),
        "fg_test_results": _passing_fg_test_results(),
    }
    values.update(overrides)
    return GitLabModeRunEvidence(**values)


def _artifact_run(instance: str, pipeline: str) -> dict:
    return {
        "sha": TESTED_SHA,
        "instance_url": instance,
        "project_path": "group/catalog",
        "pipeline_id": pipeline,
        "stages": _valid_stages(),
        "validate_summary": {
            "total": len(REQUIRED_FG_TESTS),
            "failed": 0,
            "test_results": _passing_fg_test_results(),
        },
    }


def _artifact(**overrides) -> ImmutableCadenceEvidenceArtifact:
    values = {
        "candidate_build_id": "build_v1.9",
        "test_checkout": TESTED_SHA,
        "hosted_run": _artifact_run("https://gitlab.hosted.local", "101"),
        "external_run": _artifact_run("https://gitlab.external.local", "202"),
    }
    values.update(overrides)
    return ImmutableCadenceEvidenceArtifact(**values)


class TestFgOutcomeSingleSourceOfTruth:
    """R4/R5: detached per-test results can never override the validate-stage summary."""

    def test_detached_pass_cannot_mask_summary_failure(self):
        """Summary records a failure; detached results claim pass -> conflict, not qualified."""
        summary_results = _passing_fg_test_results()
        summary_results[REQUIRED_FG_TESTS[2]] = "failed"
        hosted = _mode("hosted", "https://gitlab.hosted.local", "101")
        external = _mode(
            "external", "https://gitlab.external.local", "202",
            validate_summary={"total": len(REQUIRED_FG_TESTS), "test_results": summary_results},
        )

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert any("outcome conflict between validate summary" in f for f in findings)
        assert any(
            f"Required FG test '{REQUIRED_FG_TESTS[2]}' did not pass" in f for f in findings
        )

    def test_test_missing_from_one_source_is_a_conflict(self):
        """A test present only in the detached results while the summary lists others conflicts."""
        summary_results = _passing_fg_test_results()
        del summary_results[REQUIRED_FG_TESTS[0]]
        external = _mode(
            "external", "https://gitlab.external.local", "202",
            validate_summary={"total": 8, "test_results": summary_results},
        )
        hosted = _mode("hosted", "https://gitlab.hosted.local", "101")

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert any("('absent')" in f for f in findings)

    def test_summary_only_results_are_accepted(self):
        """Summary-only outcomes (no detached mapping) are evaluated on their own."""
        summary = {"total": len(REQUIRED_FG_TESTS), "test_results": _passing_fg_test_results()}
        hosted = _mode("hosted", "https://gitlab.hosted.local", "101",
                       validate_summary=summary, fg_test_results={})
        external = _mode("external", "https://gitlab.external.local", "202",
                         validate_summary=dict(summary), fg_test_results={})

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is True, findings

    def test_empty_summary_with_detached_greens_does_not_qualify(self):
        """R6 (reviewer repro): failed: 0 and tests: [] plus an all-passed detached map fails."""
        hosted = _mode("hosted", "https://gitlab.hosted.local", "101",
                       validate_summary={"failed": 0, "tests": []})
        external = _mode("external", "https://gitlab.external.local", "202",
                         validate_summary={"failed": 0, "tests": []})

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert any("records no per-test outcomes" in f for f in findings)
        assert any("has no recorded outcome" in f for f in findings)

    def test_buildstream_tests_list_form_is_authoritative(self):
        """The cadence pipeline's tests list form is accepted and must agree with total."""
        listed = [{"name": t, "status": "passed"} for t in REQUIRED_FG_TESTS]
        summary = {"total": len(listed), "failed": 0, "tests": listed}
        hosted = _mode("hosted", "https://gitlab.hosted.local", "101", validate_summary=summary)
        external = _mode("external", "https://gitlab.external.local", "202",
                         validate_summary=dict(summary, total=len(listed) + 3))

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert not any("[HOSTED]" in f for f in findings)
        assert any("total '12' does not match the 9 recorded" in f for f in findings)

    def test_malformed_failed_count_is_a_failure(self):
        """A non-numeric summary failed count is treated as a failure, not ignored."""
        hosted = _mode("hosted", "https://gitlab.hosted.local", "101",
                       validate_summary={"total": 9, "failed": "n/a"})
        external = _mode("external", "https://gitlab.external.local", "202")

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert any("reports 1 failed test(s)" in f for f in findings)


class TestGitLabInstanceIdentity:
    """R6: instance identity does not depend on URL spelling."""

    def test_same_instance_with_different_spelling_rejected(self):
        """`` https://gitlab.example `` and ``https://gitlab.example:443/`` are one instance."""
        hosted = _mode("hosted", " https://gitlab.example ", "101")
        external = _mode("external", " https://GITLAB.example:443/ ", "202")

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert any("requires a distinct GitLab instance" in f for f in findings)

    def test_recorded_instance_identity_is_authoritative(self):
        """Two URLs that resolve to the same recorded instance identity are one instance."""
        hosted = _mode("hosted", "https://gitlab-a.example", "101",
                       instance_identity="uuid-1")
        external = _mode("external", "https://gitlab-b.example", "202",
                         instance_identity="UUID-1")

        valid, findings, _ = evaluate_dual_gitlab_cadence_evidence(
            hosted, external, expected_candidate_build_id="build_v1.9"
        )

        assert valid is False
        assert any("requires a distinct GitLab instance" in f for f in findings)

    def test_canonical_instance_normalisation(self):
        """Default ports, case, whitespace and trailing paths are normalised; others are kept."""
        assert canonical_instance(" https://GitLab.Example:443/x/ ") == "https://gitlab.example"
        assert canonical_instance("https://gitlab.example:8443") == "https://gitlab.example:8443"
        assert canonical_instance("http://gitlab.example:80") == "http://gitlab.example"
        assert canonical_instance("") == "" and canonical_instance("https://:bad") == ""


class TestSharedCadenceFixtures:
    """R6: the same positive and negative fixtures are evaluated by V733 (orchestrator)."""

    @pytest.mark.parametrize("case", _SHARED_CASES, ids=[c["id"] for c in _SHARED_CASES])
    def test_shared_case(self, case):
        """Each shared fixture yields its documented verdict."""
        artifact = ImmutableCadenceEvidenceArtifact.from_json(
            json.dumps(materialise_case(_SHARED, case))
        )
        valid, findings, _ = evaluate_cadence_evidence_artifact(
            artifact, _SHARED["candidate_build_id"], _SHARED["tested_sha"]
        )
        assert valid is case["qualifies"], (case["reason"], findings)

    def test_fixture_set_covers_pass_and_fail(self):
        """The shared set holds at least one qualifying and several rejected artifacts."""
        verdicts = [c["qualifies"] for c in _SHARED_CASES]
        assert verdicts.count(True) >= 1 and verdicts.count(False) >= 10


class TestCadenceEvidenceArtifactEvaluation:
    """R2-P5 / R4: the evidence artifact has a consumer that applies the evaluator rules."""

    def test_complete_artifact_passes(self):
        """A bound, complete artifact for both modes qualifies."""
        valid, findings, summary = evaluate_cadence_evidence_artifact(
            _artifact(), "build_v1.9", TESTED_SHA
        )

        assert valid is True, findings
        assert summary["status"] == "passed"

    def test_artifact_round_trip_then_evaluate(self):
        """The JSON form produced by to_json() evaluates identically after from_json()."""
        loaded = ImmutableCadenceEvidenceArtifact.from_json(_artifact().to_json())

        valid, findings, _ = evaluate_cadence_evidence_artifact(loaded, "build_v1.9", TESTED_SHA)

        assert valid is True, findings

    def test_artifact_candidate_mismatch_rejected(self):
        """An artifact produced for another candidate is rejected."""
        valid, findings, summary = evaluate_cadence_evidence_artifact(
            _artifact(candidate_build_id="build_v1.8"), "build_v1.9", TESTED_SHA
        )

        assert valid is False
        assert summary["status"] != "passed"
        assert any("Evidence artifact candidate 'build_v1.8'" in f for f in findings)

    def test_artifact_checkout_label_is_not_a_tested_sha(self):
        """R6: a non-blank checkout label is not proof of the tested commit SHA."""
        for checkout in ("", "a187e273b", "release-2.3"):
            valid, findings, _ = evaluate_cadence_evidence_artifact(
                _artifact(test_checkout=checkout), "build_v1.9", TESTED_SHA
            )
            assert valid is False
            assert any("is not a commit SHA" in f for f in findings)

    def test_artifact_other_tested_sha_rejected(self):
        """R6: an artifact for another commit, or a run at another commit, is rejected."""
        other = "f" * 40
        run = _artifact_run("https://gitlab.external.local", "202")
        run["sha"] = other
        valid1, f1, _ = evaluate_cadence_evidence_artifact(
            _artifact(test_checkout=other), "build_v1.9", TESTED_SHA)
        valid2, f2, _ = evaluate_cadence_evidence_artifact(
            _artifact(external_run=run), "build_v1.9", TESTED_SHA)
        assert valid1 is False and any("does not match expected" in f for f in f1)
        assert valid2 is False and any("[EXTERNAL] Run SHA" in f for f in f2)

    def test_expected_tested_sha_is_required(self):
        """R6: the gate cannot bind evidence without a full expected commit SHA."""
        valid, findings, _ = evaluate_cadence_evidence_artifact(
            _artifact(), "build_v1.9", "abc123")
        assert valid is False
        assert any("Expected tested SHA must be a full" in f for f in findings)

    def test_external_runner_explicitly_inactive_not_evidenced(self):
        """R6: an artifact whose external runner is recorded as inactive is not evidenced."""
        run = _artifact_run("https://gitlab.external.local", "202")
        run["runner_active"] = False
        valid, findings, summary = evaluate_cadence_evidence_artifact(
            _artifact(external_run=run), "build_v1.9", TESTED_SHA)
        assert valid is False
        assert summary["status"] == "not_verified"
        assert any("runner is not registered or active" in f for f in findings)

    def test_artifact_with_one_fg_test_rejected(self):
        """An artifact listing a single passing FG test does not satisfy the required tests."""
        run = _artifact_run("https://gitlab.external.local", "202")
        run["validate_summary"]["test_results"] = {REQUIRED_FG_TESTS[0]: "passed"}

        valid, findings, _ = evaluate_cadence_evidence_artifact(
            _artifact(external_run=run), "build_v1.9", TESTED_SHA
        )

        assert valid is False
        assert any("has no recorded outcome" in f for f in findings)

    def test_artifact_restart_failure_rejected(self):
        """A failed restart stage in either run is caught (all eight cadence stages checked)."""
        run = _artifact_run("https://gitlab.hosted.local", "101")
        run["stages"]["restart"] = "failed"

        valid, findings, _ = evaluate_cadence_evidence_artifact(
            _artifact(hosted_run=run), "build_v1.9", TESTED_SHA
        )

        assert valid is False
        assert any("Stage 'restart' failed" in f for f in findings)

    def test_artifact_missing_external_run_not_evidenced(self):
        """An artifact without an external run reports the external mode as not evidenced."""
        valid, findings, summary = evaluate_cadence_evidence_artifact(
            _artifact(external_run={}), "build_v1.9", TESTED_SHA
        )

        assert valid is False
        assert summary["status"] == "not_verified"
        assert any("external-mode run is not evidenced" in f for f in findings)
