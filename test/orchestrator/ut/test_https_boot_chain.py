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

"""Orchestrator HTTPS boot chain: boot leaf, HAProxy TLS 1.2, custom iPXE, cleanup.

Real roles run under ansible-playbook in a temporary OMNIA_DATA_PATH with a
fake update-ca-trust. Addresses are generated per run; nothing is hardcoded.
"""

from __future__ import annotations

import ipaddress
import os
import random
import re
import shutil
import socket
import stat
import subprocess
import time
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

_REPO = Path(__file__).resolve().parents[3]
_ROLES = _REPO / "src" / "orchestrator" / "roles"
_IPXE = _ROLES / "custom_ipxe"
_TOOLS = bool(shutil.which("ansible-playbook") and shutil.which("openssl"))

needs_tools = pytest.mark.skipif(not _TOOLS, reason="ansible-playbook and openssl required")


def _random_ip():
    return str(ipaddress.IPv4Address(
        int(ipaddress.IPv4Address("10.0.0.0")) + random.randint(1, 2**24 - 2)))


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _openssl(*args):
    return subprocess.run(["openssl", *args], check=False, capture_output=True, text=True)


def _walk(tasks):
    for task in tasks:
        yield task
        yield from _walk(task.get("block", []))


class _Pki:
    """Temporary cluster root CA plus the orchestrator boot-leaf role."""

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
                        ANSIBLE_ROLES_PATH=str(_ROLES),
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

    def run_leaf(self, *extra):
        return subprocess.run(
            ["ansible-playbook", str(self.tmp / "leaf.yml"),
             "-e", f"cluster_ca_trust_anchor={self.anchor}",
             "-e", f"ca_host_name={self.host}", "-e", f"ca_domain_name={self.domain}",
             "-e", f"ca_admin_nic_ip={self.ip}", *extra],
            cwd=self.tmp, check=False, capture_output=True, text=True, timeout=300, env=self.env)

    @property
    def leaf(self):
        return self.data / "pki" / "boot" / "boot.crt"

    def serial(self):
        return _openssl("x509", "-in", str(self.leaf), "-noout", "-serial").stdout.strip()

    def verifies(self):
        return _openssl("verify", "-CAfile", str(self.root), "-purpose", "sslserver",
                        str(self.leaf)).returncode == 0


@pytest.fixture(name="pki")
def pki_fixture(tmp_path):
    return _Pki(tmp_path)


@needs_tools
def test_boot_leaf_requires_the_main_domain_root_ca(pki):
    """ORCH_UT_486: Without the root CA the role fails and names ./omnia.sh --setup-pki."""
    result = pki.run_leaf()
    assert result.returncode != 0
    assert "--setup-pki" in result.stdout


@needs_tools
def test_boot_leaf_is_issued_with_expected_sans_and_never_a_root(pki):
    """ORCH_UT_487: The boot leaf verifies against the root and carries the admin IP SAN."""
    pki.make_root()
    root_before = pki.root.read_bytes()
    result = pki.run_leaf()
    assert result.returncode == 0, result.stdout[-2000:]
    assert pki.root.read_bytes() == root_before
    assert pki.verifies()
    text = _openssl("x509", "-in", str(pki.leaf), "-noout", "-text").stdout
    assert "CA:FALSE" in text
    assert f"IP Address:{pki.ip}" in text
    assert f"DNS:{pki.host}.{pki.domain}" in text
    assert not (pki.data / "pki" / "minio").exists()
    pem = (pki.data / "pki" / "boot" / "boot.pem").read_text(encoding="utf-8")
    assert "BEGIN PRIVATE KEY" in pem and pem.count("BEGIN CERTIFICATE") == 2


@needs_tools
def test_boot_leaf_is_idempotent_and_follows_root_and_san_changes(pki):
    """ORCH_UT_488: Unchanged runs keep the leaf; a new root or new admin IP reissues it."""
    pki.make_root()
    assert pki.run_leaf().returncode == 0
    serial = pki.serial()
    again = pki.run_leaf()
    assert re.search(r"changed=0\b", again.stdout)
    assert pki.serial() == serial

    old_ip = pki.ip
    pki.ip = _random_ip()
    while pki.ip == old_ip:
        pki.ip = _random_ip()
    assert pki.run_leaf().returncode == 0
    assert f"IP Address:{pki.ip}" in _openssl("x509", "-in", str(pki.leaf), "-noout", "-text").stdout
    serial = pki.serial()

    shutil.rmtree(pki.data / "pki")
    pki.make_root()
    assert pki.run_leaf().returncode == 0
    assert pki.verifies()
    assert pki.serial() != serial


@needs_tools
def test_boot_leaf_is_reissued_when_expiring(pki):
    """ORCH_UT_489: A leaf inside the renewal window is reissued."""
    pki.make_root()
    assert pki.run_leaf().returncode == 0
    serial = pki.serial()
    window = 10 * 365 * 86400
    assert pki.run_leaf("-e", f"cluster_leaf_renew_before_seconds={window}").returncode == 0
    assert pki.serial() != serial


