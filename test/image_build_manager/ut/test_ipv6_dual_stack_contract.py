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

"""Dual-stack MinIO, registry and endpoint contracts (ER-IMG-001 FR-1.1, FR-1.2, FR-3.1)."""

import importlib.util
import json
import re
from pathlib import Path

import pytest
import yaml

SRC = Path(__file__).resolve().parents[3] / "src" / "image_build_manager"
MODULE_PATH = SRC / "plugins" / "modules" / "validate_system_environment.py"
MINIO_TASKS = SRC / "roles" / "deploy_minio" / "tasks" / "main.yml"
REGISTRY_TASKS = SRC / "roles" / "deploy_registry" / "tasks" / "main.yml"
POWERSCALE_TASKS = SRC / "roles" / "validate_build_runtime" / "tasks" / "powerscale_check.yml"
SCHEMA = (
    SRC / "plugins" / "module_utils" / "input_validation" / "schema" / "image_build_config.json"
)
README = SRC / "README.md"


@pytest.fixture(name="env_module")
def _env_module():
    """Load validate_system_environment without installing the collection."""
    spec = importlib.util.spec_from_file_location("validate_system_environment_ut", MODULE_PATH)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def _block_task_names(tasks, block_name):
    """Return the task names directly inside the named top-level block."""
    block = next(task for task in tasks if task.get("name") == block_name)
    return [task.get("name") for task in block["block"]]


@pytest.mark.parametrize("address", ["fe80::1", "::1", "ff02::1", "::", "::ffff:10.0.0.1"])
def test_rejected_ipv6_classes_are_named(env_module, address):
    """Link-local, loopback, multicast, unspecified and IPv4-mapped values are rejected."""
    assert env_module._ipv6_class_error(address)  # pylint: disable=protected-access


@pytest.mark.parametrize("address", ["fd00::150", "2001:db8::1"])
def test_unique_local_and_global_unicast_are_accepted(env_module, address):
    """Unique-local and global unicast addresses pass the class check."""
    assert env_module._ipv6_class_error(address) == ""  # pylint: disable=protected-access


def test_ipv6_check_reports_class_before_interface(env_module, monkeypatch):
    """A loopback value fails on its class, not on the interface lookup."""
    monkeypatch.setattr(env_module, "_get_ipv6_with_iface", lambda: [("::1", "lo")])
    result = env_module._check_ipv6_on_nic("::1")  # pylint: disable=protected-access
    assert not result["passed"]
    assert "Accepted classes" in result["message"]


def test_ipv6_must_be_on_the_admin_interface(env_module, monkeypatch):
    """An address on another interface than the admin IPv4 fails."""
    monkeypatch.setenv("SYSTEM_ADMIN_NIC_IPV4", "10.0.0.5")
    monkeypatch.setattr(env_module, "_get_ipv6_with_iface", lambda: [("fd00::150", "ens35")])
    monkeypatch.setattr(env_module, "_get_ipv4_iface", lambda _addr: "ens34")
    result = env_module._check_ipv6_on_nic("fd00::150")  # pylint: disable=protected-access
    assert not result["passed"]
    assert "same admin NIC" in result["message"]


def test_missing_oim_hostname_fails_naming_the_inputs(env_module, monkeypatch):
    """No hostname input fails and never falls back to the IPv4 address."""
    for name in ("SYSTEM_OIM_HOSTNAME", "SYSTEM_HOSTNAME", "SYSTEM_DOMAIN_NAME"):
        monkeypatch.delenv(name, raising=False)
    result = env_module._check_oim_hostname()  # pylint: disable=protected-access
    assert not result["passed"]
    assert "SYSTEM_HOSTNAME" in result["message"]


def test_hostname_must_resolve_to_declared_addresses(env_module, monkeypatch):
    """A hostname resolving elsewhere fails naming resolved and expected addresses."""
    monkeypatch.setenv("SYSTEM_OIM_HOSTNAME", "oim.lab.test")
    monkeypatch.setenv("SYSTEM_ADMIN_NIC_IPV4", "10.0.0.5")
    monkeypatch.setenv("SYSTEM_ADMIN_NIC_IPV6", "fd00::5")
    monkeypatch.setattr(env_module, "_resolve_addresses", lambda _host: {"10.0.0.9"})
    result = env_module._check_oim_hostname()  # pylint: disable=protected-access
    assert not result["passed"]
    assert "10.0.0.9" in result["message"]
    assert "fd00::5" in result["message"]


