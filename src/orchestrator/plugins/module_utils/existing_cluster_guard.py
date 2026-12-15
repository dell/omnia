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

"""Decide whether an existing Kubernetes cluster matches the derived mode.

Every Kubernetes node records the mode it was initialized with in the marker
file ``<mount>/cluster_state/cluster_initialized_<node_ip>`` (``layout`` and
``advertisement_mode``). A marker written before the mode was recorded is
empty and is read as the legacy flat cluster. Converting an existing cluster
between flat and multi-subnet modes is unsupported, so a mismatch must stop
the run before anything is changed.
"""

import os
from collections.abc import Collection, Mapping

MARKER_NAME = "cluster_initialized"
MARKER_STATE_DIR = "cluster_state"
MARKER_DIRECTORY = "kubernetes"
JOINED_STATE_FILE = "kubelet.conf"
LEGACY_LAYOUT = "ipv4"
LEGACY_MODE = "l2"
MODE_L2 = "l2"
MODE_BGP = "bgp"
KNOWN_MODES = (MODE_L2, MODE_BGP)
KNOWN_LAYOUTS = ("ipv4", "hostname")

CONVERSION_UNSUPPORTED_MSG = (
    "Converting an existing Kubernetes cluster between flat and multi-subnet "
    "modes is unsupported. Deploy a new cluster with all subnets in the PXE "
    "mapping, or keep the inventory in the mode the cluster was created with."
)


def derive_advertisement_mode(api_endpoint_mode: str) -> str:
    """Map the API endpoint mode (vip or haproxy) to the advertisement mode."""
    return MODE_BGP if api_endpoint_mode == "haproxy" else MODE_L2


def parse_marker(content: str) -> tuple[str, str]:
    """Return ``(layout, advertisement_mode)`` recorded in a marker file.

    An empty marker, or one without a recognised value, is a legacy flat
    cluster: IPv4 node names and layer-2 advertisement.
    """
    values: dict[str, str] = {}
    for line in str(content or "").splitlines():
        key, separator, value = line.partition(":")
        if separator:
            values[key.strip()] = value.strip().lower()
    layout = values.get("layout", "")
    mode = values.get("advertisement_mode", "")
    return (
        layout if layout in KNOWN_LAYOUTS else LEGACY_LAYOUT,
        mode if mode in KNOWN_MODES else LEGACY_MODE,
    )


def marker_path(mount_path: str, node_ip: str) -> str:
    """Return where the OIM sees one node's persisted marker file."""
    # Current location: <mount_path>/cluster_state/cluster_initialized_<node_ip>
    return os.path.join(mount_path, MARKER_STATE_DIR, f"{MARKER_NAME}_{node_ip}")


def find_conflicts(
    markers: Mapping[str, str | None],
    derived_layout: str,
    derived_mode: str,
    joined: Collection[str] = (),
) -> list[str]:
    """Return one message per node whose recorded state differs or is unknown.

    ``markers`` maps a node IP to its marker content, or to ``None`` when the
    node has no marker. A node with neither a marker nor cluster state is new
    and never conflicts, so a new deployment, or a new node in a matching
    cluster, is not blocked. A node in ``joined`` already holds cluster state
    but has no marker, so its mode cannot be determined and the result is
    inconclusive.
    """
    conflicts = []
    for node_ip in sorted(markers):
        content = markers[node_ip]
        if content is None:
            if node_ip in joined:
                conflicts.append(
                    f"{node_ip}: already joined the cluster but has no marker, "
                    "so its mode cannot be determined"
                )
            continue
        layout, mode = parse_marker(content)
        problems = []
        if mode != derived_mode:
            problems.append(f"advertisement mode is '{mode}' but '{derived_mode}' is derived")
        if layout != derived_layout:
            problems.append(f"node-name layout is '{layout}' but '{derived_layout}' is derived")
        if problems:
            conflicts.append(f"{node_ip}: " + "; ".join(problems))
    return conflicts


def joined_state_path(mount_path: str, node_ip: str) -> str:
    """Return the persisted kubelet kubeconfig that proves a node has joined."""
    return os.path.join(mount_path, node_ip, MARKER_DIRECTORY, JOINED_STATE_FILE)


def read_joined(mount_path: str, node_ips: list[str]) -> set[str]:
    """Return the nodes that already hold cluster state on the shared mount."""
    return {ip for ip in node_ips if os.path.isfile(joined_state_path(mount_path, ip))}


def read_markers(mount_path: str, node_ips: list[str]) -> dict[str, str | None]:
    """Read each node's marker from the shared mount; ``None`` when absent."""
    markers: dict[str, str | None] = {}
    for node_ip in node_ips:
        path = marker_path(mount_path, node_ip)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as handle:
                markers[node_ip] = handle.read()
        else:
            markers[node_ip] = None
    return markers
