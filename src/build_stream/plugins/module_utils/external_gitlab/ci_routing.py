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
# Applicable rules used: CG-INPUT-001.10, CG-PATH-001.1, CG-LOGGING-001.2
# ****

"""Render the routing tags into the managed CI documents and prove coverage
(ER-BSM-005 FR-4, HLD BSM-005-C5, D15, IF-5, IF-9).

GitLab schedules every job, including generated child-pipeline jobs, by that
job's own tags, so the canonical tags go into the ``default`` block of every
managed document that defines Runner-executed jobs. The tag list is written with
a JSON serializer (JSON is valid YAML flow syntax), never interpolated as text.
Validation parses the rendered YAML and fails on any uncovered document or any
job-level ``tags`` key; errors name the document and job, never variable values.
"""

import json
import re
from typing import Dict, List, Sequence, Tuple

import yaml

# Documents that define Runner-executed jobs (IF-9). Trigger jobs run without a
# Runner and are excluded; the parent .gitlab-ci.yml holds trigger jobs only.
ROUTED_DOCUMENTS = (
    ".gitlab-ci-build.yml",
    ".gitlab-ci-cadence.yml",
    ".gitlab-ci-deploy.yml",
    ".gitlab-ci-deploy-child-template.yml",
    ".gitlab-ci-cleanup.yml",
    ".gitlab-ci-cleanup-child-template.yml",
)
GLOBAL_KEYWORDS = frozenset(
    (
        "default",
        "include",
        "stages",
        "variables",
        "workflow",
        "spec",
        "image",
        "services",
        "cache",
        "before_script",
        "after_script",
    )
)
_DEFAULT_LINE = re.compile(r"^default:[ \t]*(#.*)?$", re.MULTILINE)


class RoutingError(ValueError):
    """Raised when rendering or coverage validation fails; text is sanitized."""


def _safe_name(name: str) -> str:
    """Printable, bounded job or document name for diagnostics."""
    text = "".join(ch for ch in str(name) if ch.isprintable())
    return text[:80] or "<unnamed>"


def render(name: str, text: str, tags: Sequence[str]) -> str:
    """Return *text* with ``default.tags`` set to *tags* for a routed document."""
    if not tags or name not in ROUTED_DOCUMENTS:
        return text
    line = "  tags: " + json.dumps(list(tags), ensure_ascii=True)
    matches = list(_DEFAULT_LINE.finditer(text))
    if len(matches) > 1:
        raise RoutingError(f"{_safe_name(name)} declares more than one default block")
    if not matches:
        return text.rstrip("\n") + "\n\ndefault:\n" + line + "\n"
    end = matches[0].end()
    return text[:end] + "\n" + line + text[end:]


def _jobs(document: Dict) -> Dict[str, Dict]:
    return {
        key: value
        for key, value in document.items()
        if key not in GLOBAL_KEYWORDS and isinstance(value, dict)
    }


def validate(name: str, text: str, tags: Sequence[str]) -> Dict[str, int]:
    """Parse a rendered document and prove its routing; returns job counts."""
    label = _safe_name(name)
    try:
        document = yaml.safe_load(text)
    except yaml.YAMLError:
        raise RoutingError(f"{label} is not valid YAML") from None
    if not isinstance(document, dict):
        raise RoutingError(f"{label} is not a CI document")
    jobs = _jobs(document)
    for job, body in jobs.items():
        if "tags" in body:
            raise RoutingError(f"{label}: job '{_safe_name(job)}' declares its own tags")
    runner_jobs = [
        job for job, body in jobs.items() if "trigger" not in body and not job.startswith(".")
    ]
    default_tags = (
        (document.get("default") or {}).get("tags")
        if isinstance(document.get("default"), dict)
        else None
    )
    if name not in ROUTED_DOCUMENTS:
        if runner_jobs:
            raise RoutingError(f"{label} defines Runner-executed jobs but is not routed")
        if default_tags is not None:
            raise RoutingError(f"{label} must not declare default tags")
    elif tags and default_tags != list(tags):
        raise RoutingError(f"{label} does not carry the routing tags in default")
    elif not tags and default_tags is not None:
        raise RoutingError(f"{label} declares default tags although the policy is empty")
    return {"runner_jobs": len(runner_jobs), "trigger_jobs": len(jobs) - len(runner_jobs)}


def render_all(sources: Dict[str, str], tags: Sequence[str]) -> Tuple[Dict[str, str], List[Dict]]:
    """Render and validate the complete managed set before any write (FR-5)."""
    missing = [doc for doc in ROUTED_DOCUMENTS if doc not in sources]
    if missing:
        raise RoutingError("managed CI document(s) missing: " + ", ".join(missing))
    rendered, report = {}, []
    for name in sorted(sources):
        rendered[name] = render(name, sources[name], tags)
        counts = validate(name, rendered[name], tags)
        report.append({"document": name, "routed": name in ROUTED_DOCUMENTS, **counts})
    return rendered, report
