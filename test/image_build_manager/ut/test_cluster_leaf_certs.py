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

"""Image Build Manager HTTPS: leaf certificates, trust, and stale-anchor cleanup.

The real roles run under ansible-playbook in a temporary OMNIA_DATA_PATH with a
fake update-ca-trust. Addresses are generated per run; nothing is hardcoded.
"""

from __future__ import annotations

import ipaddress
import os
import random
import re
import shutil
import stat
import subprocess
from pathlib import Path

import jinja2
import pytest
import yaml

pytestmark = pytest.mark.unit

_REPO = Path(__file__).resolve().parents[3]
_IBM_ROLES = _REPO / "src" / "image_build_manager" / "roles"

_TOOLS = bool(shutil.which("ansible-playbook") and shutil.which("openssl"))


needs_pki = pytest.mark.skipif(not _TOOLS, reason="ansible-playbook and openssl required")


def _random_ip():
    return str(ipaddress.IPv4Address(
        int(ipaddress.IPv4Address("10.0.0.0")) + random.randint(1, 2**24 - 2)))


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _openssl(*args):
    return subprocess.run(["openssl", *args], check=False, capture_output=True, text=True)


class _Pki:
    """Temporary PKI: main-domain root CA plus the IBM leaf role."""

    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.data = tmp_path / "data"
        self.anchor = tmp_path / "anchor.crt"
        fake_bin = tmp_path / "bin"
        fake_bin.mkdir()
        fake = fake_bin / "update-ca-trust"
        fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake.chmod(0o755)
        self.env = dict(os.environ, OMNIA_DATA_PATH=str(self.data),
                        ANSIBLE_LOG_PATH=str(tmp_path / "ansible.log"),
                        PATH=f"{fake_bin}:{os.environ['PATH']}")
        self.ip = _random_ip()
        self.host = f"node{random.randint(100, 999)}"
        self.domain = f"c{random.randint(100, 999)}.test"
        self.root = self.data / "pki" / "ca" / "cluster-root-ca.crt"
        (tmp_path / "leaf.yml").write_text(
            "- hosts: localhost\n  connection: local\n  gather_facts: false\n"
            "  roles:\n    - cluster_leaf_certs\n", encoding="utf-8")

    def make_root(self):
        ca_dir = self.root.parent
        ca_dir.mkdir(parents=True, exist_ok=True)
        key = ca_dir / "cluster-root-ca.key"
        result = _openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "30",
                          "-subj", "/CN=Test Cluster Root CA", "-keyout", str(key),
                          "-out", str(self.root), "-addext", "basicConstraints=critical,CA:TRUE",
                          "-addext", "keyUsage=critical,keyCertSign,cRLSign")
        assert result.returncode == 0, result.stderr
        key.chmod(0o600)
        shutil.copy(self.root, self.anchor)

    def run_leaves(self, *extra):
        return subprocess.run(
            ["ansible-playbook", str(self.tmp / "leaf.yml"),
             "-e", f"cluster_ca_trust_anchor={self.anchor}",
             "-e", f"ca_host_name={self.host}", "-e", f"ca_domain_name={self.domain}",
             "-e", f"ca_admin_nic_ip={self.ip}", *extra],
            cwd=self.tmp, check=False, capture_output=True, text=True, timeout=300,
            env=dict(self.env, ANSIBLE_ROLES_PATH=str(_IBM_ROLES)))

    def leaf(self, name):
        return self.data / "pki" / name / f"{name}.crt"

    def serial(self, name):
        return _openssl("x509", "-in", str(self.leaf(name)), "-noout", "-serial").stdout.strip()

    def verifies(self, name):
        return _openssl("verify", "-CAfile", str(self.root), "-purpose", "sslserver",
                        str(self.leaf(name))).returncode == 0


@pytest.fixture(name="pki")
def pki_fixture(tmp_path):
    return _Pki(tmp_path)


@needs_pki
def test_leaf_role_requires_the_main_domain_root_ca(pki):
    """IMGBM_UT_258: Without the root CA the role fails and names ./omnia.sh --setup-pki."""
    result = pki.run_leaves()
    assert result.returncode != 0
    assert "--setup-pki" in result.stdout
    assert not (pki.data / "pki" / "ca").exists()


