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
# pylint: disable=too-many-lines
"""User-facing messages for Orchestrator input validation."""

from typing import Any

VALIDATION_START_MSG = "=== Orchestrator Validation Start ==="
VALIDATION_END_MSG = "=== Orchestrator Validation End ==="
LANGUAGE_REQUIRED_MSG = (
    "orchestrator_config: 'language' is required and must not be empty."
)
NETWORK_SPEC_EMPTY_MSG = (
    "network_spec: File is empty or not a valid YAML object."
)
NETWORK_SPEC_NETWORKS_REQUIRED_MSG = (
    "network_spec: 'Networks' list is required and must not be empty."
)
NETWORK_SPEC_ADMIN_REQUIRED_MSG = (
    "network_spec: At least one 'admin_network' entry is required in Networks."
)
NETWORK_SPEC_NETMASK_REQUIRED_MSG = (
    "network_spec: admin_network.ipv4_netmask_bits is required."
)
OMNIA_CONFIG_EMPTY_MSG = (
    "omnia_config.yml: File is empty or not a valid YAML object."
)
ETCD_ON_LOCAL_DISK_REMOVED_MSG = (
    "'etcd_on_local_disk' was removed. Declare the etcd disk with a local_storage entry "
    "with purpose 'etcd' in storage_config.yml."
)
HA_CONTROL_PLANE_REQUIRED_MSG = (
    "omnia_config.yml service_k8s_cluster: PXE mapping must contain at least one "
    "service_kube_control_plane functional group with a valid ADMIN_IP."
)
IB_IPV6_PEER_UNREACHABLE_MSG = "Peer unreachable"
IB_IPV6_PRIVACY_NOT_DISABLED_MSG = "Privacy not disabled"


def required_file_not_found_msg(path: str) -> str:
    """Return the required-file error message."""
    return f"Required file not found: {path}"


def optional_file_skipped_msg(path: str) -> str:
    """Return the optional-file skip message."""
    return f"Optional file not found (skipped): {path}"


def vault_file_skipped_msg(path: str) -> str:
    """Return the vault-encrypted file skip message."""
    return f"Vault-encrypted file (skipped schema check): {path}"


def yaml_parse_failed_msg(path: str) -> str:
    """Return the YAML parsing error message."""
    return f"Failed to parse YAML: {path}"


def schema_file_not_found_msg(path: str) -> str:
    """Return the missing-schema error message."""
    return f"Schema file not found: {path}"


def invalid_schema_msg(file_label: str, detail: str) -> str:
    """Return the invalid-schema error message."""
    return f"{file_label}: Invalid JSON schema: {detail}"


def schema_validation_msg(path: str, detail: str) -> str:
    """Return a JSON Schema validation error message."""
    return f"{path}: {detail}"


def language_unsupported_msg(language: Any) -> str:
    """Return the unsupported-language error message."""
    return (
        f"orchestrator_config: 'language' value '{language}' is not supported. "
        "Must contain 'en_US.UTF-8'."
    )


def lease_time_invalid_msg(value: Any) -> str:
    """Return the invalid DHCP lease-time error message."""
    return (
        f"orchestrator_config: 'default_lease_time' value '{value}' is invalid. "
        "Must be a positive integer (seconds)."
    )


def s3_endpoint_required_msg(provider: str) -> str:
    """Return the missing S3 endpoint error message."""
    return (
        "orchestrator_config: 's3_endpoint' is required when "
        f"s3_storage_provider is '{provider}'."
    )


def s3_endpoint_ignored_msg() -> str:
    """Return the warning for an endpoint supplied with managed MinIO."""
    return (
        "orchestrator_config: 's3_endpoint' should not be set when "
        "s3_storage_provider is 'minio' (auto-managed)."
    )


def cloud_init_file_missing_msg(path: str) -> str:
    """Return the missing additional cloud-init file error message."""
    return (
        "orchestrator_config: 'additional_cloud_init_config_file' path "
        f"'{path}' does not exist."
    )


def cloud_init_yaml_parse_failed_msg(path: str, detail: str) -> str:
    """Return the invalid additional cloud-init YAML message."""
    return (
        f"additional_cloud_init: Failed to parse YAML file '{path}' "
        f"({detail})."
    )


def cloud_init_read_failed_msg(path: str, detail: str) -> str:
    """Return the unreadable additional cloud-init file message."""
    return (
        f"additional_cloud_init: Failed to read file '{path}' ({detail})."
    )


def cloud_init_type_msg(
    path: str, actual_type: str, expected: str
) -> str:
    """Return an additional cloud-init value-type error message."""
    return (
        f"additional_cloud_init: {path} must be {expected}, "
        f"not {actual_type}."
    )


def cloud_init_unknown_key_msg(path: str, key: str, allowed: str) -> str:
    """Return an unsupported additional cloud-init key message."""
    return (
        f"additional_cloud_init: {path} key '{key}' is unsupported; "
        f"only {allowed} are allowed."
    )


def cloud_init_prohibited_key_msg(path: str, key: str) -> str:
    """Return a platform-owned cloud-init key error message."""
    return (
        f"additional_cloud_init: {path} key '{key}' is platform-managed "
        "and must not be overridden."
    )


def cloud_init_required_field_msg(path: str, field: str) -> str:
    """Return a missing write-files field error message."""
    return (
        f"additional_cloud_init: {path}.{field} must be a non-empty string."
    )


def cloud_init_invalid_value_msg(
    path: str, value: str, allowed: str
) -> str:
    """Return an invalid additional cloud-init scalar-value message."""
    return (
        f"additional_cloud_init: {path} value '{value}' is invalid; "
        f"expected {allowed}."
    )


def cloud_init_invalid_group_msg(group_name: str) -> str:
    """Return a cloud-init functional-group selection error message."""
    return (
        f"additional_cloud_init: groups key '{group_name}' is not selected "
        "in pxe_mapping_file.csv."
    )


def pxe_mapping_not_found_msg(path: str) -> str:
    """Return the missing PXE mapping file error message."""
    return f"orchestrator_config: pxe_mapping_file_path '{path}' does not exist."


def pxe_mapping_not_csv_msg(path: str) -> str:
    """Return the non-CSV PXE mapping file error message."""
    return (
        f"orchestrator_config: pxe_mapping_file_path '{path}' must resolve "
        "to a .csv file."
    )


def pxe_mapping_insecure_permissions_msg(path: str, mode: int) -> str:
    """Return the insecure PXE mapping file permissions error message."""
    return (
        f"orchestrator_config: PXE mapping file '{path}' has insecure mode "
        f"{mode:04o}. It must not be group-writable or accessible by "
        f"others; run 'chmod 640 {path}'."
    )


def pxe_mapping_untrusted_owner_msg(path: str, uid: int) -> str:
    """Return the untrusted PXE mapping file owner error message."""
    return (
        f"orchestrator_config: PXE mapping file '{path}' is owned by uid "
        f"{uid}; it must be owned by root or the invoking user."
    )


def pxe_mapping_read_failed_msg(path: str, detail: str) -> str:
    """Return the PXE mapping read error message."""
    return f"orchestrator_config: Failed to read mapping file '{path}': {detail}"


def pxe_mapping_empty_msg(path: str) -> str:
    """Return the empty PXE mapping error message."""
    return f"orchestrator_config: Mapping file '{path}' has no data rows."


def pxe_mapping_duplicate_headers_msg(
    path: str, headers: list[str]
) -> str:
    """Return the duplicate PXE mapping columns error message."""
    return (
        f"orchestrator_config: Mapping file '{path}' has duplicate columns: "
        f"{headers}"
    )


def pxe_mapping_noncanonical_headers_msg(
    path: str, headers: list[str]
) -> str:
    """Return a noncanonical PXE mapping header error message."""
    return (
        f"orchestrator_config: Mapping file '{path}' contains noncanonical "
        f"column names: {headers}. Use the uppercase column names from the "
        "shipped pxe_mapping_file.csv template."
    )


