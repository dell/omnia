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

"""Flexible group release gates (ER-MAIN-003): single-build suite and dual-GitLab cadence.

Covers:
- FR-6.3 / TC-FVT-013 (V732): every minimum release suite member passed on one candidate build
  at the expected tested commit, each backed by its own producer report whose CI job is
  confirmed through the GitLab API.
- FR-10.3 / TC-FVT-020 (V733): a cadence evidence artifact proves every cadence stage and every
  required FG test passed on a hosted and a distinct external GitLab instance at the expected
  tested commit, and both pipelines are confirmed through the GitLab API.

Trust model: evidence files are produced by the named CI producer
(``RELEASE_EVIDENCE_PRODUCER``). The gate never trusts their labels alone. GitLab instances are
identified by operator configuration (``OMNIA_HOSTED_GITLAB_URL``, ``OMNIA_EXTERNAL_GITLAB_URL``),
not by the URL spelling inside the evidence, and API tokens are only ever sent to those
configured instances. Without that configuration, or without the expected candidate build and
tested commit SHA, the gates return *not evidenced* and never produce release green.

The pure cadence rules (``evaluate_cadence_artifact``) mirror
``test/pipeline/library/functions/release_qualification_func.py`` and both must return the
verdicts recorded in ``ut/fixtures/cadence_evidence_cases.json`` (an identical copy lives in
``test/pipeline/fixtures``). Domain test packages are independent, so the rules are duplicated.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from ._pxeboot_helpers import runtime_exception, runtime_result
from ._workload_helpers import optional_skip as _skip

RELEASE_GATE_ENV = "OMNIA_RELEASE_GATE"
RELEASE_EVIDENCE_PRODUCER = "omnia-release-qualification"

RELEASE_SUITE_MEMBERS: Tuple[str, ...] = (
    "fr3_deployed_node_checks",
    "fr4_recovery_validation",
    "fr6_1_pure_deployment",
    "fr6_1_mixed_deployment",
    "fr6_1_hybrid_deployment",
    "fr6_2_reference_fg",
    "fr7_non_pulp_run",
    "fr10_hosted_gitlab",
    "fr10_external_gitlab",
)

CADENCE_STAGES: Tuple[str, ...] = (
    "initialization",
    "parse-catalog",
    "configure-local-repository",
    "build-images",
    "deploy",
    "restart",
    "validate",
    "summary",
)

REQUIRED_FG_TESTS: Tuple[str, ...] = (
    "test_fg_expected_packages",
    "test_fg_scoped_validation",
    "test_fg_installed_packages",
    "test_fg_services_and_cloudinit",
    "test_fg_unreachable_partial",
    "test_fg_validation_results",
    "test_fg_non_pulp_repositories",
    "test_fg_recovery_validation",
    "test_fg_buildstream_validate",
)

PASSING_OUTCOMES: Tuple[str, ...] = ("passed", "success")
GIT_SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")
NOT_CONFIGURED = (
    "CI verification is not configured (OMNIA_HOSTED_GITLAB_URL, OMNIA_HOSTED_GITLAB_TOKEN, "
    "OMNIA_EXTERNAL_GITLAB_URL, OMNIA_EXTERNAL_GITLAB_TOKEN): not evidenced"
)


def _release_gate_enforced() -> bool:
    """Check whether release gate execution is enforced."""
    return os.getenv(RELEASE_GATE_ENV, "").strip().lower() == "true"


def is_git_sha(value: Any) -> bool:
    """Return True for a full 40-character hexadecimal Git commit SHA."""
    return bool(GIT_SHA_PATTERN.match(str(value or "").strip().lower()))


def canonical_instance(url: Any) -> str:
    """Return a GitLab instance identity independent of URL spelling (see the pipeline twin)."""
    text = str(url or "").strip()
    if not text:
        return ""
    try:
        parts = urllib.parse.urlsplit(text if "://" in text else f"https://{text}")
        host = (parts.hostname or "").strip().lower().rstrip(".")
        port = parts.port
    except ValueError:
        return ""
    if not host:
        return ""
    try:
        host = ipaddress.ip_address(host).exploded
    except ValueError:
        pass
    scheme = (parts.scheme or "https").lower()
    if port is None or port == {"https": 443, "http": 80}.get(scheme):
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


# --------------------------------------------------------------------------------------------
# CI source verification (GitLab API, configured instances only)
# --------------------------------------------------------------------------------------------

Fetcher = Callable[[str, str, Optional[str]], Any]


def _https_fetch(url: str, token: str, ca_file: Optional[str]) -> Any:
    """GET one GitLab API URL over HTTPS and return its JSON body.

    Only https:// URLs built from the operator-configured instances are opened; file://,
    ftp:// and any other scheme are refused before the request is made. Errors never
    include the token.
    """
    if urllib.parse.urlsplit(url).scheme != "https":
        raise RuntimeError("GitLab API URL must use https")
    request = urllib.request.Request(url, headers={"PRIVATE-TOKEN": token,
                                                   "Accept": "application/json"})
    context = ssl.create_default_context(cafile=ca_file) if ca_file else (
        ssl.create_default_context())
    try:
        # nosec B310 - scheme is pinned to https above; the host comes from operator config.
        with urllib.request.urlopen(request, timeout=20, context=context) as response:  # nosec B310
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"GitLab API returned HTTP {exc.code}") from None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise RuntimeError(f"GitLab API request failed ({exc.__class__.__name__})") from None


class GitLabEvidenceVerifier:
    """Confirms pipelines and jobs through the API of operator-configured GitLab instances."""

    def __init__(
        self,
        instances: Dict[str, Tuple[str, str]],
        ca_file: Optional[str] = None,
        fetch: Optional[Fetcher] = None,
    ):
        """Create a verifier.

        Args:
            instances: mode ("hosted"/"external") -> (instance URL, API token).
            ca_file: Optional CA bundle for the instances' TLS certificates.
            fetch: Injectable fetcher (tests); defaults to HTTPS with certificate checks.
        """
        self._instances = {mode: (canonical_instance(url), token)
                           for mode, (url, token) in instances.items()}
        self._ca_file = ca_file
        self._fetch = fetch or _https_fetch

    def instance(self, mode: str) -> str:
        """Return the configured canonical instance for a mode."""
        return self._instances.get(mode, ("", ""))[0]

    def mode_for(self, instance_url: Any) -> Optional[str]:
        """Return the configured mode whose instance matches ``instance_url``, if any."""
        wanted = canonical_instance(instance_url)
        return next((m for m, (url, _) in self._instances.items() if wanted and url == wanted),
                    None)

    def _get(self, mode: str, path: str) -> Dict[str, Any]:
        base, token = self._instances[mode]
        payload = self._fetch(f"{base}/api/v4/{path}", token, self._ca_file)
        if not isinstance(payload, dict):
            raise RuntimeError("GitLab API returned an unexpected structure")
        return payload

    @staticmethod
    def _project(project_path: Any) -> str:
        return urllib.parse.quote(str(project_path or "").strip(), safe="")

    def verify_pipeline(self, mode: str, project_path: Any, pipeline_id: Any,
                        tested_sha: str) -> List[str]:
        """Return findings unless the pipeline exists, succeeded and ran the tested SHA."""
        prefix = f"[{mode.upper()}]"
        if not str(pipeline_id or "").strip().isdigit():
            return [f"{prefix} pipeline_id '{pipeline_id}' is not a GitLab pipeline ID"]
        try:
            pipeline = self._get(mode, f"projects/{self._project(project_path)}/pipelines/"
                                       f"{str(pipeline_id).strip()}")
        except RuntimeError as exc:
            return [f"{prefix} pipeline {pipeline_id} could not be confirmed: {exc}: "
                    "not evidenced"]
        findings: List[str] = []
        if str(pipeline.get("status") or "").lower() != "success":
            findings.append(f"{prefix} GitLab reports pipeline {pipeline_id} status "
                            f"'{pipeline.get('status')}'")
        if str(pipeline.get("sha") or "").lower() != tested_sha:
            findings.append(f"{prefix} GitLab reports pipeline {pipeline_id} ran "
                            f"'{pipeline.get('sha')}', not the tested SHA '{tested_sha}'")
        return findings

    def verify_job(self, member: str, ci: Dict[str, Any], tested_sha: str,
                   expect_success: bool) -> List[str]:
        """Return findings unless the job exists in the pipeline at the tested SHA."""
        mode = self.mode_for(ci.get("instance_url"))
        if mode is None:
            return [f"Member '{member}' job is on '{ci.get('instance_url')}', which is not a "
                    "configured GitLab instance: not evidenced"]
        job_id, pipeline_id = str(ci.get("job_id") or "").strip(), str(ci.get("pipeline_id")
                                                                       or "").strip()
        if not job_id.isdigit() or not pipeline_id.isdigit():
            return [f"Member '{member}' job_id/pipeline_id are not GitLab IDs: not evidenced"]
        try:
            job = self._get(mode, f"projects/{self._project(ci.get('project_path'))}/jobs/{job_id}")
        except RuntimeError as exc:
            return [f"Member '{member}' job {job_id} could not be confirmed: {exc}: not evidenced"]
        findings: List[str] = []
        pipeline = job.get("pipeline") if isinstance(job.get("pipeline"), dict) else {}
        commit = job.get("commit") if isinstance(job.get("commit"), dict) else {}
        if str(pipeline.get("id") or "") != pipeline_id:
            findings.append(f"Member '{member}' job {job_id} belongs to pipeline "
                            f"'{pipeline.get('id')}', not '{pipeline_id}'")
        job_sha = str(commit.get("id") or pipeline.get("sha") or "").lower()
        if job_sha != tested_sha:
            findings.append(f"Member '{member}' job {job_id} ran '{job_sha or 'unknown'}', "
                            f"not the tested SHA '{tested_sha}'")
        if (str(job.get("status") or "").lower() == "success") != expect_success:
            findings.append(f"Member '{member}' job {job_id} GitLab status "
                            f"'{job.get('status')}' does not match the reported outcome")
        return findings


def gitlab_verifier_from_env() -> Optional[GitLabEvidenceVerifier]:
    """Build the verifier from the CI environment, or None when it is not fully configured."""
    values = {key: os.getenv(key, "").strip() for key in (
        "OMNIA_HOSTED_GITLAB_URL", "OMNIA_HOSTED_GITLAB_TOKEN",
        "OMNIA_EXTERNAL_GITLAB_URL", "OMNIA_EXTERNAL_GITLAB_TOKEN")}
    if not all(values.values()):
        return None
    return GitLabEvidenceVerifier(
        {"hosted": (values["OMNIA_HOSTED_GITLAB_URL"], values["OMNIA_HOSTED_GITLAB_TOKEN"]),
         "external": (values["OMNIA_EXTERNAL_GITLAB_URL"],
                      values["OMNIA_EXTERNAL_GITLAB_TOKEN"])},
        ca_file=os.getenv("OMNIA_GITLAB_CA_FILE", "").strip() or None,
    )


def _expected_identity() -> Tuple[str, str, List[str]]:
    """Return (candidate build ID, tested SHA, findings) from the environment."""
    candidate = os.getenv("OMNIA_CANDIDATE_BUILD_ID", "").strip()
    tested_sha = os.getenv("OMNIA_CANDIDATE_SHA", "").strip().lower()
    findings: List[str] = []
    if not candidate:
        findings.append("OMNIA_CANDIDATE_BUILD_ID must be provided: not evidenced")
    if not is_git_sha(tested_sha):
        findings.append("OMNIA_CANDIDATE_SHA must be the full tested commit SHA: not evidenced")
    return candidate, tested_sha, findings


# --------------------------------------------------------------------------------------------
# V732: single-build release suite
# --------------------------------------------------------------------------------------------


def _resolve_report_path(
    report_path: str,
    evidence_dir: Optional[str],
) -> Tuple[Optional[str], Optional[str]]:
    """Resolve a member report inside the evidence directory; return (path, error)."""
    if not evidence_dir:
        return None, "evidence directory is unknown, so the report cannot be verified"
    base = os.path.realpath(evidence_dir)
    resolved = os.path.realpath(os.path.join(base, report_path))
    try:
        inside = os.path.commonpath([base, resolved]) == base
    except ValueError:
        inside = False
    if not inside:
        return None, f"report '{report_path}' is outside the evidence directory"
    if not os.path.isfile(resolved):
        return None, f"report '{report_path}' does not exist"
    return resolved, None


def _load_member_report(path: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Load one member report as a JSON object; return (report, error)."""
    try:
        with open(path, encoding="utf-8") as handle:
            report = json.load(handle)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return None, f"report cannot be read as JSON ({exc.__class__.__name__})"
    if not isinstance(report, dict):
        return None, "report is not a JSON object"
    return report, None


