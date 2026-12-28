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

# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-SECRETS-001.7, CG-CRYPTO-001.6, CG-CERT-001.1
# ****

"""Regression tests for Build Stream credential handling (GH-1985).

Guards that GitLab tokens are not written to plaintext files, that automation
tokens are least-privilege and do not accumulate, that the database password
is not passed on the migration command, and that the GitLab SSH host key is
either pinned or reported when trusted on first contact.
"""

import json
import re
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).parents[5]
BS = ROOT / "src" / "build_stream"
HOSTED = BS / "roles" / "hosted_gitlab"
UPLOAD = BS / "roles" / "pxe_buildstream_manager"
SSH_ROLE = BS / "roles" / "gitlab_passwordless_ssh"
SCHEMA = (BS / "plugins" / "module_utils" / "input_validation" / "schema"
          / "build_stream_config.json")
SAMPLE_INPUT = BS / "input" / "build_stream_config.yml"
FINGERPRINT = "SHA256:EnG98yczwDtpSD1+gC7O7GGnS1yanlY/EPxNXh253r0"


def _text(path):
    return Path(path).read_text(encoding="utf-8")


def _tasks(items):
    """Yield every task, including nested blocks and play task lists."""
    for item in items or []:
        if isinstance(item, dict):
            yield item
            for key in ("tasks", "block", "rescue", "always"):
                yield from _tasks(item.get(key))


def _task(path, name):
    found = [t for t in _tasks(yaml.safe_load(_text(path))) if t.get("name") == name]
    assert len(found) == 1, f"expected one task {name!r} in {path}, got {len(found)}"
    return found[0]


class TestNoPlaintextTokenFiles:
    """Tokens live only in GitLab and the vault-encrypted credentials file."""

    @pytest.mark.parametrize("token_file", ["gitlab_root_token_file_path",
                                            "gitlab_trigger_token_file_path",
                                            "/root/.gitlab_root_token",
                                            "/root/.gitlab_trigger_token"])
    def test_no_task_writes_a_token_file(self, token_file):
        """GIVEN Build Stream tasks THEN none copies content to a token file."""
        writers = []
        for path in sorted(BS.rglob("*.yml")):
            data = yaml.safe_load(_text(path))
            for task in _tasks(data if isinstance(data, list) else []):
                copy = task.get("ansible.builtin.copy")
                if isinstance(copy, dict) and token_file in str(copy.get("dest", "")):
                    writers.append(f"{path.relative_to(ROOT)}: {task.get('name')}")
        assert not writers, writers

    @pytest.mark.parametrize("path,name,var", [
        ("create_project.yml", "Remove the plaintext root API token file",
         "gitlab_root_token_file_path"),
        ("create_trigger.yml", "Remove the plaintext trigger token file",
         "gitlab_trigger_token_file_path"),
    ])
    def test_files_from_earlier_releases_are_removed(self, path, name, var):
        """GIVEN an upgrade THEN the plaintext token files left behind are deleted."""
        spec = _task(HOSTED / "tasks" / path, name)["ansible.builtin.file"]
        assert spec == {"path": "{{ %s }}" % var, "state": "absent"}

    def test_sync_reads_the_token_from_encrypted_credentials(self):
        """GIVEN sync_gitlab_files.yml THEN the root token comes from the vault, not a file."""
        playbook = BS / "playbooks" / "build" / "sync_gitlab_files.yml"
        tasks = list(_tasks(yaml.safe_load(_text(playbook))))
        assert not any("ansible.builtin.slurp" in t for t in tasks)
        token = _task(playbook, "Set GitLab root token fact")["ansible.builtin.set_fact"]
        assert token["gitlab_root_token"] == "{{ hostvars['localhost']['gitlab_root_token'] }}"

    def test_cleanup_removes_both_token_files(self):
        """GIVEN hosted cleanup THEN both legacy token files are deleted."""
        cleanup = yaml.safe_load(_text(BS / "roles" / "cleanup_gitlab" / "vars" / "main.yml"))
        assert {"/root/.gitlab_root_token", "/root/.gitlab_trigger_token"} <= set(
            cleanup["gitlab_api_token_files"])


class TestAutomationTokens:
    """Root automation tokens carry only the api scope and do not pile up."""

    @staticmethod
    def _script(path, name):
        return _task(path, name)["ansible.builtin.shell"]

    @pytest.mark.parametrize("path,name_var", [
        (HOSTED / "tasks" / "create_project.yml", "gitlab_root_token_name"),
        (UPLOAD / "tasks" / "upload_to_gitlab.yml", "gitlab_upload_token_name"),
    ])
    def test_token_is_api_scoped_and_replaces_the_previous_one(self, path, name_var):
        """GIVEN a new automation token THEN it is api-only and older ones are revoked."""
        script = self._script(path, "Get root user API token")
        assert re.search(r"scopes:\s*\[:api\]", script)
        assert "write_repository" not in script
        assert f"name: '{{{{ {name_var} }}}}'" in script
        assert f"where(name: '{{{{ {name_var} }}}}')" in script
        assert ".where.not(id: token.id).each(&:revoke!)" in script

    def test_upload_token_is_short_lived_and_separate(self):
        """GIVEN the result upload THEN its token lives one day and is not the watcher's."""
        upload = yaml.safe_load(_text(UPLOAD / "vars" / "main.yml"))
        hosted = yaml.safe_load(_text(HOSTED / "vars" / "main.yml"))
        assert upload["gitlab_upload_token_expiry_days"] == 1
        assert upload["gitlab_upload_token_name"] != hosted["gitlab_root_token_name"]
        script = self._script(UPLOAD / "tasks" / "upload_to_gitlab.yml",
                              "Get root user API token")
        assert "{{ gitlab_upload_token_expiry_days }}.days.from_now" in script


