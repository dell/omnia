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
"""TC-UT-004: Unit tests for the Hybrid Group Resolver contract.

Test plan reference:
  TEST-ER-ER-MAIN-003-fg-composition-validation § 6 (TC-UT-004)
  Priority: P1
  HLD mapping: Hybrid group resolver (HLD section 2.2)
  Related ER mapping: FR-2.1, FR-2.2
  Isolation boundary: Hybrid group resolver in Orchestrator; nodes, registries,
  and other domains mocked.

Verifies:
- Catalog entry first resolution
- Valid hybrid group resolution (mapping, name rules, build status)
- Complete image_override exception skipping build status matching
- Combined 10-group limit enforcement across catalog and non-catalog groups
- Specific, actionable error when group is missing from mapping
- Specific, actionable error when group is missing from functional_group_config.yml
- Specific, actionable error when group has no matching image entry in build_status.yml
- Specific, actionable error when group name violates the flexible group rule
- Strict prefix matching preventing cross-group image collision (TC-NFT-014)
"""

from __future__ import annotations

import sys
from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
ORCHESTRATOR_ROOT = REPO_ROOT / "src" / "orchestrator"
SOURCE_PLUGIN_ROOT = ORCHESTRATOR_ROOT / "plugins"
if str(SOURCE_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_PLUGIN_ROOT))

from module_utils.hybrid_group_resolver import (
    HybridGroupResolver,
    is_complete_image_override,
    is_flexible_group,
    is_valid_flexible_group_name,
    load_build_status_images,
    match_image_entry,
    parse_flexible_group_name,
)


