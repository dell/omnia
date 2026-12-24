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

"""TC-UT-005 hosted_gitlab role templates and tasks (ER-BSM-006 FR-3.1, FR-3.2).

Isolation: the role templates and task files rendered with Jinja2, and openssl on
throw-away certificates in a temporary directory. No network, container or GitLab
call is made. The identity plan and the external URL rule are covered by
test_hosted_gitlab_dual_stack.py.
"""

import json
import re
import shlex
import shutil
import subprocess  # nosec B404 - fixed openssl argv in tests
from pathlib import Path

import jinja2
import pytest
import yaml

pytestmark = pytest.mark.unit

BS = Path(__file__).resolve().parents[5] / "src" / "build_stream"
HOSTED = BS / "roles" / "hosted_gitlab"
SSH_ROLE = BS / "roles" / "gitlab_passwordless_ssh"
TLS_TASKS = HOSTED / "tasks" / "generate_tls_certs.yml"
PIN_TASKS = SSH_ROLE / "tasks" / "pin_host_key.yml"

GITLAB_V4 = "172.16.107.60"
GITLAB_V6 = "fd00::60"
GITLAB_NAME = "gitlab.omnia.test"
OIM_NAME = "omniacp.omnia.test"
OIM_V4 = "172.16.107.254"
OIM_V6 = "fd00::150"
BRACKETED_URL = "https://[fd00::60]:443"


needs_openssl = pytest.mark.skipif(
    shutil.which("openssl") is None, reason="openssl not installed")
def _read(path):
    """Return the text of a file."""
    return Path(path).read_text(encoding="utf-8")


def _yaml(path):
    """Parse a YAML file."""
    return yaml.safe_load(_read(path))


def _walk(tasks):
    """Yield every task including those nested in block, rescue and always."""
    for task in tasks or []:
        if isinstance(task, dict):
            yield task
            for key in ("block", "rescue", "always"):
                yield from _walk(task.get(key))


def _task(path, name):
    """Return the task called name from a task file or playbook."""
    data = _yaml(path)
    if "hosts" in data[0]:
        tasks = [t for play in data for t in play.get("tasks", [])]
    else:
        tasks = data
    found = [t for t in _walk(tasks) if t.get("name") == name]
    assert found, f"task {name!r} not found in {path}"
    return found[0]


def _env(trim=False):
    """Return a Jinja2 environment with the Ansible filters the templates use."""
    env = jinja2.Environment(
        undefined=jinja2.StrictUndefined, trim_blocks=trim, lstrip_blocks=False)
    env.filters["to_json"] = json.dumps
    env.filters["bool"] = bool
    env.filters["quote"] = lambda value: shlex.quote(str(value))
    env.filters["regex_replace"] = lambda value, pattern, replacement: re.sub(
        pattern, replacement, str(value))
    env.tests["match"] = lambda value, pattern: re.match(pattern, str(value)) is not None
    return env


def _render(template, trim=False, **context):
    """Render a Jinja2 template string."""
    return _env(trim).from_string(template).render(**context)


# --------------------------------------------------------------------------- GitLab URLs
class TestGitlabBaseUrlInTasks:
    """FR-3.1: the GitLab URLs built in the role tasks bracket an IPv6 literal."""

    @pytest.mark.parametrize("path,name", [
        (BS / "playbooks" / "build" / "sync_gitlab_files.yml", "Set GitLab external URL"),
        (BS / "roles" / "pxe_buildstream_manager" / "tasks" / "upload_to_gitlab.yml",
         "Set external URL"),
    ], ids=["playbook", "upload_role"])
    def test_playbook_and_upload_role_urls(self, path, name):
        """GIVEN fd00::60 WHEN the playbook and upload role build the URL THEN it is bracketed."""
        facts = _task(path, name)["ansible.builtin.set_fact"]
        template = facts["gitlab_external_url_computed"]
        rendered = _render(template, gitlab_host=GITLAB_V6, gitlab_https_port=443)
        assert rendered.strip() == BRACKETED_URL

    def test_external_url_of_gitlab_rb_brackets_without_default_port(self):
        """external_url is https://[fd00::60] (no :443)."""
        task = _task(HOSTED / "tasks" / "configure_gitlab.yml", "Set external URL")
        template = task["ansible.builtin.set_fact"]["gitlab_external_url_computed"]
        rendered = _render(template, gitlab_host=GITLAB_V6, gitlab_https_port=443)
        assert rendered.strip() == "https://[fd00::60]"


