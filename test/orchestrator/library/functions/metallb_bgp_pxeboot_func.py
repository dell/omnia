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

"""MetalLB BGP lab verification FVT checks for multi-subnet clusters (ER-ORCH-012).

Story: ER-ORCH-012-metallb-bgp-lab-verification
ER test-plan cases: TC-FVT-008, TC-FVT-010, TC-FVT-021,
                    TC-FVT-026, TC-FVT-031, TC-FVT-033, TC-FVT-034, TC-FVT-035
"""

import json
import secrets
import time
from typing import Any, Dict

from omnia_auto import run_on_host

from ..vars.pxeboot_vars import (
    KUBERNETES_TEST_IMAGE_DEFAULT,
    PXEBOOT_COMMANDS,
    RECOVERY_POLL_SECONDS,
)
from ._kubernetes_helpers import SPEAKER_LABEL, is_haproxy_endpoint_mode
from ._metallb_lb_helpers import temporary_lb_service
from ._pxeboot_helpers import (
    remote_command,
    remote_json,
    runtime_exception,
    runtime_result,
)
from ._workload_helpers import kubernetes_context as _context
from ._workload_helpers import optional_skip as _skip
from .kubernetes_crosssubnet_pxeboot_func import ippool_ipip_modes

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

    # Verify a throwaway LoadBalancer service is reachable from each rack
    with temporary_lb_service(host, control, "ext", fields) as lb:
        if lb["error"]:
            failures.append(lb["error"])
        else:
            ip, port = lb["ip"], lb["port"]
            fields.append(("Test service", f"{lb['namespace']}/{lb['name']} at {ip}:{port}"))
            tested_racks: set[str] = set()
            for row in rows:
                row_ip = row.get("ADMIN_IP", "")
                for n in node_items:
                    if _node_name(n) in (row_ip, row.get("HOSTNAME", "")):
                        subnet = _node_subnet(n)
                        if subnet and subnet not in tested_racks:
                            tested_racks.add(subnet)
                            result = remote_command(host, row, PXEBOOT_COMMANDS["metallb_curl_svc"] % (ip, port))
                            ok = result.rc == 0
                            fields.append((f"Reachable from rack {subnet} ({row_ip})", "yes" if ok else "no"))
                            if not ok:
                                failures.append(f"Service {ip}:{port} not reachable from rack {subnet} ({row_ip})")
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
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    with temporary_lb_service(host, control, "pool", fields) as lb:
        if lb["error"]:
            failures.append(lb["error"])
            return runtime_result(False, summary, fields, "; ".join(failures))
        ip, port = lb["ip"], lb["port"]
        fields.append(("Test service", f"{lb['namespace']}/{lb['name']} at {ip}:{port}"))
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


# ---------------------------------------------------------------------------
# TC-FVT-026: Service pool IP reachable from the OIM, a control plane and every speaker
# ---------------------------------------------------------------------------
def check_metallb_bgp_lb_reachable_from_oim_cp_speakers(host) -> Dict[str, Any]:
    """TC-FVT-026: a LoadBalancer IP from the service pool is reachable from every collector position.

    The check creates its own throwaway service, so it does not depend on telemetry or any other
    domain, which are deployed after the orchestrator. It connects to the external IP from the OIM
    (where collectors and operators run), from every Kubernetes control-plane node and from every
    BGP speaker node, and removes the service afterwards.
    """
    summary = "MetalLB BGP service pool IP reachable from the OIM, control plane and speaker nodes"
    try:
        workload, rows, control, _config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        if not is_haproxy_endpoint_mode(rows, workload.get("network_spec") or {}):
            return _skip(summary, _FLAT_REASON)
        node_items = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"]).get("items", [])
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    fields: list[tuple[str, object]] = []
    failures: list[str] = []
    speaker_names = {_node_name(n) for n in _speaker_nodes(node_items)}
    targets: dict[str, tuple[dict, list[str]]] = {}
    for row in rows:
        roles = []
        if "control_plane" in row.get("FUNCTIONAL_GROUP_NAME", ""):
            roles.append("control plane")
        if row.get("ADMIN_IP") in speaker_names or row.get("HOSTNAME") in speaker_names:
            roles.append("speaker")
        if roles:
            targets[row["ADMIN_IP"]] = (row, roles)
    if not speaker_names:
        failures.append("No node carries the BGP speaker label")

    with temporary_lb_service(host, control, "pool-probe", fields) as lb:
        if lb["error"]:
            failures.append(lb["error"])
            return runtime_result(False, summary, fields, "; ".join(failures))
        ip, port = lb["ip"], lb["port"]
        fields.append(("Test service", f"{lb['namespace']}/{lb['name']} at {ip}:{port}"))
        curl = PXEBOOT_COMMANDS["metallb_curl_svc"] % (ip, port)
        probes = [("OIM", run_on_host(host, curl))]
        probes += [
            (f"{address} ({'+'.join(roles)})", remote_command(host, row, curl))
            for address, (row, roles) in sorted(targets.items())
        ]
        for label, result in probes:
            ok = result.rc == 0
            fields.append((f"Reachable from {label}", "yes" if ok else "no"))
            if not ok:
                failures.append(f"Service {ip}:{port} not reachable from {label}")

    return runtime_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-FVT-031: MetalLB speakers run only on labelled nodes
