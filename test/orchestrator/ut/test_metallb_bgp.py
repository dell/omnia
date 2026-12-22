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

"""MetalLB BGP for multi-subnet clusters, and the flat layer-2 path staying unchanged."""

import copy
import glob
import ipaddress
import json
import re
import sys
from pathlib import Path

import jsonschema
import pytest
import yaml
from jinja2 import ChainableUndefined, Environment, FileSystemLoader, meta

REPO_ROOT = Path(__file__).resolve().parents[3]
ORCHESTRATOR_ROOT = REPO_ROOT / "src" / "orchestrator"
sys.path.insert(0, str(ORCHESTRATOR_ROOT / "plugins"))

from module_utils import metallb_bgp as bgp  # noqa: E402  # pylint: disable=wrong-import-position

TEMPLATES = ORCHESTRATOR_ROOT / "roles" / "provision_common" / "templates"
FIRST_CP = TEMPLATES / "metadata_svc" / "ms-group-service_kube_control_plane_first_x86_64.yaml.j2"
CP = "service_kube_control_plane_rhel_10_2_x86_64"
WK = "service_kube_node_rhel_10_2_x86_64"
ADMIN = {
    "subnet": "10.40.1.0",
    "netmask_bits": "24",
    "router": "10.40.1.1",
    "additional_subnets": [
        {"subnet": "10.40.2.0", "netmask_bits": "24", "router": "10.40.2.1"},
        {"subnet": "10.40.3.0", "netmask_bits": "24", "router": "10.40.3.1"},
    ],
}
ROWS = [
    {"FUNCTIONAL_GROUP_NAME": CP, "ADMIN_IP": "10.40.1.112", "HOSTNAME": "r1-cp"},
    {"FUNCTIONAL_GROUP_NAME": CP, "ADMIN_IP": "10.40.2.113", "HOSTNAME": "r2-cp"},
    {"FUNCTIONAL_GROUP_NAME": WK, "ADMIN_IP": "10.40.2.114", "HOSTNAME": "r2-w1"},
    {"FUNCTIONAL_GROUP_NAME": WK, "ADMIN_IP": "10.40.2.115", "HOSTNAME": "r2-w2"},
    {"FUNCTIONAL_GROUP_NAME": WK, "ADMIN_IP": "10.40.2.117", "HOSTNAME": "r2-w3"},
    {"FUNCTIONAL_GROUP_NAME": CP, "ADMIN_IP": "10.40.3.121", "HOSTNAME": "r3-cp"},
    {"FUNCTIONAL_GROUP_NAME": WK, "ADMIN_IP": "10.40.3.122", "HOSTNAME": "r3-w1"},
    {"FUNCTIONAL_GROUP_NAME": WK, "ADMIN_IP": "10.40.3.124", "HOSTNAME": "r3-w2"},
    {
        "FUNCTIONAL_GROUP_NAME": "slurm_node_rhel_10_2_x86_64",
        "ADMIN_IP": "10.40.1.200",
        "HOSTNAME": "slurm",
    },
]
BGP = {"my_asn": 64513, "peer_asn": 65000}
# Each entry is [admin_ip_or_hostname, bgp_id] (AC-026, AC-027).
SPEAKERS = [
    ["10.40.1.112", "10.255.1.112"],
    ["10.40.2.114", "10.255.2.114"],
    ["r2-w2",       "10.255.2.115"],
    ["10.40.3.122", "10.255.3.122"],
    ["10.40.3.124", "10.255.3.124"],
]
DECLARED = bgp.declared_subnets(ADMIN)
ACTIVE = {
    bgp.node_subnet(r["ADMIN_IP"], DECLARED)
    for r in ROWS
    if r["FUNCTIONAL_GROUP_NAME"] != "slurm_node_rhel_10_2_x86_64"
}


class _Any(str):
    """Stand-in for any Ansible variable the template render does not set."""

    def __new__(cls):
        return super().__new__(cls, "<v>")

    def __getattr__(self, name):
        return _Any()

    def __getitem__(self, key):
        return _Any()

    def __call__(self, *args, **kwargs):
        return _Any()

    def __iter__(self):
        return iter(())

    def __bool__(self):
        return False


class _Probe(ChainableUndefined):
    def __str__(self):
        return f"<{self._undefined_name}>"

    def __iter__(self):
        return iter(())

    def __bool__(self):
        return False

    def __len__(self):
        return 0


def _render_first_cp(template=FIRST_CP, source=None, **extra):
    env = Environment(  # nosec CWE-116 — renders YAML/shell Jinja2 templates, not HTML
        autoescape=False,
        undefined=_Probe,
        keep_trailing_newline=True,
        trim_blocks=True,
        loader=FileSystemLoader(
            [str(TEMPLATES), str(TEMPLATES / "metadata_svc"), str(TEMPLATES.parent)]
        ),
    )
    env.globals.update(hostvars=_Any(), lookup=lambda kind, name, *a, **k: f"<lookup:{name}>")
    env.filters.update(
        {
            "bool": lambda v: str(v).lower() in ("true", "1", "yes"),
            "regex_replace": lambda v, p, r="", **k: re.sub(p, r, str(v)),
            "to_json": lambda v, **k: json.dumps(v),
            "to_nice_json": lambda v, **k: json.dumps(v),
            "to_yaml": lambda v, **k: str(v),
            "to_nice_yaml": lambda v, **k: str(v),
            "b64encode": str,
            "quote": str,
            "regex_search": lambda v, p, **k: (re.search(p, str(v)) or [""])[0],
            "basename": lambda v: str(v).rsplit("/", maxsplit=1)[-1],
            "ipaddr": lambda v, *a: v,
            "mandatory": lambda v, *a: v,
            "dict2items": lambda d: [{"key": k, "value": v} for k, v in dict(d).items()],
            "combine": lambda a, *b, **k: a,
        }
    )
    source = source if source is not None else template.read_text(encoding="utf-8")
    context = {
        "k8s_client_mount_path": "/mnt/k8s",
        "kube_vip": "192.0.2.50",
        "pod_external_ip_range": "192.0.2.60-192.0.2.99",
        "metallb_package": "metallb-native-v0.16.2",
        **extra,
    }
    for name in meta.find_undeclared_variables(env.parse(source)):
        if name not in context and name not in env.globals:
            context[name] = _Any()
    return env.from_string(source).render(**context)


