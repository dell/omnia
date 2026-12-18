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
Discovery domain validation flow — L2 (logic) validation rules.

These are cross-field and semantic validations that go beyond JSON schema (L1).
They verify business-logic constraints specific to the discovery domain.
"""

import ipaddress
import re

# Mechanism used when discovery_mechanism is absent from discovery_config.yml.
DEFAULT_DISCOVERY_MECHANISM = "ome"

# Supported discovery mechanisms. "ome" is Dell OpenManage Enterprise and "omrs"
# is Dell OpenManage Rack Scale: both are consoles reached at a console address,
# so each maps to the discovery_config.yml key holding that address. "idrac"
# (formerly "magellan") discovers iDRACs directly over Redfish and has no console address.
# ``host_key`` is the new canonical field name (FR-5.1); ``alias_key`` is the
# deprecated name accepted for one release. ``label`` is operator-facing.
DISCOVERY_MECHANISMS = {
    "ome": {"host_key": "ome_host", "alias_key": "ome_ip", "label": "OME"},
    "omrs": {"host_key": "omrs_host", "alias_key": "omrs_ip", "label": "OMRS"},
    "idrac": {"host_key": None, "alias_key": None, "label": "iDRAC"},
}

# Deprecated mechanism names accepted for one release, mapped to the canonical
# name (the former "magellan" mode is now "idrac").
DISCOVERY_MECHANISM_ALIASES = {"magellan": "idrac"}

# RFC 1123 hostname: labels of 1-63 chars (alnum + hyphen, no leading/trailing
# hyphen), dot-separated, total <= 253 chars.
_HOSTNAME_RE = re.compile(
    r'^(?!.{254,})'
    r'(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*'
    r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$'
)

# Address classes that can never be a reachable console, checked in order.
_UNUSABLE_ADDRESS_CLASSES = (
    ("is_loopback", "a loopback"),
    ("is_link_local", "a link-local"),
    ("is_reserved", "a reserved"),
    ("is_multicast", "a multicast"),
    ("is_unspecified", "an unspecified"),
)

# Only global unicast (2000::/3) and unique-local (fc00::/7) IPv6 addresses
# are accepted; every other class (site-local, IPv4-mapped, ...) is rejected.
_ALLOWED_IPV6_NETWORKS = (
    ipaddress.IPv6Network("2000::/3"),
    ipaddress.IPv6Network("fc00::/7"),
)
_NUMERIC_DOTTED_RE = re.compile(r"^[0-9.]+$")


def _report(errors, msg, logger=None):
    """Append an error message and mirror it to the logger when present."""
    errors.append(msg)
    if logger:
        logger.error(msg)


def _is_valid_hostname(value):
    """Return True if *value* is a syntactically valid RFC 1123 hostname."""
    return bool(_HOSTNAME_RE.match(value))


def validate_discovery_mechanism(config_data, errors, logger=None, warnings=None):
    """
    Validate discovery_mechanism and return the effective mechanism.

    Rules:
    - discovery_mechanism is optional and defaults to "ome".
    - When present it must be one of the supported mechanisms.
    - The deprecated name "magellan" is accepted as "idrac" with a warning.

    Returns:
        str or None: The canonical mechanism, or None when the value is invalid.
    """
    mechanism = config_data.get("discovery_mechanism", DEFAULT_DISCOVERY_MECHANISM)
    if isinstance(mechanism, str) and mechanism in DISCOVERY_MECHANISM_ALIASES:
        canonical = DISCOVERY_MECHANISM_ALIASES[mechanism]
        if warnings is not None:
            warnings.append(
                f"discovery_config: discovery_mechanism '{mechanism}' is "
                f"deprecated; use '{canonical}' instead. '{mechanism}' is "
                f"accepted for one release."
            )
        mechanism = canonical
    if not isinstance(mechanism, str) or mechanism not in DISCOVERY_MECHANISMS:
        _report(
            errors,
            f"discovery_config: discovery_mechanism '{mechanism}' is not supported. "
            f"Allowed values: {', '.join(DISCOVERY_MECHANISMS)}.",
            logger,
        )
        return None
    return mechanism


def _resolve_console_alias(config_data, mechanism, warnings, logger=None):
    """Resolve deprecated console address aliases (FR-5.1).

    Returns (key, value) where *key* is the config key name that holds the
    console address and *value* is its string value, or (None, None) when
    neither the new name nor the alias is set.
    """
    profile = DISCOVERY_MECHANISMS[mechanism]
    host_key = profile["host_key"]
    alias_key = profile["alias_key"]
    if host_key is None:
        return None, None

    new_val = config_data.get(host_key, "")
    old_val = config_data.get(alias_key, "")
    new_set = isinstance(new_val, str) and bool(new_val)
    old_set = isinstance(old_val, str) and bool(old_val)

    if new_set and old_set:
        if new_val != old_val:
            return None, None  # caller will report conflict
        warnings.append(
            f"discovery_config: '{alias_key}' is deprecated; "
            f"use '{host_key}' instead."
        )
        return host_key, new_val
    if new_set:
        return host_key, new_val
    if old_set:
        warnings.append(
            f"discovery_config: '{alias_key}' is deprecated; "
            f"use '{host_key}' instead."
        )
        return alias_key, old_val
    return None, None


def validate_console_ip_reachability(config_data, mechanism, errors,
                                     logger=None, warnings=None):
    """
    Validate the console address of the selected discovery mechanism.

    Rules:
    - Mechanisms with no console address (e.g. idrac) are skipped.
    - Otherwise the new name or the deprecated alias is required.
    - Accepted forms: RFC 1123 hostname, IPv4 address, or global/ULA IPv6.
    - Rejected: link-local, loopback, reserved, multicast, unspecified.
    - The address of the inactive mechanism is not checked here.
    """
    if warnings is None:
        warnings = []
    profile = DISCOVERY_MECHANISMS[mechanism]
    if profile["host_key"] is None:
        return

    key, value = _resolve_console_alias(
        config_data, mechanism, warnings, logger,
    )
    if key is None and value is None:
        # Both set with different values — conflict.
        host_key = profile["host_key"]
        alias_key = profile["alias_key"]
        new_val = config_data.get(host_key, "")
        old_val = config_data.get(alias_key, "")
        new_set = isinstance(new_val, str) and bool(new_val)
        old_set = isinstance(old_val, str) and bool(old_val)
        if new_set and old_set and new_val != old_val:
            _report(
                errors,
                f"discovery_config: '{alias_key}' and '{host_key}' are both "
                f"set with different values ('{old_val}' vs '{new_val}'). "
                f"Remove '{alias_key}' and keep '{host_key}' only.",
                logger,
            )
        else:
            _report(
                errors,
                f"discovery_config: {host_key} is required when "
                f"discovery_mechanism is '{mechanism}'.",
                logger,
            )
        return

    invalid_msg = (
        f"discovery_config: {key} '{value}' is not a valid hostname, "
        f"IPv4 or IPv6 address."
    )
    if "%" in value:
        # A zone index (fd00::1%eth0) is host-local and never a console address.
        _report(errors, invalid_msg, logger)
        return
    try:
        addr = ipaddress.ip_address(value)
    except ValueError:
        # All-numeric dotted values (999.1.1.1, 10.0.0) are malformed IPv4
        # literals, not hostnames (RFC 1123: the last label is not all digits).
        if not _NUMERIC_DOTTED_RE.match(value) and _is_valid_hostname(value):
            return
        _report(errors, invalid_msg, logger)
        return

    label = profile["label"]
    for attribute, description in _UNUSABLE_ADDRESS_CLASSES:
        if getattr(addr, attribute):
            _report(
                errors,
                f"discovery_config: {key} '{value}' is {description} address. "
                f"Provide the actual {label} appliance address.",
                logger,
            )
            return
    if addr.version == 6 and not any(addr in net for net in _ALLOWED_IPV6_NETWORKS):
        _report(
            errors,
            f"discovery_config: {key} '{value}' is an IPv6 (neither global "
            f"unicast 2000::/3 nor unique-local fc00::/7) address. "
            f"Provide the actual {label} appliance address.",
            logger,
        )


def validate_discovery_config(config_data, logger=None):
    """
    Run all L2 validation rules on discovery_config.yml data.

    Args:
        config_data (dict): Parsed configuration data.
        logger: Optional logger instance.

    Returns:
        tuple: (errors, warnings) — both lists of message strings.
    """
    errors = []
    warnings = []
    mechanism = validate_discovery_mechanism(config_data, errors, logger, warnings)
    if mechanism:
        validate_console_ip_reachability(
            config_data, mechanism, errors, logger, warnings,
        )
    if logger:
        for w in warnings:
            logger.warning(w)
    return errors, warnings
