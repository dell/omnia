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

# pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-instance-attributes

"""Release qualification suite aggregator and pipeline evidence verification (ER-MAIN-003).

Covers:
- FR-6.3: Minimum release suite execution and aggregation on a single qualifying build (AC-013).
- FR-10.3: Pipeline-level evidence on hosted and external GitLab modes (AC-025).
- TC-FVT-013: Minimum release suite on one build succeeds; rejects split builds.
- TC-FVT-020: Pipeline-level evidence on both GitLab modes.
- TC-NFT-012: Air-gapped and non-Pulp operation with zero unconfigured network calls.
"""

from __future__ import annotations

import ipaddress
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple
from urllib.parse import urlsplit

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

MINIMUM_RELEASE_SUITE_MEMBERS: Tuple[str, ...] = (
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

TRACE_REQUIRED_PHASES: Tuple[str, ...] = ("build", "deploy", "validate")

DEFAULT_PULP_PORTS: Tuple[int, ...] = (2225, 24817)

PASSING_OUTCOMES: Tuple[str, ...] = ("passed", "success")


@dataclass
class GitLabModeRunEvidence:
    """Artifacts and execution evidence for a BuildStream cadence pipeline run."""

    mode: str
    project_exists: bool
    runner_registered: bool
    runner_active: bool
    instance_url: str = ""
    project_path: str = ""
    pipeline_id: Optional[str] = None
    candidate_build_id: str = ""
    tested_sha: str = ""
    instance_identity: str = ""
    stages: Dict[str, str] = field(default_factory=dict)
    validate_summary: Dict[str, Any] = field(default_factory=dict)
    fg_tests_present: bool = False
    fg_tests: List[str] = field(default_factory=list)
    fg_test_results: Dict[str, str] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)


@dataclass
class SuiteMemberResult:
    """Outcome for a single member of the release qualification suite."""

    member_name: str
    build_id: str
    status: str
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SingleBuildQualificationReport:
    """Consolidated report for single-build release qualification."""

    accepted: bool
    qualifying_build_id: Optional[str]
    evaluated_builds: List[str]
    members_passed: List[str]
    members_failed: List[str]
    members_missing: List[str]
    findings: List[str]
    attempts: Dict[str, List[SuiteMemberResult]] = field(default_factory=dict)
    generated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


@dataclass(frozen=True)
class ImmutableCadenceEvidenceArtifact:
    """Structured immutable evidence artifact binding release candidate runs and trace coverage."""

    candidate_build_id: str
    test_checkout: str
    hosted_run: Dict[str, Any]
    external_run: Dict[str, Any]
    suite_members: Dict[str, Any] = field(default_factory=dict)
    trace_coverage: Dict[str, Any] = field(default_factory=dict)
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    def to_json(self) -> str:
        """Serialize evidence artifact to JSON string."""
        return json.dumps(asdict(self), indent=2, sort_keys=True)

    @classmethod
    def from_json(cls, data: str) -> ImmutableCadenceEvidenceArtifact:
        """Deserialize evidence artifact from JSON string."""
        parsed = json.loads(data)
        return cls(
            candidate_build_id=str(parsed.get("candidate_build_id", "")),
            test_checkout=str(parsed.get("test_checkout", "")),
            hosted_run=dict(parsed.get("hosted_run", {})),
            external_run=dict(parsed.get("external_run", {})),
            suite_members=dict(parsed.get("suite_members", {})),
            trace_coverage=dict(parsed.get("trace_coverage", {})),
            created_at=str(parsed.get("created_at", "")),
        )


GIT_SHA_PATTERN = re.compile(r"^[0-9a-f]{40}$")


def is_git_sha(value: Any) -> bool:
    """Return True for a full 40-character hexadecimal Git commit SHA."""
    return bool(GIT_SHA_PATTERN.match(str(value or "").strip().lower()))


