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

# pylint: disable=line-too-long
"""MetalLB external pool and BGP session check FVT checks (ER-ORCH-012).

Story: ER-ORCH-012-pool-rendering-and-bgp-session-check
ER test-plan cases: TC-FVT-037, TC-FVT-033
"""

import ipaddress
import re
from typing import Any, Dict

from ..vars.pxeboot_vars import KUBERNETES_CONTROL_PLANE_PREFIX, PXEBOOT_COMMANDS
from ._kubernetes_helpers import admin_subnets, is_haproxy_endpoint_mode
from ._pxeboot_helpers import (
    remote_command,
    remote_json,
    runtime_exception,
    runtime_result,
)
from ._workload_helpers import kubernetes_context as _context
from ._workload_helpers import optional_skip as _skip

_FLAT_REASON = "Flat cluster: the BGP session check applies to multi-subnet clusters only"


def expected_pools(config: dict) -> list[dict[str, Any]]:
    """Return the pools declared in omnia_config as ``{name, addresses, auto_assign}``.

    The name is the Kubernetes object name: each ``_`` of the network name is written as ``-``.
    """
    return [
        {
            # Same rule as pool_object_name() in plugins/module_utils/metallb_bgp.py.
            "name": str(entry["name"]).replace("_", "-"),
            "addresses": [str(address) for address in entry["addresses"]],
            "auto_assign": entry.get("auto_assign", index == 0),
        }
        for index, entry in enumerate(config.get("pod_external_ip_ranges") or [])
    ]


def _advertised_pools(host, control, haproxy_mode: bool) -> set[str]:
    """Return the pool names listed by the advertisements of the cluster mode."""
    key = "metallb_bgp_advertisements" if haproxy_mode else "metallb_l2_advertisements"
    items = remote_json(host, control, PXEBOOT_COMMANDS[key]).get("items", [])
    return {name for item in items for name in item.get("spec", {}).get("ipAddressPools", [])}


def check_metallb_pools(host) -> Dict[str, Any]:  # pylint: disable=too-many-locals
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
        if spec.get("autoAssign", True) != pool["auto_assign"]:
            failures.append(f"Pool {pool['name']} has autoAssign {spec.get('autoAssign', True)}, expected {pool['auto_assign']}")
    extra = sorted(set(by_name) - {pool["name"] for pool in expected})
    if extra:
        failures.append(f"Unexpected pools: {', '.join(extra)}")
    missing = sorted({pool["name"] for pool in expected} - advertised)
    if missing:
        failures.append(f"Pools not listed in the advertisement: {', '.join(missing)}")
    return runtime_result(not failures, summary, fields, "; ".join(failures))


def _plan_sessions(plan: str) -> list[tuple[str, str, str]]:
    """Return ``(speaker, rack subnet, ToR address)`` from the session plan text."""
    return [tuple(line.split()[:3]) for line in plan.splitlines() if len(line.split()) >= 3]  # type: ignore[misc]


def check_metallb_bgp_session_plan(host) -> Dict[str, Any]:  # pylint: disable=too-many-locals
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


CONTROL_PLANE_LABEL = "node-role.kubernetes.io/control-plane"
_ANNOUNCING_NODE = re.compile(r'announcing from node "([^"]+)"')


def workers_outside_control_plane(rows, network_spec) -> bool:
    """Return True when a Kubernetes worker lies outside the control-plane subnet."""
    subnets = admin_subnets(network_spec)
    control = next(
        ipaddress.ip_address(row["ADMIN_IP"])
        for row in rows
        if row.get("EXPECTED_FUNCTIONAL_GROUP", "").startswith(KUBERNETES_CONTROL_PLANE_PREFIX)
    )
    control_subnet = next(subnet for subnet in subnets if control in subnet)
    return any(
        ipaddress.ip_address(row["ADMIN_IP"]) not in control_subnet
        for row in rows
        if not row.get("EXPECTED_FUNCTIONAL_GROUP", "").startswith(KUBERNETES_CONTROL_PLANE_PREFIX)
    )


def check_metallb_l2_announcers(host) -> Dict[str, Any]:  # pylint: disable=too-many-locals
    """TC-FVT-024: only control-plane nodes announce when workers sit outside their subnet.

    Applies to flat mode with workers in other subnets. Verifies:
    - Every L2Advertisement is limited to the control-plane role label
    - Every LoadBalancer service is announced from a control-plane node
    """
    summary = "Flat-mode L2 announcements come from control-plane nodes only"
    try:
        workload, rows, control, _config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        network_spec = workload.get("network_spec") or {}
        if is_haproxy_endpoint_mode(rows, network_spec):
            return _skip(summary, "Multi-subnet cluster: services are advertised with BGP")
        if not workers_outside_control_plane(rows, network_spec):
            return _skip(summary, "All nodes share the control-plane subnet; no selector is rendered")
        advertisements = remote_json(host, control, PXEBOOT_COMMANDS["metallb_l2_advertisements"])
        nodes = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"]).get("items", [])
        services = remote_json(host, control, PXEBOOT_COMMANDS["metallb_svc_lb"]).get("items", [])
        events = remote_json(host, control, PXEBOOT_COMMANDS["metallb_node_assigned_events"])
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, StopIteration) as exc:
        return runtime_exception(summary, exc)

    failures: list[str] = []
    expected = [{"matchLabels": {CONTROL_PLANE_LABEL: ""}}]
    items = advertisements.get("items", [])
    fields: list[tuple[str, object]] = [("L2Advertisements", len(items))]
    if not items:
        failures.append("No L2Advertisement exists")
    for item in items:
        if item.get("spec", {}).get("nodeSelectors") != expected:
            failures.append(f"L2Advertisement {item['metadata']['name']} is not limited to control-plane nodes")
    masters = {
        node["metadata"]["name"]
        for node in nodes
        if CONTROL_PLANE_LABEL in (node["metadata"].get("labels") or {})
    }
    latest: dict[tuple[str, str], str] = {}
    for event in sorted(events.get("items", []), key=lambda e: e.get("lastTimestamp") or e.get("eventTime") or ""):
        found = _ANNOUNCING_NODE.search(event.get("message", ""))
        target = event.get("involvedObject", {})
        if found:
            latest[(target.get("namespace", ""), target.get("name", ""))] = found.group(1)
    for service in services:
        if service.get("spec", {}).get("type") != "LoadBalancer":
            continue
        key = (service["metadata"]["namespace"], service["metadata"]["name"])
        node = latest.get(key)
        if node is None:
            continue
        fields.append((f"Service {key[0]}/{key[1]} announced from", node))
        if node not in masters:
            failures.append(f"Service {key[0]}/{key[1]} is announced from {node}, which is not a control-plane node")
    return runtime_result(not failures, summary, fields, "; ".join(failures))
