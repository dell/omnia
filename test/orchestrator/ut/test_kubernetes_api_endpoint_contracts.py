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
from library.functions import cluster_bootstrap_pxeboot_func as bootstrap
from library.functions import kubernetes_endpoint_pxeboot_func as endpoint
from library.functions import kubernetes_pxeboot_func as cluster
from library.functions import kubernetes_recovery_pxeboot_func as recovery
from library.functions import metallb_bgp_pxeboot_func as metallb
from library.vars.pxeboot_vars import (
    KUBERNETES_HAPROXY_CONFIG_SEPARATOR,
    KUBERNETES_LOCAL_ENDPOINT_URL,
    PXEBOOT_COMMANDS,
)

CONTROL = "service_kube_control_plane_first_rhel_10_2_x86_64"
CONTROL_SECONDARY = "service_kube_control_plane_rhel_10_2_x86_64"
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


WORKERS_ELSEWHERE_ROWS = [
    _row("cp-1", "192.0.2.10", CONTROL),
    _row("worker-1", "198.51.100.20"),
    _row("worker-2", "203.0.113.30"),
]
MULTI_SUBNET_ROWS = [*WORKERS_ELSEWHERE_ROWS, _row("cp-2", "198.51.100.30", CONTROL_SECONDARY)]
FLAT_ROWS = [_row("cp-1", "192.0.2.10", CONTROL), _row("worker-1", "192.0.2.20")]


def test_endpoint_mode_follows_node_subnets():
    """ORCH_UT_399: One control-plane subnet is vip (workers anywhere); several are haproxy."""
    assert helpers.api_endpoint_mode(FLAT_ROWS, NETWORK_SPEC) == "vip"
    assert helpers.api_endpoint_mode(WORKERS_ELSEWHERE_ROWS, NETWORK_SPEC) == "vip"
    assert not helpers.is_haproxy_endpoint_mode(WORKERS_ELSEWHERE_ROWS, NETWORK_SPEC)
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


def _system_pod_error(monkeypatch, rows, config, nodes_payload=None):
    """Return the failure text of the system-pod check for an empty cluster."""
    monkeypatch.setattr(
        cluster, "_context", lambda host: ({"network_spec": NETWORK_SPEC}, rows, rows[0], config)
    )
    pods_response = {"items": []}
    nodes_response = nodes_payload if nodes_payload is not None else {"items": []}

    def _remote_json(_host, _row, command):
        if "kubectl get nodes" in command:
            return nodes_response
        return pods_response

    monkeypatch.setattr(cluster, "remote_json", _remote_json)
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


# Central HAProxy configuration and per-node sync (V904, V905). The probe text
# below has the shape the live cluster returns.
CENTRAL_MD5 = "da438705c2428144840fbab68c7e3d4c"
OTHER_MD5 = "0123456789abcdef0123456789abcdef"
CENTRAL_CONFIG = """defaults
  mode tcp
  timeout client 3h
  timeout server 3h

frontend apiserver
  bind 127.0.0.1:16443
  default_backend apiservers

backend apiservers
  default-server inter 3s fall 3 rise 2 check check-ssl verify none
  server cp-1 192.0.2.10:6443
  server cp-2 198.51.100.30:6443
"""
HEALTHY_SYNC = (
    f"config_md5={CENTRAL_MD5}\nhaproxy=running\nreloader=running\n"
    f"reloader_last=watching /etc/haproxy/haproxy.cfg (md5 {CENTRAL_MD5})\n"
)


def _central_output(config=CENTRAL_CONFIG, valid="ok", md5=CENTRAL_MD5):
    return (
        f"config_dir=/srv/k8s_mount/haproxy\nconfig_md5={md5}\nconfig_valid={valid}\n"
        f"{KUBERNETES_HAPROXY_CONFIG_SEPARATOR}\n"
        f"{config}"
    )


