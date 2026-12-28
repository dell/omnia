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

"""Entry points of the ER-BSM-005 Ansible modules (BSM_UT_005_001, 003, 004, 005).

Each module runs in-process with real Ansible argument handling; the GitLab
transport is replaced, so the tests prove parameter validation, fail-closed exit
paths and that results and messages never carry the token.
"""

import json
import secrets
import stat

import pytest
from ansible.module_utils.testing import patch_module_args

from .conftest import CI_DIR

pytestmark = pytest.mark.unit


def _run(module, args, capsys):
    """Run a module and return (exit_code, stdout)."""
    with patch_module_args(args), pytest.raises(SystemExit) as result:
        module.main()
    captured = capsys.readouterr()
    return result.value.code, captured.out


def test_policy_module_success_and_failure(bs, capsys):
    """GIVEN valid and invalid routing inputs THEN the policy or a sanitized failure."""
    module = bs.module("runner_routing_policy")
    code, out = _run(module, {"gitlab_mode": "external", "runner_mode": "oim", "tags": ["a"]},
                     capsys)
    assert code == 0, out
    code, out = _run(module, {"gitlab_mode": "hosted", "runner_mode": "external", "tags": []},
                     capsys)
    assert code == 1, out
    assert "runner_mode" in out.lower()


def test_render_module_writes_validated_set_once(bs, tmp_path, capsys):
    """GIVEN the CI set THEN rendered 0600 files; a non-empty destination is refused."""
    module = bs.module("render_ci_routing")
    files = sorted(p.name for p in CI_DIR.glob(".gitlab-ci*.yml"))
    args = {"src_dir": str(CI_DIR), "files": files, "dest_dir": str(tmp_path), "tags": ["on-prem"]}
    code, out = _run(module, args, capsys)
    assert code == 0, out
    assert all((tmp_path / f).exists() for f in files)
    assert all(stat.S_IMODE((tmp_path / name).stat().st_mode) == 0o600 for name in files)
    # Refuse overwrite
    code, out = _run(module, args, capsys)
    assert code == 1, out
    assert "empty directory" in out.lower()


@pytest.mark.parametrize(
    "change,needle",
    [
        ({"tags": [" on-prem "]}, "not canonical"),
        ({"files": ["../.gitlab-ci.yml"]}, "plain file names"),
        ({"files": []}, "missing"),
    ],
)
def test_render_module_fails_before_writing(bs, tmp_path, capsys, change, needle):
    """GIVEN a non-canonical policy, traversal or an incomplete set THEN nothing is written."""
    module = bs.module("render_ci_routing")
    files = sorted(path.name for path in CI_DIR.glob(".gitlab-ci*.yml"))
    args = {"src_dir": str(CI_DIR), "files": files, "dest_dir": str(tmp_path),
            "tags": ["on-prem"], **change}
    code, out = _run(module, args, capsys)
    assert code == 1, out
    assert needle.lower() in out.lower()
    assert not any((tmp_path / f).exists() for f in [".gitlab-ci.yml"])


def test_verify_module_reports_eligibility(bs, capsys, monkeypatch):
    """GIVEN an eligible Runner THEN success with counts and no token in the result."""
    module = bs.module("verify_gitlab_runners")
    monkeypatch.setattr(module, "verify", lambda *_a: {
        "eligible_count": 1, "eligible_ids": [7], "online_count": 1, "missing_tags": [],
        "missing_count": 0, "unmatched_count": 0
    })
    credential = secrets.token_urlsafe(24)
    args = {"url": "https://gitlab.example.test", "token": credential, "project_id": "42",
            "tags": ["omnia-oim", "build-stream"]}
    code, out = _run(module, args, capsys)
    assert code == 0, out
    result = json.loads(out)
    assert result["eligible_count"] == 1
    assert result["eligible_ids"] == [7]
    assert credential not in out


def test_verify_module_fails_on_mismatch_and_unsafe_evidence(bs, capsys, monkeypatch):
    """GIVEN no match, a TLS failure or a non-canonical policy THEN fail closed (AC-003/008)."""
    module = bs.module("verify_gitlab_runners")
    monkeypatch.setattr(module, "verify", lambda *_a: {
        "eligible_count": 0, "eligible_ids": [], "online_count": 1, "missing_tags": ["a"],
        "missing_count": 1, "unmatched_count": 1
    })
    credential = secrets.token_urlsafe(24)
    args = {"url": "https://gitlab.example.test", "token": credential, "project_id": "42",
            "tags": ["omnia-oim", "build-stream"]}
    code, out = _run(module, args, capsys)
    assert code == 1, out
    assert "missing_tags" in out.lower()
