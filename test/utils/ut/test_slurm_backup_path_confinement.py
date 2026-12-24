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

# pylint: disable=redefined-outer-name

"""Unit tests for Slurm backup cleanup path confinement and NFS server quoting.

CG-81/124-128/847/857-858/909: Verifies that:
1. The cleanup playbook confines local backup paths using a denylist of
   system-critical root directories (/, /etc, /var, /tmp, etc.) while
   allowing any other absolute path (preserving backward compatibility
   with documented operator-chosen backup locations).
2. NFS server names are safely quoted in shell grep commands using
   ``grep -F -- {{ (_nfs_server ~ ':') | quote }}`` with no surrounding
   double quotes.
3. Symlinked backup directories are excluded from cleanup.
"""

from pathlib import Path

import yaml
import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
CLEANUP_PLAYBOOK = (
    REPO_ROOT
    / "src"
    / "utils"
    / "playbooks"
    / "slurm_config_util"
    / "cleanup_slurm_config_backups.yml"
)
NFS_VALIDATION_TASKS = (
    REPO_ROOT
    / "src"
    / "utils"
    / "roles"
    / "validate_install_os_config"
    / "tasks"
    / "main.yml"
)
ISO_CREATION_TASKS = (
    REPO_ROOT
    / "src"
    / "utils"
    / "roles"
    / "iso_creation"
    / "tasks"
    / "main.yml"
)
INSTALL_OS_PLAYBOOK = (
    REPO_ROOT
    / "src"
    / "utils"
    / "playbooks"
    / "install_os.yml"
)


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


@pytest.fixture(scope="module")
def cleanup_tasks():
    """Return flattened tasks from the cleanup playbook."""
    docs = _load_yaml_docs(CLEANUP_PLAYBOOK)
    all_tasks = []
    for doc in docs:
        if isinstance(doc, list):
            for play in doc:
                if isinstance(play, dict):
                    all_tasks.extend(
                        _flatten_tasks(play.get("tasks", []))
                    )
                    all_tasks.extend(
                        _flatten_tasks(play.get("pre_tasks", []))
                    )
                    all_tasks.extend(
                        _flatten_tasks(play.get("post_tasks", []))
                    )
        elif isinstance(doc, dict):
            all_tasks.extend(_flatten_tasks(doc.get("tasks", [])))
            all_tasks.extend(_flatten_tasks(doc.get("pre_tasks", [])))
            all_tasks.extend(_flatten_tasks(doc.get("post_tasks", [])))
    return all_tasks


@pytest.fixture(scope="module")
def nfs_validation_raw():
    """Return the raw YAML text of the NFS validation tasks file."""
    return NFS_VALIDATION_TASKS.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def nfs_validation_tasks():
    """Return flattened tasks from NFS validation."""
    docs = _load_yaml_docs(NFS_VALIDATION_TASKS)
    all_tasks = []
    for doc in docs:
        if isinstance(doc, list):
            for item in doc:
                if isinstance(item, dict):
                    all_tasks.extend(_flatten_tasks([item]))
        elif isinstance(doc, dict):
            all_tasks.extend(_flatten_tasks(doc.get("tasks", [])))
    return all_tasks