def canonical_instance(url: Any) -> str:
    """Return a GitLab instance identity independent of URL spelling.

    Whitespace, case, a trailing slash or path, and the scheme's default port do not create
    a different instance: `` https://gitlab.example `` and ``https://gitlab.example:443/``
    are the same instance. Returns an empty string for an unusable URL.
    """
    text = str(url or "").strip()
    if not text:
        return ""
    try:
        parts = urlsplit(text if "://" in text else f"https://{text}")
        host = (parts.hostname or "").strip().lower().rstrip(".")
        port = parts.port
    except ValueError:
        return ""
    if not host:
        return ""
    scheme = (parts.scheme or "https").lower()
    if port is None or port == {"https": 443, "http": 80}.get(scheme):
        return f"{scheme}://{_normalize_host(host)}"
    return f"{scheme}://{_normalize_host(host)}:{port}"


def _same_instance(first: GitLabModeRunEvidence, second: GitLabModeRunEvidence) -> bool:
    """Return True when two runs come from the same GitLab instance.

    A producer-recorded ``instance_identity`` (for example the instance UUID read from the
    GitLab API) is authoritative when both runs carry it; otherwise the canonical URL is used.
    """
    first_id = first.instance_identity.strip().lower()
    second_id = second.instance_identity.strip().lower()
    if first_id and second_id and first_id == second_id:
        return True
    first_url, second_url = canonical_instance(first.instance_url), canonical_instance(
        second.instance_url
    )
    return bool(first_url) and first_url == second_url


def _verify_run_identities(
    hosted: GitLabModeRunEvidence,
    external: GitLabModeRunEvidence,
    expected_candidate: str = "",
) -> List[str]:
    """Validate independent run identification for hosted and external modes."""
    findings: List[str] = []
    h_inst = canonical_instance(hosted.instance_url)
    e_inst = canonical_instance(external.instance_url)
    h_proj = hosted.project_path.strip().lower()
    e_proj = external.project_path.strip().lower()
    h_pid = str(hosted.pipeline_id or "").strip()
    e_pid = str(external.pipeline_id or "").strip()

    if not h_inst or not h_proj or not h_pid:
        findings.append(
            "[HOSTED] Incomplete run identity: instance, project, and pipeline_id are required"
        )
    if not e_inst or not e_proj or not e_pid:
        findings.append(
            "[EXTERNAL] Incomplete run identity: instance, project, and pipeline_id are required"
        )

    if _same_instance(hosted, external):
        findings.append(
            f"External GitLab instance '{e_inst or external.instance_identity}' matches hosted "
            "instance; external mode requires a distinct GitLab instance"
        )

    if (h_inst, h_proj, h_pid) == (e_inst, e_proj, e_pid):
        findings.append(
            "Hosted and external runs must be independently identified; "
            "identical run evidence supplied for both modes"
        )

    clean_cand = expected_candidate.strip()
    if not clean_cand:
        findings.append(
            "Expected candidate build ID must be provided and non-blank to bind runs"
        )
    else:
        if hosted.candidate_build_id.strip() != clean_cand:
            findings.append(
                f"[HOSTED] Artifact candidate '{hosted.candidate_build_id}' "
                f"does not match expected '{clean_cand}'"
            )
        if external.candidate_build_id.strip() != clean_cand:
            findings.append(
                f"[EXTERNAL] Artifact candidate '{external.candidate_build_id}' "
                f"does not match expected '{clean_cand}'"
            )
    if hosted.candidate_build_id.strip() and external.candidate_build_id.strip():
        if hosted.candidate_build_id.strip() != external.candidate_build_id.strip():
            findings.append(
                f"Candidate build ID mismatch between modes: "
                f"hosted='{hosted.candidate_build_id.strip()}', "
                f"external='{external.candidate_build_id.strip()}'"
            )
    return findings


def _normalize_outcomes(raw: Any) -> Dict[str, str]:
    """Return a name -> lower-case outcome mapping, or an empty mapping for non-dict input."""
    if not isinstance(raw, dict):
        return {}
    return {str(k).strip(): str(v).strip().lower() for k, v in raw.items()}


