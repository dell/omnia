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

"""Unit tests for BuildStream hosted and external GitLab parity verification.

Covers ER-MAIN-003 FR-10.2, AC-023, NFR-3, TC-FVT-019, TC-NFT-011:
- Validates equivalent console test summaries and job logs responses.
- Validates stage result and ImageGroup status equality across modes.
- Validates validate stage result immutability when token expires post-start.
- Validates zero token or credential leaks in logs, reports, or console.
"""

import sys
from unittest.mock import MagicMock, patch

import pytest

# Ensure omnia_auto can be imported or mocked if not installed
try:
    import omnia_auto  # noqa: F401 # pylint: disable=unused-import
except ImportError:
    mock_omnia_auto = MagicMock()
    sys.modules["omnia_auto"] = mock_omnia_auto
    sys.modules["omnia_auto.functions"] = MagicMock()
    sys.modules["omnia_auto.functions.process_security"] = MagicMock()
    sys.modules["omnia_auto.functions.runner_func"] = MagicMock()

# pylint: disable=wrong-import-position
from library.functions.gitlab_parity_func import (
    check_gitlab_hosted_external_parity,
    check_gitlab_token_expiry_resilience,
    collect_live_token_revocation_data,
    collect_live_validate_run_data,
    evaluate_gitlab_parity,
    evaluate_token_expiry_resilience,
)

pytestmark = pytest.mark.unit


def _token(prefix: str) -> str:
    """Return a token-shaped test value built dynamically (no literal secret in source)."""
    return f"{prefix}-" + "abcdefghij" + "1234567890"


def _valid_run_data(overrides: dict = None) -> dict:
    """Return a complete, valid validate run dictionary for parity testing."""
    data = {
        "console_summary": {
            "total": 5, "passed": 5, "failed": 0, "skipped": 0, "errors": 0,
            "fg_tests": ["fg_buildstream_validate"], "failures": [],
        },
        "stage_result": "passed",
        "image_group_status": "READY",
        "logs_response": {
            "has_fg_validation": True,
            "log_content": "Line 1: validate\nLine 2: FG check\nLine 3: passed\n",
            "line_count": 3,
        },
    }
    if overrides:
        for k, v in overrides.items():
            if isinstance(v, dict) and k in data and isinstance(data[k], dict):
                data[k].update(v)
            else:
                data[k] = v
    return data


