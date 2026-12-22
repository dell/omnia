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
"""Regression tests for non-destructive default runner lifecycles."""

# Small protocol fakes keep collection-hook tests independent of pytest internals.
# pylint: disable=missing-function-docstring,too-few-public-methods,protected-access

import importlib.util
from pathlib import Path
from types import SimpleNamespace

from omnia_auto.functions.validation_runner import ValidationRunner

from library.vars.domain_vars import (
    EXCLUDE_TAGS, FVT_TAGS, MARKERS, SUITE_EXEC_OWNERS, SUITES,
)
from library.vars.test_case_vars import TEST_CASES


MODULE_ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "image_build_manager_root_conftest",
    MODULE_ROOT / "conftest.py",
)
RUNNER_HOOKS = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(RUNNER_HOOKS)


class _Config:
    def __init__(self, marker_expression=""):
        self.marker_expression = marker_expression

    def getoption(self, name, default=""):
        return self.marker_expression if name == "--marker" else default


class _Item:
    def __init__(self):
        self.nodeid = "nft/test_performance.py::test_cleanup_performance"
        self._markers = {
            "nft": SimpleNamespace(args=()),
            "destructive": SimpleNamespace(args=()),
            "order": SimpleNamespace(args=(3,)),
        }
        self.added_markers = []

    def get_closest_marker(self, name):
        return self._markers.get(name)

    def add_marker(self, marker):
        self.added_markers.append(marker)


class _PathConfig(_Config):
    def __init__(self, args, marker_expression=""):
        super().__init__(marker_expression)
        self.args = args
        self.invocation_params = SimpleNamespace(dir=MODULE_ROOT)


class _CatalogItem(_Item):
    def __init__(self):
        super().__init__()
        self.path = (
            MODULE_ROOT / "fvt/build/catalog_reuse/test_catalog_reuse.py"
        )
        self.nodeid = (
            "fvt/build/catalog_reuse/test_catalog_reuse.py"
            "::test_catalog_first_build"
        )
        self._markers = {
            "deploy": SimpleNamespace(args=()),
            "order": SimpleNamespace(args=(1,)),
        }


def _is_skipped(item):
    return any(marker.mark.name == "skip" for marker in item.added_markers)


def test_default_nft_skips_destructive_cleanup():
    item = _Item()

    RUNNER_HOOKS.pytest_collection_modifyitems(None, _Config(), [item])

    assert any(marker.mark.name == "skip" for marker in item.added_markers)


def test_destructive_nft_marker_explicitly_enables_cleanup():
    item = _Item()

    RUNNER_HOOKS.pytest_collection_modifyitems(
        None,
        _Config("destructive"),
        [item],
    )

    assert not any(marker.mark.name == "skip" for marker in item.added_markers)


def test_default_fvt_verification_excludes_cleanup_flows():
    assert EXCLUDE_TAGS == ["cleanup", "cleanup_images"]


def test_catalog_reuse_e2e_owns_execution_and_restores_state():
    assert "catalog_reuse" in SUITE_EXEC_OWNERS["build"]
    assert (
        TEST_CASES["catalog_suite_restores_target_state"]["id"]
        == "IMGBM_FVT_CATALOG_REUSE_V009"
    )


def test_default_build_exec_skips_catalog_reuse_suite():
    item = _CatalogItem()

    RUNNER_HOOKS.pytest_collection_modifyitems(
        None, _PathConfig([str(MODULE_ROOT / "fvt/build")]), [item],
    )

    assert _is_skipped(item)


def test_explicit_catalog_reuse_suite_runs():
    item = _CatalogItem()

    RUNNER_HOOKS.pytest_collection_modifyitems(
        None,
        _PathConfig([str(MODULE_ROOT / "fvt/build/catalog_reuse")]),
        [item],
    )

    assert not _is_skipped(item)


