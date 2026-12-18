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

"""TC-UT-005 hosted_gitlab and FR-5.1 external URL (ER-BSM-006 FR-3.1, FR-3.2, FR-5.1).

Isolation: the shared host rule, the hosted_gitlab_plan module (AnsibleModule
faked), the role templates and task files rendered with Jinja2, and openssl on
throw-away certificates in a temporary directory. No network, container or
GitLab call is made.
"""

import importlib.util
import json
import shlex
import shutil
import socket
import subprocess  # nosec B404 - fixed openssl argv in tests
import sys
import types
from pathlib import Path

import jinja2
import pytest
import yaml

pytestmark = pytest.mark.unit

BS = Path(__file__).resolve().parents[5] / "src" / "build_stream"
PLUGINS = BS / "plugins"
HOST_RULE_PATH = PLUGINS / "module_utils" / "input_validation" / "validators" / "host_rule.py"
HOSTED = BS / "roles" / "hosted_gitlab"
SSH_ROLE = BS / "roles" / "gitlab_passwordless_ssh"

GITLAB_V4 = "172.16.107.60"
GITLAB_V6 = "fd00::60"
OIM_NAME = "omniacp.omnia.test"
OIM_V4 = "172.16.107.254"
OIM_V6 = "fd00::150"
GITLAB_HOST_ADDRESSES = [GITLAB_V4, f"{GITLAB_V6}/64", "fe80::1/64"]
OIM_HOST_ADDRESSES = [OIM_V4, OIM_V6, "fe80::2"]

needs_openssl = pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl not installed")


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(name="rule", scope="module")
def fixture_rule():
    return _load(HOST_RULE_PATH, "bsm_host_rule_hosted_gitlab_test")


def _resolver(table):
    def resolve(name, *_args, **_kwargs):
        if name not in table:
            raise socket.gaierror(name)
        return [(socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, 0))
                for a in table[name]]
    return resolve


def _yaml(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _walk(tasks):
    for task in tasks or []:
        if isinstance(task, dict):
            yield task
            for key in ("block", "rescue", "always"):
                yield from _walk(task.get(key))


def _task(path, name):
    data = _yaml(path)
    tasks = [t for play in data for t in play.get("tasks", [])] if "hosts" in data[0] else data
    found = [t for t in _walk(tasks) if t.get("name") == name]
    assert found, f"task {name!r} not found in {path}"
    return found[0]


def _env(trim=False):
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, trim_blocks=trim, lstrip_blocks=False)
    env.filters["to_json"] = json.dumps
    env.filters["bool"] = bool
    env.filters["quote"] = lambda value: shlex.quote(str(value))
    return env


def _render(template, trim=False, **context):
    return _env(trim).from_string(template).render(**context)


