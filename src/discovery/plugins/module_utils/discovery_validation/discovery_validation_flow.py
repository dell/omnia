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
import os

try:
    from .messages.discovery_messages import (
        CA_CERT_NOT_ABSOLUTE_MSG,
        CA_CERT_NOT_FOUND_MSG,
        CA_CERT_NOT_PEM_MSG,
        CA_CERT_REQUIRED_MSG,
    )
except ImportError:
    # Fallback when this file is loaded directly outside its package (unit tests).
    import importlib.util as _ilu
    import pathlib as _pl
    _msg_path = _pl.Path(__file__).resolve().parent / "messages" / "discovery_messages.py"
    _msg_spec = _ilu.spec_from_file_location("discovery_messages", str(_msg_path))
    _msg_mod = _ilu.module_from_spec(_msg_spec)
    _msg_spec.loader.exec_module(_msg_mod)
    CA_CERT_NOT_ABSOLUTE_MSG = _msg_mod.CA_CERT_NOT_ABSOLUTE_MSG
    CA_CERT_NOT_FOUND_MSG = _msg_mod.CA_CERT_NOT_FOUND_MSG
    CA_CERT_NOT_PEM_MSG = _msg_mod.CA_CERT_NOT_PEM_MSG
    CA_CERT_REQUIRED_MSG = _msg_mod.CA_CERT_REQUIRED_MSG

# Mechanism used when discovery_mechanism is absent from discovery_config.yml.
DEFAULT_DISCOVERY_MECHANISM = "ome"

# Supported discovery mechanisms. "ome" is Dell OpenManage Enterprise and "omrs"
# is Dell OpenManage Rack Scale: both are consoles reached at a console IP, so
# each maps to the discovery_config.yml key holding that IP. "magellan" discovers
# iDRACs directly over Redfish and has no console IP, so its ``ip_key`` is None.
# ``label`` is only used in operator-facing messages.
DISCOVERY_MECHANISMS = {
    "ome": {"ip_key": "ome_ip", "label": "OME"},
    "omrs": {"ip_key": "omrs_ip", "label": "OMRS"},
    "magellan": {"ip_key": None, "label": "Magellan"},
}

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


def validate_discovery_mechanism(config_data, errors, logger=None):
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
            f"discovery_config: discovery_mechanism '{mechanism}' is not supported. "
            f"Allowed values: {', '.join(DISCOVERY_MECHANISMS)}.",
            logger,
        )
        return None
    return mechanism


def validate_console_ip_reachability(config_data, mechanism, errors, logger=None):
    """
    Validate the console IP of the selected discovery mechanism.

    Rules:
    - Mechanisms with no console IP (e.g. magellan, which reaches iDRACs directly
      over Redfish) are skipped — there is no console address to validate.
    - Otherwise the IP key of the selected mechanism (ome_ip / omrs_ip) is required.
    - It must be a valid IPv4 address.
    - Must not be loopback, link-local, reserved, multicast, or unspecified.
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
            f"discovery_config: {key} is required when discovery_mechanism is "
            f"'{mechanism}'.",
            logger,
        )
        return

    invalid_msg = f"discovery_config: {key} '{value}' is not a valid IPv4 address."
    try:
        addr = ipaddress.ip_address(value)
    except ValueError:
        _report(errors, invalid_msg, logger)
        return

    if addr.version != 4:
        _report(errors, invalid_msg, logger)
        return

    for attribute, description in _UNUSABLE_ADDRESS_CLASSES:
        if getattr(addr, attribute):
            _report(
                errors,
                f"discovery_config: {key} '{value}' is {description} address. "
                f"Provide the actual {label} appliance IP.",
                logger,
            )
            return


def validate_ca_cert_path(config_data, mechanism, errors, logger=None):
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


def validate_discovery_config(config_data, logger=None):
    """
    Run all L2 validation rules on discovery_config.yml data.

    Args:
        config_data (dict): Parsed configuration data.
        logger: Optional logger instance.

    Returns:
        list: List of error message strings (empty if valid).
    """
    errors = []
    mechanism = validate_discovery_mechanism(config_data, errors, logger)
    if mechanism:
        validate_console_ip_reachability(config_data, mechanism, errors, logger)
        validate_ca_cert_path(config_data, mechanism, errors, logger)
    return errors
