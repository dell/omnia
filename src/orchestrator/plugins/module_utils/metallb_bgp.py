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

"""MetalLB BGP (FRR-K8s) resources for multi-subnet Kubernetes clusters.

Multi-subnet clusters advertise service addresses with BGP: one ``BGPPeer`` per
speaker node carries that speaker's ``bgp_id`` as ``routerID`` and selects only
that speaker node. Only nodes labelled as speakers run the MetalLB speaker and
FRR-K8s daemons. Flat clusters keep the layer-2 resources and never reach this
module.
"""

import ipaddress
from collections.abc import Iterable, Mapping
from typing import Any

import yaml

SUBNET_LABEL = "omnia.dell.com/subnet"
SPEAKER_LABEL = "omnia.dell.com/bgp-speaker"
# Applied only to speaker nodes; value is the speaker's admin IP with dots replaced by dashes
# (e.g. "10-40-2-114").  Used to scope each BGPPeer to exactly one speaker node so that
# each peer can carry a distinct routerID (AC-026, FR-7).
SPEAKER_IP_LABEL = "omnia.dell.com/bgp-speaker-ip"
BFD_PROFILE = "tor-bfd"
ADVERTISEMENT_NAME = "bgp-advertisement"
POLICY_NAME = "omnia-protect-bgp-labels"
NAMESPACE = "metallb-system"
# HLD 5.3: ToR switches have a limited number of BGP sessions; more than two
# speakers per rack/subnet is rejected to stay within that limit (FR-4, AC-014).
# Backward compatibility note: before this change, >2 speakers per subnet was
# accepted.  Deployments with 3+ speakers in a subnet will now fail validation
# and must reduce to at most 2.
MAX_SPEAKERS_PER_SUBNET = 2
# Per-subnet peer ASN overrides (k8s_bgp.peers) are resolved by resolve_peers but not accepted
# as input in this release; set to True to accept them again.
PEER_OVERRIDES_ENABLED = False
SPEAKER_DAEMONSETS = ("speaker", "frr-k8s-daemon")
FRR_DAEMONSET = "frr-k8s-daemon"
CONTROL_PLANE_PREFIX = "service_kube_control_plane"
WORKER_PREFIX = "service_kube_node"
BFD_INTERVAL_MS = 300
BFD_DETECT_MULTIPLIER = 3
BFD_INTERVAL_MIN = 10
BFD_INTERVAL_MAX = 60000
BFD_MULTIPLIER_MIN = 2
BFD_MULTIPLIER_MAX = 255
# When BFD is on, the hold timer is relaxed (BFD does sub-second detection).
# When BFD is off, the hold timer is tightened so session failover is ~9 s
# instead of 90 s (MetalLB minimum holdTime is 3 s).
BGP_HOLD_TIME_BFD_ON = "90s"
BGP_KEEPALIVE_TIME_BFD_ON = "30s"
BGP_HOLD_TIME_BFD_OFF = "9s"
BGP_KEEPALIVE_TIME_BFD_OFF = "3s"
# Marks the BGPPeers Omnia owns, so Omnia-owned BGPPeers can be told apart from any others.
MANAGED_BY_LABEL = "app.kubernetes.io/managed-by"
MANAGED_BY = "omnia"
MAX_ASN = 4294967294


