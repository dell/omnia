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

"""Podman IPv6 setup helpers for the Main FVT.

Covers ER-MAIN-002 FR-2.3, FR-3.1 and FR-3.2. The tests run the real
``omnia.sh --setup-venv --deps-only`` on the target with the standard input
closed, piped or on a terminal, and change only state that
:func:`backup_lab_state` saved and :func:`restore_lab_state` puts back.
"""

import json
import re
import shlex
from typing import Any, Dict, List, Optional

from library.functions import run_on_host
from library.functions.omnia_main_func import run_omnia_cmd
from library.vars.common_vars import PROFILE_DROP_IN, SYSTEM_ENV_FILE

PODMAN_NETWORK_FILE = "/etc/containers/networks/podman.json"
HOSTS_FILE = "/etc/hosts"
STATE_DIR = "/var/lib/omnia_fvt_podman_ipv6"
PODMAN_IPV6_SUBNET = "fd00:88::/64"
FORWARDING_SYSCTL = "net.ipv6.conf.all.forwarding"
SAVED_FILES = {"podman.json": PODMAN_NETWORK_FILE, "omnia.env": SYSTEM_ENV_FILE,
               "hosts": HOSTS_FILE}
RA_DAEMONS = ("radvd", "dnsmasq-ra", "rtadvd")
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def plain(text: str) -> str:
    """Return *text* without terminal colour sequences."""
    return _ANSI.sub("", text)


def tail(text: str, lines: int = 12) -> str:
    """Return the last *lines* lines of plain output for failure messages."""
    return "\n".join(plain(text).splitlines()[-lines:])


def _sh(host, command: str):
    """Run *command* on the target and return the testinfra result."""
    return run_on_host(host, command)


def backup_lab_state(host) -> None:
    """Save the files and sysctl this suite changes (idempotent)."""
    parts = [f"mkdir -p -m 0700 {STATE_DIR}", f"test -e {STATE_DIR}/.saved && exit 0"]
    for name, path in SAVED_FILES.items():
        parts.append(f"if [ -e {path} ]; then cp -a {path} {STATE_DIR}/{name}; "
                     f"else touch {STATE_DIR}/{name}.absent; fi")
    parts.append(f"sysctl -n {FORWARDING_SYSCTL} > {STATE_DIR}/forwarding")
    parts.append(f"touch {STATE_DIR}/.saved")
    result = _sh(host, "; ".join(parts))
    if result.rc != 0:
        raise RuntimeError(result.stderr or result.stdout)


def restore_lab_state(host) -> None:
    """Put back the saved files and sysctl and remove the saved copy."""
    parts = [f"test -e {STATE_DIR}/.saved || exit 0"]
    for name, path in SAVED_FILES.items():
        parts.append(f"if [ -e {STATE_DIR}/{name}.absent ]; then rm -f {path}; "
                     f"else cp -a {STATE_DIR}/{name} {path}; fi")
    parts.append(f"sysctl -w {FORWARDING_SYSCTL}=$(cat {STATE_DIR}/forwarding) >/dev/null")
    parts.append(f"rm -rf {STATE_DIR}")
    _sh(host, "; ".join(parts))


def network_state(host) -> Dict[str, Any]:
    """Return the subnets and ipv6_enabled flag of the default Podman network."""
    result = _sh(host, "podman network inspect podman")
    data = json.loads(result.stdout)[0]
    subnets = [entry["subnet"] for entry in data.get("subnets", [])]
    return {"subnets": subnets, "ipv6_enabled": bool(data.get("ipv6_enabled", False))}


def network_file_hash(host) -> str:
    """Return a hash of the Podman network file, or ``absent``."""
    result = _sh(host, f"sha256sum {PODMAN_NETWORK_FILE} 2>/dev/null | cut -d' ' -f1")
    return result.stdout.strip() or "absent"


_WRITE_NETWORK = (
    "import json, subprocess, sys; "
    "cfg = json.loads(subprocess.check_output(['podman', 'network', 'inspect', 'podman']))[0]; "
    "[cfg.pop(k, None) for k in ('created', 'containers')]; "
    "subnets = json.loads(sys.argv[1]); "
    "keep = [s for s in cfg.get('subnets', []) if ':' not in s['subnet']]; "
    "cfg['subnets'] = keep + [{'subnet': s, 'gateway': s.split('/')[0] + '1'} "
    "for s in subnets]; "
    "cfg['ipv6_enabled'] = sys.argv[2] == 'true'; "
    "open(sys.argv[3], 'w').write(json.dumps(cfg, indent=5) + chr(10))"
)


