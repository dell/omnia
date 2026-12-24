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

"""Render tests for the multi-subnet MetalLB BGP hardening (ER-ORCH-012).

Story ER-ORCH-012-metallb-bgp-hardening-and-crosssubnet: Calico CrossSubnet,
BFD/IPIP firewall entries, install failure handling and persistent install logs.
Flat mode is checked to carry none of these changes.
"""

import subprocess

import pytest
import yaml

from .test_metallb_bgp import ACTIVE, BGP, DECLARED, ROWS, SPEAKERS, TEMPLATES, _render_first_cp, bgp

METADATA = TEMPLATES / "metadata_svc"
FIRST_CP = METADATA / "ms-group-service_kube_control_plane_first_x86_64.yaml.j2"
NODE_TEMPLATES = (
    FIRST_CP,
    METADATA / "ms-group-service_kube_control_plane_x86_64.yaml.j2",
    METADATA / "ms-group-service_kube_node_x86_64.yaml.j2",
)
MULTI_SUBNET = {
    "k8s_api_endpoint_mode": "haproxy",
    "k8s_apiserver_lb_port": 16443,
    "metallb_frr_package": "metallb-frr-k8s-v0.16.2",
}
BFD_IPIP_RULES = (
    "--add-port=3784/udp",
    "--add-port=3785/udp",
    "--add-protocol=4",
)


@pytest.mark.parametrize("template", NODE_TEMPLATES, ids=lambda p: p.name)
def test_bfd_and_ipip_are_allowed_only_in_multi_subnet_mode(template):
    """ORCH_UT_500: UDP 3784/3785 and IP protocol 4 (not the 'ipip' name, which is 94) in BGP mode."""
    multi = _render_first_cp(template, **MULTI_SUBNET)
    flat = _render_first_cp(template)
    for rule in BFD_IPIP_RULES:
        assert f"firewall-cmd --permanent --zone=trusted {rule}" in multi
        assert rule not in flat
    assert "--add-protocol=ipip" not in multi
    assert "firewall-cmd --permanent --zone=trusted --add-port=179/tcp" in multi


def test_calico_uses_crosssubnet_ipip_only_in_multi_subnet_mode():
    """ORCH_UT_501 (AC-007): pods in one rack route directly; only cross-subnet traffic is IPIP."""
    multi = _render_first_cp(FIRST_CP, **MULTI_SUBNET)
    assert "/name: CALICO_IPV4POOL_IPIP/{n;s/value: \"Always\"/value: \"CrossSubnet\"/}" in multi
    assert "ERROR: Could not set CALICO_IPV4POOL_IPIP to CrossSubnet" in multi
    assert multi.index("CrossSubnet") < multi.index('kubectl apply -f "$CALICO_YAML"')
    assert "CrossSubnet" not in _render_first_cp(FIRST_CP)


def test_calico_sed_changes_only_the_ipip_mode(tmp_path):
    """ORCH_UT_502: the CrossSubnet edit touches the IPIP value and nothing else in the manifest."""
    manifest = (
        "            - name: CALICO_IPV4POOL_IPIP\n"
        '              value: "Always"\n'
        "            - name: CALICO_IPV4POOL_VXLAN\n"
        '              value: "Never"\n'
        "            - name: FELIX_IPINIPMTU\n"
        '              value: "Always"\n'
    )
    path = tmp_path / "calico.yml"
    path.write_text(manifest, encoding="utf-8")
    subprocess.run(
        ["sed", "-i", '/name: CALICO_IPV4POOL_IPIP/{n;s/value: "Always"/value: "CrossSubnet"/}', str(path)],
        check=True,
    )
    assert path.read_text(encoding="utf-8") == manifest.replace(
        'value: "Always"\n            - name: CALICO_IPV4POOL_VXLAN',
        'value: "CrossSubnet"\n            - name: CALICO_IPV4POOL_VXLAN',
    )


