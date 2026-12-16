# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-INPUT-001.3, CG-INPUT-001.5, CG-DESER-001.3,
#   CG-DESER-001.1, CG-CONFIG-001.5, CG-API-001.7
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

"""Unit contract tests for the FG release gates V732 (TC-FVT-013) and V733 (TC-FVT-020).

The GitLab API is replaced by an in-memory fetcher; no network access is made.
"""

import copy
import json
import os

import pytest

from library.functions import fg_release_gate_func as gate
from library.functions.fg_release_gate_func import (
    RELEASE_EVIDENCE_PRODUCER,
    RELEASE_SUITE_MEMBERS,
    GitLabEvidenceVerifier,
    canonical_instance,
    check_fg_pipeline_evidence_dual_gitlab,
    check_fg_release_qualification_single_build,
    evaluate_cadence_artifact,
    evaluate_release_suite,
)

SHA = "0123456789abcdef0123456789abcdef01234567"
HOSTED = "https://gitlab.hosted.example"
EXTERNAL = "https://gitlab.external.example"
CANDIDATE = "2.3.0.0-rc4"

_UT_DIR = os.path.dirname(os.path.abspath(__file__))
_FIXTURES = os.path.join(_UT_DIR, "fixtures", "cadence_evidence_cases.json")
_PIPELINE_TWIN = os.path.normpath(
    os.path.join(_UT_DIR, "..", "..", "pipeline", "fixtures", "cadence_evidence_cases.json")
)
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


class FakeGitLab:
    """In-memory GitLab API: pipelines and jobs keyed by URL."""

    def __init__(self):
        self.objects = {}
        self.calls = []

    def add_pipeline(self, base, project, pipeline_id, **state):
        """Register one pipeline (state: status, sha)."""
        path = f"{base}/api/v4/projects/{project.replace('/', '%2F')}/pipelines/{pipeline_id}"
        self.objects[path] = {"id": int(pipeline_id), "status": state.get("status", "success"),
                              "sha": state.get("sha", SHA)}

    def add_job(self, base, project, job_id, **state):
        """Register one job (state: pipeline_id, status, sha)."""
        path = f"{base}/api/v4/projects/{project.replace('/', '%2F')}/jobs/{job_id}"
        sha = state.get("sha", SHA)
        self.objects[path] = {"id": int(job_id), "status": state.get("status", "success"),
                              "commit": {"id": sha},
                              "pipeline": {"id": int(state.get("pipeline_id", 5000)), "sha": sha}}

    def fetch(self, url, token, _ca_file):
        """Return the registered object or fail like an HTTP 404."""
        self.calls.append((url, token))
        if url not in self.objects:
            raise RuntimeError("GitLab API returned HTTP 404")
        return copy.deepcopy(self.objects[url])


def _verifier(fake, hosted=HOSTED, external=EXTERNAL):
    return GitLabEvidenceVerifier({"hosted": (hosted, "hosted-token"),
                                   "external": (external, "external-token")},
                                  fetch=fake.fetch)


def _gate_env(monkeypatch, fake=None, sha=SHA):
    monkeypatch.setenv("OMNIA_RELEASE_GATE", "true")
    monkeypatch.setenv("OMNIA_CANDIDATE_BUILD_ID", CANDIDATE)
    monkeypatch.setenv("OMNIA_CANDIDATE_SHA", sha)
    monkeypatch.setattr(gate, "gitlab_verifier_from_env",
                        lambda: _verifier(fake) if fake is not None else None)


# ------------------------------------------------------------------------- V732 helpers ----


def _report(member, job_id, **overrides):
    report = {
        "producer": RELEASE_EVIDENCE_PRODUCER,
        "member": member,
        "candidate_build_id": CANDIDATE,
        "tested_sha": SHA,
        "status": "passed",
        "ci": {"instance_url": HOSTED, "project_path": "omnia/release", "pipeline_id": "5000",
               "job_id": str(job_id), "attempt": 1},
    }
    report.update(overrides)
    return report


def _suite(root, fake=None):
    """Write one producer report per member; register each job in the fake GitLab."""
    reports = root / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    rows = []
    for index, member in enumerate(RELEASE_SUITE_MEMBERS):
        job_id = 7000 + index
        (reports / f"{member}.json").write_text(json.dumps(_report(member, job_id)),
                                               encoding="utf-8")
        if fake is not None:
            fake.add_job(HOSTED, "omnia/release", job_id)
        rows.append({"member": member, "build_id": CANDIDATE, "status": "passed",
                     "report_path": f"reports/{member}.json"})
    return rows


def _rewrite(root, member, **overrides):
    path = root / "reports" / f"{member}.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    report.update(overrides)
    path.write_text(json.dumps(report), encoding="utf-8")