# --------------------------------------------------------------------------- templates
def _san_context(dns, ips, subject):
    """Return the variables san.cnf.j2 needs."""
    return {
        "gitlab_server_key_bits": 2048,
        "_gitlab_san_dns": dns,
        "_gitlab_san_ips": ips,
        "_gitlab_cert_subject": subject,
    }


def _run(argv):
    """Run a fixed argv and return the completed process (non-zero exit raises)."""
    return subprocess.run(  # nosec B603
        argv, check=True, capture_output=True, text=True, timeout=60)


class TestSanTemplate:
    """The server certificate SAN template follows the plan."""

    @pytest.mark.parametrize("trim", [False, True], ids=["plain", "ansible_trim_blocks"])
    @pytest.mark.parametrize("dns,ips,expected", [
        ([], [GITLAB_V6], "subjectAltName = IP:fd00::60"),
        ([GITLAB_NAME], [], "subjectAltName = DNS:gitlab.omnia.test"),
        ([OIM_NAME], [OIM_V4, OIM_V6],
         f"subjectAltName = DNS:{OIM_NAME},IP:{OIM_V4},IP:{OIM_V6}"),
    ])
    def test_entry_types(self, trim, dns, ips, expected):
        """DNS and IP entries are typed correctly in both sections of the file."""
        text = _render(
            _read(HOSTED / "templates" / "san.cnf.j2"), trim=trim,
            **_san_context(dns, ips, "x"))
        lines = [line for line in text.splitlines() if line.startswith("subjectAltName")]
        assert lines == [expected, expected]

    @needs_openssl
    def test_generated_ipv6_certificate_passes_checkip_and_has_no_dns(self, tmp_path):
        """GIVEN gitlab_host fd00::60 THEN the certificate has IP fd00::60 and no DNS entry."""
        san = _render(
            _read(HOSTED / "templates" / "san.cnf.j2"),
            **_san_context([], [GITLAB_V6], GITLAB_V6))
        cert = str(tmp_path / "c")
        (tmp_path / "san.cnf").write_text(san, encoding="utf-8")
        _run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
              "-keyout", str(tmp_path / "k"), "-out", cert,
              "-config", str(tmp_path / "san.cnf"), "-extensions", "server_ext"])
        ext = _run(["openssl", "x509", "-noout", "-ext", "subjectAltName", "-in", cert]).stdout
        assert "DNS:" not in ext and "IP Address:" in ext
        # OpenSSL prints the address expanded: a plain text search would miss it.
        assert "IP Address:fd00::60" not in ext
        check = _run(["openssl", "x509", "-noout", "-in", cert, "-checkip", GITLAB_V6]).stdout
        assert "does match" in check
        # Newer OpenSSL exits non-zero when the address does not match, older
        # versions exit 0; the "NOT match" text is the portable signal.
        other = subprocess.run(  # nosec B603
            ["openssl", "x509", "-noout", "-in", cert, "-checkip", "fd00::61"],
            check=False, capture_output=True, text=True, timeout=60)
        assert "NOT match" in f"{other.stdout}{other.stderr}"
        assert "does match" not in other.stdout


