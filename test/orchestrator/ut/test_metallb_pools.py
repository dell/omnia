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
"""MetalLB external pools in flat and BGP mode, and the cloud-init BGP session check (ER-ORCH-012).

Story ER-ORCH-012-pool-rendering-and-bgp-session-check: one ``IPAddressPool`` per pool entry, the
legacy single range kept as ``first-pool`` byte for byte, and the speaker-side BGP session check.
"""

import importlib.util
import os
import re
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
import yaml
from jinja2 import Environment

from .test_metallb_bgp import FIRST_CP, TEMPLATES, _render_first_cp

REPO_ROOT = Path(__file__).resolve().parents[3]
PLUGINS = REPO_ROOT / "src" / "orchestrator" / "plugins"
sys.path.insert(0, str(PLUGINS))

from module_utils import metallb_pools as pools_lib  # noqa: E402  # pylint: disable=C0413,C0411

METADATA = TEMPLATES / "metadata_svc"
NODE_TEMPLATES = (
    FIRST_CP,
    METADATA / "ms-group-service_kube_control_plane_x86_64.yaml.j2",
    METADATA / "ms-group-service_kube_node_x86_64.yaml.j2",
)
SCRIPT = TEMPLATES / "k8s-scripts" / "k8s-bgp-session-check.sh.j2"
LEGACY_RANGE = "10.40.2.201-10.40.2.220"
LEGACY_POOL_TEXT = (
    "apiVersion: metallb.io/v1beta1\nkind: IPAddressPool\nmetadata:\n  name: first-pool\n"
    "  namespace: metallb-system\nspec:\n  addresses:\n  - 10.40.2.201-10.40.2.220\n"
)
LEGACY_L2_TEXT = (
    "apiVersion: metallb.io/v1beta1\nkind: L2Advertisement\nmetadata:\n  name: default\n"
    "  namespace: metallb-system\nspec:\n  ipAddressPools:\n  - first-pool\n"
)
POOLS = [
    {"name": "main", "addresses": ["10.50.10.1-10.50.10.34"], "auto_assign": True},
    {
        "name": "reserved",
        "addresses": ["10.50.11.0/28", "10.50.11.32-10.50.11.40"],
        "auto_assign": False,
    },
]
LABELS = (
    "10.40.1.112 10.40.1.0-24 false\n10.40.2.114 10.40.2.0-24 true\n10.40.3.122 10.40.3.0-24 true\n"
)


def _peer(name, address, label, speaker_ip=None):
    match = {"omnia.dell.com/subnet": label, "omnia.dell.com/bgp-speaker": "true"}
    if speaker_ip:
        match["omnia.dell.com/bgp-speaker-ip"] = speaker_ip
    return {
        "apiVersion": "metallb.io/v1beta2",
        "kind": "BGPPeer",
        "metadata": {"name": name},
        "spec": {"peerAddress": address, "nodeSelectors": [{"matchLabels": match}]},
    }


def _resources(peers):
    documents = [
        {
            "apiVersion": "metallb.io/v1beta1",
            "kind": "BFDProfile",
            "metadata": {"name": "tor-bfd"},
            "spec": {},
        },
        {
            "apiVersion": "metallb.io/v1beta1",
            "kind": "IPAddressPool",
            "metadata": {"name": "first-pool"},
            "spec": {"addresses": ["10.50.0.1-10.50.0.9"], "avoidBuggyIPs": True},
        },
        {
            "apiVersion": "metallb.io/v1beta1",
            "kind": "BGPAdvertisement",
            "metadata": {"name": "bgp-advertisement"},
            "spec": {"ipAddressPools": ["first-pool"], "aggregationLength": 32},
        },
        *peers,
    ]
    return yaml.safe_dump_all(documents, sort_keys=False)


PER_SUBNET = _resources(
    [_peer("peer-2", "10.40.2.1", "10.40.2.0-24"), _peer("peer-3", "10.40.3.1", "10.40.3.0-24")]
)


