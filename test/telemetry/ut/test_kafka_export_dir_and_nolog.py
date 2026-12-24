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

"""Unit tests for Kafka key export directory mode and no_log on credential tasks.

CG-9:  Kafka client key export directory must use mode 0700 (not 0755).
CG-26/27/28: Every Ansible task that passes BMC or MySQL credentials
             must have no_log: true to prevent credential leakage in logs.
"""

from pathlib import Path

import yaml
import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
TELEMETRY_ROLES = REPO_ROOT / "src" / "telemetry" / "roles"


def _load_yaml_tasks(task_file: Path) -> list:
    """Load an Ansible task file and return the list of task dicts."""
    with open(task_file, "r", encoding="utf-8") as fh:
        docs = list(yaml.safe_load_all(fh))
    tasks = []
    for doc in docs:
        if isinstance(doc, list):
            tasks.extend(doc)
    return tasks


def _flatten_tasks(tasks: list) -> list:
    """Recursively flatten block/rescue/always into a flat task list."""
    flat = []
    for task in tasks:
        if not isinstance(task, dict):
            continue
        flat.append(task)
        for key in ("block", "rescue", "always"):
            if key in task and isinstance(task[key], list):
                flat.extend(_flatten_tasks(task[key]))
    return flat


CREDENTIAL_KEYS = {
    "bmc_username", "bmc_password",
    "mysqldb_user", "mysqldb_password",
    "mysql_user", "mysql_password",
    "username", "password",
}


_TASK_META_KEYS = {
    "name", "register", "when", "delegate_to", "no_log",
    "ignore_errors", "block", "rescue", "always",
    "loop", "loop_control", "changed_when", "failed_when",
    "run_once", "connection", "retries", "delay", "until",
    "tags", "vars", "environment", "notify", "listen",
}

_CRED_SUBSTRINGS = [
    "bmc_password", "bmc_username",
    "mysqldb_password", "mysqldb_user",
    "mysql_password", "mysql_user",
]


def _val_contains_credential(val) -> bool:
    """Recursively check if a value references credential variables."""
    if isinstance(val, str):
        return any(cred in val for cred in _CRED_SUBSTRINGS)
    if isinstance(val, dict):
        for param_key, param_val in val.items():
            if param_key in CREDENTIAL_KEYS:
                return True
            if _val_contains_credential(param_val):
                return True
    if isinstance(val, list):
        return any(_val_contains_credential(item) for item in val)
    return False


def _task_passes_credentials(task: dict) -> bool:
    """Return True if any module argument contains a credential key reference.

    Scans both custom modules and ansible.builtin.* modules (shell,
    command, uri, etc.) for credential variable references.
    """
    for key, val in task.items():
        if key in _TASK_META_KEYS:
            continue
        if _val_contains_credential(val):
            return True
    return False


class TestKafkaExportDirectoryMode:
    """CG-9: Kafka client key export directory must be 0700."""

    KAFKA_TASKS = TELEMETRY_ROLES / "external_kafka_connect" / "tasks" / "main.yml"

    def test_export_directory_mode_is_0700(self):
        """Verify that the Kafka export directory mode is 0700 (CG-9)."""
        tasks = _flatten_tasks(_load_yaml_tasks(self.KAFKA_TASKS))
        dir_tasks = [
            t for t in tasks
            if t.get("name") == "Ensure output directory exists"
        ]
        assert len(dir_tasks) == 1, "Expected exactly one output directory task"
        file_args = dir_tasks[0].get("ansible.builtin.file", {})
        assert file_args.get("mode") == "0700", (
            f"Kafka export directory mode must be 0700, got {file_args.get('mode')}"
        )

    def test_tls_cert_files_mode_is_0600(self):
        """Verify that TLS certificate files use mode 0600."""
        tasks = _flatten_tasks(_load_yaml_tasks(self.KAFKA_TASKS))
        cert_tasks = [
            t for t in tasks
            if t.get("name") == "Write TLS certificate files"
        ]
        assert len(cert_tasks) == 1
        copy_args = cert_tasks[0].get("ansible.builtin.copy", {})
        assert copy_args.get("mode") == "0600"

    def test_connection_details_file_mode_is_0600(self):
        """Verify that Kafka connection details file uses mode 0600."""
        tasks = _flatten_tasks(_load_yaml_tasks(self.KAFKA_TASKS))
        detail_tasks = [
            t for t in tasks
            if t.get("name") == "Write connection details to file"
        ]
        assert len(detail_tasks) == 1
        copy_args = detail_tasks[0].get("ansible.builtin.copy", {})
        assert copy_args.get("mode") == "0600", (
            f"Connection details file must be 0600, got {copy_args.get('mode')}"
        )


