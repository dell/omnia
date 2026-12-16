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

"""Helpers for the local user-registry FVT (ER-REPO-001 FR-2.4).

The tests create a throwaway TLS container registry on the OIM, push an image to it, point the
Repo Manager configuration at it and let Pulp sync from it, then remove everything. The registry
certificate carries the OIM hostname, the admin IPv4 and, when declared, the admin IPv6.
"""

import contextlib
import json
import re
import shlex
from typing import Any, Dict, List, Optional

import yaml

from omnia_auto import run_on_host
from ..vars.common_vars import INPUT_FILES, OUTPUT_FILES, _get_input_path, _get_output_path

NAME = "rm-fvt-registry"
PORT = 5444
DIRECTORY = "/var/lib/rm_fvt_registry"
TRUST_DIR = f"{DIRECTORY}/trust"
STATE_DIR = "/var/lib/rm_fvt_registry_state"
ENV_FILE = "/etc/omnia/omnia.env"
PULP = "/usr/local/bin/pulp"
SOURCE_IMAGE = "docker.io/library/alpine:latest"
REPOSITORY = "test/alpine"
TAGS = ("1", "2")
CONFIG_KEYS = {"hostname": "rm-fvt-registry-hostname", "ipv6": "rm-fvt-registry-ipv6"}
_SAFE = re.compile(r"^https://[A-Za-z0-9._:\[\]-]+$")


def _sh(host, command: str):
    """Run *command* on the target and return the testinfra result."""
    return run_on_host(host, command)


def env_value(host, key: str) -> str:
    """Return a value of the installed omnia.env."""
    out = _sh(host, f"sed -n 's/^{key}=//p' {ENV_FILE} | tail -1").stdout.strip()
    return out.strip("\"'")


def identity(host) -> Dict[str, str]:
    """Return the OIM name, IPv4 and IPv6 the registry certificate must carry."""
    return {"name": f"{env_value(host, 'SYSTEM_HOSTNAME')}.{env_value(host, 'SYSTEM_DOMAIN_NAME')}",
            "ipv4": env_value(host, "SYSTEM_ADMIN_NIC_IPV4"),
            "ipv6": env_value(host, "SYSTEM_ADMIN_NIC_IPV6")}


def registry_image(host) -> str:
    """Return a registry image that is already in the local store, or an empty string."""
    out = _sh(host, "podman images --format '{{.Repository}}:{{.Tag}}' "
                    "| grep -E '^docker.io/library/registry:[0-9]' | head -1").stdout
    return out.strip()


def source_image_present(host) -> bool:
    """Return whether the image that is pushed to the registry is in the local store."""
    return _sh(host, f"podman image exists {SOURCE_IMAGE}").rc == 0


def tracked_files() -> Dict[str, str]:
    """Return the Repo Manager files the tests change."""
    return {"config": f"{_get_input_path()}/{INPUT_FILES['repo_manager_config']}",
            "status": f"{_get_output_path()}/{OUTPUT_FILES['repo_status']}"}


def save_state(host) -> None:
    """Copy the tracked files into a new private directory; stop if one already exists.

    A directory left by an interrupted run is never reused as "the state before the test" and
    is never deleted here: restoring it could overwrite newer files, so the run stops and says so.
    """
    if _sh(host, f"mkdir -m 700 {STATE_DIR}").rc != 0:
        raise RuntimeError(
            f"{STATE_DIR} already exists or cannot be created: an earlier run was probably "
            "interrupted. Compare its files with the current repo_manager_config.yml and "
            "repo_status.yml, restore what is needed by hand and remove the directory, then "
            "run the suite again.")
    parts = [f"cp -a {shlex.quote(path)} {STATE_DIR}/{name}" for name, path in
             tracked_files().items()]
    parts.append(f"touch {STATE_DIR}/.saved")
    result = _sh(host, " && ".join(parts))
    if result.rc != 0:
        _sh(host, f"rm -rf {STATE_DIR}")
        raise RuntimeError(f"state could not be saved: {result.stderr}")


