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
Validation error/warning message constants for the discovery domain.

All message strings are defined here as UPPER_SNAKE_CASE constants to
keep validator logic free of inline strings.
"""

# ── discovery_config.yml messages ────────────────────────────────────────────

DISCOVERY_MECHANISM_INVALID_MSG = (
    "discovery_config: discovery_mechanism '{}' is not supported. "
    "Allowed values: {}."
)
DISCOVERY_MECHANISM_ALIAS_WARNING_MSG = (
    "discovery_config: discovery_mechanism '{old_name}' is deprecated; "
    "use '{new_name}' instead. '{old_name}' is accepted for one release."
)
CONSOLE_IP_REQUIRED_MSG = (
    "discovery_config: {key} is required when discovery_mechanism is "
    "'{mechanism}'."
)
CONSOLE_IP_INVALID_MSG = (
    "discovery_config: {key} '{value}' is not a valid hostname, "
    "IPv4 or IPv6 address."
)
CONSOLE_HOST_UNUSABLE_MSG = (
    "discovery_config: {key} '{value}' is {description} address. "
    "Provide the actual {label} appliance address."
)

# ── network_spec.yml messages ────────────────────────────────────────────

NETWORK_SPEC_IPV6_FIELDS_IN_IPV4_ONLY_MSG = (
    "network_spec: '{field}' is set but admin_addr_mode is 'ipv4-only'; "
    "IPv6 fields require admin_addr_mode 'dual-stack'."
)
NETWORK_SPEC_IPV6_FIELD_REQUIRED_DUAL_STACK_MSG = (
    "network_spec: '{field}' is required when admin_addr_mode is "
    "'dual-stack'."
)
NETWORK_SPEC_OIM_IPV6_OUTSIDE_PREFIX_MSG = (
    "network_spec: primary_oim_admin_ipv6 '{oim_ipv6}' is not within "
    "the admin IPv6 prefix {prefix}."
)

NETWORK_SPEC_ADMIN_ADDR_MODE_INVALID_MSG = (
    "network_spec: admin_network.admin_addr_mode '{value}' is not valid. "
    "Allowed values: ipv4-only, dual-stack."
)
NETWORK_SPEC_ADMIN_ADDR_MODE_IPV6_ONLY_MSG = (
    "network_spec: admin_network.admin_addr_mode 'ipv6-only' is not supported "
    "for the admin network. Use 'ipv4-only' or 'dual-stack'."
)
NETWORK_SPEC_IB_ADDR_MODE_INVALID_MSG = (
    "network_spec: ib_network.ib_addr_mode '{value}' is not valid. "
    "Allowed values: ipv4-only, dual-stack, ipv6-only."
)
NETWORK_SPEC_IB_IPV6_REQUIRED_FOR_MODE_MSG = (
    "network_spec: ib_network.ipv6_subnet and ipv6_netmask_bits are "
    "required when ib_addr_mode is '{mode}'."
)
NETWORK_SPEC_IB_IPV6_NETMASK_REQUIRED_MSG = (
    "network_spec: ib_network.ipv6_netmask_bits is required when "
    "ipv6_subnet is set."
)
NETWORK_SPEC_IB_IPV6_SUBNET_REQUIRED_MSG = (
    "network_spec: ib_network.ipv6_subnet is required when "
    "ipv6_netmask_bits is set."
)
NETWORK_SPEC_IB_IPV6_SUBNET_INVALID_MSG = (
    "network_spec: ib_network.ipv6_subnet is not a valid IPv6 network "
    "address."
)
NETWORK_SPEC_DUAL_STACK_UNSUPPORTED_MECHANISM_MSG = (
    "network_spec: admin_addr_mode 'dual-stack' is not supported when "
    "discovery_mechanism is '{mechanism}'. {label} supports only "
    "admin_addr_mode 'ipv4-only'; use discovery_mechanism 'idrac' for "
    "dual-stack discovery."
)
NETWORK_SPEC_IB_MODE_NEEDS_DUAL_STACK_MSG = (
    "network_spec: ib_addr_mode '{ib_mode}' requires admin_addr_mode "
    "'dual-stack' because IB_IPV6 is derived from BMC_IPV6; admin_addr_mode "
    "is 'ipv4-only', so IB_IPV6 will be empty and IB addresses are derived "
    "as 'ipv4-only'."
)

# ── Deprecated alias messages (FR-5.1) ───────────────────────────────────────

DEPRECATED_ALIAS_WARNING_MSG = (
    "discovery_config: '{old_name}' is deprecated; use '{new_name}' instead."
)
DEPRECATED_ALIAS_CONFLICT_MSG = (
    "discovery_config: '{old_name}' and '{new_name}' are both set with "
    "different values ('{old_value}' vs '{new_value}'). "
    "Remove '{old_name}' and keep '{new_name}' only."
)
NETWORK_SPEC_DEPRECATED_ALIAS_WARNING_MSG = (
    "network_spec: '{old_name}' is deprecated; use '{new_name}' instead."
)
NETWORK_SPEC_DEPRECATED_ALIAS_CONFLICT_MSG = (
    "network_spec: '{old_name}' and '{new_name}' are both set with "
    "different values ('{old_value}' vs '{new_value}'). "
    "Remove '{old_name}' and keep '{new_name}' only."
)

# ── Engine messages ──────────────────────────────────────────────────────────

VALIDATOR_EXCEPTION_MSG = "{}: Validator {} raised: {}"