class TestMigrationCommand:
    """The database password is not passed again on the migration command."""

    def test_migration_exec_passes_no_credentials(self):
        """GIVEN the Alembic migration exec THEN it relies on the container's DATABASE_URL."""
        task = _task(BS / "roles" / "deploy_bsm" / "tasks" / "deploy_build_stream.yml",
                     "Run Alembic database migrations inside build_stream container")
        exec_args = task["containers.podman.podman_container_exec"]
        assert "env" not in exec_args
        assert "password" not in json.dumps(exec_args).lower()

    def test_container_still_has_the_database_url(self):
        """GIVEN the BSM unit THEN DATABASE_URL, read by alembic/env.py, is present."""
        unit = _text(BS / "roles" / "deploy_bsm" / "templates" / "build_stream.j2")
        env_py = _text(BS / "app" / "infra" / "db" / "alembic" / "env.py")
        assert "Environment=DATABASE_URL=" in unit
        assert "postgres_password" not in unit and "minio_s3_password" not in unit
        assert 'os.getenv("DATABASE_URL")' in env_py
        assert "resolve_database_url" in env_py


class TestGitLabHostKey:
    """The GitLab SSH host key is pinned, or reported when trusted on first contact."""

    def test_unpinned_key_is_reported_with_its_fingerprint(self):
        """GIVEN no gitlab_host_key_fingerprint THEN the scanned fingerprints are printed."""
        path = SSH_ROLE / "tasks" / "pin_host_key.yml"
        fingerprints = _task(path, "Compute fingerprints of the scanned GitLab host keys")
        assert "when" not in fingerprints
        warning = _task(path, "Warn that the GitLab host key is trusted on first contact")
        assert warning["when"] == "gitlab_host_key_fingerprint | default('') | length == 0"
        role_vars = yaml.safe_load(_text(SSH_ROLE / "vars" / "main.yml"))
        message = " ".join(role_vars["gitlab_host_key_unpinned_msg"])
        assert "_gitlab_host_fingerprints.stdout_lines" in message
        assert "gitlab_host_key_fingerprint" in message

    def test_pinned_key_is_still_enforced(self):
        """GIVEN a pinned fingerprint THEN a mismatching host key stops the run."""
        check = _task(SSH_ROLE / "tasks" / "pin_host_key.yml",
                      "Verify the pinned fingerprint is present")
        assert check["ansible.builtin.assert"]["that"] == [
            "gitlab_host_key_fingerprint in _gitlab_host_fingerprints.stdout"]

    @pytest.mark.parametrize("value,valid", [
        ("", True), (FINGERPRINT, True), ("SHA256:short", False),
        ("MD5:aa:bb", False), (FINGERPRINT + " ", False),
    ])
    def test_schema_accepts_only_sha256_fingerprints(self, value, valid):
        """GIVEN build_stream_config.yml THEN the fingerprint is empty or SHA256:<43 chars>."""
        jsonschema = pytest.importorskip("jsonschema")
        prop = json.loads(_text(SCHEMA))["properties"]["gitlab_host_key_fingerprint"]
        errors = list(jsonschema.Draft7Validator(prop).iter_errors(value))
        assert (not errors) is valid

    def test_sample_input_declares_the_fingerprint(self):
        """GIVEN the shipped input file THEN the key exists, empty by default."""
        sample = yaml.safe_load(_text(SAMPLE_INPUT))
        assert sample["gitlab_host_key_fingerprint"] == ""

    def test_pinned_mode_adds_only_the_matching_key(self):
        """GIVEN a pinned fingerprint THEN only the matching key line is added to known_hosts."""
        path = SSH_ROLE / "tasks" / "pin_host_key.yml"
        tasks = yaml.safe_load(_text(path))
        
        # Find the block that handles pinned mode
        pinned_block = None
        for task in _tasks(tasks):
            if task.get("name") == "Verify the GitLab host key fingerprint and filter keys":
                pinned_block = task
                break
        
        assert pinned_block is not None, "Pinned mode block not found"
        
        # Verify that when fingerprint is set, we use a shell command to filter
        # and add only the matching key
        block_tasks = list(_tasks(pinned_block.get("block", [])))
        filter_task = [t for t in block_tasks if t.get("name") == "Extract only the key line matching the pinned fingerprint"]
        assert len(filter_task) == 1, "Filter task not found"
        
        # Verify the shell command filters by fingerprint
        shell_cmd = filter_task[0]["ansible.builtin.shell"]["cmd"]
        assert "gitlab_host_key_fingerprint" in shell_cmd
        assert "break" in shell_cmd  # Ensures we stop after finding the match
        
        # Verify the known_hosts task uses the filtered output
        add_task = [t for t in block_tasks if t.get("name") == "Add only the matching GitLab host key to known_hosts"]
        assert len(add_task) == 1, "Add task not found"
        assert add_task[0]["ansible.builtin.known_hosts"]["key"] == "{{ _matching_key_line.stdout | trim }}"
        
        # Verify unpinned mode still adds all keys
        unpinned_task = [t for t in _tasks(tasks) if t.get("name") == "Add all scanned GitLab host keys to known_hosts (unpinned mode)"]
        assert len(unpinned_task) == 1, "Unpinned mode task not found"
        assert unpinned_task[0]["when"] == "gitlab_host_key_fingerprint | default('') | length == 0"
        assert "loop" in unpinned_task[0]  # loop is a task-level key, not inside known_hosts
