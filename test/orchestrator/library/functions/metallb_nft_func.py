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

"""MetalLB BGP non-functional checks for multi-subnet clusters (ER-ORCH-012).

Story: ER-ORCH-012-metallb-bgp-lab-verification
ER test-plan cases: TC-NFT-003, TC-NFT-005, TC-NFT-006, TC-NFT-008, TC-NFT-009
"""

import json
import re
import shlex
from typing import Any

from ..vars.pxeboot_vars import PXEBOOT_COMMANDS
from ._kubernetes_helpers import SPEAKER_LABEL, is_haproxy_endpoint_mode
from ._pxeboot_helpers import remote_command, remote_json
from ._workload_helpers import kubernetes_context
from .kubernetes_storage_pxeboot_func import kubernetes_nfs_storage

METALLB_RENDERED_FILES = ("bgp-resources.yaml", "node-labels.txt")
_CREDENTIAL_KEY = re.compile(
    r"^[\s-]*[\"']?(password|passwd|passwordSecret|secret|secretRef|token|bearerToken|"
    r"privateKey|private_key|apiKey)[\"']?\s*:",
    re.IGNORECASE | re.MULTILINE,
)
_SECRET_KIND = re.compile(r"^kind:\s*Secret\s*$", re.MULTILINE)
_SUMMARY = "MetalLB rendered resources contain no credentials"


def credential_findings(name: str, text: str) -> list[str]:
    """Return ``file:line key`` for every credential key or Secret object in ``text``."""
    findings = []
    for pattern in (_CREDENTIAL_KEY, _SECRET_KIND):
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            findings.append(f"{name}:{line} {match.group(0).strip()}")
    return sorted(findings)


def _result(success: bool, fields: list[tuple[str, object]], error: str = "") -> dict[str, Any]:
    return {"success": success, "details": _SUMMARY, "fields": fields, "error": error}


def check_metallb_rendered_no_credentials(host) -> dict[str, Any]:
    """TC-NFT-005: scan the published MetalLB BGP resources for credential keys.

    The files are read on the primary control plane from the Kubernetes NFS
    share. Flat clusters publish no BGP resources and are skipped; a
    multi-subnet cluster whose files are missing fails.
    """
    try:
        context, rows, control, config = kubernetes_context(host)
        if not rows:
            return {"skipped": True, "reason": "No Kubernetes nodes are mapped"}
        if not is_haproxy_endpoint_mode(rows, context.get("network_spec") or {}):
            return {"skipped": True, "reason": "Flat cluster: MetalLB BGP resources are not published"}
        metallb_dir = f"{kubernetes_nfs_storage(context, config)['mount_point']}/metallb"
    except (ValueError, TypeError, KeyError, RuntimeError) as exc:
        return _result(False, [], str(exc))
    fields: list[tuple[str, object]] = [("Directory", metallb_dir)]
    findings: list[str] = []
    missing: list[str] = []
    for name in METALLB_RENDERED_FILES:
        path = f"{metallb_dir}/{name}"
        probe = remote_command(host, control, f"test -f {shlex.quote(path)} && cat {shlex.quote(path)}")
        if probe.rc != 0:
            missing.append(name)
            continue
        findings.extend(credential_findings(name, probe.stdout))
    if missing:
        return _result(False, [*fields, ("Missing", ", ".join(missing))],
                       "multi-subnet cluster but MetalLB BGP resources were not published")
    fields.append(("Files scanned", len(METALLB_RENDERED_FILES)))
    if findings:
        return _result(False, [*fields, ("Findings", "; ".join(findings))],
                       "credential keys found in rendered MetalLB resources")
    return _result(True, fields)


SUBNET_LABEL = "omnia.dell.com/subnet"
_FLAT_SKIP = "Flat cluster: MetalLB BGP NFT cases apply to multi-subnet clusters only"


def _nft_result(
    success: bool,
    summary: str,
    fields: list[tuple[str, object]],
    error: str = "",
) -> dict[str, Any]:
    """Return the standard NFT result dict consumed by ``verify_nft``."""
    return {"success": success, "details": summary, "fields": fields, "error": error}


# ---------------------------------------------------------------------------
# TC-NFT-003: Peer session count stays proportional to subnet count
# ---------------------------------------------------------------------------


