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

"""Kubernetes dual-stack (IPv4/IPv6) post-boot verification."""

from typing import Any, Dict
import yaml

from ..vars.pxeboot_vars import PXEBOOT_COMMANDS
from ._pxeboot_helpers import remote_command, remote_json, runtime_exception, runtime_result
from ._workload_helpers import kubernetes_context as _context
from ._workload_helpers import optional_skip as _skip


def _is_dual_stack(config: dict) -> bool:
    """Return True when the cluster configures dual-stack CIDRs."""
    return "," in str(config.get("k8s_service_addresses", "")) and "," in str(config.get("k8s_pod_network_cidr", ""))


def check_kubernetes_dual_stack_cidrs(host) -> Dict[str, Any]:
    """Verify kubeadm ClusterConfiguration carries dual-stack pod and service CIDRs."""
    summary = "Kubernetes dual-stack CIDR configuration"
    try:
        _runtime, rows, control, config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        if not _is_dual_stack(config):
            return _skip(summary, "Single-stack configuration; dual-stack not configured")

        exp_svc = sorted(p.strip() for p in str(config.get("k8s_service_addresses", "")).split(","))
        exp_pod = sorted(p.strip() for p in str(config.get("k8s_pod_network_cidr", "")).split(","))

        result = remote_command(host, control, PXEBOOT_COMMANDS["kubernetes_cluster_config"])
        if result.rc != 0:
            return runtime_result(False, summary, [("kubeadm-config", "failed to read")], "Cannot read kubeadm-config")

        cluster_cfg = yaml.safe_load(result.stdout) or {}
        net = cluster_cfg.get("networking", {}) if isinstance(cluster_cfg, dict) else {}
        act_svc = sorted(p.strip() for p in str(net.get("serviceSubnet", "")).split(","))
        act_pod = sorted(p.strip() for p in str(net.get("podSubnet", "")).split(","))

        ok = (act_svc == exp_svc and act_pod == exp_pod)
        fields = [
            ("Expected service CIDRs", ", ".join(exp_svc)),
            ("Actual service subnet", ", ".join(act_svc)),
            ("Service CIDRs match", "yes" if act_svc == exp_svc else "no"),
            ("Expected pod CIDRs", ", ".join(exp_pod)),
            ("Actual pod subnet", ", ".join(act_pod)),
            ("Pod CIDRs match", "yes" if act_pod == exp_pod else "no"),
        ]
        return runtime_result(ok, summary, fields, "" if ok else "CIDR mismatch")
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_kubernetes_dual_stack_calico(host) -> Dict[str, Any]:
    """Verify Calico has both IPv4 and IPv6 IP pools when dual-stack is configured."""
    summary = "Kubernetes dual-stack Calico IP pools"
    try:
        _runtime, rows, control, config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        if not _is_dual_stack(config):
            return _skip(summary, "Single-stack configuration; dual-stack not configured")
        if str(config.get("k8s_cni", "calico")).lower() != "calico":
            return _skip(summary, "CNI is not calico")

        items = (remote_json(host, control, PXEBOOT_COMMANDS["calico_ippools"]) or {}).get("items", [])
        cidrs = [str(item.get("spec", {}).get("cidr", "")) for item in items if isinstance(item, dict)]
        has_v4 = any("." in c for c in cidrs)
        has_v6 = any(":" in c for c in cidrs)
        fields = [
            ("IPv4 pool present", "yes" if has_v4 else "no"),
            ("IPv6 pool present", "yes" if has_v6 else "no"),
            ("Configured pools", ", ".join(cidrs)),
        ]
        ok = has_v4 and has_v6
        return runtime_result(ok, summary, fields, "" if ok else "missing IPv4 or IPv6 pool")
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_kubernetes_dual_stack_node_identity(host) -> Dict[str, Any]:
    """Verify Kubernetes nodes are registered by hostname, not IP address."""
    summary = "Kubernetes dual-stack node identity (hostname-based)"
    try:
        _runtime, rows, control, _config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")

        items = (remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"]) or {}).get("items", [])
        names = {str(item.get("metadata", {}).get("name", "")) for item in items if isinstance(item, dict)}

        fields, failures = [], []
        for row in rows:
            h, ip = row["HOSTNAME"], row["ADMIN_IP"]
            matched = next((n for n in names if n == h or n.startswith(h + ".")), None)
            if matched:
                fields.append((f"  {h}", f"✓ registered by hostname ({matched})"))
            elif ip in names:
                fields.append((f"  {h}", f"✗ registered by IP ({ip})"))
                failures.append(h)
            else:
                fields.append((f"  {h}", "⊘ not registered (pending boot)"))
        return runtime_result(not failures, summary, fields, f"Nodes registered by IP: {', '.join(failures)}" if failures else "")
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_kubernetes_dual_stack_services(host) -> Dict[str, Any]:
    """Verify Kubernetes services receive both IPv4 and IPv6 cluster IPs when dual-stack."""
    summary = "Kubernetes dual-stack service addresses"
    try:
        _runtime, rows, control, config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        if not _is_dual_stack(config):
            return _skip(summary, "Single-stack configuration; dual-stack not configured")

        apply_cmd = (
            "KUBECONFIG=/etc/kubernetes/admin.conf kubectl apply -f - << 'EOF'\n"
            "apiVersion: v1\nkind: Service\nmetadata:\n  name: fvt-dual-stack-test-svc\n"
            "spec:\n  ipFamilyPolicy: PreferDualStack\n  ipFamilies: [IPv4, IPv6]\n  ports:\n  - port: 80\nEOF"
        )
        remote_command(host, control, apply_cmd)
        payload = remote_json(host, control, "KUBECONFIG=/etc/kubernetes/admin.conf kubectl get svc fvt-dual-stack-test-svc -o json")
        remote_command(host, control, "KUBECONFIG=/etc/kubernetes/admin.conf kubectl delete svc fvt-dual-stack-test-svc --ignore-not-found=true")

        ips = (payload.get("spec", {}) or {}).get("clusterIPs", [])
        is_dual = any("." in ip for ip in ips) and any(":" in ip for ip in ips)
        fields = [("Allocated ClusterIPs", ", ".join(ips)), ("Dual-stack allocation active", "yes" if is_dual else "no")]
        return runtime_result(is_dual, summary, fields, "" if is_dual else "Dual-stack ClusterIP not allocated")
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_kubernetes_dual_stack_firewall(host) -> Dict[str, Any]:
    """Verify firewall trusted zone includes both IPv4 and IPv6 pod/service CIDRs."""
    summary = "Kubernetes dual-stack firewall rules"
    try:
        _runtime, rows, control, config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        if not _is_dual_stack(config):
            return _skip(summary, "Single-stack configuration; dual-stack not configured")

        svc_cidrs = [p.strip() for p in str(config.get("k8s_service_addresses", "")).split(",")]
        pod_cidrs = [p.strip() for p in str(config.get("k8s_pod_network_cidr", "")).split(",")]
        expected = set(svc_cidrs + pod_cidrs)

        items = (remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"]) or {}).get("items", [])
        c_names = {str(item.get("metadata", {}).get("name", "")) for item in items if isinstance(item, dict)}

        fields, failures = [("Expected firewall sources", ", ".join(sorted(expected)))], []
        for row in rows:
            h = row["HOSTNAME"]
            if not any(n == h or n.startswith(h + ".") for n in c_names):
                fields.append((f"  {h}", "⊘ skipped (node not in cluster)"))
                continue
            res = remote_command(host, row, "firewall-cmd --zone=trusted --list-sources 2>/dev/null || true")
            missing = expected - set(res.stdout.strip().split())
            if not missing:
                fields.append((f"  {h}", "✓ all CIDRs in trusted zone"))
            else:
                fields.append((f"  {h}", f"✗ missing: {', '.join(sorted(missing))}"))
                failures.append(h)
        return runtime_result(not failures, summary, fields, f"Missing sources on: {', '.join(failures)}" if failures else "")
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)
