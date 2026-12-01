# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
#  Licensed under the Apache License, Version 2.0 (the "License");
#  you may not use this file except in compliance with the License.
#  You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.
# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-CONFIG-001.5, CG-INPUT-001.5
# ****

"""Classify regctl push failures, back off between retries and apply ``tag_policy``.

The helpers are pure functions so they can be unit tested without a registry.
No raw regctl output is ever returned: a failure is reduced to one error class,
and every class has one fixed remediation text that contains no credential.
"""

from __future__ import annotations

import re

TRANSIENT_CLASSES = frozenset({"timeout", "unavailable"})
BACKOFF_CAP_SECONDS = 60

# Ordered: the first matching pattern wins. "unavailable" covers HTTP 429 and 5xx
# and is checked before "timeout" so that a 504 is retried as a server error.
ERROR_PATTERNS = (
    ("immutable_tag", re.compile(r"immutab|\b412\b", re.IGNORECASE)),
    ("tls", re.compile(r"x509|certificate|tls:|ssl", re.IGNORECASE)),
    ("dns", re.compile(r"no such host|name resolution|dns", re.IGNORECASE)),
    ("auth", re.compile(r"\b401\b|unauthori[sz]ed|authentication required", re.IGNORECASE)),
    ("forbidden", re.compile(r"\b403\b|forbidden|denied", re.IGNORECASE)),
    ("not_found", re.compile(
        r"\b404\b|not found|name unknown|manifest unknown|empty challenge header", re.IGNORECASE)),
    ("quota", re.compile(r"\b507\b|quota|insufficient storage|no space", re.IGNORECASE)),
    ("unavailable", re.compile(
        r"\b429\b|too many requests|\b5\d\d\b|bad gateway|service unavailable|gateway timeout", re.IGNORECASE)),
    ("timeout", re.compile(r"timeout|timed out|deadline exceeded", re.IGNORECASE)),
    ("connect", re.compile(
        r"connection refused|connection reset|no route to host|network is unreachable|eof", re.IGNORECASE)),
)

REMEDIATIONS = {
    "dns": "Check registry_hostname and the DNS configuration of the OIM.",
    "connect": "Check that the registry is reachable from the OIM on registry_port.",
    "tls": "Trust the registry CA on the OIM, or set external_oci_registry.tls_verify to false in a lab.",
    "auth": "Check oci_registry_username and oci_registry_password.",
    "forbidden": "Grant the robot account push permission on the Harbor project.",
    "not_found": "Create the Harbor project or fix external_oci_registry.namespace_name.",
    "quota": "Free space or raise the storage quota of the Harbor project.",
    "immutable_tag": "Disable tag immutability for the project, or build a new tag.",
    "timeout": "Raise external_oci_registry.timeout_seconds or check the registry load.",
    "unavailable": "The registry kept returning HTTP 429 or 5xx. Retry later or raise retry_count.",
    "tag_exists": "Remove the tag in Harbor, or set tag_policy to overwrite.",
    "digest_mismatch": "The remote digest differs from the local digest. Retry the build.",
    "unknown": "Check the registry logs.",
}


def classify_error(text: str) -> str:
    """Return the error class of a regctl failure.

    Args:
        text: The stderr text of the failed regctl command.

    Returns:
        One of the keys of ``REMEDIATIONS`` other than ``tag_exists`` and
        ``digest_mismatch``; ``unknown`` when no pattern matches.
    """
    for name, pattern in ERROR_PATTERNS:
        if pattern.search(text or ""):
            return name
    return "unknown"


def is_transient(error_class: str) -> bool:
    """Return True when a failure of this class is worth retrying.

    Args:
        error_class: The class returned by ``classify_error``.

    Returns:
        True for HTTP 429, 5xx and timeouts only.
    """
    return error_class in TRANSIENT_CLASSES


def backoff_delay(attempt: int, base_seconds: float) -> float:
    """Return the exponential backoff delay before the next attempt.

    Args:
        attempt: Zero-based number of the attempt that just failed.
        base_seconds: Delay after the first failure.

    Returns:
        ``base_seconds * 2 ** attempt``, capped at ``BACKOFF_CAP_SECONDS``.
    """
    return min(float(BACKOFF_CAP_SECONDS), base_seconds * (2 ** max(attempt, 0)))


def tag_action(tag_policy: str, is_os_tag: bool, remote_digest: str, local_digest: str) -> str:
    """Decide what to do with a tag under ``tag_policy``.

    Args:
        tag_policy: ``overwrite`` or ``fail_if_exists``.
        is_os_tag: True for the OS-version tag, which is never blocked.
        remote_digest: Digest the tag resolves to in the registry, empty when absent.
        local_digest: Digest of the local image.

    Returns:
        ``push`` to copy the tag, ``skip`` when it already holds the local
        digest, or ``fail`` when it holds a different digest.
    """
    if is_os_tag or tag_policy != "fail_if_exists" or not remote_digest:
        return "push"
    return "skip" if remote_digest == local_digest else "fail"
