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


def validate_ome_ip_reachability(config_data, errors, logger=None):
    """
    Validate OME IP address logic.

    Rules:
    - Only validated when discovery_mechanism is 'ome' (or unset for backward compat).
    - ome_ip must be a valid IPv4 address.
    - Must not be loopback, link-local, reserved, multicast, or unspecified.
    """
    mechanism = config_data.get("discovery_mechanism", "ome")
    if mechanism != "ome":
        return

    ome_ip = config_data.get("ome_ip", "")
    if not isinstance(ome_ip, str) or not ome_ip:
        msg = "discovery_config: ome_ip is required."
        errors.append(msg)
        if logger:
            logger.error(msg)
        return

    try:
        addr = ipaddress.ip_address(ome_ip)
        if addr.version != 4:
            msg = f"discovery_config: ome_ip '{ome_ip}' is not a valid IPv4 address."
            errors.append(msg)
            if logger:
                logger.error(msg)
        elif addr.is_loopback:
            msg = (f"discovery_config: ome_ip '{ome_ip}' is a loopback address. "
                   "Provide the actual OME appliance IP.")
            errors.append(msg)
            if logger:
                logger.error(msg)
        elif addr.is_link_local:
            msg = (f"discovery_config: ome_ip '{ome_ip}' is a link-local address. "
                   "Provide the actual OME appliance IP.")
            errors.append(msg)
            if logger:
                logger.error(msg)
        elif addr.is_reserved:
            msg = (f"discovery_config: ome_ip '{ome_ip}' is a reserved address. "
                   "Provide the actual OME appliance IP.")
            errors.append(msg)
            if logger:
                logger.error(msg)
        elif addr.is_multicast:
            msg = (f"discovery_config: ome_ip '{ome_ip}' is a multicast address. "
                   "Provide the actual OME appliance IP.")
            errors.append(msg)
            if logger:
                logger.error(msg)
        elif addr.is_unspecified:
            msg = (f"discovery_config: ome_ip '{ome_ip}' is an unspecified address. "
                   "Provide the actual OME appliance IP.")
            errors.append(msg)
            if logger:
                logger.error(msg)
    except ValueError:
        msg = f"discovery_config: ome_ip '{ome_ip}' is not a valid IPv4 address."
        errors.append(msg)
        if logger:
            logger.error(msg)


def validate_discovery_mechanism(config_data, errors, logger=None):
    """Validate discovery_mechanism is present and has a supported value."""
    mechanism = config_data.get("discovery_mechanism", "")
    if not mechanism:
        msg = "discovery_config: discovery_mechanism is required. Use 'ome' or 'magellan'."
        errors.append(msg)
        if logger:
            logger.error(msg)
    elif mechanism not in ("ome", "magellan"):
        msg = (f"discovery_config: discovery_mechanism '{mechanism}' is not supported. "
               "Use 'ome' or 'magellan'.")
        errors.append(msg)
        if logger:
            logger.error(msg)


def validate_discovery_config(config_data, logger=None):
    """
    Run all L2 validation rules on discovery_config.yml data.

    Args:
        config_data (dict): Parsed discovery_config.yml content.
        logger: Optional logger instance.

    Returns:
        list: List of error message strings (empty if valid).
    """
    errors = []
    validate_discovery_mechanism(config_data, errors, logger)
    validate_ome_ip_reachability(config_data, errors, logger)
    return errors
