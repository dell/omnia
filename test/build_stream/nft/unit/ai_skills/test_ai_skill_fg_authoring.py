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
Unit and contract tests for AI skill flexible functional group catalog authoring.

Covers:
- TC-FVT-021: Flexible-group catalog authoring skill (FR-11.1, AC-018)
- TC-FVT-022: Validator-backed catalog output (FR-11.2, AC-019)
- TC-NFT-016: AI skill treats input as data and stays inside working dir (NFR-3)
- TC-UT-008: Catalog authoring skill contract (HLD section 2.2)
"""

import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest


def _setup_path() -> None:
    """Ensure test/build_stream directory is on sys.path for library imports."""
    cur = Path(__file__).resolve()
    for cand in (cur, *cur.parents):
        if (cand / "library" / "vars" / "test_case_vars.py").is_file():
            if str(cand) not in sys.path:
                sys.path.insert(0, str(cand))
            break


_setup_path()

# pylint: disable=wrong-import-position
# Direct import to avoid library/functions/__init__.py which requires omnia_auto
import importlib.util
spec = importlib.util.spec_from_file_location(
    "catalog_authoring_func",
    Path(__file__).parent.parent.parent.parent
    / "library"
    / "functions"
    / "catalog_authoring_func.py",
)
catalog_authoring_func = importlib.util.module_from_spec(spec)
spec.loader.exec_module(catalog_authoring_func)

check_ai_skill_fg_authoring = catalog_authoring_func.check_ai_skill_fg_authoring
check_ai_skill_fg_input_confinement = catalog_authoring_func.check_ai_skill_fg_input_confinement
check_ai_skill_fg_validator_backed = catalog_authoring_func.check_ai_skill_fg_validator_backed
evaluate_flexible_group_request = catalog_authoring_func.evaluate_flexible_group_request
verify_catalog_draft = catalog_authoring_func.verify_catalog_draft
write_draft_catalog = catalog_authoring_func.write_draft_catalog
FLEXIBLE_GROUP_PATTERN = catalog_authoring_func.FLEXIBLE_GROUP_PATTERN
MAX_FLEXIBLE_GROUPS = catalog_authoring_func.MAX_FLEXIBLE_GROUPS
REPO_ROOT = catalog_authoring_func.REPO_ROOT
SHIPPED_CATALOGS_DIR = catalog_authoring_func.SHIPPED_CATALOGS_DIR


class FlexibleGroupAuthoringTests(unittest.TestCase):
    """TC-FVT-021 & TC-UT-008: Flexible-group catalog authoring skill tests."""

    def test_valid_slurm_request_produces_draft_with_fg_naming(self):
        """Valid Slurm FG request produces a layer matching fg_<label>_<os>_<ver>_<arch>."""
        req = {
            "packages": ["cuda-toolkit", "openmpi"],
            "role": "slurm_node",
            "label": "gpu_worker",
            "arch": "x86_64",
            "version": "10.0",
            "os": "rhel",
        }
        res = evaluate_flexible_group_request(req)
        self.assertFalse(res["refused"])
        self.assertEqual(res["status"], "success")
        self.assertEqual(res["layer_name"], "fg_gpu_worker_rhel_10_0_x86_64")
        self.assertIsNotNone(res["draft"])

        # Check regex match on mandatory naming rule
        match = FLEXIBLE_GROUP_PATTERN.match(res["layer_name"])
        self.assertIsNotNone(match)
        self.assertEqual(match.group("label"), "gpu_worker")
        self.assertEqual(match.group("os"), "rhel")
        self.assertEqual(match.group("version"), "10_0")
        self.assertEqual(match.group("arch"), "x86_64")

        # Verify draft structure
        cat = res["draft"]["catalog"]
        self.assertEqual(len(cat["functionallayer"]), 1)
        layer = cat["functionallayer"][0]
        self.assertEqual(layer["name"], res["layer_name"])
        self.assertIn("fg_gpu_worker_group", layer["components"])

    def test_valid_aarch64_slurm_request_succeeds(self):
        """Valid Slurm FG request on aarch64 produces correct draft."""
        req = {
            "label": "arm_compute",
            "role": "compute",
            "os": "rhel",
            "version": "10.2",
            "arch": "aarch64",
            "packages": ["openmpi"],
        }
        res = evaluate_flexible_group_request(req)
        self.assertFalse(res["refused"])
        self.assertEqual(res["layer_name"], "fg_arm_compute_rhel_10_2_aarch64")

    def test_kubernetes_flexible_role_is_refused(self):
        """AC-018: Requests for Kubernetes flexible roles must be refused."""
        for k8s_role in ("service_kube_control_plane", "kubernetes", "k8s", "worker"):
            with self.subTest(role=k8s_role):
                req = {
                    "label": "k8s_flex",
                    "role": k8s_role,
                    "os": "rhel",
                    "version": "10.0",
                    "arch": "x86_64",
                }
                res = evaluate_flexible_group_request(req)
                self.assertTrue(res["refused"])
                self.assertIn("Only Slurm flexible roles are supported", res["reason"])
                self.assertIsNone(res["draft"])

    def test_unsupported_architecture_is_refused(self):
        """AC-018: Requests for unsupported architectures (e.g. ppc64le) must be refused."""
        for bad_arch in ("ppc64le", "s390x", "i386"):
            with self.subTest(arch=bad_arch):
                req = {
                    "label": "power_node",
                    "role": "slurm_node",
                    "os": "rhel",
                    "version": "10.0",
                    "arch": bad_arch,
                }
                res = evaluate_flexible_group_request(req)
                self.assertTrue(res["refused"])
                self.assertIn(f"Unsupported architecture '{bad_arch}'", res["reason"])
                self.assertIn("x86_64, aarch64", res["reason"])
                self.assertIsNone(res["draft"])

    def test_eleventh_flexible_group_is_refused(self):
        """AC-001, AC-018: Catalog exceeding 10 flexible groups must be refused."""
        existing_layers = [
            {"name": f"fg_node_{i}_rhel_10_0_x86_64", "components": []}
            for i in range(MAX_FLEXIBLE_GROUPS)
        ]
        existing_catalog = {"catalog": {"functionallayer": existing_layers}}

        req = {
            "label": "eleventh_fg",
            "role": "slurm_node",
            "os": "rhel",
            "version": "10.0",
            "arch": "x86_64",
        }
        res = evaluate_flexible_group_request(req, existing_catalog=existing_catalog)
        self.assertTrue(res["refused"])
        self.assertIn("maximum allowed is 10", res["reason"])
        self.assertIsNone(res["draft"])

    def test_ten_flexible_groups_boundary_accepted(self):
        """At exactly 9 existing groups, adding the 10th group is permitted."""
        existing_layers = [
            {"name": f"fg_node_{i}_rhel_10_0_x86_64", "components": []}
            for i in range(MAX_FLEXIBLE_GROUPS - 1)
        ]
        existing_catalog = {"catalog": {"functionallayer": existing_layers}}

        req = {
            "label": "tenth_fg",
            "role": "slurm_node",
            "os": "rhel",
            "version": "10.0",
            "arch": "x86_64",
        }
        res = evaluate_flexible_group_request(req, existing_catalog=existing_catalog)
        self.assertFalse(res["refused"])
        self.assertEqual(res["layer_name"], "fg_tenth_fg_rhel_10_0_x86_64")


class ValidatorBackedOutputTests(unittest.TestCase):
    """TC-FVT-022 & Req-SEC-A-3: Validator-backed catalog output reporting tests."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()  # pylint: disable=consider-using-with
        self.workdir = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_validators_pass_reports_validated_with_validator_names(self):
        """AC-019: Real validators passing results in 'validated' with validator names."""
        req = {
            "packages": ["curl"],
            "role": "slurm_node",
            "label": "test_pass",
            "arch": "x86_64",
            "version": "10.0",
            "os": "rhel",
        }
        outcome = evaluate_flexible_group_request(req)
        write_res = write_draft_catalog(outcome["draft"], self.workdir, "pass_catalog.json")
        self.assertTrue(write_res["success"])

        verification = verify_catalog_draft(write_res["path"])
        self.assertEqual(verification["status"], "validated")
        self.assertEqual(verification["label"], "validated")
        self.assertEqual(verification["errors"], [])
        self.assertIn("catalog_schema.json", verification["validators_run"])
        self.assertIn("repo_manager.catalog.validator", verification["validators_run"])

    def test_missing_repo_manager_validator_labels_unvalidated_draft(self):
        """AC-019: Missing Repo Manager validator results in 'unvalidated draft'."""
        req = {
            "packages": ["wget"],
            "label": "unval_pkg",
            "version": "10.2",
            "role": "compute",
            "arch": "aarch64",
            "os": "rhel",
        }
        outcome = evaluate_flexible_group_request(req)
        write_res = write_draft_catalog(outcome["draft"], self.workdir, "unval_catalog.json")
        self.assertTrue(write_res["success"])

        verification = verify_catalog_draft(
            write_res["path"], force_missing_validator="repo_manager"
        )
        self.assertEqual(verification["status"], "unvalidated")
        self.assertEqual(verification["label"], "unvalidated draft")
        self.assertEqual(
            verification["missing_check"],
            "Repo Manager catalog validator unavailable"
        )

    def test_missing_schema_labels_unvalidated_draft(self):
        """AC-019: Missing schema validation results in 'unvalidated draft'."""
        req = {
            "label": "test_schema_missing",
            "role": "slurm_node",
            "os": "rhel",
            "version": "10.0",
            "arch": "x86_64",
        }
        outcome = evaluate_flexible_group_request(req)
        write_res = write_draft_catalog(outcome["draft"], self.workdir, "no_schema.json")
        self.assertTrue(write_res["success"])

        verification = verify_catalog_draft(
            write_res["path"], force_missing_validator="schema"
        )
        self.assertEqual(verification["status"], "unvalidated")
        self.assertEqual(verification["label"], "unvalidated draft")
        self.assertEqual(
            verification["missing_check"],
            "JSON schema validation unavailable"
        )

    def test_invalid_draft_fails_validation(self):
        """Real validator errors are reported and prevent validated status."""
        invalid_cat = {
            "catalog": {
                "name": "Invalid FG Catalog",
                "version": "1.0",
                "identifier": "invalid-catalog",
                "functionallayer": [
                    {"name": "bad_layer_name", "components": ["comp1"]}
                ],
                "groups": {},
                "packages": {},
            }
        }
        write_res = write_draft_catalog(invalid_cat, self.workdir, "bad_catalog.json")
        verification = verify_catalog_draft(write_res["path"])
        self.assertEqual(verification["status"], "failed")
        self.assertEqual(verification["label"], "invalid draft")
        self.assertTrue(len(verification["errors"]) > 0)