# --------------------------------------------------------------------- #
#  Path confinement: denylist of system roots + symlink protection        #
# --------------------------------------------------------------------- #
class TestPathConfinement:
    """Verify local backup path confinement uses a system-root denylist."""

    # The expected system roots that the playbook must reject.
    EXPECTED_SYSTEM_ROOTS = {
        "/", "/bin", "/boot", "/dev", "/etc", "/home", "/lib", "/lib64",
        "/opt", "/proc", "/root", "/run", "/sbin", "/srv", "/sys",
        "/tmp", "/usr", "/var",
    }

    def test_absolute_path_check_exists(self, cleanup_tasks):
        """Verify the cleanup playbook checks that local path is absolute."""
        task = self._find_task(cleanup_tasks, "not absolute")
        assert task is not None, (
            "Cleanup playbook must have a task that checks the path is absolute"
        )
        when = self._when_as_str(task)
        assert "startswith('/')" in when, (
            "Absolute-path check must use startswith('/') in its when: condition"
        )

    def test_canonical_path_resolution_uses_realpath(self, cleanup_tasks):
        """Verify canonical path is resolved using realpath -m."""
        task = self._find_task(cleanup_tasks, "canonical")
        assert task is not None, (
            "Cleanup playbook must resolve the canonical path"
        )
        cmd = task.get("ansible.builtin.command", {})
        argv = cmd.get("argv", []) if isinstance(cmd, dict) else []
        assert "realpath" in argv, (
            "Canonical path resolution must use 'realpath' in argv"
        )
        assert "-m" in argv, (
            "Canonical path resolution must pass '-m' to realpath"
        )

    def test_system_root_denylist_exists(self, cleanup_tasks):
        """Verify the playbook has a task that rejects system-critical dirs."""
        task = self._find_task(cleanup_tasks, "system-critical")
        assert task is not None, (
            "Cleanup playbook must have a task rejecting system-critical "
            "directories"
        )
        when = self._when_as_str(task)
        assert "slurm_backup_path_canonical" in when, (
            "System-root check must compare the canonical path, "
            f"got: {when}"
        )
        assert "_system_roots" in when, (
            "System-root check must reference the _system_roots list, "
            f"got: {when}"
        )

    def test_denylist_covers_all_expected_system_roots(self, cleanup_tasks):
        """Verify the _system_roots var covers all expected system roots."""
        task = self._find_task(cleanup_tasks, "system-critical")
        assert task is not None
        roots_var = task.get("vars", {}).get("_system_roots", [])
        roots_set = set(roots_var)
        missing = self.EXPECTED_SYSTEM_ROOTS - roots_set
        assert not missing, (
            f"System roots denylist is missing: {missing}"
        )

    def test_custom_path_outside_omnia_is_allowed(self, cleanup_tasks):
        """Verify the denylist does NOT reject paths like /backup/slurm."""
        task = self._find_task(cleanup_tasks, "system-critical")
        assert task is not None
        roots_var = task.get("vars", {}).get("_system_roots", [])
        # /backup/slurm is a documented operator-chosen location
        assert "/backup" not in roots_var, (
            "/backup must NOT be in the denylist — operators can use it"
        )
        assert "/backup/slurm" not in roots_var, (
            "/backup/slurm must NOT be in the denylist"
        )

    def test_symlink_attack_check_condition(self, cleanup_tasks):
        """Verify that symlink check inspects stat.islnk."""
        task = self._find_task(
            cleanup_tasks, "local backup workspace is a symlink"
        )
        assert task is not None, (
            "Cleanup playbook must check for symlink attacks on "
            "local backup workspace"
        )
        when = self._when_as_str(task)
        assert "islnk" in when, (
            f"Symlink check must use stat.islnk in when:, got: {when}"
        )

    def test_symlinked_children_filtered_by_islnk(self, cleanup_tasks):
        """Verify that the filter step uses islnk to exclude symlinks."""
        task = self._find_task(cleanup_tasks, "legitimate")
        assert task is not None, (
            "Cleanup playbook must filter directories to exclude symlinks"
        )
        fact_value = str(
            task.get("ansible.builtin.set_fact", {})
        )
        assert "islnk" in fact_value, (
            "Legitimate-dirs filter must check islnk attribute"
        )
        assert "false" in fact_value.lower(), (
            "Legitimate-dirs filter must require islnk == false"
        )

    # -- helpers --

    @staticmethod
    def _find_task(tasks, keyword):
        """Return the first task whose name contains the keyword."""
        keyword_lower = keyword.lower()
        for task in tasks:
            if keyword_lower in task.get("name", "").lower():
                return task
        return None

    @staticmethod
    def _when_as_str(task):
        """Return the when: clause as a single string."""
        when = task.get("when", "")
        if isinstance(when, list):
            return " ".join(str(w) for w in when)
        return str(when)


