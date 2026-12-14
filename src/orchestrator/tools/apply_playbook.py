#!/usr/bin/env python3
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

# pylint: disable=wrong-import-position
"""Run an Ansible playbook on one Omnia-managed node, selected by its xname.

The tool resolves the xname through OpenCHAMI SMD and the orchestrator
inventory, runs the playbook as root over the existing passwordless-SSH key,
and optionally runs a second (test) playbook on the same node. It contains no
playbook-specific logic. The last line on standard output is one JSON object
that holds the outcome and the exit status.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import re
import shlex
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:  # pragma: no cover - re-executed under the Omnia venv
    yaml = None

DOMAIN_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DOMAIN_ROOT / "plugins" / "module_utils"))

from openchami.client import OpenChamiClient, OpenChamiError, SMDClient  # noqa: E402
from openchami.identity import XNAME_RE, IdentityError, normalize_service_tag  # noqa: E402

PROG = "apply-playbook"
ENV_FILE = "/etc/omnia/omnia.env"
OMNIA_VARIABLES = (
    "SYSTEM_ADMIN_NIC_IPV4", "OMNIA_DATA_PATH", "OMNIA_PROJECT_NAME", "SYSTEM_HOSTNAME",
    "SYSTEM_DOMAIN_NAME", "OMNIA_VERSION", "OMNIA_VENV_PATH", "CATALOG_FILE_PATH",
    "IMAGE_BUILD_MANAGER_DATA_PATH", "REPO_MANAGER_DATA_PATH", "DISCOVERY_DATA_PATH",
    "ORCHESTRATOR_DATA_PATH", "TELEMETRY_DATA_PATH", "BUILD_STREAM_DATA_PATH")
OPENCHAMI_CA_CERT = "/etc/pki/ca-trust/source/anchors/openchami.pem"
OPENCHAMI_PORT = 8443
VAULT_KEY_NAME = ".orchestrator_credentials_key"
REEXEC_GUARD = "APPLY_PLAYBOOK_REEXEC"

OUTCOMES = {
    "test_passed": 0,
    "precondition_failed": 1,
    "host_unreachable": 2,
    "applied_no_test": 3,
    "main_playbook_failed": 4,
    "test_failed": 5,
}
ANSIBLE_RC_UNREACHABLE = 3
NOTE_UNVERIFIED = "Path MTU was not verified."
NOTE_VERIFIED = "Only one path from the changed interface to the probe target was verified."

HOSTNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
PROJECT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
DOMAIN_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$")
PATTERN_RE = re.compile(r"[\s,*?\[\]]")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
ENV_LINE_RE = re.compile(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$")
ENV_QUOTED_RE = re.compile(r"""^(["'])(.*)\1\s*(?:#.*)?$""")
ENV_REF_RE = re.compile(r"\$\{(\w+)\}|\$(\w+)")


class PreconditionError(Exception):
    """Raised when a usage or precondition check stops the run."""


def warn(message: str) -> None:
    """Report a condition that does not stop the run."""
    print(f"{PROG}: warning: {message}", flush=True)


@dataclasses.dataclass(frozen=True)
class Node:
    """One node the tool can target."""

    hostname: str
    admin_address: str
    group: str
    service_tag: str
    xname: str = ""


@dataclasses.dataclass
class RunContext:
    """What is known about the run, for the result line."""

    xname: str | None = None
    hostname: str | None = None
    test_requested: bool = False


@dataclasses.dataclass
class Settings:
    """Orchestrator paths and OpenCHAMI endpoints resolved from the environment."""

    env: dict[str, str]

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None,
                 env_file: str = ENV_FILE) -> "Settings":
        """Build settings; like omnia.sh, the Omnia env file is authoritative.

        When the file can be read, the Omnia variables of the caller's environment are
        dropped first, so a caller cannot redirect the data, project or venv paths.

        Args:
            environ: Environment mapping; defaults to the process environment.
            env_file: Omnia environment file; defaults to the installed file.

        Returns:
            The resolved settings.
        """
        env = dict(os.environ if environ is None else environ)
        try:
            lines = Path(env_file).read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            lines = []
        except OSError as exc:
            warn(f"cannot read {env_file} ({exc.strerror}); using the process environment")
            lines = []
        if lines:
            for name in OMNIA_VARIABLES:
                env.pop(name, None)
        for raw in lines:
            match = ENV_LINE_RE.match(raw.strip())
            if not match:
                continue
            value = match.group(2).strip()
            quoted = ENV_QUOTED_RE.match(value)
            value = quoted.group(2) if quoted else re.split(r"\s+#", value, maxsplit=1)[0]
            env[match.group(1)] = ENV_REF_RE.sub(
                lambda ref: env.get(ref.group(1) or ref.group(2), ""), value)
        return cls(env)

    def validate(self) -> None:
        """Reject values that could redirect the tool outside the Omnia data tree.

        Raises:
            PreconditionError: For an unsafe project, host or domain name or a symlinked root.
        """
        checks = ((PROJECT_RE, self.project, "OMNIA_PROJECT_NAME"),
                  (HOSTNAME_RE, self._get("SYSTEM_HOSTNAME", "oim"), "SYSTEM_HOSTNAME"),
                  (DOMAIN_RE, self._get("SYSTEM_DOMAIN_NAME", "omnia.cluster"),
                   "SYSTEM_DOMAIN_NAME"))
        for pattern, value, name in checks:
            if not pattern.fullmatch(value):
                raise PreconditionError(f"{name} {value[:100]!r} is not a valid name")
        for root in (self.orchestrator_data_path, self.venv_path):
            if Path(root).is_symlink():
                raise PreconditionError(f"{root} is a symbolic link; Omnia paths must not be")

    def _get(self, key: str, default: str) -> str:
        return self.env.get(key) or default

    @property
    def data_path(self) -> str:
        """Root data directory of Omnia."""
        return self._get("OMNIA_DATA_PATH", "/opt/omnia")

    @property
    def orchestrator_data_path(self) -> str:
        """Data directory of the orchestrator domain."""
        return self._get("ORCHESTRATOR_DATA_PATH", f"{self.data_path}/orchestrator")

    @property
    def project(self) -> str:
        """Omnia project name."""
        return self._get("OMNIA_PROJECT_NAME", "project_default")

    @property
    def venv_path(self) -> str:
        """Python virtual environment of the OIM."""
        return self._get("OMNIA_VENV_PATH", f"{self.data_path}/venv")

    @property
    def inventory_path(self) -> Path:
        """Orchestrator inventory published by provisioning."""
        return (Path(self.orchestrator_data_path) / "output" / self.project
                / "orchestrator_inventory.yml")

    @property
    def vault_key_path(self) -> Path:
        """Orchestrator Vault key file."""
        return Path(self.orchestrator_data_path) / "input" / self.project / VAULT_KEY_NAME

    @property
    def openchami_url(self) -> str:
        """Gateway URL of OpenCHAMI."""
        host = self._get("SYSTEM_HOSTNAME", "oim")
        domain = self._get("SYSTEM_DOMAIN_NAME", "omnia.cluster")
        return f"https://{host}.{domain}:{OPENCHAMI_PORT}"


