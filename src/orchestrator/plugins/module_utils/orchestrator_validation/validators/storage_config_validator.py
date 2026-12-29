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
"""L2 validation for the Orchestrator storage configuration."""

from __future__ import annotations

import csv
import ipaddress
import json
import os
import re
import socket
from collections import defaultdict
from logging import Logger
from typing import Any

import yaml

from ..messages import orchestrator_messages as msg
from .local_disk_map import is_disabled, override_covers, parse_node_range
from .network_spec_validator import record_error
from .pxe_mapping_validator import (
    BASE_HEADERS,
    CANONICAL_HEADERS,
    LEGACY_HEADERS,
    read_mapping,
    resolve_mapping_path,
)

try:
    from ...hybrid_group_resolver import (
        is_complete_image_override,
        is_flexible_group,
        is_valid_flexible_group_name,
        load_build_status_images,
        match_image_entry,
        resolve_build_status_path,
    )
except ImportError:
    try:
        from hybrid_group_resolver import (
            is_complete_image_override,
            is_flexible_group,
            is_valid_flexible_group_name,
            load_build_status_images,
            match_image_entry,
            resolve_build_status_path,
        )
    except ImportError:
        from ansible.module_utils.hybrid_group_resolver import (
            is_complete_image_override,
            is_flexible_group,
            is_valid_flexible_group_name,
            load_build_status_images,
            match_image_entry,
            resolve_build_status_path,
        )

BUILTIN_FUNCTIONAL_GROUPS = {
    "service_kube_control_plane_first_x86_64",
    "service_kube_control_plane_x86_64",
    "service_kube_node_x86_64",
    "login_node_x86_64",
    "login_node_aarch64",
    "login_compiler_node_x86_64",
    "login_compiler_node_aarch64",
    "slurm_control_node_x86_64",
    "slurm_node_x86_64",
    "slurm_node_aarch64",
    "os_x86_64",
    "os_aarch64",
}
SIZE_MULTIPLIERS = {
    "B": 1,
    "K": 1024,
    "M": 1024**2,
    "G": 1024**3,
    "T": 1024**4,
}
ETCD_GROUP_PREFIX = "service_kube_control_plane"
KAFKA_GROUP_PREFIX = "service_kube_node"


def _catalog_functional_groups(
    orchestrator_data: dict[str, Any],
) -> set[str]:
    """Load active catalog functional groups when a catalog is available."""
    configured_path = orchestrator_data.get("catalog_file_path", "")
    environment_path = os.getenv("CATALOG_FILE_PATH", "")
    omnia_data_path = os.getenv("OMNIA_DATA_PATH", "") or "/opt/omnia"
    path = os.path.realpath(
        configured_path
        or environment_path
        or os.path.join(omnia_data_path, "catalog", "catalog_rhel.json")
    )
    if not os.path.isfile(path):
        return set()
    try:
        with open(path, "r", encoding="utf-8") as catalog_file:
            data = json.load(catalog_file)
    except (OSError, UnicodeError, json.JSONDecodeError):
        return set()

    catalog = data.get("catalog", {}) if isinstance(data, dict) else {}
    layers = catalog.get("functionallayer", []) if isinstance(catalog, dict) else []
    return {
        layer["name"].strip()
        for layer in layers
        if isinstance(layer, dict)
        and isinstance(layer.get("name"), str)
        and layer["name"].strip()
    }


def _mapping_rows(
    orchestrator_data: dict[str, Any], input_project_dir: str
) -> list[dict[str, str]] | None:
    """Return PXE mapping rows keyed by canonical header when the CSV is valid."""
    path = resolve_mapping_path(orchestrator_data, input_project_dir)
    if not os.path.isfile(path):
        return None
    try:
        raw_header, header, rows = read_mapping(path)
    except (csv.Error, OSError, UnicodeError):
        return None
    # Handle 9-column base CSV (no IB columns) and legacy 11-column IB_IP header
    if raw_header == list(BASE_HEADERS):
        header = list(BASE_HEADERS)
    elif raw_header == list(LEGACY_HEADERS):
        header = list(CANONICAL_HEADERS)
        rows = [(n, vals + [""]) for n, vals in rows]
    elif raw_header != list(CANONICAL_HEADERS):
        return None
    if any(len(row) != len(header) for _, row in rows):
        return None
    return [dict(zip(header, row)) for _, row in rows]


