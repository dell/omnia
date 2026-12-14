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

"""Helpers for the Repo Manager endpoint contract FVT (ER-REPO-001).

The tests run the real ``repo_manager.yml`` precheck and status playbooks on the OIM after
changing the installed ``omnia.env``, the endpoint and Repo Manager inputs, ``/etc/hosts`` and
``repo_status.yml``. :func:`save_state` copies them first and :func:`restore_state` puts them back.
"""

import hashlib
import ipaddress
import re
import shlex
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from omnia_auto import is_local_execution, load_test_config, run_on_host
from ..vars.common_vars import (
    INPUT_FILES,
    OUTPUT_FILES,
    PLAYBOOK_ENTRY_POINT,
    PLAYBOOK_WORKDIR,
    _get_input_path,
    _get_output_path,
)

ENV_FILE = "/etc/omnia/omnia.env"
HOSTS_FILE = "/etc/hosts"
STATE_DIR = "/var/lib/rm_fvt_endpoint_state"
REPO_ROOT = Path(__file__).resolve().parents[4]
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_ENV_KEY = re.compile(r"^[A-Z][A-Z0-9_]*$")
EXTRA_ADDRESS = "fd00::151"
IDENTITY_VARIABLES = ("SYSTEM_HOSTNAME", "SYSTEM_DOMAIN_NAME", "SYSTEM_OIM_HOSTNAME",
                      "SYSTEM_ADMIN_NIC_IPV4", "SYSTEM_ADMIN_NIC_IPV6")


def _sh(host, command: str):
    """Run *command* on the target and return the testinfra result."""
    return run_on_host(host, command)


def tracked_files() -> Dict[str, str]:
    """Return the state files the tests change, keyed by a short name."""
    return {
        "env": ENV_FILE,
        "hosts": HOSTS_FILE,
        "endpoint": f"{_get_input_path()}/{INPUT_FILES['repo_manager_endpoint_config']}",
        "config": f"{_get_input_path()}/{INPUT_FILES['repo_manager_config']}",
        "status": f"{_get_output_path()}/{OUTPUT_FILES['repo_status']}",
    }


def save_state(host) -> None:
    """Copy the tracked files into a new private directory; stop if one already exists.

    A directory left by an interrupted run is never reused as "the state before the test" and
    is never deleted here: restoring it could overwrite newer files, so the run stops and says so.
    """
    if _sh(host, f"mkdir -m 700 {STATE_DIR}").rc != 0:
        raise RuntimeError(
            f"{STATE_DIR} already exists or cannot be created: an earlier run was probably "
            "interrupted. Compare its files with the current omnia.env, /etc/hosts, the "
            "endpoint and Repo Manager inputs and repo_status.yml, restore what is needed by "
            "hand and remove the directory, then run the suite again.")
    parts = [f"cp -a {shlex.quote(path)} {STATE_DIR}/{name}" for name, path in
             tracked_files().items()]
    parts.append(f"touch {STATE_DIR}/.saved")
    result = _sh(host, " && ".join(parts))
    if result.rc != 0:
        _sh(host, f"rm -rf {STATE_DIR}")
        raise RuntimeError(f"state could not be saved: {result.stderr}")


def restore_state(host) -> None:
    """Put the tracked files back, drop the extra address and remove the saved copy."""
    if _sh(host, f"test -e {STATE_DIR}/.saved").rc != 0:
        return
    reset_state(host)
    ipv4 = env_value(host, "SYSTEM_ADMIN_NIC_IPV4")
    _sh(host, f"ip -6 addr del {EXTRA_ADDRESS}/64 dev "
              f"$(ip -o -4 addr show to {shlex.quote(ipv4)} | awk '{{print $2}}' | head -1) "
              "2>/dev/null; true")
    _sh(host, f"rm -rf {STATE_DIR}")


def reset_state(host) -> None:
    """Restore the tracked files from the saved copy before a test."""
    parts = [f"cp -a {STATE_DIR}/{name} {shlex.quote(path)}" for name, path in
             tracked_files().items()]
    result = _sh(host, " && ".join(parts))
    if result.rc != 0:
        raise RuntimeError(f"state could not be reset: {result.stderr}")


def read_file(host, path: str) -> str:
    """Return the text of a file on the target."""
    return _sh(host, f"cat {shlex.quote(path)}").stdout


def write_file(host, path: str, text: str) -> None:
    """Write *text* to a file on the target, keeping its mode and owner."""
    result = _sh(host, f"printf '%s' {shlex.quote(text)} > {shlex.quote(path)}")
    if result.rc != 0:
        raise RuntimeError(f"{path} could not be written: {result.stderr}")


def file_hash(host, path: str) -> str:
    """Return a hash of a file on the target."""
    return hashlib.sha256(read_file(host, path).encode("utf-8")).hexdigest()


def env_value(host, key: str) -> str:
    """Return a value of the saved omnia.env."""
    out = _sh(host, f"sed -n 's/^{key}=//p' {STATE_DIR}/env | tail -1").stdout.strip()
    return out.strip("\"'")


def set_env_key(host, key: str, value: Optional[str]) -> None:
    """Set *key* in the installed omnia.env; ``None`` removes the line."""
    if not _ENV_KEY.match(key):
        raise ValueError(f"invalid environment key {key!r}")
    command = f"sed -i '/^{key}=/d' {ENV_FILE}"
    if value is not None:
        command += f" && printf '%s=%s\\n' {shlex.quote(key)} {shlex.quote(value)} >> {ENV_FILE}"
    result = _sh(host, command)
    if result.rc != 0:
        raise RuntimeError(result.stderr)