class TestGitlabParityEvaluation:
    """Unit test suite for evaluate_gitlab_parity (TC-FVT-019 Scenario 1)."""

    def test_full_parity_success_both_passed(self):
        """Full parity succeeds when both modes pass with identical test summary."""
        res = evaluate_gitlab_parity(_valid_run_data(), _valid_run_data())
        assert res["success"] and res["parity"] and res["summary_parity"]
        assert res["status_parity"] and res["logs_parity"] and not res["differences"]

    def test_full_parity_success_both_failed(self):
        """Full parity succeeds when both modes report equal failures and status."""
        msg = "fg_slurmnode: node cc1 stage 'validate' error (failed) - missing slurm"
        h = _valid_run_data({
            "console_summary": {"passed": 4, "failed": 1, "failures": [msg]},
            "stage_result": "failed", "image_group_status": "FAILED",
        })
        e = _valid_run_data({
            "console_summary": {"passed": 4, "failed": 1, "failures": [msg]},
            "stage_result": "failed", "image_group_status": "FAILED",
        })
        res = evaluate_gitlab_parity(h, e)
        assert res["success"] and res["parity"] and res["summary_parity"]

    def test_parity_fails_on_summary_count_mismatch(self):
        """Parity fails when test counts differ between hosted and external modes."""
        e = _valid_run_data({"console_summary": {"total": 4, "passed": 4}})
        res = evaluate_gitlab_parity(_valid_run_data(), e)
        assert res["success"] is False and res["summary_parity"] is False
        assert any("Summary 'total' mismatch" in d for d in res["differences"])

    def test_parity_fails_on_fg_test_name_missing(self):
        """Parity fails when flexible group test is absent from external summary."""
        e = _valid_run_data({"console_summary": {"fg_tests": []}})
        res = evaluate_gitlab_parity(_valid_run_data(), e)
        assert res["success"] is False and res["summary_parity"] is False
        assert any("FG test names mismatch" in d for d in res["differences"])

    def test_parity_fails_on_stage_result_mismatch(self):
        """Parity fails when stage results disagree across modes."""
        h = _valid_run_data({"stage_result": "passed"})
        e = _valid_run_data({"stage_result": "failed"})
        res = evaluate_gitlab_parity(h, e)
        assert res["success"] is False and res["status_parity"] is False
        assert any("Stage result mismatch" in d for d in res["differences"])

    def test_parity_fails_on_imagegroup_status_mismatch(self):
        """Parity fails when ImageGroup status disagrees across modes."""
        h = _valid_run_data({"image_group_status": "READY"})
        e = _valid_run_data({"image_group_status": "FAILED"})
        res = evaluate_gitlab_parity(h, e)
        assert res["success"] is False
        assert res["status_parity"] is False
        assert any("ImageGroup status mismatch" in d for d in res["differences"])

    def test_parity_fails_on_credential_leak_in_logs_response(self):
        """Parity fails when credential pattern is found in either log response."""
        leaked_token = _token("glpat")
        hosted_data = _valid_run_data()
        external_data = _valid_run_data({
            "logs_response": {
                "has_fg_validation": True,
                "log_content": f"leaked: {leaked_token}\nsecond line\nthird line\n",
                "line_count": 3,
            },
        })

        res = evaluate_gitlab_parity(hosted_data, external_data)
        assert res["success"] is False
        assert res["logs_parity"] is False
        assert any("external logs response leaks credential" in d for d in res["differences"])

    def test_parity_fails_on_log_line_count_mismatch(self):
        """Parity fails when log line counts diverge materially between modes."""
        hosted_data = _valid_run_data({
            "logs_response": {
                "has_fg_validation": True,
                "log_content": "\n".join([f"Hosted log line {i}" for i in range(25)]),
            },
        })
        external_data = _valid_run_data({
            "logs_response": {
                "has_fg_validation": True,
                "log_content": "External truncated log line 1\nLine 2\n",
            },
        })

        res = evaluate_gitlab_parity(hosted_data, external_data)
        assert res["success"] is False
        assert res["logs_parity"] is False
        assert any("line count inconsistency" in d for d in res["differences"])

    def test_parity_fails_closed_on_empty_or_non_dict_data(self):
        """Parity evaluation fails closed on empty or invalid input dictionaries."""
        assert evaluate_gitlab_parity({}, _valid_run_data())["success"] is False
        assert evaluate_gitlab_parity(_valid_run_data(), {})["success"] is False
        assert evaluate_gitlab_parity({}, {})["success"] is False

    def test_parity_fails_closed_on_missing_required_sections(self):
        """Parity evaluation rejects partial runs missing required schema keys."""
        partial = {"console_summary": {"total": 1, "passed": 1, "failed": 0, "skipped": 0,
                                       "errors": 0, "fg_tests": []}}
        res = evaluate_gitlab_parity(partial, _valid_run_data())
        assert res["success"] is False
        assert any("missing 'stage_result'" in d for d in res["differences"])
        assert any("missing 'image_group_status'" in d for d in res["differences"])
        assert any("missing 'logs_response'" in d for d in res["differences"])

    def test_parity_fails_closed_on_missing_or_false_has_fg(self):
        """Parity evaluation rejects runs where has_fg_validation is missing or false."""
        hosted = _valid_run_data()
        hosted["logs_response"]["has_fg_validation"] = False
        res = evaluate_gitlab_parity(hosted, _valid_run_data())
        assert res["success"] is False
        assert any("missing or false for 'has_fg_validation'" in d for d in res["differences"])

    def test_parity_fails_closed_on_empty_log_content(self):
        """Parity evaluation rejects runs with empty log_content string."""
        hosted = _valid_run_data()
        hosted["logs_response"]["log_content"] = "   "
        res = evaluate_gitlab_parity(hosted, _valid_run_data())
        assert res["success"] is False
        assert any("'log_content' is missing or empty" in d for d in res["differences"])


