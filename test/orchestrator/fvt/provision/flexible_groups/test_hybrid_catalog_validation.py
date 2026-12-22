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
"""FVT and NFT tests for Orchestrator hybrid catalog and flexible group validation.

Mapped test cases:
- TC-FVT-002: Hybrid flexible group without a catalog entry is accepted (FR-2.1, AC-004)
- TC-FVT-003: Unmatched flexible group fails before any change (FR-2.2, AC-005)
- TC-FVT-004: Catalog-only behavior and group management flow (FR-2.3, AC-006)
- TC-NFT-007: Input validation and command safety (NFR-3)
- TC-NFT-014: Safe parsing, exact group matching and host key verification (NFR-3)
"""

# pylint: disable=redefined-outer-name,protected-access,wrong-import-position,unused-variable,import-error,unused-argument,line-too-long,too-few-public-methods

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

from library.functions import TestLogger
from library.vars import TEST_CASES as TC

REPO_ROOT = Path(__file__).resolve().parents[5]
ORCHESTRATOR_ROOT = REPO_ROOT / "src" / "orchestrator"
SOURCE_PLUGIN_ROOT = ORCHESTRATOR_ROOT / "plugins"
if str(SOURCE_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_PLUGIN_ROOT))

from module_utils.orchestrator_validation.validators import (
    pxe_mapping_validator,
    storage_config_validator,
)
from module_utils.hybrid_group_resolver import (
    is_valid_flexible_group_name,
    load_build_status_data,
    match_image_entry,
)


@pytest.fixture
def predefined_catalog():
    """Return a catalog with only predefined groups (no flexible groups)."""
    return {
        "catalog": {
            "functionallayer": [
                {"name": "service_kube_control_plane_rhel_10_0_x86_64"},
                {"name": "service_kube_node_rhel_10_0_x86_64"},
                {"name": "slurm_control_node_rhel_10_0_x86_64"},
                {"name": "slurm_node_rhel_10_0_x86_64"},
                {"name": "login_node_rhel_10_0_x86_64"},
                {"name": "os_rhel_10_0_x86_64"},
            ]
        }
    }


@pytest.fixture
def hybrid_build_status():
    """Return build_status with both predefined and flexible group images from config-mode."""
    return {
        "overall_status": "success",
        "image_build_type": "image-thrillhouse",
        "s3_configurations": {
            "endpoint_url": "http://192.0.2.10:9000",
            "bucket": "boot-images",
        },
        "functional_group_images": [
            {
                "x86_64": [
                    {
                        "functional_group": "slurm_control_node_rhel_10_0_x86_64",
                        "kernel": "boot-images/slurm/vmlinuz",
                        "initrd": "boot-images/slurm/initramfs.img",
                        "image": "boot-images/slurm/rootfs.squashfs",
                    },
                    {
                        "functional_group": "fg_gpu_rhel_10_0_x86_64",
                        "kernel": "boot-images/fg_gpu/vmlinuz",
                        "initrd": "boot-images/fg_gpu/initramfs.img",
                        "image": "boot-images/fg_gpu/rootfs.squashfs",
                    },
                ]
            }
        ],
    }


