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

"""Integration matrix test harness and verification (ER-MAIN-003 FR-6.1, AC-011).

Covers:
- Automated integration matrix suite covering pure FG, mixed FG, and hybrid
  deployments across x86_64 and aarch64 architectures (FR-6.1, AC-011).
- Single-build evidence verification enforcing that results gathered across
  different builds are rejected (FR-6.1, FR-6.3).
- Safe handling of missing architecture environments (e.g. no aarch64 environment
  available), marking outcomes as 'not_evidenced' and release evidence incomplete.
- TC-UT-006: Integration harness contract unit tests.
- TC-FVT-011: Parametrized integration matrix deployment combinations.
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from ._pxeboot_helpers import (
    load_runtime_context,
    parse_fg_identity,
    ping_probe,
    runtime_exception,
    runtime_result,
)
from ._workload_helpers import optional_skip as _skip
from .fg_release_gate_func import RELEASE_GATE_ENV, _release_gate_enforced
from .fg_validation_func import (
    _check_node_packages,
    _check_node_services_and_ci_stages,
    _resolve_build_status,
    _resolve_catalog,
    _resolve_image_build_config,
    _resolve_package_groups,
    is_flexible_group_name,
    redact_secrets,
)

LOGGER = logging.getLogger(__name__)

DEPLOYMENT_COMBINATIONS = ("pure_fg", "mixed", "hybrid")
SUPPORTED_ARCHITECTURES = ("x86_64", "aarch64")
MATRIX_STAGES = (
    "build",
    "publish",
    "provision",
    "boot",
    "cloud_init",
    "validation",
    "results",
)

VERDICT_PASSED = "passed"
VERDICT_FAILED = "failed"
VERDICT_NOT_EVIDENCED = "not_evidenced"


@dataclass
class MatrixCombinationRun:
    """Represents one parametrized run cell in the integration matrix."""

    combination: str
    architecture: str
    build_id: str
    environment_available: bool = True
    verdict: str = VERDICT_NOT_EVIDENCED
    stages: Dict[str, str] = field(default_factory=dict)
    findings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize run entry with sanitized findings."""
        return {
            "combination": self.combination,
            "architecture": self.architecture,
            "build_id": self.build_id,
            "environment_available": self.environment_available,
            "verdict": self.verdict,
            "stages": dict(self.stages),
            "findings": [redact_secrets(f) for f in self.findings],
        }


