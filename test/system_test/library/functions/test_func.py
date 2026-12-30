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

"""Shared body of an SVT test: run its step, add it to the stage report, assert.

Each SVT test (svt/<theme>/) runs one step of test_case_vars.TEST_CASES: an FVT
step (``exec`` runs the playbook, ``verify`` its verification tests, selected by
suite and marker) or a RUN step (``./omnia.sh ...``, omnia_run_func.py). The step
passes when its exit status is 0. The screen output and the FVT results of the
step go into the stage section of the SVT report. Once a test of a stage failed,
the later tests of that stage are skipped (they need what it should have set up).
"""

import os
import re
from typing import Any, Dict

import pytest
from omnia_auto import TestLogger

from . import catalog_func, run_func, svt_report_func, track_func
from .config_func import load_svt_config
from .fvt_func import describe_step, run_fvt_step, step_info
from .omnia_run_func import describe_run, run_info, run_omnia_step
from .pxe_publish_func import LOCAL_DOMAIN, run_local_step
from .selection_func import record_result
from ..messages.svt_msgs import CATALOG_MSGS, SETUP_MSGS, TEST_ASSERT_MSGS, TEST_LOG_MSGS
from ..vars.common_vars import REPORT_SECTION_ENV
from ..vars.test_case_vars import TEST_CASES

# Stage -> ID of its first failed test, in this pytest session.
_FAILED: Dict[str, str] = {}


def _report(theme: str, item: Dict[str, Any]) -> None:
    """Add ``item`` to the running stage section and re-render; never fails the test."""
    section = os.environ.get(REPORT_SECTION_ENV, "")
    if not section:
        return
    try:
        settings = run_func.active_run(load_svt_config(theme), allow_failed=True)
        svt_report_func.add_item(settings, section, item)
        svt_report_func.render(settings, svt_report_func.run_meta(theme, run_func.load_run()))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(SETUP_MSGS["report_failed"].format(error=f"{type(exc).__name__}: {exc}"))


def _settings(theme: str) -> Dict[str, str]:
    return run_func.active_run(load_svt_config(theme), allow_failed=True)


def _track(theme: str, stage: str, test_id: str, passed: bool) -> None:
    """Record the result in the stage's track file; never fails the test."""
    try:
        track_func.record(_settings(theme), stage, test_id, passed)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(SETUP_MSGS["report_failed"].format(error=f"{type(exc).__name__}: {exc}"))


def _resumed(theme: str, tc: Dict[str, Any]) -> str:
    """Return why a retry does not run this test again (it passed before), or ""."""
    section = os.environ.get(REPORT_SECTION_ENV, "")
    if not section:
        return ""
    try:
        settings = _settings(theme)
        attempt = svt_report_func.section_attempt(settings, section)
        if tc["id"] not in track_func.resume_ids(settings, tc["stage"], attempt):
            return ""
        return TEST_LOG_MSGS["resumed"].format(
            attempt=attempt - 1, point=track_func.resume_point(settings, tc["stage"]) or "the end")
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def _label(tc: Dict[str, Any]) -> str:
    """Return the command of the step as text."""
    return describe_run(tc["run"]) if "run" in tc else describe_step(tc["step"])


def _info(tc: Dict[str, Any]) -> Dict[str, Any]:
    """Return the report's header chips of the step."""
    return run_info(tc["run"]) if "run" in tc else step_info(tc["step"])


def _run_step(theme: str, tc: Dict[str, Any]) -> Dict[str, Any]:
    """Run the step of ``tc``: ./omnia.sh (RUN), an SVT action or the FVT step."""
    if "run" in tc:
        return run_omnia_step(theme, tc["run"])
    # "action": an SVT action instead of an FVT step (catalog_build: select or skip a catalog).
    if tc.get("action"):
        return catalog_func.run_action(tc)
    # LOCAL_DOMAIN ("svt"): a local SVT step (pxe_publish_func.py), not a remote FVT runner.
    if tc["step"][0] == LOCAL_DOMAIN:
        return run_local_step(tc["step"])
    return run_fvt_step(tc["step"], env=tc.get("env"))


