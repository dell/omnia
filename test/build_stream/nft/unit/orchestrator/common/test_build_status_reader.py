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

# pylint: disable=missing-function-docstring,redefined-outer-name

"""Unit tests for the composite-id build_status.yml reader (TC-UT-003, TC-UT-004, FR-1.3)."""

import os

import pytest

from orchestrator.common import build_status_reader as reader
from orchestrator.common.build_status_reader import BuildStatusError, read_oci_names

pytestmark = pytest.mark.unit

GROUP_ID = "rhel10-slurm-v2.3"
HEADER = "overall_status: success\nfunctional_group_images:\n  - x86_64:\n"


def _entry(group, oci=""):
    return f"      - functional_group: {group}\n        kernel: k\n        initrd: i\n        image: im\n{oci}"


EXTERNAL = (
    "        oci:\n"
    "          registry_mode: external\n"
    "          reference: registry.example.com:5000/oim/slurm:1\n"
    "          external_reference: harbor.example.com/omnia/oim/slurm:1\n"
    "          retained: true\n"
)
LOCAL = (
    "        oci:\n"
    "          registry_mode: local\n"
    "          reference: registry.example.com:5000/oim/login:1\n"
    "          retained: true\n"
)
DELETED = "        oci:\n          registry_mode: local\n          retained: false\n"
ERROR_ONLY = "        oci:\n          error: packaging failed\n"


@pytest.fixture
def data_root(tmp_path, monkeypatch):
    monkeypatch.setenv("IMAGE_BUILD_MANAGER_DATA_PATH", str(tmp_path))
    monkeypatch.delenv("OMNIA_PROJECT_NAME", raising=False)
    return tmp_path


def _write(root, text, group=GROUP_ID, project="project_default"):
    directory = root / "output" / project / group
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "build_status.yml").write_text(text, encoding="utf-8")
    return directory / "build_status.yml"


def test_path_uses_the_data_path_project_and_composite_id(data_root, monkeypatch):
    assert reader.build_status_path(GROUP_ID) == data_root / "output/project_default" / GROUP_ID / "build_status.yml"
    monkeypatch.setenv("OMNIA_PROJECT_NAME", "lab1")
    assert "output/lab1/" in str(reader.build_status_path(GROUP_ID))


def test_default_root_follows_omnia_data_path(monkeypatch):
    monkeypatch.delenv("IMAGE_BUILD_MANAGER_DATA_PATH", raising=False)
    monkeypatch.setenv("OMNIA_DATA_PATH", "/srv/omnia")
    assert str(reader.build_status_path(GROUP_ID)).startswith("/srv/omnia/image_build_manager/output/")


@pytest.mark.parametrize("bad", ["../x", "a/b", "", ".hidden", "a..b", "a b", "x" * 300])
def test_unsafe_composite_id_is_rejected(data_root, bad):
    with pytest.raises(BuildStatusError):
        reader.build_status_path(bad)


def test_relative_root_is_rejected(monkeypatch):
    monkeypatch.setenv("IMAGE_BUILD_MANAGER_DATA_PATH", "relative/path")
    with pytest.raises(BuildStatusError):
        reader.build_status_path(GROUP_ID)


def test_unsafe_project_name_is_rejected(data_root, monkeypatch):
    monkeypatch.setenv("OMNIA_PROJECT_NAME", "../etc")
    with pytest.raises(BuildStatusError):
        reader.build_status_path(GROUP_ID)


def test_external_reference_is_preferred_and_local_reference_used_when_retained(data_root):
    _write(data_root, HEADER + _entry("slurm", EXTERNAL) + _entry("login", LOCAL))
    result = read_oci_names(GROUP_ID)
    assert result.names == {
        "slurm": "harbor.example.com/omnia/oim/slurm:1",
        "login": "registry.example.com:5000/oim/login:1",
    }
    assert not result.warnings


def test_missing_oci_section_and_error_only_section_warn_with_a_null_name(data_root):
    _write(data_root, HEADER + _entry("plain") + _entry("failed", ERROR_ONLY) + _entry("gone", DELETED))
    result = read_oci_names(GROUP_ID)
    assert result.names == {"plain": None, "failed": None, "gone": None}
    assert [w.split(":")[0] for w in result.warnings] == ["plain", "failed", "gone"]
    assert "packaging failed" not in " ".join(result.warnings)


@pytest.mark.parametrize("value", ["123", "[a, b]", "x" * 513])
def test_malformed_name_is_dropped_with_a_warning(data_root, value):
    oci = f"        oci:\n          external_reference: {value}\n"
    _write(data_root, HEADER + _entry("slurm", oci))
    result = read_oci_names(GROUP_ID)
    assert result.names == {"slurm": None} and "slurm" in result.warnings[0]


def test_missing_file_fails(data_root):
    with pytest.raises(BuildStatusError, match="not found"):
        read_oci_names(GROUP_ID)


@pytest.mark.parametrize(
    "text",
    ["overall_status: failed\n", "overall_status: partial\n", "functional_group_images: []\n", "[1, 2]\n", "a: [unclosed\n"],
)
def test_invalid_or_non_success_file_fails(data_root, text):
    _write(data_root, text)
    with pytest.raises(BuildStatusError):
        read_oci_names(GROUP_ID)


def test_symlink_is_rejected_and_nothing_outside_is_read(data_root, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "secret.yml"
    outside.write_text(HEADER + _entry("slurm", EXTERNAL), encoding="utf-8")
    directory = data_root / "output/project_default" / GROUP_ID
    directory.mkdir(parents=True)
    os.symlink(outside, directory / "build_status.yml")
    with pytest.raises(BuildStatusError, match="regular file"):
        read_oci_names(GROUP_ID)


def test_directory_in_place_of_the_file_is_rejected(data_root):
    (data_root / "output/project_default" / GROUP_ID / "build_status.yml").mkdir(parents=True)
    with pytest.raises(BuildStatusError, match="regular file"):
        read_oci_names(GROUP_ID)


def test_oversized_file_is_rejected(data_root, monkeypatch):
    _write(data_root, HEADER + _entry("slurm", EXTERNAL))
    monkeypatch.setattr(reader, "MAX_BUILD_STATUS_BYTES", 10)
    with pytest.raises(BuildStatusError, match="larger"):
        read_oci_names(GROUP_ID)


def test_error_text_never_holds_file_contents(data_root):
    _write(data_root, "overall_status: failed\nsecret: hunter2\n")
    with pytest.raises(BuildStatusError) as failure:
        read_oci_names(GROUP_ID)
    assert "hunter2" not in str(failure.value)
