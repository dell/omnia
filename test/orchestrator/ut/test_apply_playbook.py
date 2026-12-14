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

"""Unit tests for the apply-playbook host runner (ER-ORCH-016 Phase 1, FR-1.1 to FR-1.6).

OpenCHAMI is replaced by a fake SMD view and ansible-playbook by a stub script, so
the tests need neither an OIM nor Ansible.
"""

import importlib.util
import json
import subprocess
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest

TOOL = Path(__file__).resolve().parents[3] / "src" / "orchestrator" / "tools" / "apply_playbook.py"
spec = importlib.util.spec_from_file_location("apply_playbook", TOOL)
ap = importlib.util.module_from_spec(spec)
sys.modules["apply_playbook"] = ap
spec.loader.exec_module(ap)

XNAME = "x1000c0s0b0n0"
OTHER_XNAME = "x1000c0s1b0n0"
INVENTORY = """
all:
  children:
    kube_vip_group:
      hosts:
        kube-vip: {ansible_host: 192.0.2.250, ansible_user: root}
    slurm_node_rhel_10_0_x86_64:
      hosts:
        nid0001: {ansible_host: 192.0.2.11, service_tag: TAG0001, bmc_ip: 192.0.2.111}
        nid0002: {ansible_host: 192.0.2.12, service_tag: TAG0002}
"""
STUB = """#!/bin/bash
echo "$@" >> "$STUB_LOG"
echo "VAULT=${ANSIBLE_VAULT_PASSWORD_FILE:-none}" >> "$STUB_LOG"
case "$(basename "${@: -1}")" in
  *noplay*) exit 0 ;;
  *unreach*) echo "nid0001 : ok=0 unreachable=1"; exit 3 ;;
  *fail*) echo "nid0001 : ok=1 failed=1"; exit 2 ;;
esac
echo "nid0001                    : ok=2    changed=1    unreachable=0    failed=0"
"""


@pytest.fixture(name="lab")
def lab_fixture(tmp_path, monkeypatch):
    """Provide a data tree, a stub ansible-playbook and a fake SMD view."""
    out = tmp_path / "orchestrator" / "output" / "p1"
    out.mkdir(parents=True)
    (out / "orchestrator_inventory.yml").write_text(INVENTORY, encoding="utf-8")
    vault_dir = tmp_path / "orchestrator" / "input" / "p1"
    vault_dir.mkdir(parents=True)
    key = vault_dir / ".orchestrator_credentials_key"
    key.write_text("s3cr3t-key", encoding="utf-8")
    key.chmod(0o600)
    venv_bin = tmp_path / "venv" / "bin"
    venv_bin.mkdir(parents=True)
    stub = venv_bin / "ansible-playbook"
    stub.write_text(STUB, encoding="utf-8")
    stub.chmod(0o755)
    log = tmp_path / "stub.log"
    env = {"OMNIA_DATA_PATH": str(tmp_path), "OMNIA_PROJECT_NAME": "p1",
           "OMNIA_VENV_PATH": str(tmp_path / "venv"), "PATH": "/usr/bin:/bin",
           "STUB_LOG": str(log)}
    smd = {XNAME: "TAG0001", OTHER_XNAME: "TAG0002", "x1000c0s2b0n0": "TAG0099"}
    monkeypatch.setattr(ap, "load_smd_nodes", lambda settings: smd)
    for name in ("main", "test", "fail", "unreach", "noplay"):
        (tmp_path / f"{name}.yml").write_text("- hosts: all\n", encoding="utf-8")
    return SimpleNamespace(root=tmp_path, env=env, log=log, smd=smd, key=key,
                           env_file=str(tmp_path / "none.env"))


def invoke(lab, capsys, *argv):
    """Run the tool and return the exit status and the standard output lines."""
    status = ap.main(list(argv), lab.env, lab.env_file)
    return status, capsys.readouterr().out.splitlines()


def calls(lab):
    """Return the lines the stub ansible-playbook logged."""
    return lab.log.read_text(encoding="utf-8").splitlines() if lab.log.exists() else []