def pxe_mapping_header_contract_msg(
    path: str, actual: list[str], expected: list[str]
) -> str:
    """Return a PXE mapping header-contract error without echoing file content."""
    missing = [column for column in expected if column not in actual]
    base = [
        "FUNCTIONAL_GROUP_NAME", "GROUP_NAME", "SERVICE_TAG",
        "PARENT_SERVICE_TAG", "HOSTNAME", "ADMIN_MAC", "ADMIN_IP",
        "BMC_MAC", "BMC_IP",
    ]
    return (
        f"orchestrator_config: Mapping file '{path}' has {len(actual)} "
        f"column(s) and does not match any accepted header format; missing "
        f"columns: {missing or 'none (check order or extra columns)'}. "
        f"Accepted formats: {base} (without InfiniBand) or "
        f"{expected} (with InfiniBand)."
    )


def pxe_mapping_row_width_msg(
    path: str, row: int, actual: int, expected: int
) -> str:
    """Return the malformed PXE mapping row-width error message."""
    return (
        f"orchestrator_config: Mapping file '{path}' row {row} has {actual} "
        f"columns; expected {expected}."
    )


def pxe_mapping_required_cell_msg(field: str, row: int) -> str:
    """Return the missing required PXE mapping cell error message."""
    return (
        f"orchestrator_config: Mapping row {row} requires a non-empty "
        f"{field}."
    )


def pxe_mapping_invalid_tag_msg(
    field: str, value: str, row: int
) -> str:
    """Return an invalid optional service-tag error message."""
    return (
        f"orchestrator_config: Invalid {field} '{value}' at mapping row "
        f"{row}; when set, the value must be alphanumeric."
    )


def pxe_mapping_invalid_mac_msg(
    field: str, value: str, row: int
) -> str:
    """Return an invalid PXE mapping MAC-address error message."""
    return (
        f"orchestrator_config: Invalid {field} '{value}' at mapping row "
        f"{row}; expected six hexadecimal octets separated consistently "
        "by ':' or '-'."
    )


def pxe_mapping_invalid_ip_field_msg(
    field: str, value: str, row: int
) -> str:
    """Return an invalid PXE mapping IPv4 error message."""
    return (
        f"orchestrator_config: Invalid IPv4 {field} '{value}' at mapping "
        f"row {row}."
    )


def pxe_mapping_invalid_hostname_msg(value: str, row: int) -> str:
    """Return an invalid PXE mapping hostname error message."""
    return (
        f"orchestrator_config: Invalid HOSTNAME '{value}' at mapping row "
        f"{row}; expected a lowercase hostname label that starts with a "
        "letter."
    )


def pxe_mapping_dns_hostname_msg(value: str, row: int) -> str:
    """Return a DNS-enabled PXE hostname-policy error message."""
    return (
        f"orchestrator_config: HOSTNAME '{value}' at mapping row {row} "
        "must match either nid format (nid followed by digits, e.g., nid1, nid001, nid1000) "
        "or be a valid hostname (lowercase letters, numbers, hyphens; must start/end with letter or number) "
        "when dns_enabled is true (the default). "
        "Set dns_enabled to false in orchestrator_config.yml to use free-form hostnames. "
        "See examples/pxe_mapping_file_dns_disabled.csv for the expected format "
        "when dns_enabled is false, or docs/custom-hostnames.md for custom hostname support."
    )


def pxe_mapping_invalid_group_msg(value: str, row: int) -> str:
    """Return an invalid PXE logical-group name error message."""
    return (
        f"orchestrator_config: Invalid GROUP_NAME '{value}' at mapping row "
        f"{row}; expected grp0-grp100 or an SU name ending in 1-100."
    )


def pxe_mapping_invalid_functional_group_msg(value: str, row: int) -> str:
    """Return an invalid functional-group name error message."""
    return (
        f"orchestrator_config: Invalid FUNCTIONAL_GROUP_NAME '{value}' at "
        f"mapping row {row}; use letters, numbers, underscores, or hyphens."
    )


def pxe_mapping_unsupported_functional_group_msg(value: str, row: int) -> str:
    """Return an unsupported PXE functional-group error message."""
    return (
        f"orchestrator_config: FUNCTIONAL_GROUP_NAME '{value}' at mapping "
        f"row {row} uses the unsupported baseos_* prefix; use the "
        "corresponding os_* functional group instead."
    )


def pxe_mapping_functional_group_architecture_msg(
    value: str, row: int
) -> str:
    """Return a missing functional-group architecture suffix message."""
    return (
        f"orchestrator_config: FUNCTIONAL_GROUP_NAME '{value}' at mapping "
        f"row {row} must end in _x86_64 or _aarch64."
    )


def pxe_mapping_ib_address_required_msg(row: int, column: str, ib_addr_mode: str) -> str:
    """Return a missing InfiniBand address error for a row that has an IB_NIC_NAME."""
    stack = ib_addr_mode or "not set (default: ipv4-only)"
    return (
        f"orchestrator_config: Mapping row {row} has IB_NIC_NAME set, so {column} is "
        f"required when ib_addr_mode is {stack}."
    )


def pxe_mapping_ib_ipv4_without_nic_msg(row: int) -> str:
    """Return an IB_IPV4 set without IB_NIC_NAME error message."""
    return (
        f"orchestrator_config: Mapping row {row} has IB_IPV4 set but "
        "IB_NIC_NAME is empty; IB_NIC_NAME is required for IPv4 "
        "configuration."
    )


def pxe_mapping_ib_pair_msg(row: int) -> str:
    """Return an incomplete InfiniBand mapping pair error message."""
    return (
        f"orchestrator_config: Mapping row {row} must set both IB_NIC_NAME "
        "and IB_IP, or leave both empty."
    )


def pxe_mapping_invalid_ib_nic_name_msg(value: str, row: int) -> str:
    """Return an unsupported InfiniBand NIC-name format message."""
    return (
        f"orchestrator_config: Invalid IB_NIC_NAME '{value}' at mapping row "
        f"{row}; supported formats are InfiniBand.PCIe.Slot.X-Y, "
        "InfiniBand.Slot.X-Y, NIC.InfiniBand.X-Y, and "
        "InfiniBand.Single-Y."
    )


def pxe_mapping_conflicting_group_msg(
    group: str, functional_groups: list[str]
) -> str:
    """Return a conflicting logical-group assignment error message."""
    return (
        f"orchestrator_config: GROUP_NAME '{group}' is assigned to "
        "conflicting functional groups: "
        f"{', '.join(functional_groups)}."
    )


def pxe_mapping_architecture_mismatch_msg(
    slurm_arches: list[str], compiler_arches: list[str]
) -> str:
    """Return an incompatible Slurm/compiler architecture error message."""
    return (
        "orchestrator_config: login_compiler_node architecture is "
        "incompatible with slurm_node; "
        f"Slurm={slurm_arches}, compiler={compiler_arches}."
    )


def pxe_mapping_missing_os_version_msg(value: str, row: int) -> str:
    """Return a missing OS version suffix error message."""
    return (
        f"orchestrator_config: FUNCTIONAL_GROUP_NAME '{value}' at mapping "
        f"row {row} must include an OS version suffix "
        "(e.g. _rhel_10_0) before the architecture suffix."
    )


def pxe_mapping_unknown_catalog_group_msg(
    value: str, row: int, path: str
) -> str:
    """Return an active-catalog functional-group error message."""
    return (
        f"orchestrator_config: FUNCTIONAL_GROUP_NAME '{value}' at mapping "
        f"row {row} is not defined by active catalog '{path}'."
    )


def pxe_mapping_flexible_group_name_rule_msg(
    value: str, row: int | None = None
) -> str:
    """Return error message for flexible group name violating the naming rule."""
    row_part = f" at mapping row {row}" if row is not None else ""
    return (
        f"orchestrator_config: FUNCTIONAL_GROUP_NAME '{value}'{row_part} violates the "
        "flexible group naming rule 'fg_<label>_<os>_<version>_<arch>'."
    )


