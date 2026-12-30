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

"""PowerScale S3 TLS: input validation, endpoint verification and the iPXE profile.

Local TLS servers with throwaway CAs stand in for PowerScale, so the chain, SAN,
protocol, cipher and signature checks run exactly as on the OIM. No address is
hard-coded: the servers listen on the address "localhost" resolves to on the
machine running the tests, and certificates are issued for that address.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import socket
import ssl
import subprocess
import sys
import threading
from pathlib import Path

import jsonschema
import pytest
import yaml

import ansible.module_utils

pytestmark = pytest.mark.unit

_REPO = Path(__file__).resolve().parents[3]
_IBM = _REPO / "src" / "image_build_manager"
_ORCH = _REPO / "src" / "orchestrator"
_MODULE_UTILS = _IBM / "plugins" / "module_utils"
if str(_MODULE_UTILS) not in ansible.module_utils.__path__:
    ansible.module_utils.__path__.append(str(_MODULE_UTILS))
sys.path.insert(0, str(_MODULE_UTILS))

NAME = "localhost"
HOST = socket.gethostbyname(NAME)  # resolved on the test machine, never hard-coded
needs_openssl = pytest.mark.skipif(not shutil.which("openssl"), reason="openssl required")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pstls = _load("powerscale_tls_ut", _MODULE_UTILS / "powerscale_tls.py")
TlsTrustError = pstls.TlsTrustError
validator = _load("image_build_config_validator_ps",
                  _MODULE_UTILS / "input_validation" / "validators" / "image_build_config_validator.py")


# ─── PKI helpers ─────────────────────────────────────────────────────────────


def _run(*argv):
    done = subprocess.run(argv, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _make_ca(tmp, name, key_alg=("-newkey", "rsa:2048")):
    key, crt = tmp / f"{name}.key", tmp / f"{name}.crt"
    _run("openssl", "req", "-x509", *key_alg, "-nodes", "-days", "365", "-subj", f"/CN={name}",
         "-keyout", str(key), "-out", str(crt),
         "-addext", "basicConstraints=critical,CA:TRUE",
         "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    crt.chmod(0o644)
    return key, crt


def _make_leaf(tmp, name, ca, san=None, key_alg=("-newkey", "rsa:2048"), sigopt=()):
    san = san or f"IP:{HOST}"
    key, csr, crt, ext = (tmp / f"{name}.key", tmp / f"{name}.csr", tmp / f"{name}.crt",
                          tmp / f"{name}.ext")
    _run("openssl", "req", *key_alg, "-nodes", "-subj", f"/CN={name}", "-keyout", str(key),
         "-out", str(csr))
    ext.write_text(f"basicConstraints=critical,CA:FALSE\nsubjectAltName={san}\n"
                   "extendedKeyUsage=serverAuth\n", encoding="utf-8")
    _run("openssl", "x509", "-req", "-in", str(csr), "-CA", str(ca[1]), "-CAkey", str(ca[0]),
         "-CAcreateserial", "-days", "20", "-sha256", *sigopt, "-extfile", str(ext),
         "-out", str(crt))
    crt.chmod(0o644)
    return key, crt


class _Server:
    """A TLS server on the resolved loopback address that completes handshakes."""

    def __init__(self, key, crt, min_version=ssl.TLSVersion.TLSv1_2, max_version=None,
                 ciphers=None):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = min_version
        if max_version:
            ctx.maximum_version = max_version
        if ciphers:
            ctx.set_ciphers(ciphers)
        ctx.load_cert_chain(str(crt), str(key))
        self.ctx = ctx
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


@pytest.fixture()
def pki(tmp_path):
    servers = []
    ca = _make_ca(tmp_path, "ps-ca")

    def serve(key_crt, **kwargs):
        server = _Server(*key_crt, **kwargs)
        servers.append(server)
        return server

    yield tmp_path, ca, serve
    for server in servers:
        server.close()


def _url(server, host=HOST):
    return f"https://{host}:{server.port}"


# ─── Shared module copies ────────────────────────────────────────────────────


def test_tls_trust_copies_are_identical_to_discovery():
    """IMGBM_UT_279: IBM and orchestrator use the discovery tls_trust helper unchanged."""
    relative = "plugins/module_utils/tls_trust.py"
    reference = (_REPO / "src" / "discovery" / relative).read_bytes()
    assert (_IBM / relative).read_bytes() == reference
    assert (_ORCH / relative).read_bytes() == reference


@pytest.mark.parametrize("relative", [
    "plugins/module_utils/powerscale_tls.py",
    "plugins/modules/powerscale_trust.py",
])
def test_powerscale_tls_copies_are_identical(relative):
    """IMGBM_UT_280: The PowerScale helper and module are the same in IBM and orchestrator."""
    assert (_IBM / relative).read_bytes() == (_ORCH / relative).read_bytes()


# ─── Endpoint parsing ────────────────────────────────────────────────────────


@pytest.mark.parametrize("url, expected", [
    ("https://powerscale.example:9021", ("powerscale.example", 9021)),
    ("https://powerscale.example:9021/", ("powerscale.example", 9021)),
    ("https://powerscale.example", ("powerscale.example", 443)),
])
def test_parse_endpoint_accepts_https_host_and_port(url, expected):
    """IMGBM_UT_281: https://<host>[:<port>] is accepted, default port 443."""
    assert pstls.parse_endpoint(url) == expected


