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
L2 (semantic) validator for discovery_config.yml.

The ``validate()`` entry point runs all cross-field and semantic checks.
"""

import ipaddress
import re

from ..messages.discovery_messages import (
    CONSOLE_HOST_UNUSABLE_MSG,
    CONSOLE_IP_INVALID_MSG,
    CONSOLE_IP_REQUIRED_MSG,
    DEPRECATED_ALIAS_CONFLICT_MSG,
    DEPRECATED_ALIAS_WARNING_MSG,
    DISCOVERY_MECHANISM_INVALID_MSG,
)

# Mechanism used when discovery_mechanism is absent from discovery_config.yml.
DEFAULT_DISCOVERY_MECHANISM = "ome"

# Supported discovery mechanisms. "ome" is Dell OpenManage Enterprise and "omrs"
# is Dell OpenManage Rack Scale: consoles reached at a console IP. "magellan"
# discovers iDRACs directly over Redfish and has no console IP (ip_key None).
# ``host_key`` is the new canonical field name (FR-5.1); ``alias_key`` is the
# deprecated name accepted for one release. ``label`` is operator-facing.
DISCOVERY_MECHANISMS = {
    "ome": {"host_key": "ome_host", "alias_key": "ome_ip", "label": "OME"},
    "omrs": {"host_key": "omrs_host", "alias_key": "omrs_ip", "label": "OMRS"},
    "magellan": {"host_key": None, "alias_key": None, "label": "Magellan"},
}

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


def _report(errors, msg, logger=None):
    """Append an error message and mirror it to the logger when present."""
    errors.append(msg)
    if logger:
        logger.error(msg)


def _is_valid_hostname(value):
    """Return True if *value* is a syntactically valid RFC 1123 hostname."""
    return bool(_HOSTNAME_RE.match(value))


def _validate_discovery_mechanism(config_data, errors, logger=None):
    """
    Validate discovery_mechanism and return the effective mechanism.

    Rules:
    - discovery_mechanism is optional and defaults to "ome".
    - When present it must be one of the supported mechanisms.

    Returns:
        str or None: The effective mechanism, or None when the value is invalid.
    """
    mechanism = config_data.get("discovery_mechanism", DEFAULT_DISCOVERY_MECHANISM)
    if not isinstance(mechanism, str) or mechanism not in DISCOVERY_MECHANISMS:
        _report(
            errors,
            DISCOVERY_MECHANISM_INVALID_MSG.format(
                mechanism, ", ".join(DISCOVERY_MECHANISMS)
            ),
            logger,
        )
        return None
    return mechanism


def _resolve_console_alias(config_data, mechanism, errors, warnings,
                           logger=None):
    """Resolve deprecated console address aliases (FR-5.1).

    For the selected mechanism, check whether the old name (alias_key) or
    the new name (host_key) is set.  Rules:

    - Only new name set → use it, no warning.
    - Only old name set → use it with a deprecation warning.
    - Both set, same value → use new, deprecation warning.
    - Both set, different values → validation error.
    - Neither set → return None (caller reports "required").

    Returns the resolved key name and value, or (None, None) when neither
    is present (or on conflict error).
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
            _report(
                errors,
                DEPRECATED_ALIAS_CONFLICT_MSG.format(
                    old_name=alias_key, new_name=host_key,
                    old_value=old_val, new_value=new_val,
                ),
                logger,
            )
            return None, None
        # Same value — use new, warn about old.
        warnings.append(
            DEPRECATED_ALIAS_WARNING_MSG.format(
                old_name=alias_key, new_name=host_key,
            )
        )
        return host_key, new_val

    if new_set:
        return host_key, new_val

    if old_set:
        warnings.append(
            DEPRECATED_ALIAS_WARNING_MSG.format(
                old_name=alias_key, new_name=host_key,
            )
        )
        return alias_key, old_val

    return None, None


def _validate_console_address(config_data, mechanism, errors, warnings,
                              logger=None):
    """
    Validate the console address of the selected discovery mechanism.

    Rules:
    - Mechanisms with no console address (e.g. magellan) are skipped.
    - Otherwise the new name or the deprecated alias is required.
    - Accepted forms: RFC 1123 hostname, IPv4 address, or global/ULA IPv6.
    - Rejected: link-local, loopback, reserved, multicast, unspecified.
    - The address of the inactive mechanism is not checked here.
    """
    profile = DISCOVERY_MECHANISMS[mechanism]
    if profile["host_key"] is None:
        return

    key, value = _resolve_console_alias(
        config_data, mechanism, errors, warnings, logger,
    )
    if key is None and value is None:
        # Neither set (or conflict already reported).
        if not errors:
            host_key = profile["host_key"]
            _report(
                errors,
                CONSOLE_IP_REQUIRED_MSG.format(
                    key=host_key, mechanism=mechanism,
                ),
                logger,
            )
        return

    try:
        addr = ipaddress.ip_address(value)
    except ValueError:
        if _is_valid_hostname(value):
            return
        _report(
            errors,
            CONSOLE_IP_INVALID_MSG.format(key=key, value=value),
            logger,
        )
        return

    label = profile["label"]
    for attribute, description in _UNUSABLE_ADDRESS_CLASSES:
        if getattr(addr, attribute):
            _report(
                errors,
                CONSOLE_HOST_UNUSABLE_MSG.format(
                    key=key, value=value, description=description, label=label,
                ),
                logger,
            )
            return


def validate(config_data, errors, logger=None, warnings=None):
    """
    Run all L2 validators for discovery_config.yml.

    Args:
        config_data (dict): Parsed discovery_config.yml content.
        errors (list): Mutable list to append error messages to.
        logger: Optional logger instance.
        warnings (list): Optional mutable list to append deprecation
            warnings to.  When *None* a local list is created (warnings
            are still logged).
    """
    if warnings is None:
        warnings = []
    mechanism = _validate_discovery_mechanism(config_data, errors, logger)
    if mechanism:
        _validate_console_address(
            config_data, mechanism, errors, warnings, logger,
        )
    # Log any deprecation warnings that were collected.
    if logger:
        for w in warnings:
            logger.warning(w)