class TestHybridGroupResolverContract:
    """TC-UT-004: Contract tests for HybridGroupResolver."""

    @pytest.fixture
    def valid_build_status(self):
        """Return a valid build_status dictionary with nested arch images."""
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

    @pytest.fixture
    def valid_fg_config(self):
        """Return a valid functional_group_config dict."""
        return {
            "common": {"boot_kernel_params": "console=ttyS0"},
            "groups": {
                "fg_gpu_rhel_10_0_x86_64": {
                    "boot_kernel_params": "numa=off",
                }
            },
        }

    def test_naming_rule_validation(self):
        """Verify is_valid_flexible_group_name adheres to fg_<label>_<os>_<version>_<arch>."""
        assert is_valid_flexible_group_name("fg_gpu_rhel_10_0_x86_64")
        assert is_valid_flexible_group_name("fg_custom_worker_node_rhel_10_2_x86_64")
        assert is_valid_flexible_group_name("fg_app_ubuntu_22_04_aarch64")

        # Invalid names
        assert not is_valid_flexible_group_name("fg_gpu")  # No OS, version, arch
        assert not is_valid_flexible_group_name("fg_gpu_x86_64")  # No OS, version
        assert not is_valid_flexible_group_name("fg_gpu_rhel_x86_64")  # No version
        assert not is_valid_flexible_group_name("slurm_node_rhel_10_0_x86_64")  # Not fg_
        assert not is_valid_flexible_group_name("fg_gpu_rhel_10_0_mips")  # Unsupported arch
        # SMD lowercases group labels, so uppercase letters are rejected (issue 2343)
        assert not is_valid_flexible_group_name("fg_Web_rhel_10_2_x86_64")
        assert not is_valid_flexible_group_name("fg_web_RHEL_10_2_x86_64")
        assert not is_valid_flexible_group_name("FG_web_rhel_10_2_x86_64")

    def test_catalog_entry_first_resolution(self, valid_build_status, valid_fg_config):
        """Catalog entry takes precedence; group is catalog-defined and succeeds without local config."""
        catalog_groups = {"fg_gpu_rhel_10_0_x86_64", "slurm_control_node_rhel_10_0_x86_64"}
        mapping_groups = {"fg_gpu_rhel_10_0_x86_64"}

        # Empty functional_group_config is fine for catalog-defined groups
        resolver = HybridGroupResolver(
            catalog_functional_groups=catalog_groups,
            mapping_groups=mapping_groups,
            functional_group_config={},
            build_status={},
        )

        resolution = resolver.resolve_group("fg_gpu_rhel_10_0_x86_64")
        assert resolution.is_flexible
        assert resolution.is_catalog_defined
        assert not resolution.is_hybrid
        assert resolution.is_valid
        assert len(resolution.errors) == 0

    def test_valid_hybrid_flexible_group_resolution(
        self, valid_build_status, valid_fg_config
    ):
        """Non-catalog flexible group is valid when mapped, configured, and present in build_status."""
        catalog_groups = {"slurm_control_node_rhel_10_0_x86_64"}
        mapping_groups = {"fg_gpu_rhel_10_0_x86_64"}

        resolver = HybridGroupResolver(
            catalog_functional_groups=catalog_groups,
            mapping_groups=mapping_groups,
            functional_group_config=valid_fg_config,
            build_status=valid_build_status,
        )

        resolution = resolver.resolve_group("fg_gpu_rhel_10_0_x86_64")
        assert resolution.is_flexible
        assert not resolution.is_catalog_defined
        assert resolution.is_hybrid
        assert resolution.is_valid
        assert resolution.matched_image is not None
        assert resolution.matched_image["kernel"] == "boot-images/fg_gpu/vmlinuz"

    def test_image_override_exception_skips_build_status(self, valid_fg_config):
        """Group with complete image_override needs no build_status entry."""
        catalog_groups = {"slurm_control_node_rhel_10_0_x86_64"}
        mapping_groups = {"fg_gpu_rhel_10_0_x86_64"}

        fg_config = {
            "groups": {
                "fg_gpu_rhel_10_0_x86_64": {
                    "image_override": {
                        "kernel": "custom/kernel",
                        "initrd": "custom/initrd",
                        "rootfs": "custom/rootfs",
                    }
                }
            }
        }

        # build_status is empty / missing
        resolver = HybridGroupResolver(
            catalog_functional_groups=catalog_groups,
            mapping_groups=mapping_groups,
            functional_group_config=fg_config,
            build_status={},
        )

        resolution = resolver.resolve_group("fg_gpu_rhel_10_0_x86_64")
        assert resolution.is_hybrid
        assert resolution.has_image_override
        assert resolution.is_valid
        assert len(resolution.errors) == 0

    def test_combined_ten_group_limit(self, valid_build_status):
        """Limit of 10 counts catalog-defined and non-catalog flexible groups together."""
        # 6 in catalog + 5 hybrid = 11 total flexible groups
        catalog_groups = {f"fg_cat{i}_rhel_10_0_x86_64" for i in range(1, 7)}
        mapping_groups = {f"fg_hyb{i}_rhel_10_0_x86_64" for i in range(1, 6)}
        fg_config = {
            "groups": {
                g: {"image_override": {"kernel": "k", "initrd": "i", "rootfs": "r"}}
                for g in mapping_groups
            }
        }

        resolver = HybridGroupResolver(
            catalog_functional_groups=catalog_groups,
            mapping_groups=mapping_groups,
            functional_group_config=fg_config,
            build_status={},
        )

        assert resolver.total_flexible_group_count() == 11
        errors = resolver.validate_all()
        assert errors, "Expected error when total flexible groups exceed 10"
        assert any("limit of ten" in e and "11" in e for e in errors)

    def test_invalid_group_name_fails(self, valid_build_status, valid_fg_config):
        """Invalid flexible group name fails naming the group and the rule."""
        resolver = HybridGroupResolver(
            catalog_functional_groups=set(),
            mapping_groups={"fg_gpu"},
            functional_group_config={"groups": {"fg_gpu": {}}},
            build_status=valid_build_status,
        )

        resolution = resolver.resolve_group("fg_gpu")
        assert not resolution.is_valid
        assert any("fg_gpu" in e and "flexible group naming rule" in e for e in resolution.errors)

    def test_missing_from_mapping_fails(self, valid_build_status, valid_fg_config):
        """Configured flexible group missing from mapping fails naming the group and mapping."""
        resolver = HybridGroupResolver(
            catalog_functional_groups=set(),
            mapping_groups={"fg_other_rhel_10_0_x86_64"},
            functional_group_config=valid_fg_config,
            build_status=valid_build_status,
        )

        # fg_gpu_rhel_10_0_x86_64 is in config, but NOT in mapping_groups
        resolution = resolver.resolve_group("fg_gpu_rhel_10_0_x86_64")
        assert not resolution.is_valid
        assert any("fg_gpu_rhel_10_0_x86_64" in e and "PXE mapping" in e for e in resolution.errors)

    def test_missing_from_config_fails(self, valid_build_status):
        """Mapped hybrid group missing from functional_group_config.yml fails naming the group and file."""
        resolver = HybridGroupResolver(
            catalog_functional_groups=set(),
            mapping_groups={"fg_gpu_rhel_10_0_x86_64"},
            functional_group_config={},
            build_status=valid_build_status,
        )

        resolution = resolver.resolve_group("fg_gpu_rhel_10_0_x86_64")
        assert not resolution.is_valid
        assert any(
            "fg_gpu_rhel_10_0_x86_64" in e and "functional_group_config.yml" in e
            for e in resolution.errors
        )

    def test_missing_build_status_image_fails(self, valid_fg_config):
        """Mapped hybrid group with no matching image and no override fails naming group and build_status."""
        resolver = HybridGroupResolver(
            catalog_functional_groups=set(),
            mapping_groups={"fg_gpu_rhel_10_0_x86_64"},
            functional_group_config=valid_fg_config,
            build_status={},  # No image entries
        )

        resolution = resolver.resolve_group("fg_gpu_rhel_10_0_x86_64")
        assert not resolution.is_valid
        assert any(
            "fg_gpu_rhel_10_0_x86_64" in e and "build_status.yml" in e
            for e in resolution.errors
        )

    def test_prefix_isolation_prevents_cross_group_match(self):
        """TC-NFT-014 (Req-SEC-I-5): fg_gpu and fg_gpu2 with only one image entry do not collide."""
        images = [
            {
                "functional_group": "fg_gpu_rhel_10_0_x86_64",
                "arch": "x86_64",
                "kernel": "boot/kernel1",
                "initrd": "boot/initrd1",
                "image": "boot/rootfs1",
            }
        ]

        # fg_gpu matches its own entry
        match1 = match_image_entry("fg_gpu_rhel_10_0_x86_64", images)
        assert match1 is not None
        assert match1["functional_group"] == "fg_gpu_rhel_10_0_x86_64"

        # fg_gpu2 sharing prefix "fg_gpu" must NOT match fg_gpu's image
        match2 = match_image_entry("fg_gpu2_rhel_10_0_x86_64", images)
        assert match2 is None, "fg_gpu2 must not cross-match fg_gpu image entry"