class TestGitlabRb:
    """gitlab.rb listens on IPv6 only when the GitLab host has IPv6."""

    @staticmethod
    def _render_rb(ipv6):
        """Render gitlab.rb.j2 with the IPv6 listen flag set to ipv6."""
        role_vars = _yaml(HOSTED / "vars" / "main.yml")
        context = {
            "ansible_managed": "managed",
            "gitlab_external_url_computed": "https://[fd00::60]",
            "gitlab_https_port": 443,
            "gitlab_ssl_dir": "/etc/gitlab/ssl",
            "gitlab_host": GITLAB_V6,
            "gitlab_nginx_ssl_protocols": "TLSv1.2",
            "gitlab_nginx_ssl_ciphers": ["A"],
            "gitlab_nginx_hsts_max_age": 1,
            "gitlab_ssh_port": 22,
            "gitlab_disable_prometheus": True,
            "gitlab_puma_workers": 2,
            "gitlab_sidekiq_concurrency": 5,
            "gitlab_package_name": role_vars["gitlab_package_name"],
            "gitlab_nginx_listen_addresses_ipv6": role_vars[
                "gitlab_nginx_listen_addresses_ipv6"],
            "gitlab_nginx_listen_ipv6": ipv6,
        }
        return _render(_read(HOSTED / "templates" / "gitlab.rb.j2"), trim=True, **context)

    def test_listen_addresses_include_ipv6_when_the_host_has_ipv6(self):
        """GIVEN a host with IPv6 THEN nginx listens on * and [::]."""
        text = self._render_rb(True)
        assert "nginx['listen_addresses'] = [\"*\", \"[::]\"]" in text
        assert "external_url 'https://[fd00::60]'" in text

    def test_ipv4_only_host_keeps_the_default(self):
        """GIVEN an IPv4-only host THEN the nginx default is untouched."""
        assert "listen_addresses" not in self._render_rb(False)


# --------------------------------------------------------------------------- tasks wiring
class TestHostedGitlabTasks:
    """The hosted_gitlab tasks use the plan and the openssl identity checks."""

    def test_plan_runs_before_any_change(self):
        """The plan (and its literal-on-host precheck) runs before any change is made."""
        names = [t["ansible.builtin.include_tasks"] for t in _yaml(HOSTED / "tasks" / "main.yml")]
        plan = names.index("plan_gitlab_identity.yml")
        assert names.index("validate_prerequisites.yml") < plan
        assert plan < names.index("install_packages.yml")
        assert plan < names.index("generate_tls_certs.yml") < names.index("configure_gitlab.yml")

    def test_plan_task_uses_the_module_and_feeds_the_facts(self):
        """The plan task runs the module on localhost and sets the derived facts."""
        tasks = _yaml(HOSTED / "tasks" / "plan_gitlab_identity.yml")
        plan = next(t for t in tasks if "hosted_gitlab_plan" in t)
        assert plan["delegate_to"] == "localhost"
        fact_task = next(t for t in tasks if "ansible.builtin.set_fact" in t)
        facts = fact_task["ansible.builtin.set_fact"]
        assert facts["gitlab_nginx_listen_ipv6"] == "{{ _gitlab_plan.host_ipv6 | bool }}"
        assert facts["_gitlab_identity_checks"] == "{{ _gitlab_plan.identity_checks }}"

    def test_reissue_check_uses_openssl_not_a_san_text_search(self):
        """FR-3.1: the reissue decision uses openssl -checkhost/-checkip results."""
        assert "gitlab_cert_san_pattern" not in _read(TLS_TASKS)
        assert "gitlab_cert_san_pattern" not in _yaml(HOSTED / "vars" / "main.yml")
        check = _task(TLS_TASKS, "Check the server certificate names every planned identity")
        assert check["loop"] == "{{ _gitlab_identity_checks }}"
        argv = check["ansible.builtin.command"]["argv"]
        assert argv[-2:] == ["{{ item.flag }}", "{{ item.value }}"]
        decision = _task(TLS_TASKS, "Determine if the server certificate must be re-issued")
        expression = decision["ansible.builtin.set_fact"]["_server_cert_needs_reissue"]
        assert "_server_cert_missing_identities | length > 0" in expression

    @pytest.mark.parametrize("stdout,missing", [
        ("IP fd00::60 does match certificate", []),
        ("IP fd00::60 does NOT match certificate", [GITLAB_V6]),
        ("Could not open file", [GITLAB_V6]),
    ])
    def test_missing_identity_expression(self, stdout, missing):
        """An IPv6 literal that openssl matches is not missing, so a rerun does not reissue."""
        task = _task(TLS_TASKS, "Collect the identities the server certificate does not name")
        template = task["ansible.builtin.set_fact"]["_server_cert_missing_identities"]
        env = _env()
        env.tests["search"] = lambda value, pattern: pattern in str(value)
        item = {"flag": "-checkip", "value": GITLAB_V6}
        results = {"results": [{"item": item, "stdout": stdout, "rc": 0}]}
        rendered = env.from_string(template).render(_server_cert_identity_checks=results)
        assert yaml.safe_load(rendered.strip()) == missing

    @pytest.mark.parametrize("item,address,expect_resolve", [
        (GITLAB_V6, GITLAB_V6, False),
        (GITLAB_V6, "", True),
        (GITLAB_V4, "", True),
    ])
    def test_family_probe_argv(self, item, address, expect_resolve):
        """Each address is probed with verification; a hostname is pinned with --resolve."""
        task = _task(
            HOSTED / "tasks" / "configure_gitlab.yml",
            "Probe GitLab HTTPS on each address of gitlab_host")
        block = task.get("block") or [task]
        argv_template = block[0]["ansible.builtin.command"]["argv"]
        host = GITLAB_V6 if address else GITLAB_NAME
        url = "https://[fd00::60]" if address else f"https://{GITLAB_NAME}"
        rendered = _render(
            argv_template, item=item, _gitlab_plan={"address": address}, gitlab_host=host,
            gitlab_https_port=443, gitlab_ca_cert_file="/root/gitlab-certs/ca.crt",
            gitlab_external_url_computed=url)
        argv = yaml.safe_load(rendered)
        assert argv[0] == "curl" and "-g" in argv and "--cacert" in argv
        assert argv[-1] == f"{url}/api/v4/version"
        if expect_resolve:
            bracketed = f"[{item}]" if ":" in item else item
            assert argv[argv.index("--resolve") + 1] == f"{GITLAB_NAME}:443:{bracketed}"
        else:
            assert "--resolve" not in argv

    @pytest.mark.parametrize("ipv6", [True, False])
    def test_runner_network_ipv6(self, ipv6):
        """The runner network gets IPv6 only when the GitLab host has IPv6."""
        runner_tasks = HOSTED / "tasks" / "deploy_runner.yml"
        task = _task(runner_tasks, "Create dedicated GitLab runner network quadlet")
        text = _render(
            task["ansible.builtin.copy"]["content"], trim=True,
            gitlab_runner_network_name="gitlab_runner_net",
            gitlab_runner_network_ipv6=ipv6)
        assert ("IPv6=true" in text) is ipv6
        recreate = _task(
            runner_tasks, "Recreate the GitLab runner network when its IPv6 setting changed")
        assert any("ipv6_enabled" in cond for cond in recreate["when"])


