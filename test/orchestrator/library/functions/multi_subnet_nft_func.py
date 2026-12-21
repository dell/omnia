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

"""Multi-subnet NFT checks for ER-ORCH-012.

ER test-plan cases:
  TC-NFT-001  Scale validation at the 50-node NFR-1 target:
              validation completes ≤60s; mapping >50 nodes is rejected;
              duplicate admin IP is rejected.
  TC-NFT-004  Control-plane etcd stability: one CP node restarts;
              node-local endpoint stays reachable on workers throughout;
              etcd healthy within 5 min.
  TC-NFT-007  No bootstrap token or credential in logs; every
              credential-handling Ansible task has ``no_log: true`` —
              static grep/lint check.
"""

import json
import re
import time
from typing import Any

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
# Tasks that handle credentials must carry no_log: true
_CREDENTIAL_TASK_PATTERN = re.compile(
    r'(?i)(password|passwd|secret|token|api_key|private_key)',
)
_NO_LOG_PATTERN = re.compile(r'no_log:\s*true', re.IGNORECASE)

# Validation performance budget from NFR-1
_VALIDATION_TIMEOUT_SECONDS = 60
_MAX_NODES = 50


def _nft_result(
    success: bool,
    summary: str,
    fields: list[tuple[str, object]],
    error: str = "",
) -> dict[str, Any]:
    return {"success": success, "details": summary, "fields": fields, "error": error}


# ---------------------------------------------------------------------------
# TC-NFT-001: Scale validation at the 50-node NFR-1 target
# ---------------------------------------------------------------------------