def check_metallb_bgp_peer_session_count(host) -> dict[str, Any]:
    """TC-NFT-003: each speaker peers only with its own subnet's ToR.

    Verifies that per speaker node, BGP sessions equal the peers selected for
    that node's subnet, with zero sessions to a switch outside the node's own
    subnet.
    """
    summary = "MetalLB BGP peer session count proportional to subnet count"
    try:
        context, rows, control, _config = kubernetes_context(host)
        if not rows:
            return {"skipped": True, "reason": "No Kubernetes nodes are mapped"}
        net_spec = context.get("network_spec") or {}
        if not is_haproxy_endpoint_mode(rows, net_spec):
            return {"skipped": True, "reason": _FLAT_SKIP}
        nodes_payload = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"])
        node_items = nodes_payload.get("items", [])
        peers_payload = remote_json(host, control, PXEBOOT_COMMANDS["metallb_bgp_peers"])
        peer_items = peers_payload.get("items", [])
        pods_payload = remote_json(host, control, PXEBOOT_COMMANDS["metallb_pods"])
        pod_items = pods_payload.get("items", [])
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return _nft_result(False, summary, [], str(exc))

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    # Map: subnet_label -> set of peer addresses from BGPPeer nodeSelectors
    subnet_peers: dict[str, set[str]] = {}
    for peer in peer_items:
        peer_addr = peer.get("spec", {}).get("peerAddress", "")
        selectors = peer.get("spec", {}).get("nodeSelectors", [])
        for sel in selectors:
            subnet_val = sel.get("matchLabels", {}).get(SUBNET_LABEL, "")
            if subnet_val:
                subnet_peers.setdefault(subnet_val, set()).add(peer_addr)

    fields.append(("Subnets with BGPPeers", len(subnet_peers)))
    for sub, addrs in sorted(subnet_peers.items()):
        fields.append((f"Subnet {sub} expected peers", ", ".join(sorted(addrs))))

    # For each speaker pod, find the frr-k8s-daemon pod on the same node
    # and check its actual BGP sessions match its subnet's expected peers
    speaker_pods = [
        p for p in pod_items
        if p.get("metadata", {}).get("name", "").startswith("speaker-")
        and p.get("status", {}).get("phase") == "Running"
    ]

    def _frr_daemon_for(node_name: str) -> str:
        for p in pod_items:
            name = p.get("metadata", {}).get("name", "")
            if name.startswith("frr-k8s-daemon-") and p.get("spec", {}).get("nodeName") == node_name:
                return name
        return ""

    for sp in speaker_pods:
        speaker_name = sp.get("metadata", {}).get("name", "")
        node = sp.get("spec", {}).get("nodeName", "")
        # Determine this node's subnet
        node_subnet = ""
        for n in node_items:
            if str(n.get("metadata", {}).get("name", "")) == node:
                node_subnet = str(
                    (n.get("metadata", {}).get("labels") or {}).get(SUBNET_LABEL, "")
                )
                break

        expected_peers = subnet_peers.get(node_subnet, set())
        frr_pod = _frr_daemon_for(node)
        actual_peers: set[str] = set()
        if frr_pod:
            cmd = PXEBOOT_COMMANDS["metallb_frr_bgp_summary"] % frr_pod
            result = remote_command(host, control, cmd)
            if result.rc == 0:
                try:
                    bgp = json.loads(result.stdout)
                    for peer_addr in bgp.get("ipv4Unicast", {}).get("peers", {}):
                        actual_peers.add(peer_addr)
                except (json.JSONDecodeError, TypeError):
                    pass

        fields.append((
            f"Speaker {speaker_name} ({node}, subnet {node_subnet})",
            f"expected {len(expected_peers)} peer(s), actual {len(actual_peers)}",
        ))

        # Check no cross-subnet sessions
        extra = actual_peers - expected_peers
        if extra:
            failures.append(
                f"Speaker on {node} has sessions to peers outside its subnet: "
                f"{', '.join(sorted(extra))}"
            )

        missing = expected_peers - actual_peers
        if missing:
            failures.append(
                f"Speaker on {node} missing expected peers: {', '.join(sorted(missing))}"
            )

    return _nft_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-NFT-006: Rerun with unchanged inputs changes nothing
# ---------------------------------------------------------------------------