# --------------------------------------------------------------------------- identity plan
class TestHostedGitlabPlan:
    """FR-3.1 / HLD D2: identities describe the GitLab host."""

    def test_ipv6_literal_is_an_ip_entry_only(self, rule):
        """GIVEN gitlab_host fd00::60 THEN the certificate has IP fd00::60 and no DNS entry."""
        plan = rule.plan_hosted_gitlab(GITLAB_V6, GITLAB_HOST_ADDRESSES, "gitlab01")
        assert not plan["errors"]
        assert plan["kind"] == "ipv6"
        assert plan["san_ips"] == [GITLAB_V6]
        assert plan["san_dns"] == []
        assert plan["identity_checks"] == [{"flag": "-checkip", "value": GITLAB_V6}]
        assert plan["probe_addresses"] == [GITLAB_V6]

    def test_ipv4_literal_is_an_ip_entry_only(self, rule):
        """GIVEN an IPv4 literal THEN IP entry only (no DNS entry) and IPv4-only stays IPv4-only."""
        plan = rule.plan_hosted_gitlab(GITLAB_V4, [GITLAB_V4], "gitlab01")
        assert (plan["san_dns"], plan["san_ips"]) == ([], [GITLAB_V4])
        assert plan["host_ipv6"] is False

    def test_hostname_is_a_dns_entry_and_probes_both_families(self, rule):
        """GIVEN gitlab.omnia.test resolving to both addresses THEN DNS entry, both probed, [::] needed."""
        resolver = _resolver({"gitlab.omnia.test": [GITLAB_V4, GITLAB_V6]})
        plan = rule.plan_hosted_gitlab("gitlab.omnia.test", GITLAB_HOST_ADDRESSES, "gitlab01",
                                       resolver=resolver)
        assert not plan["errors"] and not plan["warnings"]
        assert plan["san_dns"] == ["gitlab.omnia.test"]
        assert plan["san_ips"] == []
        assert plan["probe_addresses"] == [GITLAB_V4, GITLAB_V6]
        assert plan["host_ipv6"] is True

    def test_link_local_only_host_has_no_ipv6(self, rule):
        """GIVEN only a link-local IPv6 THEN nginx keeps the IPv4-only default."""
        plan = rule.plan_hosted_gitlab(GITLAB_V4, [GITLAB_V4, "fe80::1/64", "::1"], "gitlab01")
        assert plan["host_ipv6"] is False

    def test_oim_identities_not_added_for_a_separate_host(self, rule):
        """GIVEN GitLab on a server other than the OIM THEN no OIM name and no OIM IPv6."""
        resolver = _resolver({"gitlab.omnia.test": [GITLAB_V4, GITLAB_V6]})
        plan = rule.plan_hosted_gitlab("gitlab.omnia.test", GITLAB_HOST_ADDRESSES, "gitlab01",
                                       oim_hostname=OIM_NAME, oim_ipv4=OIM_V4, oim_ipv6=OIM_V6,
                                       resolver=resolver)
        assert plan["on_oim"] is False
        assert OIM_NAME not in plan["san_dns"] and OIM_V6 not in plan["san_ips"]

    def test_oim_identities_added_when_gitlab_runs_on_the_oim(self, rule):
        """GIVEN gitlab_host is the OIM IPv4 THEN the OIM name and OIM IPv6 are added."""
        plan = rule.plan_hosted_gitlab(OIM_V4, OIM_HOST_ADDRESSES, "oim",
                                       oim_hostname=OIM_NAME, oim_ipv4=OIM_V4, oim_ipv6=OIM_V6)
        assert plan["on_oim"] is True
        assert plan["san_dns"] == [OIM_NAME]
        assert plan["san_ips"] == [OIM_V4, OIM_V6]

    def test_ipv4_only_oim_adds_no_ipv6(self, rule):
        """GIVEN an IPv4-only OIM running GitLab THEN no IPv6 entry is added."""
        plan = rule.plan_hosted_gitlab(OIM_V4, [OIM_V4], "oim", oim_hostname=OIM_NAME, oim_ipv4=OIM_V4)
        assert plan["san_ips"] == [OIM_V4]

    def test_literal_not_on_the_host_fails_naming_host_and_address(self, rule):
        """GIVEN fd00::61 not assigned on the GitLab host THEN the precheck fails naming both."""
        plan = rule.plan_hosted_gitlab("fd00::61", GITLAB_HOST_ADDRESSES, "gitlab01")
        message = " ".join(plan["errors"])
        assert "fd00::61" in message and "gitlab01" in message
        assert plan["san_ips"] == [] and plan["probe_addresses"] == []

    def test_non_canonical_literal_matches_the_canonical_host_address(self, rule):
        """GIVEN fd00:0:0::60 THEN it is the host address fd00::60 in canonical form."""
        plan = rule.plan_hosted_gitlab("fd00:0:0::60", GITLAB_HOST_ADDRESSES, "gitlab01")
        assert not plan["errors"] and plan["san_ips"] == [GITLAB_V6]

    def test_hostname_without_aaaa_on_an_ipv6_host_is_reported(self, rule):
        """AC-003: a missing IPv6 is reported (warning, IPv4 still served)."""
        resolver = _resolver({"gitlab.omnia.test": [GITLAB_V4]})
        plan = rule.plan_hosted_gitlab("gitlab.omnia.test", GITLAB_HOST_ADDRESSES, "gitlab01",
                                       resolver=resolver)
        assert not plan["errors"]
        assert any("no AAAA record" in w for w in plan["warnings"])

    def test_hostname_resolving_elsewhere_is_reported(self, rule):
        resolver = _resolver({"gitlab.omnia.test": [GITLAB_V4, "fd00::99"]})
        plan = rule.plan_hosted_gitlab("gitlab.omnia.test", GITLAB_HOST_ADDRESSES, "gitlab01",
                                       resolver=resolver)
        assert plan["probe_addresses"] == [GITLAB_V4]
        assert any("fd00::99" in w for w in plan["warnings"])

    def test_additional_sans_are_kept_and_deduplicated(self, rule):
        plan = rule.plan_hosted_gitlab(GITLAB_V6, GITLAB_HOST_ADDRESSES, "gitlab01",
                                       additional_dns=["Alias.Omnia.Test"], additional_ips=["fd00:0::60", GITLAB_V4])
        assert plan["san_dns"] == ["alias.omnia.test"]
        assert plan["san_ips"] == [GITLAB_V6, GITLAB_V4]

    def test_invalid_additional_ip_is_an_error(self, rule):
        plan = rule.plan_hosted_gitlab(GITLAB_V6, GITLAB_HOST_ADDRESSES, "gitlab01", additional_ips=["nope"])
        assert any("gitlab_additional_ip_sans entry 'nope'" in e for e in plan["errors"])

    @pytest.mark.parametrize("value", ["[fd00::60]", "fd00::60%eth0", "fe80::1", "{{ x }}", ""])
    def test_invalid_gitlab_host_uses_the_shared_message(self, rule, value):
        """Rejected values return the one gitlab_host message and change nothing."""
        plan = rule.plan_hosted_gitlab(value, GITLAB_HOST_ADDRESSES, "gitlab01")
        assert plan["errors"] and plan["errors"][0].startswith(f"gitlab_host '{value}' is invalid")
        assert plan["san_dns"] == plan["san_ips"] == []