def reset_state(host) -> None:
    """Put the tracked files back from the saved copy."""
    parts = [f"cp -a {STATE_DIR}/{name} {shlex.quote(path)}" for name, path in
             tracked_files().items()]
    result = _sh(host, " && ".join(parts))
    if result.rc != 0:
        raise RuntimeError(f"state could not be reset: {result.stderr}")


def restore_state(host) -> None:
    """Restore the tracked files and remove the saved copy."""
    if _sh(host, f"test -e {STATE_DIR}/.saved").rc == 0:
        reset_state(host)
        _sh(host, f"rm -rf {STATE_DIR}")


def ensure_absent(host) -> None:
    """Stop when a registry container or directory of this suite already exists.

    Whatever is there belongs to an earlier, interrupted run (or to someone else), so it is
    neither reused nor removed.
    """
    leftovers = []
    if _sh(host, f"podman container exists {NAME}").rc == 0:
        leftovers.append(f"container {NAME}")
    if _sh(host, f"test -e {DIRECTORY}").rc == 0:
        leftovers.append(f"directory {DIRECTORY}")
    if leftovers:
        verb = "exist" if len(leftovers) > 1 else "exists"
        raise RuntimeError(f"{' and '.join(leftovers)} already {verb}: an earlier run was "
                           "probably interrupted. Remove it by hand and run the suite again.")


@contextlib.contextmanager
def lab(host, who: Dict[str, str], image: str):
    """Save the state, create the registry, and always undo exactly what this run did.

    The cleanup is registered before the risky steps: when the creation fails part way, the
    container, the directory with the keys and the saved state are still removed. Nothing
    this run did not create (a stale state directory or registry) is touched.
    """
    saved = created = False
    try:
        save_state(host)
        saved = True
        ensure_absent(host)
        created = True
        create_registry(host, who, image)
        yield
    finally:
        if created:
            remove_registry(host)
        if saved:
            restore_state(host)


def create_registry(host, who: Dict[str, str], image: str) -> None:
    """Create a CA, a server certificate for *who* and the registry container."""
    sans = [f"DNS:{who['name']}", "DNS:localhost", f"IP:{who['ipv4']}", "IP:127.0.0.1", "IP:::1"]
    if who["ipv6"]:
        sans.append(f"IP:{who['ipv6']}")
    extension = "subjectAltName=" + ",".join(sans) + "\\nextendedKeyUsage=serverAuth\\n" \
        "basicConstraints=CA:FALSE\\n"
    steps = [
        f"mkdir -p {DIRECTORY}/certs {DIRECTORY}/data", f"chmod 700 {DIRECTORY}/certs",
        f"cd {DIRECTORY}/certs",
        "openssl req -x509 -newkey rsa:3072 -nodes -keyout ca.key -out ca.crt -days 7 "
        "-subj '/CN=Omnia FVT registry CA' -addext basicConstraints=critical,CA:TRUE "
        "-addext keyUsage=critical,keyCertSign,cRLSign",
        f"openssl req -newkey rsa:3072 -nodes -keyout server.key -out server.csr "
        f"-subj /CN={shlex.quote(who['name'])}",
        f"printf '{extension}' > san.ext",
        "openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial "
        "-out server.crt -days 7 -extfile san.ext",
        "chmod 600 *.key && chmod 644 ca.crt server.crt && rm -f server.csr san.ext",
        f"mkdir -p {DIRECTORY}/trust && cp ca.crt {DIRECTORY}/trust/ca.crt",
        f"podman run -d --name {NAME} -p {PORT}:5000 "
        f"-v {DIRECTORY}/data:/var/lib/registry:Z -v {DIRECTORY}/certs:/certs:ro,Z "
        "-e REGISTRY_HTTP_TLS_CERTIFICATE=/certs/server.crt "
        f"-e REGISTRY_HTTP_TLS_KEY=/certs/server.key {shlex.quote(image)}",
    ]
    result = _sh(host, " && ".join(steps) + " 2>&1")
    if result.rc != 0:
        raise RuntimeError(f"registry could not be created: {result.stdout[-400:]}")
    wait_until_ready(host, who)