def test_multi_subnet_first_control_plane_installs_frr_k8s_and_bgp_resources():
    """ORCH_UT_435: multi-subnet installs FRR-K8s and the BGP resources, with no layer-2 objects."""
    out = _render_first_cp(
        k8s_api_endpoint_mode="haproxy",
        k8s_apiserver_lb_port=16443,
        metallb_frr_package="metallb-frr-k8s-v0.16.2",
    )
    assert "kubectl create -f /mnt/k8s/metallb/metallb-frr-k8s-v0.16.2.yml" in out
    assert "kubectl apply -f /mnt/k8s/metallb/bgp-resources.yaml" in out
    assert (
        "metallb-native-v0.16.2.yml" not in out
        and "l2advertisement" not in out
        and "ipaddress_pool.yaml" not in out
    )
    assert "nohup setsid /usr/local/bin/k8s-label-nodes.sh" in out
    assert out.count("systemctl enable --now omnia-metallb-bgp-sync.timer") == 2
    cloud_config = yaml.safe_load(yaml.safe_load(out)[0]["file"]["content"])
    files = {f["path"]: f["content"] for f in cloud_config["write_files"]}
    assert "ExecStart=/usr/local/bin/k8s-metallb-bgp-sync.sh" in files[
        "/etc/systemd/system/omnia-metallb-bgp-sync.service"
    ]
    assert "OnUnitActiveSec=5min" in files["/etc/systemd/system/omnia-metallb-bgp-sync.timer"]
    assert "k8s-metallb-bgp-sync.sh.j2" in files["/usr/local/bin/k8s-metallb-bgp-sync.sh"]


def test_sync_reapplies_bgp_resources_and_labels_nodes_in_one_pass():
    """ORCH_UT_450: nodes and racks added later get their BGP peer and labels from the timer."""
    source = (TEMPLATES / "k8s-scripts" / "k8s-metallb-bgp-sync.sh.j2").read_text(encoding="utf-8")
    sync = Environment(autoescape=False).from_string(source).render(  # nosec B701
        k8s_client_mount_path="/mnt/k8s"
    )
    assert sync.startswith("#!/bin/bash\n") and "set -euo pipefail" in sync
    assert "kubectl get crd bgppeers.metallb.io" in sync
    assert 'RESOURCES="/mnt/k8s/metallb/bgp-resources.yaml"' in sync
    assert 'kubectl apply -f "$RESOURCES"' in sync
    assert "LABEL_WAIT_SECONDS=0 /usr/local/bin/k8s-label-nodes.sh" in sync


def test_peers_follow_the_subnet_routers_with_a_shared_asn():
    """ORCH_UT_436: one peer per Kubernetes-active subnet, address = router, shared peer ASN."""
    peers = bgp.resolve_peers(DECLARED, ACTIVE, BGP)
    assert [(p["address"], p["peer_asn"], p["my_asn"], p["label"]) for p in peers] == [
        ("10.40.1.1", 65000, 64513, "10.40.1.0-24"),
        ("10.40.2.1", 65000, 64513, "10.40.2.0-24"),
        ("10.40.3.1", 65000, 64513, "10.40.3.0-24"),
    ]
    assert peers[0]["name"] == "tor-10-40-1-0-24"


def test_peer_asn_override_and_input_errors():
    """ORCH_UT_437: a peers[] override wins; missing values name what to fix."""
    overridden = bgp.resolve_peers(
        DECLARED, ACTIVE, {**BGP, "peers": [{"subnet": "10.40.3.0", "peer_asn": 65003}]}
    )
    assert [p["peer_asn"] for p in overridden] == [65000, 65000, 65003]
    with pytest.raises(ValueError, match="my_asn"):
        bgp.resolve_peers(DECLARED, ACTIVE, {"peer_asn": 65000})
    with pytest.raises(ValueError, match="no peer ASN"):
        bgp.resolve_peers(DECLARED, ACTIVE, {"my_asn": 64513})
    with pytest.raises(ValueError, match="integer"):
        bgp.resolve_peers(DECLARED, ACTIVE, {"my_asn": "x", "peer_asn": 1})
    no_router = copy.deepcopy(ADMIN)
    no_router["additional_subnets"][0]["router"] = ""
    with pytest.raises(ValueError, match="no router"):
        bgp.resolve_peers(bgp.declared_subnets(no_router), ACTIVE, BGP)
    wrong = copy.deepcopy(ADMIN)
    wrong["additional_subnets"][0]["router"] = "10.40.9.1"
    with pytest.raises(ValueError, match="not inside"):
        bgp.resolve_peers(bgp.declared_subnets(wrong), ACTIVE, BGP)


def test_listed_speakers_are_accepted_by_ip_or_hostname():
    """ORCH_UT_438: two speakers per rack pass; one speaker in rack 1 only warns."""
    chosen, bgp_id_map, warnings = bgp.resolve_speakers(ROWS, DECLARED, SPEAKERS)
    assert {str(n): ips for n, ips in chosen.items()} == {
        "10.40.1.0/24": ["10.40.1.112"],
        "10.40.2.0/24": ["10.40.2.114", "10.40.2.115"],
        "10.40.3.0/24": ["10.40.3.122", "10.40.3.124"],
    }
    assert bgp_id_map == {
        "10.40.1.112": "10.255.1.112",
        "10.40.2.114": "10.255.2.114",
        "10.40.2.115": "10.255.2.115",
        "10.40.3.122": "10.255.3.122",
        "10.40.3.124": "10.255.3.124",
    }
    assert warnings == [
        "Subnet 10.40.1.0/24 has 1 BGP speaker: supported, but degraded. If that node fails, the subnet's "
        "router loses the service routes from this rack; 2 speakers are recommended."
    ]


@pytest.mark.parametrize("requested", [None, []])
def test_speakers_must_come_from_the_input(requested):
    """ORCH_UT_439: no speaker list stops the run; Omnia does not pick speakers itself."""
    with pytest.raises(ValueError, match="requires k8s_bgp.speakers"):
        bgp.resolve_speakers(ROWS, DECLARED, requested)