def _section(rendered, path):
    """Return the dedented content of one write_files entry of a rendered cloud-config."""
    match = re.search(
        rf"- path: {re.escape(path)}\n.*?content: \|\n(.*?)(?=\n        - path: |\n      runcmd:)",
        rendered,
        re.S,
    )
    assert match, f"{path} is not written"
    return textwrap.dedent(match.group(1)).rstrip("\n") + "\n"


def test_legacy_range_becomes_first_pool_without_auto_assign():
    """ORCH_UT_580 (AC-005a): the legacy string is the pool first-pool, with no autoAssign field."""
    assert pools_lib.normalize_pools(None, f" {LEGACY_RANGE} ") == [
        {"name": "first-pool", "addresses": [LEGACY_RANGE], "auto_assign": None}
    ]
    assert (
        "autoAssign"
        not in pools_lib.pool_document(pools_lib.normalize_pools([], LEGACY_RANGE)[0])["spec"]
    )


def test_pool_list_defaults_auto_assign_and_wins_over_the_legacy_string():
    """ORCH_UT_581 (AC-028): auto_assign is true for the first pool and false for the others."""
    pools = pools_lib.normalize_pools(
        [
            {"name": "main", "addresses": ["10.50.10.0/28"]},
            {"name": "extra", "addresses": ["10.50.11.0/28"]},
            {"name": "set", "addresses": ["10.50.12.0/28"], "auto_assign": True},
        ],
        LEGACY_RANGE,
    )
    assert [(p["name"], p["auto_assign"]) for p in pools] == [
        ("main", True),
        ("extra", False),
        ("set", True),
    ]


@pytest.mark.parametrize(
    "ranges, legacy, message",
    [
        ([{"addresses": ["10.0.0.0/28"]}], "", "has no name"),
        ([{"name": "a", "addresses": []}], "", "non-empty list of addresses"),
        ([{"name": "a", "addresses": [""]}], "", "non-empty list of addresses"),
        (
            [
                {"name": "a", "addresses": ["10.0.0.0/28"]},
                {"name": "a", "addresses": ["10.0.1.0/28"]},
            ],
            "",
            "more than once",
        ),
        ([{"name": "a", "addresses": ["10.0.0.0/28"], "auto_assign": "yes"}], "", "non-boolean"),
        (None, "", "Neither"),
        ([], "  ", "Neither"),
    ],
)
def test_invalid_pool_input_is_rejected(ranges, legacy, message):
    """ORCH_UT_582: a pool without name or addresses, a duplicate name or no input is an error."""
    with pytest.raises(ValueError, match=message):
        pools_lib.normalize_pools(ranges, legacy)


def test_bgp_resources_get_one_pool_per_entry_and_the_advertisement_lists_them():
    """ORCH_UT_583 (AC-028): one IPAddressPool per pool, all listed in the BGPAdvertisement."""
    documents = list(yaml.safe_load_all(pools_lib.patch_bgp_resources(PER_SUBNET, POOLS)))
    rendered = [d for d in documents if d["kind"] == "IPAddressPool"]
    assert [
        (d["metadata"]["name"], d["spec"]["autoAssign"], d["spec"]["addresses"]) for d in rendered
    ] == [
        ("main", True, ["10.50.10.1-10.50.10.34"]),
        ("reserved", False, ["10.50.11.0/28", "10.50.11.32-10.50.11.40"]),
    ]
    assert all(d["spec"]["avoidBuggyIPs"] is True for d in rendered)
    advertisement = next(d for d in documents if d["kind"] == "BGPAdvertisement")
    assert advertisement["spec"]["ipAddressPools"] == ["main", "reserved"]
    assert advertisement["spec"]["aggregationLength"] == 32
    assert [d["kind"] for d in documents] == [
        "BFDProfile",
        "IPAddressPool",
        "IPAddressPool",
        "BGPAdvertisement",
        "BGPPeer",
        "BGPPeer",
    ]


