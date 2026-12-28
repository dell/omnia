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

"""Consolidated NFS-based implementation for input directory and configuration management."""

import os
import re
from pathlib import Path
from typing import Optional, Tuple

import yaml

from api.logging_utils import log_secure_info
from core.build_image.exceptions import InventoryHostConflictError, InventoryHostInvalidError
from core.build_image.repositories import BuildStreamConfigRepository
from core.build_image.value_objects import InventoryHost

# ER-BSM-006 FR-8.1 (ER-IMG-001 FR-7.1): image_build_config.yml names the aarch64
# build host aarch64_inventory_host; the old name is accepted for this release.
AARCH64_HOST_FIELD = "aarch64_inventory_host"
AARCH64_HOST_ALIAS = "aarch64_inventory_host_ip"
IMAGE_BUILD_CONFIG_FILE = "image_build_config.yml"


def resolve_aarch64_inventory_host(config: dict) -> Tuple[str, str]:
    """Return (value, deprecation warning) of the aarch64 inventory host.

    ``aarch64_inventory_host`` is read first; ``aarch64_inventory_host_ip`` is
    accepted with a warning naming the new field. The value (hostname, IPv4 or
    IPv6) is passed on without an IPv4-only check.

    Raises:
        InventoryHostConflictError: When both fields are set with different values.
    """
    new = str(config.get(AARCH64_HOST_FIELD) or "").strip()
    old = str(config.get(AARCH64_HOST_ALIAS) or "").strip()
    if new and old and new != old:
        raise InventoryHostConflictError(
            f"Conflicting values: {IMAGE_BUILD_CONFIG_FILE} sets both "
            f"{AARCH64_HOST_FIELD} '{new}' and "
            f"{AARCH64_HOST_ALIAS} '{old}' with different values. Keep only "
            f"{AARCH64_HOST_FIELD}; {AARCH64_HOST_ALIAS} is its deprecated name."
        )
    if new:
        return new, ""
    if old:
        return old, (
            f"{AARCH64_HOST_ALIAS} is deprecated; {AARCH64_HOST_FIELD} replaces it. "
            f"Rename the field in {IMAGE_BUILD_CONFIG_FILE}."
        )
    return "", ""


def _get_omnia_data_path() -> str:
    """Read OMNIA_DATA_PATH from environment (sourced from omnia.env).

    Returns:
        OMNIA_DATA_PATH value, defaults to '/opt/omnia'.
    """
    return os.environ.get("OMNIA_DATA_PATH", "/opt/omnia")


def _get_omnia_project_name() -> str:
    """Read OMNIA_PROJECT_NAME from environment (sourced from omnia.env).

    Validates the value is a single safe path segment to prevent
    path-traversal via crafted environment values.

    Returns:
        OMNIA_PROJECT_NAME value, defaults to 'project_default'.

    Raises:
        ValueError: If the project name contains path separators or
            traversal components.
    """
    project_name = os.environ.get("OMNIA_PROJECT_NAME", "project_default")
    if (
        not project_name
        or project_name in ('.', '..')
        or os.path.basename(project_name) != project_name
        or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,254}', project_name)
    ):
        raise ValueError("OMNIA_PROJECT_NAME is not a valid single-segment name")
    return project_name


def _build_repo_manager_input_dir() -> str:
    """Construct the repo_manager domain input directory path.

    Path: <OMNIA_DATA_PATH>/repo_manager/input/<OMNIA_PROJECT_NAME>/
    """
    return f"{_get_omnia_data_path()}/repo_manager/input/{_get_omnia_project_name()}/"


DEFAULT_PLAYBOOK_INPUT_DIR = _build_repo_manager_input_dir()


class NfsInputRepository(BuildStreamConfigRepository):
    """Consolidated NFS repository for input directory and configuration management.

    This repository combines functionality for:
    - Input directory path management
    - Configuration file reading

    With domain segregation (Omnia 2.3+), input paths are constructed from
    OMNIA_DATA_PATH and OMNIA_PROJECT_NAME environment variables (sourced
    from omnia.env) rather than from a monolithic /opt/omnia/input/ directory.
    """

    def __init__(
        self,
        config_file_path: Optional[str] = None,
        playbook_input_dir: str = DEFAULT_PLAYBOOK_INPUT_DIR,
    ):
        """Initialize repository with consolidated paths.

        Args:
            config_file_path: Full path to image_build_config.yml, which names the
                             aarch64 build host.  If None, constructed from
                             OMNIA_DATA_PATH / OMNIA_PROJECT_NAME.
            playbook_input_dir: Destination path for image_build_manager domain input.
        """
        # Initialize configuration paths
        if config_file_path is None:
            data_path = _get_omnia_data_path()
            project = _get_omnia_project_name()
            config_file_path = (
                f"{data_path}/image_build_manager/input/{project}/{IMAGE_BUILD_CONFIG_FILE}"
            )
        self._config_file_path = Path(config_file_path)

        # Initialize input directory paths
        self._playbook_input_dir = Path(playbook_input_dir)

    # === Configuration Methods ===

    def get_aarch64_inv_host(self, job_id: str) -> Optional[InventoryHost]:
        """Retrieve the aarch64 inventory host from image_build_config.yml.

        Reads ``aarch64_inventory_host`` first and ``aarch64_inventory_host_ip``
        as a deprecated alias (ER-BSM-006 FR-8.1).

        Args:
            job_id: Job identifier.

        Returns:
            Inventory host (hostname, IPv4 or IPv6) or None if not configured.

        Raises:
            InventoryHostConflictError: If both field names are set with different values.
            InventoryHostInvalidError: If the configured value is not a valid host.
        """
        config_path = self._config_file_path

        if not config_path.exists():
            log_secure_info(
                'warning', f"{config_path.name} not found at {config_path} (job {job_id})")
            return None

        try:
            with open(config_path, "r", encoding="utf-8") as f:
                config = yaml.safe_load(f)
        except yaml.YAMLError:
            log_secure_info('error', f"Failed to parse {config_path.name} for job {job_id}")
            return None
        except Exception:  # pylint: disable=broad-exception-caught
            log_secure_info(
                'error', f"Unexpected error reading {config_path.name} for job {job_id}")
            return None

        if not isinstance(config, dict) or not config:
            log_secure_info('warning', f"Empty {config_path.name} for job {job_id}")
            return None

        inventory_host, warning = resolve_aarch64_inventory_host(config)
        if warning:
            log_secure_info('warning', warning)
        if not inventory_host:
            log_secure_info('info', f"No {AARCH64_HOST_FIELD} configured for job {job_id}")
            return None
        try:
            host = InventoryHost(inventory_host)
        except ValueError as exc:
            log_secure_info('error', f"Invalid {AARCH64_HOST_FIELD} for job {job_id}")
            raise InventoryHostInvalidError(str(exc)) from exc
        log_secure_info('info', f"Retrieved inventory_host for job {job_id}: {inventory_host}")
        return host

    # === Input Directory Management Methods ===

    def get_destination_input_repository_path(self) -> Path:
        """Get destination input directory path expected by playbook.

        Returns:
            Path like /opt/omnia/input/project_default/
        """
        return self._playbook_input_dir

    def validate_input_directory(self, path: Path) -> bool:
        """Validate that input directory exists and contains required files.

        Args:
            path: Path to the input directory to validate.

        Returns:
            True if directory is valid and contains at least one file.
        """
        if not path.is_dir():
            log_secure_info('warning', f"Input directory does not exist: {path}")
            return False

        has_files = any(path.iterdir())
        if not has_files:
            log_secure_info('warning', f"Input directory is empty: {path}")
            return False

        return True
