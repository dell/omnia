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
import re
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
VALIDATORS = PLUGINS / "module_utils" / "input_validation" / "validators"
HOST_RULE_PATH = VALIDATORS / "host_rule.py"
CADENCE_PATH = BS / "app" / "playbook-watcher" / "cadence_manager.py"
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
GITLAB_HOST_ADDRESSES = [GITLAB_V4, f"{GITLAB_V6}/64", "fe80::1/64"]
OIM_HOST_ADDRESSES = [OIM_V4, OIM_V6, "fe80::2"]

needs_openssl = pytest.mark.skipif(
    shutil.which("openssl") is None, reason="openssl not installed")


def _load(path, name):
    """Load a module from a file path."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _read(path):
    """Return the text of a file."""
    return Path(path).read_text(encoding="utf-8")


@pytest.fixture(name="rule", scope="module")
def fixture_rule():
    """Load the shared host rule once per module."""
    return _load(HOST_RULE_PATH, "bsm_host_rule_hosted_gitlab_test")


def _resolver(table):
    """Return a getaddrinfo stand-in answering from a name -> addresses table."""
    def resolve(name, *_args, **_kwargs):
        """Resolve a name from the table or raise gaierror."""
        if name not in table:
            raise socket.gaierror(name)
        return [
            (socket.AF_INET6 if ":" in addr else socket.AF_INET,
             socket.SOCK_STREAM, 6, "", (addr, 0))
            for addr in table[name]
        ]
    return resolve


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
    return env


def _render(template, trim=False, **context):
    """Render a Jinja2 template string."""
    return _env(trim).from_string(template).render(**context)


# --------------------------------------------------------------------------- identity plan
class TestHostedGitlabPlan:
    """FR-3.1 / HLD D2: identities describe the GitLab host."""

    def test_ipv6_literal_is_refused(self, rule):
        """GIVEN gitlab_host fd00::60 THEN hosted mode refuses it and plans nothing.

        GitLab Omnibus brackets the literal in external_url and renders it into
        gitlab.yml unquoted, where YAML reads host as a list and reconfigure
        aborts, so the literal is rejected before any change on the host.
        """
        plan = rule.plan_hosted_gitlab(GITLAB_V6, GITLAB_HOST_ADDRESSES, "gitlab01")
        message = " ".join(plan["errors"])
        assert f"gitlab_host '{GITLAB_V6}' is invalid" in message
        assert "hostname" in message and "IPv4" in message
        assert plan["san_dns"] == plan["san_ips"] == []
        assert plan["probe_addresses"] == [] and plan["identity_checks"] == []

    def test_ipv6_literal_is_refused_even_when_assigned_on_the_host(self, rule):
        """The refusal is about Omnibus, not about the address being absent."""
        plan = rule.plan_hosted_gitlab(GITLAB_V6, [f"{GITLAB_V6}/64"], "gitlab01")
        assert any("is invalid" in error for error in plan["errors"])
        assert all("not assigned" not in error for error in plan["errors"])

    def test_ipv4_literal_is_an_ip_entry_only(self, rule):
        """GIVEN an IPv4 literal THEN IP entry only; IPv4-only stays IPv4-only."""
        plan = rule.plan_hosted_gitlab(GITLAB_V4, [GITLAB_V4], "gitlab01")
        assert (plan["san_dns"], plan["san_ips"]) == ([], [GITLAB_V4])
        assert plan["host_ipv6"] is False

    def test_hostname_is_a_dns_entry_and_probes_both_families(self, rule):
        """GIVEN a hostname resolving to both addresses THEN DNS entry, both probed."""
        resolver = _resolver({GITLAB_NAME: [GITLAB_V4, GITLAB_V6]})
        plan = rule.plan_hosted_gitlab(
            GITLAB_NAME, GITLAB_HOST_ADDRESSES, "gitlab01", resolver=resolver)
        assert not plan["errors"] and not plan["warnings"]
        assert plan["san_dns"] == [GITLAB_NAME]
        assert plan["san_ips"] == []
        assert plan["probe_addresses"] == [GITLAB_V4, GITLAB_V6]
        assert plan["host_ipv6"] is True

    def test_link_local_only_host_has_no_ipv6(self, rule):
        """GIVEN only a link-local IPv6 THEN nginx keeps the IPv4-only default."""
        plan = rule.plan_hosted_gitlab(
            GITLAB_V4, [GITLAB_V4, "fe80::1/64", "::1"], "gitlab01")
        assert plan["host_ipv6"] is False

    def test_oim_identities_not_added_for_a_separate_host(self, rule):
        """GIVEN GitLab on a server other than the OIM THEN no OIM name and no OIM IPv6."""
        resolver = _resolver({GITLAB_NAME: [GITLAB_V4, GITLAB_V6]})
        plan = rule.plan_hosted_gitlab(
            GITLAB_NAME, GITLAB_HOST_ADDRESSES, "gitlab01",
            oim_hostname=OIM_NAME, oim_ipv4=OIM_V4, oim_ipv6=OIM_V6, resolver=resolver)
        assert plan["on_oim"] is False
        assert OIM_NAME not in plan["san_dns"]
        assert OIM_V6 not in plan["san_ips"]

    def test_oim_identities_added_when_gitlab_runs_on_the_oim(self, rule):
        """GIVEN gitlab_host is the OIM IPv4 THEN the OIM name and OIM IPv6 are added."""
        plan = rule.plan_hosted_gitlab(
            OIM_V4, OIM_HOST_ADDRESSES, "oim",
            oim_hostname=OIM_NAME, oim_ipv4=OIM_V4, oim_ipv6=OIM_V6)
        assert plan["on_oim"] is True
        assert plan["san_dns"] == [OIM_NAME]
        assert plan["san_ips"] == [OIM_V4, OIM_V6]

    def test_ipv4_only_oim_adds_no_ipv6(self, rule):
        """GIVEN an IPv4-only OIM running GitLab THEN no IPv6 entry is added."""
        plan = rule.plan_hosted_gitlab(
            OIM_V4, [OIM_V4], "oim", oim_hostname=OIM_NAME, oim_ipv4=OIM_V4)
        assert plan["san_ips"] == [OIM_V4]

    def test_literal_not_on_the_host_fails_naming_host_and_address(self, rule):
        """GIVEN 172.16.107.61 not assigned on the GitLab host THEN it fails naming both."""
        plan = rule.plan_hosted_gitlab("172.16.107.61", GITLAB_HOST_ADDRESSES, "gitlab01")
        message = " ".join(plan["errors"])
        assert "172.16.107.61" in message and "gitlab01" in message
        assert plan["san_ips"] == [] and plan["probe_addresses"] == []

    def test_hostname_without_aaaa_on_an_ipv6_host_is_reported(self, rule):
        """AC-003: a missing IPv6 is reported (warning, IPv4 still served)."""
        resolver = _resolver({GITLAB_NAME: [GITLAB_V4]})
        plan = rule.plan_hosted_gitlab(
            GITLAB_NAME, GITLAB_HOST_ADDRESSES, "gitlab01", resolver=resolver)
        assert not plan["errors"]
        assert any("no AAAA record" in w for w in plan["warnings"])

    def test_hostname_resolving_elsewhere_is_reported(self, rule):
        """GIVEN an address that is not on the host THEN it is not probed and is reported."""
        resolver = _resolver({GITLAB_NAME: [GITLAB_V4, "fd00::99"]})
        plan = rule.plan_hosted_gitlab(
            GITLAB_NAME, GITLAB_HOST_ADDRESSES, "gitlab01", resolver=resolver)
        assert plan["probe_addresses"] == [GITLAB_V4]
        assert any("fd00::99" in w for w in plan["warnings"])

    def test_additional_sans_are_kept_and_deduplicated(self, rule):
        """Additional DNS and IP entries are normalised and deduplicated.

        The host's own IPv6 address is still a certificate entry; only naming
        gitlab_host with an IPv6 literal is refused.
        """
        plan = rule.plan_hosted_gitlab(
            GITLAB_V4, GITLAB_HOST_ADDRESSES, "gitlab01",
            additional_dns=["Alias.Omnia.Test"],
            additional_ips=["fd00:0::60", GITLAB_V4])
        assert plan["san_dns"] == ["alias.omnia.test"]
        assert plan["san_ips"] == [GITLAB_V4, GITLAB_V6]

    def test_invalid_additional_ip_is_an_error(self, rule):
        """An additional IP that is not an address is rejected by name."""
        plan = rule.plan_hosted_gitlab(
            GITLAB_V4, GITLAB_HOST_ADDRESSES, "gitlab01", additional_ips=["nope"])
        assert any("gitlab_additional_ip_sans entry 'nope'" in e for e in plan["errors"])

    @pytest.mark.parametrize(
        "value", ["[fd00::60]", "fd00::60%eth0", "fe80::1", "{{ x }}", ""])
    def test_invalid_gitlab_host_uses_the_shared_message(self, rule, value):
        """Rejected values return the one gitlab_host message and change nothing."""
        plan = rule.plan_hosted_gitlab(value, GITLAB_HOST_ADDRESSES, "gitlab01")
        assert plan["errors"]
        assert plan["errors"][0].startswith(f"gitlab_host '{value}' is invalid")
        assert plan["san_dns"] == plan["san_ips"] == []


class TestGitlabBaseUrl:
    """FR-3.1: every GitLab URL built from gitlab_host brackets an IPv6 literal."""

    @pytest.mark.parametrize("host,port,expected", [
        (GITLAB_V6, 443, BRACKETED_URL),
        (GITLAB_V4, 443, "https://172.16.107.60:443"),
        (GITLAB_NAME, 8443, "https://gitlab.omnia.test:8443"),
    ])
    def test_shared_base_url(self, rule, host, port, expected):
        """The shared helper brackets IPv6 literals only."""
        assert rule.gitlab_base_url(host, port) == expected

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

    def test_scheduling_service_url(self):
        """GIVEN fd00::60 WHEN the scheduling service builds the URL THEN it is bracketed."""
        sys.path.insert(0, str(BS))
        cadence = _load(CADENCE_PATH, "bsm_cadence_dual_stack_test")
        config = {"gitlab_mode": "hosted", "gitlab_host": GITLAB_V6, "gitlab_https_port": 443}
        url = cadence._gitlab_url_from(config)  # pylint: disable=protected-access
        assert url == BRACKETED_URL

    def test_external_url_of_gitlab_rb_brackets_without_default_port(self):
        """external_url is https://[fd00::60] (no :443)."""
        task = _task(HOSTED / "tasks" / "configure_gitlab.yml", "Set external URL")
        template = task["ansible.builtin.set_fact"]["gitlab_external_url_computed"]
        rendered = _render(template, gitlab_host=GITLAB_V6, gitlab_https_port=443)
        assert rendered.strip() == "https://[fd00::60]"


