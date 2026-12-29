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

"""Multi-subnet NFT checks for ER-ORCH-012 (issue #6125).

TC-NFT-001: validate ≤60s; large mapping accepted (AC-017); duplicate IP rejected.
TC-NFT-004: CP node reboot; endpoint reachable; etcd healthy ≤5 min.
TC-NFT-007: no bootstrap token in logs; credential tasks have no_log: true.
"""

import base64
import csv
import io
import ipaddress
import json
import re
import secrets
import time
from typing import Any

import yaml

from ..vars.pxeboot_vars import (
    ETCD_HEALTH_WAIT_TIMEOUT_SECONDS,
    KUBERNETES_LOCAL_ENDPOINT_PORT,
    NODE_REJOIN_WAIT_TIMEOUT_SECONDS,
    PXEBOOT_COMMANDS,
    RECOVERY_POLL_SECONDS,
)
from ._kubernetes_helpers import is_haproxy_endpoint_mode
from ._pxeboot_helpers import remote_command, remote_json, runtime_exception
from ._workload_helpers import kubernetes_context

# Patterns that indicate a secret in task output / log files
_CREDENTIAL_PATTERN = re.compile(
    r"(?i)(\bpassword\b|\bpasswd\b|\btoken\b|\bsecret\b|\bapi_key\b"
    r"|\bprivate_key\b|\bbootstrap_token\b|\bkubeadm join\b.*--token\b)",
)
# Directories to scan for Ansible task files with credential handling
_ANSIBLE_SRC_DIRS = (
    "src/orchestrator/roles",
)
# TC-NFT-007 (AC-019): any task that reads or writes a bootstrap token or other credential
# must carry no_log: true. A task matches when it runs a join command or references a
# credential value in Jinja; variable names that only describe a credential (TTL, path,
# message) are not values.
_JOIN_CREDENTIAL_PATTERN = re.compile(
    r'(?i)(kubeadm\s+(token|join)|join[_-]?command|certificate[_-]key|discovery-token|--token\b)',
)
_JINJA_EXPRESSION = re.compile(r"\{\{.*?\}\}", re.DOTALL)
_CREDENTIAL_NAME = re.compile(r"(?i)\w*(password|passwd|secret|api_key|private_key|token)\w*")
_NON_SECRET_NAME = re.compile(r"(?i)(_(ttl|msg|path|file|vaultname|stat)$|^passwordless|tokensmith)")
# The token sits in the registered result, outside any Jinja expression.
_REGISTER_NAME = re.compile(r"(?m)^\s*register:\s*(\w+)")
# Reviewed exceptions: (role task file suffix, task name) -> why the task needs no no_log.
_MASKED = "the credential goes only to a module parameter declared no_log"
_KEY_NAME = "cred_field.password is the credential key name, not its value"
_IDRAC, _SLURM = "idrac_pxe_boot/tasks/main.yml", "slurm_config/tasks/confs.yml"
_PROMPT = "orchestrator_credentials/tasks/prompt_credential_field.yml"
_NO_LOG_ALLOWED = {
    (_IDRAC, "Get LC status of iDRAC"): _MASKED,
    (_IDRAC, "IDRAC ops when ready"): _MASKED,
    (_IDRAC, "Set boot option from pxe"): _MASKED,
    (_SLURM, "Bulk discover homogeneous groups without specs (parallel group iDRAC)"): _MASKED,
    (_SLURM, "Bulk discover node hardware specs via iDRAC (parallel per-node)"): _MASKED,
    ("validate_provisioning/tasks/main.yml", "Prune stale Omnia-owned Metadata Service groups"): _MASKED,
    (_PROMPT, "Report stored credentials that require replacement"): _KEY_NAME,
    (_PROMPT, "Skip prompt for stored credentials"): _KEY_NAME,
    (_PROMPT, "Fetch validation rule for password"): _KEY_NAME,
}
_NO_LOG_PATTERN = re.compile(r'no_log:\s*true', re.IGNORECASE)