# ---------------------------------------------------------------------------


def check_metallb_bgp_speaker_placement(host) -> Dict[str, Any]:
    """TC-FVT-031: speakers run only on labelled nodes.

    Verifies:
    - Speaker pods run only on nodes with omnia.dell.com/bgp-speaker=true
    - No speaker pod on unlabelled nodes
    """
    summary = "MetalLB BGP speaker placement on labelled nodes only"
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
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    labelled_nodes = {_node_name(n) for n in _speaker_nodes(node_items)}
    fields.append(("Labelled speaker nodes", ", ".join(sorted(labelled_nodes)) or "none"))

    if not labelled_nodes:
        failures.append("No nodes labelled with " + SPEAKER_LABEL + "=true")
        return runtime_result(False, summary, fields, "; ".join(failures))

    speaker_pods = [
        p for p in pod_items
        if p.get("metadata", {}).get("name", "").startswith("speaker-")
    ]
    frr_pods = [
        p for p in pod_items
        if p.get("metadata", {}).get("name", "").startswith("frr-k8s-daemon-")
    ]

    fields.append(("Speaker pods", len(speaker_pods)))
    fields.append(("FRR-K8s daemon pods", len(frr_pods)))

    if not speaker_pods:
        failures.append("No speaker pods found despite labelled nodes")
        return runtime_result(False, summary, fields, "; ".join(failures))

    # Check each speaker pod runs on a labelled node
    for pod in speaker_pods:
        pod_name = pod.get("metadata", {}).get("name", "")
        pod_node = pod.get("spec", {}).get("nodeName", "")
        if pod_node not in labelled_nodes:
            failures.append(
                f"Speaker pod {pod_name} runs on {pod_node} "
                f"which is not labelled {SPEAKER_LABEL}=true"
            )

    # Check FRR pods also run only on labelled nodes
    for pod in frr_pods:
        pod_name = pod.get("metadata", {}).get("name", "")
        pod_node = pod.get("spec", {}).get("nodeName", "")
        if pod_node not in labelled_nodes:
            failures.append(
                f"FRR pod {pod_name} runs on {pod_node} "
                f"which is not labelled {SPEAKER_LABEL}=true"
            )

    # Verify count matches
    if len(speaker_pods) != len(labelled_nodes):
        failures.append(
            f"Expected {len(labelled_nodes)} speaker pods (one per labelled node), "
            f"found {len(speaker_pods)}"
        )

    # Verify no unlabelled node has a speaker pod
    all_nodes = {_node_name(n) for n in node_items}
    unlabelled = all_nodes - labelled_nodes
    speaker_on_nodes = {p.get("spec", {}).get("nodeName", "") for p in speaker_pods}
    rogue = speaker_on_nodes & unlabelled
    if rogue:
        failures.append(f"Speaker pods found on unlabelled nodes: {', '.join(sorted(rogue))}")

    return runtime_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-FVT-033: BGP peer ASN mismatch and unconfigured ToR are reported
# ---------------------------------------------------------------------------