@dataclass
class MatrixSuiteOutcome:
    """Aggregated outcome of the integration matrix suite evaluation."""

    candidate_build_id: str
    runs: List[MatrixCombinationRun] = field(default_factory=list)
    overall_status: str = "incomplete"
    evidence_complete: bool = False
    findings: List[str] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize suite outcome for reporting."""
        return {
            "candidate_build_id": self.candidate_build_id,
            "overall_status": self.overall_status,
            "evidence_complete": self.evidence_complete,
            "findings": [redact_secrets(f) for f in self.findings],
            "runs": [r.to_dict() for r in self.runs],
            "summary": dict(self.summary),
        }


def classify_deployment_combination(
    roles: Sequence[str],
    catalog_fg_names: Set[str],
    package_groups_fg_names: Optional[Set[str]] = None,
    functional_groups_source: Optional[str] = None,
) -> str:
    """Classify deployment combination into pure_fg, mixed, or hybrid."""
    if not roles:
        return "unknown"

    fg_roles = [r for r in roles if is_flexible_group_name(r)]
    non_fg_roles = [r for r in roles if not is_flexible_group_name(r)]

    if fg_roles and not non_fg_roles:
        return "pure_fg"

    if fg_roles and non_fg_roles:
        if functional_groups_source == "config":
            return "hybrid"

        all_in_catalog = all(r in catalog_fg_names for r in fg_roles)
        if all_in_catalog:
            return "mixed"

        pg_fgs = package_groups_fg_names or set()
        has_non_catalog_fg = any(
            r not in catalog_fg_names and r in pg_fgs for r in fg_roles
        )
        if has_non_catalog_fg:
            return "hybrid"

    return "predefined_only"


def evaluate_matrix_combination(
    combination: str,
    architecture: str,
    build_id: str,
    environment_available: bool = True,
    stage_outcomes: Optional[Dict[str, str]] = None,
) -> MatrixCombinationRun:
    """Evaluate a single matrix cell covering workflow stages."""
    if combination not in DEPLOYMENT_COMBINATIONS:
        raise ValueError(
            f"Invalid combination '{combination}', expected one of {DEPLOYMENT_COMBINATIONS}"
        )
    if architecture not in SUPPORTED_ARCHITECTURES:
        raise ValueError(
            f"Invalid architecture '{architecture}', expected one of {SUPPORTED_ARCHITECTURES}"
        )

    if not environment_available:
        findings = [
            f"No {architecture} environment is available; "
            f"{combination} on {architecture} is not evidenced"
        ]
        stages = {st: VERDICT_NOT_EVIDENCED for st in MATRIX_STAGES}
        return MatrixCombinationRun(
            combination=combination,
            architecture=architecture,
            build_id=build_id,
            environment_available=False,
            verdict=VERDICT_NOT_EVIDENCED,
            stages=stages,
            findings=findings,
        )

    stages = dict(stage_outcomes or {})
    for st in MATRIX_STAGES:
        stages.setdefault(st, VERDICT_NOT_EVIDENCED)

    failed_stages: List[Tuple[str, str]] = []
    unevidenced_stages: List[str] = []

    for st, res in stages.items():
        if res == VERDICT_PASSED:
            continue
        if res == VERDICT_NOT_EVIDENCED:
            unevidenced_stages.append(st)
        else:
            failed_stages.append((st, str(res or "empty")))

    findings: List[str] = []
    if failed_stages:
        verdict = VERDICT_FAILED
        findings = [f"Stage '{st}' {res}" for st, res in failed_stages]
    elif unevidenced_stages:
        verdict = VERDICT_NOT_EVIDENCED
        findings = [f"Stage '{st}' not evidenced" for st in unevidenced_stages]
    else:
        verdict = VERDICT_PASSED

    return MatrixCombinationRun(
        combination=combination,
        architecture=architecture,
        build_id=build_id,
        environment_available=True,
        verdict=verdict,
        stages=stages,
        findings=findings,
    )


def evaluate_integration_matrix_suite(
    runs: Sequence[MatrixCombinationRun],
    expected_build_id: Optional[str] = None,
) -> MatrixSuiteOutcome:
    """Aggregate matrix runs, enforcing single-build evidence and complete matrix coverage."""
    if not runs:
        return MatrixSuiteOutcome(
            candidate_build_id=expected_build_id or "unknown",
            runs=[],
            overall_status="incomplete",
            evidence_complete=False,
            findings=["No matrix runs provided for evaluation"],
        )

    build_ids: Set[str] = {r.build_id for r in runs if r.build_id}
    primary_build_id = expected_build_id or (runs[0].build_id if runs else "unknown")

    # Single-build evidence rule (FR-6.1, FR-6.3, AC-013)
    if len(build_ids) > 1 or (expected_build_id and build_ids != {expected_build_id}):
        mismatch_msg = (
            f"Mixed-build evidence detected: results gathered across different builds "
            f"({sorted(build_ids)}) are not accepted"
        )
        return MatrixSuiteOutcome(
            candidate_build_id=primary_build_id,
            runs=list(runs),
            overall_status="rejected",
            evidence_complete=False,
            findings=[mismatch_msg],
            summary={"build_ids": sorted(build_ids), "distinct_build_count": len(build_ids)},
        )

    # Check coverage of required matrix combinations
    evaluated_cells = {(r.combination, r.architecture) for r in runs}
    required_cells = {
        (c, a) for c in DEPLOYMENT_COMBINATIONS for a in SUPPORTED_ARCHITECTURES
    }

    findings: List[str] = []
    any_failed = any(r.verdict == VERDICT_FAILED for r in runs)
    any_not_evidenced = any(r.verdict == VERDICT_NOT_EVIDENCED for r in runs)
    missing_cells = required_cells - evaluated_cells

    if missing_cells:
        findings.append(
            f"Incomplete matrix: missing evaluations for {sorted(missing_cells)}"
        )

    for r in runs:
        if r.verdict == VERDICT_NOT_EVIDENCED:
            findings.extend(r.findings)
        elif r.verdict == VERDICT_FAILED:
            findings.extend(r.findings)

    if any_failed:
        overall_status = "failed"
        evidence_complete = False
    elif any_not_evidenced or missing_cells:
        overall_status = "incomplete"
        evidence_complete = False
    else:
        overall_status = "passed"
        evidence_complete = True

    summary = {
        "total_cells": len(required_cells),
        "evaluated_runs": len(runs),
        "passed": sum(1 for r in runs if r.verdict == VERDICT_PASSED),
        "failed": sum(1 for r in runs if r.verdict == VERDICT_FAILED),
        "not_evidenced": sum(1 for r in runs if r.verdict == VERDICT_NOT_EVIDENCED),
    }

    return MatrixSuiteOutcome(
        candidate_build_id=primary_build_id,
        runs=list(runs),
        overall_status=overall_status,
        evidence_complete=evidence_complete,
        findings=findings,
        summary=summary,
    )


def _extract_build_ids(build_status: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Extract mapping of functional_group -> build_id from build_status, if present.

    Note: In production Omnia, build_status.yml templates do not emit per-image
    build IDs (per ER-MAIN-003 non-goal 5). Single-build provenance across combinations
    is primarily ingested via OMNIA_MATRIX_RESULTS_FILE. This helper extracts IDs when
    provided by custom or test build_status payloads.
    """
    if not build_status:
        return {}
    group_build_ids: Dict[str, str] = {}
    fg_images = build_status.get("functional_group_images", [])
    if not isinstance(fg_images, list):
        return {}
    for arch_block in fg_images:
        if not isinstance(arch_block, dict):
            continue
        for items in arch_block.values():
            if not isinstance(items, list):
                continue
            for item in items:
                if isinstance(item, dict):
                    fg = item.get("functional_group")
                    b_id = item.get("build_id")
                    if fg and b_id:
                        group_build_ids[str(fg).strip()] = str(b_id).strip()
    return group_build_ids


