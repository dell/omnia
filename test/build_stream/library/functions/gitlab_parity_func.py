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

"""BuildStream hosted and external GitLab parity verification.

Covers ER-MAIN-003 FR-10.2, AC-023, NFR-3, TC-FVT-019, TC-NFT-011:
- Verifies equivalent console test summaries and job log responses across hosted
  and external GitLab modes.
- Verifies stage results and ImageGroup statuses are determined locally on the
  OIM and remain identical regardless of GitLab deployment mode.
- Verifies validate stage resilience: results and ImageGroup statuses are immutable
  and do not change if external GitLab token expires or GitLab becomes unreachable
  after the stage has started.
- Verifies zero GitLab tokens, runner credentials, or CA material in console,
  logs, or reports.
"""

import json
from typing import Any, Dict, List, Optional, Tuple

from library.functions.probe_func import Probe, summarize_probes, run_cmd
from library.functions.gitlab_mode_func import resolve_gitlab_mode
from library.functions.gitlab_runner_validate_func import (
    GITLAB_SECRET_DETECTORS,
    redact_gitlab_credentials,
)

_SUMMARY_KEYS = ("total", "passed", "failed", "skipped", "errors")


def compare_validate_summaries(
    hosted_summary: Dict[str, Any],
    external_summary: Dict[str, Any],
) -> Tuple[bool, List[str]]:
    """Compare validate test summaries from hosted and external GitLab modes.

    Fails closed: requires non-empty dicts containing all required summary keys
    and fg_tests list.

    Args:
        hosted_summary: Summary dict from hosted GitLab validate execution.
        external_summary: Summary dict from external GitLab validate execution.

    Returns:
        Tuple of (is_equivalent, differences_list).
    """
    diffs: List[str] = []

    if not isinstance(hosted_summary, dict) or not hosted_summary:
        return False, ["Hosted console summary is missing or empty"]
    if not isinstance(external_summary, dict) or not external_summary:
        return False, ["External console summary is missing or empty"]

    for mode_name, s_dict in (("hosted", hosted_summary), ("external", external_summary)):
        for key in _SUMMARY_KEYS:
            if key not in s_dict or not isinstance(s_dict[key], int):
                diffs.append(f"{mode_name} summary missing or non-integer key: '{key}'")
        if "fg_tests" not in s_dict or not isinstance(s_dict["fg_tests"], (list, tuple)):
            diffs.append(f"{mode_name} summary missing required 'fg_tests' list")

    if diffs:
        return False, diffs

    for key in _SUMMARY_KEYS:
        h_val = hosted_summary[key]
        e_val = external_summary[key]
        if h_val != e_val:
            diffs.append(f"Summary '{key}' mismatch: hosted={h_val}, external={e_val}")

    h_fg = hosted_summary.get("fg_tests", [])
    e_fg = external_summary.get("fg_tests", [])
    if set(h_fg) != set(e_fg):
        diffs.append(f"FG test names mismatch: hosted={sorted(h_fg)}, external={sorted(e_fg)}")

    h_failures = hosted_summary.get("failures", [])
    e_failures = external_summary.get("failures", [])
    if sorted(h_failures) != sorted(e_failures):
        diffs.append(
            f"Failing tests mismatch: hosted={sorted(h_failures)}, external={sorted(e_failures)}"
        )

    return len(diffs) == 0, diffs


