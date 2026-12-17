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

"""Playbook wiring of the API listener and certificate (ER-BSM-006 FR-1.1, FR-1.2, FR-7.2)."""

from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

BS = Path(__file__).resolve().parents[5] / "src" / "build_stream"
PREPARE = BS / "playbooks" / "prepare" / "prepare_build_stream.yml"
DEPLOY = BS / "roles" / "deploy_bsm" / "tasks" / "deploy_build_stream.yml"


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

    def test_missing_admin_ipv4_stops_before_the_plan(self, first_play):
        """FR-1.2: an empty SYSTEM_ADMIN_NIC_IPV4 stops the run instead of dropping the identity."""
        names = [task.get("name", "") for task in first_play]
        check = names.index("Require the OIM admin IPv4 from omnia.env")
        assert check < names.index("Plan the Build Stream API addresses and certificate")
        assert "SYSTEM_ADMIN_NIC_IPV4" in first_play[check]["ansible.builtin.assert"]["that"][0]

    def test_prepare_does_not_publish_the_url(self):
        """Prepare writes an empty bsm_api_url; execute publishes it after the gate."""
        status = _yaml(PREPARE)[-1]["tasks"][0]["ansible.builtin.copy"]["content"]
        assert 'bsm_api_url: ""' in status
        assert "'[' ~ gitlab_host ~ ']'" in status

    def test_status_host_is_the_api_hostname(self):
        """FR-4.1: the status build_stream_host is the planned API hostname, not the configured address."""
        status = _yaml(PREPARE)[-1]["tasks"][0]["ansible.builtin.copy"]["content"]
        assert "build_stream_host: \"{{ build_stream_api_plan.advertised_name | default('') }}\"" in status
        assert "build_stream_host | default" not in status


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
