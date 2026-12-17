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
"""Central JSON Schema and L2 validation dispatch for Orchestrator."""

from __future__ import annotations

import re
from logging import Logger
from typing import Any

from jsonschema import FormatChecker
from jsonschema.exceptions import SchemaError
from jsonschema.validators import validator_for

from ..messages import orchestrator_messages as msg
from ..validators import (
    additional_cloud_init_validator,
    functional_group_config_validator,
    ib_ipv6_allocation_validator,
    network_spec_validator,
    omnia_config_validator,
    orchestrator_config_validator,
    pxe_mapping_validator,
    security_config_validator,
    storage_config_validator,
)


def _schema_error_path(file_label: str, validation_error: Any) -> str:
    """Return a readable dotted path for a JSON Schema validation error."""
    path = ".".join(str(part) for part in validation_error.absolute_path)
    return f"{file_label}.{path}" if path else file_label


def _local_storage_entry_name(data: Any, validation_error: Any) -> str:
    """Return the name of the local_storage entry a schema error points into, or ""."""
    parts = list(validation_error.absolute_path)
    if len(parts) < 2 or parts[0] != "local_storage" or not isinstance(parts[1], int):
        return ""
    entries = data.get("local_storage") if isinstance(data, dict) else None
    if not isinstance(entries, list) or parts[1] >= len(entries):
        return ""
    entry = entries[parts[1]]
    name = entry.get("name") if isinstance(entry, dict) else None
    if isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name):
        return name
    return ""


def schema(
    data: Any,
    schema_definition: dict[str, Any],
    file_label: str,
    logger: Logger,
) -> list[str]:
    """Validate parsed input against its declared JSON Schema.

    Args:
        data: Parsed YAML or JSON content.
        schema_definition: JSON Schema document.
        file_label: User-facing source filename.
        logger: Validation logger.

    Returns:
        JSON Schema errors, or an empty list for valid input.
    """
    errors: list[str] = []
    try:
        validator_class = validator_for(schema_definition)
        validator_class.check_schema(schema_definition)
    except SchemaError as exc:
        error = msg.invalid_schema_msg(file_label, exc.message)
        errors.append(error)
        logger.error(error)
        return errors

    validator = validator_class(
        schema_definition,
        format_checker=FormatChecker(),
    )
    validation_errors = sorted(
        validator.iter_errors(data),
        key=lambda item: [str(part) for part in item.absolute_path],
    )
    for validation_error in validation_errors:
        path = _schema_error_path(file_label, validation_error)
        error = msg.schema_validation_msg(path, validation_error.message)
        if (
            validation_error.validator == "additionalProperties"
            and "'etcd_on_local_disk'" in validation_error.message
        ):
            error = f"{error} {msg.ETCD_ON_LOCAL_DISK_REMOVED_MSG}"
        entry_name = _local_storage_entry_name(data, validation_error)
        if entry_name:
            error = f"{error} {msg.local_storage_entry_suffix_msg(entry_name)}"
        errors.append(error)
        logger.error(error)
    return errors


def logic(
    config_data: dict[str, Any],
    input_project_dir: str,
    logger: Logger | None = None,
) -> list[str]:
    """Dispatch Orchestrator configuration L2 validation.

    Args:
        config_data: Parsed ``orchestrator_config.yml`` data.
        input_project_dir: Current project input directory.
        logger: Optional validation logger.

    Returns:
        L2 validation errors.
    """
    return orchestrator_config_validator.validate(
        config_data, input_project_dir, logger
    )


def logic_network(
    network_data: dict[str, Any],
    logger: Logger | None = None,
    warnings: list[str] | None = None,
) -> list[str]:
    """Dispatch network specification L2 validation.

    Args:
        network_data: Parsed ``network_spec.yml`` data.
        logger: Optional validation logger.
        warnings: Optional list that receives deprecation warnings.

    Returns:
        L2 validation errors.
    """
    return network_spec_validator.validate(network_data, logger, warnings)


def logic_omnia(
    config_data: Any,
    input_project_dir: str,
    logger: Logger | None = None,
    file_statuses: dict[str, bool] | None = None,
    auxiliary_errors: list[str] | None = None,
) -> list[str]:
    """Dispatch ``omnia_config.yml`` L2 validation.

    Args:
        config_data: Parsed ``omnia_config.yml`` data.
        input_project_dir: Current project input directory.
        logger: Optional validation logger.

    Returns:
        L2 validation errors.
    """
    return omnia_config_validator.validate(
        config_data,
        input_project_dir,
        logger,
        file_statuses,
        auxiliary_errors,
    )


def logic_pxe_mapping(
    config_data: dict[str, Any],
    input_project_dir: str,
    logger: Logger | None = None,
    warnings: list[str] | None = None,
) -> list[str]:
    """Dispatch PXE mapping L2 validation."""
    return pxe_mapping_validator.validate(
        config_data, input_project_dir, logger, warnings
    )


def logic_additional_cloud_init(
    config_data: dict[str, Any],
    input_project_dir: str,
    logger: Logger | None = None,
) -> list[str]:
    """Dispatch additional cloud-init L2 validation."""
    return additional_cloud_init_validator.validate(
        config_data, input_project_dir, logger
    )


def logic_security(
    config_data: Any,
    logger: Logger | None = None,
) -> list[str]:
    """Dispatch ``security_config.yml`` L2 validation."""
    return security_config_validator.validate(config_data, logger)


def logic_storage(
    config_data: Any,
    orchestrator_data: dict[str, Any],
    omnia_data: dict[str, Any],
    input_project_dir: str,
    logger: Logger | None = None,
) -> list[str]:
    """Dispatch ``storage_config.yml`` L2 validation."""
    return storage_config_validator.validate(
        config_data,
        orchestrator_data,
        omnia_data,
        input_project_dir,
        logger,
    )


def logic_functional_group(
    config_data: Any,
    orchestrator_data: dict[str, Any],
    input_project_dir: str,
    logger: Logger | None = None,
) -> list[str]:
    """Dispatch ``functional_group_config.yml`` L2 validation.

    Args:
        config_data: Parsed ``functional_group_config.yml`` data.
        orchestrator_data: Parsed ``orchestrator_config.yml`` data.
        input_project_dir: Current project input directory.
        logger: Optional validation logger.

    Returns:
        L2 validation errors.
    """
    return functional_group_config_validator.validate(
        config_data,
        orchestrator_data,
        input_project_dir,
        logger,
    )


def schema_ib_ipv6_allocation(
    data: dict[str, Any],
    logger: Logger | None = None,
) -> list[str]:
    """Dispatch L1 (JSON Schema) validation of an IPoIB allocation export.

    The export is not one of the project input files; this is the entry point
    for tools that validate an export, such as the IPoIB benchmarks.

    Args:
        data: Parsed allocation export.
        logger: Optional validation logger.

    Returns:
        L1 validation errors.
    """
    return ib_ipv6_allocation_validator.validate_schema(data, logger)


def logic_ib_ipv6_allocation(
    data: dict[str, Any],
    logger: Logger | None = None,
) -> list[str]:
    """Dispatch L2 (semantic) validation of an IPoIB allocation export.

    Args:
        data: Parsed allocation export that passed L1.
        logger: Optional validation logger.

    Returns:
        L2 validation errors.
    """
    return ib_ipv6_allocation_validator.validate_semantic(data, logger)
