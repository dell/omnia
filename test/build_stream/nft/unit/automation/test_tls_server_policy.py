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

# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-CRYPTO-001.5, CG-CERT-001.5
# ****

"""TLS server policy of the BSM listener and the hosted GitLab NGINX.

TLS 1.2 is limited to forward-secret AEAD suites (CG-CRYPTO-001.5); uvicorn's
default cipher string offered only CBC/SHA-1 suites on TLS 1.2.
"""

import re
import shutil
import socket
import ssl
import subprocess  # nosec B404 - runs openssl with fixed arguments
import threading
from pathlib import Path

import jinja2
import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).parents[5]
BS = ROOT / "src" / "build_stream"
HOSTED = BS / "roles" / "hosted_gitlab"
CONTAINERFILE = BS / "containers" / "omnia_build_stream" / "Containerfile"
AEAD_SUITE = re.compile(r"^ECDHE-(RSA|ECDSA)-(AES(128|256)-GCM-SHA(256|384)|CHACHA20-POLY1305)$")


def _containerfile_ciphers():
    text = CONTAINERFILE.read_text(encoding="utf-8")
    return re.search(r"^ENV SSL_CIPHERS=(\S+)$", text, re.MULTILINE).group(1)


def test_bsm_listener_gets_only_aead_tls12_suites():
    """GIVEN the Containerfile THEN uvicorn is started with a forward-secret AEAD list.

    The multi-bind launcher (ER-BSM-006 FR-1.1) passes SSL_CIPHERS to uvicorn and
    refuses to start without it, so uvicorn's CBC/SHA-1 default is never used.
    """
    ciphers = _containerfile_ciphers()
    assert all(AEAD_SUITE.match(suite) for suite in ciphers.split(":")), ciphers
    assert "/usr/local/lib/omnia/bsm_serve.py" in CONTAINERFILE.read_text(encoding="utf-8")
    launcher = (CONTAINERFILE.parent / "bsm_serve.py").read_text(encoding="utf-8")
    assert 'ssl_ciphers=tls["SSL_CIPHERS"]' in launcher
    assert '"SSL_CIPHERS"' in launcher and "DEFAULT_CIPHERS" not in launcher


def test_gitlab_nginx_serves_only_modern_tls():
    """GIVEN gitlab.rb THEN NGINX allows TLS 1.2+, AEAD suites and sends HSTS."""
    role_vars = yaml.safe_load((HOSTED / "vars" / "main.yml").read_text(encoding="utf-8"))
    template = (HOSTED / "templates" / "gitlab.rb.j2").read_text(encoding="utf-8")
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    rendered = env.from_string(template).render(
        ansible_managed="", gitlab_https_port=443, gitlab_external_url_computed="https://gl",
        gitlab_ssl_dir="/etc/gitlab/ssl", gitlab_host="gl", gitlab_ssh_port=22,
        gitlab_disable_prometheus=True, gitlab_puma_workers=2, gitlab_sidekiq_concurrency=5,
        **{k: v for k, v in role_vars.items() if k.startswith("gitlab_nginx_")},
    )
    assert "gitlab_rails['nginx']['ssl_protocols'] = 'TLSv1.2 TLSv1.3'" in rendered
    ciphers = re.search(r"\['nginx'\]\['ssl_ciphers'\] = '([^']+)'", rendered).group(1)
    assert all(AEAD_SUITE.match(suite) for suite in ciphers.split(":")), ciphers
    assert "gitlab_rails['nginx']['hsts_max_age'] = 63072000" in rendered
    assert "gitlab_rails['nginx']['hsts_include_subdomains'] = true" in rendered


@pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl is required")
class TestBsmListener:
    """The uvicorn TLS context built from the Containerfile cipher list."""

    @pytest.fixture
    def listener(self, tmp_path):
        """Return (server context, CA file) for a self-signed localhost certificate."""
        config = pytest.importorskip("uvicorn.config")
        cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
        subprocess.run(  # nosec B603 - fixed openssl argv
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
             "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
             "-keyout", str(key), "-out", str(cert)],
            check=True, capture_output=True, timeout=120,
        )
        context = config.create_ssl_context(
            str(cert), str(key), None, config.SSL_PROTOCOL_VERSION, ssl.CERT_NONE, None,
            _containerfile_ciphers(),
        )
        return context, cert

    @staticmethod
    def _connect(server_ctx, cafile, suite):
        """Serve once; connect with TLS 1.2 offering only ``suite``; return the version."""
        sock = socket.create_server(("127.0.0.1", 0))

        def serve():
            conn, _ = sock.accept()
            try:
                with server_ctx.wrap_socket(conn, server_side=True):
                    pass
            except (ssl.SSLError, OSError):
                pass

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        client = ssl.create_default_context(cafile=str(cafile))
        client.maximum_version = ssl.TLSVersion.TLSv1_2
        client.set_ciphers(suite)
        try:
            with socket.create_connection(sock.getsockname(), timeout=10) as raw:
                with client.wrap_socket(raw, server_hostname="localhost") as tls:
                    return tls.version()
        finally:
            thread.join(timeout=10)
            sock.close()

    def test_aead_client_connects_on_tls12(self, listener):
        """GIVEN a TLS 1.2 client offering an AEAD suite THEN the handshake succeeds."""
        assert self._connect(*listener, "ECDHE-RSA-AES256-GCM-SHA384") == "TLSv1.2"

    def test_cbc_sha1_client_is_refused(self, listener):
        """GIVEN a TLS 1.2 client offering only CBC/SHA-1 THEN the handshake is refused."""
        with pytest.raises(ssl.SSLError):
            self._connect(*listener, "ECDHE-RSA-AES128-SHA")