def oim_name(host) -> str:
    """Return the canonical OIM name of the saved environment."""
    return f"{env_value(host, 'SYSTEM_HOSTNAME')}.{env_value(host, 'SYSTEM_DOMAIN_NAME')}"


def set_endpoint_config(host, **values) -> None:
    """Write repo_manager_endpoint_config.yml with the port and the given keys."""
    document = {"pulp_server_port": 2225, **values}
    write_file(host, tracked_files()["endpoint"], yaml.safe_dump(document))


def set_hosts(host, lines: List[str]) -> None:
    """Replace every /etc/hosts line that names the OIM by *lines*."""
    name = re.escape(oim_name(host))
    command = (f"sed -i -E -e '/Omnia OIM dual-stack hostname/d' "
               f"-e '/(^|[[:space:]]){name}([[:space:]]|$)/d' {HOSTS_FILE}")
    for line in lines:
        command += f" && printf '%s\\n' {shlex.quote(line)} >> {HOSTS_FILE}"
    result = _sh(host, command)
    if result.rc != 0:
        raise RuntimeError(result.stderr)


def add_extra_address(host) -> str:
    """Assign EXTRA_ADDRESS to the admin interface and return the interface name."""
    ipv4 = env_value(host, "SYSTEM_ADMIN_NIC_IPV4")
    interface = _sh(host, f"ip -o -4 addr show to {shlex.quote(ipv4)} | awk '{{print $2}}' "
                    "| head -1").stdout.strip()
    result = _sh(host, f"ip -6 addr add {EXTRA_ADDRESS}/64 dev {shlex.quote(interface)} nodad")
    if result.rc != 0:
        raise RuntimeError(result.stderr)
    return interface


def _workdir() -> str:
    """Return the playbook directory on the target."""
    if is_local_execution():
        return f"{REPO_ROOT}/{PLAYBOOK_WORKDIR}"
    return f"{load_test_config()['clone_path']}/{PLAYBOOK_WORKDIR}"


def run_repo_manager(host, tag: str, derive_name: bool = True) -> Dict[str, Any]:
    """Run the Repo Manager playbook with only omnia.env sourced and return the result.

    The identity variables the login shell exported are removed first, as the profile drop-in
    does, so that only the values of omnia.env apply. With ``derive_name`` the OIM name is
    exported the way omnia.sh does; without it the variable stays removed, so a run with no
    hostname at all can be tested.
    """
    name = ('export SYSTEM_OIM_HOSTNAME="${SYSTEM_HOSTNAME}.${SYSTEM_DOMAIN_NAME}"'
            if derive_name else "unset SYSTEM_OIM_HOSTNAME")
    identity = " ".join(IDENTITY_VARIABLES)
    command = (f"unset {identity} && set -a && . {ENV_FILE} && set +a && {name} && "
               'if [ -n "${OMNIA_VENV_PATH}" ]; then source "${OMNIA_VENV_PATH}/bin/activate"; fi '
               f"&& cd {shlex.quote(_workdir())} && ANSIBLE_NOCOLOR=1 COLUMNS=200 "
               f"ansible-playbook {PLAYBOOK_ENTRY_POINT} --tags {shlex.quote(tag)} 2>&1")
    result = _sh(host, command)
    text = ANSI.sub("", result.stdout)
    return {"success": result.rc == 0, "rc": result.rc, "output": text,
            "text": " ".join(text.split())}


def tail(text: str, lines: int = 12) -> str:
    """Return the last *lines* lines of *text*."""
    return "\n".join(text.strip().splitlines()[-lines:])


def failure_text(result: Dict[str, Any]) -> str:
    """Return the messages of the failed task, whitespace collapsed."""
    output = result["output"]
    start, end = output.find("fatal:"), output.find("PLAY RECAP")
    if start < 0:
        return result["text"]
    return " ".join(output[start:end if end > start else None].split())


def read_status(host) -> Dict[str, Any]:
    """Return the parsed repo_status.yml."""
    return yaml.safe_load(read_file(host, tracked_files()["status"]))


def status_urls(document: Any) -> List[str]:
    """Return every http(s) URL value of the status document."""
    urls: List[str] = []

    def walk(node):
        if isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
        elif isinstance(node, str) and node.startswith(("http://", "https://")):
            urls.append(node)

    walk(document)
    return urls


def url_authority(url: str) -> str:
    """Return the authority (host and port) of a URL."""
    return url.split("://", 1)[1].split("/", 1)[0]


def literal_ip_authorities(urls: List[str]) -> List[str]:
    """Return the URLs whose host is an IP address or a bracketed IPv6 literal."""
    found = []
    for url in urls:
        authority = url_authority(url)
        host_part = authority[1:authority.index("]")] if authority.startswith("[") else \
            authority.rsplit(":", 1)[0]
        try:
            ipaddress.ip_address(host_part)
            found.append(url)
        except ValueError:
            continue
    return found


def http_status(host, url: str, ca_file: str) -> str:
    """Return the HTTP status of *url*, checked against the Pulp certificate."""
    command = (f"curl -s -o /dev/null -w '%{{http_code}}' --max-time 30 "
               f"--cacert {shlex.quote(ca_file)} {shlex.quote(url)}")
    return _sh(host, command).stdout.strip()