class TestTokenExpiryResilience:
    """Unit test suite for evaluate_token_expiry_resilience (TC-FVT-019 Scenario 2)."""

    def test_token_expiry_preserves_stage_result_and_imagegroup_status(self):
        """Results on OIM remain immutable when token expires post-start."""
        initial_result = {
            "stage_result": "passed",
            "image_group_status": "PASSED",
        }
        expired_run_result = {
            "stage_result": "passed",
            "image_group_status": "PASSED",
            "report": "FG validation finished successfully",
            "logs_response": {"log_content": "clean logs"},
        }

        res = evaluate_token_expiry_resilience(initial_result, expired_run_result)
        assert res["success"] is True
        assert res["resilient"] is True
        assert res["status_immutable"] is True
        assert res["token_redacted"] is True
        assert not res["differences"]

    def test_token_expiry_fails_if_status_mutated(self):
        """Failure detected if token expiry alters stage or ImageGroup status."""
        initial_result = {
            "stage_result": "passed",
            "image_group_status": "PASSED",
        }
        expired_run_result = {
            "stage_result": "error",
            "image_group_status": "FAILED",
        }

        res = evaluate_token_expiry_resilience(initial_result, expired_run_result)
        assert res["success"] is False
        assert res["status_immutable"] is False
        assert any("Stage result changed" in d for d in res["differences"])
        assert any("ImageGroup status changed" in d for d in res["differences"])

    def test_token_expiry_fails_if_token_leaked_in_output(self):
        """Failure detected if token is leaked in expired run logs or report."""
        token_val = _token("glpat")
        initial_result = {
            "stage_result": "passed",
            "image_group_status": "PASSED",
        }
        expired_run_result = {
            "stage_result": "passed",
            "image_group_status": "PASSED",
            "report": f"Authentication failed with token: {token_val}",
        }

        res = evaluate_token_expiry_resilience(initial_result, expired_run_result)
        assert res["success"] is False
        assert res["token_redacted"] is False
        assert any("Token/credential leaked in output" in d for d in res["differences"])

    def test_token_expiry_fails_closed_on_empty_or_missing_inputs(self):
        """Token expiry resilience evaluation fails closed on empty or invalid inputs."""
        assert evaluate_token_expiry_resilience({}, {})["success"] is False
        res1 = evaluate_token_expiry_resilience(
            {"stage_result": ""},
            {"stage_result": "passed", "image_group_status": "READY"},
        )
        assert res1["success"] is False
        res2 = evaluate_token_expiry_resilience(
            {"stage_result": "passed", "image_group_status": "READY"},
            {"stage_result": "passed", "image_group_status": ""},
        )
        assert res2["success"] is False