def wait_until_ready(host, who: Dict[str, str], seconds: int = 30, port: int = PORT) -> None:
    """Wait until the registry answers HTTP 200 on /v2/ over verified TLS, or fail with its log.

    ``podman run -d`` returns as soon as the container starts, before the registry has bound its
    port and loaded the certificate, so the first probe would otherwise race the start.

    One elapsed-time deadline bounds the wait: each probe is capped by the time that remains, so a
    listener that accepts a connection and never answers cannot stretch it past *seconds* (plus
    under a second of rounding), and the error reports the time that really passed.
    """
    url = shlex.quote(f"https://{who['name']}:{port}/v2/")
    probe = (
        "now() { echo $(( ${EPOCHREALTIME/./} / 1000 )); }; start=$(now); code=000; "
        f"deadline=$((start + {seconds * 1000})); "
        'while :; do remaining=$((deadline - $(now))); [ "$remaining" -le 0 ] && break; '
        '[ "$remaining" -gt 3000 ] && remaining=3000; '
        "limit=$((remaining / 1000)).$(printf '%03d' $((remaining % 1000))); "
        "code=$(curl -s -o /dev/null -w '%{http_code}' --max-time \"$limit\" "
        f"--cacert {ca_file()} {url}); "
        '[ "$code" = 200 ] && exit 0; sleep 0.25; done; '
        f'echo "no HTTP 200 from {port} after $((($(now) - start) / 1000))s (last status $code)"; '
        f"podman logs --tail 20 {NAME} 2>&1; exit 1"
    )
    result = _sh(host, f"bash -c {shlex.quote(probe)}")
    if result.rc != 0:
        raise RuntimeError(f"registry did not become ready: {result.stdout[-600:]}")


def remove_registry(host) -> None:
    """Remove the container and everything the registry wrote."""
    _sh(host, f"podman rm -f {NAME} >/dev/null 2>&1; rm -rf {DIRECTORY}; true")


def registry_removed(host) -> bool:
    """Return whether neither the container nor its directory exists."""
    gone = _sh(host, f"podman container exists {NAME}").rc != 0
    return gone and _sh(host, f"test -e {DIRECTORY}").rc != 0


def ca_file() -> str:
    """Return the path of the registry CA certificate on the target."""
    return f"{DIRECTORY}/certs/ca.crt"


def get_status(host, authority: str, path: str = "/v2/", family: str = "",
               with_ca: bool = True) -> str:
    """Return the HTTP status of the registry API at *authority* (host:port, IPv6 bracketed)."""
    ca = f"--cacert {ca_file()} " if with_ca else ""
    command = (f"curl -g {family} -s -o /dev/null -w '%{{http_code}}' --max-time 20 {ca}"
               f"{shlex.quote('https://' + authority + path)}")
    return _sh(host, command).stdout.strip()[-3:]


def get_json(host, authority: str, path: str) -> Any:
    """Return the parsed JSON the registry API answers at *path*."""
    command = (f"curl -g -s --max-time 20 --cacert {ca_file()} "
               f"{shlex.quote('https://' + authority + path)}")
    return json.loads(_sh(host, command).stdout)


def push_image(host, authority: str, tag: str) -> None:
    """Copy the local source image to *authority*/test/alpine:*tag*."""
    reference = f"docker://{authority}/{REPOSITORY}:{tag}"
    result = _sh(host, f"skopeo copy --dest-cert-dir {TRUST_DIR} "
                       f"containers-storage:{SOURCE_IMAGE} {shlex.quote(reference)} 2>&1")
    if result.rc != 0:
        raise RuntimeError(f"push to {authority} failed: {result.stdout[-300:]}")


def digest(host, reference: str, certs: Optional[str] = None) -> str:
    """Return the digest of an image in the registry or in the local store."""
    flag = f"--cert-dir {certs} " if certs else ""
    out = _sh(host, f"skopeo inspect {flag}--format '{{{{.Digest}}}}' {shlex.quote(reference)}")
    return out.stdout.strip()


