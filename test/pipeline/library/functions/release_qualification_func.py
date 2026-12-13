# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-INPUT-001.3, CG-INPUT-001.5, CG-CONFIG-001.5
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

CADENCE_STAGES: Tuple[str, ...] = (
    "initialize",
    "prepare_base",
    "build",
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
    pipeline_id: Optional[str] = None
    stages: Dict[str, str] = field(default_factory=dict)
    validate_summary: Dict[str, Any] = field(default_factory=dict)
    fg_tests_present: bool = False
    fg_tests: List[str] = field(default_factory=list)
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
    generated_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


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

    # Safe failure path: external GitLab project or runner missing
    if external_evidence is None or not external_evidence.project_exists:
        findings.append(
            "External GitLab project does not exist; external-mode run is not evidenced"
        )
        return False, findings, {"status": "incomplete", "external_evidenced": False}

    if not external_evidence.runner_registered or not external_evidence.runner_active:
        findings.append(
            "External GitLab runner is not registered or active; "
            "external-mode run is not evidenced"
        )
        return False, findings, {"status": "incomplete", "external_evidenced": False}

    # Verify stage passage from initialize to summary for both modes
    for evidence in (hosted_evidence, external_evidence):
        mode_prefix = f"[{evidence.mode.upper()}]"
        for stage_name in CADENCE_STAGES:
            stage_status = evidence.stages.get(stage_name, "").lower()
            if stage_status not in ("passed", "success"):
                findings.append(
                    f"{mode_prefix} Stage '{stage_name}' failed or missing: status='{stage_status}'"
                )

        if not evidence.validate_summary:
            findings.append(f"{mode_prefix} Validate stage summary is missing or empty")

        if not evidence.fg_tests_present or not evidence.fg_tests:
            findings.append(
                f"{mode_prefix} Flexible group tests are missing from validate stage summary"
            )

    # Parity check: FG tests appear in both summaries
    if hosted_evidence.fg_tests and external_evidence.fg_tests:
        hosted_fg_set = set(hosted_evidence.fg_tests)
        external_fg_set = set(external_evidence.fg_tests)
        if hosted_fg_set != external_fg_set:
            diff = hosted_fg_set.symmetric_difference(external_fg_set)
            findings.append(
                f"FG tests mismatch between hosted and external validate summaries: {sorted(diff)}"
            )

    is_valid = len(findings) == 0
    summary = {
        "status": "passed" if is_valid else "failed",
        "external_evidenced": True,
        "hosted_pipeline_id": hosted_evidence.pipeline_id,
        "external_pipeline_id": external_evidence.pipeline_id,
        "hosted_fg_tests": hosted_evidence.fg_tests,
        "external_fg_tests": external_evidence.fg_tests,
    }
    return is_valid, findings, summary


def evaluate_single_build_release_qualification(
    results: Sequence[SuiteMemberResult],
    required_members: Sequence[str] = MINIMUM_RELEASE_SUITE_MEMBERS,
) -> SingleBuildQualificationReport:
    """Evaluate release suite members ensuring all pass on a single qualifying build (TC-FVT-013).

    Args:
        results: Sequence of SuiteMemberResult entries.
        required_members: Sequence of required member test names.

    Returns:
        SingleBuildQualificationReport instance.
    """
    findings: List[str] = []
    build_ids: Set[str] = {r.build_id for r in results if r.build_id}
    evaluated_builds = sorted(build_ids)

    passed_by_member: Dict[str, str] = {}
    failed_members: List[str] = []

    for r in results:
        if r.status.lower() in ("passed", "success"):
            passed_by_member[r.member_name] = r.build_id
        else:
            failed_members.append(r.member_name)
            findings.append(
                f"Member '{r.member_name}' failed on build '{r.build_id}': status='{r.status}'"
            )

    missing_members = [m for m in required_members if m not in passed_by_member]
    if missing_members:
        findings.append(
            f"Release qualification suite is missing required members: {missing_members}"
        )

    # FR-6.3 & AC-013: Rejects split builds (e.g. two passed on A, rest on B)
    passed_builds = set(passed_by_member.values())
    if len(passed_builds) > 1:
        findings.append(
            f"Suite members passed across multiple builds ({sorted(passed_builds)}); "
            "rolling green across different builds is not accepted"
        )
        return SingleBuildQualificationReport(
            accepted=False,
            qualifying_build_id=None,
            evaluated_builds=evaluated_builds,
            members_passed=sorted(passed_by_member.keys()),
            members_failed=failed_members,
            members_missing=missing_members,
            findings=findings,
        )

    qualifying_build = next(iter(passed_builds)) if passed_builds else None
    accepted = len(missing_members) == 0 and len(failed_members) == 0 and len(passed_builds) == 1

    return SingleBuildQualificationReport(
        accepted=accepted,
        qualifying_build_id=qualifying_build if accepted else None,
        evaluated_builds=evaluated_builds,
        members_passed=sorted(passed_by_member.keys()),
        members_failed=failed_members,
        members_missing=missing_members,
        findings=findings,
    )


def verify_airgap_network_trace(
    network_calls: Sequence[Dict[str, Any]],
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
    allowed_set = {ep.lower().strip() for ep in configured_endpoints if ep.strip()}

    for call in network_calls:
        dest_host = str(call.get("host") or call.get("url") or "").lower().strip()
        # Disallow any unconfigured or Pulp references in non-Pulp/airgap mode
        if "pulp" in dest_host:
            findings.append(
                f"Air-gap breach: unexpected network call to Pulp endpoint '{dest_host}'"
            )
        elif dest_host and not any(allowed in dest_host for allowed in allowed_set):
            findings.append(
                f"Air-gap breach: unconfigured external network call to '{dest_host}'"
            )

    is_compliant = len(findings) == 0
    return is_compliant, findings
