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

"""Postcondition helpers for the supported full Orchestrator cleanup."""

import os
from typing import Any

import yaml
from omnia_auto import load_test_config, run_on_host

from ..vars.cleanup_vars import (
    CLEANUP_EXTRA_VARIABLES,
    CREDENTIAL_FILES,
    OPENCHAMI_CLEANUP_CONTAINERS,
    OPENCHAMI_CLEANUP_PACKAGES,
    OPENCHAMI_CLEANUP_UNITS,
    OPENCHAMI_CLEANUP_VOLUMES,
    OPENCHAMI_STATIC_PATHS,
    OPENLDAP_CONTAINER,
    OPENLDAP_QUADLET,
    OPENLDAP_SERVICE,
    PRESERVED_INPUT_FILES,
)
from .project_func import (
    resolve_target_input_project_path,
    resolve_target_omnia_data_path,
    resolve_target_output_project_path,
    resolve_target_shared_path,
)


def _result(
    success: bool,
    summary: str,
    fields: list[tuple[str, object]],
    error: str = "",
) -> dict[str, Any]:
    """Build one structured cleanup result."""
    return {
        "success": success,
        "details": summary,
        "fields": fields,
        "error": error,
    }


def cleanup_extra_vars(config: dict[str, Any] | None = None) -> dict[str, str]:
    """Return deterministic supported full-cleanup extra variables."""
    source = dict(config if config is not None else load_test_config())
    selected: dict[str, str] = {}
    for name in CLEANUP_EXTRA_VARIABLES:
        value = source.get(name, True)
        if not isinstance(value, bool):
            raise TypeError(f"{name} must be true or false")
        selected[name] = "true" if value else "false"
    return selected


def cleanup_selection_fields(
    config: dict[str, Any] | None = None,
) -> list[tuple[str, str]]:
    """Describe the effective product behavior selected for cleanup."""
    source = dict(config if config is not None else load_test_config())

    def _choice(name: str, enabled: str, disabled: str) -> str:
        return enabled if source.get(name, True) else disabled

    return [
        (
            "Credentials",
            _choice(
                "cleanup_credentials",
                "remove",
                "preserve",
            ),
        ),
        (
            "Slurm shared data",
            _choice(
                "cleanup_slurm",
                "delete",
                "preserve",
            ),
        ),
        (
            "Kubernetes shared data",
            _choice(
                "cleanup_k8s",
                "delete",
                "preserve",
            ),
        ),
    ]


def _command_absent(host, command: str, name: str) -> tuple[str, bool]:
    """Return a readable absent state for a command with 0/1 existence RCs."""
    probe = run_on_host(host, command, name)
    if probe.rc == 1:
        return "removed", True
    if probe.rc == 0:
        return "STILL EXISTS", False
    return f"inspection failed (rc={probe.rc})", False


def check_cleanup_openchami(host) -> dict[str, Any]:
    """Verify full cleanup removed OpenCHAMI runtime and persistent state."""
    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    for unit in OPENCHAMI_CLEANUP_UNITS:
        probe = run_on_host(host, "systemctl is-active %s", unit)
        state = probe.stdout.strip() or "inactive"
        okay = state != "active"
        fields.append((f"Unit {unit}", state))
        if not okay:
            failures.append(f"active unit: {unit}")

    for container in OPENCHAMI_CLEANUP_CONTAINERS:
        state, okay = _command_absent(host, "podman container exists %s", container)
        fields.append((f"Container {container}", state))
        if not okay:
            failures.append(f"container: {container}")

    for volume in OPENCHAMI_CLEANUP_VOLUMES:
        state, okay = _command_absent(host, "podman volume exists %s", volume)
        fields.append((f"Volume {volume}", state))
        if not okay:
            failures.append(f"volume: {volume}")

    for package in OPENCHAMI_CLEANUP_PACKAGES:
        state, okay = _command_absent(host, "rpm -q %s", package)
        fields.append((f"Package {package}", state))
        if not okay:
            failures.append(f"package: {package}")

    omnia_data = resolve_target_omnia_data_path(host)
    shared_path = resolve_target_shared_path(host)
    paths = [
        *OPENCHAMI_STATIC_PATHS,
        os.path.join(omnia_data, "openchami", "workdir"),
        os.path.join(omnia_data, "openchami", "inventory"),
        os.path.join(shared_path, "log", "openchami"),
    ]
    for path in paths:
        absent = not host.file(path).exists
        fields.append((path, "removed" if absent else "STILL EXISTS"))
        if not absent:
            failures.append(f"path: {path}")

    attributes = run_on_host(host, "lsattr -d %s", "/etc/resolv.conf")
    immutable = attributes.rc == 0 and "i" in attributes.stdout.split(maxsplit=1)[0]
    fields.append(("/etc/resolv.conf immutable", "no" if not immutable else "YES"))
    if immutable:
        failures.append("immutable /etc/resolv.conf")

    return _result(
        not failures,
        "OpenCHAMI runtime, packages, volumes and generated state checked",
        fields,
        "; ".join(failures),
    )