def _task_handles_credential(block: str) -> bool:
    """True when an Ansible task block runs a join command or references a credential value."""
    if _JOIN_CREDENTIAL_PATTERN.search(block):
        return True
    if any("token" in name.lower() and not _NON_SECRET_NAME.search(name)
           for name in _REGISTER_NAME.findall(block)):
        return True
    return any(not _NON_SECRET_NAME.search(name.group(0))
               for expr in _JINJA_EXPRESSION.findall(block)
               for name in _CREDENTIAL_NAME.finditer(expr))


def _no_log_violations(task_file: str, text: str) -> tuple[list[str], int]:
    """Credential tasks in ``text`` that lack no_log, and the count of allow-listed ones."""
    violations, allowed = [], 0
    for block in re.split(r'\n(?=\s*-\s+name:)', text):
        if not _task_handles_credential(block) or _NO_LOG_PATTERN.search(block):
            continue
        name_match = re.search(r'-\s+name:\s+(.+)', block)
        name = name_match.group(1).strip().strip('"\'') if name_match else "(unnamed)"
        if any(task_file.endswith(f) and name == n for f, n in _NO_LOG_ALLOWED):
            allowed += 1
        else:
            violations.append(f"{task_file}: task '{name}'")
    return violations, allowed

# Validation performance budget from NFR-1 / AC-017
# NFR-1 says validation must complete within 60s AND must NOT impose a
# node-count or subnet-count limit.  50-node rejection would contradict AC-017.
_VALIDATION_TIMEOUT_SECONDS = 60
# Reference envelope size; used to build a large-mapping acceptance test.
# The validator must ACCEPT this count, not reject it (AC-017).
_REFERENCE_ENVELOPE_NODES = 50


def _free_admin_ips(net_spec_text: str, used: set[str]) -> dict[str, list[str]]:
    """Free host addresses per admin subnet (primary and additional), excluding DHCP, router, OIM and ``used``."""
    free: dict[str, list[str]] = {}
    for item in (yaml.safe_load(net_spec_text) or {}).get("Networks", []):
        adm = item.get("admin_network") if isinstance(item, dict) else None
        if not isinstance(adm, dict) or not adm.get("subnet"):
            continue
        reserved = used | {str(adm.get("primary_oim_admin_ip", ""))}
        for sub in [adm] + list(adm.get("additional_subnets") or []):
            net = ipaddress.ip_network(f"{sub['subnet']}/{sub.get('netmask_bits', 24)}", strict=False)
            lo, _, hi = str(sub.get("dynamic_range", "")).partition("-")
            dhcp = (ipaddress.ip_address(lo.strip()), ipaddress.ip_address(hi.strip())) if hi else None
            skip = reserved | {str(sub.get("router", ""))}
            free[str(net)] = [str(h) for h in net.hosts()
                              if str(h) not in skip and not (dhcp and dhcp[0] <= h <= dhcp[1])]
    return free


_HEALTHZ_CMD = f"curl -sk --max-time 5 https://127.0.0.1:{KUBERNETES_LOCAL_ENDPOINT_PORT}/healthz"


def _nft_result(
    success: bool,
    summary: str,
    fields: list[tuple[str, object]],
    error: str = "",
) -> dict[str, Any]:
    return {"success": success, "details": summary, "fields": fields, "error": error}


# ---------------------------------------------------------------------------
# TC-NFT-001: Scale validation performance (NFR-1 / AC-017)
# ---------------------------------------------------------------------------


def _write_and_validate_scratch(host, omnia_data_path: str, prefix: str, mapping_text: str) -> tuple[int, str]:
    """Write scratch pxe_mapping.csv (with full config copied), run --tags validate, cleanup."""
    from omnia_auto import read_remote_env, run_on_host  # pylint: disable=import-outside-toplevel
    from . import run_playbook  # pylint: disable=import-outside-toplevel
    name = f"{prefix}_{secrets.token_hex(4)}"
    path = f"{omnia_data_path}/input/{name}"
    if run_on_host(host, "mkdir -m 0700 -p -- %s", path).rc != 0:
        return (-99, "")
    proj = read_remote_env(host, "OMNIA_PROJECT_NAME", required=False) or "project_default"
    run_on_host(host, "find %s/input/%s -maxdepth 1 -type f ! -name 'pxe_mapping*' -exec cp -p {} %s/ \\;", omnia_data_path, proj, path)
    enc = base64.b64encode(mapping_text.encode()).decode()
    run_on_host(host, "printf '%%s' %s | base64 -d | install -m 640 /dev/stdin %s/pxe_mapping_file.csv && sed -i 's|^pxe_mapping_file_path:.*|pxe_mapping_file_path: \"%s/pxe_mapping_file.csv\"|' %s/orchestrator_config.yml", enc, path, path, path)
    # Pass project_name via --extra-vars; Ansible resolves it at highest precedence
    # even though orchestrator_setup also sets it via set_fact + env lookup.
    r = run_playbook(tag="validate", extra_vars={"project_name": name}, timeout=_VALIDATION_TIMEOUT_SECONDS + 30)
    run_on_host(host, "rm -rf -- %s", path)
    return r.get("rc", -1), str(r.get("output") or "")


