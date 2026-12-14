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
"""Ansible filter that gives playbooks the canonical admin_network field names."""

from __future__ import annotations

from typing import Any

from ansible.errors import AnsibleFilterError

try:
    from ansible.module_utils.orchestrator_validation import network_spec_fields
except ImportError:
    # Fallback for linting and unit tests when ansible.module_utils is not in path
    import sys
    from pathlib import Path

    PLUGINS_ROOT = Path(__file__).resolve().parents[1]
    if str(PLUGINS_ROOT) not in sys.path:
        sys.path.insert(0, str(PLUGINS_ROOT))
    from module_utils.orchestrator_validation import network_spec_fields


def normalize_network_spec_aliases(network_data: Any) -> Any:
    """Fill canonical names (ipv4_subnet, primary_oim_admin_ipv4, ...) in admin_network.

    Accepts the merged ``network_data`` dict or the raw ``Networks`` list and
    returns the same shape. Deprecated names stay filled with the same value
    for consumers that have not moved yet. An old and a new name with
    different values fail.
    """
    try:
        return network_spec_fields.normalize_networks(network_data, keep_deprecated=True)
    except ValueError as exc:
        raise AnsibleFilterError(f"network_spec: {exc}") from exc


class FilterModule:
    """Ansible filter plugin class."""

    def filters(self) -> dict[str, Any]:
        """Return the filter mapping."""
        return {"normalize_network_spec_aliases": normalize_network_spec_aliases}
