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

"""Kubernetes control-plane and local-etcd recovery verification after PXE."""

import ipaddress
import time
from typing import Any, Dict

from ..vars.pxeboot_vars import (
    ETCD_HEALTH_WAIT_TIMEOUT_SECONDS,
    ETCD_SETUP_LOG,
    ETCD_UPDATE_LOG,
    PXEBOOT_COMMANDS,
    RECOVERY_POLL_SECONDS,
    RECOVERY_WAIT_TIMEOUT_SECONDS,
)
from ._kubernetes_helpers import is_haproxy_endpoint_mode, resolve_kubernetes_node
from ._pxeboot_helpers import (
    marker_is_authorized,
    remote_command,
    remote_json,
    report_poll_progress,
    runtime_exception,
    runtime_result,
    wait_for_cloud_init,
    wait_for_remote_command,
)
from ._workload_helpers import etcd_declared
from ._workload_helpers import kubernetes_context as _context
from ._workload_helpers import optional_skip as _skip
from .kubernetes_etcd_pxeboot_func import check_kubernetes_etcd_health
from .kubernetes_runtime_pxeboot_func import (
    check_kubernetes_local_etcd_integrity,
    etcd_boot_script_state,
)


def _vip_configuration(context, config) -> tuple[bool, str]:
    del context  # HA settings now live on the selected deployed cluster.
    enabled = bool(config.get("enable_k8s_ha", False))
    if not enabled:
        return False, ""
    raw_vip = str(config.get("virtual_ip_address", "")).split(",")[0].strip()
    vip = str(ipaddress.ip_address(raw_vip))
    return enabled, vip


def _vip_owners(host, rows, vip: str) -> list[str]:
    owners = []
    for row in rows:
        if "control_plane" not in row["EXPECTED_FUNCTIONAL_GROUP"]:
            continue
        try:
            addresses = remote_json(host, row, PXEBOOT_COMMANDS["ip_addresses"])
        except (RuntimeError, ValueError):
            continue
        local = {
            str(info.get("local", ""))
            for interface in addresses
            if isinstance(interface, dict)
            for info in interface.get("addr_info", [])
            if isinstance(info, dict)
        }
        if vip in local:
            owners.append(row["HOSTNAME"])
    return owners


def _wait_for_new_boot(host, row, previous_boot_id: str) -> bool:
    """Wait until the node is reachable with a different kernel boot ID."""
    started = time.monotonic()
    deadline = started + RECOVERY_WAIT_TIMEOUT_SECONDS
    attempt = 0
    while time.monotonic() < deadline:
        attempt += 1
        try:
            current = remote_command(host, row, PXEBOOT_COMMANDS["node_boot_id"])
            current_id = current.stdout.strip()
            if current.rc == 0 and current_id and current_id != previous_boot_id:
                return True
            detail = "waiting for a new kernel boot identity"
        except (OSError, RuntimeError, ValueError) as exc:
            detail = f"node not reachable: {str(exc)[:100]}"
        report_poll_progress(
            f"{row['HOSTNAME']} reboot",
            attempt,
            started,
            RECOVERY_WAIT_TIMEOUT_SECONDS,
            detail,
        )
        time.sleep(RECOVERY_POLL_SECONDS)
    return False


def _wait_for_etcd_health(host) -> dict:
    """Poll etcd endpoint health until every member reports healthy."""
    started = time.monotonic()
    deadline = started + ETCD_HEALTH_WAIT_TIMEOUT_SECONDS
    attempt = 0
    result = check_kubernetes_etcd_health(host)
    while not result["success"] and time.monotonic() < deadline:
        attempt += 1
        report_poll_progress(
            "etcd endpoint health",
            attempt,
            started,
            ETCD_HEALTH_WAIT_TIMEOUT_SECONDS,
            result.get("error", ""),
        )
        time.sleep(RECOVERY_POLL_SECONDS)
        result = check_kubernetes_etcd_health(host)
    return result


def _post_reboot_boot_scripts(host, row) -> tuple[bool, bool]:
    """Return whether fstab-update completed and disk setup did not rerun."""
    states, boot_time = etcd_boot_script_state(host, row)
    update_time, update_done = states.get(ETCD_UPDATE_LOG, (None, False))
    setup_time, _setup_done = states.get(ETCD_SETUP_LOG, (None, False))
    update_ok = update_done and update_time is not None and update_time >= boot_time
    setup_not_rerun = setup_time is None or setup_time < boot_time
    return update_ok, setup_not_rerun


def _cluster_node_name(host, control, row) -> str:
    """Return the node name used by the Kubernetes API."""
    payload = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"])
    items = payload.get("items", []) if isinstance(payload, dict) else []
    name, item = resolve_kubernetes_node(
        items,
        row["HOSTNAME"],
        row["ADMIN_IP"],
    )
    if item is None:
        raise ValueError(
            f"Kubernetes does not contain {row['HOSTNAME']}/{row['ADMIN_IP']}"
        )
    return name