def _verify_report_content(
    member: str,
    attempt: Dict[str, Any],
    report: Dict[str, Any],
    expected: Tuple[str, str],
    seen_jobs: Dict[str, str],
) -> List[str]:
    """Check that a report was written by the producer for this member, build and commit."""
    clean_candidate, tested_sha = expected
    label = f"Member '{member}' report"
    findings: List[str] = []
    if str(report.get("producer") or "").strip() != RELEASE_EVIDENCE_PRODUCER:
        findings.append(f"{label} was not written by the {RELEASE_EVIDENCE_PRODUCER} producer")
    if str(report.get("member") or report.get("scenario") or "").strip() != member:
        findings.append(f"{label} records member/scenario "
                        f"'{report.get('member') or report.get('scenario') or 'missing'}'")
    report_candidate = str(report.get("candidate_build_id") or "").strip()
    if report_candidate != clean_candidate:
        findings.append(f"{label} is for candidate '{report_candidate or 'missing'}', "
                        f"expected '{clean_candidate}'")
    if str(report.get("tested_sha") or "").strip().lower() != tested_sha:
        findings.append(f"{label} tested SHA '{report.get('tested_sha') or 'missing'}' does not "
                        f"match '{tested_sha}'")
    row_status = str(attempt.get("status") or "").strip().lower()
    if str(report.get("status") or "").strip().lower() != row_status:
        findings.append(f"Member '{member}' row status '{row_status}' does not match report "
                        f"status '{report.get('status') or 'missing'}'")
    ci = report.get("ci") if isinstance(report.get("ci"), dict) else {}
    missing = [k for k in ("instance_url", "project_path", "pipeline_id", "job_id", "attempt")
               if not str(ci.get(k) or "").strip()]
    if missing:
        findings.append(f"{label} lacks CI run identity {missing}: not evidenced")
    else:
        job_key = f"{canonical_instance(ci['instance_url'])}#{ci['job_id']}"
        owner = seen_jobs.setdefault(job_key, member)
        if owner != member:
            findings.append(f"Member '{member}' reuses CI job {ci['job_id']} of member '{owner}'")
    return findings