def _wire_haproxy(monkeypatch, rows, central=None, sync=None):
    """Answer the central probe on the control plane and the sync probe per node."""
    context = {"network_spec": NETWORK_SPEC}
    monkeypatch.setattr(endpoint, "_context", lambda host: (context, rows, rows[0], {}))
    central_command = PXEBOOT_COMMANDS["kubernetes_haproxy_central_config"]

    def _remote(_host, row, command):
        if command == central_command:
            stdout = central if central is not None else _central_output()
        else:
            stdout = (sync or {}).get(row["HOSTNAME"], HEALTHY_SYNC)
        return SimpleNamespace(rc=0, stdout=stdout, stderr="")

    monkeypatch.setattr(endpoint, "remote_command", _remote)


def test_haproxy_config_parser_ignores_timeout_server():
    """ORCH_UT_486: Only `server <name> <ip>:<port>` lines are backends, not `timeout server`."""
    config = helpers.parse_haproxy_config(CENTRAL_CONFIG)
    assert config["binds"] == ["127.0.0.1:16443"]
    assert config["backends"] == [("cp-1", "192.0.2.10", 6443), ("cp-2", "198.51.100.30", 6443)]
    values, text = helpers.split_haproxy_config_probe(_central_output())
    assert values["config_md5"] == CENTRAL_MD5 and values["config_valid"] == "ok"
    assert text.startswith("defaults")
    with pytest.raises(ValueError):
        helpers.split_haproxy_config_probe("config_md5=x\n")


def test_haproxy_central_config_passes_for_mapped_control_planes(monkeypatch):
    """ORCH_UT_487: Backends equal to the mapped control planes on 6443 pass the check."""
    _wire_haproxy(monkeypatch, MULTI_SUBNET_ROWS)
    result = endpoint.check_kubernetes_haproxy_central_config(None)
    assert result["success"] and not result["skipped"], result["error"]
    assert "cp-1 192.0.2.10:6443" in json.dumps(result["details"]["fields"])


@pytest.mark.parametrize(
    "config, valid, expected",
    [
        (CENTRAL_CONFIG.replace("  server cp-1 192.0.2.10:6443\n", ""), "ok",
         "control planes missing from backends: 192.0.2.10"),
        (CENTRAL_CONFIG + "  server old-cp 192.0.2.99:6443\n", "ok",
         "not mapped control planes: 192.0.2.99"),
        (CENTRAL_CONFIG + "  server cp-1-again 192.0.2.10:6443\n", "ok",
         "duplicate backends: 192.0.2.10"),
        (CENTRAL_CONFIG.replace("192.0.2.10:6443", "192.0.2.10:6444"), "ok",
         "not on port 6443: 192.0.2.10:6444"),
        (CENTRAL_CONFIG.replace("bind 127.0.0.1:16443", "bind 0.0.0.0:16443"), "ok",
         "listener is ['0.0.0.0:16443']"),
        (CENTRAL_CONFIG, "failed", "haproxy -c rejected"),
    ],
)
def test_haproxy_central_config_reports_each_problem(monkeypatch, config, valid, expected):
    """ORCH_UT_488: Missing, extra, duplicate, wrong-port, exposed and invalid configs fail."""
    _wire_haproxy(monkeypatch, MULTI_SUBNET_ROWS, central=_central_output(config, valid))
    result = endpoint.check_kubernetes_haproxy_central_config(None)
    assert not result["success"]
    assert expected in result["error"]


def test_haproxy_config_sync_passes_when_every_node_serves_the_central_file(monkeypatch):
    """ORCH_UT_489: Every node on the central checksum with both containers running passes."""
    _wire_haproxy(monkeypatch, MULTI_SUBNET_ROWS)
    result = endpoint.check_kubernetes_haproxy_config_sync(None)
    assert result["success"] and not result["skipped"], result["error"]


