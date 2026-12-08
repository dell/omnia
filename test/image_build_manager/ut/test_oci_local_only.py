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
# Applicable rules used: CG-CONFIG-001.5
# ****
"""Unit tests for local-only OCI packaging and the free-space precheck.

Covers FR-1.1, AC-017, AC-003 and TC-UT-012.

The task files are parsed as YAML and the free-space helper runs against faked
filesystem statistics, so no registry or Ansible run is required.
"""

# Pytest injects fixtures by reusing fixture function names as test arguments,
# and descriptive test names make per-test docstrings redundant.
# pylint: disable=missing-function-docstring,redefined-outer-name,too-few-public-methods
# pylint: disable=unused-argument,duplicate-code

import json
import os
from pathlib import Path

import ansible.module_utils
import jsonschema
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
IBM_DIR = REPO_ROOT / "src/image_build_manager"
ROLE_DIR = IBM_DIR / "roles/build_os_images"
MODULE_UTILS_DIR = IBM_DIR / "plugins/module_utils"
SCHEMA = IBM_DIR / "plugins/module_utils/input_validation/schema/image_build_config.json"
if str(MODULE_UTILS_DIR) not in ansible.module_utils.__path__:
    ansible.module_utils.__path__.append(str(MODULE_UTILS_DIR))

# pylint: disable=wrong-import-position
from ansible.module_utils import registry_space  # noqa: E402

GIB = 1024 ** 3


def _tasks(name):
    return yaml.safe_load((ROLE_DIR / "tasks" / name).read_text(encoding="utf-8"))


def _walk(tasks):
    for task in tasks:
        yield task
        for key in ("block", "rescue", "always"):
            yield from _walk(task.get(key, []))


def _named(name, file):
    return next(task for task in _walk(_tasks(file)) if task.get("name") == name)


class FakeStat:
    """Stand-in for os.statvfs: blocks of 4096 bytes with the given free GiB."""

    def __init__(self, free_gib):
        self.f_frsize = 4096
        self.f_bavail = int(free_gib * GIB / 4096)


@pytest.fixture
def statvfs(monkeypatch):
    def install(free_gib):
        monkeypatch.setattr(registry_space.os, "statvfs", lambda _path: FakeStat(free_gib))
    return install


def test_imgbm_ut_210_free_space_below_minimum_warns_and_never_fails(statvfs, tmp_path):
    statvfs(19)
    result = registry_space.evaluate(str(tmp_path), 20)
    assert result["below_minimum"] is True and result["free_gib"] == 19.0
    assert str(tmp_path) in result["warning"] and "20 GiB" in result["warning"]


def test_imgbm_ut_211_free_space_at_or_above_minimum_has_no_warning(statvfs, tmp_path):
    statvfs(20)
    assert registry_space.evaluate(str(tmp_path), 20) == {
        "free_gib": 20.0, "below_minimum": False, "warning": ""}


def test_imgbm_ut_212_zero_minimum_disables_the_warning(statvfs, tmp_path):
    statvfs(0)
    assert registry_space.evaluate(str(tmp_path), 0)["warning"] == ""


def test_imgbm_ut_213_missing_registry_path_uses_the_nearest_existing_parent(statvfs, tmp_path):
    statvfs(50)
    missing = tmp_path / "registry" / "data"
    assert registry_space.evaluate(str(missing), 20)["free_gib"] == 50.0


def test_imgbm_ut_214_unreadable_volume_warns_without_failing(monkeypatch, tmp_path):
    def fail(_path):
        raise OSError("no such device")
    monkeypatch.setattr(registry_space.os, "statvfs", fail)
    result = registry_space.evaluate(str(tmp_path), 20)
    assert result["free_gib"] is None and result["below_minimum"] is False
    assert "could not be read" in result["warning"]


def test_imgbm_ut_215_free_space_check_task_never_fails_and_runs_first():
    tasks = _tasks("precheck_registry_free_space.yml")
    check = tasks[0]["registry_free_space_check"]
    assert check["min_free_gib"] == "{{ local_registry_min_free_gib }}"
    assert not any("failed_when" in task or "ansible.builtin.fail" in task for task in tasks)
    names = [task["name"] for task in _tasks("main.yml")]
    assert names.index("Check the free space of the local registry volume") < names.index(
        "Precheck the external OCI registry before any build work")


def test_imgbm_ut_216_packaging_runs_in_every_mode():
    include = next(
        task for task in _tasks("main.yml")
        if task.get("ansible.builtin.include_tasks") == "publish_oci_images.yml"
    )
    assert "when" not in include


def test_imgbm_ut_217_push_and_external_result_are_external_only():
    push_block = _named(
        "Push the tags and record the result in external mode", "publish_oci_image.yml"
    )
    assert push_block["when"] == "ext_oci_enabled | bool"
    inner = [task["name"] for task in push_block["block"]]
    assert inner == ["Push every tag to the external registry and verify the remote digest",
                     "Record the external OCI result", "Report the pushed OCI image"]


def test_imgbm_ut_218_local_mode_records_a_local_result_with_digest():
    task = _named("Record the local OCI result", "publish_oci_image.yml")
    assert task["when"] == "not (ext_oci_enabled | bool)"
    text = json.dumps(task)
    assert "'registry_mode': 'local'" in text and "'digest': _fg_digest" in text
    assert "external_reference" not in text


def test_imgbm_ut_219_local_mode_reads_no_credential_and_makes_no_external_call():
    config = (ROLE_DIR / "tasks/write_session_regctl_config.yml").read_text(encoding="utf-8")
    hosts_task = _named("Build the session regctl host entries", "write_session_regctl_config.yml")
    value = hosts_task["ansible.builtin.set_fact"]["_ext_oci_regctl_hosts"]
    assert "if (ext_oci_enabled | bool) else {}" in value
    assert "registry_host ~ ':5000'" in value
    assert "ext_oci_enabled | bool and" in config
    packaging = (ROLE_DIR / "tasks/publish_oci_image.yml").read_text(encoding="utf-8")
    assert "oci_registry_push" in packaging and packaging.count("when: ext_oci_enabled | bool") == 1


def test_imgbm_ut_220_schema_accepts_the_free_space_minimum():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    prop = schema["properties"]["local_registry_min_free_gib"]
    assert prop["default"] == 20 and prop["minimum"] == 0
    assert "local_registry_min_free_gib" not in schema["required"]
    jsonschema.validate(20, prop)
    for bad in (-1, "20", 1.5):
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(bad, prop)


def test_imgbm_ut_221_sample_configuration_documents_the_setting():
    sample = (IBM_DIR / "input/image_build_config.yml").read_text(encoding="utf-8")
    assert "# local_registry_min_free_gib: 20" in sample and os.path.exists(SCHEMA)
