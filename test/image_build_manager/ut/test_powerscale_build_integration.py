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

"""PowerScale CA through the image build: trust role, s3cfg, image bake, cache keys, handoff.

The real role, variables and templates run under ansible-playbook. Every path
is redirected into tmp_path and update-ca-trust is replaced by a recorder, so
the host trust store is never modified. No address is hard-coded.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import socket
import ssl
import stat
import subprocess
import threading
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

_REPO = Path(__file__).resolve().parents[3]
_IBM = _REPO / "src" / "image_build_manager"
_ROLES = _IBM / "roles"
HOST = socket.gethostbyname("localhost")
needs_tools = pytest.mark.skipif(
    not (shutil.which("ansible-playbook") and shutil.which("openssl")),
    reason="ansible-playbook and openssl required")


def _run(*argv):
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _pki(tmp):
    """Throwaway PowerScale CA and server leaf for the resolved loopback address."""
    ca_key, ca_crt = tmp / "ps-ca.key", tmp / "ps-ca.crt"
    _run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "365",
         "-subj", "/CN=ps-ca", "-keyout", str(ca_key), "-out", str(ca_crt),
         "-addext", "basicConstraints=critical,CA:TRUE")
    key, csr, crt, ext = tmp / "ps.key", tmp / "ps.csr", tmp / "ps.crt", tmp / "ps.ext"
    _run("openssl", "req", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=ps",
         "-keyout", str(key), "-out", str(csr))
    ext.write_text(f"subjectAltName=IP:{HOST}\nextendedKeyUsage=serverAuth\n", encoding="utf-8")
    _run("openssl", "x509", "-req", "-in", str(csr), "-CA", str(ca_crt), "-CAkey", str(ca_key),
         "-CAcreateserial", "-days", "30", "-sha256", "-extfile", str(ext), "-out", str(crt))
    ca_crt.chmod(0o644)
    return ca_crt, key, crt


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
                    tls.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
            except (ssl.SSLError, OSError):
                pass

    def close(self):
        self.sock.close()


def _playbook(tmp, plays, extra):
    """Run plays with IBM roles/modules and a recording update-ca-trust; return the result."""
    bin_dir = tmp / "bin"
    bin_dir.mkdir(exist_ok=True)
    recorder = bin_dir / "update-ca-trust"
    recorder.write_text(f"#!/bin/bash\necho \"$*\" >> {tmp / 'update-ca-trust.log'}\n", encoding="utf-8")
    recorder.chmod(recorder.stat().st_mode | stat.S_IEXEC)
    book = tmp / "play.yml"
    book.write_text(yaml.safe_dump(plays), encoding="utf-8")
    extra_file = tmp / "extra.json"
    extra_file.write_text(json.dumps(extra), encoding="utf-8")
    env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", ANSIBLE_NOCOLOR="1",
               ANSIBLE_ROLES_PATH=str(_ROLES), ANSIBLE_LIBRARY=str(_IBM / "plugins" / "modules"),
               ANSIBLE_MODULE_UTILS=str(_IBM / "plugins" / "module_utils"),
               ANSIBLE_LOG_PATH=str(tmp / "ansible.log"))
    return subprocess.run(["ansible-playbook", "-i", "localhost,", "-c", "local", str(book),
                           "-e", f"@{extra_file}"], cwd=tmp, env=env, capture_output=True,
                          text=True, check=False, timeout=240)


def _trust_play(anchor):
    return [{"hosts": "localhost", "gather_facts": False, "tasks": [
        {"name": "Run powerscale_trust", "ansible.builtin.include_role": {"name": "powerscale_trust"},
         "vars": {"powerscale_ca_anchor": str(anchor)}},
        {"name": "Dump facts", "ansible.builtin.copy": {
            "dest": "{{ out }}", "mode": "0644",
            "content": "{{ {'file': powerscale_boot_ca_file, 'sha': powerscale_boot_ca_sha256,"
                       " 'fps': powerscale_boot_ca_fingerprints} | to_json }}"}}]}]


@needs_tools
def test_trust_role_installs_verified_bundle_then_removes_it_for_minio(tmp_path):
    """IMGBM_UT_298: PowerScale installs anchor, bundle and state; MinIO removes all of them."""
    ca, key, crt = _pki(tmp_path)
    server = _Server(key, crt)
    pki_dir, anchor = tmp_path / "pki", tmp_path / "anchors" / "omnia-powerscale-ca.crt"
    anchor.parent.mkdir()
    out = tmp_path / "facts.json"
    try:
        extra = {"omnia_pki_dir": str(pki_dir), "out": str(out),
                 "s3_configurations": {"provider": "powerscale",
                                       "endpoint_url": f"https://{HOST}:{server.port}/",
                                       "ca_cert_path": str(ca)}}
        result = _playbook(tmp_path, _trust_play(anchor), extra)
        assert result.returncode == 0, result.stdout[-3000:]
    finally:
        server.close()
    bundle = pki_dir / "external" / "powerscale" / "ca.crt"
    facts = json.loads(out.read_text())
    assert bundle.read_text() == anchor.read_text()
    assert ssl.PEM_cert_to_DER_cert(bundle.read_text()) == ssl.PEM_cert_to_DER_cert(ca.read_text())
    assert facts["file"] == str(bundle)
    assert facts["sha"] == hashlib.sha256(bundle.read_bytes()).hexdigest()
    state = json.loads((bundle.parent / "trust.json").read_text())
    assert state["endpoint_url"] == f"https://{HOST}:{server.port}"
    assert state["ca_sha256"] == facts["sha"] and state["ca_fingerprints"] == facts["fps"]
    assert (tmp_path / "update-ca-trust.log").read_text().split() == ["extract"]

    extra["s3_configurations"] = {"provider": "minio", "endpoint_url": "", "ca_cert_path": ""}
    result = _playbook(tmp_path, _trust_play(anchor), extra)
    assert result.returncode == 0, result.stdout[-3000:]
    assert not anchor.exists() and not bundle.parent.exists()
    assert json.loads(out.read_text()) == {"file": "", "sha": "", "fps": []}
    assert (tmp_path / "update-ca-trust.log").read_text().split() == ["extract", "extract"]


@needs_tools
def test_trust_role_fails_closed_before_any_file_is_written(tmp_path):
    """IMGBM_UT_299: A CA that does not verify the endpoint stops the run; nothing is installed."""
    _, key, crt = _pki(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    wrong_ca, _, _ = _pki(other)
    server = _Server(key, crt)
    anchor = tmp_path / "anchors" / "omnia-powerscale-ca.crt"
    anchor.parent.mkdir()
    try:
        result = _playbook(tmp_path, _trust_play(anchor), {
            "omnia_pki_dir": str(tmp_path / "pki"), "out": str(tmp_path / "facts.json"),
            "s3_configurations": {"provider": "powerscale",
                                  "endpoint_url": f"https://{HOST}:{server.port}",
                                  "ca_cert_path": str(wrong_ca)}})
    finally:
        server.close()
    assert result.returncode != 0
    assert "not trusted" in result.stdout
    assert not anchor.exists() and not (tmp_path / "pki").exists()


def _render(tmp, expressions, facts):
    """Evaluate build_os_images variables with the given localhost facts."""
    out = tmp / "render.json"
    play = [{"hosts": "localhost", "gather_facts": False, "tasks": [
        {"name": "Set localhost facts", "ansible.builtin.set_fact": facts},
        {"name": "Load role vars", "ansible.builtin.include_vars": str(_ROLES / "build_os_images" / "vars" / "main.yml")},
        {"name": "Render", "ansible.builtin.copy": {
            "dest": str(out), "mode": "0644",
            "content": "{{ {" + ", ".join(f"'{k}': ({v})" for k, v in expressions.items()) + "} | to_json }}"}}]}]
    result = _playbook(tmp, play, {})
    assert result.returncode == 0, result.stdout[-3000:]
    return json.loads(out.read_text())


@needs_tools
@pytest.mark.parametrize("arch", ["x86_64", "aarch64"])
@pytest.mark.parametrize("powerscale", [True, False])
def test_build_container_mounts_the_boot_store_ca_per_architecture(tmp_path, arch, powerscale):
    """IMGBM_UT_300: The PowerScale CA is mounted only for PowerScale; aarch64 uses node anchors."""
    facts = {"build_arch": arch, "omnia_pki_dir": "/pki",
             "powerscale_boot_ca_file": "/pki/external/powerscale/ca.crt" if powerscale else ""}
    mounts = _render(tmp_path, {"m": "_cluster_ca_mounts", "ps": "image_powerscale_ca | bool"},
                     facts)
    anchors = "/etc/pki/ca-trust/source/anchors"
    cluster_src = f"{anchors}/omnia-cluster-ca.crt" if arch == "aarch64" else "/pki/ca/cluster-root-ca.crt"
    assert f"-v {cluster_src}:/omnia-cluster-ca.crt:ro" in mounts["m"]
    ps_mounts = [m for m in mounts["m"] if "/omnia-powerscale-ca.crt" in m]
    assert mounts["ps"] is powerscale
    if powerscale:
        ps_src = (f"{anchors}/omnia-powerscale-ca.crt" if arch == "aarch64"
                  else "/pki/external/powerscale/ca.crt")
        assert ps_mounts == [f"-v {ps_src}:/omnia-powerscale-ca.crt:ro"]
    else:
        assert ps_mounts == []


def _base_template(**values):
    import jinja2  # pylint: disable=import-outside-toplevel
    env = jinja2.Environment(undefined=jinja2.ChainableUndefined)
    env.filters["bool"] = lambda value: str(value).lower() in ("1", "true", "yes")
    template = env.from_string((_ROLES / "build_os_images" / "templates" / "images"
                                / "thrillhouse-base-config.yaml.j2").read_text(encoding="utf-8"))
    defaults = {"rhel_arch_base_image_name": "rhel-x86_64-base", "rhel_tag": "10.0",
                "rhel_arch_repos": [], "base_image_packages": ["vim"], "registry_host": "registry.example",
                "oim_node_name": "oim", "image_ca_anchor_dest": "/etc/pki/ca-trust/source/anchors/omnia-cluster-ca.crt",
                "image_ca_anchor_src": "/omnia-cluster-ca.crt",
                "image_powerscale_anchor_dest": "/etc/pki/ca-trust/source/anchors/omnia-powerscale-ca.crt",
                "image_powerscale_anchor_src": "/omnia-powerscale-ca.crt"}
    return yaml.safe_load(template.render(**{**defaults, **values}))


@pytest.mark.parametrize("powerscale", [True, False])
def test_base_image_bakes_and_asserts_every_boot_anchor(powerscale):
    """IMGBM_UT_301: The PowerScale CA is baked and asserted in every initramfs only for PowerScale."""
    config = _base_template(image_powerscale_ca=powerscale)
    files = {f["path"]: f["src"] for f in config["layer"]["files"]}
    script = config["layer"]["actions"]["commands"][0]["script"]
    ps_anchor = "/etc/pki/ca-trust/source/anchors/omnia-powerscale-ca.crt"
    assert files["/etc/pki/ca-trust/source/anchors/omnia-cluster-ca.crt"] == "/omnia-cluster-ca.crt"
    assert (files.get(ps_anchor) == "/omnia-powerscale-ca.crt") is powerscale
    loop = next(line for line in script.splitlines() if line.strip().startswith("for anchor in"))
    assert "omnia-cluster-ca.crt" in loop and (ps_anchor in loop) is powerscale
    assert "missing from $img" in script and "set -e" in script


@needs_tools
def test_image_cache_key_changes_with_every_trust_input(tmp_path):
    """IMGBM_UT_302: Root CA, PowerScale CA and builder all change the image cache key."""
    tasks = yaml.safe_load((_ROLES / "build_os_images" / "tasks" / "build_image_common_x86_64.yml")
                           .read_text(encoding="utf-8"))
    task = next(t for t in tasks if t.get("name") == "Compute the image trust and builder fingerprint")
    expression = task["ansible.builtin.set_fact"]["_image_trust_fingerprint"].strip()

    def key(root, ps, commit):
        facts = {"build_arch": "x86_64", "_cluster_ca_stat": {"stat": {"checksum": root}},
                 "_ps_boot_ca_stat": {"stat": {"checksum": ps}},
                 "powerscale_boot_ca_file": "/b" if ps else "",
                 "_thrillhouse_source_commit": commit}
        return _render(tmp_path, {"k": expression.strip("{} ")}, facts)["k"]

    base = key("r1", "p1", "c1")
    assert len({base, key("r2", "p1", "c1"), key("r1", "p2", "c1"), key("r1", "p1", "c2"),
                key("r1", "", "c1")}) == 5
    assert key("r1", "p1", "c1") == base
    for arch in ("x86_64", "aarch64"):
        for kind in ("base", "compute"):
            text = (_ROLES / "build_os_images" / "tasks" / f"build_{kind}_image_{arch}.yml").read_text()
            assert "'|trust:' ~ _image_trust_fingerprint" in text, (kind, arch)


def test_s3cfg_verifies_powerscale_with_the_verified_bundle():
    """IMGBM_UT_303: s3cmd talks HTTPS to PowerScale with certificate and hostname checks."""
    import jinja2  # pylint: disable=import-outside-toplevel
    env = jinja2.Environment()
    env.filters["regex_replace"] = lambda value, pattern, repl: __import__("re").sub(pattern, repl, value)
    template = env.from_string((_ROLES / "deploy_minio" / "templates" / "s3" / "s3cfg.j2").read_text())
    text = template.render(storage_backend="powerscale", s3_access_id="a", s3_secret_key="s",
                           powerscale_ca_file="/pki/external/powerscale/ca.crt",
                           s3_configurations={"endpoint_url": "https://powerscale.example:9021/"})
    assert "host_base = powerscale.example:9021\n" in text
    for line in ("use_https = True", "check_ssl_certificate = True", "check_ssl_hostname = True",
                 "ca_certs_file = /pki/external/powerscale/ca.crt"):
        assert line in text
    assert "check_ssl_certificate = False" not in text and "check_ssl_hostname = False" not in text


def test_runtime_reachability_check_no_longer_disables_verification():
    """IMGBM_UT_304: The PowerScale reachability check verifies against the verified bundle."""
    tasks = yaml.safe_load((_ROLES / "validate_build_runtime" / "tasks" / "powerscale_check.yml").read_text())
    names = [t["name"] for t in tasks]
    assert names.index("Verify PowerScale TLS and reconcile its CA trust") < names.index(
        "Test PowerScale endpoint reachability")
    uri = next(t for t in tasks if t["name"] == "Test PowerScale endpoint reachability")["ansible.builtin.uri"]
    assert uri["validate_certs"] is True and "powerscale_boot_ca_file" in uri["ca_path"]


def test_prepare_verifies_powerscale_before_s3cfg_holds_credentials():
    """IMGBM_UT_305: powerscale_trust runs before deploy_minio renders s3cfg."""
    play = yaml.safe_load((_IBM / "playbooks" / "prepare" / "prepare_image_build_manager.yml").read_text())
    roles = [t["ansible.builtin.include_role"]["name"] for t in play[1]["tasks"]
             if "ansible.builtin.include_role" in t]
    assert roles.index("powerscale_trust") < roles.index("deploy_minio")


@needs_tools
@pytest.mark.parametrize("provider", ["powerscale", "minio"])
def test_build_status_records_the_boot_store_ca(tmp_path, provider):
    """IMGBM_UT_306: build_status.yml carries provider and, for PowerScale, the CA identity."""
    out = tmp_path / "build_status.yml"
    facts = {"powerscale_boot_ca_file": "/pki/external/powerscale/ca.crt" if provider == "powerscale" else "",
             "powerscale_boot_ca_sha256": "a" * 64 if provider == "powerscale" else "",
             "powerscale_boot_ca_fingerprints": ["b" * 64, "c" * 64] if provider == "powerscale" else []}
    play = [{"hosts": "localhost", "gather_facts": False, "tasks": [
        {"name": "Facts", "ansible.builtin.set_fact": facts},
        {"name": "Render", "ansible.builtin.template": {
            "src": str(_ROLES / "build_os_images" / "templates" / "build_status.yml.j2"),
            "dest": str(out), "mode": "0644"},
         "vars": {"status_image_build_type": "image-thrillhouse", "build_completed_images": {},
                  "s3_endpoint": "https://boot-store.example:9021", "admin_nic_ip": "oim.example",
                  "s3_configurations": {"provider": provider}}}]}]
    result = _playbook(tmp_path, play, {})
    assert result.returncode == 0, result.stdout[-3000:]
    s3 = yaml.safe_load(out.read_text())["s3_configurations"]
    assert s3["provider"] == provider
    if provider == "powerscale":
        assert s3["ca_sha256"] == "a" * 64
        assert s3["ca_fingerprints"] == ["b" * 64, "c" * 64]
        assert s3["ca_cert_file"] == "/pki/external/powerscale/ca.crt"
    else:
        assert "ca_sha256" not in s3


def test_cleanup_removes_the_powerscale_trust():
    """IMGBM_UT_307: IBM cleanup removes the PowerScale bundle and the OIM anchor."""
    cleanup_vars = yaml.safe_load((_ROLES / "cleanup_build_artifacts" / "vars" / "main.yml").read_text())
    assert "{{ omnia_pki_dir }}/external/powerscale" in cleanup_vars["domain_pki_cleanup_directories"]
    tasks = yaml.safe_load((_ROLES / "cleanup_build_artifacts" / "tasks" / "cleanup_domain_data.yml").read_text())
    remove = next(t for t in tasks if t["name"] == "Remove the PowerScale CA from the OIM trust store")
    assert remove["ansible.builtin.file"] == {"path": "{{ powerscale_ca_anchor }}", "state": "absent"}
    assert cleanup_vars["powerscale_ca_anchor"].endswith("/omnia-powerscale-ca.crt")