def pb(lab, name):
    """Return the path of a playbook file as a string."""
    return str(lab.root / f"{name}.yml")


def test_resolves_xname_and_limits_run_to_that_host(lab, capsys):
    """ORCH_UT_500: a known xname runs the playbook on that host only, as root."""
    status, out = invoke(lab, capsys, "--host-xname", XNAME, "--playbook", pb(lab, "main"))
    assert status == 3
    assert "--limit nid0001 -u root" in calls(lab)[0]
    assert json.loads(out[-1])["hostname"] == "nid0001"


@pytest.mark.parametrize("argument", ["*", "all", "ALL", f"{XNAME},{OTHER_XNAME}", "x1000c0s0b0n?"])
def test_pattern_or_list_is_rejected(lab, capsys, argument):
    """ORCH_UT_501: wildcards, all and several xnames are rejected and name the argument."""
    status, out = invoke(lab, capsys, "--host-xname", argument, "--playbook", pb(lab, "main"))
    assert status == 1 and not calls(lab)
    assert repr(argument) in out[0]


@pytest.mark.parametrize("target", ["oim", "nid0001", "x1000c9s0b0n0", "x1000c0s2b0n0"])
def test_unknown_xname_fails_before_any_playbook(lab, capsys, target):
    """ORCH_UT_502: the OIM, host names and xnames outside the orchestrator are unknown."""
    status, out = invoke(lab, capsys, "--host-xname", target, "--playbook", pb(lab, "main"))
    assert status == 1 and not calls(lab)
    assert target in out[0]
    assert json.loads(out[-1])["outcome"] == "precondition_failed"


@pytest.mark.parametrize("flag", ["--extra-vars", "--limit", "--check", "--inventory",
                                  "--force", "--revert"])
def test_unsupported_flag_is_rejected(lab, capsys, flag):
    """ORCH_UT_503: unsupported flags are rejected by name and nothing runs."""
    status, out = invoke(lab, capsys, "--host-xname", XNAME, "--playbook", pb(lab, "main"),
                         flag, "value")
    assert status == 1 and not calls(lab)
    assert flag in out[0]


def test_abbreviated_flag_is_not_accepted(lab, capsys):
    """ORCH_UT_504: an abbreviation of a flag is not a supported flag."""
    status, out = invoke(lab, capsys, "--host", XNAME, "--playbook", pb(lab, "main"))
    assert status == 1 and "--host" in out[0]


@pytest.mark.parametrize("extra", [["--host-xname", XNAME], ["--playbook", "x.yml"], ["--dry-run"]])
def test_list_hosts_stands_alone(lab, capsys, extra):
    """ORCH_UT_505: --list-hosts cannot be combined with any other option."""
    status, out = invoke(lab, capsys, "--list-hosts", *extra)
    assert status == 1 and "stands alone" in out[0]


def test_list_hosts_prints_targetable_nodes_only(lab, capsys):
    """ORCH_UT_506: the listing shows nodes known to SMD and the inventory and runs nothing."""
    status, out = invoke(lab, capsys, "--list-hosts")
    assert status == 0 and not calls(lab)
    assert out[0].split() == ["XNAME", "HOSTNAME", "ADMIN_ADDRESS", "GROUP"]
    assert out[1].split() == [XNAME, "nid0001", "192.0.2.11", "slurm_node_rhel_10_0_x86_64"]
    assert len(out) == 3 and "x1000c0s2b0n0" not in "\n".join(out)


@pytest.mark.parametrize("case", ["missing main", "missing test", "no ansible", "not in inventory",
                                  "not in smd", "openchami down"])
