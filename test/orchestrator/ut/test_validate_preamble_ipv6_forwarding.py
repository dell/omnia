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

"""Contract tests: a dual-stack OIM must have IPv6 forwarding enabled (ER-MAIN-002 FR-2.3).

Container-published ports are reachable from the nodes over IPv6 only when
``net.ipv6.conf.all.forwarding`` is 1. ``check_ipv6_forwarding.yml`` reads the
sysctl on the OIM and fails with an actionable message when the admin network is
dual-stack and forwarding is off. It never changes the system.
"""

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROLE = Path(__file__).resolve().parents[3] / "src" / "orchestrator" / "roles" / "validate_preamble"
TASKS_FILE = ROLE / "tasks" / "check_ipv6_forwarding.yml"
OIM_TASKS_FILE = ROLE / "tasks" / "oim.yml"
VARS_FILE = ROLE / "vars" / "main.yml"
MESSAGE_START = "The admin network is dual-stack but IPv6 forwarding is not enabled on the OIM"


def _role_vars():
    return yaml.safe_load(VARS_FILE.read_text(encoding="utf-8"))


def test_check_is_read_only():
    text = TASKS_FILE.read_text(encoding="utf-8")
    modules = {key for block in yaml.safe_load(text) for key in _walk_modules(block)}
    assert modules <= {
        "ansible.builtin.slurp",
        "ansible.builtin.assert",
        "ansible.builtin.set_fact",
    }


def _walk_modules(task):
    """Yield the module names used by a task, including tasks nested in a block."""
    for key, value in task.items():
        if key.startswith("ansible.builtin."):
            yield key
        elif key == "block":
            for inner in value:
                yield from _walk_modules(inner)


def test_oim_preamble_runs_the_check():
    tasks = yaml.safe_load(OIM_TASKS_FILE.read_text(encoding="utf-8"))
    assert any(
        task.get("ansible.builtin.include_tasks") == "check_ipv6_forwarding.yml" for task in tasks
    )


def test_message_names_the_effect_and_the_fix():
    message = _role_vars()["ipv6_forwarding_off_msg"]
    assert message.startswith(MESSAGE_START)
    for text in (
        "net.ipv6.conf.all.forwarding",
        "silently use IPv4",
        "/etc/sysctl.d/",
        "accept_ra=2",
    ):
        assert text in message


def _run(tmp_path, mode, forwarding, spec=None):
    """Run the check with a temporary file standing in for the sysctl.

    ``mode`` None leaves the admin_addr_mode fact unset; ``spec`` is the content of a
    network_spec.yml written under input_project_dir (None writes no file).
    """
    sysctl = tmp_path / "forwarding"
    if forwarding is not None:
        sysctl.write_text(f"{forwarding}\n", encoding="utf-8")
    inputs = tmp_path / "input"
    inputs.mkdir()
    if spec is not None:
        (inputs / "network_spec.yml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    role_vars = _role_vars()
    variables = {
        "ipv6_forwarding_sysctl_path": str(sysctl),
        "ipv6_forwarding_off_msg": role_vars["ipv6_forwarding_off_msg"],
        "input_project_dir": str(inputs),
    }
    if mode is not None:
        variables["admin_addr_mode"] = mode
    play = [
        {
            "hosts": "localhost",
            "gather_facts": False,
            "vars": variables,
            "tasks": yaml.safe_load(TASKS_FILE.read_text(encoding="utf-8")),
        }
    ]
    playbook = tmp_path / "check.yml"
    playbook.write_text(yaml.safe_dump(play), encoding="utf-8")
    return subprocess.run(
        ["ansible-playbook", "-i", "localhost,", "-c", "local", str(playbook)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def _spec(mode):
    admin = {} if mode is None else {"admin_addr_mode": mode}
    return {"Networks": [{"admin_network": admin}, {"ib_network": {}}]}


@pytest.mark.skipif(
    shutil.which("ansible-playbook") is None, reason="ansible-playbook not installed"
)
@pytest.mark.parametrize(
    "mode, forwarding, passes",
    [
        ("dual-stack", 1, True),
        ("dual-stack", 0, False),
        ("dual-stack", None, False),
        ("ipv4-only", 0, True),
        ("ipv4-only", None, True),
    ],
)
def test_forwarding_check_outcomes(tmp_path, mode, forwarding, passes):
    """Dual-stack needs forwarding 1; IPv4-only never fails this check."""
    result = _run(tmp_path, mode, forwarding)
    if passes:
        assert result.returncode == 0, result.stdout + result.stderr
    else:
        assert result.returncode != 0, result.stdout
        assert MESSAGE_START in result.stdout


@pytest.mark.skipif(
    shutil.which("ansible-playbook") is None, reason="ansible-playbook not installed"
)
class TestModeNotSetByAnEarlierPhase:
    """The check reads network_spec when no phase set admin_addr_mode, and never skips silently."""

    def test_dual_stack_spec_with_forwarding_off_fails(self, tmp_path):
        result = _run(tmp_path, None, 0, _spec("dual-stack"))
        assert result.returncode != 0, result.stdout
        assert MESSAGE_START in result.stdout

    def test_dual_stack_spec_with_forwarding_on_passes(self, tmp_path):
        result = _run(tmp_path, None, 1, _spec("dual-stack"))
        assert result.returncode == 0, result.stdout + result.stderr

    @pytest.mark.parametrize("mode", ["ipv4-only", None])
    def test_ipv4_only_or_unset_mode_in_the_spec_is_not_checked(self, tmp_path, mode):
        result = _run(tmp_path, None, 0, _spec(mode))
        assert result.returncode == 0, result.stdout + result.stderr

    def test_a_fact_that_is_set_wins_over_the_spec(self, tmp_path):
        result = _run(tmp_path, "dual-stack", 0, _spec("ipv4-only"))
        assert result.returncode != 0 and MESSAGE_START in result.stdout

    def test_no_fact_and_no_spec_fails_loudly(self, tmp_path):
        result = _run(tmp_path, None, 0, None)
        assert result.returncode != 0, "the check must not pass when the mode cannot be read"
        assert "network_spec.yml" in result.stdout