@pytest.mark.parametrize(
    "probe, expected",
    [
        (HEALTHY_SYNC.replace(f"config_md5={CENTRAL_MD5}", f"config_md5={OTHER_MD5}"),
         f"node reads checksum {OTHER_MD5}"),
        (HEALTHY_SYNC.replace("haproxy=running", "haproxy=missing"),
         "haproxy container is not running"),
        (HEALTHY_SYNC.replace("reloader=running", "reloader=missing"),
         "config-reloader container is not running"),
        (HEALTHY_SYNC.replace(
            f"reloader_last=watching /etc/haproxy/haproxy.cfg (md5 {CENTRAL_MD5})",
            f"reloader_last=invalid config md5 {CENTRAL_MD5}, keeping the running configuration"),
         "config-reloader reports: invalid config"),
        (HEALTHY_SYNC.replace(f"(md5 {CENTRAL_MD5})", f"(md5 {OTHER_MD5})"),
         f"config-reloader is on checksum {OTHER_MD5}"),
        (HEALTHY_SYNC.replace(
            f"reloader_last=watching /etc/haproxy/haproxy.cfg (md5 {CENTRAL_MD5})",
            "reloader_last="),
         "has not reported a configuration checksum"),
    ],
)
def test_haproxy_config_sync_names_the_node_and_problem(monkeypatch, probe, expected):
    """ORCH_UT_490: A drifted, stopped or rejecting node fails the sync check by name."""
    _wire_haproxy(monkeypatch, MULTI_SUBNET_ROWS, sync={"worker-2": probe})
    result = endpoint.check_kubernetes_haproxy_config_sync(None)
    assert not result["success"]
    assert "worker-2" in result["error"] and "worker-1" not in result["error"]
    assert expected in json.dumps(result["details"]["fields"])


def test_haproxy_checks_skip_in_flat_mode(monkeypatch):
    """ORCH_UT_491: Flat clusters skip both HAProxy checks without probing any node."""
    _wire_haproxy(monkeypatch, FLAT_ROWS)

    def _no_probe(*_args):
        raise AssertionError("a flat cluster must not be probed")

    monkeypatch.setattr(endpoint, "remote_command", _no_probe)
    for check in (
        endpoint.check_kubernetes_haproxy_central_config,
        endpoint.check_kubernetes_haproxy_config_sync,
    ):
        result = check(None)
        assert result["success"] and result["skipped"]
        assert "share one admin subnet" in json.dumps(result["details"])


def test_haproxy_checks_skip_without_kubernetes_nodes(monkeypatch):
    """ORCH_UT_492: A mapping with no Kubernetes node skips both HAProxy checks."""
    monkeypatch.setattr(endpoint, "_context", lambda host: ({}, [], None, None))
    for check in (
        endpoint.check_kubernetes_haproxy_central_config,
        endpoint.check_kubernetes_haproxy_config_sync,
    ):
        assert check(None)["skipped"]


def _make_node(name, labelled: bool) -> dict:
    labels = {"omnia.dell.com/bgp-speaker": "true"} if labelled else {}
    return {"metadata": {"name": name, "labels": labels}}


# Three declared speakers, by admin IP and by hostname.
BGP_NETWORK_SPEC = {
    **NETWORK_SPEC,
    "k8s_bgp": {
        "speakers": [
            {"node": "192.0.2.10", "bgp_id": ""},
            {"node": "198.51.100.20", "bgp_id": ""},
            {"node": "worker-2", "bgp_id": ""},
        ]
    },
}


