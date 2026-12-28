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

"""Unit tests for iDRAC telemetry dual-stack address handling.

ER-TELE-001-telemetry-dual-stack-endpoints-idrac-source:
    TC-UT-002  per-source address handling (validation, canonical form, brackets)
    TC-UT-003  iDRAC address selection (IPv6 first, IPv4 fallback, missing column)
    FR-4.1     one database record per BMC; a family switch replaces the record
               only after the new address is inserted, and the run says so
"""

import ast
import importlib.util
import sys
from pathlib import Path

import jinja2
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
PLUGINS = REPO_ROOT / "src/telemetry/plugins"
IDRAC_ROLE = REPO_ROOT / "src/telemetry/roles/deploy_idrac_telemetry"


def _load(name, path):
    """Import a production file by path under the name Ansible gives it."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


bmc = _load("ansible.module_utils.bmc_address", PLUGINS / "module_utils/bmc_address.py")
update_entry = _load("update_bmc_group_entry", PLUGINS / "modules/update_bmc_group_entry.py")

LEGACY_CSV = (
    "BMC_IP,GROUP_NAME,PARENT\n"
    "# comment line\n"
    "10.0.0.1,grp0,\n"
    "\n"
    "10.0.0.2,grp1,SVC1\n"
    "10.0.0.3,grp1\n"
    "BMC_IP,GROUP_NAME,PARENT\n"
    "10.0.0.4,grp2,SVC2\n"
)


def _legacy_bmc_ips_dict(text):
    """Python port of the positional Jinja parser removed from prepare_bmc_inventory.yml."""
    result = {"MGMT_node": []}
    for line in text.split("\n")[1:]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split(",")
        if len(parts) >= 3 and parts[0].strip() and parts[0].strip() != "BMC_IP":
            parent = parts[2].strip()
            result.setdefault(parent or "MGMT_node", []).append(parts[0].strip())
    return result


def _select(text, **kwargs):
    _, entries, invalid = bmc.parse_bmc_entries(text)
    return bmc.select_bmc_addresses(entries, **kwargs), invalid


@pytest.mark.parametrize(
    "value",
    [
        "fe80::1",
        "fe80::1%eth0",
        "::1",
        "ff02::1",
        "::",
        "::ffff:10.0.0.1",
        "10.0.0.1",
        "2001:db8::zz",
        "",
    ],
)
def test_ipv6_rejects_unusable_classes(value):
    """Link-local, zone ID, loopback, multicast, unspecified, IPv4-mapped and junk are rejected."""
    assert bmc.canonical_ipv6(value) is None


def test_ipv6_canonical_form_and_url_brackets():
    """IPv6 is stored lowercase compressed; URLs bracket IPv6 only."""
    assert bmc.canonical_ipv6("2001:DB8:0::5") == "2001:db8::5"
    assert bmc.canonical_ipv6("[2001:db8::5]") == "2001:db8::5"
    assert bmc.format_url_host("2001:db8::5") == "[2001:db8::5]"
    assert bmc.format_url_host("[2001:db8::5]") == "[2001:db8::5]"
    assert bmc.format_url_host("10.0.0.1") == "10.0.0.1"
    assert bmc.format_url_host("idrac-01.example.com") == "idrac-01.example.com"


def test_ipv4_only_file_matches_previous_release():
    """A legacy 3-column file selects exactly what the positional parser produced (F-6)."""
    selection, invalid = _select(LEGACY_CSV, evaluate_ipv6=True, cluster_ipv6_capable=True)
    assert selection["bmc_ips_dict"] == _legacy_bmc_ips_dict(LEGACY_CSV)
    assert not invalid and not selection["unselected"]
    assert bmc.parent_tags_from_text(LEGACY_CSV) == ["SVC1", "SVC2"]


def test_column_order_and_bmc_ipv4_alias_do_not_matter():
    """BMC_IPV4 is accepted for BMC_IP and columns are matched by name."""
    text = "PARENT,BMC_IPV6,GROUP_NAME,BMC_IPV4\nSVC1,,grp1,10.0.0.2\n,,grp0,10.0.0.1\n"
    selection, _ = _select(text)
    assert selection["bmc_ips_dict"] == {"MGMT_node": ["10.0.0.1"], "SVC1": ["10.0.0.2"]}


def test_missing_required_column_names_the_column():
    """A header without GROUP_NAME fails before any change and names the column."""
    with pytest.raises(ValueError, match="GROUP_NAME"):
        bmc.parse_bmc_entries("BMC_IP,PARENT\n10.0.0.1,\n")


def test_invalid_address_is_reported_not_stored():
    """An invalid IPv6 value is reported and the BMC falls back to its valid IPv4 address."""
    text = "BMC_IP,GROUP_NAME,PARENT,BMC_IPV6\n10.0.0.1,grp0,,fe80::1\n"
    selection, invalid = _select(
        text, evaluate_ipv6=True, cluster_ipv6_capable=True, ipv6_reachable=["fe80::1"]
    )
    assert invalid == [
        {"line": 2, "column": "BMC_IPV6", "value": "fe80::1", "reason": bmc.REASON_INVALID_ADDRESS}
    ]
    assert selection["bmc_ips_dict"] == {"MGMT_node": ["10.0.0.1"]}


DUAL_CSV = (
    "BMC_IP,GROUP_NAME,PARENT,BMC_IPV6\n"
    "10.0.0.1,grp0,,2001:db8::1\n"
    ",grp1,SVC1,2001:db8::2\n"
    "10.0.0.3,grp1,SVC1,\n"
)


@pytest.mark.parametrize(
    "kwargs, expected, reason",
    [
        (
            {
                "evaluate_ipv6": True,
                "cluster_ipv6_capable": True,
                "ipv6_reachable": ["2001:db8::1"],
            },
            "2001:db8::1",
            "",
        ),
        (
            {"evaluate_ipv6": True, "cluster_ipv6_capable": False},
            "10.0.0.1",
            bmc.REASON_CLUSTER_NOT_IPV6,
        ),
        (
            {"evaluate_ipv6": True, "cluster_ipv6_capable": True, "ipv6_reachable": []},
            "10.0.0.1",
            bmc.REASON_IPV6_UNREACHABLE,
        ),
        (
            {
                "evaluate_ipv6": True,
                "cluster_ipv6_capable": True,
                "ipv6_reachable": ["2001:db8::1"],
                "ipv6_validation_failed": ["2001:DB8::1"],
            },
            "10.0.0.1",
            bmc.REASON_IPV6_VALIDATION_FAILED,
        ),
        ({}, "10.0.0.1", bmc.REASON_IPV6_NOT_EVALUATED),
    ],
)
def test_dual_stack_bmc_uses_one_address(kwargs, expected, reason):
    """F-1 and F-4: IPv6 first, otherwise IPv4 with the reason; never both addresses."""
    selection, _ = _select(DUAL_CSV, **kwargs)
    record = selection["selection"][0]
    assert (record["selected"], record["reason"]) == (expected, reason)
    stored = [ip for ips in selection["bmc_ips_dict"].values() for ip in ips]
    assert stored.count("10.0.0.1") + stored.count("2001:db8::1") == 1


def test_ipv6_only_bmc_and_ipv4_only_bmc():
    """F-2, F-3, F-5: IPv6-only is used when reachable, else reported unselected."""
    reachable, _ = _select(
        DUAL_CSV, evaluate_ipv6=True, cluster_ipv6_capable=True, ipv6_reachable=["2001:db8::2"]
    )
    assert reachable["bmc_ips_dict"]["SVC1"] == ["2001:db8::2", "10.0.0.3"]
    blocked, _ = _select(DUAL_CSV, evaluate_ipv6=True, cluster_ipv6_capable=False)
    assert blocked["bmc_ips_dict"]["SVC1"] == ["10.0.0.3"]
    assert [(u["ipv6"], u["reason"]) for u in blocked["unselected"]] == [
        ("2001:db8::2", bmc.REASON_CLUSTER_NOT_IPV6)
    ]
    assert bmc.parent_tags_from_text(DUAL_CSV) == ["SVC1"]


class _FakeModule:  # pylint: disable=too-few-public-methods
    def __init__(self):
        self.warnings = []

    def warn(self, message):
        """Record a warning the way AnsibleModule.warn does."""
        self.warnings.append(message)


def _verify(nodes, answers, monkeypatch):
    calls = []

    def fake_check(ip, _user, _password, _module):
        calls.append(ip)
        return answers[ip]

    monkeypatch.setattr(update_entry, "is_bmc_reachable_or_auth", fake_check)
    result = {
        "invalid_creds": [],
        "unreachable_bmc": [],
        "redfish_disabled": [],
        "verified_bmc": [],
        "address_fallback": [],
    }
    update_entry.verify_bmc_entries(
        nodes, {"username": "u", "password": "p"}, _FakeModule(), result
    )
    return result, calls


def test_verify_falls_back_to_ipv4_when_ipv6_fails(monkeypatch):
    """The IPv4 address is verified only when the IPv6 address fails."""
    nodes = [
        {"bmc_ip": "2001:db8::1", "fallback_bmc_ip": "10.0.0.1"},
        {"bmc_ip": "2001:db8::2", "fallback_bmc_ip": "10.0.0.2"},
    ]
    answers = {"2001:db8::1": (False, 500), "10.0.0.1": (True, 200), "2001:db8::2": (True, 200)}
    result, calls = _verify(nodes, answers, monkeypatch)
    assert result["verified_bmc"] == ["10.0.0.1", "2001:db8::2"]
    assert result["address_fallback"] == [
        {"bmc_ip": "2001:db8::1", "fallback_bmc_ip": "10.0.0.1", "code": 500}
    ]
    assert "10.0.0.2" not in calls and not result["unreachable_bmc"]


def test_verify_reports_selected_address_when_both_fail(monkeypatch):
    """When both families fail, the selected address keeps its own failure category."""
    nodes = [{"bmc_ip": "2001:db8::1", "fallback_bmc_ip": "10.0.0.1"}, {"bmc_ip": "10.0.0.9"}]
    answers = {"2001:db8::1": (False, 401), "10.0.0.1": (False, 401), "10.0.0.9": (False, 404)}
    result, _ = _verify(nodes, answers, monkeypatch)
    assert result["invalid_creds"] == ["2001:db8::1"]
    assert result["redfish_disabled"] == ["10.0.0.9"]
    assert not result["verified_bmc"] and not result["address_fallback"]


def _tasks(file_name):
    return yaml.safe_load((IDRAC_ROLE / "tasks" / file_name).read_text(encoding="utf-8"))


def _fact(file_name, task_name, fact, **variables):
    """Render one set_fact expression of a task file with plain Jinja2."""
    task = next(t for t in _tasks(file_name) if t.get("name") == task_name)
    rendered = (
        jinja2.Environment().from_string(task["ansible.builtin.set_fact"][fact]).render(**variables)
    )
    return ast.literal_eval(rendered.strip())


KEPT_TASK = "Identify previous-family addresses to keep until the new address is active"
CHANGE_TASK = "Identify BMCs whose database record moved to another address family"
SWITCH = [{"ipv4": "10.0.0.1", "ipv6": "2001:db8::1", "selected": "2001:db8::1", "family": "ipv6"}]


def _ips_to_remove(db_ips, bmc_ips, **variables):
    kept = _fact(
        "remove_deleted_nodes.yml",
        KEPT_TASK,
        "family_switch_kept_ips",
        db_idrac_ip_list=db_ips,
        idrac_address_selection=SWITCH,
        **variables,
    )
    return [ip for ip in db_ips if ip not in bmc_ips and ip not in kept]


def test_family_switch_replaces_the_record_after_insert():
    """IPv4 -> IPv6: once the IPv6 row is inserted the IPv4 row is removed in the same run."""
    assert _ips_to_remove(["10.0.0.1"], ["2001:db8::1"], idrac_inserted_ips=["2001:db8::1"]) == [
        "10.0.0.1"
    ]
    changes = _fact(
        "remove_deleted_nodes.yml",
        CHANGE_TASK,
        "idrac_family_changes",
        db_idrac_ip_list=["10.0.0.1"],
        idrac_address_selection=SWITCH,
        deleted_idrac_ips=["10.0.0.1"],
    )
    assert changes == [{"previous": "10.0.0.1", "current": "2001:db8::1", "family": "ipv6"}]


@pytest.mark.parametrize(
    "variables",
    [
        {"idrac_inserted_ips": []},
        {"idrac_inserted_ips": [], "telemetry_idrac": ["2001:db8::1"]},
    ],
)
def test_failed_switch_keeps_the_previous_record(variables):
    """A new address that was not inserted (validation or insert failure) keeps the old row."""
    assert not _ips_to_remove(["10.0.0.1"], ["2001:db8::1"], **variables)


def test_restart_and_delete_order_in_service_cluster_sync():
    """Fallback before insert, delete after insert, and a restart after any delete."""
    names = [t.get("name") for t in _tasks("initiate_telemetry_service_cluster.yml")]
    order = [
        names.index(n)
        for n in (
            "Fall back to IPv4 for BMCs whose IPv6 address failed validation",
            "Add iDRAC details to MySQL database",
            "Record iDRAC addresses inserted into MySQL in this run",
            "Remove deleted nodes from telemetry (nodes not in bmc_group_data.csv)",
            "Trigger rolling restart of iDRAC telemetry StatefulSet",
        )
    ]
    assert order == sorted(order)
    restart = next(
        t
        for t in _tasks("initiate_telemetry_service_cluster.yml")
        if t.get("name") == "Trigger rolling restart of iDRAC telemetry StatefulSet"
    )
    assert "deleted_idrac_count" in restart["when"]


def test_report_lists_family_and_history_statement():
    """The report names the family per BMC and states that the earlier record is not kept."""
    env = jinja2.Environment(trim_blocks=True)
    env.filters["difference"] = lambda left, right: [item for item in left if item not in right]
    selection = [
        {
            "ipv4": "10.0.0.1",
            "ipv6": "2001:db8::1",
            "selected": "2001:db8::1",
            "family": "ipv6",
            "reason": "",
        },
        {
            "ipv4": "10.0.0.2",
            "ipv6": "2001:db8::2",
            "selected": "10.0.0.2",
            "family": "ipv4",
            "reason": bmc.REASON_IPV6_UNREACHABLE,
        },
    ]
    report = env.from_string(
        (IDRAC_ROLE / "templates/telemetry_report.j2").read_text(encoding="utf-8")
    ).render(
        db_idrac_ip_list=["10.0.0.1"],
        telemetry_idrac=["2001:db8::1", "10.0.0.2"],
        failed_idrac_count=0,
        invalid_idrac_count=0,
        failed_idrac=[],
        invalid_idrac_list=[],
        deleted_idrac_count=1,
        deleted_idrac_ips=["10.0.0.1"],
        idrac_address_selection=selection,
        idrac_family_changes=[{"previous": "10.0.0.1", "current": "2001:db8::1", "family": "ipv6"}],
    )
    assert "BMCs using IPv6 List:\n  - 2001:db8::1\n" in report
    assert "  - 10.0.0.2 (BMC_IPV6 2001:db8::2: ipv6_unreachable_from_pods)" in report
    assert "  - 10.0.0.1 -> 2001:db8::1 (ipv6)" in report
    assert "are not carried over" in report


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