def compare_stage_and_imagegroup_status(
    hosted_result: Dict[str, Any],
    external_result: Dict[str, Any],
) -> Tuple[bool, List[str]]:
    """Verify stage result and ImageGroup status are equal in both modes.

    Fails closed: requires non-empty dicts containing non-empty stage_result
    and image_group_status strings.

    Args:
        hosted_result: Result dict from hosted mode.
        external_result: Result dict from external mode.

    Returns:
        Tuple of (is_equal, differences_list).
    """
    diffs: List[str] = []

    if not isinstance(hosted_result, dict) or not hosted_result:
        return False, ["Hosted result is missing or empty"]
    if not isinstance(external_result, dict) or not external_result:
        return False, ["External result is missing or empty"]

    for mode_name, r_dict in (("Hosted", hosted_result), ("External", external_result)):
        for key in ("stage_result", "image_group_status"):
            if not str(r_dict.get(key, "")).strip():
                diffs.append(f"{mode_name} result missing '{key}'")

    if diffs:
        return False, diffs

    h_stage = str(hosted_result["stage_result"]).strip().lower()
    e_stage = str(external_result["stage_result"]).strip().lower()
    if h_stage != e_stage:
        diffs.append(f"Stage result mismatch: hosted='{h_stage}', external='{e_stage}'")

    h_ig = str(hosted_result["image_group_status"]).strip().upper()
    e_ig = str(external_result["image_group_status"]).strip().upper()
    if h_ig != e_ig:
        diffs.append(f"ImageGroup status mismatch: hosted='{h_ig}', external='{e_ig}'")

    return len(diffs) == 0, diffs


def _validate_logs_schema(
    hosted_logs: Dict[str, Any],
    external_logs: Dict[str, Any],
) -> Tuple[bool, List[str], str, str]:
    """Validate logs response schema and extract log contents."""
    if not isinstance(hosted_logs, dict) or not hosted_logs:
        return False, ["Hosted logs response is missing or empty"], "", ""
    if not isinstance(external_logs, dict) or not external_logs:
        return False, ["External logs response is missing or empty"], "", ""

    diffs: List[str] = []
    if not hosted_logs.get("has_fg_validation"):
        diffs.append("Hosted logs response missing or false for 'has_fg_validation'")
    if not external_logs.get("has_fg_validation"):
        diffs.append("External logs response missing or false for 'has_fg_validation'")

    h_content = str(hosted_logs.get("log_content", "")).strip()
    e_content = str(external_logs.get("log_content", "")).strip()

    if not h_content:
        diffs.append("Hosted logs response 'log_content' is missing or empty")
    if not e_content:
        diffs.append("External logs response 'log_content' is missing or empty")

    return len(diffs) == 0, diffs, h_content, e_content


def _check_logs_line_count(
    hosted_logs: Dict[str, Any],
    external_logs: Dict[str, Any],
    h_lines: int,
    e_lines: int,
) -> List[str]:
    """Check line count declarations and consistency between modes."""
    diffs: List[str] = []
    if "line_count" in hosted_logs:
        expected_h = hosted_logs["line_count"]
        if isinstance(expected_h, int) and expected_h != h_lines:
            diffs.append(
                f"Hosted line_count mismatch: declared={expected_h}, actual={h_lines}"
            )
    if "line_count" in external_logs:
        expected_e = external_logs["line_count"]
        if isinstance(expected_e, int) and expected_e != e_lines:
            diffs.append(
                f"External line_count mismatch: declared={expected_e}, actual={e_lines}"
            )

    margin = max(5, int(max(h_lines, e_lines) * 0.10))
    if abs(h_lines - e_lines) > margin:
        diffs.append(
            f"Logs response line count inconsistency: hosted={h_lines}, external={e_lines} "
            f"(exceeds margin of {margin} lines)"
        )
    return diffs


def compare_validate_logs_response(
    hosted_logs: Dict[str, Any],
    external_logs: Dict[str, Any],
) -> Tuple[bool, List[str]]:
    """Verify GET /api/v1/jobs/{job_id}/logs responses are equivalent across modes.

    Fails closed: requires non-empty dicts containing has_fg_validation=True and
    non-empty log_content string. Validates log presence, line-count consistency,
    and credential redaction.

    Args:
        hosted_logs: Log response dict from hosted mode.
        external_logs: Log response dict from external mode.

    Returns:
        Tuple of (is_equivalent, differences_list).
    """
    valid, schema_diffs, h_content, e_content = _validate_logs_schema(
        hosted_logs, external_logs
    )
    if not valid:
        return False, schema_diffs

    h_lines = len(h_content.splitlines())
    e_lines = len(e_content.splitlines())
    diffs = _check_logs_line_count(hosted_logs, external_logs, h_lines, e_lines)

    for mode_name, content in (("hosted", h_content), ("external", e_content)):
        for sec_name, pattern in GITLAB_SECRET_DETECTORS.items():
            if pattern.search(content):
                diffs.append(f"{mode_name} logs response leaks credential ({sec_name})")

    return len(diffs) == 0, diffs


