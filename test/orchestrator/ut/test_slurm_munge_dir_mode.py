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

"""Contract: the Slurm directories the orchestrator creates on the NFS share are not group-writable.

The compute and login nodes mount ``<share>/<node>/etc/munge`` on ``/etc/munge``. ``munged`` refuses
to start when that directory is group-writable ("Keyfile is insecure"), which stops
``slurmd`` on the node and fails the whole Slurm validation. The playbook-watcher runs with
``UMask=0002``, so a directory created without an explicit mode becomes 0775.
"""

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

ROLE = Path(__file__).parents[3] / "src" / "orchestrator" / "roles" / "slurm_config"
TASKS = ROLE / "tasks" / "exist_dir.yml"


def _tasks():
    return {task["name"]: task for task in yaml.safe_load(TASKS.read_text(encoding="utf-8"))}


def test_new_directories_get_an_explicit_mode_that_is_not_group_writable():
    """GIVEN exist_dir.yml THEN directories are created with common_mode, not with the umask."""
    create = _tasks()["Create directories if not exist"]["ansible.builtin.file"]
    assert create["mode"] == "{{ common_mode }}"
    role_vars = yaml.safe_load((ROLE / "vars" / "main.yml").read_text(encoding="utf-8"))
    common_mode = role_vars["common_mode"]
    assert int(common_mode, 8) & (stat.S_IWGRP | stat.S_IWOTH) == 0


def test_existing_group_writable_directories_are_repaired():
    """GIVEN directories left by an earlier run THEN group/world write is removed from them."""
    repair = _tasks()["Remove group and world write from existing directories"]
    assert repair["ansible.builtin.file"]["mode"] == "{{ common_mode }}"
    assert any(
        "wgrp" in str(condition) and "woth" in str(condition) for condition in repair["when"]
    )


@pytest.mark.skipif(
    shutil.which("ansible-playbook") is None, reason="ansible-playbook is not installed"
)
def test_directories_are_not_group_writable_under_a_group_writable_umask(tmp_path):
    """GIVEN umask 0002 WHEN the tasks run THEN new and 0775 dirs become 0755, 0700 is kept."""
    for node, mode in (("node-ok", 0o700), ("node-bad", 0o775)):
        directory = tmp_path / node / "etc" / "munge"
        directory.mkdir(parents=True)
        directory.chmod(mode)
    playbook = tmp_path / "play.yml"
    playbook.write_text(yaml.safe_dump([{
        "hosts": "localhost", "gather_facts": False,
        "vars": {"slurm_config_path": str(tmp_path), "common_mode": "0755"},
        "tasks": [{
            "ansible.builtin.include_tasks": str(TASKS),
            "loop": [[[node, "/etc/munge"] for node in ("node-new", "node-ok", "node-bad")]],
            "loop_control": {"loop_var": "product"},
        }],
    }]), encoding="utf-8")
    old = os.umask(0o002)
    try:
        result = subprocess.run(
            ["ansible-playbook", "-i", "localhost,", "-c", "local", str(playbook)],
            capture_output=True, text=True, check=False,
            env={**os.environ, "ANSIBLE_LOCALHOST_WARNING": "False"},
        )
    finally:
        os.umask(old)
    assert result.returncode == 0, result.stdout[-800:]
    modes = {node: stat.S_IMODE((tmp_path / node / "etc" / "munge").stat().st_mode)
             for node in ("node-new", "node-ok", "node-bad")}
    assert modes == {"node-new": 0o755, "node-ok": 0o700, "node-bad": 0o755}
