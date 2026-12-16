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
"""Unit tests of the hostname-mode checks (library/functions/hostname_mode_func.py).

The checks take a testinfra host; a scripted stand-in answers the commands, so every branch runs
without a lab: IPv4-only with a hostname, dual-stack, an external S3 and the failures of each.
"""

from types import SimpleNamespace

import pytest
import yaml

from library.functions import hostname_mode_func as hm

NAME = "omniacp.omnia.test"
IPV4 = "10.41.12.150"
IPV6 = "fd00::150"


class FakeHost:  # pylint: disable=too-few-public-methods
    """Answers testinfra run() by the first scripted substring found in the command."""

    def __init__(self, script):
        self.script = script
        self.commands = []

    def run(self, command):
        """Return the scripted result of the command."""
        self.commands.append(command)
        for part, (rc, out) in self.script.items():
            if part in command:
                return SimpleNamespace(rc=rc, stdout=out)
        return SimpleNamespace(rc=1, stdout="")


@pytest.fixture(name="env")
def _env(monkeypatch):
    """Provide the omnia.env values the checks read."""
    values = {
        "SYSTEM_OIM_HOSTNAME": NAME,
        "SYSTEM_ADMIN_NIC_IPV4": IPV4,
        "SYSTEM_ADMIN_NIC_IPV6": IPV6,
    }
    monkeypatch.setattr(
        hm, "read_remote_env", lambda _host, key, required=True: values.get(key, "")
    )
    return values


def test_the_name_is_the_oim_hostname_or_hostname_dot_domain(env):
    """SYSTEM_OIM_HOSTNAME wins; without it the name is SYSTEM_HOSTNAME.SYSTEM_DOMAIN_NAME."""
    assert hm.declared(FakeHost({}))["name"] == NAME
    env.update(
        {"SYSTEM_OIM_HOSTNAME": "", "SYSTEM_HOSTNAME": "oim", "SYSTEM_DOMAIN_NAME": "site.test"}
    )
    assert hm.declared(FakeHost({}))["name"] == "oim.site.test"
    env.update({"SYSTEM_HOSTNAME": "", "SYSTEM_DOMAIN_NAME": ""})
    assert hm.declared(FakeHost({}))["name"] == ""


def test_canonical_form_ignores_case_zero_runs_and_brackets():
    """FD00:0:0:0:0:0:0:150 and [fd00::150] are the same address as fd00::150."""
    assert {hm.canonical(v) for v in ("FD00:0:0:0:0:0:0:150", "[fd00::150]", "fd00::150")} == {IPV6}


def ahosts(*addresses):
    """Return getent ahosts output for the addresses."""
    return "\n".join(f"{address} STREAM {NAME}" for address in addresses)


@pytest.mark.parametrize(
    "resolved, declared_v6, ok, missing",
    [
        ((IPV4, IPV6), IPV6, True, []),
        ((IPV4,), "", True, []),
        ((IPV4,), IPV6, False, [IPV6]),
        ((IPV6,), IPV6, False, [IPV4]),
        ((), IPV6, False, [IPV4, IPV6]),
    ],
)
def test_the_name_must_resolve_to_every_declared_address(env, resolved, declared_v6, ok, missing):
    """Dual-stack needs both addresses; IPv4-only needs the IPv4 address only."""
    env["SYSTEM_ADMIN_NIC_IPV6"] = declared_v6
    result = hm.check_name_resolution(FakeHost({"getent ahosts": (0, ahosts(*resolved))}))
    assert result["success"] is ok and result["missing"] == missing


def test_no_name_fails_naming_the_inputs(env):
    """Without any name the check fails and says which inputs to set."""
    env["SYSTEM_OIM_HOSTNAME"] = ""
    result = hm.check_name_resolution(FakeHost({}))
    assert not result["success"] and "SYSTEM_HOSTNAME" in result["error"]


