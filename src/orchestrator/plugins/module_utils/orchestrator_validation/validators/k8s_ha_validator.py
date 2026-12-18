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
from logging import Logger
from typing import Any, Callable

from ..messages import orchestrator_messages as msg
from .network_spec_validator import record_error
from ..network_spec_fields import normalize_networks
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
    """Validate form and reachability of an endpoint (hostname, IPv4 or IPv6).

    For hostnames, resolves DNS and returns all unique resolved addresses in
    system resolver order without forcing an address family preference.
    When reachability_checker is supplied, runs it on the endpoint.
    """
    if reachability_checker is not None:
        if not reachability_checker(endpoint):
            return False, []

    # Check if endpoint is direct IP
    try:
        ip = ipaddress.ip_address(endpoint)
        return True, [ip]
    except (TypeError, ValueError):
        pass

    # Must be a valid hostname
    if not HOSTNAME_PATTERN.match(endpoint) or len(endpoint) > 253:
        return False, []

    try:
        addr_info = socket.getaddrinfo(
            endpoint, None, socket.AF_UNSPEC, socket.SOCK_STREAM
        )
    except (socket.gaierror, socket.herror, OSError):
        return False, []

    resolved: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for _, _, _, _, sockaddr in addr_info:
        ip_str = sockaddr[0]
        try:
            addr = ipaddress.ip_address(ip_str)
            if addr not in resolved:
                resolved.append(addr)
        except (TypeError, ValueError):
            continue

    if not resolved:
        return False, []
    return True, resolved


def _normalized_network_spec(input_project_dir: str) -> Any:
    """Load network_spec.yml with canonical and deprecated admin_network names filled."""
    data = load_project_yaml(input_project_dir, "network_spec.yml")
    if isinstance(data, dict) and isinstance(data.get("Networks"), list):
        try:
            data = {**data, "Networks": normalize_networks(data["Networks"], keep_deprecated=True)}
        except ValueError:
            pass  # the network_spec validator reports the conflicting names
    return data


def _network_from_entry(entry: Any) -> ipaddress.IPv4Network | None:
    """Return an IPv4 network declared by an admin-network entry."""
    if not isinstance(entry, dict):
        return None
    try:
        subnet = entry.get("ipv4_subnet") or entry.get("subnet", "")
        netmask = entry.get("ipv4_netmask_bits") or entry.get("netmask_bits", "")
        network = ipaddress.ip_network(f"{subnet}/{netmask}", strict=False)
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
    data = _normalized_network_spec(input_project_dir)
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
        "ADMIN_IPV4": set(),
        "BMC_IPV4": set(),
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
            address = ipaddress.ip_address(row.get("ADMIN_IPV4", ""))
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
    external_pool: Any,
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

    if isinstance(vip, ipaddress.IPv4Address):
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

        parsed_external = parse_ipv4_range_or_cidr(external_pool)
        if parsed_external and parsed_external[0] <= vip <= parsed_external[1]:
            record_error(
                errors,
                logger,
                msg.ha_vip_external_pool_conflict_msg(
                    vip_text, str(external_pool)
                ),
            )


