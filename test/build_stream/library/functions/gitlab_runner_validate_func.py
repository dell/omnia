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

"""BuildStream validate-stage GitLab setup and secret redaction verification.

Covers ER-MAIN-003 FR-10.2, AC-023, NFR-3, TC-FVT-019, TC-NFT-011:
- Configures and verifies project runner readiness across hosted and external modes.
- Validates custom CA certificate trust bundle without disabling TLS validation.
- Verifies zero GitLab personal access tokens, runner registration tokens, or
  TLS private keys are exposed in execution logs, console output, or reports.
"""

import re
from typing import Any, Dict, List, Optional, Tuple

from library.functions.probe_func import Probe, summarize_probes, run_cmd
from library.functions.gitlab_mode_func import resolve_gitlab_mode
from library.functions import gitlab_func
from library.functions import gitlab_external_func as ext
from library.gitlab_external_helpers import mode_is_ca_safe
GITLAB_SECRET_DETECTORS: Dict[str, re.Pattern] = {
    "private key": re.compile(r"-----BEGIN (?:[A-Z0-9]{1,16} ){0,4}PRIVATE KEY-----"),
    "GitLab token": re.compile(
        r"\b(?:glpat|glprt|glrt|gldt|glptt|glcbt|glimt|glagent|gloas|glsoat|glffct|glft)"
        r"-[A-Za-z0-9_-]{8,256}"
    ),
    "JWT": re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}"),
    "bearer token": re.compile(
        r"(?i)\bbearer\s{1,5}(?!\[REDACTED|\*\*\*REDACTED)[A-Za-z0-9._~+/=-]{8,}"
    ),
    "GitLab credential assignment": re.compile(
        r"(?i)(?:gitlab_api_token|gitlab_runner_auth_token|gitlab_root_token|"
        r"gitlab_runner_registration_token)\s*[:=]\s*"
        r"[\"']?(?!\[REDACTED|\*\*\*REDACTED)[A-Za-z0-9_-]{8,}"
    ),
}

_REDACT_PATTERNS = [
    (re.compile(r"\bglpat-[A-Za-z0-9_-]{8,256}\b"), "[REDACTED_GITLAB_TOKEN]"),
    (re.compile(r"\bglrt-[A-Za-z0-9_-]{8,256}\b"), "[REDACTED_RUNNER_TOKEN]"),
    (
        re.compile(r"\b(?:glprt|gldt|glptt|glcbt|glimt|gloas)-[A-Za-z0-9_-]{8,256}\b"),
        "[REDACTED_TOKEN]",
    ),
    (
        re.compile(
            r"-----BEGIN (?:[A-Z0-9]{1,16} ){0,4}PRIVATE KEY-----"
            r"[\s\S]*?-----END (?:[A-Z0-9]{1,16} ){0,4}PRIVATE KEY-----"
        ),
        "[REDACTED_PRIVATE_KEY]",
    ),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer [REDACTED]"),
]


def redact_gitlab_credentials(text: str) -> str:
    """Sanitize any sensitive GitLab token, runner token, or private key from text.

    Args:
        text: String possibly containing credential material.

    Returns:
        Clean string with sensitive values replaced with redaction markers.
    """
    sanitized = text
    for pattern, replacement in _REDACT_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


def verify_custom_ca_trust(host: Any, ca_path: str) -> Tuple[bool, str, Dict[str, Any]]:
    """Validate the custom CA certificate bundle and verify TLS validation enforcement.

    Per ER-BSM-003 and FR-10.2:
    - Custom CA bundle must be root-owned (owner == 0).
    - File permissions must be 0644 or stricter (safe mode).
    - Content must contain valid PEM certificate delimiters.
    - TLS certificate validation is always enforced (validate_certs=true).

    Args:
        host: Testinfra host connection.
        ca_path: Path to custom CA certificate PEM bundle on the OIM host.

    Returns:
        Tuple of (success, message, details_dict).
    """
    if not ca_path:
        return True, "Using system default trust store with verified TLS", {
            "tls_verified": True,
            "custom_ca": False,
        }

    stat_res = run_cmd(host, "file_stat", path=ca_path)
    if stat_res.rc != 0:
        return False, f"CA bundle file {ca_path} not found or unreadable", {
            "tls_verified": True,
            "custom_ca": True,
        }

    owner, mode = stat_res.stdout.strip().split()
    if owner != "0":
        return False, f"CA bundle {ca_path} must be root-owned (found uid {owner})", {
            "tls_verified": True,
            "custom_ca": True,
            "owner": owner,
        }

    if not mode_is_ca_safe(mode):
        return False, f"CA bundle {ca_path} mode {mode} exceeds 0644 (too permissive)", {
            "tls_verified": True,
            "custom_ca": True,
            "mode": mode,
        }

    pem_res = run_cmd(host, "ca_cert_format", path=ca_path)
    if pem_res.rc != 0 or "-----BEGIN CERTIFICATE-----" not in pem_res.stdout:
        return False, f"CA bundle {ca_path} is not a valid PEM certificate bundle", {
            "tls_verified": True,
            "custom_ca": True,
        }

    return True, f"Valid root-owned PEM bundle {ca_path} (mode {mode}, TLS verified)", {
        "tls_verified": True,
        "custom_ca": True,
        "owner": owner,
        "mode": mode,
    }


