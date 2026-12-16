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
"""Unit cases of ER-IMG-001 (Story 1925) that complete TC-UT-001, 002, 003, 004, 006 and 008.

The existing contract tests (test_ipv6_dual_stack_contract.py) cover the validation branches; the
cases below close the remaining gaps of the ER test plan:

  TC-UT-001 (component contract)        every documented message exists in the role variables
  TC-UT-002 (load_config)               the OIM identity facts, with and without the export
  TC-UT-003 (deploy_minio / registry)   published ports, IPv6 probes skipped in IPv4-only mode
  TC-UT-004 (build_os_images)           registry and S3 endpoint by hostname, external unchanged
  TC-UT-006 (input validation)          endpoint_url forms accepted and rejected
  TC-UT-008 (health and environment)    no any-interface fallback in the environment check

The role task files run through ansible-playbook with the environment as a variable and no network,
filesystem or container side effects (see library/functions/dual_stack_func.py).
"""

# pylint: disable=protected-access

import importlib.util
import re
import tempfile
from pathlib import Path

import pytest
import yaml

from library.functions import dual_stack_func as ds

LOAD_FACTS = ("image_build_setup", "load_config.yml", ["Resolve configuration from environment"])


@pytest.fixture(name="env_module")
def _env_module():
    """Load validate_system_environment without installing the collection."""
    spec = importlib.util.spec_from_file_location(
        "validate_system_environment_er_ut", ds.MODULES / "validate_system_environment.py"
    )
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def run_load_config(env):
    """Run the real load_config fact task with *env* and return (oim_hostname, ipv4, ipv6)."""
    tasks = ds.role_tasks(*LOAD_FACTS)
    tasks.append(
        {
            "name": "Report the facts",
            "ansible.builtin.debug": {
                "msg": "{{ oim_hostname }}|{{ admin_nic_ip }}|{{ admin_nic_ipv6 }}"
            },
        }
    )
    result = ds.run_tasks(tasks, {}, env=env)
    assert result["rc"] == 0, result["failed"]
    return tuple(ds.debug_text(result, "Report the facts").split("|"))


def test_load_config_reads_the_oim_identity_from_the_environment():
    """TC-UT-002: the exported canonical name and both addresses become facts."""
    assert run_load_config(
        {
            "SYSTEM_OIM_HOSTNAME": "omniacp.omnia.test",
            "SYSTEM_HOSTNAME": "ignored",
            "SYSTEM_DOMAIN_NAME": "ignored.example",
            "SYSTEM_ADMIN_NIC_IPV4": "10.41.12.150",
            "SYSTEM_ADMIN_NIC_IPV6": "fd00::150",
        }
    ) == ("omniacp.omnia.test", "10.41.12.150", "fd00::150")


def test_load_config_derives_the_name_when_the_export_is_absent():
    """TC-UT-002: without SYSTEM_OIM_HOSTNAME the name is hostname.domain; no IPv6 stays empty."""
    assert run_load_config(
        {
            "SYSTEM_HOSTNAME": "omniacp",
            "SYSTEM_DOMAIN_NAME": "omnia.test",
            "SYSTEM_ADMIN_NIC_IPV4": "10.41.12.150",
        }
    ) == ("omniacp.omnia.test", "10.41.12.150", "")


def test_load_config_falls_back_to_the_documented_defaults():
    """TC-UT-002: with nothing set the name is oim.omnia.cluster and IPv6 is empty (IPv4-only)."""
    assert run_load_config({}) == ("oim.omnia.cluster", "", "")


def published_ports(path):
    """Return the host ports of every PublishPort line of a quadlet template."""
    text = path.read_text(encoding="utf-8")
    return sorted(int(match) for match in re.findall(r"(?m)^PublishPort=(\d+):\d+\s*$", text))


def test_minio_and_registry_publish_only_their_own_ports_on_all_addresses():
    """TC-UT-003: ports 9000, 9001 and 5000 are published without an address (both families)."""
    minio = ds.ROLES / "deploy_minio" / "templates" / "minio" / "minio.service.j2"
    registry = ds.ROLES / "deploy_registry" / "templates" / "registry" / "registry.service.j2"
    assert published_ports(minio) == [9000, 9001]
    assert published_ports(registry) == [5000]
    for path in (minio, registry):
        assert "PublishPort=[" not in path.read_text(encoding="utf-8"), "no IPv6-only publish line"


