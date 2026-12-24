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
"""L2 semantic validation for Orchestrator network specifications."""

from __future__ import annotations

import ipaddress
import re
from logging import Logger
from typing import Any

from ..messages import orchestrator_messages as msg
from ..network_spec_fields import resolve_admin_network

AddressRange = tuple[ipaddress.IPv4Address, ipaddress.IPv4Address]
ConfiguredNetwork = tuple[str, ipaddress.IPv4Network]
ConfiguredRange = tuple[str, AddressRange]


def record_error(errors: list[str], logger: Logger | None, message: str) -> None:
    """Append and optionally log one validation error."""
    errors.append(message)
    if logger:
        logger.error(message)


def is_valid_ipv4(address: Any) -> bool:
    """Return whether a value represents an IPv4 address."""
    try:
        return ipaddress.ip_address(address).version == 4
    except (TypeError, ValueError):
        return False


def is_valid_ipv6(address: Any) -> bool:
    """Return whether a value represents an IPv6 address."""
    try:
        return ipaddress.ip_address(address).version == 6
    except (TypeError, ValueError):
        return False


GLOBAL_UNICAST = ipaddress.IPv6Network("2000::/3")
UNIQUE_LOCAL = ipaddress.IPv6Network("fc00::/7")
PODMAN_IPV6_PREFIX = ipaddress.IPv6Network("fd00:88::/64")
ADDITIONAL_IPV6_FIELDS = ("ipv6_subnet", "ipv6_netmask_bits", "ipv6_router")


def is_global_or_ula(address: Any) -> bool:
    """Return whether a value is a global unicast or unique-local IPv6 address."""
    try:
        parsed = ipaddress.IPv6Address(str(address).strip())
    except (TypeError, ValueError):
        return False
    return parsed in GLOBAL_UNICAST or parsed in UNIQUE_LOCAL


def _field(config: dict[str, Any], new: str, old: str) -> Any:
    """Return the canonical field value, falling back to the deprecated name."""
    value = config.get(new)
    return config.get(old, "") if value in (None, "") else value


def network_from_config(config: dict[str, Any]) -> ipaddress.IPv4Network | None:
    """Return the strict IPv4 network declared by a network entry.

    Reads ``ipv4_subnet``/``ipv4_netmask_bits`` and falls back to the
    deprecated ``subnet``/``netmask_bits`` names.
    """
    subnet = _field(config, "ipv4_subnet", "subnet")
    netmask = _field(config, "ipv4_netmask_bits", "netmask_bits")
    try:
        network = ipaddress.ip_network(f"{subnet}/{netmask}", strict=True)
    except (TypeError, ValueError):
        return None
    return network if isinstance(network, ipaddress.IPv4Network) else None


def ib_network_from_config(config: dict[str, Any]) -> ipaddress.IPv4Network | None:
    """Return the strict IPv4 network declared by an ib_network entry.

    Reads ``ipv4_subnet``/``ipv4_netmask_bits`` keys first (new format),
    falling back to ``subnet``/``netmask_bits`` (legacy format) for
    backward compatibility with existing configurations.
    """
    subnet = config.get('ipv4_subnet') or config.get('subnet', '')
    netmask = config.get('ipv4_netmask_bits') or config.get('netmask_bits', '')
    try:
        network = ipaddress.ip_network(
            f"{subnet}/{netmask}",
            strict=True,
        )
    except (TypeError, ValueError):
        return None
    return network if isinstance(network, ipaddress.IPv4Network) else None


def _address_range(value: Any) -> AddressRange | None:
    """Return ordered IPv4 range endpoints or None for an invalid range."""
    try:
        start_text, end_text = value.split("-", 1)
        start = ipaddress.ip_address(start_text)
        end = ipaddress.ip_address(end_text)
    except (AttributeError, ValueError):
        return None
    if not isinstance(start, ipaddress.IPv4Address):
        return None
    if not isinstance(end, ipaddress.IPv4Address) or start > end:
        return None
    return start, end


