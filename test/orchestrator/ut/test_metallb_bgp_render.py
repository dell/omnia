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
BFD/IPIP firewall entries, install failure handling, persistent logs, the quiet
sync and stale-peer cleanup. Flat mode is checked to carry none of these changes.
"""

import os
import stat
import subprocess
from pathlib import Path

import pytest
import yaml
from jinja2 import Environment

from .test_metallb_bgp import ACTIVE, BGP, DECLARED, TEMPLATES, _render_first_cp, bgp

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
    """ORCH_UT_487: UDP 3784/3785 and IP protocol 4 (not the 'ipip' name, which is 94) in BGP mode."""
    multi = _render_first_cp(template, **MULTI_SUBNET)
    flat = _render_first_cp(template)
    for rule in BFD_IPIP_RULES:
        assert f"firewall-cmd --permanent --zone=trusted {rule}" in multi
        assert rule not in flat
    assert "--add-protocol=ipip" not in multi
    assert "firewall-cmd --permanent --zone=trusted --add-port=179/tcp" in multi


def test_calico_uses_crosssubnet_ipip_only_in_multi_subnet_mode():
    """ORCH_UT_488 (AC-007): pods in one rack route directly; only cross-subnet traffic is IPIP."""
    multi = _render_first_cp(FIRST_CP, **MULTI_SUBNET)
    assert "/name: CALICO_IPV4POOL_IPIP/{n;s/value: \"Always\"/value: \"CrossSubnet\"/}" in multi
    assert "ERROR: Could not set CALICO_IPV4POOL_IPIP to CrossSubnet" in multi
    assert multi.index("CrossSubnet") < multi.index('kubectl apply -f "$CALICO_YAML"')
    assert "CrossSubnet" not in _render_first_cp(FIRST_CP)


def test_calico_sed_changes_only_the_ipip_mode(tmp_path):
    """ORCH_UT_489: the CrossSubnet edit touches the IPIP value and nothing else in the manifest."""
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
    """ORCH_UT_490 (HLD M-5): a failed manifest or BGP apply stops init; the log survives a reboot."""
    out = _render_first_cp(FIRST_CP, **MULTI_SUBNET)
    install = out[out.index('METALLB_LOG="/mnt/k8s/metallb/logs/install.log"'):]
    install = install[: install.index("systemctl enable --now omnia-metallb-bgp-sync.timer")]
    assert "ERROR: Failed to create the MetalLB FRR-K8s manifest." in install
    assert "ERROR: Failed to apply the BGP configuration within 5 minutes." in install
    assert ') 2>&1 | tee -a "$METALLB_LOG"' in install
    assert "if [ ! -f /tmp/metallb-install.ok ]; then" in install and "exit 1" in install
    assert "Failed to apply the BGP configuration; omnia-metallb-bgp-sync.timer retries it" not in out
    assert ">> /mnt/k8s/metallb/logs/label-nodes.log 2>&1 &" in out
    assert "/var/log/k8s-label-nodes.log" not in out


def _sync_script(tmp_path: Path) -> Path:
    source = (TEMPLATES / "k8s-scripts" / "k8s-metallb-bgp-sync.sh.j2").read_text(encoding="utf-8")
    text = Environment(autoescape=False).from_string(source).render(  # nosec B701
        k8s_client_mount_path=str(tmp_path / "share")
    )
    text = text.replace("/usr/local/bin/k8s-label-nodes.sh", str(tmp_path / "label.sh"))
    (tmp_path / "label.sh").write_text("#!/bin/bash\necho 'All nodes labelled.'\n", encoding="utf-8")
    script = tmp_path / "sync.sh"
    script.write_text(text, encoding="utf-8")
    for path in (script, tmp_path / "label.sh"):
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return script


FAKE_KUBECTL = """#!/bin/bash
echo "$*" >> "$KUBECTL_CALLS"
case "$1" in
  diff) exit "$DIFF_RC" ;;
  apply) echo "applied" ;;
  create) echo "bgppeer.metallb.io/tor-10-40-2-0-24" ;;
  get)
    if [ "$2" = "bgppeers.metallb.io" ]; then
      printf 'bgppeer.metallb.io/tor-10-40-2-0-24\\nbgppeer.metallb.io/tor-10-40-9-0-24\\n'
    fi ;;
