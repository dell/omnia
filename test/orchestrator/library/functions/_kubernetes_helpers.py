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
    KUBERNETES_API_SERVER_PORT,
    KUBERNETES_CONTROL_PLANE_PREFIX,
    KUBERNETES_ENDPOINT_MODE_HAPROXY,
    KUBERNETES_ENDPOINT_MODE_VIP,
    KUBERNETES_HAPROXY_BACKEND_PATTERN,
    KUBERNETES_HAPROXY_BIND_PATTERN,
    KUBERNETES_HAPROXY_CONFIG_SEPARATOR,
    KUBERNETES_HAPROXY_RELOADER_MD5_PATTERN,
    KUBERNETES_HAPROXY_SERVER_STATE_PATTERN,
    KUBERNETES_LOCAL_ENDPOINT_HOST,
    KUBERNETES_LOCAL_ENDPOINT_PORT,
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
    """Return the expected Kubernetes API endpoint mode from control-plane placement.

    Control-plane nodes in one admin subnet keep the kube-vip VIP, even when the
    workers are in other subnets; control-plane nodes in more than one admin
    subnet use the node-local HAProxy. Derived from the desired mapping and
    network_spec, independently of the product code. A mapping without any
    control-plane row is judged on all of its rows.
    """
    subnets = admin_subnets(network_spec)
    placed: set[ipaddress.IPv4Network] = set()
    control_placed: set[ipaddress.IPv4Network] = set()
    for row in rows:
        address = ipaddress.ip_address(row["ADMIN_IP"])
        matches = [subnet for subnet in subnets if address in subnet]
        if len(matches) != 1:
            raise ValueError(
                f"{row['HOSTNAME']} ({row['ADMIN_IP']}) is not in exactly one admin subnet"
            )
        placed.add(matches[0])
        group = row.get("EXPECTED_FUNCTIONAL_GROUP", "")
        if group.startswith(KUBERNETES_CONTROL_PLANE_PREFIX):
            control_placed.add(matches[0])
    if len(control_placed or placed) > 1:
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


SPEAKER_LABEL = "omnia.dell.com/bgp-speaker"


def declared_speaker_count(
    rows: list[Mapping[str, str]], network_spec: Mapping[str, Any]
) -> int:
    """Return how many mapped Kubernetes nodes ``k8s_bgp.speakers`` names."""
    entries = (network_spec.get("k8s_bgp") or {}).get("speakers") or []
    declared: set[str] = set()
    for entry in entries:
        if isinstance(entry, Mapping):
            declared.add(str(entry.get("node", "")))
        # Only the {node, bgp_id} map format reaches a deployed cluster;
        # the product validator rejects other shapes (ORCH_UT_559/560).
    declared.discard("")
    return sum(row.get("ADMIN_IP") in declared or row.get("HOSTNAME") in declared for row in rows)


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


def split_haproxy_config_probe(output: str) -> tuple[dict[str, str], str]:
    """Split the central configuration probe into its key=value header and the file.

    Raises:
        ValueError: when the output has no separator, so no configuration was returned.
            The FVT check catches it and reports the failure.
    """
    header, separator, config = output.partition(KUBERNETES_HAPROXY_CONFIG_SEPARATOR)
    if not separator:
        raise ValueError("The central HAProxy configuration probe returned no configuration")
    return parse_endpoint_probe(header), config.lstrip("\n")


def parse_haproxy_config(text: str) -> dict[str, list]:
    """Return the bind addresses and ``(name, ip, port)`` backends of a configuration."""
    binds: list[str] = []
    backends: list[tuple[str, str, int]] = []
    for line in text.splitlines():
        bind = KUBERNETES_HAPROXY_BIND_PATTERN.match(line)
        if bind:
            binds.append(bind.group(1))
            continue
        server = KUBERNETES_HAPROXY_BACKEND_PATTERN.match(line)
        if server:
            backends.append((server.group(1), server.group(2), int(server.group(3))))
    return {"binds": binds, "backends": backends}