def test_hostname_resolving_to_both_families_passes(env_module, monkeypatch):
    """A hostname resolving to IPv4 and IPv6 passes in dual-stack mode."""
    monkeypatch.setenv("SYSTEM_HOSTNAME", "oim")
    monkeypatch.setenv("SYSTEM_DOMAIN_NAME", "lab.test")
    monkeypatch.delenv("SYSTEM_OIM_HOSTNAME", raising=False)
    monkeypatch.setenv("SYSTEM_ADMIN_NIC_IPV4", "10.0.0.5")
    monkeypatch.setenv("SYSTEM_ADMIN_NIC_IPV6", "fd00::5")
    monkeypatch.setattr(env_module, "_resolve_addresses", lambda _host: {"10.0.0.5", "fd00::5"})
    assert env_module._check_oim_hostname()["passed"]  # pylint: disable=protected-access


def test_minio_probes_run_even_when_minio_is_already_active():
    """The per-family health probes are outside the skip-when-active block."""
    tasks = yaml.safe_load(MINIO_TASKS.read_text(encoding="utf-8"))
    names = _block_task_names(tasks, "Deploy MinIO S3 storage backend")
    for expected in ("Wait for MinIO health endpoint over IPv4",
                     "Wait for MinIO health endpoint over IPv6",
                     "Fail if MinIO is not reachable over IPv6"):
        assert expected in names


def test_minio_ipv6_failure_names_address_and_port():
    """The IPv6 failure message names the bracketed address and the MinIO port."""
    text = MINIO_TASKS.read_text(encoding="utf-8")
    assert "http://[{{ admin_nic_ipv6 }}]:{{ minio_port }} is not" in text
    assert "systemctl restart minio" in text


def test_podman_ipv6_precheck_skips_external_s3():
    """PowerScale deployments do not need the container IPv6 network."""
    tasks = yaml.safe_load(MINIO_TASKS.read_text(encoding="utf-8"))
    precheck = next(task for task in tasks
                    if task.get("name") == "Validate Podman default network has IPv6 subnet")
    assert any("powerscale" in condition for condition in precheck["when"])


def test_registry_checks_each_family_and_the_container_network():
    """The registry probes IPv4 and IPv6 separately and checks the Podman network."""
    tasks = yaml.safe_load(REGISTRY_TASKS.read_text(encoding="utf-8"))
    names = [task.get("name") for task in tasks]
    for expected in ("Validate Podman default network has IPv6 subnet",
                     "Wait for registry endpoint over IPv4",
                     "Wait for registry endpoint over IPv6",
                     "Fail if the registry is not reachable over IPv6"):
        assert expected in names
    assert "http://[{{ admin_nic_ipv6 }}]:{{ registry_port }}" in REGISTRY_TASKS.read_text(
        encoding="utf-8")


def test_boot_endpoint_schema_rejects_ipv6_literals():
    """The schema pattern accepts hostnames and IPv4 literals, never IPv6 literals."""
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    s3_properties = schema["properties"]["s3_configurations"]["properties"]
    pattern = s3_properties["boot_endpoint_url"]["pattern"]
    for value in ("", "http://10.0.0.5:9000", "https://s3.site.example", "http://oim.lab:9000"):
        assert re.match(pattern, value), value
    for value in ("https://[fd00::200]:9021", "http://fd00::200:9000"):
        assert not re.match(pattern, value), value


def test_boot_endpoint_validation_covers_bracketed_and_unbracketed_ipv6():
    """The runtime check rejects both IPv6 forms in boot_endpoint_url."""
    text = POWERSCALE_TASKS.read_text(encoding="utf-8")
    assert "regex_search('://\\[')" in text
    assert "[0-9a-fA-F]*:[0-9a-fA-F]*:" in text


def test_readme_does_not_describe_a_proxy():
    """The IPv6 variable is documented without a socat proxy (Req-SEC-I-4)."""
    assert "socat" not in README.read_text(encoding="utf-8")