def _validate_network_entry(
    config: Any,
    label: str,
    errors: list[str],
    logger: Logger | None,
) -> tuple[ipaddress.IPv4Network | None, AddressRange | None]:
    """Validate subnet, router, and DHCP-range relationships for one entry."""
    if not isinstance(config, dict):
        record_error(errors, logger, msg.network_entry_type_msg(label))
        return None, None

    network = network_from_config(config)
    if network is None:
        record_error(errors, logger, msg.network_definition_invalid_msg(label))
        return None, None

    router = _field(config, "ipv4_router", "router")
    try:
        router_in_network = ipaddress.ip_address(router) in network
    except (TypeError, ValueError):
        router_in_network = False
    if not router_in_network:
        record_error(
            errors,
            logger,
            msg.router_outside_network_msg(label, str(router), str(network)),
        )

    dhcp_range = _address_range(_field(config, "ipv4_dynamic_range", "dynamic_range"))
    if dhcp_range is None:
        record_error(errors, logger, msg.dynamic_range_invalid_msg(label))
    elif not all(address in network for address in dhcp_range):
        record_error(
            errors,
            logger,
            msg.dynamic_range_outside_network_msg(label, str(network)),
        )

    return network, dhcp_range


def _validate_admin_ip(
    admin_config: dict[str, Any],
    network: ipaddress.IPv4Network | None,
    dhcp_range: AddressRange | None,
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate the primary OIM admin IP against its network and DHCP range."""
    admin_ip = _field(admin_config, "primary_oim_admin_ipv4", "primary_oim_admin_ip")
    if not is_valid_ipv4(admin_ip):
        record_error(errors, logger, msg.admin_ip_invalid_msg(str(admin_ip)))
        return

    parsed_admin_ip = ipaddress.ip_address(admin_ip)
    if network and parsed_admin_ip not in network:
        record_error(
            errors,
            logger,
            msg.admin_ip_outside_network_msg(str(admin_ip), str(network)),
        )
    if dhcp_range and dhcp_range[0] <= parsed_admin_ip <= dhcp_range[1]:
        record_error(errors, logger, msg.admin_ip_in_dynamic_range_msg())


def _validate_additional_subnets(
    admin_config: dict[str, Any],
    label: str,
    errors: list[str],
    logger: Logger | None,
) -> tuple[list[ConfiguredNetwork], list[ConfiguredRange]]:
    """Validate and return every additional subnet under an admin entry."""
    configured_networks: list[ConfiguredNetwork] = []
    configured_ranges: list[ConfiguredRange] = []
    additional_subnets = admin_config.get("additional_subnets", [])
    if not isinstance(additional_subnets, list):
        return configured_networks, configured_ranges

    for index, additional in enumerate(additional_subnets):
        subnet_label = f"{label}.additional_subnets[{index}]"
        additional_network, additional_range = _validate_network_entry(
            additional, subnet_label, errors, logger
        )
        if additional_network:
            configured_networks.append((subnet_label, additional_network))
        if additional_range:
            configured_ranges.append((subnet_label, additional_range))
    _validate_additional_ipv6(admin_config, label, errors, logger)
    return configured_networks, configured_ranges


def _ipv6_prefix(subnet: Any, bits: Any) -> ipaddress.IPv6Network | None:
    """Return the IPv6 prefix of a subnet/bits pair, or None when unusable."""
    try:
        return ipaddress.IPv6Network(f"{subnet}/{bits}", strict=False)
    except (TypeError, ValueError):
        return None


def _validate_additional_ipv6_router(
    router: str,
    oim_ipv6: str,
    prefix: ipaddress.IPv6Network,
    label: str,
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate the ipv6_router of one additional subnet against its own prefix."""
    try:
        address = ipaddress.IPv6Address(router)
    except ValueError:
        record_error(
            errors, logger,
            msg.network_spec_additional_ipv6_router_invalid_msg(label, router, str(prefix)),
        )
        return
    if oim_ipv6 and is_valid_ipv6(oim_ipv6) and address == ipaddress.IPv6Address(oim_ipv6):
        record_error(
            errors, logger,
            msg.network_spec_additional_ipv6_router_equals_oim_msg(label, router),
        )
        return
    if address.is_link_local:
        return
    if not is_global_or_ula(router) or address not in prefix:
        record_error(
            errors, logger,
            msg.network_spec_additional_ipv6_router_invalid_msg(label, router, str(prefix)),
        )


def _validate_additional_ipv6(
    admin_config: dict[str, Any],
    label: str,
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate the optional IPv6 fields of every additional subnet entry (FR-11.1).

    In dual-stack, ``ipv6_subnet`` and ``ipv6_netmask_bits`` go together, the
    prefix is global unicast or unique-local and overlaps neither the admin
    prefix, another additional prefix nor the reserved Podman prefix, and
    ``ipv6_router`` is link-local or inside the prefix. In ipv4-only (or absent)
    any non-empty IPv6 field is rejected.
    """
    entries = admin_config.get("additional_subnets", [])
    if not isinstance(entries, list):
        return
    is_dual_stack = str(admin_config.get("admin_addr_mode", "") or "").strip() == "dual-stack"
    oim_ipv6 = str(admin_config.get("primary_oim_admin_ipv6", "") or "").strip()
    seen: list[tuple[str, ipaddress.IPv6Network]] = [
        (f"{label} Podman reserved prefix", PODMAN_IPV6_PREFIX)
    ]
    admin_prefix = _ipv6_prefix(
        admin_config.get("ipv6_subnet"), admin_config.get("ipv6_netmask_bits")
    )
    if is_dual_stack and admin_prefix:
        seen.append((f"{label}.ipv6_subnet", admin_prefix))

    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        entry_label = f"{label}.additional_subnets[{index}]"
        values = {
            name: str(entry.get(name, "") or "").strip()
            for name in ADDITIONAL_IPV6_FIELDS
        }
        if not any(values.values()):
            continue
        if not is_dual_stack:
            for name, value in values.items():
                if value:
                    record_error(
                        errors, logger,
                        msg.network_spec_ipv6_fields_in_ipv4_only_msg(f"{entry_label}.{name}"),
                    )
            continue

        subnet, bits, router = (values[name] for name in ADDITIONAL_IPV6_FIELDS)
        if not subnet or not bits:
            missing, present = (
                ("ipv6_subnet", "ipv6_netmask_bits" if bits else "ipv6_router")
                if not subnet
                else ("ipv6_netmask_bits", "ipv6_subnet")
            )
            record_error(
                errors, logger,
                msg.network_spec_additional_ipv6_pair_msg(entry_label, missing, present),
            )
            continue
        if not is_global_or_ula(subnet):
            record_error(
                errors, logger,
                msg.network_spec_ipv6_not_global_or_ula_msg(f"{entry_label}.ipv6_subnet", subnet),
            )
        prefix = _ipv6_prefix(subnet, bits)
        if prefix is None:
            continue
        for other_label, other_prefix in seen:
            if prefix.overlaps(other_prefix):
                record_error(
                    errors, logger,
                    msg.network_spec_additional_ipv6_overlap_msg(
                        entry_label, str(prefix), other_label, str(other_prefix)
                    ),
                )
        seen.append((f"{entry_label}.ipv6_subnet", prefix))
        if router:
            _validate_additional_ipv6_router(
                router, oim_ipv6, prefix, entry_label, errors, logger
            )


def _ranges_overlap(first: AddressRange, second: AddressRange) -> bool:
    """Return whether two inclusive IPv4 ranges intersect."""
    return first[0] <= second[1] and second[0] <= first[1]


def _validate_admin_overlaps(
    configured_networks: list[ConfiguredNetwork],
    configured_ranges: list[ConfiguredRange],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Reject subnet and DHCP-range overlaps across all admin entries."""
    for index, (label, network) in enumerate(configured_networks):
        if any(
            network.overlaps(previous_network)
            for _, previous_network in configured_networks[:index]
        ):
            record_error(errors, logger, msg.subnet_overlap_msg(label))

    for index, (label, address_range) in enumerate(configured_ranges):
        if any(
            _ranges_overlap(address_range, previous_range)
            for _, previous_range in configured_ranges[:index]
        ):
            record_error(errors, logger, msg.dynamic_range_overlap_msg(label))


def _validate_admin_bmc_relationships(
    admin_entries: list[tuple[str, dict[str, Any]]],
    configured_ranges: list[ConfiguredRange],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate OIM BMC addresses against admin IPs and every DHCP pool."""
    admin_addresses = {
        str(_field(admin_config, "primary_oim_admin_ipv4", "primary_oim_admin_ip"))
        for _, admin_config in admin_entries
        if is_valid_ipv4(_field(admin_config, "primary_oim_admin_ipv4", "primary_oim_admin_ip"))
    }
    for label, admin_config in admin_entries:
        bmc_ip = _field(admin_config, "primary_oim_bmc_ipv4", "primary_oim_bmc_ip")
        if not bmc_ip or not is_valid_ipv4(bmc_ip):
            continue

        parsed_bmc_ip = ipaddress.ip_address(bmc_ip)
        if str(parsed_bmc_ip) in admin_addresses:
            record_error(
                errors,
                logger,
                msg.admin_bmc_ip_same_msg(label, str(bmc_ip)),
            )

        for range_label, address_range in configured_ranges:
            if address_range[0] <= parsed_bmc_ip <= address_range[1]:
                record_error(
                    errors,
                    logger,
                    msg.bmc_ip_in_dynamic_range_msg(
                        label, str(bmc_ip), range_label
                    ),
                )


def _validate_ib_admin_relationships(
    all_admin_networks: list[ConfiguredNetwork],
    ib_networks: list[ConfiguredNetwork],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate that IB and admin subnets do not overlap."""
    for ib_label, ib_network in ib_networks:
        for admin_label, admin_network in all_admin_networks:
            if ib_network.overlaps(admin_network):
                record_error(
                    errors,
                    logger,
                    msg.ib_admin_subnet_overlap_msg(
                        ib_label,
                        str(ib_network),
                        admin_label,
                        str(admin_network),
                    ),
                )


def _validate_ib_ipv6_config(
    ib_config: dict[str, Any],
    label: str,
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate IPv6 subnet/netmask pair on an IB network entry.

    IPv6 fields are required when ``ib_addr_mode`` is ``ipv6-only`` or
    ``dual-stack``; otherwise they are optional.
    """
    ipv6_subnet = str(ib_config.get("ipv6_subnet", "") or "").strip()
    ipv6_netmask = str(ib_config.get("ipv6_netmask_bits", "") or "").strip()
    ib_addr_mode = str(ib_config.get("ib_addr_mode", "") or "").strip()
    ipv6_required = ib_addr_mode in ("ipv6-only", "dual-stack")

    if not ipv6_subnet and not ipv6_netmask:
        if ipv6_required:
            record_error(
                errors, logger,
                msg.ib_ipv6_required_for_mode_msg(label, ib_addr_mode),
            )
        return

    if ipv6_subnet and not ipv6_netmask:
        record_error(errors, logger, msg.ib_ipv6_netmask_required_msg(label))
        return

    if ipv6_netmask and not ipv6_subnet:
        record_error(errors, logger, msg.ib_ipv6_subnet_required_msg(label))
        return

    try:
        network = ipaddress.ip_network(
            f"{ipv6_subnet}/{ipv6_netmask}", strict=False,
        )
        if not isinstance(network, ipaddress.IPv6Network):
            raise ValueError("not IPv6")
    except (TypeError, ValueError):
        record_error(errors, logger, msg.ib_ipv6_subnet_invalid_msg(label))


def _validate_admin_ipv6_config(
    admin_config: dict[str, Any],
    label: str,
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate admin IPv6 fields against admin_addr_mode.

    In dual-stack: ipv6_subnet, ipv6_netmask_bits, primary_oim_admin_ipv6
    are required, and OIM IPv6 must be inside the prefix.
    In ipv4-only (or absent): any non-empty IPv6 field is rejected.
    """
    admin_addr_mode = str(
        admin_config.get("admin_addr_mode", "") or ""
    ).strip()
    ipv6_subnet = str(admin_config.get("ipv6_subnet", "") or "").strip()
    ipv6_netmask = str(
        admin_config.get("ipv6_netmask_bits", "") or ""
    ).strip()
    oim_ipv6 = str(
        admin_config.get("primary_oim_admin_ipv6", "") or ""
    ).strip()
    ipv6_router = str(admin_config.get("ipv6_router", "") or "").strip()

    ipv6_fields_present = ipv6_subnet or ipv6_netmask or oim_ipv6 or ipv6_router
    is_dual_stack = admin_addr_mode == "dual-stack"

    # Reject IPv6 fields in ipv4-only mode.
    if not is_dual_stack and ipv6_fields_present:
        for field, value in (
            ("ipv6_subnet", ipv6_subnet),
            ("ipv6_netmask_bits", ipv6_netmask),
            ("primary_oim_admin_ipv6", oim_ipv6),
            ("ipv6_router", ipv6_router),
        ):
            if value:
                record_error(
                    errors, logger,
                    msg.network_spec_ipv6_fields_in_ipv4_only_msg(field),
                )
        return

    if not is_dual_stack:
        return

    # In dual-stack, all three IPv6 fields are required.
    for field, value in (
        ("ipv6_subnet", ipv6_subnet),
        ("ipv6_netmask_bits", ipv6_netmask),
        ("primary_oim_admin_ipv6", oim_ipv6),
    ):
        if not value:
            record_error(
                errors, logger,
                msg.network_spec_ipv6_field_required_dual_stack_msg(field),
            )

    for field, value in (
        ("admin_network.ipv6_subnet", ipv6_subnet),
        ("admin_network.primary_oim_admin_ipv6", oim_ipv6),
    ):
        if value and not is_global_or_ula(value):
            record_error(
                errors, logger,
                msg.network_spec_ipv6_not_global_or_ula_msg(field, value),
            )

    prefix = None
    if ipv6_subnet and ipv6_netmask:
        try:
            prefix = ipaddress.IPv6Network(
                f"{ipv6_subnet}/{ipv6_netmask}", strict=False
            )
        except (ValueError, TypeError):
            prefix = None  # format errors caught by JSON schema

    # Validate OIM IPv6 is inside the prefix.
    if prefix and oim_ipv6 and is_valid_ipv6(oim_ipv6):
        if ipaddress.IPv6Address(oim_ipv6) not in prefix:
            record_error(
                errors, logger,
                msg.network_spec_oim_ipv6_outside_prefix_msg(
                    oim_ipv6, str(prefix)
                ),
            )

    if ipv6_router:
        _validate_ipv6_router(ipv6_router, oim_ipv6, prefix, errors, logger)


def _prefix_text(prefix: ipaddress.IPv6Network | None) -> str:
    """Return the admin prefix for messages, or a placeholder when unknown."""
    return str(prefix) if prefix is not None else "the admin IPv6 prefix"


def _validate_ipv6_router(
    router: str,
    oim_ipv6: str,
    prefix: ipaddress.IPv6Network | None,
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate the optional IPv6 default route for dual-stack nodes."""
    try:
        address = ipaddress.IPv6Address(router)
    except ValueError:
        record_error(
            errors, logger,
            msg.network_spec_ipv6_router_invalid_msg(router, _prefix_text(prefix)),
        )
        return
    if oim_ipv6 and is_valid_ipv6(oim_ipv6) and address == ipaddress.IPv6Address(oim_ipv6):
        record_error(errors, logger, msg.network_spec_ipv6_router_equals_oim_msg(router))
        return
    if address.is_link_local:
        return
    if not is_global_or_ula(router) or (prefix is not None and address not in prefix):
        record_error(
            errors, logger,
            msg.network_spec_ipv6_router_invalid_msg(router, _prefix_text(prefix)),
        )


HOSTNAME_LABEL = r"(?!-)[A-Za-z0-9-]{1,63}(?<!-)"


def _is_hostname(value: str) -> bool:
    """Return whether a value is an RFC 1123 hostname that is not an IP literal."""
    if not value or len(value) > 253 or is_valid_ipv4(value) or ":" in value:
        return False
    return all(re.fullmatch(HOSTNAME_LABEL, label) for label in value.rstrip(".").split("."))


def _validate_service_lists(
    admin_config: dict[str, Any], errors: list[str], logger: Logger | None
) -> None:
    """Validate dns (addresses only) and ntp_servers (address or hostname)."""
    dns = admin_config.get("dns") or []
    if isinstance(dns, list):
        for index, value in enumerate(dns):
            text = str(value).strip()
            if not (is_valid_ipv4(text) or is_global_or_ula(text)):
                record_error(errors, logger, msg.network_spec_dns_invalid_msg(index, text))

    ntp_servers = admin_config.get("ntp_servers") or []
    if isinstance(ntp_servers, list):
        for index, entry in enumerate(ntp_servers):
            if not isinstance(entry, dict):
                continue
            text = str(entry.get("address", "")).strip()
            if not (is_valid_ipv4(text) or is_global_or_ula(text) or _is_hostname(text)):
                record_error(errors, logger, msg.network_spec_ntp_address_invalid_msg(index, text))


def _resolve_admin_aliases(
    admin_config: dict[str, Any],
    admin_label: str,
    errors: list[str],
    warnings: list[str] | None,
    logger: Logger | None,
) -> dict[str, Any]:
    """Map deprecated admin_network names to canonical names and report them."""
    normalized, deprecated, conflicts = resolve_admin_network(admin_config)
    prefix = admin_label.rsplit(".admin_network", 1)[0]
    for label, old, new in deprecated:
        if any(c[0] == label and c[1] == old for c in conflicts):
            continue
        message = msg.network_spec_deprecated_field_msg(f"{prefix}.{label}", old, new)
        if warnings is not None:
            warnings.append(message)
        if logger:
            logger.warning(message)
    for label, old, old_value, new, new_value in conflicts:
        record_error(
            errors, logger,
            msg.network_spec_field_alias_conflict_msg(
                f"{prefix}.{label}", old, old_value, new, new_value
            ),
        )
    return normalized


def validate(
    config_data: Any,
    logger: Logger | None = None,
    warnings: list[str] | None = None,
) -> list[str]:
    """Validate the complete L2 network specification contract.

    Args:
        config_data: Parsed ``network_spec.yml`` data.
        logger: Optional validation logger.
        warnings: Optional list that receives non-blocking deprecation warnings.

    Returns:
        Validation error messages, or an empty list for valid input.
    """
    errors: list[str] = []
    if not isinstance(config_data, dict) or not config_data:
        record_error(errors, logger, msg.NETWORK_SPEC_EMPTY_MSG)
        return errors

    networks = config_data.get("Networks")
    if not isinstance(networks, list) or not networks:
        record_error(errors, logger, msg.NETWORK_SPEC_NETWORKS_REQUIRED_MSG)
        return errors

    admin_entries: list[tuple[str, dict[str, Any]]] = []
    all_admin_networks: list[ConfiguredNetwork] = []
    configured_ranges: list[ConfiguredRange] = []
    ib_networks: list[ConfiguredNetwork] = []

    for index, entry in enumerate(networks):
        if not isinstance(entry, dict):
            continue

        admin_config = entry.get("admin_network")
        if isinstance(admin_config, dict):
            admin_label = f"Networks[{index}].admin_network"
            admin_config = _resolve_admin_aliases(
                admin_config, admin_label, errors, warnings, logger
            )
            admin_entries.append((admin_label, admin_config))
            primary_network, primary_range = _validate_network_entry(
                admin_config, admin_label, errors, logger
            )
            if admin_config.get("ipv4_netmask_bits") is None:
                record_error(
                    errors, logger, msg.NETWORK_SPEC_NETMASK_REQUIRED_MSG
                )
            _validate_admin_ip(
                admin_config, primary_network, primary_range, errors, logger
            )
            _validate_admin_ipv6_config(
                admin_config, admin_label, errors, logger
            )
            _validate_service_lists(admin_config, errors, logger)
            if primary_network:
                primary_entry = (admin_label, primary_network)
                all_admin_networks.append(primary_entry)
            if primary_range:
                configured_ranges.append((admin_label, primary_range))
            additional_networks, additional_ranges = (
                _validate_additional_subnets(
                    admin_config, admin_label, errors, logger
                )
            )
            all_admin_networks.extend(additional_networks)
            configured_ranges.extend(additional_ranges)

        ib_config = entry.get("ib_network")
        if isinstance(ib_config, dict):
            ib_label = f"Networks[{index}].ib_network"
            ib_addr_mode = str(
                ib_config.get("ib_addr_mode", "") or ""
            ).strip()

            # IPv4 network validation — skip for ipv6-only mode
            if ib_addr_mode != "ipv6-only":
                ib_network = ib_network_from_config(ib_config)
                if ib_network is None:
                    record_error(
                        errors,
                        logger,
                        msg.network_definition_invalid_msg(ib_label),
                    )
                else:
                    ib_networks.append((ib_label, ib_network))

            _validate_ib_ipv6_config(ib_config, ib_label, errors, logger)

    if not admin_entries:
        record_error(errors, logger, msg.NETWORK_SPEC_ADMIN_REQUIRED_MSG)
        return errors

    _validate_admin_overlaps(
        all_admin_networks, configured_ranges, errors, logger
    )
    _validate_admin_bmc_relationships(
        admin_entries, configured_ranges, errors, logger
    )
    _validate_ib_admin_relationships(
        all_admin_networks,
        ib_networks,
        errors,
        logger,
    )
    return errors