def test_system_pod_check_counts_speakers_against_labelled_nodes_in_haproxy_mode(monkeypatch):
    """ORCH_UT_498: Multi-subnet speaker count uses k8s_bgp.speakers; frr-k8s-daemon is checked.

    6-node cluster (3 labelled speakers, 3 unlabelled workers).  With 0 pods returned,
    the failure list must include metallb-system/speaker (expected 3, found 0) and
    metallb-system/frr-k8s-daemon (expected 3, found 0), not all 6 nodes.
    The flat cluster must still expect one speaker per node and must not check frr-k8s-daemon.
    """
    nodes = {
        "items": [
            _make_node("cp-1", True),
            _make_node("cp-2", True),
            _make_node("worker-rack2-1", True),
            _make_node("worker-rack1-1", False),
            _make_node("worker-rack1-2", False),
            _make_node("worker-rack1-3", False),
        ]
    }
    rows6 = MULTI_SUBNET_ROWS + [
        _row("worker-r2", "198.51.100.21"),
        _row("worker-r1a", "192.0.2.11"),
        _row("worker-r1b", "192.0.2.12"),
    ]
    config = {"enable_k8s_ha": True, "k8s_cni": "calico"}
    monkeypatch.setattr(
        cluster, "_context", lambda host: ({"network_spec": BGP_NETWORK_SPEC}, rows6, rows6[0], config)
    )

    def _remote_json_multi(_host, _row, command):
        if "kubectl get nodes" in command:
            return nodes
        return {"items": []}

    monkeypatch.setattr(cluster, "remote_json", _remote_json_multi)
    result = cluster.check_kubernetes_system_pods(None)
    fields = result.get("details", {}).get("fields", [])
    # Build a dict of component -> field value from the details output
    field_map = {k.strip(): v for k, v in fields}
    error = result["error"] or ""
    # speaker and frr-k8s-daemon must appear as failures (found 0 pods)
    assert "metallb-system/speaker" in error
    assert "metallb-system/frr-k8s-daemon" in error
    # expected count must be 3 (declared speakers), not 6 (all nodes)
    assert "expected=3" in field_map.get("metallb-system/speaker", "")
    assert "expected=3" in field_map.get("metallb-system/frr-k8s-daemon", "")
    # flat cluster must still expect one speaker per node and no frr-k8s-daemon
    flat_error = _system_pod_error(monkeypatch, FLAT_ROWS, config)
    assert "metallb-system/speaker" in flat_error
    assert "frr-k8s-daemon" not in flat_error


def test_system_pod_check_passes_when_speaker_count_matches_labelled_nodes(monkeypatch):
    """ORCH_UT_499: Health check passes when every declared speaker is labelled and has ready pods.

    Before this fix the check would fail whenever the designated speaker count
    was less than the total node count (e.g. 4 speakers on 6 nodes), because it
    compared pod count against len(rows) instead of the labelled node count.
    """
    nodes = {
        "items": [
            _make_node("cp-1", True),
            _make_node("cp-2", True),
            _make_node("worker-rack2-1", True),
            _make_node("worker-rack1-1", False),
        ]
    }

    def _make_pod(namespace, name, node):
        return {
            "metadata": {"name": name, "namespace": namespace},
            "status": {
                "phase": "Running",
                "containerStatuses": [{"ready": True}],
                "conditions": [{"type": "Ready", "status": "True"}],
            },
            "spec": {"nodeName": node},
        }

    # 3 labelled nodes: 3 speaker pods + 3 frr-k8s-daemon pods must satisfy the check
    all_pods = [
        _make_pod("metallb-system", "controller-abc", "cp-1"),
        _make_pod("metallb-system", "speaker-aaa", "cp-1"),
        _make_pod("metallb-system", "speaker-bbb", "cp-2"),
        _make_pod("metallb-system", "speaker-ccc", "worker-rack2-1"),
        _make_pod("metallb-system", "frr-k8s-daemon-aaa", "cp-1"),
        _make_pod("metallb-system", "frr-k8s-daemon-bbb", "cp-2"),
        _make_pod("metallb-system", "frr-k8s-daemon-ccc", "worker-rack2-1"),
        _make_pod("default", "nfs-client-nfs-subdir-external-provisioner-x", "cp-1"),
    ]
    rows4 = MULTI_SUBNET_ROWS + [_row("worker-r1", "192.0.2.11")]
    config = {"enable_k8s_ha": False, "k8s_cni": "calico"}
    monkeypatch.setattr(
        cluster,
        "_context",
        lambda host: ({"network_spec": BGP_NETWORK_SPEC}, rows4, rows4[0], config),
    )

    def _remote_json(_host, _row, command):
        if "kubectl get nodes" in command:
            return nodes
        return {"items": all_pods}

    monkeypatch.setattr(cluster, "remote_json", _remote_json)
    result = cluster.check_kubernetes_system_pods(None)
    # metallb pods must not appear in the failure list
    assert "metallb-system/speaker" not in (result["error"] or "")
    assert "metallb-system/frr-k8s-daemon" not in (result["error"] or "")


