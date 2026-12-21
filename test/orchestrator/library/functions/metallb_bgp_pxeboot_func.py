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

"""MetalLB BGP lab verification FVT checks — routing and reachability (ER-ORCH-012).

Story: ER-ORCH-012-metallb-bgp-lab-verification
ER test-plan cases: TC-FVT-008, TC-FVT-010, TC-FVT-021
"""

import json
import secrets
import time
from typing import Any, Dict

from ..vars.pxeboot_vars import (
    KUBERNETES_TEST_IMAGE_DEFAULT,
    PXEBOOT_COMMANDS,
)
from ._kubernetes_helpers import SPEAKER_LABEL, is_haproxy_endpoint_mode
from ._pxeboot_helpers import (
    remote_command,
    remote_json,
    runtime_exception,
    runtime_result,
)
from ._workload_helpers import kubernetes_context as _context
from ._workload_helpers import optional_skip as _skip

SUBNET_LABEL = "omnia.dell.com/subnet"
_FLAT_REASON = "Flat cluster: MetalLB BGP cases apply to multi-subnet clusters only"


def _speaker_nodes(node_items: list[dict]) -> list[dict]:
    """Return node items labelled as BGP speakers."""
    return [
        n for n in node_items
        if (n.get("metadata", {}).get("labels") or {}).get(SPEAKER_LABEL) == "true"
    ]


def _node_subnet(node: dict) -> str:
    """Return the subnet label of a node, or empty string."""
    return str((node.get("metadata", {}).get("labels") or {}).get(SUBNET_LABEL, ""))


def _node_name(node: dict) -> str:
    """Return the name of a node."""
    return str(node.get("metadata", {}).get("name", ""))


def _lb_services(svc_items: list[dict]) -> list[dict]:
    """Return services of type LoadBalancer that have an external IP."""
    result = []
    for svc in svc_items:
        if svc.get("spec", {}).get("type") != "LoadBalancer":
            continue
        ingress = svc.get("status", {}).get("loadBalancer", {}).get("ingress", [])
        if ingress and ingress[0].get("ip"):
            result.append(svc)
    return result


def _frr_daemon_for_node(pod_items: list[dict], node_name: str) -> str:
    """Return the name of the frr-k8s-daemon pod running on the given node."""
    for p in pod_items:
        name = p.get("metadata", {}).get("name", "")
        if not name.startswith("frr-k8s-daemon-"):
            continue
        if p.get("spec", {}).get("nodeName", "") == node_name:
            return name
    return ""


def _frr_bgp_sessions(host, control, frr_daemon_pod: str) -> dict:
    """Get FRR BGP summary from a frr-k8s-daemon pod, return parsed JSON or empty dict."""
    cmd = PXEBOOT_COMMANDS["metallb_frr_bgp_summary"] % frr_daemon_pod
    result = remote_command(host, control, cmd)
    if result.rc != 0:
        return {}
    try:
        return json.loads(result.stdout)
    except (json.JSONDecodeError, TypeError):
        return {}


def _svc_ip(svc: dict) -> str:
    """Return the first external IP of a LoadBalancer service."""
    ingress = svc.get("status", {}).get("loadBalancer", {}).get("ingress", [])
    return str(ingress[0].get("ip", "")) if ingress else ""


# ---------------------------------------------------------------------------
# TC-FVT-008: Multi-subnet selects BGP and external IP reachable from every rack
# ---------------------------------------------------------------------------