def haproxy_config_problems(
    values: Mapping[str, str],
    config: Mapping[str, list],
    control_plane_ips: list[str],
) -> list[str]:
    """Return what is wrong with the central HAProxy configuration (empty when healthy).

    The listener must be the loopback endpoint only, the backends must be exactly
    the mapped control-plane admin IPs on the API server port, once each, and the
    running HAProxy must accept the file.
    """
    problems = []
    if not values.get("config_md5"):
        problems.append("central haproxy.cfg was not found")
    expected_bind = f"{KUBERNETES_LOCAL_ENDPOINT_HOST}:{KUBERNETES_LOCAL_ENDPOINT_PORT}"
    if config["binds"] != [expected_bind]:
        problems.append(f"listener is {config['binds'] or 'missing'}, expected [{expected_bind}]")
    backend_ips = [ip for _name, ip, _port in config["backends"]]
    duplicates = sorted({ip for ip in backend_ips if backend_ips.count(ip) > 1})
    if duplicates:
        problems.append(f"duplicate backends: {', '.join(duplicates)}")
    missing = sorted(set(control_plane_ips) - set(backend_ips))
    if missing:
        problems.append(f"control planes missing from backends: {', '.join(missing)}")
    extra = sorted(set(backend_ips) - set(control_plane_ips))
    if extra:
        problems.append(f"backends that are not mapped control planes: {', '.join(extra)}")
    wrong_port = sorted(
        f"{ip}:{port}" for _name, ip, port in config["backends"]
        if port != KUBERNETES_API_SERVER_PORT
    )
    if wrong_port:
        problems.append(
            f"backends not on port {KUBERNETES_API_SERVER_PORT}: {', '.join(wrong_port)}"
        )
    if values.get("config_valid") != "ok":
        problems.append("haproxy -c rejected the configuration in the running container")
    return problems


def haproxy_backend_outcomes(
    control_rows: list[Mapping[str, str]],
    backends: list[tuple[str, str, int]],
) -> tuple[dict[str, tuple[bool, str]], list[tuple[str, str]]]:
    """Return one outcome per mapped control plane and the unmapped backend lines.

    A control plane passes when it is listed exactly once on the API server
    port. Backends whose address is not a mapped control plane are returned as
    ``(name, detail)`` so the report can show them.

    The first value maps each hostname to ``(ok, detail)``: ``ok`` is True when the
    control plane's admin IP is listed exactly once on the API server port, and
    ``detail`` describes the matching backend line(s) or "no backend".
    """
    outcomes = {}
    for row in control_rows:
        entries = [entry for entry in backends if entry[1] == row["ADMIN_IP"]]
        ok = len(entries) == 1 and entries[0][2] == KUBERNETES_API_SERVER_PORT
        listed = "; ".join(f"backend {name} {ip}:{port}" for name, ip, port in entries)
        if ok:
            detail = listed
        elif entries:
            detail = f"{listed} (not listed once on port {KUBERNETES_API_SERVER_PORT})"
        else:
            detail = "no backend"
        outcomes[row["HOSTNAME"]] = (ok, detail)
    mapped = {row["ADMIN_IP"] for row in control_rows}
    extras = [
        (name, f"✗ {ip}:{port} | not a mapped control plane")
        for name, ip, port in backends
        if ip not in mapped
    ]
    return outcomes, extras


def haproxy_sync_problems(values: Mapping[str, str], central_md5: str) -> list[str]:
    """Return what is wrong with one node's HAProxy pod against the central checksum.

    The node must read the same file, run both static pod containers, and its
    config-reloader must report that checksum as the one it watches or last
    reloaded, not as invalid.
    """
    problems = []
    if values.get("haproxy") != "running":
        problems.append("haproxy container is not running")
    if values.get("reloader") != "running":
        problems.append("config-reloader container is not running")
    node_md5 = values.get("config_md5") or ""
    if node_md5 != central_md5:
        problems.append(f"node reads checksum {node_md5 or 'none'}, central is {central_md5}")
    last = values.get("reloader_last") or ""
    reported = KUBERNETES_HAPROXY_RELOADER_MD5_PATTERN.search(last)
    if last.startswith("invalid") or "failed" in last:
        problems.append(f"config-reloader reports: {last}")
    elif not reported:
        problems.append("config-reloader has not reported a configuration checksum")
    elif reported.group(1) != central_md5:
        problems.append(
            f"config-reloader is on checksum {reported.group(1)}, not {central_md5} "
            "(it polls every 30 s; a recent change may still be pending)"
        )
    return problems


def haproxy_backend_state(log_line: str) -> str:
    """Return ``up``, ``down`` or empty for the last backend state line HAProxy logged."""
    match = KUBERNETES_HAPROXY_SERVER_STATE_PATTERN.search(log_line or "")
    return match.group(1).lower() if match else ""


def reloader_outcome(log_text: str, md5: str) -> str:
    """Return what the config-reloader did with one checksum.

    ``reloaded`` when it logged a successful reload of ``md5``, ``invalid`` when it
    rejected ``md5`` and kept the running configuration, otherwise empty.
    """
    outcome = ""
    for line in (log_text or "").splitlines():
        if md5 not in line:
            continue
        if line.startswith("reloaded haproxy"):
            outcome = "reloaded"
        elif line.startswith("invalid config"):
            outcome = "invalid"
    return outcome