def check_cleanup_openldap(host) -> dict[str, Any]:
    """Verify full cleanup removed the OpenLDAP proxy deployment."""
    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    service = run_on_host(host, "systemctl is-active %s", OPENLDAP_SERVICE)
    service_state = service.stdout.strip() or "inactive"
    fields.append((f"Unit {OPENLDAP_SERVICE}", service_state))
    if service_state == "active":
        failures.append(f"active unit: {OPENLDAP_SERVICE}")

    state, absent = _command_absent(
        host, "podman container exists %s", OPENLDAP_CONTAINER
    )
    fields.append((f"Container {OPENLDAP_CONTAINER}", state))
    if not absent:
        failures.append(f"container: {OPENLDAP_CONTAINER}")

    auth_path = os.path.join(resolve_target_omnia_data_path(host), "auth")
    for path in (OPENLDAP_QUADLET, auth_path):
        removed = not host.file(path).exists
        fields.append((path, "removed" if removed else "STILL EXISTS"))
        if not removed:
            failures.append(f"path: {path}")

    return _result(
        not failures,
        "OpenLDAP service, container, Quadlet and data checked",
        fields,
        "; ".join(failures),
    )


def _read_yaml(host, path: str) -> dict[str, Any]:
    """Read one required target YAML mapping."""
    remote = host.file(path)
    if not remote.is_file:
        raise ValueError(f"Required cleanup input is missing: {path}")
    content = yaml.safe_load(remote.content_string) or {}
    if not isinstance(content, dict):
        raise TypeError(f"Expected a YAML mapping in {path}")
    return content


def _referenced_storage_names(omnia_config: dict[str, Any], component: str) -> set[str]:
    """Return storage names handled for one full-cleanup component."""
    names: set[str] = set()
    if component == "slurm":
        for cluster in omnia_config.get("slurm_cluster", []) or []:
            if not isinstance(cluster, dict):
                continue
            for key in ("nfs_storage_name", "vast_storage_name"):
                value = cluster.get(key)
                if isinstance(value, str) and value.strip():
                    names.add(value.strip())
    elif component == "kubernetes":
        for cluster in omnia_config.get("service_k8s_cluster", []) or []:
            if not isinstance(cluster, dict):
                continue
            value = cluster.get("nfs_storage_name")
            if isinstance(value, str) and value.strip():
                names.add(value.strip())
    else:
        raise ValueError(f"Unsupported cleanup storage component: {component}")
    return names


