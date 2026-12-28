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

"""Unit tests for LDMS dual-stack address handling.

ER-TELE-001-telemetry-dual-stack-endpoints-ldms-source:
    TC-UT-002  per-source address handling: the external aggregator-to-sampler
               address (IPv6 first only when proved from the pod network,
               admin IPv4 otherwise), IPv6-only nodes skipped with a reason
    FR-6.1     IPv4-only inventories are unchanged and LDMS internal
               communication stays on IPv4 (LDMS is retained on IPv4)
"""

import importlib.util
import json
import re
import sys
from pathlib import Path

import jinja2
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
TELEMETRY = REPO_ROOT / "src/telemetry"
LDMS_ROLE = TELEMETRY / "roles/deploy_ldms"
AGGR_CHART = LDMS_ROLE / "files/nersc-ldms-aggr/nersc-ldms-aggr/templates"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


selector = _load(
    "select_ldms_node_addresses", TELEMETRY / "plugins/modules/select_ldms_node_addresses.py"
)


def _node(name, host, admin_ipv6="", bindv6only=False):
    return {"name": name, "ansible_host": host, "admin_ipv6": admin_ipv6, "bindv6only": bindv6only}


def test_ipv4_only_inventory_is_untouched():
    """L-S1 and L-S6: without an admin IPv6 address nothing is selected or reported."""
    result = selector.select_node_addresses(
        [_node("c1", "10.0.1.10"), _node("c2", "c2.omnia.test")], cluster_ipv6_capable=True
    )
    assert result == {
        "ipv6_candidates": [],
        "addresses": {},
        "selection": [],
        "unusable": [],
        "invalid": [],
    }


@pytest.mark.parametrize(
    "cluster, reachable, expected, family, reason",
    [
        (True, ["2001:db8::10"], "2001:db8::10", "ipv6", ""),
        (False, [], "10.0.1.10", "ipv4", "cluster_not_ipv6"),
        (True, [], "10.0.1.10", "ipv4", "ipv6_unreachable_from_pods"),
    ],
)
def test_dual_stack_node_uses_one_literal_address(cluster, reachable, expected, family, reason):
    """L-S2 and L-S3: IPv6 only when proved from the pods, unbracketed; IPv4 otherwise."""
    result = selector.select_node_addresses(
        [_node("c1", "10.0.1.10", "2001:DB8:0::10")],
        cluster_ipv6_capable=cluster,
        ipv6_reachable=reachable,
    )
    assert result["ipv6_candidates"] == ["2001:db8::10"]
    assert result["addresses"] == {"c1": expected}
    assert (result["selection"][0]["family"], result["selection"][0]["reason"]) == (family, reason)
    assert "[" not in result["addresses"]["c1"]


def test_ipv6_only_node_without_ipv6_path_is_skipped():
    """L-S5: an IPv6-only node in an IPv4-only cluster is skipped with a reason, not collected."""
    result = selector.select_node_addresses(
        [_node("c1", "2001:db8::20")], cluster_ipv6_capable=False
    )
    assert result["addresses"] == {}
    assert [(u["node"], u["ip"], u["reason"]) for u in result["unusable"]] == [
        ("c1", "2001:db8::20", "ipv6_unreachable_from_pods")
    ]


def test_bindv6only_node_is_skipped_unless_ipv6_is_selected():
    """A [::] listener with bindv6only=1 rejects IPv4, so IPv4 is never chosen for that node."""
    node = _node("c1", "10.0.1.10", "2001:db8::10", bindv6only=True)
    blocked = selector.select_node_addresses([node], cluster_ipv6_capable=False)
    assert blocked["addresses"] == {}
    assert blocked["unusable"][0]["reason"] == "bindv6only_ipv4_rejected"
    reachable = selector.select_node_addresses(
        [node], cluster_ipv6_capable=True, ipv6_reachable=["2001:db8::10"]
    )
    assert reachable["addresses"] == {"c1": "2001:db8::10"}


@pytest.mark.parametrize(
    "value", ["fe80::1", "fe80::1%eth0", "::1", "ff02::1", "::", "::ffff:10.0.1.10", "nope"]
)
def test_unusable_admin_ipv6_is_reported_and_ipv4_kept(value):
    """Invalid admin IPv6 values are reported; the node keeps its admin IPv4 address."""
    result = selector.select_node_addresses(
        [_node("c1", "10.0.1.10", value)], cluster_ipv6_capable=True
    )
    assert result["invalid"] == [{"node": "c1", "field": "admin_ipv6", "value": value}]
    assert result["addresses"] == {"c1": "10.0.1.10"}
    assert result["selection"][0]["reason"] == "ipv6_invalid"