def test_parse_endpoint_accepts_an_address_literal():
    """IMGBM_UT_282: An address literal (resolved at test time) is accepted and flagged as IP."""
    assert pstls.parse_endpoint(f"https://{HOST}:9021") == (HOST, 9021)
    assert pstls.is_ip_address(HOST) and not pstls.is_ip_address(NAME)


_URL_WITH_CREDENTIALS = "https://" + "user" + ":" + "pw" + "@powerscale.example"


@pytest.mark.parametrize("url", [
    "http://powerscale.example:9020", "https://powerscale.example:9021/bucket",
    _URL_WITH_CREDENTIALS, "https://powerscale.example?x=1",
    "https://powerscale.example:99999", "", "ftp://powerscale.example",
])
def test_parse_endpoint_rejects_http_paths_and_credentials(url):
    """IMGBM_UT_283: Plain HTTP, paths, credentials, queries and bad ports are rejected."""
    with pytest.raises(TlsTrustError):
        pstls.parse_endpoint(url)


# ─── Endpoint verification (real TLS) ────────────────────────────────────────


@needs_openssl
def test_verified_endpoint_returns_the_inspected_bundle_and_ipxe_profile(pki):
    """IMGBM_UT_284: A CA-issued RSA leaf with an IP SAN verifies for the OIM and for iPXE."""
    tmp, ca, serve = pki
    server = serve(_make_leaf(tmp, "ps", ca))
    result = pstls.verify_powerscale(_url(server), str(ca[1]))
    assert result["host"] == HOST and result["port"] == server.port and result["host_is_ip"]
    assert result["ca_count"] == 1 and result["ca_pem"].count("BEGIN CERTIFICATE") == 1
    assert result["ca_sha256"] == hashlib.sha256(result["ca_pem"].encode()).hexdigest()
    der = ssl.PEM_cert_to_DER_cert(ca[1].read_text())
    assert result["ca_fingerprints"] == [hashlib.sha256(der).hexdigest()]
    assert result["ipxe_cipher"] in pstls.IPXE_TLS12_CIPHERS.split(":")
    assert result["warnings"] == []


@needs_openssl
def test_ca_bundle_is_split_one_certificate_per_file(pki):
    """IMGBM_UT_285: A bundle with several CAs yields one PEM and fingerprint per CA."""
    tmp, ca, serve = pki
    other = _make_ca(tmp, "ps-other-ca")
    bundle = tmp / "bundle.pem"
    bundle.write_text(ca[1].read_text() + other[1].read_text(), encoding="utf-8")
    bundle.chmod(0o644)
    server = serve(_make_leaf(tmp, "ps", ca))
    result = pstls.verify_powerscale(_url(server), str(bundle))
    assert result["ca_count"] == 2 and len(result["ca_fingerprints"]) == 2
    assert [p.count("BEGIN CERTIFICATE") for p in result["ca_pems"]] == [1, 1]


