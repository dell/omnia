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
# Applicable rules used: CG-DOCKER-001.4, CG-DOCKER-001.2
# ****
"""TC-NFT-004: OCI packaging and precheck time budgets, measured from playbook logs.

The logs are read from the directory in BSM_NFT_LOG_DIR (the Build Stream job log
root). Without it the tests are skipped. Each playbook task's duration is the gap
to the next task's timestamp.
"""

import datetime as dt
import glob
import os
import re

import pytest

_DEFAULT_LOG_DIR = "/opt/omnia/build_stream/log"
LOG_DIR = os.environ.get(
    "BSM_NFT_LOG_DIR",
    _DEFAULT_LOG_DIR if os.path.isdir(_DEFAULT_LOG_DIR) else "",
)
TASK = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d+) p=\d+ \| TASK \[(.*?)\]")
BLOCK_START = "Find the OCI image in the local registry"
TAG_AND_ANNOTATE = (
    "Annotate the local OCI image with provenance",
    "Add the release and catalog-digest tags in the local registry",
    "Read the digest of every local tag",
)
DUAL_OUTPUT = (
    "Verify the local OCI image holds a complete boot set",
    "Read the image config created time of the local OCI image",
) + TAG_AND_ANNOTATE
PRECHECK = (
    "Check registry endpoint and credentials (Registry V2 API)",
    "Check Harbor project (namespace) access",
)
DELETION = ("Delete the tags of each functional group from the local registry",)
BUDGET_SECONDS = {
    "tag_and_annotate": 30.0,
    "dual_output": 60.0,
    "precheck": 30.0,
    "deletion": 30.0,
}


def _tasks(path):
    rows = []
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            match = TASK.match(line)
            if match:
                stamp = dt.datetime.strptime(match.group(1), "%Y-%m-%d %H:%M:%S,%f")
                rows.append((stamp, match.group(2).split(" : ", 1)[-1]))
    durations = []
    for index, (stamp, name) in enumerate(rows):
        following = rows[index + 1][0] if index + 1 < len(rows) else stamp
        seconds = (following - stamp).total_seconds()
        durations.append((name, seconds))
    return durations


def _runs():
    pattern = os.path.join(LOG_DIR, "**", "build-image_image_build_manager.yml_*.log")
    return sorted(glob.glob(pattern, recursive=True))


PUBLISHED_LINE = re.compile(r"OCI image (pushed|packaged locally):")


def _published(path):
    """Return whether the run packaged or pushed an image (a skipped publish does not count)."""
    with open(path, encoding="utf-8", errors="replace") as handle:
        return any(PUBLISHED_LINE.search(line) for line in handle)


def _measure(path):
    """Return the largest per-group sums and the precheck and deletion times of one run."""
    blocks, current = [], None
    precheck = deletion = 0.0
    for name, seconds in _tasks(path):
        if name == BLOCK_START:
            current = {"tag_and_annotate": 0.0, "dual_output": 0.0}
            blocks.append(current)
        if current is not None:
            if name in TAG_AND_ANNOTATE:
                current["tag_and_annotate"] += seconds
            if name in DUAL_OUTPUT:
                current["dual_output"] += seconds
        if name in PRECHECK:
            precheck += seconds
        if name in DELETION:
            deletion = max(deletion, seconds)
    if not blocks or not _published(path):
        return None
    return {
        "tag_and_annotate": max(b["tag_and_annotate"] for b in blocks),
        "dual_output": max(b["dual_output"] for b in blocks),
        "precheck": precheck,
        "deletion": deletion,
    }


@pytest.mark.nft
@pytest.mark.skipif(not LOG_DIR, reason="BSM_NFT_LOG_DIR is not set")
def test_budgets_hold_in_every_run():
    """Every measured run stays within each budget (the maximum over runs is reported)."""
    measured = [m for m in (_measure(p) for p in _runs()) if m]
    if not measured:
        pytest.skip("no run with an OCI publish step in BSM_NFT_LOG_DIR")
    worst = {key: max(m[key] for m in measured) for key in BUDGET_SECONDS}
    print("TC-NFT-004 runs measured:", len(measured), "| maxima (s):", worst)
    breaches = [f"{key}={worst[key]:.1f}s > {limit:.0f}s"
                for key, limit in BUDGET_SECONDS.items() if worst[key] > limit]
    assert not breaches, "budget breach: " + "; ".join(breaches)


@pytest.mark.nft
@pytest.mark.skipif(not LOG_DIR, reason="BSM_NFT_LOG_DIR is not set")
def test_five_runs_measured():
    """The metric is the maximum of five runs."""
    measured = [m for m in (_measure(p) for p in _runs()) if m]
    assert len(measured) >= 5