def test_invalid_ipv6_only_node_is_skipped_as_invalid_address():
    """A node whose only address is an unusable IPv6 literal is skipped as invalid_address."""
    result = selector.select_node_addresses([_node("c1", "fe80::5")], cluster_ipv6_capable=True)
    assert result["unusable"][0]["reason"] == "invalid_address"


def _render_host_map(address_map):
    env = jinja2.Environment(trim_blocks=True)
    env.filters["unique"] = lambda values: list(dict.fromkeys(values))
    template = (LDMS_ROLE / "templates/ldms/host_map.slurm-cluster.json.j2").read_text(
        encoding="utf-8"
    )
    rendered = env.from_string(template).render(
        _ldms_host_map_hosts=["c2", "c1"],
        groups={"slurm_node": ["c1", "c2"]},
        hostvars={
            "c1": {"ansible_host": "10.0.1.10"},
            "c2": {"ansible_host": "10.0.1.11"},
            "localhost": {"domain_name": "omnia.test"},
        },
        _ldms_node_address_map=address_map,
    )
    return {entry["hostname"]: entry for entry in json.loads(rendered)}


def test_host_map_uses_the_selected_literal_and_keeps_ipv4_otherwise():
    """The aggregator host map carries the selected literal; other nodes keep ansible_host."""
    unchanged = _render_host_map({})
    assert [unchanged[h]["hostaddr"] for h in ("c1.omnia.test", "c2.omnia.test")] == [
        "10.0.1.10",
        "10.0.1.11",
    ]
    selected = _render_host_map({"c1": "2001:db8::10"})
    assert (
        selected["c1.omnia.test"]["hostaddr"]
        == selected["c1.omnia.test"]["ip_address"]
        == "2001:db8::10"
    )
    assert selected["c2.omnia.test"]["hostaddr"] == "10.0.1.11"


def test_ldms_internal_communication_stays_ipv4():
    """FR-6.1: aggregator and store Services and the Vector-LDMS listener keep their IPv4 form."""
    for path in (
        AGGR_CHART / "Service.nersc-ldms-agg.yaml",
        AGGR_CHART / "Service.nersc-ldms-store.yaml",
        LDMS_ROLE / "templates/ldms/values.yaml.j2",
    ):
        assert "ipFamilyPolicy" not in path.read_text(encoding="utf-8"), path.name
    vector = (LDMS_ROLE / "templates/vector/vector-ldms-config.toml.j2").read_text(encoding="utf-8")
    assert 'address = "0.0.0.0:{{ vector.ldms.metrics_port }}"' in vector


# Mapping rows of a dual-stack Slurm deployment, as the orchestrator holds them after
# normalising pxe_mapping_file.csv (ADMIN_IP -> ADMIN_IPV4, BMC_IP -> BMC_IPV4).
ORCHESTRATOR_TEMPLATE = (
    REPO_ROOT
    / "src/orchestrator/roles/generate_inventories/templates/nodes/orchestrator_inventory.yml.j2"
)
MAPPING_ROWS = [
    (
        "slurm_node_rhel_10_2_x86_64",
        "grp1",
        "1B4M8F3",
        "slurm-node1",
        "10.43.1.101",
        "192.0.2.104",
        "fd00:10:43:1::101",
        "x1",
    ),
    (
        "slurm_control_node_rhel_10_2_x86_64",
        "grp0",
        "GZF6ZS3",
        "slurm-control-node1",
        "10.43.1.102",
        "192.0.2.209",
        "fd00:10:43:1::102",
        "x2",
    ),
    (
        "login_compiler_node_rhel_10_2_x86_64",
        "grp2",
        "H94M8F3",
        "slurm-node2",
        "10.43.1.103",
        "192.0.2.99",
        "fd00:10:43:1::103",
        "x3",
    ),
]


def _mapping_nodes(with_ipv6=True, drop_key=False):
    nodes = []
    for functional_group, group, tag, host, admin_ip, bmc_ip, admin_ipv6, xname in MAPPING_ROWS:
        value = {
            "FUNCTIONAL_GROUP_NAME": functional_group,
            "GROUP_NAME": group,
            "SERVICE_TAG": tag,
            "HOSTNAME": host,
            "ADMIN_IPV4": admin_ip,
            "BMC_IPV4": bmc_ip,
            "XNAME": xname,
        }
        if not drop_key:
            value["ADMIN_IPV6"] = admin_ipv6 if with_ipv6 else ""
        nodes.append({"key": xname, "value": value})
    return nodes


def _render_inventory(nodes):
    env = jinja2.Environment(trim_blocks=True)
    text = ORCHESTRATOR_TEMPLATE.read_text(encoding="utf-8")
    rendered = env.from_string(text).render(mapping_nodes_var=nodes, inventory_kube_vip="")
    return rendered, yaml.safe_load(rendered)["all"]["children"]