class TestTCFVT002HybridFlexibleGroupAccepted:
    """TC-FVT-002: Hybrid flexible group without a catalog entry is accepted (FR-2.1, AC-004)."""

    @pytest.mark.fvt
    @pytest.mark.flexible_groups
    @pytest.mark.order(42701)
    def test_configured_and_mapped_group_is_accepted(
        self, tmp_path, predefined_catalog, hybrid_build_status
    ):
        """Scenario: Configured and mapped group is accepted (AC-004)."""
        tc = TC["flexible_group_integrated_fixtures"]
        test_log = TestLogger(tc["title"], tc["id"])
        catalog_file = tmp_path / "catalog_rhel.json"
        catalog_file.write_text(json.dumps(predefined_catalog), encoding="utf-8")

        fg_config_file = tmp_path / "functional_group_config.yml"
        fg_config = {
            "groups": {
                "fg_gpu_rhel_10_0_x86_64": {
                    "boot_kernel_params": "numa=off",
                }
            }
        }
        fg_config_file.write_text(yaml.safe_dump(fg_config), encoding="utf-8")

        bs_file = tmp_path / "build_status.yml"
        bs_file.write_text(yaml.safe_dump(hybrid_build_status), encoding="utf-8")

        rows = [
            (
                1,
                {
                    "FUNCTIONAL_GROUP_NAME": "fg_gpu_rhel_10_0_x86_64",
                    "GROUP_NAME": "grp1",
                    "HOSTNAME": "node1",
                    "ADMIN_MAC": "00:11:22:33:44:01",
                    "ADMIN_IP": "10.0.0.1",
                },
            )
        ]

        errors: list[str] = []
        config_data = {
            "catalog_file_path": str(catalog_file),
            "image_build_manager_output_path": str(bs_file),
        }
        pxe_mapping_validator._validate_catalog_functional_groups(
            rows, config_data, str(tmp_path), errors, logger=None
        )

        assert not errors, f"Unexpected validation errors: {errors}"

    @pytest.mark.fvt
    @pytest.mark.flexible_groups
    @pytest.mark.order(42702)
    def test_predefined_and_flexible_images_from_one_config_mode_build(
        self, tmp_path, predefined_catalog, hybrid_build_status
    ):
        """Scenario: Predefined and flexible images from one config-mode build (AC-004)."""
        tc = TC["flexible_group_integrated_fixtures"]
        test_log = TestLogger(tc["title"], tc["id"])
        catalog_file = tmp_path / "catalog_rhel.json"
        catalog_file.write_text(json.dumps(predefined_catalog), encoding="utf-8")

        fg_config_file = tmp_path / "functional_group_config.yml"
        fg_config = {"groups": {"fg_gpu_rhel_10_0_x86_64": {}}}
        fg_config_file.write_text(yaml.safe_dump(fg_config), encoding="utf-8")

        bs_file = tmp_path / "build_status.yml"
        bs_file.write_text(yaml.safe_dump(hybrid_build_status), encoding="utf-8")

        rows = [
            (
                1,
                {
                    "FUNCTIONAL_GROUP_NAME": "slurm_control_node_rhel_10_0_x86_64",
                    "GROUP_NAME": "grp1",
                    "HOSTNAME": "node1",
                    "ADMIN_MAC": "00:11:22:33:44:01",
                    "ADMIN_IP": "10.0.0.1",
                },
            ),
            (
                2,
                {
                    "FUNCTIONAL_GROUP_NAME": "fg_gpu_rhel_10_0_x86_64",
                    "GROUP_NAME": "grp2",
                    "HOSTNAME": "node2",
                    "ADMIN_MAC": "00:11:22:33:44:02",
                    "ADMIN_IP": "10.0.0.2",
                },
            ),
        ]

        errors: list[str] = []
        config_data = {
            "catalog_file_path": str(catalog_file),
            "image_build_manager_output_path": str(bs_file),
        }
        pxe_mapping_validator._validate_catalog_functional_groups(
            rows, config_data, str(tmp_path), errors, logger=None
        )

        assert not errors, f"Both predefined and flexible groups must match: {errors}"

    @pytest.mark.fvt
    @pytest.mark.flexible_groups
    @pytest.mark.order(42703)
    def test_group_with_complete_image_override_skips_build_status(
        self, tmp_path, predefined_catalog
    ):
        """Scenario: Group with a complete image override (AC-004)."""
        tc = TC["flexible_group_integrated_fixtures"]
        test_log = TestLogger(tc["title"], tc["id"])
        catalog_file = tmp_path / "catalog_rhel.json"
        catalog_file.write_text(json.dumps(predefined_catalog), encoding="utf-8")

        fg_config_file = tmp_path / "functional_group_config.yml"
        fg_config = {
            "groups": {
                "fg_gpu_rhel_10_0_x86_64": {
                    "image_override": {
                        "kernel": "boot-images/kernel",
                        "initrd": "boot-images/initrd",
                        "rootfs": "boot-images/rootfs",
                    }
                }
            }
        }
        fg_config_file.write_text(yaml.safe_dump(fg_config), encoding="utf-8")

        # No build_status.yml created in tmp_path
        rows = [
            (
                1,
                {
                    "FUNCTIONAL_GROUP_NAME": "fg_gpu_rhel_10_0_x86_64",
                    "GROUP_NAME": "grp1",
                    "HOSTNAME": "node1",
                    "ADMIN_MAC": "00:11:22:33:44:01",
                    "ADMIN_IP": "10.0.0.1",
                },
            )
        ]

        errors: list[str] = []
        config_data = {"catalog_file_path": str(catalog_file)}
        pxe_mapping_validator._validate_catalog_functional_groups(
            rows, config_data, str(tmp_path), errors, logger=None
        )

        assert not errors, f"Override group should skip build_status check: {errors}"

    @pytest.mark.fvt
    @pytest.mark.flexible_groups
    @pytest.mark.order(42704)
    def test_name_violates_flexible_group_rule_fails(
        self, tmp_path, predefined_catalog
    ):
        """Scenario: Name violates the flexible group rule (AC-004)."""
        tc = TC["flexible_group_identity"]
        test_log = TestLogger(tc["title"], tc["id"])
        catalog_file = tmp_path / "catalog_rhel.json"
        catalog_file.write_text(json.dumps(predefined_catalog), encoding="utf-8")

        rows = [
            (
                1,
                {
                    "FUNCTIONAL_GROUP_NAME": "fg_gpu",
                    "GROUP_NAME": "grp1",
                    "HOSTNAME": "node1",
                    "ADMIN_MAC": "00:11:22:33:44:01",
                    "ADMIN_IP": "10.0.0.1",
                },
            )
        ]

        errors: list[str] = []
        pxe_mapping_validator._validate_names(
            1, rows[0][1], dns_enabled=False, errors=errors, logger=None
        )
        assert errors, "Expected validation failure for fg_gpu violating naming rule"
        assert any("fg_gpu" in e and "naming rule" in e for e in errors)

    @pytest.mark.fvt
    @pytest.mark.flexible_groups
    @pytest.mark.order(42705)
    def test_more_than_ten_flexible_groups_fails(
        self, tmp_path, hybrid_build_status
    ):
        """Scenario: More than ten flexible groups (AC-004)."""
        tc = TC["flexible_group_identity"]
        test_log = TestLogger(tc["title"], tc["id"])
        # 6 in catalog + 5 in mapping = 11 flexible groups
        cat_fg = [
            {"name": f"fg_cat{i}_rhel_10_0_x86_64"} for i in range(1, 7)
        ]
        catalog = {"catalog": {"functionallayer": cat_fg}}
        catalog_file = tmp_path / "catalog_rhel.json"
        catalog_file.write_text(json.dumps(catalog), encoding="utf-8")

        mapping_fgs = [f"fg_hyb{i}_rhel_10_0_x86_64" for i in range(1, 6)]
        fg_config = {
            "groups": {
                g: {"image_override": {"kernel": "k", "initrd": "i", "rootfs": "r"}}
                for g in mapping_fgs
            }
        }
        fg_config_file = tmp_path / "functional_group_config.yml"
        fg_config_file.write_text(yaml.safe_dump(fg_config), encoding="utf-8")

        rows = [
            (
                i + 1,
                {
                    "FUNCTIONAL_GROUP_NAME": g,
                    "GROUP_NAME": f"grp{i}",
                    "HOSTNAME": f"node{i}",
                    "ADMIN_MAC": f"00:11:22:33:44:{i:02x}",
                    "ADMIN_IP": f"10.0.0.{i+1}",
                },
            )
            for i, g in enumerate(mapping_fgs)
        ]

        errors: list[str] = []
        config_data = {"catalog_file_path": str(catalog_file)}
        pxe_mapping_validator._validate_catalog_functional_groups(
            rows, config_data, str(tmp_path), errors, logger=None
        )

        assert errors, "Expected error when flexible groups exceed 10"
        assert any("limit of ten" in e and "11" in e for e in errors)


