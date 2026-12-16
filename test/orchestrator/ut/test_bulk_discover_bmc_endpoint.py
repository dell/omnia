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
"""TC-UT-019: Slurm hardware discovery address choice (ER-ORCH-013 FR-1.5, AC-012).

The module runs with a mocked Redfish transport and a mocked TCP connect, so
nothing touches the network. ``bmc_ip_map`` carries ``BMC_IPV4`` and the
optional ``bmc_ipv6_map`` carries ``BMC_IPV6``.
"""

from __future__ import annotations

import json
import sys
import urllib.error
from pathlib import Path

import pytest

MODULES = Path(__file__).resolve().parents[3] / "src" / "orchestrator" / "plugins" / "modules"
if str(MODULES) not in sys.path:
    sys.path.insert(0, str(MODULES))

# pylint: disable=wrong-import-position,protected-access
import bulk_discover_node_specs as mod  # noqa: E402

pytestmark = pytest.mark.unit

IPV4 = "172.17.107.43"
IPV6 = "fd00:10::43"
DEFAULTS = {"real_memory": 884736, "corespersocket": 72, "threadspercore": 1, "sockets": 2}
PROCESSORS = {"Members": [{"ProcessorType": "CPU", "TotalEnabledCores": 32,
                           "TotalThreads": 64, "TotalCores": 32}]}
SYSTEM = {"MemorySummary": {"TotalSystemMemoryGiB": 512}}
NO_ANSWER = "URL error: [Errno 111] Connection refused"
OK = True