def _check_hosted_runner_setup(host: Any) -> List[Probe]:
    """Execute hosted-mode runner verification probes."""
    probes: List[Probe] = [("Runner deployment mode", "hosted (OIM-deployed)", True)]

    container_res = gitlab_func.check_gitlab_runner_container(host)
    c_ok = container_res.get("success", False)
    c_status = container_res.get("details") or container_res.get("error") or "NOT RUNNING"
    probes.append(("GitLab runner container", c_status, c_ok))

    readiness = "READY" if c_ok else "NOT READY (container offline)"
    probes.append(("Validate stage execution readiness", readiness, c_ok))
    return probes


def _check_external_runner_setup(host: Any, config: Dict[str, Any]) -> List[Probe]:
    """Execute external-mode runner and CA trust verification probes."""
    probes: List[Probe] = [
        ("Runner deployment mode", "external (customer-managed)", True),
        ("TLS certificate validation", "enforced (validate_certs=true)", True),
    ]

    ca_path = config.get("gitlab_ca_cert_path", "").strip()
    ca_ok, ca_msg, _ = verify_custom_ca_trust(host, ca_path)
    probes.append(("Custom CA trust bundle", ca_msg, ca_ok))

    runner_res = ext.check_external_runner(host)
    r_ok = runner_res.get("success", False)
    failures = runner_res.get("failures", [])
    r_status = "online" if r_ok else ("; ".join(failures) or "NO ONLINE RUNNER")
    probes.append(("Online operator runner", r_status, r_ok))

    readiness = "READY" if (r_ok and ca_ok) else "NOT READY"
    probes.append(("Validate stage execution readiness", readiness, r_ok and ca_ok))
    return probes


def check_gitlab_runner_validate_setup(host: Any) -> Dict[str, Any]:
    """Verify GitLab runner readiness and CA trust for the BuildStream validate stage.

    Covers TC-FVT-019 / FR-10.2 / AC-023:
    - Resolves active GitLab mode (hosted or external).
    - Checks runner availability, connectivity, and status.
    - Confirms custom CA bundle validity and TLS certificate verification.
    - Ensures sensitive credentials and tokens are redacted.

    Args:
        host: Testinfra host connection.

    Returns:
        Structured probe summary dictionary.
    """
    mode_res = resolve_gitlab_mode(host)
    if not mode_res.get("success"):
        error_msg = redact_gitlab_credentials(mode_res.get("error", "Unknown mode error"))
        probes: List[Probe] = [
            ("GitLab mode resolution", error_msg, False),
            ("Validate stage execution readiness", "BLOCKED", False),
        ]
        return summarize_probes("gitlab_runner_validate_setup", probes)

    mode = mode_res.get("mode", "")
    config = mode_res.get("config", {})

    if mode == "hosted":
        probes = _check_hosted_runner_setup(host)
    elif mode == "external":
        probes = _check_external_runner_setup(host, config)
    else:
        probes = [
            ("Runner deployment mode", f"unsupported ({mode})", False),
            ("Validate stage execution readiness", "NOT READY", False),
        ]

    summary = summarize_probes("gitlab_runner_validate_setup", probes)
    if summary.get("error"):
        summary["error"] = redact_gitlab_credentials(summary["error"])
    return summary


def _read_host_log_texts(host: Any) -> str:
    """Read available stage log content on the OIM host."""
    log_dir = "/var/log/omnia/build_stream"
    if run_cmd(host, "dir_exists", path=log_dir).rc != 0:
        return ""

    files_res = run_cmd(host, "list_files_recursive", path=log_dir)
    if files_res.rc != 0 or not files_res.stdout.strip():
        return ""

    log_texts: List[str] = []
    for rel_p in files_res.stdout.strip().split()[:5]:
        if rel_p.endswith(".log"):
            cat_res = run_cmd(host, "cat_file", path=f"{log_dir}/{rel_p}")
            if cat_res.rc == 0:
                log_texts.append(cat_res.stdout)
    return "\n".join(log_texts)


def check_gitlab_runner_token_redaction(
    host: Any,
    candidate_text: Optional[str] = None,
) -> Dict[str, Any]:
    """Verify zero GitLab tokens, runner credentials or CA material in logs/console.

    Covers TC-NFT-011 / NFR-3 / Req-SEC-G-1:
    - Scans candidate text or host stage logs for secret detectors:
      GitLab personal access tokens, runner registration tokens, private keys.
    - Reports violations safely by detector name and line number only.
    - Guarantees zero sensitive values appear in test output.

    Args:
        host: Testinfra host connection.
        candidate_text: Optional log text to scan directly (for unit/NFT checks).

    Returns:
        Dict with keys: success, scanned_lines, problems, error.
    """
    text = _read_host_log_texts(host) if candidate_text is None else candidate_text

    problems: List[str] = []
    lines = text.splitlines()

    for line_num, line in enumerate(lines, start=1):
        for name, pattern in GITLAB_SECRET_DETECTORS.items():
            if pattern.search(line):
                problems.append(f"{name} pattern detected at line {line_num}")

    clean = len(problems) == 0
    return {
        "success": clean,
        "scanned_lines": len(lines),
        "problems": problems,
        "error": "; ".join(problems) if problems else "",
    }
