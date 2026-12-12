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
State of the installed Build Stream API certificate (ER-BSM-006 FR-1.2).

The run generates a certificate only when neither the certificate nor the key
is installed. An installed certificate is never regenerated: when it lacks a
required identity (or is otherwise unusable) the run stops before any change
and tells the operator to remove the certificate and key and rerun.

Identities are verified with ``openssl x509 -checkhost`` and ``-checkip``; a
text search of the SAN list cannot match an IPv6 literal, which openssl prints
in expanded form. Only public material is read: the key is compared through
its public key and is never printed.
"""

import os
import subprocess  # nosec B404 - fixed openssl argv, no shell
from typing import Callable, Dict, Iterable, List, Optional, Sequence

STATE_ABSENT = "absent"
STATE_OK = "ok"
STATE_INVALID = "invalid"

# Consumers that pin the API certificate. The GitLab runner receives it as the
# CI/CD variable BSM_API_CERT, which the execute step pushes again; the
# playbook watcher does not call the API and holds no copy.
HOLDERS = ("the GitLab runner (CI/CD variable BSM_API_CERT, refreshed by the execute step)",)
# Warn this long before the stop threshold (ER-BSM-006 FR-1.2, Package A).
EXPIRY_WARN_SECONDS = 60 * 86400
# Same 30-day window as the earlier renewal policy; the run now stops instead
# of regenerating, so the operator replaces the certificate before it expires.
EXPIRY_WINDOW_SECONDS = 2592000

Runner = Callable[[Sequence[str]], "subprocess.CompletedProcess"]


def run_openssl(argv: Sequence[str]) -> "subprocess.CompletedProcess":
    """Run openssl with a fixed argument vector and capture text output."""
    return subprocess.run(  # nosec B603 - argv list, no shell
        list(argv), capture_output=True, text=True, check=False, timeout=30
    )


def _matches(result) -> bool:
    """True when an openssl -checkhost/-checkip result reports a match."""
    output = f"{result.stdout or ''}{result.stderr or ''}"
    return result.returncode == 0 and "does match" in output and "NOT match" not in output


def missing_identities(
    cert_path: str, dns: Iterable[str], ips: Iterable[str], runner: Runner = run_openssl
) -> List[str]:
    """Return the required identities the certificate does not carry."""
    missing = []
    for name in dns:
        result = runner(["openssl", "x509", "-noout", "-in", cert_path, "-checkhost", name])
        if not _matches(result):
            missing.append(name)
    for address in ips:
        result = runner(["openssl", "x509", "-noout", "-in", cert_path, "-checkip", address])
        if not _matches(result):
            missing.append(address)
    return missing


def fingerprint(cert_path: str, runner: Runner = run_openssl) -> str:
    """Return the SHA-256 fingerprint of the certificate, or an empty string."""
    result = runner(["openssl", "x509", "-noout", "-fingerprint", "-sha256", "-in", cert_path])
    if result.returncode != 0 or "=" not in (result.stdout or ""):
        return ""
    return result.stdout.strip().split("=", 1)[1].strip()


def key_matches(cert_path: str, key_path: str, runner: Runner = run_openssl) -> bool:
    """True when the key belongs to the certificate (public keys compared)."""
    cert_pub = runner(["openssl", "x509", "-noout", "-pubkey", "-in", cert_path])
    key_pub = runner(["openssl", "pkey", "-pubout", "-in", key_path])
    return (
        cert_pub.returncode == 0 and key_pub.returncode == 0
        and bool(cert_pub.stdout.strip())
        and cert_pub.stdout.strip() == key_pub.stdout.strip()
    )


def is_server_leaf(cert_path: str, runner: Runner = run_openssl) -> bool:
    """True when the certificate is CA:FALSE with serverAuth usage (a TLS server leaf).

    Certificates from earlier releases are CA:TRUE without serverAuth; clients
    that pin a CA:TRUE certificate would trust anything its key signs.
    """
    result = runner(
        ["openssl", "x509", "-noout", "-ext", "basicConstraints,extendedKeyUsage", "-in", cert_path]
    )
    output = result.stdout or ""
    return (
        result.returncode == 0
        and "CA:FALSE" in output
        and "TLS Web Server Authentication" in output
    )


def expires_within(cert_path: str, seconds: int, runner: Runner = run_openssl) -> bool:
    """True when the certificate expires within *seconds* (or cannot be read)."""
    result = runner(["openssl", "x509", "-noout", "-checkend", str(seconds), "-in", cert_path])
    return result.returncode != 0


def expires_soon(cert_path: str, runner: Runner = run_openssl) -> bool:
    """True when the certificate expires within the stop window (30 days)."""
    return expires_within(cert_path, EXPIRY_WINDOW_SECONDS, runner)


def certificate_state(  # pylint: disable=too-many-arguments
    cert_path: str,
    key_path: str,
    dns: Iterable[str],
    ips: Iterable[str],
    runner: Runner = run_openssl,
    exists: Callable[[str], bool] = os.path.exists,
) -> Dict[str, object]:
    """
    Classify the installed certificate.

    Returns a dictionary with ``state`` (``absent``, ``ok`` or ``invalid``),
    ``missing`` (identities the certificate lacks), ``reasons`` (other
    problems) and ``fingerprint`` (SHA-256 of the installed certificate).
    """
    cert_exists, key_exists = exists(cert_path), exists(key_path)
    if not cert_exists and not key_exists:
        return {"state": STATE_ABSENT, "missing": [], "reasons": [], "warnings": [], "fingerprint": ""}
    reasons: List[str] = []
    warnings: List[str] = []
    missing: List[str] = []
    print_ = ""
    if not cert_exists:
        reasons.append(f"the certificate {cert_path} is missing but the key is installed")
    elif not key_exists:
        reasons.append(f"the key {key_path} is missing but the certificate is installed")
    else:
        print_ = fingerprint(cert_path, runner)
        missing = missing_identities(cert_path, dns, ips, runner)
        if not key_matches(cert_path, key_path, runner):
            reasons.append("the key does not belong to the certificate")
        if not is_server_leaf(cert_path, runner):
            reasons.append(
                "the certificate is not a TLS server leaf (CA:TRUE or no serverAuth usage, "
                "as issued by an earlier release)"
            )
        if expires_soon(cert_path, runner):
            reasons.append("the certificate expires within 30 days or cannot be read")
        elif expires_within(cert_path, EXPIRY_WARN_SECONDS, runner):
            warnings.append(
                "the API certificate expires within 60 days. The run stops at 30 days before "
                f"expiry, so replace it before then: remove {cert_path} and {key_path} on the "
                "OIM and rerun Build Stream, then refresh the GitLab runner as the run reports."
            )
    state = STATE_INVALID if (missing or reasons) else STATE_OK
    return {"state": state, "missing": missing, "reasons": reasons, "warnings": warnings,
            "fingerprint": print_}


def cleanup_message(
    state: Dict[str, object], cert_path: str, key_path: str, holders: Optional[Iterable[str]] = None
) -> str:
    """Return the stop message for an installed certificate the run will not regenerate."""
    parts = ["The installed Build Stream API certificate cannot be used and is not regenerated."]
    missing = list(state.get("missing") or [])
    if missing:
        parts.append(f"It lacks the required identities: {', '.join(missing)}.")
    for reason in state.get("reasons") or []:
        parts.append(f"Problem: {reason}.")
    if state.get("fingerprint"):
        parts.append(f"Current SHA-256 fingerprint: {state['fingerprint']}.")
    parts.append(
        f"To replace it, remove {cert_path} and {key_path} on the OIM and rerun Build Stream; "
        "the rerun generates a certificate with every required identity."
    )
    parts.append(
        "After the rerun, the execute step refreshes the holders of the old certificate and "
        f"publishes the hostname URL only once they match: {', '.join(holders or HOLDERS)}."
    )
    parts.append("Nothing was changed and no hostname URL was written.")
    return " ".join(parts)