@needs_pki
def test_leaf_role_issues_verified_leaves_and_never_creates_a_root(pki):
    """IMGBM_UT_259: MinIO and registry leaves verify against the root with the expected SANs."""
    pki.make_root()
    root_before = pki.root.read_bytes()
    result = pki.run_leaves()
    assert result.returncode == 0, result.stdout[-2000:]
    assert pki.root.read_bytes() == root_before
    for name in ("minio", "registry"):
        assert pki.verifies(name)
        text = _openssl("x509", "-in", str(pki.leaf(name)), "-noout", "-text").stdout
        assert "CA:FALSE" in text
        assert f"IP Address:{pki.ip}" in text
        assert f"DNS:{pki.host}.{pki.domain}" in text
        key = pki.data / "pki" / name / f"{name}.key"
        assert stat.S_IMODE(key.stat().st_mode) == 0o600
        assert (pki.data / "pki" / name / f"{name}-fullchain.crt").read_text().count("BEGIN CERT") == 2


@needs_pki
def test_leaf_role_is_idempotent(pki):
    """IMGBM_UT_260: A second run reports no changes and keeps the same leaf."""
    pki.make_root()
    assert pki.run_leaves().returncode == 0
    serial = pki.serial("minio")
    again = pki.run_leaves()
    assert again.returncode == 0
    assert re.search(r"changed=0\b", again.stdout)
    assert pki.serial("minio") == serial


@needs_pki
def test_leaf_role_reissues_after_root_replacement(pki):
    """IMGBM_UT_261: A new root CA invalidates the old leaves and they are reissued."""
    pki.make_root()
    assert pki.run_leaves().returncode == 0
    old_serial = pki.serial("registry")
    shutil.rmtree(pki.data / "pki")
    pki.make_root()
    assert pki.run_leaves().returncode == 0
    assert pki.verifies("registry")
    assert pki.serial("registry") != old_serial


@needs_pki
def test_leaf_role_reissues_when_sans_change(pki):
    """IMGBM_UT_262: A changed admin address reissues the leaf with the new SAN."""
    pki.make_root()
    assert pki.run_leaves().returncode == 0
    old_ip = pki.ip
    pki.ip = _random_ip()
    while pki.ip == old_ip:
        pki.ip = _random_ip()
    assert pki.run_leaves().returncode == 0
    text = _openssl("x509", "-in", str(pki.leaf("minio")), "-noout", "-text").stdout
    assert f"IP Address:{pki.ip}" in text
    assert f"IP Address:{old_ip}" not in text


@needs_pki
def test_leaf_role_reissues_when_key_does_not_match(pki):
    """IMGBM_UT_263: A leaf that no longer matches its private key is reissued."""
    pki.make_root()
    assert pki.run_leaves().returncode == 0
    key = pki.data / "pki" / "minio" / "minio.key"
    old_serial = pki.serial("minio")
    other = _openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048")
    key.write_text(other.stdout, encoding="utf-8")
    key.chmod(0o600)
    assert pki.run_leaves().returncode == 0
    pub_cert = _openssl("x509", "-in", str(pki.leaf("minio")), "-noout", "-pubkey").stdout
    pub_key = _openssl("pkey", "-in", str(key), "-pubout").stdout
    assert pub_cert == pub_key
    assert pki.serial("minio") != old_serial


@needs_pki
def test_leaf_role_reissues_an_expiring_leaf(pki):
    """IMGBM_UT_264: A leaf inside the renewal window is reissued."""
    pki.make_root()
    assert pki.run_leaves().returncode == 0
    old_serial = pki.serial("minio")
    window = 10 * 365 * 86400
    assert pki.run_leaves("-e", f"cluster_leaf_renew_before_seconds={window}").returncode == 0
    assert pki.serial("minio") != old_serial


def test_leaf_role_issues_only_this_domains_services_and_no_root():
    """IMGBM_UT_265: The role lists minio and registry only and has no root-generation task."""
    role_vars = _load(_IBM_ROLES / "cluster_leaf_certs" / "vars" / "main.yml")
    assert [svc["name"] for svc in role_vars["cluster_leaf_services"]] == ["minio", "registry"]
    text = "".join(path.read_text(encoding="utf-8")
                   for path in (_IBM_ROLES / "cluster_leaf_certs").rglob("*.yml"))
    assert "selfsigned" not in text and "openssl_privatekey" not in text


