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
"""L2 semantic validation for Kubernetes service-node high availability.

``enable_k8s_ha`` and ``virtual_ip_address`` live on the ``service_k8s_cluster``
entry in ``omnia_config.yml`` that they qualify. The former
``high_availability_config.yml``, its ``cluster_name`` join back to
``omnia_config.yml``, and the mismatch error class that join produced have all
been removed. What remains here is the genuine network validation the join
logic was wrapped around: the virtual IP must not collide with a mapped node,
a DHCP range, an OIM address, or the external pool, and it must sit in the
control-plane subnet.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from collections import Counter
from collections.abc import Collection, Mapping
from logging import Logger
from typing import Any, Callable

from ...metallb_bgp import validate_bgp_input
from ..messages import orchestrator_messages as msg
from .functional_group_rules import record_warning
from .network_spec_validator import record_error
from .omnia_config_validator import (
    AddressRange,
    load_project_yaml,
    load_pxe_mapping_rows,
    parse_ipv4_range_or_cidr,
    selected_workloads,
)

HOSTNAME_PATTERN = re.compile(
    r"^([a-zA-Z0-9]|[a-zA-Z0-9][a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])"
    r"(\.([a-zA-Z0-9]|[a-zA-Z0-9][a-zA-Z0-9\-]{0,61}[a-zA-Z0-9]))*\.?$"
)


def check_endpoint_reachability(
    endpoint: str,
    reachability_checker: Callable[[str], bool] | None = None,
) -> tuple[bool, list[ipaddress.IPv4Address | ipaddress.IPv6Address]]:
    """Validate form and reachability of an endpoint (hostname, IPv4 or IPv6)."""
    if reachability_checker is not None and not reachability_checker(endpoint):
        return False, []
    try:
        return True, [ipaddress.ip_address(endpoint)]
    except (TypeError, ValueError):
        pass
    if not HOSTNAME_PATTERN.match(endpoint) or len(endpoint) > 253:
        return False, []
    try:
        addr_info = socket.getaddrinfo(endpoint, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
    except (socket.gaierror, socket.herror, OSError):
        return False, []
    resolved: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for _, _, _, _, sockaddr in addr_info:
        try:
            addr = ipaddress.ip_address(sockaddr[0])
            if addr not in resolved:
                resolved.append(addr)
        except (TypeError, ValueError):
            continue
    return (True, resolved) if resolved else (False, [])


def _network_from_entry(entry: Any) -> ipaddress.IPv4Network | None:
    """Return an IPv4 network declared by an admin-network entry."""
    if not isinstance(entry, dict):
        return None
    try:
        network = ipaddress.ip_network(
            f"{entry.get('subnet', '')}/{entry.get('netmask_bits', '')}",
            strict=False,
        )
    except (TypeError, ValueError):
        return None
    return network if isinstance(network, ipaddress.IPv4Network) else None


def _ipv6_network_from_entry(entry: Any) -> ipaddress.IPv6Network | None:
    """Return an IPv6 network declared by an admin-network entry."""
    if not isinstance(entry, dict):
        return None
    subnet, bits = entry.get("ipv6_subnet"), entry.get("ipv6_netmask_bits")
    if not subnet or not bits:
        return None
    try:
        net = ipaddress.ip_network(f"{subnet}/{bits}", strict=False)
    except (TypeError, ValueError):
        return None
    return net if isinstance(net, ipaddress.IPv6Network) else None


def _admin_ipv6_networks(input_project_dir: str) -> list[ipaddress.IPv6Network]:
    """Load all admin network IPv6 prefixes declared in network_spec.yml."""
    data = load_project_yaml(input_project_dir, "network_spec.yml")
    if not isinstance(data, dict) or not isinstance(data.get("Networks"), list):
        return []
    v6_nets: list[ipaddress.IPv6Network] = []
    for item in data["Networks"]:
        if not isinstance(item, dict):
            continue
        admin = item.get("admin_network")
        if not isinstance(admin, dict):
            continue
        for src in [admin] + (admin.get("additional_subnets") or []):
            net = _ipv6_network_from_entry(src)
            if net and net not in v6_nets:
                v6_nets.append(net)
    return v6_nets


def _network_context(
    input_project_dir: str,
) -> tuple[
    list[ipaddress.IPv4Network],
    list[AddressRange],
    dict[str, set[str]],
]:
    """Load all admin subnets, DHCP pools, and fixed OIM addresses."""
    data = load_project_yaml(input_project_dir, "network_spec.yml")
    admin_networks: list[ipaddress.IPv4Network] = []
    dhcp_ranges: list[AddressRange] = []
    oim_addresses: dict[str, set[str]] = {
        "primary_oim_admin_ip": set(),
        "primary_oim_bmc_ip": set(),
    }
    if not isinstance(data, dict) or not isinstance(data.get("Networks"), list):
        return admin_networks, dhcp_ranges, oim_addresses

    for network_item in data["Networks"]:
        if not isinstance(network_item, dict):
            continue
        admin_entry = network_item.get("admin_network")
        if not isinstance(admin_entry, dict):
            continue
        primary_network = _network_from_entry(admin_entry)
        if primary_network and primary_network not in admin_networks:
            admin_networks.append(primary_network)
        primary_range = parse_ipv4_range_or_cidr(
            admin_entry.get("dynamic_range")
        )
        if primary_range:
            dhcp_ranges.append(primary_range)
        for field in oim_addresses:
            value = admin_entry.get(field)
            try:
                address = ipaddress.ip_address(value)
            except (TypeError, ValueError):
                continue
            if isinstance(address, ipaddress.IPv4Address):
                oim_addresses[field].add(str(address))

        additional_subnets = admin_entry.get("additional_subnets", [])
        if not isinstance(additional_subnets, list):
            continue
        for additional in additional_subnets:
            additional_network = _network_from_entry(additional)
            if additional_network and additional_network not in admin_networks:
                admin_networks.append(additional_network)
            if isinstance(additional, dict):
                additional_range = parse_ipv4_range_or_cidr(
                    additional.get("dynamic_range")
                )
                if additional_range:
                    dhcp_ranges.append(additional_range)
    return admin_networks, dhcp_ranges, oim_addresses


def _mapped_addresses(
    rows: list[dict[str, str]],
) -> dict[str, set[str]]:
    """Return all valid node addresses grouped by PXE mapping column."""
    mapped: dict[str, set[str]] = {
        "ADMIN_IP": set(),
        "BMC_IP": set(),
        "IB_IPV4": set(),
        "ADMIN_IPV6": set(),
        "BMC_IPV6": set(),
    }
    for row in rows:
        for field in mapped:
            try:
                address = ipaddress.ip_address(row.get(field, ""))
            except (TypeError, ValueError):
                continue
            mapped[field].add(str(address))
    return mapped


SUBNET_RESOLVED = "resolved"
SUBNET_UNRESOLVED = "unresolved"
SUBNET_AMBIGUOUS = "ambiguous"
KUBERNETES_NODE_GROUP_PREFIXES = ("service_kube_control_plane", "service_kube_node")
CONTROL_PLANE_GROUP_PREFIX = "service_kube_control_plane"
MODE_L2 = "l2"
MODE_BGP = "bgp"
# Fewer control-plane nodes than this are not a highly available quorum.
MIN_HA_CONTROL_PLANE_NODES = 3


def resolve_node_subnet(
    address: ipaddress.IPv4Address,
    admin_networks: Collection[ipaddress.IPv4Network],
) -> tuple[str, list[ipaddress.IPv4Network]]:
    """Resolve one node address to its declared admin subnet.

    Returns ``(SUBNET_RESOLVED, [network])`` for exactly one match,
    ``(SUBNET_UNRESOLVED, [])`` when no declared subnet holds the address, and
    ``(SUBNET_AMBIGUOUS, networks)`` when overlapping subnets both hold it.
    """
    matches = [network for network in admin_networks if address in network]
    if len(matches) == 1:
        return SUBNET_RESOLVED, matches
    return (SUBNET_UNRESOLVED if not matches else SUBNET_AMBIGUOUS), matches


def select_advertisement_mode(subnets: Collection[ipaddress.IPv4Network]) -> str:
    """Return ``l2`` for one control-plane subnet and ``bgp`` for several.

    The mode follows the control-plane subnets only. Worker subnets never
    change it: control planes in one subnet keep the legacy flat flow.

    Raises ``ValueError`` for an empty set, so no mode is ever assumed.
    """
    if not subnets:
        raise ValueError(msg.HA_NO_KUBERNETES_SUBNET_MSG)
    return MODE_BGP if len(subnets) > 1 else MODE_L2


def control_plane_quorum_risk(
    counts: Mapping[ipaddress.IPv4Network, int],
) -> list[tuple[ipaddress.IPv4Network, int, int]]:
    """Return the subnets whose loss would lose the etcd quorum.

    With N control-plane nodes the quorum is N // 2 + 1, so a subnet holding
    ceil(N / 2) or more of them takes the quorum down with it. Clusters below
    three control-plane nodes are not highly available and are not assessed.
    Each result is ``(subnet, nodes_in_subnet, total_nodes)``.
    """
    total = sum(counts.values())
    if total < MIN_HA_CONTROL_PLANE_NODES:
        return []
    threshold = (total + 1) // 2
    return [
        (network, count, total)
        for network, count in sorted(counts.items())
        if count >= threshold
    ]


def _ipv4_node_rows(
    mapping_rows: list[dict[str, str]], prefixes: tuple[str, ...]
) -> list[tuple[str, ipaddress.IPv4Address]]:
    """Return ``(group, address)`` for mapped nodes in the given groups."""
    nodes = []
    for row in mapping_rows:
        group = row.get("FUNCTIONAL_GROUP_NAME", "")
        if not group.startswith(prefixes):
            continue
        try:
            address = ipaddress.ip_address(row.get("ADMIN_IP", ""))
        except (TypeError, ValueError):
            continue
        if isinstance(address, ipaddress.IPv4Address):
            nodes.append((group, address))
    return nodes


def _kubernetes_node_subnets(
    mapping_rows: list[dict[str, str]],
    admin_networks: list[ipaddress.IPv4Network],
    errors: list[str],
    logger: Logger | None,
    group_prefixes: tuple[str, ...] = KUBERNETES_NODE_GROUP_PREFIXES,
) -> set[ipaddress.IPv4Network]:
    """Return the admin subnets holding Kubernetes nodes of the given groups.

    By default both control-plane and worker nodes are counted; pass
    ``(CONTROL_PLANE_GROUP_PREFIX,)`` for the control-plane subnets only.

    Every Kubernetes node address must belong to exactly one declared admin
    subnet; an address that matches none, or several, is reported by address.
    """
    subnets: set[ipaddress.IPv4Network] = set()
    unresolved: list[str] = []
    ambiguous: list[str] = []
    for _, address in _ipv4_node_rows(mapping_rows, group_prefixes):
        status, matches = resolve_node_subnet(address, admin_networks)
        if status == SUBNET_RESOLVED:
            subnets.add(matches[0])
        elif status == SUBNET_UNRESOLVED:
            unresolved.append(str(address))
        else:
            ambiguous.append(f"{address} ({', '.join(str(net) for net in matches)})")
    if unresolved:
        record_error(
            errors,
            logger,
            msg.ha_control_plane_network_unresolved_msg(sorted(unresolved)),
        )
    if ambiguous:
        record_error(
            errors, logger, msg.ha_node_subnet_ambiguous_msg(sorted(ambiguous))
        )
    return subnets


def _control_plane_subnets(
    mapping_rows: list[dict[str, str]],
    admin_networks: list[ipaddress.IPv4Network],
) -> set[ipaddress.IPv4Network]:
    """Return the admin subnets holding control-plane nodes, which decide the mode."""
    return _kubernetes_node_subnets(
        mapping_rows, admin_networks, [], None, (CONTROL_PLANE_GROUP_PREFIX,)
    )


def _control_plane_subnet_counts(
    mapping_rows: list[dict[str, str]],
    admin_networks: list[ipaddress.IPv4Network],
) -> Counter[ipaddress.IPv4Network]:
    """Count the control-plane nodes in each resolved admin subnet."""
    counts: Counter[ipaddress.IPv4Network] = Counter()
    for _, address in _ipv4_node_rows(mapping_rows, (CONTROL_PLANE_GROUP_PREFIX,)):
        status, matches = resolve_node_subnet(address, admin_networks)
        if status == SUBNET_RESOLVED:
            counts[matches[0]] += 1
    return counts


def resolve_api_endpoint_mode(
    mapping_rows: list[dict[str, str]],
    admin_networks: list[ipaddress.IPv4Network],
) -> str:
    """Return ``vip`` for one control-plane subnet, else ``haproxy``.

    A floating virtual IP only works inside one layer-2 subnet. When the
    control-plane nodes span several admin subnets the API endpoint is the
    node-local HAProxy static pod instead. Worker subnets do not matter:
    control planes in one subnet keep the legacy VIP flow even with workers
    elsewhere. The mode is derived from control-plane placement, never a user
    toggle, and mirrors the rule the k8s_config role applies.
    """
    subnets = _control_plane_subnets(mapping_rows, admin_networks)
    return "haproxy" if len(subnets) > 1 else "vip"


def _control_plane_network(
    mapping_rows: list[dict[str, str]],
    admin_networks: list[ipaddress.IPv4Network],
    errors: list[str],
    logger: Logger | None,
) -> ipaddress.IPv4Network | None:
    """Resolve the single admin subnet containing all control-plane nodes."""
    control_plane_addresses: list[ipaddress.IPv4Address] = []
    for row in mapping_rows:
        if not row.get("FUNCTIONAL_GROUP_NAME", "").startswith(
            "service_kube_control_plane"
        ):
            continue
        try:
            address = ipaddress.ip_address(row.get("ADMIN_IP", ""))
        except (TypeError, ValueError):
            continue
        if isinstance(address, ipaddress.IPv4Address):
            control_plane_addresses.append(address)

    if not control_plane_addresses:
        record_error(errors, logger, msg.HA_CONTROL_PLANE_REQUIRED_MSG)
        return None

    matched_networks: set[ipaddress.IPv4Network] = set()
    unmatched_addresses: list[str] = []
    for address in control_plane_addresses:
        matches = [network for network in admin_networks if address in network]
        if len(matches) != 1:
            unmatched_addresses.append(str(address))
        else:
            matched_networks.add(matches[0])
    if unmatched_addresses:
        record_error(
            errors,
            logger,
            msg.ha_control_plane_network_unresolved_msg(
                sorted(unmatched_addresses)
            ),
        )
        return None
    if len(matched_networks) != 1:
        record_error(
            errors,
            logger,
            msg.ha_control_plane_multiple_subnets_msg(
                sorted(str(network) for network in matched_networks)
            ),
        )
        return None
    return next(iter(matched_networks))


def _validate_vip_conflicts(
    vip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    external_pool: Any, mapping_rows: list[dict[str, str]],
    dhcp_ranges: list[AddressRange], oim_addresses: dict[str, set[str]],
    errors: list[str], logger: Logger | None,
) -> None:
    """Reject VIP collisions with OIM, node, DHCP, and MetalLB addresses."""
    vip_text = str(vip)
    for src in (oim_addresses, _mapped_addresses(mapping_rows)):
        for field, addresses in src.items():
            if vip_text in addresses:
                record_error(errors, logger, msg.ha_vip_address_conflict_msg(vip_text, field))
    if isinstance(vip, ipaddress.IPv4Address):
        matching_dhcp = [f"{r[0]}-{r[1]}" for r in dhcp_ranges if r[0] <= vip <= r[1]]
        if matching_dhcp:
            record_error(errors, logger, msg.ha_vip_dhcp_conflict_msg(vip_text, matching_dhcp))
        parsed_ext = parse_ipv4_range_or_cidr(external_pool)
        if parsed_ext and parsed_ext[0] <= vip <= parsed_ext[1]:
            record_error(errors, logger, msg.ha_vip_external_pool_conflict_msg(vip_text, str(external_pool)))


def _validate_subnet_compatibility(
    vip: ipaddress.IPv4Address, external_pool: Any,
    control_plane_network: ipaddress.IPv4Network,
    errors: list[str], logger: Logger | None,
) -> None:
    """Validate kube-vip and MetalLB pool placement on the control-plane L2."""
    cpn = control_plane_network
    if vip not in cpn or vip == cpn.network_address or vip == cpn.broadcast_address:
        record_error(errors, logger, msg.ha_vip_control_plane_subnet_msg(str(vip), str(cpn)))
    parsed_ext = parse_ipv4_range_or_cidr(external_pool)
    if parsed_ext and not all(a in cpn for a in parsed_ext):
        record_error(errors, logger, msg.ha_external_pool_control_plane_subnet_msg(str(external_pool), str(cpn)))


def _log_derived_mode(
    logger: Logger | None,
    api_mode: str,
    node_subnets: set[ipaddress.IPv4Network],
) -> None:
    """Write the derived mode and the subnets that caused it to the log."""
    if node_subnets and logger:
        logger.info(
            msg.ha_api_endpoint_mode_msg(
                api_mode,
                select_advertisement_mode(node_subnets),
                [str(network) for network in sorted(node_subnets)],
            )
        )


def _validate_multi_subnet_nodes(
    mapping_rows: list[dict[str, str]],
    admin_networks: list[ipaddress.IPv4Network],
    errors: list[str],
    logger: Logger | None,
    warnings: list[str] | None,
) -> None:
    """Validate node placement when control-plane nodes span several admin subnets.

    No floating VIP exists in this mode, so the VIP, enable_k8s_ha and the single
    control-plane subnet are not required. Node placement is still checked.
    Placement stays the operator's choice; a rack holding half or more of the
    control-plane nodes is only advised against. A cluster whose control planes
    sit in one subnet runs the legacy flow, has no other rack to spread over
    (workers elsewhere do not change that), and is never advised.
    """
    if not any(
        row.get("FUNCTIONAL_GROUP_NAME", "").startswith(CONTROL_PLANE_GROUP_PREFIX)
        for row in mapping_rows
    ):
        record_error(errors, logger, msg.HA_CONTROL_PLANE_REQUIRED_MSG)
    for network, count, total in control_plane_quorum_risk(
        _control_plane_subnet_counts(mapping_rows, admin_networks)
    ):
        record_warning(
            logger,
            msg.ha_control_plane_quorum_risk_msg(str(network), count, total),
            warnings,
        )


def _admin_network_and_bgp(
    input_project_dir: str,
) -> tuple[dict[str, Any], Any]:
    """Return the ``admin_network`` entry and the ``k8s_bgp`` block of network_spec.yml."""
    data = load_project_yaml(input_project_dir, "network_spec.yml")
    if not isinstance(data, dict):
        return {}, None
    for item in data.get("Networks") or []:
        if isinstance(item, dict) and isinstance(item.get("admin_network"), dict):
            return item["admin_network"], data.get("k8s_bgp")
    return {}, data.get("k8s_bgp")


def _validate_bgp_input(
    external_pool: Any,
    input_project_dir: str,
    mapping_rows: list[dict[str, str]],
    node_subnets: set[ipaddress.IPv4Network],
    errors: list[str],
    logger: Logger | None,
    warnings: list[str] | None,
) -> None:
    """Check the MetalLB BGP input that multi-subnet mode needs.

    ``k8s_bgp`` must resolve one peer per Kubernetes subnet and at least one
    speaker in each; the pool is advised to stay outside the node subnets.
    """
    admin_network, k8s_bgp = _admin_network_and_bgp(input_project_dir)
    bgp_errors, bgp_warnings = validate_bgp_input(admin_network, mapping_rows, k8s_bgp)
    for message in bgp_errors:
        record_error(errors, logger, msg.bgp_input_msg(message))
    for message in bgp_warnings:
        record_warning(logger, msg.bgp_input_msg(message), warnings)
    pool = parse_ipv4_range_or_cidr(external_pool)
    if pool is None:
        return
    overlapping = [
        str(network)
        for network in sorted(node_subnets)
        if pool[0] <= network.broadcast_address and network.network_address <= pool[1]
    ]
    if overlapping:
        record_warning(
            logger, msg.bgp_pool_node_subnet_msg(str(external_pool), overlapping), warnings
        )


def validate_deployed_cluster_ha(
    deployed_cluster: Any,
    input_project_dir: str,
    logger: Logger | None = None,
    warnings: list[str] | None = None,
    reachability_checker: Callable[[str], bool] | None = None,
) -> list[str]:
    """Validate Kubernetes HA settings on the deployed ``service_k8s_cluster``.

    Supports a single API endpoint field (virtual_ip_address or cluster_api_endpoint)
    accepting an IPv4 address, a dual-stack pair (<ipv4_vip>,<ipv6_vip> with IPv4 first),
    or a hostname resolving to at least an IPv4 address. Rejects IPv6-only VIPs
    and invalid VIP pairs. In flat clusters, the virtual IP must not collide with
    a mapped node, a DHCP range, an OIM address, or the external pool, and it
    must sit in the control-plane subnet.

    Args:
        deployed_cluster: The ``service_k8s_cluster`` entry whose ``deployment``
            is true.
        input_project_dir: Current project input directory.
        logger: Optional validation logger.
        warnings: Optional list that receives non-blocking advisory messages
            (also written to the validation log).
        reachability_checker: Optional callable to check reachability of hostnames.

    Returns:
        Validation error messages, or an empty list when the PXE mapping
        selects no Kubernetes workload.
    """
    errors: list[str] = []
    if not isinstance(deployed_cluster, dict):
        return errors

    mapping_rows = load_pxe_mapping_rows(input_project_dir)
    if "kubernetes" not in selected_workloads(mapping_rows):
        return errors

    admin_networks, dhcp_ranges, oim_addresses = _network_context(
        input_project_dir
    )
    node_errors: list[str] = []
    node_subnets = _kubernetes_node_subnets(
        mapping_rows, admin_networks, node_errors, None
    )
    control_plane_subnets = _control_plane_subnets(mapping_rows, admin_networks)
    api_mode = "haproxy" if len(control_plane_subnets) > 1 else "vip"
    _log_derived_mode(logger, api_mode, control_plane_subnets)
    if not any(
        row.get("FUNCTIONAL_GROUP_NAME", "").startswith(CONTROL_PLANE_GROUP_PREFIX)
        for row in mapping_rows
    ):
        record_error(errors, logger, msg.HA_CONTROL_PLANE_REQUIRED_MSG)
        return errors
    if api_mode == "haproxy":
        # Multi-subnet clusters require enable_k8s_ha: true.  Any value other
        # than the boolean True (including absent/None or explicit False) is
        # incompatible with the HAProxy endpoint mode that multi-subnet forces.
        if deployed_cluster.get("enable_k8s_ha") is not True:
            record_error(
                errors, logger, msg.ha_multi_subnet_requires_ha_enabled_msg()
            )
            return errors
        for message in node_errors:
            record_error(errors, logger, message)
        _validate_multi_subnet_nodes(
            mapping_rows, admin_networks, errors, logger, warnings
        )
        if not node_errors:
            _validate_bgp_input(
                deployed_cluster.get("pod_external_ip_range"),
                input_project_dir,
                mapping_rows,
                node_subnets,
                errors,
                logger,
                warnings,
            )
        return errors

    # Required only when the mapping selects Kubernetes, so Slurm-only projects
    # that keep an unused deployed entry are unaffected. kube-vip and the
    # metadata templates always consume the VIP, so it is validated even when
    # enable_k8s_ha is false, matching the retired standalone input.
    if not isinstance(deployed_cluster.get("enable_k8s_ha"), bool):
        record_error(
            errors, logger, msg.ha_field_required_msg("enable_k8s_ha", "a boolean")
        )

    raw_vip = deployed_cluster.get("virtual_ip_address") or deployed_cluster.get("cluster_api_endpoint")
    if raw_vip is None or not str(raw_vip).strip():
        record_error(errors, logger, msg.ha_field_required_msg(
            "virtual_ip_address", "an IPv4 address, dual-stack pair, or hostname"))
        return errors

    raw_vip_str = str(raw_vip).strip()
    c_host = str(h).strip() if (h := deployed_cluster.get("k8s_vip_hostname")) is not None else ""
    vip_ipv4: ipaddress.IPv4Address | None = None
    vip_ipv6: ipaddress.IPv6Address | None = None

    def _err_pair(reason: str) -> list[str]:
        record_error(errors, logger, msg.ha_vip_pair_invalid_msg(raw_vip_str, reason))
        return errors

    if "," in raw_vip_str:
        parts = [p.strip() for p in raw_vip_str.split(",") if p.strip()]
        if len(parts) != 2:
            return _err_pair("must contain exactly two addresses (IPv4 first, then IPv6)")
        try:
            ip1, ip2 = ipaddress.ip_address(parts[0]), ipaddress.ip_address(parts[1])
        except (TypeError, ValueError):
            return _err_pair("contains an invalid IP address")
        if isinstance(ip1, ipaddress.IPv6Address):
            return _err_pair("IPv4 address must be first; IPv6-first VIP is rejected")
        if isinstance(ip2, ipaddress.IPv4Address):
            return _err_pair("duplicate address family; pair must contain one IPv4 and one IPv6 address")
        vip_ipv4, vip_ipv6 = ip1, ip2
    else:
        try:
            parsed_ip = ipaddress.ip_address(raw_vip_str)
            if isinstance(parsed_ip, ipaddress.IPv6Address):
                record_error(errors, logger, msg.ha_ipv6_only_vip_rejected_msg(raw_vip_str))
                return errors
            vip_ipv4 = parsed_ip
        except (TypeError, ValueError):
            if not HOSTNAME_PATTERN.match(raw_vip_str) or len(raw_vip_str) > 253:
                record_error(errors, logger, msg.ha_vip_invalid_msg(raw_vip_str))
                return errors
            if c_host and c_host != raw_vip_str:
                record_error(errors, logger, msg.ha_vip_hostname_conflict_msg(raw_vip_str, c_host))
                return errors
            ok, resolved_ips = check_endpoint_reachability(raw_vip_str, reachability_checker=reachability_checker)
            if not ok:
                record_error(errors, logger, msg.ha_endpoint_unreachable_msg(raw_vip_str))
                return errors
            resolved_v4 = [ip for ip in resolved_ips if isinstance(ip, ipaddress.IPv4Address)]
            if not resolved_v4:
                record_error(errors, logger, msg.ha_ipv6_only_vip_rejected_msg(raw_vip_str))
                return errors
            vip_ipv4 = resolved_v4[0]
            vip_ipv6 = next((ip for ip in resolved_ips if isinstance(ip, ipaddress.IPv6Address)), None)

    if vip_ipv6 is not None:
        if vip_ipv6.is_loopback or vip_ipv6.is_link_local or vip_ipv6.is_multicast or vip_ipv6.is_unspecified or getattr(vip_ipv6, "ipv4_mapped", None) is not None:
            return _err_pair(f"IPv6 address '{vip_ipv6}' is not a usable unicast address")
        if vip_ipv6 not in ipaddress.IPv6Network("fc00::/7") and vip_ipv6 not in ipaddress.IPv6Network("2000::/3"):
            return _err_pair(f"IPv6 address '{vip_ipv6}' must be a global-unicast or unique-local address")
        admin_v6 = _admin_ipv6_networks(input_project_dir)
        if not admin_v6:
            return _err_pair(f"admin network has no IPv6 prefix configured for IPv6 VIP '{vip_ipv6}'")
        if not any(vip_ipv6 in net for net in admin_v6):
            return _err_pair(f"IPv6 VIP '{vip_ipv6}' does not sit in any admin network IPv6 prefix ({', '.join(str(n) for n in admin_v6)})")

    if c_host and (not HOSTNAME_PATTERN.match(c_host) or len(c_host) > 253):
        record_error(errors, logger, msg.ha_endpoint_invalid_msg(c_host))
        return errors

    ext_pool = deployed_cluster.get("pod_external_ip_range")
    for vip in filter(None, (vip_ipv4, vip_ipv6)):
        _validate_vip_conflicts(vip, ext_pool, mapping_rows, dhcp_ranges, oim_addresses, errors, logger)
    if vip_ipv4:
        cpn = _control_plane_network(mapping_rows, admin_networks, errors, logger)
        if cpn:
            _validate_subnet_compatibility(vip_ipv4, ext_pool, cpn, errors, logger)

    return errors


def is_applicable(input_project_dir: str) -> bool:
    """Return whether the PXE mapping selects a Kubernetes workload."""
    mapping_rows = load_pxe_mapping_rows(input_project_dir)
    return "kubernetes" in selected_workloads(mapping_rows)


def is_multi_subnet(
    input_project_dir: str,
    errors: list[str] | None = None,
) -> bool:
    """Return whether the PXE mapping places control-plane nodes in several subnets.

    Used by the caller to decide whether BGP input validation must run even
    when ``enable_k8s_ha`` is absent from the cluster entry (AC-007).

    *errors*, when supplied, receives address-resolution problems (node IPs
    that cannot be placed into a declared admin subnet).  Without it, those
    problems are silently discarded — callers that care about completeness
    should pass their own list.
    """
    mapping_rows = load_pxe_mapping_rows(input_project_dir)
    if "kubernetes" not in selected_workloads(mapping_rows):
        return False
    admin_networks, _, _ = _network_context(input_project_dir)
    resolution_errors: list[str] = [] if errors is None else errors
    _kubernetes_node_subnets(mapping_rows, admin_networks, resolution_errors, None)
    return len(_control_plane_subnets(mapping_rows, admin_networks)) > 1