class TestCredentialTasksHaveNoLog:
    """CG-26/27/28: Tasks passing BMC/MySQL credentials must set no_log: true."""

    IDRAC_TASKS = TELEMETRY_ROLES / "deploy_idrac_telemetry" / "tasks"
    TASK_FILES = [
        IDRAC_TASKS / "validate_bmcips_reachability.yml",
        IDRAC_TASKS / "retry_unreachable_bmcs.yml",
        IDRAC_TASKS / "initiate_telemetry_service_cluster.yml",
        IDRAC_TASKS / "remove_deleted_nodes.yml",
    ]

    @pytest.mark.parametrize("task_file", TASK_FILES, ids=lambda p: p.name)
    def test_credential_tasks_have_no_log(self, task_file):
        """Verify that all credential-bearing tasks have no_log: true."""
        tasks = _flatten_tasks(_load_yaml_tasks(task_file))
        violations = []
        for task in tasks:
            if _task_passes_credentials(task) and not task.get("no_log"):
                violations.append(task.get("name", "<unnamed>"))
        assert not violations, (
            f"Tasks in {task_file.name} pass credentials without no_log: true: "
            + ", ".join(violations)
        )


class TestNoLogFailureReasons:
    """no_log combined with ignore_errors must not hide why a task failed.

    Ansible censors the result of a no_log task, so a task that also sets
    ignore_errors leaves the operator with no reason at all. The credential
    modules declare their username/password with no_log in argument_spec, so
    Ansible has already masked secrets in msg and it is safe to report.
    """

    CLUSTER_TASKS = (
        TELEMETRY_ROLES / "deploy_idrac_telemetry" / "tasks"
        / "initiate_telemetry_service_cluster.yml"
    )

    @staticmethod
    def _when_text(task: dict) -> str:
        """Flatten a task's when clause into a single searchable string."""
        when = task.get("when")
        if isinstance(when, str):
            return when
        if isinstance(when, list):
            return " ".join(str(cond) for cond in when)
        return ""

    @classmethod
    def _reporters_for(cls, tasks: list, register: str) -> list:
        """Return tasks that report <register>.msg guarded on <register>.failed."""
        reporters = []
        for task in tasks:
            if f"{register}.failed" not in cls._when_text(task):
                continue
            if f"{register}.msg" in yaml.safe_dump(task):
                reporters.append(task)
        return reporters

    @pytest.mark.parametrize(
        "register",
        ["bmc_result", "filter_idrac_output", "enable_telemetry_output"],
    )
    def test_failure_reason_is_surfaced(self, register):
        """Each suppressed task has a reporter that prints its failure reason."""
        tasks = _flatten_tasks(_load_yaml_tasks(self.CLUSTER_TASKS))
        reporters = self._reporters_for(tasks, register)
        assert reporters, (
            f"Nothing reports {register}.msg when {register} fails, so no_log "
            "hides the reason entirely"
        )
        for reporter in reporters:
            assert not reporter.get("no_log"), (
                f"The reporter for {register} sets no_log, re-hiding the reason"
            )

    def test_every_suppressed_task_reports_its_reason(self):
        """Any no_log + ignore_errors task in this file must have a reporter."""
        tasks = _flatten_tasks(_load_yaml_tasks(self.CLUSTER_TASKS))
        missing = []
        for task in tasks:
            if not (task.get("no_log") and task.get("ignore_errors")):
                continue
            register = task.get("register")
            if register and not self._reporters_for(tasks, register):
                missing.append(task.get("name", "<unnamed>"))
        assert not missing, (
            "no_log + ignore_errors tasks with no failure reporter: "
            + ", ".join(missing)
        )

    def test_bmc_validation_failure_stops_the_play(self):
        """bmc_result has no usable fallback, so its reporter must fail the play."""
        tasks = _flatten_tasks(_load_yaml_tasks(self.CLUSTER_TASKS))
        reporters = self._reporters_for(tasks, "bmc_result")
        assert any("ansible.builtin.fail" in r for r in reporters), (
            "Later tasks read bmc_result.verified_bmc, which is absent after a "
            "failure, so the reporter must stop the play with the real reason"
        )
