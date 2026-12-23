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

"""Unit tests for telemetry cleaner RBAC manifest template (CodeGuardian-30).

Validates that telemetry-cleaner ServiceAccount permissions are restricted to a
namespaced Role and RoleBinding in the 'telemetry' namespace, preventing any
cluster-scoped ClusterRole or ClusterRoleBinding permissions.  Also verifies
that the legacy cluster-scoped ClusterRole/ClusterRoleBinding objects from
Omnia <= v2.3.0.0-rc3 are cleaned up during deploy-time migration and during
telemetry cleanup.
"""

from __future__ import annotations

from pathlib import Path
import jinja2
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATE_PATH = (
    REPO_ROOT
    / "src"
    / "telemetry"
    / "roles"
    / "common"
    / "templates"
    / "telemetry_cleaner_rbac.yaml.j2"
)
MIGRATE_TASK_PATH = (
    REPO_ROOT
    / "src"
    / "telemetry"
    / "roles"
    / "common"
    / "tasks"
    / "migrate_cleaner_rbac.yml"
)
CLEANUP_VARS_PATH = (
    REPO_ROOT
    / "src"
    / "telemetry"
    / "roles"
    / "cleanup"
    / "vars"
    / "main.yml"
)
CLEANUP_FINALIZE_PATH = (
    REPO_ROOT
    / "src"
    / "telemetry"
    / "roles"
    / "cleanup"
    / "tasks"
    / "finalize.yml"
)


def _render_rbac_docs() -> list[dict]:
    """Render telemetry_cleaner_rbac.yaml.j2 and return parsed YAML documents."""
    template_content = TEMPLATE_PATH.read_text(encoding="utf-8")
    template = jinja2.Template(template_content)
    rendered = template.render()
    return [doc for doc in yaml.safe_load_all(rendered) if doc]


def test_telemetry_cleaner_rbac_is_namespaced_role():
    """Verify telemetry-cleaner RBAC defines a namespaced Role and RoleBinding."""
    docs = _render_rbac_docs()
    kinds = {doc.get("kind"): doc for doc in docs}

    assert "ServiceAccount" in kinds, "ServiceAccount missing from telemetry cleaner RBAC"
    service_account = kinds["ServiceAccount"]
    assert service_account.get("metadata", {}).get("name") == "telemetry-cleaner"
    assert service_account.get("metadata", {}).get("namespace") == "telemetry"

    assert "Role" in kinds, "Role missing from telemetry cleaner RBAC"
    role = kinds["Role"]
    assert role.get("metadata", {}).get("name") == "pod-cleaner-role"
    assert role.get("metadata", {}).get("namespace") == "telemetry"

    assert "RoleBinding" in kinds, "RoleBinding missing from telemetry cleaner RBAC"
    role_binding = kinds["RoleBinding"]
    assert role_binding.get("metadata", {}).get("name") == "pod-cleaner-binding"
    assert role_binding.get("metadata", {}).get("namespace") == "telemetry"

    role_ref = role_binding.get("roleRef", {})
    assert role_ref.get("kind") == "Role"
    assert role_ref.get("name") == "pod-cleaner-role"

    subjects = role_binding.get("subjects", [])
    assert len(subjects) == 1
    assert subjects[0].get("kind") == "ServiceAccount"
    assert subjects[0].get("name") == "telemetry-cleaner"
    assert subjects[0].get("namespace") == "telemetry"


def test_telemetry_cleaner_rbac_no_cluster_roles():
    """Assert that no ClusterRole or ClusterRoleBinding is rendered (CodeGuardian-30)."""
    docs = _render_rbac_docs()
    for doc in docs:
        kind = doc.get("kind")
        assert kind not in ("ClusterRole", "ClusterRoleBinding"), (
            f"Forbidden cluster-scoped RBAC resource '{kind}' detected in "
            "telemetry_cleaner_rbac.yaml.j2; must use namespaced Role/RoleBinding."
        )


def test_telemetry_cleaner_rbac_permissions():
    """Verify Role rules restrict operations to exact pods and PVCs in telemetry."""
    docs = _render_rbac_docs()
    role = next(doc for doc in docs if doc.get("kind") == "Role")
    rules = role.get("rules", [])

    assert len(rules) == 2, f"Expected exactly 2 rules in pod-cleaner-role, found {len(rules)}"

    rule_resources = {
        tuple(sorted(r.get("resources", []))): set(r.get("verbs", []))
        for r in rules
    }

    assert set(rule_resources.keys()) == {("pods",), ("persistentvolumeclaims",)}, (
        "Rules must only cover 'pods' and 'persistentvolumeclaims'"
    )

    pods_verbs = rule_resources.get(("pods",), set())
    assert pods_verbs == {"get", "list", "create", "patch", "delete"}, (
        f"Unexpected verbs on pods: {pods_verbs}"
    )

    pvc_verbs = rule_resources.get(("persistentvolumeclaims",), set())
    assert pvc_verbs == {"get", "list"}, (
        f"Unexpected verbs on PVCs: {pvc_verbs}"
    )


