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

"""Tests for OS type/version validation and path-traversal prevention.

Covers CG-74/CG-75 (pulp_cleanup status file path patterns),
dnf_package_manager command hardening and the shared validators.
"""

import csv
import logging
import tempfile
import unittest
from pathlib import Path
import yaml

import jinja2

from source_loader import REPO_MANAGER_ROOT  # noqa: F401

from ansible.module_utils.repo_manager.security_utils import (
    validate_os_type,
    validate_os_version,
)
from ansible.module_utils.repo_manager.dnf_package_manager import (
    build_dnf_download_command,
    build_dnf_info_command,
)
from ansible.module_utils.repo_manager.package_manager_cache import (
    get_package_manager_cache_path,
)
from plugins.modules import pulp_cleanup


LOGGER = logging.getLogger("repo-manager-os-validation-test")


# ---------------------------------------------------------------------------
# Shared validator tests
# ---------------------------------------------------------------------------

class ValidateOsTypeTests(unittest.TestCase):
    """validate_os_type must accept safe identifiers and reject traversal."""

    def test_valid_rhel(self):
        """Standard lowercase alphanumeric distribution name is accepted."""
        self.assertEqual(validate_os_type("rhel"), "rhel")

    def test_valid_ubuntu(self):
        """Ubuntu distribution name is accepted."""
        self.assertEqual(validate_os_type("ubuntu"), "ubuntu")

    def test_valid_with_digits(self):
        """Distribution name with embedded digits is accepted."""
        self.assertEqual(validate_os_type("ubuntu2404"), "ubuntu2404")

    def test_rejects_dot_dot(self):
        """Path traversal sequence '..' must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_type("..")

    def test_rejects_path_separator(self):
        """Path separator '/' must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_type("rhel/evil")

    def test_rejects_glob_star(self):
        """Glob metacharacter '*' must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_type("rhel*")

    def test_rejects_glob_question(self):
        """Glob metacharacter '?' must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_type("rhe?")

    def test_rejects_whitespace(self):
        """Whitespace within OS type must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_type("rh el")

    def test_rejects_leading_dash(self):
        """Leading dash CLI option pattern must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_type("-rhel")

    def test_rejects_uppercase(self):
        """Uppercase characters must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_type("RHEL")

    def test_rejects_empty(self):
        """Empty string must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_type("")

    def test_rejects_none(self):
        """None must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_type(None)

    def test_rejects_leading_digit(self):
        """Leading digit must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_type("9rhel")


class ValidateOsVersionTests(unittest.TestCase):
    """validate_os_version must accept dotted-numeric and reject traversal."""

    def test_valid_major_minor(self):
        """Dotted major.minor version is accepted."""
        self.assertEqual(validate_os_version("10.0"), "10.0")

    def test_valid_major_only(self):
        """Single-component integer version is accepted."""
        self.assertEqual(validate_os_version("9"), "9")

    def test_valid_three_part(self):
        """Three-component major.minor.patch version is accepted."""
        self.assertEqual(validate_os_version("10.0.1"), "10.0.1")

    def test_rejects_dot_dot(self):
        """Path traversal sequence '..' must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_version("..")

    def test_rejects_path_separator(self):
        """Path separator '/' must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_version("10/0")

    def test_rejects_glob_star(self):
        """Glob metacharacter '*' must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_version("10.*")

    def test_rejects_whitespace(self):
        """Whitespace within version must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_version("10 .0")

    def test_rejects_leading_dash(self):
        """Leading dash CLI option pattern must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_version("-10.0")

    def test_rejects_alpha(self):
        """Alphabetic characters must be rejected in version."""
        with self.assertRaises(ValueError):
            validate_os_version("10.0a")

    def test_rejects_empty(self):
        """Empty string must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_version("")

    def test_rejects_none(self):
        """None must be rejected."""
        with self.assertRaises(ValueError):
            validate_os_version(None)


# ---------------------------------------------------------------------------
# rpm_repository_context regex hardening
# ---------------------------------------------------------------------------