# pylint: disable=too-many-arguments,too-many-positional-arguments
def _probe_single_node(
    host,
    row: Dict[str, Any],
    catalog: Optional[Dict[str, Any]],
    package_groups: Optional[Dict[str, Any]],
    build_status: Optional[Dict[str, Any]],
    functional_groups_source: Optional[str] = None,
) -> Tuple[bool, bool, bool, bool]:
    """Probe a single node for boot, cloud-init, service health, and package validation."""
    hostname = str(row.get("HOSTNAME") or "unknown")
    admin_ip = str(row.get("ADMIN_IP") or "").strip()

    # Boot stage: ICMP reachability probe from OIM
    boot_ok = False
    if admin_ip:
        try:
            boot_ok, detail = ping_probe(host, row)
            if not boot_ok:
                LOGGER.warning("Node '%s' ping probe unreachable: %s", hostname, detail)
        except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
            boot_ok = False
            LOGGER.warning(
                "Node '%s' ping probe error: %s (%s)",
                hostname, exc, exc.__class__.__name__,
            )
    else:
        LOGGER.warning("Node '%s' missing ADMIN_IP mapping; boot probe failed", hostname)

    # Package stage
    pkg_ok = False
    try:
        pkg_ok, pkg_detail = _check_node_packages(
            host, row, catalog, package_groups, build_status, functional_groups_source
        )
        if not pkg_ok:
            LOGGER.warning("Node '%s' package check failed: %s", hostname, pkg_detail)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        pkg_ok = False
        LOGGER.warning(
            "Node '%s' package check error: %s (%s)",
            hostname, exc, exc.__class__.__name__,
        )

    # Services and cloud-init stage
    ci_ok = False
    svc_ok = False
    try:
        ci_ok, _, svc_ok, _, _ = _check_node_services_and_ci_stages(host, row)
        if not ci_ok or not svc_ok:
            LOGGER.warning(
                "Node '%s' service/CI check failed (ci=%s, svc=%s)",
                hostname, ci_ok, svc_ok,
            )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        ci_ok = False
        svc_ok = False
        LOGGER.warning(
            "Node '%s' service/CI check error: %s (%s)",
            hostname, exc, exc.__class__.__name__,
        )

    return boot_ok, ci_ok, svc_ok, pkg_ok