def flexible_groups_limit_exceeded_msg(count: int, limit: int = 10) -> str:
    """Return error message when flexible group count exceeds the limit."""
    count_word = "eleven" if count == 11 else str(count)
    return (
        f"orchestrator_config: Total flexible groups count of {count} ({count_word}) "
        f"exceeds the limit of ten ({limit})."
    )


def flexible_group_missing_config_msg(value: str) -> str:
    """Return error when hybrid group has no entry in functional_group_config.yml."""
    return (
        f"orchestrator_config: Flexible group '{value}' has no entry in "
        "functional_group_config.yml."
    )


def flexible_group_missing_image_msg(value: str) -> str:
    """Return error when hybrid group has no matching image in build_status.yml."""
    return (
        f"orchestrator_config: Flexible group '{value}' has no matching "
        "build_status.yml image entry."
    )


def flexible_group_missing_mapping_msg(value: str) -> str:
    """Return error message when a flexible group has no entry in PXE mapping."""
    return (
        f"orchestrator_config: Flexible group '{value}' has no entry in the PXE mapping."
    )


def pxe_mapping_catalog_unavailable_msg(path: str, detail: str) -> str:
    """Return an explicitly configured catalog read error message."""
    return (
        f"orchestrator_config: Active catalog '{path}' cannot be used to "
        f"validate PXE functional groups: {detail}."
    )


def pxe_mapping_missing_columns_msg(path: str, columns: list[str]) -> str:
    """Return the missing PXE mapping columns error message."""
    return (
        f"orchestrator_config: Mapping file '{path}' is missing required "
        f"columns: {columns}"
    )


def pxe_mapping_duplicates_msg(field: str, values: list[str]) -> str:
    """Return a duplicate PXE mapping value error message."""
    return f"orchestrator_config: Duplicate {field}(s) in mapping file: {values}"


def pxe_mapping_invalid_ip_msg(address: str) -> str:
    """Return an invalid PXE ADMIN_IP error message."""
    return f"orchestrator_config: Invalid ADMIN_IP '{address}' in mapping file."


def mapping_ip_outside_subnets_msg(address: str, networks: list[str]) -> str:
    """Return the mapping IP subnet-membership error message."""
    return (
        f"orchestrator_config: ADMIN_IP '{address}' in mapping file is not in "
        f"any configured admin subnet: {', '.join(networks)}."
    )


def network_entry_type_msg(label: str) -> str:
    """Return the invalid network entry type error message."""
    return f"network_spec: {label} must be an object."


def network_definition_invalid_msg(label: str) -> str:
    """Return the invalid network address/prefix error message."""
    return (
        f"network_spec: {label}.ipv4_subnet/ipv4_netmask_bits must define an IPv4 "
        "network address."
    )


def router_outside_network_msg(label: str, router: str, network: str) -> str:
    """Return the router subnet-membership error message."""
    return f"network_spec: {label}.ipv4_router '{router}' is outside {network}."


def dynamic_range_invalid_msg(label: str) -> str:
    """Return the invalid DHCP range error message."""
    return (
        f"network_spec: {label}.ipv4_dynamic_range must be an ordered IPv4 "
        "start_ip-end_ip range."
    )


def dynamic_range_outside_network_msg(label: str, network: str) -> str:
    """Return the DHCP range subnet-membership error message."""
    return f"network_spec: {label}.ipv4_dynamic_range is outside {network}."


def admin_ip_invalid_msg(address: str) -> str:
    """Return the invalid primary admin IP error message."""
    return (
        "network_spec: admin_network.primary_oim_admin_ipv4 "
        f"'{address}' is not a valid IPv4 address."
    )


def admin_ip_outside_network_msg(address: str, network: str) -> str:
    """Return the primary admin IP subnet-membership error message."""
    return (
        "network_spec: admin_network.primary_oim_admin_ipv4 "
        f"'{address}' is outside {network}."
    )


def admin_ip_in_dynamic_range_msg() -> str:
    """Return the primary admin IP DHCP-range error message."""
    return (
        "network_spec: admin_network.primary_oim_admin_ipv4 must not be inside "
        "ipv4_dynamic_range."
    )


def admin_bmc_ip_same_msg(label: str, address: str) -> str:
    """Return the duplicate OIM admin/BMC address error message."""
    return (
        f"network_spec: {label}.primary_oim_bmc_ipv4 '{address}' must differ "
        "from primary_oim_admin_ipv4."
    )


def bmc_ip_in_dynamic_range_msg(
    label: str, address: str, range_label: str
) -> str:
    """Return the OIM BMC address DHCP-range error message."""
    return (
        f"network_spec: {label}.primary_oim_bmc_ipv4 '{address}' must not be "
        f"inside {range_label}.ipv4_dynamic_range."
    )


def ib_admin_subnet_overlap_msg(
    ib_label: str,
    ib_network: str,
    admin_label: str,
    admin_network: str,
) -> str:
    """Return the overlapping IB/admin subnet error message."""
    return (
        f"network_spec: {ib_label} subnet {ib_network} overlaps "
        f"{admin_label} subnet {admin_network}."
    )


def ib_ipv6_subnet_invalid_msg(label: str) -> str:
    """Return an invalid IB IPv6 subnet error message."""
    return (
        f"network_spec: {label}.ipv6_subnet is not a valid IPv6 network "
        "address."
    )


def ib_ipv6_netmask_required_msg(label: str) -> str:
    """Return a missing IB IPv6 netmask error when subnet is set."""
    return (
        f"network_spec: {label}.ipv6_netmask_bits is required when "
        "ipv6_subnet is set."
    )


def ib_ipv6_subnet_required_msg(label: str) -> str:
    """Return a missing IB IPv6 subnet error when netmask is set."""
    return (
        f"network_spec: {label}.ipv6_subnet is required when "
        "ipv6_netmask_bits is set."
    )


def ib_ipv6_required_for_mode_msg(label: str, mode: str) -> str:
    """Return an error when IPv6 fields are missing for the active mode."""
    return (
        f"network_spec: {label}.ipv6_subnet and ipv6_netmask_bits are "
        f"required when ib_addr_mode is '{mode}'."
    )


def ib_ipv4_required_for_mode_msg(label: str, mode: str) -> str:
    """Return an error when IPv4 fields are missing for the active mode."""
    return (
        f"network_spec: {label}.ipv4_subnet and ipv4_netmask_bits are "
        f"required when ib_addr_mode is '{mode}'."
    )


def pxe_mapping_invalid_ipv6_msg(field: str, value: str, row: int) -> str:
    """Return an invalid IPv6 address in the PXE mapping."""
    return (
        f"orchestrator_config: {field} '{value}' at mapping row {row} "
        "is not a valid IPv6 address."
    )


def pxe_mapping_ib_ipv6_without_nic_msg(row: int) -> str:
    """Return an IB_IPV6 set without IB_NIC_NAME error message."""
    return (
        f"orchestrator_config: Mapping row {row} has IB_IPV6 set but "
        "IB_NIC_NAME is empty; IB_NIC_NAME is required for IPv6 "
        "configuration."
    )


def pxe_mapping_ib_ipv6_outside_prefix_msg(
    value: str, row: int, prefix: str
) -> str:
    """Return an IB_IPV6 address outside the approved prefix message."""
    return (
        f"orchestrator_config: IB_IPV6 '{value}' at mapping row {row} "
        f"is not within the approved prefix {prefix}."
    )


def pxe_mapping_admin_ipv6_outside_prefix_msg(
    value: str, row: int, prefix: str
) -> str:
    """Return an ADMIN_IPV6 address outside the approved prefix message."""
    return (
        f"orchestrator_config: ADMIN_IPV6 '{value}' at mapping row {row} "
        f"is not within the approved admin IPv6 prefix {prefix}."
    )