class RpmRepositoryContextTests(unittest.TestCase):
    """rpm_repository_context must reject traversal characters in os_type."""

    def test_valid_rhel_10_0(self):
        """Valid RHEL 10.0 repository name parses all four components."""
        arch, os_type, os_version, repo = pulp_cleanup.rpm_repository_context(
            "x86_64_rhel_10.0_baseos"
        )
        self.assertEqual(arch, "x86_64")
        self.assertEqual(os_type, "rhel")
        self.assertEqual(os_version, "10.0")
        self.assertEqual(repo, "baseos")

    def test_valid_aarch64(self):
        """Valid aarch64 repository name parses all four components."""
        arch, os_type, os_version, repo = pulp_cleanup.rpm_repository_context(
            "aarch64_ubuntu_22.04_main"
        )
        self.assertEqual(arch, "aarch64")
        self.assertEqual(os_type, "ubuntu")
        self.assertEqual(os_version, "22.04")
        self.assertEqual(repo, "main")

    def test_dot_dot_os_type_does_not_match(self):
        """Path traversal in os_type falls through to unqualified return."""
        _arch, os_type, os_version, _repo = pulp_cleanup.rpm_repository_context(
            "x86_64_../../etc_1.0_evil"
        )
        self.assertIsNone(os_type)
        self.assertIsNone(os_version)

    def test_slash_in_os_type_does_not_match(self):
        """Path separator in os_type falls through to unqualified return."""
        _arch, os_type, os_version, _repo = pulp_cleanup.rpm_repository_context(
            "x86_64_rh/el_10.0_baseos"
        )
        self.assertIsNone(os_type)
        self.assertIsNone(os_version)

    def test_glob_star_in_os_type_does_not_match(self):
        """Glob character in os_type falls through to unqualified return."""
        _arch, os_type, os_version, _repo = pulp_cleanup.rpm_repository_context(
            "x86_64_rh*_10.0_baseos"
        )
        self.assertIsNone(os_type)
        self.assertIsNone(os_version)

    def test_uppercase_in_os_type_does_not_match(self):
        """Uppercase letters in os_type fall through to unqualified return."""
        _arch, os_type, os_version, _repo = pulp_cleanup.rpm_repository_context(
            "x86_64_RHEL_10.0_baseos"
        )
        self.assertIsNone(os_type)
        self.assertIsNone(os_version)


# ---------------------------------------------------------------------------
# Status file path pattern validation (CG-74 / CG-75)
# ---------------------------------------------------------------------------

def _write_status_csv(base_path, os_context, software, rows):
    """Write a minimal status.csv under the standard directory structure."""
    os_type, os_version, arch = os_context
    status_dir = Path(base_path) / os_type / os_version / arch / software
    status_dir.mkdir(parents=True, exist_ok=True)
    status_file = status_dir / "status.csv"
    with open(status_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["name", "type", "status",
                                                "repo_name"])
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return status_file


def _write_groups_status_csv(base_path, os_context, rows):
    """Write a minimal groups_status.csv."""
    os_type, os_version, arch = os_context
    groups_dir = Path(base_path) / os_type / os_version / arch
    groups_dir.mkdir(parents=True, exist_ok=True)
    groups_file = groups_dir / "groups_status.csv"
    with open(groups_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["name", "status"])
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return groups_file


class RemoveFromStatusFilesValidationTests(unittest.TestCase):
    """remove_from_status_files rejects unsafe os_type / os_version."""

    def test_valid_os_values_work(self):
        """Legitimate rhel / 10.0 pair is accepted and operates normally."""
        with tempfile.TemporaryDirectory() as work_dir:
            _write_status_csv(
                work_dir, ("rhel", "10.0", "x86_64"), "baseos",
                [{"name": "bash", "type": "rpm", "status": "Success",
                  "repo_name": "baseos"}],
            )
            result = pulp_cleanup.remove_from_status_files(
                "bash", "rpm", work_dir, LOGGER,
                arch="x86_64", os_type="rhel", os_version="10.0",
            )
            self.assertIsInstance(result, dict)

    def test_dot_dot_os_type_raises(self):
        """remove_from_status_files raises ValueError when os_type is '..'."""
        with tempfile.TemporaryDirectory() as work_dir:
            with self.assertRaises(ValueError):
                pulp_cleanup.remove_from_status_files(
                    "bash", "rpm", work_dir, LOGGER,
                    arch="x86_64", os_type="..", os_version="10.0",
                )

    def test_slash_os_type_raises(self):
        """remove_from_status_files raises ValueError when os_type contains '/'."""
        with tempfile.TemporaryDirectory() as work_dir:
            with self.assertRaises(ValueError):
                pulp_cleanup.remove_from_status_files(
                    "bash", "rpm", work_dir, LOGGER,
                    arch="x86_64", os_type="../../etc", os_version="10.0",
                )

    def test_glob_os_version_raises(self):
        """remove_from_status_files raises ValueError when os_version is '*'."""
        with tempfile.TemporaryDirectory() as work_dir:
            with self.assertRaises(ValueError):
                pulp_cleanup.remove_from_status_files(
                    "bash", "rpm", work_dir, LOGGER,
                    arch="x86_64", os_type="rhel", os_version="*",
                )


