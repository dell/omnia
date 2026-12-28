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

"""BSM_UT_005_004: rootless namespace address plan overlap check (ER-BSM-005 HLD D12).

The module is read-only. These tests run it in-process with real Ansible argument handling,
a faked ``ip`` listing and a faked resolver, and cover every known bad input: the check must
fail closed and never accept a plan it could not verify.
"""

import json
import socket

import pytest
from ansible.module_utils.testing import patch_module_args

from .conftest import load_tasks

pytestmark = pytest.mark.unit

DEFAULT = {"address": "10.255.255.2", "prefix": 24, "gateway": "10.255.255.1"}
GITLAB, BSM = "198.51.100.112", "198.51.100.28"


def _ip_listing(*cidrs):
    """Return the JSON of ``ip -j -4 address show`` for the given interface addresses."""
    links = []
    for i, cidr in enumerate(cidrs):
        local, prefixlen = cidr.split("/")
        info = {"local": local, "prefixlen": int(prefixlen)}
        links.append({"ifname": f"eth{i}", "addr_info": [info]})
    return json.dumps(links)


def _run(bs, capsys, monkeypatch, args, fakes=None):
    """Run the module and return (exit_code, parsed_result).

    ``fakes`` may hold ``listing`` (the ``ip`` JSON), ``ip_code`` and ``resolver``.
    """
    fakes = fakes or {}
    module = bs.module("oim_runner_netns_check")
    listing = fakes.get("listing") or _ip_listing("192.168.1.5/24", "127.0.0.1/8")
    monkeypatch.setattr(
        "ansible.module_utils.basic.AnsibleModule.run_command",
        lambda self, *a, **kw: (fakes.get("ip_code", 0), listing, ""),
    )
    monkeypatch.setattr(
        "ansible.module_utils.basic.AnsibleModule.get_bin_path",
        lambda self, *a, **kw: "/usr/sbin/ip",
    )
    monkeypatch.setattr(module.socket, "getaddrinfo", fakes.get("resolver", _resolver))
    with patch_module_args({"destinations": [GITLAB, BSM], **DEFAULT, **args}), pytest.raises(
        SystemExit
    ) as result:
        module.main()
    return result.value.code, json.loads(capsys.readouterr().out)


def _resolver(host, *_args, **_kwargs):
    table = {"gitlab.example.com": GITLAB}
    address = table.get(host, host)
    if not address.replace(".", "").isdigit():
        raise socket.gaierror("unresolvable")
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 0))]


def test_default_plan_is_accepted_when_nothing_overlaps(bs, capsys, monkeypatch):
    """GIVEN OIM networks and destinations outside 10.255.255.0/24 THEN the plan is verified."""
    code, out = _run(bs, capsys, monkeypatch, {})
    assert code == 0 and out["network"] == "10.255.255.0/24" and not out["changed"]