class TestTCFVT003UnmatchedFlexibleGroup:
    """TC-FVT-003: Unmatched flexible group fails early (FR-2.2, AC-005)."""

    @pytest.mark.fvt
    @pytest.mark.flexible_groups
    @pytest.mark.order(42706)
    def test_group_matches_image_by_prefix_and_arch(
        self, tmp_path, predefined_catalog, hybrid_build_status
    ):
        """Scenario: Group matches its image by prefix and architecture (AC-005)."""
        tc = TC["flexible_group_routing"]
        test_log = TestLogger(tc["title"], tc["id"])
        catalog_file = tmp_path / "catalog_rhel.json"
        catalog_file.write_text(json.dumps(predefined_catalog), encoding="utf-8")

        fg_config_file = tmp_path / "functional_group_config.yml"
        fg_config = {"groups": {"fg_gpu_rhel_10_0_x86_64": {}}}
        fg_config_file.write_text(yaml.safe_dump(fg_config), encoding="utf-8")

        bs_file = tmp_path / "build_status.yml"
        bs_file.write_text(yaml.safe_dump(hybrid_build_status), encoding="utf-8")

        rows = [
            (
                1,
                {
                    "FUNCTIONAL_GROUP_NAME": "fg_gpu_rhel_10_0_x86_64",
                    "GROUP_NAME": "grp1",
                    "HOSTNAME": "node1",
                    "ADMIN_MAC": "00:11:22:33:44:01",
                    "ADMIN_IP": "10.0.0.1",
                },
            )
        ]

        errors: list[str] = []
        config_data = {
            "catalog_file_path": str(catalog_file),
            "image_build_manager_output_path": str(bs_file),
        }
        pxe_mapping_validator._validate_catalog_functional_groups(
            rows, config_data, str(tmp_path), errors, logger=None
        )
        assert not errors

    @pytest.mark.fvt
    @pytest.mark.flexible_groups
    @pytest.mark.order(42707)
    def test_no_matching_image_fails_early(
        self, tmp_path, predefined_catalog
    ):
        """Scenario: No matching image entry fails naming the group and missing item (AC-005)."""
        tc = TC["flexible_group_image_fallback"]
        test_log = TestLogger(tc["title"], tc["id"])
        catalog_file = tmp_path / "catalog_rhel.json"
        catalog_file.write_text(json.dumps(predefined_catalog), encoding="utf-8")

        fg_config_file = tmp_path / "functional_group_config.yml"
        fg_config = {"groups": {"fg_gpu_rhel_10_0_x86_64": {}}}
        fg_config_file.write_text(yaml.safe_dump(fg_config), encoding="utf-8")

        # Empty build_status
        bs_file = tmp_path / "build_status.yml"
        bs_file.write_text(yaml.safe_dump({"functional_group_images": []}), encoding="utf-8")

        rows = [
            (
                1,
                {
                    "FUNCTIONAL_GROUP_NAME": "fg_gpu_rhel_10_0_x86_64",
                    "GROUP_NAME": "grp1",
                    "HOSTNAME": "node1",
                    "ADMIN_MAC": "00:11:22:33:44:01",
                    "ADMIN_IP": "10.0.0.1",
                },
            )
        ]

        errors: list[str] = []
        config_data = {
            "catalog_file_path": str(catalog_file),
            "image_build_manager_output_path": str(bs_file),
        }
        pxe_mapping_validator._validate_catalog_functional_groups(
            rows, config_data, str(tmp_path), errors, logger=None
        )

        assert errors, "Expected error for missing build_status image"
        assert any(
            "fg_gpu_rhel_10_0_x86_64" in e and "build_status.yml" in e
            for e in errors
        )

    @pytest.mark.fvt
    @pytest.mark.flexible_groups
    @pytest.mark.order(42708)
    def test_no_config_entry_fails_early(
        self, tmp_path, predefined_catalog, hybrid_build_status
    ):
        """Scenario: Mapped group lacking functional_group_config.yml entry fails (AC-005)."""
        tc = TC["flexible_group_image_fallback"]
        test_log = TestLogger(tc["title"], tc["id"])
        catalog_file = tmp_path / "catalog_rhel.json"
        catalog_file.write_text(json.dumps(predefined_catalog), encoding="utf-8")

        # Empty functional_group_config.yml (group not configured)
        fg_config_file = tmp_path / "functional_group_config.yml"
        fg_config_file.write_text(yaml.safe_dump({"groups": {}}), encoding="utf-8")

        bs_file = tmp_path / "build_status.yml"
        bs_file.write_text(yaml.safe_dump(hybrid_build_status), encoding="utf-8")

        rows = [
            (
                1,
                {
                    "FUNCTIONAL_GROUP_NAME": "fg_gpu_rhel_10_0_x86_64",
                    "GROUP_NAME": "grp1",
                    "HOSTNAME": "node1",
                    "ADMIN_MAC": "00:11:22:33:44:01",
                    "ADMIN_IP": "10.0.0.1",
                },
            )
        ]

        errors: list[str] = []
        config_data = {
            "catalog_file_path": str(catalog_file),
            "image_build_manager_output_path": str(bs_file),
        }
        pxe_mapping_validator._validate_catalog_functional_groups(
            rows, config_data, str(tmp_path), errors, logger=None
        )

        assert errors, "Expected error for missing functional_group_config.yml entry"
        assert any(
            "fg_gpu_rhel_10_0_x86_64" in e and "functional_group_config.yml" in e
            for e in errors
        )