def resolve_bfd(k8s_bgp: Mapping[str, Any]) -> dict[str, Any] | None:
    """Return a validated BFD config dict or ``None`` when BFD is disabled.

    Missing keys take their defaults (V16).  Out-of-range values raise
    ``ValueError`` naming the field and the allowed range.  Unknown keys are
    rejected.  When ``enabled`` is ``False`` (the default) ``None`` is returned
    and no ``BFDProfile`` is rendered.
    """
    bfd_raw = (k8s_bgp or {}).get("bfd")
    if not bfd_raw:
        return None
    unknown = set(bfd_raw) - {"enabled", "receive_interval", "transmit_interval", "detect_multiplier"}
    if unknown:
        raise ValueError(f"k8s_bgp.bfd has unknown key(s): {', '.join(sorted(unknown))}.")
    enabled = bfd_raw.get("enabled", False)
    if not isinstance(enabled, bool):
        raise ValueError(f"k8s_bgp.bfd.enabled {enabled!r}: must be true or false.")
    if not enabled:
        return None

    def _bfd_int(key: str, default: int) -> int:
        raw = bfd_raw.get(key, default)
        try:
            return int(raw)
        except (TypeError, ValueError):
            raise ValueError(f"k8s_bgp.bfd.{key} {raw!r}: must be an integer.") from None

    rx = _bfd_int("receive_interval", BFD_INTERVAL_MS)
    tx = _bfd_int("transmit_interval", BFD_INTERVAL_MS)
    dm = _bfd_int("detect_multiplier", BFD_DETECT_MULTIPLIER)
    if not BFD_INTERVAL_MIN <= rx <= BFD_INTERVAL_MAX:
        raise ValueError(
            f"k8s_bgp.bfd.receive_interval {rx}: must be {BFD_INTERVAL_MIN}-{BFD_INTERVAL_MAX} ms."
        )
    if not BFD_INTERVAL_MIN <= tx <= BFD_INTERVAL_MAX:
        raise ValueError(
            f"k8s_bgp.bfd.transmit_interval {tx}: must be {BFD_INTERVAL_MIN}-{BFD_INTERVAL_MAX} ms."
        )
    if not BFD_MULTIPLIER_MIN <= dm <= BFD_MULTIPLIER_MAX:
        raise ValueError(
            f"k8s_bgp.bfd.detect_multiplier {dm}: must be {BFD_MULTIPLIER_MIN}-{BFD_MULTIPLIER_MAX}."
        )
    return {"receive_interval": rx, "transmit_interval": tx, "detect_multiplier": dm}


def subnet_label(network: ipaddress.IPv4Network) -> str:
    """Return the label value for a subnet, e.g. ``10.40.2.0-24``."""
    return str(network).replace("/", "-")


def _peer_name(network: ipaddress.IPv4Network) -> str:
    return "tor-" + subnet_label(network).replace(".", "-")


def speaker_ip_label_value(speaker_ip: str) -> str:
    """Return the ``SPEAKER_IP_LABEL`` value for a speaker, e.g. ``10-40-2-114``.

    Shared by the node label plan and the BGPPeer selectors so they always agree.
    """
    return speaker_ip.replace(".", "-")


def speaker_peer_name(network: ipaddress.IPv4Network, speaker_ip: str) -> str:
    """Return the BGPPeer name for one speaker, e.g. ``tor-10-40-2-0-24-10-40-2-114``."""
    return _peer_name(network) + "-" + speaker_ip.replace(".", "-")


def declared_subnets(admin_network: Mapping[str, Any]) -> list[tuple[ipaddress.IPv4Network, str]]:
    """Return ``(network, router)`` for the admin subnet and every additional subnet."""
    entries = [admin_network, *(admin_network.get("additional_subnets") or [])]
    declared = []
    for entry in entries:
        network = ipaddress.ip_network(f"{entry['subnet']}/{entry['netmask_bits']}", strict=False)
        declared.append((network, str(entry.get("router") or "").strip()))
    return declared


def node_subnet(address: str, declared: Iterable[tuple[ipaddress.IPv4Network, str]]):
    """Return the declared subnet holding ``address`` or ``None``."""
    ip = ipaddress.ip_address(address)
    for network, _ in declared:
        if ip in network:
            return network
    return None


def _kubernetes_nodes(rows: Iterable[Mapping[str, str]]) -> list[dict[str, str]]:
    return [
        dict(row)
        for row in rows
        if row.get("FUNCTIONAL_GROUP_NAME", "").startswith((CONTROL_PLANE_PREFIX, WORKER_PREFIX))
    ]


def _asn(value: Any, what: str) -> int:
    try:
        asn = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{what} must be an integer ASN, got {value!r}.") from exc
    if not 1 <= asn <= MAX_ASN:
        raise ValueError(f"{what} must be between 1 and {MAX_ASN}, got {asn}.")
    return asn


def _peer_overrides(
    declared: list[tuple[ipaddress.IPv4Network, str]],
    k8s_bgp: Mapping[str, Any],
) -> dict[str, int]:
    """Return ``{subnet address: peer ASN}`` from ``k8s_bgp.peers``.

    Every entry must name a declared subnet by its network address, once.
    """
    known = {str(network.network_address) for network, _ in declared}
    overrides: dict[str, int] = {}
    for entry in k8s_bgp.get("peers") or []:
        subnet = str(entry.get("subnet", ""))
        if subnet not in known:
            raise ValueError(f"k8s_bgp.peers subnet {subnet!r} is not a declared admin subnet.")
        if subnet in overrides:
            raise ValueError(f"k8s_bgp.peers lists subnet {subnet} more than once.")
        overrides[subnet] = _asn(entry.get("peer_asn"), f"k8s_bgp.peers[{subnet}].peer_asn")
    return overrides