def _validate_parity_run_schema(
    hosted_data: Dict[str, Any],
    external_data: Dict[str, Any],
) -> List[str]:
    """Validate top-level schema of validate run dictionaries."""
    diffs: List[str] = []
    if not isinstance(hosted_data, dict) or not hosted_data:
        diffs.append("Hosted validate run data is missing or empty")
    if not isinstance(external_data, dict) or not external_data:
        diffs.append("External validate run data is missing or empty")
    if diffs:
        return diffs

    for mode_name, r_data in (("hosted", hosted_data), ("external", external_data)):
        for key in ("stage_result", "image_group_status"):
            if not str(r_data.get(key, "")).strip():
                diffs.append(f"{mode_name} run data missing '{key}'")
        for key in ("console_summary", "logs_response"):
            if not isinstance(r_data.get(key), dict):
                diffs.append(f"{mode_name} run data missing '{key}' dict")
    return diffs


def evaluate_gitlab_parity(
    hosted_data: Dict[str, Any],
    external_data: Dict[str, Any],
) -> Dict[str, Any]:
    """Evaluate full functional parity between hosted and external GitLab validate runs.

    Fails closed: validates that both runs provide complete artifact dictionaries
    (console_summary, stage_result, image_group_status, logs_response) before
    running parity comparisons.

    Per AC-023 Scenario 1:
    - Console summary is equivalent in both modes.
    - Stage and ImageGroup results are equal.
    - Job log responses are equivalent and sanitized.

    Args:
        hosted_data: Complete validate run dictionary for hosted mode.
        external_data: Complete validate run dictionary for external mode.

    Returns:
        Structured parity evaluation dictionary.
    """
    schema_diffs = _validate_parity_run_schema(hosted_data, external_data)
    if schema_diffs:
        return {
            "success": False,
            "parity": False,
            "summary_parity": False,
            "status_parity": False,
            "logs_parity": False,
            "differences": schema_diffs,
            "details": "; ".join(schema_diffs),
            "error": "; ".join(schema_diffs),
        }

    summary_ok, summary_diffs = compare_validate_summaries(
        hosted_data["console_summary"], external_data["console_summary"]
    )

    status_ok, status_diffs = compare_stage_and_imagegroup_status(hosted_data, external_data)

    logs_ok, logs_diffs = compare_validate_logs_response(
        hosted_data["logs_response"], external_data["logs_response"]
    )

    all_diffs = summary_diffs + status_diffs + logs_diffs
    parity = summary_ok and status_ok and logs_ok

    details = (
        "Hosted and external GitLab validate runs have full parity"
        if parity
        else "; ".join(all_diffs)
    )

    return {
        "success": parity,
        "parity": parity,
        "summary_parity": summary_ok,
        "status_parity": status_ok,
        "logs_parity": logs_ok,
        "differences": all_diffs,
        "details": details,
        "error": "" if parity else "; ".join(all_diffs),
    }


def _detect_credential_leaks(text: str) -> List[str]:
    """Return names of any secret detectors matching the given text."""
    return [name for name, pattern in GITLAB_SECRET_DETECTORS.items() if pattern.search(text)]


def _validate_resilience_inputs(
    initial_result: Dict[str, Any],
    expired_run_result: Dict[str, Any],
) -> List[str]:
    """Validate schema and non-empty status fields for resilience evaluation."""
    diffs: List[str] = []
    if not isinstance(initial_result, dict) or not initial_result:
        diffs.append("Baseline initial result is missing or empty")
    if not isinstance(expired_run_result, dict) or not expired_run_result:
        diffs.append("Post-expiry run result is missing or empty")
    if diffs:
        return diffs
    for name, r_dict in (("Initial", initial_result), ("Expired run", expired_run_result)):
        for key in ("stage_result", "image_group_status"):
            if not str(r_dict.get(key, "")).strip():
                diffs.append(f"{name} result missing '{key}'")
    return diffs


