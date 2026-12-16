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
import logging
import os
import re
import shutil
import subprocess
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


@pytest.mark.parametrize("address", [
    "fe80::1", "::1", "ff02::1", "::", "::ffff:10.0.0.1", "4000::1", "fec0::1", "fe00::1",
    "100::1", "8000::1", "e000::1", "64:ff9b::1"])
def test_rejected_ipv6_classes_are_named(env_module, address):
    """Every range outside global unicast and unique-local (2000::/3, fc00::/7) is rejected."""
    assert env_module._ipv6_class_error(address)  # pylint: disable=protected-access


@pytest.mark.parametrize("address", ["fd00::150", "2001:db8::1", "fc00::1", "2000::1", "3fff::1"])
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


def _role_vars(role):
    """Return the vars/main.yml mapping of an image_build_manager role."""
    path = SRC / "roles" / role / "vars" / "main.yml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _render_text(template, **context):
    """Render a Jinja message with the given facts."""
    # pylint: disable=import-outside-toplevel
    import jinja2

    env = jinja2.Environment(autoescape=False)  # nosec B701 - test-only text rendering
    return " ".join(env.from_string(template).render(**context).split())


def test_minio_ipv6_failure_names_address_and_port():
    """The IPv6 failure message names the bracketed address and the MinIO port."""
    message = _render_text(
        _role_vars("deploy_minio")["minio_ipv6_unreachable_fail_msg"],
        admin_nic_ip="10.0.0.5", admin_nic_ipv6="fd00::5", minio_port=9000,
        minio_health_ipv6={"status": -1})
    assert "http://[fd00::5]:9000" in message
    assert "systemctl restart minio" in message


def test_failure_and_warning_messages_live_in_role_vars():
    """Every fail and the boot-endpoint warning take their text from a *_msg variable."""
    for path in (MINIO_TASKS, REGISTRY_TASKS, POWERSCALE_TASKS):
        for task in yaml.safe_load(path.read_text(encoding="utf-8")):
            for block in [task, *task.get("block", [])]:
                fail = block.get("ansible.builtin.fail")
                if fail:
                    assert re.fullmatch(r"\{\{ \w+_msg \}\}", fail["msg"].strip()), block["name"]
    warn = next(task for task in yaml.safe_load(POWERSCALE_TASKS.read_text(encoding="utf-8"))
                if task.get("name") == "Warn that boot_endpoint_url is ignored")
    assert warn["ansible.builtin.debug"]["msg"] == "{{ boot_endpoint_ignored_warn_msg }}"
    warning = _role_vars("validate_build_runtime")["boot_endpoint_ignored_warn_msg"]
    assert "ignored" in " ".join(warning)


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
    message = _render_text(
        _role_vars("deploy_registry")["registry_ipv6_unreachable_fail_msg"],
        admin_nic_ip="10.0.0.5", admin_nic_ipv6="fd00::5", registry_port=5000,
        registry_health_ipv6={"status": -1})
    assert "http://[fd00::5]:5000" in message


def test_boot_endpoint_schema_rejects_ipv6_literals():
    """The schema pattern accepts hostnames and IPv4 literals, never IPv6 literals."""
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    s3_properties = schema["properties"]["s3_configurations"]["properties"]
    pattern = s3_properties["boot_endpoint_url"]["pattern"]
    for value in ("", "http://10.0.0.5:9000", "https://s3.site.example", "http://oim.lab:9000"):
        assert re.match(pattern, value), value
    for value in ("https://[fd00::200]:9021", "http://fd00::200:9000"):
        assert not re.match(pattern, value), value


@pytest.fixture(name="schema_errors")
def _schema_errors():
    """Return a function that runs the real schema engine on a boot_endpoint_url value."""
    # pylint: disable=import-outside-toplevel
    from ansible import module_utils
    extra = str(SRC / "plugins" / "module_utils")
    if extra not in module_utils.__path__:
        module_utils.__path__.append(extra)
    spec = importlib.util.spec_from_file_location(
        "validation_engine_ut", SRC / "plugins" / "module_utils" / "input_validation" / "core"
        / "validation_engine.py")
    engine = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))

    def run(value):
        errors = []
        document = {"s3_configurations": {"provider": "powerscale",
                                          "endpoint_url": "https://s3.site.example",
                                          "boot_endpoint_url": value}}
        engine.schema(document, schema, "image_build_config.yml", errors, logging.getLogger("ut"))
        return [error for error in errors if "boot_endpoint_url" in error]

    return run