def test_a_worker_rack_without_a_speaker_stops_the_run_and_more_than_two_is_rejected():
    """ORCH_UT_440: zero speakers in a worker rack fails; >2 in a rack fails (HLD 5.3 ToR limit)."""
    with pytest.raises(ValueError, match=r"10\.40\.3\.0/24 hold Kubernetes worker nodes but no BGP speaker"):
        bgp.resolve_speakers(ROWS, DECLARED, [
            ["10.40.2.114", "10.255.2.114"], ["10.40.2.115", "10.255.2.115"],
        ])
    chosen, _, _ = bgp.resolve_speakers(ROWS, DECLARED, [
        ["10.40.2.114", "10.255.2.114"], ["10.40.2.115", "10.255.2.115"],
        ["10.40.3.122", "10.255.3.122"],
    ])
    assert ipaddress.ip_network("10.40.1.0/24") not in chosen, "a control-plane-only rack needs no speaker"
    with pytest.raises(ValueError, match=r"more than 2 BGP speakers"):
        bgp.resolve_speakers(ROWS, DECLARED, [
            *SPEAKERS,
            ["10.40.2.117", "10.255.2.117"],  # 3rd speaker in rack-2
        ])


@pytest.mark.parametrize(
    ("requested", "message"),
    [
        ([*SPEAKERS, ["10.9.9.9", "10.255.9.9"]], "not a Kubernetes node"),
        ([*SPEAKERS, ["10.40.1.200", "10.255.1.200"]], "not a Kubernetes node"),
    ],
)
def test_speaker_input_errors_are_still_rejected(requested, message):
    """ORCH_UT_446: unknown entries and non-Kubernetes nodes stop the run."""
    with pytest.raises(ValueError, match=message):
        bgp.resolve_speakers(ROWS, DECLARED, requested)


def test_peer_overrides_must_name_a_declared_subnet_once():
    """ORCH_UT_448: undeclared or duplicate peers[] subnets fail; unused overrides and iBGP warn."""
    with pytest.raises(ValueError, match="10.9.9.0.*not a declared admin subnet"):
        bgp.resolve_peers(DECLARED, ACTIVE, {**BGP, "peers": [{"subnet": "10.9.9.0", "peer_asn": 1}]})
    duplicate = [{"subnet": "10.40.2.0", "peer_asn": 65001}, {"subnet": "10.40.2.0", "peer_asn": 65002}]
    with pytest.raises(ValueError, match="10.40.2.0 more than once"):
        bgp.resolve_peers(DECLARED, ACTIVE, {**BGP, "peers": duplicate})
    two_racks = {ipaddress.ip_network("10.40.2.0/24"), ipaddress.ip_network("10.40.3.0/24")}
    ibgp = {"my_asn": 65000, "peer_asn": 65000, "peers": [{"subnet": "10.40.1.0", "peer_asn": 65001}]}
    warnings = bgp.peer_warnings(two_racks, bgp.resolve_peers(DECLARED, two_racks, ibgp), ibgp)
    assert len(warnings) == 3 and "10.40.1.0 has no Kubernetes node" in warnings[0]
    assert all("iBGP" in w for w in warnings[1:])


def test_input_validation_reports_bgp_errors_before_any_change():
    """ORCH_UT_449: a missing or bad k8s_bgp block is an input error; good input only warns."""
    errors, _ = bgp.validate_bgp_input(ADMIN, ROWS, None)
    assert len(errors) == 1 and "needs a k8s_bgp block" in errors[0]
    errors, _ = bgp.validate_bgp_input(ADMIN, ROWS, {"peer_asn": 65000, "speakers": SPEAKERS})
    assert len(errors) == 1 and "my_asn" in errors[0]
    errors, warnings = bgp.validate_bgp_input(ADMIN, ROWS, {**BGP, "speakers": SPEAKERS})
    assert errors == [] and len(warnings) == 1


def test_per_rack_peer_asn_is_rejected_as_input_but_kept_in_the_design(monkeypatch):
    """ORCH_UT_451: peers[] is refused in this release; enabling it again needs no other change."""
    racks = {**BGP, "speakers": SPEAKERS, "peers": [{"subnet": "10.40.3.0", "peer_asn": 65003}]}
    errors, _ = bgp.validate_bgp_input(ADMIN, ROWS, racks)
    assert len(errors) == 1 and "k8s_bgp.peers" in errors[0] and "not supported" in errors[0]
    monkeypatch.setattr(bgp, "PEER_OVERRIDES_ENABLED", True)
    assert bgp.validate_bgp_input(ADMIN, ROWS, racks)[0] == []


def test_label_plan_covers_every_kubernetes_node_only():
    """ORCH_UT_441 (TC-UT-005): every Kubernetes node gets its subnet label; only speakers are marked."""
    speakers, _, _ = bgp.resolve_speakers(ROWS, DECLARED, SPEAKERS)
    plan = bgp.node_label_plan(ROWS, DECLARED, speakers)
    assert len(plan) == 8 and "10.40.1.200" not in {p["node"] for p in plan}
    text = bgp.render_label_plan(plan)
    # Non-speaker line: 3 fields (no speaker_ip field)
    assert "10.40.2.113 10.40.2.0-24 false\n" in text
    # Speaker line: 4 fields; the last is the dashed bgp-speaker-ip label value the peer selects on
    assert "10.40.2.114 10.40.2.0-24 true 10-40-2-114\n" in text
    assert text.count(" true ") == 5
    selected = {
        peer_label for peer_label in (
            line.split()[3] for line in text.splitlines() if line.split()[2] == "true"
        )
    }
    assert selected == {bgp.speaker_ip_label_value(ip) for ips in speakers.values() for ip in ips}