def _verify_attempt_provenance(
    member: str,
    attempt: Dict[str, Any],
    context: Dict[str, Any],
) -> List[str]:
    """Verify that one suite row is backed by its own producer report confirmed in CI."""
    report_path = str(attempt.get("report_path") or "").strip()
    if not report_path:
        return [f"Member '{member}' entry has no report_path; a pipeline_id or job_url alone "
                "cannot be verified: not evidenced"]
    resolved, error = _resolve_report_path(report_path, context["evidence_dir"])
    if error:
        return [f"Member '{member}' {error}: not evidenced"]
    findings: List[str] = []
    owner = context["report_owners"].setdefault(resolved, member)
    if owner != member:
        findings.append(f"Member '{member}' reuses the report of member '{owner}' "
                        f"('{report_path}')")
    report, error = _load_member_report(resolved)
    if error:
        return findings + [f"Member '{member}' {error}: not evidenced"]
    content = _verify_report_content(member, attempt, report, context["expected"],
                                     context["seen_jobs"])
    findings.extend(content)
    verifier: Optional[GitLabEvidenceVerifier] = context["verifier"]
    if verifier is not None and not content:
        expect_success = str(attempt.get("status") or "").strip().lower() in PASSING_OUTCOMES
        findings.extend(verifier.verify_job(member, report["ci"], context["expected"][1],
                                            expect_success))
    return findings


