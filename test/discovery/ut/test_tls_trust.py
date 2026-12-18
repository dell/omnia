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

"""Unit tests for the common TLS trust design: a CA certificate or a pinned leaf.

Certificates are generated with the openssl CLI and served by a real local TLS
server, so every verification below is an actual handshake.
"""

# pylint: disable=missing-function-docstring,missing-class-docstring,redefined-outer-name,protected-access,too-few-public-methods

import http.server
import importlib.util
import shutil
import ssl
import subprocess
import threading
from pathlib import Path
from unittest import mock

import pytest
import requests

SRC = Path(__file__).resolve().parents[3] / "src" / "discovery" / "plugins"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tls = _load("tls_trust_ut", SRC / "module_utils" / "tls_trust.py")

pytestmark = pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl CLI required")

HOST = "127.0.0.1"


def _run(*args, **kwargs):
    subprocess.run(args, check=True, capture_output=True, **kwargs)


def _make_ca(tmp, name, cn="Test Root CA"):
    key, crt = tmp / f"{name}.key", tmp / f"{name}.crt"
    _run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key),
         "-out", str(crt), "-subj", f"/CN={cn}", "-days", "30",
         "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=keyCertSign,cRLSign")
    return key, crt


def _make_leaf(tmp, name, ca=None, san="IP:127.0.0.1", days=30, window=None, eku="serverAuth"):
    """Leaf signed by ca=(key, crt), or self-signed when ca is None. window=(start,end) as YYYYMMDDHHMMSSZ."""
    key, csr, crt = tmp / f"{name}.key", tmp / f"{name}.csr", tmp / f"{name}.crt"
    ext = tmp / f"{name}.ext"
    lines = ["basicConstraints=CA:FALSE", f"subjectAltName={san}"]
    if eku:
        lines.append(f"extendedKeyUsage={eku}")
    ext.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _run("openssl", "req", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(csr),
         "-subj", f"/CN={name}")
    dates = ["-not_before", window[0], "-not_after", window[1]] if window else ["-days", str(days)]
    if ca:
        _run("openssl", "x509", "-req", "-in", str(csr), "-CA", str(ca[1]), "-CAkey", str(ca[0]),
             "-CAcreateserial", "-out", str(crt), "-extfile", str(ext), *dates)
    else:
        _run("openssl", "x509", "-req", "-in", str(csr), "-signkey", str(key), "-out", str(crt),
             "-extfile", str(ext), *dates)
    return key, crt


class _Server:
    """A TLS server that counts the HTTP requests (credentials) it receives."""

    def __init__(self, key, crt, chain=None):
        self.requests = 0
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                outer.requests += 1
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")

            do_POST = do_GET

            def log_message(self, *_args):
                pass

        self.httpd = http.server.HTTPServer((HOST, 0), Handler)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(str(chain or crt), str(key))
        self.httpd.socket = ctx.wrap_socket(self.httpd.socket, server_side=True,
                                            do_handshake_on_connect=True)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture()
def pki(tmp_path):
    ca = _make_ca(tmp_path, "lab-ca")
    leaf = _make_leaf(tmp_path, "ome", ca)
    servers = []

    def serve(key_crt):
        server = _Server(*key_crt)
        servers.append(server)
        return server

    yield tmp_path, ca, leaf, serve
    for server in servers:
        server.close()


def _verify(server, path, entity="OME"):
    material = tls.load_trust_material(str(path), entity)
    return tls.verify_server(HOST, material, entity, port=server.port)


# ─── Positive ────────────────────────────────────────────────────────────────


