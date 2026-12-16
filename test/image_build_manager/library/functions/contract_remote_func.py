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

"""External OIM helpers (paramiko SSH and SFTP).

Run ``repo_manager`` and ``image_build_manager`` on an external OIM (OIM1), fetch their
output contracts (``repo_status.yml``, ``build_status.yml``) and certificates to this
OIM (OIM2), clean up the external OIM, and check readiness.  Connection details come
from the ``external_oim`` block of ``test_config.yml`` (or ``SVT_EXTERNAL_*`` variables)
and ``external_oim_password`` of ``test_creds.yml``.
"""

import logging
import os
import re
import shlex
import time
from typing import Any, Dict, Optional

import paramiko
import yaml

from library.vars.test_case_vars import TEST_CASES

# Phase 4: telemetry remote constants
_ORCHESTRATOR_REMOTE_TIMEOUT = 10800  # orchestrator provision + pxeboot
_ORCHESTRATOR_INVENTORY_FILENAME = "orchestrator_inventory.yml"
_ORCHESTRATOR_BMC_GROUP_FILENAME = "bmc_group_data.csv"

_REPO_STATUS_FILENAME = "repo_status.yml"
_CERT_LOCAL_NAME = "pulp_certificate.pem"
_BUILD_STATUS_FILENAME = "build_status.yml"
_DEFAULT_TIMEOUT = 3600  # full repo_manager run
_STATUS_ONLY_TIMEOUT = 120  # --tags status only
_CLEANUP_TIMEOUT = 600  # cleanup tags
_SYSTEM_ENV_FILE = "/etc/omnia/omnia.env"
_SSH_ERRORS = (paramiko.SSHException, OSError)
_SENSITIVE_RE = re.compile(
    r"(password|secret|token|credential|api.key)\s*[:=]",
    re.IGNORECASE,
)
_log = logging.getLogger(__name__)


def external_oim_secret() -> str:
    """Return the external OIM SSH secret from test_creds.yml or SVT_EXTERNAL_OIM_PASS."""
    from omnia_auto import load_test_credentials  # pylint: disable=import-outside-toplevel
    return (load_test_credentials().get("external_oim_password") or
            os.environ.get("SVT_EXTERNAL_OIM_PASS", ""))


def external_oim_config(config: Dict[str, Any]) -> Dict[str, Any]:
    """Return the validated ``external_oim`` settings (config value, else SVT env, else default).

    Raises:
        ValueError: If ``external_oim`` is not a mapping or has no ``ip``.
    """
    block = config.get("external_oim", {})
    if not isinstance(block, dict):
        raise ValueError("external_oim must be a mapping in test_config.yml")

    def pick(key: str, env: str, default: Any = "") -> str:
        return str(block.get(key) or os.environ.get(env) or default).strip()

    ip = pick("ip", "SVT_EXTERNAL_OIM_IP")
    omnia_path = pick("omnia_path", "SVT_EXTERNAL_OMNIA_PATH")
    if not ip or not omnia_path:
        raise ValueError(
            "external_oim.ip and external_oim.omnia_path are required in test_config.yml "
            "(or SVT_EXTERNAL_OIM_IP / SVT_EXTERNAL_OMNIA_PATH) for remote repo_manager execution"
        )
    return {
        "ip": ip,
        "ssh_user": pick("ssh_user", "SVT_EXTERNAL_OIM_USER", "root"),
        "ssh_port": int(pick("ssh_port", "SVT_EXTERNAL_OIM_SSH_PORT", 22)),
        "omnia_path": omnia_path,
        "known_hosts": pick("known_hosts", "SVT_EXTERNAL_OIM_KNOWN_HOSTS"),
        "skip_host_key": pick("skip_host_key", "SVT_EXTERNAL_OIM_SKIP_HOST_KEY"),
        "repo_manager_tags": str(
            block.get("repo_manager_tags", "prepare,precheck,download,status")),
        "project_name": pick("project_name", "SVT_EXTERNAL_PROJECT_NAME", "project_default"),
    }


