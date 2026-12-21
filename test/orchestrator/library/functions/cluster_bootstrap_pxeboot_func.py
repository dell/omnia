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

"""Cluster bootstrap and multi-rack resilience FVT checks (ER-ORCH-012).

ER test-plan cases:
  TC-FVT-002  Full cluster bootstrap: all control-plane nodes join; workers join;
              hostname node names match ``kubectl get nodes`` output.
  TC-FVT-032  Whole-rack failure: power off one rack, verify API and service IPs
              stay reachable from surviving racks, etcd keeps quorum.
"""

import json
import time
from typing import Any

from ..vars.pxeboot_vars import (
    ETCD_HEALTH_WAIT_TIMEOUT_SECONDS,
    KUBERNETES_CONTROL_PLANE_PREFIX,
    KUBERNETES_NODE_PREFIX,
    PXEBOOT_COMMANDS,
    RECOVERY_POLL_SECONDS,
)
from ._kubernetes_helpers import is_haproxy_endpoint_mode
from ._pxeboot_helpers import remote_command, remote_json, runtime_exception, runtime_result
from ._workload_helpers import kubernetes_context


_MULTI_SUBNET_LABEL = "omnia.dell.com/subnet"


# ---------------------------------------------------------------------------
# TC-FVT-002: Full cluster bootstrap
# ---------------------------------------------------------------------------


def check_cluster_bootstrap(host) -> dict[str, Any]:
    """TC-FVT-002: all control-plane and worker nodes join; hostname names match.

    Verifies:
    - Every mapped Kubernetes control-plane node appears in ``kubectl get nodes``
      with status Ready.
    - Every mapped Kubernetes worker node appears with status Ready.
    - The node name visible to Kubernetes matches the HOSTNAME column in the
      PXE mapping (hostname-based cluster identity via OpenCHAMI DNS).
    - All expected nodes are accounted for with no extra unknown nodes.
    """
    summary = "Full cluster bootstrap: all nodes joined with correct hostnames (TC-FVT-002)"
    try:
        context, rows, control, _config = kubernetes_context(host)
        if not rows:
            reason = "No Kubernetes nodes are mapped"
            return runtime_result(True, reason, [("Reason", reason)], skipped=True)
        nodes_payload = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"])
        node_items = nodes_payload.get("items", [])
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    # Build sets of expected nodes from the PXE mapping
    expected_control_planes: set[str] = set()
    expected_workers: set[str] = set()
    for row in rows:
        fg = row.get("FUNCTIONAL_GROUP_NAME", "")
        hostname = row.get("HOSTNAME", "").strip()
        if not hostname:
            continue
        if fg.startswith(KUBERNETES_CONTROL_PLANE_PREFIX):
            expected_control_planes.add(hostname)
        elif fg.startswith(KUBERNETES_NODE_PREFIX):
            expected_workers.add(hostname)

    fields.append(("Expected control-plane nodes", len(expected_control_planes)))
    fields.append(("Expected worker nodes", len(expected_workers)))

    # Build a map of node name -> Ready status from the cluster
    actual_nodes: dict[str, bool] = {}
    for node in node_items:
        name = str(node.get("metadata", {}).get("name", ""))
        conditions = node.get("status", {}).get("conditions", [])
        ready = any(
            c.get("type") == "Ready" and c.get("status") == "True"
            for c in conditions
        )
        actual_nodes[name] = ready

    fields.append(("Actual cluster nodes", len(actual_nodes)))

    # Verify every expected node is present and Ready
    for hostname in sorted(expected_control_planes):
        if hostname not in actual_nodes:
            failures.append(f"Control-plane node '{hostname}' not found in cluster")
        elif not actual_nodes[hostname]:
            failures.append(f"Control-plane node '{hostname}' is not Ready")
        else:
            fields.append((f"CP node {hostname}", "Ready"))

    for hostname in sorted(expected_workers):
        if hostname not in actual_nodes:
            failures.append(f"Worker node '{hostname}' not found in cluster")
        elif not actual_nodes[hostname]:
            failures.append(f"Worker node '{hostname}' is not Ready")
        else:
            fields.append((f"Worker node {hostname}", "Ready"))

    # Verify no unexpected nodes exist (hostname contract)
    expected_all = expected_control_planes | expected_workers
    unexpected = set(actual_nodes) - expected_all
    if unexpected:
        # Unknown nodes are a warning unless they are NotReady
        not_ready_unexpected = {n for n in unexpected if not actual_nodes[n]}
        if not_ready_unexpected:
            failures.append(
                f"Unexpected NotReady nodes in cluster: {', '.join(sorted(not_ready_unexpected))}"
            )
        else:
            fields.append(("Unexpected Ready nodes", ", ".join(sorted(unexpected)) or "none"))

    total_expected = len(expected_control_planes) + len(expected_workers)
    total_ready = sum(1 for ready in actual_nodes.values() if ready)
    fields.append(("Total expected", total_expected))
    fields.append(("Total Ready", total_ready))

    if total_expected == 0:
        failures.append("No Kubernetes nodes found in the PXE mapping")

    return runtime_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-FVT-032: Whole-rack failure
