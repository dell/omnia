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
# Applicable rules used: CG-SECRETS-001.5, CG-SECRETS-001.7, CG-CERT-001.1,
# CG-CICD-001.2, CG-API-001.2, CG-LOGGING-001.2
# ****

"""Ownership-aware reconciliation of the OIM Runner record (ER-BSM-005 FR-2, FR-5).

Only Runner IDs that the setup journal proves Omnia owns are reused, updated or
deleted. A same-named Runner that the journal does not prove is an unowned
collision and stops setup without any change. The one-time authentication token
is returned only when a Runner is created; it is never put in an error.
"""

from typing import Any, Dict, List, Optional, Sequence

from ansible.module_utils.external_gitlab.gitlab_client import GitLabClient

PAGE_SIZE = 100
MAX_PAGES = 10


class RecordError(Exception):
    """Fail-closed lifecycle error with a sanitized message."""


def desired_attributes(
    description: str, tags: Sequence[str], access_level: str, locked: bool
) -> Dict[str, Any]:
    """The explicit Runner registration policy (HLD D6, D7, D13)."""
    return {
        "description": description,
        "tag_list": list(tags),
        "run_untagged": not tags,
        "locked": locked,
        "access_level": access_level,
        "paused": False,
    }


def drift(current: Dict[str, Any], desired: Dict[str, Any]) -> List[str]:
    """Attribute names whose current value differs from the desired policy."""
    changed = []
    for key, want in desired.items():
        have = current.get(key)
        if key == "tag_list":
            if sorted(have or []) != sorted(want):
                changed.append(key)
        elif have != want:
            changed.append(key)
    return changed


def project_runners(client: GitLabClient, project_id: str) -> List[Dict[str, Any]]:
    """All project-type Runners of the project (bounded pagination)."""
    runners: List[Dict[str, Any]] = []
    for page in range(1, MAX_PAGES + 1):
        _, data = client.get(
            f"/projects/{project_id}/runners?type=project_type&per_page={PAGE_SIZE}&page={page}"
        )
        if not isinstance(data, list):
            raise RecordError("GitLab returned an unexpected project Runner list.")
        runners.extend(r for r in data if isinstance(r, dict) and isinstance(r.get("id"), int))
        if len(data) < PAGE_SIZE:
            return runners
    raise RecordError("The project has more Runners than Omnia inspects; remove unused Runners.")


def _create(client: GitLabClient, project_id: str, desired: Dict[str, Any]) -> Dict[str, Any]:
    """Register one project Runner; returns its id and one-time token."""
    body = dict(desired, runner_type="project_type", project_id=int(project_id))
    _, created = client.request("POST", "/user/runners", body=body, ok=(201,), retry=False)
    if (
        not isinstance(created, dict)
        or not isinstance(created.get("id"), int)
        or not str(created.get("token", "")).startswith("glrt-")
    ):
        raise RecordError("GitLab did not return a usable Runner authentication token.")
    return created


def reconcile(
    client: GitLabClient,
    project_id: str,
    desired: Dict[str, Any],
    owned_ids: Sequence[int],
    local_token: str,
) -> Dict[str, Any]:
    """Create or reconcile the one owned Runner; returns a sanitized result plus token."""
    named = [
        r
        for r in project_runners(client, project_id)
        if r.get("description") == desired["description"]
    ]
    if any(r["id"] not in owned_ids for r in named):
        raise RecordError("unowned_collision")
    existing = []
    for runner_id in owned_ids:
        status, data = client.get(f"/runners/{int(runner_id)}", ok=(200, 404))
        if status == 200 and isinstance(data, dict):
            existing.append(data)
    keep: Optional[Dict[str, Any]] = existing[0] if existing and local_token else None
    result: Dict[str, Any] = {"deleted_ids": [], "previous": {}, "drift": [], "token": ""}
    for runner in existing:
        if runner is keep:
            continue
        # Owned, but its token is lost or it is a duplicate: remove it (owned only).
        client.request("DELETE", f"/runners/{int(runner['id'])}", ok=(200, 204, 404))
        result["deleted_ids"].append(int(runner["id"]))
    present = [int(r["id"]) for r in existing]
    result["stale_ids"] = [int(i) for i in owned_ids if int(i) not in present]
    if keep is not None:
        changed = drift(keep, desired)
        result.update(
            runner_id=int(keep["id"]),
            drift=changed,
            action="reconciled" if changed else "unchanged",
        )
        if changed:
            result["previous"] = {key: keep.get(key) for key in desired}
            client.request("PUT", f"/runners/{int(keep['id'])}", body=desired, ok=(200,))
        return result
    created = _create(client, project_id, desired)
    result.update(runner_id=created["id"], action="created", token=created["token"])
    return result