def _summary_outcomes(prefix: str, summary: Dict[str, Any]) -> Tuple[Dict[str, str], List[str]]:
    """Return the per-test outcomes recorded by the validate job itself, plus findings.

    Accepts the BuildStream validate summary form (``tests: [{"name", "status"}]``, as printed by
    the cadence pipeline) and the ``test_results`` mapping form; when both are present they must
    agree. With the list form, ``total`` must equal the number of recorded outcomes.
    """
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
            findings.append(
                f"{prefix} Validate summary total '{total}' does not match the "
                f"{len(tests)} recorded test outcome(s)"
            )
    mapped = _normalize_outcomes(summary.get("test_results"))
    for name in sorted(set(listed) & set(mapped)):
        if listed[name] != mapped[name]:
            findings.append(f"{prefix} Validate summary lists test '{name}' as '{listed[name]}' "
                            f"and as '{mapped[name]}'")
    return {**mapped, **listed}, findings


def _resolve_fg_test_results(
    evidence: GitLabModeRunEvidence,
) -> Tuple[Dict[str, str], List[str]]:
    """Return the job's per-test FG outcomes and findings.

    The validate job's own summary is the only source of outcomes. The detached
    ``fg_test_results`` mapping may corroborate it but never replaces it: a summary without
    per-test outcomes yields no outcomes at all, and any detached entry that disagrees with,
    or is missing from, the summary is a conflict.
    """
    mode_prefix = f"[{evidence.mode.upper()}]"
    summary_results, findings = _summary_outcomes(mode_prefix, evidence.validate_summary)
    detached_results = _normalize_outcomes(evidence.fg_test_results)
    if not summary_results:
        findings.append(
            f"{mode_prefix} Validate summary records no per-test outcomes; detached results "
            "cannot replace the job's own test outcomes"
        )
        return {}, findings
    for name in sorted(detached_results):
        if summary_results.get(name) != detached_results[name]:
            findings.append(
                f"{mode_prefix} FG test '{name}' outcome conflict between validate summary "
                f"('{summary_results.get(name) or 'absent'}') and detached results "
                f"('{detached_results[name]}')"
            )
    return summary_results, findings


def _summary_failed_count(summary: Dict[str, Any]) -> int:
    """Return the validate summary failed count, treating malformed values as one failure."""
    raw = summary.get("failed", 0)
    try:
        return int(raw or 0)
    except (TypeError, ValueError):
        return 1


def _verify_mode_stages(evidence: GitLabModeRunEvidence) -> List[str]:
    """Verify all cadence workflow stages and explicit FG test outcomes for a mode."""
    findings: List[str] = []
    mode_prefix = f"[{evidence.mode.upper()}]"

    for stage_name in CADENCE_STAGES:
        stage_status = str(evidence.stages.get(stage_name, "")).strip().lower()
        if stage_status not in PASSING_OUTCOMES:
            findings.append(
                f"{mode_prefix} Stage '{stage_name}' failed or missing: status='{stage_status}'"
            )

    if not evidence.validate_summary:
        findings.append(f"{mode_prefix} Validate stage summary is missing or empty")
        return findings

    if not evidence.fg_tests_present or not evidence.fg_tests:
        findings.append(
            f"{mode_prefix} Flexible group tests are missing from validate stage summary"
        )
        return findings

    test_results, conflict_findings = _resolve_fg_test_results(evidence)
    findings.extend(conflict_findings)
    for required_test in REQUIRED_FG_TESTS:
        if required_test not in test_results:
            findings.append(
                f"{mode_prefix} Required FG test '{required_test}' has no recorded outcome"
            )
            continue
        outcome = test_results[required_test]
        if outcome not in PASSING_OUTCOMES:
            findings.append(
                f"{mode_prefix} Required FG test '{required_test}' did not pass: status='{outcome}'"
            )

    failed_count = _summary_failed_count(evidence.validate_summary)
    if failed_count > 0:
        findings.append(
            f"{mode_prefix} Validate stage summary reports {failed_count} failed test(s)"
        )
    return findings