class TestDetection:
    def test_a_root_ca_is_detected_as_ca(self, pki):
        _, ca, _, _ = pki
        assert tls.load_trust_material(str(ca[1]), "OME").kind == tls.KIND_CA

    def test_a_server_certificate_is_detected_as_leaf(self, pki):
        _, _, leaf, _ = pki
        assert tls.load_trust_material(str(leaf[1]), "OME").kind == tls.KIND_LEAF

    def test_a_ca_bundle_is_a_ca(self, pki):
        tmp, ca, _, _ = pki
        other = _make_ca(tmp, "other-ca", "Other CA")
        bundle = tmp / "bundle.pem"
        bundle.write_text(ca[1].read_text() + other[1].read_text(), encoding="utf-8")
        assert tls.load_trust_material(str(bundle), "OME").kind == tls.KIND_CA


class TestPositive:
    def test_valid_root_ca(self, pki):
        _, ca, leaf, serve = pki
        assert _verify(serve(leaf), ca[1]) == tls.KIND_CA

    def test_valid_matching_leaf_without_the_ca(self, pki):
        _, _, leaf, serve = pki
        assert _verify(serve(leaf), leaf[1]) == tls.KIND_LEAF

    def test_self_signed_leaf_pinned(self, pki):
        tmp, _, _, serve = pki
        own = _make_leaf(tmp, "selfsigned")
        assert _verify(serve(own), own[1]) == tls.KIND_LEAF

    @pytest.mark.parametrize("which", ["ca", "leaf"])
    def test_https_requests_through_the_adapter(self, pki, which):
        _, ca, leaf, serve = pki
        server = serve(leaf)
        material = tls.load_trust_material(str((ca if which == "ca" else leaf)[1]), "OME")
        tls.verify_server(HOST, material, "OME", port=server.port)
        session = requests.Session()
        session.verify = material.path
        session.mount("https://", tls.make_adapter(material))
        assert session.get(f"https://{HOST}:{server.port}/x", timeout=5).text == "ok"

    def test_existing_ca_based_verification_still_works_with_plain_requests(self, pki):
        _, ca, leaf, serve = pki
        server = serve(leaf)
        assert requests.get(f"https://{HOST}:{server.port}/x", verify=str(ca[1]), timeout=5).text == "ok"


# ─── Negative: certificate input ─────────────────────────────────────────────


class TestCaBundleValidity:
    def _bundle(self, tmp, *certs):
        path = tmp / "bundle.pem"
        path.write_text("".join(c.read_text() for c in certs), encoding="utf-8")
        return str(path)

    def _old_ca(self, tmp, name):
        key, crt = tmp / f"{name}.key", tmp / f"{name}.crt"
        _run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key),
             "-out", str(crt), "-subj", f"/CN={name}", "-not_before", "20150101000000Z",
             "-not_after", "20160101000000Z", "-addext", "basicConstraints=critical,CA:TRUE")
        return key, crt

    def test_an_expired_member_is_skipped_when_a_valid_ca_remains(self, pki):
        tmp, ca, leaf, serve = pki
        old = self._old_ca(tmp, "legacy-root")
        material = tls.load_trust_material(self._bundle(tmp, old[1], ca[1]), "OME")
        assert material.kind == tls.KIND_CA
        assert len(material.certs_pem) == 1 and len(material.skipped) == 1
        assert "expired" in material.skipped[0]
        assert tls.verify_server(HOST, material, "OME", port=serve(leaf).port) == tls.KIND_CA

    def test_a_bundle_with_no_valid_ca_is_rejected(self, pki):
        tmp, _, _, _ = pki
        old = self._old_ca(tmp, "legacy-root2")
        with pytest.raises(tls.TlsTrustError, match="no usable CA certificate.*has expired"):
            tls.load_trust_material(self._bundle(tmp, old[1]), "OME")

    def test_an_expired_pinned_leaf_stays_strict(self, pki):
        tmp, ca, _, _ = pki
        old = _make_leaf(tmp, "oldleaf", ca, window=("20200101000000Z", "20200102000000Z"))
        with pytest.raises(tls.TlsTrustError, match="has expired"):
            tls.load_trust_material(str(old[1]), "OME")

    def test_an_intermediate_only_file_is_not_accepted_as_a_root(self, pki):
        tmp, ca, _, serve = pki
        inter_key, inter_crt = tmp / "inter.key", tmp / "inter.crt"
        csr, ext = tmp / "inter.csr", tmp / "inter.ext"
        ext.write_text("basicConstraints=critical,CA:TRUE\nkeyUsage=keyCertSign\n", encoding="utf-8")
        _run("openssl", "req", "-newkey", "rsa:2048", "-nodes", "-keyout", str(inter_key),
             "-out", str(csr), "-subj", "/CN=Intermediate")
        _run("openssl", "x509", "-req", "-in", str(csr), "-CA", str(ca[1]), "-CAkey", str(ca[0]),
             "-CAcreateserial", "-out", str(inter_crt), "-extfile", str(ext), "-days", "30")
        leaf = _make_leaf(tmp, "viainter", (inter_key, inter_crt))
        server = serve(leaf)
        with pytest.raises(tls.TlsTrustError, match="incorrect Root CA certificate"):
            _verify(server, inter_crt)