def test_ipv6_probes_are_skipped_in_ipv4_only_mode_and_ipv4_still_runs():
    """TC-UT-003: without an OIM IPv6 the IPv6 health and console tasks are skipped."""
    names = [
        "Wait for MinIO health endpoint over IPv4",
        "Wait for MinIO health endpoint over IPv6",
        "Wait for MinIO console over IPv4",
        "Wait for MinIO console over IPv6",
    ]
    with ds.IPv4OnlyHealthServer() as server:
        result = ds.run_tasks(
            ds.role_tasks("deploy_minio", "main.yml", names),
            {
                **ds.role_vars("deploy_minio"),
                "admin_nic_ip": "127.0.0.1",
                "admin_nic_ipv6": "",
                "minio_port": server.port,
                "minio_console_port": server.port,
                "health_check_retries": 1,
                "health_check_delay": 1,
            },
        )
    assert result["rc"] == 0, result["failed"]
    assert result["results"][names[0]].get("status") == 200
    assert result["results"][names[2]].get("status") == 200
    assert result["results"][names[1]].get("skipped") and result["results"][names[3]].get("skipped")


def run_registry_host(oim_hostname):
    """Run the real registry_host fact task and return the value it sets."""
    tasks = ds.role_tasks(
        "build_os_images",
        "configure_registry.yml",
        ["Compute registry host (use OIM hostname for service access)"],
    )
    tasks.append({"name": "Report", "ansible.builtin.debug": {"msg": "{{ registry_host }}"}})
    variables = {"host_name": "omniacp", "domain_name": "omnia.test"}
    if oim_hostname:
        variables["oim_hostname"] = oim_hostname
    result = ds.run_tasks(tasks, variables)
    assert result["rc"] == 0, result["failed"]
    return ds.debug_text(result, "Report")


def test_registry_host_is_the_oim_hostname_never_an_address():
    """TC-UT-004: the local registry is addressed by the canonical OIM name."""
    assert run_registry_host("omniacp.omnia.test") == "omniacp.omnia.test"


def test_registry_host_falls_back_to_the_fqdn_of_the_short_name_and_domain():
    """TC-UT-004: with no oim_hostname fact the short name and the domain are joined."""
    assert run_registry_host("") == "omniacp.omnia.test"


def run_s3_endpoint(s3):
    """Run the real S3 facts task and return (s3_endpoint, s3_boot_endpoint_url)."""
    tasks = ds.role_tasks("image_build_setup", "load_repo_status.yml", ["Set S3 and cert facts"])
    tasks.append(
        {
            "name": "Report",
            "ansible.builtin.debug": {"msg": "{{ s3_endpoint }}|{{ s3_boot_endpoint_url }}"},
        }
    )
    result = ds.run_tasks(
        tasks,
        {"s3_configurations": s3, "oim_hostname": "omniacp.omnia.test", "_cert_path": "/unused"},
    )
    assert result["rc"] == 0, result["failed"]
    endpoint, _, boot = ds.debug_text(result, "Report").partition("|")
    return endpoint, boot


@pytest.mark.parametrize(
    "s3, expected",
    [
        (
            {"provider": "minio", "endpoint_url": "", "boot_endpoint_url": ""},
            ("http://omniacp.omnia.test:9000", ""),
        ),
        (
            {
                "provider": "powerscale",
                "endpoint_url": "https://s3.site.example:9021",
                "boot_endpoint_url": "",
            },
            ("https://s3.site.example:9021", ""),
        ),
        (
            {
                "provider": "powerscale",
                "endpoint_url": "https://172.16.107.200:9021",
                "boot_endpoint_url": "https://172.16.107.201:9021",
            },
            ("https://172.16.107.200:9021", ""),
        ),
        (
            {
                "provider": "powerscale",
                "endpoint_url": "https://[fd00::200]:9021",
                "boot_endpoint_url": "https://172.16.107.200:9021",
            },
            ("https://[fd00::200]:9021", "https://172.16.107.200:9021"),
        ),
    ],
)
def test_s3_endpoint_is_the_hostname_for_minio_and_passed_through_for_external(s3, expected):
    """TC-UT-004: MinIO uses the hostname, an external endpoint is unchanged, boot only for IPv6."""
    assert run_s3_endpoint(s3) == expected


def endpoint_patterns():
    """Return the regular expressions the real powerscale_check.yml applies to endpoint_url."""
    path = ds.ROLES / "validate_build_runtime" / "tasks" / "powerscale_check.yml"
    task = next(
        task
        for task in yaml.safe_load(path.read_text("utf-8"))
        if task.get("name") == "Reject unbracketed IPv6 literal in endpoint_url"
    )
    conditions = [c for c in task["when"] if "regex_search" in c]
    found = [re.search(r"regex_search\('([^']+)'\) is (not none|none)", c) for c in conditions]
    return [(match.group(1), match.group(2) == "not none") for match in found]