@pytest.mark.parametrize("value", ["https://[fd00::200]:9021", "https://fd00::200:9021",
                                   "http://[2001:db8::1]:9000"])
def test_ipv6_boot_endpoint_is_rejected_saying_it_must_be_reachable_over_ipv4(
        schema_errors, value):
    """An IPv6 literal boot endpoint fails naming the field, the value and the IPv4 rule."""
    errors = schema_errors(value)
    assert len(errors) == 1, errors
    assert errors[0].startswith("image_build_config.yml.s3_configurations.boot_endpoint_url: ")
    assert f"'{value}' is an IPv6 literal" in errors[0]
    assert "must be reachable over IPv4" in errors[0]
    assert "initrd network is IPv4-only" in errors[0]
    assert "does not match" not in errors[0]


@pytest.mark.parametrize("value", ["ftp://s3.site.example", "s3.site.example:9021", "http://"])
def test_other_malformed_boot_endpoint_gets_the_accepted_form(schema_errors, value):
    """A malformed value that is not an IPv6 literal gets the accepted form, not a regex."""
    errors = schema_errors(value)
    assert len(errors) == 1, errors
    assert f"'{value}' is not valid" in errors[0]
    assert "https://172.16.107.200:9021" in errors[0]
    assert "IPv6 literal" not in errors[0]


@pytest.mark.parametrize("value", ["", "https://172.16.107.200:9021", "https://s3.site.example",
                                   "http://oim.lab:9000"])
def test_valid_boot_endpoints_pass_the_schema(schema_errors, value):
    """Empty, IPv4 and hostname boot endpoints produce no boot_endpoint_url error."""
    assert schema_errors(value) == []


def test_boot_endpoint_validation_covers_bracketed_and_unbracketed_ipv6():
    """The runtime check rejects both IPv6 forms in boot_endpoint_url."""
    text = POWERSCALE_TASKS.read_text(encoding="utf-8")
    assert "regex_search('://\\[')" in text
    assert "[0-9a-fA-F]*:[0-9a-fA-F]*:" in text


def test_readme_does_not_describe_a_proxy():
    """The IPv6 variable is documented without a socat proxy (Req-SEC-I-4)."""
    assert "socat" not in README.read_text(encoding="utf-8")


def _when_items(path):
    """Yield every `when` condition string in a task file."""
    for task in yaml.safe_load(path.read_text(encoding="utf-8")):
        conditions = task.get("when", [])
        for condition in [conditions] if isinstance(conditions, str) else conditions:
            yield str(condition)


def test_regex_search_conditions_are_explicit_booleans():
    """regex_search returns a string or None, so every condition compares it (ansible-core 2.21)."""
    for condition in _when_items(POWERSCALE_TASKS):
        for fragment in re.findall(r"regex_search\([^)]*\)[^()]*", condition):
            assert " is none" in fragment or " is not none" in fragment, condition


def test_schema_does_not_add_a_bucket_property():
    """Bucket names stay fixed constants; the schema must not offer a custom bucket."""
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert "bucket" not in schema["properties"]["s3_configurations"]["properties"]


def test_minio_console_is_probed_separately_for_each_family():
    """The console port is validated apart from the data port (ER-IMG-001 FR-1.1)."""
    tasks = yaml.safe_load(MINIO_TASKS.read_text(encoding="utf-8"))
    names = _block_task_names(tasks, "Deploy MinIO S3 storage backend")
    for expected in ("Wait for MinIO console over IPv4", "Wait for MinIO console over IPv6",
                     "Fail if the MinIO console is not reachable over IPv6"):
        assert expected in names
    assert "{{ minio_console_port }}" in MINIO_TASKS.read_text(encoding="utf-8")