def _verify_fg_test_parity(
    hosted: GitLabModeRunEvidence,
    external: GitLabModeRunEvidence,
) -> List[str]:
    """Verify flexible group test name and outcome parity between modes."""
    findings: List[str] = []
    if not (hosted.fg_tests and external.fg_tests):
        return findings

    hosted_fg_set = set(hosted.fg_tests)
    external_fg_set = set(external.fg_tests)
    if hosted_fg_set != external_fg_set:
        diff = hosted_fg_set.symmetric_difference(external_fg_set)
        findings.append(
            f"FG tests mismatch between hosted and external validate summaries: {sorted(diff)}"
        )

    h_res, _ = _resolve_fg_test_results(hosted)
    e_res, _ = _resolve_fg_test_results(external)

    for test_name in sorted(hosted_fg_set & external_fg_set):
        h_out = h_res.get(test_name, "unknown")
        e_out = e_res.get(test_name, "unknown")
        if h_out != e_out:
            findings.append(
                f"FG test '{test_name}' outcome mismatch: hosted='{h_out}', external='{e_out}'"
            )
    return findings


def evaluate_dual_gitlab_cadence_evidence(
    hosted_evidence: GitLabModeRunEvidence,
    external_evidence: Optional[GitLabModeRunEvidence],
    expected_candidate_build_id: str = "",
) -> Tuple[bool, List[str], Dict[str, Any]]:
    """Verify cadence pipeline evidence across hosted and external GitLab modes (TC-FVT-020).

    Args:
        hosted_evidence: Evidence from hosted GitLab cadence run.
        external_evidence: Evidence from external GitLab cadence run.
        expected_candidate_build_id: Expected candidate build ID to bind runs.

    Returns:
        Tuple of (is_valid, findings, summary_dict).
    """
    findings: List[str] = []

    if external_evidence is None or not external_evidence.project_exists:
        findings.append(
            "External GitLab project does not exist; external-mode run is not evidenced"
        )
        return False, findings, {"status": "not_verified", "external_evidenced": False}

    if not external_evidence.runner_registered or not external_evidence.runner_active:
        findings.append(
            "External GitLab runner is not registered or active; "
            "external-mode run is not evidenced"
        )
        return False, findings, {"status": "not_verified", "external_evidenced": False}

    findings.extend(
        _verify_run_identities(hosted_evidence, external_evidence, expected_candidate_build_id)
    )
    findings.extend(_verify_mode_stages(hosted_evidence))
    findings.extend(_verify_mode_stages(external_evidence))
    findings.extend(_verify_fg_test_parity(hosted_evidence, external_evidence))

    external_pid = str(external_evidence.pipeline_id or "").strip()
    is_valid = len(findings) == 0
    external_evidenced = bool(
        external_evidence.project_exists
        and external_evidence.runner_registered
        and external_evidence.runner_active
        and external_pid
    )
    status = "passed" if is_valid else ("not_verified" if not external_evidenced else "failed")

    summary = {
        "status": status,
        "external_evidenced": external_evidenced,
        "hosted_pipeline_id": hosted_evidence.pipeline_id,
        "external_pipeline_id": external_evidence.pipeline_id,
        "hosted_fg_tests": hosted_evidence.fg_tests,
        "external_fg_tests": external_evidence.fg_tests,
    }
    return is_valid, findings, summary


def _evidence_from_artifact_run(
    mode: str,
    run: Any,
    artifact_candidate: str,
) -> GitLabModeRunEvidence:
    """Build GitLabModeRunEvidence for one mode from a cadence evidence artifact run record."""
    run = run if isinstance(run, dict) else {}
    pipeline_id = str(run.get("pipeline_id") or "").strip()
    has_run = bool(pipeline_id)
    summary = run.get("validate_summary") if isinstance(run.get("validate_summary"), dict) else {}
    detached = run.get("fg_test_results") if isinstance(run.get("fg_test_results"), dict) else {}
    test_names = sorted(
        set(_summary_outcomes("", summary)[0]) | set(_normalize_outcomes(detached))
    )
    stages = run.get("stages") if isinstance(run.get("stages"), dict) else {}
    return GitLabModeRunEvidence(
        mode=mode,
        project_exists=bool(run.get("project_exists", has_run)),
        runner_registered=bool(run.get("runner_registered", has_run)),
        runner_active=bool(run.get("runner_active", has_run)),
        instance_url=str(run.get("instance_url") or ""),
        project_path=str(run.get("project_path") or ""),
        pipeline_id=pipeline_id or None,
        candidate_build_id=str(run.get("candidate_build_id") or artifact_candidate),
        tested_sha=str(run.get("sha") or ""),
        instance_identity=str(run.get("instance_identity") or ""),
        stages=dict(stages),
        validate_summary=dict(summary),
        fg_tests_present=bool(test_names),
        fg_tests=test_names,
        fg_test_results=dict(detached),
    )