# --------------------------------------------------------------------- #
#  Legacy RBAC migration: deploy-time task + cleanup vars + finalize     #
# --------------------------------------------------------------------- #

def _load_yaml_docs(path: Path) -> list:
    """Load all YAML documents from a file."""
    with open(path, "r", encoding="utf-8") as fh:
        return list(yaml.safe_load_all(fh))


def _flatten_tasks(tasks: list) -> list:
    """Recursively flatten block/rescue/always into a flat task list."""
    flat = []
    if not isinstance(tasks, list):
        return flat
    for task in tasks:
        if not isinstance(task, dict):
            continue
        flat.append(task)
        for key in ("block", "rescue", "always"):
            if key in task and isinstance(task[key], list):
                flat.extend(_flatten_tasks(task[key]))
    return flat


def test_migrate_cleaner_rbac_task_exists():
    """Verify the deploy-time migration task file exists."""
    assert MIGRATE_TASK_PATH.exists(), (
        f"Missing deploy-time migration task: {MIGRATE_TASK_PATH}"
    )


def test_migrate_task_deletes_legacy_clusterrole():
    """Verify migration task deletes the old ClusterRole pod-cleaner-role."""
    docs = _load_yaml_docs(MIGRATE_TASK_PATH)
    tasks = []
    for doc in docs:
        if isinstance(doc, list):
            tasks.extend(_flatten_tasks(doc))
        elif isinstance(doc, dict):
            tasks.extend(_flatten_tasks([doc]))
    task_names = [t.get("name", "") for t in tasks]
    assert any("clusterrole" in n.lower() and "pod-cleaner-role" in n.lower()
               for n in task_names), (
        "Migration task must delete legacy ClusterRole pod-cleaner-role; "
        f"found task names: {task_names}"
    )


def test_migrate_task_deletes_legacy_clusterrolebinding():
    """Verify migration task deletes the old ClusterRoleBinding."""
    docs = _load_yaml_docs(MIGRATE_TASK_PATH)
    tasks = []
    for doc in docs:
        if isinstance(doc, list):
            tasks.extend(_flatten_tasks(doc))
        elif isinstance(doc, dict):
            tasks.extend(_flatten_tasks([doc]))
    # Check that at least one task targets clusterrolebinding pod-cleaner-binding
    found = False
    for task in tasks:
        cmd = task.get("ansible.builtin.command", {})
        argv = cmd.get("argv", []) if isinstance(cmd, dict) else []
        if "clusterrolebinding" in argv and "pod-cleaner-binding" in argv:
            found = True
            break
    assert found, (
        "Migration task must delete legacy ClusterRoleBinding pod-cleaner-binding"
    )


def test_cleanup_vars_contain_legacy_cleaner_resources():
    """Verify cleanup vars define legacy_cleaner_cluster_resources."""
    docs = _load_yaml_docs(CLEANUP_VARS_PATH)
    all_vars = {}
    for doc in docs:
        if isinstance(doc, dict):
            all_vars.update(doc)
    legacy = all_vars.get("legacy_cleaner_cluster_resources", [])
    names = {entry.get("name") for entry in legacy}
    types = {entry.get("type") for entry in legacy}
    assert "pod-cleaner-role" in names, (
        "legacy_cleaner_cluster_resources must include pod-cleaner-role"
    )
    assert "pod-cleaner-binding" in names, (
        "legacy_cleaner_cluster_resources must include pod-cleaner-binding"
    )
    assert "clusterrole" in types, (
        "legacy_cleaner_cluster_resources must include type clusterrole"
    )
    assert "clusterrolebinding" in types, (
        "legacy_cleaner_cluster_resources must include type clusterrolebinding"
    )


CLEANUP_EXECUTE_PATH = (
    REPO_ROOT
    / "src"
    / "telemetry"
    / "roles"
    / "cleanup"
    / "tasks"
    / "execute.yml"
)


def test_cleanup_execute_removes_legacy_cleaner_rbac():
    """Verify execute.yml has a task that removes legacy cleaner RBAC objects.

    The task must run on kube_vip_group (the execute play's host), not on
    localhost where kubectl and kubeconfig are unavailable.
    """
    docs = _load_yaml_docs(CLEANUP_EXECUTE_PATH)
    tasks = []
    for doc in docs:
        if isinstance(doc, list):
            tasks.extend(_flatten_tasks(doc))
        elif isinstance(doc, dict):
            tasks.extend(_flatten_tasks(doc.get("tasks", [])))
            tasks.extend(_flatten_tasks([doc]))
    found = False
    for task in tasks:
        name = task.get("name", "").lower()
        if "legacy" in name and "cleaner" in name and "rbac" in name:
            loop_val = str(task.get("loop", ""))
            if "legacy_cleaner_cluster_resources" in loop_val:
                found = True
                # Must NOT delegate to localhost or use delegate_to at all
                # (execute.yml already runs on kube_vip_group)
                assert "delegate_to" not in task, (
                    "Legacy RBAC cleanup in execute.yml must not use delegate_to; "
                    "the execute play already runs on kube_vip_group"
                )
                break
    assert found, (
        "execute.yml must have a task that removes legacy cleaner RBAC "
        "objects using legacy_cleaner_cluster_resources"
    )


