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

"""Resolve the Kubernetes API hosts the cleanup flow can reach.

A cluster has either a floating kube-vip address (all control-plane nodes in one
admin subnet) or a node-local HAProxy endpoint on every node (control-plane nodes
in several admin subnets). Cleanup must not depend on the floating address alone:
the control-plane nodes are always candidates, and the caller probes them in order.

The mode comes from the cluster as it was built (the persisted markers) when they
are conclusive, otherwise from the PXE mapping and ``network_spec.yml`` with the
rule used at provisioning: only the control-plane subnets decide.

The module has no Ansible imports so that it can be unit tested directly.
"""

from __future__ import annotations

import csv
import glob
import io
import ipaddress
import os
from collections.abc import Collection, Mapping
from typing import Any

import yaml

from . import existing_cluster_guard as guard

MODE_VIP = "vip"
MODE_HAPROXY = "haproxy"
MODE_UNKNOWN = "unknown"

SOURCE_MARKERS = "markers"
SOURCE_INPUTS = "inputs"
SOURCE_NONE = "none"

KIND_VIP = "vip"
KIND_CONTROL_PLANE = "control_plane"

DEFAULT_CONTROL_PLANE_PREFIXES = ("service_kube_control_plane",)
PRIMARY_GROUP_MARKER = "_first_"


def read_mapping_rows(mapping_path: str) -> list[dict[str, str]]:
    """Return the PXE mapping rows, skipping blank and comment lines."""
    try:
        with open(mapping_path, "r", encoding="utf-8") as mapping_file:
            lines = [
                line
                for line in mapping_file.read().splitlines()
                if line.strip() and not line.lstrip().startswith("#")
            ]
    except (OSError, UnicodeError):
        return []
    if not lines:
        return []
    reader = csv.DictReader(io.StringIO("\n".join(lines)))
    return [
        {str(key).strip(): (value or "").strip() for key, value in row.items() if key}
        for row in reader
    ]


def read_admin_networks(network_spec_path: str) -> list[ipaddress.IPv4Network]:
    """Return the declared admin subnets: the primary one and every additional one."""
    try:
        with open(network_spec_path, "r", encoding="utf-8") as spec_file:
            data = yaml.safe_load(spec_file)
    except (OSError, UnicodeError, yaml.YAMLError):
        return []
    networks: list[ipaddress.IPv4Network] = []
    items = data.get("Networks") if isinstance(data, dict) else None
    for item in items if isinstance(items, list) else []:
        admin = item.get("admin_network") if isinstance(item, dict) else None
        if not isinstance(admin, dict):
            continue
        entries = [admin]
        additional = admin.get("additional_subnets")
        entries.extend(additional if isinstance(additional, list) else [])
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            try:
                network = ipaddress.ip_network(
                    f"{entry.get('subnet', '')}/{entry.get('netmask_bits', '')}",
                    strict=False,
                )
            except (TypeError, ValueError):
                continue
            if isinstance(network, ipaddress.IPv4Network) and network not in networks:
                networks.append(network)
    return networks


def control_plane_addresses(
    rows: Collection[Mapping[str, str]], prefixes: Collection[str]
) -> list[tuple[str, str]]:
    """Return ``(group, ADMIN_IP)`` of the control-plane nodes, primary group first.

    Order inside each class follows the mapping. A repeated address is kept once.
    """
    seen: set[str] = set()
    primary: list[tuple[str, str]] = []
    others: list[tuple[str, str]] = []
    for row in rows:
        group = row.get("FUNCTIONAL_GROUP_NAME", "")
        if not group.startswith(tuple(prefixes)):
            continue
        address = row.get("ADMIN_IP", "")
        try:
            ipaddress.IPv4Address(address)
        except ValueError:
            continue
        if address in seen:
            continue
        seen.add(address)
        (primary if PRIMARY_GROUP_MARKER in group else others).append((group, address))
    return primary + others