def test_each_unmet_precondition_stops_the_run(lab, capsys, monkeypatch, case):
    """ORCH_UT_507: every unmet precondition ends with precondition_failed and runs nothing."""
    main, test, target = pb(lab, "main"), pb(lab, "test"), XNAME
    if case == "missing main":
        main = pb(lab, "absent")
    elif case == "missing test":
        test = pb(lab, "absent")
    elif case == "no ansible":
        (lab.root / "venv" / "bin" / "ansible-playbook").unlink()
    elif case == "not in inventory":
        target = "x1000c0s2b0n0"
    elif case == "not in smd":
        lab.smd.pop(XNAME)
    else:
        def down(_settings):
            raise ap.PreconditionError("OpenCHAMI is unreachable")
        monkeypatch.setattr(ap, "load_smd_nodes", down)
    status, out = invoke(lab, capsys, "--host-xname", target, "--playbook", main, "--test", test)
    assert status == 1 and not calls(lab)
    assert json.loads(out[-1])["outcome"] == "precondition_failed"


def test_dry_run_checks_preconditions_and_runs_nothing(lab, capsys):
    """ORCH_UT_508: --dry-run prints the host and the commands and runs neither playbook."""
    status, out = invoke(lab, capsys, "--host-xname", XNAME, "--playbook", pb(lab, "main"),
                         "--test", pb(lab, "test"), "--dry-run")
    assert status == 0 and not calls(lab)
    text = "\n".join(out)
    assert "nid0001" in text and "main.yml" in text and "test.yml" in text
    status, _ = invoke(lab, capsys, "--host-xname", XNAME, "--playbook", pb(lab, "main"),
                       "--test", pb(lab, "absent"), "--dry-run")
    assert status == 1


def test_passing_test_reports_verified_path(lab, capsys):
    """ORCH_UT_509: both playbooks run and the result states one verified path."""
    status, out = invoke(lab, capsys, "--host-xname", XNAME, "--playbook", pb(lab, "main"),
                         "--test", pb(lab, "test"))
    result = json.loads(out[-1])
    assert status == 0 and result["outcome"] == "test_passed" and result["exit_status"] == 0
    assert result["test_requested"] and result["path_mtu_verified"]
    assert "Only one path" in result["detail"]
    assert len([line for line in calls(lab) if "yml" in line]) == 2


def test_no_test_reports_unverified_path(lab, capsys):
    """ORCH_UT_510: without --test the outcome is applied_no_test and the path is unverified."""
    status, out = invoke(lab, capsys, "--host-xname", XNAME, "--playbook", pb(lab, "main"))
    result = json.loads(out[-1])
    assert status == 3 and result["outcome"] == "applied_no_test"
    assert not result["test_requested"] and not result["path_mtu_verified"]
    assert "not verified" in result["detail"]


def test_failed_main_playbook_skips_the_test(lab, capsys):
    """ORCH_UT_511: a failed main playbook is main_playbook_failed and the test does not run."""
    status, out = invoke(lab, capsys, "--host-xname", XNAME, "--playbook", pb(lab, "fail"),
                         "--test", pb(lab, "test"))
    assert status == 4 and json.loads(out[-1])["outcome"] == "main_playbook_failed"
    assert len([line for line in calls(lab) if "yml" in line]) == 1


def test_main_playbook_that_plays_no_host_fails(lab, capsys):
    """ORCH_UT_512: success without any play on the host is not reported as success."""
    status, out = invoke(lab, capsys, "--host-xname", XNAME, "--playbook", pb(lab, "noplay"))
    assert status == 4 and "no play ran" in out[-1]


def test_failed_test_is_reported_and_not_reverted(lab, capsys):
    """ORCH_UT_513: a failed test is test_failed and nothing else runs afterwards."""
    status, out = invoke(lab, capsys, "--host-xname", XNAME, "--playbook", pb(lab, "main"),
                         "--test", pb(lab, "fail"))
    result = json.loads(out[-1])
    assert status == 5 and result["outcome"] == "test_failed" and not result["path_mtu_verified"]
    assert "not reverted" in result["detail"]


def test_unreachable_host_has_its_own_status(lab, capsys):
    """ORCH_UT_514: an unreachable host reports host_unreachable."""
    status, out = invoke(lab, capsys, "--host-xname", XNAME, "--playbook", pb(lab, "unreach"))
    assert status == 2 and json.loads(out[-1])["outcome"] == "host_unreachable"