class MarkSoftwarePartialValidationTests(unittest.TestCase):
    """mark_software_partial rejects unsafe os_type / os_version."""

    def test_valid_os_values_with_tuple_key(self):
        """Legitimate tuple-keyed affected_software works normally."""
        with tempfile.TemporaryDirectory() as work_dir:
            _write_groups_status_csv(
                work_dir, ("rhel", "10.0", "x86_64"),
                [{"name": "baseos", "status": "Success"}],
            )
            pulp_cleanup.mark_software_partial(
                {("rhel", "10.0", "x86_64"): ["baseos"]},
                work_dir, LOGGER,
            )

    def test_dot_dot_in_tuple_key_skipped(self):
        """mark_software_partial skips traversal in disk-discovered key."""
        with tempfile.TemporaryDirectory() as work_dir:
            # Should not raise; invalid context is skipped with a warning
            pulp_cleanup.mark_software_partial(
                {("..", "10.0", "x86_64"): ["baseos"]},
                work_dir, LOGGER,
            )

    def test_slash_in_version_tuple_key_skipped(self):
        """mark_software_partial skips slash in disk-discovered key version."""
        with tempfile.TemporaryDirectory() as work_dir:
            # Should not raise; invalid context is skipped with a warning
            pulp_cleanup.mark_software_partial(
                {("rhel", "10/0", "x86_64"): ["baseos"]},
                work_dir, LOGGER,
            )

    def test_fallback_path_with_bad_os_type_raises(self):
        """The non-tuple branch also validates os_type / os_version."""
        with tempfile.TemporaryDirectory() as work_dir:
            with self.assertRaises(ValueError):
                pulp_cleanup.mark_software_partial(
                    {"x86_64": ["baseos"]},
                    work_dir, LOGGER,
                    os_type="../../etc", os_version="10.0",
                )


class FileExistsInStatusValidationTests(unittest.TestCase):
    """file_exists_in_status rejects unsafe os_type / os_version."""

    def test_valid_os_values_work(self):
        """Valid OS parameters correctly query status file."""
        with tempfile.TemporaryDirectory() as work_dir:
            _write_status_csv(
                work_dir, ("rhel", "10.0", "x86_64"), "baseos",
                [{"name": "bash", "type": "rpm", "status": "Success",
                  "repo_name": "baseos"}],
            )
            result = pulp_cleanup.file_exists_in_status(
                "bash", work_dir, LOGGER,
                arch="x86_64", os_type="rhel", os_version="10.0",
            )
            self.assertTrue(result)

    def test_dot_dot_os_type_raises(self):
        """file_exists_in_status raises ValueError when os_type is '..'."""
        with tempfile.TemporaryDirectory() as work_dir:
            with self.assertRaises(ValueError):
                pulp_cleanup.file_exists_in_status(
                    "bash", work_dir, LOGGER,
                    arch="x86_64", os_type="..", os_version="10.0",
                )


class FindRpmFileArtifactsValidationTests(unittest.TestCase):
    """find_rpm_file_artifacts rejects traversal from rpm_repository_context."""

    def test_valid_repo_name_works(self):
        """Valid RPM repository name locates corresponding file artifacts."""
        with tempfile.TemporaryDirectory() as work_dir:
            _write_status_csv(
                work_dir, ("rhel", "10.0", "x86_64"), "baseos",
                [{"name": "util.rpm", "type": "rpm_file", "status": "Success",
                  "repo_name": "x86_64_rhel_10.0_baseos"}],
            )
            artifacts = pulp_cleanup.find_rpm_file_artifacts(
                "x86_64_rhel_10.0_baseos", work_dir, LOGGER,
            )
            self.assertEqual(len(artifacts), 1)
            self.assertEqual(artifacts[0], ("x86_64", "util.rpm"))


# ---------------------------------------------------------------------------
# DNF command builder validation
# ---------------------------------------------------------------------------

