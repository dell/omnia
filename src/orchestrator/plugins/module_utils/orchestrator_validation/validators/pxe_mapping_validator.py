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
"""L2 validation for the Orchestrator PXE mapping contract."""

from __future__ import annotations

import csv
import ipaddress
import json
import os
import re
import stat
from collections import Counter
from logging import Logger
from typing import Any

import yaml

from ..messages import orchestrator_messages as msg
from .. import pxe_mapping_fields
from .network_spec_validator import (
    is_valid_ipv4,
    is_valid_ipv6,
    network_from_config,
    record_error,
)

try:
    from ...hybrid_group_resolver import (
        MAX_FLEXIBLE_GROUPS,
        HybridGroupResolver,
        is_flexible_group,
        is_valid_flexible_group_name,
        resolve_build_status_path,
    )
except ImportError:
    try:
        from hybrid_group_resolver import (
            MAX_FLEXIBLE_GROUPS,
            HybridGroupResolver,
            is_flexible_group,
            is_valid_flexible_group_name,
            resolve_build_status_path,
        )
    except ImportError:
        from ansible.module_utils.hybrid_group_resolver import (
            MAX_FLEXIBLE_GROUPS,
            HybridGroupResolver,
            is_flexible_group,
            is_valid_flexible_group_name,
            resolve_build_status_path,
        )

# Canonical header (ER-ORCH-013 FR-1.2). Readers locate columns by name; the
# deprecated names ADMIN_IP, BMC_IP and IB_IP are mapped to the new names.
CANONICAL_HEADERS = pxe_mapping_fields.CANONICAL_HEADERS
# Columns every mapping file must carry (after alias mapping).
REQUIRED_COLUMNS = CANONICAL_HEADERS[:9]
# Pre-rename header layouts, kept for readers that compare raw headers.
LEGACY_HEADERS = (
    "FUNCTIONAL_GROUP_NAME",
    "GROUP_NAME",
    "SERVICE_TAG",
    "PARENT_SERVICE_TAG",
    "HOSTNAME",
    "ADMIN_MAC",
    "ADMIN_IP",
    "BMC_MAC",
    "BMC_IP",
    "IB_NIC_NAME",
    "IB_IP",
)
BASE_HEADERS = (
    "FUNCTIONAL_GROUP_NAME",
    "GROUP_NAME",
    "SERVICE_TAG",
    "PARENT_SERVICE_TAG",
    "HOSTNAME",
    "ADMIN_MAC",
    "ADMIN_IP",
    "BMC_MAC",
    "BMC_IP",
)
REQUIRED_VALUE_FIELDS = (
    "FUNCTIONAL_GROUP_NAME",
    "GROUP_NAME",
    "HOSTNAME",
    "ADMIN_MAC",
    "ADMIN_IPV4",
)

INSECURE_MODE_BITS = stat.S_IWGRP | stat.S_IRWXO

MAC_PATTERN = re.compile(
    r"^(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$"
    r"|^(?:[0-9A-Fa-f]{2}-){5}[0-9A-Fa-f]{2}$"
)
HOSTNAME_PATTERN = re.compile(
    r"^[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?$"
)
GROUP_PATTERN = re.compile(
    r"^(?:grp(?:[0-9]|[1-9][0-9]|100)|"
    r"[Ss][Uu][A-Za-z]?(?:0*[1-9][0-9]?|100))$"
)
FUNCTIONAL_GROUP_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
TAG_PATTERN = re.compile(r"^[A-Za-z0-9]+$")
# IB columns that are mandatory on a row with an IB_NIC_NAME, by ib_addr_mode of network_spec
# ("" = not set: IPv4, the default).
IB_REQUIRED_ADDRESSES = {
    "dual-stack": ("IB_IPV4", "IB_IPV6"),
    "ipv6-only": ("IB_IPV6",),
    "ipv4-only": ("IB_IPV4",),
    "": ("IB_IPV4",),
}
IB_NIC_NAME_PATTERN = re.compile(
    r"^(?:(?:InfiniBand\.PCIe\.Slot\.|InfiniBand\.Slot\.|"
    r"NIC\.InfiniBand\.)[0-9A-Fa-f]+-[0-9]+|"
    r"InfiniBand\.Single-[0-9]+)$"
)
ARCHITECTURE_PATTERN = re.compile(r"_(x86_64|aarch64)$")
OS_VERSION_SUFFIX_PATTERN = re.compile(
    r"_(?P<os>rhel|rocky|ubuntu|sles)(?P<version>(?:_[0-9]+)*)$"
)
DNS_HOSTNAME_PATTERN = re.compile(
    r"^nid[1-9]\d*$"
)
CATALOG_MANAGED_PREFIXES = (
    "service_kube_",
    "slurm_",
    "login_node_",
    "login_compiler_node_",
    "os_",
    "fg_",
)


def resolve_mapping_path(
    config_data: dict[str, Any], input_project_dir: str
) -> str:
    """Resolve the configured PXE mapping path or its project default."""
    configured_path = config_data.get("pxe_mapping_file_path")
    candidate = configured_path or os.path.join(
        input_project_dir, "pxe_mapping_file.csv"
    )
    return os.path.realpath(candidate)