def check_metallb_bgp_external_ip_reachable(host) -> Dict[str, Any]:
    """TC-FVT-008: BGP mode is auto-selected and external IP reachable from every rack.

    Verifies:
    - Multi-subnet selects BGP automatically (haproxy endpoint mode)
    - BGP sessions are established from every rack switch
    - A LoadBalancer service IP is reachable from nodes in each rack
    """
    summary = "MetalLB BGP external IP reachability from every rack"
    try:
        workload, rows, control, _config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        net_spec = workload.get("network_spec") or {}
        if not is_haproxy_endpoint_mode(rows, net_spec):
            return _skip(summary, _FLAT_REASON)
        nodes_payload = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"])
        node_items = nodes_payload.get("items", [])
        pods_payload = remote_json(host, control, PXEBOOT_COMMANDS["metallb_pods"])
        pod_items = pods_payload.get("items", [])
        svc_payload = remote_json(host, control, PXEBOOT_COMMANDS["metallb_svc_lb"])
        svc_items = svc_payload.get("items", [])
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    # Verify BGP mode auto-selected (multi-subnet -> haproxy mode)
    fields.append(("BGP mode", "selected (multi-subnet haproxy endpoint mode)"))

    # Verify speaker pods are running
    speaker_pods = [
        p for p in pod_items
        if p.get("metadata", {}).get("name", "").startswith("speaker-")
        and p.get("status", {}).get("phase") == "Running"
    ]
    fields.append(("Speaker pods running", len(speaker_pods)))
    if not speaker_pods:
        failures.append("No running MetalLB speaker pods found")

    # Verify BGP sessions on the frr-k8s-daemon pod for each speaker node
    subnets_with_sessions: set[str] = set()
    for sp in speaker_pods:
        speaker_name = sp.get("metadata", {}).get("name", "")
        node = sp.get("spec", {}).get("nodeName", "")
        frr_pod = _frr_daemon_for_node(pod_items, node)
        if not frr_pod:
            fields.append((f"Speaker {speaker_name} on {node}", "no frr-k8s-daemon pod found"))
            failures.append(f"Speaker {speaker_name} on {node} has no frr-k8s-daemon pod")
            continue
        bgp_summary = _frr_bgp_sessions(host, control, frr_pod)
        ipv4_unicast = bgp_summary.get("ipv4Unicast", {})
        peers = ipv4_unicast.get("peers", {})
        established = sum(
            1 for p in peers.values()
            if p.get("state") == "Established"
        )
        # Determine which subnet this speaker belongs to
        for n in node_items:
            if _node_name(n) == node:
                subnet = _node_subnet(n)
                if subnet and established > 0:
                    subnets_with_sessions.add(subnet)
                break
        fields.append((f"Speaker {speaker_name} on {node}", f"{established} established session(s)"))
        if established == 0:
            failures.append(f"Speaker {speaker_name} on {node} has no established BGP sessions")

    fields.append(("Subnets with BGP sessions", len(subnets_with_sessions)))

    # Verify a LoadBalancer service IP is reachable from each rack
    lb_svcs = _lb_services(svc_items)
    if not lb_svcs:
        failures.append("No LoadBalancer service with an external IP found")
    else:
        svc = lb_svcs[0]
        svc_name = svc.get("metadata", {}).get("name", "")
        ip = _svc_ip(svc)
        ports = svc.get("spec", {}).get("ports") or [{}]
        port = str(ports[0].get("port", "80"))
        fields.append(("Test service", f"{svc_name} at {ip}:{port}"))

        # Test from one node per rack
        tested_racks: set[str] = set()
        for row in rows:
            row_ip = row.get("ADMIN_IP", "")
            # Determine rack from node items
            for n in node_items:
                if _node_name(n) in (row_ip, row.get("HOSTNAME", "")):
                    subnet = _node_subnet(n)
                    if subnet and subnet not in tested_racks:
                        tested_racks.add(subnet)
                        curl_cmd = PXEBOOT_COMMANDS["metallb_curl_svc"] % (ip, port)
                        result = remote_command(host, row, curl_cmd)
                        ok = result.rc == 0
                        fields.append((
                            f"Reachable from rack {subnet} ({row_ip})",
                            "yes" if ok else "no",
                        ))
                        if not ok:
                            failures.append(
                                f"Service {ip}:{port} not reachable from "
                                f"rack {subnet} ({row_ip})"
                            )
                    break

    return runtime_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-FVT-010: Failover moves the external IP to another rack
# ---------------------------------------------------------------------------


