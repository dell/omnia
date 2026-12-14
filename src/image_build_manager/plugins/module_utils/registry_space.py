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
# Applicable rules used: CG-CONFIG-001.5
# ****

"""Free-space check for the volume that holds the local registry data."""

from __future__ import annotations

import os

BYTES_PER_GIB = 1024 ** 3
LOW_SPACE_MSG = (
    "WARNING: the local registry volume {path} has {free:.1f} GiB free, below the "
    "local_registry_min_free_gib minimum of {minimum} GiB. The build continues. "
    "Free space on the volume before the registry fills."
)
UNREADABLE_MSG = (
    "WARNING: the free space of the local registry volume {path} could not be read. "
    "The build continues."
)


def free_gib(path: str) -> float | None:
    """Return the free space in GiB of the filesystem holding a path.

    Args:
        path: A path on the volume. The nearest existing parent is used when the
            path does not exist yet.

    Returns:
        Free GiB available to an unprivileged writer, or None when it cannot be read.
    """
    probe = path
    while probe and not os.path.exists(probe):
        parent = os.path.dirname(probe)
        if parent == probe:
            break
        probe = parent
    try:
        stat = os.statvfs(probe)
    except OSError:
        return None
    return stat.f_bavail * stat.f_frsize / BYTES_PER_GIB


def evaluate(path: str, minimum_gib: int) -> dict:
    """Compare the free space of a volume with the configured minimum.

    Args:
        path: Registry data path.
        minimum_gib: Configured ``local_registry_min_free_gib``.

    Returns:
        A dict with ``free_gib``, ``below_minimum`` and ``warning`` (empty when fine).
        A shortfall or an unreadable volume only produces a warning.
    """
    free = free_gib(path)
    if free is None:
        return {"free_gib": None, "below_minimum": False, "warning": UNREADABLE_MSG.format(path=path)}
    below = free < minimum_gib
    warning = LOW_SPACE_MSG.format(path=path, free=free, minimum=minimum_gib) if below else ""
    return {"free_gib": round(free, 1), "below_minimum": below, "warning": warning}
