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
"""Canonical PXE mapping column names and their deprecated aliases.

Single source for every Orchestrator reader of ``pxe_mapping_file.csv``
(ER-ORCH-013 FR-1.2, FR-10.1). Readers locate columns by name; the old
names are accepted for one release and are mapped to the new names here.
"""

from __future__ import annotations

import ipaddress
from typing import Any, Iterable

CANONICAL_HEADERS = (
    "FUNCTIONAL_GROUP_NAME",
    "GROUP_NAME",
    "SERVICE_TAG",
    "PARENT_SERVICE_TAG",
    "HOSTNAME",
    "ADMIN_MAC",
    "ADMIN_IPV4",
    "BMC_MAC",
    "BMC_IPV4",
    "IB_NIC_NAME",
    "IB_IPV4",
    "IB_IPV6",
    "ADMIN_IPV6",
    "BMC_IPV6",
)

# Deprecated column name -> canonical column name.
DEPRECATED_ALIASES = {
    "ADMIN_IP": "ADMIN_IPV4",
    "BMC_IP": "BMC_IPV4",
    "IB_IP": "IB_IPV4",
}

# Optional columns that are added empty when a file does not carry them.
OPTIONAL_COLUMNS = ("IB_NIC_NAME", "IB_IPV4", "IB_IPV6", "ADMIN_IPV6", "BMC_IPV6")

# Columns that may follow the canonical header (ER-DISC-003 FR-5.1).
TRAILING_OPTIONAL_COLUMNS = ("XNAME",)


class MappingHeaderError(ValueError):
    """Raised when a mapping header uses an old and a new name for one column."""


def header_conflicts(header: Iterable[str]) -> list[tuple[str, str]]:
    """Return (old, new) pairs that are both present in ``header``."""
    names = {str(name).strip() for name in header}
    return [(old, new) for old, new in DEPRECATED_ALIASES.items() if old in names and new in names]


def deprecated_columns(header: Iterable[str]) -> list[str]:
    """Return the deprecated column names used in ``header``, in header order."""
    return [str(name).strip() for name in header if str(name).strip() in DEPRECATED_ALIASES]


def canonical_header(header: Iterable[str]) -> list[str]:
    """Map a header to canonical names; raise on a mixed old/new header."""
    header = [str(name).strip() for name in header]
    conflicts = header_conflicts(header)
    if conflicts:
        raise MappingHeaderError(conflict_message(conflicts))
    return [DEPRECATED_ALIASES.get(name, name) for name in header]


def conflict_message(conflicts: list[tuple[str, str]]) -> str:
    """Build the error text for a header that mixes old and new names."""
    pairs = ", ".join(f"{old} and {new}" for old, new in conflicts)
    return (
        f"pxe_mapping_file.csv has both {pairs}. Use only the new column "
        f"name ({', '.join(new for _, new in conflicts)}); the old name is "
        "deprecated."
    )


def normalize_row(row: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of ``row`` with canonical keys, trimmed values and optional columns."""
    conflicts = header_conflicts(row.keys())
    if conflicts:
        raise MappingHeaderError(conflict_message(conflicts))
    normalized: dict[str, Any] = {}
    for key, value in row.items():
        name = str(key).strip()
        canonical = DEPRECATED_ALIASES.get(name, name)
        normalized[canonical] = value.strip() if isinstance(value, str) else value
    for name in OPTIONAL_COLUMNS:
        normalized.setdefault(name, "")
    return normalized


def normalize_rows(rows: Any) -> Any:
    """Normalize mapping rows given as a list, a keyed dict or a read_csv result.

    The return value has the same shape as the input:
    - list of rows -> list of rows
    - dict of key -> row (``read_csv`` with ``key``) -> dict with the same keys
    - ``read_csv`` result with ``list`` and/or ``dict`` -> same structure
    """
    if isinstance(rows, list):
        return [normalize_row(row) for row in rows]
    if isinstance(rows, dict):
        if "list" in rows or "dict" in rows:
            result = dict(rows)
            if isinstance(rows.get("list"), list):
                result["list"] = [normalize_row(row) for row in rows["list"]]
            if isinstance(rows.get("dict"), dict):
                result["dict"] = {key: normalize_row(row) for key, row in rows["dict"].items()}
            return result
        if rows and not all(isinstance(row, dict) for row in rows.values()):
            # A module result without rows (for example a skipped read_csv).
            return rows
        return {key: normalize_row(row) for key, row in rows.items()}
    raise TypeError(f"Unsupported PXE mapping value of type {type(rows).__name__}")


def used_deprecated_columns(rows: Any) -> list[str]:
    """Return the deprecated column names present in the first row of ``rows``."""
    sample: Any = rows
    if isinstance(rows, dict) and ("list" in rows or "dict" in rows):
        sample = rows.get("list") or list((rows.get("dict") or {}).values())
    elif isinstance(rows, dict):
        sample = list(rows.values())
    if not sample:
        return []
    return deprecated_columns(sample[0].keys())


def bmc_endpoint(row: dict[str, Any]) -> dict[str, str]:
    """Return the iDRAC address choice of one normalized mapping row (ER-ORCH-013 FR-1.5).

    - ``endpoint``: ``BMC_IPV6`` when set, otherwise ``BMC_IPV4`` (bare address).
    - ``family``: ``ipv6``, ``ipv4`` or ``""`` when the row has no BMC address.
    - ``fallback``: ``BMC_IPV4`` when the endpoint is IPv6 and IPv4 is set, else ``""``.
    - ``host_key``: stable inventory name: ``BMC_IPV4`` when set (unchanged from
      the IPv4-only release), otherwise ``bmc-<SERVICE_TAG>``; a raw IPv6
      literal is never used as an inventory host name.
    """
    ipv4 = str(row.get("BMC_IPV4", "") or "").strip()
    ipv6 = str(row.get("BMC_IPV6", "") or "").strip()
    if ipv6:
        endpoint, family, fallback = ipv6, "ipv6", ipv4
    elif ipv4:
        endpoint, family, fallback = ipv4, "ipv4", ""
    else:
        endpoint, family, fallback = "", "", ""
    tag = str(row.get("SERVICE_TAG", "") or "").strip()
    host_key = ipv4 or (f"bmc-{tag}" if tag and ipv6 else "")
    return {"endpoint": endpoint, "family": family, "fallback": fallback, "host_key": host_key}


def is_global_or_ula(value: Any) -> bool:
    """Return True for a global-unicast or unique-local IPv6 address (ER-ORCH-013 FR-1.5).

    Link-local, loopback, multicast, unspecified and malformed values are
    rejected, as in the mapping validator.
    """
    try:
        addr = ipaddress.IPv6Address(str(value).strip())
    except ValueError:
        return False
    if addr.is_multicast or addr.is_link_local or addr.is_loopback or addr.is_unspecified:
        return False
    return addr.is_global or addr.is_private


def with_bmc_endpoints(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return copies of ``rows`` with BMC_ENDPOINT, BMC_FAMILY, BMC_FALLBACK and BMC_HOST_KEY."""
    result = []
    for row in rows:
        choice = bmc_endpoint(row)
        result.append(
            {
                **row,
                "BMC_ENDPOINT": choice["endpoint"],
                "BMC_FAMILY": choice["family"],
                "BMC_FALLBACK": choice["fallback"],
                "BMC_HOST_KEY": choice["host_key"],
            }
        )
    return result