def read_mapping(
    path: str,
) -> tuple[list[str], list[str], list[tuple[int, list[str]]]]:
    """Read the header and data rows, ignoring blanks and comments.

    Returns the raw header, the header mapped to canonical upper-case names
    (deprecated ADMIN_IP, BMC_IP and IB_IP become ADMIN_IPV4, BMC_IPV4 and
    IB_IPV4), and the numbered data rows.
    """
    with open(path, "r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.reader(csv_file, strict=True)
        numbered_rows = enumerate(reader, start=1)
        raw_header = []
        for _row_number, candidate in numbered_rows:
            if (
                candidate
                and any(column.strip() for column in candidate)
                and not candidate[0].lstrip().startswith("#")
            ):
                raw_header = candidate
                break

        header = [
            pxe_mapping_fields.DEPRECATED_ALIASES.get(name, name)
            for name in (column.strip().upper() for column in raw_header)
        ]
        rows = []
        for row_number, raw_row in numbered_rows:
            row = [column.strip() for column in raw_row]
            if not row or not any(row) or row[0].startswith("#"):
                continue
            rows.append((row_number, row))
    return raw_header, header, rows


def mapping_dict_rows(path: str) -> list[dict[str, str]] | None:
    """Return mapping rows keyed by canonical column name, or None when unreadable.

    Optional columns that the file does not carry are added empty. Rows whose
    width does not match the header are skipped (the PXE mapping validator
    reports them).
    """
    try:
        raw_header, header, rows = read_mapping(path)
    except (csv.Error, OSError, UnicodeError):
        return None
    if not header or pxe_mapping_fields.header_conflicts(
        column.strip().upper() for column in raw_header
    ):
        return None
    result = []
    for _, values in rows:
        if len(values) != len(header):
            continue
        row = dict(zip(header, values))
        for name in pxe_mapping_fields.OPTIONAL_COLUMNS:
            row.setdefault(name, "")
        result.append(row)
    return result


def _validate_header(
    raw_header: list[str],
    header: list[str],
    path: str,
    errors: list[str],
    warnings: list[str] | None,
    logger: Logger | None,
) -> bool:
    """Validate the mapping header by column name; return False when unusable."""
    upper = [column.strip().upper() for column in raw_header]
    conflicts = pxe_mapping_fields.header_conflicts(upper)
    if conflicts:
        record_error(
            errors, logger,
            msg.pxe_mapping_header_conflict_msg(
                pxe_mapping_fields.conflict_message(conflicts)
            ),
        )
        return False
    allowed = set(CANONICAL_HEADERS) | set(pxe_mapping_fields.TRAILING_OPTIONAL_COLUMNS)
    missing = [name for name in REQUIRED_COLUMNS if name not in header]
    unknown = [name for name in header if name not in allowed]
    repeated = _duplicates(header)
    if missing or unknown or repeated:
        record_error(
            errors, logger,
            msg.pxe_mapping_header_contract_msg(path, raw_header, list(CANONICAL_HEADERS)),
        )
        return False
    deprecated = pxe_mapping_fields.deprecated_columns(upper)
    if deprecated:
        message = msg.pxe_mapping_deprecated_columns_msg(
            [(old, pxe_mapping_fields.DEPRECATED_ALIASES[old]) for old in deprecated]
        )
        if warnings is not None:
            warnings.append(message)
        if logger:
            logger.warning(message)
    return True


def _duplicates(values: list[str]) -> list[str]:
    """Return sorted, non-empty values that occur more than once."""
    counts = Counter(value for value in values if value)
    return sorted(value for value, count in counts.items() if count > 1)


def _mapping_rows(
    header: list[str],
    rows: list[tuple[int, list[str]]],
    path: str,
    errors: list[str],
    logger: Logger | None,
) -> list[tuple[int, dict[str, str]]]:
    """Reject ragged rows and return rows addressable by normalized header."""
    mapped_rows = []
    for row_number, row in rows:
        if len(row) != len(header):
            record_error(
                errors,
                logger,
                msg.pxe_mapping_row_width_msg(
                    path, row_number, len(row), len(header)
                ),
            )
            continue
        mapped = dict(zip(header, row))
        mapped.pop("XNAME", None)
        for name in pxe_mapping_fields.OPTIONAL_COLUMNS:
            mapped.setdefault(name, "")
        mapped_rows.append((row_number, mapped))
    return mapped_rows


def _validate_unique_values(
    rows: list[tuple[int, dict[str, str]]],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate mapping identities and network addresses that must be unique."""
    for field in (
        "SERVICE_TAG",
        "HOSTNAME",
        "ADMIN_MAC",
        "ADMIN_IPV4",
        "BMC_IPV4",
        "IB_IPV4",
        "IB_IPV6",
        "ADMIN_IPV6",
        "BMC_IPV6",
    ):
        values = [row.get(field, "") for _, row in rows]
        if field == "ADMIN_MAC":
            values = [value.lower().replace("-", ":") for value in values]
        elif field in ("IB_IPV6", "ADMIN_IPV6", "BMC_IPV6"):
            # Normalize IPv6 addresses to canonical form before duplicate check
            normalized = []
            for value in values:
                if value:
                    try:
                        normalized.append(str(ipaddress.IPv6Address(value)))
                    except ValueError:
                        normalized.append(value)
                else:
                    normalized.append(value)
            values = normalized
        duplicate_values = _duplicates(values)
        if duplicate_values:
            record_error(
                errors,
                logger,
                msg.pxe_mapping_duplicates_msg(field, duplicate_values),
            )


def _validate_required_values(
    row_number: int,
    row: dict[str, str],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate fields required to identify and provision a mapped node."""
    for field in REQUIRED_VALUE_FIELDS:
        if not row.get(field, ""):
            record_error(
                errors,
                logger,
                msg.pxe_mapping_required_cell_msg(field, row_number),
            )


def _validate_optional_tags(
    row_number: int,
    row: dict[str, str],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate non-empty service tags without requiring either tag."""
    for field in ("SERVICE_TAG", "PARENT_SERVICE_TAG"):
        value = row.get(field, "")
        if value and not TAG_PATTERN.fullmatch(value):
            record_error(
                errors,
                logger,
                msg.pxe_mapping_invalid_tag_msg(field, value, row_number),
            )


def _validate_addresses(
    row_number: int,
    row: dict[str, str],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate required/optional PXE mapping MAC and IPv4 addresses."""
    for field in ("ADMIN_MAC", "BMC_MAC"):
        value = row.get(field, "")
        if value and not MAC_PATTERN.fullmatch(value):
            record_error(
                errors,
                logger,
                msg.pxe_mapping_invalid_mac_msg(field, value, row_number),
            )

    for field in ("ADMIN_IPV4", "BMC_IPV4", "IB_IPV4"):
        value = row.get(field, "")
        if value and not is_valid_ipv4(value):
            record_error(
                errors,
                logger,
                msg.pxe_mapping_invalid_ip_field_msg(
                    field, value, row_number
                ),
            )

    for field in ("IB_IPV6", "ADMIN_IPV6", "BMC_IPV6"):
        value = row.get(field, "")
        if value and not is_valid_ipv6(value):
            record_error(
                errors,
                logger,
                msg.pxe_mapping_invalid_ipv6_msg(field, value, row_number),
            )


def _validate_names(
    row_number: int,
    row: dict[str, str],
    dns_enabled: bool,
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate host, logical-group, and functional-group naming contracts."""
    hostname = row.get("HOSTNAME", "")
    if hostname and not HOSTNAME_PATTERN.fullmatch(hostname):
        record_error(
            errors,
            logger,
            msg.pxe_mapping_invalid_hostname_msg(hostname, row_number),
        )
    elif dns_enabled and hostname:
        # When DNS is enabled, allow both nid format and custom hostname format
        # Custom hostnames are any valid hostname (already validated by HOSTNAME_PATTERN above)
        # Since we already validated HOSTNAME_PATTERN above, all valid hostnames are allowed
        pass

    group_name = row.get("GROUP_NAME", "")
    if group_name and not GROUP_PATTERN.fullmatch(group_name):
        record_error(
            errors,
            logger,
            msg.pxe_mapping_invalid_group_msg(group_name, row_number),
        )

    functional_group = row.get("FUNCTIONAL_GROUP_NAME", "")
    if functional_group and not FUNCTIONAL_GROUP_PATTERN.fullmatch(
        functional_group
    ):
        record_error(
            errors,
            logger,
            msg.pxe_mapping_invalid_functional_group_msg(
                functional_group, row_number
            ),
        )
    elif functional_group.lower().startswith("baseos_"):
        record_error(
            errors,
            logger,
            msg.pxe_mapping_unsupported_functional_group_msg(
                functional_group, row_number
            ),
        )
    elif functional_group and is_flexible_group(functional_group):
        if not is_valid_flexible_group_name(functional_group):
            record_error(
                errors,
                logger,
                msg.pxe_mapping_flexible_group_name_rule_msg(
                    functional_group, row_number
                ),
            )
    elif functional_group and not ARCHITECTURE_PATTERN.search(functional_group):
        record_error(
            errors,
            logger,
            msg.pxe_mapping_functional_group_architecture_msg(
                functional_group, row_number
            ),
        )
    elif functional_group and functional_group.lower().startswith(
        CATALOG_MANAGED_PREFIXES
    ):
        identity = _functional_group_identity(functional_group)
        if identity is not None and identity[1] is None:
            record_error(
                errors,
                logger,
                msg.pxe_mapping_missing_os_version_msg(
                    functional_group, row_number
                ),
            )


def _validate_ib_pair(
    row_number: int,
    row: dict[str, str],
    errors: list[str],
    logger: Logger | None,
    ib_addr_mode: str = "",
) -> None:
    """Require the InfiniBand addresses of the stack on a row that has an IB_NIC_NAME.

    The check is per row and only starts at IB_NIC_NAME:
    - IB_NIC_NAME empty: no address is required. An address without a NIC name is an
      error (it would be silently dropped).
    - IB_NIC_NAME set: ib_addr_mode dual-stack needs IB_IPV4 and IB_IPV6; ipv6-only needs
      IB_IPV6; ipv4-only, or no ib_addr_mode (the default), needs IB_IPV4.
    """
    has_nic = bool(row.get("IB_NIC_NAME", ""))
    if not has_nic:
        if row.get("IB_IPV4", ""):
            record_error(errors, logger, msg.pxe_mapping_ib_ipv4_without_nic_msg(row_number))
        if row.get("IB_IPV6", ""):
            record_error(errors, logger, msg.pxe_mapping_ib_ipv6_without_nic_msg(row_number))
        return
    for column in IB_REQUIRED_ADDRESSES.get(ib_addr_mode, IB_REQUIRED_ADDRESSES[""]):
        if not row.get(column, ""):
            record_error(
                errors, logger,
                msg.pxe_mapping_ib_address_required_msg(row_number, column, ib_addr_mode),
            )


def _validate_ib_nic_name(
    row_number: int,
    row: dict[str, str],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate the InfiniBand device formats supported by cloud-init."""
    nic_name = row.get("IB_NIC_NAME", "")
    if nic_name and not IB_NIC_NAME_PATTERN.fullmatch(nic_name):
        record_error(
            errors,
            logger,
            msg.pxe_mapping_invalid_ib_nic_name_msg(nic_name, row_number),
        )


def _validate_group_assignments(
    rows: list[tuple[int, dict[str, str]]],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Reject mixed logical groups except the supported service/Slurm pair."""
    group_assignments: dict[str, set[str]] = {}
    for _, row in rows:
        group_name = row.get("GROUP_NAME", "")
        functional_group = row.get("FUNCTIONAL_GROUP_NAME", "")
        if group_name and functional_group:
            group_assignments.setdefault(group_name, set()).add(
                functional_group
            )

    for group_name, functional_groups in sorted(group_assignments.items()):
        if len(functional_groups) <= 1:
            continue

        identities = [
            _functional_group_identity(functional_group)
            for functional_group in functional_groups
        ]
        normalized_roles = {
            identity[0] for identity in identities if identity is not None
        }
        supported_slurm_topology = all(
            identity is not None for identity in identities
        ) and normalized_roles == {"service_kube_node", "slurm_node"}
        if supported_slurm_topology:
            continue

        record_error(
            errors,
            logger,
            msg.pxe_mapping_conflicting_group_msg(
                group_name, sorted(functional_groups)
            ),
        )


def _functional_group_architecture(functional_group: str) -> str | None:
    """Return a supported architecture suffix from a functional-group name."""
    match = ARCHITECTURE_PATTERN.search(functional_group)
    return match.group(1) if match else None


def _functional_group_identity(
    functional_group: str,
) -> tuple[str, str | None, str] | None:
    """Return normalized role, optional OS/version, and architecture."""
    architecture = _functional_group_architecture(functional_group)
    if architecture is None:
        return None

    role = functional_group[: -(len(architecture) + 1)]
    os_version_match = OS_VERSION_SUFFIX_PATTERN.search(role)
    os_version = None
    if os_version_match:
        os_version = os_version_match.group(0).removeprefix("_")
        role = role[: os_version_match.start()]
    return role, os_version, architecture


def _validate_slurm_compiler_architecture(
    rows: list[tuple[int, dict[str, str]]],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Ensure login compiler architectures can serve mapped Slurm workers."""
    slurm_architectures = {
        architecture
        for _, row in rows
        if row.get("FUNCTIONAL_GROUP_NAME", "").startswith("slurm_node_")
        if (
            architecture := _functional_group_architecture(
                row.get("FUNCTIONAL_GROUP_NAME", "")
            )
        )
    }
    compiler_architectures = {
        architecture
        for _, row in rows
        if row.get("FUNCTIONAL_GROUP_NAME", "").startswith(
            "login_compiler_node_"
        )
        if (
            architecture := _functional_group_architecture(
                row.get("FUNCTIONAL_GROUP_NAME", "")
            )
        )
    }
    incompatible = compiler_architectures - slurm_architectures
    if slurm_architectures and compiler_architectures and incompatible:
        record_error(
            errors,
            logger,
            msg.pxe_mapping_architecture_mismatch_msg(
                sorted(slurm_architectures), sorted(compiler_architectures)
            ),
        )


def _resolve_catalog_path(
    config_data: dict[str, Any], input_project_dir: str
) -> str:
    """Resolve the active catalog path using the production precedence."""
    del input_project_dir
    configured_path = config_data.get("catalog_file_path")
    environment_path = os.getenv("CATALOG_FILE_PATH", "")
    omnia_data_path = os.getenv("OMNIA_DATA_PATH", "") or "/opt/omnia"
    candidate = configured_path or environment_path or os.path.join(
        omnia_data_path, "catalog", "catalog_rhel.json"
    )
    return os.path.realpath(candidate)


def _load_catalog_functional_groups(
    catalog_path: str,
) -> tuple[set[str], str | None]:
    """Return functional-layer names and any catalog read error."""
    if not os.path.isfile(catalog_path):
        return set(), "file does not exist"
    try:
        with open(catalog_path, "r", encoding="utf-8") as catalog_file:
            data = json.load(catalog_file)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return set(), str(exc)

    if not isinstance(data, dict):
        return set(), "root must be a JSON object"
    catalog = data.get("catalog")
    if not isinstance(catalog, dict):
        return set(), "catalog must be a JSON object"
    layers = catalog.get("functionallayer")
    if not isinstance(layers, list):
        return set(), "catalog.functionallayer must be an array"
    functional_groups = {
        layer["name"].strip()
        for layer in layers
        if isinstance(layer, dict)
        and isinstance(layer.get("name"), str)
        and layer["name"].strip()
    }
    if not functional_groups:
        return set(), "catalog.functionallayer has no named entries"
    return functional_groups, None


def _catalog_matches(
    functional_group: str, catalog_functional_groups: set[str]
) -> bool:
    """Match role/architecture and any explicit mapping OS/version."""
    mapping_identity = _functional_group_identity(functional_group)
    if mapping_identity is None:
        return False

    mapping_role, mapping_os_version, mapping_architecture = mapping_identity
    for catalog_group in catalog_functional_groups:
        catalog_identity = _functional_group_identity(catalog_group)
        if catalog_identity is None:
            continue
        catalog_role, catalog_os_version, catalog_architecture = (
            catalog_identity
        )
        if (
            mapping_role != catalog_role
            or mapping_architecture != catalog_architecture
        ):
            continue
        if mapping_os_version == catalog_os_version:
            return True
    return False


CATALOG_MANAGED_NON_FG_PREFIXES = (
    "service_kube_",
    "slurm_",
    "login_node_",
    "login_compiler_node_",
    "os_",
)


def _validate_catalog_functional_groups(
    rows: list[tuple[int, dict[str, str]]],
    config_data: dict[str, Any],
    input_project_dir: str,
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Validate mapping groups against the active catalog and hybrid rules."""
    catalog_path = _resolve_catalog_path(config_data, input_project_dir)
    catalog_functional_groups, catalog_error = (
        _load_catalog_functional_groups(catalog_path)
    )
    if catalog_error:
        catalog_functional_groups = set()

    # Predefined catalog-managed groups (service_kube_, slurm_, login_, os_)
    if catalog_functional_groups:
        for row_number, row in rows:
            functional_group = row.get("FUNCTIONAL_GROUP_NAME", "")
            if functional_group.lower().startswith(CATALOG_MANAGED_NON_FG_PREFIXES):
                if not _catalog_matches(functional_group, catalog_functional_groups):
                    record_error(
                        errors,
                        logger,
                        msg.pxe_mapping_unknown_catalog_group_msg(
                            functional_group, row_number, catalog_path
                        ),
                    )

    # Flexible groups (fg_*)
    mapped_fg_groups: set[str] = set()
    mapped_fg_rows: dict[str, int] = {}
    for row_number, row in rows:
        functional_group = row.get("FUNCTIONAL_GROUP_NAME", "")
        if is_flexible_group(functional_group):
            mapped_fg_groups.add(functional_group)
            if functional_group not in mapped_fg_rows:
                mapped_fg_rows[functional_group] = row_number

    if not mapped_fg_groups:
        return

    # Load functional_group_config.yml if present
    fg_config_path = os.path.join(input_project_dir, "functional_group_config.yml")
    fg_config_data: dict[str, Any] = {}
    if os.path.isfile(fg_config_path):
        try:
            with open(fg_config_path, "r", encoding="utf-8") as f:
                loaded = yaml.safe_load(f)
                if isinstance(loaded, dict):
                    fg_config_data = loaded
        except (OSError, UnicodeError, yaml.YAMLError):
            pass

    bs_path = resolve_build_status_path(config_data, input_project_dir)

    resolver = HybridGroupResolver(
        catalog_functional_groups=catalog_functional_groups,
        mapping_groups=mapped_fg_groups,
        functional_group_config=fg_config_data,
        build_status=bs_path,
    )

    # 1. Check combined 10-group limit across catalog-defined and hybrid flexible groups
    total_fg_count = resolver.total_flexible_group_count()
    if total_fg_count > MAX_FLEXIBLE_GROUPS:
        err = msg.flexible_groups_limit_exceeded_msg(
            total_fg_count, MAX_FLEXIBLE_GROUPS
        )
        if err not in errors:
            record_error(errors, logger, err)

    # 2. Check each mapped flexible group
    for fg_name in sorted(mapped_fg_groups):
        row_num = mapped_fg_rows.get(fg_name)
        resolution = resolver.resolve_group(fg_name, row_num)
        if not resolution.is_catalog_defined:
            # Hybrid flexible group
            for err in resolution.errors:
                if err not in errors:
                    record_error(errors, logger, err)


def _load_ib_addr_mode(input_project_dir: str) -> str:
    """Load ib_addr_mode from network_spec.yml, defaulting to empty string."""
    network_spec_path = os.path.realpath(
        os.path.join(input_project_dir, "network_spec.yml")
    )
    if not os.path.isfile(network_spec_path):
        return ""
    try:
        with open(network_spec_path, "r", encoding="utf-8") as network_file:
            network_data = yaml.safe_load(network_file)
    except (OSError, UnicodeError, yaml.YAMLError):
        return ""
    if not isinstance(network_data, dict):
        return ""
    for entry in network_data.get("Networks", []):
        if not isinstance(entry, dict):
            continue
        ib_config = entry.get("ib_network")
        if isinstance(ib_config, dict):
            return ib_config.get("ib_addr_mode", "")
    return ""


def _load_ib_ipv6_prefix(
    input_project_dir: str,
) -> ipaddress.IPv6Network | None:
    """Load the approved IB IPv6 prefix from network_spec.yml."""
    network_spec_path = os.path.realpath(
        os.path.join(input_project_dir, "network_spec.yml")
    )
    if not os.path.isfile(network_spec_path):
        return None
    try:
        with open(network_spec_path, "r", encoding="utf-8") as network_file:
            network_data = yaml.safe_load(network_file)
    except (OSError, UnicodeError, yaml.YAMLError):
        return None
    if not isinstance(network_data, dict):
        return None
    for entry in network_data.get("Networks", []):
        if not isinstance(entry, dict):
            continue
        ib_config = entry.get("ib_network")
        if isinstance(ib_config, dict):
            ipv6_subnet = str(ib_config.get("ipv6_subnet", "") or "").strip()
            ipv6_bits = str(ib_config.get("ipv6_netmask_bits", "") or "").strip()
            if ipv6_subnet and ipv6_bits:
                try:
                    return ipaddress.IPv6Network(
                        f"{ipv6_subnet}/{ipv6_bits}", strict=False
                    )
                except (ValueError, TypeError):
                    return None
    return None


def _validate_ib_ipv6_subnet(
    rows: list[tuple[int, dict[str, str]]],
    input_project_dir: str,
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Reject IB_IPV6 addresses that fall outside the approved prefix."""
    prefix = _load_ib_ipv6_prefix(input_project_dir)
    if prefix is None:
        return
    for row_number, row in rows:
        ib_ipv6 = row.get("IB_IPV6", "").strip()
        if not ib_ipv6:
            continue
        try:
            addr = ipaddress.IPv6Address(ib_ipv6)
        except ValueError:
            continue  # format error already caught by _validate_addresses
        if addr not in prefix:
            record_error(
                errors,
                logger,
                msg.pxe_mapping_ib_ipv6_outside_prefix_msg(
                    ib_ipv6, row_number, str(prefix)
                ),
            )


def _is_global_or_ula(addr: ipaddress.IPv6Address) -> bool:
    """Return True if the IPv6 address is global unicast or unique-local.

    Python's ipaddress considers multicast ``is_global=True``, so we
    explicitly exclude multicast, link-local, loopback, and unspecified.
    """
    if addr.is_multicast or addr.is_link_local or addr.is_loopback or addr.is_unspecified:
        return False
    # Global unicast (2000::/3) or unique-local (fc00::/7).
    return addr.is_global or addr.is_private


def _load_admin_ipv6_config(
    input_project_dir: str,
) -> dict:
    """Load admin IPv6 configuration from network_spec.yml.

    Returns a dict with keys: admin_addr_mode, ipv6_prefix (IPv6Network or
    None), primary_oim_admin_ipv6 (str or "") and ipv6_router (str or "").
    """
    result = {
        "admin_addr_mode": "",
        "ipv6_prefix": None,
        "primary_oim_admin_ipv6": "",
        "ipv6_router": "",
        "additional_subnets": [],
    }
    network_spec_path = os.path.realpath(
        os.path.join(input_project_dir, "network_spec.yml")
    )
    if not os.path.isfile(network_spec_path):
        return result
    try:
        with open(network_spec_path, "r", encoding="utf-8") as network_file:
            network_data = yaml.safe_load(network_file)
    except (OSError, UnicodeError, yaml.YAMLError):
        return result
    if not isinstance(network_data, dict):
        return result
    for entry in network_data.get("Networks", []):
        if not isinstance(entry, dict):
            continue
        admin_config = entry.get("admin_network")
        if not isinstance(admin_config, dict):
            continue
        result["admin_addr_mode"] = admin_config.get("admin_addr_mode", "")
        result["ipv6_router"] = str(admin_config.get("ipv6_router", "") or "").strip()
        result["primary_oim_admin_ipv6"] = str(
            admin_config.get("primary_oim_admin_ipv6", "") or ""
        ).strip()
        ipv6_subnet = str(
            admin_config.get("ipv6_subnet", "") or ""
        ).strip()
        ipv6_bits = str(
            admin_config.get("ipv6_netmask_bits", "") or ""
        ).strip()
        if ipv6_subnet and ipv6_bits:
            try:
                result["ipv6_prefix"] = ipaddress.IPv6Network(
                    f"{ipv6_subnet}/{ipv6_bits}", strict=False
                )
            except (ValueError, TypeError):
                pass
        result["additional_subnets"] = _load_additional_subnets(admin_config)
        break
    return result


def _load_additional_subnets(admin_config: dict) -> list[dict]:
    """Return label, IPv4 network, IPv6 prefix and router of each additional subnet."""
    entries = admin_config.get("additional_subnets", [])
    subnets = []
    for index, entry in enumerate(entries if isinstance(entries, list) else []):
        network = network_from_config(entry) if isinstance(entry, dict) else None
        if network is None:
            continue
        prefix = None
        subnet = str(entry.get("ipv6_subnet", "") or "").strip()
        bits = str(entry.get("ipv6_netmask_bits", "") or "").strip()
        if subnet and bits:
            try:
                prefix = ipaddress.IPv6Network(f"{subnet}/{bits}", strict=False)
            except (ValueError, TypeError):
                pass
        subnets.append({
            "label": f"admin_network.additional_subnets[{index}]",
            "network": network,
            "ipv6_prefix": prefix,
            "ipv6_router": str(entry.get("ipv6_router", "") or "").strip(),
        })
    return subnets


def _additional_subnet_of(
    admin_ipv4: str, subnets: list[dict]
) -> dict | None:
    """Return the additional subnet that contains ``admin_ipv4``, if any."""
    if not is_valid_ipv4(admin_ipv4):
        return None
    address = ipaddress.ip_address(admin_ipv4)
    return next((s for s in subnets if address in s["network"]), None)


def _canonical_ipv6(value: str) -> str:
    """Return the RFC 5952 form of an IPv6 value, or the value itself."""
    try:
        return str(ipaddress.IPv6Address(value))
    except ValueError:
        return value


def _validate_ipv6_cross_columns(
    rows: list[tuple[int, dict[str, str]]],
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Reject one IPv6 address used in two of ADMIN_IPV6, BMC_IPV6 and IB_IPV6."""
    owners: dict[str, tuple[str, int]] = {}
    for row_number, row in rows:
        for field in ("ADMIN_IPV6", "BMC_IPV6", "IB_IPV6"):
            value = row.get(field, "").strip()
            if not value or not is_valid_ipv6(value):
                continue
            key = _canonical_ipv6(value)
            if key in owners and owners[key][0] != field:
                other_field, other_row = owners[key]
                record_error(
                    errors, logger,
                    msg.pxe_mapping_bmc_ipv6_collision_msg(
                        value, row_number, f"{other_field} at mapping row {other_row}"
                    ) if field == "BMC_IPV6" or other_field == "BMC_IPV6"
                    else msg.pxe_mapping_duplicates_msg(f"{other_field}/{field}", [key]),
                )
            owners.setdefault(key, (field, row_number))


def _same_ipv6(address: ipaddress.IPv6Address, other: str) -> bool:
    """Return whether ``other`` is a valid IPv6 address equal to ``address``."""
    return bool(other) and is_valid_ipv6(other) and address == ipaddress.IPv6Address(other)


def _validate_bmc_ipv6(
    row_number: int,
    row: dict[str, str],
    reserved: tuple[str, str],
    errors: list[str],
    warnings: list[str] | None,
    logger: Logger | None,
) -> None:
    """Validate one BMC_IPV6 value (FR-1.5): class, collisions, IPv6-only notice."""
    bmc_ipv6 = row.get("BMC_IPV6", "").strip()
    try:
        bmc_addr = ipaddress.IPv6Address(bmc_ipv6)
    except ValueError:
        return  # format error already caught by _validate_addresses
    if not _is_global_or_ula(bmc_addr):
        record_error(
            errors, logger,
            msg.pxe_mapping_bmc_ipv6_not_global_or_ula_msg(bmc_ipv6, row_number),
        )
    for label, value in zip(("primary_oim_admin_ipv6", "ipv6_router"), reserved):
        if _same_ipv6(bmc_addr, value):
            record_error(
                errors, logger,
                msg.pxe_mapping_bmc_ipv6_collision_msg(bmc_ipv6, row_number, label),
            )
    if not row.get("BMC_IPV4", "").strip():
        notice = msg.pxe_mapping_bmc_ipv6_only_notice_msg(row.get("HOSTNAME", ""), row_number)
        if warnings is not None:
            warnings.append(notice)
        if logger:
            logger.warning(notice)


def _validate_admin_ipv6(
    rows: list[tuple[int, dict[str, str]]],
    input_project_dir: str,
    errors: list[str],
    logger: Logger | None,
    warnings: list[str] | None = None,
) -> None:
    """Validate ADMIN_IPV6 and BMC_IPV6 columns against the admin IPv6 config.

    Checks: mode rejection, every row declared in dual-stack (FR-1.2), prefix
    containment, OIM and router collisions, address class, and the BMC rules
    of FR-1.5.
    """
    cfg = _load_admin_ipv6_config(input_project_dir)
    admin_addr_mode = cfg["admin_addr_mode"]
    ipv6_prefix = cfg["ipv6_prefix"]
    oim_ipv6_str = cfg["primary_oim_admin_ipv6"]
    router_str = cfg["ipv6_router"]
    additional_subnets = cfg["additional_subnets"]
    missing_admin_ipv6: list[tuple[int, str]] = []
    missing_subnet_prefix: list[tuple[int, str, str, str]] = []

    # Canonicalize OIM IPv6 for collision comparison.
    oim_ipv6 = None
    if oim_ipv6_str:
        try:
            oim_ipv6 = ipaddress.IPv6Address(oim_ipv6_str)
        except ValueError:
            pass

    for row_number, row in rows:
        admin_ipv6 = row.get("ADMIN_IPV6", "").strip()
        bmc_ipv6 = row.get("BMC_IPV6", "").strip()
        hostname = row.get("HOSTNAME", "")

        # Reject ADMIN_IPV6 when mode is ipv4-only (also the default when absent).
        if admin_ipv6 and admin_addr_mode != "dual-stack":
            record_error(
                errors, logger,
                msg.pxe_mapping_admin_ipv6_in_ipv4_only_msg(row_number),
            )
            continue

        # The subnet of ADMIN_IPV4 decides the prefix and router (FR-11.1).
        admin_ipv4 = row.get("ADMIN_IPV4", "").strip()
        subnet = _additional_subnet_of(admin_ipv4, additional_subnets)
        row_prefix, row_router = ipv6_prefix, router_str
        router_source = "admin_network.ipv6_router"
        no_subnet_prefix = False
        if subnet:
            row_prefix, row_router = subnet["ipv6_prefix"], subnet["ipv6_router"]
            router_source = f"{subnet['label']}.ipv6_router"
            no_subnet_prefix = admin_addr_mode == "dual-stack" and row_prefix is None
            if no_subnet_prefix:
                missing_subnet_prefix.append(
                    (row_number, hostname, admin_ipv4, subnet["label"])
                )

        if admin_ipv6 and not no_subnet_prefix:
            try:
                addr = ipaddress.IPv6Address(admin_ipv6)
            except ValueError:
                continue  # format error already caught by _validate_addresses

            # Address class: must be global unicast or unique-local.
            if not _is_global_or_ula(addr):
                record_error(
                    errors, logger,
                    msg.pxe_mapping_admin_ipv6_not_global_or_ula_msg(
                        admin_ipv6, row_number
                    ),
                )

            # Prefix containment.
            if row_prefix and addr not in row_prefix:
                record_error(
                    errors, logger,
                    msg.pxe_mapping_additional_ipv6_outside_prefix_msg(
                        admin_ipv6, row_number, hostname, admin_ipv4,
                        subnet["label"], str(row_prefix),
                    ) if subnet else msg.pxe_mapping_admin_ipv6_outside_prefix_msg(
                        admin_ipv6, row_number, str(row_prefix)
                    ),
                )

            # Router collision.
            if _same_ipv6(addr, row_router):
                record_error(
                    errors, logger,
                    msg.pxe_mapping_admin_ipv6_equals_router_msg(
                        admin_ipv6, row_number, router_source
                    ),
                )

            # OIM collision.
            if oim_ipv6 and addr == oim_ipv6:
                record_error(
                    errors, logger,
                    msg.pxe_mapping_admin_ipv6_equals_oim_msg(
                        admin_ipv6, row_number, oim_ipv6_str
                    ),
                )

        # Strict dual-stack: every row declares its admin IPv6 (FR-1.2).
        if not admin_ipv6 and admin_addr_mode == "dual-stack" and not no_subnet_prefix:
            missing_admin_ipv6.append((row_number, hostname))

        if bmc_ipv6:
            _validate_bmc_ipv6(
                row_number, row, (oim_ipv6_str, router_str), errors, warnings, logger
            )

    if missing_subnet_prefix:
        record_error(
            errors, logger,
            msg.pxe_mapping_additional_ipv6_prefix_missing_msg(missing_subnet_prefix),
        )
    if missing_admin_ipv6:
        record_error(
            errors, logger,
            msg.pxe_mapping_admin_ipv6_required_msg(missing_admin_ipv6),
        )


def _load_admin_networks(
    input_project_dir: str,
) -> list[ipaddress.IPv4Network]:
    """Load every primary and additional admin subnet from network_spec.yml."""
    network_spec_path = os.path.realpath(
        os.path.join(input_project_dir, "network_spec.yml")
    )
    if not os.path.isfile(network_spec_path):
        return []
    try:
        with open(network_spec_path, "r", encoding="utf-8") as network_file:
            network_data = yaml.safe_load(network_file)
    except (OSError, UnicodeError, yaml.YAMLError):
        return []
    if not isinstance(network_data, dict):
        return []

    admin_networks = []
    network_entries = network_data.get("Networks", [])
    if not isinstance(network_entries, list):
        return admin_networks
    for entry in network_entries:
        if not isinstance(entry, dict):
            continue
        admin_config = entry.get("admin_network")
        if not isinstance(admin_config, dict):
            continue
        primary_network = network_from_config(admin_config)
        if primary_network:
            admin_networks.append(primary_network)
        additional_subnets = admin_config.get("additional_subnets", [])
        if not isinstance(additional_subnets, list):
            continue
        for subnet in additional_subnets:
            if not isinstance(subnet, dict):
                continue
            additional_network = network_from_config(subnet)
            if additional_network:
                admin_networks.append(additional_network)
    return admin_networks


def _validate_admin_subnet_membership(
    rows: list[tuple[int, dict[str, str]]],
    input_project_dir: str,
    errors: list[str],
    logger: Logger | None,
) -> None:
    """Require every valid mapped ADMIN_IPV4 to belong to an admin subnet."""
    admin_networks = _load_admin_networks(input_project_dir)
    if not admin_networks:
        return
    for _, row in rows:
        address = row.get("ADMIN_IPV4", "")
        if not is_valid_ipv4(address):
            continue
        parsed_address = ipaddress.ip_address(address)
        if not any(parsed_address in network for network in admin_networks):
            record_error(
                errors,
                logger,
                msg.mapping_ip_outside_subnets_msg(
                    address, [str(network) for network in admin_networks]
                ),
            )


def _mapping_file_error(path: str) -> str | None:
    """Return an error if the file is missing, not a CSV, or not safely owned/moded."""
    if not os.path.isfile(path):
        return msg.pxe_mapping_not_found_msg(path)
    if not path.lower().endswith(".csv"):
        return msg.pxe_mapping_not_csv_msg(path)
    try:
        file_stat = os.stat(path)
    except OSError as exc:
        return msg.pxe_mapping_read_failed_msg(path, str(exc))
    if file_stat.st_uid not in (0, os.geteuid()):
        return msg.pxe_mapping_untrusted_owner_msg(path, file_stat.st_uid)
    if file_stat.st_mode & INSECURE_MODE_BITS:
        return msg.pxe_mapping_insecure_permissions_msg(
            path, stat.S_IMODE(file_stat.st_mode)
        )
    return None


def validate(
    config_data: dict[str, Any],
    input_project_dir: str,
    logger: Logger | None = None,
    warnings: list[str] | None = None,
) -> list[str]:
    """Validate the resolved PXE mapping file and its cross-file contracts.

    Columns are located by name; deprecated column names are accepted with a
    warning appended to ``warnings``.
    """
    errors: list[str] = []
    path = resolve_mapping_path(config_data, input_project_dir)
    path_error = _mapping_file_error(path)
    if path_error:
        record_error(errors, logger, path_error)
        return errors

    try:
        raw_header, header, raw_rows = read_mapping(path)
    except (csv.Error, OSError, UnicodeError) as exc:
        record_error(
            errors,
            logger,
            msg.pxe_mapping_read_failed_msg(path, str(exc)),
        )
        return errors

    if not header:
        record_error(errors, logger, msg.pxe_mapping_empty_msg(path))
        return errors

    if not _validate_header(raw_header, header, path, errors, warnings, logger):
        return errors

    if not raw_rows:
        record_error(errors, logger, msg.pxe_mapping_empty_msg(path))
        return errors

    ib_addr_mode = _load_ib_addr_mode(input_project_dir)
    rows = _mapping_rows(header, raw_rows, path, errors, logger)
    for row_number, row in rows:
        _validate_required_values(row_number, row, errors, logger)
        _validate_optional_tags(row_number, row, errors, logger)
        _validate_addresses(row_number, row, errors, logger)
        _validate_names(
            row_number,
            row,
            config_data.get("dns_enabled") is True,
            errors,
            logger,
        )
        _validate_ib_pair(row_number, row, errors, logger, ib_addr_mode)
        _validate_ib_nic_name(row_number, row, errors, logger)

    _validate_unique_values(rows, errors, logger)
    _validate_group_assignments(rows, errors, logger)
    _validate_slurm_compiler_architecture(rows, errors, logger)
    _validate_catalog_functional_groups(
        rows, config_data, input_project_dir, errors, logger
    )
    _validate_admin_subnet_membership(
        rows, input_project_dir, errors, logger
    )
    _validate_ib_ipv6_subnet(rows, input_project_dir, errors, logger)
    _validate_ipv6_cross_columns(rows, errors, logger)
    _validate_admin_ipv6(rows, input_project_dir, errors, logger, warnings)
    return errors