def test_system_pod_check_fails_when_no_speaker_node_is_labelled(monkeypatch):
    """ORCH_UT_506: Unlabelled speakers fail the check; the expected count stays at the declared 3."""
    nodes = {"items": [_make_node(name, False) for name in ("cp-1", "worker-1", "worker-2")]}
    config = {"enable_k8s_ha": False, "k8s_cni": "calico"}
    monkeypatch.setattr(
        cluster,
        "_context",
        lambda host: ({"network_spec": BGP_NETWORK_SPEC}, MULTI_SUBNET_ROWS, MULTI_SUBNET_ROWS[0], config),
    )
    monkeypatch.setattr(
        cluster,
        "remote_json",
        lambda _host, _row, command: nodes if "kubectl get nodes" in command else {"items": []},
    )
    result = cluster.check_kubernetes_system_pods(None)
    field_map = {k.strip(): v for k, v in result.get("details", {}).get("fields", [])}
    assert not result["success"]
    assert "BGP speaker labels (0 node(s) carry omnia.dell.com/bgp-speaker=true" in result["error"]
    assert "expected=3" in field_map["metallb-system/speaker"]
    no_speakers = {**NETWORK_SPEC, "k8s_bgp": {"speakers": []}}
    monkeypatch.setattr(
        cluster,
        "_context",
        lambda host: ({"network_spec": no_speakers}, MULTI_SUBNET_ROWS, MULTI_SUBNET_ROWS[0], config),
    )
    assert "declares no mapped Kubernetes node" in cluster.check_kubernetes_system_pods(None)["error"]


def test_declared_speaker_count_parses_dict_format():
    """ORCH_UT_561: declared_speaker_count resolves the {node, bgp_id} map format."""
    speakers = [
        {"node": "192.0.2.10", "bgp_id": ""},
        {"node": "198.51.100.20", "bgp_id": "10.255.0.1"},
        {"node": "worker-2", "bgp_id": ""},
    ]
    spec = {**NETWORK_SPEC, "k8s_bgp": {"speakers": speakers}}
    # rows contain IPs 192.0.2.10, 198.51.100.20, 198.51.100.30, 203.0.113.30
    # and hostnames cp-1, worker-1, cp-2, worker-2.
    # Declared speakers reference 192.0.2.10, 198.51.100.20, and "worker-2" (hostname).
    assert helpers.declared_speaker_count(MULTI_SUBNET_ROWS, spec) == 3


def test_declared_speaker_count_returns_zero_for_empty_speakers():
    """ORCH_UT_562: empty or missing speakers list gives zero."""
    assert helpers.declared_speaker_count(MULTI_SUBNET_ROWS, NETWORK_SPEC) == 0
    assert helpers.declared_speaker_count(MULTI_SUBNET_ROWS, {}) == 0
    assert helpers.declared_speaker_count(
        MULTI_SUBNET_ROWS, {**NETWORK_SPEC, "k8s_bgp": {"speakers": []}}
    ) == 0


# ---------------------------------------------------------------------------
# check_cluster_bootstrap (TC-FVT-002) unit tests
# ---------------------------------------------------------------------------


def _bootstrap_row(name, address, group):
    """Build a PXE row with the FUNCTIONAL_GROUP_NAME key used by bootstrap checks."""
    return {"HOSTNAME": name, "ADMIN_IP": address, "FUNCTIONAL_GROUP_NAME": group, "SERVICE_TAG": name}


def _make_k8s_node(name, internal_ip, ready=True):
    """Build a minimal kubectl-get-nodes item."""
    return {
        "metadata": {"name": name, "labels": {}},
        "status": {
            "addresses": [{"type": "InternalIP", "address": internal_ip}],
            "conditions": [{"type": "Ready", "status": "True" if ready else "False"}],
        },
    }


_CP = "service_kube_control_plane_rhel_10_2_x86_64"
_WK = "service_kube_node_rhel_10_2_x86_64"


def _wire_bootstrap(monkeypatch, rows, node_items, network_spec=None):
    """Monkeypatch kubernetes_context and remote_json for bootstrap checks."""
    spec = network_spec if network_spec is not None else NETWORK_SPEC
    context = {"network_spec": spec}
    control = rows[0] if rows else None
    monkeypatch.setattr(
        bootstrap, "kubernetes_context",
        lambda _h: (context, rows, control, {}),
    )
    monkeypatch.setattr(
        bootstrap, "remote_json",
        lambda _h, _r, _c: {"items": node_items},
    )


