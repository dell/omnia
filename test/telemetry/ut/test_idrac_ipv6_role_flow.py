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

"""Unit tests for the deploy_idrac_telemetry role dual-stack flow.

ER-TELE-001-telemetry-dual-stack-endpoints-idrac-source:
    FR-4.1  one database record per BMC; a family switch replaces the record
            only after the new address is inserted, and the run says so
"""

import ast
from pathlib import Path

import jinja2
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
IDRAC_ROLE = REPO_ROOT / "src/telemetry/roles/deploy_idrac_telemetry"


def _tasks(file_name):
    return yaml.safe_load((IDRAC_ROLE / "tasks" / file_name).read_text(encoding="utf-8"))


def _fact(file_name, task_name, fact, **variables):
    """Render one set_fact expression of a task file with plain Jinja2."""
    task = next(t for t in _tasks(file_name) if t.get("name") == task_name)
    env = jinja2.Environment()
    env.filters["difference"] = lambda left, right: [item for item in left if item not in right]
    rendered = env.from_string(task["ansible.builtin.set_fact"][fact]).render(**variables)
    return ast.literal_eval(rendered.strip())


KEPT_TASK = "Identify previous-family addresses to keep until the new address is active"
CHANGE_TASK = "Identify BMCs whose database record moved to another address family"
SWITCH = [{"ipv4": "10.0.0.1", "ipv6": "2001:db8::1", "selected": "2001:db8::1", "family": "ipv6"}]


REMOVE_TASK = "Identify iDRAC IPs to remove (present in DB but not in bmc_group_data.csv)"


def _ips_to_remove(db_ips, bmc_ips, **variables):
    """Render the real kept-address and removal tasks of remove_deleted_nodes.yml."""
    kept = _fact(
        "remove_deleted_nodes.yml",
        KEPT_TASK,
        "family_switch_kept_ips",
        db_idrac_ip_list=db_ips,
        idrac_address_selection=SWITCH,
        **variables,
    )
    return _fact(
        "remove_deleted_nodes.yml",
        REMOVE_TASK,
        "ips_to_remove",
        db_idrac_ip_list=db_ips,
        bmc_ips=bmc_ips,
        family_switch_kept_ips=kept,
    )


def test_family_switch_replaces_the_record_after_insert():
    """IPv4 -> IPv6: once the IPv6 row is inserted the IPv4 row is removed in the same run."""
    assert _ips_to_remove(["10.0.0.1"], ["2001:db8::1"], idrac_inserted_ips=["2001:db8::1"]) == [
        "10.0.0.1"
    ]
    assert _family_changes(["10.0.0.1"], ["10.0.0.1"]) == [{"previous": "10.0.0.1", "current": "2001:db8::1", "family": "ipv6"}]


def _family_changes(db_ips, deleted):
    return _fact(
        "remove_deleted_nodes.yml",
        CHANGE_TASK,
        "idrac_family_changes",
        db_idrac_ip_list=db_ips,
        idrac_address_selection=SWITCH,
        deleted_idrac_ips=deleted,
    )


def test_rerun_after_partial_delete_still_reports_the_family_change():
    """Run 1 inserted the IPv6 row but could not delete IPv4; run 2 deletes it and says so."""
    db_ips = ["10.0.0.1", "2001:db8::1"]
    assert _ips_to_remove(db_ips, ["2001:db8::1"], idrac_inserted_ips=[]) == ["10.0.0.1"]
    assert _family_changes(db_ips, ["10.0.0.1"]) == [
        {"previous": "10.0.0.1", "current": "2001:db8::1", "family": "ipv6"}
    ]
    assert _family_changes(db_ips, []) == []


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
            "reason": "ipv6_unreachable_from_pods",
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


def _find_task(tasks, name):
    """Return the task called name, looking inside blocks."""
    for task in tasks:
        if task.get("name") == name:
            return task
        for key in ("block", "rescue", "always"):
            found = _find_task(task.get(key, []), name)
            if found:
                return found
    return None


# Keys parse_bmc_group_data returns on success (see its exit_json call).
PARSE_SUCCESS = {
    "changed": False,
    "bmc_ips_dict": {"MGMT_node": ["10.0.0.1"], "SVC1": ["2001:db8::2"]},
    "parent_tags": ["SVC1"],
    "ipv6_candidates": ["2001:db8::2"],
    "address_selection": [{"ipv4": "", "ipv6": "2001:db8::2", "selected": "2001:db8::2", "family": "ipv6"}],
    "unselected": [],
}
FACT_TASKS = (
    ("prepare_bmc_inventory.yml", "Set BMC inventory facts", "bmc_group_data_parsed"),
    ("select_bmc_address_family.yml", "Apply the selected BMC addresses", "bmc_address_selection_result"),
)


@pytest.mark.parametrize("file_name, task_name, register", FACT_TASKS)
def test_role_reads_only_keys_the_parser_returns_on_success(file_name, task_name, register):
    """Every set_fact of the parser result renders with the keys a successful run returns."""
    task = _find_task(_tasks(file_name), task_name)
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    for fact, expression in task["ansible.builtin.set_fact"].items():
        assert env.from_string(expression).render(**{register: PARSE_SUCCESS}), fact


def test_role_does_not_use_the_removed_invalid_entries_result():
    """An invalid address now fails the parse step, so the role has no skipped-entries state."""
    for path in IDRAC_ROLE.rglob("*"):
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            assert "invalid_entries" not in text and "bmc_address_invalid" not in text, path.name

