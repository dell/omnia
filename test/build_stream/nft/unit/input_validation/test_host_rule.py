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

"""One host rule, bind set and certificate identities (ER-BSM-006 FR-1.1, FR-1.2, FR-2.1, FR-7.2)."""

import importlib.util
import socket
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

HOST_RULE_PATH = (
    Path(__file__).resolve().parents[5] / "src" / "build_stream" / "plugins"
    / "module_utils" / "input_validation" / "validators" / "host_rule.py"
)

OIM_NAME = "omniacp.omnia.test"
OIM_V4 = "172.16.107.254"
OIM_V6 = "fd00::150"
PUBLIC_V4 = "203.0.113.20"
LOCAL = [OIM_V4, OIM_V6, PUBLIC_V4, "fd00::20", "fe80::1"]


def _load():
    spec = importlib.util.spec_from_file_location("bsm_host_rule_test", HOST_RULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(name="rule", scope="module")
def fixture_rule():
    return _load()


def _resolver(table):
    """Return a getaddrinfo replacement backed by *table* (name -> addresses)."""
    def resolve(name, *_args, **_kwargs):
        if name not in table:
            raise socket.gaierror(socket.EAI_NONAME, "not found")
        return [
            (socket.AF_INET6 if ":" in addr else socket.AF_INET, socket.SOCK_STREAM, 6, "",
             (addr, 0))
            for addr in table[name]
        ]
    return resolve


DNS = _resolver({
    OIM_NAME: [OIM_V4, OIM_V6],
    "bsm.omnia.test": [PUBLIC_V4, "fd00::20"],
    "other.omnia.test": ["198.51.100.9"],
    "loop.omnia.test": ["127.0.1.1"],
})


class TestHostForms:
    """FR-2.1 / FR-7.2: one rule for gitlab_host and build_stream_host."""

    @pytest.mark.parametrize("value,kind", [
        ("gitlab.omnia.test", "hostname"),
        ("bsm", "hostname"),
        ("172.16.107.60", "ipv4"),
        (PUBLIC_V4, "ipv4"),
        ("fd00::60", "ipv6"),
        ("2600:1f18::1", "ipv6"),
    ])
    def test_valid_forms_are_accepted(self, rule, value, kind):
        """GIVEN a hostname, IPv4 or IPv6 value THEN it is accepted with its kind."""
        assert rule.classify_host(value) == (kind, "")

    @pytest.mark.parametrize("value,reason", [
        ("[fd00::60]", "without brackets"),
        ("fd00::1%eth0", "zone index"),
        ("fe80::1%eth0", "zone index"),
        ("fe80::1", "link-local"),
        ("127.0.0.1", "loopback"),
        ("::1", "loopback"),
        ("ff02::1", "multicast"),
        ("224.0.0.1", "multicast"),
        ("::ffff:10.0.0.1", "IPv4-mapped"),
        ("0.0.0.0", "unspecified"),
        ("2001:db8::1", "global unicast and unique-local"),
        ("gitlab_host.local", "RFC 1123"),
        ("bsm_host.local", "RFC 1123"),
        ("{{ lookup('x') }}", "template syntax"),
        ("1.2.3", "not a valid IPv4 address or hostname"),
        ("fd00::zz", "not a valid IPv6 address"),
        ("", "empty"),
        (" gitlab", "whitespace"),
        (123, "string"),
    ])
    def test_invalid_forms_are_rejected(self, rule, value, reason):
        """GIVEN an invalid value THEN it is rejected and the reason names the rule."""
        kind, text = rule.classify_host(value)
        assert kind is None and reason in text

    def test_rejection_message_is_shared(self, rule):
        """GIVEN a rejected value THEN the message names the field, the value and the rule."""
        kind, message = rule.check_host("gitlab_host", "fe80::1")
        assert kind is None
        assert message.startswith("gitlab_host 'fe80::1' is invalid: a link-local address")
        assert rule.RULE_TEXT in message


class TestRemovedField:
    """FR-7.1: build_stream_host_ip is removed and fails validation."""

    def test_message_names_both_fields_and_the_value(self, rule):
        """GIVEN only the removed name THEN the message says where to move the value."""
        message = rule.removed_host_field_message("172.16.107.254")
        assert "build_stream_host_ip is removed" in message
        assert "Move its value '172.16.107.254' to build_stream_host" in message
        assert "Both fields are set" not in message

    def test_message_when_both_names_are_set(self, rule):
        """GIVEN both names THEN the message names both values, whatever they are."""
        message = rule.removed_host_field_message("10.0.0.1", "10.0.0.1")
        assert "Both fields are set (build_stream_host_ip '10.0.0.1', build_stream_host '10.0.0.1')" in message


class TestPlan:
    """FR-1.1, FR-1.2, FR-7.2: one resolution feeds the bind set and the identities."""

    def _plan(self, rule, value, **overrides):
        args = {"oim_hostname": OIM_NAME, "short_hostname": "omniacp", "oim_ipv4": OIM_V4,
                "oim_ipv6": OIM_V6, "local_addresses": LOCAL, "resolver": DNS}
        args.update(overrides)
        return rule.plan_build_stream_host(value, **args)

    def test_admin_address_binds_it_and_the_oim_ipv6(self, rule):
        """GIVEN the admin IPv4 THEN the API binds it and the OIM IPv6, named by the OIM name."""
        plan = self._plan(rule, OIM_V4)
        assert plan["errors"] == []
        assert plan["bind_addresses"] == [OIM_V4, OIM_V6]
        assert plan["advertised_name"] == OIM_NAME
        assert plan["network_ipv6"] is True
        assert plan["outside_admin_addresses"] == []

    def test_ipv4_only_oim_binds_only_the_named_address(self, rule):
        """GIVEN no OIM IPv6 THEN only the build_stream_host address is bound."""
        plan = self._plan(rule, OIM_V4, oim_ipv6="")
        assert plan["bind_addresses"] == [OIM_V4]
        assert plan["network_ipv6"] is False
        assert OIM_V6 not in plan["required_ips"]

    def test_ipv6_value_also_binds_the_oim_ipv4(self, rule):
        """GIVEN an IPv6 value on a dual-stack OIM THEN the API also binds the OIM IPv4."""
        plan = self._plan(rule, OIM_V6)
        assert plan["errors"] == []
        assert plan["bind_addresses"] == [OIM_V6, OIM_V4]
        assert plan["network_ipv6"] is True
        assert plan["outside_admin_addresses"] == []

    def test_hostname_binds_every_address_it_resolves_to(self, rule):
        """GIVEN a hostname with A and AAAA records on the OIM THEN all of them are bound."""
        plan = self._plan(rule, "bsm.omnia.test")
        assert plan["errors"] == []
        assert plan["addresses"] == [PUBLIC_V4, "fd00::20"]
        assert plan["bind_addresses"] == [PUBLIC_V4, "fd00::20", OIM_V6]
        assert plan["advertised_name"] == "bsm.omnia.test"
        assert plan["outside_admin_addresses"] == [PUBLIC_V4, "fd00::20"]

    def test_address_not_assigned_on_the_oim_fails(self, rule):
        """GIVEN an address that is not on the OIM THEN validation fails naming it."""
        plan = self._plan(rule, "198.51.100.9")
        assert "198.51.100.9" in plan["errors"][0]
        assert "not assigned to an interface of the OIM" in plan["errors"][0]
        assert plan["bind_addresses"] == []

    def test_hostname_resolving_to_a_foreign_address_fails(self, rule):
        """GIVEN a hostname that resolves off the OIM THEN validation fails naming both."""
        message = self._plan(rule, "other.omnia.test")["errors"][0]
        assert "other.omnia.test" in message and "198.51.100.9" in message

    @pytest.mark.parametrize("value", ["missing.omnia.test", "loop.omnia.test"])
    def test_hostname_without_a_usable_address_fails(self, rule, value):
        """GIVEN no A/AAAA record (or loopback only) THEN validation fails before any change."""
        message = self._plan(rule, value)["errors"][0]
        assert value in message and "does not resolve" in message

    def test_advertised_name_must_reach_a_bound_address(self, rule):
        """GIVEN a public address while the OIM name resolves only to the admin IPv4 THEN fail."""
        dns = _resolver({OIM_NAME: [OIM_V4]})
        plan = self._plan(rule, PUBLIC_V4, oim_ipv6="", resolver=dns)
        message = plan["errors"][0]
        assert OIM_NAME in message and OIM_V4 in message and PUBLIC_V4 in message

    @pytest.mark.parametrize("value", [OIM_V4, OIM_V6])
    def test_address_value_needs_the_oim_canonical_name(self, rule, value):
        """GIVEN an address and no SYSTEM_OIM_HOSTNAME THEN the short host name is not used for the URL."""
        plan = self._plan(rule, value, oim_hostname="")
        assert plan["advertised_name"] == ""
        assert "SYSTEM_OIM_HOSTNAME is not set" in plan["errors"][0]
        assert "omniacp" not in plan["errors"][0]

    def test_hostname_value_does_not_need_the_oim_canonical_name(self, rule):
        """GIVEN a hostname and no SYSTEM_OIM_HOSTNAME THEN that hostname is the API hostname."""
        plan = self._plan(rule, "bsm.omnia.test", oim_hostname="")
        assert plan["errors"] == []
        assert plan["advertised_name"] == "bsm.omnia.test"
        assert plan["subject"] == "omniacp"

    def test_ipv6_only_value_needs_the_oim_ipv4(self, rule):
        """GIVEN an IPv6 value without a declared OIM IPv4 THEN IPv6-only is refused."""
        assert "IPv6-only" in self._plan(rule, OIM_V6, oim_ipv4="")["errors"][0]

    def test_invalid_form_is_reported_with_the_shared_message(self, rule):
        """GIVEN a bracketed value THEN the plan fails with the shared rule message."""
        assert self._plan(rule, "[fd00::150]")["errors"][0].startswith("build_stream_host '[fd00::150]'")

    def test_resolution_happens_once(self, rule):
        """GIVEN a hostname THEN the value is resolved once and that set is used throughout."""
        calls = []

        def counting(name, *args, **kwargs):
            calls.append(name)
            return DNS(name, *args, **kwargs)

        plan = self._plan(rule, "bsm.omnia.test", resolver=counting)
        assert calls.count("bsm.omnia.test") == 1
        assert plan["advertised_addresses"] == plan["addresses"]
        assert set(plan["san_ips"]) >= set(plan["bind_addresses"])

    def test_identities_and_entry_types(self, rule):
        """FR-1.2: names as DNS entries, literals as IP entries, each once, subject canonical."""
        plan = self._plan(rule, "bsm.omnia.test")
        assert plan["required_dns"] == [OIM_NAME, "localhost", "bsm.omnia.test"]
        assert plan["required_ips"] == ["127.0.0.1", OIM_V4, OIM_V6, PUBLIC_V4, "fd00::20"]
        assert plan["san_dns"] == plan["required_dns"] + ["omniacp"]
        assert plan["subject"] == OIM_NAME
        assert "bsm.omnia.test" not in plan["required_ips"]

    def test_literal_value_is_never_a_dns_entry(self, rule):
        """GIVEN an address value THEN it is an IP entry only."""
        plan = self._plan(rule, PUBLIC_V4, resolver=_resolver({OIM_NAME: [PUBLIC_V4, OIM_V4]}))
        assert PUBLIC_V4 in plan["required_ips"] and PUBLIC_V4 not in plan["required_dns"]

    def test_subject_falls_back_to_the_short_name(self, rule):
        """GIVEN a hostname value and no SYSTEM_OIM_HOSTNAME THEN the subject is the short host name."""
        plan = self._plan(rule, "bsm.omnia.test", oim_hostname="", oim_ipv6="")
        assert plan["errors"] == []
        assert plan["advertised_name"] == "bsm.omnia.test"
        assert plan["subject"] == "omniacp"

    def test_san_extension_format(self, rule):
        """The subjectAltName value lists DNS entries before IP entries."""
        assert rule.san_extension(["a.test"], ["fd00::1"]) == "DNS:a.test,IP:fd00::1"


class TestHelpers:
    """URL bracketing and the same-host comparison."""

    @pytest.mark.parametrize("value,expected", [
        ("fd00::150", "[fd00::150]"), ("[fd00::150]", "[fd00::150]"),
        ("10.0.0.1", "10.0.0.1"), ("gitlab.test", "gitlab.test"),
    ])
    def test_url_host(self, rule, value, expected):
        """An IPv6 literal is bracketed in a URL authority."""
        assert rule.url_host(value) == expected

    def test_same_host_compares_resolved_addresses(self, rule):
        """FR-2.1: a hostname and an IP of the OIM are recognised as the same host."""
        assert rule.same_host(OIM_V4, OIM_NAME, resolver=DNS)
        assert not rule.same_host("10.0.0.2", OIM_NAME, resolver=DNS)

    def test_reachable_when_one_address_answers(self, rule):
        """FR-2.1: a value is reachable when any of its addresses accepts the port."""
        answers = {("172.16.107.254", 22)}
        message = rule.unreachable_message(
            "gitlab_host", OIM_NAME, "hostname", 22, resolver=DNS,
            connector=lambda addr, port, _timeout: (addr, port) in answers)
        assert message == ""

    def test_unreachable_value_names_field_port_and_addresses(self, rule):
        """FR-2.1: validation fails before any change when no address answers."""
        message = rule.unreachable_message(
            "gitlab_host", "fd00::60", "ipv6", 22, connector=lambda *_: False)
        assert message.startswith("gitlab_host 'fd00::60' is not reachable from the OIM on port 22")
        assert "fd00::60" in message

    def test_unresolvable_value_is_not_reachable(self, rule):
        """A hostname without records is reported as not resolving."""
        message = rule.unreachable_message(
            "gitlab_host", "missing.omnia.test", "hostname", 22, resolver=DNS,
            connector=lambda *_: True)
        assert "does not resolve" in message

    def test_foreign_addresses_normalise_forms(self, rule):
        """Zone indexes, prefixes and IPv6 spelling do not hide a local address."""
        local = ["fd00:0:0:0:0:0:0:150/64", "fe80::1%eth0"]
        assert rule.foreign_addresses(["fd00::150"], local) == []