class TestGitlabBaseUrl:
    """FR-3.1: every GitLab URL built from gitlab_host brackets an IPv6 literal."""

    @pytest.mark.parametrize("host,port,expected", [
        (GITLAB_V6, 443, "https://[fd00::60]:443"),
        (GITLAB_V4, 443, "https://172.16.107.60:443"),
        ("gitlab.omnia.test", 8443, "https://gitlab.omnia.test:8443"),
    ])
    def test_shared_base_url(self, rule, host, port, expected):
        assert rule.gitlab_base_url(host, port) == expected

    @pytest.mark.parametrize("path,name", [
        (BS / "playbooks" / "build" / "sync_gitlab_files.yml", "Set GitLab external URL"),
        (BS / "roles" / "pxe_buildstream_manager" / "tasks" / "upload_to_gitlab.yml", "Set external URL"),
    ], ids=["playbook", "upload_role"])
    def test_playbook_and_upload_role_urls(self, path, name):
        """GIVEN fd00::60 WHEN the playbook and the upload role build the URL THEN https://[fd00::60]:443."""
        template = _task(path, name)["ansible.builtin.set_fact"]["gitlab_external_url_computed"]
        assert _render(template, gitlab_host=GITLAB_V6, gitlab_https_port=443).strip() == "https://[fd00::60]:443"

    def test_scheduling_service_url(self):
        """GIVEN fd00::60 WHEN the scheduling service builds the URL THEN https://[fd00::60]:443."""
        sys.path.insert(0, str(BS))
        cadence = _load(BS / "app" / "playbook-watcher" / "cadence_manager.py", "bsm_cadence_dual_stack_test")
        assert cadence._gitlab_url_from(  # pylint: disable=protected-access
            {"gitlab_mode": "hosted", "gitlab_host": GITLAB_V6, "gitlab_https_port": 443}) == "https://[fd00::60]:443"

    def test_external_url_of_gitlab_rb_brackets_without_default_port(self):
        """external_url is https://[fd00::60] (no :443)."""
        template = _task(HOSTED / "tasks" / "configure_gitlab.yml", "Set external URL")[
            "ansible.builtin.set_fact"]["gitlab_external_url_computed"]
        assert _render(template, gitlab_host=GITLAB_V6, gitlab_https_port=443).strip() == "https://[fd00::60]"