def _connect(oim_cfg: Dict[str, Any], password: str) -> paramiko.SSHClient:
    """Open an SSH connection; use RejectPolicy when known_hosts is set, else AutoAddPolicy."""
    client = paramiko.SSHClient()
    known_hosts = oim_cfg.get("known_hosts", "")
    skip_host_key = str(oim_cfg.get("skip_host_key", "")).lower() == "true"
    if known_hosts:
        if not os.path.isfile(known_hosts):
            raise FileNotFoundError(
                f"known_hosts file not found: {known_hosts}; fix the path or set "
                "skip_host_key=true to opt in to unverified connections")
        client.load_host_keys(known_hosts)
        client.set_missing_host_key_policy(paramiko.RejectPolicy())
    elif skip_host_key:
        _log.warning("%s: host key is NOT verified (skip_host_key=true)",
                     oim_cfg["ip"])
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())  # nosec B507
    else:
        _log.warning("%s: host key is NOT verified (known_hosts not set); "
                     "set known_hosts or skip_host_key=true", oim_cfg["ip"])
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())  # nosec B507
    client.connect(oim_cfg["ip"], port=oim_cfg["ssh_port"], username=oim_cfg["ssh_user"],
                   password=password, timeout=30)
    return client


def _run(client: paramiko.SSHClient, command: str) -> str:
    """Run a fixed read-only command on the external OIM and return its stdout."""
    _, stdout, _ = client.exec_command(command)  # nosec B601  # fixed or shlex-quoted
    return stdout.read().decode().strip()


def _remote_env(client: paramiko.SSHClient, oim_cfg: Optional[Dict[str, Any]] = None
                ) -> Dict[str, str]:
    """Return KEY=value pairs from the external OIM's omnia.env (repo template, then /etc)."""
    candidates = [_SYSTEM_ENV_FILE]
    if oim_cfg and oim_cfg.get("omnia_path"):
        candidates.insert(0, os.path.join(oim_cfg["omnia_path"], "src", "main", "omnia.env"))
    for path in candidates:
        raw = _run(client, f"cat {shlex.quote(path)} 2>/dev/null")
        if raw:
            return {k.strip(): v.strip().strip("\"'")
                    for line in raw.splitlines()
                    for k, sep, v in [line.strip().partition("=")]
                    if sep and not k.startswith("#")}
    return {}


def _venv_activate(env: Dict[str, str]) -> str:
    """Return the activate script of the external OIM's Omnia venv."""
    venv = env.get("OMNIA_VENV_PATH") or os.path.join(env.get("OMNIA_DATA_PATH", ""), "venv")
    return os.path.join(venv, "bin", "activate")


def _drain_channel(channel, timeout: int, emit) -> Optional[str]:
    """Poll *channel* until exit or *timeout*; returns error string on timeout."""
    deadline = time.time() + timeout
    while not channel.exit_status_ready():
        if time.time() > deadline:
            channel.close()
            return f"Timed out after {timeout}s waiting for the remote playbook"
        for ready, recv in ((channel.recv_ready, channel.recv),
                            (channel.recv_stderr_ready, channel.recv_stderr)):
            if ready():
                emit(recv(8192))
        time.sleep(0.1)
    for ready, recv in ((channel.recv_ready, channel.recv),
                        (channel.recv_stderr_ready, channel.recv_stderr)):
        while ready():
            emit(recv(8192))
    return None


