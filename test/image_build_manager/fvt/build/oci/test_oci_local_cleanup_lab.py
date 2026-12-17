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
"""FVT TC-FVT-016, TC-FVT-017 and TC-NFT-006: local image cleanup on the OIM.

Covers FR-5.1 to FR-5.3. Runs the real publish and cleanup tasks against the
local registry and its registry container with disposable fixture repositories,
then checks what the registry still holds.
  V-cleanup-delete:   with the flag on, the run's own tags and manifest are deleted
  V-cleanup-retain:   with the flag off, nothing is deleted and the result records
                      the image as retained
  V-cleanup-isolated: another run's image in the same registry stays pullable after
                      the cleanup and the garbage collection
"""

import shutil

import pytest

from library.functions.local_registry_lab_func import lab_skip_reason
from library.functions.oci_role_harness_func import (
    GROUP,
    LOCAL,
    new_run,
    regctl,
    remove_run,
    run_tasks,
    tags,
    workdir,
)

PUBLISH, CLEANUP = "publish_oci_images.yml", "cleanup_local_oci_images.yml"
pytestmark = [pytest.mark.x86_64, pytest.mark.sanity]

@pytest.fixture(scope="module", autouse=True)
def _registry_lab():
    """Skip the module when the local registry or its base image is not available."""
    reason = lab_skip_reason()
    if reason:
        pytest.skip(reason)



@pytest.fixture(name="lab")
def _lab():
    """Two disposable runs, one cleaned and one that must survive, and a work directory."""
    reason = lab_skip_reason()
    if reason:
        pytest.skip(reason)
    mine, other, wd = new_run(), new_run(), workdir()
    yield mine, other, wd
    for run in (mine, other):
        remove_run(run["repo"])
    shutil.rmtree(wd, ignore_errors=True)


def _publish_then_cleanup(mine, wd, delete):
    extra = {"delete_local_registry_images_after_build": delete}
    return run_tasks([PUBLISH, CLEANUP], mine, extra, wd)


def test_cleanup_deletes_this_runs_tags_and_manifest(lab):
    """With the flag on, the run's tags are gone and the result is not retained."""
    mine, _, wd = lab
    out = _publish_then_cleanup(mine, wd, True)
    assert out["rc"] == 0, out["output"][-1000:]
    assert tags(mine["repo"]) == []
    assert out["results"][GROUP]["retained"] is False


def test_cleanup_off_retains_the_image_and_records_it(lab):
    """With the flag off, the image stays and the result records it as retained."""
    mine, _, wd = lab
    out = _publish_then_cleanup(mine, wd, False)
    assert out["rc"] == 0, out["output"][-1000:]
    assert sorted(tags(mine["repo"])) == ["10.2", "2.3.0.0"]
    assert out["results"][GROUP]["retained"] is True


def test_cleanup_leaves_another_runs_image_pullable(lab):
    """Another run's image keeps its digest and its blobs after deletion and garbage collection."""
    mine, other, wd = lab
    ref = f"{LOCAL}/{other['repo']}"
    before = regctl("image", "digest", f"{ref}:10.2")
    out = _publish_then_cleanup(mine, wd, True)
    assert out["rc"] == 0, out["output"][-1000:]
    assert regctl("image", "digest", f"{ref}:10.2") == before
    layer = regctl("manifest", "get", f"{ref}:10.2", "--format", "{{(index .Layers 0).Digest}}")
    regctl("blob", "head", ref, layer)