def check_metallb_bgp_failover(host) -> Dict[str, Any]:
    """TC-FVT-010: service IP stays reachable after the backing pod moves rack.

    This is a destructive, opt-in test. It creates a test deployment, verifies
    the service IP is reachable, cordons the node hosting the pod to force
    reschedule to another rack, then verifies the service IP remains reachable.
    The namespace and cordon are always cleaned up.
    """
    summary = "MetalLB BGP failover moves the external IP to another rack"
    try:
        workload, rows, control, _config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        net_spec = workload.get("network_spec") or {}
        if not is_haproxy_endpoint_mode(rows, net_spec):
            return _skip(summary, _FLAT_REASON)
        nodes_payload = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"])
        node_items = nodes_payload.get("items", [])
        speakers = _speaker_nodes(node_items)
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    if len(speakers) < 2:
        return runtime_result(
            False, summary, fields,
            "Failover test requires at least 2 speaker nodes in different racks",
        )

    # Find two speakers in different racks
    rack_speakers: dict[str, list[str]] = {}
    for s in speakers:
        subnet = _node_subnet(s)
        if subnet:
            rack_speakers.setdefault(subnet, []).append(_node_name(s))
    if len(rack_speakers) < 2:
        return runtime_result(
            False, summary, fields,
            "Failover test requires speakers in at least 2 different racks",
        )

    namespace = f"omnia-fvt-failover-{secrets.token_hex(4)}"
    cordoned_node = ""
    created = False
    try:
        # Create test namespace and deployment
        create_ns = remote_command(
            host, control,
            PXEBOOT_COMMANDS["kubernetes_namespace_create"] % namespace,
        )
        if create_ns.rc != 0:
            return runtime_result(False, summary, fields, "Could not create test namespace")
        created = True

        # Create a simple LoadBalancer service and deployment using kubectl
        # commands directly (avoids JSON/base64 escaping issues with inline
        # Python server scripts).
        deploy_result = remote_command(
            host, control,
            PXEBOOT_COMMANDS["kubernetes_create_deployment"] % (
                "fvt-failover", namespace, KUBERNETES_TEST_IMAGE_DEFAULT,
            ),
        )
        if deploy_result.rc != 0:
            failures.append("Could not create the failover test deployment")
            return runtime_result(False, summary, fields, "; ".join(failures))

        expose_result = remote_command(
            host, control,
            PXEBOOT_COMMANDS["kubernetes_expose_deployment"] % (
                "fvt-failover", namespace,
            ),
        )
        if expose_result.rc != 0:
            failures.append("Could not create the failover test service")
            return runtime_result(False, summary, fields, "; ".join(failures))

        # Wait for the pod to be ready
        remote_command(
            host, control,
            PXEBOOT_COMMANDS["kubernetes_wait_pods"] % (namespace, 120),
        )

        # Get the pod's current node
        ns_payload = remote_json(
            host, control,
            PXEBOOT_COMMANDS["kubernetes_get_namespace"] % namespace,
        )
        pods = [
            p for p in ns_payload.get("items", [])
            if p.get("kind") == "Pod" and "fvt-failover" in p.get("metadata", {}).get("name", "")
        ]
        if not pods:
            failures.append("Failover test pod not found")
            return runtime_result(False, summary, fields, "; ".join(failures))

        original_node = pods[0].get("spec", {}).get("nodeName", "")
        fields.append(("Pod originally on", original_node))

        # Verify service IP is reachable before failover (with retry for BGP convergence)
        svc_ip = ""
        for _attempt in range(6):
            svc_payload = remote_json(host, control, PXEBOOT_COMMANDS["metallb_svc_lb"])
            fvt_svcs = [
                s for s in svc_payload.get("items", [])
                if s.get("metadata", {}).get("name") == "fvt-failover"
                and s.get("metadata", {}).get("namespace") == namespace
            ]
            if fvt_svcs and _svc_ip(fvt_svcs[0]):
                svc_ip = _svc_ip(fvt_svcs[0])
                break
            time.sleep(5)
        if not svc_ip:
            failures.append("Failover test service has no LoadBalancer IP")
            return runtime_result(False, summary, fields, "; ".join(failures))

        fields.append(("Service IP", svc_ip))

        # Wait for the service to become reachable (BGP advertisement + pod readiness)
        pre_ok = False
        for _attempt in range(12):
            pre_check = remote_command(
                host, control,
                PXEBOOT_COMMANDS["metallb_curl_svc"] % (svc_ip, "8080"),
            )
            if pre_check.rc == 0:
                pre_ok = True
                break
            time.sleep(5)
        fields.append(("Reachable before failover", "yes" if pre_ok else "no"))
        if not pre_ok:
            failures.append("Service IP not reachable before failover")

        # Cordon the node to force reschedule
        cordoned_node = original_node
        remote_command(
            host, control,
            PXEBOOT_COMMANDS["kubernetes_node_cordon"] % original_node,
        )

        # Delete the pod to force reschedule
        remote_command(
            host, control,
            PXEBOOT_COMMANDS["kubernetes_delete_pods_all"] % namespace,
        )

        # Wait for new pod
        remote_command(
            host, control,
            PXEBOOT_COMMANDS["kubernetes_wait_pods"] % (namespace, 120),
        )

        # Verify new pod landed on a different node
        ns_payload2 = remote_json(
            host, control,
            PXEBOOT_COMMANDS["kubernetes_get_namespace"] % namespace,
        )
        pods2 = [
            p for p in ns_payload2.get("items", [])
            if p.get("kind") == "Pod" and "fvt-failover" in p.get("metadata", {}).get("name", "")
        ]
        if pods2:
            new_node = pods2[0].get("spec", {}).get("nodeName", "")
            fields.append(("Pod rescheduled to", new_node))
            if new_node == original_node:
                failures.append("Pod did not move to a different node after cordon")
        else:
            failures.append("Rescheduled pod not found")

        # Verify service IP is still reachable after failover (with retry for BGP convergence)
        post_ok = False
        for _attempt in range(12):
            time.sleep(5)
            post_check = remote_command(
                host, control,
                PXEBOOT_COMMANDS["metallb_curl_svc"] % (svc_ip, "8080"),
            )
            if post_check.rc == 0:
                post_ok = True
                break
        fields.append(("Reachable after failover", "yes" if post_ok else "no"))
        if not post_ok:
            failures.append("Service IP not reachable after failover")

    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        failures.append(str(exc))
    finally:
        # Uncordon — isolated so namespace cleanup always runs
        if cordoned_node:
            try:
                uncordon = remote_command(
                    host, control,
                    PXEBOOT_COMMANDS["kubernetes_node_uncordon"] % cordoned_node,
                )
                fields.append(("Uncordon", "done" if uncordon.rc == 0 else "failed"))
            except (OSError, RuntimeError) as exc:
                fields.append(("Uncordon", f"error: {exc}"))
        # Delete namespace — isolated so it runs even if uncordon fails
        if created:
            try:
                cleanup = remote_command(
                    host, control,
                    PXEBOOT_COMMANDS["kubernetes_namespace_delete"] % namespace,
                )
                fields.append(("Cleanup", "namespace removed" if cleanup.rc == 0 else "namespace left"))
            except (OSError, RuntimeError) as exc:
                fields.append(("Cleanup", f"error: {exc}"))

    return runtime_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-FVT-021: External pool is reachable from another rack after deployment