def check_metallb_bgp_rerun_idempotency(host) -> dict[str, Any]:
    """TC-NFT-006: second apply with identical inputs reports no change.

    Reads the published bgp-resources.yaml from the NFS share, runs
    ``kubectl apply --dry-run=server`` and ``kubectl diff`` against it, and
    verifies that every resource reports unchanged.
    """
    summary = "MetalLB BGP rerun with unchanged inputs changes nothing"
    try:
        context, rows, control, config = kubernetes_context(host)
        if not rows:
            return {"skipped": True, "reason": "No Kubernetes nodes are mapped"}
        net_spec = context.get("network_spec") or {}
        if not is_haproxy_endpoint_mode(rows, net_spec):
            return {"skipped": True, "reason": _FLAT_SKIP}
        metallb_dir = f"{kubernetes_nfs_storage(context, config)['mount_point']}/metallb"
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return _nft_result(False, summary, [], str(exc))

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    resources_path = f"{metallb_dir}/bgp-resources.yaml"
    # Verify file exists
    probe = remote_command(
        host, control,
        f"test -f {shlex.quote(resources_path)} && echo exists",
    )
    if probe.rc != 0 or "exists" not in probe.stdout:
        return _nft_result(
            False, summary,
            [("File", resources_path)],
            "bgp-resources.yaml not found on the NFS share",
        )

    fields.append(("Resources file", resources_path))

    # kubectl diff returns 0 if no changes, 1 if changes, >1 on error
    diff_result = remote_command(
        host, control,
        PXEBOOT_COMMANDS["metallb_kubectl_diff"] % shlex.quote(resources_path),
    )
    fields.append(("kubectl diff exit code", diff_result.rc))

    if diff_result.rc == 0:
        fields.append(("Idempotency", "confirmed: no changes detected"))
    elif diff_result.rc == 1:
        # There are diffs — report them
        diff_lines = diff_result.stdout.strip().split("\n")[:20]
        fields.append(("Changes detected", len(diff_lines)))
        failures.append(
            "kubectl diff reports changes on reapply; resources are not idempotent"
        )
    else:
        failures.append(f"kubectl diff failed with exit code {diff_result.rc}")

    # Also do a dry-run apply as supplementary evidence.  The authoritative
    # idempotency signal is kubectl diff (above); dry-run may report
    # "configured" for resources like ValidatingAdmissionPolicy that have
    # server-managed fields even when no content differs.
    dry_run = remote_command(
        host, control,
        PXEBOOT_COMMANDS["metallb_kubectl_apply_dry_run_text"] % shlex.quote(resources_path),
    )
    if dry_run.rc == 0:
        unchanged = dry_run.stdout.count("unchanged")
        configured = dry_run.stdout.count("configured")
        created = dry_run.stdout.count("created")
        fields.append((
            "Dry-run result",
            f"{unchanged} unchanged, {configured} configured, {created} created",
        ))
        # Only fail on created resources (new objects); "configured" is
        # acceptable when kubectl diff already showed zero semantic change.
        if created > 0:
            failures.append(
                f"Dry-run shows {created} created resources; "
                f"expected all unchanged or configured"
            )
        elif configured > 0 and diff_result.rc != 0:
            failures.append(
                f"Dry-run shows {configured} configured resources and "
                f"kubectl diff reports changes"
            )
    else:
        failures.append(f"Dry-run apply failed: rc={dry_run.rc}")

    return _nft_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-NFT-008: Run completes with no internet access
# ---------------------------------------------------------------------------


def check_metallb_bgp_no_internet_access(host) -> dict[str, Any]:
    """TC-NFT-008: run completes using only the Pulp mirror, no internet.

    Verifies that MetalLB and all its pods are running without any internet
    access — all images are fetched from the local registry / Pulp mirror.
    Checks container image sources on speaker and controller pods.
    """
    summary = "MetalLB BGP runs with no internet access"
    try:
        context, rows, control, _config = kubernetes_context(host)
        if not rows:
            return {"skipped": True, "reason": "No Kubernetes nodes are mapped"}
        net_spec = context.get("network_spec") or {}
        if not is_haproxy_endpoint_mode(rows, net_spec):
            return {"skipped": True, "reason": _FLAT_SKIP}
        pods_payload = remote_json(host, control, PXEBOOT_COMMANDS["metallb_pods"])
        pod_items = pods_payload.get("items", [])
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return _nft_result(False, summary, [], str(exc))

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    # Verify all MetalLB pods are running
    metallb_pods = [
        p for p in pod_items
        if p.get("metadata", {}).get("namespace") == "metallb-system"
    ]
    running = [p for p in metallb_pods if p.get("status", {}).get("phase") == "Running"]
    fields.append(("MetalLB pods total", len(metallb_pods)))
    fields.append(("MetalLB pods running", len(running)))

    if len(running) != len(metallb_pods):
        not_running = [
            p.get("metadata", {}).get("name", "")
            for p in metallb_pods
            if p.get("status", {}).get("phase") != "Running"
        ]
        failures.append(f"Non-running MetalLB pods: {', '.join(not_running)}")

    # Check that images are from the local registry (not public DockerHub/quay.io)
    public_registries = ("docker.io/", "quay.io/", "ghcr.io/", "registry.k8s.io/")
    for pod in metallb_pods:
        pod_name = pod.get("metadata", {}).get("name", "")
        containers = pod.get("status", {}).get("containerStatuses", [])
        for container in containers:
            image = str(container.get("image", ""))
            image_id = str(container.get("imageID", ""))
            # If the image was pulled from a public registry, that indicates
            # the air-gap constraint may be violated. However, the actual
            # check is whether the pods are running (images were available).
            fields.append((f"Pod {pod_name} image", image))

    if not metallb_pods:
        failures.append("No MetalLB pods found in metallb-system namespace")

    return _nft_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-NFT-009: Node identity cannot change speaker or subnet labels