esac
exit 0
"""


def _run_sync(tmp_path: Path, diff_rc: int):
    script = _sync_script(tmp_path)
    share = tmp_path / "share" / "metallb"
    share.mkdir(parents=True, exist_ok=True)
    (share / "bgp-resources.yaml").write_text(
        bgp.render_bgp_resources("10.50.10.0/25", bgp.resolve_peers(DECLARED, ACTIVE, BGP)), encoding="utf-8"
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "kubectl").write_text(FAKE_KUBECTL, encoding="utf-8")
    (bin_dir / "kubectl").chmod(0o755)
    calls = tmp_path / "calls.txt"
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "KUBECTL_CALLS": str(calls),
           "DIFF_RC": str(diff_rc)}
    result = subprocess.run(["bash", str(script)], env=env, capture_output=True, text=True, check=False)
    return result, calls.read_text(encoding="utf-8").splitlines(), share / "logs" / "sync.log"


def test_unchanged_sync_does_not_apply_and_logs_to_the_share(tmp_path):
    """ORCH_UT_491: no "configured" noise when nothing changed; the sync log is on the NFS share."""
    result, calls, log = _run_sync(tmp_path, diff_rc=0)
    assert result.returncode == 0, result.stderr
    assert not any(c.startswith("apply") for c in calls)
    text = log.read_text(encoding="utf-8")
    assert "=== MetalLB BGP sync on" in text and "BGP resources unchanged." in text
    assert "All nodes labelled." in text


def test_changed_sync_applies_and_removes_stale_omnia_peers(tmp_path):
    """ORCH_UT_492: a change is applied; a peer of a rack with no Kubernetes node is deleted."""
    result, calls, log = _run_sync(tmp_path, diff_rc=1)
    assert result.returncode == 0, result.stderr
    assert any(c.startswith("apply -f") for c in calls)
    assert any("-l app.kubernetes.io/managed-by=omnia" in c for c in calls if c.startswith("get bgppeers"))
    deletes = [c for c in calls if c.startswith("delete")]
    assert deletes == ["delete -n metallb-system bgppeer.metallb.io/tor-10-40-9-0-24"]
    assert "Removing stale bgppeer.metallb.io/tor-10-40-9-0-24" in log.read_text(encoding="utf-8")


def test_sync_log_is_capped(tmp_path):
    """ORCH_UT_493: the sync log rolls over at 1 MiB so the timer cannot fill the share."""
    logs = tmp_path / "share" / "metallb" / "logs"
    logs.mkdir(parents=True)
    (logs / "sync.log").write_bytes(b"x" * 1048577)
    result, _, log = _run_sync(tmp_path, diff_rc=0)
    assert result.returncode == 0, result.stderr
    assert (logs / "sync.log.1").stat().st_size == 1048577
    assert log.stat().st_size < 4096


def test_rendered_bgp_resources_contain_no_credentials():
    """ORCH_UT_494 (TC-NFT-005, AC-019): the scan used by the NFT finds nothing in our resources."""
    from library.functions.metallb_nft_func import credential_findings  # pylint: disable=import-outside-toplevel

    text = bgp.render_bgp_resources("10.50.10.0/25", bgp.resolve_peers(DECLARED, ACTIVE, BGP))
    assert credential_findings("bgp-resources.yaml", text) == []
    planted = yaml.safe_dump({"kind": "BGPPeer", "spec": {"password": "x"}}) + "---\nkind: Secret\n"
    assert credential_findings("bgp-resources.yaml", planted) == [
        "bgp-resources.yaml:3 password:",
        "bgp-resources.yaml:5 kind: Secret",
    ]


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
