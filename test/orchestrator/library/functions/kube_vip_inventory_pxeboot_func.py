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

# pylint: disable=line-too-long
"""kube_vip_group inventory check for the Kubernetes API endpoint mode (ER-ORCH-012).

Story: ER-ORCH-012-haproxy-verification-and-telemetry-alias
ER test-plan case: TC-FVT-036
"""

import os
from typing import Any, Dict

from ..vars.pxeboot_vars import KUBERNETES_CONTROL_PLANE_PREFIX
from ..vars.provision_vars import ORCHESTRATOR_INVENTORY
from ._kubernetes_helpers import is_haproxy_endpoint_mode
from ._prepare_helpers import read_yaml_mapping
from ._pxeboot_helpers import runtime_exception, runtime_result
from ._workload_helpers import kubernetes_context as _context
from ._workload_helpers import optional_skip as _skip

_VIP_HOST = "kube-vip"


def _group_addresses(inventory: dict) -> Dict[str, Dict[str, str]]:
    """Return ``{group: {host: ansible_host}}`` from the generated orchestrator inventory."""
    children = (inventory.get("all") or {}).get("children")
    if not isinstance(children, dict):
        raise TypeError("orchestrator_inventory.yml all.children must be a mapping")
    return {
        name: {
            str(host): str((variables or {}).get("ansible_host") or "")
            for host, variables in ((group or {}).get("hosts") or {}).items()
        }
        for name, group in children.items()
    }


def check_kube_vip_group_inventory(host) -> Dict[str, Any]:  # pylint: disable=too-many-locals
    """TC-FVT-036: kube_vip_group is blank in multi-subnet mode and holds the VIP in flat mode.

    Reads the inventory that generate_inventories wrote and checks:
    - Multi-subnet mode: kube_vip_group is written with a blank address, the
      virtual_ip_address of omnia_config.yml is not published, and the control-plane
      groups list every mapped control plane with its admin address
    - Flat mode: kube_vip_group holds the floating virtual IP
    """
    summary = "kube_vip_group in the generated inventory follows the API endpoint mode"
    try:
        context, rows, _control, config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        haproxy_mode = is_haproxy_endpoint_mode(rows, context.get("network_spec") or {})
        inventory = read_yaml_mapping(
            host, os.path.join(context["output_dir"], ORCHESTRATOR_INVENTORY)
        )
        groups = _group_addresses(inventory)
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    configured_vip = str((config or {}).get("virtual_ip_address") or "")
    published = groups.get("kube_vip_group", {}).get(_VIP_HOST)
    fields: list[tuple[str, object]] = [
        ("Mode", "multi-subnet (HAProxy)" if haproxy_mode else "flat (kube-vip)"),
        ("Configured virtual_ip_address", configured_vip or "(none)"),
        ("Published kube_vip_group address", "(group not written)" if published is None else published or "(blank)"),
    ]
    failures: list[str] = []
    if haproxy_mode:
        if published is None:
            failures.append("kube_vip_group is not written; it must be present with a blank address")
        elif published:
            failures.append(f"kube_vip_group publishes {published}; a multi-subnet cluster has no floating VIP")
        listed = {
            address
            for name, hosts in groups.items()
            if name.startswith(KUBERNETES_CONTROL_PLANE_PREFIX)
            for address in hosts.values()
        }
        missing = sorted(
            row["ADMIN_IP"]
            for row in rows
            if row.get("EXPECTED_FUNCTIONAL_GROUP", "").startswith(KUBERNETES_CONTROL_PLANE_PREFIX)
            and row["ADMIN_IP"] not in listed
        )
        fields.append(("Control planes missing from the inventory", ", ".join(missing) or "none"))
        if missing:
            failures.append(f"Control-plane groups do not list {', '.join(missing)}")
    elif not configured_vip:
        failures.append("A flat cluster has no virtual_ip_address in omnia_config.yml")
    elif published != configured_vip:
        failures.append(f"kube_vip_group holds {published!r}; the flat cluster VIP is {configured_vip}")
    return runtime_result(not failures, summary, fields, "; ".join(failures))