def _boot_endpoint_expression():
    """Return the s3_boot_endpoint_url template from load_repo_status.yml."""
    path = SRC / "roles" / "image_build_setup" / "tasks" / "load_repo_status.yml"
    for task in yaml.safe_load(path.read_text(encoding="utf-8")):
        facts = task.get("ansible.builtin.set_fact") or {}
        if "s3_boot_endpoint_url" in facts:
            return facts["s3_boot_endpoint_url"]
    raise AssertionError("s3_boot_endpoint_url not found")


def _render(expression, **context):
    """Render an Ansible-style expression with a minimal regex_search filter."""
    # pylint: disable=import-outside-toplevel
    import jinja2

    env = jinja2.Environment(autoescape=False)  # nosec B701 - test-only text rendering
    env.filters["regex_search"] = lambda value, pattern: (
        match.group(0) if (match := re.search(pattern, value)) else None)
    return env.from_string(expression).render(**context).strip()


@pytest.mark.parametrize("s3, expected", [
    ({"provider": "minio", "endpoint_url": ""}, ""),
    ({"provider": "minio", "endpoint_url": "", "boot_endpoint_url": "http://10.0.0.5:9000"}, ""),
    ({"provider": "powerscale", "endpoint_url": "https://ps.lab:9021"}, ""),
    ({"provider": "powerscale", "endpoint_url": "https://10.0.0.200:9021",
      "boot_endpoint_url": "https://10.0.0.201:9021"}, ""),
    ({"provider": "powerscale", "endpoint_url": "https://[fd00::200]:9021"}, ""),
    ({"provider": "powerscale", "endpoint_url": "https://[fd00::200]:9021",
      "boot_endpoint_url": "https://10.0.0.200:9021"}, "https://10.0.0.200:9021"),
])
def test_boot_endpoint_is_derived_per_provider(s3, expected):
    """Only an external S3 with an IPv6-literal endpoint_url carries a boot endpoint."""
    result = _render(_boot_endpoint_expression(), s3_configurations=s3, admin_nic_ip="10.0.0.5")
    assert result == expected


def test_boot_endpoint_is_empty_for_local_minio():
    """Local MinIO does not write boot_endpoint_url (ER-IMG-001 FR-3.1)."""
    result = _render(_boot_endpoint_expression(),
                     s3_configurations={"provider": "minio", "endpoint_url": ""},
                     admin_nic_ip="10.0.0.5")
    assert result == ""


def test_build_status_template_uses_the_derived_value_without_an_ipv4_default():
    """The template writes the derived boot endpoint and never falls back to the admin IPv4."""
    path = SRC / "roles" / "build_os_images" / "templates" / "build_status.yml.j2"
    text = path.read_text(encoding="utf-8")
    assert 'boot_endpoint_url: "{{ s3_boot_endpoint_url }}"' in text
    line = next(entry for entry in text.splitlines() if "boot_endpoint_url" in entry)
    assert "admin_nic_ip" not in line


def test_ignored_boot_endpoint_warns_and_pauses_ten_seconds():
    """A boot endpoint that will be ignored prints a warning and pauses 10 seconds."""
    tasks = yaml.safe_load(POWERSCALE_TASKS.read_text(encoding="utf-8"))
    by_name = {task.get("name"): task for task in tasks}
    warn = by_name["Warn that boot_endpoint_url is ignored"]
    pause = by_name["Pause so the operator can read the warning"]
    assert pause["ansible.builtin.pause"]["seconds"] == 10
    assert warn["when"] == pause["when"]
    assert warn["ansible.builtin.debug"]["msg"] == "{{ boot_endpoint_ignored_warn_msg }}"


def test_precheck_also_validates_the_oim_hostname():
    """The standalone precheck enables the OIM hostname check as well as setup."""
    path = SRC / "roles" / "precheck_environment" / "tasks" / "main.yml"
    tasks = yaml.safe_load(path.read_text(encoding="utf-8"))
    check = next(task for task in tasks if task.get("name") == "Cross-validate system environment")
    assert check["validate_system_environment"]["validate_oim_hostname"] is True