def _run_remote_playbook(  # pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals
    oim_cfg: Dict[str, Any], password: str, domain: str, playbook: str,
    tags: str, timeout: int, log_callback=None,
) -> Dict[str, Any]:
    """Run ``<playbook> --tags <tags>`` on the external OIM via SSH.

    Returns ``{success, rc, output, duration[, error]}``.
    """
    pb_dir = os.path.join(oim_cfg["omnia_path"], "src", domain, "playbooks")
    start, lines = time.time(), []

    def outcome(rc: int, error: str = "") -> Dict[str, Any]:
        out = {"success": rc == 0, "rc": rc, "output": "\n".join(lines),
               "duration": time.time() - start}
        return {**out, "error": error} if error else out

    def emit(raw: bytes) -> None:
        for line in raw.decode("utf-8", errors="replace").splitlines():
            lines.append("[filtered: possible credential]" if _SENSITIVE_RE.search(line) else line)
            if log_callback:
                log_callback(lines[-1])

    try:
        client = _connect(oim_cfg, password)
    except _SSH_ERRORS as exc:
        return outcome(-1, f"SSH connection failed: {exc}")
    try:
        env = _remote_env(client, oim_cfg)
        if not env.get("OMNIA_DATA_PATH") and not env.get("OMNIA_VENV_PATH"):
            return outcome(-1, "no OMNIA_DATA_PATH or OMNIA_VENV_PATH in omnia.env")
        cmd = (f"source {shlex.quote(_venv_activate(env))} && cd {shlex.quote(pb_dir)} && "
               f"ansible-playbook {shlex.quote(playbook)} --tags {shlex.quote(tags)}")
        channel = client.get_transport().open_session()
        channel.exec_command(  # nosec B601  # inputs quoted with shlex
            f"bash -lc {shlex.quote(cmd)}")
        err = _drain_channel(channel, timeout, emit)
        return outcome(-1, err) if err else outcome(channel.recv_exit_status())
    except _SSH_ERRORS as exc:
        return outcome(-1, str(exc))
    finally:
        client.close()


def run_remote_repo_manager(
    oim_cfg: Dict[str, Any], password: str,
    timeout: Optional[int] = None, log_callback=None,
) -> Dict[str, Any]:
    """Run ``repo_manager.yml --tags <tags>`` on the external OIM."""
    tags = oim_cfg["repo_manager_tags"]
    if timeout is None:
        timeout = _STATUS_ONLY_TIMEOUT if tags.strip() == "status" else _DEFAULT_TIMEOUT
    return _run_remote_playbook(oim_cfg, password, "repo_manager", "repo_manager.yml",
                                tags, timeout, log_callback)


def run_remote_image_build_manager(
    oim_cfg: Dict[str, Any], password: str,
    timeout: Optional[int] = None, log_callback=None,
) -> Dict[str, Any]:
    """Run ``image_build_manager.yml --tags <tags>`` on the external OIM."""
    tags = oim_cfg["image_build_manager_tags"]
    if timeout is None:
        timeout = _STATUS_ONLY_TIMEOUT if tags.strip() == "status" else _DEFAULT_TIMEOUT
    return _run_remote_playbook(oim_cfg, password, "image_build_manager", "image_build_manager.yml",
                                tags, timeout, log_callback)


def fetch_repo_status(
    oim_cfg: Dict[str, Any],
    password: str,
    local_dest: str,
) -> Dict[str, Any]:
    """Fetch repo_status.yml and its Pulp certificate from the external OIM by SFTP.

    The local repo_status.yml is rewritten to name the local copy of the certificate.
    Returns ``{success, path, remote_path[, error]}``.
    """
    remote_path = ""

    def outcome(error="", path=""):
        out = {"success": not error, "path": path, "remote_path": remote_path}
        return {**out, "error": error} if error else out

    try:
        client = _connect(oim_cfg, password)
    except _SSH_ERRORS as exc:
        return outcome(f"SSH connection failed: {exc}")
    try:
        data_path = _remote_env(client, oim_cfg).get("OMNIA_DATA_PATH", "")
        if not data_path:
            return outcome("no OMNIA_DATA_PATH in omnia.env on the external OIM")
        remote_path = os.path.join(data_path, "repo_manager", "output",
                                   oim_cfg["project_name"], _REPO_STATUS_FILENAME)
        os.makedirs(local_dest, exist_ok=True)
        local_path = os.path.join(local_dest, _REPO_STATUS_FILENAME)
        sftp = client.open_sftp()
        try:
            try:
                sftp.get(remote_path, local_path)
            except FileNotFoundError:
                return outcome(f"repo_status.yml not found at {remote_path}")
            with open(local_path, "r", encoding="utf-8") as fh:
                data = yaml.safe_load(fh)
            if not isinstance(data, dict) or "repositories" not in data:
                return outcome("Fetched file is not a valid repo_status.yml", local_path)
            certs = data.get("repo_manager", {}).get("certificates", {})
            if certs.get("server_crt"):
                local_cert = os.path.join(local_dest, _CERT_LOCAL_NAME)
                try:
                    sftp.get(certs["server_crt"], local_cert)
                except OSError:
                    local_cert = ""
                if local_cert:
                    certs["server_crt"], certs["certs_dir"] = local_cert, local_dest
                    with open(local_path, "w", encoding="utf-8") as fh:
                        yaml.dump(data, fh, default_flow_style=False)
        finally:
            sftp.close()
        return outcome(path=local_path)
    except (*_SSH_ERRORS, yaml.YAMLError) as exc:
        return outcome(str(exc))
    finally:
        client.close()