@pytest.mark.parametrize(
    "url, rejected",
    [
        ("https://s3.site.example", False),
        ("https://s3.site.example:9021", False),
        ("https://172.16.107.200:9021", False),
        ("http://172.20.10.74:9020", False),
        ("https://[fd00::200]:9021", False),
        ("http://[2001:db8::1]:9000", False),
        ("https://fd00::200:9021", True),
        ("http://fd00::150:9000", True),
        ("https://2001:db8::1:9000", True),
    ],
)
def test_endpoint_url_forms_are_accepted_or_rejected(url, rejected):
    """TC-UT-006: hostnames, IPv4 and bracketed IPv6 pass; an unbracketed IPv6 is rejected."""
    patterns = endpoint_patterns()
    assert len(patterns) == 2, patterns
    verdict = all((re.search(pattern, url) is not None) == wanted for pattern, wanted in patterns)
    assert verdict == rejected, f"{url}: rejected={verdict}"


def test_no_any_interface_fallback_when_the_admin_ipv4_is_on_no_interface(env_module, monkeypatch):
    """TC-UT-008: an IPv6 that exists on some interface is not accepted just because it exists."""
    monkeypatch.setenv("SYSTEM_ADMIN_NIC_IPV4", "10.0.0.5")
    monkeypatch.setattr(env_module, "_get_ipv6_with_iface", lambda: [("fd00::150", "ens35")])
    monkeypatch.setattr(env_module, "_get_ipv4_iface", lambda _addr: "ens34")
    assert not env_module._check_ipv6_on_nic("fd00::150")[
        "passed"
    ]  # pylint: disable=protected-access
    monkeypatch.setattr(env_module, "_get_ipv4_iface", lambda _addr: "ens35")
    assert env_module._check_ipv6_on_nic("fd00::150")["passed"]  # pylint: disable=protected-access


def test_an_ipv6_on_no_interface_fails_naming_the_available_addresses(env_module, monkeypatch):
    """TC-UT-008: an address that is on no NIC fails and lists what is available."""
    monkeypatch.setattr(env_module, "_get_ipv6_with_iface", lambda: [("fd00::151", "ens34")])
    result = env_module._check_ipv6_on_nic("fd00::150")  # pylint: disable=protected-access
    assert not result["passed"] and "fd00::151" in result["message"]


def test_every_documented_message_of_the_story_exists_in_the_role_variables():
    """TC-UT-001: the Podman, bracket, boot-endpoint and per-family messages are defined once."""
    minio = ds.role_vars("deploy_minio")
    runtime = ds.role_vars("validate_build_runtime")
    assert "omnia.sh -s" in minio["minio_podman_ipv6_missing_fail_msg"]
    assert "ipv6_enabled" in minio["minio_podman_ipv6_flag_only_fail_msg"]
    for key in (
        "minio_ipv4_unreachable_fail_msg",
        "minio_ipv6_unreachable_fail_msg",
        "minio_console_ipv4_unreachable_fail_msg",
        "minio_console_ipv6_unreachable_fail_msg",
    ):
        assert "{{ minio_port }}" in minio[key] or "{{ minio_console_port }}" in minio[key], key
    assert (
        "must be" in runtime["powerscale_unbracketed_ipv6_fail_msg"]
        and "brackets" in runtime["powerscale_unbracketed_ipv6_fail_msg"]
    )
    assert "reachable over IPv4" in runtime["boot_endpoint_ipv6_fail_msg"]
    assert isinstance(runtime["boot_endpoint_ignored_warn_msg"], list)


def test_a_missing_input_changes_no_state_before_the_check_fails():
    """TC-UT-001: a rejected endpoint leaves the output directory untouched."""
    with tempfile.TemporaryDirectory() as directory:
        probe = Path(directory) / "status.yml"
        task = {
            "name": "Run the S3 endpoint checks",
            "ansible.builtin.include_tasks": str(
                ds.ROLES / "validate_build_runtime" / "tasks" / "powerscale_check.yml"
            ),
        }
        write = {
            "name": "Would write the status",
            "ansible.builtin.copy": {"content": "x", "dest": str(probe)},
        }
        result = ds.run_tasks(
            [task, write],
            {
                **ds.role_vars("validate_build_runtime"),
                "s3_access_id": "a",
                "s3_secret_key": "b",
                "s3_configurations": {
                    "provider": "powerscale",
                    "endpoint_url": "https://fd00::200:9021",
                    "boot_endpoint_url": "",
                },
            },
        )
        assert result["rc"] != 0 and not probe.exists()