class DnfDownloadCommandValidationTests(unittest.TestCase):
    """build_dnf_download_command rejects unsafe os_type / os_version."""

    def test_valid_rhel_10_0_unchanged(self):
        """GIVEN os_type=rhel os_version=10.0 THEN output is unchanged."""
        with tempfile.TemporaryDirectory() as store:
            cmd = build_dnf_download_command(
                store, "rhel", "10.0", "x86_64", "/tmp/dest",
                ["bash"],
            )
            self.assertIn("--enablerepo=x86_64_rhel_10.0_*", cmd)
            self.assertIn("bash", cmd)

    def test_dot_dot_os_type_raises(self):
        """build_dnf_download_command raises ValueError when os_type is '..'."""
        with tempfile.TemporaryDirectory() as store:
            with self.assertRaises(ValueError):
                build_dnf_download_command(
                    store, "..", "10.0", "x86_64", "/tmp/dest", ["bash"],
                )

    def test_slash_os_type_raises(self):
        """build_dnf_download_command raises ValueError when os_type contains '/'."""
        with tempfile.TemporaryDirectory() as store:
            with self.assertRaises(ValueError):
                build_dnf_download_command(
                    store, "../../etc", "10.0", "x86_64", "/tmp/dest",
                    ["bash"],
                )

    def test_glob_os_version_raises(self):
        """build_dnf_download_command raises ValueError when os_version is '*'."""
        with tempfile.TemporaryDirectory() as store:
            with self.assertRaises(ValueError):
                build_dnf_download_command(
                    store, "rhel", "10.*", "x86_64", "/tmp/dest", ["bash"],
                )

    def test_whitespace_os_type_raises(self):
        """build_dnf_download_command raises ValueError on embedded whitespace."""
        with tempfile.TemporaryDirectory() as store:
            with self.assertRaises(ValueError):
                build_dnf_download_command(
                    store, "rh el", "10.0", "x86_64", "/tmp/dest", ["bash"],
                )

    def test_leading_dash_os_version_raises(self):
        """build_dnf_download_command raises ValueError on leading dash."""
        with tempfile.TemporaryDirectory() as store:
            with self.assertRaises(ValueError):
                build_dnf_download_command(
                    store, "rhel", "-10.0", "x86_64", "/tmp/dest", ["bash"],
                )


class DnfInfoCommandValidationTests(unittest.TestCase):
    """build_dnf_info_command rejects unsafe os_type / os_version."""

    def test_valid_rhel_10_0_unchanged(self):
        """build_dnf_info_command builds valid options for rhel 10.0."""
        with tempfile.TemporaryDirectory() as store:
            cmd = build_dnf_info_command(
                store, "rhel", "10.0", "x86_64", "baseos", "bash",
            )
            self.assertIn("--repo=baseos", cmd)
            self.assertIn("bash", cmd)

    def test_dot_dot_os_type_raises(self):
        """build_dnf_info_command raises ValueError when os_type is '..'."""
        with tempfile.TemporaryDirectory() as store:
            with self.assertRaises(ValueError):
                build_dnf_info_command(
                    store, "..", "10.0", "x86_64", "baseos", "bash",
                )

    def test_glob_os_version_raises(self):
        """build_dnf_info_command raises ValueError when os_version is '*'."""
        with tempfile.TemporaryDirectory() as store:
            with self.assertRaises(ValueError):
                build_dnf_info_command(
                    store, "rhel", "*", "x86_64", "baseos", "bash",
                )


# ---------------------------------------------------------------------------
# Transform argv tests (Ansible task structure)
# ---------------------------------------------------------------------------

