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
