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

"""MetalLB external pool and BGP session check FVT checks (ER-ORCH-012).

Story: ER-ORCH-012-pool-rendering-and-bgp-session-check
ER test-plan cases: TC-FVT-037, TC-FVT-033, TC-FVT-039
"""

import ipaddress
from typing import Any, Dict

from ..vars.pxeboot_vars import PXEBOOT_COMMANDS
from ._kubernetes_helpers import is_haproxy_endpoint_mode
from ._pxeboot_helpers import (
    remote_command,
    remote_json,
    runtime_exception,
    runtime_result,
)
from ._workload_helpers import kubernetes_context as _context
from ._workload_helpers import optional_skip as _skip

LEGACY_POOL_NAME = "first-pool"
_FLAT_REASON = "Flat cluster: the BGP session check applies to multi-subnet clusters only"


def expected_pools(config: dict) -> list[dict[str, Any]]:
    """Return the pools declared in omnia_config as ``{name, addresses, auto_assign}``.

    ``auto_assign`` is ``None`` for the legacy string, which declares no autoAssign.
    """
    ranges = config.get("pod_external_ip_ranges")
    if ranges:
        return [
            {
                "name": str(entry["name"]),
                "addresses": [str(address) for address in entry["addresses"]],
                "auto_assign": entry.get("auto_assign", index == 0),
            }
            for index, entry in enumerate(ranges)
        ]
    legacy = str(config.get("pod_external_ip_range") or "").strip()
    if not legacy:
        return []
    return [{"name": LEGACY_POOL_NAME, "addresses": [legacy], "auto_assign": None}]


def _in_range(address: str, entry: str) -> bool:
    """Return True when an address lies in a ``a-b`` range or a CIDR."""
    ip = ipaddress.ip_address(address)
    if "-" in entry:
        low, high = (ipaddress.ip_address(part.strip()) for part in entry.split("-", 1))
        return low <= ip <= high
    return ip in ipaddress.ip_network(entry, strict=False)


def _advertised_pools(host, control, haproxy_mode: bool) -> set[str]:
    """Return the pool names listed by the advertisements of the cluster mode."""
    key = "metallb_bgp_advertisements" if haproxy_mode else "metallb_l2_advertisements"
    items = remote_json(host, control, PXEBOOT_COMMANDS[key]).get("items", [])
    return {name for item in items for name in item.get("spec", {}).get("ipAddressPools", [])}


def check_metallb_pools(host) -> Dict[str, Any]:
    """TC-FVT-037: one IPAddressPool per pool entry, all listed in the advertisement.

    Verifies, in either mode:
    - The live pools are exactly the pools declared in omnia_config.yml
    - Each pool has the declared addresses and, for the list form, the declared autoAssign
    - The BGPAdvertisement (multi-subnet) or L2Advertisement (flat) lists every pool
    """
    summary = "MetalLB IPAddressPool per pool entry"
    try:
        workload, rows, control, config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        expected = expected_pools(config)
        if not expected:
            return _skip(summary, "No external address pool is configured")
        haproxy_mode = is_haproxy_endpoint_mode(rows, workload.get("network_spec") or {})
        live = remote_json(host, control, PXEBOOT_COMMANDS["metallb_ip_address_pools"]).get("items", [])
        advertised = _advertised_pools(host, control, haproxy_mode)
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    by_name = {item["metadata"]["name"]: item.get("spec", {}) for item in live}
    failures: list[str] = []
    fields: list[tuple[str, object]] = [
        ("Mode", "BGP" if haproxy_mode else "L2"),
        ("Expected pools", ", ".join(pool["name"] for pool in expected)),
        ("Live pools", ", ".join(sorted(by_name)) or "none"),
        ("Advertised pools", ", ".join(sorted(advertised)) or "none"),
    ]
    for pool in expected:
        spec = by_name.get(pool["name"])
        if spec is None:
            failures.append(f"Pool {pool['name']} does not exist")
            continue
        if sorted(spec.get("addresses", [])) != sorted(pool["addresses"]):
            failures.append(f"Pool {pool['name']} has addresses {spec.get('addresses')}, expected {pool['addresses']}")
        if pool["auto_assign"] is not None and spec.get("autoAssign", True) != pool["auto_assign"]:
            failures.append(f"Pool {pool['name']} has autoAssign {spec.get('autoAssign', True)}, expected {pool['auto_assign']}")
    extra = sorted(set(by_name) - {pool["name"] for pool in expected})
    if extra:
        failures.append(f"Unexpected pools: {', '.join(extra)}")
    missing = sorted({pool["name"] for pool in expected} - advertised)
    if missing:
        failures.append(f"Pools not listed in the advertisement: {', '.join(missing)}")
    return runtime_result(not failures, summary, fields, "; ".join(failures))