def test_hostname_destination_is_resolved_before_the_comparison(bs, capsys, monkeypatch):
    """GIVEN a GitLab host name THEN its resolved address is compared, not the name."""
    code, out = _run(bs, capsys, monkeypatch, {"destinations": ["gitlab.example.com"]})
    assert code == 0, out
    def inside(*_args, **_kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.255.255.50", 0))]

    code, out = _run(
        bs, capsys, monkeypatch, {"destinations": ["gitlab.example.com"]}, {"resolver": inside}
    )
    assert code == 1 and "a GitLab or BSM address" in out["msg"]
    assert "10.255.255.50" not in out["msg"]


@pytest.mark.parametrize(
    "listing, needle",
    [
        (_ip_listing("10.255.255.9/24"), "10.255.255.9"),
        (_ip_listing("10.255.0.7/16"), "10.255.0.7"),
        (_ip_listing("10.255.255.130/25"), "10.255.255.130"),
        (_ip_listing("10.0.0.5/8"), "10.0.0.5"),
        (_ip_listing("127.0.0.1/8", "10.255.255.1/32"), "127.0.0.1"),
    ],
)
def test_an_overlap_with_an_oim_network_fails_with_an_actionable_message(
    bs, capsys, monkeypatch, listing, needle
):
    """GIVEN an OIM interface network that contains, equals or lies inside the range THEN fail."""
    code, out = _run(bs, capsys, monkeypatch, {}, fakes={"listing": listing})
    assert code == 1 and out["msg"].startswith("ERR_NETNS_OVERLAP")
    assert "an OIM interface network" in out["msg"]
    assert "oim_runner_netns_address" in out["msg"] and "oim_runner_netns_gateway" in out["msg"]
    assert needle not in out["msg"], "the message must not echo another network's address"


@pytest.mark.parametrize("destination", ["10.255.255.77", "10.255.255.1", "10.255.255.255"])
def test_a_destination_inside_the_range_fails(bs, capsys, monkeypatch, destination):
    """GIVEN a GitLab or BSM address inside the namespace range THEN fail, naming it."""
    code, out = _run(bs, capsys, monkeypatch, {"destinations": [GITLAB, destination]})
    assert code == 1 and "a GitLab or BSM address" in out["msg"]
    assert destination not in out["msg"]


@pytest.mark.parametrize(
    "args",
    [
        {"address": "10.255.255.2", "gateway": "10.255.255.2"},
        {"gateway": "10.255.254.1"},
        {"address": "not-an-ip"},
        {"address": "10.255.255.2/24"},
        {"address": " 10.255.255.2"},
        {"address": "fd00::2", "gateway": "fd00::1"},
        {"address": "10.255.255.2\n"},
        {"gateway": ""},
        {"prefix": 7},
        {"prefix": 30},
        {"prefix": 33},
        {"prefix": -1},
        {"prefix": 0},
        {"address": "8.8.8.8", "gateway": "8.8.8.1"},
    ],
)
def test_an_unusable_address_plan_is_refused(bs, capsys, monkeypatch, args):
    """GIVEN a malformed, non-private, out-of-range or inconsistent plan THEN it is refused."""
    code, out = _run(bs, capsys, monkeypatch, args)
    assert code == 1 and out["msg"].startswith("ERR_NETNS_PLAN")
    assert "private IPv4" in out["msg"]


@pytest.mark.parametrize(
    "ip_code, listing",
    [(1, "[]"), (0, "not json"), (0, '{"a": 1}'), (0, '[{"addr_info": [{"local": "10.0.0.1"}]}]'),
     (0, '[{"addr_info": [{"local": "bad", "prefixlen": 24}]}]'), (0, "[null]")],
)
def test_unreadable_oim_interfaces_fail_closed(bs, capsys, monkeypatch, ip_code, listing):
    """GIVEN an ip failure or an unexpected listing THEN the plan is not accepted."""
    fakes = {"listing": listing, "ip_code": ip_code}
    code, out = _run(bs, capsys, monkeypatch, {}, fakes)
    assert code == 1 and out["msg"].startswith("ERR_NETNS_UNVERIFIED")


@pytest.mark.parametrize("host", ["nonexistent.invalid", "", "a" * 10000, "999.1.1.1"])
def test_an_unresolvable_or_hostile_destination_fails_closed(bs, capsys, monkeypatch, host):
    """GIVEN a destination that does not resolve (or a 10,000 character label) THEN fail."""
    def refuse(name, *_a, **_k):
        raise UnicodeError("label too long") if len(name) > 255 else socket.gaierror(name)

    code, out = _run(bs, capsys, monkeypatch, {"destinations": [host]}, {"resolver": refuse})
    assert code == 1 and out["msg"].startswith("ERR_NETNS_UNVERIFIED")


def test_a_failure_names_only_the_range_and_variables(bs, capsys, monkeypatch):
    """GIVEN a failure THEN the message names the configured range and variables only."""
    _, out = _run(bs, capsys, monkeypatch, {}, {"listing": _ip_listing("10.255.255.9/24")})
    assert set(out) <= {"msg", "failed", "invocation"}
    assert out["failed"] and "token" not in json.dumps(out).lower()


def test_the_role_runs_the_check_before_any_mutation_with_both_destinations():
    """GIVEN the role entry point THEN the check precedes account creation, with both hosts."""
    tasks = load_tasks("oim_gitlab_runner", "main.yml")
    names = [t.get("name") for t in tasks]
    check = names.index(
        "Verify the rootless namespace address plan overlaps no OIM or destination network"
    )
    assert check < names.index("Prepare the rootless service account")
    params = tasks[check]["oim_runner_netns_check"]
    assert params["address"] == "{{ oim_runner_netns_address }}"
    assert params["prefix"] == "{{ oim_runner_netns_prefix }}"
    assert params["gateway"] == "{{ oim_runner_netns_gateway }}"
    assert any("_egl_url" in d for d in params["destinations"])
    assert any("build_stream_host_ip" in d for d in params["destinations"])