class TestInputErrors:
    @pytest.mark.parametrize("value", ["", "  ", None])
    def test_missing_path(self, value):
        with pytest.raises(tls.TlsTrustError, match="certificate path is required"):
            tls.load_trust_material(value, "OME")

    def test_file_not_found(self, tmp_path):
        with pytest.raises(tls.TlsTrustError, match="not found"):
            tls.load_trust_material(str(tmp_path / "none.crt"), "OME")

    def test_not_readable(self, tmp_path):
        path = tmp_path / "x.crt"
        path.write_text("x", encoding="utf-8")
        with mock.patch("builtins.open", side_effect=PermissionError):
            with pytest.raises(tls.TlsTrustError, match="not readable"):
                tls.load_trust_material(str(path), "OME")

    def test_invalid_format(self, tmp_path):
        path = tmp_path / "x.crt"
        path.write_text("hello", encoding="utf-8")
        with pytest.raises(tls.TlsTrustError, match="invalid certificate format"):
            tls.load_trust_material(str(path), "OME")

    def test_corrupt_pem_block(self, tmp_path):
        path = tmp_path / "x.crt"
        path.write_text("-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n", encoding="utf-8")
        with pytest.raises(tls.TlsTrustError, match="invalid certificate format"):
            tls.load_trust_material(str(path), "OME")

    def test_mixed_chain_is_ambiguous(self, pki):
        tmp, ca, leaf, _ = pki
        bundle = tmp / "chain.pem"
        bundle.write_text(leaf[1].read_text() + ca[1].read_text(), encoding="utf-8")
        with pytest.raises(tls.TlsTrustError, match="ambiguous certificate bundle"):
            tls.load_trust_material(str(bundle), "OME")

    def test_several_leaves_are_unsupported(self, pki):
        tmp, ca, leaf, _ = pki
        second = _make_leaf(tmp, "second", ca)
        bundle = tmp / "leaves.pem"
        bundle.write_text(leaf[1].read_text() + second[1].read_text(), encoding="utf-8")
        with pytest.raises(tls.TlsTrustError, match="unsupported certificate bundle"):
            tls.load_trust_material(str(bundle), "OME")

    def test_expired_certificate(self, pki):
        tmp, ca, _, _ = pki
        old = _make_leaf(tmp, "old", ca, window=("20200101000000Z", "20200102000000Z"))
        with pytest.raises(tls.TlsTrustError, match="has expired"):
            tls.load_trust_material(str(old[1]), "OME")

    def test_certificate_not_yet_valid(self, pki):
        tmp, ca, _, _ = pki
        future = _make_leaf(tmp, "future", ca, window=("20990101000000Z", "20990102000000Z"))
        with pytest.raises(tls.TlsTrustError, match="not yet valid"):
            tls.load_trust_material(str(future[1]), "OME")

    def test_leaf_without_server_auth(self, pki):
        tmp, ca, _, _ = pki
        client_only = _make_leaf(tmp, "clientonly", ca, eku="clientAuth")
        with pytest.raises(tls.TlsTrustError, match="server authentication"):
            tls.load_trust_material(str(client_only[1]), "OME")


