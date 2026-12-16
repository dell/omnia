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
"""Unit tests of the Story 1924 fixtures (library/functions/image_ipv6_func.py), without a lab."""

from types import SimpleNamespace

import pytest
import yaml

from library.functions import image_ipv6_func as img

GROUPS = {
    "base_packages": ["NetworkManager", "cloud-init", "iproute"],
    "functional_groups": {
        "slurm_node_x86_64": {"packages": ["slurm", "cloud-init"]},
        "login_x86_64": {"packages": []},
        "driver_group_x86_64": {"packages": ["kmod"]},
        "slurm_node_aarch64": {"packages": ["slurm"]},
    },
}


@pytest.fixture(name="project")
def _project(tmp_path, monkeypatch):
    """A throw-away project input directory holding package_groups.yml."""
    monkeypatch.setenv("IMAGE_BUILD_MANAGER_DATA_PATH", str(tmp_path))
    monkeypatch.setenv("OMNIA_PROJECT_NAME", "p")
    directory = tmp_path / "input" / "p"
    directory.mkdir(parents=True)
    return directory / "package_groups.yml"


def test_the_groups_of_one_architecture_are_the_ones_the_role_builds(project):
    """Suffix match, no driver group, no empty package list; the base and the OS come along."""
    project.write_text(yaml.safe_dump({**GROUPS, "os": "rhel"}), encoding="utf-8")
    base, groups, os_type = img.configured_package_groups("x86_64")
    assert base == GROUPS["base_packages"] and os_type == "rhel"
    assert sorted(groups) == ["slurm_node_x86_64"]
    assert sorted(img.configured_package_groups("aarch64")[1]) == ["slurm_node_aarch64"]


def test_a_project_without_package_groups_returns_none(project):
    """Catalog mode has no package_groups.yml: the caller skips."""
    assert not project.exists() and img.configured_package_groups("x86_64") is None


def test_removing_a_package_removes_it_from_the_base_and_every_group():
    """The copies lose the package everywhere and the originals are untouched."""
    base = ["NetworkManager", "cloud-init"]
    groups = {"g": {"packages": ["cloud-init", "gcc"]}}
    new_base, new_groups = img.without_package(base, groups, "cloud-init")
    assert new_base == ["NetworkManager"] and new_groups == {"g": {"packages": ["gcc"]}}
    assert base == ["NetworkManager", "cloud-init"] and groups["g"]["packages"] == [
        "cloud-init",
        "gcc",
    ]


@pytest.mark.parametrize(
    "stdout, expected",
    [
        ('[{"subnets": [{"subnet": "10.88.0.0/16"}, {"subnet": "fd00:88::/64"}]}]', True),
        ('[{"subnets": [{"subnet": "10.88.0.0/16"}]}]', False),
        ('[{"subnets": null}]', False),
        ("not json", False),
        ("[]", False),
    ],
)
def test_the_default_network_ipv6_state_is_read_from_its_subnets(monkeypatch, stdout, expected):
    """Only an IPv6 subnet counts; the flag alone, a missing list and bad output do not."""
    monkeypatch.setattr(
        img, "_podman", lambda *_a, check=True: SimpleNamespace(returncode=0, stdout=stdout)
    )
    assert img.default_network_has_ipv6() is expected


def test_container_ids_are_empty_for_a_container_that_does_not_exist(monkeypatch):
    """A missing container maps to an empty ID, so a test can tell absent from recreated."""
    answers = {
        "a": SimpleNamespace(returncode=0, stdout="abc\n"),
        "b": SimpleNamespace(returncode=1, stdout=""),
    }
    monkeypatch.setattr(img, "_podman", lambda *args, check=True: answers[args[1]])
    assert img.container_ids(["a", "b"]) == {"a": "abc", "b": ""}