def pxe_mapping_admin_ipv6_equals_oim_msg(
    value: str, row: int, oim_ipv6: str
) -> str:
    """Return an ADMIN_IPV6 that collides with the OIM admin IPv6."""
    return (
        f"orchestrator_config: ADMIN_IPV6 '{value}' at mapping row {row} "
        f"equals the OIM admin IPv6 '{oim_ipv6}'; node addresses must "
        "differ from the OIM address."
    )


def pxe_mapping_admin_ipv6_equals_router_msg(value: str, row: int) -> str:
    """Return an ADMIN_IPV6 that collides with the admin ipv6_router."""
    return (
        f"orchestrator_config: ADMIN_IPV6 '{value}' at mapping row {row} "
        "equals admin_network.ipv6_router; the node needs its own address."
    )


def pxe_mapping_admin_ipv6_in_ipv4_only_msg(row: int) -> str:
    """Return an ADMIN_IPV6 set when admin_addr_mode is ipv4-only."""
    return (
        f"orchestrator_config: Mapping row {row} has ADMIN_IPV6 set "
        "but admin_addr_mode is 'ipv4-only'; ADMIN_IPV6 requires "
        "'dual-stack'."
    )


def pxe_mapping_admin_ipv6_not_global_or_ula_msg(
    value: str, row: int
) -> str:
    """Return an ADMIN_IPV6 that is not global unicast or unique-local."""
    return (
        f"orchestrator_config: ADMIN_IPV6 '{value}' at mapping row {row} "
        "is not a global unicast or unique-local IPv6 address."
    )


def pxe_mapping_admin_ipv6_required_msg(rows: list[tuple[int, str]]) -> str:
    """Return an error listing every row without ADMIN_IPV6 in dual-stack."""
    listed = ", ".join(f"row {row} ({hostname})" for row, hostname in rows)
    return (
        "orchestrator_config: admin_addr_mode is 'dual-stack', so every "
        f"mapping row needs ADMIN_IPV6; it is empty for {listed}."
    )


def pxe_mapping_header_conflict_msg(text: str) -> str:
    """Return the error for a header that mixes old and new column names."""
    return f"orchestrator_config: {text}"


def pxe_mapping_deprecated_columns_msg(columns: list[tuple[str, str]]) -> str:
    """Return the warning for deprecated mapping column names."""
    pairs = ", ".join(f"{old} (use {new})" for old, new in columns)
    return (
        "pxe_mapping_file.csv uses deprecated column names: "
        f"{pairs}. The old names are accepted for this release only."
    )


def pxe_mapping_bmc_address_required_msg(hostname: str, row: int) -> str:
    """Return the error for a row without any BMC address."""
    return (
        f"orchestrator_config: Mapping row {row} ({hostname}) has neither "
        "BMC_IPV4 nor BMC_IPV6; set at least one."
    )


def pxe_mapping_bmc_ipv6_only_notice_msg(hostname: str, row: int) -> str:
    """Return the notice for a row whose BMC has only an IPv6 address."""
    return (
        f"pxe_mapping_file.csv row {row} ({hostname}) has BMC_IPV6 but no "
        "BMC_IPV4: only the PXE boot utility and the Slurm hardware "
        "discovery target this iDRAC; it is left out of bmc_group_data.csv."
    )


def pxe_mapping_bmc_ipv6_collision_msg(
    value: str, row: int, other: str
) -> str:
    """Return the error for a BMC_IPV6 equal to an admin or router address."""
    return (
        f"orchestrator_config: BMC_IPV6 '{value}' at mapping row {row} "
        f"equals {other}; the iDRAC needs its own address."
    )


def network_spec_deprecated_field_msg(label: str, old: str, new: str) -> str:
    """Return the warning for a deprecated network_spec field name."""
    return (
        f"network_spec: {label}.{old} is deprecated; use {label}.{new}. "
        "The old name is accepted for this release only."
    )


def network_spec_field_alias_conflict_msg(
    label: str, old: str, old_value: Any, new: str, new_value: Any
) -> str:
    """Return the error for an old and a new field name with different values."""
    return (
        f"network_spec: {label}.{old} ('{old_value}') and {label}.{new} "
        f"('{new_value}') are both set with different values; set only "
        f"{new}."
    )


def network_spec_ipv6_router_invalid_msg(value: str, prefix: str) -> str:
    """Return the error for an ipv6_router outside the admin prefix."""
    return (
        f"network_spec: admin_network.ipv6_router '{value}' must be a "
        f"link-local address or a global unicast or unique-local address "
        f"inside {prefix}."
    )


def network_spec_ipv6_router_equals_oim_msg(value: str) -> str:
    """Return the error for an ipv6_router equal to the OIM admin IPv6."""
    return (
        f"network_spec: admin_network.ipv6_router '{value}' equals "
        "primary_oim_admin_ipv6; the router must be a separate host."
    )


def network_spec_ipv6_not_global_or_ula_msg(field: str, value: str) -> str:
    """Return the error for an IPv6 value outside 2000::/3 and fc00::/7."""
    return (
        f"network_spec: {field} '{value}' must be a global unicast "
        "(2000::/3) or unique-local (fc00::/7) IPv6 address."
    )


def network_spec_dns_invalid_msg(index: int, value: str) -> str:
    """Return the error for a DNS server that is not an IPv4 or IPv6 address."""
    return (
        f"network_spec: admin_network.dns[{index}] '{value}' must be an IPv4 "
        "address or a global unicast or unique-local IPv6 address. Hostnames "
        "are not accepted: CoreDNS forwarders and resolv.conf nameservers "
        "take addresses only."
    )


def network_spec_ntp_address_invalid_msg(index: int, value: str) -> str:
    """Return the error for an NTP server address of an unaccepted form."""
    return (
        f"network_spec: admin_network.ntp_servers[{index}].address '{value}' "
        "must be an IPv4 address, a global unicast or unique-local IPv6 "
        "address, or a hostname."
    )


def pxe_mapping_bmc_ipv6_not_global_or_ula_msg(
    value: str, row: int
) -> str:
    """Return a BMC_IPV6 that is not global unicast or unique-local."""
    return (
        f"orchestrator_config: BMC_IPV6 '{value}' at mapping row {row} "
        "is not a global unicast or unique-local IPv6 address."
    )


def network_spec_ipv6_fields_in_ipv4_only_msg(field: str) -> str:
    """Return an error for IPv6 fields present in ipv4-only mode."""
    return (
        f"network_spec: '{field}' is set but admin_addr_mode is 'ipv4-only'; "
        "IPv6 fields require admin_addr_mode 'dual-stack'."
    )


def network_spec_ipv6_field_required_dual_stack_msg(field: str) -> str:
    """Return an error for missing IPv6 fields in dual-stack mode."""
    return (
        f"network_spec: '{field}' is required when admin_addr_mode is "
        "'dual-stack'."
    )


def network_spec_oim_ipv6_outside_prefix_msg(
    oim_ipv6: str, prefix: str
) -> str:
    """Return an error for OIM IPv6 not inside the admin IPv6 prefix."""
    return (
        f"network_spec: primary_oim_admin_ipv6 '{oim_ipv6}' is not within "
        f"the admin IPv6 prefix {prefix}."
    )


def subnet_overlap_msg(label: str) -> str:
    """Return the overlapping subnet error message."""
    return f"network_spec: {label} overlaps another configured admin subnet."


def dynamic_range_overlap_msg(label: str) -> str:
    """Return the overlapping DHCP range error message."""
    return (
        f"network_spec: {label}.ipv4_dynamic_range overlaps another configured "
        "DHCP range."
    )


def omnia_duplicate_cluster_names_msg(
    section: str, names: list[str]
) -> str:
    """Return a duplicate Omnia cluster-name error message."""
    return (
        f"omnia_config.yml: '{section}' contains duplicate cluster_name "
        f"values: {', '.join(names)}."
    )


def omnia_selected_section_required_msg(section: str) -> str:
    """Return a selected-workload cluster-section error message."""
    return (
        f"omnia_config.yml: '{section}' must be a non-empty list because "
        "matching functional groups are selected in pxe_mapping_file.csv."
    )