class TestRunnerHostPinning:
    """FR-3.1: gitlab_host is pinned in the runner containers, so no container lookup is needed."""

    RUNNER_TASKS = HOSTED / "tasks" / "deploy_runner.yml"
    PIN_TASK = "Pin gitlab_host to the GitLab host addresses in the runner containers"

    @staticmethod
    def _entries(kind, probe_addresses, gitlab_host=GITLAB_NAME):
        """Render the pinning fact for a plan kind and the probed addresses."""
        task = _task(TestRunnerHostPinning.RUNNER_TASKS, TestRunnerHostPinning.PIN_TASK)
        template = task["ansible.builtin.set_fact"]["_gitlab_runner_host_entries"]
        rendered = _render(
            template, gitlab_host=gitlab_host, _gitlab_plan={"kind": kind},
            _gitlab_probe_addresses=probe_addresses)
        return yaml.safe_load(rendered.strip())

    @pytest.mark.parametrize("probe,expected", [
        ([GITLAB_V4], [f"{GITLAB_NAME}:{GITLAB_V4}"]),
        ([GITLAB_V6], [f"{GITLAB_NAME}:{GITLAB_V6}"]),
        ([GITLAB_V4, GITLAB_V6], [f"{GITLAB_NAME}:{GITLAB_V4}", f"{GITLAB_NAME}:{GITLAB_V6}"]),
        ([], []),
    ], ids=["ipv4_only", "ipv6_only", "dual_stack", "no_address_on_the_host"])
    def test_hostname_is_pinned_to_every_probed_address(self, probe, expected):
        """A hostname gitlab_host is pinned to the addresses the GitLab host answers on."""
        assert self._entries("hostname", probe) == expected

    @pytest.mark.parametrize("kind,host", [("ipv4", GITLAB_V4), ("ipv6", GITLAB_V6)])
    def test_literal_host_needs_no_entry(self, kind, host):
        """A literal gitlab_host is already an address in the URL, so nothing is pinned."""
        assert self._entries(kind, [host], gitlab_host=host) == []

    def test_registration_passes_the_entries_to_podman(self):
        """The register container receives one --add-host argument per entry."""
        task = _task(self.RUNNER_TASKS, "Register GitLab runner with authentication token")
        container = task["containers.podman.podman_container"]
        rendered = _render(
            container["cmd_args"],
            _gitlab_runner_host_entries=[
                f"{GITLAB_NAME}:{GITLAB_V4}", f"{GITLAB_NAME}:{GITLAB_V6}"])
        assert yaml.safe_load(rendered) == [
            f"--add-host={GITLAB_NAME}:{GITLAB_V4}", f"--add-host={GITLAB_NAME}:{GITLAB_V6}"]
        assert task["until"] == "_gitlab_runner_registration is succeeded"

    def test_job_containers_get_the_entries_from_the_runner_configuration(self):
        """The reconciled config.toml gives the job containers the same entries."""
        task = _task(
            self.RUNNER_TASKS, "Reconcile managed executor settings in the runner configuration")
        line = next(item["line"] for item in task["loop"] if "extra_hosts" in item["regexp"])
        rendered = _render(line, _gitlab_runner_host_entries=[f"{GITLAB_NAME}:{GITLAB_V6}"])
        assert rendered.strip() == f'extra_hosts = ["{GITLAB_NAME}:{GITLAB_V6}"]'
        empty = _render(line, _gitlab_runner_host_entries=[])
        assert empty.strip() == "extra_hosts = []"

    @pytest.mark.parametrize("entries", [
        [],
        [f"{GITLAB_NAME}:{GITLAB_V4}"],
        [f"{GITLAB_NAME}:{GITLAB_V4}", f"{GITLAB_NAME}:{GITLAB_V6}"],
    ], ids=["literal", "single_family", "dual_stack"])
    def test_runner_quadlet_pins_every_entry(self, entries):
        """The runner Quadlet passes one --add-host per entry and nothing when there is none."""
        text = _render(
            _read(HOSTED / "templates" / "gitlab_runner.container.j2"), trim=True,
            gitlab_runner_container_name="gitlab-runner",
            gitlab_runner_image="docker.io/gitlab/gitlab-runner:v19.6.2",
            gitlab_runner_network_quadlet="gitlab_runner.network",
            gitlab_runner_config_path="/srv/gitlab-runner/config",
            podman_socket_path="/run/podman/podman.sock",
            docker_socket_path="/var/run/docker.sock",
            gitlab_restart_policy="always",
            _gitlab_runner_host_entries=entries)
        assert [line for line in text.splitlines() if line.startswith("PodmanArgs=")] == [
            f"PodmanArgs=--add-host={entry}" for entry in entries]