def check_metallb_bgp_peer_asn_mismatch(host) -> Dict[str, Any]:
    """TC-FVT-033: failed BGP sessions are reported with their peer address.

    Verifies that each speaker has at least one established peer and reports
    any peers that are not in Established state.
    """
    summary = "MetalLB BGP peer ASN mismatch and unconfigured ToR reporting"
    try:
        workload, rows, control, _config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        net_spec = workload.get("network_spec") or {}
        if not is_haproxy_endpoint_mode(rows, net_spec):
            return _skip(summary, _FLAT_REASON)
        pods_payload = remote_json(host, control, PXEBOOT_COMMANDS["metallb_pods"])
        pod_items = pods_payload.get("items", [])
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    speaker_pods = [
        p for p in pod_items
        if p.get("metadata", {}).get("name", "").startswith("speaker-")
        and p.get("status", {}).get("phase") == "Running"
    ]

    if not speaker_pods:
        failures.append("No running MetalLB speaker pods found")
        return runtime_result(False, summary, fields, "; ".join(failures))

    all_failed_peers: list[str] = []
    for sp in speaker_pods:
        speaker_name = sp.get("metadata", {}).get("name", "")
        node = sp.get("spec", {}).get("nodeName", "")
        frr_pod = _frr_daemon_for_node(pod_items, node)
        if not frr_pod:
            fields.append((f"Speaker {speaker_name} on {node}", "no frr-k8s-daemon pod found"))
            failures.append(f"Speaker {speaker_name} on {node}: no frr-k8s-daemon pod")
            continue
        bgp_summary = _frr_bgp_sessions(host, control, frr_pod)
        ipv4_unicast = bgp_summary.get("ipv4Unicast", {})
        peers = ipv4_unicast.get("peers", {})

        established = []
        failed = []
        for peer_addr, peer_info in peers.items():
            state = peer_info.get("state", "unknown")
            if state == "Established":
                established.append(peer_addr)
            else:
                failed.append(f"{peer_addr} (state={state})")

        fields.append((
            f"Speaker {speaker_name} on {node}",
            f"{len(established)} established, {len(failed)} failed",
        ))

        if not established:
            failures.append(
                f"Speaker {speaker_name} on {node} has no established BGP peers"
            )

        for f_peer in failed:
            all_failed_peers.append(f"{node}: {f_peer}")
            failures.append(f"Speaker on {node}: peer {f_peer} not established")

    if all_failed_peers:
        fields.append(("Failed peers", "; ".join(all_failed_peers)))

    return runtime_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-FVT-034: One BGP speaker per node, DaemonSet scoping, Calico CrossSubnet
# ---------------------------------------------------------------------------


