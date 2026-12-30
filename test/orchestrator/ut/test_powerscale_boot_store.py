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

"""PowerScale boot store in the orchestrator: iPXE trust anchors and the provisioning gate.

The real custom_ipxe role and the gate task file run under ansible-playbook
against throwaway PKI in tmp_path (no CoreSMD, no podman build). Local TLS
servers listen on the address "localhost" resolves to; no address is hard-coded.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import socket
import ssl
import subprocess
import sys
import threading
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

_REPO = Path(__file__).resolve().parents[3]
_ORCH = _REPO / "src" / "orchestrator"
_ROLES = _ORCH / "roles"
HOST = socket.gethostbyname("localhost")

_SPEC = importlib.util.spec_from_file_location("test_custom_ipxe_helpers",
                                               Path(__file__).with_name("test_custom_ipxe.py"))
ipxe_ut = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ipxe_ut)
verify_ipxe_root = ipxe_ut.verify_ipxe_root
needs_tools = ipxe_ut.needs_tools


def _openssl(*argv):
    done = subprocess.run(["openssl", *argv], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _ca(directory, name):
    key, crt = directory / f"{name}.key", directory / f"{name}.crt"
    _openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "365", "-subj", f"/CN={name}",
             "-keyout", str(key), "-out", str(crt), "-addext", "basicConstraints=critical,CA:TRUE")
    return key, crt


def _fp(crt):
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(crt.read_text())).hexdigest()


def _install_boot_store_bundle(data, cas):
    """Write the bundle image_build_manager would install; return (path, fingerprints)."""
    bundle = data / "pki" / "external" / "powerscale" / "ca.crt"
    bundle.parent.mkdir(parents=True, exist_ok=True)
    bundle.write_text("".join(crt.read_text() for _, crt in cas), encoding="utf-8")
    return bundle, [_fp(crt) for _, crt in cas]


def _binary_set(root_fp, extra_fps=()):
    """A served set whose TLS-capable images embed the root and the given extra anchors."""
    anchors = bytes.fromhex(root_fp) + b"".join(bytes.fromhex(f) for f in extra_fps)
    tls_payload = os.urandom(8192) + b"crosscert" + anchors + os.urandom(1024)
    files = {}
    for name, data in ipxe_ut._binary_set(root_fp).items():  # pylint: disable=protected-access
        if name.endswith(".efi"):
            data = ipxe_ut._efi(root_fp) + anchors  # pylint: disable=protected-access
        elif name.endswith(".kpxe") and name != "undionly.kpxe":
            data = ipxe_ut._kpxe(tls_payload)  # pylint: disable=protected-access
        files[name] = data
    return files


# ─── verify_ipxe_root.py --extra-fp ──────────────────────────────────────────


def test_verifier_requires_every_extra_anchor_in_efi_and_bios_images():
    """ORCH_UT_511: A binary must embed the root and every boot store CA; undionly stays exempt."""
    root, extra = os.urandom(32), [os.urandom(32), os.urandom(32)]
    with_all = b"MZ" + os.urandom(64) + root + b"".join(extra)
    assert verify_ipxe_root.check_efi(with_all, root, extra) is None
    missing = b"MZ" + os.urandom(64) + root + extra[0]
    assert "boot store CA" in verify_ipxe_root.check_efi(missing, root, extra)
    assert verify_ipxe_root.check_efi(missing, root) is None  # no extra anchors requested
    payload = os.urandom(8192) + b"crosscert" + root + b"".join(extra)
    assert verify_ipxe_root.check_kpxe(ipxe_ut._kpxe(payload), root, "ipxe.kpxe", extra) is None  # pylint: disable=protected-access
    root_only = os.urandom(8192) + b"crosscert" + root
    assert "boot store CA" in verify_ipxe_root.check_kpxe(
        ipxe_ut._kpxe(root_only), root, "ipxe.kpxe", extra)  # pylint: disable=protected-access
    plain = ipxe_ut._FILLER + b"undionly https" + ipxe_ut._FILLER  # pylint: disable=protected-access
    assert verify_ipxe_root.check_kpxe(ipxe_ut._kpxe(plain), root, "undionly.kpxe", extra) is None  # pylint: disable=protected-access


def test_verifier_cli_accepts_repeated_extra_fingerprints(tmp_path):
    """ORCH_UT_512: --extra-fp is repeatable and an invalid value is rejected."""
    root, extra = os.urandom(32).hex(), os.urandom(32).hex()
    ipxe_ut._write_set(tmp_path, _binary_set(root, [extra]))  # pylint: disable=protected-access
    names = ipxe_ut._binaries()  # pylint: disable=protected-access
    script = str(ipxe_ut._VERIFY)  # pylint: disable=protected-access
    ok = subprocess.run([sys.executable, script, "--root-fp", root, "--extra-fp", extra,
                         "--dir", str(tmp_path), *names], capture_output=True, text=True, check=False)
    assert ok.returncode == 0, ok.stdout
    other = os.urandom(32).hex()
    bad = subprocess.run([sys.executable, script, "--root-fp", root, "--extra-fp", extra,
                          "--extra-fp", other, "--dir", str(tmp_path), *names],
                         capture_output=True, text=True, check=False)
    assert bad.returncode == 1 and "boot store CA" in bad.stdout
    invalid = subprocess.run([sys.executable, script, "--root-fp", root, "--extra-fp", "zz",
                              "--dir", str(tmp_path), *names], capture_output=True, text=True, check=False)
    assert invalid.returncode == 2


# ─── custom_ipxe role with a PowerScale bundle ───────────────────────────────


@needs_tools
def test_role_embeds_and_verifies_each_powerscale_ca(tmp_path):
    """ORCH_UT_513: Each bundle CA is fingerprinted and required in every served binary."""
    root_fp, data, release = ipxe_ut._prepare_role_run(tmp_path)  # pylint: disable=protected-access
    _, fps = _install_boot_store_bundle(data, [_ca(tmp_path, "ps-root"), _ca(tmp_path, "ps-issuing")])
    ipxe_ut._write_set(release, _binary_set(root_fp, fps))  # pylint: disable=protected-access
    good = ipxe_ut._run_role(tmp_path, data)  # pylint: disable=protected-access
    assert ipxe_ut._NO_QUADLET in good.stdout, good.stdout[-2500:]  # pylint: disable=protected-access
    assert ": FAIL - " not in good.stdout
    ipxe_ut._write_set(release, _binary_set(root_fp, fps[:1]))  # pylint: disable=protected-access
    stale = ipxe_ut._run_role(tmp_path, data)  # pylint: disable=protected-access
    assert stale.returncode != 0 and "boot store CA fingerprint(s) not embedded" in stale.stdout


def test_ipxe_build_passes_one_file_per_ca_and_tracks_the_bundle():
    """ORCH_UT_514: IPXE_TRUST_CA lists the root first, then one file per bundle CA."""
    text = (_ROLES / "custom_ipxe" / "tasks" / "main.yml").read_text(encoding="utf-8")
    assert "-e IPXE_TRUST_CA={{ (['/work/ca.crt'] + (_ipxe_extra_ca_names" in text
    fingerprint = text[text.index("_ipxe_fingerprint:"):text.index("- name: Check that all expected")]
    assert "'|boot_store:' ~ (_ipxe_bs_stat.stat.checksum" in fingerprint
    verify = (_ROLES / "custom_ipxe" / "tasks" / "verify_embedded_root.yml").read_text(encoding="utf-8")
    assert "--extra-fp" in verify


# ─── Provisioning gate ───────────────────────────────────────────────────────


class _Server:
    def __init__(self, key, crt):
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.load_cert_chain(str(crt), str(key))
        self.sock = socket.socket()
        self.sock.bind((HOST, 0))
        self.sock.listen(8)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            try:
                with self.ctx.wrap_socket(conn, server_side=True) as tls:
                    tls.sendall(b"x")
            except (ssl.SSLError, OSError):
                pass

    def close(self):
        self.sock.close()


def _leaf(directory, ca):
    key, csr, crt, ext = (directory / "ps.key", directory / "ps.csr", directory / "ps.crt",
                          directory / "ps.ext")
    _openssl("req", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=ps", "-keyout", str(key),
             "-out", str(csr))
    ext.write_text(f"subjectAltName=IP:{HOST}\nextendedKeyUsage=serverAuth\n", encoding="utf-8")
    _openssl("x509", "-req", "-in", str(csr), "-CA", str(ca[1]), "-CAkey", str(ca[0]),
             "-CAcreateserial", "-days", "30", "-sha256", "-extfile", str(ext), "-out", str(crt))
    return key, crt


def _run_gate(tmp_path, data, s3, extra=None):
    """Run verify_powerscale_boot_store.yml the way provision_common includes it."""
    play = [{"hosts": "localhost", "connection": "local", "gather_facts": False, "tasks": [
        {"name": "Gate", "ansible.builtin.include_role": {
            "name": "orchestrator_common", "tasks_from": "verify_powerscale_boot_store.yml"}}]}]
    book = tmp_path / "gate.yml"
    book.write_text(yaml.safe_dump(play), encoding="utf-8")
    empty_quadlets = tmp_path / "no-quadlets"
    empty_quadlets.mkdir(exist_ok=True)
    values = {"s3_configurations": s3, "admin_nic_ip": "oim.example",
              "_ipxe_fingerprint": "release1", "ipxe_build_root": str(tmp_path / "build"),
              "ipxe_verify_python": sys.executable,
              "coresmd_quadlet_glob_dirs": [str(empty_quadlets)], **(extra or {})}
    extra_file = tmp_path / "gate-extra.json"
    extra_file.write_text(json.dumps(values), encoding="utf-8")
    return subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(book), "-e", f"@{extra_file}"],
        capture_output=True, text=True, check=False, timeout=240,
        env=dict(os.environ, OMNIA_DATA_PATH=str(data), ANSIBLE_LOG_PATH=str(tmp_path / "g.log"),
                 ANSIBLE_ROLES_PATH=str(_ROLES), ANSIBLE_LIBRARY=str(_ORCH / "plugins" / "modules"),
                 ANSIBLE_MODULE_UTILS=str(_ORCH / "plugins" / "module_utils"), ANSIBLE_NOCOLOR="1"))


@needs_tools
def test_gate_passes_only_when_images_ipxe_and_powerscale_agree(tmp_path):
    """ORCH_UT_515: The gate verifies PowerScale and reaches iPXE only with the recorded CA."""
    root_fp, data, release = ipxe_ut._prepare_role_run(tmp_path)  # pylint: disable=protected-access
    ps_ca = _ca(tmp_path, "ps-ca")
    bundle, fps = _install_boot_store_bundle(data, [ps_ca])
    ipxe_ut._write_set(release, _binary_set(root_fp, fps))  # pylint: disable=protected-access
    server = _Server(*_leaf(tmp_path, ps_ca))
    s3 = {"provider": "powerscale", "endpoint_url": f"https://{HOST}:{server.port}",
          "bucket": "boot-images", "ca_sha256": hashlib.sha256(bundle.read_bytes()).hexdigest(),
          "ca_fingerprints": fps}
    try:
        good = _run_gate(tmp_path, data, s3)
        drift = _run_gate(tmp_path, data, {**s3, "ca_sha256": "0" * 64})
        legacy = _run_gate(tmp_path, data, {**s3, "provider": "", "ca_sha256": ""})
    finally:
        server.close()
    # Verified up to iPXE: the run stops only because the test has no CoreSMD quadlet.
    assert ipxe_ut._NO_QUADLET in good.stdout, good.stdout[-3000:]  # pylint: disable=protected-access
    assert drift.returncode != 0 and "not the bundle the images" in drift.stdout
    assert legacy.returncode != 0 and "does not record the PowerScale CA" in legacy.stdout


@needs_tools
def test_gate_is_skipped_for_the_minio_boot_store(tmp_path):
    """ORCH_UT_516: A MinIO build_status.yml does not touch PowerScale trust."""
    data = tmp_path / "data"
    data.mkdir()
    minio = {"provider": "minio", "endpoint_url": "https://oim.example:9000", "bucket": "boot-images",
             "ca_sha256": "", "ca_fingerprints": []}
    result = _run_gate(tmp_path, data, minio)
    assert result.returncode == 0, result.stdout[-2000:]
    assert "iPXE and the images trust the same CA" not in result.stdout
    assert "custom_ipxe" not in result.stdout


@needs_tools
@pytest.mark.parametrize("endpoint", ["http://oim.example:9000", "https://oim.example:9443",
                                      "https://[fd00::1]:9000"])
def test_gate_classifies_a_legacy_minio_build_status_by_host(tmp_path, endpoint):
    """ORCH_UT_519: Without provider, an OIM admin host is MinIO whatever the scheme and port."""
    data = tmp_path / "data"
    data.mkdir()
    legacy = {"endpoint_url": endpoint, "bucket": "boot-images", "ca_sha256": "", "ca_fingerprints": []}
    result = _run_gate(tmp_path, data, legacy, extra={"admin_nic_ipv6": "fd00::1"})
    assert result.returncode == 0, result.stdout[-2000:]
    assert "does not record the PowerScale CA" not in result.stdout


def test_gate_runs_before_boot_configurations_are_published():
    """ORCH_UT_517: provision_common verifies the boot store before configure_boot_svc."""
    tasks = yaml.safe_load((_ROLES / "provision_common" / "tasks" / "main.yml").read_text())
    block = next(t for t in tasks if t.get("block"))["block"]
    names = [t["name"] for t in block]
    assert names.index("Verify the PowerScale boot store trust chain") < names.index(
        "Configure boot-service boot params for each functional group")


def test_build_status_bridge_carries_the_boot_store_identity():
    """ORCH_UT_518: configure_s3_access exposes provider and CA identity from build_status.yml."""
    tasks = yaml.safe_load((_ROLES / "orchestrator_common" / "tasks" / "configure_s3_access.yml").read_text())
    bridge = next(t for t in tasks if t.get("name") == "Set s3_configurations from build_status")
    s3 = bridge["ansible.builtin.set_fact"]["s3_configurations"]
    assert {"provider", "endpoint_url", "bucket", "ca_sha256", "ca_fingerprints"} <= set(s3)
