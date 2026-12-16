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

"""Helpers for the dual-stack FVT and NFT of ER-IMG-001 (FR-1.1, FR-1.2, FR-3.1).

Two kinds of check share this module:

* ``run_tasks`` runs the *real* task definitions of an Image Build Manager role, copied by name
  from the role's YAML, and the real modules of ``plugins/modules`` through ``ansible-playbook``
  on the OIM. Nothing is deployed: the inputs are variables, the output goes to a temporary
  directory, and a stand-in ``podman`` can replace the real one to present a chosen network.
* The live helpers talk to the MinIO and the registry that are already running, with the MinIO
  root credentials read from its quadlet; no secret is printed or kept.
"""

import concurrent.futures
import contextlib
import copy
import http.client
import http.server
import json
import os
import re
import socket
import statistics
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

import yaml

REPO_ROOT = Path(__file__).resolve().parents[4]
IBM = REPO_ROOT / "src" / "image_build_manager"
ROLES = IBM / "roles"
MODULES = IBM / "plugins" / "modules"
MODULE_UTILS = IBM / "plugins" / "module_utils"
MINIO_QUADLET = Path("/etc/containers/systemd/minio.container")
MINIO_PORT = 9000
MINIO_CONSOLE_PORT = 9001
REGISTRY_PORT = 5000
ENV_FILE = "/etc/omnia/omnia.env"
DUMMY_IFACE = "omniaibm0"
DUMMY_ADDRESS = "fd00:77::5/64"


# --------------------------------------------------------------------------- role tasks
def role_vars(role: str) -> Dict[str, Any]:
    """Return the variables of ``roles/<role>/vars/main.yml``."""
    path = ROLES / role / "vars" / "main.yml"
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _walk(tasks: Iterable[Dict[str, Any]]) -> Iterator[Dict[str, Any]]:
    """Yield every task of a list, descending into blocks, rescues and always sections."""
    for task in tasks or []:
        yield task
        for section in ("block", "rescue", "always"):
            if isinstance(task.get(section), list):
                yield from _walk(task[section])


def role_tasks(
    role: str, file_name: str, names: List[str], roles_dir: Path = ROLES
) -> List[Dict[str, Any]]:
    """Return copies of the named tasks of a role task file, in the order of *names*.

    The task is taken as written (conditions, messages and module arguments); a template
    source is made absolute so the task can run outside the role.
    """
    path = roles_dir / role / "tasks" / file_name
    found = {
        task["name"]: task
        for task in _walk(yaml.safe_load(path.read_text("utf-8")))
        if task.get("name")
    }
    missing = [name for name in names if name not in found]
    if missing:
        raise KeyError(f"{path.name} has no task named {missing}")
    picked = []
    for name in names:
        task = copy.deepcopy(found[name])
        task.pop("notify", None)
        template = task.get("ansible.builtin.template")
        if isinstance(template, dict) and not os.path.isabs(str(template.get("src", ""))):
            template["src"] = str(roles_dir / role / "templates" / template["src"])
        picked.append(task)
    return picked


def fake_podman(directory: Path, state: str) -> Path:
    """Write a stand-in ``podman`` that reports the default network as *state*.

    ``state`` is ``none`` (no IPv6 subnet, flag unset), ``flag`` (flag set, no subnet) or
    ``ok`` (an IPv6 subnet). Only ``network inspect`` is answered.
    """
    subnets = [{"subnet": "10.88.0.0/16", "gateway": "10.88.0.1"}]
    if state == "ok":
        subnets.append({"subnet": "fd00:88::/64", "gateway": "fd00:88::1"})
    payload = json.dumps(
        [{"name": "podman", "ipv6_enabled": state in ("flag", "ok"), "subnets": subnets}]
    )
    bin_dir = directory / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / "podman"
    script.write_text(
        "#!/bin/sh\n"
        f"if [ \"$1 $2\" = \"network inspect\" ]; then echo '{payload}'; exit 0; fi\n"
        "exit 1\n",
        encoding="utf-8",
    )
    script.chmod(0o755)
    return bin_dir


