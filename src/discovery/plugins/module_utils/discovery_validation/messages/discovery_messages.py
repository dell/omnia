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
DISCOVERY_MECHANISM_REMOVED_MSG = (
    "discovery_config: discovery_mechanism 'magellan' is no longer supported; "
    "use 'idrac' instead."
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

# ── Deprecated alias messages (FR-5.1) ───────────────────────────────────────

DEPRECATED_ALIAS_WARNING_MSG = (
    "discovery_config: '{old_name}' is deprecated; use '{new_name}' instead."
)
DEPRECATED_ALIAS_CONFLICT_MSG = (
    "discovery_config: '{old_name}' and '{new_name}' are both set with "
    "different values ('{old_value}' vs '{new_value}'). "
    "Remove '{old_name}' and keep '{new_name}' only."
)

# ── Engine messages ──────────────────────────────────────────────────────────

VALIDATOR_EXCEPTION_MSG = "{}: Validator {} raised: {}"
