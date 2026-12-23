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
Image build manager validation messages.

This module contains all user-facing validation messages for the
image_build_manager domain. Messages are grouped by config file
and validation concern.
"""

# =============================================================================
# S3 CONFIGURATION MESSAGES
# =============================================================================

S3_ENDPOINT_REQUIRED_POWERSCALE_MSG = (
    "image_build_config: s3_configurations.endpoint_url is required "
    "when provider is 'powerscale'."
)

S3_ENDPOINT_NOT_SET_MINIO_MSG = (
    "image_build_config: s3_configurations.endpoint_url should not be set "
    "when provider is 'minio' (auto-managed by deploy_minio role)."
)

def s3_boot_endpoint_invalid_msg(value):
    """Explain why a boot_endpoint_url that fails the schema pattern is rejected.

    The schema engine puts the file and field path in front of the text. An IPv6
    literal gets the reason the Story requires (the initrd network is IPv4-only); any
    other malformed value gets the accepted form.
    """
    text = str(value)
    if "[" in text or text.count(":") > 2:
        return (
            f"'{text}' is an IPv6 literal. The boot endpoint must be reachable over IPv4 "
            "(a hostname with an A record or an IPv4 address) because the initrd network "
            "is IPv4-only."
        )
    return (
        f"'{text}' is not valid. Use an http(s) URL whose host is a hostname or an IPv4 "
        "address that is reachable over IPv4, for example https://172.16.107.200:9021, "
        "or leave it empty."
    )


# =============================================================================
# AARCH64 CONFIGURATION MESSAGES
# =============================================================================

AARCH64_SSH_USER_REQUIRED_MSG = (
    "image_build_config: aarch64_ssh_user is required when "
    "aarch64_inventory_host is set."
)

AARCH64_ALIAS_DEPRECATED_WARN_MSG = (
    "aarch64_inventory_host_ip is deprecated and aarch64_inventory_host replaces it."
)

AARCH64_ALIAS_CONFLICT_MSG = (
    "image_build_config: 'aarch64_inventory_host_ip' and 'aarch64_inventory_host' "
    "are both set with different values. Remove 'aarch64_inventory_host_ip' "
    "(deprecated) and keep 'aarch64_inventory_host'."
)


def aarch64_invalid_host_msg(field, value, reason):
    """Returns message when aarch64 host is invalid."""
    return (
        f"image_build_config: {field} '{value}' is invalid: {reason}. "
        "Use a DNS hostname, an IPv4 address, or an IPv6 address "
        "(global unicast or unique-local)."
    )


def aarch64_reserved_ip_msg(ip_address):
    """Returns message when aarch64 IP is a reserved address."""
    return aarch64_invalid_host_msg(
        "aarch64_inventory_host",
        ip_address,
        "a reserved address (loopback or broadcast) is not accepted",
    )

# =============================================================================
# EXTERNAL OCI REGISTRY MESSAGES
# =============================================================================

EXTERNAL_OCI_HTTP_REQUIRES_NO_TLS_VERIFY_MSG = (
    "image_build_config: external_oci_registry.registry_protocol 'http' is "
    "accepted only with tls_verify set to false."
)

EXTERNAL_OCI_TLS_DISABLED_WARN_MSG = (
    "image_build_config: TLS verification is disabled for the external OCI "
    "registry. Use this only for a self-signed lab registry."
)


def external_oci_registry_host_invalid_msg(host):
    """Returns message when the registry host is not a valid host."""
    return (
        f"image_build_config: external_oci_registry.registry_host "
        f"'{host}' is not a valid host."
    )


def external_oci_registry_host_bracketed_msg(host):
    """Returns message when the registry host is given with brackets."""
    return (
        f"image_build_config: external_oci_registry.registry_host "
        f"'{host}' is given without brackets."
    )


def external_oci_registry_host_class_msg(host):
    """Returns message when the registry IPv6 address is not global unicast or unique-local."""
    return (
        f"image_build_config: external_oci_registry.registry_host "
        f"'{host}' must be a global unicast or unique-local IPv6 address."
    )


external_oci_hostname_invalid_msg = external_oci_registry_host_invalid_msg


def external_oci_ca_cert_invalid_msg(ca_cert_path):
    """Returns message when the CA bundle is missing or not a readable file."""
    return (
        f"image_build_config: external_oci_registry.ca_cert_path "
        f"'{ca_cert_path}' must be an existing, readable file."
    )


EXTERNAL_OCI_NOT_RETAINED_WARN_MSG = (
    "image_build_config: delete_local_registry_images_after_build is true "
    "without external_oci_registry: the OCI image is not retained after this run."
)


# =============================================================================
# BUILD IMAGE SETTINGS MESSAGES
# =============================================================================


def build_timeout_too_low_msg(build_timeout):
    """Returns message when build_timeout is below minimum."""
    return (
        f"image_build_config: build_image.build_timeout ({build_timeout}s) must be >= "
        f"600s (10 minutes). Image builds typically take 5–30 minutes."
    )


MAX_PARALLEL_INVALID_MSG = (
    "image_build_config: build_image.max_parallel must be 0 (unlimited) "
    "or a positive integer."
)

# =============================================================================
# FUNCTIONAL GROUPS MESSAGES
# =============================================================================

FUNCTIONAL_GROUPS_REQUIRED_MSG = (
    "image_build_config: functional_groups list in image_build_config.yml is "
    "deprecated. Groups are now derived from package_groups.yml keys (config "
    "mode) or catalog layers (catalog mode)."
)

FUNCTIONAL_GROUPS_IGNORED_MSG = (
    "image_build_config: functional_groups list in image_build_config.yml is "
    "deprecated and will be ignored. Groups are derived from package_groups.yml "
    "keys (config mode) or catalog layers (catalog mode)."
)

# =============================================================================
# CREDENTIAL VALIDATION MESSAGES
# =============================================================================

S3_ACCESS_ID_REQUIRED_MSG = (
    "image_build_credentials: s3_access_id is required when "
    "s3_configurations.provider is 'powerscale'."
)

AARCH64_SSH_PASSWORD_REQUIRED_MSG = (
    "image_build_credentials: aarch64_ssh_password is required when "
    "aarch64_inventory_host is set."
)

# =============================================================================
# SCHEMA VALIDATION MESSAGES
# =============================================================================


def schema_type_mismatch_msg(file_label, expected, actual):
    """Returns message when top-level type doesn't match schema."""
    return f"{file_label}: Expected {expected} at top level, got {actual}"