def test_cleanup_removes_domain_leaves_but_never_the_root_ca():
    """IMGBM_UT_266: IBM cleanup lists its own PKI directories and excludes the root CA."""
    role_vars = _load(_IBM_ROLES / "cleanup_build_artifacts" / "vars" / "main.yml")
    dirs = role_vars["domain_pki_cleanup_directories"]
    joined = " ".join(dirs)
    assert "/minio" in joined and "/registry" in joined
    assert all(not d.rstrip("/").endswith(("/pki", "/ca")) for d in dirs)
    tasks = _load(_IBM_ROLES / "cleanup_build_artifacts" / "tasks" / "cleanup_domain_data.yml")
    assert any(t.get("loop") == "{{ domain_pki_cleanup_directories }}" for t in tasks)


def _restart_state(role, task_name, context):
    tasks = _load(_IBM_ROLES / role / "tasks" / "main.yml")
    task = next(item for item in _walk(tasks) if item.get("name") == task_name)
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    env.filters["ternary"] = lambda value, yes, no: yes if value else no
    return env.from_string(task["ansible.builtin.systemd_service"]["state"]).render(**context).strip()


def _walk(tasks):
    for task in tasks:
        yield task
        yield from _walk(task.get("block", []))


@pytest.mark.parametrize("role,task_name,base,cert_vars", [
    ("deploy_minio", "Reconcile MinIO service with the configured image",
     {"minio_quadlet": {"changed": False}, "minio_image_pull": {"changed": False}},
     ("_minio_pubcrt", "_minio_privkey")),
    ("deploy_registry", "Reconcile registry service with the configured image",
     {"registry_quadlet": {"changed": False}, "registry_image_pull": {"changed": False}},
     ("_registry_cert", "_registry_key")),
])
def test_services_restart_after_certificate_rotation(role, task_name, base, cert_vars):
    """IMGBM_UT_267: MinIO and the registry restart when their certificate or key changes."""
    assert _restart_state(role, task_name, base) == "started"
    for var in cert_vars:
        assert _restart_state(role, task_name, {**base, var: {"changed": True}}) == "restarted"
        assert _restart_state(role, task_name, {**base, var: {"changed": False}}) == "started"


def test_health_checks_use_verified_https():
    """IMGBM_UT_268: MinIO and registry health checks verify TLS against the cluster root."""
    for role, scheme_var in (("deploy_minio", "minio_scheme"), ("deploy_registry", "registry_scheme")):
        tasks = list(_walk(_load(_IBM_ROLES / role / "tasks" / "main.yml")))
        health = next(t for t in tasks if "ansible.builtin.uri" in t
                      and "health" in str(t["ansible.builtin.uri"].get("url", "")) or
                      "ansible.builtin.uri" in t and "/v2/" in str(t["ansible.builtin.uri"].get("url", "")))
        uri = health["ansible.builtin.uri"]
        assert scheme_var in uri["url"]
        assert uri["validate_certs"] is True
        assert "cluster_ca_cert" in uri["ca_path"]
        assert _load(_IBM_ROLES / role / "vars" / "main.yml")[scheme_var] == "https"


def test_build_trust_failures_are_not_suppressed():
    """IMGBM_UT_269: The base image script fails on trust or initramfs errors and checks the CA."""
    text = (_IBM_ROLES / "build_os_images" / "templates" / "images"
            / "thrillhouse-base-config.yaml.j2").read_text(encoding="utf-8")
    match = re.search(r"- script: \|\n(.*?)\n\{% for cmd", text, re.S)
    script = match.group(1)
    assert "|| true" not in script
    assert "dracut --force --regenerate-all" in script
    assert "lsinitrd" in script
    env = jinja2.Environment()
    env.filters["bool"] = bool
    for powerscale in (False, True):
        rendered = env.from_string(script).render(
            image_ca_anchor_dest="/anchor.crt", image_powerscale_ca=powerscale,
            image_powerscale_anchor_dest="/powerscale-anchor.crt")
        assert ("/powerscale-anchor.crt" in rendered) is powerscale
        body = "\n".join(line[10:] if line.startswith(" " * 10) else line
                         for line in rendered.splitlines())
        check = subprocess.run(["bash", "-n"], input=body, check=False, capture_output=True, text=True)
        assert check.returncode == 0, check.stderr