class TransformYmlArgvTests(unittest.TestCase):
    """transform.yml must use argv (list) instead of cmd (string)."""

    def test_transform_task_uses_argv(self):
        """The transform task must use argv: not cmd: to prevent shlex splits."""
        transform_path = (
            REPO_MANAGER_ROOT / "roles" / "catalog" / "tasks" / "transform.yml"
        )
        with open(transform_path, "r", encoding="utf-8") as f:
            tasks = yaml.safe_load(f)

        transform_task = None
        for task in tasks:
            if "Transform catalog" in task.get("name", ""):
                transform_task = task
                break

        self.assertIsNotNone(transform_task, "Transform task not found")
        command_args = transform_task["ansible.builtin.command"]
        self.assertIn("argv", command_args,
                       "Transform task must use argv: not cmd:")
        self.assertNotIn("cmd", command_args,
                         "Transform task must not use cmd:")

    def test_force_toggle_in_argv_expression(self):
        """The --force flag must be conditional on force | bool."""
        transform_path = (
            REPO_MANAGER_ROOT / "roles" / "catalog" / "tasks" / "transform.yml"
        )
        with open(transform_path, "r", encoding="utf-8") as f:
            content = f.read()

        self.assertIn("'--force'", content)
        self.assertIn("force | bool", content)

    @staticmethod
    def _render_argv(input_file, output_file, schema_file, force,
                     catalog_scripts_dir="/opt/catalog/scripts"):
        """Render the argv Jinja expression from transform.yml."""
        transform_path = (
            REPO_MANAGER_ROOT / "roles" / "catalog" / "tasks" / "transform.yml"
        )
        with open(transform_path, "r", encoding="utf-8") as fh:
            tasks = yaml.safe_load(fh)
        transform_task = None
        for task in tasks:
            if "Transform catalog" in task.get("name", ""):
                transform_task = task
                break
        # The YAML value is already a Jinja expression like "{{ [...] }}"
        argv_expr = transform_task["ansible.builtin.command"]["argv"]
        env = jinja2.Environment(undefined=jinja2.StrictUndefined)
        # Ansible provides a 'bool' filter; replicate it for the render test
        env.filters["bool"] = bool
        env.filters["default"] = lambda v, d="": v if v is not jinja2.Undefined else d
        template = env.from_string(argv_expr.strip())
        rendered = template.render(
            catalog_scripts_dir=catalog_scripts_dir,
            input_file=input_file,
            output_file=output_file,
            catalog_file="/default/catalog.json",
            schema_file=schema_file,
            force=force,
        )
        import ast  # pylint: disable=import-outside-toplevel
        return ast.literal_eval(rendered)

    def test_argv_renders_paths_with_spaces_force_true(self):
        """Paths with spaces stay as single argv elements; --force present."""
        result = self._render_argv(
            input_file="/data/my catalog/input.json",
            output_file="/data/my output/out.json",
            schema_file="/opt/schemas/schema 2.0.json",
            force=True,
        )
        self.assertIsInstance(result, list)
        self.assertIn("/data/my catalog/input.json", result)
        self.assertIn("/data/my output/out.json", result)
        self.assertIn("/opt/schemas/schema 2.0.json", result)
        self.assertIn("--force", result)
        self.assertEqual(result[0], "python3")

    def test_argv_renders_paths_with_spaces_force_false(self):
        """Paths with spaces stay as single argv elements; --force absent."""
        result = self._render_argv(
            input_file="/data/my catalog/input.json",
            output_file="/data/my output/out.json",
            schema_file="/opt/schemas/schema 2.0.json",
            force=False,
        )
        self.assertIsInstance(result, list)
        self.assertIn("/data/my catalog/input.json", result)
        self.assertIn("/data/my output/out.json", result)
        self.assertNotIn("--force", result)


# ---------------------------------------------------------------------------
# mark_software_partial: skip invalid disk-discovered OS contexts (Issue 1)
# ---------------------------------------------------------------------------

class MarkSoftwarePartialDiskContextTests(unittest.TestCase):
    """mark_software_partial must skip invalid contexts found on disk."""

    def test_skips_invalid_disk_context(self):
        """Non-standard dir name (e.g. '10.0-old') is skipped, not raised."""
        with tempfile.TemporaryDirectory() as work_dir:
            # Write a valid groups_status.csv under a valid context
            _write_groups_status_csv(
                work_dir, ("rhel", "10.0", "x86_64"),
                [{"name": "baseos", "status": "Success"}],
            )
            # Simulate an invalid context discovered on disk
            affected = {
                ("rhel", "10.0-old", "x86_64"): ["baseos"],
                ("rhel", "10.0", "x86_64"): ["baseos"],
            }
            # Should NOT raise; should skip the bad context and process good
            pulp_cleanup.mark_software_partial(
                affected, work_dir, LOGGER,
            )
            # Verify the valid context was still processed
            groups_file = (
                Path(work_dir) / "rhel" / "10.0" / "x86_64"
                / "groups_status.csv"
            )
            with open(groups_file, "r", encoding="utf-8") as fh:
                reader = csv.DictReader(fh)
                rows = list(reader)
            self.assertEqual(rows[0]["status"], "partial")


# ---------------------------------------------------------------------------
# rpm_repository_context / parse_pulp_file_repo_context: digits in os_type
# ---------------------------------------------------------------------------