# ─── Negative: server verification ───────────────────────────────────────────


class TestServerVerification:
    def test_incorrect_root_ca(self, pki):
        tmp, _, leaf, serve = pki
        wrong = _make_ca(tmp, "wrong-ca", "Wrong CA")
        server = serve(leaf)
        with pytest.raises(tls.TlsTrustError, match="incorrect Root CA certificate"):
            _verify(server, wrong[1])
        assert server.requests == 0

    def test_incorrect_pinned_leaf(self, pki):
        tmp, ca, leaf, serve = pki
        other_leaf = _make_leaf(tmp, "other", ca)
        server = serve(leaf)
        with pytest.raises(tls.TlsTrustError, match="incorrect pinned leaf certificate"):
            _verify(server, other_leaf[1])
        assert server.requests == 0

    def test_certificate_replaced_on_the_server(self, pki):
        tmp, ca, leaf, serve = pki
        replaced = _make_leaf(tmp, "replacement", ca)
        server = serve(replaced)
        with pytest.raises(tls.TlsTrustError, match="incorrect pinned leaf certificate"):
            _verify(server, leaf[1])

    def test_pinned_expired_server_certificate_is_rejected_at_the_server(self, pki):
        tmp, _, _, serve = pki
        old = _make_leaf(tmp, "oldsrv", window=("20200101000000Z", "20200102000000Z"))
        server = serve(old)
        pem = old[1].read_text()
        material = tls.TrustMaterial(str(old[1]), tls.KIND_LEAF, [ssl.PEM_cert_to_DER_cert(pem)], [pem])
        with pytest.raises(tls.TlsTrustError, match="has expired"):
            tls.verify_server(HOST, material, "OME", port=server.port)

    def test_ip_san_mismatch(self, pki):
        tmp, ca, _, serve = pki
        other_ip = _make_leaf(tmp, "otherip", ca, san="IP:10.9.9.9")
        server = serve(other_ip)
        for trust in (ca[1], other_ip[1]):
            with pytest.raises(tls.TlsTrustError, match="IP SAN mismatch"):
                _verify(server, trust)
        assert server.requests == 0

    def test_hostname_mismatch(self, pki):
        tmp, ca, _, serve = pki
        named = _make_leaf(tmp, "named", ca, san="DNS:ome.example.com")
        server = serve(named)
        material = tls.load_trust_material(str(ca[1]), "OME")
        context = tls.build_ssl_context(material)
        with pytest.raises(ssl.SSLCertVerificationError) as raised:
            import socket
            with socket.create_connection((HOST, server.port), timeout=5) as sock:
                context.wrap_socket(sock, server_hostname="other.example.com")
        assert "match" in str(raised.value).lower() or raised.value.verify_code == 62

    def test_tls_handshake_failure(self, pki):
        _, ca, _, _ = pki
        plain = http.server.HTTPServer((HOST, 0), http.server.BaseHTTPRequestHandler)
        threading.Thread(target=plain.serve_forever, daemon=True).start()
        try:
            material = tls.load_trust_material(str(ca[1]), "OME")
            with pytest.raises(tls.TlsTrustError, match="handshake"):
                tls.verify_server(HOST, material, "OME", port=plain.server_address[1])
        finally:
            plain.shutdown()
            plain.server_close()

    def test_unreachable_server(self, pki):
        _, ca, _, _ = pki
        material = tls.load_trust_material(str(ca[1]), "OME")
        with pytest.raises(tls.TlsTrustError, match="could not connect"):
            tls.verify_server(HOST, material, "OME", port=1, timeout=2)

    def test_adapter_rejects_a_replaced_certificate(self, pki):
        tmp, ca, leaf, serve = pki
        server = serve(_make_leaf(tmp, "replacement2", ca))
        material = tls.load_trust_material(str(leaf[1]), "OME")
        session = requests.Session()
        session.verify = material.path
        session.mount("https://", tls.make_adapter(material))
        with pytest.raises(requests.exceptions.SSLError):
            session.get(f"https://{HOST}:{server.port}/x", timeout=5)
        assert server.requests == 0