# --------------------------------------------------------------------------- module
class ModuleExit(Exception):
    """exit_json was called."""


class ModuleFail(Exception):
    """fail_json was called."""


@pytest.fixture(name="run_plan")
def fixture_run_plan(monkeypatch, rule):
    def run(**params):
        class FakeModule:  # pylint: disable=too-few-public-methods
            def __init__(self, argument_spec, supports_check_mode):
                assert supports_check_mode
                self.params = {k: v.get("default") for k, v in argument_spec.items()}
                self.params.update(params)

            def exit_json(self, **result):
                raise ModuleExit(result)

            def fail_json(self, **result):
                raise ModuleFail(result)

        basic = types.ModuleType("ansible.module_utils.basic")
        basic.AnsibleModule = FakeModule
        validators = types.ModuleType("ansible.module_utils.input_validation.validators")
        validators.host_rule = rule
        for name, module in {
            "ansible": types.ModuleType("ansible"),
            "ansible.module_utils": types.ModuleType("ansible.module_utils"),
            "ansible.module_utils.basic": basic,
            "ansible.module_utils.input_validation": types.ModuleType("ansible.module_utils.input_validation"),
            "ansible.module_utils.input_validation.validators": validators,
        }.items():
            monkeypatch.setitem(sys.modules, name, module)
        module = _load(PLUGINS / "modules" / "hosted_gitlab_plan.py", "bsm_hosted_gitlab_plan_test")
        try:
            module.run_module()
        except ModuleExit as exc:
            return "exit", exc.args[0]
        except ModuleFail as exc:
            return "fail", exc.args[0]
        raise AssertionError("module returned without exit_json or fail_json")
    return run


class TestHostedGitlabPlanModule:
    def test_ipv6_literal_plan(self, run_plan):
        outcome, result = run_plan(gitlab_host=GITLAB_V6, host_addresses=GITLAB_HOST_ADDRESSES)
        assert outcome == "exit" and result["changed"] is False
        assert result["san_ips"] == [GITLAB_V6] and result["host_ipv6"] is True

    def test_unassigned_literal_fails_before_any_change(self, run_plan):
        outcome, result = run_plan(gitlab_host="fd00::61", host_addresses=GITLAB_HOST_ADDRESSES,
                                   host_label="gitlab01")
        assert outcome == "fail"
        assert "fd00::61" in result["msg"] and "gitlab01" in result["msg"]


# --------------------------------------------------------------------------- templates
def _san_context(dns, ips, subject):
    return {"gitlab_server_key_bits": 2048, "_gitlab_san_dns": dns, "_gitlab_san_ips": ips,
            "_gitlab_cert_subject": subject}