# TLS 1.2 suites implemented by the generated iPXE v2.0.0 binary that are
# forward-secret and AEAD (src/crypto/mishmash/ecdhe_rsa_aes_gcm_sha{256,384}.c).
_IPXE_FS_AEAD_SUITES = ["ECDHE-RSA-AES128-GCM-SHA256", "ECDHE-RSA-AES256-GCM-SHA384"]


def _boot_frontend():
    text = (_ROLES / "deploy_openchami" / "templates" / "haproxy.cfg.j2").read_text(encoding="utf-8")
    block = text[text.index("frontend openchami_boot"):]
    return block.split("\nfrontend ", 1)[0].split("\nbackend ", 1)[0], text


def test_haproxy_boot_listener_is_tls12_only_and_limited_to_boot_paths():
    """ORCH_UT_490: The boot frontend pins TLS 1.2 and serves only boot and metadata paths."""
    block, _ = _boot_frontend()
    assert "ssl-min-ver TLSv1.2" in block and "ssl-max-ver TLSv1.2" in block
    assert "{{ boot_port }}" in block and "boot.pem" in block
    assert "ciphers {{ boot_tls_ciphers }}" in block
    assert "/boot-service/" in block and "/metadata-service/" in block
    assert block.count("use_backend") == 2
    assert "default_backend" not in block