def _check_cleanup_storage(host, component: str) -> dict[str, Any]:
    """Verify one component's configured storage cleanup policy and state."""
    input_path = resolve_target_input_project_path(host)
    try:
        omnia_config = _read_yaml(host, os.path.join(input_path, "omnia_config.yml"))
        storage_config = _read_yaml(
            host, os.path.join(input_path, "storage_config.yml")
        )
    except (OSError, TypeError, ValueError, yaml.YAMLError) as exc:
        return _result(False, "Unable to resolve cleanup storage", [], str(exc))

    names = _referenced_storage_names(omnia_config, component)
    mounts = storage_config.get("mounts", []) or []
    if not isinstance(mounts, list):
        return _result(
            False,
            "Unable to resolve cleanup storage",
            [],
            "storage_config.yml mounts must be a list",
        )

    fields: list[tuple[str, object]] = []
    failures: list[str] = []
    resolved: set[str] = set()
    delete_requested = load_test_config().get(
        f"cleanup_{'k8s' if component == 'kubernetes' else component}", True
    )
    fields.append(
        (
            "Shared-data policy",
            "delete" if delete_requested else "preserve",
        )
    )
    for mount in mounts:
        if not isinstance(mount, dict) or mount.get("name") not in names:
            continue
        name = str(mount.get("name"))
        path = mount.get("mount_point")
        if not isinstance(path, str) or not path.startswith("/"):
            failures.append(f"{name}: invalid mount_point")
            continue
        resolved.add(name)
        mounted = run_on_host(host, "findmnt -rn -M %s", path).rc == 0
        in_fstab = run_on_host(host, "findmnt --fstab -rn --target %s", path).rc == 0
        fields.append((f"Storage {name}", path))
        fields.append(("  Source", str(mount.get("source", ""))))
        fields.append(("  Mounted", "YES" if mounted else "no"))
        fields.append(("  fstab entry", "PRESENT" if in_fstab else "absent"))
        if mounted or in_fstab:
            failures.append(f"{name}: storage still attached")

    # A referenced storage with no mount in storage_config.yml is a storage the user did not
    # configure (its source is blank, so the generator commented the mount out): there is
    # nothing to detach. The input validation reports a missing mount when nodes use it.
    for name in sorted(names - resolved):
        fields.append(
            (f"Storage {name}", "not configured in storage_config.yml (nothing to detach)")
        )
    if not names:
        fields.append(("Referenced storage", "none configured"))
    fields.append(
        (
            "Shared-data result",
            (
                "delete requested; the product keeps NFS data, so the nfs_shares suite "
                "empties the share"
                if delete_requested
                else "preserved; only storage detachment is verified"
            ),
        )
    )

    return _result(
        not failures,
        f"{component} policy and {len(resolved)} storage mount(s) checked",
        fields,
        "; ".join(failures),
    )


def check_cleanup_slurm(host) -> dict[str, Any]:
    """Verify the configured Slurm cleanup policy and storage detachment."""
    return _check_cleanup_storage(host, "slurm")


def check_cleanup_kubernetes(host) -> dict[str, Any]:
    """Verify the configured Kubernetes cleanup policy and storage detachment."""
    return _check_cleanup_storage(host, "kubernetes")


def check_cleanup_artifacts(host) -> dict[str, Any]:
    """Verify generated outputs were removed while source inputs remain."""
    input_path = resolve_target_input_project_path(host)
    output_path = resolve_target_output_project_path(host)
    shared_path = resolve_target_shared_path(host)
    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    for path in (
        output_path,
        os.path.join(shared_path, "log", "cleanup"),
        "/var/lib/omnia/cleanup",
    ):
        removed = not host.file(path).exists
        fields.append((path, "removed" if removed else "STILL EXISTS"))
        if not removed:
            failures.append(f"generated path: {path}")

    for name in PRESERVED_INPUT_FILES:
        path = os.path.join(input_path, name)
        present = host.file(path).is_file
        fields.append((path, "preserved" if present else "MISSING"))
        if not present:
            failures.append(f"input: {path}")

    return _result(
        not failures,
        "Generated cleanup state and required project inputs checked",
        fields,
        "; ".join(failures),
    )


