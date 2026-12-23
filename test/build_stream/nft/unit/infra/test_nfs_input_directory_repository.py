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

"""Unit tests for NfsInputDirectoryRepository."""

import os
import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core.jobs.value_objects import JobId
from infra.repositories.nfs_input_repository import (
    NfsInputRepository,
)


class TestNfsInputRepository:
    """Tests for NfsInputRepository."""

    @pytest.fixture
    def repository(self):
        """Create repository instance."""
        return NfsInputRepository()

    @pytest.fixture
    def job_id(self):
        """Provide a valid job ID."""
        return JobId(str(uuid.uuid4()))

    def test_get_destination_input_repository_path(self, repository):
        """Test getting destination input repository path (domain-segregated).

        Omnia 2.3+: destination is <OMNIA_DATA_PATH>/repo_manager/input/<OMNIA_PROJECT_NAME>/
        """
        path = repository.get_destination_input_repository_path()

        expected = Path(os.environ.get("OMNIA_DATA_PATH", "/opt/omnia")) / (
            "repo_manager/input/project_default"
        )
        assert path == expected
        assert isinstance(path, Path)

    def test_validate_input_directory_success(self, repository, tmp_path):
        """Test successful validation of input directory."""
        # Create required files
        (tmp_path / "omnia.yml").touch()
        (tmp_path / "devices.yml").touch()
        (tmp_path / "network.yml").touch()

        result = repository.validate_input_directory(tmp_path)

        assert result is True

    def test_validate_input_directory_missing_files(self, repository, tmp_path):
        """Test validation fails when directory is empty."""
        # Create no files

        result = repository.validate_input_directory(tmp_path)

        assert result is False

    def test_validate_input_directory_nonexistent(self, repository):
        """Test validation fails for non-existent directory."""
        nonexistent_path = Path("/nonexistent/path")

        result = repository.validate_input_directory(nonexistent_path)

        assert result is False

    def test_validate_input_directory_not_a_directory(self, repository, tmp_path):
        """Test validation fails when path is not a directory."""
        # Create a file instead of directory
        file_path = tmp_path / "not_a_directory.txt"
        file_path.touch()

        result = repository.validate_input_directory(file_path)

        assert result is False

    def test_validate_input_directory_empty(self, repository, tmp_path):
        """Test validation fails for empty directory."""
        # Directory exists but is empty
        assert tmp_path.exists()
        assert len(list(tmp_path.iterdir())) == 0

        result = repository.validate_input_directory(tmp_path)

        assert result is False

    def test_validate_input_directory_with_subdirs(self, repository, tmp_path):
        """Test validation works with subdirectories present."""
        # Create required files
        (tmp_path / "omnia.yml").touch()
        (tmp_path / "devices.yml").touch()
        (tmp_path / "network.yml").touch()

        # Create subdirectories (should not affect validation)
        (tmp_path / "subdir").mkdir()
        (tmp_path / "subdir" / "extra_file.txt").touch()

        result = repository.validate_input_directory(tmp_path)

        assert result is True

    def test_validate_input_directory_permission_error(self, repository):
        """Test validation handles permission errors gracefully."""
        # Use a non-existent path to simulate permission error
        nonexistent_path = Path("/root/nonexistent/path")

        result = repository.validate_input_directory(nonexistent_path)

        assert result is False

    def test_custom_base_paths(self, tmp_path):
        """Test repository with a custom config file and playbook input directory."""
        custom_config = tmp_path / "build_stream_config.yml"
        custom_config.write_text("aarch64_inventory_host_ip: 10.0.0.5\n", encoding="utf-8")
        custom_playbook_input_dir = "/custom/input"

        repo = NfsInputRepository(
            config_file_path=str(custom_config),
            playbook_input_dir=custom_playbook_input_dir,
        )

        job_id = JobId(str(uuid.uuid4()))

        inv_host = repo.get_aarch64_inv_host(str(job_id))
        assert inv_host is not None
        assert str(inv_host) == "10.0.0.5"

        dest_path = repo.get_destination_input_repository_path()
        assert dest_path == Path(custom_playbook_input_dir)

    def test_aarch64_inventory_host_canonical_and_ipv6(self, tmp_path):
        """Test reading canonical aarch64_inventory_host with IPv6 (FR-7.1, FR-2.2)."""
        custom_config = tmp_path / "build_stream_config.yml"
        custom_config.write_text("aarch64_inventory_host: fd00::80\n", encoding="utf-8")

        repo = NfsInputRepository(config_file_path=str(custom_config))
        job_id = JobId(str(uuid.uuid4()))

        inv_host = repo.get_aarch64_inv_host(str(job_id))
        assert inv_host is not None
        assert str(inv_host) == "fd00::80"

    def test_aarch64_inventory_host_conflict_raises_error(self, tmp_path):
        """Test conflicting aarch64_inventory_host and aarch64_inventory_host_ip raises InventoryHostInvalidError."""
        from core.build_image.exceptions import InventoryHostInvalidError
        custom_config = tmp_path / "build_stream_config.yml"
        custom_config.write_text(
            "aarch64_inventory_host: arm1.example.com\naarch64_inventory_host_ip: 10.0.0.5\n",
            encoding="utf-8",
        )

        repo = NfsInputRepository(config_file_path=str(custom_config))
        job_id = JobId(str(uuid.uuid4()))

        import pytest
        with pytest.raises(InventoryHostInvalidError, match="Conflicting"):
            repo.get_aarch64_inv_host(str(job_id))

    def test_aarch64_inventory_host_malformed_raises_error(self, tmp_path):
        """Test malformed host e.g. ::: raises InventoryHostInvalidError."""
        from core.build_image.exceptions import InventoryHostInvalidError
        custom_config = tmp_path / "build_stream_config.yml"
        custom_config.write_text("aarch64_inventory_host: ':::'\n", encoding="utf-8")

        repo = NfsInputRepository(config_file_path=str(custom_config))
        job_id = JobId(str(uuid.uuid4()))

        import pytest
        with pytest.raises(InventoryHostInvalidError):
            repo.get_aarch64_inv_host(str(job_id))