@needs_openssl
def test_pinned_leaf_is_rejected_because_ipxe_trusts_cas_only(pki):
    """IMGBM_UT_286: A server certificate instead of the CA is rejected with the reason."""
    tmp, ca, serve = pki
    leaf = _make_leaf(tmp, "ps", ca)
    server = serve(leaf)
    with pytest.raises(TlsTrustError, match="CA certificate is required"):
        pstls.verify_powerscale(_url(server), str(leaf[1]))


@needs_openssl
def test_wrong_ca_and_wrong_san_fail_closed(pki):
    """IMGBM_UT_287: A server not issued by the CA, or without the host in its SAN, fails."""
    tmp, ca, serve = pki
    other = _make_ca(tmp, "unrelated-ca")
    server = serve(_make_leaf(tmp, "ps", ca))
    with pytest.raises(TlsTrustError, match="not trusted"):
        pstls.verify_powerscale(_url(server), str(other[1]))
    wrong_san = serve(_make_leaf(tmp, "ps2", ca, san="DNS:other-host.invalid"))
    with pytest.raises(TlsTrustError, match="mismatch"):
        pstls.verify_powerscale(_url(wrong_san), str(ca[1]))


@needs_openssl
def test_tls13_only_server_is_rejected_for_ipxe(pki):
    """IMGBM_UT_288: A server that refuses TLS 1.2 verifies on the OIM, but iPXE could not boot."""
    tmp, ca, serve = pki
    server = serve(_make_leaf(tmp, "ps", ca), min_version=ssl.TLSVersion.TLSv1_3)
    with pytest.raises(TlsTrustError, match="does not negotiate TLS 1.2"):
        pstls.verify_powerscale(_url(server), str(ca[1]))


@needs_openssl
def test_tls12_server_without_an_ipxe_cipher_is_rejected(pki):
    """IMGBM_UT_289: TLS 1.2 offering only ChaCha20 (not implemented by iPXE) is rejected."""
    tmp, ca, serve = pki
    server = serve(_make_leaf(tmp, "ps", ca), max_version=ssl.TLSVersion.TLSv1_2,
                   ciphers="ECDHE-RSA-CHACHA20-POLY1305")
    with pytest.raises(TlsTrustError):
        pstls.verify_powerscale(_url(server), str(ca[1]))


@needs_openssl
def test_rsa_pss_signed_server_certificate_is_rejected_for_ipxe(pki):
    """IMGBM_UT_290: iPXE cannot verify RSA-PSS; the OIM catches it before a node boots."""
    tmp, ca, serve = pki
    server = serve(_make_leaf(tmp, "ps", ca, sigopt=("-sigopt", "rsa_padding_mode:pss")))
    with pytest.raises(TlsTrustError, match="RSA-PSS"):
        pstls.verify_powerscale(_url(server), str(ca[1]))


@needs_openssl
def test_ecdsa_p256_chain_is_accepted(pki):
    """IMGBM_UT_291: ECDSA P-256 CA and server keys are usable by iPXE."""
    tmp, _, serve = pki
    ec = ("-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256")
    ca = _make_ca(tmp, "ps-ec-ca", key_alg=ec)
    server = serve(_make_leaf(tmp, "ps-ec", ca, key_alg=ec))
    assert "ECDSA" in pstls.verify_powerscale(_url(server), str(ca[1]))["ipxe_cipher"]


@needs_openssl
def test_hostname_endpoint_warns_about_dns_for_booting_nodes(pki):
    """IMGBM_UT_292: A host name verifies but warns that nodes must resolve it at boot."""
    tmp, ca, serve = pki
    server = serve(_make_leaf(tmp, "ps", ca, san=f"DNS:{NAME}"))
    result = pstls.verify_powerscale(_url(server, NAME), str(ca[1]))
    assert not result["host_is_ip"]
    assert any("DNS server handed out by DHCP" in w for w in result["warnings"])


@needs_openssl
def test_group_writable_ca_file_is_rejected(pki):
    """IMGBM_UT_293: A trust file writable by group or others is refused."""
    _, ca, _ = pki
    ca[1].chmod(0o664)
    with pytest.raises(TlsTrustError, match="writable by group or others"):
        pstls.load_powerscale_ca(str(ca[1]))


# ─── L1 schema and L2 validator ──────────────────────────────────────────────


def _schema():
    return json.loads((_MODULE_UTILS / "input_validation" / "schema" / "image_build_config.json")
                      .read_text(encoding="utf-8"))