class FakeRedfish:  # pylint: disable=too-few-public-methods
    """Records every request and answers per address from a script."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def __call__(self, bmc_ip, path, username, password, timeout):  # pylint: disable=too-many-arguments,too-many-positional-arguments
        self.calls.append(bmc_ip)
        answer = self.answers.get(bmc_ip)
        if answer is None:
            return (False, NO_ANSWER)
        if answer is not OK:
            return (False, answer)
        if "Processors" in path:
            return (True, PROCESSORS)
        if path.endswith("System.Embedded.1"):
            return (True, SYSTEM)
        return (True, {"Members": []})


class Env:  # pylint: disable=too-few-public-methods
    """Patches the transport and the TCP connect for one test."""

    def __init__(self, monkeypatch, answers, tcp_ok):
        self.redfish = FakeRedfish(answers)
        self.tcp_probes = []

        def tcp(address, timeout, port=443):  # pylint: disable=unused-argument
            self.tcp_probes.append(address)
            return tcp_ok

        monkeypatch.setattr(mod, "_redfish_get", self.redfish)
        monkeypatch.setattr(mod, "_tcp_connects", tcp)

    def run(self, ipv4=IPV4, ipv6=IPV6, hostname="node01"):
        """Discover one node and return (result tuple, report entry)."""
        report = []
        result = mod._discover_single_node(
            hostname, ipv4, "root", "secret", 5, DEFAULTS, [], ipv6, report,
        )
        return result, report[0]


def test_ipv6_first_when_both_addresses_answer(monkeypatch):
    """The TCP connect succeeds, so every request goes to the IPv6 address."""
    env = Env(monkeypatch, {IPV6: OK, IPV4: OK}, tcp_ok=True)
    result, entry = env.run()
    assert result[3] is None
    assert set(env.redfish.calls) == {IPV6}
    assert env.tcp_probes == [IPV6]
    assert entry == {"hostname": "node01", "family": "ipv6", "fallback": False,
                     "result": "ok", "http_status": 200}


def test_tcp_connect_failure_chooses_ipv4_before_any_request(monkeypatch):
    """No connect over IPv6: nothing is sent to it and the node uses IPv4."""
    env = Env(monkeypatch, {IPV6: OK, IPV4: OK}, tcp_ok=False)
    result, entry = env.run()
    assert result[3] is None
    assert set(env.redfish.calls) == {IPV4}
    assert entry["family"] == "ipv4" and entry["fallback"] is True and entry["result"] == "ok"


def test_no_http_answer_over_ipv6_repeats_once_over_ipv4(monkeypatch):
    """The connect works but the first request gets no answer: one IPv4 retry."""
    env = Env(monkeypatch, {IPV4: OK}, tcp_ok=True)
    result, entry = env.run()
    assert result[3] is None
    assert env.redfish.calls[0] == IPV6
    assert env.redfish.calls.count(IPV6) == 1
    assert all(call == IPV4 for call in env.redfish.calls[1:])
    assert entry["family"] == "ipv4" and entry["fallback"] is True


@pytest.mark.parametrize("status", [401, 403, 500])
def test_http_error_is_an_answer_and_never_falls_back(monkeypatch, status):
    """An HTTP error on the first request keeps the family and sends nothing over IPv4."""
    env = Env(monkeypatch, {IPV6: f"HTTP {status}: error", IPV4: OK}, tcp_ok=True)
    result, entry = env.run()
    assert IPV4 not in env.redfish.calls
    assert result[3] is not None
    assert result[1]["Sockets"] == DEFAULTS["sockets"]
    assert entry == {"hostname": "node01", "family": "ipv6", "fallback": False,
                     "result": "http_error", "http_status": status}


def test_family_is_kept_when_a_later_request_fails(monkeypatch):
    """Once the first request answered, a later failure does not switch family."""
    calls = []

    def flaky(bmc_ip, path, username, password, timeout):  # pylint: disable=unused-argument
        calls.append(bmc_ip)
        if "Processors" in path:
            return (True, PROCESSORS)
        return (False, NO_ANSWER)

    monkeypatch.setattr(mod, "_redfish_get", flaky)
    monkeypatch.setattr(mod, "_tcp_connects", lambda *a, **k: True)
    report = []
    mod._discover_single_node("node01", IPV4, "root", "secret", 5, DEFAULTS, [], IPV6, report)
    assert set(calls) == {IPV6}
    assert report[0]["family"] == "ipv6" and report[0]["fallback"] is False


def test_ipv4_only_node_is_not_probed(monkeypatch):
    """A node without BMC_IPV6 uses IPv4 and no TCP connect is made."""
    env = Env(monkeypatch, {IPV4: OK}, tcp_ok=True)
    result, entry = env.run(ipv6="")
    assert result[3] is None and not env.tcp_probes
    assert set(env.redfish.calls) == {IPV4}
    assert entry["family"] == "ipv4" and entry["fallback"] is False


def test_ipv6_only_node_that_does_not_answer_is_unreachable(monkeypatch):
    """With no BMC_IPV4 there is nothing to fall back to."""
    env = Env(monkeypatch, {}, tcp_ok=True)
    result, entry = env.run(ipv4="")
    assert result[3] is not None
    assert set(env.redfish.calls) == {IPV6}
    assert entry == {"hostname": "node01", "family": "ipv6", "fallback": False,
                     "result": "unreachable", "http_status": None}


def test_unreachable_on_both_families_is_reported_once(monkeypatch):
    """Both families fail with no answer: one report entry, family ipv4, fallback true."""
    env = Env(monkeypatch, {}, tcp_ok=True)
    result, entry = env.run()
    assert result[3] is not None
    assert entry["result"] == "unreachable" and entry["http_status"] is None
    assert entry["family"] == "ipv4" and entry["fallback"] is True


def test_unreachable_message_names_every_address_tried(monkeypatch):
    """After a fallback the unreachable message names both addresses, IPv6 first."""
    Env(monkeypatch, {}, tcp_ok=True)
    result = mod._discover_single_node("node01", IPV4, "root", "secret", 5, DEFAULTS, [], IPV6, [])
    assert result[3] == f"iDRAC unreachable at {IPV6}, {IPV4}"


def test_unreachable_message_after_a_failed_tcp_connect_names_both(monkeypatch):
    """A failed TCP connect over IPv6 counts as a tried address."""
    Env(monkeypatch, {}, tcp_ok=False)
    result = mod._discover_single_node("node01", IPV4, "root", "secret", 5, DEFAULTS, [], IPV6, [])
    assert result[3] == f"iDRAC unreachable at {IPV6}, {IPV4}"


def test_unreachable_message_for_a_single_family_names_one_address(monkeypatch):
    """A node with one address names only that address."""
    Env(monkeypatch, {}, tcp_ok=True)
    result = mod._discover_single_node("node01", IPV4, "root", "secret", 5, DEFAULTS, [], "", [])
    assert result[3] == f"iDRAC unreachable at {IPV4}"


def test_report_never_carries_an_address_or_credential(monkeypatch):
    """The report has no address and no credential."""
    env = Env(monkeypatch, {IPV6: OK}, tcp_ok=True)
    _, entry = env.run()
    text = json.dumps(entry)
    assert IPV6 not in text and IPV4 not in text and "secret" not in text and "root" not in text


@pytest.mark.parametrize(
    "ipv4,ipv6,tcp_ok,expected",
    [
        (IPV4, IPV6, True, (IPV6, "ipv6", False)),
        (IPV4, IPV6, False, (IPV4, "ipv4", True)),
        (IPV4, "", True, (IPV4, "ipv4", False)),
        ("", IPV6, False, (IPV6, "ipv6", False)),
    ],
)
def test_select_endpoint_table(monkeypatch, ipv4, ipv6, tcp_ok, expected):
    """The address choice for each combination of addresses and TCP outcome."""
    monkeypatch.setattr(mod, "_tcp_connects", lambda *a, **k: tcp_ok)
    assert mod._select_endpoint(ipv4, ipv6, 5) == expected


def test_authority_brackets_only_ipv6_literals():
    """An IPv6 literal is bracketed in the URL; IPv4 and names are not."""
    assert mod._authority(IPV6) == f"[{IPV6}]"
    assert mod._authority(f"[{IPV6}]") == f"[{IPV6}]"
    assert mod._authority(IPV4) == IPV4
    assert mod._authority("idrac01.example") == "idrac01.example"


def test_redfish_url_uses_a_bracketed_ipv6_literal(monkeypatch):
    """The Redfish request goes to https://[addr]/path."""
    seen = {}

    def fake_urlopen(request, timeout=None, context=None):  # pylint: disable=unused-argument
        seen["url"] = request.full_url
        raise urllib.error.URLError("refused")

    monkeypatch.setattr(mod.urllib.request, "urlopen", fake_urlopen)
    mod._redfish_get(IPV6, "/redfish/v1/", "root", "secret", 5)
    assert seen["url"] == f"https://[{IPV6}]/redfish/v1/"


