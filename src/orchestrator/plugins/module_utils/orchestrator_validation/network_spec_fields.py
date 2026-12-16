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
"""Canonical ``network_spec.yml`` admin-network field names and deprecated aliases.

Single source for the validator and the playbook normalization step
(ER-ORCH-013 FR-10.1). Old names are accepted for one release; giving an
old and a new name with different values is an error.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# admin_network: deprecated name -> canonical name.
ADMIN_FIELD_ALIASES = {
    "subnet": "ipv4_subnet",
    "netmask_bits": "ipv4_netmask_bits",
    "primary_oim_admin_ip": "primary_oim_admin_ipv4",
    "primary_oim_bmc_ip": "primary_oim_bmc_ipv4",
    "router": "ipv4_router",
    "dynamic_range": "ipv4_dynamic_range",
}

# admin_network.additional_subnets[] entry: deprecated key -> canonical key.
# The list itself keeps the name ``additional_subnets``.
SUBNET_ENTRY_ALIASES = {
    "subnet": "ipv4_subnet",
    "netmask_bits": "ipv4_netmask_bits",
    "router": "ipv4_router",
    "dynamic_range": "ipv4_dynamic_range",
}


@dataclass
class AliasResult:
    """Outcome of resolving the aliases of one mapping."""

    data: dict[str, Any]
    deprecated: list[tuple[str, str]] = field(default_factory=list)
    conflicts: list[tuple[str, Any, str, Any]] = field(default_factory=list)


def _same(first: Any, second: Any) -> bool:
    """Compare two field values as the operator sees them."""
    return str(first).strip() == str(second).strip()


def resolve_aliases(
    config: dict[str, Any], aliases: dict[str, str], keep_deprecated: bool = False
) -> AliasResult:
    """Return ``config`` with canonical names and the deprecations and conflicts found.

    Args:
        config: One mapping (an ``admin_network`` or an additional-subnet entry).
        aliases: Deprecated name -> canonical name.
        keep_deprecated: Also keep (or fill) the old names with the canonical
            value, for consumers that still read them during the transition.
    """
    data = dict(config)
    result = AliasResult(data=data)
    for old, new in aliases.items():
        if old not in config:
            if keep_deprecated and new in config:
                data[old] = config[new]
            continue
        result.deprecated.append((old, new))
        if new in config and not _same(config[old], config[new]):
            result.conflicts.append((old, config[old], new, config[new]))
            continue
        data.setdefault(new, config[old])
        if not keep_deprecated:
            data.pop(old, None)
    return result


def resolve_admin_network(
    admin_config: dict[str, Any], keep_deprecated: bool = False
) -> tuple[dict[str, Any], list[tuple[str, str, str]], list[tuple[str, str, Any, str, Any]]]:
    """Resolve aliases of an ``admin_network`` and of each additional subnet entry.

    Returns:
        (normalized admin_network,
         [(label, old, new)] deprecations,
         [(label, old, old_value, new, new_value)] conflicts)
        Labels are relative, e.g. ``admin_network`` or
        ``admin_network.additional_subnets[0]``.
    """
    top = resolve_aliases(admin_config, ADMIN_FIELD_ALIASES, keep_deprecated)
    deprecated = [("admin_network", old, new) for old, new in top.deprecated]
    conflicts = [("admin_network", *item) for item in top.conflicts]

    subnets = top.data.get("additional_subnets")
    if isinstance(subnets, list):
        normalized_subnets = []
        for index, entry in enumerate(subnets):
            if not isinstance(entry, dict):
                normalized_subnets.append(entry)
                continue
            label = f"admin_network.additional_subnets[{index}]"
            sub = resolve_aliases(entry, SUBNET_ENTRY_ALIASES, keep_deprecated)
            deprecated.extend((label, old, new) for old, new in sub.deprecated)
            conflicts.extend((label, *item) for item in sub.conflicts)
            normalized_subnets.append(sub.data)
        top.data["additional_subnets"] = normalized_subnets
    return top.data, deprecated, conflicts


def normalize_networks(network_data: Any, keep_deprecated: bool = True) -> Any:
    """Normalize ``admin_network`` inside a merged ``network_data`` dict or a ``Networks`` list.

    Raises:
        ValueError: when an old and a new name carry different values.
    """
    def _fix(admin: Any) -> Any:
        if not isinstance(admin, dict):
            return admin
        data, _, conflicts = resolve_admin_network(admin, keep_deprecated)
        if conflicts:
            raise ValueError(conflict_text(conflicts))
        return data

    if isinstance(network_data, list):
        return [
            {**entry, "admin_network": _fix(entry["admin_network"])}
            if isinstance(entry, dict) and "admin_network" in entry
            else entry
            for entry in network_data
        ]
    if isinstance(network_data, dict) and "admin_network" in network_data:
        return {**network_data, "admin_network": _fix(network_data["admin_network"])}
    return network_data


def conflict_text(conflicts: list[tuple[str, str, Any, str, Any]]) -> str:
    """Human-readable text for alias conflicts."""
    return "; ".join(
        f"{label}: {old} ({old_value!r}) and {new} ({new_value!r}) differ; "
        f"set only {new} ({old} is deprecated)"
        for label, old, old_value, new, new_value in conflicts
    )