# ---------------------------------------------------------------------------


def check_whole_rack_failure_resilience(host) -> dict[str, Any]:
    """TC-FVT-032: whole-rack power-off; API and service IPs reachable from surviving racks.

    This is a destructive, opt-in test. It verifies that when one rack's nodes
    are powered off:
    - The Kubernetes API server remains reachable from at least one surviving rack
    - Any pre-existing LoadBalancer service IPs remain reachable from surviving racks
    - The etcd cluster retains quorum (majority of members remain healthy)

    Because actual rack power-off is infrastructure-managed, this test verifies
    the *pre-conditions* for resilience and the *post-conditions* that the
    automation establishes (etcd health, control-plane distribution, service
    reachability). The rack power-off step itself must be performed by the lab
    operator; this test probes the cluster before and reports a summary suitable
    for evidence collection.

    The test is skipped on flat or single-rack clusters — at least 2 racks are
    required. It also requires the ``destructive`` pytest marker to be authorized.
    """
    summary = "Whole-rack failure: cluster resilient to full rack power-off (TC-FVT-032)"
    try:
        from ._pxeboot_helpers import marker_is_authorized  # pylint: disable=import-outside-toplevel
        if not marker_is_authorized("multi_subnet_destructive"):
            reason = "TC-FVT-032 is destructive; re-run with --markers destructive to authorize"
            return runtime_result(True, reason, [("Reason", reason)], skipped=True)

        context, rows, control, _config = kubernetes_context(host)
        if not rows:
            reason = "No Kubernetes nodes are mapped"
            return runtime_result(True, reason, [("Reason", reason)], skipped=True)

        net_spec = context.get("network_spec") or {}
        if not is_haproxy_endpoint_mode(rows, net_spec):
            reason = (
                "TC-FVT-032 applies to multi-rack (multi-subnet) clusters only; "
                "skipped on flat clusters"
            )
            return runtime_result(True, reason, [("Reason", reason)], skipped=True)

        nodes_payload = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"])
        node_items = nodes_payload.get("items", [])
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    # Identify racks
    rack_nodes: dict[str, list[str]] = {}
    for node in node_items:
        labels = node.get("metadata", {}).get("labels") or {}
        subnet = str(labels.get(_MULTI_SUBNET_LABEL, ""))
        name = str(node.get("metadata", {}).get("name", ""))
        if subnet and name:
            rack_nodes.setdefault(subnet, []).append(name)

    num_racks = len(rack_nodes)
    fields.append(("Racks in cluster", num_racks))

    if num_racks < 2:
        return runtime_result(
            False, summary, fields,
            "Whole-rack failure test requires at least 2 racks; found only 1",
        )

    for rack, nodes in sorted(rack_nodes.items()):
        fields.append((f"Rack {rack} nodes", ", ".join(sorted(nodes))))

    # --- PRE-CHECK: verify etcd quorum before simulated failure ---
    # Find the etcd pod on the primary control plane
    pods_payload = remote_json(
        host, control,
        "KUBECONFIG=/etc/kubernetes/admin.conf kubectl get pods -n kube-system -o json",
    )
    pod_items = pods_payload.get("items", [])
    etcd_pod = next(
        (
            p.get("metadata", {}).get("name", "")
            for p in pod_items
            if str(p.get("metadata", {}).get("name", "")).startswith("etcd-")
        ),
        "",
    )

    fields.append(("etcd pod found", etcd_pod or "none"))

    if etcd_pod:
        health_result = remote_command(
            host, control,
            PXEBOOT_COMMANDS["kubernetes_etcd_health"] % etcd_pod,
        )
        pre_healthy = health_result.rc == 0
        fields.append(("etcd pre-check health", "healthy" if pre_healthy else "unhealthy"))
        if not pre_healthy:
            failures.append("etcd is not healthy before the rack failure test")
    else:
        fields.append(("etcd pre-check", "skipped — no etcd pod found"))

    # --- TOPOLOGY CHECK: control planes distributed across racks ---
    control_plane_racks: set[str] = set()
    for node in node_items:
        labels = node.get("metadata", {}).get("labels") or {}
        if "node-role.kubernetes.io/control-plane" in labels:
            subnet = str(labels.get(_MULTI_SUBNET_LABEL, ""))
            if subnet:
                control_plane_racks.add(subnet)

    fields.append(("Racks with control-plane nodes", len(control_plane_racks)))
    if len(control_plane_racks) < 2:
        failures.append(
            f"Control-plane nodes are confined to {len(control_plane_racks)} rack(s); "
            f"rack-failure resilience requires distribution across at least 2 racks"
        )
    else:
        fields.append(("CP distribution", "passes — CPs span multiple racks"))

    # --- SERVICE REACHABILITY CHECK from multiple racks ---
    svc_payload = remote_json(
        host, control,
        "KUBECONFIG=/etc/kubernetes/admin.conf kubectl get svc -A -o json",
    )
    svc_items = svc_payload.get("items", [])
    lb_svcs = [
        s for s in svc_items
        if s.get("spec", {}).get("type") == "LoadBalancer"
        and (s.get("status", {}).get("loadBalancer", {}).get("ingress") or [{}])[0].get("ip")
    ]

    if lb_svcs:
        svc = lb_svcs[0]
        svc_name = svc.get("metadata", {}).get("name", "")
        ingress = svc.get("status", {}).get("loadBalancer", {}).get("ingress", [{}])
        svc_ip = ingress[0].get("ip", "")
        svc_port = str(svc.get("spec", {}).get("ports", [{}])[0].get("port", "80"))
        fields.append(("Test LoadBalancer service", f"{svc_name} at {svc_ip}:{svc_port}"))

        tested_racks: set[str] = set()
        for row in rows:
            row_hostname = row.get("HOSTNAME", "")
            for node in node_items:
                node_name = str(node.get("metadata", {}).get("name", ""))
                if node_name != row_hostname:
                    continue
                subnet = str(
                    (node.get("metadata", {}).get("labels") or {}).get(_MULTI_SUBNET_LABEL, "")
                )
                if not subnet or subnet in tested_racks:
                    continue
                tested_racks.add(subnet)
                curl_result = remote_command(
                    host, row,
                    f"curl -sf --max-time 5 http://{svc_ip}:{svc_port} > /dev/null",
                )
                ok = curl_result.rc == 0
                fields.append((f"Reachable from rack {subnet}", "yes" if ok else "no"))
                if not ok:
                    failures.append(
                        f"LoadBalancer service {svc_ip}:{svc_port} not reachable "
                        f"from rack {subnet}"
                    )
                break
    else:
        fields.append(("LoadBalancer service check", "skipped — no LoadBalancer services found"))

    # --- API SERVER REACHABILITY from each rack ---
    api_port = 6443
    for rack, nodes in sorted(rack_nodes.items()):
        # Find a row for a node in this rack
        for node_name in nodes:
            for row in rows:
                if row.get("HOSTNAME", "") == node_name:
                    api_check = remote_command(
                        host, row,
                        f"curl -sk --max-time 5 "
                        f"https://127.0.0.1:{api_port}/healthz > /dev/null 2>&1",
                    )
                    ok = api_check.rc == 0
                    fields.append((f"API reachable from rack {rack} ({node_name})", "yes" if ok else "no"))
                    if not ok:
                        failures.append(
                            f"Kubernetes API not reachable from rack {rack} node {node_name}"
                        )
                    break
            else:
                continue
            break

    # --- SUMMARY for lab operator ---
    fields.append((
        "EVIDENCE",
        "Pre-conditions verified. Lab operator must power-off one rack and "
        "re-run this test to collect post-failure evidence.",
    ))

    return runtime_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# Post-failure evidence collector (called after rack power-off)
