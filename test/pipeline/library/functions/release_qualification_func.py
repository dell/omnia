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

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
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


def _verify_run_identities(
    hosted: GitLabModeRunEvidence,
    external: GitLabModeRunEvidence,
) -> List[str]:
    """Validate independent run identification for hosted and external modes."""
    findings: List[str] = []
    hosted_pid = str(hosted.pipeline_id or "").strip()
    external_pid = str(external.pipeline_id or "").strip()

    if not hosted_pid:
        findings.append("[HOSTED] Pipeline identifier (pipeline_id) is missing or blank")
    if not external_pid:
        findings.append("[EXTERNAL] Pipeline identifier (pipeline_id) is missing or blank")

    hosted_id = (hosted.instance_url.strip(), hosted.project_path.strip(), hosted_pid)
    external_id = (external.instance_url.strip(), external.project_path.strip(), external_pid)

    if hosted_pid and external_pid and hosted_id == external_id:
        findings.append(
            "Hosted and external runs must be independently identified; "
            "identical run evidence supplied for both modes"
        )
    return findings


def _verify_mode_stages(evidence: GitLabModeRunEvidence) -> List[str]:
    """Verify all cadence workflow stages and FG test outcomes for a mode."""
    findings: List[str] = []
    mode_prefix = f"[{evidence.mode.upper()}]"

    for stage_name in CADENCE_STAGES:
        stage_status = evidence.stages.get(stage_name, "").lower()
        if stage_status not in ("passed", "success"):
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
    else:
        test_results = dict(evidence.fg_test_results)
        if not test_results and isinstance(evidence.validate_summary.get("test_results"), dict):
            test_results = evidence.validate_summary["test_results"]
        for test_name in evidence.fg_tests:
            default_status = (
                "passed" if evidence.validate_summary.get("failed", 0) == 0 else "unknown"
            )
            outcome = str(test_results.get(test_name, default_status)).strip().lower()
            if outcome not in ("passed", "success"):
                findings.append(
                    f"{mode_prefix} Flexible group test '{test_name}' did not pass: "
                    f"status='{outcome}'"
                )

    if evidence.validate_summary.get("failed", 0) > 0:
        findings.append(
            f"{mode_prefix} Validate stage summary reports "
            f"{evidence.validate_summary['failed']} failed test(s)"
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

    h_res = dict(hosted.fg_test_results)
    if not h_res and isinstance(hosted.validate_summary.get("test_results"), dict):
        h_res = hosted.validate_summary["test_results"]
    e_res = dict(external.fg_test_results)
    if not e_res and isinstance(external.validate_summary.get("test_results"), dict):
        e_res = external.validate_summary["test_results"]

    for test_name in sorted(hosted_fg_set & external_fg_set):
        h_def = "passed" if hosted.validate_summary.get("failed", 0) == 0 else "unknown"
        e_def = "passed" if external.validate_summary.get("failed", 0) == 0 else "unknown"
        h_out = str(h_res.get(test_name, h_def)).strip().lower()
        e_out = str(e_res.get(test_name, e_def)).strip().lower()
        if h_out != e_out:
            findings.append(
                f"FG test '{test_name}' outcome mismatch: hosted='{h_out}', external='{e_out}'"
            )
    return findings


def evaluate_dual_gitlab_cadence_evidence(
    hosted_evidence: GitLabModeRunEvidence,
    external_evidence: Optional[GitLabModeRunEvidence],
) -> Tuple[bool, List[str], Dict[str, Any]]:
    """Verify cadence pipeline evidence across hosted and external GitLab modes (TC-FVT-020).

    Args:
        hosted_evidence: Evidence from hosted GitLab cadence run.
        external_evidence: Evidence from external GitLab cadence run.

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

    findings.extend(_verify_run_identities(hosted_evidence, external_evidence))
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


def _parse_destination(call: Dict[str, Any]) -> Tuple[Optional[str], Optional[int], str]:
    """Extract (host, port, path) from call record."""
    url = str(call.get("url") or "").strip()
    if url:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower().strip()
        port = parsed.port
        if port is None:
            if parsed.scheme == "https":
                port = 443
            elif parsed.scheme == "http":
                port = 80
        return host if host else None, port, parsed.path.lower()

    raw_host = str(call.get("host") or "").strip()
    if not raw_host:
        return None, None, ""

    port_val = call.get("port")
    port = int(port_val) if port_val is not None and str(port_val).isdigit() else None

    if ":" in raw_host and not raw_host.startswith("["):
        h_part, p_part = raw_host.rsplit(":", 1)
        if p_part.isdigit():
            return h_part.lower().strip(), int(p_part), ""

    return raw_host.lower().strip(), port, ""


def _parse_allowed_endpoint(endpoint: str) -> Tuple[str, Optional[int]]:
    """Parse configured allowed endpoint string into (host, port)."""
    ep = str(endpoint or "").strip()
    if "://" in ep:
        p = urlsplit(ep)
        h = (p.hostname or "").lower().strip()
        port = p.port
        if port is None:
            if p.scheme == "https":
                port = 443
            elif p.scheme == "http":
                port = 80
        return h, port
    if ":" in ep and not ep.startswith("["):
        h, p = ep.rsplit(":", 1)
        if p.isdigit():
            return h.lower().strip(), int(p)
    return ep.lower().strip(), None


def verify_airgap_network_trace(
    network_calls: Optional[Sequence[Dict[str, Any]]],
    configured_endpoints: Sequence[str],
) -> Tuple[bool, List[str]]:
    """Verify air-gapped operation has zero unconfigured network calls (TC-NFT-012, NFR-5).

    Args:
        network_calls: Observed network calls with destination keys ('host', 'port', 'url').
        configured_endpoints: Explicitly configured allowed endpoints/hosts.

    Returns:
        Tuple of (is_airgap_compliant, findings).
    """
    findings: List[str] = []

    if network_calls is None:
        findings.append("Network capture is missing; air-gap compliance cannot be verified")
        return False, findings

    if len(network_calls) == 0:
        return True, []

    allowed_parsed = [
        _parse_allowed_endpoint(ep)
        for ep in configured_endpoints
        if ep and str(ep).strip()
    ]

    for call in network_calls:
        if not isinstance(call, dict):
            findings.append(f"Invalid call record: expected dict, got {type(call).__name__}")
            continue

        dest_host, dest_port, dest_path = _parse_destination(call)

        if not dest_host:
            findings.append(f"Invalid call record with missing destination: {call}")
            continue

        if "pulp" in dest_host or "/pulp/" in dest_path or dest_port == 24817:
            findings.append(
                f"Air-gap breach: unexpected network call to Pulp endpoint '{dest_host}'"
            )
            continue

        matched = False
        for allowed_host, allowed_port in allowed_parsed:
            if dest_host == allowed_host:
                if allowed_port is None or dest_port == allowed_port:
                    matched = True
                    break

        if not matched:
            dest_repr = f"{dest_host}:{dest_port}" if dest_port else dest_host
            findings.append(
                f"Air-gap breach: unconfigured external network call to '{dest_repr}'"
            )

    is_compliant = len(findings) == 0
    return is_compliant, findings
