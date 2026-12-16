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
"""Stand-ins and fixtures of the Story 1924 tests (ER-IMG-001 FR-4.1, FR-5.1).

Nothing here touches the lab's MinIO, registry or Podman network. A stand-in registry service is a
throw-away Quadlet unit on its own port that the real cleanup tasks remove; stand-in networks are
throw-away Podman networks; the certificate demonstration is a local HTTPS server. Every helper
removes what it created, also when the test fails.
"""

import contextlib
import http.server
import json
import os
import socket
import ssl
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import yaml

from .dual_stack_func import env_value, tcp_open

QUADLET_DIR = Path("/etc/containers/systemd")
RM_ROLES = Path(__file__).resolve().parents[4] / "src" / "repo_manager" / "roles"


def _podman(*arguments: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["podman", *arguments], capture_output=True, text=True, check=check)


def registry_image() -> Optional[str]:
    """Return the image of the lab's registry container (already local), or None."""
    result = _podman("inspect", "registry", "--format", "{{.ImageName}}", check=False)
    return result.stdout.strip() or None if result.returncode == 0 else None


def configured_package_groups(arch: str) -> Optional[Tuple[List[str], Dict[str, Any], str]]:
    """Return (base packages, groups of *arch*, OS type) of the project's package_groups.yml.

    The groups are those the role builds: the architecture suffix, no driver group, a package list.
    None when the project has no package_groups.yml (catalog mode).
    """
    root = os.environ.get("IMAGE_BUILD_MANAGER_DATA_PATH") or (
        (env_value("OMNIA_DATA_PATH") or "/opt/omnia") + "/image_build_manager"
    )
    project = (
        os.environ.get("OMNIA_PROJECT_NAME") or env_value("OMNIA_PROJECT_NAME") or "project_default"
    )
    path = Path(root, "input", project, "package_groups.yml")
    if not path.is_file():
        return None
    data = yaml.safe_load(path.read_text("utf-8")) or {}
    groups = {
        name: {"packages": list((value or {}).get("packages") or [])}
        for name, value in (data.get("functional_groups") or {}).items()
        if name.endswith(f"_{arch}")
        and "driver_group" not in name
        and (value or {}).get("packages")
    }
    return list(data.get("base_packages") or []), groups, str(data.get("os") or "rhel")


def without_package(
    base: List[str], groups: Dict[str, Any], package: str
) -> Tuple[List[str], Dict[str, Any]]:
    """Return copies of the package lists with *package* removed everywhere."""
    return (
        [item for item in base if item != package],
        {
            name: {"packages": [item for item in value["packages"] if item != package]}
            for name, value in groups.items()
        },
    )


def default_network_has_ipv6() -> bool:
    """Return whether Podman's default network has an IPv6 subnet."""
    result = _podman("network", "inspect", "podman", check=False)
    try:
        subnets = json.loads(result.stdout)[0].get("subnets") or []
    except (ValueError, IndexError, AttributeError):
        return False
    return any(":" in str(item.get("subnet", "")) for item in subnets)


def container_ids(names: List[str]) -> Dict[str, str]:
    """Return the container ID of each named container ('' when it does not exist)."""
    ids = {}
    for name in names:
        result = _podman("inspect", name, "--format", "{{.Id}}", check=False)
        ids[name] = result.stdout.strip() if result.returncode == 0 else ""
    return ids


def image_ids() -> List[str]:
    """Return the sorted image IDs in local Podman storage."""
    return sorted(_podman("images", "-q", "--no-trunc", check=False).stdout.split())


def service_active(unit: str) -> bool:
    """Return whether the systemd unit is active."""
    result = subprocess.run(
        ["systemctl", "is-active", unit], capture_output=True, text=True, check=False
    )
    return result.stdout.strip() == "active"


def listening(address: str, port: int, wait: float = 15.0) -> bool:
    """Wait until *port* accepts a connection on *address*; return whether it did."""
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    deadline = time.time() + wait
    while time.time() < deadline:
        if tcp_open(family, address, port, timeout=1.0):
            return True
        time.sleep(0.4)
    return False