class TestSanTemplate:
    @pytest.mark.parametrize("trim", [False, True], ids=["plain", "ansible_trim_blocks"])
    @pytest.mark.parametrize("dns,ips,expected", [
        ([], [GITLAB_V6], "subjectAltName = IP:fd00::60"),
        (["gitlab.omnia.test"], [], "subjectAltName = DNS:gitlab.omnia.test"),
        ([OIM_NAME], [OIM_V4, OIM_V6], f"subjectAltName = DNS:{OIM_NAME},IP:{OIM_V4},IP:{OIM_V6}"),
    ])
    def test_entry_types(self, trim, dns, ips, expected):
        text = _render((HOSTED / "templates" / "san.cnf.j2").read_text(encoding="utf-8"), trim=trim,
                       **_san_context(dns, ips, "x"))
        lines = [line for line in text.splitlines() if line.startswith("subjectAltName")]
        assert lines == [expected, expected]

    @needs_openssl
    def test_generated_ipv6_certificate_passes_checkip_and_has_no_dns(self, tmp_path):
        """GIVEN gitlab_host fd00::60 THEN the generated certificate has IP fd00::60, no DNS entry,
        and openssl -checkip matches (a rerun keeps it)."""
        san = _render((HOSTED / "templates" / "san.cnf.j2").read_text(encoding="utf-8"),
                      **_san_context([], [GITLAB_V6], GITLAB_V6))
        (tmp_path / "san.cnf").write_text(san, encoding="utf-8")
        run = lambda argv: subprocess.run(argv, check=True, capture_output=True, text=True, timeout=60)  # noqa: E731
        run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-keyout", str(tmp_path / "k"), "-out", str(tmp_path / "c"),
             "-config", str(tmp_path / "san.cnf"), "-extensions", "server_ext"])
        ext = run(["openssl", "x509", "-noout", "-ext", "subjectAltName", "-in", str(tmp_path / "c")]).stdout
        assert "DNS:" not in ext and "IP Address:" in ext
        assert "IP Address:fd00::60" not in ext  # printed expanded: a text search would miss it
        check = run(["openssl", "x509", "-noout", "-in", str(tmp_path / "c"), "-checkip", GITLAB_V6]).stdout
        assert "does match" in check
        # Newer OpenSSL exits non-zero when the address does not match, older
        # versions exit 0; the "NOT match" text is the portable signal.
        other = subprocess.run(
            ["openssl", "x509", "-noout", "-in", str(tmp_path / "c"), "-checkip", "fd00::61"],
            check=False, capture_output=True, text=True, timeout=60)
        assert "NOT match" in f"{other.stdout}{other.stderr}"
        assert "does match" not in other.stdout


class TestGitlabRb:
    def _render_rb(self, ipv6):
        role_vars = _yaml(HOSTED / "vars" / "main.yml")
        context = {
            "ansible_managed": "managed", "gitlab_external_url_computed": "https://[fd00::60]",
            "gitlab_https_port": 443, "gitlab_ssl_dir": "/etc/gitlab/ssl", "gitlab_host": GITLAB_V6,
            "gitlab_nginx_ssl_protocols": "TLSv1.2", "gitlab_nginx_ssl_ciphers": ["A"],
            "gitlab_nginx_hsts_max_age": 1, "gitlab_ssh_port": 22, "gitlab_disable_prometheus": True,
            "gitlab_puma_workers": 2, "gitlab_sidekiq_concurrency": 5,
            "gitlab_package_name": role_vars["gitlab_package_name"],
            "gitlab_nginx_listen_addresses_ipv6": role_vars["gitlab_nginx_listen_addresses_ipv6"],
            "gitlab_nginx_listen_ipv6": ipv6,
        }
        return _render((HOSTED / "templates" / "gitlab.rb.j2").read_text(encoding="utf-8"), trim=True, **context)

    def test_listen_addresses_include_ipv6_when_the_host_has_ipv6(self):
        text = self._render_rb(True)
        assert "nginx['listen_addresses'] = [\"*\", \"[::]\"]" in text
        assert "external_url 'https://[fd00::60]'" in text

    def test_ipv4_only_host_keeps_the_default(self):
        assert "listen_addresses" not in self._render_rb(False)


