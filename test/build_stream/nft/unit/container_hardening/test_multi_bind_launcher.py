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

"""Multi-bind launcher of the API image (ER-BSM-006 FR-1.1, HLD D1)."""

import importlib.util
import re
import socket
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

LAUNCHER = (
    Path(__file__).parents[5] / "src" / "build_stream" / "containers"
    / "omnia_build_stream" / "bsm_serve.py"
)
CONTAINERFILE = LAUNCHER.parent / "Containerfile"


@pytest.fixture(name="serve", scope="module")
def fixture_serve():
    spec = importlib.util.spec_from_file_location("bsm_serve", LAUNCHER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _ipv6_loopback_available() -> bool:
    if not socket.has_ipv6:
        return False
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as probe:
            probe.bind(("::1", 0))
        return True
    except OSError:
        return False


def test_containerfile_starts_the_multi_bind_launcher():
    """HLD D1: the image runs bsm_serve.py, which binds every address in HOSTS."""
    text = CONTAINERFILE.read_text(encoding="utf-8")
    assert "COPY bsm_serve.py /usr/local/lib/omnia/bsm_serve.py" in text
    entrypoint = re.search(r"^ENTRYPOINT (.+)$", text, re.M).group(1)
    assert "/usr/local/lib/omnia/bsm_serve.py" in entrypoint
    assert "--host" not in entrypoint


class TestListenSettings:
    """HOSTS and PORT parsing."""

    def test_hosts_list_is_split_and_deduplicated(self, serve):
        """GIVEN HOSTS with both families THEN each address is bound once, in order."""
        assert serve.listen_hosts({"HOSTS": "0.0.0.0, ::,0.0.0.0"}) == ["0.0.0.0", "::"]

    def test_equal_ipv6_spellings_are_one_address(self, serve):
        """GIVEN one IPv6 address written two ways THEN it is bound once, in canonical form."""
        assert serve.listen_hosts({"HOSTS": "fd00::1,FD00:0::1,0:0::0"}) == ["fd00::1", "::"]

    def test_host_is_the_fallback(self, serve):
        """GIVEN only HOST (older quadlet) THEN that single address is used."""
        assert serve.listen_hosts({"HOST": "0.0.0.0"}) == ["0.0.0.0"]

    def test_missing_hosts_is_an_error(self, serve):
        """GIVEN neither HOSTS nor HOST THEN the launcher refuses to start."""
        with pytest.raises(ValueError, match="HOSTS or HOST"):
            serve.listen_hosts({})

    @pytest.mark.parametrize("value", ["", "abc", "0", "70000"])
    def test_invalid_port_is_an_error(self, serve, value):
        """GIVEN a missing, non-numeric or out-of-range PORT THEN the launcher refuses to start."""
        with pytest.raises(ValueError, match="PORT"):
            serve.listen_port({"PORT": value})

    def test_valid_port(self, serve):
        """GIVEN a valid PORT THEN it is returned as an integer."""
        assert serve.listen_port({"PORT": "8010"}) == 8010

    def test_tls_settings_are_required(self, serve):
        """GIVEN no SSL_CIPHERS THEN the launcher refuses to start instead of using uvicorn's default."""
        with pytest.raises(ValueError, match="SSL_CIPHERS"):
            serve.tls_settings({"SSL_CERTFILE": "/c.pem", "SSL_KEYFILE": "/k.pem"})

    def test_tls_settings_pass_through(self, serve):
        """GIVEN all TLS variables THEN they are returned unchanged."""
        env = {"SSL_CERTFILE": "/c.pem", "SSL_KEYFILE": "/k.pem", "SSL_CIPHERS": "ECDHE-RSA-AES256-GCM-SHA384"}
        assert serve.tls_settings(env) == env


class TestBindSockets:
    """One socket per address; IPv6 sockets are IPv6-only."""

    def test_ipv4_socket_binds(self, serve):
        """GIVEN an IPv4 address THEN an AF_INET socket is bound."""
        sock = serve.bind_socket("127.0.0.1", 0)
        try:
            assert sock.family == socket.AF_INET
        finally:
            sock.close()

    @pytest.mark.skipif(not _ipv6_loopback_available(), reason="IPv6 loopback not available")
    def test_ipv4_and_ipv6_share_a_port(self, serve):
        """GIVEN IPv4 and IPv6 listen addresses THEN both bind the same port side by side."""
        first = serve.bind_socket("127.0.0.1", 0)
        port = first.getsockname()[1]
        try:
            second = serve.bind_socket("::1", port)
            try:
                assert second.family == socket.AF_INET6
                assert second.getsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY) == 1
            finally:
                second.close()
        finally:
            first.close()

    def test_bind_failure_names_the_address_and_port(self, serve):
        """GIVEN an address that cannot be bound THEN the error names it and the port."""
        holder = serve.bind_socket("127.0.0.1", 0)
        port = holder.getsockname()[1]
        try:
            holder.listen(1)
            with pytest.raises(OSError, match=rf"cannot listen on 192\.0\.2\.1 port {port}"):
                serve.bind_socket("192.0.2.1", port)
        finally:
            holder.close()