class TestLiveProbeContracts:
    """Unit test suite for live probe functions."""

    def test_check_gitlab_hosted_external_parity_with_data(self):
        """check_gitlab_hosted_external_parity evaluates parity when data provided."""
        host = object()
        mode_data = {"success": True, "mode": "hosted", "config": {}}
        h_data = _valid_run_data()
        e_data = _valid_run_data()

        with patch(
            "library.functions.gitlab_parity_func.resolve_gitlab_mode",
            return_value=mode_data,
        ):
            res = check_gitlab_hosted_external_parity(host, h_data, e_data)

        assert res["success"] is True
        field_dict = dict(res["fields"])
        parity_key = [k for k in field_dict if "Overall parity" in k][0]
        assert "verified" in field_dict[parity_key]

    def test_check_gitlab_hosted_external_parity_missing_artifacts(self):
        """check_gitlab_hosted_external_parity fails honestly when artifacts missing."""
        host = object()
        mode_data = {"success": True, "mode": "hosted", "config": {}}

        with patch(
            "library.functions.gitlab_parity_func.resolve_gitlab_mode",
            return_value=mode_data,
        ), patch(
            "library.functions.gitlab_parity_func.collect_live_validate_run_data",
            return_value=None,
        ):
            res = check_gitlab_hosted_external_parity(host)

        assert res["success"] is False
        field_dict = dict(res["fields"])
        artifact_key = [k for k in field_dict if "Hosted validate run artifacts" in k][0]
        assert "missing" in field_dict[artifact_key]

    def test_check_gitlab_hosted_external_parity_mode_failure(self):
        """check_gitlab_hosted_external_parity blocks on mode resolution failure."""
        host = object()
        mode_data = {"success": False, "error": "Mode config error", "mode": ""}

        with patch(
            "library.functions.gitlab_parity_func.resolve_gitlab_mode",
            return_value=mode_data,
        ):
            res = check_gitlab_hosted_external_parity(host)

        assert res["success"] is False
        field_dict = dict(res["fields"])
        assert any("BLOCKED" in v for v in field_dict.values())

    def test_check_gitlab_token_expiry_resilience_with_data(self):
        """check_gitlab_token_expiry_resilience evaluates resilience when data provided."""
        host = object()
        mode_data = {"success": True, "mode": "external", "config": {}}
        init_res = {"stage_result": "passed", "image_group_status": "READY"}
        exp_res = {
            "stage_result": "passed",
            "image_group_status": "READY",
            "report": "clean report",
            "logs_response": {"log_content": "clean log"},
        }

        with patch(
            "library.functions.gitlab_parity_func.resolve_gitlab_mode",
            return_value=mode_data,
        ):
            res = check_gitlab_token_expiry_resilience(host, init_res, exp_res)

        assert res["success"] is True
        field_dict = dict(res["fields"])
        resil_key = [k for k in field_dict if "Result immutability on token expiry" in k][0]
        assert "enforced" in field_dict[resil_key]

    def test_check_gitlab_token_expiry_resilience_fails_on_hosted_mode(self):
        """check_gitlab_token_expiry_resilience blocks when mode is not external."""
        host = object()
        mode_data = {"success": True, "mode": "hosted", "config": {}}

        with patch(
            "library.functions.gitlab_parity_func.resolve_gitlab_mode",
            return_value=mode_data,
        ):
            res = check_gitlab_token_expiry_resilience(host)

        assert res["success"] is False

    def test_check_gitlab_token_expiry_resilience_missing_artifacts(self):
        """check_gitlab_token_expiry_resilience fails honestly when artifacts missing."""
        host = object()
        mode_data = {"success": True, "mode": "external", "config": {}}

        with patch(
            "library.functions.gitlab_parity_func.resolve_gitlab_mode",
            return_value=mode_data,
        ), patch(
            "library.functions.gitlab_parity_func.collect_live_token_revocation_data",
            return_value=None,
        ):
            res = check_gitlab_token_expiry_resilience(host)

        assert res["success"] is False
        field_dict = dict(res["fields"])
        artifact_key = [k for k in field_dict if "Baseline validate result" in k][0]
        assert "missing" in field_dict[artifact_key]

    def test_collect_live_validate_run_data_parses_files(self):
        """collect_live_validate_run_data parses summary, status and log files."""
        host = object()
        summary_json = (
            '{"total": 5, "passed": 5, "failed": 0, "skipped": 0, '
            '"errors": 0, "fg_tests": ["fg_test"]}'
        )
        status_json = '{"stage_result": "passed", "image_group_status": "READY"}'
        log_text = "Line 1: BSM_FVT_EXECUTE_V128 fg_validate fg_test\nLine 2: passed\n"

        def mock_cmd(_host, _cmd, path=""):
            mock_res = MagicMock()
            mock_res.rc = 0
            if "summary_hosted" in path:
                mock_res.stdout = summary_json
            elif "status_hosted" in path:
                mock_res.stdout = status_json
            elif "validate_hosted.log" in path:
                mock_res.stdout = log_text
            else:
                mock_res.rc = 1
                mock_res.stdout = ""
            return mock_res

        with patch("library.functions.gitlab_parity_func.run_cmd", side_effect=mock_cmd):
            res = collect_live_validate_run_data(host, "hosted")

        assert res is not None
        assert res["console_summary"]["total"] == 5
        assert res["stage_result"] == "passed"
        assert res["logs_response"]["has_fg_validation"] is True

    def test_collect_live_validate_run_data_fails_on_missing_status(self):
        """collect_live_validate_run_data fails closed when status file is missing."""
        host = object()
        summary_json = '{"total": 5, "passed": 5, "failed": 0, "skipped": 0, "errors": 0}'

        def mock_cmd(_host, _cmd, path=""):
            mock_res = MagicMock()
            if "summary_hosted" in path:
                mock_res.rc = 0
                mock_res.stdout = summary_json
            else:
                mock_res.rc = 1
                mock_res.stdout = ""
            return mock_res

        with patch("library.functions.gitlab_parity_func.run_cmd", side_effect=mock_cmd):
            res = collect_live_validate_run_data(host, "hosted")

        assert res is None

    def test_collect_live_validate_run_data_fails_on_empty_status_fields(self):
        """collect_live_validate_run_data fails closed when stage_result is empty."""
        host = object()
        summary_json = '{"total": 5, "passed": 5, "failed": 0, "skipped": 0, "errors": 0}'
        status_json = '{"stage_result": "", "image_group_status": "READY"}'

        def mock_cmd(_host, _cmd, path=""):
            mock_res = MagicMock()
            mock_res.rc = 0
            if "summary_hosted" in path:
                mock_res.stdout = summary_json
            elif "status_hosted" in path:
                mock_res.stdout = status_json
            else:
                mock_res.stdout = "log content\n"
            return mock_res

        with patch("library.functions.gitlab_parity_func.run_cmd", side_effect=mock_cmd):
            res = collect_live_validate_run_data(host, "hosted")

        assert res is None

    def test_collect_live_validate_run_data_has_fg_false_when_not_in_log(self):
        """has_fg_validation is False when fg_tests names do not appear in log."""
        host = object()
        summary_json = (
            '{"total": 5, "passed": 5, "failed": 0, "skipped": 0, '
            '"errors": 0, "fg_tests": ["fg_test_unrelated"]}'
        )
        status_json = '{"stage_result": "passed", "image_group_status": "READY"}'
        log_text = "Line 1: standard log line\nLine 2: passed\n"

        def mock_cmd(_host, _cmd, path=""):
            mock_res = MagicMock()
            mock_res.rc = 0
            if "summary_hosted" in path:
                mock_res.stdout = summary_json
            elif "status_hosted" in path:
                mock_res.stdout = status_json
            elif "validate_hosted.log" in path:
                mock_res.stdout = log_text
            else:
                mock_res.rc = 1
                mock_res.stdout = ""
            return mock_res

        with patch("library.functions.gitlab_parity_func.run_cmd", side_effect=mock_cmd):
            res = collect_live_validate_run_data(host, "hosted")

        assert res is not None
        assert res["logs_response"]["has_fg_validation"] is False

    def test_collect_live_token_revocation_data_parses_files(self):
        """collect_live_token_revocation_data parses revocation phase files."""
        host = object()
        data_json = '{"stage_result": "passed", "image_group_status": "READY"}'

        mock_res = MagicMock()
        mock_res.rc = 0
        mock_res.stdout = data_json

        with patch("library.functions.gitlab_parity_func.run_cmd", return_value=mock_res):
            res = collect_live_token_revocation_data(host, "initial")

        assert res is not None
        assert res["stage_result"] == "passed"
        assert res["image_group_status"] == "READY"


