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

"""Unit tests for iDRAC dual-stack files as the orchestrator writes them.

ER-TELE-001-telemetry-dual-stack-endpoints-idrac-source:
    TC-UT-003  address selection on a real dual-stack bmc_group_data.csv
    The orchestrator's generated file is read by the telemetry parser.
"""

import importlib.util
import sys
from pathlib import Path

import jinja2
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
PLUGINS = REPO_ROOT / "src/telemetry/plugins"


def _load(name, path):
    """Import a production file by path under the name Ansible gives it."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


bmc = _load("ansible.module_utils.bmc_address", PLUGINS / "module_utils/bmc_address.py")
parse_module = _load("parse_bmc_group_data", PLUGINS / "modules/parse_bmc_group_data.py")
IDRAC_ROLE = REPO_ROOT / "src/telemetry/roles/deploy_idrac_telemetry"


def _select(text, **kwargs):
    _, entries, invalid = bmc.parse_bmc_entries(text)
    return bmc.select_bmc_addresses(entries, **kwargs), invalid


# bmc_group_data.csv of a dual-stack deployment (BMC_IPV6 column, no PARENT values).
REAL_CSV = (
    "BMC_IP,GROUP_NAME,PARENT,BMC_IPV6\n"
    "192.0.2.104,grp1,,fd00:10:43:1::12\n"
    "192.0.2.209,grp0,,fd00:10:43:1::13\n"
    "192.0.2.99,grp2,,fd00:10:43:1::14\n"
)
REAL_IPV6 = ["fd00:10:43:1::12", "fd00:10:43:1::13", "fd00:10:43:1::14"]
REAL_IPV4 = ["192.0.2.104", "192.0.2.209", "192.0.2.99"]
INVENTORY_ROLE = REPO_ROOT / "src/orchestrator/roles/generate_inventories"


def test_real_file_selects_ipv6_for_every_bmc_when_proved():
    """Unique-local BMC IPv6 addresses are accepted; each BMC gets exactly one address in pod 0."""
    selection, invalid = _select(
        REAL_CSV, evaluate_ipv6=True, cluster_ipv6_capable=True, ipv6_reachable=REAL_IPV6
    )
    assert invalid == []
    assert selection["bmc_ips_dict"] == {"MGMT_node": REAL_IPV6}
    assert [s["family"] for s in selection["selection"]] == ["ipv6"] * 3
    assert bmc.parent_tags_from_text(REAL_CSV) == []


def test_real_file_falls_back_to_ipv4_per_bmc():
    """A failed IPv6 BMC uses its IPv4; the others stay on IPv6; never two addresses per BMC."""
    selection, _ = _select(
        REAL_CSV,
        evaluate_ipv6=True,
        cluster_ipv6_capable=True,
        ipv6_reachable=REAL_IPV6[:2],
        ipv6_validation_failed=[REAL_IPV6[1]],
    )
    assert selection["bmc_ips_dict"] == {"MGMT_node": [REAL_IPV6[0], REAL_IPV4[1], REAL_IPV4[2]]}
    assert [s["reason"] for s in selection["selection"]] == [
        "",
        bmc.REASON_IPV6_VALIDATION_FAILED,
        bmc.REASON_IPV6_UNREACHABLE,
    ]
    flat = [ip for ips in selection["bmc_ips_dict"].values() for ip in ips]
    assert len(flat) == len(set(flat)) == 3


def test_real_file_on_ipv4_only_cluster_uses_ipv4():
    """A cluster without an IPv6 pod CIDR keeps every BMC on its IPv4 address."""
    selection, _ = _select(REAL_CSV, evaluate_ipv6=True, cluster_ipv6_capable=False)
    assert selection["bmc_ips_dict"] == {"MGMT_node": REAL_IPV4}
    reasons = {s["reason"] for s in selection["selection"]}
    assert reasons == {bmc.REASON_CLUSTER_NOT_IPV6}


def _rendered_orchestrator_csv(rows, oim_bmc_ipv4="192.0.2.1"):
    """Render the orchestrator's bmc_group_data.csv template as Ansible does (trim_blocks)."""
    env = jinja2.Environment(trim_blocks=True)
    template = (INVENTORY_ROLE / "templates/nodes/bmc_group_data.csv.j2").read_text(
        encoding="utf-8"
    )
    nodes = [
        {
            "key": f"x{i}",
            "value": {"XNAME": f"x{i}", "GROUP_NAME": group, "BMC_IPV4": v4, "BMC_IPV6": v6},
        }
        for i, (group, v4, v6) in enumerate(rows)
    ]
    return env.from_string(template).render(
        mapping_nodes_var=nodes,
        group_data={g: {} for g, _, _ in rows},
        hostvars={
            "localhost": {"Networks": [{"admin_network": {"primary_oim_bmc_ipv4": oim_bmc_ipv4}}]}
        },
    )