def omnia_k8s_deployment_count_msg(count: int) -> str:
    """Return the Kubernetes deployment-selection error message."""
    return (
        "omnia_config.yml: Exactly one service_k8s_cluster entry must set "
        "deployment to true when Kubernetes functional groups are selected; "
        f"found {count}."
    )


def omnia_k8s_network_invalid_msg(cluster: str, field: str) -> str:
    """Return an invalid Kubernetes address-contract error message."""
    return (
        f"omnia_config.yml: Kubernetes cluster '{cluster}' has an invalid "
        f"{field}; CIDRs must be canonical IPv4 networks and external pools "
        "must be ordered IPv4 ranges or CIDRs."
    )


def omnia_k8s_network_overlap_msg(
    cluster: str, first: str, second: str
) -> str:
    """Return an overlapping Kubernetes address-range error message."""
    return (
        f"omnia_config.yml: Kubernetes cluster '{cluster}' has overlapping "
        f"{first} and {second} address ranges."
    )


def omnia_k8s_physical_network_overlap_msg(
    cluster: str, field: str, networks: list[str]
) -> str:
    """Return a Kubernetes/physical-network overlap error message."""
    return (
        f"omnia_config.yml: Kubernetes cluster '{cluster}' {field} overlaps "
        f"configured physical network(s): {', '.join(networks)}."
    )


def omnia_external_pool_address_conflict_msg(
    cluster: str, source: str, addresses: list[str]
) -> str:
    """Return a reserved-address conflict in the external pool."""
    return (
        f"omnia_config.yml: Kubernetes cluster '{cluster}' "
        "pod_external_ip_range contains address(es) reserved by "
        f"{source}: {', '.join(addresses)}."
    )


def omnia_external_pool_dhcp_overlap_msg(
    cluster: str, ranges: list[str]
) -> str:
    """Return an external-pool/DHCP overlap error message."""
    return (
        f"omnia_config.yml: Kubernetes cluster '{cluster}' "
        "pod_external_ip_range overlaps DHCP pool(s): "
        f"{', '.join(ranges)}."
    )


def omnia_storage_config_invalid_msg() -> str:
    """Return an invalid selected-workload storage structure message."""
    return (
        "omnia_config.yml: Referenced storage cannot be validated because "
        "storage_config.yml does not define a valid mounts list."
    )


def omnia_storage_reference_count_msg(
    section: str,
    cluster: str,
    field: str,
    name: str,
    count: int,
) -> str:
    """Return an unresolved or duplicate storage-reference message."""
    return (
        f"omnia_config.yml: {section} cluster '{cluster}' {field} '{name}' "
        "must match exactly one storage_config.yml mount; "
        f"found {count}."
    )


def omnia_storage_mount_on_oim_msg(
    section: str, cluster: str, field: str, name: str
) -> str:
    """Return a missing OIM-mount selection error message."""
    return (
        f"omnia_config.yml: {section} cluster '{cluster}' {field} '{name}' "
        "must reference a storage_config.yml mount with mount_on_oim set "
        "to true."
    )


def omnia_hardware_defaults_mode_msg(cluster: str, mode: str) -> str:
    """Return an incompatible hardware-discovery mode error message."""
    return (
        f"omnia_config.yml: Slurm cluster '{cluster}' defines "
        f"node_hardware_defaults while node_discovery_mode is '{mode}'; "
        "the mode must be 'homogeneous'."
    )


def omnia_hardware_defaults_groups_msg(
    cluster: str, groups: list[str]
) -> str:
    """Return an unknown Slurm hardware-default group error message."""
    return (
        f"omnia_config.yml: Slurm cluster '{cluster}' "
        "node_hardware_defaults references group(s) not assigned to mapped "
        f"Slurm compute nodes: {', '.join(groups)}."
    )


def omnia_slurm_config_file_missing_msg(
    cluster: str, config_name: str, path: str
) -> str:
    """Return a missing custom Slurm configuration error message."""
    return (
        f"omnia_config.yml: Slurm cluster '{cluster}' "
        f"config_sources.{config_name} path '{path}' is not a regular file."
    )


def omnia_slurm_config_file_invalid_msg(
    cluster: str, config_name: str, path: str
) -> str:
    """Return an invalid custom Slurm configuration error message."""
    return (
        f"omnia_config.yml: Slurm cluster '{cluster}' "
        f"config_sources.{config_name} file '{path}' cannot be parsed as a "
        "Slurm configuration."
    )


def omnia_slurm_config_duplicate_keys_msg(
    cluster: str, config_name: str, path: str, keys: list[str]
) -> str:
    """Return duplicate custom Slurm scalar keys."""
    return (
        f"omnia_config.yml: Slurm cluster '{cluster}' "
        f"config_sources.{config_name} file '{path}' contains duplicate "
        f"scalar key(s): {', '.join(keys)}."
    )


def omnia_slurm_config_invalid_keys_msg(
    cluster: str, config_name: str, keys: list[str]
) -> str:
    """Return unsupported custom Slurm configuration keys."""
    return (
        f"omnia_config.yml: Slurm cluster '{cluster}' "
        f"config_sources.{config_name} contains invalid key(s): "
        f"{', '.join(keys)}."
    )


def omnia_slurm_config_type_errors_msg(
    cluster: str, config_name: str, details: list[str]
) -> str:
    """Return custom Slurm configuration value-type errors."""
    return (
        f"omnia_config.yml: Slurm cluster '{cluster}' "
        f"config_sources.{config_name} has invalid value type(s): "
        f"{' | '.join(details)}."
    )


def omnia_powerscale_csi_not_deployed_msg(cluster: str) -> str:
    """Return a CSI enablement on a non-deployed cluster error message."""
    return (
        f"omnia_config.yml: Kubernetes cluster '{cluster}' enables "
        "PowerScale CSI but deployment is not true; CSI enablement is valid "
        "only on the deployed cluster."
    )


def omnia_powerscale_csi_file_missing_msg(
    cluster: str, file_kind: str, path: str
) -> str:
    """Return a missing PowerScale CSI input file error message."""
    return (
        f"omnia_config.yml: Kubernetes cluster '{cluster}' PowerScale CSI "
        f"{file_kind} path '{path}' is not a regular file."
    )


def omnia_powerscale_csi_transfer_size_msg(
    cluster: str, option: str, value: str, max_size: int
) -> str:
    """Return an invalid PowerScale CSI rsize/wsize mount option message."""
    return (
        f"omnia_config.yml: Kubernetes cluster '{cluster}' "
        f"csi_powerscale_mount_options {option}='{value}' is invalid; "
        f"{option} must be an integer greater than 0 and less than "
        f"{max_size} (1 MiB), for example 1044480."
    )


_POWERSCALE_CSI_CONTENT_REQUIREMENTS = {
    "yaml_mapping": "must be a readable, non-empty YAML mapping",
    "vault_key": (
        "is Ansible Vault encrypted but .csi_powerscale_secret_vault "
        "is missing"
    ),
    "vault_content": (
        "cannot be decrypted and parsed as YAML using "
        ".csi_powerscale_secret_vault"
    ),
    "isilon_clusters": "must define a non-empty isilonClusters list",
    "cluster_mapping": "requires every isilonClusters entry to be a mapping",
    "required_clusterName": (
        "requires every isilonClusters entry to define a non-empty "
        "clusterName string"
    ),
    "required_username": (
        "requires every isilonClusters entry to define a username string; "
        "credential collection populates its value"
    ),
    "required_password": (
        "requires every isilonClusters entry to define a password string; "
        "credential collection populates its value"
    ),
    "required_endpoint": (
        "requires every isilonClusters entry to define a non-empty endpoint "
        "string"
    ),
    "is_default": (
        "requires every isilonClusters entry to define isDefault as a boolean"
    ),
    "endpoint_port": (
        "requires endpointPort, when provided, to be an integer from 1 "
        "through 65535"
    ),
    "secret_skip_certificate_validation": (
        "requires skipCertificateValidation, when provided, to be a boolean"
    ),
    "isi_path": "requires isiPath to be an absolute path",
    "default_cluster": (
        "requires exactly one isilonClusters entry to set isDefault to true"
    ),
    "controller_count": "requires controller.controllerCount to equal 1",
    "replication_disabled": (
        "requires controller.replication.enabled to be false"
    ),
    "resizer_boolean": (
        "requires controller.resizer.enabled to be a boolean"
    ),
    "snapshot_enabled": "requires controller.snapshot.enabled to be true",
    "skip_certificate_validation": (
        "requires skipCertificateValidation to be a boolean"
    ),
    "isi_auth_type": "requires isiAuthType to be 0 or 1",
    "isi_access_zone": "requires isiAccessZone to be a non-empty string",
    "isi_volume_permissions": (
        "requires isiVolumePathPermissions to be a 3- or 4-digit octal string"
    ),
}


