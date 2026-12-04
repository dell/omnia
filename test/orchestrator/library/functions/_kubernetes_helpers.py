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

"""Shared pure Kubernetes response helpers."""

import ipaddress
from collections.abc import Mapping
from typing import Any

from ..vars.pxeboot_vars import (
    KUBERNETES_ENDPOINT_MODE_HAPROXY,
    KUBERNETES_ENDPOINT_MODE_VIP,
    KUBERNETES_LOCAL_ENDPOINT_URL,
)


def pod_ready(item: Mapping[str, Any]) -> bool:
    """Return whether a Kubernetes pod reports all containers ready."""
    status = item.get("status", {})
    containers = status.get("containerStatuses") or []
    return (
        status.get("phase") == "Running"
        and bool(containers)
        and all(bool(entry.get("ready")) for entry in containers)
    )


def resolve_kubernetes_node(
    items: list[Any],
    hostname: str,
    admin_ip: str,
) -> tuple[str, Mapping[str, Any] | None]:
    """Resolve one desired node by Kubernetes name or InternalIP."""
    matches: dict[str, Mapping[str, Any]] = {}
    for item in items:
        if not isinstance(item, Mapping):
            continue
        metadata = item.get("metadata", {})
        status = item.get("status", {})
        name = str(metadata.get("name") or "")
        addresses = status.get("addresses", [])
        internal_ips = {
            str(address.get("address") or "")
            for address in addresses
            if isinstance(address, Mapping) and address.get("type") == "InternalIP"
        }
        if name == hostname or admin_ip in internal_ips:
            matches[name] = item
    if len(matches) > 1:
        raise ValueError(f"Multiple Kubernetes nodes resolve to {hostname}/{admin_ip}")
    if not matches:
        return "", None
    return next(iter(matches.items()))


def admin_subnets(network_spec: Mapping[str, Any]) -> list[ipaddress.IPv4Network]:
    """Return the primary and additional admin subnets declared in network_spec."""
    networks = network_spec.get("Networks") or network_spec.get("networks") or []
    admin: Mapping[str, Any] | None = None
    for entry in networks if isinstance(networks, list) else []:
        if isinstance(entry, Mapping) and isinstance(entry.get("admin_network"), Mapping):
            admin = entry["admin_network"]
            break
    if admin is None:
        raise ValueError("network_spec has no admin_network")
    declared = [admin, *(admin.get("additional_subnets") or [])]
    subnets = []
    for item in declared:
        if not isinstance(item, Mapping):
            continue
        subnets.append(
            ipaddress.IPv4Network(
                f"{item.get('subnet')}/{item.get('netmask_bits')}",
                strict=False,
            )
        )
    if not subnets:
        raise ValueError("network_spec declares no admin subnet")
    return subnets


def api_endpoint_mode(
    rows: list[Mapping[str, str]],
    network_spec: Mapping[str, Any],
) -> str:
    """Return the expected Kubernetes API endpoint mode from node placement.

    Kubernetes nodes in one admin subnet keep the kube-vip VIP; nodes in more
    than one admin subnet use the node-local HAProxy. Derived from the desired
    mapping and network_spec, independently of the product code.
    """
    subnets = admin_subnets(network_spec)
    placed: set[ipaddress.IPv4Network] = set()
    for row in rows:
        address = ipaddress.ip_address(row["ADMIN_IP"])
        matches = [subnet for subnet in subnets if address in subnet]
        if len(matches) != 1:
            raise ValueError(
                f"{row['HOSTNAME']} ({row['ADMIN_IP']}) is not in exactly one admin subnet"
            )
        placed.add(matches[0])
    if len(placed) > 1:
        return KUBERNETES_ENDPOINT_MODE_HAPROXY
    return KUBERNETES_ENDPOINT_MODE_VIP


def is_haproxy_endpoint_mode(
    rows: list[Mapping[str, str]],
    network_spec: Mapping[str, Any],
    *,
    strict: bool = True,
) -> bool:
    """Return whether the Kubernetes nodes use the node-local HAProxy endpoint.

    With ``strict=False`` an incomplete network_spec or a node outside every
    declared subnet is read as the flat (VIP) layout, so checks that predate
    the multi-subnet mode keep their behavior.
    """
    try:
        return api_endpoint_mode(rows, network_spec) == KUBERNETES_ENDPOINT_MODE_HAPROXY
    except ValueError:
        if strict:
            raise
        return False


def parse_endpoint_probe(output: str) -> dict[str, str]:
    """Parse the key=value lines printed by the node endpoint probe."""
    values: dict[str, str] = {}
    for line in output.splitlines():
        key, separator, value = line.partition("=")
        if separator and key.isidentifier():
            values[key] = value.strip()
    return values


def endpoint_probe_problems(values: Mapping[str, str]) -> list[str]:
    """Return what is wrong with one node's local API endpoint (empty when healthy)."""
    problems = []
    if values.get("manifest") != "present":
        problems.append("HAProxy static pod manifest is missing")
    if values.get("kube_vip") != "missing":
        problems.append("kube-vip manifest is present")
    if values.get("tls") != "ok":
        problems.append("certificate is not verified by the cluster CA")
    if values.get("san") != "ok":
        problems.append("127.0.0.1 is not in the API certificate SANs")
    if values.get("readyz") != "ok":
        problems.append(f"/readyz returned {values.get('readyz') or 'nothing'}")
    return problems


def kubelet_uses_local_endpoint(values: Mapping[str, str]) -> bool:
    """Return whether the kubelet kubeconfig points at the local proxy."""
    return values.get("kubelet_server") == KUBERNETES_LOCAL_ENDPOINT_URL
