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
"""FVT TC-FVT-001, TC-FVT-002 and TC-NFT-004: local-only packaging on the OIM.

Covers FR-1.1, FR-1.3 and AC-005. Runs the real build_os_images publish tasks
against the local registry with no external registry configured, using a
disposable fixture repository that is removed afterwards. Outbound HTTPS is
pointed at a closed port, so any external call would fail the run.
  V-local-package: every tag is on one digest and carries the publish annotations
  V-local-result:  the recorded result is local, names the reference and digest,
                   and holds no credentials
  V-local-space:   a low registry volume only warns and never fails the run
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

PUBLISH = "publish_oci_images.yml"
ANNOTATION_KEYS = (
    "org.opencontainers.image.version",
    "io.dell.omnia.functional_group",
    "io.dell.omnia.build_job_id",
)
pytestmark = [pytest.mark.x86_64, pytest.mark.sanity]

@pytest.fixture(scope="module", autouse=True)
def _registry_lab():
    """Skip the module when the local registry or its base image is not available."""
    reason = lab_skip_reason()
    if reason:
        pytest.skip(reason)



@pytest.fixture(name="lab")
def _lab():
    """A disposable local fixture image and a private working directory."""
    reason = lab_skip_reason()
    if reason:
        pytest.skip(reason)
    run, wd = new_run(), workdir()
    yield run, wd
    remove_run(run["repo"])
    shutil.rmtree(wd, ignore_errors=True)


def _digest(run, tag):
    return regctl("image", "digest", f"{LOCAL}/{run['repo']}:{tag}")


def test_local_only_packages_without_external_registry(lab):
    """Every tag is on one digest and the manifest carries the publish annotations."""
    run, wd = lab
    out = run_tasks(PUBLISH, run, {}, wd)
    assert out["rc"] == 0, out["output"][-800:]
    assert sorted(tags(run["repo"])) == ["10.2", "2.3.0.0"]
    assert len({_digest(run, tag) for tag in ("10.2", "2.3.0.0")}) == 1
    annotations = regctl(
        "manifest", "get", f"{LOCAL}/{run['repo']}:2.3.0.0", "--format", "{{json .Annotations}}"
    )
    for key in ANNOTATION_KEYS:
        assert key in annotations


def test_local_only_result_is_local_and_holds_no_credentials(lab):
    """The recorded result is local, names the reference and digest, and has no secret."""
    run, wd = lab
    out = run_tasks(PUBLISH, run, {}, wd)
    assert out["rc"] == 0, out["output"][-800:]
    result = out["results"][GROUP]
    assert result["registry_mode"] == "local"
    assert result["digest"] == _digest(run, "2.3.0.0")
    assert result["reference"] == f"{LOCAL}/{run['repo']}:2.3.0.0"
    assert result["tags"] == ["10.2", "2.3.0.0"]
    assert "external" not in str(sorted(result)).lower()
    assert "password" not in str(result).lower()


def test_low_registry_space_warns_and_does_not_fail(lab):
    """A volume below the minimum only produces a warning."""
    run, wd = lab
    extra = {"local_registry_data_dir": str(wd), "local_registry_min_free_gib": 100000000}
    out = run_tasks("precheck_registry_free_space.yml", run, extra, wd)
    assert out["rc"] == 0, out["output"][-800:]
    assert "WARNING: the local registry volume" in out["output"]