def _verify_tested_sha(
    artifact: ImmutableCadenceEvidenceArtifact,
    expected_tested_sha: str,
) -> List[str]:
    """Return findings unless the artifact and both runs record the expected tested SHA."""
    expected = str(expected_tested_sha or "").strip().lower()
    if not is_git_sha(expected):
        return ["Expected tested SHA must be a full 40-character commit SHA"]
    findings: List[str] = []
    checkout = str(artifact.test_checkout or "").strip().lower()
    if not is_git_sha(checkout):
        findings.append(
            f"Evidence artifact test checkout '{checkout or 'missing'}' is not a commit SHA"
        )
    elif checkout != expected:
        findings.append(
            f"Evidence artifact test checkout '{checkout}' does not match expected '{expected}'"
        )
    for mode, run in (("hosted", artifact.hosted_run), ("external", artifact.external_run)):
        run_sha = str((run or {}).get("sha") or "").strip().lower() if isinstance(run, dict) else ""
        if run_sha != expected:
            findings.append(
                f"[{mode.upper()}] Run SHA '{run_sha or 'missing'}' does not match the expected "
                f"tested SHA '{expected}'"
            )
    return findings


def evaluate_cadence_evidence_artifact(
    artifact: ImmutableCadenceEvidenceArtifact,
    expected_candidate_build_id: str,
    expected_tested_sha: str = "",
) -> Tuple[bool, List[str], Dict[str, Any]]:
    """Evaluate a cadence evidence artifact with the same rules as the dual-GitLab evaluator.

    The artifact must be bound to the expected candidate build, and its test checkout and both
    run records must carry the expected tested commit SHA; each run record is then evaluated by
    ``evaluate_dual_gitlab_cadence_evidence`` (full run identity, distinct instances, explicit
    project/runner state, all cadence stages, every required FG test from the job's own summary).

    Args:
        artifact: Cadence evidence artifact produced for one release candidate.
        expected_candidate_build_id: Candidate build ID the release gate is qualifying.
        expected_tested_sha: Full commit SHA the release candidate was tested at.

    Returns:
        Tuple of (is_valid, findings, summary_dict).
    """
    findings: List[str] = []
    clean_candidate = str(expected_candidate_build_id or "").strip()
    artifact_candidate = str(artifact.candidate_build_id or "").strip()
    if not clean_candidate:
        findings.append("Expected candidate build ID must be provided and non-blank to bind runs")
    elif artifact_candidate != clean_candidate:
        findings.append(
            f"Evidence artifact candidate '{artifact_candidate or 'missing'}' "
            f"does not match expected '{clean_candidate}'"
        )
    findings.extend(_verify_tested_sha(artifact, expected_tested_sha))

    hosted = _evidence_from_artifact_run("hosted", artifact.hosted_run, artifact_candidate)
    external = _evidence_from_artifact_run("external", artifact.external_run, artifact_candidate)
    _, run_findings, summary = evaluate_dual_gitlab_cadence_evidence(
        hosted, external, clean_candidate
    )
    findings.extend(run_findings)

    is_valid = not findings
    status = summary.get("status", "failed")
    if not is_valid and status == "passed":
        status = "failed"
    summary["status"] = "passed" if is_valid else status
    summary["candidate_build_id"] = artifact_candidate
    return is_valid, findings, summary