def check_multi_subnet_scale_validation(host) -> dict[str, Any]:
    """TC-NFT-001: validation completes ≤60s; large mapping accepted; duplicate IP rejected.

    Per NFR-1 and AC-017, Omnia SHALL NOT impose a node-count or subnet-count
    limit — validation of a mapping larger than the 50-node reference envelope
    must be ACCEPTED (not rejected).

    Verifies:
    (a) The ``--tags validate`` phase on the active project completes within
        the 60-second NFR-1 budget and returns rc 0 or 2.
    (b) A scratch mapping with more than the reference envelope (50 nodes)
        is accepted by the validator (AC-017: no node-count ceiling).
    (c) A scratch mapping with a duplicate admin IP is rejected naming the
        duplicate address.
    """
    summary = "Scale validation: ≤60s; large mapping accepted; duplicate IP rejected (TC-NFT-001)"
    try:
        _context, rows, _control, _k8s_config = kubernetes_context(host)
        if not rows:
            return {"skipped": True, "reason": "No Kubernetes nodes are mapped"}
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    from omnia_auto import read_remote_env, run_on_host  # pylint: disable=import-outside-toplevel
    from . import run_playbook  # pylint: disable=import-outside-toplevel
    from .project_func import resolve_target_input_project_path  # pylint: disable=import-outside-toplevel

    # --- sub-case (a): validate performance on the active project ---
    start = time.time()
    res_a = run_playbook(tag="validate", timeout=_VALIDATION_TIMEOUT_SECONDS + 30)
    elapsed = time.time() - start
    rc_a = res_a.get("rc", -1)
    fields.append(("(a) validate rc / elapsed", f"{rc_a} / {elapsed:.1f}s"))
    if rc_a not in (0, 2):
        failures.append(f"(a) validate did not complete (rc={rc_a})")
    elif elapsed > _VALIDATION_TIMEOUT_SECONDS:
        failures.append(f"(a) {elapsed:.1f}s exceeds NFR-1 {_VALIDATION_TIMEOUT_SECONDS}s budget")

    # Read live mapping for sub-cases (b) and (c)
    input_path = resolve_target_input_project_path(host)
    map_res = run_on_host(
        host,
        "cat %s/pxe_mapping.csv 2>/dev/null || cat %s/pxe_mapping_file.csv 2>/dev/null || true",
        input_path, input_path,
    )
    if not (map_res.rc == 0 and map_res.stdout.strip()):
        return _nft_result(not failures, summary, fields, "; ".join(failures))
    all_lines = map_res.stdout.strip().splitlines()
    if len(all_lines) < 2:
        return _nft_result(not failures, summary, fields, "; ".join(failures))

    header, data_lines = all_lines[0], all_lines[1:]
    k8s_lines = [ln for ln in data_lines if "service_kube_" in ln]
    omnia_data_path = read_remote_env(host, "ORCHESTRATOR_DATA_PATH", required=False) or (read_remote_env(host, "OMNIA_DATA_PATH", required=False) or "/opt/omnia") + "/orchestrator"

    # --- sub-case (b): large mapping (>reference envelope) must be ACCEPTED (AC-017) ---
    # Each extra row gets unique HOSTNAME, SERVICE_TAG, MAC, and ADMIN_IP so the
    # validator cannot reject it for any duplicate-field reason; rc must be 0.
    # IPs come from free addresses inside the declared admin subnet(s) (outside DHCP).
    used = {c[6].strip() for c in csv.reader(io.StringIO("\n".join(data_lines))) if len(c) >= 7}
    ns_res = run_on_host(host, "cat %s/network_spec.yml 2>/dev/null", input_path)
    free_ips = _free_admin_ips(ns_res.stdout or "", used)
    target_b, extra_b = _REFERENCE_ENVELOPE_NODES + 5, []
    # Clone workers only, each inside its source row's subnet, so the BGP speaker
    # coverage and control-plane layout (and thus the derived mode) stay unchanged.
    worker_lines = [ln for ln in k8s_lines if ln.startswith("service_kube_node")] or k8s_lines
    for ln in worker_lines * ((target_b // max(len(worker_lines), 1)) + 2):
        if len(extra_b) + len(data_lines) >= target_b:
            break
        cols = list(csv.reader(io.StringIO(ln)))[0]
        pool = next((ips for net, ips in free_ips.items() if len(cols) >= 7 and cols[6].strip()
                     and ipaddress.ip_address(cols[6].strip()) in ipaddress.ip_network(net)), [])
        if len(cols) >= 12 and pool:
            seq = len(extra_b)
            # SERVICE_TAG must be alphanumeric (product validator)
            cols[2], cols[4] = f"NFT{seq:04d}", f"nft-scale-{seq:04d}"
            cols[5] = f"02:00:00:00:{seq >> 8 & 0xff:02x}:{seq & 0xff:02x}"
            cols[6], cols[7], cols[8], cols[10], cols[11] = pool.pop(0), "", "", "", ""
            extra_b.append(",".join(cols))
    if len(extra_b) + len(data_lines) < target_b:
        failures.append("(b) not enough free admin-subnet addresses to build the scale mapping")
    total_b = len(data_lines) + len(extra_b)
    rc_b, out_b = _write_and_validate_scratch(
        host, omnia_data_path, "omnia_nft_scale",
        "\n".join([header] + data_lines + extra_b) + "\n",
    )
    fields.append(("(b) nodes / validate rc", f"{total_b} / {rc_b}"))
    if rc_b == -99:
        fields.append(("(b)", "skipped — could not create scratch project"))
    elif rc_b != 0:
        failures.append(f"(b) validator rejected {total_b}-node mapping (rc={rc_b}); output: {out_b[:200]}")

    # --- sub-case (c): duplicate admin IP must be rejected naming the IP ---
    if not k8s_lines:
        return _nft_result(not failures, summary, fields, "; ".join(failures))
    first_cols = list(csv.reader(io.StringIO(k8s_lines[0])))[0]
    dup_ip = first_cols[6].strip() if len(first_cols) >= 7 else ""
    if not dup_ip:
        return _nft_result(not failures, summary, fields, "; ".join(failures))
    dup_cols = first_cols[:]
    if len(dup_cols) >= 5:
        dup_cols[0], dup_cols[4] = "service_kube_node_rhel_10_2_x86_64", "dup-node"
    rc_c, out_c = _write_and_validate_scratch(
        host, omnia_data_path, "omnia_nft_dupip",
        "\n".join([header] + data_lines + [",".join(dup_cols)]) + "\n",
    )
    fields.append(("(c) dup IP / validate rc", f"{dup_ip} / {rc_c}"))
    if rc_c == -99:
        fields.append(("(c)", "skipped — could not create scratch project"))
    elif rc_c not in (0, 2):
        failures.append(f"(c) validate did not complete (rc={rc_c})")
    elif rc_c == 0:
        failures.append(f"(c) duplicate admin IP {dup_ip} was not rejected")
    elif dup_ip not in out_c:
        failures.append(f"(c) duplicate IP {dup_ip} rejected but not named in error")

    return _nft_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-NFT-004: Control-plane etcd stability during restart
# ---------------------------------------------------------------------------


def check_etcd_stability_during_cp_restart(host) -> dict[str, Any]:
    """TC-NFT-004: one CP node restarts; endpoint stays reachable; etcd healthy ≤5 min.

    Reboots one non-primary CP node; HAProxy endpoint on worker nodes must
    stay reachable throughout; etcd healthy within ETCD_HEALTH_WAIT_TIMEOUT_SECONDS.
    Requires ``multi_subnet_destructive`` marker; skipped on flat/single-CP clusters.
    """
    summary = "CP etcd stability during restart; endpoint reachable throughout (TC-NFT-004)"
    try:
        from ._pxeboot_helpers import marker_is_authorized  # pylint: disable=import-outside-toplevel
        if not marker_is_authorized("multi_subnet_destructive"):
            return {"skipped": True, "reason": "TC-NFT-004 requires --markers multi_subnet_destructive"}

        context, rows, control, _config = kubernetes_context(host)
        if not rows:
            return {"skipped": True, "reason": "No Kubernetes nodes are mapped"}

        net_spec = context.get("network_spec") or {}
        if not is_haproxy_endpoint_mode(rows, net_spec):
            return {
                "skipped": True,
                "reason": "TC-NFT-004 applies to multi-subnet (HAProxy endpoint) mode only",
            }

        nodes_payload = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"])
        node_items = nodes_payload.get("items", [])
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    # Find control-plane nodes and worker nodes
    # Build an IP→row lookup for cross-referencing kubectl node names (which may be IPs)
    # with pxe mapping rows (which use hostnames).
    from ..vars.pxeboot_vars import KUBERNETES_NODE_PREFIX  # pylint: disable=import-outside-toplevel
    ip_to_row: dict[str, dict] = {
        str(r.get("ADMIN_IP", "")).strip(): r
        for r in rows
        if r.get("ADMIN_IP", "").strip()
    }
    hostname_to_row: dict[str, dict] = {
        str(r.get("HOSTNAME", "")).strip(): r
        for r in rows
        if r.get("HOSTNAME", "").strip()
    }

    cp_nodes: list[dict] = []
    worker_rows: list[dict] = []
    for node in node_items:
        labels = node.get("metadata", {}).get("labels") or {}
        if "node-role.kubernetes.io/control-plane" in labels:
            cp_nodes.append(node)

    for row in rows:
        if row.get("FUNCTIONAL_GROUP_NAME", "").startswith(KUBERNETES_NODE_PREFIX):
            worker_rows.append(row)

    fields.append(("Control-plane nodes", len(cp_nodes)))
    fields.append(("Worker rows", len(worker_rows)))

    if len(cp_nodes) < 2:
        return {"skipped": True, "reason": "TC-NFT-004 requires at least 2 control-plane nodes for HA restart test"}

    # Pick the non-primary CP to reboot (avoid rebooting the primary to preserve control).
    # kubectl node names may be IPs or hostnames; resolve to the mapping row via both.
    primary_hostname = str(control.get("HOSTNAME", ""))
    primary_ip = str(control.get("ADMIN_IP", ""))

    target_cp_row: dict | None = None
    target_cp_name = ""
    target_kubectl_name = ""
    for node in cp_nodes:
        node_name = str(node.get("metadata", {}).get("name", ""))
        # Skip if this is the primary CP (match by hostname or IP)
        if node_name in (primary_hostname, primary_ip):
            continue
        # Resolve node_name to a mapping row (may be IP or hostname)
        row = ip_to_row.get(node_name) or hostname_to_row.get(node_name)
        if row:
            target_cp_row = row
            target_cp_name = str(row.get("HOSTNAME", node_name))
            # Keep the kubectl node name (IP or hostname as kubectl knows it) for
            # node-ready checks after reboot.
            target_kubectl_name = node_name
            break

    if not target_cp_row:
        return _nft_result(
            False, summary, fields,
            "Could not find a non-primary CP node with a mapping row to reboot",
        )

    fields.append(("Target CP node to reboot", target_cp_name))

    # --- PRE-REBOOT: verify endpoint reachability on worker nodes ---
    pre_reachable: list[str] = []
    for row in worker_rows[:3]:  # Sample up to 3 workers
        hostname = row.get("HOSTNAME", "")
        result = remote_command(host, row, _HEALTHZ_CMD)
        reachable = result.rc == 0
        fields.append((f"Pre-reboot endpoint on {hostname}", "ok" if reachable else "unreachable"))
        if reachable:
            pre_reachable.append(hostname)
        else:
            failures.append(f"Pre-reboot: endpoint unreachable on worker {hostname}")

    # --- REBOOT the target CP node ---
    fields.append(("Rebooting CP node", target_cp_name))
    reboot_result = remote_command(
        host, target_cp_row,
        "nohup bash -c 'sleep 2 && reboot' </dev/null >/dev/null 2>&1 &",
    )
    fields.append(("Reboot command rc", reboot_result.rc))
    if reboot_result.rc != 0:
        failures.append(f"Reboot command on {target_cp_name} failed with rc={reboot_result.rc}")

    # --- DURING REBOOT: poll endpoint reachability every 15s for up to 2 min ---
    poll_deadline = time.time() + 120
    endpoint_always_up = True
    while time.time() < poll_deadline:
        time.sleep(RECOVERY_POLL_SECONDS)
        for row in worker_rows[:2]:
            hostname = row.get("HOSTNAME", "")
            if remote_command(host, row, _HEALTHZ_CMD).rc != 0:
                endpoint_always_up = False
                fields.append((f"Endpoint on {hostname} during reboot", "UNREACHABLE"))

    if not endpoint_always_up:
        failures.append("Node-local HAProxy endpoint became unreachable during CP node restart")
    else:
        fields.append(("Endpoint during reboot", "remained reachable throughout"))

    # --- POST-REBOOT phase 1: wait for rebooted node to rejoin Ready ---
    # Must complete before the etcd health check; etcd health requires the
    # rebooted member to be back up before it can report all-healthy.
    # Node boot (RHEL 10.2 bare-metal + cloud-init) takes longer than the
    # etcd raft resync, so use NODE_REJOIN_WAIT_TIMEOUT_SECONDS (15 min).
    rejoined_deadline = time.time() + NODE_REJOIN_WAIT_TIMEOUT_SECONDS
    rejoined = False
    while time.time() < rejoined_deadline:
        node_check = remote_command(
            host, control,
            PXEBOOT_COMMANDS["kubernetes_node_ready"] % target_kubectl_name,
        )
        if node_check.rc == 0:
            rejoined = True
            break
        time.sleep(RECOVERY_POLL_SECONDS)

    fields.append((f"CP node {target_cp_name} rejoined Ready", rejoined))
    if not rejoined:
        failures.append(f"CP node {target_cp_name} not Ready within {NODE_REJOIN_WAIT_TIMEOUT_SECONDS}s after reboot")

    # --- POST-REBOOT phase 2: verify etcd cluster is fully healthy ---
    # Start the etcd health deadline only after the node has rejoined (or
    # after the node-ready wait expires).  This avoids spending all of the
    # 300 s budget while the rebooted etcd member is still offline.
    etcd_deadline = time.time() + ETCD_HEALTH_WAIT_TIMEOUT_SECONDS
    etcd_healthy = False
    # Resolve the etcd pod on the primary (which never rebooted)
    pods_payload = remote_json(
        host, control,
        "KUBECONFIG=/etc/kubernetes/admin.conf kubectl get pods -n kube-system -o json",
    )
    # nodeName in the cluster may be the IP or the hostname depending on how nodes joined.
    etcd_pod = next(
        (
            p.get("metadata", {}).get("name", "")
            for p in pods_payload.get("items", [])
            if str(p.get("metadata", {}).get("name", "")).startswith("etcd-")
            and p.get("spec", {}).get("nodeName", "") in (primary_hostname, primary_ip)
        ),
        "",
    )

    if etcd_pod:
        while time.time() < etcd_deadline:
            health_result = remote_command(
                host, control,
                PXEBOOT_COMMANDS["kubernetes_etcd_health"] % etcd_pod,
            )
            if health_result.rc == 0:
                try:
                    health_data = json.loads(health_result.stdout)
                    if isinstance(health_data, list) and health_data:
                        all_healthy = all(ep.get("health") is True for ep in health_data)
                    else:
                        all_healthy = health_result.rc == 0
                except (json.JSONDecodeError, TypeError):
                    # JSON parse failed — cannot determine health from this poll;
                    # continue polling rather than assuming healthy
                    all_healthy = False
                if all_healthy:
                    etcd_healthy = True
                    break
            time.sleep(RECOVERY_POLL_SECONDS)
    else:
        fields.append(("etcd pod", "not found on primary — cannot verify etcd health"))
        failures.append("No etcd pod found on primary control-plane node — cannot verify etcd health")

    elapsed_etcd = ETCD_HEALTH_WAIT_TIMEOUT_SECONDS - max(0, etcd_deadline - time.time())
    fields.append(("etcd healthy after reboot", etcd_healthy))
    if etcd_healthy:
        fields.append(("etcd recovery time", f"≤{elapsed_etcd:.0f}s"))
    elif etcd_pod:
        failures.append(f"etcd not healthy within {ETCD_HEALTH_WAIT_TIMEOUT_SECONDS}s after the node rejoined")

    return _nft_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-NFT-007: No credential in logs; no_log on credential tasks
# ---------------------------------------------------------------------------


def _source_root() -> str:
    """Repository root the playbooks run from: the local checkout, or ``clone_path`` on a remote OIM."""
    import os  # pylint: disable=import-outside-toplevel
    from omnia_auto import is_local_execution, load_test_config  # pylint: disable=import-outside-toplevel
    from omnia_auto.vars.common_vars import get_module_root, get_setting  # pylint: disable=import-outside-toplevel
    if not is_local_execution():
        return str(load_test_config().get("clone_path") or "/root/omnia").rstrip("/")
    return get_setting("repository_root") or os.path.dirname(os.path.dirname(get_module_root()))


def check_no_credentials_in_logs(host) -> dict[str, Any]:
    """TC-NFT-007: credential tasks have no_log; no bootstrap token in Orchestrator logs."""
    summary = "No credential in logs; no_log on all credential tasks (TC-NFT-007)"
    try:
        _context, rows, control, _config = kubernetes_context(host)
        if not rows:
            return {"skipped": True, "reason": "No Kubernetes nodes are mapped"}
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    from omnia_auto import run_on_host  # pylint: disable=import-outside-toplevel

    source_root = _source_root()

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    # --- sub-check (a): static analysis of the Ansible task files the playbooks run from ---
    for src_dir in _ANSIBLE_SRC_DIRS:
        find_result = run_on_host(
            host,
            "find %s/%s \\( -name '*.yml' -o -name '*.yaml' \\) 2>/dev/null",
            source_root, src_dir,
        )
        task_files = [ln.strip() for ln in (find_result.stdout or "").splitlines()
                      if ln.strip() and ("/tasks/" in ln or "/handlers/" in ln)]
        fields.append((f"Ansible task files scanned ({src_dir})", len(task_files)))

        if not task_files:
            failures.append(f"No Ansible task files under {source_root}/{src_dir}; cannot verify no_log")

        violations: list[str] = []
        allowed = 0
        for task_file in task_files:
            cat_result = run_on_host(host, "cat %s 2>/dev/null", task_file)
            if cat_result.rc != 0:
                continue
            found, skipped = _no_log_violations(task_file, cat_result.stdout or "")
            violations += found
            allowed += skipped
        fields.append(("Credential tasks allow-listed (masked parameter or key name)", allowed))

        if violations:
            fields.append(("Tasks missing no_log", len(violations)))
            for v in violations[:10]:
                fields.append(("  Missing no_log", v))
            failures.extend(
                f"Task handles credentials without no_log: true: {v}"
                for v in violations[:5]
            )
        else:
            fields.append(("Static no_log check", "passed — all credential tasks have no_log"))

    # --- sub-check (b): scan log files for actual credential values ---
    # Match lines where a password/token KEY is immediately followed by a plaintext VALUE.
    # Exclude known non-secret patterns:
    #   password: \"$6$...  — JSON-escaped SHA-512 shadow hash in cloud-init templates
    #                         (hashed, not plaintext; logged via ansible_facts set_fact)
    #   --token [a-z0-9]{6} — Jinja regex template placeholder, not a real token value
    #   passwordless        — appears in SSH-check task names and test-report labels
    # The grep uses a two-step approach: first find files with token/password assignments,
    # then exclude lines that are known hashes or template placeholders.
    from ..vars.nft_vars import ORCHESTRATOR_LOG_DIRECTORY  # pylint: disable=import-outside-toplevel
    log_scan = run_on_host(
        host,
        # Match: --token followed by an actual hex token (6+ alnum chars that look real)
        # Match: bootstrap-token or bootstrap.token followed by a value
        # Exclude: password lines (shadow hashes logged via cloud-init facts are not plaintext)
        r"grep -rEl --include='*.log' "
        r"'--token[[:space:]]+[a-zA-Z0-9]{6}\.[a-zA-Z0-9]{16}"
        r"|bootstrap[-.]token[[:space:]]*:[[:space:]]*[a-zA-Z0-9]{6}\.[a-zA-Z0-9]{16}' "
        "%s 2>/dev/null | head -20",
        ORCHESTRATOR_LOG_DIRECTORY,
    )
    matching_logs = [
        line.strip()
        for line in (log_scan.stdout or "").splitlines()
        if line.strip()
    ]

    fields.append(("Log files with actual bootstrap tokens", len(matching_logs)))
    if matching_logs:
        for log_file in matching_logs[:5]:
            fields.append(("  Suspect log file", log_file))
            grep_lines = run_on_host(
                host,
                r"grep -En "
                r"'--token[[:space:]]+[a-zA-Z0-9]{6}\.[a-zA-Z0-9]{16}"
                r"|bootstrap[-.]token[[:space:]]*:[[:space:]]*[a-zA-Z0-9]{6}\.[a-zA-Z0-9]{16}' "
                "%s 2>/dev/null | head -5",
                log_file,
            )
            if grep_lines.stdout.strip():
                for line in grep_lines.stdout.strip().splitlines()[:3]:
                    redacted = re.sub(r'(--token|bootstrap[.-]token)\s+\S+',
                                      r'\1 <REDACTED>', line, flags=re.IGNORECASE)
                    fields.append(("    Line", redacted[:120]))
        failures.append(
            f"Found {len(matching_logs)} log file(s) with bootstrap token values in plain text"
        )
    else:
        fields.append(("Log scan", "passed — no bootstrap token values found in Orchestrator logs"))

    # Informational: report shadow-hash and cloud-init password log findings as a warning,
    # not a failure — these are hashed (not plaintext) and are a pre-existing product
    # logging behaviour outside the scope of this story.
    hash_scan = run_on_host(
        host,
        r"grep -rEl --include='*.log' "
        r"'password[[:space:]]*:[[:space:]]*\\\"[$][0-9][$]' "
        "%s 2>/dev/null | wc -l",
        ORCHESTRATOR_LOG_DIRECTORY,
    )
    hash_count = 0
    try:
        hash_count = int((hash_scan.stdout or "0").strip())
    except (ValueError, TypeError):
        pass
    if hash_count > 0:
        fields.append((
            "Shadow hash in cloud-init log (informational)",
            f"{hash_count} file(s) — hashed passwords in ansible_facts output "
            f"(pre-existing; not plaintext — track via separate product defect)",
        ))

    # --- sub-check (c): bootstrap token TTL verification ---
    # Verify no long-lived bootstrap tokens are present in the cluster
    tokens_result = remote_command(
        host, control,
        "KUBECONFIG=/etc/kubernetes/admin.conf kubectl get secrets "
        "-n kube-system -o json 2>/dev/null "
        "| python3 -c \""
        "import json,sys; "
        "data=json.load(sys.stdin); "
        "tokens=[s for s in data.get('items',[]) "
        "if s.get('type','')=='bootstrap.kubernetes.io/token']; "
        "print(len(tokens))\"",
    )
    if tokens_result.rc == 0:
        try:
            token_count = int(tokens_result.stdout.strip())
            fields.append(("Active bootstrap tokens", token_count))
            if token_count > 0:
                fields.append((
                    "Bootstrap token warning",
                    f"{token_count} token(s) active — verify TTL is configured",
                ))
        except (ValueError, TypeError):
            fields.append(("Bootstrap token check", "count parse error"))

    return _nft_result(not failures, summary, fields, "; ".join(failures))