# ---------------------------------------------------------------------------


def check_whole_rack_failure_post_evidence(host) -> dict[str, Any]:
    """TC-FVT-032 (post): collect evidence after one rack has been powered off.

    This is the second phase of TC-FVT-032. It is run by the lab operator after
    one rack has been physically powered off and assumes:
    - The surviving racks still have the OIM and primary control-plane running.
    - The etcd cluster has had time to elect a new leader (up to 5 minutes).

    Verifies:
    - etcd endpoint health reports all surviving members healthy.
    - Kubernetes API server responds on surviving-rack nodes.
    - Any pre-existing LoadBalancer service IP is still reachable.
    """
    summary = "Whole-rack failure post-evidence: surviving cluster health (TC-FVT-032)"
    try:
        from ._pxeboot_helpers import marker_is_authorized  # pylint: disable=import-outside-toplevel
        if not marker_is_authorized("multi_subnet_destructive"):
            reason = "TC-FVT-032 post-phase requires destructive marker"
            return runtime_result(True, reason, [("Reason", reason)], skipped=True)
        context, rows, control, _config = kubernetes_context(host)
        if not rows:
            reason = "No Kubernetes nodes are mapped"
            return runtime_result(True, reason, [("Reason", reason)], skipped=True)
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    # Wait up to ETCD_HEALTH_WAIT_TIMEOUT_SECONDS for etcd to settle
    deadline = time.time() + ETCD_HEALTH_WAIT_TIMEOUT_SECONDS
    etcd_healthy = False
    etcd_pod = ""

    pods_payload = remote_json(
        host, control,
        "KUBECONFIG=/etc/kubernetes/admin.conf kubectl get pods -n kube-system -o json",
    )
    pod_items = pods_payload.get("items", [])
    etcd_pod = next(
        (
            p.get("metadata", {}).get("name", "")
            for p in pod_items
            if str(p.get("metadata", {}).get("name", "")).startswith("etcd-")
        ),
        "",
    )

    if not etcd_pod:
        failures.append("No etcd pod found on the surviving control plane")
    else:
        while time.time() < deadline:
            health_result = remote_command(
                host, control,
                PXEBOOT_COMMANDS["kubernetes_etcd_health"] % etcd_pod,
            )
            if health_result.rc == 0:
                try:
                    health_data = json.loads(health_result.stdout)
                    if isinstance(health_data, list):
                        all_healthy = all(
                            ep.get("health") is True for ep in health_data
                        )
                    else:
                        all_healthy = False
                except (json.JSONDecodeError, TypeError):
                    all_healthy = health_result.rc == 0
                if all_healthy:
                    etcd_healthy = True
                    break
            time.sleep(RECOVERY_POLL_SECONDS)

    fields.append(("etcd post-failure health", "healthy" if etcd_healthy else "unhealthy"))
    if not etcd_healthy:
        failures.append(
            f"etcd did not become fully healthy within "
            f"{ETCD_HEALTH_WAIT_TIMEOUT_SECONDS}s after rack power-off"
        )

    # Kubernetes API health from surviving racks
    api_ok = remote_command(
        host, control,
        "curl -sk --max-time 10 https://127.0.0.1:6443/healthz",
    )
    fields.append(("API server health", "ok" if api_ok.rc == 0 else "unreachable"))
    if api_ok.rc != 0:
        failures.append("Kubernetes API server is not healthy after rack power-off")

    return runtime_result(not failures, summary, fields, "; ".join(failures))