def _evaluate_member_attempts(
    member_name: str,
    attempts: List[SuiteMemberResult],
    clean_candidate: str,
) -> Tuple[bool, List[str]]:
    """Evaluate member attempts deterministically across builds and retries."""
    findings: List[str] = []
    builds = {str(a.build_id or "").strip() for a in attempts}
    statuses = {str(a.status or "").strip().lower() for a in attempts}

    if len(builds) > 1:
        findings.append(
            f"Member '{member_name}' has conflicting build evidence across "
            f"multiple builds: {sorted(builds)}"
        )

    if clean_candidate and any(b != clean_candidate for b in builds):
        non_cand = sorted(b for b in builds if b != clean_candidate)
        findings.append(
            f"Member '{member_name}' evaluated on non-candidate build(s): "
            f"{non_cand} (expected '{clean_candidate}')"
        )

    has_failure = any(s not in ("passed", "success") for s in statuses)
    has_pass = any(s in ("passed", "success") for s in statuses)

    if has_failure and has_pass:
        findings.append(
            f"Member '{member_name}' has conflicting attempt statuses: {sorted(statuses)}"
        )
        return False, findings

    if has_failure or not has_pass:
        for a in attempts:
            if str(a.status or "").strip().lower() not in ("passed", "success"):
                findings.append(
                    f"Member '{member_name}' failed on build '{a.build_id}': status='{a.status}'"
                )
        return False, findings

    return True, findings


def _collect_build_ids_and_attempts(
    results: Sequence[SuiteMemberResult],
) -> Tuple[Dict[str, List[SuiteMemberResult]], List[str], List[str]]:
    """Group results by member and collect distinct build IDs."""
    attempts: Dict[str, List[SuiteMemberResult]] = {}
    all_build_ids: Set[str] = set()
    findings: List[str] = []

    for r in results:
        attempts.setdefault(r.member_name, []).append(r)
        bid = str(r.build_id or "").strip()
        if not bid:
            findings.append(f"Member '{r.member_name}' has an empty or blank build_id")
        else:
            all_build_ids.add(bid)

    return attempts, sorted(all_build_ids), findings


def evaluate_single_build_release_qualification(
    results: Sequence[SuiteMemberResult],
    candidate_build_id: Optional[str] = None,
    required_members: Sequence[str] = MINIMUM_RELEASE_SUITE_MEMBERS,
) -> SingleBuildQualificationReport:
    """Evaluate release suite members ensuring all pass on a single qualifying build (TC-FVT-013).

    Args:
        results: Sequence of SuiteMemberResult entries.
        candidate_build_id: Explicit candidate build ID to qualify.
        required_members: Sequence of required member test names.

    Returns:
        SingleBuildQualificationReport instance.
    """
    clean_candidate = str(candidate_build_id or "").strip()
    findings: List[str] = []
    if not clean_candidate:
        findings.append("Candidate build ID must be an explicit, non-blank string")

    attempts, evaluated_builds, id_findings = _collect_build_ids_and_attempts(results)
    findings.extend(id_findings)

    members_passed: List[str] = []
    members_failed: List[str] = []

    for member_name in sorted(attempts.keys()):
        passed, member_findings = _evaluate_member_attempts(
            member_name, attempts[member_name], clean_candidate
        )
        findings.extend(member_findings)
        if passed:
            members_passed.append(member_name)
        else:
            members_failed.append(member_name)

    if len(evaluated_builds) > 1:
        findings.append(
            f"Suite members passed across multiple builds ({evaluated_builds}); "
            "rolling green across different builds is not accepted"
        )

    missing = [m for m in required_members if m not in members_passed]
    if missing:
        findings.append(f"Release qualification suite is missing required members: {missing}")

    accepted = (
        bool(clean_candidate)
        and len(evaluated_builds) == 1
        and evaluated_builds[0] == clean_candidate
        and not missing
        and not members_failed
        and not findings
    )

    return SingleBuildQualificationReport(
        accepted=accepted,
        qualifying_build_id=clean_candidate if accepted else None,
        evaluated_builds=evaluated_builds,
        members_passed=sorted(members_passed),
        members_failed=sorted(set(members_failed)),
        members_missing=sorted(missing),
        findings=findings,
        attempts=attempts,
    )


def _normalize_host(raw_host: str) -> str:
    """Normalize hostname or IPv4/IPv6 address string."""
    clean = raw_host.strip().lower().strip("[]")
    try:
        ip = ipaddress.ip_address(clean)
        return ip.exploded.lower()
    except ValueError:
        return clean