def omnia_powerscale_csi_content_msg(
    cluster: str, file_kind: str, path: str, issue: str
) -> str:
    """Return a PowerScale CSI file-content error message."""
    requirement = _POWERSCALE_CSI_CONTENT_REQUIREMENTS.get(issue, issue)
    return (
        f"omnia_config.yml: Kubernetes cluster '{cluster}' PowerScale CSI "
        f"{file_kind} file '{path}' {requirement}."
    )


def ha_field_required_msg(field_name: str, expected: str) -> str:
    """Return a missing Kubernetes HA field error message."""
    return (
        f"omnia_config.yml service_k8s_cluster: {field_name} must be set to "
        f"{expected} on the deployed entry when the PXE mapping selects "
        "Kubernetes."
    )


def ha_vip_invalid_msg(value: str) -> str:
    """Return an invalid HA virtual IP or endpoint error message."""
    return (
        "omnia_config.yml service_k8s_cluster: virtual_ip_address "
        f"'{value}' is not a valid endpoint (must be an IPv4 address, "
        "dual-stack pair '<ipv4_vip>,<ipv6_vip>', or a resolvable hostname)."
    )


def ha_ipv6_only_vip_rejected_msg(value: str) -> str:
    """Return an IPv6-only virtual IP rejected error message."""
    return (
        "omnia_config.yml service_k8s_cluster: virtual_ip_address "
        f"'{value}' is an IPv6-only address or resolves exclusively to AAAA records; "
        "IPv6-only clusters are out of scope."
    )


def ha_vip_pair_invalid_msg(value: str, reason: str) -> str:
    """Return an invalid dual-stack VIP pair error message."""
    return (
        "omnia_config.yml service_k8s_cluster: virtual_ip_address "
        f"'{value}' has an invalid VIP pair: {reason}."
    )


def ha_endpoint_invalid_msg(endpoint: str) -> str:
    """Return an invalid HA cluster API endpoint error message."""
    return (
        "omnia_config.yml service_k8s_cluster: endpoint "
        f"'{endpoint}' is not a valid hostname or IP address."
    )


def ha_endpoint_unreachable_msg(endpoint: str) -> str:
    """Return an unreachable or unresolvable HA cluster API endpoint error message."""
    return (
        f"omnia_config.yml service_k8s_cluster: endpoint '{endpoint}' cannot be resolved."
    )


def ha_vip_hostname_conflict_msg(vip: str, hostname: str) -> str:
    """Return a conflicting VIP hostname error message."""
    return (
        f"omnia_config.yml service_k8s_cluster: virtual_ip_address '{vip}' is a "
        f"hostname conflicting with k8s_vip_hostname '{hostname}'."
    )


def omnia_k8s_dual_stack_cni_unsupported_msg(cluster_name: str, cni: str) -> str:
    """Return an unsupported CNI for dual-stack Kubernetes error message."""
    prefix = (
        f"omnia_config.yml service_k8s_cluster[{cluster_name}]"
        if cluster_name
        else "omnia_config.yml service_k8s_cluster"
    )
    return (
        f"{prefix}: dual-stack Kubernetes is not supported with CNI '{cni}'. "
        "Use 'calico'."
    )


def omnia_k8s_duplicate_pool_name_msg(pool_name: str) -> str:
    """Return a duplicate pool name error message in pod_external_ip_ranges."""
    return (
        "omnia_config.yml service_k8s_cluster: duplicate pool name "
        f"'{pool_name}' in pod_external_ip_ranges."
    )


def omnia_k8s_multiple_auto_assign_pools_msg(
    family: str, pool_names: list[str]
) -> str:
    """Return an error message when multiple auto_assign pools exist for a family."""
    return (
        "omnia_config.yml service_k8s_cluster: multiple auto_assign pools defined "
        f"for {family} in pod_external_ip_ranges: {', '.join(pool_names)}. "
        "At most one auto_assign pool is allowed per address family."
    )


def ha_vip_address_conflict_msg(vip: str, source: str) -> str:
    """Return an HA virtual-IP address collision error message."""
    return (
        f"omnia_config.yml service_k8s_cluster: virtual_ip_address '{vip}' conflicts "
        f"with an address defined by {source}."
    )


def ha_vip_dhcp_conflict_msg(vip: str, ranges: list[str]) -> str:
    """Return an HA virtual-IP DHCP-pool collision error message."""
    return (
        f"omnia_config.yml service_k8s_cluster: virtual_ip_address '{vip}' belongs "
        f"to DHCP pool(s): {', '.join(ranges)}."
    )


def ha_vip_external_pool_conflict_msg(vip: str, pool: str) -> str:
    """Return an HA virtual-IP external-pool collision error message."""
    return (
        f"omnia_config.yml service_k8s_cluster: virtual_ip_address '{vip}' belongs "
        f"to Kubernetes pod_external_ip_range '{pool}'."
    )


def ha_control_plane_network_unresolved_msg(addresses: list[str]) -> str:
    """Return an unresolved control-plane admin-subnet error message."""
    return (
        "omnia_config.yml service_k8s_cluster: Control-plane ADMIN_IP address(es) "
        "must belong to exactly one configured admin subnet: "
        f"{', '.join(addresses)}."
    )


def ha_control_plane_multiple_subnets_msg(networks: list[str]) -> str:
    """Return a split control-plane admin-subnet error message."""
    return (
        "omnia_config.yml service_k8s_cluster: All Kubernetes control-plane nodes "
        "must share one admin subnet for kube-vip and MetalLB L2 operation; "
        f"found {', '.join(networks)}."
    )


def ha_vip_control_plane_subnet_msg(vip: str, network: str) -> str:
    """Return an HA virtual-IP subnet-membership error message."""
    return (
        f"omnia_config.yml service_k8s_cluster: virtual_ip_address '{vip}' must be "
        f"a usable host address in the control-plane subnet {network}."
    )


def ha_external_pool_control_plane_subnet_msg(
    pool: str, network: str
) -> str:
    """Return a MetalLB pool/control-plane subnet error message."""
    return (
        "omnia_config.yml service_k8s_cluster: Kubernetes pod_external_ip_range "
        f"'{pool}' must be fully contained in the control-plane subnet "
        f"{network} for MetalLB L2 operation."
    )


def storage_required_msg(references: list[str]) -> str:
    """Return the conditionally required storage file error message."""
    return (
        "storage_config.yml is required because omnia_config.yml references "
        f"storage: {', '.join(references)}"
    )


def cluster_storage_name_required_msg(section: str) -> str:
    """Return the missing required cluster-storage reference message."""
    return (
        f"omnia_config.yml: '{section}' must define a non-empty "
        "nfs_storage_name because matching functional groups are selected "
        "in pxe_mapping_file.csv."
    )


def duplicate_storage_names_msg(names: list[str]) -> str:
    """Return the duplicate storage mount-name error message."""
    return f"storage_config.yml contains duplicate mount names: {', '.join(names)}"


def missing_storage_names_msg(names: list[str]) -> str:
    """Return the missing referenced-storage error message."""
    return (
        "storage_config.yml does not define referenced storage: "
        f"{', '.join(names)}"
    )