def test_bootstrap_passes_ip_mode_multi_subnet(monkeypatch):
    """ORCH_UT_645: multi-subnet cluster with IP node names passes (FR-5/AC-009)."""
    rows = [
        _bootstrap_row("cp-1", "192.0.2.10", _CP),
        _bootstrap_row("cp-2", "198.51.100.30", _CP),
        _bootstrap_row("worker-1", "198.51.100.20", _WK),
    ]
    nodes = [
        _make_k8s_node("192.0.2.10", "192.0.2.10"),
        _make_k8s_node("198.51.100.30", "198.51.100.30"),
        _make_k8s_node("198.51.100.20", "198.51.100.20"),
    ]
    _wire_bootstrap(monkeypatch, rows, nodes)
    result = bootstrap.check_cluster_bootstrap(None)
    assert result["success"], result.get("error")


def test_bootstrap_passes_ip_mode(monkeypatch):
    """ORCH_UT_646: flat cluster with IP node names passes."""
    flat_spec = {
        "Networks": [{"admin_network": {"subnet": "192.0.2.0", "netmask_bits": "24"}}]
    }
    rows = [
        _bootstrap_row("cp-1", "192.0.2.10", _CP),
        _bootstrap_row("worker-1", "192.0.2.20", _WK),
    ]
    nodes = [
        _make_k8s_node("192.0.2.10", "192.0.2.10"),
        _make_k8s_node("192.0.2.20", "192.0.2.20"),
    ]
    _wire_bootstrap(monkeypatch, rows, nodes, network_spec=flat_spec)
    result = bootstrap.check_cluster_bootstrap(None)
    assert result["success"], result.get("error")


def test_bootstrap_fails_wrong_identity_mode(monkeypatch):
    """ORCH_UT_647: multi-subnet cluster with hostname node names fails (AC-009/FR-5).

    All clusters must register nodes by ADMIN_IP; hostname-named nodes violate FR-5.
    """
    rows = [
        _bootstrap_row("cp-1", "192.0.2.10", _CP),
        _bootstrap_row("cp-2", "198.51.100.30", _CP),
        _bootstrap_row("worker-1", "198.51.100.20", _WK),
    ]
    # Nodes registered by hostname instead of IP — violates FR-5 for all clusters
    nodes = [
        _make_k8s_node("cp-1", "192.0.2.10"),
        _make_k8s_node("cp-2", "198.51.100.30"),
        _make_k8s_node("worker-1", "198.51.100.20"),
    ]
    _wire_bootstrap(monkeypatch, rows, nodes)
    result = bootstrap.check_cluster_bootstrap(None)
    assert not result["success"]
    assert "admin_ip" in result["error"].lower() and "expects" in result["error"].lower()


def test_bootstrap_fails_missing_node(monkeypatch):
    """ORCH_UT_648: a mapped node not in the cluster is reported."""
    rows = [
        _bootstrap_row("cp-1", "192.0.2.10", _CP),
        _bootstrap_row("worker-1", "198.51.100.20", _WK),
    ]
    nodes = [_make_k8s_node("cp-1", "192.0.2.10")]
    _wire_bootstrap(monkeypatch, rows, nodes)
    result = bootstrap.check_cluster_bootstrap(None)
    assert not result["success"]
    assert "not found" in result["error"]


def test_bootstrap_fails_not_ready_node(monkeypatch):
    """ORCH_UT_649: a NotReady node is reported."""
    flat_spec = {
        "Networks": [{"admin_network": {"subnet": "192.0.2.0", "netmask_bits": "24"}}]
    }
    rows = [
        _bootstrap_row("cp-1", "192.0.2.10", _CP),
        _bootstrap_row("worker-1", "192.0.2.20", _WK),
    ]
    nodes = [
        _make_k8s_node("192.0.2.10", "192.0.2.10"),
        _make_k8s_node("192.0.2.20", "192.0.2.20", ready=False),
    ]
    _wire_bootstrap(monkeypatch, rows, nodes, network_spec=flat_spec)
    result = bootstrap.check_cluster_bootstrap(None)
    assert not result["success"]
    assert "not Ready" in result["error"]


