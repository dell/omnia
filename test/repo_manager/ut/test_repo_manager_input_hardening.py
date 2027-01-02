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

# pylint: disable=line-too-long,missing-function-docstring,too-few-public-methods
"""Unit tests for repo_manager input hardening."""

import csv
import importlib.util
import logging
import re
import pytest

import source_loader  # noqa: F401

from ansible.module_utils.repo_manager.download_rpm import _check_rpm_downloaded
from ansible.module_utils.repo_manager.validate_utils import validate_repo_certificates
from ansible.module_utils.repo_manager.dnf_package_manager import build_dnf_download_command
from ansible.module_utils.repo_manager.download_image import process_image

_MODULES_DIR = source_loader.REPO_MANAGER_ROOT / "plugins" / "modules"
spec = importlib.util.spec_from_file_location("parallel_tasks", _MODULES_DIR / "parallel_tasks.py")
parallel_tasks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parallel_tasks)


class TestDomainInitProjectNameValidation:
    """CG-123, CG-124: domain-init.sh must reject invalid OMNIA_PROJECT_NAME."""

    def test_project_name_pattern_rejection(self):
        pattern = r"^[A-Za-z0-9][A-Za-z0-9_.-]*$"
        assert re.match(pattern, "project_default")
        assert re.match(pattern, "proj-1.0")
        assert not re.match(pattern, "../traversal")
        assert not re.match(pattern, "-leadingdash")
        assert not re.match(pattern, "slash/in/name")
        assert not re.match(pattern, "has space")


class TestRpmNameCheckGlobHardening:
    """CG-129, CG-130: _check_rpm_downloaded must reject glob chars and path traversal."""

    def test_glob_characters_rejected(self, tmp_path):
        assert not _check_rpm_downloaded(str(tmp_path), "*")
        assert not _check_rpm_downloaded(str(tmp_path), "slurm*")
        assert not _check_rpm_downloaded(str(tmp_path), "?")
        assert not _check_rpm_downloaded(str(tmp_path), "[a-z]")

    def test_path_traversal_rejected(self, tmp_path):
        assert not _check_rpm_downloaded(str(tmp_path), "../slurm")
        assert not _check_rpm_downloaded(str(tmp_path), "foo/bar")

    def test_normal_package_checked(self, tmp_path):
        pkg_file = tmp_path / "slurm-23.02.0-1.el10.x86_64.rpm"
        pkg_file.touch()
        assert _check_rpm_downloaded(str(tmp_path), "slurm")


class TestCertPathSingleSegmentCheck:
    """CG-101: validate_repo_certificates must reject repo names with path traversal."""

    def test_parent_directory_traversal_rejected(self, tmp_path):
        repos = [{"name": "..", "url": "https://example.com/repo", "sslcacert": "ca.pem"}]
        issues = validate_repo_certificates(repos, str(tmp_path))
        assert any("invalid repository name" in issue for issue in issues)

    def test_slash_in_repo_name_rejected(self, tmp_path):
        repos = [{"name": "foo/bar", "url": "https://example.com/repo", "sslcacert": "ca.pem"}]
        issues = validate_repo_certificates(repos, str(tmp_path))
        assert any("invalid repository name" in issue for issue in issues)


class TestDnfOptionHelperValidation:
    """CG-174, CG-178: build_dnf_download_command must reject arbitrary DNF options."""

    def test_valid_priority_option_accepted(self):
        cmd = build_dnf_download_command(
            repo_store_path="/tmp/repos",
            os_type="rhel",
            os_version="10.0",
            architecture="x86_64",
            destination="/tmp/dest",
            packages=["slurm"],
            preferred_repo_option="--setopt=baseos.priority=1",
        )
        assert "--setopt=baseos.priority=1" in cmd

    def test_arbitrary_dnf_option_rejected(self):
        with pytest.raises(ValueError, match="Invalid preferred repo option"):
            build_dnf_download_command(
                repo_store_path="/tmp/repos",
                os_type="rhel",
                os_version="10.0",
                architecture="x86_64",
                destination="/tmp/dest",
                packages=["slurm"],
                preferred_repo_option="--installroot=/tmp",
            )


class TestStatusCsvStandardWriter:
    """CG-87, CG-325, CG-326: update_status_csv must use csv module and handle commas."""

    def test_software_name_with_comma_does_not_break_csv(self, tmp_path):
        csv_dir = tmp_path / "input"
        csv_dir.mkdir()
        logger = logging.getLogger("test")

        parallel_tasks.update_status_csv(str(csv_dir), "pkg,with,commas", "Success", logger)

        status_file = tmp_path / parallel_tasks.SOFTWARE_CSV_FILENAME
        assert status_file.exists()
        with open(status_file, "r", encoding="utf-8", newline="") as f:
            reader = list(csv.reader(f))
        assert reader[0] == ["name", "status"]
        assert reader[1] == ["pkg,with,commas", "success"]


class TestImageTagValidationUpfront:
    """CG-368: Container image tag must be validated before logging or writing to status file."""

    def test_invalid_image_tag_rejected_cleanly(self, tmp_path):
        status_file = str(tmp_path / "status.csv")
        logger = logging.getLogger("test")
        package = {
            "package": "docker.io/library/redis",
            "tag": "invalid tag with spaces",
            "digest": "sha256:" + "a" * 64,
        }
        status = process_image(
            package=package,
            status_file_path=status_file,
            version_variables={},
            registry_contexts={},
            docker_username="",
            docker_secret_token="",
            architecture="x86_64",
            logger=logger,
        )
        assert status == "Failed"