def test_explicit_catalog_reuse_test_selector_runs():
    item = _CatalogItem()

    RUNNER_HOOKS.pytest_collection_modifyitems(
        None,
        _PathConfig([
            "fvt/build/catalog_reuse/test_catalog_reuse.py"
            "::test_catalog_first_build"
        ]),
        [item],
    )

    assert not _is_skipped(item)


class _ContractItem(_CatalogItem):
    def __init__(self, suite="contract"):
        super().__init__()
        self.path = MODULE_ROOT / f"fvt/validate/{suite}/test_playbook.py"
        self.nodeid = (
            f"fvt/validate/{suite}/test_playbook.py"
            "::test_deploy_external_contract"
        )


def _runner(script_dir=MODULE_ROOT, owners=None):
    return ValidationRunner(
        domain="image_build_manager",
        script_dir=str(script_dir),
        domain_config={
            "tags": FVT_TAGS,
            "markers": MARKERS,
            "suites": SUITES,
            "suite_exec_owners": SUITE_EXEC_OWNERS if owners is None else owners,
            "exclude_tags": EXCLUDE_TAGS,
        },
    )


def _exec_paths(monkeypatch, runner, tag, suite=""):
    """Return the pytest paths of ``runner._run_exec`` (pytest is not started)."""
    seen = {}

    def _capture(paths, *_args):
        seen["paths"] = paths
        return 0

    monkeypatch.setattr(runner, "_invoke_pytest_with_summary", _capture)
    monkeypatch.setenv("OMNIA_COMMAND_TYPE", "")
    return runner._run_exec(tag, suite, "", ""), seen.get("paths")


def _names(paths):
    return {Path(path).name for path in paths}


def test_default_contract_suites_are_skipped_without_explicit_selection():
    items = [_ContractItem(suite) for suite in SUITE_EXEC_OWNERS["validate"]]

    RUNNER_HOOKS.pytest_collection_modifyitems(
        None, _PathConfig([str(MODULE_ROOT / "fvt/validate")]), items,
    )

    assert all(_is_skipped(item) for item in items)


def test_explicit_contract_suite_runs():
    item = _ContractItem("contract_cleanup")

    RUNNER_HOOKS.pytest_collection_modifyitems(
        None,
        _PathConfig([str(MODULE_ROOT / "fvt/validate/contract_cleanup")]),
        [item],
    )

    assert not _is_skipped(item)


def test_bare_validate_exec_excludes_suite_owned_contract_suites(monkeypatch):
    rc, paths = _exec_paths(monkeypatch, _runner(), "validate")

    assert rc == 0
    names = _names(paths)
    assert not names & set(SUITE_EXEC_OWNERS["validate"])
    assert {"test_playbook.py", "status"} <= names


def test_bare_build_exec_excludes_catalog_reuse(monkeypatch):
    _, paths = _exec_paths(monkeypatch, _runner(), "build")

    assert "catalog_reuse" not in _names(paths)
    assert "test_playbook.py" in _names(paths)


def test_explicit_suite_exec_still_selects_the_owner_suite(monkeypatch):
    _, paths = _exec_paths(monkeypatch, _runner(), "validate", "contract")

    assert Path(paths).name == "contract"


def test_bare_exec_of_tag_without_suite_owners_is_unchanged(monkeypatch):
    _, paths = _exec_paths(monkeypatch, _runner(), "precheck")

    assert paths == str(MODULE_ROOT / "fvt" / "precheck")


def test_bare_exec_of_a_tag_with_only_owner_suites_fails_closed(
    monkeypatch, tmp_path,
):
    (tmp_path / "fvt" / "validate" / "contract").mkdir(parents=True)
    (tmp_path / "fvt" / "validate" / "contract" / "test_x.py").write_text("")
    runner = _runner(tmp_path, {"validate": ["contract"]})

    rc, paths = _exec_paths(monkeypatch, runner, "validate")

    assert rc == 2
    assert paths is None
