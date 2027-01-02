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

"""Unit tests of the runner network probe (BSM_FVT_EXECUTE_V122).

The probe creates its throw-away branch through the GitLab API from the OIM with
the token of the Build Stream credential store. The GitLab host only samples the
executor's containers; no token file is read there (#6137 removed it).
"""

import sys
from unittest.mock import MagicMock

import pytest

try:
    import omnia_auto  # noqa: F401 # pylint: disable=unused-import
except ImportError:
    sys.modules["omnia_auto"] = MagicMock()
    sys.modules["omnia_auto.functions"] = MagicMock()
    sys.modules["omnia_auto.functions.process_security"] = MagicMock()
    sys.modules["omnia_auto.functions.runner_func"] = MagicMock()

# pylint: disable=wrong-import-position
from library.functions import gitlab_runner_func as runner
from library.vars.common_vars import CMDS

pytestmark = pytest.mark.unit

CONTEXT = {
    "success": True, "error": "", "gitlab_api": "https://gitlab.test/api/v4/projects/1",
    "gitlab_branch": "main", "gitlab_headers": {"PRIVATE-TOKEN": "glpat-test"},
    "gitlab_tls": object(),
}
ISOLATED = "build|bridge|gitlab_runner_net\npredefined|bridge|gitlab_runner_net"


class FakeGitLab:
    """Record the API calls of the probe and answer them."""

    def __init__(self, fail_on=None, pipelines=(7, 8)):
        self.calls = []
        self.fail_on = fail_on
        self.pipelines = list(pipelines)

    def __call__(self, _tls, method, url, **options):
        path = url.split("/projects/1", 1)[1]
        self.calls.append((method, path, options.get("payload")))
        failed = self.fail_on is not None and path.startswith(self.fail_on)
        data = [{"id": item} for item in self.pipelines] if "/pipelines?ref=" in path else {}
        return {"success": not failed, "status": 500 if failed else 200, "data": data,
                "error": "boom" if failed else ""}


@pytest.fixture(name="gitlab")
def fixture_gitlab(monkeypatch):
    """Patch the GitLab API and the credential context of the probe."""
    fake = FakeGitLab()
    monkeypatch.setattr(runner, "http_json", fake)
    monkeypatch.setattr(runner, "load_bsm_context", lambda _host: dict(CONTEXT))
    return fake


def _ssh(monkeypatch, stdout=ISOLATED, success=True):
    sent = []

    def fake_ssh(_host, command):
        sent.append(command)
        return {"success": success, "stdout": stdout, "error": "" if success else "ssh down"}

    monkeypatch.setattr(runner, "ssh_to_gitlab", fake_ssh)
    return sent


def test_probe_script_on_the_gitlab_host_needs_no_token_file():
    """GIVEN the sampling script THEN it reads no token file and calls no GitLab API."""
    script = CMDS["runner_job_network_sample"]
    assert "gitlab_root_token" not in script and "PRIVATE-TOKEN" not in script
    assert "curl" not in script and "podman inspect" in script


def test_probe_uses_the_api_and_passes_when_both_containers_are_isolated(gitlab, monkeypatch):
    """GIVEN isolated build and helper containers THEN the check passes and cleans up."""
    sent = _ssh(monkeypatch)
    result = runner.check_gitlab_runner_job_network(None)
    assert result["success"], result["failures"]
    methods = [(method, path.split("?")[0]) for method, path, _ in gitlab.calls]
    assert methods[:2] == [("POST", "/repository/branches"), ("POST", "/repository/commits")]
    assert ("DELETE", "/pipelines/7") in methods and ("DELETE", "/pipelines/8") in methods
    assert any(m == "DELETE" and p.startswith("/repository/branches/") for m, p in methods)
    assert len(sent) == 1 and "gitlab_root_token" not in sent[0]


def test_probe_fails_when_a_container_uses_another_network(gitlab, monkeypatch):
    """GIVEN a build container on the default bridge THEN the check fails."""
    _ssh(monkeypatch, stdout="build|bridge|podman\npredefined|bridge|gitlab_runner_net")
    result = runner.check_gitlab_runner_job_network(None)
    assert not result["success"]
    assert "bridge networks=podman" in str(result["fields"])


@pytest.mark.parametrize("step,path", [("branch", "/repository/branches"),
                                       ("commit", "/repository/commits")])
def test_probe_reports_the_failed_api_step_and_still_cleans_up(gitlab, monkeypatch, step, path):
    """GIVEN a failing branch or commit call THEN the step is named and the branch removed."""
    gitlab.fail_on = path
    sent = _ssh(monkeypatch)
    result = runner.check_gitlab_runner_job_network(None)
    assert not result["success"]
    assert f"PROBE_ERROR {step}" in str(result["fields"])
    assert not sent
    assert any(m == "DELETE" and p.startswith("/repository/branches/")
               for m, p, _ in gitlab.calls)


def test_probe_fails_clearly_without_a_credential_context(monkeypatch):
    """GIVEN a missing Build Stream context THEN no API call or ssh command is made."""
    monkeypatch.setattr(runner, "load_bsm_context",
                        lambda _host: {"success": False, "error": "no token"})
    monkeypatch.setattr(runner, "http_json", lambda *a, **k: pytest.fail("API called"))
    sent = _ssh(monkeypatch)
    result = runner.check_gitlab_runner_job_network(None)
    assert not result["success"] and "PROBE_ERROR context: no token" in str(result["fields"])
    assert not sent