class _Parser(argparse.ArgumentParser):
    """Argument parser that reports errors as precondition failures."""

    def error(self, message: str):
        raise PreconditionError(f"usage error: {message}")


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""
    parser = _Parser(
        prog=PROG, allow_abbrev=False,
        description="Run an Ansible playbook on one Omnia-managed node, selected by xname.",
        epilog="Exit status: 0 test_passed, 1 precondition_failed, 2 host_unreachable, "
               "3 applied_no_test, 4 main_playbook_failed, 5 test_failed. The last line "
               "on standard output is a JSON result.")
    parser.add_argument("--host-xname", action="append", metavar="XNAME",
                        help="xname of one node known to SMD and the orchestrator inventory")
    parser.add_argument("--playbook", metavar="PATH", help="playbook to run on the node")
    parser.add_argument("--test", metavar="PATH",
                        help="playbook to run afterwards if the main playbook succeeded")
    parser.add_argument("--list-hosts", action="store_true",
                        help="list the nodes that can be targeted; takes no other option")
    parser.add_argument("--dry-run", action="store_true",
                        help="check the preconditions and show what would run; run nothing")
    return parser


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse and validate the command line.

    Args:
        argv: Arguments without the program name.

    Returns:
        The parsed namespace.

    Raises:
        PreconditionError: For an unsupported flag or an invalid combination.
    """
    args, extra = build_parser().parse_known_args(argv)
    if extra:
        token = extra[0].split("=", 1)[0]
        kind = "unsupported option" if token.startswith("-") else "unexpected argument"
        raise PreconditionError(f"usage error: {kind} {token!r}")
    if args.list_hosts:
        given = [name for name, value in (("--host-xname", args.host_xname),
                                          ("--playbook", args.playbook),
                                          ("--test", args.test),
                                          ("--dry-run", args.dry_run)) if value]
        if given:
            raise PreconditionError("usage error: --list-hosts stands alone and cannot be "
                                    f"used with {', '.join(given)}")
        return args
    if not args.host_xname or len(args.host_xname) != 1:
        raise PreconditionError("usage error: exactly one --host-xname is required")
    if not args.playbook:
        raise PreconditionError("usage error: --playbook is required")
    return args


def check_xname_argument(value: str) -> str:
    """Accept one Omnia node xname and nothing else.

    Args:
        value: The --host-xname value.

    Returns:
        The xname.

    Raises:
        PreconditionError: For a pattern, a list, ``all`` or a non-xname value.
    """
    shown = value[:100]
    if value.lower() == "all" or PATTERN_RE.search(value):
        raise PreconditionError(
            f"--host-xname accepts exactly one xname; rejected {shown!r} "
            "(no wildcards, 'all' or lists)")
    if not XNAME_RE.fullmatch(value):
        raise PreconditionError(
            f"unknown xname {shown!r}: it is not the xname of an Omnia node "
            "(the OIM and hosts outside Omnia cannot be targeted)")
    return value


def check_playbook(path: str, label: str, xname: str) -> Path:
    """Check that a playbook file exists and is readable.

    Raises:
        PreconditionError: When it does not.
    """
    resolved = Path(path).expanduser().resolve()
    if not resolved.is_file() or not os.access(resolved, os.R_OK):
        raise PreconditionError(f"{label} playbook {path!r} does not exist or is not "
                                f"readable (xname {xname})")
    return resolved


def check_trusted(path: Path, root: Path, what: str) -> Path:
    """Require a regular file below a root that only root or the caller can write.

    Args:
        path: The file to check.
        root: The directory the file must be in.
        what: Description for the error message.

    Returns:
        The path.

    Raises:
        PreconditionError: For a missing file, a symlink, a path outside the root, or a file
            that is group or world writable or owned by another user.
    """
    if path.is_symlink() or not path.is_file():
        raise PreconditionError(f"{what} {path} does not exist or is not a regular file")
    if not path.resolve().is_relative_to(root.resolve()):
        raise PreconditionError(f"{what} {path} is outside {root}")
    info = path.stat()
    if info.st_mode & 0o022 or info.st_uid not in (0, os.geteuid()):
        raise PreconditionError(f"{what} {path} must be owned by root and not be writable "
                                "by group or others")
    return path


def find_ansible_playbook(settings: Settings) -> str:
    """Locate ansible-playbook in the OIM virtual environment only.

    Raises:
        PreconditionError: When it is not available or not trusted.
    """
    venv = Path(settings.venv_path)
    candidate = venv / "bin" / "ansible-playbook"
    if not candidate.exists():
        raise PreconditionError(f"ansible-playbook is not available in the OIM virtual "
                                f"environment {venv}")
    return str(check_trusted(candidate, venv, "ansible-playbook"))


def inventory_nodes(settings: Settings) -> list[Node]:
    """Read the orchestrator inventory after checking that the file is trusted."""
    root = Path(settings.orchestrator_data_path)
    return load_inventory(check_trusted(settings.inventory_path, root, "orchestrator inventory"))


def load_inventory(path: Path) -> list[Node]:
    """Read the nodes of the orchestrator inventory.

    Args:
        path: The orchestrator inventory file.

    Returns:
        Nodes that carry an administrative address and a service tag.

    Raises:
        PreconditionError: When the inventory cannot be read.
    """
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise PreconditionError(
            f"orchestrator inventory {path} cannot be read: {exc.strerror}") from exc
    except yaml.YAMLError as exc:
        raise PreconditionError(f"orchestrator inventory {path} is not valid YAML") from exc
    children = ((data or {}).get("all") or {}).get("children") or {}
    nodes = []
    for group, body in children.items():
        for hostname, hostvars in ((body or {}).get("hosts") or {}).items():
            hostvars = hostvars or {}
            address, tag = hostvars.get("ansible_host"), hostvars.get("service_tag")
            if not (address and tag):
                continue
            if not HOSTNAME_RE.fullmatch(str(hostname)):
                warn(f"inventory host {str(hostname)[:100]!r} skipped: not a valid host name")
                continue
            try:
                tag = normalize_service_tag(tag)
            except IdentityError:
                warn(f"inventory host {hostname} skipped: invalid service tag")
                continue
            nodes.append(Node(str(hostname), str(address), str(group), tag))
    return nodes


def get_access_token(run: Callable[..., Any] = subprocess.run, attempts: int = 3,
                     delay: float = 2.0, sleep: Callable[[float], None] = time.sleep) -> str:
    """Obtain a TokenSmith JWT with the OIM's gen_access_token helper.

    Raises:
        PreconditionError: When no token can be issued.
    """
    command = ["bash", "-lc", "gen_access_token"]
    if os.geteuid() != 0:
        command.insert(0, "sudo")
    reason = "no attempt"
    for attempt in range(attempts):
        try:
            result = run(command, capture_output=True, text=True, timeout=60, check=False)
            token = result.stdout.strip() if result.returncode == 0 else ""
            reason = f"exit status {result.returncode}" if result.returncode else "empty token"
        except (OSError, subprocess.SubprocessError) as exc:
            token, reason = "", type(exc).__name__
        if token and token != "null":
            return token
        if attempt + 1 < attempts:
            sleep(delay)
    raise PreconditionError("OpenCHAMI is unreachable: no access token could be issued "
                            f"(last attempt: {reason}; check the tokensmith service)")


def read_smd_nodes(smd: SMDClient) -> dict[str, str]:
    """Return the SMD node components with their normalized service tag.

    Args:
        smd: Client of the SMD API.

    Returns:
        Mapping of xname to service tag (empty when SMD holds none).
    """
    nodes = {item["ID"]: "" for item in smd.components()
             if item.get("Type") == "Node" and item.get("ID")}
    for record in smd.hardware_inventory():
        xname = record.get("ID")
        if str(record.get("Type", "")).lower() != "node" or xname not in nodes:
            continue
        serial = (((record.get("PopulatedFRU") or {}).get("NodeFRUInfo") or {})
                  .get("SerialNumber"))
        try:
            nodes[xname] = normalize_service_tag(serial) if serial else ""
        except IdentityError:
            warn(f"SMD node {xname} has an unusable serial number")
            nodes[xname] = ""
    return nodes


def match_inventory(tag: str, inventory: list[Node]) -> list[Node]:
    """Return the inventory nodes that have the service tag."""
    return [node for node in inventory if tag and node.service_tag == tag]


def resolve_node(xname: str, inventory: list[Node], smd_nodes: dict[str, str]) -> Node:
    """Map an xname to one inventory node through its service tag.

    Raises:
        PreconditionError: When SMD or the inventory do not both know the node.
    """
    if xname not in smd_nodes:
        raise PreconditionError(f"unknown xname {xname!r}: no node with that xname is "
                                "known to SMD")
    tag = smd_nodes[xname]
    if not tag:
        raise PreconditionError(f"node {xname} has no service tag in SMD Hardware Inventory")
    matches = match_inventory(tag, inventory)
    if not matches:
        raise PreconditionError(f"node {xname} is in SMD but not in the orchestrator "
                                "inventory")
    if len(matches) > 1:
        raise PreconditionError(f"node {xname} matches more than one inventory host")
    return dataclasses.replace(matches[0], xname=xname)


def targetable_nodes(inventory: list[Node], smd_nodes: dict[str, str]) -> list[Node]:
    """List every node known to both SMD and the inventory, sorted by xname."""
    found = []
    for xname in sorted(smd_nodes):
        matches = match_inventory(smd_nodes[xname], inventory)
        if len(matches) == 1:
            found.append(dataclasses.replace(matches[0], xname=xname))
    return found


def format_hosts(nodes: list[Node]) -> str:
    """Format the node listing as aligned columns."""
    rows = [("XNAME", "HOSTNAME", "ADMIN_ADDRESS", "GROUP")]
    rows += [(n.xname, n.hostname, n.admin_address, n.group) for n in nodes]
    widths = [max(len(row[i]) for row in rows) for i in range(4)]
    return "\n".join("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip()
                     for row in rows)


def load_smd_nodes(settings: Settings) -> dict[str, str]:
    """Read SMD through the orchestrator's verified OpenCHAMI client.

    Raises:
        PreconditionError: When OpenCHAMI cannot be reached or trusted.
    """
    token = get_access_token()
    try:
        client = OpenChamiClient(settings.openchami_url, token, ca_cert=OPENCHAMI_CA_CERT)
        return read_smd_nodes(SMDClient(client))
    except (OpenChamiError, ValueError) as exc:
        raise PreconditionError("OpenCHAMI is unreachable or rejected the request: "
                                + str(exc).replace(token, "***")) from exc


def build_command(ansible: str, inventory: Path, node: Node, playbook: Path) -> list[str]:
    """Build the ansible-playbook command line for one node and one playbook."""
    return [ansible, "-i", str(inventory), "--limit", node.hostname, "-u", "root",
            str(playbook)]


def build_env(settings: Settings) -> dict[str, str]:
    """Environment for ansible-playbook: orchestrator config and Vault key file path."""
    env = dict(settings.env)
    env["ANSIBLE_CONFIG"] = str(DOMAIN_ROOT / "ansible.cfg")
    env["PATH"] = f"{Path(settings.venv_path) / 'bin'}{os.pathsep}{env.get('PATH', '')}"
    key = settings.vault_key_path
    if key.exists():
        check_trusted(key, Path(settings.orchestrator_data_path), "Vault key file")
        if key.stat().st_mode & 0o077:
            raise PreconditionError(f"Vault key file {key} must not be accessible to group "
                                    "or others (mode 0600)")
        env["ANSIBLE_VAULT_PASSWORD_FILE"] = str(key)
    return env


def run_ansible(command: list[str], env: dict[str, str], hostname: str,
                popen: Callable[..., Any] = subprocess.Popen) -> tuple[int, bool]:
    """Run ansible-playbook, stream its output and detect that the host was played.

    Args:
        command: The command line.
        env: Environment of the child process.
        hostname: Host that must appear in the play recap.
        popen: Process factory, replaceable in tests.

    Returns:
        The exit status and whether a play ran on the host.
    """
    recap = re.compile(rf"^{re.escape(hostname)}\s*:\s+ok=\d+")
    played = False
    with popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
               text=True, errors="replace") as proc:
        try:
            for line in proc.stdout:
                sys.stdout.write(line)
                sys.stdout.flush()
                played = played or bool(recap.match(ANSI_RE.sub("", line)))
        except KeyboardInterrupt:
            warn("interrupted; waiting for ansible-playbook to stop")
        return proc.wait(), played


def finish(ctx: RunContext, outcome: str, message: str) -> int:
    """Print the message and the JSON result line; return the exit status."""
    if outcome not in ("test_passed", "applied_no_test"):
        print(f"{PROG}: {message}")
    note = NOTE_VERIFIED if outcome == "test_passed" else NOTE_UNVERIFIED
    result = {"xname": ctx.xname, "hostname": ctx.hostname, "outcome": outcome,
              "exit_status": OUTCOMES[outcome], "test_requested": ctx.test_requested,
              "path_mtu_verified": outcome == "test_passed",
              "detail": f"{message.rstrip('.')}. {note}"}
    print(json.dumps(result), flush=True)
    return OUTCOMES[outcome]


def play(commands: list[list[str]], env: dict[str, str], node: Node) -> tuple[str, str]:
    """Run the main playbook and, when it succeeded, the test playbook.

    Args:
        commands: The main command, followed by the test command when requested.
        env: Environment of the child processes.
        node: The target node.

    Returns:
        The outcome and a message.
    """
    xname = node.xname
    code, played = run_ansible(commands[0], env, node.hostname)
    if code == ANSIBLE_RC_UNREACHABLE:
        return "host_unreachable", f"{node.hostname} ({xname}) is unreachable over SSH"
    if code != 0 or not played:
        reason = f"exit status {code}" if code else "no play ran on the host"
        return "main_playbook_failed", f"main playbook failed for {xname}: {reason}"
    if len(commands) == 1:
        return "applied_no_test", f"main playbook succeeded on {xname}; no test was requested."
    code, played = run_ansible(commands[1], env, node.hostname)
    if code != 0 or not played:
        return "test_failed", (f"test playbook failed for {xname}; the changes of the main "
                               "playbook were not reverted.")
    return "test_passed", f"main and test playbooks succeeded on {xname}."


def execute(argv: list[str], settings: Settings, ctx: RunContext) -> int:
    """Run the tool.

    Args:
        argv: Command-line arguments without the program name.
        settings: Resolved environment settings.
        ctx: Context that receives the xname, hostname and test flag.

    Returns:
        The exit status.

    Raises:
        PreconditionError: When a usage error or an unmet precondition stops the run.
    """
    args = parse_args(argv)
    settings.validate()
    if args.list_hosts:
        nodes = targetable_nodes(inventory_nodes(settings), load_smd_nodes(settings))
        print(format_hosts(nodes))
        return 0
    ctx.xname = args.host_xname[0][:200]
    ctx.test_requested = bool(args.test)
    xname = check_xname_argument(args.host_xname[0])
    playbook = check_playbook(args.playbook, "main", xname)
    test = check_playbook(args.test, "test", xname) if args.test else None
    ansible = find_ansible_playbook(settings)
    env = build_env(settings)
    node = resolve_node(xname, inventory_nodes(settings), load_smd_nodes(settings))
    ctx.hostname = node.hostname
    commands = [build_command(ansible, settings.inventory_path, node, path)
                for path in (playbook, test) if path]
    if args.dry_run:
        print(f"Dry run: nothing was run.\nHost: {node.xname} {node.hostname} "
              f"{node.admin_address} {node.group}\nWould run:")
        print("\n".join(f"  {shlex.join(command)}" for command in commands))
        return 0
    return finish(ctx, *play(commands, env, node))


def reexec_in_venv(settings: Settings, argv: list[str]) -> None:  # pragma: no cover
    """Re-run under the OIM virtual environment when PyYAML is not importable."""
    python = Path(settings.venv_path) / "bin" / "python3"
    if python.is_file() and not os.environ.get(REEXEC_GUARD):
        os.environ[REEXEC_GUARD] = "1"
        os.execv(str(python), [str(python), str(Path(__file__).resolve()), *argv])
    raise PreconditionError("PyYAML is not available; run omnia.sh --setup-venv")


def main(argv: list[str] | None = None, environ: dict[str, str] | None = None,
         env_file: str = ENV_FILE) -> int:
    """Entry point.

    Args:
        argv: Arguments without the program name; defaults to ``sys.argv``.
        environ: Environment mapping; defaults to the process environment.
        env_file: Omnia environment file; defaults to the installed file.

    Returns:
        The exit status.
    """
    argv = sys.argv[1:] if argv is None else argv
    settings, ctx = Settings.from_env(environ, env_file), RunContext()
    try:
        if yaml is None:
            reexec_in_venv(settings, argv)
        return execute(argv, settings, ctx)
    except PreconditionError as exc:
        return finish(ctx, "precondition_failed", str(exc))


if __name__ == "__main__":
    sys.exit(main())