@pytest.mark.parametrize(
    "declared_v6, listing, declared_flag, ok",
    [
        ("", "", False, True),
        (IPV6, f"2: ens34    inet6 {IPV6}/64 scope global", True, True),
        (IPV6, "2: ens34    inet6 fd00::151/64 scope global", True, False),
    ],
)
def test_a_declared_admin_ipv6_must_be_assigned(env, declared_v6, listing, declared_flag, ok):
    """No IPv6 declared: nothing to check; declared: it must be on an interface."""
    env["SYSTEM_ADMIN_NIC_IPV6"] = declared_v6
    result = hm.check_admin_ipv6(FakeHost({"ip -6": (0, listing)}))
    assert result["declared"] is declared_flag and result["success"] is ok


def set_provider(monkeypatch, provider="minio", **s3):
    """Make the target's image_build_config.yml carry the given S3 section."""
    monkeypatch.setattr(
        hm,
        "_load_remote_ibm_config",
        lambda _host: {"s3_configurations": {"provider": provider, **s3}},
    )


def test_ipv4_only_probes_one_family_and_dual_stack_probes_both(env, monkeypatch):
    """The family flags follow the declared addresses; the registry and MinIO are both probed."""
    set_provider(monkeypatch)
    answers = {"curl": (0, "200")}
    host = FakeHost(answers)
    env["SYSTEM_ADMIN_NIC_IPV6"] = ""
    ipv4_only = hm.check_services_by_name(host)
    assert ipv4_only["success"] and set(ipv4_only["probes"]) == {"registry IPv4", "minio IPv4"}
    assert all("curl -4" in command for command in host.commands)
    host = FakeHost(answers)
    env["SYSTEM_ADMIN_NIC_IPV6"] = IPV6
    dual = hm.check_services_by_name(host)
    assert set(dual["probes"]) == {"registry IPv4", "registry IPv6", "minio IPv4", "minio IPv6"}
    assert any("curl -6" in command for command in host.commands)
    assert all(NAME in command for command in host.commands)


@pytest.mark.usefixtures("env")
def test_an_external_s3_leaves_minio_out_and_a_failing_probe_is_named(monkeypatch):
    """With powerscale only the registry is probed; a non-200 answer fails naming the probe."""
    set_provider(monkeypatch, "powerscale", endpoint_url="http://172.20.10.74:9020")
    result = hm.check_services_by_name(FakeHost({"curl -6": (0, "000"), "curl -4": (0, "200")}))
    assert set(result["probes"]) == {"registry IPv4", "registry IPv6"}
    assert not result["success"] and "registry IPv6" in result["error"]


def status_host(monkeypatch, status, provider="minio", **s3):
    """A host whose build_status.yml is *status* and whose config has the S3 section."""
    set_provider(monkeypatch, provider, **s3)
    monkeypatch.setattr(hm, "_get_shared_path", lambda _host: "/data")
    monkeypatch.setattr(hm, "_get_project_name", lambda _host: "p")
    return FakeHost({"cat /data/output/p/build_status.yml": (0, yaml.safe_dump(status))})


def minio_status(endpoint=f"http://{NAME}:9000", boot="", reference=f"{NAME}:5000/x/y"):
    """A build_status.yml document of a local MinIO build."""
    return {
        "s3_configurations": {"endpoint_url": endpoint, "boot_endpoint_url": boot},
        "functional_group_images": [
            {"x86_64": [{"oci": {"registry_mode": "local", "reference": reference}}]}
        ],
    }


@pytest.mark.usefixtures("env")
def test_a_local_minio_status_uses_the_hostname_and_an_empty_boot_endpoint(monkeypatch):
    """The hostname endpoint, an empty boot endpoint and hostname OCI references pass."""
    assert hm.check_status_endpoints(status_host(monkeypatch, minio_status()))["success"]