def _evaluate_member_suite_attempts(
    member: str,
    attempts: List[Dict[str, Any]],
    clean_candidate: str,
) -> Tuple[bool, List[str]]:
    """Evaluate build and status consistency for one member's attempts."""
    findings: List[str] = []
    m_builds = {str(a.get("build_id", "")).strip() for a in attempts}
    m_statuses = {str(a.get("status", "")).strip().lower() for a in attempts}

    if len(m_builds) > 1:
        findings.append(f"Member '{member}' has conflicting build evidence: {sorted(m_builds)}")
    if clean_candidate and any(b != clean_candidate for b in m_builds):
        non_cands = sorted(b for b in m_builds if b != clean_candidate)
        findings.append(
            f"Member '{member}' evaluated on non-candidate build(s): "
            f"{non_cands} (expected '{clean_candidate}')"
        )
    has_failure = any(s not in PASSING_OUTCOMES for s in m_statuses)
    has_pass = any(s in PASSING_OUTCOMES for s in m_statuses)
    if has_failure and has_pass:
        findings.append(f"Member '{member}' has conflicting attempt statuses: {sorted(m_statuses)}")
        return False, findings
    if has_failure or not has_pass:
        for attempt in attempts:
            status = str(attempt.get("status", "")).strip().lower()
            if status not in PASSING_OUTCOMES:
                findings.append(
                    f"Member '{member}' failed on build '{attempt.get('build_id')}': "
                    f"status='{status}'"
                )
        return False, findings
    return True, findings


