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

"""
Enterprise Test Report Generator for omnia-auto test suites.

Generates JSON and HTML reports with:
- Pipeline-aware report naming (date_time_pipelineId_domain_report)
- Dark/light theme toggle with localStorage persistence
- CSS donut charts with pass rate
- Suite breakdown tables with progress bars
- Collapsible scenario sections with search/filter
- Playbook execution logs accordion with CRITICAL/WARNING highlighting
- Sensitive data redaction (IPs, passwords, secrets, paths)
- Playbook failure capture (record_playbook_failure)
- Separate test runs for repeated domain execution

Reports are organized by server (IP/hostname) and stored under
the configured report_path.
"""

import json
import os
import re
import socket
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from .report_html import generate_html

# Status constants to avoid hardcoded password detection
_STATUS_PASS = "pass"
_STATUS_PASS_UPPER = "PASS"
_STATUS_SKIP = "skip"
_STATUS_SKIP_UPPER = "SKIP"
_STATUS_FAIL = "fail"
_STATUS_FAIL_UPPER = "FAIL"

_ANSI_RE = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")


# ── Report Naming ────────────────────────────────────────────────────────────

def build_report_name(base_name: str = "") -> str:
    """Build report filename.

    When running in GitLab CI (CI_PIPELINE_ID is set):
        ``<pipeline_id>_<base_name>``

    When running locally (CLI):
        ``<base_name>`` (no prefix)

    Args:
        base_name: Report name from test_config.yml (e.g., ``repo_manager_test_report``).

    Returns:
        Report base filename without extension.
    """
    pipeline_id = os.environ.get("CI_PIPELINE_ID")

    if pipeline_id:
        # For CI runs: prefix with pipeline_id
        return f"{pipeline_id}_{base_name}"
    # For CLI runs: use base_name as-is from test_config.yml
    return base_name


_SAFE_TAG = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def report_module_name(domain: str, fallback: Optional[str] = None) -> str:
    """Return the suite name of the report for this run.

    In a pipeline (``CI_PIPELINE_ID`` set) a run of an FVT tag is reported as ``<domain>_<tag>``
    (for example ``telemetry_cleanup``), a run without a tag as the domain itself
    (``telemetry``). Outside a pipeline the suite name chosen by the module (``fallback``, else
    the domain) is kept. A tag that is not a plain name is ignored.
    """
    if not os.environ.get("CI_PIPELINE_ID"):
        return fallback or domain
    tag = os.environ.get("OMNIA_DEPLOY_TAG", "")
    return f"{domain}_{tag}" if tag and _SAFE_TAG.match(tag) else domain


# ── Sensitive Data Redaction ─────────────────────────────────────────────────

_REDACT_PATTERNS = None


def _compile_redact_patterns():
    """Compile regex patterns for sensitive data redaction (lazy init)."""
    return [
        # IP addresses
        (re.compile(r'\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b'),
         '***REDACTED_IP***'),
        # Password / secret / key / token field values
        (re.compile(
            r'(?i)([\w]*(?:password|passwd|hashed_passwd|secret|_key|token|'
            r'credential|api_key|ssh_key|private_key|auth_token)[\w]*'
            r'\s*[:=]\s*)["\']?(\S+?)(?=["\',}\]\s]|$)'
        ), r'\1***REDACTED***'),
        # NFS share paths
        (re.compile(
            r'(?i)(nfs_server_share_path\s*[:=]\s*)["\']?[^"\'\s,}\]]+'),
         r'\1***REDACTED***'),
        # Domain / hostname field values
        (re.compile(
            r'(?i)((?:domain_name|hostname)\s*[:=]\s*)["\']?[^"\'\s,}\]]+'),
         r'\1***REDACTED***'),
    ]


def _redact_sensitive(text: str) -> str:
    """Redact sensitive data (IPs, passwords, secrets, paths) from text."""
    global _REDACT_PATTERNS  # pylint: disable=global-statement
    if not text:
        return text
    if _REDACT_PATTERNS is None:
        _REDACT_PATTERNS = _compile_redact_patterns()
    for pattern, replacement in _REDACT_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


_CAUSE_MAX_CHARS = 240


MAX_ATTEMPTS_KEPT = 5