@pytest.mark.parametrize(
    "status, fragment",
    [
        (minio_status(endpoint=f"http://{IPV4}:9000"), "expected the hostname form"),
        (minio_status(boot="https://172.16.107.200:9021"), "expected empty for the local MinIO"),
        (minio_status(reference=f"{IPV4}:5000/x/y"), "does not start with"),
        (minio_status(reference="localhost:5000/x/y"), "does not start with"),
        (
            {"s3_configurations": {"endpoint_url": f"http://{NAME}:9000"}},
            "boot_endpoint_url is not written",
        ),
    ],
)
@pytest.mark.usefixtures("env")
def test_a_status_that_breaks_the_hostname_contract_fails(monkeypatch, status, fragment):
    """An IP endpoint, a boot endpoint for local MinIO, an IP or localhost reference all fail."""
    result = hm.check_status_endpoints(status_host(monkeypatch, status))
    assert not result["success"] and fragment in result["error"]


@pytest.mark.parametrize(
    "configured, written_endpoint, written_boot, ok",
    [
        ({"endpoint_url": "http://172.20.10.74:9020"}, "http://172.20.10.74:9020", "", True),
        (
            {
                "endpoint_url": "https://[fd00::200]:9021",
                "boot_endpoint_url": "https://172.16.107.200:9021",
            },
            "https://[fd00::200]:9021",
            "https://172.16.107.200:9021",
            True,
        ),
        (
            {
                "endpoint_url": "https://s3.site.example",
                "boot_endpoint_url": "https://172.16.107.200:9021",
            },
            "https://s3.site.example",
            "",
            True,
        ),
        ({"endpoint_url": "https://s3.site.example"}, "https://other.example", "", False),
        (
            {
                "endpoint_url": "https://s3.site.example",
                "boot_endpoint_url": "https://172.16.107.200:9021",
            },
            "https://s3.site.example",
            "https://172.16.107.200:9021",
            False,
        ),
    ],
)
@pytest.mark.usefixtures("env")
def test_an_external_s3_is_passed_through_and_boot_only_for_an_ipv6_literal(  # pylint: disable=too-many-arguments
    monkeypatch, configured, written_endpoint, written_boot, ok
):
    """endpoint_url is unchanged; boot_endpoint_url only for an IPv6-literal endpoint."""
    status = {
        "s3_configurations": {"endpoint_url": written_endpoint, "boot_endpoint_url": written_boot}
    }
    host = status_host(monkeypatch, status, "powerscale", **configured)
    assert hm.check_status_endpoints(host)["success"] is ok


@pytest.mark.usefixtures("env")
def test_a_missing_status_is_reported_as_not_found(monkeypatch):
    """No build yet: the check reports not_found so the test can skip."""
    set_provider(monkeypatch)
    monkeypatch.setattr(hm, "_get_shared_path", lambda _host: "/data")
    monkeypatch.setattr(hm, "_get_project_name", lambda _host: "p")
    assert hm.check_status_endpoints(FakeHost({}))["not_found"] is True


@pytest.mark.parametrize(
    "env_values, status, expected",
    [
        ({"SYSTEM_OIM_HOSTNAME": NAME, "SYSTEM_ADMIN_NIC_IPV4": IPV4}, None, NAME),
        ({"SYSTEM_HOSTNAME": "oim", "SYSTEM_DOMAIN_NAME": "site.test"}, {}, "oim.site.test"),
        (
            {"SYSTEM_OIM_HOSTNAME": NAME},
            {"repo_manager": {"hostname": "pulp.site.test"}},
            "pulp.site.test",
        ),
        ({"SYSTEM_ADMIN_NIC_IPV4": IPV4}, None, IPV4),
        ({}, None, "192.0.2.1"),
    ],
)
def test_the_external_oim_repo_url_uses_the_name_before_any_address(env_values, status, expected):
    """OIM1's Pulp is published by the name in repo_status.yml, then the OIM name, then the IPv4."""
    remote = pytest.importorskip("library.functions.contract_remote_func")
    assert remote.oim_repo_host(env_values, status, {"ip": "192.0.2.1"}) == expected
