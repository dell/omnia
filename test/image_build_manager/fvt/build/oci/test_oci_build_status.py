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

"""FVT TC-FVT-004: the build_status.yml oci section contract after a build (FR-1.2, AC-001, AC-004).

Reads the build_status.yml a build wrote and checks that the oci section is additive:
kernel, initrd and image keep their meaning, and every oci section follows the contract.
It skips unless OMNIA_IBM_BUILD_STATUS points at the file, or the default project file exists.
"""

import os
import re
from pathlib import Path

import pytest
import yaml

DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
ARCHITECTURES = {"amd64", "arm64"}
ENTRY_KEYS = {"functional_group", "kernel", "initrd", "image"}


def _status_path():
    explicit = os.environ.get("OMNIA_IBM_BUILD_STATUS")
    if explicit:
        return Path(explicit)
    root = os.environ.get("IMAGE_BUILD_MANAGER_DATA_PATH") or os.path.join(
        os.environ.get("OMNIA_DATA_PATH", "/opt/omnia"), "image_build_manager")
    project = os.environ.get("OMNIA_PROJECT_NAME") or "project_default"
    return Path(root) / "output" / project / "build_status.yml"


def _entries():
    path = _status_path()
    if not path.is_file():
        pytest.skip(f"no build_status.yml at {path}; run a build first")
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    return document, [image for arch in document["functional_group_images"]
                      for images in arch.values() for image in images]


@pytest.mark.x86_64
@pytest.mark.sanity
def test_oci_section_is_additive_and_follows_the_contract():
    """Existing keys are unchanged and every oci section follows the contract."""
    document, entries = _entries()
    assert document["overall_status"] in {"success", "partial", "failed"} and entries
    for entry in entries:
        assert ENTRY_KEYS <= set(entry), "kernel, initrd and image must be unchanged"
        oci = entry.get("oci")
        if oci is None:
            continue
        if set(oci) == {"error"}:
            continue
        assert oci["registry_mode"] in {"local", "external"}
        assert DIGEST.match(oci["digest"]) and oci["architecture"] in ARCHITECTURES
        if "error" not in oci:
            assert isinstance(oci["tags"], list) and oci["tags"]
            assert isinstance(oci["annotations"], dict) and oci["annotations"]
        if oci["registry_mode"] == "external":
            assert oci["external_reference"]
        # retained, push_status and pushed_at are written by every build since this
        # contract; a file from an older build does not carry them, so they are checked
        # whenever present.
        if "retained" in oci:
            assert isinstance(oci["retained"], bool)
            assert oci["push_status"] in {"pushed", "failed", "not_configured"}
            if oci["registry_mode"] == "external":
                assert oci["push_status"] == "pushed"
                assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", oci["pushed_at"])
            if oci["retained"] and oci["registry_mode"] == "local":
                assert oci["reference"]


@pytest.mark.x86_64
@pytest.mark.sanity
def test_failed_push_keeps_a_complete_local_section_with_an_error():
    """A failed push leaves a complete local section that also holds the error."""
    _, entries = _entries()
    failed = [e["oci"] for e in entries if e.get("oci", {}).get("push_status") == "failed"]
    if not failed:
        pytest.skip("no failed push in this build_status.yml")
    for oci in failed:
        assert oci["registry_mode"] == "local" and oci["retained"] is True
        assert oci["digest"] and oci["reference"] and oci["error"]
        assert "external_reference" not in oci
