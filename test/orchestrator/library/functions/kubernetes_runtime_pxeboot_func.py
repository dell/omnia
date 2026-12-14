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

"""Kubernetes version and local-etcd runtime contracts after PXE boot."""

import json
import os
import re
from collections.abc import Mapping
from typing import Any, Dict

from omnia_auto import load_test_config

from ..vars.pxeboot_vars import (
    ETCD_MEDIA_TYPES,
    ETCD_SETUP_LOG,
    ETCD_UPDATE_LOG,
    PXEBOOT_COMMANDS,
)
from ._pxeboot_helpers import (
    group_fields,
    remote_command,
    remote_json,
    runtime_exception,
    runtime_result,
)
from ._workload_helpers import etcd_declared
from ._workload_helpers import (
    kubernetes_context as _context,
)
from ._workload_helpers import (
    optional_skip as _skip,
)


def _major_minor(value: str) -> str:
    match = re.search(r"(?:^|[^0-9])(\d+)\.(\d+)(?:\D|$)", value)
    return f"{match.group(1)}.{match.group(2)}" if match else ""


def _version_tuple(value: str) -> tuple[int, int] | None:
    major_minor = _major_minor(value)
    if not major_minor:
        return None
    major, minor = major_minor.split(".", 1)
    return int(major), int(minor)


def _semantic_version(value: str) -> str:
    """Return one normalized major.minor.patch version from product output."""
    match = re.search(r"(?:^|[^0-9])(\d+)\.(\d+)\.(\d+)(?:\D|$)", value)
    return ".".join(match.groups()) if match else ""


def _catalog_kubernetes_version(catalog: Mapping[str, Any]) -> str:
    """Resolve the Kubernetes version using the production catalog contract."""
    packages = catalog.get("packages", {})
    if not isinstance(packages, Mapping):
        raise TypeError("Catalog packages must be a mapping")
    matches = [
        value
        for key, value in packages.items()
        if re.fullmatch(r"kubeadm(?:_.*)?", str(key))
    ]
    if len(matches) != 1 or not isinstance(matches[0], Mapping):
        raise ValueError("Catalog must contain exactly one kubeadm package")
    version = _semantic_version(str(matches[0].get("name") or ""))
    if not version:
        raise ValueError("Catalog kubeadm package does not contain a version")
    return version


def _within_minor_skew(
    candidate: tuple[int, int] | None,
    server: tuple[int, int] | None,
    *,
    older: int,
    newer: int,
) -> bool:
    if candidate is None or server is None or candidate[0] != server[0]:
        return False
    delta = candidate[1] - server[1]
    return -older <= delta <= newer