def peer_warnings(
    active: Iterable[ipaddress.IPv4Network],
    peers: list[Mapping[str, Any]],
    k8s_bgp: Mapping[str, Any],
) -> list[str]:
    """Return advisories for unused ``peers[]`` overrides and iBGP sessions."""
    active_addresses = {str(network.network_address) for network in active}
    warnings = [
        f"k8s_bgp.peers subnet {entry['subnet']} has no Kubernetes node, so the override is unused."
        for entry in k8s_bgp.get("peers") or []
        if str(entry.get("subnet")) not in active_addresses
    ]
    warnings.extend(
        f"Subnet {peer['subnet']} peers with ASN {peer['peer_asn']}, the same as k8s_bgp.my_asn (iBGP); "
        "the switch needs route reflection or next-hop handling."
        for peer in peers
        if peer["peer_asn"] == peer["my_asn"]
    )
    return warnings


def resolve_peers(
    declared: list[tuple[ipaddress.IPv4Network, str]],
    active: Iterable[ipaddress.IPv4Network],
    k8s_bgp: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Return one peer per Kubernetes-active subnet, in subnet order.

    The peer address is the subnet's ``router``; the peer ASN is the per-subnet
    ``peers[]`` override, else the top-level ``peer_asn``.
    """
    if not k8s_bgp or "my_asn" not in k8s_bgp:
        raise ValueError("Multi-subnet mode requires k8s_bgp.my_asn in network_spec.yml.")
    my_asn = _asn(k8s_bgp["my_asn"], "k8s_bgp.my_asn")
    overrides = _peer_overrides(declared, k8s_bgp)
    routers = dict(declared)
    peers = []
    for network in sorted(set(active)):
        router = routers.get(network, "")
        if not router:
            raise ValueError(f"Subnet {network} has Kubernetes nodes but no router; the BGP peer address is taken from its router.")
        if ipaddress.ip_address(router) not in network:
            raise ValueError(f"The router {router} is not inside subnet {network}.")
        override = overrides.get(str(network.network_address))
        if override is not None:
            peer_asn = override
        elif k8s_bgp.get("peer_asn") is not None:
            peer_asn = _asn(k8s_bgp["peer_asn"], "k8s_bgp.peer_asn")
        else:
            raise ValueError(f"Subnet {network} has no peer ASN: set k8s_bgp.peer_asn or a peers[] entry.")
        peers.append(
            {"name": _peer_name(network), "address": router, "my_asn": my_asn,
             "peer_asn": peer_asn, "subnet": network, "label": subnet_label(network)}
        )
    return peers


# Router IDs that are rejected; not a bind address, so Bandit B104 is a false positive.
_RESERVED_BGP_IDS = frozenset({"0.0.0.0", "255.255.255.255"})  # nosec B104


def normalize_speaker_entry(entry: Any) -> tuple[str, str]:
    """Normalize a speaker entry to ``(node_id, bgp_id)``.

    Only the structured map form is accepted (ER-ORCH-012 AC-026)::

        {node: "10.40.2.114", bgp_id: "10.255.2.114"}

    Both keys are required. ``bgp_id: ""`` means "use the admin IP"; whether that is allowed is decided
    across all speakers by ``_validate_bgp_ids`` (all or none).
    """
    if not isinstance(entry, Mapping):
        raise ValueError(
            f"k8s_bgp.speakers entry {entry!r}: must be a {{node, bgp_id}} map."
        )
    node_id = str(entry.get("node", "")).strip()
    if not node_id:
        raise ValueError(
            f"k8s_bgp.speakers entry {dict(entry)!r}: 'node' key is required."
        )
    if "bgp_id" not in entry:
        raise ValueError(
            f"k8s_bgp.speakers entry {dict(entry)!r}: 'bgp_id' key is required."
        )
    raw = entry["bgp_id"]
    if not isinstance(raw, str):
        raise ValueError(
            f"k8s_bgp.speakers entry {dict(entry)!r}: bgp_id must be an IPv4 string "
            '("" uses the admin IP).'
        )
    return node_id, raw.strip()


def _validate_bgp_ids(
    entries: list,
    gateway_ips: frozenset[str],
) -> dict[str, str]:
    """Return ``{input_id: bgp_id}`` after validating every speaker entry (AC-027).

    Rules (Python layer B):
    - V7: ``bgp_id`` is a valid IPv4 dotted-decimal string (strict).
    - V8: ``bgp_id`` is not ``0.0.0.0`` or ``255.255.255.255`` (reserved).
    - V8b: ``bgp_id`` is not a subnet gateway address (ToR collision).
    - V9: ``bgp_id`` is unique across ALL speakers.

    ``bgp_id`` is all or none: either every speaker sets one, or none does and each speaker then uses its
    admin IP (``resolve_speakers``); a mix is an error. Blank values in the result mean "use the admin IP".
    Final uniqueness on resolved admin IPs runs in ``resolve_speakers``.
    """
    seen_ids: dict[str, str] = {}  # bgp_id -> "speakers[i] <node_id>"
    result: dict[str, str] = {}
    parsed = [normalize_speaker_entry(entry) for entry in entries]
    missing = [f"speakers[{i}] {node!r}" for i, (node, bgp) in enumerate(parsed) if not bgp]
    if missing and len(missing) != len(parsed):
        raise ValueError(
            'k8s_bgp.speakers: give bgp_id on every speaker or leave it "" on every speaker (the admin IP is '
            f"then used as the BGP router ID); bgp_id is empty on {', '.join(missing)}."
        )
    for idx, (node_id, bgp_id) in enumerate(parsed):
        label = f"speakers[{idx}] {node_id!r}"
        if not bgp_id:
            result[node_id] = ""
            continue
        # V7 — strict IPv4 dotted-decimal (ipaddress rejects leading zeros and non-IPv4)
        try:
            ipaddress.IPv4Address(bgp_id)
        except ValueError:
            raise ValueError(
                f"k8s_bgp.{label}: bgp_id {bgp_id!r} is not a valid IPv4 dotted-decimal "
                "router ID."
            ) from None
        # V8 — not a reserved address
        if bgp_id in _RESERVED_BGP_IDS:
            raise ValueError(
                f"k8s_bgp.{label}: bgp_id {bgp_id} is reserved and not allowed as a "
                "BGP router ID."
            )
        # V8b — not a subnet gateway (ToR collision, AC-027)
        if bgp_id in gateway_ips:
            raise ValueError(
                f"k8s_bgp.{label}: bgp_id {bgp_id} is a subnet gateway address and "
                "must not be used as a BGP router ID."
            )
        # V9 — unique across all speakers (including defaulted values)
        if bgp_id in seen_ids:
            raise ValueError(
                f"bgp_id {bgp_id} is used by {seen_ids[bgp_id]} and {label}; "
                "each speaker needs a unique bgp_id."
            )
        seen_ids[bgp_id] = label
        result[node_id] = bgp_id
    return result


def resolve_speakers(
    rows: Iterable[Mapping[str, str]],
    declared: list[tuple[ipaddress.IPv4Network, str]],
    requested: Iterable | None,
) -> tuple[dict[ipaddress.IPv4Network, list[str]], dict[str, str], list[str]]:
    """Return speakers-by-subnet, bgp_id-by-admin-ip, and warnings about thin racks.

    Each speaker entry must be a structured map with both keys::

        {node: "10.40.2.114", bgp_id: "10.255.2.114"}

    ``bgp_id`` validation (IPv4 form, reserved, gateway collision, uniqueness)
    runs before any node matching so a bad input stops the run with a clear
    error (AC-027).

    Returns:
        speakers_by_subnet: ``{network: [admin_ip, ...]}`` for every speaker.
        bgp_id_map: ``{admin_ip: bgp_id}`` — resolved after matching the node.
        warnings: degraded-rack advisories.
    """
    if not requested:
        raise ValueError("Multi-subnet mode requires k8s_bgp.speakers in network_spec.yml: list at least one "
                         f"(max {MAX_SPEAKERS_PER_SUBNET}) per subnet with worker nodes.")
    entries = list(requested)
    # Collect gateway IPs from declared subnets for V8b (ToR collision check).
    gateway_ips = frozenset(
        router for _network, router in declared if router
    )
    # Validate bgp_ids before any node lookup (AC-027: fail before any change).
    raw_bgp_id_map = _validate_bgp_ids(entries, gateway_ips)
    # Extract only the node identifier for existing resolution logic.
    node_ids = [normalize_speaker_entry(e)[0] for e in entries]
    by_subnet = _nodes_by_subnet(rows, declared)
    chosen = _requested_speakers(by_subnet, node_ids)
    # Build node lookup: input_id -> admin_ip
    node_index: dict[str, str] = {}
    for network, members in by_subnet.items():
        for node in members:
            node_index[node["ADMIN_IP"]] = node["ADMIN_IP"]
            if node.get("HOSTNAME"):
                node_index[node["HOSTNAME"]] = node["ADMIN_IP"]
    # Resolve bgp_id_map keyed by admin IP.
    bgp_id_map: dict[str, str] = {}
    for idx, entry in enumerate(entries):
        node_id, bgp_id = normalize_speaker_entry(entry)
        admin_ip = node_index.get(node_id, node_id)
        # Check for duplicate resolved admin IPs (same node listed twice).
        if admin_ip in bgp_id_map:
            raise ValueError(
                f"k8s_bgp.speakers[{idx}] {node_id!r}: resolves to the same node as a "
                f"previous entry ({admin_ip}); remove the duplicate."
            )
        bgp_id_map[admin_ip] = bgp_id or admin_ip
    empty = [
        str(network)
        for network, members in sorted(by_subnet.items())
        if not chosen.get(network)
        and any(n["FUNCTIONAL_GROUP_NAME"].startswith(WORKER_PREFIX) for n in members)
    ]
    if empty:
        raise ValueError(f"Subnet(s) {', '.join(empty)} hold Kubernetes worker nodes but no BGP speaker: add at "
                         f"least one (max {MAX_SPEAKERS_PER_SUBNET}) to k8s_bgp.speakers.")
    over_limit = [
        f"{network} ({len(chosen[network])})"
        for network in sorted(chosen)
        if len(chosen[network]) > MAX_SPEAKERS_PER_SUBNET
    ]
    if over_limit:
        raise ValueError(
            f"Subnet(s) {', '.join(over_limit)} have more than {MAX_SPEAKERS_PER_SUBNET} BGP speakers; "
            f"reduce to {MAX_SPEAKERS_PER_SUBNET} to protect ToR switch session limits."
        )
    warnings = [
        f"Subnet {network} has 1 BGP speaker: supported, but degraded. If that node fails, the subnet's "
        f"router loses the service routes from this rack; {MAX_SPEAKERS_PER_SUBNET} speakers are recommended."
        for network in sorted(chosen)
        if len(chosen[network]) < MAX_SPEAKERS_PER_SUBNET
    ]
    sorted_by_subnet = {
        network: sorted(ips, key=ipaddress.ip_address) for network, ips in chosen.items()
    }
    return sorted_by_subnet, bgp_id_map, warnings


def _nodes_by_subnet(
    rows: Iterable[Mapping[str, str]],
    declared: list[tuple[ipaddress.IPv4Network, str]],
) -> dict[ipaddress.IPv4Network, list[dict[str, str]]]:
    """Group the Kubernetes nodes by the declared subnet holding their admin IP."""
    by_subnet: dict[ipaddress.IPv4Network, list[dict[str, str]]] = {}
    for node in _kubernetes_nodes(rows):
        network = node_subnet(node["ADMIN_IP"], declared)
        if network is None:
            raise ValueError(f"Kubernetes node {node['ADMIN_IP']} is in no declared subnet.")
        by_subnet.setdefault(network, []).append(node)
    return by_subnet


def _requested_speakers(
    by_subnet: Mapping[ipaddress.IPv4Network, list[dict[str, str]]],
    requested: Iterable[str],
) -> dict[ipaddress.IPv4Network, list[str]]:
    """Map every ``k8s_bgp.speakers`` entry to its node's subnet and admin IP."""
    index: dict[str, tuple[ipaddress.IPv4Network, str]] = {}
    for network, members in by_subnet.items():
        for node in members:
            index[node["ADMIN_IP"]] = (network, node["ADMIN_IP"])
            if node.get("HOSTNAME"):
                index[node["HOSTNAME"]] = (network, node["ADMIN_IP"])
    chosen: dict[ipaddress.IPv4Network, list[str]] = {}
    for entry in requested:
        match = index.get(str(entry))
        if match is None:
            raise ValueError(f"k8s_bgp.speakers entry {entry!r} is not a Kubernetes node in the PXE mapping.")
        network, address = match
        if address not in chosen.setdefault(network, []):
            chosen[network].append(address)
    return chosen


def check_supported_input(k8s_bgp: Mapping[str, Any]) -> None:
    """Reject ``k8s_bgp`` keys that the design supports but this release does not accept."""
    if k8s_bgp.get("peers") and not PEER_OVERRIDES_ENABLED:
        raise ValueError("k8s_bgp.peers (a per-subnet peer ASN) is not supported in this release; "
                         "remove it and set one k8s_bgp.peer_asn shared by every rack switch.")


def validate_bgp_input(
    admin_network: Mapping[str, Any],
    rows: Iterable[Mapping[str, str]],
    k8s_bgp: Mapping[str, Any] | None,
) -> tuple[list[str], list[str]]:
    """Check the multi-subnet BGP input; return ``(errors, warnings)``.

    Used by input validation, so a bad ``k8s_bgp`` block stops the run before
    any node changes.
    """
    rows = list(rows)
    if not k8s_bgp:
        return ["The control-plane nodes span more than one subnet, so MetalLB uses BGP and network_spec.yml "
                "needs a k8s_bgp block with my_asn, peer_asn and speakers."], []
    try:
        check_supported_input(k8s_bgp)
        resolve_bfd(k8s_bgp)  # validates BFD ranges (V16) before any change
        declared = declared_subnets(admin_network)
        active = set(_nodes_by_subnet(rows, declared))
        peers = resolve_peers(declared, active, k8s_bgp)
        _, _bgp_ids, warnings = resolve_speakers(rows, declared, k8s_bgp.get("speakers"))
    except (ValueError, KeyError, TypeError) as exc:
        return [str(exc)], []
    return [], warnings + peer_warnings(active, peers, k8s_bgp)


def node_label_plan(
    rows: Iterable[Mapping[str, str]],
    declared: list[tuple[ipaddress.IPv4Network, str]],
    speakers: Mapping[ipaddress.IPv4Network, list[str]],
) -> list[dict[str, Any]]:
    """Return one entry per Kubernetes node with labelling data.

    Fields: ``node`` (admin IP), ``subnet_label``, ``speaker`` (bool),
    ``speaker_ip`` (``SPEAKER_IP_LABEL`` value for speaker nodes, empty string otherwise).
    The node name is the admin IP, which is how nodes are registered today.
    """
    plan = []
    chosen = {ip for ips in speakers.values() for ip in ips}
    for node in sorted(_kubernetes_nodes(rows), key=lambda n: ipaddress.ip_address(n["ADMIN_IP"])):
        network = node_subnet(node["ADMIN_IP"], declared)
        is_speaker = node["ADMIN_IP"] in chosen
        plan.append({
            "node": node["ADMIN_IP"],
            "subnet_label": subnet_label(network),
            "speaker": is_speaker,
            "speaker_ip": speaker_ip_label_value(node["ADMIN_IP"]) if is_speaker else "",
        })
    return plan


def render_label_plan(plan: list[Mapping[str, Any]]) -> str:
    """Render the plan as lines for the label script.

    Speaker lines: ``node subnet-label true speaker_ip``
    Non-speaker lines: ``node subnet-label false``
    """
    lines = []
    for p in plan:
        if p["speaker"]:
            lines.append(f"{p['node']} {p['subnet_label']} true {p['speaker_ip']}\n")
        else:
            lines.append(f"{p['node']} {p['subnet_label']} false\n")
    return "".join(lines)


def _protection_policy() -> list[dict[str, Any]]:
    """Return the admission policy that stops nodes changing their routing labels.

    Covers ``SUBNET_LABEL``, ``SPEAKER_LABEL``, and ``SPEAKER_IP_LABEL`` so that
    a node identity cannot self-assign or modify the per-speaker IP label used to
    scope each BGPPeer to exactly one speaker (AC-026, FR-7).
    """
    prefixes = f"['{SPEAKER_LABEL}', '{SUBNET_LABEL}', '{SPEAKER_IP_LABEL}']"
    expression = (
        "!request.userInfo.username.startsWith('system:node:') || "
        f"{prefixes}.all(p, "
        "variables.new.filter(k, k.startsWith(p)).all(k, k in variables.old && variables.old[k] == variables.new[k]) && "
        "variables.old.filter(k, k.startsWith(p)).all(k, k in variables.new))"
    )
    return [
        {
            "apiVersion": "admissionregistration.k8s.io/v1",
            "kind": "ValidatingAdmissionPolicy",
            "metadata": {"name": POLICY_NAME},
            "spec": {
                "failurePolicy": "Fail",
                "matchConstraints": {"resourceRules": [{
                    "apiGroups": [""], "apiVersions": ["v1"], "operations": ["UPDATE"], "resources": ["nodes"]}]},
                "variables": [
                    {"name": "new", "expression": "has(object.metadata.labels) ? object.metadata.labels : {}"},
                    {"name": "old", "expression": "has(oldObject.metadata.labels) ? oldObject.metadata.labels : {}"},
                ],
                "validations": [{
                    "expression": expression,
                    "message": (
                        f"A node cannot change the {SPEAKER_LABEL}, {SUBNET_LABEL}, or "
                        f"{SPEAKER_IP_LABEL} labels; the control plane owns them."
                    ),
                }],
            },
        },
        {
            "apiVersion": "admissionregistration.k8s.io/v1",
            "kind": "ValidatingAdmissionPolicyBinding",
            "metadata": {"name": POLICY_NAME},
            "spec": {"policyName": POLICY_NAME, "validationActions": ["Deny"]},
        },
    ]


def pool_object_name(network: str) -> str:
    """Return the Kubernetes object name of the pool of a network.

    The name of a pool is the name of a network of ``network_spec.yml`` (``admin_network``); a
    Kubernetes name cannot hold ``_``, so the ``IPAddressPool`` is created with each ``_`` written
    as ``-`` (``admin-network``), which is also what a service puts in ``metallb.io/address-pool``.
    """
    return network.replace("_", "-")


def normalize_pools(ranges: Iterable[Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    """Return the external pools as ``{name, network, addresses, auto_assign}``.

    ``name`` is the Kubernetes object name and ``network`` the name given in ``omnia_config.yml``.

    ``pod_external_ip_ranges`` is a list of named pools; ``auto_assign`` defaults to true for the
    first pool and false for the others.
    """
    if not ranges:
        raise ValueError("pod_external_ip_ranges is not set.")
    pools: list[dict[str, Any]] = []
    for index, entry in enumerate(ranges):
        name = entry.get("name") if isinstance(entry, Mapping) else None
        addresses = entry.get("addresses") if isinstance(entry, Mapping) else None
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"pod_external_ip_ranges entry {index + 1} has no name.")
        if not isinstance(addresses, list) or not addresses or not all(
                isinstance(address, str) and address.strip() for address in addresses):
            raise ValueError(f"pod_external_ip_ranges pool '{name}' needs a non-empty list of addresses.")
        if any(pool["name"] == pool_object_name(name) for pool in pools):
            raise ValueError(f"pod_external_ip_ranges pool name '{name}' is used more than once.")
        auto_assign = entry.get("auto_assign", index == 0)
        if not isinstance(auto_assign, bool):
            raise ValueError(f"pod_external_ip_ranges pool '{name}' has a non-boolean auto_assign.")
        pools.append({"name": pool_object_name(name), "network": name,
                      "addresses": [a.strip() for a in addresses], "auto_assign": auto_assign})
    return pools


def pool_document(pool: Mapping[str, Any], avoid_buggy_ips: bool | None = None) -> dict[str, Any]:
    """Return the ``IPAddressPool`` object of one pool."""
    spec: dict[str, Any] = {"addresses": list(pool["addresses"]), "autoAssign": pool["auto_assign"]}
    if avoid_buggy_ips is not None:
        spec["avoidBuggyIPs"] = avoid_buggy_ips
    return {"apiVersion": "metallb.io/v1beta1", "kind": "IPAddressPool",
            "metadata": {"name": pool["name"], "namespace": NAMESPACE}, "spec": spec}


def render_session_plan(
    peers: list[Mapping[str, Any]], speakers_by_subnet: Mapping[ipaddress.IPv4Network, list[str]]
) -> str:
    """Render ``speaker_ip rack_subnet tor_address`` lines for the cloud-init BGP session check."""
    lines = [(ipaddress.ip_address(ip), f"{ip} {peer['subnet']} {peer['address']}\n")
             for peer in peers for ip in speakers_by_subnet.get(peer["subnet"], [])]
    return "".join(line for _, line in sorted(lines, key=lambda item: item[0]))


def render_bgp_resources(
    pools: list[Mapping[str, Any]],
    peers: list[Mapping[str, Any]],
    speakers_by_subnet: Mapping[ipaddress.IPv4Network, list[str]],
    bgp_id_map: Mapping[str, str],
    bfd_config: dict[str, Any] | None = None,
) -> str:
    """Render the pools, the advertisement, and one BGPPeer per speaker.

    There is one ``IPAddressPool`` per pool and the ``BGPAdvertisement`` lists all of them.

    Each BGPPeer carries the speaker's ``bgp_id`` as ``routerID`` (AC-026) and
    selects exactly that speaker node via ``SUBNET_LABEL``, ``SPEAKER_LABEL``, and
    ``SPEAKER_IP_LABEL`` (FR-7).

    When ``bfd_config`` is not ``None`` (i.e. ``k8s_bgp.bfd.enabled`` is ``True``),
    one shared ``BFDProfile`` is rendered before the peers and every peer references
    it via ``bfdProfile``.  When BFD is disabled (``bfd_config`` is ``None``) no
    ``BFDProfile`` is rendered and ``bfdProfile`` is omitted from every peer
    (ER-ORCH-012 NFR-3).
    """
    meta = lambda name: {"name": name, "namespace": NAMESPACE}  # noqa: E731
    documents: list[dict[str, Any]] = []
    # BFDProfile only when BFD is explicitly enabled (conditional, ER-ORCH-012 NFR-3)
    if bfd_config is not None:
        documents.append({
            "apiVersion": "metallb.io/v1beta1", "kind": "BFDProfile",
            "metadata": meta(BFD_PROFILE),
            "spec": {
                "receiveInterval": bfd_config["receive_interval"],
                "transmitInterval": bfd_config["transmit_interval"],
                "detectMultiplier": bfd_config["detect_multiplier"],
                "echoMode": False, "passiveMode": False,
            },
        })
    documents += [
        pool_document(pool, avoid_buggy_ips=True) for pool in pools
    ] + [
        {"apiVersion": "metallb.io/v1beta1", "kind": "BGPAdvertisement", "metadata": meta(ADVERTISEMENT_NAME),
         "spec": {"ipAddressPools": [pool["name"] for pool in pools], "aggregationLength": 32,
                  "nodeSelectors": [{"matchLabels": {SPEAKER_LABEL: "true"}}]}},
    ]
    for peer in peers:
        for speaker_ip in speakers_by_subnet.get(peer["subnet"], []):
            bgp_id = bgp_id_map[speaker_ip]
            speaker_ip_label_val = speaker_ip_label_value(speaker_ip)
            peer_spec: dict[str, Any] = {
                "myASN": peer["my_asn"],
                "peerASN": peer["peer_asn"],
                "peerAddress": peer["address"],
                "routerID": bgp_id,
                "holdTime": BGP_HOLD_TIME_BFD_ON if bfd_config else BGP_HOLD_TIME_BFD_OFF,
                "keepaliveTime": BGP_KEEPALIVE_TIME_BFD_ON if bfd_config else BGP_KEEPALIVE_TIME_BFD_OFF,
                "nodeSelectors": [{"matchLabels": {
                    SUBNET_LABEL: peer["label"],
                    SPEAKER_LABEL: "true",
                    SPEAKER_IP_LABEL: speaker_ip_label_val,
                }}],
            }
            if bfd_config is not None:
                peer_spec["bfdProfile"] = BFD_PROFILE
            documents.append({
                "apiVersion": "metallb.io/v1beta2", "kind": "BGPPeer",
                "metadata": {
                    **meta(speaker_peer_name(peer["subnet"], speaker_ip)),
                    "labels": {MANAGED_BY_LABEL: MANAGED_BY},
                },
                "spec": peer_spec,
            })
    documents.extend(_protection_policy())
    return yaml.safe_dump_all(documents, sort_keys=False, default_flow_style=False)


def patch_frr_manifest(text: str) -> str:
    """Return the upstream FRR-K8s manifest restricted to speaker nodes.

    Both DaemonSets run only on nodes labelled as speakers, and every
    ``emptyDir`` of the FRR daemon is memory backed: on NFS-backed
    ``/var/lib/kubelet`` the FRR reloader's lock fails with ``EBADF`` and the BGP
    configuration is never loaded.
    """
    documents = [doc for doc in yaml.safe_load_all(text) if doc is not None]
    seen = set()
    for doc in documents:
        name = doc.get("metadata", {}).get("name")
        if doc.get("kind") != "DaemonSet" or name not in SPEAKER_DAEMONSETS:
            continue
        pod = doc["spec"]["template"]["spec"]
        pod.setdefault("nodeSelector", {})[SPEAKER_LABEL] = "true"
        if name == FRR_DAEMONSET:
            for volume in pod.get("volumes", []):
                if "emptyDir" in volume:
                    volume["emptyDir"] = {"medium": "Memory"}
        seen.add(name)
    missing = set(SPEAKER_DAEMONSETS) - seen
    if missing:
        raise ValueError(f"The FRR-K8s manifest has no DaemonSet named {', '.join(sorted(missing))}.")
    return yaml.safe_dump_all(documents, sort_keys=False, default_flow_style=False)
