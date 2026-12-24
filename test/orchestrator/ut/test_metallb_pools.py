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
the pool list required, and the speaker-side BGP session check.
"""

import importlib.util
import ipaddress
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

from .test_metallb_bgp import (
    ACTIVE,
    BGP,
    DECLARED,
    FIRST_CP,
    ROWS,
    SPEAKERS,
    TEMPLATES,
    _render_first_cp,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
PLUGINS = REPO_ROOT / "src" / "orchestrator" / "plugins"
ORCHESTRATOR_ROLES = REPO_ROOT / "src" / "orchestrator" / "roles"
sys.path.insert(0, str(PLUGINS))

from module_utils import metallb_bgp as bgp  # noqa: E402  # pylint: disable=C0413,C0411

METADATA = TEMPLATES / "metadata_svc"
NODE_TEMPLATES = (
    FIRST_CP,
    METADATA / "ms-group-service_kube_control_plane_x86_64.yaml.j2",
    METADATA / "ms-group-service_kube_node_x86_64.yaml.j2",
)
SCRIPT = TEMPLATES / "k8s-scripts" / "k8s-bgp-session-check.sh.j2"
SINGLE_POOL_TEXT = (
    "apiVersion: metallb.io/v1beta1\nkind: IPAddressPool\nmetadata:\n  name: pod-external\n"
    "  namespace: metallb-system\nspec:\n  autoAssign: true\n  addresses:\n  - 10.40.2.201-10.40.2.220\n"
)
SINGLE_L2_TEXT = (
    "apiVersion: metallb.io/v1beta1\nkind: L2Advertisement\nmetadata:\n  name: default\n"
    "  namespace: metallb-system\nspec:\n  ipAddressPools:\n  - pod-external\n"
)
POOLS = [
    {"name": "main", "addresses": ["10.50.10.1-10.50.10.34"], "auto_assign": True},
    {
        "name": "reserved",
        "addresses": ["10.50.11.0/28", "10.50.11.32-10.50.11.40"],
        "auto_assign": False,
    },
]


def _bgp_documents(pools):
    peers = bgp.resolve_peers(DECLARED, ACTIVE, BGP)
    speakers, bgp_ids, _ = bgp.resolve_speakers(ROWS, DECLARED, SPEAKERS)
    text = bgp.render_bgp_resources(pools, peers, speakers, bgp_ids)
    return peers, speakers, list(yaml.safe_load_all(text))


def test_pool_list_defaults_auto_assign_to_the_first_pool_only():
    """ORCH_UT_581 (AC-028): auto_assign is true for the first pool and false for the others."""
    pools = bgp.normalize_pools(
        [
            {"name": "main", "addresses": ["10.50.10.0/28"]},
            {"name": "extra", "addresses": ["10.50.11.0/28"]},
            {"name": "set", "addresses": ["10.50.12.0/28"], "auto_assign": True},
        ]
    )
    assert [(p["name"], p["auto_assign"]) for p in pools] == [
        ("main", True),
        ("extra", False),
        ("set", True),
    ]
    assert bgp.pool_document(pools[1])["spec"]["autoAssign"] is False


@pytest.mark.parametrize(
    "ranges, message",
    [
        ([{"addresses": ["10.0.0.0/28"]}], "has no name"),
        ([{"name": "a", "addresses": []}], "non-empty list of addresses"),
        ([{"name": "a", "addresses": [""]}], "non-empty list of addresses"),
        (
            [
                {"name": "a", "addresses": ["10.0.0.0/28"]},
                {"name": "a", "addresses": ["10.0.1.0/28"]},
            ],
            "more than once",
        ),
        ([{"name": "a", "addresses": ["10.0.0.0/28"], "auto_assign": "yes"}], "non-boolean"),
        (None, "is not set"),
        ([], "is not set"),
    ],
)
def test_invalid_pool_input_is_rejected(ranges, message):
    """ORCH_UT_582: a pool without name or addresses, a duplicate name or no list is an error."""
    with pytest.raises(ValueError, match=message):
        bgp.normalize_pools(ranges)


def test_bgp_resources_get_one_pool_per_entry_and_the_advertisement_lists_them():
    """ORCH_UT_583 (AC-028): one IPAddressPool per pool, all listed in the BGPAdvertisement."""
    _, _, documents = _bgp_documents(POOLS)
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


def test_session_plan_has_one_line_per_speaker_with_its_tor_address():
    """ORCH_UT_586 (AC-025): speaker IP, rack subnet and ToR address, sorted by speaker."""
    peers, speakers, _ = _bgp_documents(POOLS)
    plan = bgp.render_session_plan(peers, speakers).splitlines()
    expected = {
        "10.40.1.112 10.40.1.0/24 10.40.1.1",
        "10.40.2.114 10.40.2.0/24 10.40.2.1",
        "10.40.2.115 10.40.2.0/24 10.40.2.1",
        "10.40.3.122 10.40.3.0/24 10.40.3.1",
        "10.40.3.124 10.40.3.0/24 10.40.3.1",
    }
    assert set(plan) == expected and len(plan) == len(expected)
    assert plan == sorted(plan, key=lambda line: tuple(map(int, line.split()[0].split("."))))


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


def _run_module(monkeypatch, name, **params):
    import ansible.module_utils as utils  # pylint: disable=import-outside-toplevel

    monkeypatch.setitem(sys.modules, "ansible.module_utils.metallb_bgp", bgp)
    monkeypatch.setattr(utils, "metallb_bgp", bgp, raising=False)
    spec = importlib.util.spec_from_file_location(name, PLUGINS / "modules" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "AnsibleModule", type("M", (_FakeModule,), {"params": params}))
    with pytest.raises(SystemExit):
        module.main()
    return _FakeModule.result


def test_resolve_module_returns_the_pools_or_a_clear_failure(monkeypatch):
    """ORCH_UT_589: the module resolves the list and rejects an empty or invalid one."""
    listed = _run_module(monkeypatch, "resolve_metallb_pools", ranges=POOLS)
    assert listed["changed"] is False and [p["name"] for p in listed["pools"]] == [
        "main",
        "reserved",
    ]
    failed = _run_module(monkeypatch, "resolve_metallb_pools", ranges=[])
    assert failed["failed"] and "pools are invalid" in failed["msg"]


def _section(rendered, path):
    """Return the dedented content of one write_files entry of a rendered cloud-config."""
    match = re.search(
        rf"- path: {re.escape(path)}\n.*?content: \|\n(.*?)(?=\n        - path: |\n      runcmd:)",
        rendered,
        re.S,
    )
    assert match, f"{path} is not written"
    return textwrap.dedent(match.group(1)).rstrip("\n") + "\n"


def test_flat_single_pool_renders_the_pool_and_the_l2_advertisement():
    """ORCH_UT_591 (AC-028): one pool renders one IPAddressPool and an L2Advertisement naming it."""
    pools = [
        {"name": "pod-external", "addresses": ["10.40.2.201-10.40.2.220"], "auto_assign": True}
    ]
    rendered = _render_first_cp(FIRST_CP, metallb_pools=pools)
    assert _section(rendered, "/tmp/ipaddress_pool.yaml") == SINGLE_POOL_TEXT
    assert _section(rendered, "/tmp/l2advertisement.yaml") == SINGLE_L2_TEXT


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
              case "$*" in *" $tor json"*)
                echo '{{"'"$tor"'": {{"bgpState": "Established"}}}}'
                if [ -n "$STUB_NOISE" ]; then sleep 0.3; head -c 300000 /dev/zero | tr '\\0' ' '; exit "${{PIPESTATUS[1]}}"; fi
                exit 0;; esac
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


def _run_script(tmp_path, node_ip, established, plan, wait=2, noisy=False):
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
        env={**_stub_node(tmp_path, established), **({"STUB_NOISE": "1"} if noisy else {})},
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


def _fake_cluster(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    monkeypatch, config, pools, advertisements, services=(), haproxy=False
):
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
    """ORCH_UT_598: the lab check expects the pools of the list, with auto_assign defaults."""
    fvt = _fvt()
    assert [
        (p["name"], p["auto_assign"]) for p in fvt.expected_pools({"pod_external_ip_ranges": POOLS})
    ] == [
        ("main", True),
        ("reserved", False),
    ]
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


def test_session_check_passes_when_frr_keeps_writing_after_the_match(tmp_path):
    """ORCH_UT_611: an established session is not lost to SIGPIPE when more output follows the match."""
    result, _ = _run_script(tmp_path, "10.40.2.114", ["10.40.2.1"], PLAN, noisy=True)
    assert result.returncode == 0 and "is established" in result.stdout


@pytest.mark.parametrize(
    "line",
    [
        "10.40.2.114 10.40.2.0/24 10.40.2.1;reboot",
        "10.40.2.114 10.40.2.0/24 $(id)",
        "10.40.2.114 not-a-subnet 10.40.2.1",
        "10.40.2.114 10.40.2.0/24",
    ],
)
def test_session_check_rejects_an_invalid_plan_line_for_the_node(tmp_path, line):
    """ORCH_UT_612: a malformed rack or ToR value for this node stops the check instead of reaching FRR."""
    result, _ = _run_script(tmp_path, "10.40.2.114", ["10.40.2.1"], line + "\n")
    assert result.returncode == 1 and "invalid line" in result.stderr


SELECTOR = [{"matchLabels": {"node-role.kubernetes.io/control-plane": ""}}]


@pytest.mark.parametrize("flag", ["True", True])
def test_flat_l2_advertisement_is_limited_to_control_planes_when_workers_are_outside(flag):
    """ORCH_UT_613 (AC-024): workers outside the control-plane subnet leave only masters to announce."""
    rendered = _render_first_cp(
        FIRST_CP, metallb_pools=POOLS, k8s_workers_outside_control_plane=flag
    )
    advertisement = yaml.safe_load(_section(rendered, "/tmp/l2advertisement.yaml"))
    assert advertisement["spec"]["nodeSelectors"] == SELECTOR
    assert advertisement["spec"]["ipAddressPools"] == ["main", "reserved"]


@pytest.mark.parametrize("extra", [{}, {"k8s_workers_outside_control_plane": "False"}])
def test_flat_l2_advertisement_is_unchanged_when_all_nodes_share_the_subnet(extra):
    """ORCH_UT_614 (AC-006): without workers outside the subnet the L2Advertisement has no selector."""
    pools = [
        {"name": "pod-external", "addresses": ["10.40.2.201-10.40.2.220"], "auto_assign": True}
    ]
    rendered = _render_first_cp(FIRST_CP, metallb_pools=pools, **extra)
    assert _section(rendered, "/tmp/l2advertisement.yaml") == SINGLE_L2_TEXT


def test_multi_subnet_mode_writes_no_l2_advertisement():
    """ORCH_UT_615: BGP mode has no L2Advertisement, whatever the worker layout."""
    rendered = _render_first_cp(
        FIRST_CP,
        metallb_pools=POOLS,
        k8s_api_endpoint_mode="haproxy",
        k8s_workers_outside_control_plane="True",
    )
    assert "l2advertisement.yaml" not in rendered and "L2Advertisement" not in rendered


def _outside_flag(rows, control_plane_cidr):
    """Evaluate the k8s_workers_outside_control_plane fact expression of the k8s_config role."""
    tasks = yaml.safe_load(
        (ORCHESTRATOR_ROLES / "k8s_config" / "tasks" / "create_k8s_config_nfs.yml").read_text(
            encoding="utf-8"
        )
    )
    task = next(
        t
        for t in tasks
        if t.get("name") == "Check whether Kubernetes workers sit outside the control-plane subnet"
    )
    expression = task["ansible.builtin.set_fact"]["k8s_workers_outside_control_plane"]
    environment = Environment(
        autoescape=False, trim_blocks=True
    )  # nosec CWE-116 — renders a fact expression
    environment.tests["match"] = lambda value, pattern: re.match(pattern, str(value)) is not None
    environment.filters["ansible.utils.ipaddr"] = lambda value, network: (
        str(value) if ipaddress.ip_address(value) in ipaddress.ip_network(network) else False
    )
    rendered = environment.from_string(expression).render(
        pxe_data_for_cidr={"list": rows}, k8s_control_plane_cidr=control_plane_cidr
    )
    return rendered.strip()


def test_outside_flag_follows_the_worker_addresses():
    """ORCH_UT_616 (AC-024): the fact is True only when a worker lies outside the control-plane subnet."""
    cp = "service_kube_control_plane_first_rhel_10_2_x86_64"
    worker = "service_kube_node_rhel_10_2_x86_64"
    same = [
        {"FUNCTIONAL_GROUP_NAME": cp, "ADMIN_IP": "10.40.2.113"},
        {"FUNCTIONAL_GROUP_NAME": worker, "ADMIN_IP": "10.40.2.114"},
    ]
    elsewhere = same + [{"FUNCTIONAL_GROUP_NAME": worker, "ADMIN_IP": "10.40.3.122"}]
    assert _outside_flag(same, "10.40.2.0/24") == "False"
    assert _outside_flag(elsewhere, "10.40.2.0/24") == "True"
    assert _outside_flag([same[0]], "10.40.2.0/24") == "False"


SPEC = {
    "Networks": [
        {
            "admin_network": {
                "subnet": "10.40.1.0",
                "netmask_bits": "24",
                "additional_subnets": [
                    {"subnet": "10.40.2.0", "netmask_bits": "24"},
                    {"subnet": "10.40.3.0", "netmask_bits": "24"},
                ],
            }
        }
    ]
}
CP_GROUP = "service_kube_control_plane_first_rhel_10_2_x86_64"
WK_GROUP = "service_kube_node_rhel_10_2_x86_64"


def _lab_rows(*worker_ips):
    rows = [{"EXPECTED_FUNCTIONAL_GROUP": CP_GROUP, "ADMIN_IP": "10.40.2.113", "HOSTNAME": "cp"}]
    return rows + [
        {"EXPECTED_FUNCTIONAL_GROUP": WK_GROUP, "ADMIN_IP": ip, "HOSTNAME": f"w{n}"}
        for n, ip in enumerate(worker_ips)
    ]


def test_fvt_workers_outside_the_control_plane_subnet():
    """ORCH_UT_617: the lab check decides from the mapping and network_spec whether the selector applies."""
    fvt = _fvt()
    assert fvt.workers_outside_control_plane(_lab_rows("10.40.2.114"), SPEC) is False
    assert fvt.workers_outside_control_plane(_lab_rows("10.40.2.114", "10.40.3.122"), SPEC) is True


def _announcer_cluster(monkeypatch, selectors, announced):
    fvt = _fvt()
    rows = _lab_rows("10.40.2.114", "10.40.3.122")
    monkeypatch.setattr(fvt, "_context", lambda host: ({"network_spec": SPEC}, rows, {}, {}))
    nodes = [
        {"metadata": {"name": "10.40.2.113", "labels": {fvt.CONTROL_PLANE_LABEL: ""}}},
        {"metadata": {"name": "10.40.2.114", "labels": {}}},
    ]
    service = {
        "metadata": {"namespace": "ns", "name": "svc"},
        "spec": {"type": "LoadBalancer"},
    }
    events = {
        "items": [
            {
                "involvedObject": {"namespace": "ns", "name": "svc"},
                "message": f'announcing from node "{announced}" with protocol "layer2"',
                "lastTimestamp": "2026-12-24T10:00:00Z",
            }
        ]
    }
    answers = {
        "metallb_l2_advertisements": {
            "items": [{"metadata": {"name": "default"}, "spec": {"nodeSelectors": selectors}}]
        },
        "kubernetes_nodes": {"items": nodes},
        "metallb_svc_lb": {"items": [service]},
        "metallb_node_assigned_events": events,
    }
    monkeypatch.setattr(
        fvt,
        "remote_json",
        lambda host, control, command: answers[
            next(key for key, value in fvt.PXEBOOT_COMMANDS.items() if value == command)
        ],
    )
    return fvt


def test_fvt_l2_announcer_check_passes_for_a_selector_and_a_master_announcer(monkeypatch):
    """ORCH_UT_618 (TC-FVT-024): selector present and the service announced from a master passes."""
    fvt = _announcer_cluster(monkeypatch, SELECTOR, "10.40.2.113")
    assert fvt.check_metallb_l2_announcers(None)["success"] is True


def test_fvt_l2_announcer_check_names_a_missing_selector_and_a_worker_announcer(monkeypatch):
    """ORCH_UT_619 (TC-FVT-024): no selector, or a worker as announcer, fails and names the cause."""
    fvt = _announcer_cluster(monkeypatch, None, "10.40.2.114")
    error = fvt.check_metallb_l2_announcers(None)["error"]
    assert "not limited to control-plane nodes" in error and "10.40.2.114" in error


def test_fvt_declared_speaker_count_reads_the_node_of_each_speaker_map():
    """ORCH_UT_624: the lab helper counts mapped nodes from the {node, bgp_id} speaker maps, by IP or hostname."""
    helpers = importlib.import_module("library.functions._kubernetes_helpers")
    rows = [
        {"ADMIN_IP": "10.40.2.114", "HOSTNAME": "w1"},
        {"ADMIN_IP": "10.40.3.122", "HOSTNAME": "w2"},
        {"ADMIN_IP": "10.40.3.123", "HOSTNAME": "w3"},
    ]
    spec = {
        "k8s_bgp": {
            "speakers": [{"node": "10.40.2.114", "bgp_id": ""}, {"node": "w2", "bgp_id": ""}]
        }
    }
    assert helpers.declared_speaker_count(rows, spec) == 2
    assert helpers.declared_speaker_count(rows, {}) == 0