_FAKE_REGCTL = """#!/bin/sh
# Minimal regctl: keeps one JSON entry per registry in $FAKE_REGCTL_DIR.
dir="${FAKE_REGCTL_DIR:?}"
case "$1 $2" in
  "registry set")
    shift 2; tls=disabled
    [ "$1" = "--tls" ] && { tls="$2"; shift 2; }
    printf '{"tls": "%s", "hostname": "%s"}\n' "$tls" "$1" > "$dir/$1.json"
    printf '%s %s\n' "$tls" "$1" >> "$dir/calls.log" ;;
  "registry config")
    [ -f "$dir/$3.json" ] && cat "$dir/$3.json" || echo "No configuration found" >&2 ;;
  *) exit 2 ;;
esac
"""


def _regctl_reconcile_tasks():
    tasks = _load(_IBM_ROLES / "deploy_registry" / "tasks" / "main.yml")
    names = [t.get("name") for t in tasks]
    return tasks[names.index("Install regctl"):]


def _run_regctl_tasks(tmp_path, regctl, store, registry):
    sha = subprocess.run(["sha256sum", str(regctl)], check=True, capture_output=True,
                         text=True).stdout.split()[0]
    play = [{"hosts": "localhost", "connection": "local", "gather_facts": False,
             "vars": {"regctl_dest": str(regctl), "regctl_sha256": sha, "regctl_url": "unused",
                      "regctl_local_registry": registry, "file_perm_rwx": "0755",
                      "download_retries": 1, "download_delay": 0},
             "environment": {"FAKE_REGCTL_DIR": str(store)},
             "tasks": [{"ansible.builtin.stat": {"path": str(regctl), "get_checksum": True,
                                                 "checksum_algorithm": "sha256"},
                        "register": "_regctl_stat"}] + _regctl_reconcile_tasks()}]
    playbook = tmp_path / "regctl.yml"
    playbook.write_text(yaml.safe_dump(play), encoding="utf-8")
    return subprocess.run(["ansible-playbook", str(playbook)], check=False, capture_output=True,
                          text=True, timeout=120,
                          env=dict(os.environ, ANSIBLE_LOG_PATH=str(tmp_path / "a.log")))


@pytest.mark.skipif(not shutil.which("ansible-playbook"), reason="ansible-playbook required")
def test_existing_regctl_with_tls_disabled_is_upgraded_to_tls_enabled(tmp_path):
    """IMGBM_UT_270: An existing regctl binary with the old TLS-disabled entry is reconciled."""
    regctl = tmp_path / "regctl"
    regctl.write_text(_FAKE_REGCTL, encoding="utf-8")
    regctl.chmod(0o755)
    store = tmp_path / "store"
    store.mkdir()
    registry = f"{_random_ip()}:5000"
    (store / f"{registry}.json").write_text(
        f'{{"tls": "disabled", "hostname": "{registry}"}}\n', encoding="utf-8")
    result = _run_regctl_tasks(tmp_path, regctl, store, registry)
    assert result.returncode == 0, result.stdout[-1500:]
    assert yaml.safe_load((store / f"{registry}.json").read_text())["tls"] == "enabled"
    again = _run_regctl_tasks(tmp_path, regctl, store, registry)
    assert again.returncode == 0 and re.search(r"changed=0\b", again.stdout)
    assert (store / "calls.log").read_text().splitlines() == [f"enabled {registry}"]


def _configure_registry_tasks():
    tasks = _load(_IBM_ROLES / "build_os_images" / "tasks" / "configure_registry.yml")
    names = [t.get("name") for t in tasks]
    return tasks[names.index("Read the regctl entry of registry_host"):
                 names.index("Ensure regctl TLS enabled (verified) for registry_host") + 1]


def _run_configure_registry(tmp_path, regctl, store, host):
    play = [{"hosts": "localhost", "connection": "local", "gather_facts": False,
             "vars": {"regctl_binary": str(regctl), "registry_host": host},
             "environment": {"FAKE_REGCTL_DIR": str(store)},
             "tasks": _configure_registry_tasks()}]
    playbook = tmp_path / "cfgreg.yml"
    playbook.write_text(yaml.safe_dump(play), encoding="utf-8")
    return subprocess.run(["ansible-playbook", str(playbook)], check=False, capture_output=True,
                          text=True, timeout=120,
                          env=dict(os.environ, ANSIBLE_LOG_PATH=str(tmp_path / "a.log")))


