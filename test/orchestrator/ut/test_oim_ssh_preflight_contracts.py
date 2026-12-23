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

"""Unit contracts for the OIM SSH preflight on not yet provisioned nodes."""

from types import SimpleNamespace

from library.functions import oim_readiness_precheck_func as precheck
from library.vars.precheck_vars import OIM_READINESS_COMMANDS

NODE = "172.16.107.91"


def _result(rc=0, stdout=""):
    return SimpleNamespace(rc=rc, stdout=stdout, stderr="")


def _host():
    """Return a host double whose PXE mapping file exists."""
    return SimpleNamespace(file=lambda _path: SimpleNamespace(is_file=True))


def _patch(monkeypatch, *, port_rc, ssh_rc=0, ssh_out="root\n"):
    monkeypatch.setattr(
        precheck, "resolve_target_input_project_path", lambda _h: "/in"
    )
    monkeypatch.setattr(precheck, "read_yaml_mapping", lambda _h, _p: {})
    calls = []

    def run_on_host(_host, command, *_args):
        calls.append(command)
        if command == OIM_READINESS_COMMANDS["mapping_head"]:
            return _result(stdout=f"ADMIN_IP,HOSTNAME\n{NODE},n1\n")
        if command == OIM_READINESS_COMMANDS["ssh_port_open"]:
            return _result(rc=port_rc)
        return _result(rc=ssh_rc, stdout=ssh_out)

    monkeypatch.setattr(precheck, "run_on_host", run_on_host)
    return calls


def test_mapped_node_not_booted_skips(monkeypatch):
    """ORCH_UT_491: A mapped node that does not answer on SSH is skipped."""
    calls = _patch(monkeypatch, port_rc=124)
    result = precheck.check_oim_ssh_preflight(_host())

    assert result["success"] and result["skipped"]
    assert "port 22" in dict(result["fields"])["Reason"]
    assert OIM_READINESS_COMMANDS["ssh_check"] not in calls


def test_mapped_node_up_without_key_fails(monkeypatch):
    """ORCH_UT_492: A reachable node that refuses the key still fails."""
    _patch(monkeypatch, port_rc=0, ssh_rc=255, ssh_out="")
    result = precheck.check_oim_ssh_preflight(_host())

    assert not result["success"] and not result["skipped"]
    assert NODE in result["error"]


def test_mapped_node_up_with_key_passes(monkeypatch):
    """ORCH_UT_493: A reachable node with the key deployed passes."""
    _patch(monkeypatch, port_rc=0)
    result = precheck.check_oim_ssh_preflight(_host())

    assert result["success"] and not result["skipped"]


def test_explicit_unreachable_target_still_fails(monkeypatch):
    """ORCH_UT_494: An explicit target is never skipped."""
    calls = _patch(monkeypatch, port_rc=124, ssh_rc=255, ssh_out="")
    result = precheck.check_oim_ssh_preflight(_host(), target="192.0.2.1")

    assert not result["success"] and not result["skipped"]
    assert OIM_READINESS_COMMANDS["ssh_port_open"] not in calls