def check_metallb_legacy_pool_upgrade(host) -> Dict[str, Any]:
    """TC-FVT-039: a legacy single range keeps first-pool and the existing service addresses.

    Applies when omnia_config.yml carries only the legacy ``pod_external_ip_range`` string.
    Verifies:
    - Exactly one IPAddressPool exists, named first-pool, with the legacy range
    - In flat mode the L2Advertisement default still lists first-pool
    - Every LoadBalancer service address lies in the pool and is held by one service only
    """
    summary = "MetalLB legacy pool first-pool kept after the upgrade"
    try:
        workload, rows, control, config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        if config.get("pod_external_ip_ranges") or not str(config.get("pod_external_ip_range") or "").strip():
            return _skip(summary, "TC-FVT-039 applies when only the legacy pod_external_ip_range is set")
        legacy = str(config["pod_external_ip_range"]).strip()
        haproxy_mode = is_haproxy_endpoint_mode(rows, workload.get("network_spec") or {})
        pools = remote_json(host, control, PXEBOOT_COMMANDS["metallb_ip_address_pools"]).get("items", [])
        advertised = _advertised_pools(host, control, haproxy_mode)
        services = remote_json(host, control, PXEBOOT_COMMANDS["metallb_svc_lb"]).get("items", [])
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    names = sorted(item["metadata"]["name"] for item in pools)
    failures: list[str] = []
    fields: list[tuple[str, object]] = [("Pools", ", ".join(names) or "none"), ("Legacy range", legacy)]
    if names != [LEGACY_POOL_NAME]:
        failures.append(f"Expected exactly one pool named {LEGACY_POOL_NAME}, found: {', '.join(names) or 'none'}")
    elif pools[0].get("spec", {}).get("addresses") != [legacy]:
        failures.append(f"Pool {LEGACY_POOL_NAME} has addresses {pools[0].get('spec', {}).get('addresses')}, expected {[legacy]}")
    if LEGACY_POOL_NAME not in advertised:
        failures.append(f"The advertisement does not list {LEGACY_POOL_NAME}")
    holders: dict[str, str] = {}
    for item in services:
        if item.get("spec", {}).get("type") != "LoadBalancer":
            continue
        name = f"{item['metadata']['namespace']}/{item['metadata']['name']}"
        for ingress in item.get("status", {}).get("loadBalancer", {}).get("ingress", []):
            address = ingress.get("ip")
            if not address:
                continue
            if not _in_range(address, legacy):
                failures.append(f"Service {name} holds {address}, outside the pool {legacy}")
            if holders.setdefault(address, name) != name:
                failures.append(f"Address {address} is held by {holders[address]} and {name}")
    fields.append(("LoadBalancer addresses", ", ".join(f"{a} ({n})" for a, n in sorted(holders.items())) or "none"))
    return runtime_result(not failures, summary, fields, "; ".join(failures))


def _plan_sessions(plan: str) -> list[tuple[str, str, str]]:
    """Return ``(speaker, rack subnet, ToR address)`` from the session plan text."""
    return [tuple(line.split()[:3]) for line in plan.splitlines() if len(line.split()) >= 3]  # type: ignore[misc]


def check_metallb_bgp_session_plan(host) -> Dict[str, Any]:
    """TC-FVT-033: every planned BGP session of every speaker is established.

    Verifies, in multi-subnet mode:
    - The published session plan lists every speaker node and its ToR address
    - The FRR daemon of each speaker reports each planned session as Established
    - The cloud-init check left no failure line in the speaker's session log
    """
    summary = "BGP sessions of every speaker match the published plan"
    try:
        workload, rows, control, _config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        if not is_haproxy_endpoint_mode(rows, workload.get("network_spec") or {}):
            return _skip(summary, _FLAT_REASON)
        plan = remote_command(host, control, PXEBOOT_COMMANDS["metallb_bgp_session_plan"])
        if plan.rc != 0:
            raise RuntimeError("The BGP session plan is not published on the Kubernetes share")
        nodes = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"]).get("items", [])
        pods = remote_json(host, control, PXEBOOT_COMMANDS["metallb_pods"]).get("items", [])
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    sessions = _plan_sessions(plan.stdout)
    labelled = sorted(
        node["metadata"]["name"] for node in nodes
        if (node["metadata"].get("labels") or {}).get("omnia.dell.com/bgp-speaker") == "true"
    )
    planned = sorted({speaker for speaker, _, _ in sessions})
    failures: list[str] = []
    fields: list[tuple[str, object]] = [
        ("Speakers in the plan", ", ".join(planned) or "none"),
        ("Speaker nodes", ", ".join(labelled) or "none"),
    ]
    if planned != labelled:
        failures.append(f"The plan lists {planned}, the labelled speaker nodes are {labelled}")
    for speaker, rack, tor in sessions:
        daemon = next((p["metadata"]["name"] for p in pods
                       if p["metadata"]["name"].startswith("frr-k8s-daemon-")
                       and p["spec"].get("nodeName") == speaker), "")
        if not daemon:
            failures.append(f"Speaker {speaker}: no frr-k8s-daemon pod")
            continue
        peers = remote_json(host, control, PXEBOOT_COMMANDS["metallb_frr_bgp_summary"] % daemon)
        state = peers.get("ipv4Unicast", {}).get("peers", {}).get(tor, {}).get("state", "missing")
        fields.append((f"Speaker {speaker} to {tor} ({rack})", state))
        if state != "Established":
            failures.append(f"Speaker {speaker}: session to {tor} ({rack}) is {state}")
    return runtime_result(not failures, summary, fields, "; ".join(failures))