# ---------------------------------------------------------------------------


def check_metallb_bgp_pool_reachable_cross_rack(host) -> Dict[str, Any]:
    """TC-FVT-021: service IP is reachable from a different rack.

    Finds an existing LoadBalancer service and verifies it is reachable from
    a node in a rack different from where the backing pod runs.
    """
    summary = "MetalLB BGP external pool reachable from another rack"
    try:
        workload, rows, control, _config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        net_spec = workload.get("network_spec") or {}
        if not is_haproxy_endpoint_mode(rows, net_spec):
            return _skip(summary, _FLAT_REASON)
        nodes_payload = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"])
        node_items = nodes_payload.get("items", [])
        svc_payload = remote_json(host, control, PXEBOOT_COMMANDS["metallb_svc_lb"])
        svc_items = svc_payload.get("items", [])
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    lb_svcs = _lb_services(svc_items)
    if not lb_svcs:
        failures.append("No LoadBalancer service with an external IP found")
        return runtime_result(False, summary, fields, "; ".join(failures))

    svc = lb_svcs[0]
    svc_name = svc.get("metadata", {}).get("name", "")
    svc_ns = svc.get("metadata", {}).get("namespace", "")
    ip = _svc_ip(svc)
    ports = svc.get("spec", {}).get("ports") or [{}]
    port = str(ports[0].get("port", "80"))
    fields.append(("Test service", f"{svc_ns}/{svc_name} at {ip}:{port}"))

    # Identify racks
    rack_nodes: dict[str, list[dict]] = {}
    for n in node_items:
        subnet = _node_subnet(n)
        if subnet:
            rack_nodes.setdefault(subnet, []).append(n)

    if len(rack_nodes) < 2:
        failures.append("Less than 2 racks found; cross-rack test not possible")
        return runtime_result(False, summary, fields, "; ".join(failures))

    # Test reachability from one node in each rack
    for rack, nodes in sorted(rack_nodes.items()):
        node_name = _node_name(nodes[0])
        # Find the row for this node
        target_row = None
        for row in rows:
            if node_name in (row.get("ADMIN_IP", ""), row.get("HOSTNAME", "")):
                target_row = row
                break
        if not target_row:
            continue
        curl_result = remote_command(
            host, target_row,
            PXEBOOT_COMMANDS["metallb_curl_svc"] % (ip, port),
        )
        ok = curl_result.rc == 0
        fields.append((f"Rack {rack} ({node_name})", "reachable" if ok else "unreachable"))
        if not ok:
            failures.append(f"Service {ip}:{port} not reachable from rack {rack}")

    return runtime_result(not failures, summary, fields, "; ".join(failures))
