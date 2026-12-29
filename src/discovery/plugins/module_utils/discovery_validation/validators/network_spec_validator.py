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

"""
L2 (semantic) validator for network_spec.yml — admin IPv6 fields.

Validates cross-field constraints for admin_addr_mode, ipv6_subnet,
ipv6_netmask_bits and primary_oim_admin_ipv6.  Rules are aligned with
the Orchestrator's network_spec_validator so that the same
network_spec.yml validates in both domains.
"""

import ipaddress

from ..messages.discovery_messages import (
    NETWORK_SPEC_ADMIN_ADDR_MODE_INVALID_MSG,
    NETWORK_SPEC_ADMIN_ADDR_MODE_IPV6_ONLY_MSG,
    NETWORK_SPEC_IB_ADDR_MODE_INVALID_MSG,
    NETWORK_SPEC_DUAL_STACK_UNSUPPORTED_MECHANISM_MSG,
    NETWORK_SPEC_IB_IPV6_NETMASK_REQUIRED_MSG,
    NETWORK_SPEC_IB_IPV6_REQUIRED_FOR_MODE_MSG,
    NETWORK_SPEC_IB_IPV6_SUBNET_INVALID_MSG,
    NETWORK_SPEC_IB_IPV6_SUBNET_REQUIRED_MSG,
    NETWORK_SPEC_IB_MODE_NEEDS_DUAL_STACK_MSG,
    NETWORK_SPEC_DEPRECATED_ALIAS_CONFLICT_MSG,
    NETWORK_SPEC_DEPRECATED_ALIAS_WARNING_MSG,
    NETWORK_SPEC_IPV6_FIELD_REQUIRED_DUAL_STACK_MSG,
    NETWORK_SPEC_IPV6_FIELDS_IN_IPV4_ONLY_MSG,
    NETWORK_SPEC_OIM_IPV6_OUTSIDE_PREFIX_MSG,
)

# FR-5.1: Deprecated field aliases in network_spec admin_network.  The names
# are the ones Orchestrator uses (ER-ORCH-013 FR-10.1), so a network_spec.yml
# that is valid for Orchestrator is valid for Discovery.
_NETWORK_SPEC_ALIASES = [
    # (new_name, old_name)
    ("ipv4_subnet", "subnet"),
    ("ipv4_netmask_bits", "netmask_bits"),
    ("primary_oim_admin_ipv4", "primary_oim_admin_ip"),
    ("primary_oim_bmc_ipv4", "primary_oim_bmc_ip"),
    ("ipv4_router", "router"),
    ("ipv4_dynamic_range", "dynamic_range"),
]

# admin_network.additional_subnets[] entries (the list keeps its name).
_SUBNET_ENTRY_ALIASES = [
    ("ipv4_subnet", "subnet"),
    ("ipv4_netmask_bits", "netmask_bits"),
    ("ipv4_router", "router"),
    ("ipv4_dynamic_range", "dynamic_range"),
]


def _report(errors, msg, logger=None):
    """Append an error message and mirror it to the logger when present."""
    errors.append(msg)
    if logger:
        logger.error(msg)


def _resolve_aliases(config, aliases, prefix, errors, warnings, logger=None):
    """Resolve deprecated names of one mapping to their canonical names.

    Same semantics as the Orchestrator resolver: a deprecated name that is
    present (even with an empty value) is reported with a warning; when the
    canonical name is absent the value is copied to it; when both are present
    with different values it is an error.  *prefix* qualifies the names in
    the messages.
    """
    for new_name, old_name in aliases:
        if old_name not in config:
            continue
        old_val = str(config.get(old_name, "") or "").strip()
        old_label, new_label = f"{prefix}{old_name}", f"{prefix}{new_name}"
        if new_name in config:
            new_val = str(config.get(new_name, "") or "").strip()
            if new_val != old_val:
                _report(
                    errors,
                    NETWORK_SPEC_DEPRECATED_ALIAS_CONFLICT_MSG.format(
                        old_name=old_label, new_name=new_label,
                        old_value=old_val, new_value=new_val,
                    ),
                    logger,
                )
                continue
        else:
            # Promote old -> new so downstream code sees the canonical name.
            config[new_name] = config[old_name]
        warnings.append(
            NETWORK_SPEC_DEPRECATED_ALIAS_WARNING_MSG.format(
                old_name=old_label, new_name=new_label,
            )
        )