def _evaluate(root, rows, fake):
    return evaluate_release_suite(rows, CANDIDATE, str(root), SHA, _verifier(fake))


# ------------------------------------------------------------------------- V733 helpers ----


def _run(instance, pipeline):
    tests = [{"name": t, "status": "PASSED"} for t in gate.REQUIRED_FG_TESTS]
    return {"instance_url": instance, "project_path": "omnia/catalog", "pipeline_id": pipeline,
            "sha": SHA, "stages": {s: "success" for s in gate.CADENCE_STAGES},
            "validate_summary": {"total": len(tests), "failed": 0, "tests": tests}}


def _artifact():
    return {"candidate_build_id": CANDIDATE, "test_checkout": SHA,
            "hosted_run": _run(HOSTED, "1101"), "external_run": _run(EXTERNAL, "2202")}


def _cadence_gate(monkeypatch, tmp_path, artifact, fake):
    path = tmp_path / "cadence.json"
    path.write_text(json.dumps(artifact), encoding="utf-8")
    _gate_env(monkeypatch, fake)
    monkeypatch.setenv("OMNIA_CADENCE_EVIDENCE_PATH", str(path))
    return check_fg_pipeline_evidence_dual_gitlab(None)


def _fake_with_pipelines():
    fake = FakeGitLab()
    fake.add_pipeline(HOSTED, "omnia/catalog", 1101)
    fake.add_pipeline(EXTERNAL, "omnia/catalog", 2202)
    return fake