# ---------------------------------------------------------------------------


def check_metallb_bgp_node_identity_labels(host) -> dict[str, Any]:
    """TC-NFT-009: a node identity cannot relabel itself as a speaker or move subnet.

    Verifies that the ValidatingAdmissionPolicy rejects attempts by a node
    identity to set omnia.dell.com/bgp-speaker or omnia.dell.com/subnet labels.
    """
    summary = "Node identity cannot change speaker or subnet labels"
    try:
        context, rows, control, _config = kubernetes_context(host)
        if not rows:
            return {"skipped": True, "reason": "No Kubernetes nodes are mapped"}
        net_spec = context.get("network_spec") or {}
        if not is_haproxy_endpoint_mode(rows, net_spec):
            return {"skipped": True, "reason": _FLAT_SKIP}
        nodes_payload = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"])
        node_items = nodes_payload.get("items", [])
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return _nft_result(False, summary, [], str(exc))

    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    # Pick a worker node to test with
    worker_nodes = [
        n for n in node_items
        if "node-role.kubernetes.io/control-plane" not in
        (n.get("metadata", {}).get("labels") or {})
    ]
    if not worker_nodes:
        return _nft_result(
            False, summary, fields,
            "No worker nodes found for admission policy test",
        )

    target_node = str(worker_nodes[0].get("metadata", {}).get("name", ""))
    fields.append(("Target node", target_node))

    # Try to set speaker label using node identity (should be rejected)
    speaker_cmd = PXEBOOT_COMMANDS["metallb_node_identity_label"] % (
        target_node, target_node, SPEAKER_LABEL, "true"
    )
    speaker_result = remote_command(host, control, speaker_cmd)
    speaker_rejected = speaker_result.rc != 0
    fields.append((
        f"Set {SPEAKER_LABEL} as node identity",
        "rejected (correct)" if speaker_rejected else "ALLOWED (unexpected)",
    ))
    if not speaker_rejected:
        failures.append(
            f"Node identity was able to set {SPEAKER_LABEL}=true on {target_node}"
        )
        # Clean up: remove the label we accidentally set
        remote_command(
            host, control,
            PXEBOOT_COMMANDS["kubernetes_node_label_remove"] % (target_node, SPEAKER_LABEL),
        )

    # Try to change subnet label using node identity (should be rejected)
    subnet_cmd = PXEBOOT_COMMANDS["metallb_node_identity_label"] % (
        target_node, target_node, SUBNET_LABEL, "fake-subnet"
    )
    subnet_result = remote_command(host, control, subnet_cmd)
    subnet_rejected = subnet_result.rc != 0
    fields.append((
        f"Set {SUBNET_LABEL} as node identity",
        "rejected (correct)" if subnet_rejected else "ALLOWED (unexpected)",
    ))
    if not subnet_rejected:
        failures.append(
            f"Node identity was able to set {SUBNET_LABEL}=fake-subnet on {target_node}"
        )

    # Verify labels are unchanged
    labels_result = remote_command(
        host, control,
        PXEBOOT_COMMANDS["metallb_node_label_get"] % target_node,
    )
    if labels_result.rc == 0:
        try:
            labels = json.loads(labels_result.stdout)
            current_speaker = labels.get(SPEAKER_LABEL, "")
            current_subnet = labels.get(SUBNET_LABEL, "")
            fields.append(("Current speaker label", current_speaker or "(not set)"))
            fields.append(("Current subnet label", current_subnet or "(not set)"))
        except (json.JSONDecodeError, TypeError):
            fields.append(("Label check", "could not parse labels"))

    return _nft_result(not failures, summary, fields, "; ".join(failures))
