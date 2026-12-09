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
Discovery — Non-Functional Compatibility Tests.

TC-NFT-007  Role names, playbook tags and OME-named files of the previous
            release are unchanged, so an OME-only deployment keeps working.

The baseline is the surface of v2.3.0.0-rc3, the last release candidate before
ER-DISC-002, recorded in ``baselines/``. Later releases may add entries; none
may be removed or renamed.
"""

from pathlib import Path

import pytest
import yaml

from library.functions import TestLogger
from library.functions.nft_func import SRC_DIR, collect_surface, verify
from library.vars import TEST_CASES as TC

BASELINE = Path(__file__).parent / "baselines" / "compat_surface_v2.3.0.0-rc3.yml"


@pytest.mark.nft
@pytest.mark.compatibility
@pytest.mark.order(70114)
@pytest.mark.parametrize("surface", ["roles", "playbooks", "tags", "ome_files", "input_files"])
def test_previous_release_surface_is_unchanged(surface):
    """Require every previous-release surface entry to remain present."""
    tc = TC["compat_surface_unchanged"]
    tl = TestLogger(tc["title"], tc["id"])
    baseline = yaml.safe_load(BASELINE.read_text("utf-8"))
    current = collect_surface(SRC_DIR)
    removed = sorted(set(baseline[surface]) - set(current[surface]))
    added = sorted(set(current[surface]) - set(baseline[surface]))
    verify(
        tl,
        not removed,
        f"{surface}: all {len(baseline[surface])} previous entries present"
        + (f"; added: {added}" if added else "."),
        f"{surface}: renamed or removed since v2.3.0.0-rc3: {removed}",
    )