def test_bgp_resources_match_the_er():
    """ORCH_UT_442 (TC-UT-004): BFD disabled — no BFDProfile, no bfdProfile on peers."""
    peers = bgp.resolve_peers(DECLARED, ACTIVE, BGP)
    speakers_by_subnet, bgp_id_map, _ = bgp.resolve_speakers(ROWS, DECLARED, SPEAKERS)
    # BFD disabled (default): bfd_config=None
    docs = list(yaml.safe_load_all(
        bgp.render_bgp_resources("10.50.10.0/25", peers, speakers_by_subnet, bgp_id_map)
    ))
    kinds = [d["kind"] for d in docs]
    # No BFDProfile — 1 IPAddressPool + 1 BGPAdvertisement
    # + 5 BGPPeers (1 rack-1, 2 rack-2, 2 rack-3)
    # + 1 ValidatingAdmissionPolicy + 1 ValidatingAdmissionPolicyBinding
    assert kinds == [
        "IPAddressPool",
        "BGPAdvertisement",
        "BGPPeer", "BGPPeer", "BGPPeer", "BGPPeer", "BGPPeer",
        "ValidatingAdmissionPolicy",
        "ValidatingAdmissionPolicyBinding",
    ]
    assert docs[0]["metadata"]["name"] == "first-pool"
    assert docs[0]["spec"] == {"addresses": ["10.50.10.0/25"], "avoidBuggyIPs": True}
    assert docs[1]["spec"]["aggregationLength"] == 32
    assert docs[1]["spec"]["ipAddressPools"] == ["first-pool"]
    # Peer docs[2] = rack-1 speaker 10.40.1.112
    # Peer docs[3] = rack-2 speaker 10.40.2.114, docs[4] = rack-2 speaker 10.40.2.115
    # Peer docs[5] = rack-3 speaker 10.40.3.122, docs[6] = rack-3 speaker 10.40.3.124
    peer_r2_s1 = docs[3]["spec"]
    assert (peer_r2_s1["peerAddress"], peer_r2_s1["myASN"], peer_r2_s1["peerASN"]) == (
        "10.40.2.1", 64513, 65000,
    )
    assert peer_r2_s1["routerID"] == "10.255.2.114"
    # BFD disabled — bfdProfile key must NOT be present on any peer
    assert "bfdProfile" not in peer_r2_s1
    assert (peer_r2_s1["holdTime"], peer_r2_s1["keepaliveTime"]) == ("90s", "30s")
    assert peer_r2_s1["nodeSelectors"] == [{"matchLabels": {
        "omnia.dell.com/subnet": "10.40.2.0-24",
        "omnia.dell.com/bgp-speaker": "true",
        "omnia.dell.com/bgp-speaker-ip": "10-40-2-114",
    }}]
    bgp_peers = [d for d in docs if d["kind"] == "BGPPeer"]
    assert all(
        d["metadata"]["labels"] == {"app.kubernetes.io/managed-by": "omnia"}
        for d in bgp_peers
    )
    assert all("labels" not in d["metadata"] for d in docs if d["kind"] != "BGPPeer")
    router_ids = [p["spec"]["routerID"] for p in bgp_peers]
    assert sorted(router_ids) == sorted(bgp_id_map.values())
    names = {d["metadata"]["name"] for d in bgp_peers}
    assert "tor-10-40-2-0-24-10-40-2-114" in names
    assert "tor-10-40-2-0-24-10-40-2-115" in names
    assert docs[7]["spec"]["validations"][0]["expression"].startswith(
        "!request.userInfo.username.startsWith('system:node:')"
    )
    assert docs[8]["spec"]["validationActions"] == ["Deny"]


def test_bgp_resources_with_bfd_enabled():
    """ORCH_UT_462 (TC-UT-004): BFD enabled — BFDProfile rendered first, every peer references it."""
    peers = bgp.resolve_peers(DECLARED, ACTIVE, BGP)
    speakers_by_subnet, bgp_id_map, _ = bgp.resolve_speakers(ROWS, DECLARED, SPEAKERS)
    bfd_config = {"receive_interval": 150, "transmit_interval": 150, "detect_multiplier": 5}
    docs = list(yaml.safe_load_all(
        bgp.render_bgp_resources("10.50.10.0/25", peers, speakers_by_subnet, bgp_id_map, bfd_config)
    ))
    kinds = [d["kind"] for d in docs]
    # BFDProfile first, then pool + advertisement + 5 peers + policy
    assert kinds[0] == "BFDProfile"
    assert kinds[1] == "IPAddressPool"
    assert kinds[2] == "BGPAdvertisement"
    assert kinds.count("BGPPeer") == 5
    bfd_spec = docs[0]["spec"]
    assert bfd_spec["receiveInterval"] == 150
    assert bfd_spec["transmitInterval"] == 150
    assert bfd_spec["detectMultiplier"] == 5
    assert bfd_spec["echoMode"] is False
    assert bfd_spec["passiveMode"] is False
    # Every BGPPeer references the shared BFDProfile
    bgp_peers = [d for d in docs if d["kind"] == "BGPPeer"]
    assert all(p["spec"]["bfdProfile"] == "tor-bfd" for p in bgp_peers)
    # Determinism: two runs produce identical output
    out2 = bgp.render_bgp_resources("10.50.10.0/25", peers, speakers_by_subnet, bgp_id_map, bfd_config)
    assert bgp.render_bgp_resources("10.50.10.0/25", peers, speakers_by_subnet, bgp_id_map, bfd_config) == out2


UPSTREAM = """
apiVersion: apps/v1
kind: DaemonSet
metadata: {name: speaker, namespace: metallb-system}
spec:
  template:
    spec:
      nodeSelector: {kubernetes.io/os: linux}
      volumes: [{name: metrics, emptyDir: {}}]
---
apiVersion: apps/v1
kind: DaemonSet
metadata: {name: frr-k8s-daemon, namespace: metallb-system}
spec:
  template:
    spec:
      volumes:
      - {name: frr-sockets, emptyDir: {}}
      - {name: frr-startup, configMap: {name: frr-startup}}
      - {name: reloader, emptyDir: {}}
---
apiVersion: apps/v1
kind: Deployment
metadata: {name: controller, namespace: metallb-system}
spec: {template: {spec: {containers: []}}}
"""


def test_frr_manifest_runs_only_on_speakers_with_memory_volumes():
    """ORCH_UT_443: DaemonSets select speakers, FRR volumes are tmpfs, rendering is idempotent."""
    out = bgp.patch_frr_manifest(UPSTREAM)
    docs = {d["metadata"]["name"]: d for d in yaml.safe_load_all(out)}
    speaker = docs["speaker"]["spec"]["template"]["spec"]
    assert speaker["nodeSelector"] == {
        "kubernetes.io/os": "linux",
        "omnia.dell.com/bgp-speaker": "true",
    }
    frr = docs["frr-k8s-daemon"]["spec"]["template"]["spec"]
    assert frr["nodeSelector"] == {"omnia.dell.com/bgp-speaker": "true"}
    assert [v["emptyDir"] for v in frr["volumes"] if "emptyDir" in v] == [{"medium": "Memory"}] * 2
    assert (
        "configMap" in frr["volumes"][1]
        and "nodeSelector" not in docs["controller"]["spec"]["template"]["spec"]
    )
    assert bgp.patch_frr_manifest(out) == out
    with pytest.raises(ValueError, match="frr-k8s-daemon"):
        bgp.patch_frr_manifest(UPSTREAM.split("---")[1].replace("frr-k8s-daemon", "other"))


