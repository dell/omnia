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
from collections import Counter
from collections.abc import Collection, Mapping
from logging import Logger
from typing import Any

from ...metallb_bgp import validate_bgp_input
from ..messages import orchestrator_messages as msg
from .functional_group_rules import record_warning
from .network_spec_validator import record_error
from .omnia_config_validator import (
    ExternalEntry,
    external_range_entries,
    AddressRange,
    load_project_yaml,
    load_pxe_mapping_rows,
    parse_ipv4_range_or_cidr,
    selected_workloads,
)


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
    }
    for row in rows:
        for field in mapped:
            try:
                address = ipaddress.ip_address(row.get(field, ""))
            except (TypeError, ValueError):
                continue
            if isinstance(address, ipaddress.IPv4Address):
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
    vip: ipaddress.IPv4Address,
    external_entries: list[ExternalEntry],
    mapping_rows: list[dict[str, str]],
    dhcp_ranges: list[AddressRange],
    oim_addresses: dict[str, set[str]],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Reject VIP collisions with OIM, node, DHCP, and MetalLB addresses."""
    vip_text = str(vip)
    for field, addresses in oim_addresses.items():
        if vip_text in addresses:
            record_error(
                errors,
                logger,
                msg.ha_vip_address_conflict_msg(vip_text, field),
            )
    for field, addresses in _mapped_addresses(mapping_rows).items():
        if vip_text in addresses:
            record_error(
                errors,
                logger,
                msg.ha_vip_address_conflict_msg(vip_text, field),
            )

    matching_dhcp = [
        f"{address_range[0]}-{address_range[1]}"
        for address_range in dhcp_ranges
        if address_range[0] <= vip <= address_range[1]
    ]
    if matching_dhcp:
        record_error(
            errors,
            logger,
            msg.ha_vip_dhcp_conflict_msg(vip_text, matching_dhcp),
        )

    for entry in external_entries:
        entry_field, external_pool = entry.field, entry.address
        parsed_external = parse_ipv4_range_or_cidr(external_pool)
        if parsed_external and parsed_external[0] <= vip <= parsed_external[1]:
            record_error(
                errors,
                logger,
                msg.ha_vip_external_pool_conflict_msg(
                    vip_text, str(external_pool), entry_field
                ),
            )


def _subnet_gateways(input_project_dir: str) -> dict[ipaddress.IPv4Network, ipaddress.IPv4Address]:
    """Return the router address of every admin subnet declared in network_spec.yml."""
    data = load_project_yaml(input_project_dir, "network_spec.yml")
    gateways: dict[ipaddress.IPv4Network, ipaddress.IPv4Address] = {}
    networks = data.get("Networks") if isinstance(data, dict) else None
    for item in networks if isinstance(networks, list) else []:
        admin = item.get("admin_network") if isinstance(item, dict) else None
        if not isinstance(admin, dict):
            continue
        for entry in [admin, *(admin.get("additional_subnets") or [])]:
            network = _network_from_entry(entry)
            try:
                router = ipaddress.ip_address(str(entry.get("router", "")).strip())
            except (AttributeError, ValueError):
                continue
            if network and isinstance(router, ipaddress.IPv4Address):
                gateways[network] = router
    return gateways


def _validate_subnet_compatibility(
    vip: ipaddress.IPv4Address,
    external_entries: list[ExternalEntry],
    control_plane_network: ipaddress.IPv4Network,
    errors: list[str],
    logger: Logger | None,
    gateway: ipaddress.IPv4Address | None = None,
) -> None:
    """Validate kube-vip and MetalLB pool placement on the control-plane L2."""
    if (
        vip not in control_plane_network
        or vip == control_plane_network.network_address
        or vip == control_plane_network.broadcast_address
    ):
        record_error(
            errors,
            logger,
            msg.ha_vip_control_plane_subnet_msg(
                str(vip), str(control_plane_network)
            ),
        )

    for entry in external_entries:
        entry_field, external_pool = entry.field, entry.address
        parsed_external = parse_ipv4_range_or_cidr(external_pool)
        if parsed_external and not all(
            address in control_plane_network for address in parsed_external
        ):
            record_error(
                errors,
                logger,
                msg.ha_external_pool_control_plane_subnet_msg(
                    str(external_pool), str(control_plane_network), entry_field
                ),
            )
        if (
            gateway is not None
            and parsed_external
            and parsed_external[0] <= gateway <= parsed_external[1]
        ):
            record_error(
                errors,
                logger,
                msg.ha_external_pool_gateway_msg(
                    str(external_pool), str(gateway), str(control_plane_network), entry_field
                ),
            )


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
    external_entries: list[ExternalEntry],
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
    for entry in external_entries:
        pool = parse_ipv4_range_or_cidr(entry.address)
        if pool is None:
            continue
        overlapping = [
            str(network)
            for network in sorted(node_subnets)
            if pool[0] <= network.broadcast_address and network.network_address <= pool[1]
        ]
        if overlapping:
            record_warning(
                logger, msg.bgp_pool_node_subnet_msg(str(entry.address), overlapping, entry.field), warnings
            )


def validate_deployed_cluster_ha(
    deployed_cluster: Any,
    input_project_dir: str,
    logger: Logger | None = None,
    warnings: list[str] | None = None,
) -> list[str]:
    """Validate Kubernetes HA settings on the deployed ``service_k8s_cluster``.

    The HA parameters now live on the cluster entry they qualify, so there is
    no cluster_name join to reconcile and no mismatch error class. What remains
    is the genuine network validation: the virtual IP must not collide with a
    mapped node, a DHCP range, an OIM address, or the external pool, and it
    must sit in the control-plane subnet.

    Args:
        deployed_cluster: The ``service_k8s_cluster`` entry whose ``deployment``
            is true.
        input_project_dir: Current project input directory.
        logger: Optional validation logger.
        warnings: Optional list that receives non-blocking advisory messages
            (also written to the validation log).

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
                external_range_entries(deployed_cluster),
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
    raw_vip = deployed_cluster.get("virtual_ip_address")
    if raw_vip is None or not str(raw_vip).strip():
        record_error(
            errors,
            logger,
            msg.ha_field_required_msg("virtual_ip_address", "an IPv4 address"),
        )
        return errors
    try:
        vip = ipaddress.ip_address(raw_vip)
    except (TypeError, ValueError):
        record_error(errors, logger, msg.ha_vip_invalid_msg(str(raw_vip or "")))
        return errors
    if not isinstance(vip, ipaddress.IPv4Address):
        record_error(errors, logger, msg.ha_vip_invalid_msg(str(raw_vip or "")))
        return errors

    external_entries = external_range_entries(deployed_cluster)
    _validate_vip_conflicts(
        vip,
        external_entries,
        mapping_rows,
        dhcp_ranges,
        oim_addresses,
        errors,
        logger,
    )
    control_plane_network = _control_plane_network(
        mapping_rows, admin_networks, errors, logger
    )
    if control_plane_network:
        _validate_subnet_compatibility(
            vip,
            external_entries,
            control_plane_network,
            errors,
            logger,
            _subnet_gateways(input_project_dir).get(control_plane_network),
        )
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
