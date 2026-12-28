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

# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-INPUT-001.3, CG-INPUT-001.10, CG-LOGGING-001.2
# ****

"""Runner placement and routing policy (ER-BSM-005 FR-1, HLD BSM-005-C1/C2, IF-6).

Validation, registration, preflight and CI rendering all obtain the canonical
ordered tag tuple from ``normalize_tags``, so one strict all-tags policy is
applied everywhere. Errors name the list position and the violated rule only;
tag values are never echoed.
"""

import hashlib
import json
import re
import unicodedata
from typing import Iterable, List, Optional, Sequence, Tuple

MAX_TAGS = 10
MAX_TAG_LENGTH = 64
_TAG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:+/-]*")
_FORGING = ("\u2028", "\u2029", "\u0085")

RUNNER_MODES = {
    "hosted": ("gitlab_host",),
    "external": ("external", "oim"),
}
DEFAULT_RUNNER_MODE = {"hosted": "gitlab_host", "external": "external"}


def resolve_runner_mode(gitlab_mode: str, value: Optional[str]) -> Tuple[str, Optional[str]]:
    """Return (runner_mode, error). An omitted or blank value takes the mode default."""
    allowed = RUNNER_MODES.get(gitlab_mode)
    if allowed is None:
        return "", None
    if value is None or (isinstance(value, str) and not value.strip()):
        return DEFAULT_RUNNER_MODE[gitlab_mode], None
    if not isinstance(value, str):
        return "", "gitlab_runner_mode must be a string"
    mode = value.strip()
    if mode not in allowed:
        shown = mode if mode.isidentifier() else "<invalid>"
        return "", (
            f"gitlab_runner_mode '{shown}' is not allowed with gitlab_mode "
            f"'{gitlab_mode}'; allowed: {', '.join(allowed)}"
        )
    return mode, None


def _unsafe_character(text: str) -> bool:
    """True when *text* holds a control, format or line-separator character."""
    return any(
        ch in _FORGING or unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp") for ch in text
    )


def normalize_tags(value) -> Tuple[Tuple[str, ...], List[str]]:
    """Return (canonical tags, errors) for a ``gitlab_runner_tags`` value.

    ``None``, an empty string and an empty list resolve to the empty policy.
    Values are trimmed; the operator order is kept; case-insensitive duplicates
    are rejected because GitLab treats them as one tag.
    """
    if value is None or value == "" or value == []:
        return (), []
    if not isinstance(value, list):
        return (), ["gitlab_runner_tags must be a list of strings"]
    errors: List[str] = []
    if len(value) > MAX_TAGS:
        errors.append(
            f"gitlab_runner_tags has {len(value)} entries; at most {MAX_TAGS} are allowed"
        )
    tags: List[str] = []
    seen = set()
    for index, raw in enumerate(value):
        where = f"gitlab_runner_tags[{index}]"
        if not isinstance(raw, str):
            errors.append(f"{where} must be a string")
            continue
        if _unsafe_character(raw):
            errors.append(f"{where} contains a control or line-separator character")
            continue
        tag = raw.strip()
        if not tag:
            errors.append(f"{where} is empty")
        elif len(tag) > MAX_TAG_LENGTH:
            errors.append(f"{where} is longer than {MAX_TAG_LENGTH} characters")
        elif not _TAG_RE.fullmatch(tag):
            errors.append(
                f"{where} must start with a letter or digit and contain only "
                "letters, digits and . _ : + / -"
            )
        elif tag.lower() in seen:
            errors.append(f"{where} duplicates an earlier tag")
        else:
            seen.add(tag.lower())
            tags.append(tag)
    return (tuple(tags) if not errors else ()), errors


def fingerprint(tags: Sequence[str]) -> str:
    """Non-secret, order-sensitive identifier of a canonical tag policy."""
    digest = hashlib.sha256(json.dumps(list(tags), separators=(",", ":")).encode("utf-8"))
    return digest.hexdigest()[:16]


def run_untagged(tags: Sequence[str]) -> bool:
    """Untagged jobs are accepted only by the empty (compatible) policy (HLD D5, D6)."""
    return not tags


def missing_tags(tags: Sequence[str], runner_tags: Iterable[str]) -> List[str]:
    """Configured tags the Runner does not carry; exact string comparison only."""
    present = set(runner_tags or ())
    return [tag for tag in tags if tag not in present]


def is_eligible(tags: Sequence[str], runner_tags: Iterable[str]) -> bool:
    """All-tags predicate: the Runner carries every configured tag (HLD D3)."""
    return not missing_tags(tags, runner_tags)


def policy_summary(gitlab_mode: str, runner_mode: str, tags: Sequence[str]) -> dict:
    """The canonical policy record handed to every consumer (IF-6)."""
    return {
        "gitlab_mode": gitlab_mode,
        "runner_mode": runner_mode,
        "tags": list(tags),
        "tag_count": len(tags),
        "run_untagged": run_untagged(tags),
        "fingerprint": fingerprint(tags),
    }