def test_legacy_range_keeps_first_pool_in_the_bgp_resources():
    """ORCH_UT_584 (AC-005a): the legacy string keeps one pool named first-pool, no autoAssign."""
    pools = pools_lib.normalize_pools(None, LEGACY_RANGE)
    documents = list(yaml.safe_load_all(pools_lib.patch_bgp_resources(PER_SUBNET, pools)))
    rendered = [d for d in documents if d["kind"] == "IPAddressPool"]
    assert [d["metadata"]["name"] for d in rendered] == ["first-pool"]
    assert rendered[0]["spec"] == {"addresses": [LEGACY_RANGE], "avoidBuggyIPs": True}
    assert pools_lib.patch_bgp_resources(
        pools_lib.patch_bgp_resources(PER_SUBNET, pools), pools
    ) == pools_lib.patch_bgp_resources(PER_SUBNET, pools)


def test_patching_requires_a_pool_and_an_advertisement():
    """ORCH_UT_585: resources without a pool or advertisement are reported, not silently kept."""
    with pytest.raises(ValueError, match="no IPAddressPool or BGPAdvertisement"):
        pools_lib.patch_bgp_resources("kind: BGPPeer\nmetadata: {name: p}\n", POOLS)


def test_session_plan_lists_one_line_per_speaker_with_its_tor_address():
    """ORCH_UT_586 (AC-025): speaker IP, rack subnet and ToR address, only for speakers."""
    assert (
        pools_lib.session_plan(LABELS, PER_SUBNET)
        == "10.40.2.114 10.40.2.0/24 10.40.2.1\n10.40.3.122 10.40.3.0/24 10.40.3.1\n"
    )


def test_session_plan_follows_per_speaker_peers():
    """ORCH_UT_587: a per-speaker peer (speaker-IP selector) is matched to its own speaker only."""
    resources = _resources(
        [
            _peer("p-114", "10.40.2.1", "10.40.2.0-24", "10-40-2-114"),
            _peer("p-115", "10.40.2.1", "10.40.2.0-24", "10-40-2-115"),
            _peer("p-122", "10.40.3.1", "10.40.3.0-24", "10-40-3-122"),
        ]
    )
    plan = pools_lib.session_plan(LABELS + "10.40.2.115 10.40.2.0-24 true\n", resources)
    assert plan.splitlines() == [
        "10.40.2.114 10.40.2.0/24 10.40.2.1",
        "10.40.2.115 10.40.2.0/24 10.40.2.1",
        "10.40.3.122 10.40.3.0/24 10.40.3.1",
    ]


def test_session_plan_rejects_a_speaker_without_a_peer():
    """ORCH_UT_588: a speaker whose subnet has no BGPPeer stops the publication, naming the node."""
    with pytest.raises(ValueError, match="10.40.3.122"):
        pools_lib.session_plan(LABELS, _resources([_peer("peer-2", "10.40.2.1", "10.40.2.0-24")]))


class _FakeModule:
    """Stands in for AnsibleModule: records the result instead of exiting."""

    params = {}
    result = {}

    def __init__(self, **_):
        self.check_mode = False

    def exit_json(self, **kwargs):
        """Record the result."""
        _FakeModule.result = kwargs
        raise SystemExit(0)

    def fail_json(self, **kwargs):
        """Record the failure."""
        _FakeModule.result = {"failed": True, **kwargs}
        raise SystemExit(1)


