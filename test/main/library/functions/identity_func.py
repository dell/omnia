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

"""OIM identity helpers for the Main FVT.

Covers ER-MAIN-002 FR-1.1, FR-1.2, FR-2.1, FR-2.2 and FR-4.1: the validated OIM
identity, the managed hosts entry, the identity every domain run receives, and
the customer pages. The tests run the real ``omnia.sh --setup-venv --deps-only``
and ``omnia-cli`` on the target and change only state that
:func:`library.functions.podman_ipv6_func.backup_lab_state` saved and
:func:`library.functions.podman_ipv6_func.restore_lab_state` puts back (the
installed omnia.env, /etc/hosts and the Podman network file).
"""

import ipaddress
import re
import shlex
from typing import Dict, List, Optional

from library.functions import run_on_host
from library.functions.omnia_main_func import _resolve_clone_path
from library.functions.podman_ipv6_func import (
    HOSTS_FILE,
    STATE_DIR,
    admin_interface,
    read_env_value,
)
from library.vars.common_vars import OMNIA_CLI_PATH, PROFILE_DROP_IN, SYSTEM_ENV_FILE

HOSTS_MARKER = "# Omnia OIM dual-stack hostname"
FOREIGN_INTERFACE = "omniafvt0"
IDENTITY_VARIABLES = ("SYSTEM_HOSTNAME", "SYSTEM_DOMAIN_NAME", "SYSTEM_ADMIN_NIC_IPV4",
                      "SYSTEM_ADMIN_NIC_IPV6", "SYSTEM_OIM_HOSTNAME")
_ENV_KEY = re.compile(r"^[A-Z][A-Z0-9_]*$")
IDENTITY_PAGES = {
    "omnia-env.md": ("SYSTEM_ADMIN_NIC_IPV6", "SYSTEM_OIM_HOSTNAME", "2000::/3", "fc00::/7",
                     "same interface", "Precedence", "fd00:88::/64"),
    "omnia-setup.md": ("Dual-Stack (IPv6) Setup", "Omnia OIM dual-stack hostname",
                       "Enable IPv6 on the default Podman network", "residual IPv6 exposure",
                       "Router Advertisement", "redeploy"),
    "omnia-cli.md": ("SYSTEM_OIM_HOSTNAME", "SYSTEM_ADMIN_NIC_IPV6"),
}
DOCUMENTED_ERRORS = (
    "is a link-local address", "is not assigned to interface", "Subnet collision",
    "contains invalid DNS label", "conflict with the declared addresses",
    "does not have an IPv6 subnet",
)


def _sh(host, command: str):
    """Run *command* on the target and return the testinfra result."""
    return run_on_host(host, command)


def set_env_value(host, key: str, value: Optional[str]) -> None:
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


def oim_name(host) -> str:
    """Return the canonical OIM name from the installed environment."""
    short = read_env_value(host, "SYSTEM_HOSTNAME", SYSTEM_ENV_FILE)
    domain = read_env_value(host, "SYSTEM_DOMAIN_NAME", SYSTEM_ENV_FILE)
    return f"{short}.{domain}"


def non_canonical(address: str) -> str:
    """Return the fully expanded, upper-case spelling of an IPv6 address."""
    return ipaddress.IPv6Address(address).exploded.upper()


def zero_padded(address: str) -> str:
    """Return the address with every group written without compression or leading zeros."""
    return ":".join(f"{int(group, 16):x}" for group in
                    ipaddress.IPv6Address(address).exploded.split(":"))


def reset_hosts(host, extra_lines: Optional[List[str]] = None) -> None:
    """Remove every line for the OIM name from /etc/hosts, then append *extra_lines*."""
    name = re.escape(oim_name(host))
    command = (f"sed -i -E -e '/Omnia OIM dual-stack hostname/d' "
               f"-e '/(^|[[:space:]]){name}([[:space:]]|$)/d' {HOSTS_FILE}")
    for line in extra_lines or []:
        command += f" && printf '%s\\n' {shlex.quote(line)} >> {HOSTS_FILE}"
    result = _sh(host, command)
    if result.rc != 0:
        raise RuntimeError(result.stderr)


def hosts_text(host) -> str:
    """Return /etc/hosts."""
    return _sh(host, f"cat {HOSTS_FILE}").stdout


def hosts_hash(host) -> str:
    """Return a hash of /etc/hosts."""
    return _sh(host, f"sha256sum {HOSTS_FILE} | cut -d' ' -f1").stdout.strip()


def managed_lines(host) -> List[str]:
    """Return the Omnia-marked lines of /etc/hosts."""
    out = _sh(host, f"grep -F {shlex.quote(HOSTS_MARKER)} {HOSTS_FILE}").stdout
    return [line for line in out.splitlines() if line.strip()]