@contextlib.contextmanager
def stand_in_service(name: str, port: int, image: str) -> Iterator[Path]:
    """Run a throw-away registry as a Quadlet service on *port*; yield its unit file path.

    The caller removes it with the real cleanup tasks; the context removes whatever is left.
    """
    quadlet = QUADLET_DIR / f"{name}.container"
    quadlet.write_text(
        "[Unit]\nDescription=FVT stand-in registry\n"
        f"[Container]\nImage={image}\nContainerName={name}\nPublishPort={port}:5000\n"
        "[Service]\nRestart=no\n[Install]\nWantedBy=default.target\n",
        encoding="utf-8",
    )
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    try:
        subprocess.run(["systemctl", "start", f"{name}.service"], check=True)
        yield quadlet
    finally:
        subprocess.run(["systemctl", "stop", f"{name}.service"], capture_output=True, check=False)
        quadlet.unlink(missing_ok=True)
        subprocess.run(["systemctl", "daemon-reload"], capture_output=True, check=False)
        _podman("rm", "-f", name, check=False)


@contextlib.contextmanager
def stand_in_container(
    name: str, port: int, image: str, network: Optional[str] = None, ipv6_network: bool = False
) -> Iterator[str]:
    """Run a throw-away registry container publishing *port*; yield the network it uses.

    With *network* a Podman network of that name is created first (with an IPv6 subnet when
    *ipv6_network*); without it the container uses the default network, which is left untouched.
    """
    try:
        if network:
            _podman("network", "create", *(["--ipv6"] if ipv6_network else []), network)
        arguments = ["run", "-d", "--rm", "--name", name, "-p", f"{port}:5000"]
        if network:
            arguments += ["--network", network]
        _podman(*arguments, image)
        yield network or "podman"
    finally:
        _podman("rm", "-f", name, check=False)
        if network:
            _podman("network", "rm", "-f", network, check=False)


def leftovers(prefix: str = "zz-fvt") -> List[str]:
    """Return containers, networks and unit files with the stand-in prefix that still exist."""
    found = [
        f"container {n}"
        for n in _podman("ps", "-a", "--format", "{{.Names}}", check=False).stdout.split()
        if n.startswith(prefix)
    ]
    found += [
        f"network {n}"
        for n in _podman("network", "ls", "--format", "{{.Name}}", check=False).stdout.split()
        if n.startswith(prefix)
    ]
    found += [f"unit {p.name}" for p in QUADLET_DIR.glob(f"{prefix}*")]
    return found


def make_certificate(directory: Path, name: str, label: str) -> Tuple[Path, Path]:
    """Create a self-signed certificate and key for *name*; return (certificate, key)."""
    cert, key = directory / f"{label}.crt", directory / f"{label}.key"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            f"/CN={name}",
            "-addext",
            f"subjectAltName=DNS:{name}",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        capture_output=True,
    )
    return cert, key


class TlsEndpoint:
    """A local HTTPS server (a Pulp stand-in) that presents one certificate."""

    def __init__(self, cert: Path, key: Path):
        class Handler(http.server.BaseHTTPRequestHandler):
            """Answer 200 to every request without logging."""

            def do_GET(self):  # pylint: disable=invalid-name
                """Answer a GET with an empty body and close the connection."""
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True

            def log_message(self, *_args):
                """Stay quiet."""

        self.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(cert), str(key))
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_args):
        self.server.shutdown()
        self.server.server_close()


def fetch_verified(name: str, port: int, trusted: Path) -> Tuple[int, str]:
    """curl https://name:port/ trusting only *trusted*; return (curl exit code, HTTP code)."""
    result = subprocess.run(
        [
            "curl",
            "-s",
            "-o",
            "/dev/null",
            "-w",
            "%{http_code}",
            "--max-time",
            "10",
            "--cacert",
            str(trusted),
            "--resolve",
            f"{name}:{port}:127.0.0.1",
            f"https://{name}:{port}/",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode, result.stdout.strip()


def temp_directory() -> tempfile.TemporaryDirectory:
    """Return a temporary directory for certificates."""
    return tempfile.TemporaryDirectory(prefix="ibm-1924-")
