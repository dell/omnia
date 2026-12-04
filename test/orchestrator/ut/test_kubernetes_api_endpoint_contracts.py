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

"""Mode detection, probe parsing, and result contracts for the Kubernetes API endpoint checks."""

import json
from types import SimpleNamespace

import pytest
from library.functions import _kubernetes_helpers as helpers
from library.functions import kubernetes_endpoint_pxeboot_func as endpoint
from library.functions import kubernetes_pxeboot_func as cluster
from library.functions import kubernetes_recovery_pxeboot_func as recovery
from library.vars.pxeboot_vars import (
    KUBERNETES_LOCAL_ENDPOINT_URL,
    PXEBOOT_COMMANDS,
)

CONTROL = "service_kube_control_plane_first_rhel_10_2_x86_64"
WORKER = "service_kube_node_rhel_10_2_x86_64"
NETWORK_SPEC = {
    "Networks": [
        {
            "admin_network": {
                "subnet": "192.0.2.0",
                "netmask_bits": "24",
                "additional_subnets": [
                    {"subnet": "198.51.100.0", "netmask_bits": "24"},
                    {"subnet": "203.0.113.0", "netmask_bits": "24"},
                ],
            }
        }
    ]
}
HEALTHY = (
    "manifest=present\nkube_vip=missing\ntls=ok\nsan=ok\nreadyz=ok\n"
    f"kubelet_server={KUBERNETES_LOCAL_ENDPOINT_URL}\n"
)


def _row(name, address, group=WORKER):
    return {
        "HOSTNAME": name,
        "ADMIN_IP": address,
        "EXPECTED_FUNCTIONAL_GROUP": group,
    }


MULTI_SUBNET_ROWS = [
    _row("cp-1", "192.0.2.10", CONTROL),
    _row("worker-1", "198.51.100.20"),
    _row("worker-2", "203.0.113.30"),
]
FLAT_ROWS = [_row("cp-1", "192.0.2.10", CONTROL), _row("worker-1", "192.0.2.20")]


def test_endpoint_mode_follows_node_subnets():
    """ORCH_UT_399: One node subnet is vip; several node subnets are haproxy."""
    assert helpers.api_endpoint_mode(FLAT_ROWS, NETWORK_SPEC) == "vip"
    assert helpers.api_endpoint_mode(MULTI_SUBNET_ROWS, NETWORK_SPEC) == "haproxy"
    assert helpers.is_haproxy_endpoint_mode(MULTI_SUBNET_ROWS, NETWORK_SPEC)
    assert not helpers.is_haproxy_endpoint_mode(FLAT_ROWS, NETWORK_SPEC)


@pytest.mark.parametrize(
    ("rows", "spec"),
    [
        ([_row("stray", "198.18.0.5")], NETWORK_SPEC),
        (FLAT_ROWS, {}),
    ],
)
def test_endpoint_mode_is_strict_or_lenient(rows, spec):
    """ORCH_UT_400: A node outside every subnet fails strictly and reads as flat leniently."""
    with pytest.raises(ValueError):
        helpers.api_endpoint_mode(rows, spec)
    assert helpers.is_haproxy_endpoint_mode(rows, spec, strict=False) is False
    with pytest.raises(ValueError):
        helpers.is_haproxy_endpoint_mode(rows, spec)


def test_endpoint_probe_output_is_parsed_and_judged():
    """ORCH_UT_401: Probe lines parse, noise is ignored, and each failure is named."""
    values = helpers.parse_endpoint_probe("noise\n" + HEALTHY + "bad key=1\n")
    assert values["readyz"] == "ok"
    assert "bad key" not in values
    assert helpers.endpoint_probe_problems(values) == []
    assert helpers.kubelet_uses_local_endpoint(values)
    broken = {**values, "manifest": "missing", "kube_vip": "present", "tls": "failed",
              "san": "missing", "readyz": ""}
    assert len(helpers.endpoint_probe_problems(broken)) == 5
    assert not helpers.kubelet_uses_local_endpoint({"kubelet_server": "https://10.0.0.1:6443"})


def test_endpoint_probe_never_disables_certificate_verification():
    """ORCH_UT_402: The node probe verifies against the cluster CA and uses no insecure flag."""
    probe = PXEBOOT_COMMANDS["kubernetes_endpoint_probe"]
    assert "-CAfile /etc/kubernetes/pki/ca.crt" in probe
    assert "--cacert /etc/kubernetes/pki/ca.crt" in probe
    assert "-verify_return_error" in probe
    assert " -k " not in probe and "--insecure" not in probe


def _wire(monkeypatch, module, rows, probes=None, configmaps=None):
    """Replace the node and cluster boundaries of one check module."""
    context = {"network_spec": NETWORK_SPEC}
    control = rows[0]
    monkeypatch.setattr(module, "_context", lambda host: (context, rows, control, {}))
    monkeypatch.setattr(
        module,
        "remote_command",
        lambda host, row, command: SimpleNamespace(
            rc=0, stdout=(probes or {}).get(row["HOSTNAME"], HEALTHY), stderr=""
        ),
    )
    monkeypatch.setattr(module, "remote_json", lambda host, row, command: configmaps)


def _configmaps(endpoint_value="127.0.0.1:16443", server=KUBERNETES_LOCAL_ENDPOINT_URL):
    return {
        "items": [
            {
                "metadata": {"name": "kubeadm-config"},
                "data": {"ClusterConfiguration": f"controlPlaneEndpoint: {endpoint_value}\n"},
            },
            {
                "metadata": {"name": "kube-proxy"},
                "data": {"kubeconfig.conf": f"    server: {server}\n"},
            },
        ]
    }