def test_failed_metallb_install_fails_the_deployment_and_logs_to_the_share():
    """ORCH_UT_503 (HLD M-5): a failed manifest or BGP apply stops init; the log survives a reboot."""
    out = _render_first_cp(FIRST_CP, **MULTI_SUBNET)
    install = out[out.index('METALLB_LOG="/mnt/k8s/metallb/logs/install.log"'):]
    install = install[: install.index("Cluster already initialized")]
    assert "ERROR: Failed to create the MetalLB FRR-K8s manifest." in install
    assert "ERROR: Failed to apply the BGP configuration within 5 minutes." in install
    assert ') 2>&1 | tee -a "$METALLB_LOG"' in install
    assert "if [ ! -f /tmp/metallb-install.ok ]; then" in install and "exit 1" in install
    assert "omnia-metallb-bgp-sync" not in out
    assert ">> /mnt/k8s/metallb/logs/label-nodes.log 2>&1 &" in out
    assert "/var/log/k8s-label-nodes.log" not in out


def test_first_boot_resets_the_cluster_before_the_metallb_create():
    """ORCH_UT_508 (HLD M-5): a re-run first boot starts from a wiped cluster.

    The init-complete marker is written only at the end; any failure re-runs the
    whole first-boot path, which resets kubeadm and wipes etcd state first, so the
    MetalLB ``kubectl create`` cannot hit AlreadyExists.
    """
    out = _render_first_cp(FIRST_CP, **MULTI_SUBNET)
    start = out.index('if [ ! -f "$MARKER" ]; then')
    first_boot = out[start:out.index("# SUBSEQUENT BOOT - SKIP INIT")]
    reset = first_boot.index("kubeadm reset --force")
    wipe = first_boot.index("for state_dir in /var/lib/etcd /var/lib/kubelet /etc/kubernetes; do")
    create = first_boot.index("kubectl create -f /mnt/k8s/metallb/")
    marker = first_boot.index('> "$MARKER"')
    assert reset < wipe < create < marker
    assert 'find "$state_dir" -mindepth 1 -xdev -delete' in first_boot[wipe:create]


def test_rendered_bgp_resources_contain_no_credentials():
    """ORCH_UT_494 (TC-NFT-005, AC-019): the scan used by the NFT finds nothing in our resources."""
    from library.functions.metallb_nft_func import credential_findings  # pylint: disable=import-outside-toplevel

    speakers_by_subnet, bgp_id_map, _ = bgp.resolve_speakers(ROWS, DECLARED, SPEAKERS)
    text = bgp.render_bgp_resources(bgp.normalize_pools([{"name": "first-pool", "addresses": ["10.50.10.0/25"]}]), bgp.resolve_peers(DECLARED, ACTIVE, BGP),
                                    speakers_by_subnet, bgp_id_map)
    assert credential_findings("bgp-resources.yaml", text) == []
    planted = yaml.safe_dump({"kind": "BGPPeer", "spec": {"password": "x"}}) + "---\nkind: Secret\n"
    assert credential_findings("bgp-resources.yaml", planted) == [
        "bgp-resources.yaml:3 password:",
        "bgp-resources.yaml:5 kind: Secret",
    ]


def test_credential_scan_skips_flat_and_fails_unpublished_multi_subnet(monkeypatch):
    """ORCH_UT_507 (TC-NFT-005): flat clusters skip; multi-subnet clusters without the files fail."""
    from types import SimpleNamespace  # pylint: disable=import-outside-toplevel

    from library.functions import metallb_nft_func as nft  # pylint: disable=import-outside-toplevel

    spec = {"Networks": [{"admin_network": {"subnet": "10.40.2.0", "netmask_bits": "24",
                                            "additional_subnets": [{"subnet": "10.40.3.0",
                                                                    "netmask_bits": "24"}]}}]}
    flat = [{"HOSTNAME": "cp", "ADMIN_IP": "10.40.2.10"}, {"HOSTNAME": "w", "ADMIN_IP": "10.40.2.11"}]
    multi = [flat[0], {"HOSTNAME": "w", "ADMIN_IP": "10.40.3.11"}]
    monkeypatch.setattr(nft, "kubernetes_nfs_storage", lambda _c, _cfg: {"mount_point": "/k8s"})
    monkeypatch.setattr(nft, "remote_command", lambda *_a: SimpleNamespace(rc=1, stdout=""))
    for rows, skipped in ((flat, True), (multi, False)):
        monkeypatch.setattr(nft, "kubernetes_context",
                            lambda _h, r=rows: ({"network_spec": spec}, r, r[0], {}))
        result = nft.check_metallb_rendered_no_credentials(None)
        assert bool(result.get("skipped")) is skipped
    assert not result["success"]
    assert "not published" in result["error"]