def test_orchestrator_output_is_read_by_the_telemetry_parser():
    """Contract: generate_inventories output parses to one address per BMC."""
    text = _rendered_orchestrator_csv(
        [
            ("grp1", "192.0.2.104", "fd00:10:43:1::12"),
            ("grp0", "192.0.2.209", "fd00:10:43:1::13"),
            ("grp2", "192.0.2.99", ""),
        ]
    )
    assert text.splitlines()[0] == "BMC_IP,GROUP_NAME,PARENT,BMC_IPV6"
    header, entries, invalid = bmc.parse_bmc_entries(text)
    assert invalid == [] and header == ["BMC_IP", "GROUP_NAME", "PARENT", "BMC_IPV6"]
    assert [(e["ipv4"], e["ipv6"]) for e in entries] == [
        ("192.0.2.1", ""),
        ("192.0.2.104", "fd00:10:43:1::12"),
        ("192.0.2.209", "fd00:10:43:1::13"),
        ("192.0.2.99", ""),
    ]
    selection = bmc.select_bmc_addresses(
        entries,
        evaluate_ipv6=True,
        cluster_ipv6_capable=True,
        ipv6_reachable=["fd00:10:43:1::12", "fd00:10:43:1::13"],
    )
    assert selection["bmc_ips_dict"] == {
        "MGMT_node": ["192.0.2.1", "fd00:10:43:1::12", "fd00:10:43:1::13", "192.0.2.99"]
    }


def test_orchestrator_ipv4_only_output_keeps_three_columns():
    """Without any BMC_IPV6 value the generated file keeps the three legacy columns."""
    text = _rendered_orchestrator_csv([("grp1", "192.0.2.104", ""), ("grp0", "192.0.2.209", "")])
    assert text.splitlines()[0] == "BMC_IP,GROUP_NAME,PARENT"
    _, entries, invalid = bmc.parse_bmc_entries(text)
    assert invalid == [] and [e["ipv6"] for e in entries] == ["", "", ""]


class _Done(Exception):
    """Raised by the fake module to stop main() the way exit_json and fail_json do."""


def _run_real_parse_module(monkeypatch, tmp_path, text, **params):
    """Run the real parse_bmc_group_data main() and return its exit_json result."""
    path = tmp_path / "bmc_group_data.csv"
    path.write_text(text, encoding="utf-8")
    outcome = {}

    class _Module:  # pylint: disable=too-few-public-methods
        def __init__(self, argument_spec, **_kwargs):
            defaults = {name: spec.get("default") for name, spec in argument_spec.items()}
            self.params = {**defaults, "csv_path": str(path), **params}

        def exit_json(self, **kwargs):
            """Record a successful result."""
            outcome.update(kwargs)
            raise _Done()

        def fail_json(self, **kwargs):
            """Fail the test: these files are valid."""
            raise AssertionError(kwargs["msg"])

        def warn(self, _message):
            """Ignore warnings."""

    monkeypatch.setattr(parse_module, "AnsibleModule", _Module)
    with pytest.raises(_Done):
        parse_module.main()
    return outcome


def _task(file_name, name):
    def walk(tasks):
        for task in tasks:
            if task.get("name") == name:
                return task
            found = walk(task.get("block", []))
            if found:
                return found
        return None

    return walk(yaml.safe_load((IDRAC_ROLE / "tasks" / file_name).read_text(encoding="utf-8")))


@pytest.mark.parametrize("csv_text", [
    "BMC_IP,GROUP_NAME,PARENT\n10.0.0.1,grp0,\n10.0.0.2,grp1,SVC1\n",
    "BMC_IP,GROUP_NAME,PARENT,BMC_IPV6\n10.0.0.1,grp0,,2001:db8::1\n,grp1,SVC1,2001:db8::2\n",
])
def test_real_parser_result_feeds_the_role_facts(monkeypatch, tmp_path, csv_text):
    """The role's set_fact tasks render from the real parser result, for IPv4-only and dual-stack."""
    result = _run_real_parse_module(
        monkeypatch, tmp_path, csv_text, evaluate_ipv6=True, cluster_ipv6_capable=True,
        ipv6_reachable=["2001:db8::1", "2001:db8::2"],
    )
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    for file_name, name, register in (
        ("prepare_bmc_inventory.yml", "Set BMC inventory facts", "bmc_group_data_parsed"),
        ("select_bmc_address_family.yml", "Apply the selected BMC addresses", "bmc_address_selection_result"),
    ):
        for expression in _task(file_name, name)["ansible.builtin.set_fact"].values():
            env.from_string(expression).render(**{register: result})
    assert sorted(result["parent_tags"]) == (["SVC1"] if "SVC1" in csv_text else [])