def evaluate_token_expiry_resilience(
    initial_result: Dict[str, Any],
    expired_run_result: Dict[str, Any],
) -> Dict[str, Any]:
    """Verify result immutability when external GitLab token expires after stage started.

    Fails closed: requires non-empty initial and expired result dicts with required
    stage_result and image_group_status fields.

    Per AC-023 Scenario 2:
    - The stage result and ImageGroup status are determined on the OIM by the tests.
    - An expired token after stage started does NOT alter the result or ImageGroup status.
    - No token appears in logs response or report.

    Args:
        initial_result: Baseline result dict produced by the test run on OIM.
        expired_run_result: Result dict reported when token expired post-start.

    Returns:
        Structured token expiry resilience dictionary.
    """
    diffs = _validate_resilience_inputs(initial_result, expired_run_result)
    if diffs:
        return {
            "success": False,
            "resilient": False,
            "status_immutable": False,
            "token_redacted": False,
            "differences": diffs,
            "details": "; ".join(diffs),
            "error": "; ".join(diffs),
        }

    init_stage = str(initial_result["stage_result"]).strip().lower()
    exp_stage = str(expired_run_result["stage_result"]).strip().lower()
    stage_match = init_stage == exp_stage
    if not stage_match:
        diffs.append(f"Stage result changed on token expiry: '{init_stage}' -> '{exp_stage}'")

    init_ig = str(initial_result["image_group_status"]).strip().upper()
    exp_ig = str(expired_run_result["image_group_status"]).strip().upper()
    ig_match = init_ig == exp_ig
    if not ig_match:
        diffs.append(f"ImageGroup status changed on token expiry: '{init_ig}' -> '{exp_ig}'")

    exp_report = expired_run_result.get("report", "") or ""
    exp_logs = (expired_run_result.get("logs_response") or {}).get("log_content", "") or ""
    token_leaks = _detect_credential_leaks(f"{exp_report}\n{exp_logs}")
    if token_leaks:
        diffs.append(f"Token/credential leaked in output on expiry: {', '.join(token_leaks)}")

    resilient = stage_match and ig_match and not token_leaks
    details = (
        "Validate stage result is immutable on OIM; zero tokens leaked on token expiry"
        if resilient
        else "; ".join(diffs)
    )

    return {
        "success": resilient,
        "resilient": resilient,
        "status_immutable": stage_match and ig_match,
        "token_redacted": not token_leaks,
        "differences": diffs,
        "details": details,
        "error": "" if resilient else "; ".join(diffs),
    }


def _read_host_json(host: Any, paths: Tuple[str, ...]) -> Optional[Dict[str, Any]]:
    """Read and parse JSON from the first available file path on the host."""
    for p in paths:
        res = run_cmd(host, "cat_file", path=p)
        if res.rc == 0 and res.stdout.strip():
            try:
                data = json.loads(res.stdout)
                if isinstance(data, dict):
                    return data
            except (json.JSONDecodeError, TypeError):
                pass
    return None