def verify_remote_oim_ready(oim_cfg: Dict[str, Any], password: str) -> Dict[str, Any]:
    """Check that the external OIM is reachable with repo_manager and the Omnia venv."""
    fail = {"success": False, "hostname": "", "details": ""}
    try:
        client = _connect(oim_cfg, password)
    except _SSH_ERRORS as exc:
        return {**fail, "error": f"Cannot reach external OIM at {oim_cfg['ip']}: {exc}"}
    try:
        hostname = _run(client, "hostname")
        env = _remote_env(client, oim_cfg)
        pb = os.path.join(oim_cfg["omnia_path"], "src", "repo_manager", "playbooks",
                          "repo_manager.yml")
        pb_ok = _run(client, f"test -f {shlex.quote(pb)} && echo ok") == "ok"
        venv_ok = _run(client, f"test -f {shlex.quote(_venv_activate(env))} && echo ok") == "ok"
    except _SSH_ERRORS as exc:
        return {**fail, "error": f"Command failed on external OIM {oim_cfg['ip']}: {exc}"}
    finally:
        client.close()
    details = (f"hostname={hostname}, admin_ip={env.get('SYSTEM_ADMIN_NIC_IPV4', '')}, "
               f"playbook={'found' if pb_ok else 'MISSING'}, "
               f"venv={'found' if venv_ok else 'MISSING'}, "
               f"data_path={env.get('OMNIA_DATA_PATH') or 'MISSING'}")
    ok = pb_ok and venv_ok and bool(env.get("OMNIA_DATA_PATH"))
    return {"success": ok, "hostname": hostname, "details": details,
            "error": "" if ok else f"External OIM not ready: {details}"}


# ── Phase 2: cleanup ──────────────────────────────────────────────────

def cleanup_remote_repo_manager(
    oim_cfg: Dict[str, Any], password: str, log_callback=None,
) -> Dict[str, Any]:
    """Run ``repo_manager.yml --tags cleanup`` on the external OIM (OIM1)."""
    return _run_remote_playbook(oim_cfg, password, "repo_manager", "repo_manager.yml",
                                "cleanup", _CLEANUP_TIMEOUT, log_callback)


def cleanup_remote_image_build_manager(
    oim_cfg: Dict[str, Any], password: str, log_callback=None,
) -> Dict[str, Any]:
    """Run ``image_build_manager.yml --tags cleanup`` on the external OIM (OIM1)."""
    return _run_remote_playbook(oim_cfg, password, "image_build_manager",
                                "image_build_manager.yml", "cleanup",
                                _CLEANUP_TIMEOUT, log_callback)


def verify_remote_cleanup(
    oim_cfg: Dict[str, Any], password: str,
) -> Dict[str, Any]:
    """Check that the external OIM's repo_status.yml and build_status.yml are gone.

    Returns ``{success, details, error}``.
    """
    try:
        client = _connect(oim_cfg, password)
    except _SSH_ERRORS as exc:
        return {"success": False, "details": "", "error": str(exc)}
    try:
        data_path = _remote_env(client, oim_cfg).get("OMNIA_DATA_PATH", "")
        if not data_path:
            return {"success": False, "details": "",
                    "error": "no OMNIA_DATA_PATH in omnia.env"}
        project = oim_cfg["project_name"]
        leftovers = [
            path for path in (
                os.path.join(data_path, "repo_manager", "output", project, _REPO_STATUS_FILENAME),
                os.path.join(data_path, "image_build_manager", "output", project,
                             _BUILD_STATUS_FILENAME))
            if _run(client, f"test -f {shlex.quote(path)} && echo yes") == "yes"]
    finally:
        client.close()
    if leftovers:
        return {"success": False, "details": ", ".join(leftovers),
                "error": f"contract file(s) still exist on OIM1: {', '.join(leftovers)}"}
    return {"success": True, "details": "repo_status.yml and build_status.yml removed",
            "error": ""}


