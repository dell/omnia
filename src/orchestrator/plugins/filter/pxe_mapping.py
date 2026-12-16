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
"""Ansible filters that give every PXE mapping reader the canonical column names."""

from __future__ import annotations

from typing import Any

from ansible.errors import AnsibleFilterError

try:
    from ansible.module_utils.orchestrator_validation import pxe_mapping_fields
except ImportError:
    # Fallback for linting and unit tests when ansible.module_utils is not in path
    import sys
    from pathlib import Path

    PLUGINS_ROOT = Path(__file__).resolve().parents[1]
    if str(PLUGINS_ROOT) not in sys.path:
        sys.path.insert(0, str(PLUGINS_ROOT))
    from module_utils.orchestrator_validation import pxe_mapping_fields


def normalize_pxe_mapping(rows: Any) -> Any:
    """Return ``rows`` with canonical column names (ADMIN_IPV4, BMC_IPV4, IB_IPV4).

    Accepts a list of rows, a dict keyed by a column, or a ``read_csv``
    result, and returns the same shape. Old and new names for the same column
    in one file fail.
    """
    try:
        return pxe_mapping_fields.normalize_rows(rows)
    except (pxe_mapping_fields.MappingHeaderError, TypeError) as exc:
        raise AnsibleFilterError(str(exc)) from exc


def pxe_mapping_deprecated_columns(rows: Any) -> list[str]:
    """Return the deprecated column names used by ``rows`` (for a warning)."""
    return pxe_mapping_fields.used_deprecated_columns(rows)


def pxe_ipv6_allowed(value: Any) -> bool:
    """Return True when ``value`` is a global-unicast or unique-local IPv6 address."""
    return pxe_mapping_fields.is_global_or_ula(value)


def pxe_bmc_endpoints(rows: Any) -> list[dict[str, Any]]:
    """Add the iDRAC address choice (BMC_IPV6 first, BMC_IPV4 otherwise) to each row."""
    if not isinstance(rows, list):
        raise AnsibleFilterError("pxe_bmc_endpoints expects a list of mapping rows")
    return pxe_mapping_fields.with_bmc_endpoints(rows)


class FilterModule:
    """Ansible filter plugin class."""

    def filters(self) -> dict[str, Any]:
        """Return the filter mapping."""
        return {
            "normalize_pxe_mapping": normalize_pxe_mapping,
            "pxe_bmc_endpoints": pxe_bmc_endpoints,
            "pxe_ipv6_allowed": pxe_ipv6_allowed,
            "pxe_mapping_deprecated_columns": pxe_mapping_deprecated_columns,
        }
