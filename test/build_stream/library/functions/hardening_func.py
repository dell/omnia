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
Build Stream — container hardening checks (CWE-250).

Read-only verification of a deployed ``build_stream.yml --tags prepare``:
the API container runs as an unprivileged user, neither container uses host
networking, both images are pinned by digest, the database is reached by
container name, and the API user gets only the access it needs to the paths
it shares with the root playbook watcher.
"""

import ipaddress
import re
import shlex
from typing import Any, Dict, List

from omnia_auto import read_remote_env, run_on_host

from library.functions._config_helpers import resolve_omnia_path
from library.functions.build_stream_func import _get_bsm_config_value
from library.functions.probe_func import Probe, summarize_probes
from library.vars.common_vars import (
    BSM_CONTAINER_NAME,
    BSM_CONTAINER_GID,
    BSM_CONTAINER_OMNIA_PATH,
    BSM_CONTAINER_UID,
    BSM_HOST_KEY,
    BSM_NETWORK_NAME,
    BSM_PORT_KEY,
    ENV_OMNIA_PROJECT_NAME,
    POSTGRES_CONTAINER_NAME,
    PREPARE_QUADLETS,
)

_DIGEST = re.compile(r"@(sha256:[0-9a-f]{64})\b")
_PROBE_FILE = ".fvt_hardening_probe"


def _run(host: Any, cmd: str) -> Any:
    """Run ``cmd`` on the OIM and return the Testinfra result."""
    return run_on_host(host, cmd)


def _exec(host: Any, container: str, script: str) -> Any:
    """Run ``sh -c script`` inside ``container`` as the image's own user."""
    return _run(host, f"podman exec {container} sh -c {shlex.quote(script)}")


def _inspect(host: Any, container: str, template: str) -> str:
    """Return ``podman inspect --format template`` output (empty on failure)."""
    result = _run(host, f"podman inspect --format {shlex.quote(template)} {container}")
    return result.stdout.strip() if result.rc == 0 else ""


def check_api_runs_non_root(host: Any) -> Dict[str, Any]:
    """Verify the API container runs as the unprivileged user (never uid 0).

    Returns:
        Dict with keys: name, success, fields, failures, error.
    """
    result = _exec(host, BSM_CONTAINER_NAME, "id -u")
    uid = result.stdout.strip() if result.rc == 0 else ""
    configured = _inspect(host, BSM_CONTAINER_NAME, "{{.Config.User}}")
    probes: List[Probe] = [
        ("podman exec id -u", uid or f"failed (rc={result.rc})", uid.isdigit() and uid != "0"),
        ("Expected unprivileged uid", f"{uid} (expected {BSM_CONTAINER_UID})",
         uid == str(BSM_CONTAINER_UID)),
        ("Container user is set", configured or "EMPTY (image default = root)",
         bool(configured) and not configured.startswith(("0", "root"))),
    ]
    return summarize_probes("api_non_root", probes)


def _quadlet_has_host_network(host: Any, path: str) -> Probe:
    """Probe that a quadlet does not request host networking."""
    result = _run(host, f"grep -qE '^Network=host[[:space:]]*$' {shlex.quote(path)}")
    state = {0: "Network=host FOUND", 1: "no Network=host"}.get(result.rc, f"grep failed ({result.rc})")
    return f"Quadlet {path}", state, result.rc == 1


def check_no_host_networking(host: Any) -> Dict[str, Any]:
    """Verify neither container uses host networking and only the API port is published.

    Returns:
        Dict with keys: name, success, fields, failures, error.
    """
    probes: List[Probe] = [_quadlet_has_host_network(host, path) for path in PREPARE_QUADLETS]
    template = "{{.HostConfig.NetworkMode}}|{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}"
    for name in (BSM_CONTAINER_NAME, POSTGRES_CONTAINER_NAME):
        mode, _, networks = _inspect(host, name, template).partition("|")
        attached = networks.split()
        probes.append((f"{name} network mode", mode or "UNKNOWN", bool(mode) and mode != "host"))
        probes.append((f"{name} attached to {BSM_NETWORK_NAME}", " ".join(attached) or "none",
                       BSM_NETWORK_NAME in attached))
    postgres_ports = _run(host, f"podman port {POSTGRES_CONTAINER_NAME}").stdout.strip()
    probes.append(("omnia_postgres published ports", postgres_ports or "none", not postgres_ports))
    api_host = _get_bsm_config_value(host, BSM_HOST_KEY)
    port = _get_bsm_config_value(host, BSM_PORT_KEY)
    published = _run(host, f"podman port {BSM_CONTAINER_NAME}").stdout.strip().splitlines()
    bound = [line.split("->")[-1].strip() for line in published]
    probes.append((f"omnia_build_stream publishes only declared addresses on port {port}",
                   ", ".join(bound) or "none",
                   _declared_bindings_only(api_host, port, bound)))
    return summarize_probes("no_host_networking", probes)


def _declared_bindings_only(api_host: Any, port: Any, bound: List[str]) -> bool:
    """True when every binding is a specific address on the API port (ER-BSM-006 FR-1.1).

    The API publishes one binding per address that build_stream_host names plus
    the OIM IPv6; a wildcard binding would expose undeclared interfaces. When
    build_stream_host is an address literal, its binding must be present.
    """
    if not (api_host and port and bound):
        return False
    wildcard = {f"0.0.0.0:{port}", f"[::]:{port}"}
    if any(entry in wildcard or not entry.endswith(f":{port}") for entry in bound):
        return False
    try:
        literal = ipaddress.ip_address(str(api_host))
    except ValueError:
        return True
    expected = f"[{literal}]:{port}" if literal.version == 6 else f"{literal}:{port}"
    return expected in bound