# ── Phase 4: telemetry ────────────────────────────────────────────────

def cleanup_remote_orchestrator(
    oim_cfg: Dict[str, Any], password: str, log_callback=None,
) -> Dict[str, Any]:
    """Run ``orchestrator.yml --tags cleanup`` on the external OIM (OIM1)."""
    return _run_remote_playbook(oim_cfg, password, "orchestrator",
                                "orchestrator.yml", "cleanup",
                                _CLEANUP_TIMEOUT, log_callback)


def run_remote_orchestrator(
    oim_cfg: Dict[str, Any], password: str,
    tags: str = "provision,pxeboot",
    timeout: Optional[int] = None, log_callback=None,
) -> Dict[str, Any]:
    """Run ``orchestrator.yml --tags <tags>`` on the external OIM (OIM1)."""
    return _run_remote_playbook(oim_cfg, password, "orchestrator",
                                "orchestrator.yml", tags,
                                timeout or ORCHESTRATOR_REMOTE_TIMEOUT, log_callback)


def fetch_orchestrator_outputs(
    oim_cfg: Dict[str, Any], password: str, local_dest: str,
) -> Dict[str, Any]:
    """Fetch ``orchestrator_inventory.yml`` and ``bmc_group_data.csv`` from OIM1 by SFTP.

    Returns ``{success, inventory_path, bmc_path[, error]}``.
    """
    def outcome(error="", inv_path="", bmc_path=""):
        out = {"success": not error, "inventory_path": inv_path, "bmc_path": bmc_path}
        return {**out, "error": error} if error else out

    try:
        client = _connect(oim_cfg, password)
    except _SSH_ERRORS as exc:
        return outcome(f"SSH connection failed: {exc}")
    try:
        data_path = _remote_env(client, oim_cfg).get("OMNIA_DATA_PATH", "")
        if not data_path:
            return outcome("no OMNIA_DATA_PATH in omnia.env on the external OIM")
        project = oim_cfg["project_name"]
        remote_dir = os.path.join(data_path, "orchestrator", "output", project)
        os.makedirs(local_dest, exist_ok=True)
        sftp = client.open_sftp()
        try:
            paths = {}
            for name in (ORCHESTRATOR_INVENTORY_FILENAME, ORCHESTRATOR_BMC_GROUP_FILENAME):
                remote = os.path.join(remote_dir, name)
                local = os.path.join(local_dest, name)
                try:
                    sftp.get(remote, local)
                except FileNotFoundError:
                    return outcome(f"{name} not found at {remote} on OIM1")
                paths[name] = local
        finally:
            sftp.close()
        return outcome(inv_path=paths[ORCHESTRATOR_INVENTORY_FILENAME],
                       bmc_path=paths[ORCHESTRATOR_BMC_GROUP_FILENAME])
    except _SSH_ERRORS as exc:
        return outcome(str(exc))
    finally:
        client.close()


def oim_repo_host(env: Dict[str, str], status: Any, oim_cfg: Dict[str, Any]) -> str:
    """Return the host to publish OIM1's Pulp by: the name in repo_status.yml, else the OIM name.

    The IPv4 address is the last resort, for an OIM whose environment names no host at all.
    """
    published = ((status or {}).get("repo_manager") or {}).get("hostname") if isinstance(status, dict) else ""
    if published:
        return str(published)
    name = env.get("SYSTEM_OIM_HOSTNAME") or ""
    if not name and env.get("SYSTEM_HOSTNAME") and env.get("SYSTEM_DOMAIN_NAME"):
        name = f"{env['SYSTEM_HOSTNAME']}.{env['SYSTEM_DOMAIN_NAME']}"
    return name or env.get("SYSTEM_ADMIN_NIC_IPV4", oim_cfg["ip"])