SAMPLES = sorted(
    glob.glob(str(REPO_ROOT / "src" / "main" / "samples" / "**" / "*.json"), recursive=True)
)


def test_every_sample_catalog_carries_the_frr_manifest_beside_the_native_one():
    """ORCH_UT_444: the native manifest stays; the FRR-K8s manifest is in the same group."""
    checked = 0
    for path in SAMPLES:
        text = Path(path).read_text(encoding="utf-8")
        if "metallb_native_v0_16_2" not in text:
            continue
        catalog = json.loads(text)["catalog"]
        frr = catalog["packages"]["metallb_frr_k8s_v0_16_2"]
        native = catalog["packages"]["metallb_native_v0_16_2"]
        assert frr["packagetype"] == "manifest" and frr["name"] == "metallb-frr-k8s-v0.16.2"
        assert frr["sources"][0]["url"] == native["sources"][0]["url"].replace(
            "metallb-native.yaml", "metallb-frr-k8s.yaml"
        )
        assert frr["sources"][0]["url"].startswith(
            "https://raw.githubusercontent.com/metallb/metallb/v0.16.2/"
        )
        group = catalog["groups"]["service_kube_control_plane_group"]["components"]
        assert "metallb_native_v0_16_2" in group and "metallb_frr_k8s_v0_16_2" in group
        checked += 1
    assert checked == 15


def test_network_spec_schema_accepts_the_bgp_block_and_rejects_bad_ones():
    """ORCH_UT_445: the shipped sample stays valid; the BGP block is typed."""
    schema = json.loads(
        (
            ORCHESTRATOR_ROOT
            / "plugins/module_utils/orchestrator_validation/schema/network_spec.json"
        ).read_text()
    )
    validator = jsonschema.Draft7Validator(schema)
    spec = yaml.safe_load((ORCHESTRATOR_ROOT / "input" / "network_spec.yml").read_text())
    validator.validate(spec)
    for good in (
        BGP,
        # Explicit [admin_ip, bgp_id] pair
        {**BGP, "speakers": [["10.0.0.1", "10.255.0.1"]],
         "peers": [{"subnet": "10.40.3.0", "peer_asn": 65001}]},
        # Bare string speaker (bgp_id defaults to admin IP)
        {**BGP, "speakers": ["10.0.0.1"]},
        # Single-element list speaker
        {**BGP, "speakers": [["10.0.0.1"]]},
        # Mixed forms
        {**BGP, "speakers": ["10.0.0.1", ["10.0.0.2"], ["10.0.0.3", "10.255.0.3"]]},
        # Structured map with bgp_id (normative form)
        {**BGP, "speakers": [{"node": "10.0.0.1", "bgp_id": "10.255.0.1"}]},
        # Structured map without bgp_id (defaults to admin IP)
        {**BGP, "speakers": [{"node": "10.0.0.1"}]},
        # Mixed forms including structured map
        {**BGP, "speakers": [
            {"node": "10.0.0.1", "bgp_id": "10.255.0.1"},
            "10.0.0.2",
            ["10.0.0.3"],
            ["10.0.0.4", "10.255.0.4"],
        ]},
    ):
        validator.validate({**spec, "k8s_bgp": good})
    for bad in (
        {"peer_asn": 65000},
        {"my_asn": 0},
        {"my_asn": 1, "extra": 1},
        # bgp_id (second element) must match the IPv4 pattern
        {"my_asn": 1, "speakers": [["10.0.0.1", "not-an-ip"]]},
        # peers subnet must not include a prefix length
        {"my_asn": 1, "peers": [{"subnet": "10.40.3.0/24", "peer_asn": 1}]},
        # more than 2 elements in a speaker array
        {"my_asn": 1, "speakers": [["10.0.0.1", "10.255.0.1", "extra"]]},
        # bgp_id in structured map must match IPv4 pattern
        {"my_asn": 1, "speakers": [{"node": "10.0.0.1", "bgp_id": "not-an-ip"}]},
        # structured map with unknown key (additionalProperties: false)
        {"my_asn": 1, "speakers": [{"node": "10.0.0.1", "unknown": "x"}]},
        # leading zeros in bgp_id pattern
        {"my_asn": 1, "speakers": [["10.0.0.1", "002.1.1.1"]]},
    ):
        assert not validator.is_valid({**spec, "k8s_bgp": bad})


# ---------------------------------------------------------------------------
# TC-FVT-009  Multi-subnet without k8s_bgp fails validation
# ---------------------------------------------------------------------------


def test_multi_subnet_without_k8s_bgp_fails_validation():
    """ORCH_UT_452 (TC-FVT-009): missing k8s_bgp block stops validation before any node change."""
    errors, warnings = bgp.validate_bgp_input(ADMIN, ROWS, None)
    assert len(errors) == 1
    assert "k8s_bgp" in errors[0]
    assert "my_asn" in errors[0] or "needs a k8s_bgp block" in errors[0]
    assert warnings == []


def test_multi_subnet_with_empty_k8s_bgp_fails_validation():
    """ORCH_UT_453 (TC-FVT-009): an empty k8s_bgp dict is treated as missing."""
    errors, _ = bgp.validate_bgp_input(ADMIN, ROWS, {})
    assert len(errors) == 1
    assert "k8s_bgp" in errors[0]


# ---------------------------------------------------------------------------
# TC-FVT-024  Split topology (CP in one subnet, workers in another) requires k8s_bgp
# ---------------------------------------------------------------------------


def test_split_topology_without_k8s_bgp_fails():
    """ORCH_UT_456 (TC-FVT-024 scenario 1): CP in subnet A, workers in subnet B, no k8s_bgp."""
    split_rows = [
        {"FUNCTIONAL_GROUP_NAME": CP, "ADMIN_IP": "10.40.1.10", "HOSTNAME": "cp-1"},
        {"FUNCTIONAL_GROUP_NAME": WK, "ADMIN_IP": "10.40.2.20", "HOSTNAME": "w-1"},
        {"FUNCTIONAL_GROUP_NAME": WK, "ADMIN_IP": "10.40.2.21", "HOSTNAME": "w-2"},
    ]
    errors, _ = bgp.validate_bgp_input(ADMIN, split_rows, None)
    assert len(errors) == 1
    assert "k8s_bgp" in errors[0]