def _short_cause(*texts) -> str:
    """Return a short, redacted, one-line cause from an error or details text.

    The pytest ``E`` line wins, otherwise the first non-empty line is used. The
    ``Teardown error:`` header that ``record_teardown_failure`` writes is skipped, so
    the cause is the failure under it and not the header.
    """
    for text in texts:
        lines = [
            ln.strip()
            for ln in _strip_ansi(str(text or "")).splitlines()
            if ln.strip()
        ]
        if not lines:
            continue
        prefix = ""
        if lines[0] == "Teardown error:" and len(lines) > 1:
            prefix, lines = "Teardown error: ", lines[1:]
        pytest_lines = [ln for ln in lines if ln.startswith("E ")]
        line = pytest_lines[-1][2:].strip() if pytest_lines else lines[0]
        return _redact_sensitive(prefix + line)[:_CAUSE_MAX_CHARS]
    return ""


def _result_key(result: Dict[str, Any]) -> tuple:
    """Return the identity of a result: the pytest node ID, else name and TC ID."""
    if result.get("node_id"):
        return ("node", result["node_id"])
    return ("name", result.get("test_name"), result.get("tc_id"))


def _redact_report_fields(report: Dict[str, Any]):
    """Redact the free-text fields of a report before it is written to JSON.

    Server keys, IPs and hostnames stay as they are: they identify the target.
    """
    def redact(container, key):
        if isinstance(container, dict) and isinstance(container.get(key), str):
            container[key] = _redact_sensitive(container[key])

    def entries(container, key):
        """Return the dict entries of a list of a loaded (possibly older) report."""
        items = container.get(key) if isinstance(container, dict) else None
        return [item for item in items or [] if isinstance(item, dict)]

    for server in (report.get("servers") or {}).values():
        for run in entries(server, "runs"):
            for module in entries(run, "modules"):
                redact(module, "playbook_logs")
                for result in entries(module, "results"):
                    redact(result, "details")
                    redact(result, "error")
                    for field in entries(result, "detail_fields"):
                        redact(field, "value")
                    for attempt in entries(result, "previous_attempts"):
                        redact(attempt, "cause")


# ── Playbook / Molecule Log Analysis ────────────────────────────────────────

def _count_log_issues(logs: str) -> dict:
    """Count CRITICAL and WARNING occurrences in playbook/molecule logs."""
    if not logs:
        return {"critical": 0, "warning": 0}
    upper = logs.upper()
    lines = upper.split('\n')
    return {
        "critical": sum(1 for ln in lines if 'CRITICAL' in ln),
        "warning": sum(
            1 for ln in lines if 'WARNING' in ln or '[WARN]' in ln
        ),
    }


# ── Internal Helpers ─────────────────────────────────────────────────────────

def _resolve_report_dir(report_path: str) -> str:
    """Ensure the report directory exists and return its absolute path."""
    os.makedirs(report_path, exist_ok=True)
    return report_path