# --------------------------------------------------------------------------- module
class ModuleExit(Exception):
    """exit_json was called."""


class ModuleFail(Exception):
    """fail_json was called."""


class FakeModule:  # pylint: disable=too-few-public-methods
    """AnsibleModule stand-in that turns exit_json and fail_json into exceptions."""

    overrides = {}

    def __init__(self, argument_spec, supports_check_mode):
        """Fill params from the argument defaults and the overrides."""
        assert supports_check_mode
        self.params = {k: v.get("default") for k, v in argument_spec.items()}
        self.params.update(self.overrides)

    def exit_json(self, **result):
        """Raise ModuleExit carrying the result."""
        raise ModuleExit(result)

    def fail_json(self, **result):
        """Raise ModuleFail carrying the result."""
        raise ModuleFail(result)


@pytest.fixture(name="run_plan")
def fixture_run_plan(monkeypatch, rule):
    """Return a runner that executes the hosted_gitlab_plan module with given params."""
    def run(**params):
        """Run the module and return ("exit" | "fail", result)."""
        fake = type("PlanFakeModule", (FakeModule,), {"overrides": params})
        basic = types.ModuleType("ansible.module_utils.basic")
        basic.AnsibleModule = fake
        validators = types.ModuleType("ansible.module_utils.input_validation.validators")
        validators.host_rule = rule
        iv_name = "ansible.module_utils.input_validation"
        fakes = {
            "ansible": types.ModuleType("ansible"),
            "ansible.module_utils": types.ModuleType("ansible.module_utils"),
            "ansible.module_utils.basic": basic,
            iv_name: types.ModuleType(iv_name),
            f"{iv_name}.validators": validators,
        }
        for name, module in fakes.items():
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
    """The hosted_gitlab_plan module wraps the shared plan."""

    @staticmethod
    def _clear_oim_env(monkeypatch):
        """Remove the omnia.env identity of the machine running the tests."""
        for key in ("SYSTEM_OIM_HOSTNAME", "SYSTEM_HOSTNAME", "SYSTEM_DOMAIN_NAME",
                    "SYSTEM_ADMIN_NIC_IPV4", "SYSTEM_ADMIN_NIC_IPV6"):
            monkeypatch.delenv(key, raising=False)

    def test_ipv6_literal_fails_before_any_change(self, run_plan, monkeypatch):
        """An IPv6 literal fails the plan: GitLab Omnibus cannot serve one."""
        self._clear_oim_env(monkeypatch)
        outcome, result = run_plan(gitlab_host=GITLAB_V6, host_addresses=GITLAB_HOST_ADDRESSES)
        assert outcome == "fail"
        assert f"gitlab_host '{GITLAB_V6}' is invalid" in result["msg"]

    def test_ipv4_literal_plan_is_ipv6_aware(self, run_plan, monkeypatch):
        """An IPv4 literal on a dual-stack host returns an unchanged, IPv6 aware plan."""
        self._clear_oim_env(monkeypatch)
        outcome, result = run_plan(
            gitlab_host=GITLAB_V4, host_addresses=GITLAB_HOST_ADDRESSES)
        assert outcome == "exit" and result["changed"] is False
        assert result["san_ips"] == [GITLAB_V4] and result["host_ipv6"] is True

    def test_oim_identity_is_read_from_the_environment(self, run_plan, monkeypatch):
        """GIVEN GitLab on the OIM THEN the OIM identity comes from omnia.env values."""
        self._clear_oim_env(monkeypatch)
        monkeypatch.setenv("SYSTEM_OIM_HOSTNAME", OIM_NAME)
        monkeypatch.setenv("SYSTEM_ADMIN_NIC_IPV4", OIM_V4)
        monkeypatch.setenv("SYSTEM_ADMIN_NIC_IPV6", OIM_V6)
        outcome, result = run_plan(gitlab_host=OIM_V4, host_addresses=OIM_HOST_ADDRESSES)
        assert outcome == "exit"
        assert result["san_dns"] == [OIM_NAME]
        assert result["san_ips"] == [OIM_V4, OIM_V6]

    def test_oim_name_falls_back_to_hostname_and_domain(self, run_plan, monkeypatch):
        """Without SYSTEM_OIM_HOSTNAME the name is SYSTEM_HOSTNAME.SYSTEM_DOMAIN_NAME."""
        self._clear_oim_env(monkeypatch)
        monkeypatch.setenv("SYSTEM_HOSTNAME", "omniacp")
        monkeypatch.setenv("SYSTEM_DOMAIN_NAME", "omnia.test")
        monkeypatch.setenv("SYSTEM_ADMIN_NIC_IPV4", OIM_V4)
        outcome, result = run_plan(gitlab_host=OIM_V4, host_addresses=[OIM_V4])
        assert outcome == "exit"
        assert result["san_dns"] == [OIM_NAME]
        assert result["san_ips"] == [OIM_V4]

    def test_unassigned_literal_fails_before_any_change(self, run_plan, monkeypatch):
        """A literal not on the host fails naming the address and the host."""
        self._clear_oim_env(monkeypatch)
        outcome, result = run_plan(
            gitlab_host="172.16.107.61", host_addresses=GITLAB_HOST_ADDRESSES,
            host_label="gitlab01")
        assert outcome == "fail"
        assert "172.16.107.61" in result["msg"] and "gitlab01" in result["msg"]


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