# --------------------------------------------------------------------------- tasks wiring
class TestHostedGitlabTasks:
    def test_plan_runs_before_any_change(self):
        """The plan (and its literal-on-host precheck) runs before packages, firewall and certificates."""
        names = [t["ansible.builtin.include_tasks"] for t in _yaml(HOSTED / "tasks" / "main.yml")]
        plan = names.index("plan_gitlab_identity.yml")
        assert names.index("validate_prerequisites.yml") < plan < names.index("install_packages.yml")
        assert plan < names.index("generate_tls_certs.yml") < names.index("configure_gitlab.yml")

    def test_plan_task_uses_the_module_and_feeds_the_facts(self):
        tasks = _yaml(HOSTED / "tasks" / "plan_gitlab_identity.yml")
        plan = next(t for t in tasks if "hosted_gitlab_plan" in t)
        assert plan["delegate_to"] == "localhost"
        facts = next(t for t in tasks if "ansible.builtin.set_fact" in t)["ansible.builtin.set_fact"]
        assert facts["gitlab_nginx_listen_ipv6"] == "{{ _gitlab_plan.host_ipv6 | bool }}"
        assert facts["_gitlab_identity_checks"] == "{{ _gitlab_plan.identity_checks }}"

    def test_reissue_check_uses_openssl_not_a_san_text_search(self):
        """FR-3.1: the reissue decision uses openssl -checkhost/-checkip results."""
        text = (HOSTED / "tasks" / "generate_tls_certs.yml").read_text(encoding="utf-8")
        assert "gitlab_cert_san_pattern" not in text
        assert "gitlab_cert_san_pattern" not in _yaml(HOSTED / "vars" / "main.yml")
        check = _task(HOSTED / "tasks" / "generate_tls_certs.yml",
                      "Check the server certificate names every planned identity")
        assert check["loop"] == "{{ _gitlab_identity_checks }}"
        assert check["ansible.builtin.command"]["argv"][-2:] == ["{{ item.flag }}", "{{ item.value }}"]
        decision = _task(HOSTED / "tasks" / "generate_tls_certs.yml",
                         "Determine if the server certificate must be re-issued")
        assert "_server_cert_missing_identities | length > 0" in decision["ansible.builtin.set_fact"][
            "_server_cert_needs_reissue"]

    @pytest.mark.parametrize("stdout,missing", [
        ("IP fd00::60 does match certificate", []),
        ("IP fd00::60 does NOT match certificate", [GITLAB_V6]),
        ("Could not open file", [GITLAB_V6]),
    ])
    def test_missing_identity_expression(self, stdout, missing):
        """An IPv6 literal that openssl matches is not missing, so a rerun does not reissue."""
        task = _task(HOSTED / "tasks" / "generate_tls_certs.yml",
                     "Collect the identities the server certificate does not name")
        template = task["ansible.builtin.set_fact"]["_server_cert_missing_identities"]
        env = _env()
        env.tests["search"] = lambda value, pattern: pattern in str(value)
        results = {"results": [{"item": {"flag": "-checkip", "value": GITLAB_V6}, "stdout": stdout, "rc": 0}]}
        rendered = env.from_string(template).render(_server_cert_identity_checks=results)
        assert yaml.safe_load(rendered.strip()) == missing

    @pytest.mark.parametrize("item,address,expect_resolve", [
        (GITLAB_V6, GITLAB_V6, False),
        (GITLAB_V6, "", True),
        (GITLAB_V4, "", True),
    ])
    def test_family_probe_argv(self, item, address, expect_resolve):
        """Each address is probed with certificate verification; a hostname is pinned with --resolve."""
        task = _task(HOSTED / "tasks" / "configure_gitlab.yml", "Probe GitLab HTTPS on each address of gitlab_host")
        block = task.get("block") or [task]
        argv_template = block[0]["ansible.builtin.command"]["argv"]
        host = GITLAB_V6 if address else "gitlab.omnia.test"
        url = "https://[fd00::60]" if address else "https://gitlab.omnia.test"
        rendered = _render(argv_template, item=item, _gitlab_plan={"address": address}, gitlab_host=host,
                           gitlab_https_port=443, gitlab_ca_cert_file="/root/gitlab-certs/ca.crt",
                           gitlab_external_url_computed=url)
        argv = yaml.safe_load(rendered)
        assert argv[0] == "curl" and "-g" in argv and "--cacert" in argv
        assert argv[-1] == f"{url}/api/v4/version"
        if expect_resolve:
            bracketed = f"[{item}]" if ":" in item else item
            assert argv[argv.index("--resolve") + 1] == f"gitlab.omnia.test:443:{bracketed}"
        else:
            assert "--resolve" not in argv

    @pytest.mark.parametrize("ipv6", [True, False])
    def test_runner_network_ipv6(self, ipv6):
        """The runner network gets IPv6 only when the GitLab host has IPv6."""
        task = _task(HOSTED / "tasks" / "deploy_runner.yml", "Create dedicated GitLab runner network quadlet")
        text = _render(task["ansible.builtin.copy"]["content"], trim=True,
                       gitlab_runner_network_name="gitlab_runner_net", gitlab_runner_network_ipv6=ipv6)
        assert ("IPv6=true" in text) is ipv6
        recreate = _task(HOSTED / "tasks" / "deploy_runner.yml",
                         "Recreate the GitLab runner network when its IPv6 setting changed")
        assert any("ipv6_enabled" in cond for cond in recreate["when"])