class RpmRepoContextDigitTests(unittest.TestCase):
    """Parser regexes must accept digits in os_type (e.g. ubuntu2404)."""

    def test_rpm_repository_context_accepts_digits_in_os_type(self):
        """ubuntu2404 is parsed, not treated as unqualified."""
        arch, os_type, os_version, repo = pulp_cleanup.rpm_repository_context(
            "x86_64_ubuntu2404_22.04_main"
        )
        self.assertEqual(arch, "x86_64")
        self.assertEqual(os_type, "ubuntu2404")
        self.assertEqual(os_version, "22.04")
        self.assertEqual(repo, "main")

    def test_parse_pulp_file_repo_context_accepts_digits_in_os_type(self):
        """ubuntu2404 is parsed in file repo context."""
        arch, os_type, os_version, _ftype, _content = (
            pulp_cleanup.parse_pulp_file_repo_context(
                "x86_64_ubuntu2404_22.04_tarball_helm"
            )
        )
        self.assertEqual(arch, "x86_64")
        self.assertEqual(os_type, "ubuntu2404")
        self.assertEqual(os_version, "22.04")


# ---------------------------------------------------------------------------
# get_package_manager_cache_path: os_type/os_version validation (Issue 5)
# ---------------------------------------------------------------------------

class PackageManagerCachePathValidationTests(unittest.TestCase):
    """get_package_manager_cache_path must reject unsafe values."""

    def test_cache_path_rejects_traversal_os_type(self):
        """Path traversal in os_type is rejected."""
        with self.assertRaises(ValueError):
            get_package_manager_cache_path(
                "/store", "dnf", "../../etc", "10.0", "x86_64"
            )

    def test_cache_path_rejects_glob_os_version(self):
        """Glob character in os_version is rejected."""
        with self.assertRaises(ValueError):
            get_package_manager_cache_path(
                "/store", "dnf", "rhel", "10.*", "x86_64"
            )

    def test_cache_path_rejects_traversal_package_manager(self):
        """Path traversal in package_manager is rejected."""
        with self.assertRaises(ValueError):
            get_package_manager_cache_path(
                "/store", "../evil", "rhel", "10.0", "x86_64"
            )

    def test_cache_path_rejects_slash_architecture(self):
        """Slash in architecture is rejected."""
        with self.assertRaises(ValueError):
            get_package_manager_cache_path(
                "/store", "dnf", "rhel", "10.0", "x86_64/../../etc"
            )

    def test_cache_path_accepts_valid_values(self):
        """All valid segments produce a correct path."""
        result = get_package_manager_cache_path(
            "/store", "dnf", "rhel", "10.0", "x86_64"
        )
        self.assertIn("dnf", result)
        self.assertIn("rhel", result)
        self.assertIn("10.0", result)
        self.assertIn("x86_64", result)


# ---------------------------------------------------------------------------
# cleanup_content_directory: returns result dict on bad os_type (Issue 2)
# ---------------------------------------------------------------------------

class CleanupContentDirectoryValidationTests(unittest.TestCase):
    """cleanup_content_directory must return a failed result dict, not raise."""

    def _make_dist_root(self, tmpdir):
        """Create the distribution root directory the function expects."""
        from ansible.module_utils.repo_manager.repo_settings import (
            PULP_DISTRIBUTION_ROOT_PARTS,
        )
        dist_root = Path(tmpdir).joinpath(*PULP_DISTRIBUTION_ROOT_PARTS)
        dist_root.mkdir(parents=True, exist_ok=True)
        return dist_root

    def test_bad_os_type_returns_failed_result(self):
        """Invalid os_type returns a result dict with Failed status."""
        with tempfile.TemporaryDirectory() as tmpdir:
            self._make_dist_root(tmpdir)
            logger = logging.getLogger("test_cleanup")
            result = pulp_cleanup.cleanup_content_directory(
                "some-artifact", "tarball", tmpdir, logger,
                os_type="../../etc", os_version="10.0",
            )
        self.assertEqual(result["status"], "Failed")
        self.assertIn("unsupported characters", result["message"])

    def test_bad_os_version_returns_failed_result(self):
        """Invalid os_version returns a result dict with Failed status."""
        with tempfile.TemporaryDirectory() as tmpdir:
            self._make_dist_root(tmpdir)
            logger = logging.getLogger("test_cleanup")
            result = pulp_cleanup.cleanup_content_directory(
                "some-artifact", "tarball", tmpdir, logger,
                os_type="rhel", os_version="10.*",
            )
        self.assertEqual(result["status"], "Failed")
        self.assertIn("unsupported characters", result["message"])


if __name__ == "__main__":
    unittest.main()
