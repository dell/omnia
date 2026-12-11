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

"""Playbook wiring of the API listener, certificate and host rule (ER-BSM-006 FR-1.1, FR-1.2, FR-2.1, FR-7.2)."""

import re
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

BS = Path(__file__).resolve().parents[5] / "src" / "build_stream"
PREPARE = BS / "playbooks" / "prepare" / "prepare_build_stream.yml"
DEPLOY = BS / "roles" / "deploy_bsm" / "tasks" / "deploy_build_stream.yml"
GITLAB_HOST_CHECKS = [
    BS / "roles" / "credential_utility" / "tasks" / "main.yml",
    BS / "roles" / "gitlab_passwordless_ssh" / "tasks" / "prereq_checks.yml",
    BS / "roles" / "hosted_gitlab" / "tasks" / "prereq_checks.yml",
    BS / "roles" / "hosted_gitlab" / "tasks" / "set_pipeline_variables.yml",
    BS / "roles" / "pxe_buildstream_manager" / "tasks" / "gitlab_host.yml",
    BS / "roles" / "pxe_buildstream_manager" / "tasks" / "upload_to_gitlab.yml",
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


def _named(tasks, name_part):
    found = [task for task in _flatten(tasks) if name_part in str(task.get("name", ""))]
    assert len(found) == 1, f"expected one task matching {name_part!r}, got {len(found)}"
    return found[0]


class TestPrepareRunsThePlanBeforeAnyChange:
    """FR-7.2 / FR-1.2: the plan and the certificate check run before Postgres or the API change."""

    @pytest.fixture(name="first_play", scope="class")
    def fixture_first_play(self):
        return _yaml(PREPARE)[0]["tasks"]

    def test_plan_task_inputs(self, first_play):
        """The plan gets the configured value, the removed name, omnia.env and the OIM addresses."""
        args = _named(first_play, "Plan the Build Stream API")["build_stream_api_plan"]
        assert args["build_stream_host"] == "{{ build_stream_host | default('') }}"
        assert "build_stream_host_ip" in args["removed_host_value"]
        for key, env in (("oim_hostname", "SYSTEM_OIM_HOSTNAME"), ("oim_ipv4", "SYSTEM_ADMIN_NIC_IPV4"),
                         ("oim_ipv6", "SYSTEM_ADMIN_NIC_IPV6")):
            assert env in args[key]
        assert "ansible_all_ipv6_addresses" in args["local_addresses"]
        assert args["cert_path"].endswith("/build_stream/ssl/bs_cert.pem")
        assert args["key_path"].endswith("/build_stream/ssl/bs_key.pem")

    def test_plan_runs_before_credentials_and_host_registration(self, first_play):
        """No credential file, network or container is touched before the plan passes."""
        names = [task.get("name", "") for task in first_play]
        plan = names.index("Plan the Build Stream API addresses and certificate")
        assert plan < names.index("Load build_stream credentials for Postgres")
        assert plan < names.index("Register OIM host for BuildStream deployment")

    def test_plan_results_are_passed_to_the_oim_host(self, first_play):
        """The bind set, identities and network family reach the postgres and deploy_bsm roles."""
        host = _named(first_play, "Register OIM host")["ansible.builtin.add_host"]
        for key in ("build_stream_host", "build_stream_api_bind_addresses", "build_stream_api_san_dns",
                    "build_stream_api_san_ips", "build_stream_api_subject",
                    "build_stream_api_network_ipv6", "build_stream_api_cert_state"):
            assert key in host, key
        assert "build_stream_host_ip" not in host

    def test_public_address_exposure_is_reported(self, first_play):
        """Req-SEC-I-7: a bound address outside the admin network is called out."""
        warn = _named(first_play, "Warn about API addresses outside the admin network")
        assert warn["when"] == "build_stream_api_plan.outside_admin_addresses | length > 0"

    def test_published_url_brackets_an_ipv6_literal(self):
        """The URL published after the gate stays valid when build_stream_host is an IPv6 literal."""
        hosted = (BS / "roles" / "hosted_gitlab" / "tasks" / "set_pipeline_variables.yml").read_text(encoding="utf-8")
        external = EXTERNAL_PUBLISH.read_text(encoding="utf-8")
        assert "'[' ~ build_stream_host ~ ']'" in hosted
        assert "'[' ~ build_stream_host ~ ']'" in external


class TestCertificateIsGeneratedOnlyWhenAbsent:
    """FR-1.2: generated on a fresh install; an installed certificate is never regenerated."""

    @pytest.fixture(name="tasks", scope="class")
    def fixture_tasks(self):
        return _yaml(DEPLOY)

    def test_generation_needs_both_files_absent(self, tasks):
        """The generate decision is 'no certificate and no key installed'."""
        decide = _named(tasks, "Decide whether to generate the API certificate")
        assert "length == 0" in decide["ansible.builtin.set_fact"]["cert_generation_needed"]
        block = _named(tasks, "Generate the API certificate with every required identity")
        assert block["when"] == "cert_generation_needed | bool"

    def test_no_regeneration_path_remains(self):
        """Expiry, key mismatch or a missing identity no longer regenerate in deploy_bsm."""
        text = DEPLOY.read_text(encoding="utf-8")
        assert "cert_regeneration_needed" not in text
        assert "-checkend" not in text
        assert "ansible_default_ipv4" not in text

    def test_new_certificate_uses_the_planned_identities(self, tasks):
        """Subject and SAN come from build_stream_api_plan; the key and certificate stay 0600."""
        generate = _named(tasks, "Generate self-signed API certificate")
        argv = generate["ansible.builtin.command"]["argv"]
        assert "/C=US/ST=State/L=City/O=Omnia/CN={{ build_stream_ssl_subject }}" in argv
        assert "subjectAltName={{ build_stream_ssl_san }}" in argv
        for flag in ("basicConstraints=critical,CA:FALSE", "extendedKeyUsage=serverAuth", "-sha256"):
            assert flag in argv, flag
        restrict = _named(tasks, "Restrict the API certificate and key to root")
        assert restrict["ansible.builtin.file"]["mode"] == "{{ build_stream_ssl_file_mode }}"

    def test_failed_generation_leaves_no_partial_files(self, tasks):
        """A failed generation removes what it wrote and stops."""
        block = _named(tasks, "Generate the API certificate with every required identity")
        rescue = [task["name"] for task in block["rescue"]]
        assert rescue == ["Remove a partial certificate or key after a failed generation",
                          "Stop after a failed certificate generation"]

    def test_new_fingerprint_and_holders_are_reported(self, tasks):
        """The run prints the new SHA-256 fingerprint and the holders to refresh."""
        report = _named(tasks, "Report the new API certificate and its holders")
        assert "build_stream_cert_holders_msg" in str(report["ansible.builtin.debug"]["msg"])


class TestHealthOnEveryBoundAddress:
    """FR-1.1: every bound address answers, and a failure names the address."""

    @pytest.fixture(name="tasks", scope="class")
    def fixture_tasks(self):
        return _yaml(DEPLOY)

    def test_health_loops_over_the_bind_set(self, tasks):
        """Each bound address is checked in its own loop iteration, not as one looped retry."""
        health = _named(tasks, "Verify API health on each bound address")
        assert health["loop"] == "{{ build_stream_api_bind_addresses }}"
        assert health["loop_control"]["loop_var"] == "bound_address"
        assert "verify_api_health.yml" in health["ansible.builtin.include_tasks"]

    def test_each_address_retries_on_its_own_result(self):
        """The per-address check brackets IPv6, verifies TLS and retries on its own status."""
        check = _yaml(BS / "roles" / "deploy_bsm" / "tasks" / "verify_api_health.yml")[0]
        assert "'[' ~ bound_address ~ ']'" in check["ansible.builtin.uri"]["url"]
        assert check["ansible.builtin.uri"]["validate_certs"] is True
        assert "api_health.status" in check["until"] and "retries" in check

    def test_unhealthy_address_is_named(self):
        """The failure names the one address that does not answer."""
        fail = _yaml(BS / "roles" / "deploy_bsm" / "tasks" / "verify_api_health.yml")[1]
        assert fail["when"] == "api_health.status | default(0) != health_check_status_code"
        assert fail["vars"]["unhealthy_address"] == "{{ bound_address }}"


HOSTED_PUBLISH = BS / "roles" / "hosted_gitlab" / "tasks" / "publish_bsm_api_url.yml"
EXTERNAL_PUBLISH = BS / "roles" / "external_gitlab" / "tasks" / "publish_bsm_api_url.yml"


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

    def test_prepare_does_not_publish_the_url(self):
        """Prepare writes an empty bsm_api_url; execute publishes it after the gate."""
        status = _yaml(PREPARE)[-1]["tasks"][0]["ansible.builtin.copy"]["content"]
        assert 'bsm_api_url: ""' in status

    def test_gitlab_failure_messages_name_the_gate(self):
        """Both modes stop with a message that says the URL was not published."""
        hosted = _yaml(BS / "roles" / "hosted_gitlab" / "vars" / "main.yml")
        external = _yaml(BS / "roles" / "external_gitlab" / "vars" / "main.yml")
        assert "was not published" in hosted["gitlab_bs_cert_not_refreshed_msg"]
        assert "was not published" in external["external_gitlab_bs_cert_not_refreshed_msg"]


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
