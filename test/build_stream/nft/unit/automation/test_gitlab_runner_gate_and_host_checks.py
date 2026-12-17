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

"""Playbook wiring of the GitLab runner gate and the gitlab_host rule (ER-BSM-006 FR-1.2, FR-2.1)."""

import re
from pathlib import Path

import jinja2
import pytest
import yaml

pytestmark = pytest.mark.unit

BS = Path(__file__).resolve().parents[5] / "src" / "build_stream"
GITLAB_HOST_CHECKS = [
    BS / "roles" / "credential_utility" / "tasks" / "main.yml",
    BS / "roles" / "gitlab_passwordless_ssh" / "tasks" / "prereq_checks.yml",
    BS / "roles" / "hosted_gitlab" / "tasks" / "prereq_checks.yml",
    BS / "roles" / "hosted_gitlab" / "tasks" / "set_pipeline_variables.yml",
    BS / "roles" / "pxe_buildstream_manager" / "tasks" / "gitlab_host.yml",
    BS / "roles" / "pxe_buildstream_manager" / "tasks" / "upload_to_gitlab.yml",
]
HOSTED_PUBLISH = BS / "roles" / "hosted_gitlab" / "tasks" / "publish_bsm_api_url.yml"
EXTERNAL_PUBLISH = BS / "roles" / "external_gitlab" / "tasks" / "publish_bsm_api_url.yml"
GITLAB_URL_TASKS = [
    (BS / "roles" / "hosted_gitlab" / "tasks" / "configure_gitlab.yml", "Set external URL"),
    (BS / "roles" / "pxe_buildstream_manager" / "tasks" / "upload_to_gitlab.yml", "Set external URL"),
    (BS / "playbooks" / "build" / "sync_gitlab_files.yml", "Set GitLab external URL"),
]