def _load_report(report_dir: str, report_name: str) -> Dict[str, Any]:
    """Load existing report JSON if present."""
    report_file = os.path.join(report_dir, f"{report_name}.json")
    if os.path.exists(report_file):
        try:
            with open(report_file, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except (json.JSONDecodeError, IOError):
            return {"servers": {}}
    return {"servers": {}}


def _save_json(data: Dict[str, Any], report_dir: str, report_name: str):
    """Save report data as JSON."""
    _redact_report_fields(data)
    path = os.path.join(report_dir, f"{report_name}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, default=str)


def _strip_ansi(text: str) -> str:
    """Remove ANSI escape sequences (color codes) from text."""
    return _ANSI_RE.sub("", text)


def _escape_html(text: str) -> str:
    """Escape HTML special characters."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


# ── TestReport Class ────────────────────────────────────────────────────────

class TestReport:
    """Enterprise test report generator — organizes results by server.

    All required values must be passed by the consumer.
    No config files are read internally.
    """

    def __init__(
        self,
        module_name: str,
        report_path: str,
        report_name: str,
        server_ip: str,
        run_id: Optional[str] = None,
        server_hostname: Optional[str] = None,
        suite: Optional[str] = None,
        marker: Optional[str] = None,
        exec_command: Optional[str] = None,
    ):
        """Initialise a test report.

        Args:
            module_name: Scenario / module name (e.g. ``prepare``).
            report_path: Absolute directory where JSON/HTML are saved.
            report_name: Base filename without extension.
            server_ip: Target server IP address.
            run_id: Unique run identifier (default: timestamp).
            server_hostname: Target hostname (resolved from IP if omitted).
            suite: Suite filter label (informational).
            marker: Marker filter label (informational).
            exec_command: Execution command label (informational).
        """
        self.module_name = module_name
        self.report_path = _resolve_report_dir(report_path)
        self.report_name = report_name
        self.start_time = datetime.now()
        self.run_id = run_id or self.start_time.strftime("%Y%m%d_%H%M%S")
        self.results: List[Dict[str, Any]] = []
        self.playbook_logs: Optional[str] = None
        self.command_type: Optional[str] = None
        self.playbook_duration: Optional[float] = None

        if not server_hostname:
            server_hostname = self._resolve_hostname(server_ip)

        self.server_info = {"ip": server_ip, "hostname": server_hostname}
        self.suite = suite or os.environ.get("OMNIA_SUITE", "all")
        self.marker = marker or os.environ.get("OMNIA_MARKER", "")
        self.exec_command = (
            exec_command or os.environ.get("OMNIA_COMMAND_TYPE", "")
        )

        self._print_header()

    @staticmethod
    def _resolve_hostname(server_ip: str) -> str:
        """Resolve hostname from IP address."""
        if not server_ip or server_ip == "localhost":
            return "localhost"
        try:
            return socket.gethostbyaddr(server_ip)[0]
        except (socket.herror, socket.gaierror, OSError):
            return server_ip

    def _print_header(self):
        """Print report initialization header."""
        line = "\u2500" * 68
        print(f"\n\u250c{line}\u2510")
        print(
            f"\u2502  {'SERVER:':<12} "
            f"{self.server_info['ip']:<52} \u2502"
        )
        print(
            f"\u2502  {'MODULE:':<12} "
            f"{self.module_name:<52} \u2502"
        )
        print(
            f"\u2502  {'REPORT ID:':<12} "
            f"{self.run_id:<52} \u2502"
        )
        print(f"\u2514{line}\u2518\n")

    def _get_playbook_logs(self) -> tuple:
        """Get playbook execution logs and command type."""
        log_file = os.environ.get("OMNIA_LOG_FILE")
        command_type = os.environ.get("OMNIA_COMMAND", "execution")
        if log_file and os.path.exists(log_file):
            try:
                with open(log_file, "r", encoding="utf-8") as fh:
                    content = fh.read()
                    clean_content = _strip_ansi(content)
                    test_start_markers = [
                        "test session starts",
                        "collecting ...",
                    ]
                    playbook_only = clean_content
                    for mk in test_start_markers:
                        if mk in clean_content:
                            playbook_only = clean_content.split(mk)[
                                0
                            ].strip()
                            break
                    return playbook_only, command_type
            except (IOError, OSError):
                return None, command_type
        return None, command_type

    # ── Result Collection ────────────────────────────────────────────

    def add_result(
        self,
        test_name: Any,
        passed: bool = False,
        duration: float = 0.0,
        details: Optional[str] = None,
        error: Optional[str] = None,
        status: Optional[str] = None,
        tc_id: Optional[str] = None,
        node_id: Optional[str] = None,
    ):
        """Add a test result to the report.

        ``node_id`` is the full pytest node ID; it tells apart tests that share
        a short name.
        """
        if isinstance(test_name, dict):
            self._add_dict_result(test_name)
            return

        normalized_status = (status or "").strip().upper()
        if normalized_status not in {"PASSED", "FAILED", "SKIPPED"}:
            normalized_status = "PASSED" if passed else "FAILED"

        result = {
            "test_name": test_name,
            "status": normalized_status,
            "timestamp": datetime.now().isoformat(),
            "duration_seconds": round(duration, 3),
        }
        if tc_id:
            result["tc_id"] = str(tc_id)
        if node_id:
            result["node_id"] = str(node_id)
        if details:
            result["details"] = details
        if error:
            result["error"] = error

        self.results.append(result)

    def _add_dict_result(self, payload: dict):
        """Add a result from a dictionary payload."""
        normalized_status = (
            str(payload.get("status") or "").strip().upper()
        )
        if normalized_status not in {"PASSED", "FAILED", "SKIPPED"}:
            payload_passed = bool(payload.get("passed"))
            normalized_status = (
                "PASSED" if payload_passed else "FAILED"
            )

        duration_seconds = payload.get("duration_seconds")
        if duration_seconds is None:
            duration_seconds = payload.get("duration", 0.0)

        result = {
            "test_name": (
                payload.get("test_name")
                or payload.get("name")
                or "<unknown>"
            ),
            "status": normalized_status,
            "timestamp": (
                payload.get("timestamp") or datetime.now().isoformat()
            ),
            "duration_seconds": round(
                float(duration_seconds or 0.0), 3
            ),
        }
        if payload.get("tc_id"):
            result["tc_id"] = str(payload["tc_id"])
        if payload.get("node_id"):
            result["node_id"] = str(payload["node_id"])
        if payload.get("details"):
            result["details"] = payload.get("details")
        detail_fields = payload.get("detail_fields")
        if isinstance(detail_fields, list):
            normalized_fields = []
            for field in detail_fields:
                if not isinstance(field, dict) or "key" not in field:
                    continue
                normalized_fields.append(
                    {
                        "key": str(field["key"]),
                        "value": str(field.get("value", "")),
                    }
                )
            if normalized_fields:
                result["detail_fields"] = normalized_fields
        if payload.get("error"):
            result["error"] = payload.get("error")
        if payload.get("category"):
            result["category"] = payload.get("category")
        if payload.get("markers"):
            result["markers"] = payload.get("markers")

        self.results.append(result)

    def _find_result(
        self, test_name: str, tc_id: Optional[str], node_id: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        """Return the active result of one test, or ``None`` when it is unclear.

        The full pytest node ID decides. Without one, the test name and TC ID
        decide, and a bare name only counts when a single result has it.
        """
        if node_id:
            for result in reversed(self.results):
                if result.get("node_id") == node_id:
                    return result
        if tc_id:
            for result in reversed(self.results):
                if (
                    result.get("test_name") == test_name
                    and result.get("tc_id") == str(tc_id)
                    and not (node_id and result.get("node_id"))
                ):
                    return result
        same_name = [
            r for r in self.results if r.get("test_name") == test_name
        ]
        if len(same_name) == 1 and not (
            node_id and same_name[0].get("node_id")
        ):
            return same_name[0]
        return None

    def record_teardown_failure(
        self,
        test_name: str,
        error: str,
        tc_id: Optional[str] = None,
        node_id: Optional[str] = None,
    ):
        """Mark a test FAILED because its fixture teardown raised.

        pytest reports a teardown error after the test body already passed, so the
        test has a PASSED result by then. That result is turned into FAILED with
        the teardown error attached. It is found by the full pytest node ID (the
        latest attempt of that node), so a test that shares its short name with
        another one is never mixed up. Without a matching result, a new FAILED
        result is added.
        """
        message = f"Teardown error:\n{error}"
        result = self._find_result(test_name, tc_id, node_id)
        if result is not None:
            result["status"] = "FAILED"
            previous = result.get("error")
            result["error"] = f"{previous}\n\n{message}" if previous else message
            return
        self.add_result(
            {
                "test_name": test_name,
                "tc_id": tc_id or "",
                "node_id": node_id or "",
                "status": "FAILED",
                "error": message,
            }
        )

    # ── Save & Persist ───────────────────────────────────────────────

    def save(self) -> str:
        """Save the report as JSON and HTML. Returns the HTML file path."""
        end_time = datetime.now()
        duration = (end_time - self.start_time).total_seconds()
        passed = sum(
            1 for r in self.results if r["status"] == "PASSED"
        )
        failed = sum(
            1 for r in self.results if r["status"] == "FAILED"
        )
        skipped = sum(
            1 for r in self.results if r["status"] == "SKIPPED"
        )

        if self.playbook_logs is None:
            self.playbook_logs, self.command_type = (
                self._get_playbook_logs()
            )

        # Compute log issues if playbook logs exist
        log_issues = None
        if self.playbook_logs:
            log_issues = _count_log_issues(self.playbook_logs)

        module_data = {
            "module": self.module_name,
            "start_time": self.start_time.isoformat(),
            "end_time": end_time.isoformat(),
            "duration_seconds": round(duration, 3),
            "summary": {
                "total": len(self.results),
                "passed": passed,
                "failed": failed,
                "skipped": skipped,
            },
            "results": self.results,
            "playbook_logs": self.playbook_logs,
            "command_type": self.command_type,
            "log_issues": log_issues,
            "suite": self.suite,
            "marker": self.marker,
            "exec_command": self.exec_command,
        }

        report = _load_report(self.report_path, self.report_name)
        server_ip = self.server_info["ip"]

        if "servers" not in report:
            report["servers"] = {}

        if server_ip not in report["servers"]:
            report["servers"][server_ip] = {"runs": []}

        report["servers"][server_ip]["hostname"] = (
            self.server_info["hostname"]
        )

        runs = report["servers"][server_ip]["runs"]

        # Find existing run with same report_id
        existing_run_idx = next(
            (
                i
                for i, r in enumerate(runs)
                if r.get("run_id") == self.run_id
            ),
            None,
        )

        if existing_run_idx is not None:
            self._update_existing_run(
                runs[existing_run_idx], module_data, end_time
            )
        else:
            run_data = {
                "run_id": self.run_id,
                "start_time": self.start_time.isoformat(),
                "end_time": end_time.isoformat(),
                "summary": {
                    "total": len(self.results),
                    "passed": passed,
                    "failed": failed,
                    "skipped": skipped,
                },
                "modules": [module_data],
            }
            runs.append(run_data)

        _save_json(report, self.report_path, self.report_name)

        current_run = next(
            (
                r
                for r in runs
                if r.get("run_id") == self.run_id
            ),
            None,
        )
        banner_stats = self._get_banner_stats(
            current_run, passed, failed, skipped, duration
        )

        json_path = os.path.join(
            self.report_path, f"{self.report_name}.json"
        )
        html_path = os.path.join(
            self.report_path, f"{self.report_name}.html"
        )

        with open(html_path, "w", encoding="utf-8") as fh:
            fh.write(generate_html(report))

        self._print_footer(
            server_ip,
            json_path,
            html_path,
            banner_stats["passed"],
            banner_stats["failed"],
            banner_stats["skipped"],
            banner_stats["duration"],
        )

        return html_path

    def _update_existing_run(
        self, run: dict, module_data: dict, end_time: datetime
    ):
        """Update an existing run with new module data."""
        if "modules" not in run:
            run["modules"] = []

        existing_mod_idx = next(
            (
                i
                for i, m in enumerate(run["modules"])
                if m.get("module") == self.module_name
            ),
            None,
        )

        if existing_mod_idx is not None:
            mod = run["modules"][existing_mod_idx]
            # A retried run replaces the earlier result of the same test instead of repeating it.
            # The replaced attempts stay on the new result as ``previous_attempts`` (status,
            # timestamp and a short redacted cause), so a test that failed and then passed
            # keeps why it failed first.
            fresh = {_result_key(r) for r in self.results}
            replaced: Dict[Any, List[Dict[str, Any]]] = defaultdict(list)
            omitted: Dict[Any, int] = defaultdict(int)
            kept = []
            for old in mod["results"]:
                key = _result_key(old)
                if key in fresh:
                    replaced[key].extend(old.get("previous_attempts") or [])
                    omitted[key] += old.get("earlier_attempts") or 0
                    attempt = {
                        "status": old.get("status"),
                        "timestamp": old.get("timestamp"),
                    }
                    cause = _short_cause(old.get("error"), old.get("details"))
                    if cause and old.get("status") != "PASSED":
                        attempt["cause"] = cause
                    replaced[key].append(attempt)
                else:
                    kept.append(old)
            for new in self.results:
                key = _result_key(new)
                history = replaced.get(key)
                if history:
                    new["passed_on_retry"] = new.get("status") == "PASSED" and any(
                        a.get("status") != "PASSED" for a in history
                    )
                    # Only the last MAX_ATTEMPTS_KEPT attempts stay; the rest are counted.
                    dropped = max(len(history) - MAX_ATTEMPTS_KEPT, 0)
                    new["previous_attempts"] = history[dropped:]
                    if omitted[key] + dropped:
                        new["earlier_attempts"] = omitted[key] + dropped
            mod["results"] = kept
            mod["results"].extend(self.results)
            mod["playbook_logs"] = self.playbook_logs
            mod["command_type"] = self.command_type
            if self.playbook_logs:
                mod["log_issues"] = _count_log_issues(
                    self.playbook_logs
                )
            all_results = mod["results"]
            mod["summary"] = {
                "total": len(all_results),
                "passed": sum(
                    1
                    for r in all_results
                    if r["status"] == "PASSED"
                ),
                "failed": sum(
                    1
                    for r in all_results
                    if r["status"] == "FAILED"
                ),
                "skipped": sum(
                    1
                    for r in all_results
                    if r["status"] == "SKIPPED"
                ),
            }
        else:
            run["modules"].append(module_data)

        run["end_time"] = end_time.isoformat()
        all_passed = sum(
            m["summary"]["passed"] for m in run["modules"]
        )
        all_failed = sum(
            m["summary"]["failed"] for m in run["modules"]
        )
        all_skipped = sum(
            (m.get("summary") or {}).get("skipped", 0)
            for m in run["modules"]
        )
        run["summary"] = {
            "total": all_passed + all_failed + all_skipped,
            "passed": all_passed,
            "failed": all_failed,
            "skipped": all_skipped,
        }

    @staticmethod
    def _get_banner_stats(
        current_run: Optional[dict],
        passed: int,
        failed: int,
        skipped: int,
        duration: float,
    ) -> dict:
        """Get statistics for the banner display."""
        if current_run:
            run_summary = current_run.get("summary", {})
            return {
                "passed": run_summary.get("passed", passed),
                "failed": run_summary.get("failed", failed),
                "skipped": run_summary.get("skipped", skipped),
                "duration": sum(
                    m.get("duration_seconds", 0)
                    for m in current_run.get("modules", [])
                ),
            }
        return {
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
            "duration": duration,
        }

    def _print_footer(
        self,
        server_ip: str,
        json_path: str,
        html_path: str,
        passed: int,
        failed: int,
        skipped: int,
        duration: float,
    ):
        """Print report save footer."""
        status_color = "\033[92m" if failed == 0 else "\033[91m"
        reset = "\033[0m"
        width = 68
        content_width = 64
        line = "\u2500" * width

        result_plain = (
            f"{passed} passed, {failed} failed, {skipped} skipped"
        )

        json_display = (
            json_path[: content_width - 6]
            if len(json_path) > content_width - 6
            else json_path
        )
        html_display = (
            html_path[: content_width - 6]
            if len(html_path) > content_width - 6
            else html_path
        )

        print(f"\n\u250c{line}\u2510")
        print(f"\u2502  {'REPORT SAVED':<{content_width}}  \u2502")
        print(f"\u251c{line}\u2524")
        print(
            f"\u2502  {'Server:':<12}"
            f"{server_ip:<{content_width - 12}}  \u2502"
        )
        print(
            f"\u2502  {'Report ID:':<12}"
            f"{self.run_id:<{content_width - 12}}  \u2502"
        )
        dur_str = f"{duration:.2f}s"
        print(
            f"\u2502  {'Duration:':<12}"
            f"{dur_str:<{content_width - 12}}  \u2502"
        )
        result_display = (
            f"{status_color}{passed} passed{reset}, "
            f"{status_color}{failed} failed{reset}, "
            f"{skipped} skipped"
        )
        padding_len = content_width - 12 - len(result_plain)
        padding = " " * max(0, padding_len)
        print(
            f"\u2502  {'Results:':<12}"
            f"{result_display}{padding}  \u2502"
        )
        print(f"\u251c{line}\u2524")
        print(
            f"\u2502  JSON: "
            f"{json_display:<{content_width - 6}}  \u2502"
        )
        print(
            f"\u2502  HTML: "
            f"{html_display:<{content_width - 6}}  \u2502"
        )
        print(f"\u2514{line}\u2518\n")


# ── Module-Level State ───────────────────────────────────────────────────────

_current_report: Optional[TestReport] = None


def get_current_report() -> Optional[TestReport]:
    """Get the current active test report."""
    return _current_report


def set_current_report(report: TestReport):
    """Set the current active test report."""
    global _current_report  # pylint: disable=global-statement
    _current_report = report


# ── Playbook Failure Capture ─────────────────────────────────────────────────

_FAILURE_KW = [
    "fatal:", "failed: [", "CRITICAL", "PLAY RECAP",
]
# failed=0 and unreachable=0 appear in every healthy PLAY RECAP, so only a
# non-zero count marks a line as failure context.
_RECAP_FAILURE_RE = re.compile(r"(?:failed|unreachable)=[1-9]\d*", re.IGNORECASE)


def record_playbook_failure(
    module_name: str,
    report_path: str,
    report_name: str,
    server_ip: str,
    run_id: str,
    log_file: Optional[str] = None,
    command_type: str = "deploy",
):
    """Record a playbook/domain execution failure in the test report.

    Called from pipeline shell scripts when the domain playbook fails
    before pytest/verify executes. Ensures playbook failures are
    captured in the report even when no test results exist.

    Args:
        module_name:  Domain name (e.g. ``repo_manager``).
        report_path:  Directory for JSON/HTML output.
        report_name:  Base filename without extension.
        server_ip:    Target server IP address.
        run_id:      Shared run ID (e.g. CI_PIPELINE_ID).
        log_file:     Path to playbook log file with execution output.
        command_type:  Command that failed (``deploy``, ``test``, etc.).
    """
    # Record the failure even when the module already has test results: a
    # playbook can fail after some tests passed. A failure is only skipped
    # when this very failure of this target was recorded before (same run,
    # module, command, target and content), so calling this twice adds nothing
    # while another target's failure, or a different attempt, is kept.
    result_name = f"playbook_{command_type}_{module_name}"

    failure_details = ""
    failure_summary = (
        f"Playbook {command_type} failed for {module_name}"
    )
    playbook_logs = None

    if log_file and os.path.exists(log_file):
        try:
            with open(log_file, "r", encoding="utf-8") as fh:
                content = fh.read()

            clean_content = _strip_ansi(content)
            playbook_logs = clean_content

            lines = clean_content.strip().split("\n")

            # Extract lines around failure indicators for context
            context_lines: List[str] = []
            for i, log_line in enumerate(lines):
                if _RECAP_FAILURE_RE.search(log_line) or any(
                    kw.lower() in log_line.lower()
                    for kw in _FAILURE_KW
                ):
                    start = max(0, i - 2)
                    end = min(len(lines), i + 3)
                    context_lines.extend(lines[start:end])

            if context_lines:
                seen: set = set()
                unique: List[str] = []
                for ln in context_lines:
                    if ln not in seen:
                        seen.add(ln)
                        unique.append(ln)
                failure_details = "\n".join(unique)
            else:
                failure_details = "\n".join(lines[-30:])

            # Try to find a concise error line
            for log_line in reversed(lines):
                low = log_line.lower().strip()
                if any(
                    kw in low
                    for kw in ["fatal:", "failed:", "critical"]
                ):
                    failure_summary = log_line.strip()
                    break

        except (IOError, OSError):
            failure_details = (
                f"Could not read log file: {log_file}"
            )

    failure_details = failure_details or (
        f"Playbook {command_type} command failed. "
        "Check logs for details."
    )

    target = _load_report(report_path, report_name).get(
        "servers", {}
    ).get(server_ip, {})
    for run in target.get("runs", []):
        if run.get("run_id") != run_id:
            continue
        for mod in run.get("modules", []):
            if mod.get("module") != module_name:
                continue
            if any(
                r.get("test_name") == result_name
                and r.get("error") == _redact_sensitive(failure_summary)
                and r.get("details") == _redact_sensitive(failure_details)
                for r in mod.get("results", [])
            ):
                return  # This failure of this target is already in the report

    report = TestReport(
        module_name=module_name,
        report_path=report_path,
        report_name=report_name,
        server_ip=server_ip,
        run_id=run_id,
    )
    report.command_type = command_type
    report.playbook_logs = playbook_logs

    report.add_result(
        test_name=result_name,
        passed=False,
        duration=0.0,
        details=failure_details,
        error=failure_summary,
        status="FAILED",
    )

    report.save()