def _node(name: str, rack: str | None, ready: bool = True) -> dict:
    labels = {"omnia.dell.com/subnet": rack} if rack else {}
    status = "True" if ready else "False"
    return {"metadata": {"name": name, "labels": labels},
            "status": {"conditions": [{"type": "Ready", "status": status}]}}


def test_cross_rack_probe_picks_two_nodes_in_one_rack_and_one_in_another():
    """ORCH_UT_495 (TC-FVT-018): probe placement covers a same-rack and a cross-rack path."""
    from library.functions.kubernetes_crosssubnet_pxeboot_func import (  # pylint: disable=import-outside-toplevel
        choose_probe_nodes,
    )

    nodes = [_node("10.40.3.122", "10.40.3.0-24"), _node("10.40.2.114", "10.40.2.0-24"),
             _node("10.40.2.115", "10.40.2.0-24"), _node("10.40.2.9", "10.40.2.0-24", ready=False),
             _node("oim", None)]
    assert choose_probe_nodes(nodes) == {"rack": "10.40.2.0-24", "source": "10.40.2.114",
                                         "same_rack": "10.40.2.115", "other_rack": "10.40.3.122"}
    one_each = choose_probe_nodes([_node("a", "r1"), _node("b", "r2")])
    assert one_each["same_rack"] == "" and {one_each["source"], one_each["other_rack"]} == {"a", "b"}
    with pytest.raises(ValueError, match="two racks are needed"):
        choose_probe_nodes([_node("a", "r1"), _node("b", "r1"), _node("c", "r2", ready=False)])


def test_cross_rack_probe_reads_pool_mode_and_tunnel_routes():
    """ORCH_UT_496 (TC-FVT-018): IPv4 pool modes and tunl0 routes are parsed exactly."""
    from library.functions.kubernetes_crosssubnet_pxeboot_func import (  # pylint: disable=import-outside-toplevel
        ippool_ipip_modes,
        route_uses_tunnel,
    )

    pools = {"items": [
        {"metadata": {"name": "default-ipv4-ippool"}, "spec": {"cidr": "10.233.64.0/18", "ipipMode": "CrossSubnet"}},
        {"metadata": {"name": "v6"}, "spec": {"cidr": "fd00::/64"}},
        {"metadata": {"name": "plain"}, "spec": {"cidr": "10.9.0.0/16"}},
    ]}
    assert ippool_ipip_modes(pools) == {"default-ipv4-ippool": "CrossSubnet", "plain": "Never"}
    assert route_uses_tunnel("10.233.78.5 via 10.40.3.122 dev tunl0 src 10.233.91.130 uid 0 \\    cache")
    assert not route_uses_tunnel("10.233.117.4 via 10.40.2.115 dev eno34np1 src 10.40.2.114 uid 0")
    assert not route_uses_tunnel("10.233.1.1 dev tunl0x src 1.2.3.4")


def test_cross_rack_probe_pods_are_pinned_and_need_no_extra_capability():
    """ORCH_UT_497 (TC-FVT-018): one pinned busybox HTTP pod per node; no NET_RAW (ping) needed."""
    from library.functions.kubernetes_crosssubnet_pxeboot_func import (  # pylint: disable=import-outside-toplevel
        probe_manifest,
    )

    manifest = probe_manifest("omnia-fvt-x", {"source": "n1", "same_rack": "", "other_rack": "n3"})
    pods = manifest["items"]
    assert [(p["metadata"]["name"], p["spec"]["nodeName"]) for p in pods] == [("source", "n1"), ("other-rack", "n3")]
    container = pods[0]["spec"]["containers"][0]
    assert container["image"] == "docker.io/library/busybox:1.38"
    assert "httpd -f -p 8080" in container["command"][-1] and "securityContext" not in container


def test_label_script_warning_names_the_no_wait_rerun():
    """ORCH_UT_622: the warning for nodes that register late tells the operator to re-run without the 30-minute wait."""
    script = (TEMPLATES / "k8s-scripts" / "k8s-label-nodes.sh.j2").read_text(encoding="utf-8")
    assert "re-run LABEL_WAIT_SECONDS=0 /usr/local/bin/k8s-label-nodes.sh after they join" in script
    assert "${LABEL_WAIT_SECONDS:-1800}" in script