def _parse_url_dest(url: str) -> Tuple[Optional[str], Optional[int], str, Optional[str]]:
    """Extract destination from URL string."""
    try:
        p = urlsplit(url)
    except ValueError as exc:
        return None, None, "", f"Malformed destination URL '{url}': {exc}"
    h = (p.hostname or "").lower().strip()
    try:
        port = p.port or (443 if p.scheme == "https" else (80 if p.scheme == "http" else None))
    except ValueError:
        return None, None, "", f"Malformed port in destination URL '{url}'"
    return _normalize_host(h) if h else None, port, p.path.lower(), None


def _parse_raw_host_dest(
    raw_host: str, port_val: Any
) -> Tuple[Optional[str], Optional[int], str, Optional[str]]:
    """Extract destination from host and port values."""
    port = None
    if port_val is not None:
        try:
            port = int(str(port_val).strip())
            if not 1 <= port <= 65535:
                return None, None, "", f"Invalid port range in destination: '{port_val}'"
        except (ValueError, TypeError):
            return None, None, "", f"Malformed port in destination: '{port_val}'"
    raw = raw_host.strip()
    if raw.startswith("[") and "]:" in raw:
        h_part, p_part = raw[1:].split("]:", 1)
        if p_part.isdigit():
            return _normalize_host(h_part), int(p_part), "", None
    elif raw.startswith("[") and raw.endswith("]"):
        return _normalize_host(raw[1:-1]), port, "", None
    elif ":" in raw and raw.count(":") == 1:
        h_part, p_part = raw.rsplit(":", 1)
        if p_part.isdigit():
            return _normalize_host(h_part), int(p_part), "", None
    return _normalize_host(raw), port, "", None


def _parse_destination(
    call: Dict[str, Any],
) -> Tuple[Optional[str], Optional[int], str, Optional[str]]:
    """Extract (normalized_host, port, path, error) from call record."""
    url = str(call.get("url") or "").strip()
    if url:
        return _parse_url_dest(url)
    raw_host = str(call.get("host") or "").strip()
    if not raw_host:
        return None, None, "", "Missing destination host and URL in call record"
    return _parse_raw_host_dest(raw_host, call.get("port"))


def _parse_allowed_endpoint(endpoint: str) -> Tuple[str, Optional[int]]:
    """Parse configured allowed endpoint string into (normalized_host, port)."""
    ep = str(endpoint or "").strip()
    if "://" in ep:
        p = urlsplit(ep)
        port = p.port or (443 if p.scheme == "https" else (80 if p.scheme == "http" else None))
        return _normalize_host(p.hostname or ""), port
    if ep.startswith("[") and "]:" in ep:
        h, p = ep[1:].split("]:", 1)
        if p.isdigit():
            return _normalize_host(h), int(p)
    elif ep.startswith("[") and ep.endswith("]"):
        return _normalize_host(ep[1:-1]), None
    elif ":" in ep and ep.count(":") == 1:
        h, p = ep.rsplit(":", 1)
        if p.isdigit():
            return _normalize_host(h), int(p)
    return _normalize_host(ep), None


def _verify_trace_coverage(
    trace_coverage: Optional[Mapping[str, Any]],
    expected_candidate_build_id: str,
) -> List[str]:
    """Return findings unless the capture spans every required phase of the expected candidate."""
    if not isinstance(trace_coverage, Mapping) or not trace_coverage:
        return [
            "Trace coverage is missing; the capture cannot be shown to span "
            f"{', '.join(TRACE_REQUIRED_PHASES)}"
        ]
    findings: List[str] = []
    missing = [phase for phase in TRACE_REQUIRED_PHASES if trace_coverage.get(phase) is not True]
    if missing:
        findings.append(f"Trace capture does not cover required phase(s): {missing}")
    clean_candidate = str(expected_candidate_build_id or "").strip()
    coverage_candidate = str(trace_coverage.get("candidate_build_id") or "").strip()
    if not clean_candidate:
        findings.append("Expected candidate build ID must be provided to bind the trace capture")
    elif coverage_candidate != clean_candidate:
        findings.append(
            f"Trace capture candidate '{coverage_candidate or 'missing'}' "
            f"does not match expected '{clean_candidate}'"
        )
    return findings