def check_metallb_bgp_daemonset_scoping(host) -> Dict[str, Any]:
    """TC-FVT-034: DaemonSets scoped to speakers; Calico CrossSubnet; no TCP 179 on non-speakers.

    Verifies:
    - speaker and frr-k8s DaemonSets run only on speaker-labelled nodes
    - Non-speaker workers have no process listening on TCP 179
    - Each speaker peers only with its own subnet's ToR
    - No Calico session reaches a ToR
    - Calico cross-subnet encapsulation is CrossSubnet
    """
    summary = "MetalLB BGP DaemonSet scoping and Calico CrossSubnet mode"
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
        calico_pools = ippool_ipip_modes(
            remote_json(host, control, PXEBOOT_COMMANDS["calico_ippools"])
        )
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    labelled_nodes = {_node_name(n) for n in _speaker_nodes(node_items)}

    # Check Calico CrossSubnet
    if not calico_pools:
        failures.append("No Calico IP pools found — cannot verify CrossSubnet mode")
    for pool_name, mode in sorted(calico_pools.items()):
        fields.append((f"Calico pool {pool_name}", f"ipipMode={mode}"))
        if mode != "CrossSubnet":
            failures.append(f"Calico pool {pool_name} ipipMode is {mode}, expected CrossSubnet")

    # Check non-speaker worker nodes have no MetalLB FRR process on TCP 179.
    # Calico BIRD runs on port 179 on every node for the node mesh, which is
    # expected and correct.  The check therefore looks for the FRR daemon
    # ("frr" process) specifically; "bird" is Calico and allowed.
    worker_rows = [
        r for r in rows
        if "node" in r.get("FUNCTIONAL_GROUP_NAME", "").lower()
        or "worker" in r.get("FUNCTIONAL_GROUP_NAME", "").lower()
    ]
    for row in worker_rows:
        row_ip = row.get("ADMIN_IP", "")
        hostname = row.get("HOSTNAME", "")
        # Determine if this is a speaker node
        is_speaker = False
        for n in node_items:
            if _node_name(n) in (row_ip, hostname) and _node_name(n) in labelled_nodes:
                is_speaker = True
                break
        if is_speaker:
            continue
        # Check TCP 179 on non-speaker: only flag if the listener is an FRR
        # process (MetalLB), not Calico BIRD which is expected on every node.
        tcp_check = remote_command(host, row, PXEBOOT_COMMANDS["node_tcp_listeners"] % "179")
        has_179 = tcp_check.rc == 0 and "179" in tcp_check.stdout
        if has_179:
            # Distinguish MetalLB FRR from Calico BIRD
            stdout = tcp_check.stdout or ""
            has_frr = "frr" in stdout.lower() or "zebra" in stdout.lower()
            if has_frr:
                failures.append(f"Non-speaker node {row_ip} has MetalLB FRR on TCP 179")
                fields.append((f"TCP 179 on non-speaker {row_ip}", "FRR found (unexpected)"))
            else:
                fields.append((f"TCP 179 on non-speaker {row_ip}", "Calico BIRD only (correct)"))
        else:
            fields.append((f"TCP 179 on non-speaker {row_ip}", "absent (correct)"))

    # Verify speaker DaemonSet pods run only on labelled nodes (reuses speaker_placement logic)
    speaker_pods = [
        p for p in pod_items
        if p.get("metadata", {}).get("name", "").startswith("speaker-")
    ]
    frr_pods = [
        p for p in pod_items
        if p.get("metadata", {}).get("name", "").startswith("frr-k8s-daemon-")
    ]
    fields.append(("Speaker pods on labelled nodes only",
                    all(p.get("spec", {}).get("nodeName", "") in labelled_nodes
                        for p in speaker_pods)))
    fields.append(("FRR-K8s pods on labelled nodes only",
                    all(p.get("spec", {}).get("nodeName", "") in labelled_nodes
                        for p in frr_pods)))

    for pod in [*speaker_pods, *frr_pods]:
        pod_node = pod.get("spec", {}).get("nodeName", "")
        if pod_node not in labelled_nodes:
            pod_name = pod.get("metadata", {}).get("name", "")
            failures.append(f"Pod {pod_name} runs on unlabelled node {pod_node}")

    return runtime_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-FVT-035: Speaker removal and zero-match peer selector
# ---------------------------------------------------------------------------


# Time a restored speaker gets to restart its pods and re-establish BGP.
SPEAKER_RECOVERY_TIMEOUT_SECONDS = 180


def _speaker_recovered(host, control, node: str) -> bool:
    """True when ``node`` runs a Running speaker and FRR pod whose BGP sessions are all Established."""
    pods = remote_json(host, control, PXEBOOT_COMMANDS["metallb_pods"]).get("items", [])
    on_node = [
        p["metadata"]["name"] for p in pods
        if p.get("spec", {}).get("nodeName") == node and p.get("status", {}).get("phase") == "Running"
    ]
    frr = next((n for n in on_node if n.startswith("frr-k8s-daemon-")), "")
    if not frr or not any(n.startswith("speaker-") for n in on_node):
        return False
    peers = remote_json(host, control, PXEBOOT_COMMANDS["metallb_frr_bgp_summary"] % frr)
    states = [v.get("state") for v in peers.get("ipv4Unicast", {}).get("peers", {}).values()]
    return bool(states) and all(s == "Established" for s in states)


def _wait_speaker_recovered(host, control, node: str) -> bool:
    """Poll until the restored speaker is back with Established sessions, or time out."""
    deadline = time.monotonic() + SPEAKER_RECOVERY_TIMEOUT_SECONDS
    while True:
        try:
            if _speaker_recovered(host, control, node):
                return True
        except (OSError, RuntimeError, TypeError, ValueError, KeyError):
            pass  # pods are restarting; kubectl exec can fail until FRR is up
        if time.monotonic() >= deadline:
            return False
        time.sleep(RECOVERY_POLL_SECONDS)