def test_token_expiry_without_revocation_data_fails_in_external_mode():
    """GIVEN external mode and no revocation run THEN the check fails, it is not skipped."""
    with patch("library.functions.gitlab_parity_func.resolve_gitlab_mode",
               return_value={"success": True, "mode": "external"}), \
            patch("library.functions.gitlab_parity_func.collect_live_token_revocation_data",
                  return_value=None):
        result = check_gitlab_token_expiry_resilience(MagicMock())
    assert not result["success"]
    assert "blocked_reason" not in result


def test_token_expiry_is_blocked_only_outside_external_mode():
    """GIVEN hosted mode THEN the expiry check names the mode mismatch as the reason to skip."""
    with patch("library.functions.gitlab_parity_func.resolve_gitlab_mode",
               return_value={"success": True, "mode": "hosted"}):
        result = check_gitlab_token_expiry_resilience(MagicMock())
    assert not result["success"]
    assert "needs external GitLab mode" in result["blocked_reason"]


def _parity_with(active_mode, hosted, external):
    def collect(_host, mode):
        return hosted if mode == "hosted" else external

    with patch("library.functions.gitlab_parity_func.resolve_gitlab_mode",
               return_value={"success": True, "mode": active_mode}), \
            patch("library.functions.gitlab_parity_func.collect_live_validate_run_data",
                  side_effect=collect):
        return check_gitlab_hosted_external_parity(MagicMock())


def test_parity_fails_when_the_active_mode_has_no_artifacts():
    """GIVEN the active mode wrote no validate artifacts THEN parity fails, it is not skipped."""
    result = _parity_with("hosted", None, {"stage_result": "passed"})
    assert not result["success"]
    assert "blocked_reason" not in result


def test_parity_is_blocked_when_only_the_other_mode_is_missing():
    """GIVEN only the other mode has no artifacts THEN parity is skipped with the reason."""
    result = _parity_with("hosted", {"stage_result": "passed"}, None)
    assert not result["success"]
    assert "both hosted and external" in result["blocked_reason"]
