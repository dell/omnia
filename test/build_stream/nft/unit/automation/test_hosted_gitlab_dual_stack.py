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

"""TC-UT-005 hosted GitLab identity plan and FR-5.1 external URL (ER-BSM-006 FR-3.1, FR-5.1).

Isolation: the shared host rule, the hosted_gitlab_plan module (AnsibleModule
faked) and the scheduling service. No network, container or GitLab call is made.
The role templates and task files are covered by test_hosted_gitlab_dual_stack_roles.py.
"""

import importlib.util
import json
import socket
import sys
import types
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

BS = Path(__file__).resolve().parents[5] / "src" / "build_stream"
PLUGINS = BS / "plugins"
VALIDATORS = PLUGINS / "module_utils" / "input_validation" / "validators"
HOST_RULE_PATH = VALIDATORS / "host_rule.py"
CADENCE_PATH = BS / "app" / "playbook-watcher" / "cadence_manager.py"

GITLAB_V4 = "172.16.107.60"
GITLAB_V6 = "fd00::60"
GITLAB_NAME = "gitlab.omnia.test"
OIM_NAME = "omniacp.omnia.test"
OIM_V4 = "172.16.107.254"
OIM_V6 = "fd00::150"
BRACKETED_URL = "https://[fd00::60]:443"
GITLAB_HOST_ADDRESSES = [GITLAB_V4, f"{GITLAB_V6}/64", "fe80::1/64"]
OIM_HOST_ADDRESSES = [OIM_V4, OIM_V6, "fe80::2"]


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

    def test_scheduling_service_url(self):
        """GIVEN fd00::60 WHEN the scheduling service builds the URL THEN it is bracketed."""
        sys.path.insert(0, str(BS))
        cadence = _load(CADENCE_PATH, "bsm_cadence_dual_stack_test")
        config = {"gitlab_mode": "hosted", "gitlab_host": GITLAB_V6, "gitlab_https_port": 443}
        url = cadence._gitlab_url_from(config)  # pylint: disable=protected-access
        assert url == BRACKETED_URL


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