class TestBsmApiHostPinning:
    """FR-4.1: the API hostname of BSM_API_URL resolves inside the job containers."""

    RUNNER_TASKS = HOSTED / "tasks" / "deploy_runner.yml"
    PIN_TASK = "Pin the BSM API hostname to the OIM addresses in the runner containers"
    RESOLVE_TASK = "Resolve the BSM API hostname on the OIM"
    UNPINNABLE = _yaml(HOSTED / "vars" / "main.yml")["gitlab_unpinnable_address_pattern"]

    def _entries(self, addresses, api_name=OIM_NAME, existing=None):
        """Render the pinning fact for the addresses the OIM resolves the API name to."""
        task = _task(self.RUNNER_TASKS, self.PIN_TASK)
        template = task["ansible.builtin.set_fact"]["_gitlab_runner_host_entries"]
        rendered = _render(
            template,
            _gitlab_runner_host_entries=list(existing or []),
            _gitlab_bsm_api_name=api_name,
            _gitlab_bsm_api_addresses={"stdout_lines": list(addresses)},
            gitlab_unpinnable_address_pattern=self.UNPINNABLE)
        return yaml.safe_load(rendered.strip())

    @pytest.mark.parametrize("addresses,expected", [
        ([OIM_V4], [f"{OIM_NAME}:{OIM_V4}"]),
        ([OIM_V6], [f"{OIM_NAME}:{OIM_V6}"]),
        ([OIM_V4, OIM_V6], [f"{OIM_NAME}:{OIM_V4}", f"{OIM_NAME}:{OIM_V6}"]),
    ], ids=["ipv4_only", "ipv6_only", "dual_stack"])
    def test_api_name_is_pinned_to_every_address_the_oim_answers_on(self, addresses, expected):
        """The API hostname is pinned once per family the OIM resolves it to."""
        assert self._entries(addresses) == expected

    def test_the_gitlab_host_entries_are_kept(self):
        """Pinning the API name never drops the gitlab_host entries pinned before it."""
        existing = [f"{GITLAB_NAME}:{GITLAB_V4}"]
        assert self._entries([OIM_V4], existing=existing) == [
            f"{GITLAB_NAME}:{GITLAB_V4}", f"{OIM_NAME}:{OIM_V4}"]

    @pytest.mark.parametrize("address", ["127.0.0.1", "::1", "fe80::1"])
    def test_addresses_a_container_cannot_reach_are_dropped(self, address):
        """A loopback or link-local address of the OIM is never pinned in a container."""
        assert self._entries([address, OIM_V4]) == [f"{OIM_NAME}:{OIM_V4}"]

    def test_a_name_the_oim_does_not_resolve_pins_nothing(self):
        """An unresolvable API name leaves the entries exactly as gitlab_host left them."""
        existing = [f"{GITLAB_NAME}:{GITLAB_V4}"]
        assert self._entries([], existing=existing) == existing
        assert self._entries([]) == []

    def test_the_resolve_task_is_skipped_for_a_literal_or_missing_name(self):
        """FR-4.1 writes a hostname, so a literal or empty name resolves nothing."""
        task = _task(self.RUNNER_TASKS, self.RESOLVE_TASK)
        assert task["delegate_to"] == "localhost"
        assert task["changed_when"] is False
        conditions = " ".join(task["when"])
        assert "length > 0" in conditions
        assert "':' not in" in conditions