def registries_block(who: Dict[str, str]) -> str:
    """Return the registries section that points Repo Manager at the registry."""
    entries = [(CONFIG_KEYS["hostname"], f"https://{who['name']}")]
    if who["ipv6"]:
        entries.append((CONFIG_KEYS["ipv6"], f"https://[{who['ipv6']}]"))
    lines = ["registries:"]
    for key, url in entries:
        lines += [f"  {key}:", f'    base_url: "{url}"', f"    port: {PORT}",
                  "    auth:", "      type: none", "    tls:",
                  f'      ca_path: "{ca_file()}"', "      insecure: false"]
    return "\n".join(lines) + "\n"


def read_file(host, path: str) -> str:
    """Return the text of a file on the target."""
    return _sh(host, f"cat {shlex.quote(path)}").stdout


def write_file(host, path: str, text: str) -> None:
    """Write *text* to a file on the target, keeping its mode and owner."""
    result = _sh(host, f"printf '%s' {shlex.quote(text)} > {shlex.quote(path)}")
    if result.rc != 0:
        raise RuntimeError(f"{path} could not be written: {result.stderr}")


def configure_registries(host, who: Dict[str, str]) -> None:
    """Replace the empty registries section of repo_manager_config.yml."""
    path = tracked_files()["config"]
    text = read_file(host, path)
    if "\nregistries:\n" not in text:
        raise RuntimeError("the configuration has no empty registries key")
    write_file(host, path, text.replace("\nregistries:\n", "\n" + registries_block(who), 1))


def read_status_registries(host) -> Dict[str, Any]:
    """Return the registries section of the repo_status.yml the status playbook wrote."""
    document = yaml.safe_load(read_file(host, tracked_files()["status"])) or {}
    return document.get("registries") or {}


def pulp_json(host, arguments: str) -> Any:
    """Run a pulp CLI command that prints JSON and return the parsed output."""
    result = _sh(host, f"{PULP} {arguments}")
    if result.rc != 0:
        raise RuntimeError(f"pulp {arguments} failed: {result.stdout[-300:]}{result.stderr[-300:]}")
    return json.loads(result.stdout)


def pulp_sync(host, label: str, url: str) -> Dict[str, int]:
    """Sync test/alpine from *url* into a new Pulp repository and return the content counts.

    The remote and the repository are removed again; orphaned content is left for Pulp's own
    cleanup so that nothing outside this test is touched.
    """
    remote, repository = f"rm-fvt-remote-{label}", f"rm-fvt-repo-{label}"
    if not _SAFE.match(url):
        raise ValueError(f"unsafe URL {url!r}")
    try:
        pulp_json(host, f"container remote create --name {remote} --url {shlex.quote(url)} "
                        f"--upstream-name {REPOSITORY} --include-tags '[\"1\",\"2\"]' "
                        f"--ca-cert @{ca_file()}")
        pulp_json(host, f"container repository create --name {repository} --remote {remote}")
        sync = _sh(host, f"timeout 240 {PULP} container repository sync "
                         f"--repository {repository} 2>&1")
        if sync.rc != 0:
            raise RuntimeError(f"sync failed: {sync.stdout[-300:]}")
        versions = pulp_json(host, f"container repository version list --repository {repository}")
        added = versions[0]["content_summary"]["added"]
        return {kind: summary["count"] for kind, summary in added.items()}
    finally:
        _sh(host, f"{PULP} container repository destroy --name {repository} >/dev/null 2>&1; "
                  f"{PULP} container remote destroy --name {remote} >/dev/null 2>&1; true")


def leftover_pulp_objects(host) -> List[str]:
    """Return the names of the Pulp remotes and repositories the test created and left."""
    names = []
    for kind in ("remote", "repository"):
        out = _sh(host, f"{PULP} container {kind} list").stdout
        try:
            names += [item["name"] for item in json.loads(out) if
                      item["name"].startswith("rm-fvt-")]
        except json.JSONDecodeError:
            continue
    return names