def _group_suite_attempts(
    results: Any,
) -> Tuple[Dict[str, List[Dict[str, Any]]], Set[str], List[str]]:
    """Group suite rows by member; return (attempts_by_member, build IDs, findings)."""
    findings: List[str] = []
    attempts_by_member: Dict[str, List[Dict[str, Any]]] = {}
    evaluated_builds: Set[str] = set()
    for entry in results if isinstance(results, list) else []:
        if not isinstance(entry, dict):
            findings.append(f"Malformed suite result entry: {entry}")
            continue
        member = str(entry.get("member", "")).strip()
        build_id = str(entry.get("build_id", "")).strip()
        if not build_id:
            findings.append(f"Member '{member}' has an empty or blank build_id")
        else:
            evaluated_builds.add(build_id)
        attempts_by_member.setdefault(member, []).append(entry)
    return attempts_by_member, evaluated_builds, findings


def _evaluate_members(
    attempts_by_member: Dict[str, List[Dict[str, Any]]],
    context: Dict[str, Any],
) -> Tuple[List[str], List[str]]:
    """Evaluate members in sorted order; return (members that passed with evidence, findings)."""
    members_passed: List[str] = []
    findings: List[str] = []
    for member, attempts in sorted(attempts_by_member.items()):
        m_passed, m_findings = _evaluate_member_suite_attempts(
            member, attempts, context["expected"][0]
        )
        for attempt in attempts:
            m_findings.extend(_verify_attempt_provenance(member, attempt, context))
        findings.extend(m_findings)
        if m_passed and not m_findings:
            members_passed.append(member)
    return members_passed, findings


def evaluate_release_suite(
    results: Any,
    candidate_build_id: str,
    evidence_dir: Optional[str] = None,
    tested_sha: str = "",
    verifier: Optional[GitLabEvidenceVerifier] = None,
) -> Tuple[bool, List[str]]:
    """Evaluate suite member results against the candidate build and commit (AC-013, V732).

    Every row must reference its own report (``report_path``, relative to ``evidence_dir``)
    written by ``RELEASE_EVIDENCE_PRODUCER`` with the same member, candidate build, tested SHA
    and status, plus the CI run identity (instance, project, pipeline, job, attempt). Each job
    is confirmed through ``verifier``; without a verifier the suite is not evidenced. Rows are
    evaluated in sorted member order, so the verdict does not depend on row order.
    """
    clean_candidate = str(candidate_build_id or "").strip()
    clean_sha = str(tested_sha or "").strip().lower()
    attempts_by_member, evaluated_builds, findings = _group_suite_attempts(results)
    if not clean_candidate:
        findings.insert(0, "Candidate build ID must be an explicit, non-blank string")
    if not is_git_sha(clean_sha):
        findings.insert(0, "Tested SHA must be the full 40-character commit SHA")
    if verifier is None:
        findings.insert(0, f"Suite evidence was not verified against its CI producer; "
                           f"{NOT_CONFIGURED}")

    members_passed, member_findings = _evaluate_members(attempts_by_member, {
        "expected": (clean_candidate, clean_sha), "evidence_dir": evidence_dir,
        "verifier": verifier, "report_owners": {}, "seen_jobs": {},
    })
    findings.extend(member_findings)

    if len(evaluated_builds) > 1:
        findings.append(
            f"Suite members passed across multiple builds ({sorted(evaluated_builds)}); "
            "rolling green across different builds is not accepted"
        )
    missing = [m for m in RELEASE_SUITE_MEMBERS if m not in members_passed]
    if missing:
        findings.append(f"Release qualification suite is missing required members: {missing}")

    accepted = (
        bool(clean_candidate) and len(evaluated_builds) == 1
        and clean_candidate in evaluated_builds and not missing and not findings
    )
    return accepted, findings


