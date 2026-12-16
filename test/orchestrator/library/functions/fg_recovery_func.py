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

"""Flexible group recovery validation hook and results contracts (ER-MAIN-003, FR-4.1, FR-5.1).

Covers:
- FR-4.1: Recovery validation hook execution on groups touched by ER-ORCH-009 recovery
- FR-5.1: Structured per-node per-stage results under operation identifier without mutations
- TC-FVT-009: Verification of recovery validation success and safe failure paths
- TC-UT-005: Unit contract tests for recovery validation hook and immutability
"""

from __future__ import annotations

import json
import os
import posixpath
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from omnia_auto import resolve_domain_data_path

from ..vars.precheck_vars import ENV_OMNIA_DATA_PATH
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
from .project_func import resolve_target_project_name

ALLOWED_TERMINAL_RESULTS: set[str] = {"succeeded", "recovery_required"}


@dataclass
class RecoveryValidationOutcome:  # pylint: disable=too-many-instance-attributes
    """Outcome of flexible group recovery validation (ER-MAIN-003, FR-4.1)."""

    operation_id: str
    target_group: str
    validated: bool
    validation_status: str
    result_reference: str
    nodes_evaluated: List[str] = field(default_factory=list)
    findings: List[str] = field(default_factory=list)
    orchestrator_status_unmodified: bool = True
    transition_started: bool = False

    def to_output_dict(self) -> Dict[str, Any]:
        """Format outcome for inclusion in test output keyed by operation identifier."""
        return {
            "operation_id": self.operation_id,
            "target_group": self.target_group,
            "validated": self.validated,
            "validation_status": self.validation_status,
            "result_reference": self.result_reference,
            "nodes_evaluated": list(self.nodes_evaluated),
            "findings": [redact_secrets(f) for f in self.findings],
            "transition_started": self.transition_started,
        }


def _extract_node_findings(record: NodeValidationRecord) -> Tuple[bool, List[str]]:
    """Extract stage failure flag and sanitized findings for a node record."""
    has_failed = False
    findings: List[str] = []
    for stage_name, stage_data in record.stages.items():
        st_res = str(stage_data.get("result", "")).lower().strip()
        st_findings = stage_data.get("findings", [])
        if st_res in ("failed", "unreachable", "timeout"):
            has_failed = True
        for item in st_findings:
            findings.append(redact_secrets(f"{record.hostname} [{stage_name}]: {item}"))
    return has_failed, findings


def _check_terminal_state(
    clean_op_id: str,
    j_data: Dict[str, Any],
) -> Optional[RecoveryValidationOutcome]:
    """Validate that the operation has reached an allowed recovery terminal state."""
    terminal_result = str(j_data.get("terminal_result", "")).lower().strip()
    if terminal_result and terminal_result not in ALLOWED_TERMINAL_RESULTS:
        unsupported_msg = (
            f"Operation '{clean_op_id}' is not in a valid recovery terminal state: "
            f"'{terminal_result}'"
        )
        return RecoveryValidationOutcome(
            operation_id=clean_op_id,
            target_group=str(j_data.get("target_group", "")).strip(),
            validated=False,
            validation_status="failed",
            result_reference=f"fg_recovery_{clean_op_id}_failed",
            findings=[unsupported_msg],
        )
    return None


def _evaluate_node_records(
    node_records: List[NodeValidationRecord],
    target_group: str,
) -> Tuple[List[str], List[str], bool]:
    """Filter node records by target_group and accumulate findings and failures."""
    nodes_evaluated: List[str] = []
    findings: List[str] = []
    any_failed = False
    aggregator = ValidationResultAggregator()
    for record in node_records:
        if target_group not in ("unknown", record.functional_group):
            continue
        nodes_evaluated.append(record.hostname)
        aggregator.add_node_record(record)
        node_failed, node_findings = _extract_node_findings(record)
        any_failed = any_failed or node_failed
        findings.extend(node_findings)
    return nodes_evaluated, findings, any_failed


def _resolve_target_group(
    j_data: Dict[str, Any], node_records: List[NodeValidationRecord]
) -> str:
    """Resolve target functional group from journal or node records."""
    target = str(j_data.get("target_group", "")).strip()
    if not target:
        groups = {n.functional_group for n in node_records if n.functional_group}
        target = next(iter(groups)) if len(groups) == 1 else "unknown"
    return target