# --------------------------------------------------------------------- #
#  Deploy flow includes migration task (review finding #1)              #
# --------------------------------------------------------------------- #

DEPLOY_PLAYBOOK_PATH = (
    REPO_ROOT
    / "src"
    / "telemetry"
    / "playbooks"
    / "deploy"
    / "deploy.yml"
)


def test_deploy_flow_includes_migrate_cleaner_rbac():
    """Verify deploy.yml includes the migrate_cleaner_rbac task on kube_vip_group."""
    docs = _load_yaml_docs(DEPLOY_PLAYBOOK_PATH)
    # deploy.yml is a single YAML document containing a list of plays
    plays = []
    for doc in docs:
        if isinstance(doc, list):
            plays.extend(doc)
        elif isinstance(doc, dict):
            plays.append(doc)
    found_migration_play = False
    for play in plays:
        if not isinstance(play, dict):
            continue
        hosts = play.get("hosts", "")
        tasks = play.get("tasks", [])
        for task in _flatten_tasks(tasks):
            include_role = task.get("ansible.builtin.include_role", {})
            if isinstance(include_role, dict):
                if include_role.get("tasks_from") == "migrate_cleaner_rbac":
                    assert hosts == "kube_vip_group", (
                        f"Migration task must run on kube_vip_group, not '{hosts}'"
                    )
                    found_migration_play = True
                    break
    assert found_migration_play, (
        "deploy.yml must include common/tasks/migrate_cleaner_rbac on kube_vip_group"
    )


# --------------------------------------------------------------------- #
#  Cleanup finalize delegates to kube_vip_group (review finding #2)     #
# --------------------------------------------------------------------- #

def test_execute_legacy_cleanup_surfaces_real_errors():
    """Verify execute.yml legacy cleanup does not blindly swallow errors."""
    docs = _load_yaml_docs(CLEANUP_EXECUTE_PATH)
    tasks = []
    for doc in docs:
        if isinstance(doc, list):
            tasks.extend(_flatten_tasks(doc))
        elif isinstance(doc, dict):
            tasks.extend(_flatten_tasks(doc.get("tasks", [])))
            tasks.extend(_flatten_tasks([doc]))
    for task in tasks:
        name = task.get("name", "").lower()
        if "legacy" in name and "cleaner" in name and "rbac" in name:
            failed_when = str(task.get("failed_when", ""))
            assert failed_when != "false" and failed_when != "False", (
                "Legacy cleaner RBAC cleanup must not use 'failed_when: false'; "
                "real errors (auth, network) must surface"
            )
            assert "rc" in failed_when, (
                "failed_when must check rc to surface non-zero exit codes"
            )
            return
    raise AssertionError(
        "execute.yml must have a legacy cleaner RBAC task with proper error handling"
    )


def test_execute_legacy_cleanup_uses_argv_not_shell():
    """Verify execute.yml uses argv form for kubectl delete, not shell string."""
    docs = _load_yaml_docs(CLEANUP_EXECUTE_PATH)
    tasks = []
    for doc in docs:
        if isinstance(doc, list):
            tasks.extend(_flatten_tasks(doc))
        elif isinstance(doc, dict):
            tasks.extend(_flatten_tasks(doc.get("tasks", [])))
            tasks.extend(_flatten_tasks([doc]))
    for task in tasks:
        name = task.get("name", "").lower()
        if "legacy" in name and "cleaner" in name and "rbac" in name:
            cmd = task.get("ansible.builtin.command", {})
            assert isinstance(cmd, dict) and "argv" in cmd, (
                "Legacy cleaner RBAC cleanup must use argv form, not shell string"
            )
            argv = cmd["argv"]
            assert argv[0] == "kubectl", f"First argv element must be 'kubectl', got '{argv[0]}'"
            assert "--ignore-not-found=true" in argv, (
                "argv must include --ignore-not-found=true"
            )
            return
    raise AssertionError(
        "execute.yml must have a legacy cleaner RBAC task with argv-form command"
    )


def test_finalize_has_no_kubectl_on_localhost():
    """Verify finalize.yml does not run kubectl (it runs on localhost)."""
    docs = _load_yaml_docs(CLEANUP_FINALIZE_PATH)
    tasks = []
    for doc in docs:
        if isinstance(doc, list):
            tasks.extend(_flatten_tasks(doc))
        elif isinstance(doc, dict):
            tasks.extend(_flatten_tasks(doc.get("tasks", [])))
            tasks.extend(_flatten_tasks([doc]))
    for task in tasks:
        cmd = task.get("ansible.builtin.command", "")
        if isinstance(cmd, dict):
            argv = cmd.get("argv", [])
            has_kubectl = any("kubectl" in str(a) for a in argv)
        else:
            has_kubectl = "kubectl" in str(cmd)
        if has_kubectl:
            # kubectl on localhost is only OK if delegated to kube_vip_group
            assert "delegate_to" in task and "kube_vip_group" in str(task["delegate_to"]), (
                f"Task '{task.get('name', '')}' runs kubectl on localhost (finalize) "
                "without delegating to kube_vip_group"
            )