def configure_telemetry_packages(
    oim_cfg: Dict[str, Any], password: str,
    packages_path: str = "",
    k8s_mount: str = "",
    slurm_mount: str = "",
    repo_url: str = "",
) -> Dict[str, Any]:
    """Update ``telemetry_packages.yml`` on OIM2 for the external OIM1 cluster.

    Sets ``repo_url`` to OIM1's Pulp (from repo_status.yml or *repo_url* parameter),
    ``install_mode`` to offline, and the NFS mount points from OIM1's
    ``storage_config.yml``.

    Returns ``{success, packages_path, repo_url[, error]}``.
    """
    if not packages_path:
        data_path = os.environ.get("OMNIA_DATA_PATH", "/opt/omnia")
        packages_path = os.path.join(data_path, "telemetry", "input",
                                     "project_default", "telemetry_packages.yml")
    try:
        client = _connect(oim_cfg, password)
    except _SSH_ERRORS as exc:
        return {"success": False, "packages_path": packages_path, "repo_url": repo_url,
                "error": f"SSH to OIM1 failed: {exc}"}
    try:
        env = _remote_env(client, oim_cfg)
        status = {}
        # Derive repo_url from OIM1's repo_status.yml if not provided
        if not repo_url:
            oim1_data = env.get("OMNIA_DATA_PATH", "/opt/omnia")
            project = oim_cfg["project_name"]
            repo_status_path = os.path.join(oim1_data, "repo_manager", "output",
                                             project, "repo_status.yml")
            raw = _run(client, f"cat {shlex.quote(repo_status_path)} 2>/dev/null")
            if raw:
                status = yaml.safe_load(raw)
                if isinstance(status, dict):
                    repo_url = status.get("repo_url", "")
        # Fallback to the OIM name: the hostname contract publishes Pulp by name, never by address
        if not repo_url:
            repo_url = (
                f"https://{oim_repo_host(env, status, oim_cfg)}:2225"
                "/pulp/content/offline_repo/cluster/x86_64/rhel/10.2"
            )
        # Read OIM1's storage_config to find the NFS mount points
        if not k8s_mount or not slurm_mount:
            oim1_data = env.get("OMNIA_DATA_PATH", "/opt/omnia")
            project = oim_cfg["project_name"]
            storage_path = os.path.join(oim1_data, "orchestrator", "input",
                                        project, "storage_config.yml")
            raw = _run(client, f"cat {shlex.quote(storage_path)} 2>/dev/null")
            if raw:
                storage = yaml.safe_load(raw)
                if isinstance(storage, dict):
                    for entry in storage.get("nfs_client_params", []):
                        if isinstance(entry, dict):
                            if not k8s_mount and entry.get("slurm_share") is False:
                                k8s_mount = entry.get("client_share_path", "")
                            if not slurm_mount and entry.get("slurm_share") is True:
                                slurm_mount = entry.get("client_share_path", "")
        if not k8s_mount:
            k8s_mount = "/share_omnia_k8s"
        if not slurm_mount:
            slurm_mount = "/share_omnia_slurm"
    except _SSH_ERRORS as exc:
        return {"success": False, "packages_path": packages_path, "repo_url": repo_url,
                "error": f"Failed to read OIM1 config: {exc}"}
    finally:
        client.close()

    # Update local telemetry_packages.yml
    try:
        with open(packages_path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        data["install_mode"] = "offline"
        data["repo_url"] = repo_url
        data["k8s_cluster_mount"] = k8s_mount
        data["slurm_cluster_mount"] = slurm_mount
        with open(packages_path, "w", encoding="utf-8") as fh:
            yaml.dump(data, fh, default_flow_style=False)
    except (OSError, yaml.YAMLError) as exc:
        return {"success": False, "packages_path": packages_path, "repo_url": repo_url,
                "error": f"Failed to update {packages_path}: {exc}"}
    return {"success": True, "packages_path": packages_path, "repo_url": repo_url,
            "error": ""}


def propagate_ssh_keys(
    oim_cfg: Dict[str, Any], password: str,
    inventory_path: str, node_password: str = "",
    ssh_key_path: str = "",
) -> Dict[str, Any]:
    """Add this OIM's SSH public key to the authorized_keys of the K8s nodes.

    Uses OIM1 (via *oim_cfg*) to reach the nodes if *node_password* is empty,
    otherwise connects to nodes directly with *node_password*.

    *ssh_key_path* is the path to the SSH public key to propagate. If empty,
    searches for ``/root/.ssh/oim_rsa.pub`` or ``/root/.ssh/id_rsa.pub``.

    Returns ``{success, nodes_ok, nodes_failed, error}``.
    """
    # Find the local SSH public key
    if not ssh_key_path:
        for candidate in ("/root/.ssh/oim_rsa.pub", "/root/.ssh/id_rsa.pub"):
            if os.path.isfile(candidate):
                ssh_key_path = candidate
                break
    if not ssh_key_path:
        return {"success": False, "nodes_ok": [], "nodes_failed": [],
                "error": "No SSH public key found on this OIM (tried oim_rsa.pub, id_rsa.pub). "
                       "Specify ssh_key_path parameter."}
    with open(ssh_key_path, "r", encoding="utf-8") as fh:
        pub_key = fh.read().strip()

    # Parse the inventory for K8s node IPs
    with open(inventory_path, "r", encoding="utf-8") as fh:
        inv = yaml.safe_load(fh)
    node_ips = []
    if isinstance(inv, dict):
        for group_name, group in inv.get("all", {}).get("children", {}).items():
            if "kube" in group_name.lower():
                for _, host in (group.get("hosts") or {}).items():
                    ip = host.get("ansible_host", "") if isinstance(host, dict) else ""
                    if ip:
                        node_ips.append(ip)
    # Also add kube-vip
    kube_vip = inv.get("all", {}).get("children", {}).get(
        "kube_vip_group", {}).get("hosts", {}).get("kube-vip", {})
    if isinstance(kube_vip, dict) and kube_vip.get("ansible_host"):
        vip = kube_vip["ansible_host"]
        if vip not in node_ips:
            node_ips.insert(0, vip)
    node_ips = list(dict.fromkeys(node_ips))  # deduplicate preserving order

    if not node_ips:
        return {"success": False, "nodes_ok": [], "nodes_failed": [],
                "error": "No K8s node IPs found in orchestrator inventory"}

    nodes_ok, nodes_failed = [], []
    import paramiko as _paramiko  # pylint: disable=import-outside-toplevel
    for ip in node_ips:
        try:
            if node_password:
                # Connect directly with the provisioning password
                nc = _paramiko.SSHClient()
                nc.set_missing_host_key_policy(_paramiko.AutoAddPolicy())  # nosec B507
                nc.connect(ip, username="root", password=node_password, timeout=10)
                sftp = nc.open_sftp()
                try:
                    try:
                        sftp.stat(".ssh")
                    except FileNotFoundError:
                        sftp.mkdir(".ssh")
                    with sftp.file(".ssh/authorized_keys", "a") as auth:
                        auth.write(pub_key + "\n")
                finally:
                    sftp.close()
                nc.close()
            else:
                # Route through OIM1
                client = _connect(oim_cfg, password)
                try:
                    cmd = (f"ssh -o BatchMode=yes -o StrictHostKeyChecking=no root@{ip} "
                           f"'mkdir -p ~/.ssh && echo {shlex.quote(pub_key)} "
                           f">> ~/.ssh/authorized_keys'")
                    _run(client, cmd)
                finally:
                    client.close()
            nodes_ok.append(ip)
        except Exception as exc:  # pylint: disable=broad-except
            nodes_failed.append(f"{ip}: {exc}")

    ok = len(nodes_failed) == 0
    return {"success": ok, "nodes_ok": nodes_ok, "nodes_failed": nodes_failed,
            "error": "; ".join(nodes_failed) if nodes_failed else ""}