# ─── Immutability: the inspected trust material is what every request uses ───


class TestTrustMaterialIsImmutable:
    @pytest.mark.parametrize("which", ["ca", "leaf"])
    @pytest.mark.parametrize("swap", ["other_cert", "garbage", "deleted"])
    def test_replacing_the_file_after_loading_does_not_change_the_trust(self, pki, which, swap):
        tmp, ca, leaf, serve = pki
        server = serve(leaf)
        path = (ca if which == "ca" else leaf)[1]
        material = tls.load_trust_material(str(path), "OME")
        if swap == "other_cert":
            other = _make_ca(tmp, "attacker-ca", "Attacker CA")
            path.write_text(other[1].read_text(), encoding="utf-8")
        elif swap == "garbage":
            path.write_text("not a certificate", encoding="utf-8")
        else:
            path.unlink()
        assert tls.verify_server(HOST, material, "OME", port=server.port) == material.kind
        session = requests.Session()
        session.verify = True
        session.mount("https://", tls.make_adapter(material))
        assert session.get(f"https://{HOST}:{server.port}/x", timeout=5).text == "ok"

    def test_a_replaced_file_does_not_make_an_attacker_certificate_trusted(self, pki):
        tmp, ca, leaf, serve = pki
        attacker = _make_leaf(tmp, "attacker", _make_ca(tmp, "atk-ca", "Atk CA"))
        server = serve(attacker)
        material = tls.load_trust_material(str(leaf[1]), "OME")
        leaf[1].write_text(attacker[1].read_text(), encoding="utf-8")
        with pytest.raises(tls.TlsTrustError, match="incorrect pinned leaf certificate"):
            tls.verify_server(HOST, material, "OME", port=server.port)
        session = requests.Session()
        session.mount("https://", tls.make_adapter(material))
        with pytest.raises(requests.exceptions.SSLError):
            session.get(f"https://{HOST}:{server.port}/x", timeout=5)
        assert server.requests == 0

    def test_requests_defaults_and_environment_cannot_widen_the_trust(self, pki, monkeypatch):
        tmp, ca, leaf, serve = pki
        other_ca = _make_ca(tmp, "env-ca", "Env CA")
        monkeypatch.setenv("REQUESTS_CA_BUNDLE", str(other_ca[1]))
        monkeypatch.setenv("SSL_CERT_FILE", str(ca[1]))
        server = serve(leaf)
        material = tls.load_trust_material(str(other_ca[1]), "OME")
        session = requests.Session()
        session.mount("https://", tls.make_adapter(material))
        with pytest.raises(requests.exceptions.SSLError):
            session.get(f"https://{HOST}:{server.port}/x", timeout=5)
        assert server.requests == 0


class TestTrustFilePermissions:
    @pytest.mark.parametrize("mode", [0o664, 0o666, 0o646])
    def test_a_file_writable_by_group_or_others_is_rejected(self, pki, mode):
        _, ca, _, _ = pki
        ca[1].chmod(mode)
        with pytest.raises(tls.TlsTrustError, match="writable by group or others"):
            tls.load_trust_material(str(ca[1]), "OME")

    @pytest.mark.parametrize("mode", [0o644, 0o600, 0o640])
    def test_a_file_not_writable_by_unprivileged_users_is_accepted(self, pki, mode):
        _, ca, _, _ = pki
        ca[1].chmod(mode)
        assert tls.load_trust_material(str(ca[1]), "OME").kind == tls.KIND_CA