class InputHandlingAndConfinementTests(unittest.TestCase):
    """TC-NFT-016: Security tests for adversarial inputs and workspace confinement."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()  # pylint: disable=consider-using-with
        self.workdir = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_shell_metacharacters_in_label_rejected(self):
        """Req-SEC-A-1: Shell metacharacters in group label must be refused."""
        for dangerous_label in ("fg;rm -rf /", "fg|reboot", "fg`whoami`", "fg$(id)", "fg&calc"):
            with self.subTest(label=dangerous_label):
                req = {
                    "label": dangerous_label,
                    "role": "slurm_node",
                    "os": "rhel",
                    "version": "10.0",
                    "arch": "x86_64",
                }
                res = evaluate_flexible_group_request(req)
                self.assertTrue(res["refused"])
                self.assertIsNone(res["draft"])

    def test_shell_metacharacters_in_package_name_rejected(self):
        """Req-SEC-A-1: Shell metacharacters in package names must be refused."""
        req = {
            "label": "gpu_node",
            "role": "slurm_node",
            "os": "rhel",
            "version": "10.0",
            "arch": "x86_64",
            "packages": ["curl;cat /etc/shadow"],
        }
        res = evaluate_flexible_group_request(req)
        self.assertTrue(res["refused"])
        self.assertIsNone(res["draft"])

    def test_path_traversal_in_label_rejected(self):
        """Req-SEC-A-1: Path traversal characters in label must be refused."""
        req = {
            "label": "../../etc/passwd",
            "role": "slurm_node",
            "os": "rhel",
            "version": "10.0",
            "arch": "x86_64",
        }
        res = evaluate_flexible_group_request(req)
        self.assertTrue(res["refused"])
        self.assertIsNone(res["draft"])

    def test_path_traversal_write_confined(self):
        """Req-SEC-A-2: Writes attempting to escape the working directory are rejected."""
        dummy_cat = {"catalog": {"name": "test"}}
        res = write_draft_catalog(dummy_cat, self.workdir, "../../../outside.json")
        self.assertFalse(res["success"])
        self.assertIn("Path escape rejected", res["error"])

    def test_overwriting_shipped_sample_catalog_rejected(self):
        """Req-SEC-A-2: Overwriting a shipped catalog directory must be rejected."""
        dummy_cat = {"catalog": {"name": "test"}}
        res = write_draft_catalog(dummy_cat, SHIPPED_CATALOGS_DIR, "slurm_x86_64.json")
        self.assertFalse(res["success"])
        self.assertIn("overwrite a shipped sample catalog", res["error"])

    def test_draft_file_permissions_are_0640(self):
        """Req-SEC-C-2: Written draft catalog file must have mode 0640 or stricter."""
        dummy_cat = {"catalog": {"name": "test"}}
        res = write_draft_catalog(dummy_cat, self.workdir, "perms_test.json")
        self.assertTrue(res["success"])
        mode = stat.S_IMODE(os.stat(res["path"]).st_mode)
        self.assertEqual(mode, 0o640)

    def test_nonexistent_working_directory_fails_safely(self):
        """Attempting to write to a nonexistent working directory fails gracefully."""
        dummy_cat = {"catalog": {"name": "test"}}
        res = write_draft_catalog(dummy_cat, "/nonexistent/path/for/omnia/test", "test.json")
        self.assertFalse(res["success"])
        self.assertIn("Working directory does not exist", res["error"])


class GoldenCatalogFixtureValidationTests(unittest.TestCase):
    """TC-FVT-021 & TC-FVT-022: Test golden catalog outputs with real catalog validators."""

    def test_golden_manual_valid_fg_catalog(self):
        """Golden valid manual FG catalog passes schema and business rule validation."""
        cat_path = (
            REPO_ROOT / "test" / "fixtures" / "catalogs" / "flexible_groups"
            / "manual_valid_fg_catalog.json"
        )
        res = verify_catalog_draft(cat_path)
        self.assertEqual(res["status"], "validated")
        self.assertEqual(res["label"], "validated")
        self.assertEqual(res["errors"], [])
        self.assertIn("catalog_schema.json", res["validators_run"])
        self.assertIn("repo_manager.catalog.validator", res["validators_run"])

    def test_golden_reviewed_generated_fg_catalog(self):
        """Golden operator-reviewed generated FG catalog passes validation."""
        cat_path = (
            REPO_ROOT / "test" / "fixtures" / "catalogs" / "flexible_groups"
            / "reviewed_generated_fg_catalog.json"
        )
        res = verify_catalog_draft(cat_path)
        self.assertEqual(res["status"], "validated")
        self.assertEqual(res["label"], "validated")

    def test_golden_invalid_missing_prefix_rejected(self):
        """Golden catalog missing mandatory 'fg_' prefix fails validation."""
        cat_path = (
            REPO_ROOT / "test" / "fixtures" / "catalogs" / "flexible_groups"
            / "invalid_missing_prefix_catalog.json"
        )
        res = verify_catalog_draft(cat_path)
        self.assertEqual(res["status"], "failed")
        self.assertTrue(any("mandatory 'fg_' prefix" in e for e in res["errors"]))

    def test_golden_invalid_count_exceeded_rejected(self):
        """Golden catalog with >10 flexible groups fails validation."""
        cat_path = (
            REPO_ROOT / "test" / "fixtures" / "catalogs" / "flexible_groups"
            / "invalid_count_exceeded_catalog.json"
        )
        res = verify_catalog_draft(cat_path)
        self.assertEqual(res["status"], "failed")
        self.assertTrue(any("maximum allowed is 10" in e for e in res["errors"]))

    def test_golden_invalid_architecture_rejected(self):
        """Golden catalog with unsupported architecture (ppc64le) fails validation."""
        cat_path = (
            REPO_ROOT / "test" / "fixtures" / "catalogs" / "flexible_groups"
            / "invalid_architecture_catalog.json"
        )
        res = verify_catalog_draft(cat_path)
        self.assertEqual(res["status"], "failed")
        self.assertTrue(any("unsupported architecture 'ppc64le'" in e for e in res["errors"]))

    def test_golden_unreviewed_generated_catalog_rejected(self):
        """Golden unreviewed generated catalog fails operator review gate."""
        cat_path = (
            REPO_ROOT / "test" / "fixtures" / "catalogs" / "flexible_groups"
            / "unreviewed_generated_catalog.json"
        )
        res = verify_catalog_draft(cat_path)
        self.assertEqual(res["status"], "failed")
        self.assertTrue(any("operator review approval" in e for e in res["errors"]))


class FVTAutomationCheckStepTests(unittest.TestCase):
    """End-to-end step verification tests for TC-FVT-021, TC-FVT-022, and TC-NFT-016."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()  # pylint: disable=consider-using-with
        self.workdir = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_check_ai_skill_fg_authoring_step(self):
        """BSM_FVT_EXECUTE_V122: verify complete authoring check step."""
        res = check_ai_skill_fg_authoring(self.workdir)
        self.assertTrue(res["success"], f"Step failed: {res['details']}")

    def test_check_ai_skill_fg_validator_backed_step(self):
        """BSM_FVT_EXECUTE_V123: verify complete validator-backed check step."""
        res = check_ai_skill_fg_validator_backed(self.workdir)
        self.assertTrue(res["success"], f"Step failed: {res['details']}")

    def test_check_ai_skill_fg_input_confinement_step(self):
        """BSM_NFT_010: verify complete security input and confinement check step."""
        res = check_ai_skill_fg_input_confinement(self.workdir)
        self.assertTrue(res["success"], f"Step failed: {res['details']}")


if __name__ == "__main__":
    unittest.main()