class TestReleaseSuiteGate:
    """V732: single-build suite backed by producer reports confirmed in GitLab."""

    def test_gate_off_skips(self, monkeypatch):
        """A non-release run does not claim release evidence."""
        monkeypatch.delenv("OMNIA_RELEASE_GATE", raising=False)
        result = check_fg_release_qualification_single_build(None)
        assert result["skipped"] is True

    def test_missing_expected_identity_not_evidenced(self, monkeypatch):
        """Without candidate build, tested SHA and results the gate is not evidenced."""
        monkeypatch.setenv("OMNIA_RELEASE_GATE", "true")
        for key in ("OMNIA_CANDIDATE_BUILD_ID", "OMNIA_CANDIDATE_SHA",
                    "OMNIA_RELEASE_SUITE_RESULTS"):
            monkeypatch.delenv(key, raising=False)
        result = check_fg_release_qualification_single_build(None)
        assert result["success"] is False
        assert "OMNIA_CANDIDATE_SHA must be the full tested commit SHA" in result["error"]

    def test_confirmed_suite_passes(self, monkeypatch, tmp_path):
        """Every member backed by its own report and a confirmed CI job qualifies."""
        fake = FakeGitLab()
        rows = _suite(tmp_path, fake)
        (tmp_path / "suite.json").write_text(json.dumps(rows), encoding="utf-8")
        _gate_env(monkeypatch, fake)
        monkeypatch.setenv("OMNIA_RELEASE_SUITE_RESULTS", str(tmp_path / "suite.json"))
        result = check_fg_release_qualification_single_build(None)
        assert result["success"] is True, result["error"]
        assert all(token == "hosted-token" for _, token in fake.calls)

    def test_without_ci_verification_never_green(self, monkeypatch, tmp_path):
        """R6: perfect reports without a configured CI verifier are not evidenced."""
        rows = _suite(tmp_path)
        (tmp_path / "suite.json").write_text(json.dumps(rows), encoding="utf-8")
        _gate_env(monkeypatch, None)
        monkeypatch.setenv("OMNIA_RELEASE_SUITE_RESULTS", str(tmp_path / "suite.json"))
        result = check_fg_release_qualification_single_build(None)
        assert result["success"] is False
        assert "CI verification is not configured" in result["error"]

    def test_handwritten_reports_rejected(self, tmp_path):
        """R6 (reviewer repro): reports with only member, candidate and status do not count."""
        fake = FakeGitLab()
        rows = _suite(tmp_path, fake)
        for member in RELEASE_SUITE_MEMBERS:
            (tmp_path / "reports" / f"{member}.json").write_text(json.dumps(
                {"member": member, "candidate_build_id": CANDIDATE, "status": "passed"}),
                encoding="utf-8")
        accepted, findings = _evaluate(tmp_path, rows, fake)
        assert accepted is False
        assert any("was not written by the" in f for f in findings)
        assert any("tested SHA 'missing'" in f for f in findings)
        assert any("lacks CI run identity" in f for f in findings)
        assert not fake.calls

    def test_report_for_other_commit_rejected(self, tmp_path):
        """A report recording another tested SHA is rejected."""
        fake = FakeGitLab()
        rows = _suite(tmp_path, fake)
        _rewrite(tmp_path, RELEASE_SUITE_MEMBERS[0], tested_sha="f" * 40)
        accepted, findings = _evaluate(tmp_path, rows, fake)
        assert accepted is False
        assert any("does not match '" + SHA + "'" in f for f in findings)

    def test_job_not_found_in_gitlab_not_evidenced(self, tmp_path):
        """A report pointing at a job GitLab does not know is not evidenced."""
        fake = FakeGitLab()
        rows = _suite(tmp_path, fake)
        del fake.objects[next(k for k in fake.objects if k.endswith("/jobs/7000"))]
        accepted, findings = _evaluate(tmp_path, rows, fake)
        assert accepted is False
        assert any("job 7000 could not be confirmed: GitLab API returned HTTP 404" in f
                   for f in findings)

    def test_job_at_other_commit_or_pipeline_rejected(self, tmp_path):
        """GitLab's own job record must match the tested SHA, pipeline and outcome."""
        fake = FakeGitLab()
        rows = _suite(tmp_path, fake)
        fake.add_job(HOSTED, "omnia/release", 7001, pipeline_id=9999, status="failed",
                     sha="e" * 40)
        accepted, findings = _evaluate(tmp_path, rows, fake)
        assert accepted is False
        assert any("belongs to pipeline '9999', not '5000'" in f for f in findings)
        assert any("not the tested SHA" in f for f in findings)
        assert any("GitLab status 'failed' does not match" in f for f in findings)

    def test_job_reused_across_members_rejected(self, tmp_path):
        """Two members cannot be evidenced by the same CI job."""
        fake = FakeGitLab()
        rows = _suite(tmp_path, fake)
        _rewrite(tmp_path, RELEASE_SUITE_MEMBERS[1],
                 ci=_report(RELEASE_SUITE_MEMBERS[1], 7000)["ci"])
        accepted, findings = _evaluate(tmp_path, rows, fake)
        assert accepted is False
        assert any("reuses CI job 7000" in f for f in findings)

    def test_job_on_unconfigured_instance_not_evidenced(self, tmp_path):
        """A job on a GitLab instance the operator did not configure is not trusted."""
        fake = FakeGitLab()
        rows = _suite(tmp_path, fake)
        ci = dict(_report(RELEASE_SUITE_MEMBERS[0], 7000)["ci"],
                  instance_url="https://attacker.example")
        _rewrite(tmp_path, RELEASE_SUITE_MEMBERS[0], ci=ci)
        accepted, findings = _evaluate(tmp_path, rows, fake)
        assert accepted is False
        assert any("not a configured GitLab instance" in f for f in findings)
        assert not any("attacker.example" in url for url, _ in fake.calls)

    def test_shared_report_and_relabel_rejected(self, tmp_path):
        """Shared reports and a hybrid report relabelled as pure are rejected."""
        fake = FakeGitLab()
        rows = _suite(tmp_path, fake)
        pure = next(r for r in rows if r["member"] == "fr6_1_pure_deployment")
        pure["report_path"] = "reports/fr6_1_hybrid_deployment.json"
        accepted, findings = _evaluate(tmp_path, rows, fake)
        assert accepted is False
        assert any("reuses the report of member" in f for f in findings)
        assert any("records member/scenario 'fr6_1_hybrid_deployment'" in f for f in findings)

    def test_path_escape_and_missing_report_rejected(self, tmp_path):
        """A report outside the evidence directory, or a missing one, is not evidenced."""
        fake = FakeGitLab()
        evidence = tmp_path / "evidence"
        rows = _suite(evidence, fake)
        (tmp_path / "outside.json").write_text("{}", encoding="utf-8")
        rows[0]["report_path"] = "../outside.json"
        rows[1]["report_path"] = "reports/none.json"
        accepted, findings = evaluate_release_suite(rows, CANDIDATE, str(evidence), SHA,
                                                    _verifier(fake))
        assert accepted is False
        assert any("outside the evidence directory" in f for f in findings)
        assert any("does not exist: not evidenced" in f for f in findings)

    def test_order_independence_and_build_rules(self, tmp_path):
        """Verdicts do not depend on row order; mixed builds and blank IDs are rejected."""
        fake = FakeGitLab()
        rows = _suite(tmp_path, fake)
        fwd = _evaluate(tmp_path, rows, fake)
        rev = _evaluate(tmp_path, list(reversed(rows)), fake)
        assert fwd == rev and fwd[0] is True
        mixed = [dict(r) for r in rows]
        mixed[0]["build_id"] = "2.3.0.0-rc3"
        blank = [dict(r, build_id="") for r in rows]
        assert _evaluate(tmp_path, mixed, fake)[0] is False
        assert any("empty or blank build_id" in f for f in _evaluate(tmp_path, blank, fake)[1])