def security_ldap_connection_type_msg(value: str) -> str:
    """Return an unsupported LDAP transport message."""
    return (
        f"security_config.yml: ldap_connection_type '{value}' is invalid; "
        "supported values are TLS and SSL."
    )


def storage_unknown_prefix_msg(
    section: str, entry: str, prefix: str
) -> str:
    """Return an unmatched storage functional-group prefix message."""
    return (
        f"storage_config.yml: {section} entry '{entry}' has "
        f"functional_group_prefix '{prefix}', which does not match a "
        "supported, catalog, or mapped functional group."
    )


def storage_unknown_group_msg(
    section: str, entry: str, group: str, valid_groups: list[str]
) -> str:
    """Return a storage target absent from the PXE mapping."""
    return (
        f"storage_config.yml: {section} entry '{entry}' targets unknown "
        f"GROUP_NAME '{group}'; mapped groups are {valid_groups}."
    )


def storage_duplicate_mount_point_msg(
    target: str, mount_point: str, entries: list[str]
) -> str:
    """Return a duplicate storage destination message."""
    return (
        f"storage_config.yml: Mount point '{mount_point}' is duplicated for "
        f"functional group or group '{target}' in entries: "
        f"{', '.join(entries)}."
    )


def storage_swap_overlap_msg(
    prefix: str, entry: str, previous_entry: str
) -> str:
    """Return a duplicate swap target-prefix message."""
    return (
        f"storage_config.yml: Swap entry '{entry}' repeats "
        f"functional_group_prefix '{prefix}' already used by "
        f"'{previous_entry}'."
    )


def storage_swap_size_msg(
    entry: str, size: str, maxsize: str
) -> str:
    """Return a swap maximum smaller than its requested size."""
    return (
        f"storage_config.yml: Swap entry '{entry}' has maxsize "
        f"'{maxsize}' smaller than size '{size}'."
    )


def local_storage_target_msg(entry: str, purpose: str, group: str) -> str:
    """Return a local_storage entry targeting a group outside its purpose scope."""
    scope = "control-plane" if purpose == "etcd" else "service Kubernetes worker"
    return (
        f"storage_config.yml: local_storage entry '{entry}' with purpose "
        f"'{purpose}' targets functional group '{group}'; it must target "
        f"{scope} groups."
    )


def local_storage_duplicate_purpose_msg(purpose: str, group: str, entries: list[str]) -> str:
    """Return a duplicate local_storage purpose for one functional group."""
    return (
        f"storage_config.yml: local_storage entries {', '.join(entries)} both "
        f"declare purpose '{purpose}' for functional group '{group}'."
    )


def local_storage_shared_disk_msg(node: str, disk_id: str, entries: list[str]) -> str:
    """Return a disk declared for both etcd and kafka on one node."""
    return (
        f"storage_config.yml: local_storage entries {', '.join(entries)} declare "
        f"disk '{disk_id}' on node '{node}' for different purposes; etcd and "
        "kafka require separate disks."
    )


def local_storage_etcd_nofail_msg(entry: str) -> str:
    """Return an etcd local_storage entry that uses nofail."""
    return (
        f"storage_config.yml: local_storage entry '{entry}' uses purpose 'etcd' "
        "with 'nofail' in mount_options, which is not allowed."
    )


def local_storage_override_group_msg(entry: str, node: str, prefixes: list[str]) -> str:
    """Return a node_overrides node that is outside the entry's functional group."""
    return (
        f"storage_config.yml: node_overrides '{node}' in '{entry}' is not in group "
        f"'{', '.join(prefixes)}'."
    )


def local_storage_node_duplicate_msg(node: str, entries: list[str], purpose: str) -> str:
    """Return a node matched by two local_storage entries of the same purpose."""
    return (
        f"storage_config.yml: node '{node}' matches {' and '.join(repr(e) for e in entries)} "
        f"for purpose '{purpose}'."
    )


def local_storage_disabled_etcd_msg(entry: str, node: str) -> str:
    """Return a node_overrides 'enabled: false' used on an etcd entry."""
    return (
        f"storage_config.yml: node_overrides '{node}' in '{entry}' sets enabled: false, "
        "which is allowed only for purpose 'kafka'; a control-plane node declared for "
        "etcd must have its etcd disk."
    )


def local_storage_range_not_disabled_msg(entry: str, node: str) -> str:
    """Return an IP range used in a node_overrides entry that is not enabled: false."""
    return (
        f"storage_config.yml: node_overrides '{node}' in '{entry}' is an IP range; "
        "ranges are allowed only with enabled: false. Name each disk_id override by "
        "its node IP."
    )


def local_storage_bad_range_msg(entry: str, node: str, reason: str) -> str:
    """Return a malformed node_overrides IP range."""
    return (
        f"storage_config.yml: node_overrides '{node}' in '{entry}' is not a valid IP "
        f"range ({reason}). Use 'start_ip-end_ip', for example '10.60.0.106-10.60.0.120'."
    )


def local_storage_range_no_match_msg(entry: str, node: str, prefixes: list[str]) -> str:
    """Return a node_overrides IP range that covers no mapped node of the entry's group."""
    return (
        f"storage_config.yml: node_overrides '{node}' in '{entry}' matches no node "
        f"of group '{', '.join(prefixes)}' in the PXE mapping file."
    )


def local_storage_override_conflict_msg(entry: str, node: str, overrides: list[str]) -> str:
    """Return a node that more than one node_overrides entry covers."""
    return (
        f"storage_config.yml: node '{node}' in '{entry}' is covered by more than one "
        f"node_overrides entry ({', '.join(overrides)}); each node may have one override."
    )


def local_storage_entry_suffix_msg(name: str) -> str:
    """Return the suffix that names the local_storage entry a schema error belongs to."""
    return f"(local_storage entry '{name}')"


def map_node_missing_msg(node: str, path: str) -> str:
    """Return the message for a node with no row in the approved disk map."""
    return f"node {node} is missing from the approved disk map {path}; no disk changed."


def disk_type_changed_msg(node: str, previous: str, new: str, entry: str) -> str:
    """Return the case M message for a disk_type change on an existing node."""
    return (
        f"node {node}: disk type changed from '{previous}' to '{new}' for '{entry}'; "
        f"no unused '{new}' disk found. Set node_overrides disk_id to the new disk, or "
        "revert disk_type."
    )


def l2_validation_errors_msg(file_label: str, errors: list[str]) -> str:
    """Return the L2 validation log message."""
    return f"L2 {file_label} errors: {errors}"


def validation_status_msg(status: str) -> str:
    """Return the overall validation status message."""
    return f"Orchestrator configuration validation {status}."


def validation_counts_msg(valid_count: int, invalid_count: int) -> str:
    """Return the validation file-count message."""
    return f"Valid files: {valid_count}, Invalid files: {invalid_count}."


def validation_log_msg(path: str) -> str:
    """Return the validation log path message."""
    return f"Log file: {path}"


# ── Functional group configuration (functional_group_config.yml) ─────────────

def functional_group_legacy_conflict_msg() -> str:
    """Return the legacy/new cloud-init conflict error message."""
    return (
        "functional_group_config: cloud_init.config_file is set "
        "while orchestrator_config 'additional_cloud_init_config_file' is also "
        "set. Move the cloud-init content into functional_group_config.yml and "
        "clear 'additional_cloud_init_config_file', or clear the new value."
    )


def functional_group_legacy_kernel_conflict_msg() -> str:
    """Return the legacy/new kernel-parameter conflict error message."""
    return (
        "functional_group_config: boot_kernel_params is set while deprecated "
        "orchestrator_config 'boot_kernel_params' is also set. Move the value "
        "to functional_group_config.yml common or group scope and remove it "
        "from orchestrator_config.yml."
    )


