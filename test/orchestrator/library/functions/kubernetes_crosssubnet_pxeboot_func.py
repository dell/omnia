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

"""Cross-rack pod networking through Calico IPIP CrossSubnet (ER-ORCH-012 TC-FVT-018)."""

import base64
import ipaddress
import json
import secrets
from collections.abc import Mapping
from typing import Any, Dict

from ..vars.pxeboot_vars import (
    KUBERNETES_TEST_IMAGE_DEFAULT,
    KUBERNETES_WAIT_TIMEOUT_SECONDS,
    PXEBOOT_COMMANDS,
)
from ._kubernetes_helpers import is_haproxy_endpoint_mode, pod_ready
from ._pxeboot_helpers import (
    remote_command,
    remote_json,
    runtime_exception,
    runtime_result,
)
from ._workload_helpers import kubernetes_context as _context
from ._workload_helpers import optional_skip as _skip

SUBNET_LABEL = "omnia.dell.com/subnet"
PROBE_TEXT = "omnia-fvt-crosssubnet"
TUNNEL_DEVICE = "tunl0"
_SUMMARY = "Kubernetes cross-rack pod networking (Calico IPIP CrossSubnet)"
_FLAT_REASON = "Kubernetes nodes share one admin subnet; TC-FVT-018 applies to multi-subnet clusters"


def _ready(node: Mapping[str, Any]) -> bool:
    return any(
        c.get("type") == "Ready" and c.get("status") == "True"
        for c in node.get("status", {}).get("conditions", [])
    )


def choose_probe_nodes(nodes: list[Mapping[str, Any]]) -> dict[str, str]:
    """Pick ``source`` and ``same_rack`` nodes in one rack and ``other_rack`` in another.

    ``same_rack`` is empty when no rack holds two Ready nodes. Raises when the
    Ready nodes do not span two subnet labels.
    """
    racks: dict[str, list[str]] = {}
    for node in nodes:
        label = node.get("metadata", {}).get("labels", {}).get(SUBNET_LABEL)
        if label and _ready(node):
            racks.setdefault(label, []).append(node["metadata"]["name"])
    if len(racks) < 2:
        raise ValueError(f"Ready nodes carry {len(racks)} {SUBNET_LABEL} value(s); two racks are needed")
    ordered = sorted(racks.items(), key=lambda item: (-len(item[1]), item[0]))
    (source_rack, source_nodes), (_, other_nodes) = ordered[0], ordered[1]
    source_nodes, other_nodes = sorted(source_nodes), sorted(other_nodes)
    return {
        "rack": source_rack,
        "source": source_nodes[0],
        "same_rack": source_nodes[1] if len(source_nodes) > 1 else "",
        "other_rack": other_nodes[0],
    }


def ippool_ipip_modes(payload: Mapping[str, Any]) -> dict[str, str]:
    """Return ``{pool name: ipipMode}`` for every Calico IPv4 pool."""
    modes = {}
    for item in payload.get("items", []):
        spec = item.get("spec", {})
        cidr = str(spec.get("cidr", ""))
        if cidr and ipaddress.ip_network(cidr, strict=False).version == 4:
            modes[item.get("metadata", {}).get("name", cidr)] = str(spec.get("ipipMode") or "Never")
    return modes


def route_uses_tunnel(route_output: str) -> bool:
    """Return whether ``ip -o route get`` output leaves through the IPIP tunnel."""
    return f" dev {TUNNEL_DEVICE} " in f" {route_output.strip()} "


def probe_manifest(namespace: str, placement: Mapping[str, str]) -> dict[str, Any]:
    """Return one HTTP probe pod pinned to each chosen node."""
    serve = f"mkdir -p /www && echo {PROBE_TEXT} > /www/index.html && httpd -f -p 8080 -h /www"
    pods = [
        {
            "apiVersion": "v1",
            "kind": "Pod",
            "metadata": {"name": role.replace("_", "-"), "namespace": namespace},
            "spec": {
                "nodeName": node,
                "restartPolicy": "Never",
                "terminationGracePeriodSeconds": 0,
                "tolerations": [{"operator": "Exists"}],
                "containers": [{
                    "name": "probe",
                    "image": KUBERNETES_TEST_IMAGE_DEFAULT,
                    "command": ["sh", "-c", serve],
                }],
            },
        }
        for role, node in placement.items()
        if node
    ]
    return {"apiVersion": "v1", "kind": "List", "items": pods}


def _row_for(rows, node_name: str):
    for row in rows:
        if node_name in (row.get("ADMIN_IP"), row.get("HOSTNAME")):
            return row
    raise ValueError(f"Node {node_name} is not in the PXE mapping")


