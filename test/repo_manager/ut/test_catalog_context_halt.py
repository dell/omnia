# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""Regression tests: a failed catalog context stops the later contexts of the role."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

from source_loader import REPO_MANAGER_ROOT


TASKS = REPO_MANAGER_ROOT / "roles" / "repo_manager_execution" / "tasks"
ANSIBLE_PLAYBOOK = shutil.which("ansible-playbook") or str(
    Path(sys.executable).with_name("ansible-playbook"))


def _context(version):
    return (f"{{context_id: rhel-{version}, os_type: rhel, os_version: '{version}', "
            "architectures: [x86_64]}")


def _run_role(versions, failing_version=None):
    """Run the real role task files with stubbed sub-roles; return (stdout, summary text)."""
    work = Path(tempfile.mkdtemp())
    try:
        tasks = work / "roles" / "repo_manager_execution" / "tasks"
        tasks.mkdir(parents=True)
        for task_file in TASKS.glob("*.yml"):
            shutil.copy(task_file, tasks)
        for role, files in {
            "validation": {"main.yml": "- ansible.builtin.debug: {msg: validation stub}\n"},
            "parse_and_download": {
                "main.yml": textwrap.dedent("""\
                    - ansible.builtin.debug:
                        msg: "STUB downloading {{ cluster_os_version }}"
                    - ansible.builtin.fail:
                        msg: package download timed out
                      when: cluster_os_version == (failing_version | string)
                    - ansible.builtin.set_fact:
                        final_status: success
                    """),
                "display_repository_download_summary.yml":
                    "- ansible.builtin.debug: {msg: summary stub}\n",
            },
        }.items():
            (work / "roles" / role / "tasks").mkdir(parents=True)
            for name, text in files.items():
                (work / "roles" / role / "tasks" / name).write_text(text, encoding="utf-8")
        (work / "library").mkdir()
        (work / "library" / "cert_vault_handler.py").write_text(
            "from ansible.module_utils.basic import AnsibleModule\n"
            "AnsibleModule(argument_spec=dict(mode={}, log_dir={}, key_path={}, "
            "cluster_os_version={}, architectures={'type': 'list'})).exit_json(changed=False)\n",
            encoding="utf-8")
        contexts = "\n".join(f"      - {_context(v)}" for v in versions)
        play = "\n".join([
            "- hosts: localhost",
            "  gather_facts: false",
            "  vars:",
            f"    failing_version: '{failing_version or 'none'}'",
            f"    repo_manager_log_dir: {work}/log",
            f"    input_project_dir: {work}/in",
            f"    repo_manager_base_dir: {work}",
            f"    omnia_base_dir: {work}",
            f"    omnia_data_path: {work}",
            f"    repo_manager_runtime_dir: {work}",
            "    catalog_execution_contexts:",
            contexts,
            "  tasks:",
            "    - ansible.builtin.include_role:",
            "        name: repo_manager_execution",
            "      ignore_errors: true",
            "",
        ])
        (work / "play.yml").write_text(play, encoding="utf-8")
        env = dict(os.environ, ANSIBLE_ROLES_PATH=str(work / "roles"),
                   ANSIBLE_LIBRARY=str(work / "library"), ANSIBLE_LOCALHOST_WARNING="False",
                   ANSIBLE_NOCOLOR="1", ANSIBLE_INJECT_FACT_VARS="True")
        done = subprocess.run([ANSIBLE_PLAYBOOK, str(work / "play.yml")], cwd=work, env=env,
                              capture_output=True, text=True, check=False)
        summary = work / "log" / "rhel" / "catalog_execution_summary.yml"
        return done.stdout + done.stderr, (
            summary.read_text(encoding="utf-8") if summary.exists() else "")
    finally:
        shutil.rmtree(work, ignore_errors=True)


@unittest.skipUnless(Path(ANSIBLE_PLAYBOOK).exists(), "ansible-playbook is not installed")
class CatalogContextHaltTests(unittest.TestCase):
    """The role stops before the later OS versions when a context fails."""

    def test_later_context_does_not_run_after_a_failed_context(self):
        """RM_UT_586: a failed 10.0 context leaves 10.2 unexecuted and says so."""
        out, _ = _run_role(["10.0", "10.2"], failing_version="10.0")
        self.assertIn("STUB downloading 10.0", out)
        self.assertNotIn("STUB downloading 10.2", out)
        self.assertIn("Skipping catalog context rhel-10.2: an earlier catalog context failed", out)
        self.assertNotIn("OS: rhel 10.2", out)

    def test_every_context_after_the_failed_one_is_skipped(self):
        """RM_UT_587: with three contexts, a failing middle one skips only the last."""
        out, _ = _run_role(["10.0", "10.2", "10.3"], failing_version="10.2")
        self.assertIn("STUB downloading 10.0", out)
        self.assertIn("STUB downloading 10.2", out)
        self.assertNotIn("STUB downloading 10.3", out)
        self.assertIn("Skipping catalog context rhel-10.3", out)
        self.assertNotIn("Skipping catalog context rhel-10.0", out)

    def test_summary_is_failed_and_lists_the_skipped_context_as_remaining(self):
        """RM_UT_588: the persisted summary is failed and keeps the skipped context remaining."""
        _, summary = _run_role(["10.0", "10.2"], failing_version="10.0")
        self.assertIn("overall_status: failed", summary)
        self.assertIn("remaining_contexts:\n- rhel-10.2", summary)

    def test_all_contexts_run_when_none_fails(self):
        """RM_UT_589: without a failure every context runs and none is skipped."""
        out, summary = _run_role(["10.0", "10.2"])
        self.assertIn("STUB downloading 10.0", out)
        self.assertIn("STUB downloading 10.2", out)
        self.assertNotIn("Skipping catalog context", out)
        self.assertIn("overall_status: success", summary)


if __name__ == "__main__":
    unittest.main()