def _parse_endpoint_list(
    endpoints: Sequence[str],
    label: str,
) -> Tuple[List[Tuple[str, Optional[int]]], List[str]]:
    """Parse configured endpoints, reporting malformed entries instead of raising."""
    parsed: List[Tuple[str, Optional[int]]] = []
    findings: List[str] = []
    for endpoint in endpoints or ():
        if not endpoint or not str(endpoint).strip():
            continue
        try:
            parsed.append(_parse_allowed_endpoint(endpoint))
        except ValueError:
            findings.append(f"Malformed {label} endpoint '{endpoint}'")
    return parsed, findings


def _is_pulp_destination(
    host: str,
    port: Optional[int],
    path: str,
    pulp_parsed: Sequence[Tuple[str, Optional[int]]],
) -> bool:
    """Return True when a destination is a configured Pulp endpoint or a known Pulp pattern."""
    if "/pulp/" in path or port in DEFAULT_PULP_PORTS or host.endswith(".pulp.internal"):
        return True
    return any(host == h and (p is None or port == p) for h, p in pulp_parsed)


def _evaluate_trace_call(
    call: Any,
    allowed_parsed: Sequence[Tuple[str, Optional[int]]],
    pulp_parsed: Sequence[Tuple[str, Optional[int]]],
) -> Optional[str]:
    """Return the finding for one observed network call, or None when it is allowed."""
    if not isinstance(call, dict):
        return f"Invalid call record: expected dict, got {type(call).__name__}"

    dest_host, dest_port, dest_path, parse_err = _parse_destination(call)
    if parse_err:
        return f"Air-gap breach: {parse_err}"
    if not dest_host:
        return f"Invalid call record with missing destination: {call}"
    if _is_pulp_destination(dest_host, dest_port, dest_path, pulp_parsed):
        return f"Air-gap breach: unexpected network call to Pulp endpoint '{dest_host}'"
    if any(dest_host == h and (p is None or dest_port == p) for h, p in allowed_parsed):
        return None
    dest_repr = f"{dest_host}:{dest_port}" if dest_port else dest_host
    return f"Air-gap breach: unconfigured external network call to '{dest_repr}'"


def verify_airgap_network_trace(
    network_calls: Optional[Sequence[Dict[str, Any]]],
    configured_endpoints: Sequence[str],
    trace_coverage: Optional[Mapping[str, Any]] = None,
    expected_candidate_build_id: str = "",
    pulp_endpoints: Sequence[str] = (),
) -> Tuple[bool, List[str]]:
    """Verify air-gapped operation has zero unconfigured network calls (TC-NFT-012, NFR-5).

    A missing capture is not verified. A capture, empty or not, is only compliant when its
    coverage proves it spans build, deploy and validate for the expected candidate build.

    Args:
        network_calls: Observed network calls with destination keys ('host', 'port', 'url').
        configured_endpoints: Explicitly configured allowed endpoints/hosts.
        trace_coverage: Capture coverage, e.g. ``{"candidate_build_id": "b-1", "build": True,
            "deploy": True, "validate": True}``.
        expected_candidate_build_id: Candidate build the capture must belong to.
        pulp_endpoints: Configured Pulp endpoints (e.g. ``"<oim_admin_ip>:<pulp_port>"``);
            any call to them is a breach in non-Pulp mode.

    Returns:
        Tuple of (is_airgap_compliant, findings).
    """
    findings: List[str] = []

    if network_calls is None:
        findings.append("Network capture is missing; air-gap compliance cannot be verified")
        return False, findings

    findings.extend(_verify_trace_coverage(trace_coverage, expected_candidate_build_id))
    allowed_parsed, allowed_errors = _parse_endpoint_list(configured_endpoints, "configured")
    pulp_parsed, pulp_errors = _parse_endpoint_list(pulp_endpoints, "Pulp")
    findings.extend(allowed_errors + pulp_errors)

    for call in network_calls:
        finding = _evaluate_trace_call(call, allowed_parsed, pulp_parsed)
        if finding:
            findings.append(finding)

    is_compliant = len(findings) == 0
    return is_compliant, findings