def _validate_subnet_compatibility(
    vip: ipaddress.IPv4Address,
    external_pool: Any,
    control_plane_network: ipaddress.IPv4Network,
    errors: list[str],
    logger: Logger | None,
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

    parsed_external = parse_ipv4_range_or_cidr(external_pool)
    if parsed_external and not all(
        address in control_plane_network for address in parsed_external
    ):
        record_error(
            errors,
            logger,
            msg.ha_external_pool_control_plane_subnet_msg(
                str(external_pool), str(control_plane_network)
            ),
        )


def validate_deployed_cluster_ha(
    deployed_cluster: Any,
    input_project_dir: str,
    logger: Logger | None = None,
    reachability_checker: Callable[[str], bool] | None = None,
) -> list[str]:
    """Validate Kubernetes HA settings on the deployed ``service_k8s_cluster``.

    Supports a single API endpoint field (virtual_ip_address or cluster_api_endpoint)
    accepting an IPv4 address, a dual-stack pair (<ipv4_vip>,<ipv6_vip> with IPv4 first),
    or a hostname resolving to at least an IPv4 address. Rejects IPv6-only VIPs
    and invalid VIP pairs.
    """
    errors: list[str] = []
    if not isinstance(deployed_cluster, dict):
        return errors

    mapping_rows = load_pxe_mapping_rows(input_project_dir)
    if "kubernetes" not in selected_workloads(mapping_rows):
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
    if raw_vip is None:
        raw_vip = deployed_cluster.get("cluster_api_endpoint")
    if raw_vip is None or not str(raw_vip).strip():
        record_error(
            errors,
            logger,
            msg.ha_field_required_msg(
                "virtual_ip_address", "an IPv4 address, dual-stack pair, or hostname"
            ),
        )
        return errors

    raw_vip_str = str(raw_vip).strip()
    custom_hostname = deployed_cluster.get("k8s_vip_hostname")
    c_host = str(custom_hostname).strip() if custom_hostname is not None else ""

    vip_ipv4: ipaddress.IPv4Address | None = None
    vip_ipv6: ipaddress.IPv6Address | None = None

    if "," in raw_vip_str:
        parts = [p.strip() for p in raw_vip_str.split(",") if p.strip()]
        if len(parts) != 2:
            record_error(
                errors,
                logger,
                msg.ha_vip_pair_invalid_msg(
                    raw_vip_str, "must contain exactly two addresses (IPv4 first, then IPv6)"
                ),
            )
            return errors
        try:
            ip1 = ipaddress.ip_address(parts[0])
            ip2 = ipaddress.ip_address(parts[1])
        except (TypeError, ValueError):
            record_error(
                errors,
                logger,
                msg.ha_vip_pair_invalid_msg(
                    raw_vip_str, "contains an invalid IP address"
                ),
            )
            return errors

        if isinstance(ip1, ipaddress.IPv6Address):
            record_error(
                errors,
                logger,
                msg.ha_vip_pair_invalid_msg(
                    raw_vip_str, "IPv4 address must be first; IPv6-first VIP is rejected"
                ),
            )
            return errors
        if isinstance(ip2, ipaddress.IPv4Address):
            record_error(
                errors,
                logger,
                msg.ha_vip_pair_invalid_msg(
                    raw_vip_str,
                    "duplicate address family; pair must contain one IPv4 and one IPv6 address",
                ),
            )
            return errors

        vip_ipv4 = ip1
        vip_ipv6 = ip2
    else:
        try:
            parsed_ip = ipaddress.ip_address(raw_vip_str)
            if isinstance(parsed_ip, ipaddress.IPv6Address):
                record_error(
                    errors,
                    logger,
                    msg.ha_ipv6_only_vip_rejected_msg(raw_vip_str),
                )
                return errors
            vip_ipv4 = parsed_ip
        except (TypeError, ValueError):
            # Not an IP literal; must be a hostname
            if not HOSTNAME_PATTERN.match(raw_vip_str) or len(raw_vip_str) > 253:
                record_error(errors, logger, msg.ha_vip_invalid_msg(raw_vip_str))
                return errors

            if c_host and c_host != raw_vip_str:
                record_error(
                    errors,
                    logger,
                    msg.ha_vip_hostname_conflict_msg(raw_vip_str, c_host),
                )
                return errors

            is_reachable, resolved_ips = check_endpoint_reachability(
                raw_vip_str, reachability_checker=reachability_checker
            )
            if not is_reachable:
                record_error(
                    errors,
                    logger,
                    msg.ha_endpoint_unreachable_msg(raw_vip_str),
                )
                return errors

            resolved_v4 = [
                ip for ip in resolved_ips if isinstance(ip, ipaddress.IPv4Address)
            ]
            resolved_v6 = [
                ip for ip in resolved_ips if isinstance(ip, ipaddress.IPv6Address)
            ]

            if not resolved_v4:
                record_error(
                    errors,
                    logger,
                    msg.ha_ipv6_only_vip_rejected_msg(raw_vip_str),
                )
                return errors

            vip_ipv4 = resolved_v4[0]
            if resolved_v6:
                vip_ipv6 = resolved_v6[0]

    # Validate k8s_vip_hostname if provided
    if c_host:
        if not HOSTNAME_PATTERN.match(c_host) or len(c_host) > 253:
            record_error(errors, logger, msg.ha_endpoint_invalid_msg(c_host))
            return errors

    admin_networks, dhcp_ranges, oim_addresses = _network_context(
        input_project_dir
    )
    external_pool = deployed_cluster.get("pod_external_ip_range")

    if vip_ipv4:
        _validate_vip_conflicts(
            vip_ipv4,
            external_pool,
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
                vip_ipv4,
                external_pool,
                control_plane_network,
                errors,
                logger,
            )

    if vip_ipv6:
        _validate_vip_conflicts(
            vip_ipv6,
            external_pool,
            mapping_rows,
            dhcp_ranges,
            oim_addresses,
            errors,
            logger,
        )

    return errors


def is_applicable(input_project_dir: str) -> bool:
    """Return whether the PXE mapping selects a Kubernetes workload."""
    mapping_rows = load_pxe_mapping_rows(input_project_dir)
    return "kubernetes" in selected_workloads(mapping_rows)