# --------------------------------------------------------------------------- FR-3.2
class TestSshPinning:
    def test_known_key_is_verified_against_the_pinned_fingerprint(self):
        """A pinned key mismatch stops deployment also when known_hosts already holds a key."""
        path = SSH_ROLE / "tasks" / "pin_host_key.yml"
        block = _task(path, "Verify the known GitLab host key against the pinned fingerprint")
        assert "_gitlab_known_host.rc == 0" in block["when"]
        compute = _task(path, "Compute fingerprints of the known GitLab host keys")
        assert compute["ansible.builtin.command"]["argv"][:3] == ["ssh-keygen", "-l", "-F"]
        stop = _task(path, "Stop when the known GitLab host key does not match the pinned fingerprint")
        assert stop["ansible.builtin.assert"]["fail_msg"] == "{{ gitlab_host_key_mismatch_msg }}"

    def test_ssh_commands_take_an_unbracketed_ipv6_host(self):
        """ssh, ssh-keyscan and ssh-keygen take gitlab_host as given; an IPv6 literal is never bracketed."""
        text = (SSH_ROLE / "tasks" / "pin_host_key.yml").read_text(encoding="utf-8")
        assert "[{{ gitlab_host }}]" not in text
        scan = _task(SSH_ROLE / "tasks" / "pin_host_key.yml", "Scan the GitLab host key")
        assert scan["ansible.builtin.command"]["argv"][-1] == "{{ gitlab_host }}"

    @needs_openssl
    def test_ssh_keygen_finds_an_ipv6_known_hosts_entry(self, tmp_path):
        """ssh-keygen -F/-l -F find a known_hosts line keyed by an IPv6 literal (pin and verify path)."""
        if shutil.which("ssh-keygen") is None:
            pytest.skip("ssh-keygen not installed")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(tmp_path / "k")], check=True)
        pub = (tmp_path / "k.pub").read_text(encoding="utf-8").split()
        (tmp_path / "known_hosts").write_text(f"{GITLAB_V6} {pub[0]} {pub[1]}\n", encoding="utf-8")
        fp = subprocess.run(["ssh-keygen", "-l", "-f", str(tmp_path / "k.pub")], check=True,
                            capture_output=True, text=True).stdout.split()[1]
        found = subprocess.run(["ssh-keygen", "-l", "-F", GITLAB_V6, "-f", str(tmp_path / "known_hosts")],
                               capture_output=True, text=True, check=False)
        assert found.returncode == 0 and fp in found.stdout
        other = subprocess.run(["ssh-keygen", "-F", "fd00::61", "-f", str(tmp_path / "known_hosts")],
                               capture_output=True, text=True, check=False)
        assert other.returncode != 0