def set_network(host, ipv6_subnets: List[str], ipv6_enabled: bool) -> None:
    """Rewrite the Podman network file with the given IPv6 subnets and flag."""
    command = (f"python3 -c {shlex.quote(_WRITE_NETWORK)} "
               f"{shlex.quote(json.dumps(ipv6_subnets))} "
               f"{'true' if ipv6_enabled else 'false'} {PODMAN_NETWORK_FILE}")
    result = _sh(host, command)
    if result.rc != 0:
        raise RuntimeError(result.stderr)


def remove_network_file(host) -> None:
    """Delete the Podman network file so the built-in default network applies."""
    _sh(host, f"rm -f {PODMAN_NETWORK_FILE}")


def read_env_value(host, key: str, path: str = SYSTEM_ENV_FILE) -> str:
    """Return the value of *key* from an env file, or an empty string."""
    result = _sh(host, f"sed -n 's/^{key}=//p' {path} | tail -1")
    return result.stdout.strip()


def set_env_ipv6(host, value: Optional[str]) -> None:
    """Set SYSTEM_ADMIN_NIC_IPV6 in the installed omnia.env (None removes the line)."""
    command = f"sed -i '/^SYSTEM_ADMIN_NIC_IPV6=/d' {SYSTEM_ENV_FILE}"
    if value is not None:
        command += (f" && printf 'SYSTEM_ADMIN_NIC_IPV6=%s\\n' {shlex.quote(value)}"
                    f" >> {SYSTEM_ENV_FILE}")
    _sh(host, command)


def exported_ipv6(host) -> str:
    """Return SYSTEM_ADMIN_NIC_IPV6 as a domain run would receive it."""
    command = (f"bash -c 'source {PROFILE_DROP_IN}; "
               "printf \"[%s]\" \"${SYSTEM_ADMIN_NIC_IPV6}\"'")
    out = _sh(host, command).stdout.strip()
    return out[1:-1] if out.startswith("[") and out.endswith("]") else out


def run_setup(host, mode: str, answer: str = "y") -> Dict[str, Any]:
    """Run setup with standard input ``closed``, ``piped`` or on a ``tty``."""
    key = {"closed": "omnia_sh_setup_stdin_closed", "piped": "omnia_sh_setup_stdin_piped",
           "tty": "omnia_sh_setup_tty"}[mode]
    result = run_omnia_cmd(host, key, answer=answer)
    result["text"] = plain(result["output"])
    return result


def admin_interface(host) -> str:
    """Return the interface that carries the admin IPv4 address."""
    ipv4 = read_env_value(host, "SYSTEM_ADMIN_NIC_IPV4")
    cmd = f"ip -o -4 addr show | awk '/{ipv4}\\//{{print $2; exit}}'"
    return _sh(host, cmd).stdout.strip()


def set_admin_address(host, address: str, present: bool) -> None:
    """Add or remove a /64 address on the admin interface."""
    action = "add" if present else "del"
    _sh(host, f"ip -6 addr {action} {address}/64 dev {admin_interface(host)}")


def ra_services_running(host) -> List[str]:
    """Return the Router Advertisement daemons that are running."""
    running = []
    for name in RA_DAEMONS:
        if _sh(host, f"pgrep -x {name} >/dev/null").rc == 0:
            running.append(name)
    return running


def registry_image(host) -> str:
    """Return a local registry image usable as a throwaway published-port container."""
    result = _sh(host, "podman images --format '{{.Repository}}:{{.Tag}}' | grep -m1 'registry:'")
    return result.stdout.strip()


def published_port_status_over_ipv6(host, image: str, address: str) -> str:
    """Start a throwaway container with forwarding 0 and return the HTTP status over IPv6."""
    name = "omnia-fvt-ipv6-port"
    _sh(host, f"podman rm -f {name} >/dev/null 2>&1; sysctl -w {FORWARDING_SYSCTL}=0")
    try:
        started = _sh(host, f"podman run -d --rm --name {name} "
                      f"-p '[{address}]:15000:5000' {shlex.quote(image)}")
        if started.rc != 0:
            return f"container start failed: {started.stderr.strip()[-120:]}"
        probe = ("for i in 1 2 3 4 5 6 7 8 9 10; do "
                 "c=$(curl -g -s -o /dev/null -w '%{http_code}' "
                 f"'http://[{address}]:15000/v2/'); "
                 "[ \"$c\" = 200 ] && break; sleep 1; done; printf %s \"$c\"")
        return _sh(host, probe).stdout.strip()
    finally:
        _sh(host, f"podman rm -f {name} >/dev/null 2>&1")
