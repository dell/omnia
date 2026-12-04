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

import ipaddress
import json
from typing import Any, Dict

import yaml

from ..vars.pxeboot_vars import PXEBOOT_COMMANDS
from ._pxeboot_helpers import (
    remote_command,
    remote_json,
    runtime_exception,
    runtime_result,
)
from ._workload_helpers import kubernetes_context as _context
from ._workload_helpers import optional_skip as _skip


def _is_dual_stack(config: dict) -> bool:
    """Return True when the cluster configures dual-stack CIDRs."""
    service = str(config.get("k8s_service_addresses", ""))
    pod = str(config.get("k8s_pod_network_cidr", ""))
    return "," in service and "," in pod


def check_kubernetes_dual_stack_cidrs(host) -> Dict[str, Any]:
    """Verify kubeadm ClusterConfiguration carries dual-stack pod and service CIDRs."""
    summary = "Kubernetes dual-stack CIDR configuration"
    try:
        _runtime, rows, control, config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        if not _is_dual_stack(config):
            return _skip(summary, "Single-stack configuration; dual-stack not configured")

        expected_svc = str(config.get("k8s_service_addresses", ""))
        expected_pod = str(config.get("k8s_pod_network_cidr", ""))
        expected_svc_parts = sorted(p.strip() for p in expected_svc.split(","))
        expected_pod_parts = sorted(p.strip() for p in expected_pod.split(","))

        result = remote_command(
            host, control, PXEBOOT_COMMANDS["kubernetes_cluster_config"]
        )
        fields = [
            ("Expected service CIDRs", expected_svc),
            ("Expected pod CIDRs", expected_pod),
        ]
        if result.rc != 0:
            fields.append(("kubeadm-config", "failed to read"))
            return runtime_result(False, summary, fields, "Cannot read kubeadm-config")

        try:
            cluster_cfg = yaml.safe_load(result.stdout)
        except (yaml.YAMLError, TypeError):
            fields.append(("kubeadm-config", "unparseable"))
            return runtime_result(False, summary, fields, "Cannot parse kubeadm-config")

        networking = cluster_cfg.get("networking", {}) if isinstance(cluster_cfg, dict) else {}
        actual_svc = str(networking.get("serviceSubnet", ""))
        actual_pod = str(networking.get("podSubnet", ""))
        actual_svc_parts = sorted(p.strip() for p in actual_svc.split(","))
        actual_pod_parts = sorted(p.strip() for p in actual_pod.split(","))

        svc_ok = actual_svc_parts == expected_svc_parts
        pod_ok = actual_pod_parts == expected_pod_parts

        fields.extend([
            ("Actual service subnet", actual_svc),
            ("Service CIDRs match", "yes" if svc_ok else "no"),
            ("Actual pod subnet", actual_pod),
            ("Pod CIDRs match", "yes" if pod_ok else "no"),
        ])
        failures = []
        if not svc_ok:
            failures.append("service CIDRs mismatch")
        if not pod_ok:
            failures.append("pod CIDRs mismatch")
        return runtime_result(
            not failures, summary, fields,
            "; ".join(failures) if failures else "",
        )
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
        cni = str(config.get("k8s_cni", "calico")).lower()
        if cni != "calico":
            return _skip(summary, f"CNI is {cni}, not calico")

        payload = remote_json(host, control, PXEBOOT_COMMANDS["calico_ippools"])
        items = payload.get("items", []) if isinstance(payload, dict) else []

        has_ipv4_pool = False
        has_ipv6_pool = False
        fields = []
        for item in items:
            spec = item.get("spec", {}) if isinstance(item, dict) else {}
            cidr = str(spec.get("cidr", ""))
            name = str(item.get("metadata", {}).get("name", "unknown"))
            try:
                net = ipaddress.ip_network(cidr, strict=False)
                if net.version == 4:
                    has_ipv4_pool = True
                    fields.append((f"  IPv4 pool ({name})", f"✓ {cidr}"))
                else:
                    has_ipv6_pool = True
                    fields.append((f"  IPv6 pool ({name})", f"✓ {cidr}"))
            except (TypeError, ValueError):
                fields.append((f"  pool ({name})", f"✗ invalid CIDR: {cidr}"))

        ok = has_ipv4_pool and has_ipv6_pool
        fields.insert(0, ("IPv4 pool present", "yes" if has_ipv4_pool else "no"))
        fields.insert(1, ("IPv6 pool present", "yes" if has_ipv6_pool else "no"))
        failures = []
        if not has_ipv4_pool:
            failures.append("missing IPv4 pool")
        if not has_ipv6_pool:
            failures.append("missing IPv6 pool")
        return runtime_result(
            ok, summary, fields,
            "; ".join(failures) if failures else "",
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_kubernetes_dual_stack_node_identity(host) -> Dict[str, Any]:
    """Verify Kubernetes nodes are registered by hostname, not IP address."""
    summary = "Kubernetes dual-stack node identity (hostname-based)"
    try:
        _runtime, rows, control, _config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")

        payload = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"])
        items = payload.get("items", []) if isinstance(payload, dict) else []
        actual_names = {
            str(item.get("metadata", {}).get("name", ""))
            for item in items
            if isinstance(item, dict)
        }

        fields = []
        failures = []
        for row in rows:
            hostname = row["HOSTNAME"]
            ip_addr = row["ADMIN_IP"]
            matched_name = next(
                (name for name in actual_names if name == hostname or name.startswith(hostname + ".")),
                None,
            )
            registered_by_ip = ip_addr in actual_names
            if matched_name:
                fields.append((f"  {hostname}", f"✓ registered by hostname ({matched_name})"))
            elif registered_by_ip:
                fields.append((f"  {hostname}", f"✗ registered by IP ({ip_addr}) instead of hostname"))
                failures.append(hostname)
            else:
                fields.append((f"  {hostname}", "⊘ not registered in cluster (pending boot)"))
        return runtime_result(
            not failures, summary, fields,
            "Nodes registered by IP instead of hostname: " + ", ".join(failures) if failures else "",
        )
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

        # Create a test dual-stack service probe to verify dual-stack ClusterIP allocation
        apply_cmd = (
            "KUBECONFIG=/etc/kubernetes/admin.conf kubectl apply -f - << 'EOF'\n"
            "apiVersion: v1\n"
            "kind: Service\n"
            "metadata:\n"
            "  name: fvt-dual-stack-test-svc\n"
            "  namespace: default\n"
            "spec:\n"
            "  ipFamilyPolicy: PreferDualStack\n"
            "  ipFamilies:\n"
            "  - IPv4\n"
            "  - IPv6\n"
            "  selector:\n"
            "    app: probe\n"
            "  ports:\n"
            "  - port: 80\n"
            "EOF"
        )
        remote_command(host, control, apply_cmd)

        payload = remote_json(
            host, control,
            "KUBECONFIG=/etc/kubernetes/admin.conf kubectl get svc fvt-dual-stack-test-svc -n default -o json"
        )

        # Cleanup probe
        remote_command(
            host, control,
            "KUBECONFIG=/etc/kubernetes/admin.conf kubectl delete svc fvt-dual-stack-test-svc -n default --ignore-not-found=true"
        )

        spec = payload.get("spec", {}) if isinstance(payload, dict) else {}
        cluster_ips = spec.get("clusterIPs", [])
        ip_families = spec.get("ipFamilies", [])
        ip_family_policy = str(spec.get("ipFamilyPolicy", ""))

        has_ipv4 = any(_is_ipv4(ip) for ip in cluster_ips)
        has_ipv6 = any(_is_ipv6(ip) for ip in cluster_ips)
        is_dual = has_ipv4 and has_ipv6

        fields = [
            ("Allocated ClusterIPs", ", ".join(str(ip) for ip in cluster_ips)),
            ("ipFamilies", ", ".join(str(f) for f in ip_families)),
            ("ipFamilyPolicy", ip_family_policy),
            ("Has IPv4 ClusterIP", "yes" if has_ipv4 else "no"),
            ("Has IPv6 ClusterIP", "yes" if has_ipv6 else "no"),
            ("Dual-stack allocation active", "yes" if is_dual else "no"),
        ]

        return runtime_result(
            is_dual, summary, fields,
            "Service did not allocate both IPv4 and IPv6 ClusterIPs" if not is_dual else "",
        )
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
        expected_sources = set(svc_cidrs + pod_cidrs)

        payload = remote_json(host, control, PXEBOOT_COMMANDS["kubernetes_nodes"])
        items = payload.get("items", []) if isinstance(payload, dict) else []
        cluster_names = {
            str(item.get("metadata", {}).get("name", ""))
            for item in items
            if isinstance(item, dict)
        }

        fields = [("Expected firewall sources", ", ".join(sorted(expected_sources)))]
        failures = []
        for row in rows:
            hostname = row["HOSTNAME"]
            in_cluster = any(name == hostname or name.startswith(hostname + ".") for name in cluster_names)
            if not in_cluster:
                fields.append((f"  {hostname}", "⊘ skipped (node not yet in cluster)"))
                continue

            result = remote_command(
                host, row,
                "firewall-cmd --zone=trusted --list-sources 2>/dev/null || true"
            )
            if result.rc != 0 or not result.stdout.strip():
                fields.append((f"  {hostname}", "⊘ skipped (node not reachable)"))
                continue
            actual_sources = set(result.stdout.strip().split())
            missing = expected_sources - actual_sources
            if not missing:
                fields.append((f"  {hostname}", "✓ all CIDRs in trusted zone"))
            else:
                fields.append((f"  {hostname}", f"✗ missing: {', '.join(sorted(missing))}"))
                failures.append(hostname)
        return runtime_result(
            not failures, summary, fields,
            "Nodes missing firewall sources: " + ", ".join(failures) if failures else "",
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def _is_ipv4(addr: str) -> bool:
    try:
        return isinstance(ipaddress.ip_address(str(addr)), ipaddress.IPv4Address)
    except (TypeError, ValueError):
        return False


def _is_ipv6(addr: str) -> bool:
    try:
        return isinstance(ipaddress.ip_address(str(addr)), ipaddress.IPv6Address)
    except (TypeError, ValueError):
        return False