def _yaml(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _flatten(tasks):
    """Yield every task, including those nested in block/rescue/always."""
    for task in tasks or []:
        if not isinstance(task, dict):
            continue
        yield task
        for key in ("block", "rescue", "always"):
            yield from _flatten(task.get(key))


class TestRunnerGateBeforeTheUrl:
    """FR-1.2 holder refresh (Package A): the hostname URL is published only after GitLab
    holds the certificate this OIM serves, in both GitLab modes."""

    def test_hosted_gate_runs_before_any_pipeline_variable(self):
        """The hosted include sits before the first write of pipeline variables."""
        names = [task.get("name", "") for task in _yaml(BS / "roles" / "hosted_gitlab" / "tasks" / "set_pipeline_variables.yml")]
        gate = names.index("Refresh the runner's API certificate before the URL is published (ER-BSM-006 FR-1.2)")
        assert gate < names.index("Set GitLab pipeline variables for build stream auth")

    def test_external_gate_runs_before_any_cicd_variable(self):
        """The external include sits before the first CI/CD variable check."""
        names = [task.get("name", "") for task in _yaml(BS / "roles" / "external_gitlab" / "tasks" / "configure_cicd_variables.yml")]
        gate = names.index("Refresh the runner's API certificate before the URL is published (ER-BSM-006 FR-1.2)")
        assert gate < names.index("Check which CI/CD variables already exist")

    @pytest.mark.parametrize("path", [HOSTED_PUBLISH, EXTERNAL_PUBLISH], ids=["hosted", "external"])
    def test_url_is_written_only_after_the_read_back_assert(self, path):
        """The status-file URL write comes after the read-back comparison, which can stop the play."""
        tasks = _yaml(path)
        names = [task["name"] for task in tasks]
        read_back = names.index(next(n for n in names if n.startswith("Read BSM_API_CERT back")
                                     or n.startswith("Read the API certificate back")))
        assert_index = next(i for i, task in enumerate(tasks) if "ansible.builtin.assert" in task)
        publish = next(i for i, task in enumerate(tasks) if "ansible.builtin.lineinfile" in task)
        assert read_back < assert_index < publish
        assert "bsm_api_url:" in tasks[publish]["ansible.builtin.lineinfile"]["regexp"]

    @pytest.mark.parametrize("path", [HOSTED_PUBLISH, EXTERNAL_PUBLISH], ids=["hosted", "external"])
    def test_gate_compares_gitlab_copy_with_the_oim_certificate(self, path):
        """The assert compares the stored value with the certificate file this OIM serves."""
        text = path.read_text(encoding="utf-8")
        assert "_bsm_cert_stored.json.value" in text or "_egl_bsm_cert_stored.json.value" in text
        assert "b64decode | trim" in text

    def test_published_url_brackets_an_ipv6_literal(self):
        """The URL published after the gate stays valid when build_stream_host is an IPv6 literal."""
        hosted = (BS / "roles" / "hosted_gitlab" / "tasks" / "set_pipeline_variables.yml").read_text(encoding="utf-8")
        external = EXTERNAL_PUBLISH.read_text(encoding="utf-8")
        assert "'[' ~ build_stream_host ~ ']'" in hosted
        assert "'[' ~ build_stream_host ~ ']'" in external

    def test_gitlab_failure_messages_name_the_gate(self):
        """Both modes stop with a message that says the URL was not published."""
        hosted = _yaml(BS / "roles" / "hosted_gitlab" / "vars" / "main.yml")
        external = _yaml(BS / "roles" / "external_gitlab" / "vars" / "main.yml")
        assert "was not published" in hosted["gitlab_bs_cert_not_refreshed_msg"]
        assert "was not published" in external["external_gitlab_bs_cert_not_refreshed_msg"]


class TestGitlabUrlsBracketIpv6:
    """FR-2.1: every GitLab URL built from gitlab_host stays valid for an IPv6 literal."""

    @pytest.mark.parametrize("path,name", GITLAB_URL_TASKS, ids=lambda value: getattr(value, "stem", value))
    @pytest.mark.parametrize("host,port,expected", [
        ("fd00::60", 443, "https://[fd00::60]"),
        ("fd00::60", 8443, "https://[fd00::60]:8443"),
        ("192.0.2.60", 443, "https://192.0.2.60"),
        ("gitlab.omnia.test", 8443, "https://gitlab.omnia.test:8443"),
    ])
    def test_url_brackets_an_ipv6_literal(self, path, name, host, port, expected):
        """GIVEN each gitlab_host form THEN the computed GitLab URL is well formed."""
        data = _yaml(path)
        tasks = [task for play in data for task in play.get("tasks", [])] if "hosts" in data[0] else data
        task = next(task for task in _flatten(tasks) if task.get("name") == name)
        template = task["ansible.builtin.set_fact"]["gitlab_external_url_computed"]
        assert jinja2.Template(template).render(gitlab_host=host, gitlab_https_port=port) == expected


class TestGitlabHostPlaybookChecks:
    """FR-2.1: every playbook check applies the shared rule instead of a hostname-only regex."""

    @pytest.mark.parametrize("path", GITLAB_HOST_CHECKS, ids=lambda path: path.parent.parent.name)
    def test_check_uses_the_shared_rule(self, path):
        """The hostname/IPv4 regex is gone and validate_host_value runs on gitlab_host."""
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"gitlab_host[^\n]*is regex\(", text)
        rule = [task for task in _flatten(_yaml(path)) if "validate_host_value" in task]
        assert rule and all(task["validate_host_value"]["field"] == "gitlab_host" for task in rule)

    @pytest.mark.parametrize("path", [
        BS / "roles" / "hosted_gitlab" / "tasks" / "prereq_checks.yml",
        BS / "roles" / "gitlab_passwordless_ssh" / "tasks" / "prereq_checks.yml",
    ], ids=lambda path: path.parent.parent.name)
    def test_hosted_prechecks_require_reachability(self, path):
        """FR-2.1: hosted prechecks fail before any change when gitlab_host is not reachable."""
        rule = [task for task in _flatten(_yaml(path)) if "validate_host_value" in task]
        assert rule[0]["validate_host_value"]["reachable_port"] == "{{ gitlab_reachability_port }}"
        assert rule[0]["delegate_to"] == "localhost"
        role_vars = _yaml(path.parent.parent / "vars" / "main.yml")
        assert role_vars["gitlab_reachability_port"] == 22