def _run_module(monkeypatch, **params):
    import ansible.module_utils as utils  # pylint: disable=import-outside-toplevel

    monkeypatch.setitem(sys.modules, "ansible.module_utils.metallb_pools", pools_lib)
    monkeypatch.setattr(utils, "metallb_pools", pools_lib, raising=False)
    spec = importlib.util.spec_from_file_location(
        "publish_metallb_pools", PLUGINS / "modules" / "publish_metallb_pools.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    values = {"ranges": None, "legacy_range": "", "dest_dir": None, "mode": "0644", **params}
    monkeypatch.setattr(module, "AnsibleModule", type("M", (_FakeModule,), {"params": values}))
    with pytest.raises(SystemExit):
        module.main()
    return _FakeModule.result


def test_module_publishes_pools_and_the_session_plan_idempotently(monkeypatch, tmp_path):
    """ORCH_UT_589 (AC-028, AC-025): files are written once and a second run changes nothing."""
    (tmp_path / "bgp-resources.yaml").write_text(PER_SUBNET, encoding="utf-8")
    (tmp_path / "node-labels.txt").write_text(LABELS, encoding="utf-8")
    first = _run_module(monkeypatch, ranges=POOLS, dest_dir=str(tmp_path))
    assert first["changed"] is True and [p["name"] for p in first["pools"]] == ["main", "reserved"]
    assert (
        (tmp_path / "bgp-sessions.txt")
        .read_text(encoding="utf-8")
        .startswith("10.40.2.114 10.40.2.0/24 10.40.2.1")
    )
    assert "reserved" in (tmp_path / "bgp-resources.yaml").read_text(encoding="utf-8")
    assert _run_module(monkeypatch, ranges=POOLS, dest_dir=str(tmp_path))["changed"] is False


def test_module_without_dest_dir_only_resolves_the_pools(monkeypatch):
    """ORCH_UT_590: flat mode resolves the pools and writes nothing; a bad input fails clearly."""
    assert _run_module(monkeypatch, legacy_range=LEGACY_RANGE) == {
        "changed": False,
        "pools": [{"name": "first-pool", "addresses": [LEGACY_RANGE], "auto_assign": None}],
    }
    failed = _run_module(monkeypatch)
    assert failed["failed"] and "cannot be published" in failed["msg"]


def test_flat_legacy_range_renders_exactly_as_before():
    """ORCH_UT_591 (AC-006, AC-005a): the legacy string renders the same pool and L2Advertisement bytes."""
    for extra in (
        {},
        {
            "metallb_pools": [
                {"name": "first-pool", "addresses": [LEGACY_RANGE], "auto_assign": None}
            ]
        },
    ):
        rendered = _render_first_cp(FIRST_CP, pod_external_ip_range=LEGACY_RANGE, **extra)
        assert _section(rendered, "/tmp/ipaddress_pool.yaml") == LEGACY_POOL_TEXT
        assert _section(rendered, "/tmp/l2advertisement.yaml") == LEGACY_L2_TEXT


def test_flat_pool_list_renders_one_pool_per_entry_and_lists_them_in_the_l2_advertisement():
    """ORCH_UT_592 (AC-028): two pools give two IPAddressPool documents and one advertisement for both."""
    rendered = _render_first_cp(FIRST_CP, metallb_pools=POOLS)
    pools = list(yaml.safe_load_all(_section(rendered, "/tmp/ipaddress_pool.yaml")))
    assert [
        (d["metadata"]["name"], d["spec"]["autoAssign"], d["spec"]["addresses"]) for d in pools
    ] == [
        ("main", True, ["10.50.10.1-10.50.10.34"]),
        ("reserved", False, ["10.50.11.0/28", "10.50.11.32-10.50.11.40"]),
    ]
    advertisement = yaml.safe_load(_section(rendered, "/tmp/l2advertisement.yaml"))
    assert advertisement["kind"] == "L2Advertisement" and advertisement["spec"][
        "ipAddressPools"
    ] == ["main", "reserved"]


@pytest.mark.parametrize("template", NODE_TEMPLATES, ids=lambda p: p.name)
def test_session_check_is_wired_only_in_multi_subnet_mode(template):
    """ORCH_UT_593 (AC-025): the script and its runcmd step exist in BGP mode and not in flat mode."""
    multi = _render_first_cp(template, k8s_api_endpoint_mode="haproxy")
    flat = _render_first_cp(template)
    assert "path: /usr/local/bin/k8s-bgp-session-check.sh" in multi
    runcmd = [
        line
        for line in multi.splitlines()
        if line.strip().startswith("- /usr/local/bin/k8s-bgp-session-check.sh")
    ]
    assert runcmd == [
        "        - /usr/local/bin/k8s-bgp-session-check.sh {{ ds.meta_data.instance_data.v1.local_ipv4 }}"
    ]
    assert multi.rstrip().splitlines()[-1] == runcmd[0]
    assert "k8s-bgp-session-check" not in flat


def _stub_node(tmp_path, established):
    """Return an environment with fake crictl/vtysh where only the ToR addresses in ``established`` answer."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    crictl = bin_dir / "crictl"
    crictl.write_text(
        textwrap.dedent(
            f"""\
        #!/bin/bash
        if [ "$1" = "ps" ]; then echo frr-container; exit 0; fi
        shift 2
        case "$*" in
          *"show bgp neighbors "*" json"*)
            for tor in {' '.join(established)}; do
              case "$*" in *" $tor json"*) echo '{{"'"$tor"'": {{"bgpState": "Established"}}}}'; exit 0;; esac
            done
            echo '{{"bgpState": "Active"}}';;
          *) echo "FRR-DIAGNOSTIC-LINE";;
        esac
        """
        ),
        encoding="utf-8",
    )
    crictl.chmod(crictl.stat().st_mode | stat.S_IEXEC)
    return {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}


def _run_script(tmp_path, node_ip, established, plan, wait=2):
    mount = tmp_path / "mount"
    (mount / "metallb").mkdir(parents=True)
    (mount / "metallb" / "bgp-sessions.txt").write_text(plan, encoding="utf-8")
    script = tmp_path / "check.sh"
    script.write_text(
        Environment(autoescape=False)
        .from_string(SCRIPT.read_text(encoding="utf-8"))
        .render(
            k8s_client_mount_path=str(mount),
            k8s_bgp_session_wait_seconds=wait,
            k8s_bgp_session_poll_seconds=1,
        ),
        encoding="utf-8",
    )  # nosec CWE-116 — renders a shell script
    result = subprocess.run(
        ["bash", str(script), node_ip],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        env=_stub_node(tmp_path, established),
    )
    return result, mount / "metallb" / "logs" / f"bgp-session-{node_ip}.log"


PLAN = "10.40.2.114 10.40.2.0/24 10.40.2.1\n10.40.2.115 10.40.2.0/24 10.40.2.1\n10.40.3.122 10.40.3.0/24 10.40.3.1\n"


def test_session_check_passes_when_the_session_is_established(tmp_path):
    """ORCH_UT_594 (AC-025): an established session passes and writes a log line."""
    result, log = _run_script(tmp_path, "10.40.2.114", ["10.40.2.1"], PLAN)
    assert result.returncode == 0 and "is established" in result.stdout
    assert "Session to 10.40.2.1 (subnet 10.40.2.0/24) is established." in log.read_text(
        encoding="utf-8"
    )


def test_session_check_fails_with_one_short_message_and_the_detail_in_the_log(tmp_path):
    """ORCH_UT_595 (AC-025): the message names the subnet, speaker and ToR; FRR output stays in the log."""
    result, log = _run_script(tmp_path, "10.40.3.122", ["10.40.2.1"], PLAN)
    assert result.returncode == 1
    assert result.stderr.strip().splitlines() == [
        "ERROR: BGP session to the ToR switch 10.40.3.1 (subnet 10.40.3.0/24, speaker 10.40.3.122) is not established; "
        f"check the ToR BGP neighbor settings and reachability. Details: {log}"
    ]
    assert "FRR-DIAGNOSTIC-LINE" not in result.stdout + result.stderr
    assert "FRR-DIAGNOSTIC-LINE" in log.read_text(encoding="utf-8")


def test_session_check_ignores_nodes_that_are_not_speakers(tmp_path):
    """ORCH_UT_596: a node without a plan line exits at once without asking FRR."""
    result, _ = _run_script(tmp_path, "10.40.1.112", [], PLAN)
    assert result.returncode == 0 and "not a BGP speaker" in result.stdout


def test_session_check_fails_on_a_missing_plan_or_bad_address(tmp_path):
    """ORCH_UT_597: a missing plan and an invalid node address are errors, not silent passes."""
    missing, _ = _run_script(tmp_path, "10.40.2.114", [], "")
    assert missing.returncode == 1 and "plan" in missing.stderr
    (tmp_path / "bad").mkdir()
    bad, _ = _run_script(tmp_path / "bad", "not-an-ip", [], PLAN)
    assert bad.returncode == 1 and "Invalid node IPv4 address" in bad.stderr


def _fvt():
    return importlib.import_module("library.functions.metallb_pools_pxeboot_func")


def _fake_cluster(monkeypatch, config, pools, advertisements, services=(), haproxy=False):
    """Patch the lab access of the FVT checks with fixed cluster answers."""
    fvt = _fvt()
    monkeypatch.setattr(
        fvt,
        "_context",
        lambda host: ({"network_spec": {}}, [{"ADMIN_IP": "10.40.2.113"}], {}, config),
    )
    monkeypatch.setattr(fvt, "is_haproxy_endpoint_mode", lambda rows, spec: haproxy)
    answers = {
        "metallb_ip_address_pools": {
            "items": [{"metadata": {"name": name}, "spec": spec} for name, spec in pools.items()]
        },
        "metallb_bgp_advertisements" if haproxy else "metallb_l2_advertisements": {
            "items": [{"spec": {"ipAddressPools": advertisements}}]
        },
        "metallb_svc_lb": {"items": list(services)},
    }
    monkeypatch.setattr(
        fvt,
        "remote_json",
        lambda host, control, command: answers[
            next(key for key, value in fvt.PXEBOOT_COMMANDS.items() if value == command)
        ],
    )
    return fvt


def test_fvt_expected_pools_follow_the_declared_input():
    """ORCH_UT_598: the lab check expects the list form, or first-pool for the legacy string."""
    fvt = _fvt()
    assert fvt.expected_pools({"pod_external_ip_range": LEGACY_RANGE}) == [
        {"name": "first-pool", "addresses": [LEGACY_RANGE], "auto_assign": None}
    ]
    assert [
        (p["name"], p["auto_assign"])
        for p in fvt.expected_pools(
            {"pod_external_ip_ranges": POOLS, "pod_external_ip_range": LEGACY_RANGE}
        )
    ] == [("main", True), ("reserved", False)]
    assert fvt.expected_pools({}) == []


def test_fvt_pool_check_passes_for_matching_pools_and_names_every_difference(monkeypatch):
    """ORCH_UT_599 (TC-FVT-037): matching pools pass; a wrong address, autoAssign, extra or unlisted pool fails."""
    config = {"pod_external_ip_ranges": POOLS}
    live = {
        "main": {"addresses": ["10.50.10.1-10.50.10.34"], "autoAssign": True},
        "reserved": {
            "addresses": ["10.50.11.0/28", "10.50.11.32-10.50.11.40"],
            "autoAssign": False,
        },
    }
    fvt = _fake_cluster(monkeypatch, config, live, ["main", "reserved"])
    assert fvt.check_metallb_pools(None)["success"] is True
    live["reserved"] = {"addresses": ["10.50.11.0/28"], "autoAssign": True}
    live["stray"] = {"addresses": ["10.50.12.0/28"]}
    fvt = _fake_cluster(monkeypatch, config, live, ["main"])
    error = fvt.check_metallb_pools(None)["error"]
    assert "Pool reserved has addresses" in error and "autoAssign True, expected False" in error
    assert (
        "Unexpected pools: stray" in error and "not listed in the advertisement: reserved" in error
    )


def test_fvt_legacy_upgrade_check(monkeypatch):
    """ORCH_UT_600 (TC-FVT-039): one first-pool with the legacy range and in-pool addresses passes; a second pool fails."""
    service = {
        "metadata": {"namespace": "ns", "name": "svc"},
        "spec": {"type": "LoadBalancer"},
        "status": {"loadBalancer": {"ingress": [{"ip": "10.40.2.205"}]}},
    }
    config = {"pod_external_ip_range": LEGACY_RANGE}
    live = {"first-pool": {"addresses": [LEGACY_RANGE]}}
    fvt = _fake_cluster(monkeypatch, config, live, ["first-pool"], [service])
    assert fvt.check_metallb_legacy_pool_upgrade(None)["success"] is True
    live["second"] = {"addresses": ["10.40.2.230-10.40.2.240"]}
    fvt = _fake_cluster(monkeypatch, config, live, ["first-pool"], [service])
    assert (
        "Expected exactly one pool named first-pool"
        in fvt.check_metallb_legacy_pool_upgrade(None)["error"]
    )
    fvt = _fake_cluster(monkeypatch, {"pod_external_ip_ranges": POOLS}, live, [])
    assert fvt.check_metallb_legacy_pool_upgrade(None)["skipped"] is True