def check_fg_release_qualification_single_build(host) -> Dict[str, Any]:
    """TC-FVT-013 (V732): verify the release suite passed on one qualifying build (AC-013)."""
    summary = "Single-build release qualification suite evaluation"
    try:
        _ = host
        if not _release_gate_enforced():
            return _skip(summary, f"Not a release-gate run ({RELEASE_GATE_ENV} is not true)")
        candidate, tested_sha, findings = _expected_identity()
        res_path = os.getenv("OMNIA_RELEASE_SUITE_RESULTS", "").strip()
        if not res_path:
            findings.append("OMNIA_RELEASE_SUITE_RESULTS must name the suite results: "
                            "not evidenced")
        if findings:
            return runtime_result(False, summary, [("Evidence", "not evidenced")],
                                  "; ".join(findings))
        with open(res_path, encoding="utf-8") as results_file:
            results = json.load(results_file)
        accepted, findings = evaluate_release_suite(
            results, candidate, os.path.dirname(os.path.abspath(res_path)), tested_sha,
            gitlab_verifier_from_env(),
        )
        fields: List[Tuple[str, Any]] = [
            ("Candidate build ID", candidate),
            ("Tested SHA", tested_sha),
            ("Members required", len(RELEASE_SUITE_MEMBERS)),
            ("Accepted", accepted),
        ] + [("Finding", f) for f in findings]
        return runtime_result(accepted, summary, fields, "; ".join(findings))
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


# --------------------------------------------------------------------------------------------
# V733: dual-GitLab cadence evidence (pure rules mirror the pipeline evaluator)
# --------------------------------------------------------------------------------------------


def _outcome_map(raw: Any) -> Dict[str, str]:
    """Return a name -> lower-case outcome mapping, or an empty mapping for non-dict input."""
    if not isinstance(raw, dict):
        return {}
    return {str(k).strip(): str(v).strip().lower() for k, v in raw.items()}


def _summary_outcomes(prefix: str, summary: Dict[str, Any]) -> Tuple[Dict[str, str], List[str]]:
    """Return the per-test outcomes recorded by the validate job itself, plus findings."""
    findings: List[str] = []
    listed: Dict[str, str] = {}
    tests = summary.get("tests")
    if isinstance(tests, list):
        for item in tests:
            name = str(item.get("name") or "").strip() if isinstance(item, dict) else ""
            if not name:
                findings.append(f"{prefix} Validate summary contains a malformed test entry")
                continue
            status = str(item.get("status") or "").strip().lower()
            if listed.get(name, status) != status:
                findings.append(f"{prefix} Validate summary records test '{name}' twice "
                                "with different outcomes")
            listed[name] = status
        total = summary.get("total")
        if total is not None and str(total).strip() != str(len(tests)):
            findings.append(f"{prefix} Validate summary total '{total}' does not match the "
                            f"{len(tests)} recorded test outcome(s)")
    mapped = _outcome_map(summary.get("test_results"))
    for name in sorted(set(listed) & set(mapped)):
        if listed[name] != mapped[name]:
            findings.append(f"{prefix} Validate summary lists test '{name}' as '{listed[name]}' "
                            f"and as '{mapped[name]}'")
    return {**mapped, **listed}, findings


def _cadence_fg_outcomes(prefix: str, run: Dict[str, Any]) -> Tuple[Dict[str, str], List[str]]:
    """Return the job's FG outcomes; detached results may corroborate but never replace them."""
    summary = run.get("validate_summary") if isinstance(run.get("validate_summary"), dict) else {}
    outcomes, findings = _summary_outcomes(prefix, summary)
    detached = _outcome_map(run.get("fg_test_results"))
    if not outcomes:
        findings.append(f"{prefix} Validate summary records no per-test outcomes; detached "
                        "results cannot replace the job's own test outcomes")
        return {}, findings
    findings.extend(
        f"{prefix} FG test '{name}' outcome conflict between validate summary "
        f"('{outcomes.get(name) or 'absent'}') and detached results ('{detached[name]}')"
        for name in sorted(detached) if outcomes.get(name) != detached[name]
    )
    return outcomes, findings


