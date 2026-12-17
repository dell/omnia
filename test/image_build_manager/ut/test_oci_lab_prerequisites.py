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
"""The registry lab tests skip when their prerequisite is missing, and report their IDs.

The lab fixtures copy a source image inside the local registry with regctl. When regctl
cannot reach the registry or the image is not in it they must skip before they create
anything, and when it is there they must run as before. The test case ID of a test that
calls run_playbook() is resolved from the conftest registry, also for a parametrized test.
"""

import importlib
from types import SimpleNamespace

import pytest

from library.functions import local_registry_lab_func as registry_lab

REGISTRY = "registry.test:5000"
SOURCE = "oim/rhel-x86_64-base-imgth"

LAB_MODULES = [
    "fvt.build.oci.test_oci_local_cleanup_lab",
    "fvt.build.oci.test_oci_local_only_lab",
]


def _regctl(monkeypatch, result):
    """Replace the regctl call of the registry lab; ``result`` is a return code or an exception."""
    calls = []

    def fake_run(argv, **_kwargs):
        calls.append(argv)
        if isinstance(result, Exception):
            raise result
        return SimpleNamespace(returncode=result, stdout="disabled", stderr="")

    monkeypatch.setattr(registry_lab.subprocess, "run", fake_run)
    monkeypatch.setenv("OMNIA_LOCAL_REGISTRY", REGISTRY)
    monkeypatch.setenv("OMNIA_PROVENANCE_SOURCE", SOURCE)
    return calls


def test_lab_skip_reason_is_empty_when_the_source_image_is_available(monkeypatch):
    """A reachable registry that holds the source image gives no skip reason."""
    calls = _regctl(monkeypatch, 0)

    assert registry_lab.lab_skip_reason() == ""
    assert [registry_lab.REGCTL, "repo", "ls", REGISTRY] in calls


@pytest.mark.parametrize("failure", [1, OSError("regctl is not installed")])
def test_lab_skip_reason_names_the_registry_when_regctl_cannot_read_it(monkeypatch, failure):
    """A failed regctl call or a missing executable gives the reason."""
    _regctl(monkeypatch, failure)

    reason = registry_lab.lab_skip_reason()

    assert REGISTRY in reason
    assert "not reachable through regctl" in reason


@pytest.mark.parametrize("module_name", LAB_MODULES)
def test_lab_fixture_skips_before_it_creates_anything(monkeypatch, module_name):
    """Without the prerequisite the fixture skips and creates no image, run or directory."""
    module = importlib.import_module(module_name)
    created = []
    monkeypatch.setattr(module, "lab_skip_reason", lambda: "registry is not reachable")
    for name in ("new_run", "workdir"):
        monkeypatch.setattr(module, name, lambda *args, _n=name: created.append(_n))

    fixture = module._lab._get_wrapped_function()  # pylint: disable=protected-access
    with pytest.raises(pytest.skip.Exception, match="registry is not reachable"):
        next(fixture())

    assert not created


@pytest.mark.parametrize("module_name", LAB_MODULES)
def test_lab_fixture_runs_normally_when_the_prerequisite_is_there(
        monkeypatch, tmp_path, module_name):
    """With the prerequisite the fixture creates its runs and cleans them up as before."""
    module = importlib.import_module(module_name)
    removed = []
    monkeypatch.setattr(module, "lab_skip_reason", lambda: "")
    monkeypatch.setattr(module, "new_run", lambda: {"repo": "zz-fvt-lab/run"})
    monkeypatch.setattr(module, "workdir", lambda: tmp_path)
    monkeypatch.setattr(module, "remove_run", removed.append)

    generator = module._lab._get_wrapped_function()()  # pylint: disable=protected-access
    lab = next(generator)

    assert lab[-1] == tmp_path
    assert not removed
    with pytest.raises(StopIteration):  # pytest runs the teardown by exhausting the generator
        next(generator)
    assert "zz-fvt-lab/run" in removed


def test_test_case_id_is_resolved_for_run_playbook_tests(pytestconfig):
    """Plain and parametrized tests resolve their ID from the registry; unknown ones get none."""
    resolve = next(
        plugin._registered_test_case_id  # pylint: disable=protected-access
        for plugin in pytestconfig.pluginmanager.get_plugins()
        if hasattr(plugin, "_registered_test_case_id")
    )

    def item(name, original=None):
        return SimpleNamespace(
            name=name, originalname=original or name, nodeid=f"fvt/validate/{name}",
        )

    assert resolve(item("test_target_config_validates_on_oim")) == "IMGBM_FVT_VALIDATE_V025"
    assert resolve(item(
        "test_external_registry_variant[absent_section]", "test_external_registry_variant",
    )) == "IMGBM_FVT_VALIDATE_V026"
    assert resolve(item("test_unregistered_case")) == ""