# --------------------------------------------------------------------------- FR-5.1
class TestExternalUrl:
    @pytest.mark.parametrize("url", [
        "https://[fd00::70]", "https://[fd00::70]:8443", "https://[fd00::70]/gitlab",
        "https://gitlab.example.com", "https://gitlab.example.test:8443/", "https://192.0.2.70",
    ])
    def test_accepted(self, rule, url):
        """Hostname, IPv4 and bracketed IPv6 are accepted (AC-005)."""
        assert rule.external_url_error(url) == ""

    @pytest.mark.parametrize("url", ["https://fd00::70", "https://fd00::70:8443/x", "https://2001:db8::1"])
    def test_unbracketed_ipv6_rejected(self, rule, url):
        """An unbracketed IPv6 literal fails stating that IPv6 literals must be bracketed (AC-005)."""
        message = rule.external_url_error(url)
        assert message.startswith("gitlab_external_url: IPv6 literals must be bracketed")
        assert url in message

    def test_rejection_suggests_the_bracketed_form(self, rule):
        assert "https://[fd00::70]" in rule.external_url_error("https://fd00::70")

    @pytest.mark.parametrize("url,reason", [
        ("http://gitlab.example.com", "must start with https://"),
        ("https://[fe80::1%25eth0]", "zone index"),
        ("https://[fe80::1]", "link-local"),
        ("https://[gitlab]", "not a valid IPv6 address"),
        ("https://gitlab.example.com:70000", "port must be 1-65535"),
        ("https://{{ x }}", "template syntax"),
        ("", "is empty"),
    ])
    def test_other_rejections_name_field_value_and_rule(self, rule, url, reason):
        message = rule.external_url_error(url)
        assert "gitlab_external_url" in message and reason in message

    def test_all_components_use_the_shared_rule(self):
        """Validator, playbook module, scheduler and the url_checks helper apply host_rule.external_url_error."""
        assert "host_rule.external_url_error" in (
            PLUGINS / "module_utils" / "external_gitlab" / "url_checks.py").read_text(encoding="utf-8")
        assert "external_url_error(url)" in (
            PLUGINS / "module_utils" / "input_validation" / "validators" / "build_stream_config_validator.py"
        ).read_text(encoding="utf-8")
        module = (PLUGINS / "modules" / "validate_external_gitlab.py").read_text(encoding="utf-8")
        assert module.index("external_url_error(params[\"url\"])") < module.index("GitLabClient(params")
        assert "host_rule.external_url_error(url)" in (
            BS / "app" / "playbook-watcher" / "cadence_manager.py").read_text(encoding="utf-8")

    def test_schema_leaves_the_host_form_to_the_shared_rule(self):
        schema = json.loads((PLUGINS / "module_utils" / "input_validation" / "schema"
                             / "build_stream_config.json").read_text(encoding="utf-8"))
        external = next(rule["then"] for rule in schema["allOf"]
                        if rule.get("if", {}).get("properties", {}).get("gitlab_mode", {}).get("const") == "external")
        assert external["properties"]["gitlab_external_url"]["pattern"] == "^https://"

    def test_scheduler_accepts_bracketed_and_rejects_unbracketed(self, tmp_path):
        sys.path.insert(0, str(BS))
        cadence = _load(BS / "app" / "playbook-watcher" / "cadence_manager.py", "bsm_cadence_external_test")
        base = {"enable_build_stream": True, "gitlab_mode": "external"}
        config = {}
        cadence._load_gitlab_config_fields({**base, "gitlab_external_url": "https://[fd00::70]/"}, config)  # pylint: disable=protected-access
        assert config["gitlab_external_url"] == "https://[fd00::70]"
        with pytest.raises(ValueError, match="IPv6 literals must be bracketed"):
            cadence._load_gitlab_config_fields({**base, "gitlab_external_url": "https://fd00::70"}, {})  # pylint: disable=protected-access