def test_split_topology_with_k8s_bgp_selects_bgp():
    """ORCH_UT_457 (TC-FVT-024 scenario 2): same split topology with valid k8s_bgp passes."""
    split_rows = [
        {"FUNCTIONAL_GROUP_NAME": CP, "ADMIN_IP": "10.40.1.10", "HOSTNAME": "cp-1"},
        {"FUNCTIONAL_GROUP_NAME": WK, "ADMIN_IP": "10.40.2.20", "HOSTNAME": "w-1"},
        {"FUNCTIONAL_GROUP_NAME": WK, "ADMIN_IP": "10.40.2.21", "HOSTNAME": "w-2"},
    ]
    split_speakers = [["10.40.2.20", "10.255.2.20"], ["10.40.2.21", "10.255.2.21"]]
    errors, _ = bgp.validate_bgp_input(ADMIN, split_rows, {**BGP, "speakers": split_speakers})
    assert errors == []
    declared = bgp.declared_subnets(ADMIN)
    active = {
        bgp.node_subnet(r["ADMIN_IP"], declared) for r in split_rows
    }
    assert len(active) == 2, "split topology spans two subnets"


# ---------------------------------------------------------------------------
# Boundary: many declared subnets with few nodes is accepted (no subnet-count limit)
# ---------------------------------------------------------------------------


def test_many_declared_subnets_with_few_nodes_accepted():
    """ORCH_UT_454: 100 declared subnets with only 4 K8s nodes passes validation.

    The validation limits speakers per subnet, not the number of subnets.
    A network_spec with many additional_subnets and a small K8s cluster must
    be accepted without error.
    """
    additional = [{"subnet": f"10.{i}.0.0", "netmask_bits": "24", "router": f"10.{i}.0.1"}
                  for i in range(2, 101)]
    admin_network = {
        "subnet": "10.1.0.0",
        "netmask_bits": "24",
        "router": "10.1.0.1",
        "additional_subnets": additional,
    }
    rows = [
        {"FUNCTIONAL_GROUP_NAME": CP, "ADMIN_IP": "10.1.0.10", "HOSTNAME": "cp-1"},
        {"FUNCTIONAL_GROUP_NAME": WK, "ADMIN_IP": "10.1.0.11", "HOSTNAME": "w-1"},
        {"FUNCTIONAL_GROUP_NAME": WK, "ADMIN_IP": "10.2.0.11", "HOSTNAME": "w-2"},
        {"FUNCTIONAL_GROUP_NAME": WK, "ADMIN_IP": "10.2.0.12", "HOSTNAME": "w-3"},
    ]
    speakers = [["10.1.0.11", "10.255.1.11"], ["10.2.0.11", "10.255.2.11"]]
    bgp_config = {"my_asn": 64513, "peer_asn": 65000, "speakers": speakers}
    errors, _ = bgp.validate_bgp_input(admin_network, rows, bgp_config)
    assert errors == [], f"100 declared subnets with 4 nodes should pass, got: {errors}"


# ---------------------------------------------------------------------------
# TC-UT-015  bgp_id validation: required, IPv4 form, reserved rejection, unique
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("entry", "match"),
    [
        # V7 — explicit bgp_id not a valid IPv4 string
        (["10.40.2.114", "not-an-ip"], "not a valid IPv4"),
        # V7 — malformed: too few octets
        (["10.40.2.114", "1.1.1"], "not a valid IPv4"),
        # V7 — malformed: octet out of range
        (["10.40.2.114", "256.1.1.1"], "not a valid IPv4"),
        # V8 — reserved 0.0.0.0
        (["10.40.2.114", "0.0.0.0"], "reserved"),
        # V8 — reserved 255.255.255.255
        (["10.40.2.114", "255.255.255.255"], "reserved"),
        # V8b — bgp_id equals subnet gateway (ToR collision)
        (["10.40.2.114", "10.40.2.1"], "gateway"),
        (["10.40.3.122", "10.40.1.1"], "gateway"),
    ],
)
def test_bgp_id_malformed_entries_are_rejected(entry, match):
    """ORCH_UT_458 (TC-UT-015): malformed, reserved, or gateway bgp_id stops the run."""
    with pytest.raises(ValueError, match=match):
        bgp.resolve_speakers(ROWS, DECLARED, [entry, ["10.40.3.122", "10.255.3.122"]])


def test_bgp_id_duplicate_across_racks_is_rejected():
    """ORCH_UT_459 (TC-UT-015): duplicate bgp_id across different racks names both speakers."""
    with pytest.raises(ValueError, match="10.255.2.114"):
        bgp.resolve_speakers(ROWS, DECLARED, [
            ["10.40.2.114", "10.255.2.114"],
            ["10.40.3.122", "10.255.2.114"],  # same bgp_id as above — different rack
        ])


def test_bgp_id_duplicate_within_same_rack_is_rejected():
    """ORCH_UT_463 (TC-UT-015): same bgp_id on both speakers of one rack is also rejected (V9)."""
    with pytest.raises(ValueError, match="10.255.2.1"):
        bgp.resolve_speakers(ROWS, DECLARED, [
            ["10.40.2.114", "10.255.2.1"],
            ["10.40.2.115", "10.255.2.1"],  # same rack, same bgp_id
            ["10.40.3.122", "10.255.3.1"],
        ])


def test_valid_bgp_id_pairs_are_accepted():
    """ORCH_UT_460 (TC-UT-015): well-formed unique bgp_id pairs pass without error."""
    chosen, bgp_id_map, _ = bgp.resolve_speakers(ROWS, DECLARED, [
        ["10.40.2.114", "10.255.2.114"],
        ["10.40.2.115", "10.255.2.115"],
        ["10.40.3.122", "10.255.3.122"],
    ])
    assert bgp_id_map["10.40.2.114"] == "10.255.2.114"
    assert bgp_id_map["10.40.3.122"] == "10.255.3.122"
    assert ipaddress.ip_network("10.40.1.0/24") not in chosen