def check_cleanup_credentials(host) -> dict[str, Any]:
    """Verify credential artifacts follow the selected full-cleanup policy."""
    config = load_test_config()
    remove_credentials = config.get("cleanup_credentials", True)
    input_path = resolve_target_input_project_path(host)
    fields: list[tuple[str, object]] = [
        (
            "Expected policy",
            "remove" if remove_credentials else "preserve",
        )
    ]
    failures: list[str] = []

    for name in CREDENTIAL_FILES:
        path = os.path.join(input_path, name)
        exists = host.file(path).exists
        if remove_credentials:
            okay = not exists
            state = "removed" if okay else "STILL EXISTS"
        elif name.endswith(".lock"):
            okay = True
            state = "present" if exists else "not present (optional lock)"
        else:
            okay = exists
            state = "preserved" if okay else "MISSING"
        fields.append((path, state))
        if not okay:
            failures.append(path)

    return _result(
        not failures,
        "Orchestrator credential artifacts checked",
        fields,
        "Credential policy mismatch: " + ", ".join(failures) if failures else "",
    )


def check_cleanup_kafka_local_storage(host) -> dict[str, Any]:
    """Verify Kafka local storage cleanup postconditions.

    Supports two modes driven by ``delete_sinks_volume`` in test_config.yml:
    - **Wipe mode** (true): all resources must be removed.
    - **Preserve mode** (false, default): StorageClass, TopoLVM, node labels,
      and volume groups are expected to remain intact.
    """
    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    wipe_mode = load_test_config().get("delete_sinks_volume", False)
    mode_label = "wipe" if wipe_mode else "preserve"
    fields.append(("Cleanup mode (delete_sinks_volume)", mode_label))

    input_path = resolve_target_input_project_path(host)
    storage_config = {}
    omnia_config = {}
    try:
        storage_config = _read_yaml(host, os.path.join(input_path, "storage_config.yml"))
        omnia_config = _read_yaml(host, os.path.join(input_path, "omnia_config.yml"))
    except Exception:  # pylint: disable=broad-except
        pass

    kafka_local_entries = [
        e for e in storage_config.get("local_storage", [])
        if isinstance(e, dict) and e.get("purpose") == "kafka"
    ]
    if not kafka_local_entries:
        return _result(
            True,
            "Kafka local storage cleanup skipped (no purpose: kafka entries configured)",
            [("Local storage", "none configured")],
            "",
        )

    # Resolve Kubernetes control plane VIP or primary node
    k8s_clusters = omnia_config.get("service_k8s_cluster", []) or []
    k8s_vip = ""
    if k8s_clusters and isinstance(k8s_clusters[0], dict):
        k8s_vip = k8s_clusters[0].get("virtual_ip_address") or k8s_clusters[0].get("kube_vip", "")

    def _cluster_cmd(cmd: str):
        if k8s_vip:
            return host.run(f"ssh -o StrictHostKeyChecking=no root@{k8s_vip} {cmd!r} 2>&1")
        return host.run(f"{cmd} 2>&1")

    # ── Probe cluster resources ─────────────────────────────────────────
    sc_check = _cluster_cmd("kubectl get sc omnia-kafka-local")
    sc_exists = sc_check.rc == 0
    sc_absent = (
        sc_check.rc != 0
        and ("NotFound" in sc_check.stdout or "not found" in sc_check.stdout.lower())
    )

    label_check = _cluster_cmd(
        "kubectl get nodes -l omnia.dell.com/kafka-storage=true "
        "-o jsonpath='{.items[*].metadata.name}'"
    )
    labelled_nodes = label_check.stdout.strip() if label_check.rc == 0 else ""

    helm_check = _cluster_cmd("helm status topolvm -n topolvm-system")
    helm_exists = helm_check.rc == 0
    helm_absent = (
        helm_check.rc != 0
        and ("not found" in helm_check.stdout.lower()
             or "release: not found" in helm_check.stdout.lower())
    )

    ns_check = _cluster_cmd("kubectl get ns topolvm-system")
    ns_exists = ns_check.rc == 0
    ns_absent = (
        ns_check.rc != 0
        and ("NotFound" in ns_check.stdout or "not found" in ns_check.stdout.lower())
    )

    vg_name = kafka_local_entries[0].get("volume_group", "omnia-kafka-vg")

    if not wipe_mode:
        # ── Preserve mode: resources should still exist ─────────────────
        if sc_exists:
            fields.append(("StorageClass omnia-kafka-local", "preserved (expected)"))
        else:
            fields.append(("StorageClass omnia-kafka-local", "MISSING (unexpected in preserve mode)"))
            failures.append("StorageClass omnia-kafka-local missing in preserve mode")

        if labelled_nodes:
            fields.append(("Node label omnia.dell.com/kafka-storage",
                           f"preserved on {labelled_nodes} (expected)"))
        elif label_check.rc == 0:
            fields.append(("Node label omnia.dell.com/kafka-storage",
                           "MISSING (unexpected in preserve mode)"))
            failures.append("Node labels missing in preserve mode")
        else:
            fields.append(("Node label omnia.dell.com/kafka-storage",
                           f"ERROR (rc={label_check.rc})"))
            failures.append(f"Failed to query node labels: {label_check.stdout.strip()}")

        if helm_exists:
            fields.append(("TopoLVM release", "preserved (expected)"))
        else:
            fields.append(("TopoLVM release", "MISSING (unexpected in preserve mode)"))
            failures.append("TopoLVM helm release missing in preserve mode")

        if ns_exists:
            fields.append(("TopoLVM namespace", "preserved (expected)"))
        else:
            fields.append(("TopoLVM namespace", "MISSING (unexpected in preserve mode)"))
            failures.append("TopoLVM namespace missing in preserve mode")

        for entry in kafka_local_entries:
            for override in entry.get("node_overrides", []):
                node_target = override.get("node")
                if node_target:
                    vg_probe = host.run(
                        f"ssh -o StrictHostKeyChecking=no root@{node_target} "
                        f"'vgs {vg_name}' 2>&1"
                    )
                    if vg_probe.rc == 0:
                        fields.append((f"Volume group {vg_name} on {node_target}",
                                       "preserved (expected)"))
                    else:
                        fields.append((f"Volume group {vg_name} on {node_target}",
                                       "MISSING (unexpected in preserve mode)"))
                        failures.append(
                            f"Volume group {vg_name} missing on {node_target} in preserve mode"
                        )
    else:
        # ── Wipe mode: resources must be removed ────────────────────────
        if sc_exists:
            fields.append(("StorageClass omnia-kafka-local", "STILL EXISTS"))
            failures.append("StorageClass omnia-kafka-local still exists")
        elif sc_absent:
            fields.append(("StorageClass omnia-kafka-local", "removed (NotFound)"))
        else:
            fields.append(("StorageClass omnia-kafka-local", f"ERROR (rc={sc_check.rc})"))
            failures.append(
                f"Failed to query StorageClass omnia-kafka-local: {sc_check.stdout.strip()}"
            )

        if label_check.rc == 0:
            if not labelled_nodes:
                fields.append(("Node label omnia.dell.com/kafka-storage", "removed (0 nodes)"))
            else:
                fields.append(("Node label omnia.dell.com/kafka-storage",
                               f"STILL EXISTS on {labelled_nodes}"))
                failures.append(
                    f"Nodes still have omnia.dell.com/kafka-storage label: {labelled_nodes}"
                )
        else:
            fields.append(("Node label omnia.dell.com/kafka-storage",
                           f"ERROR (rc={label_check.rc})"))
            failures.append(f"Failed to query node labels: {label_check.stdout.strip()}")

        if helm_exists:
            fields.append(("TopoLVM release", "STILL EXISTS"))
            failures.append("TopoLVM helm release still exists")
        elif helm_absent:
            fields.append(("TopoLVM release", "removed (release not found)"))
        else:
            fields.append(("TopoLVM release", f"ERROR (rc={helm_check.rc})"))
            failures.append(
                f"Failed to query TopoLVM helm release: {helm_check.stdout.strip()}"
            )

        if ns_exists:
            fields.append(("TopoLVM namespace", "STILL EXISTS"))
            failures.append("TopoLVM namespace topolvm-system still exists")
        elif ns_absent:
            fields.append(("TopoLVM namespace", "removed (NotFound)"))
        else:
            fields.append(("TopoLVM namespace", f"ERROR (rc={ns_check.rc})"))
            failures.append(
                f"Failed to query TopoLVM namespace: {ns_check.stdout.strip()}"
            )

        pvc_check = _cluster_cmd(
            "kubectl get pvc -A -o custom-columns="
            "NS:.metadata.namespace,NAME:.metadata.name,"
            "SC:.spec.storageClassName --no-headers"
            " | grep ' omnia-kafka-local' || true"
        )
        if pvc_check.rc == 0:
            remaining_pvcs = pvc_check.stdout.strip()
            if not remaining_pvcs:
                fields.append(("Kafka local PVCs", "none (0 found)"))
            else:
                fields.append(("Kafka local PVCs", f"STILL EXISTS ({remaining_pvcs})"))
                failures.append(f"Kafka local PVCs still exist: {remaining_pvcs}")
        else:
            fields.append(("Kafka local PVCs", f"ERROR (rc={pvc_check.rc})"))
            failures.append(
                f"Failed to query Kafka local PVCs: {pvc_check.stdout.strip()}"
            )

        pv_check = _cluster_cmd(
            "kubectl get pv -o custom-columns="
            "NAME:.metadata.name,SC:.spec.storageClassName --no-headers"
            " | grep ' omnia-kafka-local' || true"
        )
        if pv_check.rc == 0:
            remaining_pvs = pv_check.stdout.strip()
            if not remaining_pvs:
                fields.append(("Kafka local PVs", "none (0 found)"))
            else:
                fields.append(("Kafka local PVs", f"STILL EXISTS ({remaining_pvs})"))
                failures.append(f"Kafka local PVs still exist: {remaining_pvs}")
        else:
            fields.append(("Kafka local PVs", f"ERROR (rc={pv_check.rc})"))
            failures.append(
                f"Failed to query Kafka local PVs: {pv_check.stdout.strip()}"
            )

        for entry in kafka_local_entries:
            for override in entry.get("node_overrides", []):
                node_target = override.get("node")
                if node_target:
                    vg_probe = host.run(
                        f"ssh -o StrictHostKeyChecking=no root@{node_target} "
                        f"'vgs {vg_name}' 2>&1"
                    )
                    vg_absent = vg_probe.rc != 0 and (
                        "not found" in vg_probe.stdout.lower()
                        or "not found" in vg_probe.stderr.lower()
                    )
                    if vg_probe.rc == 0:
                        fields.append((f"Volume group {vg_name} on {node_target}",
                                       "STILL EXISTS"))
                        failures.append(
                            f"Volume group {vg_name} still exists on {node_target}"
                        )
                    elif vg_absent:
                        fields.append((f"Volume group {vg_name} on {node_target}", "removed"))
                    else:
                        fields.append((f"Volume group {vg_name} on {node_target}",
                                       f"ERROR (rc={vg_probe.rc})"))

    return _result(
        not failures,
        f"Kafka local storage cleanup postconditions checked (mode={mode_label})",
        fields,
        "; ".join(failures),
    )