# --------------------------------------------------------------------------- FR-5.1
class TestExternalUrl:
    """FR-5.1: the external GitLab URL accepts hostname, IPv4 and bracketed IPv6."""

    @pytest.mark.parametrize("url", [
        "https://[fd00::70]", "https://[fd00::70]:8443", "https://[fd00::70]/gitlab",
        "https://gitlab.example.com", "https://gitlab.example.test:8443/",
        "https://192.0.2.70",
    ])
    def test_accepted(self, rule, url):
        """Hostname, IPv4 and bracketed IPv6 are accepted (AC-005)."""
        assert rule.external_url_error(url) == ""

    @pytest.mark.parametrize(
        "url", ["https://fd00::70", "https://fd00::70:8443/x", "https://2001:db8::1"])
    def test_unbracketed_ipv6_rejected(self, rule, url):
        """An unbracketed IPv6 literal fails stating it must be bracketed (AC-005)."""
        message = rule.external_url_error(url)
        assert message.startswith("gitlab_external_url: IPv6 literals must be bracketed")
        assert url in message

    def test_rejection_suggests_the_bracketed_form(self, rule):
        """The rejection shows the bracketed form to use."""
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
        """Other invalid values name the field and the rule that failed."""
        message = rule.external_url_error(url)
        assert "gitlab_external_url" in message and reason in message

    def test_all_components_use_the_shared_rule(self):
        """Validator, playbook module, scheduler and url_checks use the shared rule."""
        url_checks = PLUGINS / "module_utils" / "external_gitlab" / "url_checks.py"
        assert "host_rule.external_url_error" in _read(url_checks)
        validator = VALIDATORS / "build_stream_config_validator.py"
        assert "external_url_error(url)" in _read(validator)
        module = _read(PLUGINS / "modules" / "validate_external_gitlab.py")
        check_at = module.index("external_url_error(params[\"url\"])")
        assert check_at < module.index("GitLabClient(params")
        assert "host_rule.external_url_error(url)" in _read(CADENCE_PATH)

    def test_schema_leaves_the_host_form_to_the_shared_rule(self):
        """The JSON schema only requires https://; the host form is checked by the rule."""
        schema_path = (PLUGINS / "module_utils" / "input_validation" / "schema"
                       / "build_stream_config.json")
        schema = json.loads(_read(schema_path))
        external = next(
            rule["then"] for rule in schema["allOf"]
            if rule.get("if", {}).get("properties", {}).get(
                "gitlab_mode", {}).get("const") == "external")
        assert external["properties"]["gitlab_external_url"]["pattern"] == "^https://"

    def test_scheduler_accepts_bracketed_and_rejects_unbracketed(self):
        """The scheduling service keeps a bracketed URL and rejects an unbracketed IPv6."""
        sys.path.insert(0, str(BS))
        cadence = _load(CADENCE_PATH, "bsm_cadence_external_test")
        load = cadence._load_gitlab_config_fields  # pylint: disable=protected-access
        base = {"enable_build_stream": True, "gitlab_mode": "external"}
        config = {}
        load({**base, "gitlab_external_url": "https://[fd00::70]/"}, config)
        assert config["gitlab_external_url"] == "https://[fd00::70]"
        with pytest.raises(ValueError, match="IPv6 literals must be bracketed"):
            load({**base, "gitlab_external_url": "https://fd00::70"}, {})