def missing_required_property_msg(file_label, prop_name):
    """Returns message for a missing required property."""
    return f"{file_label}: Missing required property '{prop_name}'"


def invalid_enum_value_msg(file_label, prop_name, value, allowed):
    """Returns message for an invalid enum value."""
    return (
        f"{file_label}: Property '{prop_name}' has invalid value "
        f"'{value}'. Allowed: {allowed}"
    )


def unexpected_property_msg(file_label, prop_name):
    """Returns message for an unexpected additional property."""
    return f"{file_label}: Unexpected property '{prop_name}'"


# =============================================================================
# FILE-LEVEL MESSAGES
# =============================================================================


def required_file_not_found_msg(path):
    """Returns message when a required config file is missing."""
    return f"Required file not found: {path}"


def yaml_parse_failed_msg(path):
    """Returns message when YAML parsing fails."""
    return f"Failed to parse YAML: {path}"


def schema_file_not_found_msg(path):
    """Returns message when a schema file is missing."""
    return f"Schema file not found: {path}"


# =============================================================================
# CATALOG VALIDATION MESSAGES
# =============================================================================

CATALOG_FILE_NOT_FOUND_MSG = (
    "catalog: Catalog JSON file not found at the path specified by "
    "CATALOG_FILE_PATH environment variable."
)

CATALOG_PATH_REQUIRED_MSG = (
    "image_build_config: CATALOG_FILE_PATH must be set to a non-empty catalog "
    "JSON path when functional_groups_source is 'catalog'."
)

PACKAGE_GROUPS_REQUIRED_MSG = (
    "image_build_config: package_groups.yml is required when "
    "functional_groups_source is 'config'."
)

CATALOG_MISSING_ROOT_KEY_MSG = (
    "catalog: JSON file is missing the required 'catalog' root key."
)

CATALOG_NO_FUNCTIONAL_LAYERS_MSG = (
    "catalog: 'functionallayer' array is empty or missing. "
    "At least one functional layer is required."
)

CATALOG_MISSING_GROUPS_MSG = (
    "catalog: 'groups' object is missing. "
    "Catalog must define groups referenced by functional layers."
)

CATALOG_MISSING_PACKAGES_MSG = (
    "catalog: 'packages' object is missing. "
    "Catalog must define packages referenced by group components."
)


def catalog_dangling_component_msg(layer_name, component):
    """Returns message when a layer references a group not in catalog.groups."""
    return (
        f"catalog: Functional layer '{layer_name}' references component "
        f"'{component}' which is not defined in catalog.groups."
    )


def catalog_dangling_package_msg(group_name, package_key):
    """Returns message when a group references a package not in catalog.packages."""
    return (
        f"catalog: Group '{group_name}' references package key "
        f"'{package_key}' which is not defined in catalog.packages."
    )


def catalog_no_arch_layers_msg(build_arch):
    """Returns message when no functional layers match the build architecture."""
    return (
        f"catalog: No functional layers found matching architecture "
        f"'_{build_arch}'. Layers must be named with a _{build_arch} suffix."
    )


# =============================================================================
# REPOSITORY STATUS MESSAGES
# =============================================================================

REPO_STATUS_UNSUCCESSFUL_MSG = (
    "repo_status.yml: overall_status must be 'success'."
)

REPO_STATUS_REPOSITORIES_REQUIRED_MSG = (
    "repo_status.yml: repositories must contain at least one non-empty "
    "x86_64 or aarch64 repository URL."
)


# =============================================================================
# LOG HEADER/FOOTER MESSAGES
# =============================================================================

VALIDATION_START_MSG = "=== Image Build Manager Validation Start ==="
VALIDATION_END_MSG = "=== Image Build Manager Validation End ==="