def resolved_addresses(host, name: str, family: int) -> List[str]:
    """Return the addresses of *family* (4 or 6) the OIM resolver gives for *name*."""
    out = _sh(host, f"getent ahostsv{family} {shlex.quote(name)} | awk '{{print $1}}' | sort -u"
              ).stdout
    return [ipaddress.ip_address(line.strip()).compressed
            for line in out.splitlines() if line.strip()]


def add_foreign_address(host, address: str) -> None:
    """Assign *address* to a dummy interface that is not the admin interface."""
    command = (f"ip link add {FOREIGN_INTERFACE} type dummy 2>/dev/null; "
               f"ip link set {FOREIGN_INTERFACE} up && "
               f"ip -6 addr add {address}/64 dev {FOREIGN_INTERFACE} nodad")
    result = _sh(host, command)
    if result.rc != 0:
        raise RuntimeError(result.stderr)


def remove_foreign_interface(host) -> None:
    """Remove the dummy interface added by :func:`add_foreign_address`."""
    _sh(host, f"ip link del {FOREIGN_INTERFACE} 2>/dev/null; true")


def interface_with_address(host, address: str) -> str:
    """Return the interface that carries the IPv6 *address*, or an empty string."""
    out = _sh(host, f"ip -6 -o addr show to {shlex.quote(address)} | awk '{{print $2; exit}}'")
    return out.stdout.strip()


_SOURCE_LOAD_ENV = (
    "eval \"$(sed -n '/^load_env() {{/,/^}}/p' {script})\"; "
    "RED=; YELLOW=; NC=; load_env >/dev/null; "
    "printf 'HOSTNAME=%s\\nIPV4=%s\\nIPV6=%s\\n' "
    "\"$SYSTEM_OIM_HOSTNAME\" \"$SYSTEM_ADMIN_NIC_IPV4\" \"$SYSTEM_ADMIN_NIC_IPV6\"; "
    "env | grep -c '^SYSTEM_OIM_HOSTNAME=' | sed 's/^/EXPORTED=/'"
)


def _parse_identity(out: str) -> Dict[str, str]:
    """Parse the KEY=value lines printed by the identity probes."""
    identity = {}
    for line in out.splitlines():
        key, _, value = line.partition("=")
        if key in ("HOSTNAME", "IPV4", "IPV6", "EXPORTED"):
            identity[key.lower()] = value.strip()
    return identity


def identity_received(host, tool: str) -> Dict[str, str]:
    """Return the OIM identity a run through *tool* (``omnia.sh`` or ``omnia-cli``) exports.

    The installed environment is loaded by the tool's own ``load_env``; the
    probe prints what a domain run started afterwards would receive.
    """
    script = {"omnia.sh": "src/main/omnia.sh", "omnia-cli": "src/main/omnia-cli"}[tool]
    clone = _resolve_clone_path()
    loader = (f"set -a; . {SYSTEM_ENV_FILE}; set +a; "
              + _SOURCE_LOAD_ENV.format(script=shlex.quote(f"{clone}/{script}")))
    result = _sh(host, f"bash -c {shlex.quote(loader)}")
    return _parse_identity(result.stdout)


def credential_keys_exported(host) -> List[str]:
    """Return exported names that look like credentials after the profile drop-in is sourced."""
    out = _sh(host, f"bash -c 'source {PROFILE_DROP_IN}; env | cut -d= -f1'").stdout
    return [name for name in out.splitlines()
            if name.startswith(("SYSTEM_", "OMNIA_")) and re.search(r"PASSWORD|SECRET|TOKEN", name)]


def cli_status(host) -> Dict[str, object]:
    """Run ``omnia-cli status`` on the installed environment alone.

    ``omnia-cli`` lets a value exported by the caller win over the installed file, and a
    login shell on the OIM exports the identity from the profile drop-in, so the identity
    variables are removed from the command's environment.
    """
    unset = " ".join(f"-u {name}" for name in IDENTITY_VARIABLES)
    command = (f"cd {shlex.quote(_resolve_clone_path())} && env {unset} "
               f"bash {shlex.quote(OMNIA_CLI_PATH)} status 2>&1")
    result = _sh(host, command)
    return {"success": result.rc == 0, "command": command, "rc": result.rc,
            "output": result.stdout.strip(), "error": result.stderr.strip()}


def page_text(host, page: str) -> str:
    """Return a customer page of the Main domain from the source tree on the target."""
    path = f"{_resolve_clone_path()}/src/main/docs/{page}"
    return _sh(host, f"cat {shlex.quote(path)}").stdout


def saved_state_present(host) -> bool:
    """Return whether the lab state backup of the suite exists."""
    return _sh(host, f"test -e {STATE_DIR}/.saved").rc == 0


def admin_interface_name(host) -> str:
    """Return the interface that carries the admin IPv4 address."""
    return admin_interface(host)