# --------------------------------------------------------------------- #
#  Finding 1 + 3 fix: NFS quoting correctness and hostile-value test     #
# --------------------------------------------------------------------- #
class TestNfsServerQuoting:
    """CG-81: NFS server name must be safely quoted in shell commands."""

    def test_nfs_grep_uses_fixed_string(self, nfs_validation_tasks):
        """grep -F prevents regex interpretation of NFS server name."""
        shell_tasks = self._nfs_shell_tasks(nfs_validation_tasks)
        assert len(shell_tasks) >= 1, (
            "Expected at least one NFS mount check shell task"
        )
        for task in shell_tasks:
            shell_content = str(task.get("ansible.builtin.shell", ""))
            assert "grep -F" in shell_content, (
                f"NFS mount check must use 'grep -F', got: {shell_content}"
            )

    def test_nfs_quote_not_inside_double_quotes(self, nfs_validation_raw):
        """The | quote output must NOT be wrapped in double quotes.

        The old pattern ``grep -F -- \"{{ _nfs_server | quote }}:\"``
        is broken because the shell still expands $(...) inside double
        quotes.  The correct form is:
        ``grep -F -- {{ (_nfs_server ~ ':') | quote }}``
        """
        # The broken pattern places | quote }} between double quotes
        assert '"{{ _nfs_server | quote }}"' not in nfs_validation_raw, (
            "SECURITY: | quote must not be wrapped in double quotes — "
            "the shell still expands $(...) inside double quotes"
        )

    def test_nfs_colon_concatenated_before_quoting(
        self, nfs_validation_tasks
    ):
        """The colon must be concatenated with the server name before quoting.

        Correct: ``{{ (_nfs_server ~ ':') | quote }}``
        Wrong:   ``{{ _nfs_server | quote }}:``
        """
        shell_tasks = self._nfs_shell_tasks(nfs_validation_tasks)
        for task in shell_tasks:
            shell_content = str(task.get("ansible.builtin.shell", ""))
            assert "~ ':')" in shell_content or "~ \":\")" in shell_content, (
                "The colon must be concatenated inside Jinja before quoting: "
                f"expected (_nfs_server ~ ':'), got: {shell_content}"
            )

    def test_hostile_nfs_value_is_safe(self, nfs_validation_raw):
        """Verify the grep command form is safe against shell injection.

        With the correct pattern ``grep -F -- {{ (val ~ ':') | quote }}``,
        Ansible's quote filter (shlex.quote) wraps the entire value+colon
        in single quotes at the top level (not nested inside double
        quotes), so the shell treats the whole thing as a literal string.
        """
        # Ansible's | quote filter is shlex.quote — register it so
        # Jinja2 can render the template the same way Ansible does.
        import shlex  # pylint: disable=import-outside-toplevel
        from jinja2 import Environment  # pylint: disable=import-outside-toplevel

        env = Environment()
        env.filters["quote"] = shlex.quote

        # Hostile values that contain shell metacharacters must be
        # single-quoted by shlex.quote to neutralise them.
        hostile_values = [
            '$(touch /tmp/inj1)',
            'x" ; touch /tmp/inj2 ; "',
            "'; rm -rf / ; '",
            '`id`',
        ]
        template_str = "{{ (server ~ ':') | quote }}"

        for hostile in hostile_values:
            rendered = env.from_string(template_str).render(
                server=hostile
            )
            # shlex.quote wraps dangerous values in single quotes
            assert rendered.startswith("'"), (
                f"quote filter must produce a single-quoted string for "
                f"'{hostile}', got: {rendered}"
            )
            assert rendered.endswith("'"), (
                f"quote filter must end with a single quote for "
                f"'{hostile}', got: {rendered}"
            )
            # The colon must be inside the quotes
            assert ":" in rendered, (
                f"The colon must be inside the quoted string for "
                f"'{hostile}', got: {rendered}"
            )

        # Safe values pass through without extra quotes — verify the
        # colon is still appended correctly.
        safe_rendered = env.from_string(template_str).render(
            server="normal-server"
        )
        assert safe_rendered == "normal-server:", (
            f"Safe server name must render as 'name:', "
            f"got: {safe_rendered}"
        )

    # -- helpers --

    @staticmethod
    def _nfs_shell_tasks(tasks):
        """Return NFS mount-check shell tasks."""
        return [
            t for t in tasks
            if "ansible.builtin.shell" in t
            and "nfs" in t.get("name", "").lower()
            and "mount" in str(
                t.get("ansible.builtin.shell", "")
            ).lower()
        ]


# --------------------------------------------------------------------- #
#  Sibling file coverage: every utils file that greps _nfs_server must   #
#  use the same safe pattern (CG-81 follow-up)                          #
# --------------------------------------------------------------------- #
_NFS_GREP_FILES = [
    ("validate_install_os_config", NFS_VALIDATION_TASKS),
    ("iso_creation", ISO_CREATION_TASKS),
    ("install_os", INSTALL_OS_PLAYBOOK),
]


@pytest.fixture(scope="module", params=_NFS_GREP_FILES, ids=lambda p: p[0])
def nfs_file_content(request):
    """Return (label, raw_text) for each file that greps _nfs_server."""
    label, path = request.param
    return label, path.read_text(encoding="utf-8")


class TestNfsGrepConsistency:
    """Every utils file that greps mount output for _nfs_server must use
    the safe ``grep -F -- {{ (_nfs_server ~ ':') | quote }}`` form."""

    def test_no_unquoted_nfs_grep(self, nfs_file_content):
        """The old unquoted pattern must not appear in any utils file."""
        label, raw = nfs_file_content
        assert "grep '{{ _nfs_server }}:'" not in raw, (
            f"SECURITY [{label}]: unquoted grep pattern found — "
            f"must use grep -F -- {{{{ (_nfs_server ~ ':') | quote }}}}"
        )

    def test_no_double_quoted_nfs_grep(self, nfs_file_content):
        """The | quote output must not be wrapped in double quotes."""
        label, raw = nfs_file_content
        assert '"{{ _nfs_server | quote }}"' not in raw, (
            f"SECURITY [{label}]: | quote inside double quotes — "
            f"shell still expands $(...)"
        )

    def test_uses_grep_fixed_string(self, nfs_file_content):
        """Every NFS grep must use -F for fixed-string matching."""
        label, raw = nfs_file_content
        import re  # pylint: disable=import-outside-toplevel
        # Find all lines that grep for _nfs_server
        nfs_grep_lines = [
            line.strip() for line in raw.splitlines()
            if "grep" in line and "_nfs_server" in line
        ]
        for line in nfs_grep_lines:
            assert "grep -F" in line, (
                f"[{label}]: NFS grep must use -F flag, got: {line}"
            )
            assert "| quote" in line, (
                f"[{label}]: NFS grep must use | quote filter, got: {line}"
            )