def collect_live_validate_run_data(host: Any, mode: str) -> Optional[Dict[str, Any]]:
    """Collect validate stage execution artifacts for the specified mode from OIM host.

    Fails closed: requires mode-specific artifacts for the requested GitLab mode:
      - /var/log/omnia/build_stream/validate_summary_{mode}.json
      - /var/log/omnia/build_stream/stage_status_{mode}.json
      - /var/log/omnia/build_stream/validate_{mode}.log

    Does NOT fall back to shared or unsuffixed files to prevent self-comparison across modes.
    Does NOT synthesize stage_result or image_group_status when status file is missing.

    Args:
        host: Testinfra host connection.
        mode: GitLab deployment mode ("hosted" or "external").

    Returns:
        Structured run data dict if artifacts are present and complete, else None.
    """
    summary = _read_host_json(
        host,
        (f"/var/log/omnia/build_stream/validate_summary_{mode}.json",),
    )
    if not summary:
        return None

    status = _read_host_json(
        host,
        (f"/var/log/omnia/build_stream/stage_status_{mode}.json",),
    )
    if not status or not isinstance(status, dict):
        return None

    stage_result = str(status.get("stage_result", "")).strip().lower()
    ig_status = str(status.get("image_group_status", "")).strip().upper()
    if not stage_result or not ig_status:
        return None

    log_res = run_cmd(host, "cat_file", path=f"/var/log/omnia/build_stream/validate_{mode}.log")
    if log_res.rc != 0 or not log_res.stdout.strip():
        return None

    log_content = log_res.stdout
    if not log_content.strip():
        return None

    fg_tests = summary.get("fg_tests", [])
    if isinstance(fg_tests, (list, tuple)) and fg_tests:
        has_fg = any(str(t) in log_content for t in fg_tests)
    else:
        has_fg = False

    return {
        "console_summary": summary,
        "stage_result": stage_result,
        "image_group_status": ig_status,
        "logs_response": {
            "has_fg_validation": has_fg,
            "log_content": log_content,
            "line_count": len(log_content.splitlines()),
        },
    }


def collect_live_token_revocation_data(
    host: Any,
    phase: str,
) -> Optional[Dict[str, Any]]:
    """Collect validate stage outcome before or after mid-stage token revocation.

    Args:
        host: Testinfra host connection.
        phase: Revocation phase ("initial" or "revoked").

    Returns:
        Structured result dict if phase artifacts are present and complete, else None.
    """
    return _read_host_json(host, (f"/var/log/omnia/build_stream/token_expiry_{phase}.json",))