def functional_group_removed_boot_kernel_params_msg() -> str:
    """Return the removed boot_kernel_params migration error message.

    ER-ORCH-009 FR-6.2: boot_kernel_params has been removed from
    orchestrator_config.yml. If supplied, fail validation before mutation
    and direct users to functional_group_config.yml.
    """
    return (
        "orchestrator_config.yml contains 'boot_kernel_params', which has been "
        "removed (ER-ORCH-009). For flexible groups, move the value to "
        "functional_group_config.yml under 'common' or an exact 'groups.<fg_name>' "
        "scope. Predefined groups retain Omnia kernel-parameter defaults and do "
        "not require a project-level override."
    )


def functional_group_image_override_incomplete_msg(
    group: str, missing: list[str], unknown: list[str]
) -> str:
    """Return the partial image-override error message."""
    details = []
    if missing:
        details.append(f"missing {', '.join(missing)}")
    if unknown:
        details.append(f"unknown {', '.join(unknown)}")
    return (
        f"functional_group_config: groups.{group}.image_override must be empty "
        "or contain exactly kernel, initrd, and rootfs "
        f"({'; '.join(details)})."
    )


def functional_group_image_artifact_invalid_msg(
    group: str, key: str, value: str
) -> str:
    """Return the unsafe image artifact reference error message."""
    return (
        f"functional_group_config: groups.{group}.image_override.{key} "
        f"'{value}' must be an object key relative to the image-storage "
        "endpoint (letters, digits, '.', '_', '-', '/'; no scheme, leading "
        "'/', or '..')."
    )


def functional_group_file_vault_msg(path: str) -> str:
    """Return the vault-encrypted cloud-init file error message."""
    return (
        f"functional_group_config: cloud-init file '{path}' is "
        "vault-encrypted. Cloud-init content is published as node metadata and "
        "must not contain secrets; provide a plaintext file."
    )


def functional_group_file_empty_msg(path: str) -> str:
    """Return the empty cloud-init file error message."""
    return (
        f"functional_group_config: cloud-init file '{path}' is empty. Provide "
        "content or clear cloud_init.config_file to inherit."
    )


def functional_group_unknown_group_msg(group: str) -> str:
    """Return the unknown functional-group error message."""
    return (
        f"functional_group_config: groups.{group} is not a functional group in "
        "the PXE mapping. Group keys must be exact "
        "FUNCTIONAL_GROUP_NAME values from pxe_mapping_file.csv."
    )


def functional_group_type_msg(path: str, actual: str, expected: str) -> str:
    """Return the functional-group configuration type error message."""
    return (
        f"functional_group_config: {path} is {actual}; expected {expected}."
    )


def functional_group_prefix_required_msg(group: str) -> str:
    """Return the non-flexible group-key rejection message (ER-ORCH-009)."""
    return (
        f"functional_group_config: groups.{group} is not a flexible functional "
        "group. Only groups carrying the mandatory 'fg_' prefix may be "
        "configured in this file. Predefined groups (service_kube_, slurm_, "
        "login_node_, login_compiler_node_, os_) are configured through "
        "omnia_config.yml and storage_config.yml, not here."
    )


def functional_group_file_missing_msg(path: str, referenced_by: str) -> str:
    """Return the missing referenced cloud-init file error message."""
    return (
        f"functional_group_config: {referenced_by} references cloud-init file "
        f"'{path}', which does not exist or is not a regular file."
    )


def functional_group_file_unreadable_msg(path: str, detail: str) -> str:
    """Return the unreadable referenced cloud-init file error message."""
    return (
        "functional_group_config: cloud-init file "
        f"'{path}' could not be read ({detail})."
    )


def functional_group_file_outside_allowed_root_msg(
    path: str, allowed_roots: list[str]
) -> str:
    """Return the disallowed cloud-init path error message."""
    return (
        "functional_group_config: cloud-init file "
        f"'{path}' resolves outside the allowed roots: "
        f"{', '.join(allowed_roots)}."
    )


def functional_group_yaml_parse_failed_msg(path: str, detail: str) -> str:
    """Return the invalid referenced cloud-init YAML error message."""
    return (
        "functional_group_config: Failed to parse cloud-init YAML file "
        f"'{path}' ({detail})."
    )


def functional_group_protected_param_msg(
    referenced_by: str, parameter: str
) -> str:
    """Return the protected kernel parameter error message."""
    return (
        f"functional_group_config: {referenced_by} sets protected kernel "
        f"parameter '{parameter}'. Provisioning identity parameters cannot be "
        "overridden per functional group."
    )


def functional_group_kernel_param_format_msg(
    referenced_by: str, token: str
) -> str:
    """Return the malformed kernel parameter error message."""
    return (
        f"functional_group_config: {referenced_by} boot_kernel_params token "
        f"'{token}' is not a valid kernel parameter."
    )


def functional_group_architecture_required_msg(
    group: str, supported: tuple[str, ...]
) -> str:
    """Return the missing/unsupported group architecture suffix message."""
    return (
        f"functional_group_config: groups.{group} must end with one of the "
        f"supported architecture suffixes: {', '.join(supported)}."
    )


def functional_group_reference_architecture_conflict_msg(
    group: str,
    group_arch: str,
    reference_kind: str,
    referenced_arch: str,
) -> str:
    """Return an architecture conflict for a group-scoped reference."""
    return (
        f"functional_group_config: groups.{group} targets architecture "
        f"'{group_arch}' but {reference_kind} names '{referenced_arch}'."
    )


def functional_group_plaintext_secret_msg(referenced_by: str) -> str:
    """Return the plaintext secret error message."""
    return (
        f"functional_group_config: {referenced_by} appears to contain a "
        "plaintext secret. Use Ansible Vault for credential material."
    )


def functional_group_unsupported_os_msg(group: str, detail: str) -> str:
    """Return the unsupported OS warning message (non-blocking)."""
    return (
        f"functional_group_config: groups.{group} names {detail}, which is "
        "outside the supported RHEL 10.0/10.2 set. Continuing."
    )


def functional_group_cloud_init_disallowed_directive_msg(
    referenced_by: str, directives: list[str]
) -> str:
    """Return the disallowed cloud-init directive error message."""
    return (
        f"functional_group_config: {referenced_by} contains disallowed "
        f"cloud-init directive(s): {', '.join(directives)}. "
        "Flexible groups support only write_files and runcmd."
        f"functional_group_config: {referenced_by} key '{', '.join(directives)}' is platform-managed "
        "and must not be overridden. Flexible groups support only write_files and runcmd."
    )


def functional_group_missing_field_msg(
    referenced_by: str, field: str
) -> str:
    """Return the missing required field error message."""
    return (
        f"functional_group_config: {referenced_by} is missing required field "
        f"'{field}'."
    )


def functional_group_cloud_init_secret_msg(
    referenced_by: str, categories: list[str]
) -> str:
    """Return the secret-bearing content error message reporting only category and path."""
    return (
        f"functional_group_config: {referenced_by} content appears to contain "
        f"secret-bearing pattern(s) in category: {', '.join(categories)}. "
        "Cloud-init content is published as node metadata and must not contain secrets."
    )


def functional_group_path_escaped_msg(
    referenced_by: str, path: str
) -> str:
    """Return the path-escaped boundary error message."""
    return (
        f"functional_group_config: {referenced_by} path '{path}' escapes the "
        "project input directory. Paths must remain within the active project "
        "input boundary."
    )


def functional_group_path_not_found_msg(
    referenced_by: str, path: str
) -> str:
    """Return the file not found error message."""
    return (
        f"functional_group_config: {referenced_by} references file '{path}', "
        "which does not exist."
    )


def functional_group_cloud_init_parse_msg(
    referenced_by: str, detail: str
) -> str:
    """Return the cloud-init YAML parse error message."""
    return (
        f"functional_group_config: Failed to parse cloud-init YAML for "
        f"{referenced_by}: {detail}."
    )


def functional_group_cloud_init_read_msg(
    referenced_by: str, detail: str
) -> str:
    """Return the cloud-init file read error message."""
    return (
        f"functional_group_config: Failed to read cloud-init file for "
        f"{referenced_by}: {detail}."
    )
