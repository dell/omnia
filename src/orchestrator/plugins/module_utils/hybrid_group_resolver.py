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
"""Hybrid functional group resolver and validator.

This module resolves and validates flexible functional groups (fg_*) for the
hybrid catalog case (ER-MAIN-003 FR-2.1, FR-2.2, FR-2.3, TC-UT-004):
- Resolves catalog-defined flexible groups first.
- For flexible groups without a catalog entry (the hybrid case):
  * Validates the group naming rule: fg_<label>_<os>_<version>_<arch>
  * Verifies presence in the reviewed PXE mapping file
  * Verifies configuration in functional_group_config.yml
  * Matches group to an image entry in build_status.yml by prefix and architecture,
    skipping the image match when a complete image_override is present
  * Enforces the combined ten-group limit across catalog and non-catalog flexible groups.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from logging import Logger
from typing import Any

import yaml

try:
    from orchestrator_validation.messages import orchestrator_messages as msg
except ImportError:
    try:
        from ansible.module_utils.orchestrator_validation.messages import (
            orchestrator_messages as msg,
        )
    except ImportError:
        from .orchestrator_validation.messages import orchestrator_messages as msg

MAX_FLEXIBLE_GROUPS = 10
FLEXIBLE_GROUP_PREFIX = "fg_"
SUPPORTED_ARCHITECTURES = ("x86_64", "aarch64")

# Flexible group name must match: fg_<label>_<os>_<version>_<arch>, in lowercase
# (SMD lowercases group labels, so a name with an uppercase letter would not match
# the group that SMD stores).
FLEXIBLE_GROUP_NAME_PATTERN = re.compile(
    r"^fg_(?P<label>[a-z0-9]+(?:[a-z0-9_-]*[a-z0-9]+)?)_"
    r"(?P<os>[a-z]+)_(?P<version>\d+(?:_\d+)*)_"
    r"(?P<arch>x86_64|aarch64)$"
)

IMAGE_OVERRIDE_KEYS = ("kernel", "initrd", "rootfs")


def is_flexible_group(group: str) -> bool:
    """Return whether a functional group name starts with the mandatory fg_ prefix."""
    return bool(group and str(group).lower().startswith(FLEXIBLE_GROUP_PREFIX))


def is_valid_flexible_group_name(group: str) -> bool:
    """Check if group name matches the rule: fg_<label>_<os>_<version>_<arch>."""
    if not is_flexible_group(group):
        return False
    return bool(FLEXIBLE_GROUP_NAME_PATTERN.fullmatch(str(group).strip()))


def parse_flexible_group_name(group: str) -> dict[str, str] | None:
    """Parse flexible group name components if valid, else return None."""
    if not is_flexible_group(group):
        return None
    match = FLEXIBLE_GROUP_NAME_PATTERN.fullmatch(str(group).strip())
    if not match:
        return None
    return match.groupdict()


def group_architecture(group: str) -> str | None:
    """Return architecture suffix of functional group name, if supported."""
    for arch in SUPPORTED_ARCHITECTURES:
        if group.endswith(f"_{arch}"):
            return arch
    return None


def is_complete_image_override(scope: dict[str, Any] | None) -> bool:
    """Check if a group scope provides a complete {kernel, initrd, rootfs} override."""
    if not isinstance(scope, dict):
        return False
    override = scope.get("image_override")
    if not isinstance(override, dict):
        return False
    return all(
        isinstance(override.get(key), str) and bool(override[key].strip())
        for key in IMAGE_OVERRIDE_KEYS
    )


def resolve_build_status_path(
    config_data: dict[str, Any] | None,
    input_project_dir: str | None = None,
) -> str | None:
    """Resolve build_status.yml path from config, environment, or project default."""
    cfg = config_data if isinstance(config_data, dict) else {}
    configured_path = cfg.get("image_build_manager_output_path")
    if configured_path:
        cand = os.path.realpath(str(configured_path))
        if os.path.isdir(cand):
            cand = os.path.join(cand, "build_status.yml")
        if os.path.isfile(cand):
            return cand

    env_path = os.getenv("IMAGE_BUILD_MANAGER_OUTPUT_PATH") or os.getenv(
        "BUILD_STATUS_FILE_PATH"
    )
    if env_path:
        cand = os.path.realpath(env_path)
        if os.path.isdir(cand):
            cand = os.path.join(cand, "build_status.yml")
        if os.path.isfile(cand):
            return cand

    if input_project_dir:
        cand = os.path.realpath(os.path.join(input_project_dir, "build_status.yml"))
        if os.path.isfile(cand):
            return cand

    omnia_data_path = os.getenv("OMNIA_DATA_PATH") or "/opt/omnia"
    project_name = os.getenv("OMNIA_PROJECT_NAME") or "project_default"
    default_path = os.path.realpath(
        os.path.join(
            omnia_data_path,
            "image_build_manager",
            "output",
            project_name,
            "build_status.yml",
        )
    )
    if os.path.isfile(default_path):
        return default_path
    return None


def load_build_status_data(
    build_status_input: str | dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Load build status YAML safely without object construction."""
    if isinstance(build_status_input, dict):
        return build_status_input
    if isinstance(build_status_input, str) and os.path.isfile(build_status_input):
        try:
            with open(build_status_input, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            return data if isinstance(data, dict) else None
        except (OSError, UnicodeError, yaml.YAMLError):
            return None
    return None


def _extract_nested_arch_images(
    item: dict[str, Any], images: list[dict[str, Any]]
) -> None:
    """Extract nested architecture entries from a functional_group_images item."""
    for arch in SUPPORTED_ARCHITECTURES:
        arch_entries = item.get(arch)
        if not isinstance(arch_entries, list):
            continue
        for entry in arch_entries:
            if isinstance(entry, dict) and entry.get("functional_group"):
                images.append(
                    {
                        "functional_group": str(entry["functional_group"]),
                        "arch": arch,
                        "kernel": str(entry.get("kernel") or ""),
                        "initrd": str(entry.get("initrd") or ""),
                        "image": str(
                            entry.get("image") or entry.get("rootfs") or ""
                        ),
                    }
                )


def load_build_status_images(
    build_status_input: str | dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Extract and normalize all functional group image entries from build_status."""
    data = load_build_status_data(build_status_input)
    if not data or not isinstance(data, dict):
        return []

    images: list[dict[str, Any]] = []

    # Format 1: functional_group_images list (nested arch dicts or flat dicts)
    fg_images = data.get("functional_group_images")
    if isinstance(fg_images, list):
        for item in fg_images:
            if isinstance(item, dict):
                _extract_nested_arch_images(item, images)
                # Flat format: {"functional_group": "...", "kernel": "...", ...}
                if item.get("functional_group"):
                    fg_name = str(item["functional_group"])
                    arch = group_architecture(fg_name) or "x86_64"
                    images.append(
                        {
                            "functional_group": fg_name,
                            "arch": arch,
                            "kernel": str(item.get("kernel") or ""),
                            "initrd": str(item.get("initrd") or ""),
                            "image": str(
                                item.get("image") or item.get("rootfs") or ""
                            ),
                        }
                    )

    # Format 2: build_status top-level dict mapping fg_name -> artifact dict
    bs_dict = data.get("build_status")
    if isinstance(bs_dict, dict):
        for fg_name, entry in bs_dict.items():
            if isinstance(entry, dict):
                arch = group_architecture(fg_name) or "x86_64"
                images.append(
                    {
                        "functional_group": str(fg_name),
                        "arch": arch,
                        "kernel": str(entry.get("kernel") or ""),
                        "initrd": str(entry.get("initrd") or ""),
                        "image": str(entry.get("image") or entry.get("rootfs") or ""),
                    }
                )

    return images


def match_image_entry(
    group: str, image_entries: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Match image entry by prefix and architecture, preventing cross-group matches.

    Req-SEC-I-5 (TC-NFT-014): Groups sharing a prefix (e.g. fg_gpu and fg_gpu2)
    must strictly match only their own image entry.
    """
    group_arch = group_architecture(group)
    parsed = parse_flexible_group_name(group)
    label = parsed["label"] if parsed else None

    for entry in image_entries:
        entry_fg = entry.get("functional_group", "")
        entry_arch = entry.get("arch") or group_architecture(entry_fg)
        if group_arch and entry_arch and group_arch != entry_arch:
            continue

        # Check required artifacts are present and non-empty
        if not entry.get("kernel") or not entry.get("initrd") or not entry.get("image"):
            continue

        # 1. Exact match
        if entry_fg == group:
            return entry

        # 2. Strict prefix and architecture match by label
        if label:
            entry_parsed = parse_flexible_group_name(entry_fg)
            if entry_parsed and entry_parsed["label"] == label:
                return entry
            # Pattern matching: fg_<label>_..._<arch>
            pattern = re.compile(
                rf"^fg_{re.escape(label)}_(?:[a-zA-Z0-9]+_)*{re.escape(group_arch or '')}$"
            )
            if pattern.fullmatch(entry_fg):
                return entry
        else:
            # Fallback for non-canonical flexible group matching by exact prefix
            prefix = re.sub(r"_(x86_64|aarch64)$", "", group)
            if entry_fg.startswith(f"{prefix}_") or entry_fg == prefix:
                return entry

    return None


@dataclass
class HybridGroupResolution:
    """Resolution details for a single functional group."""

    group: str
    is_flexible: bool = False
    is_catalog_defined: bool = False
    is_hybrid: bool = False
    has_image_override: bool = False
    matched_image: dict[str, Any] | None = None
    errors: list[str] = field(default_factory=list)

    @property
    def is_valid(self) -> bool:
        """Return True if resolution succeeded with no errors."""
        return len(self.errors) == 0


class HybridGroupResolver:
    """Component for resolving and validating functional groups for the hybrid case."""

    def __init__(
        self,
        catalog_functional_groups: set[str] | list[str] | None = None,
        mapping_groups: set[str] | list[str] | None = None,
        functional_group_config: dict[str, Any] | None = None,
        build_status: dict[str, Any] | str | list[dict[str, Any]] | None = None,
    ):
        self.catalog_groups = set(catalog_functional_groups or [])
        self.catalog_fg_groups = {
            g for g in self.catalog_groups if is_flexible_group(g)
        }
        self.mapping_groups = set(mapping_groups or [])
        self.config_data = (
            functional_group_config if isinstance(functional_group_config, dict) else {}
        )
        self.config_groups = self.config_data.get("groups") or {}
        if not isinstance(self.config_groups, dict):
            self.config_groups = {}

        if isinstance(build_status, list):
            self.image_entries = build_status
        else:
            self.image_entries = load_build_status_images(build_status)

    def is_in_catalog(self, group: str) -> bool:
        """Check if group matches any entry in the catalog."""
        if group in self.catalog_groups:
            return True
        # Check matching identity
        parsed = parse_flexible_group_name(group)
        if not parsed:
            return False
        for cat_group in self.catalog_fg_groups:
            cat_parsed = parse_flexible_group_name(cat_group)
            if (
                cat_parsed
                and cat_parsed["label"] == parsed["label"]
                and cat_parsed["arch"] == parsed["arch"]
                and cat_parsed["os"] == parsed["os"]
            ):
                return True
        return False

    def resolve_group(
        self, group: str, row: int | None = None
    ) -> HybridGroupResolution:
        """Resolve one functional group according to hybrid rules."""
        if not is_flexible_group(group):
            return HybridGroupResolution(group=group, is_flexible=False)

        # 1. Catalog entry first
        if self.is_in_catalog(group):
            return HybridGroupResolution(
                group=group,
                is_flexible=True,
                is_catalog_defined=True,
                is_hybrid=False,
            )

        # 2. Hybrid case: non-catalog flexible group
        errors: list[str] = []

        # Validate name rule
        if not is_valid_flexible_group_name(group):
            errors.append(msg.pxe_mapping_flexible_group_name_rule_msg(group, row))

        # Validate PXE mapping presence
        if self.mapping_groups and group not in self.mapping_groups:
            errors.append(msg.flexible_group_missing_mapping_msg(group))

        # Validate functional_group_config.yml presence
        group_scope = self.config_groups.get(group)
        if group_scope is None or not isinstance(group_scope, dict):
            errors.append(msg.flexible_group_missing_config_msg(group))
            group_scope = {}

        # Validate image override or build_status.yml entry
        has_override = is_complete_image_override(group_scope)
        matched_image = None
        if not has_override:
            matched_image = match_image_entry(group, self.image_entries)
            if not matched_image:
                errors.append(msg.flexible_group_missing_image_msg(group))

        return HybridGroupResolution(
            group=group,
            is_flexible=True,
            is_catalog_defined=False,
            is_hybrid=True,
            has_image_override=has_override,
            matched_image=matched_image,
            errors=errors,
        )

    def total_flexible_group_count(self) -> int:
        """Count catalog-defined and non-catalog flexible groups together."""
        catalog_count = len(self.catalog_fg_groups)
        all_candidate_fgs = {
            g for g in (self.mapping_groups | set(self.config_groups.keys()))
            if is_flexible_group(g) and not self.is_in_catalog(g)
        }
        return catalog_count + len(all_candidate_fgs)

    def validate_all(self, logger: Logger | None = None) -> list[str]:
        """Validate all mapping and configured groups against hybrid rules."""
        all_errors: list[str] = []

        # Combined 10-group limit check
        total_count = self.total_flexible_group_count()
        if total_count > MAX_FLEXIBLE_GROUPS:
            all_errors.append(
                msg.flexible_groups_limit_exceeded_msg(
                    total_count, MAX_FLEXIBLE_GROUPS
                )
            )

        # Validate mapped groups
        checked_groups: set[str] = set()
        for group in sorted(self.mapping_groups):
            if is_flexible_group(group) and group not in checked_groups:
                checked_groups.add(group)
                res = self.resolve_group(group)
                all_errors.extend(res.errors)

        # Validate configured groups not in mapping
        for group in sorted(self.config_groups.keys()):
            if is_flexible_group(group) and group not in checked_groups:
                checked_groups.add(group)
                res = self.resolve_group(group)
                all_errors.extend(res.errors)

        if logger:
            for error in all_errors:
                logger.error(error)

        return all_errors