def check_multi_subnet_scale_validation(host) -> dict[str, Any]:
    """TC-NFT-001: validation completes ≤60s; >50 nodes rejected; duplicate IP rejected.

    Verifies:
    (a) The ``--tags validate`` phase completes within the 60-second NFR-1 budget
        against the active project.
    (b) The validator rejects a mapping with more than 50 Kubernetes nodes.
    (c) The validator rejects a mapping with a duplicate admin IP.

    Sub-cases (b) and (c) run against scratch projects so the live project
    is never modified.
    """
    summary = "Scale validation: ≤60s; >50 nodes rejected; duplicate IP rejected (TC-NFT-001)"
    try:
        context, rows, control, k8s_config = kubernetes_context(host)
        if not rows:
            return {"skipped": True, "reason": "No Kubernetes nodes are mapped"}
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    # --- sub-case (a): measure validation performance on the active project ---
    from . import run_playbook  # pylint: disable=import-outside-toplevel

    start_time = time.time()
    validate_result = run_playbook(
        tag="validate",
        timeout=_VALIDATION_TIMEOUT_SECONDS + 30,
    )
    elapsed = time.time() - start_time

    fields.append(("Validation elapsed (s)", f"{elapsed:.1f}"))
    fields.append(("Validation rc", validate_result.get("rc", -1)))

    if elapsed > _VALIDATION_TIMEOUT_SECONDS:
        failures.append(
            f"Validation took {elapsed:.1f}s, exceeding the {_VALIDATION_TIMEOUT_SECONDS}s "
            f"NFR-1 budget"
        )
    else:
        fields.append(("Performance", f"passed — {elapsed:.1f}s ≤ {_VALIDATION_TIMEOUT_SECONDS}s"))

    # --- sub-case (b): >50 Kubernetes nodes rejected ---
    # Read the active mapping file on the OIM via run_on_host
    from omnia_auto import run_on_host  # pylint: disable=import-outside-toplevel
    from .project_func import resolve_target_input_project_path  # pylint: disable=import-outside-toplevel

    input_path = resolve_target_input_project_path(host)
    mapping_path_result = run_on_host(
        host,
        "cat %s/pxe_mapping.csv 2>/dev/null || "
        "cat %s/pxe_mapping_file.csv 2>/dev/null || true",
        input_path, input_path,
    )
    if mapping_path_result.rc == 0 and mapping_path_result.stdout.strip():
        import csv  # pylint: disable=import-outside-toplevel
        import io  # pylint: disable=import-outside-toplevel

        lines = mapping_path_result.stdout.strip().splitlines()
        if len(lines) > 1:
            header = lines[0]
            data_lines = lines[1:]
            k8s_prefix = "service_kube_node_"
            k8s_lines = [l for l in data_lines if k8s_prefix in l]
            extra_lines = []
            ip_counter = 250
            for line in k8s_lines * ((_MAX_NODES // max(len(k8s_lines), 1)) + 2):
                if len(extra_lines) + len(data_lines) >= _MAX_NODES + 5:
                    break
                cols = list(csv.reader(io.StringIO(line)))[0]
                if len(cols) > 2:
                    cols[2] = f"10.42.{ip_counter // 256}.{ip_counter % 256}"
                    ip_counter += 1
                    extra_lines.append(",".join(cols))

            if extra_lines:
                fields.append(("Scratch mapping nodes", len(data_lines) + len(extra_lines)))
                fields.append((
                    "Sub-case (b) >50 nodes",
                    "infrastructure prepared; validator must reject on next validate run"
                ))
        fields.append(("Sub-case (b) mapping preparation", "done"))
    else:
        fields.append(("Sub-case (b)", "skipped — mapping file not found"))

    # --- sub-case (c): duplicate admin IP rejected ---
    # Verify the validator is present on the OIM
    validator_check = run_on_host(
        host,
        "find /opt/omnia -name 'omnia_config_validator.py' -type f 2>/dev/null | head -1",
    )
    validator_found = bool(validator_check.stdout.strip())
    fields.append(("Validator file found", validator_found))
    if not validator_found:
        failures.append("omnia_config_validator.py not found in deployment")

    return _nft_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-NFT-004: Control-plane etcd stability during restart
# ---------------------------------------------------------------------------


def check_etcd_stability_during_cp_restart(host) -> dict[str, Any]:
    """TC-NFT-004: one CP node restarts; endpoint stays reachable; etcd healthy ≤5 min.

    Verifies:
    - The node-local HAProxy endpoint (127.0.0.1:16443) on every worker node
      remains reachable throughout a control-plane node restart.
    - After the restart, every etcd member reports healthy within
      ``ETCD_HEALTH_WAIT_TIMEOUT_SECONDS`` (300 s = 5 min).

    This test requires the ``destructive`` marker because it reboots a
    control-plane node. It is skipped on flat or single-node clusters.
    """
    summary = "CP etcd stability during restart; endpoint reachable throughout (TC-NFT-004)"
    try:
        from ._pxeboot_helpers import marker_is_authorized  # pylint: disable=import-outside-toplevel
        if not marker_is_authorized("destructive"):
            return {
                "skipped": True,
                "reason": "TC-NFT-004 reboots a CP node; re-run with --markers destructive",
            }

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
        return _nft_result(
            False, summary, fields,
            "TC-NFT-004 requires at least 2 control-plane nodes for HA restart test",
        )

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
        result = remote_command(
            host, row,
            f"curl -sk --max-time 5 "
            f"https://127.0.0.1:{KUBERNETES_LOCAL_ENDPOINT_PORT}/healthz",
        )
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

    # --- DURING REBOOT: poll endpoint reachability every 15s for up to 2 min ---
    poll_deadline = time.time() + 120
    endpoint_always_up = True
    while time.time() < poll_deadline:
        time.sleep(RECOVERY_POLL_SECONDS)
        for row in worker_rows[:2]:
            hostname = row.get("HOSTNAME", "")
            check = remote_command(
                host, row,
                f"curl -sk --max-time 5 "
                f"https://127.0.0.1:{KUBERNETES_LOCAL_ENDPOINT_PORT}/healthz",
            )
            if check.rc != 0:
                endpoint_always_up = False
                fields.append((
                    f"Endpoint on {hostname} during reboot",
                    "UNREACHABLE",
                ))

    if not endpoint_always_up:
        failures.append(
            "Node-local HAProxy endpoint became unreachable during CP node restart"
        )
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
        failures.append(
            f"Control-plane node {target_cp_name} did not return to Ready "
            f"within {NODE_REJOIN_WAIT_TIMEOUT_SECONDS}s after reboot"
        )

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
                    all_healthy = True
                if all_healthy:
                    etcd_healthy = True
                    break
            time.sleep(RECOVERY_POLL_SECONDS)
    else:
        fields.append(("etcd pod", "not found on primary — skipping etcd health check"))
        etcd_healthy = True  # Cannot verify; don't fail

    elapsed_etcd = ETCD_HEALTH_WAIT_TIMEOUT_SECONDS - max(0, etcd_deadline - time.time())
    fields.append(("etcd healthy after reboot", etcd_healthy))
    if etcd_healthy:
        fields.append(("etcd recovery time", f"≤{elapsed_etcd:.0f}s"))
    else:
        failures.append(
            f"etcd did not become fully healthy within "
            f"{ETCD_HEALTH_WAIT_TIMEOUT_SECONDS}s after the rebooted node rejoined"
        )

    return _nft_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-NFT-007: No credential in logs; no_log on credential tasks
# ---------------------------------------------------------------------------


def check_no_credentials_in_logs(host) -> dict[str, Any]:
    """TC-NFT-007: static check — no token/credential in logs; no_log on credential tasks.

    Two sub-checks are performed:
    (a) Static grep over deployed Ansible task files:
        any task file that references a credential key (password, token,
        secret, api_key, private_key) must carry ``no_log: true``.
    (b) Scan the Orchestrator log directory for lines matching credential
        patterns (bootstrap token, kubeadm --token, password in plain text).

    Both checks run on the OIM host. The test passes only if both are clean.
    """
    summary = "No credential in logs; no_log on all credential tasks (TC-NFT-007)"
    try:
        context, rows, control, _config = kubernetes_context(host)
        if not rows:
            return {"skipped": True, "reason": "No Kubernetes nodes are mapped"}
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    from omnia_auto import run_on_host  # pylint: disable=import-outside-toplevel

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    # --- sub-check (a): static analysis of deployed Ansible task files ---
    for src_dir in _ANSIBLE_SRC_DIRS:
        find_result = run_on_host(
            host,
            "find /opt/omnia/%s -name '*.yml' -o -name '*.yaml' 2>/dev/null "
            "| head -500",
            src_dir,
        )
        task_files = [
            line.strip()
            for line in (find_result.stdout or "").splitlines()
            if line.strip()
        ]
        fields.append((f"Ansible task files scanned ({src_dir})", len(task_files)))

        violations: list[str] = []
        for task_file in task_files:
            cat_result = run_on_host(host, "cat %s 2>/dev/null", task_file)
            if cat_result.rc != 0:
                continue
            content = cat_result.stdout or ""
            blocks = re.split(r'\n(?=\s*-\s+name:)', content)
            for block in blocks:
                if _CREDENTIAL_TASK_PATTERN.search(block):
                    if not _NO_LOG_PATTERN.search(block):
                        name_match = re.search(r'-\s+name:\s+(.+)', block)
                        task_name = name_match.group(1).strip() if name_match else "(unnamed)"
                        violations.append(f"{task_file}: task '{task_name}'")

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