def _resolve_admin_aliases(admin_config, errors, warnings, logger=None):
    """Resolve deprecated field aliases in admin_network (FR-5.1).

    Covers the admin_network fields and every additional_subnets entry.
    """
    _resolve_aliases(
        admin_config, _NETWORK_SPEC_ALIASES, "", errors, warnings, logger,
    )
    subnets = admin_config.get("additional_subnets")
    if isinstance(subnets, list):
        for index, entry in enumerate(subnets):
            if isinstance(entry, dict):
                _resolve_aliases(
                    entry, _SUBNET_ENTRY_ALIASES,
                    f"additional_subnets[{index}].", errors, warnings, logger,
                )


_ADMIN_ADDR_MODES = ("ipv4-only", "dual-stack")
_IB_ADDR_MODES = ("ipv4-only", "dual-stack", "ipv6-only")


def _mode_text(config, key):
    """Return the stripped mode value as written; '' when absent or empty."""
    value = config.get(key)
    return "" if value is None else str(value).strip()


def _validate_admin_addr_mode(admin_config, errors, logger=None):
    """Check admin_addr_mode is a supported value; return True when it is.

    The L1 schema check does not look inside Networks[], so a typo such as
    'dual_stack' would otherwise be treated silently as 'ipv4-only'.
    """
    mode = _mode_text(admin_config, "admin_addr_mode")
    if not mode or mode in _ADMIN_ADDR_MODES:
        return True
    if mode == "ipv6-only":
        _report(errors, NETWORK_SPEC_ADMIN_ADDR_MODE_IPV6_ONLY_MSG, logger)
    else:
        _report(errors, NETWORK_SPEC_ADMIN_ADDR_MODE_INVALID_MSG.format(value=mode), logger)
    return False


def _validate_ib_addr_mode(ib_config, errors, logger=None):
    """Check ib_addr_mode is a supported value; return True when it is."""
    mode = _mode_text(ib_config, "ib_addr_mode")
    if not mode or mode in _IB_ADDR_MODES:
        return True
    _report(errors, NETWORK_SPEC_IB_ADDR_MODE_INVALID_MSG.format(value=mode), logger)
    return False


def _validate_ib_ipv6_config(ib_config, errors, logger=None):
    """Validate the IPv6 subnet/netmask pair of ib_network.

    Same rules as the Orchestrator validator, so a file valid for
    Orchestrator is valid for Discovery:
    - ipv6_subnet and ipv6_netmask_bits are required when ib_addr_mode is
      'dual-stack' or 'ipv6-only'; otherwise they are optional (and ignored
      in 'ipv4-only').
    - One of the pair without the other is an error.
    - The pair must form a valid IPv6 network.
    """
    ipv6_subnet = str(ib_config.get("ipv6_subnet", "") or "").strip()
    ipv6_netmask = str(ib_config.get("ipv6_netmask_bits", "") or "").strip()
    ib_addr_mode = str(ib_config.get("ib_addr_mode", "") or "").strip()

    if not ipv6_subnet and not ipv6_netmask:
        if ib_addr_mode in ("dual-stack", "ipv6-only"):
            _report(
                errors,
                NETWORK_SPEC_IB_IPV6_REQUIRED_FOR_MODE_MSG.format(mode=ib_addr_mode),
                logger,
            )
        return
    if ipv6_subnet and not ipv6_netmask:
        _report(errors, NETWORK_SPEC_IB_IPV6_NETMASK_REQUIRED_MSG, logger)
        return
    if ipv6_netmask and not ipv6_subnet:
        _report(errors, NETWORK_SPEC_IB_IPV6_SUBNET_REQUIRED_MSG, logger)
        return
    try:
        network = ipaddress.ip_network(f"{ipv6_subnet}/{ipv6_netmask}", strict=False)
        if not isinstance(network, ipaddress.IPv6Network):
            raise ValueError("not IPv6")
    except (TypeError, ValueError):
        _report(errors, NETWORK_SPEC_IB_IPV6_SUBNET_INVALID_MSG, logger)