def _probe_paths(host, control, rows, namespace, placement) -> tuple[list[tuple[str, object]], list[str]]:
    """Exercise pod-to-pod HTTP and the route choice; return fields and failures."""
    payload = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_get_namespace"] % namespace)
    pods = {p["metadata"]["name"]: p for p in payload.get("items", []) if p.get("kind") == "Pod"}
    source_row = _row_for(rows, placement["source"])
    fields: list[tuple[str, object]] = []
    failures: list[str] = []
    expectations = [("other-rack", True)]
    if placement["same_rack"]:
        expectations.append(("same-rack", False))
    else:
        fields.append(("Same-rack path", "not checked: no rack has two Ready nodes"))
    for target, want_tunnel in expectations:
        pod = pods.get(target, {})
        pod_ip = str(pod.get("status", {}).get("podIP") or "")
        if not pod_ready(pod) or not pod_ip:
            failures.append(f"{target} probe pod is not Running")
            continue
        get = remote_command(host, control, PXEBOOT_COMMANDS["kubernetes_pod_http_get"] % (namespace, "source", pod_ip))
        reached = get.rc == 0 and get.stdout.strip() == PROBE_TEXT
        route = remote_command(host, source_row, PXEBOOT_COMMANDS["ip_route_get"] % pod_ip)
        tunneled = route.rc == 0 and route_uses_tunnel(route.stdout)
        path_ok = route.rc == 0 and tunneled == want_tunnel
        expected = "IPIP (tunl0)" if want_tunnel else "direct, no tunnel"
        fields.append((
            f"{placement['source']} -> {target} pod {pod_ip}",
            f"{'✓' if reached else '✗'} HTTP; {'✓' if path_ok else '✗'} {expected}: {route.stdout.strip()}",
        ))
        if not reached:
            failures.append(f"{target} pod {pod_ip} is not reachable from the source pod")
        if not path_ok:
            failures.append(f"{target} path should be {expected}")
    return fields, failures


def check_kubernetes_cross_rack_pod_networking(host) -> Dict[str, Any]:
    """TC-FVT-018: pods reach each other across racks; IPIP is used only between racks."""
    try:
        workload, rows, control, _config = _context(host)
        if not rows:
            return _skip(_SUMMARY, "No Kubernetes nodes are mapped")
        if not is_haproxy_endpoint_mode(rows, workload.get("network_spec") or {}):
            return _skip(_SUMMARY, _FLAT_REASON)
        modes = ippool_ipip_modes(remote_json(host, control, PXEBOOT_COMMANDS["calico_ippools"]))
        nodes = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"]).get("items", [])
        placement = choose_probe_nodes(nodes)
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(_SUMMARY, exc)
    fields: list[tuple[str, object]] = [
        ("Calico IPv4 pools", ", ".join(f"{n}={m}" for n, m in sorted(modes.items())) or "none"),
        ("Source rack", placement["rack"]),
    ]
    failures = [f"pool {n} ipipMode is {m}, expected CrossSubnet" for n, m in sorted(modes.items())
                if m != "CrossSubnet"]
    if not modes:
        failures.append("no Calico IPv4 pool found")
    namespace = f"omnia-fvt-{secrets.token_hex(4)}"
    created = False
    try:
        if remote_command(host, control, PXEBOOT_COMMANDS["kubernetes_namespace_create"] % namespace).rc != 0:
            return runtime_result(False, _SUMMARY, fields, "Could not create the isolated validation namespace")
        created = True
        manifest = json.dumps(probe_manifest(namespace, {k: placement[k] for k in ("source", "same_rack", "other_rack")}))
        encoded = base64.b64encode(manifest.encode("utf-8")).decode("ascii")
        if remote_command(host, control, PXEBOOT_COMMANDS["kubernetes_apply_base64"] % encoded).rc != 0:
            return runtime_result(False, _SUMMARY, fields, "Could not apply the probe pods")
        remote_command(host, control, PXEBOOT_COMMANDS["kubernetes_wait_pods"]
                       % (namespace, KUBERNETES_WAIT_TIMEOUT_SECONDS))
        path_fields, path_failures = _probe_paths(host, control, rows, namespace, placement)
        fields.extend(path_fields)
        failures.extend(path_failures)
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        failures.append(str(exc))
    finally:
        if created:
            cleanup = remote_command(host, control, PXEBOOT_COMMANDS["kubernetes_namespace_delete"] % namespace)
            fields.append(("Cleanup", "✓ namespace removed" if cleanup.rc == 0 else "✗ namespace left behind"))
            if cleanup.rc != 0:
                failures.append(f"namespace {namespace} was not removed")
    return runtime_result(not failures, _SUMMARY, fields, "; ".join(failures))