def check_kubernetes_control_plane_recovery(host) -> Dict[str, Any]:
    """Reboot the VIP owner and verify failover, cloud-init, and node recovery."""
    summary = "Kubernetes control-plane recovery"
    try:
        if not marker_is_authorized("reboot"):
            return _skip(
                summary,
                "Select the reboot marker to authorize a node reboot",
            )
        context, rows, _control, config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        if is_haproxy_endpoint_mode(
            rows, context.get("network_spec") or {}, strict=False
        ):
            return _skip(
                summary,
                "Multi-subnet mode has no VIP to fail over; nodes use the local HAProxy endpoint",
            )
        enabled, vip = _vip_configuration(context, config)
        if not enabled:
            return _skip(summary, "Kubernetes HA is disabled")
        control_rows = [
            row for row in rows if "control_plane" in row["EXPECTED_FUNCTIONAL_GROUP"]
        ]
        if len(control_rows) < 2:
            return _skip(summary, "At least two control-plane nodes are required")
        owners = _vip_owners(host, rows, vip)
        if len(owners) != 1:
            raise ValueError(
                f"Expected one VIP owner before reboot, found {len(owners)}"
            )
        owner = next(row for row in control_rows if row["HOSTNAME"] == owners[0])
        watcher = next(
            row for row in control_rows if row["HOSTNAME"] != owner["HOSTNAME"]
        )
        cluster_node_name = _cluster_node_name(host, watcher, owner)
        boot_id = remote_command(host, owner, PXEBOOT_COMMANDS["node_boot_id"])
        previous_boot_id = boot_id.stdout.strip()
        if boot_id.rc != 0 or not previous_boot_id:
            raise RuntimeError("Could not read the control-plane boot identity")
        reboot = remote_command(host, owner, PXEBOOT_COMMANDS["node_reboot"])
        if reboot.rc not in {0, 255}:
            raise RuntimeError("The control-plane reboot request failed")

        failover_owners: list[str] = []
        started = time.monotonic()
        deadline = started + 180
        attempt = 0
        while time.monotonic() < deadline:
            attempt += 1
            failover_owners = _vip_owners(host, rows, vip)
            if len(failover_owners) == 1 and owner["HOSTNAME"] not in failover_owners:
                break
            report_poll_progress(
                "Kubernetes VIP failover",
                attempt,
                started,
                180,
                "owners=" + (", ".join(failover_owners) or "none"),
            )
            time.sleep(RECOVERY_POLL_SECONDS)
        failover_ok = (
            len(failover_owners) == 1 and owner["HOSTNAME"] not in failover_owners
        )
        ssh_ok = _wait_for_new_boot(host, owner, previous_boot_id)
        cloud_init_ok = False
        if ssh_ok:
            cloud_init_ok, _detail = wait_for_cloud_init(
                host,
                owner,
                RECOVERY_WAIT_TIMEOUT_SECONDS,
                RECOVERY_POLL_SECONDS,
            )
        ready_ok = False
        if ssh_ok:
            ready_ok, _detail = wait_for_remote_command(
                host,
                watcher,
                PXEBOOT_COMMANDS["kubernetes_node_ready"] % cluster_node_name,
                RECOVERY_WAIT_TIMEOUT_SECONDS,
                RECOVERY_POLL_SECONDS,
            )
        final_owners = _vip_owners(host, rows, vip)
        final_vip_ok = len(final_owners) == 1
        etcd = _wait_for_etcd_health(host) if ready_ok else {"success": False}
        local_etcd = check_kubernetes_local_etcd_integrity(host)
        local_etcd_required = etcd_declared(context)
        local_etcd_ok = (
            local_etcd["success"] if local_etcd_required else True
        )
        ok = (
            failover_ok
            and ssh_ok
            and cloud_init_ok
            and ready_ok
            and final_vip_ok
            and etcd["success"]
            and local_etcd_ok
        )
        error_parts = []
        if not ssh_ok:
            error_parts.append("node did not return after reboot")
        if not failover_ok:
            error_parts.append("VIP failover failed")
        if not cloud_init_ok:
            error_parts.append("cloud-init did not complete")
        if not ready_ok:
            error_parts.append("Kubernetes node not Ready")
        if not final_vip_ok:
            error_parts.append(
                f"final VIP owners: {', '.join(final_owners) or 'none'}"
            )
        if not etcd["success"]:
            error_parts.append("etcd endpoint health check failed")
        if not local_etcd_ok:
            error_parts.append("local-etcd integrity failed")
        return runtime_result(
            ok,
            summary,
            [
                ("Rebooted node", owner["HOSTNAME"]),
                ("Kubernetes identity", cluster_node_name),
                ("Readiness observer", watcher["HOSTNAME"]),
                ("New boot observed", "passed" if ssh_ok else "FAILED"),
                ("VIP failover", "passed" if failover_ok else "FAILED"),
                ("Cloud-init state", "passed" if cloud_init_ok else "FAILED"),
                ("Kubernetes Ready", "passed" if ready_ok else "FAILED"),
                ("etcd endpoint health", "passed" if etcd["success"] else "FAILED"),
                (
                    "Local etcd persistence",
                    (
                        "not applicable"
                        if not local_etcd_required or local_etcd.get("skipped")
                        else ("passed" if local_etcd["success"] else "FAILED")
                    ),
                ),
                ("Final VIP owners", ", ".join(final_owners) or "none"),
            ],
            "; ".join(error_parts),
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_kubernetes_local_etcd_recovery(host) -> Dict[str, Any]:
    """Reboot one control plane and prove local-etcd identity is preserved."""
    summary = "Kubernetes local-etcd reboot persistence"
    try:
        if not marker_is_authorized("reboot"):
            return _skip(
                summary,
                "Select the reboot marker to authorize a node reboot",
            )
        _context_data, rows, control, config = _context(host)
        if not rows or not etcd_declared(_context_data):
            return _skip(summary, "No etcd local_storage entry declared")
        control_rows = [
            row for row in rows if "control_plane" in row["EXPECTED_FUNCTIONAL_GROUP"]
        ]
        if len(control_rows) < 2:
            return _skip(summary, "At least two control-plane nodes are required")
        watcher = next(
            row for row in control_rows if row["HOSTNAME"] != control["HOSTNAME"]
        )
        before_integrity = check_kubernetes_local_etcd_integrity(host)
        cluster_node_name = _cluster_node_name(host, watcher, control)
        before = remote_command(
            host,
            control,
            PXEBOOT_COMMANDS["etcd_mount_identity"],
        )
        before_identity = before.stdout.strip()
        if not before_integrity["success"] or before.rc != 0 or not before_identity:
            raise RuntimeError("Local-etcd storage is invalid before reboot")
        boot_id = remote_command(host, control, PXEBOOT_COMMANDS["node_boot_id"])
        previous_boot_id = boot_id.stdout.strip()
        if boot_id.rc != 0 or not previous_boot_id:
            raise RuntimeError("Could not read the local-etcd node boot identity")
        reboot = remote_command(host, control, PXEBOOT_COMMANDS["node_reboot"])
        if reboot.rc not in {0, 255}:
            raise RuntimeError("The local-etcd control-plane reboot request failed")
        ssh_ok = _wait_for_new_boot(host, control, previous_boot_id)
        cloud_ok = False
        if ssh_ok:
            cloud_ok, _detail = wait_for_cloud_init(
                host,
                control,
                RECOVERY_WAIT_TIMEOUT_SECONDS,
                RECOVERY_POLL_SECONDS,
            )
        ready_ok = False
        if ssh_ok:
            ready_ok, _detail = wait_for_remote_command(
                host,
                watcher,
                PXEBOOT_COMMANDS["kubernetes_node_ready"] % cluster_node_name,
                RECOVERY_WAIT_TIMEOUT_SECONDS,
                RECOVERY_POLL_SECONDS,
            )
        update_ok, setup_not_rerun = (
            _post_reboot_boot_scripts(host, control) if ssh_ok else (False, False)
        )
        after_integrity = check_kubernetes_local_etcd_integrity(host)
        after = remote_command(
            host,
            control,
            PXEBOOT_COMMANDS["etcd_mount_identity"],
        )
        identity_preserved = (
            after.rc == 0
            and bool(after.stdout.strip())
            and after.stdout.strip() == before_identity
        )
        etcd = _wait_for_etcd_health(host) if ready_ok else {"success": False}
        ok = (
            ssh_ok
            and cloud_ok
            and ready_ok
            and update_ok
            and setup_not_rerun
            and after_integrity["success"]
            and identity_preserved
            and etcd["success"]
        )
        error_parts = []
        if not ssh_ok:
            error_parts.append("node did not return after reboot")
        if not cloud_ok:
            error_parts.append("cloud-init did not complete")
        if not ready_ok:
            error_parts.append("Kubernetes node not Ready")
        if not update_ok:
            error_parts.append("etcd-fstab-update.sh did not complete on this boot")
        if not setup_not_rerun:
            error_parts.append("etcd-disk-setup.sh ran again after reboot")
        if not identity_preserved:
            error_parts.append("mount source/UUID changed across reboot")
        if not after_integrity["success"]:
            error_parts.append("local-etcd integrity check failed")
        if not etcd["success"]:
            error_parts.append("etcd endpoint health check failed")
        return runtime_result(
            ok,
            summary,
            [
                ("Rebooted node", control["HOSTNAME"]),
                ("Kubernetes identity", cluster_node_name),
                ("Readiness observer", watcher["HOSTNAME"]),
                ("New boot observed", "passed" if ssh_ok else "FAILED"),
                ("Cloud-init completion", "passed" if cloud_ok else "FAILED"),
                ("Kubernetes Ready", "passed" if ready_ok else "FAILED"),
                (
                    "etcd-fstab-update.sh this boot",
                    "passed" if update_ok else "FAILED",
                ),
                (
                    "etcd-disk-setup.sh not rerun",
                    "passed" if setup_not_rerun else "FAILED",
                ),
                (
                    "Mount source and UUID preserved",
                    "passed" if identity_preserved else "FAILED",
                ),
                (
                    "Local-etcd integrity",
                    "passed" if after_integrity["success"] else "FAILED",
                ),
                (
                    "etcd endpoint health",
                    "passed" if etcd["success"] else "FAILED",
                ),
            ],
            "; ".join(error_parts),
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)
