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

"""BSM_UT_005_006: ownership-aware compensation and cleanup (ER-BSM-005 FR-2, FR-5, AC-007/008).

HLD BSM-005-C6, IF-8, D7, D9, section 5.4. Journal rules run on the real module;
cleanup runs the real role task file against a local fake GitLab API.
"""

import importlib.util
import re

import jinja2
import pytest

from ..cleanup import test_cleanup_external_journal as harness
from .conftest import ROLES, load_tasks, task_names

pytestmark = pytest.mark.unit


def _env():
    return jinja2.Environment(undefined=jinja2.StrictUndefined)


def _journal_module():
    path = ROLES / "external_gitlab" / "library" / "journal.py"
    spec = importlib.util.spec_from_file_location("bsm005_journal", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_journal_keeps_oim_identities_and_fingerprint_only():
    """GIVEN OIM entries THEN ids, names and the policy fingerprint are stored, secrets refused
    (IF-8)."""
    journal = _journal_module()
    entry = journal.sanitize_resource(
        {
            "type": "oim_runner",
            "id": 5,
            "action": "created",
            "state": "applied",
            "fingerprint": "abc",
        }
    )
    assert entry == {
        "type": "oim_runner",
        "id": "5",
        "action": "created",
        "state": "applied",
        "fingerprint": "abc",
    }
    for secret in ({"token": "glrt-x"}, {"token_value": "x"}, {"password": "x"}):
        with pytest.raises(ValueError):
            journal.sanitize_resource({"type": "oim_runner", "id": "5", **secret})


def test_reconciled_record_keeps_created_attribution_of_an_earlier_run():
    """GIVEN a Runner created in run 1 and reconciled in run 2 THEN run 2 never compensates it."""
    journal = _journal_module()
    document = journal.empty_journal()
    journal.record_one(
        document,
        journal.sanitize_resource({"type": "oim_runner", "id": "5", "action": "created"}),
        "run-1",
    )
    journal.record_one(
        document,
        journal.sanitize_resource(
            {"type": "oim_runner", "id": "5", "action": "reconciled", "fingerprint": "new"}
        ),
        "run-2",
    )
    assert document["resources"] == [
        {
            "type": "oim_runner",
            "id": "5",
            "action": "created",
            "fingerprint": "new",
            "run_id": "run-1",
        }
    ]


def test_compensation_removes_local_runtime_before_the_runner_record():
    """GIVEN a failed run THEN restore, local runtime removal, then API compensation (HLD 5.4)."""
    tasks = load_tasks("external_gitlab", "compensate_on_failure.yml")
    names = task_names(tasks)
    restore = names.index("Restore the previous attributes of the reconciled OIM Runner")
    local = names.index("Remove the OIM runtime created in this run")
    remote = names.index("Roll back created resources in reverse order")
    assert restore < local < remote
    loop = next(
        t for t in tasks if t.get("name") == "Roll back created resources in reverse order"
    )["loop"]
    assert "oim_runtime" in loop and "rejectattr('type', 'in'" in loop
    restore_task = next(t for t in tasks if t.get("name", "").startswith("Restore the previous"))
    assert "not (_ogr_runner_created | default(false) | bool)" in restore_task["when"]
    paths = load_tasks("external_gitlab", "compensate_resource.yml")[0]["vars"]["_egl_comp_paths"]
    assert paths["oim_runner"] == "/runners/{{ _egl_item.id | default('') }}"


def test_rollback_removes_a_created_project_permanently_and_verifies_it():
    """GIVEN a failed run THEN a project created in it is removed permanently, so no redirect is
    left on its path, and the rollback reports success only once GitLab no longer finds it."""
    tasks = load_tasks("external_gitlab", "compensate_resource.yml")
    block = next(t for t in tasks if t.get("name") == "Permanently remove a project created in this run")
    assert "_egl_item.type == 'project'" in block["when"]
    steps = {t["name"]: t for t in block["block"]}
    delete = steps["Permanently delete the scheduled project"]
    assert "permanently_remove=true" in delete["ansible.builtin.uri"]["url"]
    assert delete["ansible.builtin.uri"]["method"] == "DELETE"
    wait = steps["Wait for the project to be permanently removed"]
    assert wait["until"] == "(_egl_comp_absent.status | default(0)) == 404"
    names = task_names(tasks)
    assert names.index("Permanently remove a project created in this run") < names.index(
        "Decide whether the compensation completed"
    ) < names.index("Drop the compensated resource from the journal")
    journal = next(t for t in tasks if t.get("name") == "Drop the compensated resource from the journal")
    assert journal["when"] == "_egl_comp_done | bool"


URL = "https://gitlab.example.test"


def _comp_done(item_type, delete_status, absent_status=None, path=None):
    tasks = load_tasks("external_gitlab", "compensate_resource.yml")
    decide = next(t for t in tasks if t.get("name") == "Decide whether the compensation completed")
    expression = decide["ansible.builtin.set_fact"]["_egl_comp_done"].strip()
    context = {
        "_egl_url": URL,
        "_egl_item": {"type": item_type, "id": 7},
        "_egl_comp_result": {"status": delete_status},
    }
    if absent_status is not None:
        context["_egl_comp_absent"] = {"status": absent_status}
    if path is not None:
        context["_egl_comp_path"] = path
    return _env().from_string(expression).render(context) == "True"


def test_project_rollback_is_complete_only_when_the_project_is_gone():
    """GIVEN project and non-project compensations THEN a project completes only when it is
    absent by numeric identity and its configured path is free (ER-BSM-005 FR-2)."""
    free = {"status": 404}
    assert _comp_done("project", 202, absent_status=404, path=free) is True
    assert _comp_done("project", 202, absent_status=200, path=free) is False
    assert _comp_done("project", 404, path=free) is True
    assert _comp_done("project", 0, path=free) is False
    assert _comp_done("trigger", 204) is True
    assert _comp_done("trigger", 500) is False


@pytest.mark.parametrize(
    "path, complete",
    [
        ({"status": 404}, True),
        ({"status": 301, "location": f"{URL}/api/v4/projects/7"}, True),
        ({"status": 200}, False),
        ({"status": 301, "location": f"{URL}/api/v4/projects/8"}, False),
        ({"status": 301, "location": f"{URL}/api/v4/projects/70"}, False),
        ({"status": 301, "location": "https://evil.example.test/api/v4/projects/7"}, False),
        ({"status": 301, "location": f"{URL}/api/v4/projects/7/../x"}, False),
        ({"status": 301}, False),
        ({"status": 0}, False),
        ({"skipped": True}, False),
    ],
)
def test_a_project_is_not_compensated_while_its_configured_path_is_taken(path, complete):
    """GIVEN the project id is gone THEN only a free path (404, or a redirect to the absent
    project itself) completes it; a project, a foreign redirect or no lookup does not."""
    assert _comp_done("project", 202, absent_status=404, path=path) is complete
    assert _comp_done("project", 404, path=path) is complete


def test_the_path_lookup_never_follows_a_redirect_and_runs_before_the_decision():
    """GIVEN the compensation tasks THEN the configured path is read without following
    redirects, after the id wait and before the journal entry is dropped."""
    tasks = load_tasks("external_gitlab", "compensate_resource.yml")
    lookup = next(t for t in tasks if t.get("name") == "Look up the configured path of a compensated project")
    uri = lookup["ansible.builtin.uri"]
    assert uri["follow_redirects"] == "none" and uri["validate_certs"] is True
    assert uri["status_code"] == [200, 301, 404] and uri["method"] == "GET"
    assert "_egl_project_path | urlencode | replace('/', '%2F')" in uri["url"]
    assert lookup["no_log"] is True and lookup["failed_when"] is False
    names = task_names(tasks)
    assert names.index("Permanently remove a project created in this run") < names.index(
        "Look up the configured path of a compensated project"
    ) < names.index("Decide whether the compensation completed")


def test_lookup_treats_a_redirect_to_a_project_pending_deletion_as_a_free_path():
    """GIVEN a redirect left by an earlier failed run THEN the path is free, and any other
    redirect fails closed instead of being followed."""
    tasks = load_tasks("external_gitlab", "create_or_adopt_project.yml")
    lookup = tasks[0]["ansible.builtin.uri"]
    assert lookup["follow_redirects"] == "none" and 301 in lookup["status_code"]
    block = next(t for t in tasks if t.get("name") == "Resolve a redirect left on the project path")
    assert block["when"] == "_egl_project_lookup.status == 301"
    steps = {t["name"]: t for t in block["block"]}
    read_id = steps["Read the project ID from the redirect"]["ansible.builtin.set_fact"]
    expression = read_id["_egl_redirect_project_id"].strip()
    env = _env()
    env.filters["regex_escape"] = re.escape
    env.filters["regex_search"] = lambda value, pattern, group: (
        list(match.groups()) if (match := re.search(pattern, value)) else None
    )
    ctx = {"_egl_url": "https://gitlab.example.test"}
    ctx["_egl_project_lookup"] = {"location": "https://gitlab.example.test/api/v4/projects/7"}
    assert env.from_string(expression).render(ctx).strip() == "7"
    for foreign in (
        "https://evil.example.test/api/v4/projects/7",
        "https://gitlab.example.test/api/v4/projects/7/../x",
        "",
    ):
        ctx["_egl_project_lookup"] = {"location": foreign}
        assert env.from_string(expression).render(ctx).strip() == ""
    guard = steps["Fail closed when the redirect leads to a project that is not pending deletion"]
    assert "_egl_redirect_project.status == 200" in guard["when"]
    assert steps["Treat the path as free"]["ansible.builtin.set_fact"]["_egl_project_lookup"] == {
        "status": 404
    }
    assert task_names(tasks).index("Resolve a redirect left on the project path") < task_names(
        tasks
    ).index("Fail closed when a same-named project is not owned by Omnia")


def test_cleanup_runs_oim_removal_before_any_other_gitlab_resource():
    """GIVEN cleanup THEN the OIM Runner goes first and gates journal removal (FR-5)."""
    text = (ROLES / "cleanup_gitlab" / "tasks" / "cleanup_external.yml").read_text(encoding="utf-8")
    assert text.index("cleanup_external_oim_runner.yml") < text.index(
        "cleanup_build_stream_oauth.yml"
    )
    assert text.index("cleanup_external_oim_runner.yml") < text.index("Case A")
    assert "(_ecl_oim_failures | default(0) | int == 0)" in text
    oim = load_tasks("cleanup_gitlab", "cleanup_external_oim_runner.yml")
    delete = next(t for t in oim if t.get("name", "").startswith("Remove the owned Runner record"))
    assert (
        "_ogr_local_removed | bool" in delete["when"]
        and delete["loop"] == "{{ _ecl_oim_runner_ids }}"
    )


def test_mode_switch_is_refused_before_project_mutation():
    """GIVEN an owned OIM Runner and gitlab_runner_mode external THEN fail before
    mutation (AC-008)."""
    names = task_names(load_tasks("external_gitlab", "main.yml"))
    assert names.index(
        "Refuse a Runner mode switch while an owned OIM Runner exists"
    ) < names.index("Create or adopt the GitLab project")
    check = load_tasks("external_gitlab", "check_runner_mode_switch.yml")
    assert check[-1]["when"] == ["_egl_runner_mode == 'external'", "_egl_owned_oim | length > 0"]


def _oim_journal(*extra):
    return harness.valid_journal(
        harness.project("adopted"),
        {"type": "runner", "action": "user_provided", "state": "verified"},
        {"type": "oim_runner", "id": "55", "action": "created", "run_id": "r1"},
        *extra
    )


@pytest.mark.skipif(harness.ANSIBLE is None, reason="ansible-playbook is not installed")
def test_cleanup_deletes_only_the_journal_owned_runner(tmp_path):
    """GIVEN an owned OIM Runner record and a customer Runner THEN only the owned
    record is deleted."""
    with harness.FakeGitLab() as gitlab:
        result, out, journal_path = harness.run_cleanup(tmp_path, gitlab, _oim_journal())
        assert result.returncode == 0, out
        runner_deletes = [p for m, p in gitlab.requests if m == "DELETE" and "/runners/" in p]
        assert runner_deletes == ["/api/v4/runners/55"]
        assert not journal_path.exists()
        assert "glpat-test-token" not in out


@pytest.mark.skipif(harness.ANSIBLE is None, reason="ansible-playbook is not installed")
def test_unreliable_journal_never_deletes_a_runner(tmp_path):
    """GIVEN an unreadable journal THEN no Runner is deleted and the evidence is kept (NFR-2.3)."""
    with harness.FakeGitLab() as gitlab:
        result, out, journal_path = harness.run_cleanup(tmp_path, gitlab, raw_journal="{not json")
        assert result.returncode == 0, out
        assert not [p for m, p in gitlab.requests if m == "DELETE" and "/runners/" in p]
        assert journal_path.exists()


@pytest.mark.skipif(harness.ANSIBLE is None, reason="ansible-playbook is not installed")
def test_cleanup_rerun_after_completion_is_a_no_op(tmp_path):
    """GIVEN cleanup already completed THEN a rerun changes nothing (interrupted-cleanup safety)."""
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    with harness.FakeGitLab() as gitlab:
        harness.run_cleanup(first, gitlab, _oim_journal())
        before = len(gitlab.requests)
        result, out, _ = harness.run_cleanup(second, gitlab)
        assert result.returncode == 0, out
        assert not [p for m, p in gitlab.requests[before:] if m == "DELETE"]


def test_removal_is_local_first_and_firewall_last():
    """GIVEN owned local runtime THEN stop, units, storage, account, then the egress rule (FR-5)."""
    names = task_names(load_tasks("oim_gitlab_runner", "remove.yml"))
    order = [
        "Stop the rootless Runner service",
        "Remove the user Quadlet units of the Runner account",
        "Remove the containers, images and networks of the Runner account",
        "Disable lingering of the Runner account",
        "Stop the user manager of the Runner account",
        "Remove the Runner account, its home and its configuration",
        "Stop and disable the Runner egress rule",
        "Report whether local removal is complete",
    ]
    assert [name for name in names if name in order] == order


def test_no_role_task_needs_end_role_and_a_missing_journal_skips_the_cleanup_block():
    """GIVEN roles that declare ansible-core 2.14 THEN none uses `meta: end_role` (2.18 only)
    and an absent journal is skipped by a guard on the cleanup block."""
    offenders = [
        str(path.relative_to(ROLES))
        for path in ROLES.rglob("*.yml")
        if re.search(r"^\s*ansible\.builtin\.meta:\s*end_role\b|^\s*meta:\s*end_role\b", path.read_text(), re.M)
    ]
    assert not offenders, offenders
    tasks = load_tasks("cleanup_gitlab", "cleanup_external.yml")
    block = next(t for t in tasks if t.get("name") == "Clean up the external GitLab integration")
    assert block["when"] == "_ecl_journal_stat.stat.exists"
    assert [t["name"] for t in tasks if "block" not in t] == [
        "Check whether external GitLab ownership state exists",
        "Report that external GitLab cleanup is already complete",
    ]