def test_bare_string_speaker_defaults_bgp_id_to_admin_ip():
    """ORCH_UT_470 (TC-UT-015): a bare string speaker uses admin IP as bgp_id."""
    chosen, bgp_id_map, _ = bgp.resolve_speakers(ROWS, DECLARED, [
        "10.40.2.114",
        "10.40.2.115",
        "10.40.3.122",
    ])
    assert bgp_id_map["10.40.2.114"] == "10.40.2.114"
    assert bgp_id_map["10.40.2.115"] == "10.40.2.115"
    assert bgp_id_map["10.40.3.122"] == "10.40.3.122"
    assert ipaddress.ip_network("10.40.1.0/24") not in chosen


def test_single_element_list_speaker_defaults_bgp_id_to_admin_ip():
    """ORCH_UT_471 (TC-UT-015): a single-element [admin_ip] list defaults bgp_id to admin IP."""
    chosen, bgp_id_map, _ = bgp.resolve_speakers(ROWS, DECLARED, [
        ["10.40.2.114"],
        ["10.40.2.115"],
        ["10.40.3.122"],
    ])
    assert bgp_id_map["10.40.2.114"] == "10.40.2.114"
    assert bgp_id_map["10.40.3.122"] == "10.40.3.122"


def test_hostname_speaker_defaults_bgp_id_to_resolved_admin_ip():
    """ORCH_UT_472 (TC-UT-015): a hostname speaker defaults bgp_id to its resolved admin IP."""
    _, bgp_id_map, _ = bgp.resolve_speakers(ROWS, DECLARED, [
        "r2-w1",          # hostname for 10.40.2.114
        "10.40.2.115",
        ["r3-w1"],        # hostname for 10.40.3.122
    ])
    assert bgp_id_map["10.40.2.114"] == "10.40.2.114"
    assert bgp_id_map["10.40.3.122"] == "10.40.3.122"


def test_mixed_speaker_forms_accepted():
    """ORCH_UT_473 (TC-UT-015): all five forms mix freely in one speakers list."""
    _, bgp_id_map, _ = bgp.resolve_speakers(ROWS, DECLARED, [
        {"node": "10.40.1.112", "bgp_id": "10.255.1.112"},  # structured map
        "10.40.2.114",                                        # bare string
        ["10.40.2.115", "10.255.2.115"],                       # explicit pair
        {"node": "r3-w1"},                                     # map with hostname
        ["10.40.3.124"],                                       # single-element list
    ])
    assert bgp_id_map["10.40.1.112"] == "10.255.1.112"
    assert bgp_id_map["10.40.2.114"] == "10.40.2.114"
    assert bgp_id_map["10.40.2.115"] == "10.255.2.115"
    assert bgp_id_map["10.40.3.122"] == "10.40.3.122"
    assert bgp_id_map["10.40.3.124"] == "10.40.3.124"


def test_duplicate_node_by_ip_and_hostname_is_rejected():
    """ORCH_UT_474 (TC-UT-015): same node listed by IP and hostname is rejected."""
    with pytest.raises(ValueError, match="resolves to the same node"):
        bgp.resolve_speakers(ROWS, DECLARED, [
            ["10.40.2.114", "10.255.2.114"],
            ["r2-w1", "10.255.9.9"],  # r2-w1 resolves to 10.40.2.114
            ["10.40.3.122", "10.255.3.122"],
        ])


def test_defaulted_bgp_id_collision_with_explicit_is_rejected():
    """ORCH_UT_475 (TC-UT-015): a defaulted bgp_id equal to another's explicit one is a duplicate."""
    with pytest.raises(ValueError, match="bgp_id 10.40.2.114"):
        bgp.resolve_speakers(ROWS, DECLARED, [
            ["10.40.2.115", "10.40.2.114"],  # explicit bgp_id = 10.40.2.114's admin IP
            "10.40.2.114",                    # defaults to 10.40.2.114
            ["10.40.3.122", "10.255.3.122"],
        ])


def test_structured_map_speaker_with_bgp_id():
    """ORCH_UT_476 (TC-UT-015): {node, bgp_id} map form is accepted (normative form per ER)."""
    chosen, bgp_id_map, _ = bgp.resolve_speakers(ROWS, DECLARED, [
        {"node": "10.40.2.114", "bgp_id": "10.255.2.114"},
        {"node": "10.40.2.115", "bgp_id": "10.255.2.115"},
        {"node": "10.40.3.122", "bgp_id": "10.255.3.122"},
    ])
    assert bgp_id_map["10.40.2.114"] == "10.255.2.114"
    assert bgp_id_map["10.40.2.115"] == "10.255.2.115"
    assert bgp_id_map["10.40.3.122"] == "10.255.3.122"


def test_structured_map_speaker_without_bgp_id():
    """ORCH_UT_477 (TC-UT-015): {node} map without bgp_id defaults to admin IP."""
    chosen, bgp_id_map, _ = bgp.resolve_speakers(ROWS, DECLARED, [
        {"node": "10.40.2.114"},
        {"node": "10.40.2.115"},
        {"node": "10.40.3.122"},
    ])
    assert bgp_id_map["10.40.2.114"] == "10.40.2.114"
    assert bgp_id_map["10.40.2.115"] == "10.40.2.115"
    assert bgp_id_map["10.40.3.122"] == "10.40.3.122"


def test_structured_map_with_hostname():
    """ORCH_UT_478 (TC-UT-015): {node} with hostname resolves to admin IP for bgp_id default."""
    chosen, bgp_id_map, _ = bgp.resolve_speakers(ROWS, DECLARED, [
        {"node": "r2-w1"},
        {"node": "10.40.2.115"},
        {"node": "r3-w1"},
    ])
    assert bgp_id_map["10.40.2.114"] == "10.40.2.114"
    assert bgp_id_map["10.40.3.122"] == "10.40.3.122"


def test_structured_map_missing_node_key_is_rejected():
    """ORCH_UT_479 (TC-UT-015): a dict without 'node' key is rejected."""
    with pytest.raises(ValueError, match="must have a 'node' key"):
        bgp.resolve_speakers(ROWS, DECLARED, [
            {"bgp_id": "10.255.2.114"},  # missing 'node'
            {"node": "10.40.3.122", "bgp_id": "10.255.3.122"},
        ])