class TestTCFVT004CatalogOnlyAndStorageValidation:
    """TC-FVT-004: Catalog-only behavior and storage validation for hybrid case (FR-2.3, AC-006)."""

    @pytest.mark.fvt
    @pytest.mark.flexible_groups
    @pytest.mark.order(42709)
    def test_catalog_only_deployment_is_unchanged(
        self, tmp_path, predefined_catalog
    ):
        """Scenario: Catalog-only deployment is unchanged (AC-006)."""
        tc = TC["flexible_group_standard_regression"]
        test_log = TestLogger(tc["title"], tc["id"])
        catalog_file = tmp_path / "catalog_rhel.json"
        catalog_file.write_text(json.dumps(predefined_catalog), encoding="utf-8")

        rows = [
            (
                1,
                {
                    "FUNCTIONAL_GROUP_NAME": "slurm_node_rhel_10_0_x86_64",
                    "GROUP_NAME": "grp1",
                    "HOSTNAME": "node1",
                    "ADMIN_MAC": "00:11:22:33:44:01",
                    "ADMIN_IP": "10.0.0.1",
                },
            )
        ]

        errors: list[str] = []
        config_data = {"catalog_file_path": str(catalog_file)}
        pxe_mapping_validator._validate_catalog_functional_groups(
            rows, config_data, str(tmp_path), errors, logger=None
        )
        assert not errors, "Catalog-only deployment must pass without changes"

    @pytest.mark.fvt
    @pytest.mark.flexible_groups
    @pytest.mark.order(42710)
    def test_storage_validation_accepts_valid_hybrid_group(
        self, tmp_path, predefined_catalog, hybrid_build_status
    ):
        """Storage config validator accepts valid hybrid flexible group prefix."""
        tc = TC["flexible_group_routing"]
        test_log = TestLogger(tc["title"], tc["id"])
        catalog_file = tmp_path / "catalog_rhel.json"
        catalog_file.write_text(json.dumps(predefined_catalog), encoding="utf-8")

        fg_config_file = tmp_path / "functional_group_config.yml"
        fg_config = {"groups": {"fg_gpu_rhel_10_0_x86_64": {}}}
        fg_config_file.write_text(yaml.safe_dump(fg_config), encoding="utf-8")

        bs_file = tmp_path / "build_status.yml"
        bs_file.write_text(yaml.safe_dump(hybrid_build_status), encoding="utf-8")

        # Create mapping CSV with fg_gpu_rhel_10_0_x86_64
        mapping_file = tmp_path / "pxe_mapping_file.csv"
        mapping_content = (
            "FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,HOSTNAME,ADMIN_MAC,ADMIN_IP,BMC_MAC,BMC_IP\n"
            "fg_gpu_rhel_10_0_x86_64,grp1,ST01,,node1,00:11:22:33:44:01,10.0.0.1,ff:ee:dd:cc:bb:01,10.1.0.1\n"
        )
        mapping_file.write_text(mapping_content, encoding="utf-8")

        # Storage configuration targeting fg_gpu prefix
        storage_data = {
            "mounts": [
                {
                    "name": "gpu_mount",
                    "mount_point": "/mnt/gpu",
                    "server_share_path": "10.0.0.254:/data",
                    "filesystem_type": "nfs",
                    "functional_group_prefix": ["fg_gpu"],
                }
            ]
        }

        orchestrator_data = {
            "catalog_file_path": str(catalog_file),
            "pxe_mapping_file_path": str(mapping_file),
            "image_build_manager_output_path": str(bs_file),
        }

        errors = storage_config_validator.validate(
            storage_data, orchestrator_data, {}, str(tmp_path), logger=None
        )
        assert not errors, f"Storage validator should accept valid hybrid group: {errors}"