def _validate_admin_ipv6_config(admin_config, errors, logger=None):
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

    ipv6_fields_present = ipv6_subnet or ipv6_netmask or oim_ipv6
    is_dual_stack = admin_addr_mode == "dual-stack"

    if not is_dual_stack and ipv6_fields_present:
        for field, value in (
            ("ipv6_subnet", ipv6_subnet),
            ("ipv6_netmask_bits", ipv6_netmask),
            ("primary_oim_admin_ipv6", oim_ipv6),
        ):
            if value:
                _report(
                    errors,
                    NETWORK_SPEC_IPV6_FIELDS_IN_IPV4_ONLY_MSG.format(
                        field=field,
                    ),
                    logger,
                )
        return

    if not is_dual_stack:
        return

    for field, value in (
        ("ipv6_subnet", ipv6_subnet),
        ("ipv6_netmask_bits", ipv6_netmask),
        ("primary_oim_admin_ipv6", oim_ipv6),
    ):
        if not value:
            _report(
                errors,
                NETWORK_SPEC_IPV6_FIELD_REQUIRED_DUAL_STACK_MSG.format(
                    field=field,
                ),
                logger,
            )

    if ipv6_subnet and ipv6_netmask and oim_ipv6:
        try:
            prefix = ipaddress.IPv6Network(
                f"{ipv6_subnet}/{ipv6_netmask}", strict=False
            )
            addr = ipaddress.IPv6Address(oim_ipv6)
            if addr not in prefix:
                _report(
                    errors,
                    NETWORK_SPEC_OIM_IPV6_OUTSIDE_PREFIX_MSG.format(
                        oim_ipv6=oim_ipv6, prefix=str(prefix),
                    ),
                    logger,
                )
        except (ValueError, TypeError):
            pass


def validate(config_data, errors, logger=None, warnings=None):
    """
    Run all L2 validators for network_spec.yml.

    Args:
        config_data (dict): Parsed network_spec.yml content.
        errors (list): Mutable list to append error messages to.
        logger: Optional logger instance.
        warnings (list): Optional mutable list to append deprecation
            warnings to.
    """
    if warnings is None:
        warnings = []
    if not isinstance(config_data, dict):
        return

    networks = config_data.get("Networks")
    if not isinstance(networks, list):
        return

    for entry in networks:
        if not isinstance(entry, dict):
            continue
        admin_config = entry.get("admin_network")
        if isinstance(admin_config, dict):
            _resolve_admin_aliases(admin_config, errors, warnings, logger)
            if _validate_admin_addr_mode(admin_config, errors, logger):
                _validate_admin_ipv6_config(admin_config, errors, logger)
        ib_config = entry.get("ib_network")
        if isinstance(ib_config, dict):
            if _validate_ib_addr_mode(ib_config, errors, logger):
                _validate_ib_ipv6_config(ib_config, errors, logger)
    if logger:
        for w in warnings:
            logger.warning(w)


# Mechanisms that reach a console returning a single BMC address family; they
# support only the ipv4-only admin mode (the idrac mechanism supports both).
_IPV4_ONLY_MECHANISMS = {"ome": "OME", "omrs": "OMRS"}


def _find_network(config_data, key):
    """Return the first dict stored under *key* in Networks, or {}."""
    for entry in (config_data or {}).get("Networks") or []:
        if isinstance(entry, dict) and isinstance(entry.get(key), dict):
            return entry[key]
    return {}


def validate_mechanism_modes(config_data, mechanism, errors, logger=None,
                             warnings=None):
    """Cross-file rules between discovery_mechanism and the addressing modes.

    - ``ome`` / ``omrs``: admin_addr_mode 'dual-stack' is an error.
    - Any mechanism: when admin_addr_mode is not 'dual-stack', an
      ib_addr_mode of 'dual-stack' or 'ipv6-only' is a warning (IB_IPV6 is
      derived from BMC_IPV6, so it stays empty).
    """
    if warnings is None:
        warnings = []
    if not isinstance(config_data, dict):
        return
    admin_mode = str(
        _find_network(config_data, "admin_network").get("admin_addr_mode", "")
        or "ipv4-only"
    ).strip()
    ib_mode = str(
        _find_network(config_data, "ib_network").get("ib_addr_mode", "")
        or "ipv4-only"
    ).strip()

    if admin_mode == "dual-stack" and mechanism in _IPV4_ONLY_MECHANISMS:
        _report(
            errors,
            NETWORK_SPEC_DUAL_STACK_UNSUPPORTED_MECHANISM_MSG.format(
                mechanism=mechanism, label=_IPV4_ONLY_MECHANISMS[mechanism],
            ),
            logger,
        )
    if admin_mode != "dual-stack" and ib_mode in ("dual-stack", "ipv6-only"):
        msg = NETWORK_SPEC_IB_MODE_NEEDS_DUAL_STACK_MSG.format(ib_mode=ib_mode)
        warnings.append(msg)
        if logger:
            logger.warning(msg)
