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

"""Helpers for the dual-stack non-functional tests of Main.

Covers ER-MAIN-002 TC-NFT-004 (error handling and idempotent rerun), TC-NFT-006
(logging and supportability) and TC-NFT-007 (upgrade and rollback). The tests run the
real ``omnia.sh --setup-venv --deps-only`` and change only state that
:func:`library.functions.podman_ipv6_func.backup_lab_state` saved and
:func:`library.functions.podman_ipv6_func.restore_lab_state` puts back.
"""

import re
import shlex
from typing import Any, Dict, List, Optional

from library.functions import run_on_host
from library.functions.omnia_main_func import _resolve_clone_path
from library.functions.podman_ipv6_func import (
    HOSTS_FILE,
    STATE_DIR,
    network_file_hash,
    read_env_value,
)
from library.vars.common_vars import OMNIA_SH_PATH, SYSTEM_ENV_FILE

HOSTS_MARKER_TEXT = "Omnia OIM dual-stack hostname"
_ENV_KEY = re.compile(r"^[A-Z][A-Z0-9_]*$")
SECRET_PATTERN = re.compile(
    r"(?i)\b(password|passwd|secret|api[_-]?key|token)\b\s*[:=]\s*[^\s*]{4,}")
CREDENTIAL_NAME = re.compile(r"(?i)(PASSWORD|SECRET|TOKEN|API_?KEY)")


def _sh(host, command: str):
    """Run *command* on the target and return the testinfra result."""
    return run_on_host(host, command)


def set_env_key(host, key: str, value: Optional[str]) -> None:
    """Set *key* in the installed omnia.env; ``None`` removes the line."""
    if not _ENV_KEY.match(key):
        raise ValueError(f"invalid environment key {key!r}")
    command = f"sed -i '/^{key}=/d' {SYSTEM_ENV_FILE}"
    if value is not None:
        command += (f" && printf '%s=%s\\n' {shlex.quote(key)} {shlex.quote(value)}"
                    f" >> {SYSTEM_ENV_FILE}")
    result = _sh(host, command)
    if result.rc != 0:
        raise RuntimeError(result.stderr)


def restore_identity(host) -> str:
    """Put the saved host name and domain back and return the canonical OIM name."""
    saved = f"{STATE_DIR}/omnia.env"
    short = read_env_value(host, "SYSTEM_HOSTNAME", saved)
    domain = read_env_value(host, "SYSTEM_DOMAIN_NAME", saved)
    set_env_key(host, "SYSTEM_HOSTNAME", short)
    set_env_key(host, "SYSTEM_DOMAIN_NAME", domain)
    return f"{short}.{domain}"


def clear_oim_hosts(host, name: str) -> None:
    """Remove every /etc/hosts line that names the OIM or carries the Omnia marker."""
    pattern = re.escape(name)
    command = (f"sed -i -E -e '/{HOSTS_MARKER_TEXT}/d' "
               f"-e '/(^|[[:space:]]){pattern}([[:space:]]|$)/d' {HOSTS_FILE}")
    result = _sh(host, command)
    if result.rc != 0:
        raise RuntimeError(result.stderr)


def hosts_hash(host) -> str:
    """Return a hash of /etc/hosts."""
    return _sh(host, f"sha256sum {HOSTS_FILE} | cut -d' ' -f1").stdout.strip()


def env_hash(host) -> str:
    """Return a hash of the installed omnia.env."""
    return _sh(host, f"sha256sum {SYSTEM_ENV_FILE} | cut -d' ' -f1").stdout.strip()


def managed_lines(host) -> List[str]:
    """Return the Omnia-marked lines of /etc/hosts."""
    out = _sh(host, f"grep -F {shlex.quote(HOSTS_MARKER_TEXT)} {HOSTS_FILE}").stdout
    return [line for line in out.splitlines() if line.strip()]