def check_images_pinned_by_digest(host: Any) -> Dict[str, Any]:
    """Verify both quadlet images are digest-pinned and the running images match.

    Returns:
        Dict with keys: name, success, fields, failures, error.
    """
    probes: List[Probe] = []
    for path, name in zip(PREPARE_QUADLETS, (BSM_CONTAINER_NAME, POSTGRES_CONTAINER_NAME)):
        line = _run(host, f"grep -E '^Image=' {shlex.quote(path)}").stdout.strip()
        pinned = _DIGEST.search(line)
        probes.append((f"{name} quadlet Image=", line or "MISSING", bool(pinned)))
        running = _inspect(host, name, "{{.ImageName}}")
        running_digest = _DIGEST.search(running)
        probes.append((f"{name} running image", running or "UNKNOWN",
                       bool(pinned and running_digest and pinned.group(1) == running_digest.group(1))))
    return summarize_probes("images_pinned", probes)


_DB_SCRIPT = (
    "import os,socket,urllib.parse as u;"
    "h=u.urlparse(os.environ['DATABASE_URL']).hostname;"
    "socket.create_connection((h,5432),5).close();print(h)"
)


def check_database_by_container_name(host: Any) -> Dict[str, Any]:
    """Verify the API reaches Postgres by container name over the shared network.

    Returns:
        Dict with keys: name, success, fields, failures, error.
    """
    result = _run(host, f"podman exec {BSM_CONTAINER_NAME} python3 -c {shlex.quote(_DB_SCRIPT)}")
    resolved = result.stdout.strip() if result.rc == 0 else ""
    probes: List[Probe] = [
        ("DATABASE_URL host", resolved or f"unreachable (rc={result.rc})",
         resolved == POSTGRES_CONTAINER_NAME),
        (f"TCP connect {POSTGRES_CONTAINER_NAME}:5432", "connected" if resolved else "FAILED",
         bool(resolved)),
    ]
    return summarize_probes("database_by_name", probes)


def check_api_least_privilege(host: Any) -> Dict[str, Any]:
    """Verify the unprivileged API user has exactly the access it needs.

    Returns:
        Dict with keys: name, success, fields, failures, error.
    """
    project = read_remote_env(host, ENV_OMNIA_PROJECT_NAME)
    root = f"{BSM_CONTAINER_OMNIA_PATH}/build_stream"
    queue = f"{root}/playbook_queue"
    vault_dir = f"{root}/input/{project}"
    vault = (f"ansible-vault view --vault-password-file {vault_dir}/.build_stream_credentials_key "
             f"{vault_dir}/build_stream_credentials.yml >/dev/null 2>&1")
    allowed = {
        "decrypt the credentials vault": vault,
        "read the TLS key and certificate":
            "test -r /etc/ssl/omnia/bs_key.pem && test -r /etc/ssl/omnia/bs_cert.pem",
        "write a request into the queue":
            f"touch {queue}/requests/{_PROBE_FILE} && rm -f {queue}/requests/{_PROBE_FILE}",
    }
    denied = {
        "enter the watcher-only processing directory": f"ls {queue}/processing >/dev/null 2>&1",
        "write into the read-only TLS directory": f"touch /etc/ssl/omnia/{_PROBE_FILE} 2>/dev/null",
    }
    probes: List[Probe] = []
    for label, script in allowed.items():
        rc = _exec(host, BSM_CONTAINER_NAME, script).rc
        probes.append((f"Can {label}", "allowed" if rc == 0 else f"DENIED (rc={rc})", rc == 0))
    for label, script in denied.items():
        rc = _exec(host, BSM_CONTAINER_NAME, script).rc
        probes.append((f"Cannot {label}", "denied" if rc != 0 else "ALLOWED", rc != 0))
    _exec(host, BSM_CONTAINER_NAME, f"rm -f /etc/ssl/omnia/{_PROBE_FILE} {queue}/requests/{_PROBE_FILE}")
    return summarize_probes("api_least_privilege", probes)


def _stat(host: Any, path: str) -> str:
    """Return ``mode uid gid`` of ``path`` ('missing' when absent)."""
    result = _run(host, f"stat -c '%a %u %g' {shlex.quote(path)}")
    return result.stdout.strip() if result.rc == 0 else "missing"


def check_shared_path_permissions(host: Any) -> Dict[str, Any]:
    """Verify host-side modes and owners of the paths shared with the API group.

    Returns:
        Dict with keys: name, success, fields, failures, error.
    """
    gid = str(BSM_CONTAINER_GID)
    uid = str(BSM_CONTAINER_UID)
    project = read_remote_env(host, ENV_OMNIA_PROJECT_NAME)
    build_stream = resolve_omnia_path(host, "build_stream")
    expected = {
        "playbook_queue": ("710", "0", gid),
        "playbook_queue/requests": ("2770", "0", gid),
        "playbook_queue/results": ("2770", "0", gid),
        "playbook_queue/archive": ("710", "0", gid),
        "playbook_queue/archive/results": ("2770", "0", gid),
        "playbook_queue/processing": ("700", "0", "0"),
        "playbook_queue/archive/requests": ("700", "0", "0"),
        # GH-1985 (CG-CERT-001.4): the TLS private key is owner-only and owned
        # by the API user, so no group or other account can read it.
        "ssl/bs_key.pem": ("600", uid, gid),
        f"input/{project}/.build_stream_credentials_key": ("640", "0", gid),
        f"input/{project}/build_stream_credentials.yml": ("600", uid, gid),
    }
    probes: List[Probe] = []
    for relative, (mode, owner, group) in expected.items():
        actual = _stat(host, f"{build_stream}/{relative}")
        probes.append((relative, f"{actual} (expected {mode} {owner} {group})",
                       actual == f"{mode} {owner} {group}"))
    return summarize_probes("shared_path_permissions", probes)
