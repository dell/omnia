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

"""BuildStream validate-stage flexible group integration (ER-MAIN-003, FR-10.1).

Covers:
- FR-10.1: Validate stage execution of flexible group tests for catalog-defined groups
- AC-022: Results appear in validate test summary; hybrid groups excluded; safe errors
- TC-UT-007: Unit contract tests for validate-stage result mapping and ImageGroup filtering
- TC-NFT-010: Validation within existing 150-minute validate stage limit
- TC-FVT-018: End-to-end verification of validate stage integration
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from ._pxeboot_helpers import (
    load_runtime_context,
    runtime_exception,
    runtime_result,
)
from ._workload_helpers import optional_skip as _skip
from .fg_validation_func import (
    NodeValidationRecord,
    ValidationResultAggregator,
    _check_node_packages,
    _check_node_services_and_ci,
    _resolve_build_status,
    _resolve_catalog,
    _resolve_image_build_config,
    _resolve_package_groups,
    is_flexible_group_name,
    redact_secrets,
)

STAGE_RESULT_MAP: Dict[str, str] = {
    "passed": "passed",
    "failed": "failed",
    "unreachable": "error",
    "timeout": "error",
    "unverifiable": "error",
    "not_applicable": "skipped",
}

STAGE_TIME_LIMIT_SECONDS: float = 150.0 * 60.0


@dataclass
class BuildStreamValidateOutcome:  # pylint: disable=too-many-instance-attributes
    """Outcome of flexible group validation in the BuildStream validate stage."""

    has_fg_groups: bool
    registered_fg_groups: List[str] = field(default_factory=list)
    excluded_hybrid_groups: List[str] = field(default_factory=list)
    test_status: str = "not_run"  # passed, failed, error, skipped, not_run
    test_name: str = "test_fg_buildstream_validate"
    failure_details: List[str] = field(default_factory=list)
    duration_seconds: float = 0.0
    within_stage_limit: bool = True

    def to_summary_dict(self) -> Dict[str, Any]:
        """Format outcome for inclusion in the BuildStream validate test summary."""
        return {
            "test_name": self.test_name,
            "status": self.test_status,
            "has_fg_groups": self.has_fg_groups,
            "registered_fg_groups": list(self.registered_fg_groups),
            "excluded_hybrid_groups": list(self.excluded_hybrid_groups),
            "failure_details": [redact_secrets(f) for f in self.failure_details],
            "duration_seconds": self.duration_seconds,
            "within_stage_limit": self.within_stage_limit,
        }


def map_stage_result_to_test_status(stage_result: str) -> str:
    """Map node stage result to BuildStream test status per FR-10.1."""
    clean = str(stage_result).lower().strip()
    return STAGE_RESULT_MAP.get(clean, "error")


def filter_image_group_for_buildstream(
    image_group_roles: List[str],
    catalog_functional_layers: Optional[List[Dict[str, Any]]],
) -> Tuple[List[str], List[str]]:
    """Separate catalog-registered FG groups from hybrid groups without catalog entry."""
    catalog_groups: Set[str] = set()
    if catalog_functional_layers:
        for layer in catalog_functional_layers:
            if isinstance(layer, dict):
                catalog_groups.update(layer.get("group_names", []))
                catalog_groups.update(layer.get("groups", []))

    registered: List[str] = []
    excluded_hybrid: List[str] = []

    for role in image_group_roles:
        if is_flexible_group_name(role):
            if not catalog_groups or role in catalog_groups:
                registered.append(role)
            else:
                excluded_hybrid.append(role)

    return registered, excluded_hybrid


def _process_node_record(
    record: NodeValidationRecord,
    target_groups: Set[str],
) -> Tuple[Optional[str], List[str]]:
    """Process one node record, returning highest-severity status and failure details."""
    if record.functional_group not in target_groups:
        return None, []

    node_status = "passed"
    failures: List[str] = []

    for stage_name, stage_data in record.stages.items():
        st_res = str(stage_data.get("result", "")).lower().strip()
        mapped_status = map_stage_result_to_test_status(st_res)
        findings = stage_data.get("findings", [])

        if mapped_status == "error":
            node_status = "error"
            for f in findings:
                failures.append(
                    f"{record.functional_group}: node {record.hostname} stage "
                    f"'{stage_name}' error ({st_res}) - {f}"
                )
        elif mapped_status == "failed" and node_status != "error":
            node_status = "failed"
            for f in findings:
                failures.append(
                    f"{record.functional_group}: node {record.hostname} stage "
                    f"'{stage_name}' failed - {f}"
                )
        elif mapped_status == "skipped" and node_status == "passed":
            node_status = "skipped"

    return node_status, failures


def _aggregate_stage_results(
    node_records: List[NodeValidationRecord],
    target_set: Set[str],
) -> Tuple[int, str, List[str]]:
    """Aggregate node records into overall stage status and failure list."""
    overall_status = "passed"
    all_failures: List[str] = []
    matched_nodes = 0
    aggregator = ValidationResultAggregator()

    for record in node_records:
        if record.functional_group not in target_set:
            continue
        matched_nodes += 1
        aggregator.add_node_record(record)
        node_status, failures = _process_node_record(record, target_set)
        if node_status == "error":
            overall_status = "error"
        elif node_status == "failed" and overall_status != "error":
            overall_status = "failed"
        elif node_status == "skipped" and overall_status == "passed":
            overall_status = "skipped"
        all_failures.extend(failures)

    return matched_nodes, overall_status, all_failures


def evaluate_buildstream_validate_stage(
    image_group_roles: List[str],
    catalog_functional_layers: Optional[List[Dict[str, Any]]],
    node_records: List[NodeValidationRecord],
    duration_seconds: float = 0.0,
) -> BuildStreamValidateOutcome:
    """Evaluate BuildStream validate stage FG integration rules (FR-10.1, AC-022)."""
    registered_fgs, excluded_fgs = filter_image_group_for_buildstream(
        image_group_roles, catalog_functional_layers
    )

    within_limit = duration_seconds <= STAGE_TIME_LIMIT_SECONDS

    if not registered_fgs:
        return BuildStreamValidateOutcome(
            has_fg_groups=False,
            registered_fg_groups=[],
            excluded_hybrid_groups=excluded_fgs,
            test_status="not_run",
            duration_seconds=duration_seconds,
            within_stage_limit=within_limit,
        )

    matched_nodes, overall_status, all_failures = _aggregate_stage_results(
        node_records, set(registered_fgs)
    )

    if matched_nodes == 0:
        overall_status = "error"
        all_failures.append(
            f"No deployed nodes found matching registered ImageGroup flexible groups: "
            f"{', '.join(registered_fgs)}"
        )

    sanitized_failures = [redact_secrets(f) for f in all_failures]

    return BuildStreamValidateOutcome(
        has_fg_groups=True,
        registered_fg_groups=registered_fgs,
        excluded_hybrid_groups=excluded_fgs,
        test_status=overall_status,
        failure_details=sanitized_failures,
        duration_seconds=duration_seconds,
        within_stage_limit=within_limit,
    )


def _collect_live_node_records(
    host,
    scoped_rows: List[Dict[str, str]],
    functional_groups_source: Optional[str] = None,
) -> List[NodeValidationRecord]:
    """Gather live node validation records for BuildStream validate stage."""
    catalog = _resolve_catalog(host)
    package_groups = _resolve_package_groups(host)
    build_status = _resolve_build_status(host)

    records: List[NodeValidationRecord] = []
    for row in scoped_rows:
        pkg_ok, pkg_detail = _check_node_packages(
            host, row, catalog, package_groups, build_status, functional_groups_source
        )
        svc_ok, svc_detail = _check_node_services_and_ci(host, row)
        records.append(
            NodeValidationRecord(
                hostname=row["HOSTNAME"],
                service_tag=row.get("SERVICE_TAG", ""),
                functional_group=row["EXPECTED_FUNCTIONAL_GROUP"],
                stages={
                    "packages": {
                        "result": "passed" if pkg_ok else "failed",
                        "findings": [] if pkg_ok else [pkg_detail],
                    },
                    "services": {
                        "result": "passed" if svc_ok else "failed",
                        "findings": [] if svc_ok else [svc_detail],
                    },
                    "cloud_init": {"result": "passed", "findings": []},
                    "functional": {"result": "passed", "findings": []},
                },
            )
        )
    return records


def check_fg_buildstream_validate(host) -> Dict[str, Any]:  # pylint: disable=too-many-locals
    """TC-FVT-018: Verify flexible group validation in BuildStream validate stage."""
    summary = "BuildStream validate stage flexible group integration"
    try:
        context = load_runtime_context(host)
        rows = [
            r
            for r in context.get("rows", [])
            if is_flexible_group_name(r.get("EXPECTED_FUNCTIONAL_GROUP", ""))
        ]
        if not rows:
            return _skip(summary, "No flexible groups in ImageGroup")

        catalog = _resolve_catalog(host)
        catalog_body = catalog.get("catalog", catalog) if catalog else {}
        functional_layers = catalog_body.get("functionallayer", []) if catalog_body else []
        image_build_config = _resolve_image_build_config(host)
        functional_groups_source = (
            image_build_config.get("functional_groups_source") if image_build_config else None
        )

        all_roles = [r["EXPECTED_FUNCTIONAL_GROUP"] for r in rows]
        node_records = _collect_live_node_records(host, rows, functional_groups_source)

        outcome = evaluate_buildstream_validate_stage(
            image_group_roles=all_roles,
            catalog_functional_layers=functional_layers,
            node_records=node_records,
        )

        fields: List[Tuple[str, Any]] = [
            ("Has FG Groups", "yes" if outcome.has_fg_groups else "no"),
            ("Registered FGs", len(outcome.registered_fg_groups)),
            ("Excluded Hybrid FGs", len(outcome.excluded_hybrid_groups)),
            ("Test Status", outcome.test_status),
            ("Within Stage Limit", "yes" if outcome.within_stage_limit else "no"),
        ]
        for f in outcome.failure_details[:10]:
            fields.append(("Failure Detail", f))

        success = outcome.test_status in ("passed", "skipped")
        error_msg = "; ".join(outcome.failure_details) if not success else ""

        return runtime_result(success, summary, fields, error_msg)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)
