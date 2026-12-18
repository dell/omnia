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
import os

from ..messages.discovery_messages import (
    CA_CERT_NOT_ABSOLUTE_MSG,
    CA_CERT_NOT_FOUND_MSG,
    CA_CERT_NOT_PEM_MSG,
    CA_CERT_REQUIRED_MSG,
    CONSOLE_IP_INVALID_MSG,
    CONSOLE_IP_LOOPBACK_MSG,
    CONSOLE_IP_REQUIRED_MSG,
    DISCOVERY_MECHANISM_INVALID_MSG,
)

# Mechanism used when discovery_mechanism is absent from discovery_config.yml.
DEFAULT_DISCOVERY_MECHANISM = "ome"

# Supported discovery mechanisms. "ome" is Dell OpenManage Enterprise and "omrs"
# is Dell OpenManage Rack Scale: consoles reached at a console IP. "magellan"
# discovers iDRACs directly over Redfish and has no console IP (ip_key None).
# ``label`` is only used in operator-facing messages.
DISCOVERY_MECHANISMS = {
    "ome": {"ip_key": "ome_ip", "label": "OME"},
    "omrs": {"ip_key": "omrs_ip", "label": "OMRS"},
    "magellan": {"ip_key": None, "label": "Magellan"},
}


def _report(errors, msg, logger=None):
    """Append an error message and mirror it to the logger when present."""
    errors.append(msg)
    if logger:
        logger.error(msg)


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


def _validate_console_ip(config_data, mechanism, errors, logger=None):
    """
    Validate the console IP of the selected discovery mechanism.

    Rules:
    - Mechanisms with no console IP (e.g. magellan, direct iDRAC Redfish) are
      skipped — there is no console address to validate.
    - Otherwise the IP key of the selected mechanism (ome_ip / omrs_ip) is required.
    - It must be a valid, non-loopback IPv4 address.
    - The IP of the other mechanism is not required and is not checked here;
      the L1 schema still rejects a malformed value.
    """
    profile = DISCOVERY_MECHANISMS[mechanism]
    key, label = profile["ip_key"], profile["label"]
    if key is None:
        # No console IP for this mechanism (magellan: direct iDRAC Redfish).
        return
    value = config_data.get(key, "")
    if not isinstance(value, str) or not value:
        _report(
            errors,
            CONSOLE_IP_REQUIRED_MSG.format(key=key, mechanism=mechanism),
            logger,
        )
        return

    try:
        addr = ipaddress.ip_address(value)
    except ValueError:
        _report(errors, CONSOLE_IP_INVALID_MSG.format(key=key, value=value), logger)
        return

    if addr.version != 4:
        _report(errors, CONSOLE_IP_INVALID_MSG.format(key=key, value=value), logger)
    elif addr.is_loopback:
        _report(
            errors,
            CONSOLE_IP_LOOPBACK_MSG.format(key=key, value=value, label=label),
            logger,
        )


def _validate_ca_cert_path(config_data, mechanism, errors, logger=None):
    """
    Validate ome_ca_cert_path, the CA used to verify the console HTTPS certificate.

    Rules:
    - Only applies to the "ome" mechanism; skipped for omrs and magellan.
    - Required for "ome".
    - Must be an absolute path to an existing, readable file on the OIM that
      contains a PEM certificate.
    """
    profile = DISCOVERY_MECHANISMS[mechanism]
    if mechanism != "ome":
        return
    value = config_data.get("ome_ca_cert_path", "")
    if not isinstance(value, str) or not value.strip():
        _report(
            errors,
            CA_CERT_REQUIRED_MSG.format(mechanism=mechanism, label=profile["label"]),
            logger,
        )
        return
    value = value.strip()
    if not os.path.isabs(value):
        _report(errors, CA_CERT_NOT_ABSOLUTE_MSG.format(value=value), logger)
        return
    if not (os.path.isfile(value) and os.access(value, os.R_OK)):
        _report(errors, CA_CERT_NOT_FOUND_MSG.format(value=value), logger)
        return
    try:
        with open(value, "r", encoding="utf-8") as handle:
            has_cert = "-----BEGIN CERTIFICATE-----" in handle.read()
    except (OSError, UnicodeDecodeError):
        has_cert = False
    if not has_cert:
        _report(errors, CA_CERT_NOT_PEM_MSG.format(value=value), logger)


def validate(config_data, errors, logger=None):
    """
    Run all L2 validators for discovery_config.yml.

    Args:
        config_data (dict): Parsed discovery_config.yml content.
        errors (list): Mutable list to append error messages to.
        logger: Optional logger instance.
    """
    mechanism = _validate_discovery_mechanism(config_data, errors, logger)
    if mechanism:
        _validate_console_ip(config_data, mechanism, errors, logger)
        _validate_ca_cert_path(config_data, mechanism, errors, logger)
