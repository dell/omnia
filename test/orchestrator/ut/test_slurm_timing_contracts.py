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

"""Unit tests of the Slurm reconfigure and Apptainer queue checks that wait for Slurm.

Slurm nodes re-register for a few seconds after ``scontrol reconfigure``, and a finished
job stays in the queue for a moment while Slurm completes it. Both checks read the state
again until it settles, and report what they saw when it does not.
"""

from types import SimpleNamespace

from library.functions import apptainer_jobs_pxeboot_func as apptainer_jobs
from library.functions import slurm_configuration_pxeboot_func as slurm_config

CONTROL = {"HOSTNAME": "control-01", "ADMIN_IP": "192.0.2.10"}


class _Clock:
    """A fake monotonic clock that moves only when the code sleeps."""

    def __init__(self):
        self.now = 0.0

    def sleep(self, seconds):
        """Advance the clock instead of waiting."""
        self.now += seconds

    def monotonic(self):
        """Return the fake time."""
        return self.now


def _clock(monkeypatch, module):
    clock = _Clock()
    monkeypatch.setattr(module.time, "sleep", clock.sleep)
    monkeypatch.setattr(module.time, "monotonic", clock.monotonic)
    return clock


def _membership(ok, error="", states=()):
    fields = []
    for node, state in states:
        fields += [(f"  {node}", "x 192.0.2.11"), ("    State", f"{state}")]
    return {"success": ok, "details": {"fields": fields}, "error": error}


def _reconfigure(monkeypatch, answers, rc=0):
    """Run check_slurm_reconfigure with the membership answers in turn."""
    clock = _clock(monkeypatch, slurm_config)
    calls = []
    monkeypatch.setattr(slurm_config, "_require_functional", lambda _s: None)
    monkeypatch.setattr(
        slurm_config, "_context", lambda _h: ({}, [CONTROL], CONTROL, {}),
    )
    monkeypatch.setattr(
        slurm_config, "remote_command",
        lambda *_a: SimpleNamespace(rc=rc, stdout="", stderr=""),
    )

    def membership(_host):
        calls.append(clock.now)
        return answers[min(len(calls), len(answers)) - 1]

    monkeypatch.setattr(slurm_config, "check_slurm_membership", membership)
    return slurm_config.check_slurm_reconfigure(object()), calls


def test_reconfigure_waits_for_the_nodes_to_settle(monkeypatch):
    """ORCH_UT_486: Nodes that are invalid at first but healthy later pass."""
    bad = _membership(False, "Invalid nodes: n1", [("n1", "✗ down")])

    result, calls = _reconfigure(monkeypatch, [bad, bad, _membership(True)])

    assert result["success"]
    assert calls == [0.0, 5.0, 10.0]
    assert dict(result["details"]["fields"])["Post-reconfigure nodes"] == "healthy"


def test_reconfigure_reports_the_node_states_when_they_never_settle(monkeypatch):
    """ORCH_UT_487: After the wait the failure names the nodes and their states."""
    bad = _membership(False, "Invalid nodes: n1", [("n1", "✗ down"), ("n2", "✓ idle")])

    result, calls = _reconfigure(monkeypatch, [bad])

    fields = dict(result["details"]["fields"])
    assert not result["success"]
    assert calls[-1] >= slurm_config.SLURM_RECONFIGURE_SETTLE_SECONDS
    assert "Invalid nodes: n1" in fields["Post-reconfigure nodes"]
    assert "n1=down" in fields["Post-reconfigure nodes"]
    assert "n2=idle" in fields["Post-reconfigure nodes"]
    assert fields["Waited for nodes to settle"] == "60s"


def test_reconfigure_does_not_wait_when_the_command_failed(monkeypatch):
    """ORCH_UT_488: A failed scontrol reconfigure fails at once, without polling."""
    result, calls = _reconfigure(monkeypatch, [_membership(False, "x")], rc=1)

    assert not result["success"]
    assert calls == [0.0]
    assert dict(result["details"]["fields"])["scontrol reconfigure"] == "failed"


def _concurrent(monkeypatch, queue_answers):
    """Run check_apptainer_concurrent_jobs with the queue snapshots in turn."""
    clock = _clock(monkeypatch, apptainer_jobs)
    snapshots = []
    rows = [{"HOSTNAME": "c1"}, {"HOSTNAME": "c2"}]
    monkeypatch.setattr(
        apptainer_jobs, "_functional_context",
        lambda _h, _s: ({}, rows, CONTROL, rows, {"path": "/images/a.sif"}),
    )

    def remote(_host, _row, command):
        if command.startswith("squeue"):
            snapshots.append(clock.now)
            out = queue_answers[min(len(snapshots), len(queue_answers)) - 1]
            return SimpleNamespace(rc=0, stdout=out, stderr="")
        return SimpleNamespace(rc=0, stdout="c1\nc2\n", stderr="")

    monkeypatch.setattr(apptainer_jobs, "remote_command", remote)
    monkeypatch.setattr(apptainer_jobs, "quoted_image", lambda path: path)
    return apptainer_jobs.check_apptainer_concurrent_jobs(object()), snapshots


def test_concurrent_jobs_wait_for_the_queue_to_drain(monkeypatch):
    """ORCH_UT_489: A job that leaves the queue within the wait is not an orphan."""
    result, snapshots = _concurrent(monkeypatch, ["41|COMPLETING|c1|None\n", ""])

    assert result["success"]
    assert snapshots == [0.0, 2.0]
    assert dict(result["details"]["fields"])["Queue after completion"] == "clean"


def test_concurrent_jobs_name_the_orphan_that_stays(monkeypatch):
    """ORCH_UT_490: A job still queued after the wait fails and is listed."""
    result, snapshots = _concurrent(monkeypatch, ["41|RUNNING|c1|None\n"])

    queue = dict(result["details"]["fields"])["Queue after completion"]
    assert not result["success"]
    assert snapshots[-1] >= apptainer_jobs.APPTAINER_QUEUE_DRAIN_SECONDS
    assert queue == "1 orphan(s): 41|RUNNING|c1|None"
    assert "Orphan jobs remain" in result["error"]