def test_api_endpoint_check_passes_when_every_node_is_healthy(monkeypatch):
    """ORCH_UT_403: Every node verified through the local proxy passes the check."""
    _wire(monkeypatch, endpoint, MULTI_SUBNET_ROWS)
    result = endpoint.check_kubernetes_api_endpoint(None)
    assert result["success"] and not result["skipped"]


def test_api_endpoint_check_names_the_failing_node(monkeypatch):
    """ORCH_UT_404: One node without a verified certificate fails the check by name."""
    bad = HEALTHY.replace("tls=ok", "tls=failed")
    _wire(monkeypatch, endpoint, MULTI_SUBNET_ROWS, probes={"worker-2": bad})
    result = endpoint.check_kubernetes_api_endpoint(None)
    assert not result["success"]
    assert "worker-2" in result["error"] and "worker-1" not in result["error"]


def test_endpoint_checks_skip_in_flat_mode(monkeypatch):
    """ORCH_UT_405: Flat clusters keep the kube-vip endpoint and skip both new checks."""
    _wire(monkeypatch, endpoint, FLAT_ROWS)
    assert endpoint.check_kubernetes_api_endpoint(None)["skipped"]
    assert endpoint.check_kubernetes_endpoint_clients(None)["skipped"]


def test_endpoint_clients_check_asserts_workers_and_reports_control_planes(monkeypatch):
    """ORCH_UT_406: Cluster values and workers are asserted; control planes are reported."""
    own_address = HEALTHY.replace(KUBERNETES_LOCAL_ENDPOINT_URL, "https://192.0.2.10:6443")
    _wire(monkeypatch, endpoint, MULTI_SUBNET_ROWS, probes={"cp-1": own_address},
          configmaps=_configmaps())
    result = endpoint.check_kubernetes_endpoint_clients(None)
    assert result["success"]
    assert "cp-1 (not asserted)" in json.dumps(result["details"]["fields"])
    worker_probe = HEALTHY.replace(KUBERNETES_LOCAL_ENDPOINT_URL, "https://198.51.100.5:6443")
    _wire(monkeypatch, endpoint, MULTI_SUBNET_ROWS, probes={"worker-1": worker_probe},
          configmaps=_configmaps())
    result = endpoint.check_kubernetes_endpoint_clients(None)
    assert not result["success"] and "worker-1" in result["error"]
    _wire(monkeypatch, endpoint, MULTI_SUBNET_ROWS, configmaps=_configmaps("192.0.2.10:6443"))
    result = endpoint.check_kubernetes_endpoint_clients(None)
    assert not result["success"] and "controlPlaneEndpoint" in result["error"]


def test_virtual_ip_and_recovery_checks_skip_without_a_vip(monkeypatch):
    """ORCH_UT_407: Multi-subnet mode skips the VIP ownership and VIP failover checks."""
    context = {"network_spec": NETWORK_SPEC}
    config = {"enable_k8s_ha": True, "virtual_ip_address": ""}
    for module in (cluster, recovery):
        monkeypatch.setattr(
            module,
            "_context",
            lambda host: (context, MULTI_SUBNET_ROWS, MULTI_SUBNET_ROWS[0], config),
        )
    monkeypatch.setattr(recovery, "marker_is_authorized", lambda marker: True)
    for result in (
        cluster.check_kubernetes_virtual_ip(None),
        recovery.check_kubernetes_control_plane_recovery(None),
    ):
        assert result["success"] and result["skipped"]
        assert "no VIP" in json.dumps(result["details"])


def test_flat_cluster_with_unplaceable_node_keeps_the_vip_checks(monkeypatch):
    """ORCH_UT_408: A node outside the declared subnets does not turn the VIP check into a skip."""
    rows = [_row("cp-1", "198.18.0.5", CONTROL)]
    config = {"enable_k8s_ha": False}
    monkeypatch.setattr(
        cluster, "_context", lambda host: ({"network_spec": NETWORK_SPEC}, rows, rows[0], config)
    )
    result = cluster.check_kubernetes_virtual_ip(None)
    assert result["skipped"] and "no VIP" not in json.dumps(result["details"])


def _system_pod_error(monkeypatch, rows, config):
    """Return the failure text of the system-pod check for an empty cluster."""
    monkeypatch.setattr(
        cluster, "_context", lambda host: ({"network_spec": NETWORK_SPEC}, rows, rows[0], config)
    )
    monkeypatch.setattr(cluster, "remote_json", lambda host, row, command: {"items": []})
    return cluster.check_kubernetes_system_pods(None)["error"]


def test_system_pod_check_expects_haproxy_pods_instead_of_kube_vip(monkeypatch):
    """ORCH_UT_410: Multi-subnet clusters require the HAProxy pod on every node, not kube-vip."""
    config = {"enable_k8s_ha": True, "k8s_cni": "calico"}
    multi = _system_pod_error(monkeypatch, MULTI_SUBNET_ROWS, config)
    assert "kube-system/haproxy-apiserver" in multi
    assert "kube-vip" not in multi
    flat = _system_pod_error(monkeypatch, FLAT_ROWS, config)
    assert "kube-system/kube-vip" in flat
    assert "haproxy-apiserver" not in flat

