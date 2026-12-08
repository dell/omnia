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

"""Kubernetes API endpoint verification for multi-subnet (node-local HAProxy) clusters."""

from typing import Any, Dict

from ..vars.pxeboot_vars import (
    KUBERNETES_CONTROL_PLANE_ENDPOINT_PATTERN,
    KUBERNETES_KUBECONFIG_SERVER_PATTERN,
    KUBERNETES_LOCAL_ENDPOINT_HOST,
    KUBERNETES_LOCAL_ENDPOINT_PORT,
    KUBERNETES_LOCAL_ENDPOINT_URL,
    PXEBOOT_COMMANDS,
)
from ._kubernetes_helpers import (
    endpoint_probe_problems,
    is_haproxy_endpoint_mode,
    kubelet_uses_local_endpoint,
    parse_endpoint_probe,
)
from ._pxeboot_helpers import (
    group_fields,
    remote_command,
    remote_json,
    runtime_exception,
    runtime_result,
)
from ._workload_helpers import kubernetes_context as _context
from ._workload_helpers import optional_skip as _skip

_LOCAL_ENDPOINT = f"{KUBERNETES_LOCAL_ENDPOINT_HOST}:{KUBERNETES_LOCAL_ENDPOINT_PORT}"
_FLAT_REASON = "Kubernetes nodes share one admin subnet; the kube-vip endpoint is used"


def _probe(host, row) -> Dict[str, str]:
    """Run the fixed endpoint probe on one node and parse its key=value output."""
    result = remote_command(host, row, PXEBOOT_COMMANDS["kubernetes_endpoint_probe"])
    if result.rc != 0:
        raise RuntimeError(f"{row['HOSTNAME']} endpoint probe failed (rc={result.rc})")
    return parse_endpoint_probe(result.stdout)


def check_kubernetes_api_endpoint(host) -> Dict[str, Any]:
    """Verify every node reaches the API through its local proxy with a valid certificate."""
    summary = "Kubernetes node-local API endpoint"
    try:
        workload, rows, _control, _config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        if not is_haproxy_endpoint_mode(rows, workload.get("network_spec") or {}):
            return _skip(summary, _FLAT_REASON)
        outcomes = {}
        for row in rows:
            problems = endpoint_probe_problems(_probe(host, row))
            outcomes[row["HOSTNAME"]] = (
                not problems,
                "; ".join(problems) or f"{KUBERNETES_LOCAL_ENDPOINT_URL} verified, /readyz ok",
            )
        failed = [name for name, (ok, _detail) in outcomes.items() if not ok]
        fields = [
            ("Local endpoint", KUBERNETES_LOCAL_ENDPOINT_URL),
            ("Nodes checked", len(rows)),
            *group_fields(rows, outcomes),
        ]
        error = f"Local endpoint check failed on: {', '.join(failed)}" if failed else ""
        return runtime_result(not failed, summary, fields, error)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def _configmap_value(items, name: str, key: str, pattern) -> str:
    """Return the first regex group from one key of one ConfigMap, or empty."""
    for item in items:
        if item.get("metadata", {}).get("name") == name:
            match = pattern.search(str(item.get("data", {}).get(key, "")))
            return match.group(1) if match else ""
    return ""


def check_kubernetes_endpoint_clients(host) -> Dict[str, Any]:
    """Verify the cluster configuration and worker kubelets use the local endpoint."""
    summary = "Kubernetes API endpoint client configuration"
    try:
        workload, rows, control, _config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        if not is_haproxy_endpoint_mode(rows, workload.get("network_spec") or {}):
            return _skip(summary, _FLAT_REASON)
        payload = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_endpoint_configmaps"])
        items = payload.get("items", []) if isinstance(payload, dict) else []
        endpoint = _configmap_value(
            items, "kubeadm-config", "ClusterConfiguration",
            KUBERNETES_CONTROL_PLANE_ENDPOINT_PATTERN,
        )
        proxy_server = _configmap_value(
            items, "kube-proxy", "kubeconfig.conf", KUBERNETES_KUBECONFIG_SERVER_PATTERN,
        )
        cluster_checks = [
            ("controlPlaneEndpoint", endpoint, _LOCAL_ENDPOINT),
            ("kube-proxy server", proxy_server, KUBERNETES_LOCAL_ENDPOINT_URL),
        ]
        fields = []
        failed = []
        for label, actual, expected in cluster_checks:
            ok = actual == expected
            fields.append((label, f"{'✓' if ok else '✗'} {actual or 'not found'}"))
            if not ok:
                failed.append(label)
        # Worker kubelets must use the local proxy. A control plane that joined
        # with kubeadm keeps its own API server address (verified on a rebuilt
        # control plane), so control planes are reported but not asserted.
        asserted = [
            row for row in rows if "control_plane" not in row["EXPECTED_FUNCTIONAL_GROUP"]
        ]
        outcomes = {}
        for row in asserted:
            ok = kubelet_uses_local_endpoint(_probe(host, row))
            outcomes[row["HOSTNAME"]] = (
                ok,
                "kubelet uses " + (KUBERNETES_LOCAL_ENDPOINT_URL if ok else "another endpoint"),
            )
            if not ok:
                failed.append(row["HOSTNAME"])
        fields.extend(group_fields(asserted, outcomes))
        for row in rows:
            if row not in asserted:
                server = _probe(host, row).get("kubelet_server") or "not found"
                fields.append((f"  {row['HOSTNAME']} (not asserted)", f"kubelet uses {server}"))
        error = f"Not using the local endpoint: {', '.join(failed)}" if failed else ""
        return runtime_result(not failed, summary, fields, error)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)