@pytest.mark.skipif(not shutil.which("ansible-playbook"), reason="ansible-playbook required")
def test_build_registry_entry_is_reconciled_idempotently(tmp_path):
    """IMGBM_UT_274: The build-side regctl entry is fixed only when needed and changes are reported."""
    regctl = tmp_path / "regctl"
    regctl.write_text(_FAKE_REGCTL, encoding="utf-8")
    regctl.chmod(0o755)
    store = tmp_path / "store"
    store.mkdir()
    host = f"node{random.randint(100, 999)}.c{random.randint(100, 999)}.test:5000"
    for initial in (None, "disabled"):
        for stale in store.glob("*"):
            stale.unlink()
        if initial:
            (store / f"{host}.json").write_text(
                f'{{"tls": "{initial}", "hostname": "{host}"}}\n', encoding="utf-8")
        first = _run_configure_registry(tmp_path, regctl, store, host.removesuffix(":5000"))
        assert first.returncode == 0, first.stdout[-1500:]
        assert re.search(r"changed=1\b", first.stdout)
        assert yaml.safe_load((store / f"{host}.json").read_text())["tls"] == "enabled"
        again = _run_configure_registry(tmp_path, regctl, store, host.removesuffix(":5000"))
        assert again.returncode == 0 and re.search(r"changed=0\b", again.stdout)
        assert (store / "calls.log").read_text().splitlines() == [f"enabled {host}"]


def test_no_regctl_registry_set_uses_a_templated_cmd_string():
    """IMGBM_UT_275: Every regctl registry-set task in image_build_manager uses argv."""
    for path in (_IBM_ROLES).rglob("*.yml"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"cmd:.*regctl registry set", text), path
        assert "--tls disabled" not in text.replace("No --tls disabled", ""), path


def test_regctl_configuration_uses_argv_and_is_separate_from_installation():
    """IMGBM_UT_272: regctl TLS is reconciled outside the install block using argv commands."""
    tasks = _load(_IBM_ROLES / "deploy_registry" / "tasks" / "main.yml")
    install = next(t for t in tasks if t.get("name") == "Install regctl")
    assert "when" in install and "block" in install
    assert all("registry" not in str(t.get("ansible.builtin.command", "")) for t in install["block"])
    top = {t.get("name"): t for t in tasks}
    reconcile = top["Reconcile regctl to verified TLS for the local registry"]
    command = reconcile["ansible.builtin.command"]
    assert isinstance(command, dict) and "argv" in command and "cmd" not in command
    assert "enabled" in command["argv"] and "disabled" not in str(command)
    assert "when" in reconcile
    node = (_IBM_ROLES / "prepare_aarch64_node" / "tasks"
            / "configure_registry_tools.yml").read_text(encoding="utf-8")
    assert "argv:" in node and "--tls disabled" not in node


def test_powerscale_and_local_minio_are_both_verified():
    """IMGBM_UT_273: MinIO verifies against the cluster root, PowerScale against its own CA."""
    template = (_IBM_ROLES / "deploy_minio" / "templates" / "s3" / "s3cfg.j2").read_text(
        encoding="utf-8")
    powerscale, local = template.split("{% else %}")
    for branch in (powerscale, local):
        assert "check_ssl_certificate = True" in branch and "check_ssl_hostname = True" in branch
        assert "= False" not in branch.split("check_ssl")[1]
    assert "ca_certs_file = {{ powerscale_ca_file }}" in powerscale
    assert "ca_certs_file = {{ cluster_ca_cert }}" in local
    readme = (_REPO / "src" / "image_build_manager" / "README.md").read_text(encoding="utf-8")
    assert "explicit exception" not in readme
    assert "External PowerScale S3 is HTTPS only and always verified" in readme


def test_both_architectures_trust_the_cluster_root():
    """IMGBM_UT_271: x86_64 and aarch64 builds mount the root CA; the aarch64 node trusts it."""
    build_vars = _load(_IBM_ROLES / "build_os_images" / "vars" / "main.yml")
    assert "_cluster_ca_mounts" in build_vars
    for arch in ("x86_64", "aarch64"):
        text = (_IBM_ROLES / "build_os_images" / "tasks"
                / f"build_compute_image_{arch}.yml").read_text(encoding="utf-8")
        assert "_cluster_ca_mounts" in text or "ochami_mounts" in text
    node = (_IBM_ROLES / "prepare_aarch64_node" / "tasks"
            / "configure_registry_tools.yml").read_text(encoding="utf-8")
    assert "cluster-root-ca.crt" in node and "update-ca-trust extract" in node
    assert "enabled" in node and "--tls, enabled" in node