def _config(**s3):
    return {"repo_manager_output_path": "", "functional_groups_source": "config",
            "s3_configurations": s3,
            "build_image": {"max_parallel": 0, "build_timeout": 7200, "force_rebuild": False,
                            "backup_s3_images": False, "repo_ssl_verify": True}}


_PS = "https://powerscale.example:9021"


@pytest.mark.parametrize("s3, valid", [
    ({"provider": "minio", "endpoint_url": ""}, True),
    ({"provider": "minio", "endpoint_url": "", "ca_cert_path": ""}, True),
    ({"provider": "minio", "endpoint_url": "", "ca_cert_path": "/etc/ca.pem"}, False),
    ({"provider": "powerscale", "endpoint_url": _PS, "ca_cert_path": "/etc/ps.pem"}, True),
    ({"provider": "powerscale", "endpoint_url": _PS + "/", "ca_cert_path": "/etc/ps.pem"}, True),
    ({"provider": "powerscale", "endpoint_url": _PS}, False),
    ({"provider": "powerscale", "endpoint_url": _PS, "ca_cert_path": ""}, False),
    ({"provider": "powerscale", "endpoint_url": _PS, "ca_cert_path": "ps.pem"}, False),
    ({"provider": "powerscale", "endpoint_url": "http://powerscale.example:9020",
      "ca_cert_path": "/etc/ps.pem"}, False),
    ({"provider": "powerscale", "endpoint_url": _PS + "/boot", "ca_cert_path": "/etc/ps.pem"}, False),
])
def test_schema_requires_https_and_ca_for_powerscale(s3, valid):
    """IMGBM_UT_294: PowerScale needs https:// and an absolute ca_cert_path; MinIO needs neither."""
    errors = list(jsonschema.Draft202012Validator(_schema()).iter_errors(_config(**s3)))
    assert (not errors) == valid, [e.message for e in errors]


@needs_openssl
def test_validator_checks_the_ca_file_without_network(tmp_path):
    """IMGBM_UT_295: L2 accepts a CA file and rejects a leaf, a missing file, HTTP and no CA."""
    ca = _make_ca(tmp_path, "ps-ca")
    leaf = _make_leaf(tmp_path, "ps", ca)
    good = _config(provider="powerscale", endpoint_url=_PS, ca_cert_path=str(ca[1]))
    assert validator.validate(good) == []
    as_leaf = _config(provider="powerscale", endpoint_url=_PS, ca_cert_path=str(leaf[1]))
    assert any("CA certificate is required" in e for e in validator.validate(as_leaf))
    missing = _config(provider="powerscale", endpoint_url=_PS,
                      ca_cert_path=str(tmp_path / "absent.pem"))
    assert any("not found" in e for e in validator.validate(missing))
    plain = _config(provider="powerscale", endpoint_url="http://powerscale.example:9020",
                    ca_cert_path=str(ca[1]))
    assert any("must be" in e and "https://" in e for e in validator.validate(plain))
    no_ca = _config(provider="powerscale", endpoint_url=_PS)
    assert any("ca_cert_path is required" in e for e in validator.validate(no_ca))
    assert validator.validate(_config(provider="minio", endpoint_url="")) == []


def test_shipped_input_template_declares_an_empty_ca_for_minio():
    """IMGBM_UT_296: The shipped image_build_config.yml has an empty ca_cert_path for MinIO."""
    config = yaml.safe_load((_IBM / "input" / "image_build_config.yml").read_text(encoding="utf-8"))
    assert config["s3_configurations"] == {"provider": "minio", "endpoint_url": "", "ca_cert_path": ""}


@needs_openssl
def test_ca_close_to_expiry_is_reported(pki):
    """IMGBM_UT_297: A CA that expires within 30 days verifies but is reported."""
    tmp, _, serve = pki
    key, crt = tmp / "short.key", tmp / "short.crt"
    _run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "10",
         "-subj", "/CN=short-ca", "-keyout", str(key), "-out", str(crt),
         "-addext", "basicConstraints=critical,CA:TRUE")
    crt.chmod(0o644)
    server = serve(_make_leaf(tmp, "ps", (key, crt)))
    warnings = pstls.verify_powerscale(_url(server), str(crt))["warnings"]
    assert any("expires on" in w for w in warnings)
