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
"""
Start the Build Stream API on every listen address (ER-BSM-006 FR-1.1, HLD D1).

A single ``uvicorn --host`` binds one socket, so the API could not serve IPv4
and IPv6 at once. This launcher binds one socket per address in ``HOSTS``
(comma-separated; ``HOST`` is the fallback) and hands all of them to one
uvicorn server. An IPv6 socket is IPv6-only, so ``0.0.0.0`` and ``::`` bind
side by side on the same port. The host-side address set is enforced by the
Quadlet PublishPort entries; this process only listens inside the container.
"""

import ipaddress
import os
import socket
import sys
from typing import List, Mapping

# The Containerfile sets SSL_CIPHERS to forward-secret AEAD suites
# (CG-CRYPTO-001.5); uvicorn's own default offers CBC/SHA-1 on TLS 1.2, so a
# missing value fails the start instead of falling back to it.
TLS_ENV = ("SSL_CERTFILE", "SSL_KEYFILE", "SSL_CIPHERS")


def _canonical(host: str) -> str:
    """Return an address literal in canonical form, so fd00::1 and FD00:0::1 are one address."""
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return host


def listen_hosts(env: Mapping[str, str]) -> List[str]:
    """Return the listen addresses from HOSTS (or HOST), without duplicates."""
    raw = env.get("HOSTS") or env.get("HOST") or ""
    hosts = [_canonical(host.strip()) for host in raw.split(",") if host.strip()]
    if not hosts:
        raise ValueError("HOSTS or HOST environment variable is required")
    return list(dict.fromkeys(hosts))


def listen_port(env: Mapping[str, str]) -> int:
    """Return the listen port from PORT."""
    raw = env.get("PORT", "")
    try:
        port = int(raw)
    except ValueError as exc:
        raise ValueError(f"PORT environment variable must be an integer, got: {raw!r}") from exc
    if not 1 <= port <= 65535:
        raise ValueError(f"PORT environment variable must be between 1 and 65535, got: {port}")
    return port


def tls_settings(env: Mapping[str, str]) -> Mapping[str, str]:
    """Return the TLS certificate, key and cipher list; each is required."""
    missing = [name for name in TLS_ENV if not (env.get(name) or "").strip()]
    if missing:
        raise ValueError(f"{', '.join(missing)} environment variable is required for HTTPS")
    return {name: env[name] for name in TLS_ENV}


def bind_socket(host: str, port: int) -> socket.socket:
    """Bind one TCP socket; an IPv6 socket accepts IPv6 only."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if family == socket.AF_INET6:
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        sock.bind((host, port))
    except OSError as exc:
        sock.close()
        raise OSError(f"cannot listen on {host} port {port}: {exc}") from exc
    sock.set_inheritable(True)
    return sock


def build_config(tls: Mapping[str, str], port: int):
    """Return the uvicorn configuration of the API."""
    import uvicorn  # pylint: disable=import-outside-toplevel

    return uvicorn.Config(
        "main:app",
        port=port,
        ssl_keyfile=tls["SSL_KEYFILE"],
        ssl_certfile=tls["SSL_CERTFILE"],
        ssl_ciphers=tls["SSL_CIPHERS"],
    )


def main() -> int:
    """Bind every listen address and run the API."""
    import uvicorn  # pylint: disable=import-outside-toplevel

    env = os.environ
    try:
        hosts = listen_hosts(env)
        port = listen_port(env)
        tls = tls_settings(env)
        sockets = [bind_socket(host, port) for host in hosts]
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if os.getcwd() not in sys.path:
        sys.path.insert(0, os.getcwd())
    print(f"Build Stream API listening on {', '.join(hosts)} port {port}", file=sys.stderr)
    uvicorn.Server(build_config(tls, port)).run(sockets=sockets)
    return 0


if __name__ == "__main__":
    sys.exit(main())