def _expect_failure(pattern: str, result: Dict[str, Any]) -> Dict[str, Any]:
    """Turn a step that must fail (``expect_failure``: a regex of its output) into a result.

    The test passes when the step failed and its output matches ``pattern``; it fails when the
    step succeeded or failed for another reason.
    """
    matched = (not result["success"]) and re.search(pattern, result.get("output") or "")
    if matched:
        return {**result, "success": True,
                "output": f"failed as expected ({matched.group(0)[:200]})"}
    error = (f"expected the step to fail with /{pattern}/, but it "
             + ("succeeded" if result["success"] else "failed for another reason"))
    return {**result, "success": False, "error": error}


def run_svt_test(theme: str, name: str) -> None:
    """Run SVT test ``<theme>_<name>`` and assert that its step passed."""
    tc = TEST_CASES[f"{theme}_{name}"]
    label = _label(tc)
    resumed = _resumed(theme, tc)
    if resumed:
        _report(theme, svt_report_func.make_item({
            "id": tc["id"], "name": tc["title"], "status": "Skipped", "details": resumed,
            "command": label, "fvt": _info(tc)}))
        pytest.skip(resumed)
    blocked = _FAILED.get(tc["stage"])
    # "always": a test that runs even after an earlier failure of its stage (cleanup).
    if blocked and not tc.get("always"):
        reason = TEST_LOG_MSGS["blocked"].format(test=blocked)
        _report(theme, svt_report_func.make_item({
            "id": tc["id"], "name": tc["title"], "status": "Skipped", "details": reason,
            "command": label, "fvt": _info(tc)}))
        pytest.skip(reason)
    # "skip_unless": a config key that must be true for this test to run.
    skip_unless = tc.get("skip_unless")
    if skip_unless:
        try:
            if not load_svt_config(theme).get(skip_unless):
                reason = TEST_LOG_MSGS["skip_unless"].format(key=skip_unless)
                _report(theme, svt_report_func.make_item({
                    "id": tc["id"], "name": tc["title"], "status": "Skipped",
                    "details": reason, "command": label, "fvt": _info(tc)}))
                pytest.skip(reason)
        except (OSError, ValueError, KeyError, TypeError):
            pass
    logger = TestLogger(tc["title"], tc["id"])
    result = _run_step(theme, tc)
    if "expect_failure" in tc and not result.get("skipped"):
        result = _expect_failure(tc["expect_failure"], result)
    if theme == "discovery_mechanism_selection":
        record_result(f"{theme}_{name}", result)
    if result.get("skipped"):
        _report(theme, svt_report_func.make_item({
            "id": tc["id"], "name": tc["title"], "status": "Skipped",
            "details": result["skipped"], "fvt": result["fvt"]}))
        pytest.skip(result["skipped"])
    note = f"$ {result['command']}"
    # "stop_leftovers": after a failed exec, stop the playbook workers it left running.
    if not result["success"] and tc.get("stop_leftovers"):
        stopped = catalog_func.stop_leftovers(tc["step"][0], print)
        if stopped:
            note += "\n" + CATALOG_MSGS["leftovers_stopped"].format(
                domain=tc["step"][0], pids=", ".join(str(pid) for pid in stopped))
    _report(theme, svt_report_func.make_item({
        "id": tc["id"], "name": tc["title"], "status": "Passed" if result["success"] else "Failed",
        "duration": result["duration"], "command": label, "output": result["output"],
        "results": result["results"], "fvt": result["fvt"], "details": note,
        "error": "" if result["success"] else (result.get("error")
                                               or f"{label} failed (rc={result['rc']})")}))
    _track(theme, tc["stage"], tc["id"], result["success"])
    fields = [("Command" if "run" in tc else "FVT step", label), ("rc", result["rc"]),
              ("FVT results", len(result["results"]))]
    if result["success"]:
        logger.passed_fields(TEST_LOG_MSGS["test_ok"].format(step=label), fields)
        return
    _FAILED[tc["stage"]] = tc["id"]
    logger.failed_fields(TEST_LOG_MSGS["test_failed"].format(step=label, rc=result["rc"]), fields)
    assert result["success"], TEST_ASSERT_MSGS["test_failed"].format(
        step=label, rc=result["rc"], theme=theme, stage=tc["stage"])