def _summary_failed_count(run: Dict[str, Any]) -> int:
    """Return the validate summary failed count, treating malformed values as one failure."""
    summary = run.get("validate_summary") if isinstance(run.get("validate_summary"), dict) else {}
    try:
        return int(summary.get("failed", 0) or 0)
    except (TypeError, ValueError):
        return 1


def _verify_cadence_run_mode(mode_name: str, run: Any, expected: Tuple[str, str]) -> List[str]:
    """Verify state, identity, SHA, all stages and every required FG test for one mode."""
    prefix = f"[{mode_name.upper()}]"
    if not isinstance(run, dict) or not run:
        return [f"{prefix} run is missing from the cadence artifact: {mode_name}-mode run "
                "not evidenced"]
    clean_candidate, tested_sha = expected
    for flag in ("project_exists", "runner_registered", "runner_active"):
        if run.get(flag) is False:
            return [f"{prefix} {flag} is false: {mode_name}-mode run not evidenced"]
    findings: List[str] = [f"{prefix} run lacks {key} in cadence artifact"
                           for key in ("instance_url", "project_path", "pipeline_id")
                           if not str(run.get(key) or "").strip()]
    run_candidate = str(run.get("candidate_build_id") or "").strip()
    if run_candidate and run_candidate != clean_candidate:
        findings.append(f"{prefix} run candidate '{run_candidate}' does not match expected "
                        f"'{clean_candidate}'")
    if str(run.get("sha") or "").strip().lower() != tested_sha:
        findings.append(f"{prefix} run SHA '{run.get('sha') or 'missing'}' does not match the "
                        f"expected tested SHA '{tested_sha}'")

    return findings + _verify_run_results(prefix, run)


def _verify_run_results(prefix: str, run: Dict[str, Any]) -> List[str]:
    """Return findings for the cadence stages and the required FG test outcomes of one run."""
    stages = run.get("stages") if isinstance(run.get("stages"), dict) else {}
    findings = [
        f"{prefix} Cadence stage '{stage}' failed or missing: status='{status}'"
        for stage, status in ((st, str(stages.get(st, "")).strip().lower())
                              for st in CADENCE_STAGES)
        if status not in PASSING_OUTCOMES
    ]
    outcomes, conflicts = _cadence_fg_outcomes(prefix, run)
    findings.extend(conflicts)
    for test_name in REQUIRED_FG_TESTS:
        outcome = outcomes.get(test_name)
        if outcome is None:
            findings.append(f"{prefix} Required FG test '{test_name}' has no recorded outcome")
        elif outcome not in PASSING_OUTCOMES:
            findings.append(
                f"{prefix} Required FG test '{test_name}' did not pass: status='{outcome}'"
            )
    failed = _summary_failed_count(run)
    if failed > 0:
        findings.append(f"{prefix} Validate stage summary reports {failed} failed test(s)")
    return findings


def _same_instance(hosted: Dict[str, Any], external: Dict[str, Any]) -> bool:
    """Return True when both runs come from one GitLab instance (identity, then canonical URL)."""
    h_id = str(hosted.get("instance_identity") or "").strip().lower()
    e_id = str(external.get("instance_identity") or "").strip().lower()
    if h_id and e_id and h_id == e_id:
        return True
    h_url = canonical_instance(hosted.get("instance_url"))
    return bool(h_url) and h_url == canonical_instance(external.get("instance_url"))