def check_kubernetes_version_compatibility(host) -> Dict[str, Any]:
    """Verify kubectl, server, kubeadm, kubelet, and CRI-O version alignment."""
    summary = "Kubernetes component version compatibility"
    try:
        _runtime, rows, control, _config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")

        version_result = remote_command(
            host,
            control,
            PXEBOOT_COMMANDS["kubernetes_client_version"],
        )
        if version_result.rc != 0:
            raise RuntimeError("kubectl could not read client and server versions")
        try:
            version_payload = json.loads(version_result.stdout)
        except json.JSONDecodeError as exc:
            raise ValueError("kubectl version returned invalid JSON") from exc

        client = _major_minor(
            str(version_payload.get("clientVersion", {}).get("gitVersion", ""))
        )
        server = _major_minor(
            str(version_payload.get("serverVersion", {}).get("gitVersion", ""))
        )
        client_version = _version_tuple(client)
        server_version = _version_tuple(server)
        client_ok = _within_minor_skew(
            client_version,
            server_version,
            older=1,
            newer=1,
        )
        outcomes: dict[str, dict[str, object]] = {}
        for row in rows:
            kubeadm_result = remote_command(
                host, row, PXEBOOT_COMMANDS["kubeadm_version"]
            )
            crio_result = remote_command(host, row, PXEBOOT_COMMANDS["crio_version"])
            kubelet_result = remote_command(
                host, row, PXEBOOT_COMMANDS["kubelet_version"]
            )
            kubeadm = _major_minor(kubeadm_result.stdout)
            crio = _major_minor(crio_result.stdout)
            kubelet = _major_minor(kubelet_result.stdout)
            kubeadm_version = _version_tuple(kubeadm)
            crio_version = _version_tuple(crio)
            kubelet_version = _version_tuple(kubelet)
            node_ok = (
                kubeadm_result.rc == 0
                and crio_result.rc == 0
                and kubelet_result.rc == 0
                and bool(kubeadm)
                and bool(crio)
                and bool(kubelet)
                and kubeadm_version == server_version
                and crio_version == server_version
                and _within_minor_skew(
                    kubelet_version,
                    server_version,
                    older=3,
                    newer=0,
                )
            )
            outcomes[row["HOSTNAME"]] = {
                "ok": node_ok,
                "kubeadm": kubeadm or "unknown",
                "kubelet": kubelet or "unknown",
                "crio": crio or "unknown",
            }
        compatible = bool(client and server) and client_ok
        failed = [name for name, outcome in outcomes.items() if not outcome["ok"]]
        fields: list[tuple[str, object]] = [
            ("kubectl client", f"{'✓' if client_ok else '✗'} {client or 'unknown'}"),
            ("Kubernetes server", server or "unknown"),
            ("Version skew", "✓ supported" if client_ok else "✗ unsupported"),
        ]
        grouped: dict[str, list[dict[str, str]]] = {}
        for row in rows:
            grouped.setdefault(row["EXPECTED_FUNCTIONAL_GROUP"], []).append(row)
        for group_name, group_rows in sorted(grouped.items()):
            passed = sum(outcomes[row["HOSTNAME"]]["ok"] for row in group_rows)
            fields.append(
                ("Functional group", f"[{group_name}] ({passed}/{len(group_rows)})")
            )
            for row in group_rows:
                outcome = outcomes[row["HOSTNAME"]]
                icon = "✓" if outcome["ok"] else "✗"
                fields.extend(
                    [
                        (f"  {row['HOSTNAME']}", f"{icon} {row['ADMIN_IP']}"),
                        ("    kubeadm", f"{icon} {outcome['kubeadm']}"),
                        ("    kubelet", f"{icon} {outcome['kubelet']}"),
                        ("    CRI-O", f"{icon} {outcome['crio']}"),
                    ]
                )
        error_parts = []
        if not compatible:
            error_parts.append(
                f"kubectl client/server version skew unsupported "
                f"(client={client or 'unknown'} server={server or 'unknown'})"
            )
        if failed:
            error_parts.append(
                "version mismatch on: " + ", ".join(failed)
            )
        return runtime_result(
            compatible and not failed,
            summary,
            fields,
            "; ".join(error_parts),
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_kubernetes_configured_versions(host) -> Dict[str, Any]:
    """Verify deployed Kubernetes components match the catalog version."""
    summary = "Kubernetes configured component versions"
    try:
        context, rows, control, _config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        expected = _catalog_kubernetes_version(context.get("catalog", {}))
        expected_major_minor = _major_minor(expected)
        version_result = remote_command(
            host,
            control,
            PXEBOOT_COMMANDS["kubernetes_client_version"],
        )
        if version_result.rc != 0:
            raise RuntimeError("kubectl could not read client and server versions")
        try:
            payload = json.loads(version_result.stdout)
        except json.JSONDecodeError as exc:
            raise ValueError("kubectl version returned invalid JSON") from exc
        client = _semantic_version(
            str(payload.get("clientVersion", {}).get("gitVersion", ""))
        )
        server = _semantic_version(
            str(payload.get("serverVersion", {}).get("gitVersion", ""))
        )
        fields: list[tuple[str, object]] = [
            ("Catalog Kubernetes version", expected),
            (
                "kubectl client",
                f"{'✓' if client == expected else '✗'} {client or 'unknown'}",
            ),
            (
                "Kubernetes API server",
                f"{'✓' if server == expected else '✗'} {server or 'unknown'}",
            ),
        ]
        failures = []
        grouped: dict[str, list[dict[str, str]]] = {}
        outcomes: dict[str, dict[str, object]] = {}
        for row in rows:
            kubeadm_result = remote_command(
                host, row, PXEBOOT_COMMANDS["kubeadm_version"]
            )
            kubelet_result = remote_command(
                host, row, PXEBOOT_COMMANDS["kubelet_version"]
            )
            crio_result = remote_command(host, row, PXEBOOT_COMMANDS["crio_version"])
            kubeadm = _semantic_version(kubeadm_result.stdout)
            kubelet = _semantic_version(kubelet_result.stdout)
            crio = _semantic_version(crio_result.stdout)
            component_ok = (
                kubeadm_result.rc == 0
                and kubelet_result.rc == 0
                and crio_result.rc == 0
                and kubeadm == expected
                and kubelet == expected
                and _major_minor(crio) == expected_major_minor
            )
            outcomes[row["HOSTNAME"]] = {
                "ok": component_ok,
                "kubeadm": kubeadm or "unknown",
                "kubelet": kubelet or "unknown",
                "crio": crio or "unknown",
            }
            grouped.setdefault(row["EXPECTED_FUNCTIONAL_GROUP"], []).append(row)
            if not component_ok:
                failures.append(row["HOSTNAME"])
        for group_name, group_rows in sorted(grouped.items()):
            passed = sum(bool(outcomes[row["HOSTNAME"]]["ok"]) for row in group_rows)
            fields.append(
                ("Functional group", f"[{group_name}] ({passed}/{len(group_rows)})")
            )
            for row in group_rows:
                outcome = outcomes[row["HOSTNAME"]]
                icon = "✓" if outcome["ok"] else "✗"
                fields.extend(
                    [
                        (f"  {row['HOSTNAME']}", f"{icon} {row['ADMIN_IP']}"),
                        ("    kubeadm", f"{icon} {outcome['kubeadm']}"),
                        ("    kubelet", f"{icon} {outcome['kubelet']}"),
                        ("    CRI-O", f"{icon} {outcome['crio']}"),
                    ]
                )
        global_ok = client == expected and server == expected
        return runtime_result(
            global_ok and not failures,
            summary,
            fields,
            (
                "Configured Kubernetes version mismatch on: "
                + ", ".join(failures or ["client/server"])
                if not global_ok or failures
                else ""
            ),
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def _flatten_devices(devices: Any) -> list[dict[str, Any]]:
    flattened: list[dict[str, Any]] = []
    for device in devices if isinstance(devices, list) else []:
        if not isinstance(device, dict):
            continue
        flattened.append(device)
        flattened.extend(_flatten_devices(device.get("children", [])))
    return flattened


def _mountpoint_matches(device: Mapping[str, Any], path: str) -> bool:
    mountpoints = device.get("mountpoints")
    if isinstance(mountpoints, list):
        return path in mountpoints
    return device.get("mountpoint") == path


def _parent_disk(
    selected: Mapping[str, Any],
    by_name: Mapping[str, Mapping[str, Any]],
) -> Mapping[str, Any]:
    current = selected
    visited: set[str] = set()
    while str(current.get("pkname") or ""):
        parent_name = str(current.get("pkname"))
        if parent_name in visited or parent_name not in by_name:
            break
        visited.add(parent_name)
        current = by_name[parent_name]
    return current


def _root_disk_name(root_source: str, by_name: Mapping[str, Mapping[str, Any]]) -> str:
    name = os.path.basename(root_source.strip())
    current = by_name.get(name, {})
    visited: set[str] = set()
    while str(current.get("pkname") or ""):
        parent_name = str(current.get("pkname"))
        if parent_name in visited:
            break
        visited.add(parent_name)
        name = parent_name
        current = by_name.get(parent_name, {})
    return name


def _etcd_disk_layout(host, row) -> tuple[dict[str, Any], dict[str, Any], dict, str]:
    """Return the etcd partition, its parent disk, all devices, and the root disk."""
    block_payload = remote_json(host, row, PXEBOOT_COMMANDS["etcd_block_devices"])
    devices = _flatten_devices(block_payload.get("blockdevices", []))
    by_name = {
        str(device.get("name")): device
        for device in devices
        if str(device.get("name") or "")
    }
    selected = next(
        (device for device in devices if _mountpoint_matches(device, "/var/lib/etcd")),
        {},
    )
    selected_disk = dict(_parent_disk(selected, by_name)) if selected else {}
    root = remote_command(host, row, PXEBOOT_COMMANDS["etcd_root_source"])
    root_disk_name = _root_disk_name(root.stdout, by_name) if root.rc == 0 else ""
    return selected, selected_disk, by_name, root_disk_name


def _disk_media(disk: Mapping[str, Any]) -> str:
    """Classify a whole disk as nvme, hdd, ssd, or unknown."""
    name = str(disk.get("name") or "")
    if str(disk.get("tran") or "").lower() == "nvme" or name.startswith("nvme"):
        return "nvme"
    rotational = str(disk.get("rota"))
    if rotational in {"1", "True"}:
        return "hdd"
    if rotational in {"0", "False"}:
        return "ssd"
    return "unknown"


def _parse_boot_scripts(text: str) -> dict[str, tuple[int | None, bool]]:
    """Parse ``<log>|<mtime>|<DONE count>`` lines into per-log state."""
    states: dict[str, tuple[int | None, bool]] = {}
    for line in text.splitlines():
        parts = line.strip().split("|")
        if len(parts) != 3:
            continue
        path, mtime, done = parts
        states[path] = (
            int(mtime) if mtime.isdigit() else None,
            done.isdigit() and int(done) > 0,
        )
    return states


def _completed_this_boot(
    states: Mapping[str, tuple[int | None, bool]],
    boot_time: int,
    paths: tuple[str, ...] = (ETCD_UPDATE_LOG, ETCD_SETUP_LOG),
) -> str:
    """Return the first log in ``paths`` that finished with DONE on this boot."""
    for path in paths:
        mtime, done = states.get(path, (None, False))
        if done and mtime is not None and mtime >= boot_time:
            return path
    return ""


def _boot_script_label(completed: str) -> str:
    """Render which boot script completed on this boot."""
    return f"{os.path.basename(completed)} DONE" if completed else "stale/incomplete"


def etcd_boot_script_state(host, row) -> tuple[dict[str, tuple[int | None, bool]], int]:
    """Return etcd boot-script log state and the current boot time for one node."""
    scripts = remote_command(host, row, PXEBOOT_COMMANDS["etcd_boot_scripts"])
    boot_time = remote_command(host, row, PXEBOOT_COMMANDS["node_boot_time"])
    if scripts.rc != 0 or boot_time.rc != 0 or not boot_time.stdout.strip().isdigit():
        raise RuntimeError(f"{row['HOSTNAME']} etcd boot-script state is unavailable")
    return _parse_boot_scripts(scripts.stdout), int(boot_time.stdout.strip())


def _local_etcd_node_state(host, row) -> tuple[bool, str]:
    mount_payload = remote_json(host, row, PXEBOOT_COMMANDS["etcd_mount"])
    filesystems = (
        mount_payload.get("filesystems", []) if isinstance(mount_payload, dict) else []
    )
    if len(filesystems) != 1:
        return False, f"mount records={len(filesystems)}"
    mount = filesystems[0]
    mount_source = str(mount.get("source") or "")
    mount_type = str(mount.get("fstype") or "").lower()

    selected, selected_disk, by_name, root_disk_name = _etcd_disk_layout(host, row)
    selected_disk_name = str(selected_disk.get("name") or "")
    fstab = remote_command(host, row, PXEBOOT_COMMANDS["etcd_fstab"])
    fstab_lines = [line.strip() for line in fstab.stdout.splitlines() if line.strip()]
    permissions = remote_command(host, row, PXEBOOT_COMMANDS["etcd_permissions"])
    manifest = remote_command(host, row, PXEBOOT_COMMANDS["etcd_manifest_data_dir"])
    states, boot_time = etcd_boot_script_state(host, row)
    completed = _completed_this_boot(states, boot_time)

    uuid = str(selected.get("uuid") or "")
    label = str(selected.get("label") or "")
    fstype = str(selected.get("fstype") or "").lower()
    # local-disk-prep.sh writes fstab using either the LVM device path
    # (/dev/omnia-etcd-vg/etcd_lv0) or legacy LABEL=omnia_etcd
    fstab_ok = (
        fstab.rc == 0
        and len(fstab_lines) == 1
        and (
            fstab_lines[0].startswith("LABEL=omnia_etcd|")
            or fstab_lines[0].startswith("/dev/omnia-etcd-vg/etcd_lv0|")
        )
        and "|/var/lib/etcd|ext4|" in fstab_lines[0]
    )
    boss_disks = [
        device
        for device in by_name.values()
        if str(device.get("type")) == "disk"
        and str(device.get("name") or "") != root_disk_name
        and "boss" in str(device.get("model") or "").lower()
    ]
    boss_ok = not boss_disks or "boss" in str(selected_disk.get("model") or "").lower()
    media = _disk_media(selected_disk)
    media_ok = str(selected_disk.get("type") or "") == "disk" and media != "unknown"
    ok = all(
        (
            bool(mount_source),
            mount_type == "ext4",
            bool(selected),
            fstype == "ext4",
            label == "omnia_etcd",
            selected_disk_name != root_disk_name,
            fstab_ok,
            permissions.rc == 0 and permissions.stdout.strip() == "etcd|etcd|700",
            manifest.rc == 0,
            boss_ok,
            media_ok,
            bool(completed),
        )
    )
    detail = (
        f"source={mount_source or 'missing'} | disk={selected_disk_name or 'missing'} "
        f"({media.upper()}) | fs={fstype or 'missing'} | label={label or 'missing'} | "
        f"UUID={'present' if uuid else 'missing'} | fstab={'valid' if fstab_ok else 'invalid'} | "
        f"permissions={permissions.stdout.strip() or 'invalid'} | "
        f"boot-script={_boot_script_label(completed)}"
    )
    return ok, detail


def _control_plane_check(host, summary: str, node_state, failure: str):
    """Apply one per-node local-etcd contract to every mapped control plane."""
    _runtime, rows, _control, config = _context(host)
    if not rows:
        return _skip(summary, "No Kubernetes nodes are mapped")
    if not etcd_declared(_runtime):
        return _skip(summary, "No etcd local_storage entry declared")
    control_rows = [
        row for row in rows if "control_plane" in row["EXPECTED_FUNCTIONAL_GROUP"]
    ]
    outcomes = {row["HOSTNAME"]: node_state(host, row) for row in control_rows}
    failures = [name for name, outcome in outcomes.items() if not outcome[0]]
    return runtime_result(
        bool(control_rows) and not failures,
        summary,
        group_fields(control_rows, outcomes),
        (
            f"{failure}: " + ", ".join(failures)
            if failures
            else (
                "No Kubernetes control-plane nodes are mapped"
                if not control_rows
                else ""
            )
        ),
    )


def check_kubernetes_local_etcd_integrity(host) -> Dict[str, Any]:
    """Verify local-etcd disk selection, filesystem, mount, and boot persistence."""
    summary = "Kubernetes local-etcd storage integrity"
    try:
        return _control_plane_check(
            host, summary, _local_etcd_node_state, "Invalid local-etcd storage on"
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def _local_etcd_provisioning_state(host, row) -> tuple[bool, str]:
    """Return the local-etcd disk-layout and provisioning-artifact state."""
    selected, selected_disk, by_name, root_name = _etcd_disk_layout(host, row)
    selected_name = str(selected_disk.get("name") or "")
    pttype = str(selected_disk.get("pttype") or "").lower()
    # LVM directly on disk has no partition table (pttype is empty).
    # Detect LVM layout via the mount source containing "omnia--etcd--vg".
    mount_source = str(selected.get("name") or "")
    is_lvm = "omnia--etcd--vg" in mount_source or "omnia-etcd-vg" in mount_source
    disk_layout_ok = pttype == "gpt" or is_lvm
    layout_label = "LVM" if is_lvm else pttype or "missing"
    boss_disks = [
        device
        for device in by_name.values()
        if str(device.get("type")) == "disk"
        and "boss" in str(device.get("model") or "").lower()
    ]
    selection_mode = "BOSS" if boss_disks else "fallback"
    selection_ok = bool(selected_name) and selected_name != root_name
    if boss_disks:
        selection_ok = selection_ok and any(
            str(device.get("name") or "") == selected_name for device in boss_disks
        )
    setup_script = remote_command(host, row, PXEBOOT_COMMANDS["etcd_setup_script"])
    update_script = remote_command(host, row, PXEBOOT_COMMANDS["etcd_update_script"])
    selection_log = remote_command(host, row, PXEBOOT_COMMANDS["etcd_selection_log"])
    states, boot_time = etcd_boot_script_state(host, row)
    completed = _completed_this_boot(states, boot_time)
    scripts_ok = setup_script.rc == 0 and update_script.rc == 0
    logged_disks = re.findall(
        r"Resolved disk:\s*/dev/([A-Za-z0-9._-]+)",
        selection_log.stdout,
    )
    selection_logged = selected_name in logged_disks
    # For LVM, the selected device has a pkname pointing to the dm device;
    # accept either a pkname or an LVM mount.
    has_parent = bool(selected.get("pkname")) or is_lvm
    ok = (
        has_parent
        and selection_ok
        and disk_layout_ok
        and scripts_ok
        and bool(completed)
        and selection_logged
    )
    detail = (
        f"disk={selected_name or 'missing'} | selection={selection_mode} | "
        f"partition-table={layout_label} | "
        f"scripts={'valid' if scripts_ok else 'missing/not executable'} | "
        f"boot-script={_boot_script_label(completed)} | "
        f"logged-selection={'matched' if selection_logged else 'mismatch'}"
    )
    return ok, detail


def check_kubernetes_local_etcd_provisioning(host) -> Dict[str, Any]:
    """Verify GPT selection and local-etcd provisioning artifacts."""
    summary = "Kubernetes local-etcd provisioning contract"
    try:
        return _control_plane_check(
            host,
            summary,
            _local_etcd_provisioning_state,
            "Invalid local-etcd provisioning on",
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_kubernetes_local_etcd_media(host) -> Dict[str, Any]:
    """Verify every control plane places etcd on the configured disk media."""
    summary = "Kubernetes local-etcd disk media"
    try:
        expected = str(load_test_config().get("expected_etcd_disk_media") or "")
        expected = expected.strip().lower()
        if not expected:
            return _skip(summary, "expected_etcd_disk_media is not configured")
        if expected not in ETCD_MEDIA_TYPES:
            raise ValueError(
                "expected_etcd_disk_media must be one of: "
                + ", ".join(ETCD_MEDIA_TYPES)
            )

        def node_state(host, row):
            _selected, disk, _by_name, _root = _etcd_disk_layout(host, row)
            media = _disk_media(disk)
            return media == expected, (
                f"disk={disk.get('name') or 'missing'} | "
                f"media={media.upper()} | expected={expected.upper()}"
            )

        return _control_plane_check(
            host,
            summary,
            node_state,
            f"etcd is not on {expected.upper()} media on",
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)