def check_cleanup_etcd_local_storage(host) -> dict[str, Any]:
    """Verify etcd local storage cleanup postconditions.

    Supports two modes driven by ``delete_sinks_volume`` in test_config.yml:
    - **Wipe mode** (true): etcd volume groups, LVs, and mounts must be removed
      from every control-plane node declared in storage_config.yml.
    - **Preserve mode** (false, default): etcd volume groups and mounts are
      expected to remain intact.
    """
    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    wipe_mode = load_test_config().get("delete_sinks_volume", False)
    mode_label = "wipe" if wipe_mode else "preserve"
    fields.append(("Cleanup mode (delete_sinks_volume)", mode_label))

    input_path = resolve_target_input_project_path(host)
    storage_config = {}
    try:
        storage_config = _read_yaml(host, os.path.join(input_path, "storage_config.yml"))
    except Exception:  # pylint: disable=broad-except
        pass

    etcd_local_entries = [
        e for e in storage_config.get("local_storage", [])
        if isinstance(e, dict) and e.get("purpose") == "etcd"
    ]
    if not etcd_local_entries:
        return _result(
            True,
            "Etcd local storage cleanup skipped (no purpose: etcd entries configured)",
            [("Local storage", "none configured")],
            "",
        )

    vg_name = etcd_local_entries[0].get("volume_group", "omnia-etcd-vg")

    # Collect all control-plane nodes from node_overrides
    cp_nodes: list[str] = []
    for entry in etcd_local_entries:
        for override in entry.get("node_overrides", []):
            node_target = override.get("node")
            if node_target and node_target not in cp_nodes:
                cp_nodes.append(node_target)

    if not cp_nodes:
        return _result(
            True,
            "Etcd local storage cleanup skipped (no node_overrides for etcd entries)",
            [("Control-plane nodes", "none configured")],
            "",
        )

    fields.append(("Control-plane nodes", ", ".join(cp_nodes)))
    fields.append(("Volume group", vg_name))

    for node_target in cp_nodes:
        # Check if volume group exists
        vg_probe = host.run(
            f"ssh -o StrictHostKeyChecking=no root@{node_target} "
            f"'vgs {vg_name}' 2>&1"
        )
        vg_exists = vg_probe.rc == 0
        vg_absent = vg_probe.rc != 0 and (
            "not found" in vg_probe.stdout.lower()
            or "not found" in vg_probe.stderr.lower()
        )

        # Check fstab entries
        fstab_probe = host.run(
            f"ssh -o StrictHostKeyChecking=no root@{node_target} "
            f"'grep /dev/{vg_name}/ /etc/fstab' 2>&1"
        )
        fstab_has_entries = fstab_probe.rc == 0 and fstab_probe.stdout.strip()

        # Check active mounts (LVM uses -- for hyphens in device-mapper names)
        vg_dm_name = vg_name.replace("-", "--")
        mount_probe = host.run(
            f"ssh -o StrictHostKeyChecking=no root@{node_target} "
            f"'mount | grep /dev/mapper/{vg_dm_name}' 2>&1"
        )
        has_mounts = mount_probe.rc == 0 and mount_probe.stdout.strip()

        if not wipe_mode:
            # ── Preserve mode: VG and mounts should still exist ─────────
            if vg_exists:
                fields.append((f"VG {vg_name} on {node_target}", "preserved (expected)"))
            else:
                fields.append((f"VG {vg_name} on {node_target}",
                               "MISSING (unexpected in preserve mode)"))
                failures.append(
                    f"Volume group {vg_name} missing on {node_target} in preserve mode"
                )
        else:
            # ── Wipe mode: VG, fstab, and mounts must be removed ────────
            if vg_exists:
                fields.append((f"VG {vg_name} on {node_target}", "STILL EXISTS"))
                failures.append(
                    f"Volume group {vg_name} still exists on {node_target}"
                )
            elif vg_absent:
                fields.append((f"VG {vg_name} on {node_target}", "removed"))
            else:
                fields.append((f"VG {vg_name} on {node_target}",
                               f"ERROR (rc={vg_probe.rc})"))

            if fstab_has_entries:
                fields.append((f"fstab entries for {vg_name} on {node_target}",
                               "STILL EXISTS"))
                failures.append(
                    f"fstab still has {vg_name} entries on {node_target}"
                )
            else:
                fields.append((f"fstab entries for {vg_name} on {node_target}", "removed"))

            if has_mounts:
                fields.append((f"Active mounts for {vg_name} on {node_target}",
                               "STILL MOUNTED"))
                failures.append(
                    f"Active mounts for {vg_name} still exist on {node_target}"
                )
            else:
                fields.append((f"Active mounts for {vg_name} on {node_target}", "unmounted"))

    return _result(
        not failures,
        f"Etcd local storage cleanup postconditions checked (mode={mode_label})",
        fields,
        "; ".join(failures),
    )