class TestTCNFT007CommandSafety:
    """TC-NFT-007: Input validation and command safety (NFR-3)."""

    @pytest.mark.fvt
    @pytest.mark.flexible_groups
    @pytest.mark.order(42711)
    def test_shell_metacharacters_rejected(self):
        """Shell metacharacters in group names are rejected before use."""
        tc = TC["flexible_group_identity"]
        test_log = TestLogger(tc["title"], tc["id"])
        malicious_names = [
            "fg_gpu;rm -rf /_rhel_10_0_x86_64",
            "fg_$(whoami)_rhel_10_0_x86_64",
            "fg_gpu`id`_rhel_10_0_x86_64",
            "fg_gpu|cat /etc/passwd_rhel_10_0_x86_64",
        ]
        for name in malicious_names:
            assert not is_valid_flexible_group_name(name), (
                f"Malicious name '{name}' must be rejected by naming pattern"
            )


class TestTCNFT014SafeParsingAndPrefixIsolation:
    """TC-NFT-014: Safe parsing, exact group matching and host key verification (NFR-3)."""

    @pytest.mark.fvt
    @pytest.mark.flexible_groups
    @pytest.mark.order(42712)
    def test_safe_parsing_prevents_arbitrary_object_construction(self, tmp_path):
        """YAML safe parsing blocks python object execution tags."""
        tc = TC["flexible_group_integrated_fixtures"]
        test_log = TestLogger(tc["title"], tc["id"])
        malicious_yaml = tmp_path / "malicious.yml"
        malicious_yaml.write_text(
            "overall_status: !!python/object/apply:os.system ['echo pwned']\n",
            encoding="utf-8",
        )
        data = load_build_status_data(str(malicious_yaml))
        assert data is None, "Malicious object construction tags must safely fail parsing"

    @pytest.mark.fvt
    @pytest.mark.flexible_groups
    @pytest.mark.order(42713)
    def test_prefix_isolation_no_cross_group_matches(self):
        """Groups sharing a prefix (fg_gpu vs fg_gpu2) do not cross-match image entries."""
        tc = TC["flexible_group_routing"]
        test_log = TestLogger(tc["title"], tc["id"])
        image_entries = [
            {
                "functional_group": "fg_gpu_rhel_10_0_x86_64",
                "arch": "x86_64",
                "kernel": "boot/kernel",
                "initrd": "boot/initrd",
                "image": "boot/rootfs",
            }
        ]

        # fg_gpu matches its entry
        match1 = match_image_entry("fg_gpu_rhel_10_0_x86_64", image_entries)
        assert match1 is not None

        # fg_gpu2 must NOT match fg_gpu's entry
        match2 = match_image_entry("fg_gpu2_rhel_10_0_x86_64", image_entries)
        assert match2 is None, "fg_gpu2 must not cross-match fg_gpu"