# --------------------------------------------------------------------------- FR-3.2
class TestSshPinning:
    """FR-3.2: SSH host key pinning works for an IPv6 gitlab_host."""

    def test_known_key_is_verified_against_the_pinned_fingerprint(self):
        """A pinned key mismatch stops deployment also when known_hosts holds a key."""
        block = _task(PIN_TASKS, "Verify the known GitLab host key against the pinned fingerprint")
        assert "_gitlab_known_host.rc == 0" in block["when"]
        compute = _task(PIN_TASKS, "Compute fingerprints of the known GitLab host keys")
        assert compute["ansible.builtin.command"]["argv"][:3] == ["ssh-keygen", "-l", "-F"]
        stop = _task(
            PIN_TASKS, "Stop when the known GitLab host key does not match the pinned fingerprint")
        assert stop["ansible.builtin.assert"]["fail_msg"] == "{{ gitlab_host_key_mismatch_msg }}"

    def test_ssh_commands_take_an_unbracketed_ipv6_host(self):
        """ssh tools take gitlab_host as given; an IPv6 literal is never bracketed."""
        assert "[{{ gitlab_host }}]" not in _read(PIN_TASKS)
        scan = _task(PIN_TASKS, "Scan the GitLab host key")
        assert scan["ansible.builtin.command"]["argv"][-1] == "{{ gitlab_host }}"

    @needs_openssl
    def test_ssh_keygen_finds_an_ipv6_known_hosts_entry(self, tmp_path):
        """ssh-keygen -F and -l -F find a known_hosts line keyed by an IPv6 literal."""
        if shutil.which("ssh-keygen") is None:
            pytest.skip("ssh-keygen not installed")
        key = str(tmp_path / "k")
        known = str(tmp_path / "known_hosts")
        _run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key])
        pub = _read(f"{key}.pub").split()
        (tmp_path / "known_hosts").write_text(
            f"{GITLAB_V6} {pub[0]} {pub[1]}\n", encoding="utf-8")
        fingerprint = _run(["ssh-keygen", "-l", "-f", f"{key}.pub"]).stdout.split()[1]
        found = subprocess.run(  # nosec B603
            ["ssh-keygen", "-l", "-F", GITLAB_V6, "-f", known],
            capture_output=True, text=True, check=False)
        assert found.returncode == 0 and fingerprint in found.stdout
        other = subprocess.run(  # nosec B603
            ["ssh-keygen", "-F", "fd00::61", "-f", known],
            capture_output=True, text=True, check=False)
        assert other.returncode != 0