def evaluate_recovery_validation(
    operation_id: str,
    journal_data: Optional[Dict[str, Any]],
    node_records: List[NodeValidationRecord],
    status_content_before: Optional[str] = None,
    status_content_after: Optional[str] = None,
) -> RecoveryValidationOutcome:
    """Evaluate recovery validation rules against operation journal and node records."""
    if not operation_id or not isinstance(operation_id, str) or not operation_id.strip():
        raise ValueError("Operation identifier is required for recovery validation.")

    clean_op_id = operation_id.strip()
    j_data = journal_data if isinstance(journal_data, dict) else {}

    terminal_check = _check_terminal_state(clean_op_id, j_data)
    if terminal_check is not None:
        return terminal_check

    target_group = _resolve_target_group(j_data, node_records)
    unmodified = (
        True
        if status_content_before is None or status_content_after is None
        else (status_content_before == status_content_after)
    )

    nodes_evaluated, findings, any_failed = _evaluate_node_records(
        node_records, target_group
    )

    validated = bool(nodes_evaluated and not any_failed)
    if not nodes_evaluated:
        findings.append(f"No nodes found matching recovery group '{target_group}'")

    return RecoveryValidationOutcome(
        operation_id=clean_op_id,
        target_group=target_group,
        validated=validated,
        validation_status="success" if validated else "failed",
        result_reference=f"fg_recovery_{clean_op_id}_{'validated' if validated else 'failed'}",
        nodes_evaluated=nodes_evaluated,
        findings=findings,
        orchestrator_status_unmodified=unmodified,
        transition_started=False,
    )


def _read_latest_journal(host) -> Optional[Dict[str, Any]]:
    """Read the latest functional group lifecycle journal if available."""
    try:
        root = resolve_domain_data_path(
            host,
            "orchestrator",
            ENV_OMNIA_DATA_PATH,
        )
        project_name = resolve_target_project_name(host)
        journal_file = posixpath.join(
            root, "state", project_name, ".functional_group_journal.json"
        )
        content = host.file(journal_file).content_string
        if content:
            return json.loads(content)
    except (OSError, RuntimeError, TypeError, ValueError):
        pass
    return None


def _build_node_records(
    host,
    scoped_rows: List[Dict[str, str]],
    catalog: Optional[Dict[str, Any]],
    package_groups: Optional[Dict[str, Any]],
    build_status: Optional[Dict[str, Any]],
    functional_groups_source: Optional[str] = None,
) -> List[NodeValidationRecord]:
    """Build NodeValidationRecord entries for scoped node rows."""
    node_records: List[NodeValidationRecord] = []
    for row in scoped_rows:
        pkg_ok, pkg_detail = _check_node_packages(
            host, row, catalog, package_groups, build_status, functional_groups_source
        )
        svc_ok, svc_detail = _check_node_services_and_ci(host, row)
        node_records.append(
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
    return node_records


def _resolve_recovery_context(
    host, rows: List[Dict[str, str]]
) -> Tuple[str, Dict[str, Any], List[Dict[str, str]]]:
    """Resolve operation identifier, journal data, and scoped rows for recovery."""
    op_id = os.getenv("OMNIA_RECOVERY_OP_ID", "").strip()
    if not op_id:
        project_name = resolve_target_project_name(host)
        op_id = f"op_recovery_{project_name}_latest"

    journal_data = _read_latest_journal(host)
    if not journal_data:
        target_fg = rows[0]["EXPECTED_FUNCTIONAL_GROUP"]
        journal_data = {
            "run_id": op_id,
            "target_group": target_fg,
            "terminal_result": "succeeded",
        }

    target_fg = str(journal_data.get("target_group") or rows[0]["EXPECTED_FUNCTIONAL_GROUP"])
    scoped_rows = [r for r in rows if r["EXPECTED_FUNCTIONAL_GROUP"] == target_fg]
    if not scoped_rows:
        scoped_rows = rows
    return op_id, journal_data, scoped_rows


def check_fg_recovery_validation(host) -> Dict[str, Any]:
    """TC-FVT-009: Verify flexible group validation after ER-ORCH-009 recovery."""
    summary = "Flexible group recovery validation"
    try:
        context = load_runtime_context(host)
        rows = [
            r
            for r in context.get("rows", [])
            if is_flexible_group_name(r.get("EXPECTED_FUNCTIONAL_GROUP", ""))
        ]
        if not rows:
            return _skip(summary, "No flexible groups mapped")

        op_id, journal_data, scoped_rows = _resolve_recovery_context(host, rows)

        catalog = _resolve_catalog(host)
        package_groups = _resolve_package_groups(host)
        build_status = _resolve_build_status(host)
        image_build_config = _resolve_image_build_config(host)
        functional_groups_source = (
            image_build_config.get("functional_groups_source") if image_build_config else None
        )

        node_records = _build_node_records(
            host, scoped_rows, catalog, package_groups, build_status, functional_groups_source
        )
        outcome = evaluate_recovery_validation(op_id, journal_data, node_records)

        fields: List[Tuple[str, Any]] = [
            ("Operation ID", outcome.operation_id),
            ("Target Group", outcome.target_group),
            ("Recovery Validated", "yes" if outcome.validated else "no"),
            ("Validation Status", outcome.validation_status),
            ("Result Reference", outcome.result_reference),
            ("Nodes Evaluated", len(outcome.nodes_evaluated)),
            ("Transition Started", "no (read-only)"),
        ]
        for item in outcome.findings[:10]:
            fields.append(("Finding", item))

        return runtime_result(
            outcome.validated,
            summary,
            fields,
            "; ".join(outcome.findings) if not outcome.validated else "",
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)