PODMAN_STATES = {
    "no-subnet-no-flag": ({"ipv6_enabled": False, "subnets": [{"subnet": "10.88.0.0/16"}]},
                          "does not have an IPv6 subnet"),
    "flag-only": ({"ipv6_enabled": True, "subnets": [{"subnet": "10.88.0.0/16"}]},
                  "ipv6_enabled set but no IPv6 subnet"),
    "subnet-present": ({"ipv6_enabled": True, "subnets": [{"subnet": "10.88.0.0/16"},
                                                          {"subnet": "fd00:88::/64"}]}, None),
    "subnet-without-flag": ({"ipv6_enabled": False, "subnets": [{"subnet": "10.88.0.0/16"},
                                                                {"subnet": "fd00:99::/64"}]}, None),
}
PODMAN_PRECHECKS = {
    "deploy_minio": (MINIO_TASKS, {"admin_nic_ipv6": "fd00::150",
                                   "s3_configurations": {"provider": "minio"}}),
    "deploy_registry": (REGISTRY_TASKS, {"admin_nic_ipv6": "fd00::150"}),
}


def _run_podman_precheck(tmp_path, role, network):
    """Run the real Podman IPv6 precheck block against a stubbed podman network."""
    tasks_file, extra_vars = PODMAN_PRECHECKS[role]
    tasks = yaml.safe_load(tasks_file.read_text(encoding="utf-8"))
    block = next(task for task in tasks
                 if task.get("name") == "Validate Podman default network has IPv6 subnet")
    stub = tmp_path / "podman"
    stub.write_text('#!/bin/sh\ncat "$PODMAN_STUB_JSON"\n', encoding="utf-8")
    stub.chmod(0o755)
    (tmp_path / "network.json").write_text(json.dumps([network]), encoding="utf-8")
    (tmp_path / "extra.json").write_text(json.dumps(extra_vars), encoding="utf-8")
    play = [{"hosts": "localhost", "gather_facts": False,
             "vars_files": [str(SRC / "roles" / role / "vars" / "main.yml")], "tasks": [block]}]
    (tmp_path / "play.yml").write_text(yaml.safe_dump(play), encoding="utf-8")
    env = dict(os.environ, PATH=f"{tmp_path}:{os.environ['PATH']}",
               PODMAN_STUB_JSON=str(tmp_path / "network.json"), ANSIBLE_STDOUT_CALLBACK="json",
               ANSIBLE_LOCALHOST_WARNING="False", ANSIBLE_NOCOLOR="1")
    result = subprocess.run(
        [shutil.which("ansible-playbook"), "-i", "localhost,", "-c", "local",
         "-e", f"@{tmp_path / 'extra.json'}", str(tmp_path / "play.yml")],
        capture_output=True, text=True, check=False, cwd=tmp_path, env=env)
    outcome = next(entry["hosts"]["localhost"]
                   for play_result in json.loads(result.stdout)["plays"]
                   for entry in play_result["tasks"]
                   if entry["task"]["name"] == "Fail if Podman network lacks IPv6 subnet")
    return outcome.get("failed", False), " ".join(outcome.get("msg", "").split())


@pytest.mark.skipif(shutil.which("ansible-playbook") is None, reason="ansible-playbook required")
@pytest.mark.parametrize("role", sorted(PODMAN_PRECHECKS))
@pytest.mark.parametrize("state", sorted(PODMAN_STATES))
def test_podman_ipv6_precheck_distinguishes_a_flag_only_network(tmp_path, role, state):
    """A missing subnet fails; a flag-only network is told to repair the network first."""
    network, expected = PODMAN_STATES[state]
    failed, message = _run_podman_precheck(tmp_path, role, network)
    if expected is None:
        assert not failed
        return
    assert failed
    assert expected in message
    if state == "flag-only":
        assert "podman.json" in message and "Repair the network first" in message
        assert "remove the flag-only IPv6 configuration" in message