def test_invalid_json_after_an_answer_is_an_answer(monkeypatch):
    """A 200 with a body that is not JSON counts as an HTTP answer, not as silence."""

    class Response:  # pylint: disable=too-few-public-methods
        """urlopen() result with a non-JSON body."""
        status = 200

        @staticmethod
        def read():
            """Return a non-JSON body."""
            return b"<html>"

        @staticmethod
        def close():
            """Nothing to close."""

    monkeypatch.setattr(mod.urllib.request, "urlopen", lambda *a, **k: Response())
    ok, error = mod._redfish_get(IPV6, "/redfish/v1/", "root", "secret", 5)
    assert not ok and mod._http_status(error) == 200


@pytest.mark.parametrize(
    "error,status",
    [("HTTP 401: Unauthorized", 401), ("HTTP 503: x", 503), (NO_ANSWER, None), ("timed out", None)],
)
def test_http_status_parsing(error, status):
    """Only an HTTP-prefixed error carries a status."""
    assert mod._http_status(error) == status


class Exited(Exception):
    """Raised by FakeModule.exit_json, like AnsibleModule.exit_json ends the run."""


class FakeModule:
    """The slice of AnsibleModule that the run functions use."""

    check_mode = False

    def __init__(self):
        self.warnings = []
        self.result = None

    def warn(self, message):
        """Record a warning."""
        self.warnings.append(message)

    def exit_json(self, **kwargs):
        """Record the result and stop the run."""
        self.result = kwargs
        raise Exited


def test_node_mode_report_covers_every_queried_node_and_skips_unmapped(monkeypatch):
    """Heterogeneous mode: one sorted entry per queried node; a node with no address fails."""
    Env(monkeypatch, {IPV6: OK, "172.17.107.44": OK}, tcp_ok=True)
    module = FakeModule()
    with pytest.raises(Exited):
        mod._run_node_discovery(
            module, ["node02", "node01", "node03"],
            {"node01": IPV4, "node02": "172.17.107.44", "node03": ""},
            "root", "secret", 4, 5, DEFAULTS, {"node01": IPV6},
        )
    report = module.result["bmc_endpoint_report"]
    assert [e["hostname"] for e in report] == ["node01", "node02"]
    assert report[0]["family"] == "ipv6" and report[1]["family"] == "ipv4"
    assert module.result["failed_nodes"] == ["node03"]
    assert "secret" not in json.dumps(report)


def test_group_mode_samples_the_next_node_when_one_fails_on_both_families(monkeypatch):
    """Homogeneous mode: the next node is tried when a sample fails on both families."""
    Env(monkeypatch, {"172.17.107.44": OK}, tcp_ok=True)
    module = FakeModule()
    with pytest.raises(Exited):
        mod._run_group_discovery(
            module, {"grp1": ["node01", "node02"]},
            {"node01": IPV4, "node02": "172.17.107.44"},
            "root", "secret", 2, 5, DEFAULTS, {"node01": IPV6},
        )
    report = module.result["bmc_endpoint_report"]
    assert [e["hostname"] for e in report] == ["node01", "node02"]
    assert report[0]["result"] == "unreachable" and report[1]["result"] == "ok"
    assert module.result["group_sample_nodes"] == {"grp1": "node02"}


def test_check_mode_returns_an_empty_report():
    """Check mode makes no request and returns an empty report."""
    module = FakeModule()
    module.check_mode = True
    with pytest.raises(Exited):
        mod._run_node_discovery(module, ["node01"], {"node01": IPV4}, "root", "secret", 2, 5,
                                DEFAULTS, {"node01": IPV6})
    assert module.result["bmc_endpoint_report"] == []