def managed_addresses(host) -> List[str]:
    """Return the first field (address) of every Omnia-marked line."""
    return [line.split()[0] for line in managed_lines(host)]


def resolved(host, name: str, family: int) -> List[str]:
    """Return the native addresses of IP *family* (4 or 6) the resolver gives for *name*.

    IPv4-mapped IPv6 answers (``::ffff:a.b.c.d``) only restate an IPv4 address and are dropped.
    """
    command = f"getent ahostsv{family} {shlex.quote(name)} | awk '{{print $1}}' | sort -u"
    found = [line.strip() for line in _sh(host, command).stdout.splitlines() if line.strip()]
    return [address for address in found if not address.lower().startswith("::ffff:")]


def snapshot(host) -> Dict[str, object]:
    """Return what an idempotent rerun must leave unchanged."""
    return {"hosts": hosts_hash(host), "network": network_file_hash(host),
            "env": env_hash(host), "managed": managed_lines(host)}


MILESTONES = {
    "environment-installed": "System environment ready.",
    "hosts-written": "Environment validated:",
    "venv-upgrade": "Upgrading pip...",
    "domain-init": "[discovery] Initializing domain...",
}

_INTERRUPT_SCRIPT = r"""
import os, re, signal, subprocess, sys, tempfile, time
clone, script, milestone, limit = sys.argv[1:5]
log = tempfile.NamedTemporaryFile(delete=False)
# A background job of a shell starts with SIGINT ignored, so the child gets the default action
# back: the signal must stop setup the way Ctrl-C does.
proc = subprocess.Popen(
    ["bash", script, "--setup-venv", "--deps-only"], cwd=clone, stdin=subprocess.DEVNULL,
    stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
    preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
seen = False
deadline = time.time() + float(limit)
while time.time() < deadline and proc.poll() is None:
    with open(log.name, errors="replace") as handle:
        if milestone in handle.read():
            seen = True
            break
    time.sleep(0.02)
alive = proc.poll() is None
if alive:
    os.killpg(proc.pid, signal.SIGINT)
rc = proc.wait()
with open(log.name, errors="replace") as handle:
    text = re.sub(r"\x1b\[[0-9;]*m", "", handle.read())
os.unlink(log.name)
print("SEEN=" + ("yes" if seen else "no"))
print("ALIVE=" + ("yes" if alive else "no"))
print("RC=%d" % rc)
print("-----")
print(text)
"""


def interrupted_setup(host, milestone: str, limit: float = 60.0) -> Dict[str, Any]:
    """Start setup, send SIGINT to its process group once *milestone* is printed, and report.

    The signal follows an observable point of the run, not a delay. The result tells whether the
    milestone was seen (``seen``), whether setup was still running when the signal was sent
    (``alive``), the exit status of setup (``rc``, negative for a signal) and everything it
    printed (``output``).
    """
    command = (f"python3 -c {shlex.quote(_INTERRUPT_SCRIPT)} {shlex.quote(_resolve_clone_path())} "
               f"{shlex.quote(OMNIA_SH_PATH)} {shlex.quote(milestone)} {limit}")
    out = _sh(host, command).stdout
    header, _, output = out.partition("-----\n")
    values = dict(line.split("=", 1) for line in header.splitlines() if "=" in line)
    return {"seen": values.get("SEEN") == "yes", "alive": values.get("ALIVE") == "yes",
            "rc": int(values.get("RC", "-1")), "output": output}


def secret_findings(text: str) -> List[str]:
    """Return the credential-looking assignments found in *text*."""
    return [match.group(0) for match in SECRET_PATTERN.finditer(text)]


def credential_names(host) -> List[str]:
    """Return the variable names of the installed omnia.env that look like credentials."""
    names = _sh(host, f"sed -n 's/^\\([A-Za-z_][A-Za-z0-9_]*\\)=.*/\\1/p' {SYSTEM_ENV_FILE}"
                ).stdout.split()
    return [name for name in names if CREDENTIAL_NAME.search(name)]
