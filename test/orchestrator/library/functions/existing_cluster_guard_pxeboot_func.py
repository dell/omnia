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
"""Existing-cluster mode guard check against the live cluster markers (ER-ORCH-012).

Story: ER-ORCH-012-flat-network-regression-verification
ER test-plan case: TC-FVT-016
"""

import importlib
import sys
from pathlib import Path
from typing import Any, Dict

from ..vars.pxeboot_vars import KUBERNETES_PREFIX
from ._kubernetes_helpers import is_haproxy_endpoint_mode
from ._pxeboot_helpers import runtime_exception, runtime_result
from ._workload_helpers import kubernetes_context as _context
from ._workload_helpers import optional_skip as _skip

_PLUGINS = Path(__file__).resolve().parents[4] / "src" / "orchestrator" / "plugins"


def _guard():
    """Import the product's guard logic, so the check cannot drift from the code under test."""
    if str(_PLUGINS) not in sys.path:
        sys.path.insert(0, str(_PLUGINS))
    return importlib.import_module("module_utils.existing_cluster_guard")


def _k8s_mount(context: Any) -> str:
    """Return the OIM path of the Kubernetes NFS share, from the nfs_k8s storage entry."""
    for entry in (context.get("storage_config") or {}).get("mounts") or []:
        if isinstance(entry, dict) and entry.get("name") == "nfs_k8s":
            return str(entry.get("mount_point", "")).rstrip("/")
    raise ValueError("No nfs_k8s mount entry found in storage_config")


def check_existing_cluster_mode_guard(host) -> Dict[str, Any]:  # pylint: disable=too-many-locals
    """TC-FVT-016: the mode guard accepts the recorded mode and fails closed on the other one.

    Read-only. Reads the cluster marker of every Kubernetes node from the OIM
    mount and applies the product's guard decision to them:
    - The mode derived from the current mapping matches every marker, so a rerun proceeds
    - The opposite mode flags every initialized node, so the run would stop before any change
    - A marker without a recorded mode is read as a legacy flat cluster and proceeds in flat mode
    """
    summary = "The existing-cluster mode guard accepts the recorded mode and fails closed on the other"
    try:
        context, rows, _control, _config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        guard = _guard()
        mount = _k8s_mount(context)
        haproxy_mode = is_haproxy_endpoint_mode(rows, context.get("network_spec") or {})
        node_ips = [row["ADMIN_IP"] for row in rows if row.get("EXPECTED_FUNCTIONAL_GROUP", "").startswith(KUBERNETES_PREFIX)]
        markers = {}
        for node_ip in node_ips:
            marker = host.file(guard.marker_path(mount, node_ip))
            markers[node_ip] = marker.content_string if marker.exists else None
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, ImportError) as exc:
        return runtime_exception(summary, exc)

    initialized = sorted(ip for ip, content in markers.items() if content is not None)
    if not initialized:
        return _skip(summary, "No node has a cluster marker yet; this is a new deployment")
    layout = guard.parse_marker(markers[initialized[0]])[0]
    derived = guard.derive_advertisement_mode("haproxy" if haproxy_mode else "vip")
    opposite = guard.MODE_L2 if derived == guard.MODE_BGP else guard.MODE_BGP
    same = guard.find_conflicts(markers, layout, derived)
    other = guard.find_conflicts(markers, layout, opposite)
    fields: list[tuple[str, object]] = [
        ("Derived mode", derived),
        ("Initialized nodes", len(initialized)),
        ("Conflicts in the derived mode", len(same)),
        ("Nodes flagged for the opposite mode", len(other)),
    ]
    failures: list[str] = []
    if same:
        failures.append(f"The guard would stop a rerun in the recorded mode: {same[0]}")
    flagged = {line.split(":", 1)[0] for line in other}
    if flagged != set(initialized):
        failures.append(
            f"The opposite mode flags {sorted(flagged)} but the initialized nodes are {initialized}"
        )
    legacy = guard.find_conflicts({"legacy-node": ""}, guard.LEGACY_LAYOUT, guard.MODE_L2)
    fields.append(("Marker without a mode in flat mode", "proceeds" if not legacy else "stops"))
    if legacy:
        failures.append("A marker without a recorded mode must proceed as a legacy flat cluster")
    return runtime_result(not failures, summary, fields, "; ".join(failures))