def mode_from_inputs(
    addresses: Collection[str], networks: Collection[ipaddress.IPv4Network]
) -> str:
    """Return the mode derived from the control-plane subnets only.

    One control-plane subnet is ``vip``; several is ``haproxy``. A control-plane
    address that matches no declared subnet, or several, makes the result unknown.
    """
    subnets: set[ipaddress.IPv4Network] = set()
    for address in addresses:
        matches = [
            network for network in networks if ipaddress.IPv4Address(address) in network
        ]
        if len(matches) != 1:
            return MODE_UNKNOWN
        subnets.add(matches[0])
    if not subnets:
        return MODE_UNKNOWN
    return MODE_HAPROXY if len(subnets) > 1 else MODE_VIP


def mode_from_markers(state_dir: str) -> tuple[str, bool]:
    """Return ``(mode, markers_found)`` from the persisted cluster markers.

    Conflicting markers give an unknown mode. A marker without a recorded mode is
    a legacy flat cluster, as everywhere else.
    """
    if not state_dir:
        return MODE_UNKNOWN, False
    paths = sorted(glob.glob(os.path.join(state_dir, f"{guard.MARKER_NAME}_*")))
    modes: set[str] = set()
    for path in paths:
        try:
            with open(path, "r", encoding="utf-8") as marker_file:
                _, mode = guard.parse_marker(marker_file.read())
        except (OSError, UnicodeError):
            continue
        modes.add(MODE_HAPROXY if mode == guard.MODE_BGP else MODE_VIP)
    if len(modes) == 1:
        return next(iter(modes)), True
    return MODE_UNKNOWN, bool(paths)


def _valid_vip(value: str) -> str:
    """Return the address when it is a valid IPv4 address, else an empty string."""
    try:
        ipaddress.IPv4Address(str(value or "").strip())
    except ValueError:
        return ""
    return str(value).strip()


def _select_mode(
    input_mode: str, marker_mode: str
) -> tuple[str, str, list[str]]:
    """Pick the mode and its source: the cluster as built wins over the current inputs."""
    warnings: list[str] = []
    if marker_mode != MODE_UNKNOWN:
        if input_mode not in (MODE_UNKNOWN, marker_mode):
            warnings.append(
                f"The cluster markers record the {marker_mode} mode but the current "
                f"inputs derive the {input_mode} mode; the cluster as built "
                f"({marker_mode}) is used for cleanup."
            )
        return marker_mode, SOURCE_MARKERS, warnings
    if input_mode != MODE_UNKNOWN:
        return input_mode, SOURCE_INPUTS, warnings
    return MODE_UNKNOWN, SOURCE_NONE, warnings


def _order_candidates(
    mode: str, addresses: Collection[str], vip: str
) -> list[dict[str, str]]:
    """Order the hosts: the floating address first only in ``vip`` mode, last when unknown."""
    nodes = [{"host": address, "kind": KIND_CONTROL_PLANE} for address in addresses]
    vip_entry = [{"host": vip, "kind": KIND_VIP}] if vip else []
    if mode == MODE_VIP:
        return vip_entry + nodes
    if mode == MODE_HAPROXY:
        return nodes
    return nodes + vip_entry


def resolve_candidates(
    *,
    mapping_path: str,
    network_spec_path: str,
    state_dir: str = "",
    configured_vip: str = "",
    prefixes: Collection[str] = DEFAULT_CONTROL_PLANE_PREFIXES,
) -> dict[str, Any]:
    """Return the mode and the ordered API host candidates for cleanup.

    The result has ``mode``, ``mode_source``, ``markers_found``, ``candidates``
    (a list of ``{"host", "kind"}``) and ``warnings``. The control-plane nodes are
    always candidates, and the floating address is the first one only in ``vip``
    mode, so a wrong or missing mode never leaves it as the only choice.
    """
    control_planes = control_plane_addresses(read_mapping_rows(mapping_path), prefixes)
    addresses = [address for _, address in control_planes]
    input_mode = mode_from_inputs(addresses, read_admin_networks(network_spec_path))
    marker_mode, markers_found = mode_from_markers(state_dir)
    mode, source, warnings = _select_mode(input_mode, marker_mode)
    return {
        "mode": mode,
        "mode_source": source,
        "markers_found": markers_found,
        "candidates": _order_candidates(mode, addresses, _valid_vip(configured_vip)),
        "warnings": warnings,
    }
