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

# pylint: disable=line-too-long,too-few-public-methods
"""Unit tests for CodeGuardian telemetry security hardening (CG-28, 402, 484, 485, 488, 791)."""

from pathlib import Path
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
TELEMETRY_ROLES = REPO_ROOT / "src" / "telemetry" / "roles"


def _load_tasks(path: Path) -> list[dict]:
    with open(path, "r", encoding="utf-8") as f:
        docs = list(yaml.safe_load_all(f))
    tasks = []
    for doc in docs:
        if isinstance(doc, list):
            tasks.extend(doc)
        elif isinstance(doc, dict):
            tasks.append(doc)
    return tasks


def _flatten_tasks(tasks: list) -> list:
    flat = []
    for task in tasks:
        if not isinstance(task, dict):
            continue
        flat.append(task)
        for key in ("block", "rescue", "always"):
            if key in task and isinstance(task[key], list):
                flat.extend(_flatten_tasks(task[key]))
    return flat


class TestLdmsSecurityHardening:
    """CG-28, CG-484, CG-485: LDMS credential files & no_log protection."""

    DEPLOY_LDMS_K8S = TELEMETRY_ROLES / "deploy_ldms" / "tasks" / "deploy_ldms_aggregator_k8s.yml"
    PREPARE_SAMPLER = TELEMETRY_ROLES / "deploy_ldms" / "tasks" / "prepare_ldms_sampler_config.yml"

    def test_ldmsauth_template_tasks_have_no_log(self):
        """CG-485: Both ldmsauth.conf template tasks must set no_log: true."""
        for path in (self.DEPLOY_LDMS_K8S, self.PREPARE_SAMPLER):
            tasks = _flatten_tasks(_load_tasks(path))
            auth_tasks = [
                t for t in tasks
                if "ldmsauth" in str(t.get("ansible.builtin.template", {}).get("src", ""))
            ]
            assert len(auth_tasks) >= 1, f"No ldmsauth template task found in {path.name}"
            for t in auth_tasks:
                assert t.get("no_log") is True, f"Task '{t.get('name')}' in {path.name} missing no_log: true"

    def test_shared_credentials_cleanup_task_exists(self):
        """CG-28, CG-484: deploy_ldms_aggregator_k8s.yml must clean up munge.key and ldmsauth.conf."""
        tasks = _flatten_tasks(_load_tasks(self.DEPLOY_LDMS_K8S))
        cleanup_task = next(
            (t for t in tasks if "Remove sensitive credential files" in t.get("name", "")),
            None
        )
        assert cleanup_task is not None, "Cleanup task for sensitive files missing in deploy_ldms_aggregator_k8s.yml"
        assert cleanup_task.get("ansible.builtin.file", {}).get("state") == "absent"
        loop_items = cleanup_task.get("loop", [])
        assert any("munge.key" in item for item in loop_items), "Cleanup task must remove munge.key"
        assert any("ldmsauth.conf" in item for item in loop_items), "Cleanup task must remove ldmsauth.conf"


class TestVictoriaMetricsSecretAndRbacApply:
    """CG-488: VictoriaMetrics TLS secret and RBAC tasks must not swallow errors with failed_when: false."""

    DEPLOY_METRICS = TELEMETRY_ROLES / "deploy_victoria" / "metrics" / "tasks" / "deploy.yml"

    def test_tls_secret_and_rbac_do_not_have_failed_when_false(self):
        """CG-488: Apply VictoriaMetrics TLS secret and RBAC must fail if apply fails."""
        tasks = _flatten_tasks(_load_tasks(self.DEPLOY_METRICS))
        tls_tasks = [t for t in tasks if t.get("name") == "Apply VictoriaMetrics TLS secret" and "ansible.builtin.command" in t]
        assert len(tls_tasks) == 1, "Expected Apply VictoriaMetrics TLS secret command task"
        assert tls_tasks[0].get("failed_when") is not False, "Apply TLS secret must not have failed_when: false"

        rbac_tasks = [t for t in tasks if t.get("name") == "Apply VictoriaMetrics RBAC"]
        assert len(rbac_tasks) == 1, "Expected Apply VictoriaMetrics RBAC task"
        assert rbac_tasks[0].get("failed_when") is not False, "Apply VictoriaMetrics RBAC must not have failed_when: false"


class TestVectorLdmsScaleDown:
    """CG-791: Vector-LDMS scale-down must fail on real errors and only tolerate NotFound."""

    RECONCILE_BRIDGE = TELEMETRY_ROLES / "deploy_ldms" / "tasks" / "reconcile_vector_ldms_bridge.yml"

    def test_scale_down_failed_when_condition(self):
        """CG-791: Scale down task must check rc != 0 and 'NotFound' not in stderr."""
        tasks = _flatten_tasks(_load_tasks(self.RECONCILE_BRIDGE))
        scale_tasks = [t for t in tasks if "Scale down Vector-LDMS" in t.get("name", "")]
        assert len(scale_tasks) == 1, "Expected Scale down Vector-LDMS bridge task"
        failed_when = str(scale_tasks[0].get("failed_when", ""))
        assert "NotFound" in failed_when and "rc != 0" in failed_when


class TestVictoriaLogsScheme:
    """CG-402: VictoriaLogs connection details and console output must use dynamic scheme."""

    CONNECT_MAIN = TELEMETRY_ROLES / "external_victoria_connect" / "tasks" / "main.yml"

    def test_vl_scheme_variable_defined(self):
        """CG-402: _vl_scheme must be defined based on TLS availability."""
        tasks = _flatten_tasks(_load_tasks(self.CONNECT_MAIN))
        protocol_task = next((t for t in tasks if t.get("name") == "Set protocol based on TLS"), None)
        assert protocol_task is not None
        facts = protocol_task.get("ansible.builtin.set_fact", {})
        assert "_vl_scheme" in facts, "_vl_scheme fact must be defined"

    def test_vl_endpoints_use_scheme_variable(self):
        """CG-402: vlinsert and vlselect endpoints must use _vl_scheme instead of hardcoded http://."""
        tasks = _flatten_tasks(_load_tasks(self.CONNECT_MAIN))
        vl_details_task = next((t for t in tasks if t.get("name") == "Build VictoriaLogs connection details"), None)
        assert vl_details_task is not None
        endpoints = vl_details_task.get("ansible.builtin.set_fact", {}).get("_vl_details", {}).get("endpoints", {})
        write_ep = endpoints.get("vlinsert", {}).get("write_endpoint", "")
        query_ep = endpoints.get("vlselect", {}).get("query_endpoint", "")
        ui_url = endpoints.get("vlselect", {}).get("ui_url", "")

        assert "{{ _vl_scheme }}://" in write_ep, f"write_endpoint must use _vl_scheme, got: {write_ep}"
        assert "{{ _vl_scheme }}://" in query_ep, f"query_endpoint must use _vl_scheme, got: {query_ep}"
        assert "{{ _vl_scheme }}://" in ui_url, f"ui_url must use _vl_scheme, got: {ui_url}"
