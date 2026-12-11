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
# Applicable rules used: CG-CONFIG-001.5, CG-INPUT-001.5, CG-INPUT-001.3
# ****

"""Decisions for deleting a run's local OCI images, and the active-run owner files.

Everything here is a pure function so the behavior matrix (TC-UT-014, TC-UT-015)
and the guard (FR-2.3) can be tested without a registry. The helpers never
delete by digest alone: callers delete tags by name and remove a manifest only
when no remaining tag resolves to it.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import subprocess
import time

RUN_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
NOT_RETAINED_WARNING = (
    "WARNING: no external registry is configured, so the OCI image of {fg} is deleted "
    "from the local registry and is not retained after this run."
)
PUSH_FAILED_WARNING = (
    "WARNING: the push of {fg} to the external registry did not complete, so its local "
    "OCI images are retained."
)
PACKAGING_FAILED_WARNING = (
    "WARNING: OCI packaging of {fg} did not complete, so its local OCI images are retained."
)


def decide_group(flag: bool, ext_enabled: bool, result: dict) -> dict:
    """Decide what to do with the local OCI images of one functional group.

    Args:
        flag: ``delete_local_registry_images_after_build``.
        ext_enabled: True when ``external_oci_registry`` is set.
        result: The recorded OCI result of the group (``oci_publish_results`` entry).

    Returns:
        A dict with ``action`` (``delete`` or ``keep``), ``retained`` (True, False
        or None when the section only holds an error) and ``warning``.
    """
    if not result.get("digest"):
        return {"action": "keep", "retained": None,
                "warning": PACKAGING_FAILED_WARNING if flag else ""}
    if not flag:
        return {"action": "keep", "retained": True, "warning": ""}
    if not ext_enabled:
        return {"action": "delete", "retained": False, "warning": NOT_RETAINED_WARNING}
    if result.get("registry_mode") == "external" and not result.get("error"):
        return {"action": "delete", "retained": True, "warning": ""}
    return {"action": "keep", "retained": True, "warning": PUSH_FAILED_WARNING}


def apply_outcome(result: dict, decision: dict, removed: bool) -> dict:
    """Return the OCI result after the deletion outcome is known.

    Args:
        result: The recorded OCI result of the group.
        decision: The decision from ``decide_group``.
        removed: True when every tag of the group was removed from the local registry.

    Returns:
        A copy of the result with ``retained`` set and, when the local images are
        gone, without ``reference``. Images that could not be removed stay retained.
    """
    updated = dict(result)
    if decision["retained"] is not None:
        updated["retained"] = decision["retained"]
    if decision["action"] == "delete" and removed:
        updated.pop("reference", None)
    elif decision["action"] == "delete":
        updated["retained"] = True
    return updated


def plan(flag: bool, ext_enabled: bool, results: dict) -> dict:
    """Decide every functional group and whether the shared base image may go.

    Args:
        flag: ``delete_local_registry_images_after_build``.
        ext_enabled: True when ``external_oci_registry`` is set.
        results: ``oci_publish_results`` keyed by functional group.

    Returns:
        A dict with ``decisions`` per group, ``retention_warnings`` and ``delete_base``,
        which is True only when every group of the run is deleted.
    """
    decisions = {fg: decide_group(flag, ext_enabled, res) for fg, res in results.items()}
    warnings = [d["warning"].format(fg=fg) for fg, d in decisions.items() if d["warning"]]
    delete_base = bool(decisions) and all(d["action"] == "delete" for d in decisions.values())
    return {"decisions": decisions, "retention_warnings": warnings, "delete_base": delete_base}


def register_run(owner_dir: str, run_id: str) -> str:
    """Write the owner file of a running Image Build Manager run.

    Args:
        owner_dir: Directory holding one owner file per active run.
        run_id: Identifier of this run, limited to a safe character set.

    Returns:
        The path of the owner file.

    Raises:
        ValueError: When ``run_id`` is not a safe file name.
    """
    if not RUN_ID_PATTERN.match(run_id):
        raise ValueError("run_id must match [A-Za-z0-9._-]{1,64}")
    path = os.path.join(owner_dir, run_id + ".json")
    with owner_lock(owner_dir):
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump({"run_id": run_id, "started": time.time()}, handle)
    return path


@contextlib.contextmanager
def owner_lock(owner_dir: str):
    """Hold the lock that serialises run registration and garbage collection.

    A run cannot register while a collection holds the lock, so no run can start pushing
    between the check that no other run is active and the garbage collection itself.
    """
    os.makedirs(owner_dir, mode=0o700, exist_ok=True)
    descriptor = os.open(os.path.join(owner_dir, ".lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


def collect_when_idle(owner_dir: str, run_id: str, max_age_seconds: int, command: list):
    """Run a garbage-collection command only when no other run is active.

    The check and the command run under the owner lock, so no run can register in between.

    Args:
        owner_dir: Directory holding the owner files.
        run_id: This run, excluded from the check.
        max_age_seconds: Age after which a leftover owner file is stale.
        command: The command as an argument list, run without a shell.

    Returns:
        A tuple of (ran, return code or None when skipped, last 300 characters of stderr).
    """
    with owner_lock(owner_dir):
        if other_active_runs(owner_dir, run_id, max_age_seconds):
            return False, None, ""
        proc = subprocess.run(command, capture_output=True, text=True, check=False)
    return True, proc.returncode, proc.stderr.strip()[-300:]


def unregister_run(owner_dir: str, run_id: str) -> bool:
    """Remove the owner file of a run. Returns True when a file was removed."""
    if not RUN_ID_PATTERN.match(run_id):
        raise ValueError("run_id must match [A-Za-z0-9._-]{1,64}")
    try:
        os.remove(os.path.join(owner_dir, run_id + ".json"))
    except FileNotFoundError:
        return False
    return True


def other_active_runs(owner_dir: str, run_id: str, max_age_seconds: int,
                      now: float | None = None) -> list[str]:
    """List the other runs that are still active.

    A run is active while its owner file is younger than ``max_age_seconds``. An
    unreadable or malformed file counts as active, so an uncertain state skips
    garbage collection instead of risking a shared blob.

    Args:
        owner_dir: Directory holding the owner files.
        run_id: This run, never reported.
        max_age_seconds: Age after which a leftover owner file is treated as stale.
        now: Current time, for tests.

    Returns:
        Sorted identifiers of the other active runs.
    """
    now = time.time() if now is None else now
    try:
        names = sorted(name for name in os.listdir(owner_dir) if name.endswith(".json"))
    except FileNotFoundError:
        return []
    active = []
    for name in names:
        other = name[:-5]
        if other == run_id:
            continue
        try:
            with open(os.path.join(owner_dir, name), encoding="utf-8") as handle:
                started = float(json.load(handle)["started"])
        except (OSError, ValueError, KeyError, TypeError):
            active.append(other)
            continue
        if now - started < max_age_seconds:
            active.append(other)
    return active