def evaluate_cadence_artifact(artifact: Any, candidate_build_id: str,
                              tested_sha: str = "") -> List[str]:
    """Return the findings for a cadence evidence artifact (empty when it qualifies).

    Pure rules only (no network); ``check_fg_pipeline_evidence_dual_gitlab`` additionally
    confirms both pipelines through the configured GitLab instances.
    """
    if not isinstance(artifact, dict):
        return ["Cadence evidence artifact is not a JSON object"]
    findings: List[str] = []
    clean_candidate = str(candidate_build_id or "").strip()
    clean_sha = str(tested_sha or "").strip().lower()
    if not clean_candidate:
        findings.append("OMNIA_CANDIDATE_BUILD_ID must be provided and non-blank")
    if not is_git_sha(clean_sha):
        findings.append("Expected tested SHA must be a full 40-character commit SHA")
    art_candidate = str(artifact.get("candidate_build_id", "")).strip()
    if clean_candidate and art_candidate != clean_candidate:
        findings.append(f"Artifact candidate build ID '{art_candidate or 'missing'}' does not "
                        f"match expected '{clean_candidate}'")
    checkout = str(artifact.get("test_checkout") or "").strip().lower()
    if not is_git_sha(checkout):
        findings.append(f"Cadence artifact test checkout '{checkout or 'missing'}' is not a "
                        "commit SHA")
    elif checkout != clean_sha:
        findings.append(f"Cadence artifact test checkout '{checkout}' does not match expected "
                        f"'{clean_sha}'")

    hosted, external = artifact.get("hosted_run"), artifact.get("external_run")
    findings.extend(_verify_cadence_run_mode("hosted", hosted, (clean_candidate, clean_sha)))
    findings.extend(_verify_cadence_run_mode("external", external, (clean_candidate, clean_sha)))
    if isinstance(hosted, dict) and isinstance(external, dict) and _same_instance(hosted,
                                                                                    external):
        external_url = canonical_instance(external.get("instance_url"))
        findings.append(f"External GitLab instance '{external_url}' matches hosted instance; "
                        "external mode must be a distinct GitLab instance")
    return findings


def _verify_cadence_with_ci(artifact: Dict[str, Any], tested_sha: str,
                            verifier: Optional[GitLabEvidenceVerifier]) -> List[str]:
    """Confirm both runs against the configured GitLab instances."""
    if verifier is None:
        return [NOT_CONFIGURED]
    if verifier.instance("hosted") == verifier.instance("external"):
        return ["Configured hosted and external GitLab instances are the same instance"]
    findings: List[str] = []
    for mode in ("hosted", "external"):
        run = artifact.get(f"{mode}_run")
        if not isinstance(run, dict):
            continue
        if canonical_instance(run.get("instance_url")) != verifier.instance(mode):
            findings.append(f"[{mode.upper()}] run instance '{run.get('instance_url')}' is not the "
                            f"configured {mode} GitLab instance '{verifier.instance(mode)}'")
            continue
        findings.extend(verifier.verify_pipeline(mode, run.get("project_path"),
                                                 run.get("pipeline_id"), tested_sha))
    return findings


def check_fg_pipeline_evidence_dual_gitlab(host) -> Dict[str, Any]:
    """TC-FVT-020 (V733): verify cadence evidence on dual GitLab modes (AC-025)."""
    summary = "Pipeline-level cadence evidence on dual GitLab modes"
    try:
        _ = host
        if not _release_gate_enforced():
            return _skip(summary, f"Not a release-gate run ({RELEASE_GATE_ENV} is not true)")
        candidate, tested_sha, findings = _expected_identity()
        evidence_path = os.getenv("OMNIA_CADENCE_EVIDENCE_PATH", "").strip()
        if not evidence_path or not os.path.isfile(evidence_path):
            findings.append("Release gate requires evaluated cadence evidence artifact "
                            "(OMNIA_CADENCE_EVIDENCE_PATH): not evidenced")
        if findings:
            return runtime_result(False, summary, [("Evidence", "not evidenced")],
                                  "; ".join(findings))

        with open(evidence_path, encoding="utf-8") as handle:
            artifact = json.load(handle)
        findings = evaluate_cadence_artifact(artifact, candidate, tested_sha)
        if not findings:
            findings = _verify_cadence_with_ci(artifact, tested_sha, gitlab_verifier_from_env())

        runs = artifact if isinstance(artifact, dict) else {}
        hosted = runs.get("hosted_run") if isinstance(runs.get("hosted_run"), dict) else {}
        external = runs.get("external_run") if isinstance(runs.get("external_run"), dict) else {}
        fields = [
            ("Candidate build ID", candidate),
            ("Tested SHA", tested_sha),
            ("Hosted instance URL", hosted.get("instance_url") or "missing"),
            ("External instance URL", external.get("instance_url") or "missing"),
            ("Hosted pipeline ID", hosted.get("pipeline_id") or "missing"),
            ("External pipeline ID", external.get("pipeline_id") or "missing"),
        ] + [("Finding", f) for f in findings]
        return runtime_result(not findings, summary, fields, "; ".join(findings))
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)
