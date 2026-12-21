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
cluster-scoped ClusterRole or ClusterRoleBinding permissions.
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