# pylint: disable=too-many-locals,too-many-arguments,too-many-positional-arguments
def _measure_active_stages(
    host,
    rows: Sequence[Dict[str, Any]],
    catalog: Optional[Dict[str, Any]],
    package_groups: Optional[Dict[str, Any]],
    build_status: Optional[Dict[str, Any]],
    functional_groups_source: Optional[str] = None,
) -> Dict[str, str]:
    """Measure workflow stage outcomes for the active deployment combination on host."""
    stages: Dict[str, str] = {}

    # Stage: build (verifies build_status exists and image artifacts declared)
    if build_status:
        build_overall = str(build_status.get("overall_status") or "").strip().lower()
        fg_imgs = build_status.get("functional_group_images") or []
        is_build_ok = (build_overall in ("success", "passed")) and bool(fg_imgs)
        stages["build"] = VERDICT_PASSED if is_build_ok else VERDICT_FAILED
    else:
        stages["build"] = VERDICT_NOT_EVIDENCED

    # Stage: publish (verifies S3 configurations have endpoint and bucket destination)
    if build_status:
        s3_conf = build_status.get("s3_configurations") or {}
        has_s3 = bool(s3_conf.get("endpoint_url") and s3_conf.get("bucket"))
        stages["publish"] = VERDICT_PASSED if has_s3 else VERDICT_FAILED
    else:
        stages["publish"] = VERDICT_NOT_EVIDENCED

    # Stage: provision (verifies nodes have both hostname and administrative address mapped)
    if rows:
        provisioned = all(
            bool(str(r.get("HOSTNAME") or "").strip() and str(r.get("ADMIN_IP") or "").strip())
            for r in rows
        )
        stages["provision"] = VERDICT_PASSED if provisioned else VERDICT_FAILED
    else:
        stages["provision"] = VERDICT_NOT_EVIDENCED

    # Stages: boot, cloud_init, validation, results
    fg_rows = [r for r in rows if is_flexible_group_name(r.get("EXPECTED_FUNCTIONAL_GROUP", ""))]
    target_rows = fg_rows if fg_rows else list(rows)

    if not target_rows:
        stages["boot"] = VERDICT_NOT_EVIDENCED
        stages["cloud_init"] = VERDICT_NOT_EVIDENCED
        stages["validation"] = VERDICT_NOT_EVIDENCED
        stages["results"] = VERDICT_NOT_EVIDENCED
        return stages

    boot_results: List[bool] = []
    ci_results: List[bool] = []
    svc_results: List[bool] = []
    pkg_results: List[bool] = []

    for r in target_rows:
        boot_ok, ci_ok, svc_ok, pkg_ok = _probe_single_node(
            host, r, catalog, package_groups, build_status, functional_groups_source
        )
        boot_results.append(boot_ok)
        ci_results.append(ci_ok)
        svc_results.append(svc_ok)
        pkg_results.append(pkg_ok)

    stages["boot"] = VERDICT_PASSED if (boot_results and all(boot_results)) else VERDICT_FAILED
    stages["cloud_init"] = VERDICT_PASSED if (ci_results and all(ci_results)) else VERDICT_FAILED
    stages["validation"] = (
        VERDICT_PASSED
        if (pkg_results and svc_results and all(pkg_results) and all(svc_results))
        else VERDICT_FAILED
    )
    stages["results"] = (
        VERDICT_PASSED
        if all(
            stages.get(st) == VERDICT_PASSED
            for st in ("build", "publish", "provision", "boot", "cloud_init", "validation")
        )
        else VERDICT_FAILED
    )

    return stages