def check_gitlab_hosted_external_parity(
    host: Any,
    hosted_data: Optional[Dict[str, Any]] = None,
    external_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Verify hosted and external GitLab validate stage parity on the active system.

    Covers TC-FVT-019 / FR-10.2 / AC-023:
    - Resolves active GitLab mode.
    - If hosted and external run artifacts are provided, evaluates full parity.
    - If not provided, attempts live collection from /var/log/omnia/build_stream/.
    - If multi-mode artifacts are missing, reports honest failure indicating both mode
      artifacts are required to compare outputs.

    Args:
        host: Testinfra host connection.
        hosted_data: Optional validate run data from hosted GitLab execution.
        external_data: Optional validate run data from external GitLab execution.

    Returns:
        Structured probe summary dictionary.
    """
    mode_res = resolve_gitlab_mode(host)
    if not mode_res.get("success"):
        err = redact_gitlab_credentials(mode_res.get("error", "Unknown mode error"))
        probes: List[Probe] = [
            ("GitLab mode resolution", err, False),
            ("Parity verification", "BLOCKED", False),
        ]
        return summarize_probes("gitlab_hosted_external_parity", probes)

    active_mode = mode_res.get("mode", "")

    if hosted_data is None:
        hosted_data = collect_live_validate_run_data(host, "hosted")
    if external_data is None:
        external_data = collect_live_validate_run_data(host, "external")

    if hosted_data is not None and external_data is not None:
        eval_res = evaluate_gitlab_parity(hosted_data, external_data)
        summary_ver = "equivalent" if eval_res["summary_parity"] else "mismatch"
        status_ver = "equal" if eval_res["status_parity"] else "mismatch"
        logs_ver = "equivalent" if eval_res["logs_parity"] else "mismatch"
        all_ver = "verified" if eval_res["parity"] else eval_res.get("error", "mismatch")
        probes = [
            ("Active GitLab mode", active_mode, True),
            ("Console summary parity", summary_ver, eval_res["summary_parity"]),
            ("Stage & ImageGroup status parity", status_ver, eval_res["status_parity"]),
            ("Logs response parity", logs_ver, eval_res["logs_parity"]),
            ("Overall parity", all_ver, eval_res["parity"]),
        ]
        return summarize_probes("gitlab_hosted_external_parity", probes)

    if active_mode == "hosted" and hosted_data and not external_data:
        probes = [
            ("Active GitLab mode", active_mode, True),
            ("Hosted validate run artifacts", "found", True),
            ("External validate run artifacts", "not applicable (hosted-only deployment)", True),
        ]
        result = summarize_probes("gitlab_hosted_external_parity", probes)
        result.update(skipped=True, skip_reason=(
            "this deployment runs hosted GitLab only, so there is no external-mode validate "
            "run to compare with"))
        return result

    h_found = "found" if hosted_data else "missing"
    e_found = "found" if external_data else "missing"
    probes = [
        ("Active GitLab mode", active_mode, True),
        ("Hosted validate run artifacts", h_found, bool(hosted_data)),
        ("External validate run artifacts", e_found, bool(external_data)),
        ("Parity verification", "BLOCKED: missing multi-mode validate run data", False),
    ]
    return summarize_probes("gitlab_hosted_external_parity", probes)


def check_gitlab_token_expiry_resilience(
    host: Any,
    initial_result: Optional[Dict[str, Any]] = None,
    expired_run_result: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Verify validate stage result resilience when external token expires post-start.

    Covers TC-FVT-019 / FR-10.2 / AC-023:
    - Resolves active GitLab mode (must be external mode).
    - If initial and post-expiry run results are provided, evaluates resilience.
    - If not provided, attempts live collection from /var/log/omnia/build_stream/.
    - If revocation artifacts are missing, reports honest failure indicating token revocation
      test artifacts are required.

    Args:
        host: Testinfra host connection.
        initial_result: Optional baseline result dict before token revocation.
        expired_run_result: Optional result dict reported with revoked token.

    Returns:
        Structured probe summary dictionary.
    """
    mode_res = resolve_gitlab_mode(host)
    if not mode_res.get("success"):
        err = redact_gitlab_credentials(mode_res.get("error", "Unknown mode error"))
        probes: List[Probe] = [
            ("GitLab mode resolution", err, False),
            ("Token expiry resilience", "BLOCKED", False),
        ]
        return summarize_probes("gitlab_token_expiry_resilience", probes)

    active_mode = mode_res.get("mode", "")
    if active_mode != "external":
        probes = [
            ("GitLab mode", f"{active_mode} (external mode required for expiry check)", False),
            ("Token expiry resilience", "BLOCKED (requires external GitLab mode)", False),
        ]
        return summarize_probes("gitlab_token_expiry_resilience", probes)

    if initial_result is None:
        initial_result = collect_live_token_revocation_data(host, "initial")
    if expired_run_result is None:
        expired_run_result = collect_live_token_revocation_data(host, "revoked")

    if initial_result is not None and expired_run_result is not None:
        eval_res = evaluate_token_expiry_resilience(initial_result, expired_run_result)
        immut_ver = "enforced" if eval_res["status_immutable"] else "mutated"
        redact_ver = "enforced" if eval_res["token_redacted"] else "leaked"
        all_resil = "verified" if eval_res["resilient"] else eval_res.get("error", "failed")
        probes = [
            ("GitLab mode", active_mode, True),
            ("Result immutability on token expiry", immut_ver, eval_res["status_immutable"]),
            ("Token redaction on expiry", redact_ver, eval_res["token_redacted"]),
            ("Resilience verification", all_resil, eval_res["resilient"]),
        ]
        return summarize_probes("gitlab_token_expiry_resilience", probes)

    init_found = "found" if initial_result else "missing"
    exp_found = "found" if expired_run_result else "missing"
    probes = [
        ("GitLab mode", active_mode, True),
        ("Baseline validate result", init_found, bool(initial_result)),
        ("Post-revocation validate result", exp_found, bool(expired_run_result)),
        ("Token expiry resilience verification", "BLOCKED: missing token revocation data", False),
    ]
    return summarize_probes("gitlab_token_expiry_resilience", probes)