def test_every_outcome_has_a_distinct_status():
    """ORCH_UT_515: six outcomes with six different exit statuses."""
    assert sorted(ap.OUTCOMES.values()) == [0, 1, 2, 3, 4, 5]


def test_vault_key_is_passed_by_path_and_never_printed(lab, capsys):
    """ORCH_UT_516: the Vault key file path reaches Ansible; its content appears nowhere."""
    _, out = invoke(lab, capsys, "--host-xname", XNAME, "--playbook", pb(lab, "main"))
    key_path = str(lab.root / "orchestrator" / "input" / "p1" / ".orchestrator_credentials_key")
    assert f"VAULT={key_path}" in calls(lab)
    assert "s3cr3t-key" not in "\n".join(out + calls(lab))


def test_access_token_retries_and_rejects_null():
    """ORCH_UT_517: a null token is retried and then reported as OpenCHAMI unreachable."""
    runs = []

    def fake_run(command, **_kwargs):
        runs.append(command)
        return SimpleNamespace(returncode=0, stdout="null\n")

    with pytest.raises(ap.PreconditionError, match="unreachable.*empty token"):
        ap.get_access_token(run=fake_run, attempts=3, sleep=lambda _s: None)
    assert len(runs) == 3
    good = SimpleNamespace(returncode=0, stdout="tok\n")
    assert ap.get_access_token(run=lambda *_a, **_k: good) == "tok"


def test_access_token_failure_from_missing_helper():
    """ORCH_UT_518: a helper that cannot be started is an unmet precondition."""
    def broken(*_args, **_kwargs):
        raise subprocess.TimeoutExpired("gen_access_token", 60)

    with pytest.raises(ap.PreconditionError):
        ap.get_access_token(run=broken, attempts=1)


def test_smd_nodes_take_service_tag_from_hardware_inventory():
    """ORCH_UT_519: only Node components count and the serial number is normalized."""
    smd = SimpleNamespace(
        components=lambda: [{"ID": XNAME, "Type": "Node"},
                            {"ID": "x1000c0s0b0", "Type": "NodeBMC"}],
        hardware_inventory=lambda: [
            {"ID": XNAME, "Type": "Node",
             "PopulatedFRU": {"NodeFRUInfo": {"SerialNumber": " tag0001 "}}}])
    assert ap.read_smd_nodes(smd) == {XNAME: "TAG0001"}


def test_environment_file_is_authoritative_for_omnia_variables(tmp_path):
    """ORCH_UT_520: like omnia.sh, the env file wins and the caller cannot redirect paths."""
    env_file = tmp_path / "omnia.env"
    env_file.write_text(textwrap.dedent("""\
        OMNIA_DATA_PATH=/data/omnia
        export SYSTEM_HOSTNAME="head"   # quoted
        SYSTEM_DOMAIN_NAME=lab.test
        """), encoding="utf-8")
    caller = {"OMNIA_DATA_PATH": "/evil", "ORCHESTRATOR_DATA_PATH": "/evil/o",
              "SYSTEM_DOMAIN_NAME": "evil.test", "OMNIA_ENV_FILE": "/evil/env", "HOME": "/h"}
    settings = ap.Settings.from_env(caller, str(env_file))
    assert settings.openchami_url == "https://head.lab.test:8443"
    assert settings.orchestrator_data_path == "/data/omnia/orchestrator"
    assert settings.env["HOME"] == "/h"


def test_ansible_playbook_is_taken_from_the_venv_only(lab, capsys):
    """ORCH_UT_521: an ansible-playbook found on PATH is not used."""
    stub = lab.root / "venv" / "bin" / "ansible-playbook"
    elsewhere = lab.root / "elsewhere"
    elsewhere.mkdir()
    stub.rename(elsewhere / "ansible-playbook")
    lab.env["PATH"] = f"{elsewhere}:/usr/bin"
    status, out = invoke(lab, capsys, "--host-xname", XNAME, "--playbook", pb(lab, "main"))
    assert status == 1 and "OIM virtual environment" in out[0] and not calls(lab)