class TestCadenceEvidenceGate:
    """V733: cadence artifact rules plus GitLab confirmation of both pipelines."""

    def test_confirmed_artifact_passes(self, monkeypatch, tmp_path):
        """A complete artifact whose pipelines GitLab confirms qualifies."""
        fake = _fake_with_pipelines()
        result = _cadence_gate(monkeypatch, tmp_path, _artifact(), fake)
        assert result["success"] is True, result["error"]
        assert {token for _, token in fake.calls} == {"hosted-token", "external-token"}

    def test_without_ci_verification_never_green(self, monkeypatch, tmp_path):
        """R6: a perfect artifact without a configured CI verifier is not evidenced."""
        result = _cadence_gate(monkeypatch, tmp_path, _artifact(), None)
        assert result["success"] is False
        assert "CI verification is not configured" in result["error"]

    def test_pipeline_failed_or_other_commit_rejected(self, monkeypatch, tmp_path):
        """GitLab's pipeline record must be successful and at the tested SHA."""
        fake = _fake_with_pipelines()
        fake.add_pipeline(EXTERNAL, "omnia/catalog", 2202, status="failed", sha="e" * 40)
        result = _cadence_gate(monkeypatch, tmp_path, _artifact(), fake)
        assert result["success"] is False
        assert "pipeline 2202 status 'failed'" in result["error"]
        assert "not the tested SHA" in result["error"]

    def test_artifact_instance_must_be_the_configured_instance(self, monkeypatch, tmp_path):
        """Instance identity comes from operator configuration, not the artifact's spelling."""
        fake = _fake_with_pipelines()
        artifact = _artifact()
        artifact["external_run"]["instance_url"] = "https://gitlab.other.example"
        result = _cadence_gate(monkeypatch, tmp_path, artifact, fake)
        assert result["success"] is False
        assert "is not the configured external GitLab instance" in result["error"]
        assert not any("gitlab.other.example" in url for url, _ in fake.calls)

    def test_configured_instances_must_differ(self, monkeypatch, tmp_path):
        """Two configured URLs that canonicalise to one instance cannot qualify."""
        fake = _fake_with_pipelines()
        path = tmp_path / "cadence.json"
        path.write_text(json.dumps(_artifact()), encoding="utf-8")
        _gate_env(monkeypatch, fake)
        monkeypatch.setattr(gate, "gitlab_verifier_from_env", lambda: _verifier(
            fake, hosted=" https://gitlab.example ", external="https://GITLAB.example:443/"))
        monkeypatch.setenv("OMNIA_CADENCE_EVIDENCE_PATH", str(path))
        result = check_fg_pipeline_evidence_dual_gitlab(None)
        assert result["success"] is False
        assert "same instance" in result["error"] or "distinct" in result["error"]

    def test_pipeline_id_must_be_numeric(self, monkeypatch, tmp_path):
        """A non-numeric pipeline ID never reaches the API path."""
        fake = _fake_with_pipelines()
        artifact = _artifact()
        artifact["hosted_run"]["pipeline_id"] = "1101/../../users"
        result = _cadence_gate(monkeypatch, tmp_path, artifact, fake)
        assert result["success"] is False
        assert "is not a GitLab pipeline ID" in result["error"]

    def test_api_fetch_refuses_non_https_schemes(self):
        """R7 (Bandit B310): file:// and http:// URLs are refused before any request."""
        for url in ("file:///etc/passwd", "http://gitlab.example/api/v4/projects/1"):
            with pytest.raises(RuntimeError, match="must use https"):
                gate._https_fetch(url, "token", None)  # pylint: disable=protected-access

    def test_canonical_instance(self):
        """URL spelling does not create a different instance."""
        assert canonical_instance(" https://gitlab.example ") == canonical_instance(
            " https://gitlab.example:443/ ")
        assert canonical_instance("https://gitlab.example:8443") != canonical_instance(
            "https://gitlab.example")


class TestSharedCadenceFixtures:
    """R6: V733 returns the same verdicts as the pipeline evaluator for the shared fixtures."""

    @pytest.mark.parametrize("case", _SHARED_CASES, ids=[c["id"] for c in _SHARED_CASES])
    def test_shared_case(self, case):
        """Each shared fixture yields its documented verdict."""
        findings = evaluate_cadence_artifact(materialise_case(_SHARED, case),
                                             _SHARED["candidate_build_id"], _SHARED["tested_sha"])
        assert (not findings) is case["qualifies"], (case["reason"], findings)

    def test_fixture_copy_matches_pipeline_twin(self):
        """When the pipeline copy is present (after #6189 merges) both copies are identical."""
        if not os.path.isfile(_PIPELINE_TWIN):
            pytest.skip("pipeline fixture copy not present in this checkout")
        with open(_PIPELINE_TWIN, encoding="utf-8") as twin, \
                open(_FIXTURES, encoding="utf-8") as mine:
            assert json.load(twin) == json.load(mine)