def _mapping_targets(mapped_rows: list[dict[str, str]]) -> tuple[set[str], set[str]]:
    """Return mapping functional groups and logical groups."""
    return (
        {
            row.get("FUNCTIONAL_GROUP_NAME", "")
            for row in mapped_rows
            if row.get("FUNCTIONAL_GROUP_NAME", "")
        },
        {row.get("GROUP_NAME", "") for row in mapped_rows if row.get("GROUP_NAME", "")},
    )


def _entry_name(section: str, index: int, entry: dict[str, Any]) -> str:
    """Return a stable storage-entry label for validation messages."""
    return str(entry.get("name") or entry.get("filename") or f"{section}[{index}]")


def _prefix_matches(prefix: str, functional_group: str) -> bool:
    """Apply the prefix semantics used by the current mount runtime."""
    return functional_group.startswith(prefix)


def _expand_prefixes(
    prefixes: list[str], known_functional_groups: set[str]
) -> set[str]:
    """Expand target prefixes to known functional-group names."""
    return {
        functional_group
        for prefix in prefixes
        for functional_group in known_functional_groups
        if _prefix_matches(prefix, functional_group)
    }


def _effective_storage_data(
    storage_data: dict[str, Any], omnia_data: dict[str, Any]
) -> dict[str, Any]:
    """Mirror runtime selection of the stock VAST mount for semantic checks.

    The complete storage document is still schema-validated.  Only the L2
    target and collision checks omit the managed ``vast_storage`` entry when
    the first Slurm cluster does not select it, matching ``mount_config``.
    """
    slurm_clusters = omnia_data.get("slurm_cluster", [])
    active_cluster = (
        slurm_clusters[0]
        if isinstance(slurm_clusters, list)
        and slurm_clusters
        and isinstance(slurm_clusters[0], dict)
        else {}
    )
    configured_vast_name = active_cluster.get("vast_storage_name", "")
    if not isinstance(configured_vast_name, str):
        configured_vast_name = ""
    configured_vast_name = configured_vast_name.strip()

    effective_data = dict(storage_data)
    mounts = storage_data.get("mounts", [])
    if isinstance(mounts, list):
        effective_data["mounts"] = [
            entry
            for entry in mounts
            if not (
                isinstance(entry, dict)
                and entry.get("name") == "vast_storage"
                and configured_vast_name != "vast_storage"
            )
        ]
    return effective_data