def test_bootstrap_fails_duplicate_resolution(monkeypatch):
    """ORCH_UT_650: two rows resolving to the same node reports a count mismatch."""
    flat_spec = {
        "Networks": [{"admin_network": {"subnet": "192.0.2.0", "netmask_bits": "24"}}]
    }
    rows = [
        _bootstrap_row("cp-1", "192.0.2.10", _CP),
        _bootstrap_row("worker-1", "192.0.2.10", _WK),  # same IP as cp-1
    ]
    nodes = [_make_k8s_node("192.0.2.10", "192.0.2.10")]
    _wire_bootstrap(monkeypatch, rows, nodes, network_spec=flat_spec)
    result = bootstrap.check_cluster_bootstrap(None)
    assert not result["success"]
    assert "mapped nodes resolved to only" in result["error"]


def test_bootstrap_handles_duplicate_node_valueerror(monkeypatch):
    """ORCH_UT_651: a stale duplicate node is caught, not raised."""
    flat_spec = {
        "Networks": [{"admin_network": {"subnet": "192.0.2.0", "netmask_bits": "24"}}]
    }
    rows = [_bootstrap_row("cp-1", "192.0.2.10", _CP)]
    # Two K8s nodes share the same InternalIP — resolve_kubernetes_node raises ValueError
    nodes = [
        _make_k8s_node("192.0.2.10", "192.0.2.10"),
        _make_k8s_node("cp-1-old", "192.0.2.10"),
    ]
    _wire_bootstrap(monkeypatch, rows, nodes, network_spec=flat_spec)
    result = bootstrap.check_cluster_bootstrap(None)
    assert not result["success"]
    assert "Multiple" in result["error"]


def _speaker_pods(node, phase="Running"):
    return {"items": [
        {"metadata": {"name": "speaker-abc"}, "spec": {"nodeName": node}, "status": {"phase": phase}},
        {"metadata": {"name": "frr-k8s-statuscleaner-x"}, "spec": {"nodeName": node}, "status": {"phase": "Running"}},
        {"metadata": {"name": "frr-k8s-daemon-xyz"}, "spec": {"nodeName": node}, "status": {"phase": phase}},
    ]}


def _wire_speaker_poll(monkeypatch, responses):
    """Feed one (pods, bgp summary) pair per poll; no real sleeping."""
    calls = iter(responses)
    state = {}

    def fake_json(_host, _control, command):
        if "frr" in command and "vtysh" in command:
            return state["bgp"]
        state["pods"], state["bgp"] = next(calls)
        return state["pods"]

    monkeypatch.setattr(metallb, "remote_json", fake_json)
    monkeypatch.setattr(metallb.time, "sleep", lambda _s: None)


def test_speaker_removal_waits_until_restored_speaker_is_established(monkeypatch):
    """ORCH_UT_652: the restore waits for the speaker pods and Established BGP before V931 runs."""
    node = "10.40.2.114"
    established = {"ipv4Unicast": {"peers": {"10.40.2.1": {"state": "Established"}}}}
    _wire_speaker_poll(monkeypatch, [
        ({"items": []}, {}),
        (_speaker_pods(node, "Pending"), {}),
        (_speaker_pods(node), {"ipv4Unicast": {"peers": {"10.40.2.1": {"state": "Active"}}}}),
        (_speaker_pods(node), established),
    ])
    assert metallb._wait_speaker_recovered(None, {}, node)  # pylint: disable=protected-access


def test_speaker_removal_reports_speaker_that_never_recovers(monkeypatch):
    """ORCH_UT_653: a speaker whose session never establishes fails once the timeout passes."""
    node = "10.40.2.114"
    clock = iter(range(0, 10_000, 100))
    monkeypatch.setattr(metallb.time, "monotonic", lambda: next(clock))
    active = {"ipv4Unicast": {"peers": {"10.40.2.1": {"state": "Active"}}}}
    _wire_speaker_poll(monkeypatch, [(_speaker_pods(node), active)] * 50)
    assert not metallb._wait_speaker_recovered(None, {}, node)  # pylint: disable=protected-access