def test_symlinked_inventory_is_rejected(lab, capsys):
    """ORCH_UT_522: the inventory must be a regular file, not a symbolic link."""
    inventory = lab.root / "orchestrator" / "output" / "p1" / "orchestrator_inventory.yml"
    real = lab.root / "real.yml"
    inventory.rename(real)
    inventory.symlink_to(real)
    status, out = invoke(lab, capsys, "--list-hosts")
    assert status == 1 and "not a regular file" in out[0]


def test_writable_inputs_and_unsafe_names_are_rejected(lab, capsys):
    """ORCH_UT_523: group-writable inventory, a symlinked venv and a bad project name fail."""
    inventory = lab.root / "orchestrator" / "output" / "p1" / "orchestrator_inventory.yml"
    inventory.chmod(0o664)
    assert invoke(lab, capsys, "--list-hosts")[0] == 1
    inventory.chmod(0o644)
    (lab.root / "venv2").symlink_to(lab.root / "venv")
    linked = dict_lab(lab, OMNIA_VENV_PATH=str(lab.root / "venv2"))
    status, out = invoke(linked, capsys, "--list-hosts")
    assert status == 1 and "symbolic link" in out[0]
    status, out = invoke(dict_lab(lab, OMNIA_PROJECT_NAME="../x"), capsys, "--list-hosts")
    assert status == 1 and "OMNIA_PROJECT_NAME" in out[0]


def dict_lab(lab, **changes):
    """Return a copy of the lab with changed environment variables."""
    return SimpleNamespace(**{**vars(lab), "env": {**lab.env, **changes}})


def test_vault_key_must_be_private(lab, capsys):
    """ORCH_UT_524: a Vault key readable by group or others stops the run."""
    lab.key.chmod(0o644)
    status, out = invoke(lab, capsys, "--host-xname", XNAME, "--playbook", pb(lab, "main"))
    assert status == 1 and "0600" in out[0] and not calls(lab)


def test_token_never_appears_in_openchami_errors(monkeypatch):
    """ORCH_UT_525: an OpenCHAMI error that echoes the token is scrubbed."""
    def refuse(*_args, **_kwargs):
        raise ap.OpenChamiError("rejected bearer TOK123")

    monkeypatch.setattr(ap, "get_access_token", lambda: "TOK123")
    monkeypatch.setattr(ap, "OpenChamiClient", refuse)
    with pytest.raises(ap.PreconditionError) as caught:
        ap.load_smd_nodes(ap.Settings({"SYSTEM_HOSTNAME": "oim", "SYSTEM_DOMAIN_NAME": "x.test"}))
    assert "TOK123" not in str(caught.value) and "***" in str(caught.value)


def test_inventory_host_with_pattern_characters_is_skipped_and_reported(lab, capsys):
    """ORCH_UT_526: a host name that could widen --limit is never targetable."""
    inventory = lab.root / "orchestrator" / "output" / "p1" / "orchestrator_inventory.yml"
    inventory.write_text(INVENTORY + "        'nid0003:nid0001': {ansible_host: 192.0.2.13,"
                         " service_tag: TAG0099}\n", encoding="utf-8")
    status, out = invoke(lab, capsys, "--list-hosts")
    assert status == 0 and "warning" in out[0] and "nid0003:nid0001" in out[0]
    assert "nid0003" not in "\n".join(out[1:])


def test_flag_with_equals_sign_is_rejected_by_name(lab, capsys):
    """ORCH_UT_527: an unsupported flag in --flag=value form is named without its value."""
    status, out = invoke(lab, capsys, "--host-xname", XNAME, "--playbook", pb(lab, "main"),
                         "--extra-vars=password=hunter2")
    assert status == 1 and "--extra-vars" in out[0] and "hunter2" not in "\n".join(out)