def _validate_targets(
    storage_data: dict[str, Any],
    known_functional_groups: set[str],
    mapped_groups: set[str] | None,
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate functional-group prefixes and PXE logical-group names."""
    for section in ("mounts", "powervault_config", "swap"):
        entries = storage_data.get(section, [])
        if not isinstance(entries, list):
            continue
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue
            name = _entry_name(section, index, entry)
            for prefix in entry.get("functional_group_prefix", []):
                if not _expand_prefixes([prefix], known_functional_groups):
                    record_error(
                        errors,
                        logger,
                        msg.storage_unknown_prefix_msg(section, name, prefix),
                    )
            if mapped_groups is None:
                continue
            for group in entry.get("groups", []):
                if group not in mapped_groups:
                    record_error(
                        errors,
                        logger,
                        msg.storage_unknown_group_msg(
                            section, name, group, sorted(mapped_groups)
                        ),
                    )


def _validate_duplicate_mount_points(
    storage_data: dict[str, Any],
    known_functional_groups: set[str],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Reject duplicate mount destinations for the same target."""
    target_mounts: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for section in ("mounts", "powervault_config"):
        entries = storage_data.get(section, [])
        if not isinstance(entries, list):
            continue
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue
            name = _entry_name(section, index, entry)
            destinations = [entry.get("mount_point", "")]
            destinations.extend(entry.get("node_mount_point", []))
            destinations = [str(path) for path in destinations if path]
            targets = _expand_prefixes(
                entry.get("functional_group_prefix", []),
                known_functional_groups,
            )
            targets.update(entry.get("groups", []))
            for target in targets:
                for destination in destinations:
                    target_mounts[target].append((destination, name, section))

    for target, entries in sorted(target_mounts.items()):
        by_destination: dict[str, list[str]] = defaultdict(list)
        for destination, name, section in entries:
            by_destination[destination].append(f"{name}({section})")
        for destination, names in sorted(by_destination.items()):
            if len(names) > 1:
                record_error(
                    errors,
                    logger,
                    msg.storage_duplicate_mount_point_msg(target, destination, names),
                )


def _size_to_bytes(value: str | int) -> int:
    """Convert a schema-validated swap size to bytes."""
    if isinstance(value, int):
        return value
    if value == "auto":
        return 0
    suffix = value[-1]
    if suffix in SIZE_MULTIPLIERS:
        return int(value[:-1]) * SIZE_MULTIPLIERS[suffix]
    return int(value)


def _validate_swap(
    storage_data: dict[str, Any],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate swap target overlap and configured size limits."""
    seen_prefixes: dict[str, str] = {}
    entries = storage_data.get("swap", [])
    if not isinstance(entries, list):
        return
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        name = _entry_name("swap", index, entry)
        for prefix in entry.get("functional_group_prefix", []):
            previous_name = seen_prefixes.get(prefix)
            if previous_name is not None:
                record_error(
                    errors,
                    logger,
                    msg.storage_swap_overlap_msg(prefix, name, previous_name),
                )
            else:
                seen_prefixes[prefix] = name

        size = entry.get("size")
        maxsize = entry.get("maxsize")
        if maxsize is None or size in (None, "auto"):
            continue
        if _size_to_bytes(maxsize) < _size_to_bytes(size):
            record_error(
                errors,
                logger,
                msg.storage_swap_size_msg(name, str(size), str(maxsize)),
            )


def _local_host_names() -> tuple[str, ...]:
    """Return the names this OIM answers to (looked up once per validation)."""
    return ("localhost", socket.gethostname(), socket.getfqdn())


def _is_oim_address(host: str, local_names: tuple[str, ...]) -> bool:
    """Return True when host names this OIM (hostname, loopback or a local IP)."""
    if host in local_names:
        return True
    try:
        family = socket.AF_INET6 if ipaddress.ip_address(host).version == 6 else socket.AF_INET
    except ValueError:
        return False
    try:
        with socket.socket(family, socket.SOCK_DGRAM) as probe:
            probe.bind((host, 0))
    except OSError:
        return False
    return True


def _validate_mount_sources(
    storage_data: dict[str, Any],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Check mount sources that the OIM can verify.

    Only two kinds of source are checked: an NFS export served by this OIM
    (``<oim address>:/path``) and an absolute path under a mount that the OIM
    itself mounts (``mount_on_oim``).  Devices, UUID=/LABEL= selectors, CIFS
    shares, remote NFS servers and node-local paths cannot be verified from
    the OIM and are skipped, and so are IPv6 NFS servers (``[fd00::1]:/export``).

    The precheck runs before the OIM mounts its ``mount_on_oim`` filesystems, so
    a path under a mount point is checked only when that mount point is already
    mounted; otherwise the OIM holds an empty local directory there and the path
    cannot exist yet.
    """
    entries = storage_data.get("mounts", [])
    if not isinstance(entries, list):
        return
    oim_roots = [
        str(entry["mount_point"]).rstrip("/")
        for entry in entries
        if isinstance(entry, dict)
        and entry.get("mount_on_oim")
        and str(entry.get("mount_point", "")).startswith("/")
    ]
    local_names: tuple[str, ...] | None = None
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        name = _entry_name("mounts", index, entry)
        source = entry.get("source", "")
        if not isinstance(source, str):
            continue
        nfs = re.fullmatch(r"([A-Za-z0-9_.-]+):(/\S*)", source)
        if nfs:
            server, path = nfs.groups()
            if local_names is None:
                local_names = _local_host_names()
            if _is_oim_address(server, local_names) and not os.path.exists(path):
                record_error(
                    errors,
                    logger,
                    msg.storage_nfs_source_not_exist_msg(name, source, server),
                )
        elif source.startswith("/") and not source.startswith(("//", "/dev/")):
            if any(
                root and (source == root or source.startswith(root + "/")) and os.path.ismount(root)
                for root in oim_roots
            ):
                if not os.path.exists(source):
                    record_error(
                        errors,
                        logger,
                        msg.storage_bind_source_not_exist_msg(name, source),
                    )


def _is_valid_hybrid_flexible_group(
    group: str,
    orchestrator_data: dict[str, Any],
    input_project_dir: str,
) -> bool:
    """Check if a non-catalog flexible group satisfies hybrid requirements."""
    if not is_valid_flexible_group_name(group):
        return False

    fg_config_path = os.path.join(input_project_dir, "functional_group_config.yml")
    if not os.path.isfile(fg_config_path):
        return False
    try:
        with open(fg_config_path, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
            if not isinstance(cfg, dict):
                return False
            groups = cfg.get("groups")
            if not isinstance(groups, dict) or group not in groups:
                return False
            scope = groups.get(group)
            if is_complete_image_override(scope if isinstance(scope, dict) else {}):
                return True
    except (OSError, UnicodeError, yaml.YAMLError):
        return False

    bs_path = resolve_build_status_path(orchestrator_data, input_project_dir)
    bs_images = load_build_status_images(bs_path)
    return match_image_entry(group, bs_images) is not None


def _check_local_storage_targets(
    entry_name: str,
    purpose: str,
    prefixes: list[str],
    known_functional_groups: set[str],
    errors: list[str],
    logger: Logger | None,
) -> set[str]:
    """Check local_storage prefixes against the purpose's group scope."""
    for prefix in prefixes:
        if not _expand_prefixes([prefix], known_functional_groups):
            record_error(
                errors,
                logger,
                msg.storage_unknown_prefix_msg("local_storage", entry_name, prefix),
            )
    targets = _expand_prefixes(prefixes, known_functional_groups)
    required_prefix = ETCD_GROUP_PREFIX if purpose == "etcd" else KAFKA_GROUP_PREFIX
    for group in sorted(targets):
        if not group.startswith(required_prefix):
            record_error(
                errors,
                logger,
                msg.local_storage_target_msg(entry_name, purpose, group),
            )
    return targets


def _check_local_storage_disks(
    entry_name: str,
    purpose: str,
    overrides: list[Any],
    disk_owners: dict[tuple[str, str], tuple[str, str]],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Reject one declared disk used for both etcd and kafka on a node."""
    for override in overrides:
        if not isinstance(override, dict) or is_disabled(override):
            continue
        disk = (str(override.get("node", "")), str(override.get("disk_id", "")))
        owner_purpose, owner_name = disk_owners.setdefault(disk, (purpose, entry_name))
        if owner_purpose != purpose:
            record_error(
                errors,
                logger,
                msg.local_storage_shared_disk_msg(disk[0], disk[1], [owner_name, entry_name]),
            )


def _validate_etcd_extra_mounts(
    name: str,
    entry: dict[str, Any],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate extra_mounts definitions on an etcd local_storage entry."""
    extra_mounts = entry.get("extra_mounts", [])
    if not isinstance(extra_mounts, list) or not extra_mounts:
        return
    pct_sum = 0
    pct_count = 0
    seen_points = {str(entry.get("mount_point", "/var/lib/etcd")).rstrip("/")}
    seen_names: set[str] = set()
    total_valid_mounts = 0

    for em in extra_mounts:
        if not isinstance(em, dict):
            continue
        total_valid_mounts += 1
        em_name = em.get("name")
        if em_name:
            if em_name in seen_names:
                record_error(
                    errors,
                    logger,
                    f"Duplicate name '{em_name}' in extra_mounts of entry '{name}'.",
                )
            seen_names.add(str(em_name))

        em_point = str(em.get("mount_point", "")).rstrip("/")
        if em_point in seen_points:
            record_error(
                errors,
                logger,
                f"Duplicate mount_point '{em_point}' in local_storage entry '{name}'.",
            )
        seen_points.add(em_point)
        pct = em.get("percentage")
        if pct is not None:
            pct_count += 1
            if not isinstance(pct, int) or pct < 1 or pct > 99:
                record_error(
                    errors,
                    logger,
                    f"Invalid percentage '{pct}' for extra_mount in entry '{name}'. "
                    "Must be 1-99.",
                )
            else:
                pct_sum += pct

    if 0 < pct_count < total_valid_mounts:
        record_error(
            errors,
            logger,
            f"In local_storage entry '{name}', either all extra_mounts must specify a "
            "percentage, or all must omit it for an equal split.",
        )
    elif pct_count == total_valid_mounts and pct_sum >= 100:
        record_error(
            errors,
            logger,
            f"Sum of extra_mounts percentages ({pct_sum}%) in entry '{name}' "
            "must be less than 100% to leave space for etcd.",
        )


def _validate_local_storage(
    storage_data: dict[str, Any],
    known_functional_groups: set[str],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate local_storage semantic rules that span entries."""
    entries = storage_data.get("local_storage", [])
    if not isinstance(entries, list):
        return
    purpose_groups: dict[tuple[str, str], str] = {}
    disk_owners: dict[tuple[str, str], tuple[str, str]] = {}
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        name = _entry_name("local_storage", index, entry)
        purpose = entry.get("purpose", "")
        if purpose == "etcd":
            if "nofail" in str(entry.get("mount_options", "")).split(","):
                record_error(errors, logger, msg.local_storage_etcd_nofail_msg(name))
            _validate_etcd_extra_mounts(name, entry, errors, logger)
        targets = _check_local_storage_targets(
            name,
            purpose,
            entry.get("functional_group_prefix", []),
            known_functional_groups,
            errors,
            logger,
        )
        for group in sorted(targets):
            owner = purpose_groups.setdefault((purpose, group), name)
            if owner != name:
                record_error(
                    errors,
                    logger,
                    msg.local_storage_duplicate_purpose_msg(purpose, group, [owner, name]),
                )
        _check_local_storage_disks(
            name, purpose, entry.get("node_overrides", []), disk_owners, errors, logger
        )
        _check_local_storage_disabled(
            name, purpose, entry.get("node_overrides", []), errors, logger
        )


def _check_local_storage_disabled(
    entry_name: str,
    purpose: str,
    overrides: list[Any],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Check enabled: false overrides and IP ranges in node_overrides."""
    for override in overrides:
        if not isinstance(override, dict):
            continue
        node = str(override.get("node", ""))
        if is_disabled(override):
            if purpose == "etcd":
                record_error(errors, logger, msg.local_storage_disabled_etcd_msg(entry_name, node))
            if override.get("slot") is not None or override.get("target_id") is not None:
                record_error(
                    errors,
                    logger,
                    msg.local_storage_disabled_hardware_msg(entry_name, node),
                )
        elif override.get("target_id") is not None and override.get("slot") is None:
            record_error(
                errors,
                logger,
                f"storage_config.yml: in local_storage entry '{entry_name}', node '{node}' specifies "
                "target_id without slot; target_id requires slot to identify the controller.",
            )
        try:
            bounds = parse_node_range(node)
        except ValueError as exc:
            record_error(errors, logger, msg.local_storage_bad_range_msg(entry_name, node, str(exc)))
            continue
        if bounds is not None and not is_disabled(override):
            record_error(errors, logger, msg.local_storage_range_not_disabled_msg(entry_name, node))


def _validate_local_storage_nodes(
    storage_data: dict[str, Any],
    known_functional_groups: set[str],
    mapped_rows: list[dict[str, str]],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Check local_storage overrides and duplicate purposes against mapped nodes."""
    labelled = [
        (_entry_name("local_storage", index, entry), entry)
        for index, entry in enumerate(storage_data.get("local_storage", []))
        if isinstance(entry, dict)
    ]
    node_groups = {
        row.get("ADMIN_IP", ""): row.get("FUNCTIONAL_GROUP_NAME", "") for row in mapped_rows
    }
    targets = {
        name: _expand_prefixes(entry.get("functional_group_prefix", []), known_functional_groups)
        for name, entry in labelled
    }
    for name, entry in labelled:
        overrides = [item for item in entry.get("node_overrides", []) if isinstance(item, dict)]
        prefixes = entry.get("functional_group_prefix", [])
        group_nodes = sorted(node for node, group in node_groups.items() if group in targets[name])
        for override in overrides:
            node = str(override.get("node", ""))
            try:
                bounds = parse_node_range(node)
            except ValueError:
                continue  # reported by _check_local_storage_disabled
            if bounds is not None:
                if not any(override_covers(override, member) for member in group_nodes):
                    record_error(
                        errors, logger, msg.local_storage_range_no_match_msg(name, node, prefixes)
                    )
            elif node_groups.get(node) not in targets[name]:
                record_error(
                    errors,
                    logger,
                    msg.local_storage_override_group_msg(name, node, prefixes),
                )
        for member in group_nodes:
            covering = [
                str(item.get("node", "")) for item in overrides if override_covers(item, member)
            ]
            if len(covering) > 1:
                record_error(
                    errors,
                    logger,
                    msg.local_storage_override_conflict_msg(name, member, covering),
                )
    for node, group in sorted(node_groups.items()):
        by_purpose: dict[str, list[str]] = defaultdict(list)
        for name, entry in labelled:
            if group in targets[name]:
                by_purpose[entry.get("purpose", "")].append(name)
        for purpose, names in sorted(by_purpose.items()):
            if len(names) > 1:
                record_error(
                    errors,
                    logger,
                    msg.local_storage_node_duplicate_msg(node, names, purpose),
                )


def validate(
    storage_data: Any,
    orchestrator_data: dict[str, Any],
    omnia_data: dict[str, Any],
    input_project_dir: str,
    logger: Logger | None = None,
) -> list[str]:
    """Run semantic validation for the storage configuration."""
    errors: list[str] = []
    if not isinstance(storage_data, dict):
        return errors

    mapped_rows = _mapping_rows(orchestrator_data, input_project_dir)
    mapped_functional_groups: set[str] = set()
    mapped_groups: set[str] | None = None
    if mapped_rows is not None:
        mapped_functional_groups, mapped_groups = _mapping_targets(mapped_rows)

    catalog_fgs = _catalog_functional_groups(orchestrator_data)
    known_functional_groups = set(BUILTIN_FUNCTIONAL_GROUPS)
    known_functional_groups.update(catalog_fgs)

    for fg in mapped_functional_groups:
        if not is_flexible_group(fg):
            known_functional_groups.add(fg)
        elif fg in catalog_fgs:
            known_functional_groups.add(fg)
        elif _is_valid_hybrid_flexible_group(fg, orchestrator_data, input_project_dir):
            known_functional_groups.add(fg)

    effective_storage_data = _effective_storage_data(
        storage_data,
        omnia_data if isinstance(omnia_data, dict) else {},
    )

    _validate_targets(
        effective_storage_data,
        known_functional_groups,
        mapped_groups,
        errors,
        logger,
    )
    _validate_duplicate_mount_points(
        effective_storage_data, known_functional_groups, errors, logger
    )
    _validate_mount_sources(effective_storage_data, errors, logger)
    _validate_swap(effective_storage_data, errors, logger)
    _validate_local_storage(effective_storage_data, known_functional_groups, errors, logger)
    if mapped_rows is not None:
        _validate_local_storage_nodes(
            effective_storage_data, known_functional_groups, mapped_rows, errors, logger
        )
    return errors