def test_orchestrator_inventory_carries_admin_ipv6_as_a_string():
    """A mapping row with ADMIN_IPV6 gives the host an admin_ipv6 string; ansible_host is IPv4."""
    _, children = _render_inventory(_mapping_nodes())
    host = children["slurm_node_rhel_10_2_x86_64"]["hosts"]["slurm-node1"]
    assert host == {
        "ansible_host": "10.43.1.101",
        "bmc_ip": "192.0.2.104",
        "service_tag": "1B4M8F3",
        "group_name": "grp1",
        "admin_ipv6": "fd00:10:43:1::101",
    }


@pytest.mark.parametrize("kwargs", [{"with_ipv6": False}, {"drop_key": True}])
def test_orchestrator_inventory_is_unchanged_without_admin_ipv6(kwargs):
    """An IPv4-only mapping (empty or absent ADMIN_IPV6) renders no admin_ipv6 key at all."""
    rendered, children = _render_inventory(_mapping_nodes(**kwargs))
    assert "admin_ipv6" not in rendered
    assert children["slurm_node_rhel_10_2_x86_64"]["hosts"]["slurm-node1"] == {
        "ansible_host": "10.43.1.101",
        "bmc_ip": "192.0.2.104",
        "service_tag": "1B4M8F3",
        "group_name": "grp1",
    }


def _group_patterns():
    """Group-name regexes the deploy role applies to the inventory, read from the task file."""
    tasks = yaml.safe_load(
        (LDMS_ROLE / "tasks/build_deployment_inventory.yml").read_text(encoding="utf-8")
    )
    block = next(
        t
        for t in tasks
        if t.get("name") == "Load slurm inventory for aggregator/sampler node delegation"
    )
    patterns = {}
    for task in block["block"]:
        name = task.get("name", "")
        if name.startswith("Collect Slurm"):
            patterns[name] = re.search(
                r"selectattr\('key', 'match', '([^']+)'\)", task["loop"]
            ).group(1)
    return patterns


def test_real_slurm_groups_reach_the_ldms_roles_with_admin_ipv6():
    """The generated group names are picked up by the LDMS group patterns and keep admin_ipv6."""
    _, children = _render_inventory(_mapping_nodes())
    patterns = _group_patterns()
    assert len(patterns) == 4
    picked = {}
    for pattern in patterns.values():
        for group, body in children.items():
            if re.match(pattern, group):
                picked.update(body["hosts"])
    assert sorted(picked) == ["slurm-control-node1", "slurm-node1", "slurm-node2"]
    assert {host: attrs["admin_ipv6"] for host, attrs in picked.items()} == {
        "slurm-node1": "fd00:10:43:1::101",
        "slurm-control-node1": "fd00:10:43:1::102",
        "slurm-node2": "fd00:10:43:1::103",
    }


def test_real_nodes_select_ipv6_when_proved_and_ipv4_otherwise():
    """Dual-stack Slurm nodes: IPv6 literal when the pods reach it, admin IPv4 when they cannot."""
    _, children = _render_inventory(_mapping_nodes())
    hosts = {h: a for body in children.values() for h, a in body["hosts"].items()}
    nodes = [_node(h, a["ansible_host"], a["admin_ipv6"]) for h, a in sorted(hosts.items())]
    reachable = ["fd00:10:43:1::101", "fd00:10:43:1::102"]
    result = selector.select_node_addresses(
        nodes, cluster_ipv6_capable=True, ipv6_reachable=reachable
    )
    assert result["addresses"] == {
        "slurm-control-node1": "fd00:10:43:1::102",
        "slurm-node1": "fd00:10:43:1::101",
        "slurm-node2": "10.43.1.103",
    }
    assert {s["node"]: (s["family"], s["reason"]) for s in result["selection"]}["slurm-node2"] == (
        "ipv4",
        "ipv6_unreachable_from_pods",
    )
    blocked = selector.select_node_addresses(nodes, cluster_ipv6_capable=False)
    assert set(blocked["addresses"].values()) == {"10.43.1.101", "10.43.1.102", "10.43.1.103"}


def test_bindv6only_precheck_only_runs_on_nodes_with_admin_ipv6():
    """IPv4-only inventories add no per-node SSH work for the bindv6only check."""
    tasks = yaml.safe_load(
        (TELEMETRY / "roles/precheck/tasks/check_ldms_slurm_nodes.yml").read_text(encoding="utf-8")
    )
    check = next(
        t
        for t in tasks
        if t.get("name") == "Check net.ipv6.bindv6only on Slurm nodes with an admin IPv6 address"
    )
    assert "admin_ipv6" in check["when"]
    assert check["failed_when"] is False and check["ignore_unreachable"] is True