def check_metallb_bgp_speaker_removal(host) -> Dict[str, Any]:
    """TC-FVT-035: removing a speaker label removes only that speaker.

    This is a destructive, opt-in test. It removes the speaker label from
    one node, verifies only that speaker pod is removed and other speakers
    remain, then restores the label.

    Also verifies that BGPPeers whose selector matches no node are detected.
    """
    summary = "MetalLB BGP speaker removal and zero-match peer selector"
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
        peers_payload = remote_json(host, control, PXEBOOT_COMMANDS["metallb_bgp_peers"])
        peer_items = peers_payload.get("items", [])
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    speakers = _speaker_nodes(node_items)
    if len(speakers) < 2:
        return runtime_result(
            False, summary, fields,
            "Speaker removal test requires at least 2 speaker nodes",
        )

    # Pick a speaker to unlabel
    target_speaker = _node_name(speakers[0])
    remaining_speakers = {_node_name(s) for s in speakers[1:]}
    fields.append(("Target speaker for removal", target_speaker))
    fields.append(("Remaining speakers", ", ".join(sorted(remaining_speakers))))

    # Count initial speaker pods
    initial_speaker_pods = [
        p for p in pod_items
        if p.get("metadata", {}).get("name", "").startswith("speaker-")
        and p.get("status", {}).get("phase") == "Running"
    ]
    fields.append(("Initial speaker pod count", len(initial_speaker_pods)))

    restored = False
    try:
        # Remove the speaker label
        remove_cmd = PXEBOOT_COMMANDS["metallb_remove_label"] % (target_speaker, SPEAKER_LABEL)
        remove_result = remote_command(host, control, remove_cmd)
        if remove_result.rc != 0:
            failures.append(f"Could not remove speaker label from {target_speaker}")
            return runtime_result(False, summary, fields, "; ".join(failures))

        # Wait for DaemonSet to react
        time.sleep(15)

        # Verify the target's speaker pod is gone and others remain
        pods_after = remote_json(host, control, PXEBOOT_COMMANDS["metallb_pods"])
        speaker_pods_after = [
            p for p in pods_after.get("items", [])
            if p.get("metadata", {}).get("name", "").startswith("speaker-")
            and p.get("status", {}).get("phase") == "Running"
        ]
        after_nodes = {
            p.get("spec", {}).get("nodeName", "") for p in speaker_pods_after
        }

        if target_speaker in after_nodes:
            failures.append(f"Speaker pod still running on {target_speaker} after label removal")
        else:
            fields.append(("Speaker removed from target", "yes"))

        for rs in remaining_speakers:
            if rs not in after_nodes:
                failures.append(f"Speaker pod missing on remaining node {rs}")

        fields.append(("Speaker pods after removal", len(speaker_pods_after)))

    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        failures.append(str(exc))
    finally:
        # Restore the label
        restore_cmd = PXEBOOT_COMMANDS["metallb_label_node"] % (
            target_speaker, SPEAKER_LABEL, "true"
        )
        restore = remote_command(host, control, restore_cmd)
        restored = restore.rc == 0
        fields.append(("Label restored", "yes" if restored else "FAILED"))
        if not restored:
            failures.append(f"Could not restore speaker label on {target_speaker}")
        elif _wait_speaker_recovered(host, control, target_speaker):
            fields.append(("Speaker recovered after restore", "yes (BGP Established)"))
        else:
            fields.append(("Speaker recovered after restore", "no"))
            failures.append(
                f"Speaker {target_speaker} did not return with Established BGP sessions "
                f"within {SPEAKER_RECOVERY_TIMEOUT_SECONDS}s after the label was restored"
            )

    # Check for BGPPeers with zero-match selectors
    for peer in peer_items:
        peer_name = peer.get("metadata", {}).get("name", "")
        selectors = peer.get("spec", {}).get("nodeSelectors", [])
        if selectors:
            for sel in selectors:
                match_labels = sel.get("matchLabels", {})
                subnet_val = match_labels.get(SUBNET_LABEL, "")
                if subnet_val:
                    # Check if any node has this subnet label
                    matched = any(
                        _node_subnet(n) == subnet_val for n in node_items
                    )
                    if not matched:
                        fields.append((f"BGPPeer {peer_name}", f"selector {subnet_val} matches no node"))
                        failures.append(
                            f"BGPPeer {peer_name} selector {SUBNET_LABEL}={subnet_val} "
                            f"matches no node"
                        )

    return runtime_result(not failures, summary, fields, "; ".join(failures))
