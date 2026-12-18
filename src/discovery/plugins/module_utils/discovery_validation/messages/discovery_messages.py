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
CONSOLE_IP_REQUIRED_MSG = (
    "discovery_config: {key} is required when discovery_mechanism is "
    "'{mechanism}'."
)
CONSOLE_IP_LOOPBACK_MSG = (
    "discovery_config: {key} '{value}' is a loopback address. "
    "Provide the actual {label} appliance IP."
)
CONSOLE_IP_INVALID_MSG = (
    "discovery_config: {key} '{value}' is not a valid IPv4 address."
)

CA_CERT_REQUIRED_MSG = (
    "discovery_config: ome_ca_cert_path is required when discovery_mechanism is "
    "'{mechanism}'. Provide the absolute path of the CA certificate that issued "
    "the {label} HTTPS certificate, or of the {label} server certificate to pin."
)
CA_CERT_NOT_ABSOLUTE_MSG = (
    "discovery_config: ome_ca_cert_path '{value}' must be an absolute path."
)
CA_CERT_NOT_FOUND_MSG = (
    "discovery_config: ome_ca_cert_path '{value}' does not exist or is not a "
    "readable file on the OIM."
)
CA_CERT_NOT_PEM_MSG = (
    "discovery_config: ome_ca_cert_path '{value}' is not a PEM certificate "
    "(no BEGIN CERTIFICATE block found)."
)

# ── Engine messages ──────────────────────────────────────────────────────────

VALIDATOR_EXCEPTION_MSG = "{}: Validator {} raised: {}"