def test_boot_ciphers_are_forward_secret_aead_and_supported_by_ipxe():
    """ORCH_UT_498: The cipher list is the ECDHE + AES-GCM subset that iPXE implements."""
    ciphers = _load(_ROLES / "deploy_openchami" / "vars" / "main.yml")["boot_tls_ciphers"].split(":")
    assert ciphers and set(ciphers) <= set(_IPXE_FS_AEAD_SUITES)
    assert all(c.startswith("ECDHE-") and "-GCM-" in c for c in ciphers)


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@needs_tools
def test_boot_listener_tls_handshake_matches_ipxe_capabilities(tmp_path):
    """ORCH_UT_499: A TLS 1.2 handshake succeeds for iPXE's suites and fails for weaker suites."""
    ciphers = _load(_ROLES / "deploy_openchami" / "vars" / "main.yml")["boot_tls_ciphers"]
    key, crt = tmp_path / "k.pem", tmp_path / "c.pem"
    assert _openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=boot.test", "-keyout", str(key), "-out", str(crt)).returncode == 0
    port = _free_port()
    server = subprocess.Popen(
        ["openssl", "s_server", "-accept", str(port), "-cert", str(crt), "-key", str(key),
         "-tls1_2", "-cipher", ciphers, "-www"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        def handshake(*args):
            for _ in range(50):
                result = subprocess.run(
                    ["openssl", "s_client", "-connect", f"127.0.0.1:{port}", *args],
                    input="", check=False, capture_output=True, text=True, timeout=20)
                if "Connection refused" not in result.stderr and "connect:errno" not in result.stderr:
                    return result
                time.sleep(0.2)
            return result

        for suite in _IPXE_FS_AEAD_SUITES:
            result = handshake("-tls1_2", "-cipher", suite)
            assert f"Cipher    : {suite}" in result.stdout, result.stdout[-400:] + result.stderr[-400:]
        for weak in ("ECDHE-RSA-AES128-SHA256", "AES128-GCM-SHA256", "ECDHE-RSA-AES128-SHA"):
            result = handshake("-tls1_2", "-cipher", weak)
            assert "Cipher    : " + weak not in result.stdout
            assert "handshake failure" in result.stderr or "no cipher" in result.stderr
        tls13 = handshake("-tls1_3")
        assert "Protocol  : TLSv1.3" not in tls13.stdout
    finally:
        server.terminate()
        server.wait(timeout=10)


def test_only_https_boot_listeners_are_exposed():
    """ORCH_UT_500: Plain HTTP port 8081 is not opened or routed; boot and metadata use TLS only."""
    boot_vars = _load(_ROLES / "deploy_openchami" / "vars" / "main.yml")
    legacy = boot_vars["legacy_http_ports"]
    assert legacy == [8081]
    for key in ("tcp_ports", "podman_zone_tcp_ports"):
        assert not set(legacy) & {int(p) for p in boot_vars[key] if str(p).isdigit()}
        assert "{{ boot_port }}" in boot_vars[key]
    _, text = _boot_frontend()
    binds = [line.strip() for line in text.splitlines() if line.strip().startswith("bind ")]
    assert binds and not any(re.match(r"bind (\*|:)?:?80\b", b) for b in binds)
    assert all(" ssl " in b for b in binds if "8404" not in b)
    tasks = _load(_ROLES / "deploy_openchami" / "tasks" / "configs" / "firewall.yml")
    closers = [t for t in tasks if t.get("loop") == "{{ legacy_http_ports }}"]
    assert len(closers) == 2
    assert all(t["ansible.posix.firewalld"]["state"] == "disabled" for t in closers)


def _run_stage_tasks(tmp_path, source, dest_dir, gid):
    tasks = _load(_ROLES / "deploy_openchami" / "tasks" / "configure_boot_tls.yml")
    wanted = ("Ensure the haproxy boot-cert directory exists", "Stage the boot leaf for HAProxy")
    play = [{"hosts": "localhost", "connection": "local", "gather_facts": False,
             "vars": {"haproxy_boot_cert_dir": str(dest_dir), "cluster_boot_leaf_pem": str(source),
                      "haproxy_container_gid": gid},
             "tasks": [t for t in tasks if t.get("name") in wanted]}]
    playbook = tmp_path / "stage.yml"
    playbook.write_text(yaml.safe_dump(play), encoding="utf-8")
    return subprocess.run(["ansible-playbook", str(playbook)], check=False, capture_output=True,
                          text=True, timeout=120,
                          env=dict(os.environ, ANSIBLE_LOG_PATH=str(tmp_path / "a.log")))


@needs_tools
def test_staged_boot_pem_never_exposes_the_private_key_to_other_users(tmp_path):
    """ORCH_UT_501: The staged PEM is group-readable only (0640) and its directory 0750."""
    source = tmp_path / "boot.pem"
    source.write_text("-----BEGIN PRIVATE KEY-----\nkey\n-----END PRIVATE KEY-----\n", encoding="utf-8")
    source.chmod(0o600)
    dest = tmp_path / "haproxy-boot"
    result = _run_stage_tasks(tmp_path, source, dest, os.getgid())
    assert result.returncode == 0, result.stdout[-1500:]
    staged = dest / "boot.pem"
    assert stat.S_IMODE(staged.stat().st_mode) == 0o640
    assert stat.S_IMODE(dest.stat().st_mode) == 0o750
    assert staged.stat().st_gid == os.getgid() and dest.stat().st_gid == os.getgid()
    assert staged.stat().st_mode & 0o007 == 0 and dest.stat().st_mode & 0o007 == 0
    assert "PRIVATE KEY" in staged.read_text(encoding="utf-8")


def test_regctl_is_reconciled_to_verified_tls_with_argv():
    """ORCH_UT_502: The orchestrator regctl entry is read and set with argv, never disabled."""
    tasks = _load(_ROLES / "deploy_openchami" / "tasks" / "configs" / "regctl.yml")
    reconcile = next(t for t in tasks if t.get("name", "").startswith("Reconcile regctl"))
    command = reconcile["ansible.builtin.command"]
    assert "argv" in command and "enabled" in command["argv"] and "when" in reconcile
    text = (_ROLES / "deploy_openchami" / "tasks" / "configs" / "regctl.yml").read_text(encoding="utf-8")
    assert "tls disabled" not in text and "ansible.builtin.shell" not in text


def test_boot_urls_are_https_without_noverifyssl():
    """ORCH_UT_491: DHCP, metadata and boot params use the HTTPS boot URL and never skip TLS checks."""
    boot_vars = _load(_ROLES / "deploy_openchami" / "vars" / "main.yml")
    assert boot_vars["boot_base_url"].startswith("https://")
    assert "{{ boot_port }}" in boot_vars["boot_base_url"]
    for rel in ("deploy_openchami/templates/coredhcp/coredhcp.yaml.j2",
                "provision_common/templates/metadata_svc/ms-defaults.yaml.j2",
                "provision_common/templates/boot_svc/boot-svc.yaml.j2"):
        assert "noverifyssl" not in (_ROLES / rel).read_text(encoding="utf-8").replace(
            "NO rd.noverifyssl", "").replace("no rd.noverifyssl", "")
    assert "boot_base_url" in (_ROLES / "deploy_openchami" / "templates" / "coredhcp"
                               / "coredhcp.yaml.j2").read_text(encoding="utf-8")


def test_cleanup_removes_https_boot_material_but_never_the_root_ca():
    """ORCH_UT_497: Orchestrator cleanup removes boot leaf, iPXE staging and drop-ins, keeps pki/ca."""
    spec = _load(_ROLES / "cleanup" / "components" / "openchami" / "vars" / "component_spec.yml")
    config = spec["openchami_config"]
    dirs = " ".join(config["https_boot_dirs"])
    for part in ("pki/boot", "pki/haproxy-boot", "pki/ipxe", "custom-ipxe"):
        assert part in dirs
    assert not any(d.rstrip("/").endswith(("/pki", "/pki/ca")) for d in config["https_boot_dirs"])
    dropins = " ".join(config["https_boot_quadlet_dropins"])
    assert "omnia-boot.conf" in dropins and "omnia-ipxe.conf" in dropins
    tasks = _load(_ROLES / "cleanup" / "components" / "openchami" / "tasks" / "cleanup.yml")
    loops = {t.get("loop") for t in tasks}
    assert "{{ openchami_config.https_boot_dirs }}" in loops
    assert "{{ openchami_config.https_boot_quadlet_dropins }}" in loops