def _load_matrix_evidence(evidence_path: str) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """Load pre-recorded matrix combination evidence from a JSON file."""
    if not evidence_path or not os.path.isfile(evidence_path):
        return {}
    try:
        with open(evidence_path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            evidence: Dict[Tuple[str, str], Dict[str, Any]] = {}
            for item in data:
                if isinstance(item, dict):
                    comb = item.get("combination")
                    arch = item.get("architecture")
                    if comb and arch:
                        evidence[(str(comb), str(arch))] = item
            return evidence
    except (OSError, ValueError, TypeError):
        pass
    return {}


# pylint: disable=too-many-locals,too-many-branches,too-many-statements
def check_fg_integration_matrix(host) -> Dict[str, Any]:
    """TC-FVT-011: Parametrized integration matrix deployment combinations.

    Note on empty deployment data:
        When no deployed nodes are found in the runtime context (empty rows), the
        evaluation returns failure with 'not evidenced'. An unevidenced run
        does not count as an active pass and cannot be waived per AC-011.

    Note on a missing candidate build ID:
        Without a build ID the matrix cannot be evidenced. A release-gate run
        (OMNIA_RELEASE_GATE=true) fails as 'not evidenced'; any other run skips
        with the reason, so a pipeline without a candidate build is not red.
    """
    summary = "Flexible group integration matrix evaluation"
    try:
        context = load_runtime_context(host)
        all_rows = context.get("rows", [])
        if not all_rows:
            return runtime_result(
                False,
                summary,
                [("Deployed nodes", 0)],
                "No deployed nodes found in runtime context: not evidenced",
            )

        build_status = _resolve_build_status(host)
        build_id = (
            (build_status.get("build_id") if build_status else None)
            or os.getenv("OMNIA_BUILD_ID", "").strip()
            or os.getenv("OMNIA_CANDIDATE_BUILD_ID", "").strip()
        )
        if not build_id:
            if not _release_gate_enforced():
                # A pipeline run that has no candidate build cannot evidence the matrix;
                # only a release-gate run has to (V732 and V733 skip the same way).
                return _skip(
                    summary,
                    "No candidate build ID (build_status.yml has no build_id and "
                    "OMNIA_BUILD_ID is not set) and this is not a release-gate run "
                    f"({RELEASE_GATE_ENV} is not true)",
                )
            return runtime_result(
                False,
                summary,
                [("Candidate Build ID", "missing")],
                "Candidate build ID is missing from build_status.yml "
                "and OMNIA_BUILD_ID is not set: not evidenced",
            )

        catalog = _resolve_catalog(host)
        catalog_body = catalog.get("catalog", catalog) if catalog else {}
        layers = catalog_body.get("functionallayer", [])
        catalog_fgs = {
            layer["name"]
            for layer in layers
            if is_flexible_group_name(layer.get("name", ""))
        }

        package_groups = _resolve_package_groups(host)
        pg_fgs = (
            set((package_groups.get("functional_groups") or {}).keys())
            if package_groups
            else set()
        )

        image_build_config = _resolve_image_build_config(host)
        functional_groups_source = (
            image_build_config.get("functional_groups_source") if image_build_config else None
        )

        # Detect active deployment combination from scoped nodes
        active_roles = [
            r.get("EXPECTED_FUNCTIONAL_GROUP", "")
            for r in all_rows
            if r.get("EXPECTED_FUNCTIONAL_GROUP")
        ]
        active_comb = classify_deployment_combination(
            active_roles, catalog_fgs, pg_fgs, functional_groups_source
        )

        # Detect active architectures from deployed nodes
        active_archs: Set[str] = set()
        for r in all_rows:
            fg = r.get("EXPECTED_FUNCTIONAL_GROUP", "")
            arch, _, _ = parse_fg_identity(fg)
            if arch and arch in SUPPORTED_ARCHITECTURES:
                active_archs.add(arch)
        if not active_archs:
            active_archs.add("x86_64")

        # Architecture environments available
        aarch64_env = os.getenv("OMNIA_AARCH64_AVAILABLE", "false").lower()
        aarch64_available = aarch64_env in ("true", "1", "yes")

        # Check for pre-recorded matrix evidence
        evidence_file = os.getenv("OMNIA_MATRIX_RESULTS_FILE", "").strip()
        matrix_evidence = _load_matrix_evidence(evidence_file) if evidence_file else {}

        # Measure active stages on the live host
        measured_active_stages = _measure_active_stages(
            host, all_rows, catalog, package_groups, build_status, functional_groups_source
        )
        group_build_ids = _extract_build_ids(build_status)

        runs: List[MatrixCombinationRun] = []
        for comb in DEPLOYMENT_COMBINATIONS:
            for arch in SUPPORTED_ARCHITECTURES:
                is_env_available = True if arch == "x86_64" else aarch64_available
                cell_evidence = matrix_evidence.get((comb, arch))

                if cell_evidence:
                    cell_build_id = str(cell_evidence.get("build_id") or build_id).strip()
                    cell_stages = cell_evidence.get("stages")
                elif comb == active_comb and arch in active_archs:
                    active_role_bids = {
                        group_build_ids[r] for r in active_roles if r in group_build_ids
                    }
                    if len(active_role_bids) > 1:
                        cell_build_id = "mixed_builds_" + "_".join(sorted(active_role_bids))
                    elif len(active_role_bids) == 1:
                        cell_build_id = next(iter(active_role_bids))
                    else:
                        cell_build_id = build_id
                    cell_stages = measured_active_stages
                else:
                    cell_build_id = build_id
                    cell_stages = None

                runs.append(
                    evaluate_matrix_combination(
                        combination=comb,
                        architecture=arch,
                        build_id=cell_build_id,
                        environment_available=is_env_available,
                        stage_outcomes=cell_stages,
                    )
                )

        outcome = evaluate_integration_matrix_suite(runs, expected_build_id=build_id)

        fields: List[Tuple[str, Any]] = [
            ("Candidate Build ID", outcome.candidate_build_id),
            ("Active Deployment Combination", active_comb),
            ("Matrix Evaluations", len(outcome.runs)),
            ("Passed Combinations", outcome.summary.get("passed", 0)),
            ("Not Evidenced (Missing Env)", outcome.summary.get("not_evidenced", 0)),
            ("Failed Combinations", outcome.summary.get("failed", 0)),
            ("Evidence Complete", outcome.evidence_complete),
            ("Overall Status", outcome.overall_status),
        ]

        for r in outcome.runs:
            if r.verdict == VERDICT_PASSED:
                status_symbol = "✓"
            elif r.verdict == VERDICT_NOT_EVIDENCED:
                status_symbol = "⚠"
            else:
                status_symbol = "✗"
            fields.append((
                f"  {r.combination} ({r.architecture})",
                f"{status_symbol} {r.verdict} [build {r.build_id}]",
            ))

        # The evaluation succeeds only when all matrix combinations passed on a single build.
        # Per AC-011 and Req 7, missing environment evidence is not evidenced and never passed.
        has_failed = any(r.verdict == VERDICT_FAILED for r in outcome.runs)
        is_success = outcome.overall_status == "passed" and not has_failed
        detail = "; ".join(outcome.findings) if outcome.findings else ""

        return runtime_result(is_success, summary, fields, detail)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def _catalog_build_identity(catalog_body: Dict[str, Any]) -> str:
    """Return the Image Build Manager catalog-mode build identity ``<identifier>-v<version>``."""
    identifier = str(catalog_body.get("identifier") or "").strip()
    version = str(catalog_body.get("version") or "").strip()
    return f"{identifier}-v{version}" if identifier and version else ""


def check_fg_active_deployment_cell(host) -> Dict[str, Any]:  # pylint: disable=too-many-return-statements
    """TC-FVT-011 (live cell): evaluate only the combination and architecture deployed now.

    The full matrix check (``check_fg_integration_matrix``) needs evidence for every
    combination and architecture on one build. This check evaluates just the deployment
    that is running on the target, measured live, so a single-environment lab can verify it.
    Missing evidence for other cells is not part of this check and is never reported as passed.
    """
    summary = "Flexible group live deployment cell evaluation"
    try:
        context = load_runtime_context(host)
        all_rows = context.get("rows", [])
        if not all_rows:
            if not _release_gate_enforced():
                return _skip(
                    summary,
                    "No deployed nodes found in runtime context and this is not a "
                    f"release-gate run ({RELEASE_GATE_ENV} is not true)",
                )
            return runtime_result(
                False, summary, [("Deployed nodes", 0)],
                "No deployed nodes found in runtime context: not evidenced",
            )
        fg_rows = [
            r for r in all_rows
            if is_flexible_group_name(r.get("EXPECTED_FUNCTIONAL_GROUP", ""))
        ]
        if not fg_rows:
            return _skip(summary, "No flexible groups mapped")

        catalog = _resolve_catalog(host)
        catalog_body = catalog.get("catalog", catalog) if catalog else {}
        image_build_config = _resolve_image_build_config(host)
        functional_groups_source = (
            image_build_config.get("functional_groups_source") if image_build_config else None
        )
        build_status = _resolve_build_status(host)
        build_id = (
            (build_status.get("build_id") if build_status else None)
            or os.getenv("OMNIA_BUILD_ID", "").strip()
            or os.getenv("OMNIA_CANDIDATE_BUILD_ID", "").strip()
            or (
                _catalog_build_identity(catalog_body)
                if functional_groups_source == "catalog" else ""
            )
        )
        if not build_id:
            if not _release_gate_enforced():
                return _skip(
                    summary,
                    "Build identity is missing: build_status.yml has no build_id, "
                    "OMNIA_BUILD_ID is not set and the build is not a catalog-mode build, "
                    f"and this is not a release-gate run ({RELEASE_GATE_ENV} is not true)",
                )
            return runtime_result(
                False, summary, [("Candidate Build ID", "missing")],
                "Build identity is missing: build_status.yml has no build_id, OMNIA_BUILD_ID is "
                "not set and the build is not a catalog-mode build: not evidenced",
            )

        catalog_fgs = {
            layer["name"]
            for layer in catalog_body.get("functionallayer", [])
            if is_flexible_group_name(layer.get("name", ""))
        }
        package_groups = _resolve_package_groups(host)
        pg_fgs = (
            set((package_groups.get("functional_groups") or {}).keys())
            if package_groups else set()
        )
        active_roles = [
            r.get("EXPECTED_FUNCTIONAL_GROUP", "")
            for r in all_rows if r.get("EXPECTED_FUNCTIONAL_GROUP")
        ]
        active_comb = classify_deployment_combination(
            active_roles, catalog_fgs, pg_fgs, functional_groups_source
        )
        if active_comb not in DEPLOYMENT_COMBINATIONS:
            return _skip(
                summary,
                f"No flexible group deployment is active (classified '{active_comb}')",
            )

        active_archs: Set[str] = set()
        for r in all_rows:
            arch, _, _ = parse_fg_identity(r.get("EXPECTED_FUNCTIONAL_GROUP", ""))
            if arch in SUPPORTED_ARCHITECTURES:
                active_archs.add(arch)
        active_archs = active_archs or {"x86_64"}

        stages = _measure_active_stages(
            host, all_rows, catalog, package_groups, build_status, functional_groups_source
        )
        group_build_ids = _extract_build_ids(build_status)
        role_build_ids = {group_build_ids[r] for r in active_roles if r in group_build_ids}
        cell_build_id = next(iter(role_build_ids)) if len(role_build_ids) == 1 else build_id

        fields: List[Tuple[str, Any]] = [
            ("Candidate Build ID", build_id),
            ("Active Deployment Combination", active_comb),
        ]
        if len(role_build_ids) > 1 or cell_build_id != build_id:
            return runtime_result(
                False, summary, fields,
                "Mixed-build evidence detected: the deployed groups were not built on the "
                f"candidate build ({sorted(role_build_ids) or cell_build_id}): not accepted",
            )

        runs = [
            evaluate_matrix_combination(
                combination=active_comb, architecture=arch, build_id=build_id,
                environment_available=True, stage_outcomes=stages,
            )
            for arch in sorted(active_archs)
        ]
        for run in runs:
            symbol = "✓" if run.verdict == VERDICT_PASSED else (
                "⚠" if run.verdict == VERDICT_NOT_EVIDENCED else "✗")
            fields.append((f"  {run.combination} ({run.architecture})", f"{symbol} {run.verdict}"))
            for stage, outcome in run.stages.items():
                fields.append((f"    {stage}", str(outcome)))
        findings = [f for run in runs for f in run.findings]
        return runtime_result(
            all(run.verdict == VERDICT_PASSED for run in runs),
            summary, fields, "; ".join(findings),
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)