def test_mixed_forms_including_structured_map():
    """ORCH_UT_480 (TC-UT-015): all five forms mix freely in one speakers list."""
    chosen, bgp_id_map, _ = bgp.resolve_speakers(ROWS, DECLARED, [
        {"node": "10.40.1.112", "bgp_id": "10.255.1.112"},  # structured map
        "10.40.2.114",                                        # bare string
        ["10.40.2.115", "10.255.2.115"],                       # pair
        {"node": "r3-w1"},                                     # map with hostname
        ["10.40.3.124"],                                       # single-element list
    ])
    assert bgp_id_map["10.40.1.112"] == "10.255.1.112"
    assert bgp_id_map["10.40.2.114"] == "10.40.2.114"
    assert bgp_id_map["10.40.2.115"] == "10.255.2.115"
    assert bgp_id_map["10.40.3.122"] == "10.40.3.122"
    assert bgp_id_map["10.40.3.124"] == "10.40.3.124"


def test_list_with_three_elements_is_rejected():
    """ORCH_UT_481 (TC-UT-015): a list with >2 elements is rejected (not silently ignored)."""
    with pytest.raises(ValueError, match="1 or 2 elements"):
        bgp.resolve_speakers(ROWS, DECLARED, [
            ["10.40.2.114", "10.255.2.114", "extra"],
            ["10.40.3.122", "10.255.3.122"],
        ])


def test_per_speaker_bgp_peer_name_is_unique_per_speaker():
    """ORCH_UT_461 (TC-UT-015): speaker_peer_name produces distinct names for two speakers in one rack."""
    net = ipaddress.ip_network("10.40.2.0/24")
    name1 = bgp.speaker_peer_name(net, "10.40.2.114")
    name2 = bgp.speaker_peer_name(net, "10.40.2.115")
    assert name1 != name2
    assert name1 == "tor-10-40-2-0-24-10-40-2-114"
    assert name2 == "tor-10-40-2-0-24-10-40-2-115"


# ---------------------------------------------------------------------------
# TC-UT-015  BFD validation (V16) — resolve_bfd
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("bfd_block", "match"),
    [
        # Unknown key rejected
        ({"enabled": True, "unknown_key": 1}, "unknown key"),
        # enabled must be a real boolean, not a string such as "false"
        ({"enabled": "false"}, "enabled"),
        # receive_interval below minimum
        ({"enabled": True, "receive_interval": 9}, "receive_interval"),
        # transmit_interval above maximum
        ({"enabled": True, "transmit_interval": 60001}, "transmit_interval"),
        # detect_multiplier below minimum
        ({"enabled": True, "detect_multiplier": 1}, "detect_multiplier"),
        # detect_multiplier above maximum
        ({"enabled": True, "detect_multiplier": 256}, "detect_multiplier"),
    ],
)
def test_bfd_out_of_range_values_are_rejected(bfd_block, match):
    """ORCH_UT_464 (TC-UT-015 V16): out-of-range or unknown BFD values fail before any change."""
    with pytest.raises(ValueError, match=match):
        bgp.resolve_bfd({"bfd": bfd_block})


def test_bfd_disabled_returns_none():
    """ORCH_UT_465 (TC-UT-015 V16): bfd.enabled=false (and absent bfd block) returns None."""
    assert bgp.resolve_bfd({}) is None
    assert bgp.resolve_bfd({"bfd": {"enabled": False}}) is None
    assert bgp.resolve_bfd({"bfd": {"enabled": False, "receive_interval": 300}}) is None


def test_bfd_enabled_with_defaults_returns_config():
    """ORCH_UT_466 (TC-UT-015 V16): bfd.enabled=true with omitted sub-keys uses defaults."""
    cfg = bgp.resolve_bfd({"bfd": {"enabled": True}})
    assert cfg == {"receive_interval": 300, "transmit_interval": 300, "detect_multiplier": 3}


def test_bfd_valid_custom_values_accepted():
    """ORCH_UT_467 (TC-UT-015 V16): valid custom BFD values are accepted and returned."""
    cfg = bgp.resolve_bfd({"bfd": {
        "enabled": True, "receive_interval": 10, "transmit_interval": 60000, "detect_multiplier": 2,
    }})
    assert cfg == {"receive_interval": 10, "transmit_interval": 60000, "detect_multiplier": 2}


def test_bfd_validation_runs_before_speaker_resolution():
    """ORCH_UT_468 (TC-UT-015 V16): bad BFD block is caught by validate_bgp_input before any change."""
    bad_bfd = {**BGP, "speakers": SPEAKERS, "bfd": {"enabled": True, "detect_multiplier": 1}}
    errors, _ = bgp.validate_bgp_input(ADMIN, ROWS, bad_bfd)
    assert len(errors) == 1 and "detect_multiplier" in errors[0]


# ---------------------------------------------------------------------------
# TC-UT-015  Schema — network_spec.json bfd block
# ---------------------------------------------------------------------------


def test_network_spec_schema_accepts_valid_bfd_and_rejects_bad_bfd():
    """ORCH_UT_469 (TC-UT-015): schema validates bfd block ranges."""
    schema = json.loads(
        (ORCHESTRATOR_ROOT
         / "plugins/module_utils/orchestrator_validation/schema/network_spec.json"
         ).read_text()
    )
    validator = jsonschema.Draft7Validator(schema)
    spec = yaml.safe_load(
        (ORCHESTRATOR_ROOT / "input" / "network_spec.yml").read_text()
    )
    # Good: bfd block with all keys valid
    good = {**BGP, "bfd": {"enabled": True, "receive_interval": 300,
                            "transmit_interval": 300, "detect_multiplier": 3}}
    validator.validate({**spec, "k8s_bgp": good})
    # Good: bfd block with only enabled
    validator.validate({**spec, "k8s_bgp": {**BGP, "bfd": {"enabled": False}}})
    for bad_bfd in (
        {"enabled": True, "receive_interval": 9},      # below minimum
        {"enabled": True, "transmit_interval": 60001}, # above maximum
        {"enabled": True, "detect_multiplier": 1},     # below minimum
        {"enabled": True, "detect_multiplier": 256},   # above maximum
        {"enabled": True, "extra_key": 1},             # additional property
    ):
        assert not validator.is_valid({**spec, "k8s_bgp": {**BGP, "bfd": bad_bfd}}), \
            f"expected schema to reject: {bad_bfd}"