def run_tasks(  # pylint: disable=too-many-locals
    tasks: List[Dict[str, Any]],
    variables: Dict[str, Any],
    env: Optional[Dict[str, str]] = None,
    path_prefix: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run *tasks* with ``ansible-playbook`` on this host and return a structured result.

    The result has ``rc``, ``elapsed``, ``failed`` (the first failed task: name and message),
    ``results`` (task name to its result dict) and ``output`` (raw stdout, for diagnostics).
    """
    with tempfile.TemporaryDirectory(prefix="ibm-ds-") as directory:
        work = Path(directory)
        playbook = [
            {
                "hosts": "localhost",
                "connection": "local",
                "gather_facts": False,
                "vars_files": [str(work / "vars.yml")],
                "tasks": tasks,
            }
        ]
        (work / "playbook.yml").write_text(yaml.safe_dump(playbook), encoding="utf-8")
        (work / "vars.yml").write_text(yaml.safe_dump(variables), encoding="utf-8")
        (work / "vars.yml").chmod(0o600)
        run_env = {key: value for key, value in os.environ.items() if not key.startswith("SYSTEM_")}
        run_env.update(
            {
                "ANSIBLE_LIBRARY": str(MODULES),
                "ANSIBLE_MODULE_UTILS": str(MODULE_UTILS),
                "ANSIBLE_STDOUT_CALLBACK": "json",
                "ANSIBLE_LOAD_CALLBACK_PLUGINS": "1",
                "ANSIBLE_NOCOLOR": "1",
                "ANSIBLE_LOCALHOST_WARNING": "False",
                "ANSIBLE_INVENTORY_UNPARSED_WARNING": "False",
                "ANSIBLE_DEPRECATION_WARNINGS": "False",
            }
        )
        run_env.update(env or {})
        if path_prefix:
            run_env["PATH"] = f"{path_prefix}:{run_env['PATH']}"
        started = time.time()
        proc = subprocess.run(
            ["ansible-playbook", "-i", "localhost,", str(work / "playbook.yml")],
            capture_output=True,
            text=True,
            env=run_env,
            check=False,
        )
        elapsed = time.time() - started
    results, failed = {}, None
    try:
        document = json.loads(proc.stdout[proc.stdout.index('{\n    "custom_stats"') :])
        for task in document["plays"][0]["tasks"]:
            entry = task["hosts"].get("localhost", {})
            results[task["task"]["name"]] = entry
            if entry.get("failed") and failed is None:
                failed = {"name": task["task"]["name"], "msg": str(entry.get("msg", ""))}
    except (ValueError, KeyError, IndexError):
        failed = {"name": "ansible-playbook", "msg": (proc.stdout + proc.stderr)[-600:]}
    return {
        "rc": proc.returncode,
        "elapsed": elapsed,
        "failed": failed,
        "results": results,
        "output": proc.stdout + proc.stderr,
    }


def message_of(result: Dict[str, Any]) -> str:
    """Return the failure message of a run, whitespace collapsed, or an empty string."""
    return " ".join(str((result.get("failed") or {}).get("msg", "")).split())


def debug_text(result: Dict[str, Any], name: str) -> str:
    """Return the text a ``debug`` task printed, whitespace collapsed."""
    entry = result["results"].get(name, {})
    value = entry.get("msg", "")
    return " ".join((" ".join(value) if isinstance(value, list) else str(value)).split())


# --------------------------------------------------------------------------- identity
def env_value(key: str) -> str:
    """Return a value of the installed omnia.env, or an empty string."""
    try:
        text = Path(ENV_FILE).read_text(encoding="utf-8")
    except OSError:
        return ""
    match = re.search(rf"(?m)^{re.escape(key)}=(.*)$", text)
    return match.group(1).strip().strip("\"'") if match else ""


def oim_identity() -> Dict[str, str]:
    """Return the OIM name, IPv4 and IPv6 of the installed environment."""
    name = env_value("SYSTEM_OIM_HOSTNAME") or ".".join(
        part for part in (env_value("SYSTEM_HOSTNAME"), env_value("SYSTEM_DOMAIN_NAME")) if part
    )
    return {
        "name": name,
        "ipv4": env_value("SYSTEM_ADMIN_NIC_IPV4"),
        "ipv6": env_value("SYSTEM_ADMIN_NIC_IPV6"),
    }


# --------------------------------------------------------------------------- live services
def container_running(name: str) -> bool:
    """Return whether a Podman container of that name is running."""
    proc = subprocess.run(
        ["podman", "inspect", "--format", "{{.State.Status}}", name],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode == 0 and proc.stdout.strip() == "running"


def minio_credentials() -> Optional[Tuple[str, str]]:
    """Return the MinIO root user and password from its quadlet, or None when unavailable."""
    try:
        text = MINIO_QUADLET.read_text(encoding="utf-8")
    except OSError:
        return None
    user = re.search(r"MINIO_ROOT_USER=(\S+)", text)
    password = re.search(r"MINIO_ROOT_PASSWORD=(\S+)", text)
    return (user.group(1), password.group(1)) if user and password else None


def s3cfg_text(host_base: str, access: str, secret: str, use_https: bool = False) -> str:
    """Return a minimal s3cmd configuration for *host_base* (brackets kept for IPv6)."""
    return (
        f"[default]\naccess_key = {access}\nsecret_key = {secret}\nhost_base = {host_base}\n"
        f"host_bucket = {host_base}\nuse_https = {'True' if use_https else 'False'}\n"
        "check_ssl_certificate = False\ncheck_ssl_hostname = False\nsignature_v2 = False\n"
        "bucket_location = us-east-1\nmultipart_chunk_size_mb = 50\n"
    )


@contextlib.contextmanager
def s3cfg_file(host_base: str, credentials: Tuple[str, str]) -> Iterator[str]:
    """Yield the path of a 0600 temporary s3cmd configuration for *host_base*."""
    handle = tempfile.NamedTemporaryFile("w", suffix=".s3cfg", delete=False, encoding="utf-8")
    try:
        os.chmod(handle.name, 0o600)
        handle.write(s3cfg_text(host_base, *credentials))
        handle.close()
        yield handle.name
    finally:
        with contextlib.suppress(OSError):
            os.unlink(handle.name)


def s3cmd(config: str, *arguments: str, timeout: int = 120) -> subprocess.CompletedProcess:
    """Run ``s3cmd`` with the given configuration file."""
    return subprocess.run(
        ["s3cmd", "-c", config, *arguments],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def tcp_open(family: int, address: str, port: int, timeout: float = 2.0) -> bool:
    """Return whether a TCP connection to *address*:*port* succeeds over *family*."""
    sock = socket.socket(family, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((address, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def open_ports(address: str, ports: Iterable[int]) -> List[int]:
    """Return the sorted *ports* that accept a connection on *address* (either family)."""
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    return sorted(port for port in ports if tcp_open(family, address, port))


def published_ports(containers: Iterable[str]) -> List[int]:
    """Return the sorted host ports that the named containers publish (``podman port``)."""
    ports = set()
    for name in containers:
        proc = subprocess.run(["podman", "port", name], capture_output=True, text=True, check=False)
        ports.update(
            int(line.rsplit(":", 1)[1]) for line in proc.stdout.splitlines() if ":" in line
        )
    return sorted(ports)


def curl_status(url: str, family_flag: str = "", extra: Tuple[str, ...] = ()) -> str:
    """Return the HTTP status ``curl`` reports for *url* (``000`` when it cannot connect)."""
    command = ["curl", "-g", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "15"]
    if family_flag:
        command.append(family_flag)
    command += [*extra, url]
    proc = subprocess.run(command, capture_output=True, text=True, check=False)
    return proc.stdout.strip()[-3:] or "000"


@contextlib.contextmanager
def dummy_interface() -> Iterator[str]:
    """Create a dummy interface that owns a unique-local IPv6 address, and always remove it."""
    created = subprocess.run(
        ["ip", "link", "add", DUMMY_IFACE, "type", "dummy"],
        capture_output=True,
        text=True,
        check=False,
    )
    if created.returncode != 0:
        raise RuntimeError(f"cannot create {DUMMY_IFACE}: {created.stderr.strip()}")
    try:
        subprocess.run(["ip", "link", "set", DUMMY_IFACE, "up"], check=True)
        subprocess.run(["ip", "addr", "add", DUMMY_ADDRESS, "dev", DUMMY_IFACE], check=True)
        yield DUMMY_ADDRESS.split("/", maxsplit=1)[0]
    finally:
        subprocess.run(["ip", "link", "del", DUMMY_IFACE], capture_output=True, check=False)


def main_ipv6_accepts(address: str) -> bool:
    """Return whether ER-MAIN-002's ``oim_ipv6_class_check`` (omnia.sh) accepts *address*."""
    script = str(REPO_ROOT / "src" / "main" / "omnia.sh")
    proc = subprocess.run(
        [
            "bash",
            "-c",
            f"source {script} >/dev/null 2>&1; oim_ipv6_class_check \"$1\"",
            "_",
            address,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout.strip().splitlines()[-1].startswith("OK:")


def interface_exists(name: str = DUMMY_IFACE) -> bool:
    """Return whether a network interface of that name exists."""
    return (
        subprocess.run(["ip", "link", "show", name], capture_output=True, check=False).returncode
        == 0
    )


def median_seconds(samples: List[float]) -> float:
    """Return the median of timed samples."""
    return statistics.median(samples)


def within_budget(measured: float, baseline: float, percent: float) -> bool:
    """Return whether *measured* is at most *percent* percent above *baseline*."""
    return measured <= baseline * (1 + percent / 100.0)


# --------------------------------------------------------------------------- measurements
def budget_verdict(name: str, measured: float, baseline: float, percent: float) -> Tuple[bool, str]:
    """Return (within budget, a sentence with the measured value and the baseline)."""
    ok = within_budget(measured, baseline, percent)
    limit = baseline * (1 + percent / 100.0)
    return ok, (
        f"{name}: measured {measured:.2f}s, baseline {baseline:.2f}s, "
        f"limit {limit:.2f}s (+{percent:g}%): {'within budget' if ok else 'BREACH'}"
    )


@contextlib.contextmanager
def temp_bucket(
    authority: str,
    credentials: Tuple[str, str],
    public_read: bool = False,
) -> Iterator[str]:
    """Create a disposable bucket on MinIO, optionally public-read, and always remove it."""
    name = "zz-nft-" + os.urandom(3).hex()
    with s3cfg_file(authority, credentials) as config:
        made = s3cmd(config, "mb", f"s3://{name}")
        if made.returncode != 0:
            raise RuntimeError(f"cannot create bucket {name}: {made.stderr.strip()[:120]}")
        try:
            if public_read:
                policy = {
                    "Version": "2012-10-17",
                    "Statement": [
                        {
                            "Effect": "Allow",
                            "Principal": "*",
                            "Action": ["s3:GetObject"],
                            "Resource": [f"arn:aws:s3:::{name}/*"],
                        }
                    ],
                }
                with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
                    json.dump(policy, handle)
                try:
                    s3cmd(config, "setpolicy", handle.name, f"s3://{name}")
                finally:
                    os.unlink(handle.name)
            yield name
        finally:
            s3cmd(config, "rb", "--force", "--recursive", f"s3://{name}")


def fetch_load(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    authority: str, bucket: str, key: str, nodes: int, size: int, concurrency: int = 400
) -> Dict[str, Any]:
    """Fetch an object *nodes* times with up to *concurrency* simultaneous clients.

    Each request is a fresh connection, as a PXE-booting node's would be. Returns the number of
    complete downloads, the failures, the wall time and the p50 and p95 latency in seconds.
    """
    host, _, port = authority.rpartition(":")

    def one(_index: int) -> Tuple[bool, float]:
        started = time.time()
        try:
            conn = http.client.HTTPConnection(host.strip("[]"), int(port), timeout=60)
            conn.request("GET", f"/{bucket}/{key}")
            response = conn.getresponse()
            body = response.read()
            conn.close()
            return response.status == 200 and len(body) == size, time.time() - started
        except OSError:
            return False, time.time() - started

    started = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(concurrency, nodes)) as pool:
        results = list(pool.map(one, range(nodes)))
    latencies = sorted(latency for _, latency in results)
    return {
        "nodes": nodes,
        "ok": sum(1 for good, _ in results if good),
        "failed": sum(1 for good, _ in results if not good),
        "seconds": time.time() - started,
        "p50": latencies[len(latencies) // 2],
        "p95": latencies[int(len(latencies) * 0.95)],
    }


def listeners(port: int) -> List[str]:
    """Return the names of the processes that listen on TCP *port* (either family)."""
    proc = subprocess.run(["ss", "-H", "-ltnp"], capture_output=True, text=True, check=False)
    names = []
    for line in proc.stdout.splitlines():
        fields = line.split()
        if len(fields) > 3 and fields[3].rsplit(":", 1)[-1] == str(port):
            names += re.findall(r'\(\("([^"]+)"', line)
    return sorted(set(names))


def dnat_rule_counts(port: int) -> Dict[str, int]:
    """Count the nftables DNAT rules for host TCP *port* per family (netavark hostport rules)."""
    proc = subprocess.run(["nft", "list", "ruleset"], capture_output=True, text=True, check=False)
    counts = {"ip": 0, "ip6": 0}
    pattern = re.compile(rf"tcp dport (?:{port}|\d+-\d+) dnat (ip6?) to")
    for line in proc.stdout.splitlines():
        match = pattern.search(line)
        if not match:
            continue
        span = re.search(r"tcp dport (\d+)(?:-(\d+))?", line)
        low, high = int(span.group(1)), int(span.group(2) or span.group(1))
        if low <= port <= high:
            counts[match.group(1)] += 1
    return counts


def firewalld_rich_rules() -> List[str]:
    """Return the firewalld rich rules of the default zone (empty when firewalld is not running)."""
    proc = subprocess.run(
        ["firewall-cmd", "--list-rich-rules"], capture_output=True, text=True, check=False
    )
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


SHELL_MODULES = (
    "ansible.builtin.shell",
    "ansible.builtin.command",
    "ansible.builtin.raw",
    "shell",
    "command",
    "raw",
)


def shell_interpolations(variable_names: Iterable[str]) -> List[str]:
    """Return role tasks that put one of *variable_names* into a shell or command string.

    A task that passes the value through ``argv`` is safe and is not reported.
    """
    pattern = re.compile("|".join(re.escape(name) for name in variable_names))
    found = []
    for path in sorted(ROLES.glob("*/tasks/*.yml")):
        for task in _walk(yaml.safe_load(path.read_text("utf-8")) or []):
            for module in SHELL_MODULES:
                if module not in task:
                    continue
                args = task[module]
                if isinstance(args, dict) and "argv" in args:
                    continue
                if pattern.search(yaml.safe_dump(args)):
                    found.append(f"{path.relative_to(ROLES)}: {task.get('name')}")
    return found


class IPv4OnlyHealthServer:
    """An HTTP listener on 127.0.0.1 only that answers 200 to every GET (a MinIO stand-in)."""

    def __init__(self):
        class Handler(http.server.BaseHTTPRequestHandler):
            """Answer 200 to every request without logging."""

            def do_GET(self):  # pylint: disable=invalid-name
                """Answer a GET."""
                self.send_response(200)
                self.end_headers()

            def log_message(self, *_args):
                """Stay quiet."""
                return

        self.server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_args):
        self.server.shutdown()
        self.server.server_close()


def configured_s3_provider() -> str:
    """Return the S3 provider of the project's image_build_config.yml (minio when not set)."""
    root = os.environ.get("IMAGE_BUILD_MANAGER_DATA_PATH") or (
        (env_value("OMNIA_DATA_PATH") or "/opt/omnia") + "/image_build_manager"
    )
    project = (
        os.environ.get("OMNIA_PROJECT_NAME") or env_value("OMNIA_PROJECT_NAME") or "project_default"
    )
    try:
        config = yaml.safe_load(
            Path(root, "input", project, "image_build_config.yml").read_text("utf-8")
        )
    except (OSError, yaml.YAMLError):
        return "minio"
    section = (config or {}).get("s3_configurations") or {}
    return str(section.get("provider") or "minio").strip().lower()


def live_lab(require_minio_provider: bool = False) -> Tuple[Optional[Dict[str, Any]], str]:
    """Return (lab, "") for a dual-stack OIM with a running MinIO, else (None, reason to skip).

    With *require_minio_provider* the project's S3 provider must be minio, because only then does
    prepare create the buckets the check reads; an external provider (powerscale) leaves the local
    MinIO unused, and the checks of the local MinIO do not apply.
    """
    ident = oim_identity()
    if not (ident["name"] and ident["ipv4"] and ident["ipv6"]):
        return None, "the OIM must declare a hostname, an IPv4 and an IPv6 address"
    if require_minio_provider and configured_s3_provider() != "minio":
        return (
            None,
            "the S3 provider is not minio, so the local MinIO is not the storage under test",
        )
    if not container_running("minio-server"):
        return None, "MinIO (minio-server) is not running; run prepare first"
    credentials = minio_credentials()
    if credentials is None:
        return None, "the MinIO credentials in its quadlet are not readable"
    return {**ident, "credentials": credentials}, ""
