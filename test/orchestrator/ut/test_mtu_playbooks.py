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

"""Unit tests for the MTU and MTU test playbooks (ER-ORCH-016 Phase 2, FR-2.1 to FR-2.3).

The playbooks run with the local connection against stub ``ip``, ``nmcli`` and ``ping``
commands that keep their state in a JSON file, so no node or network is needed. The run
tests are skipped when ansible-playbook is not installed.
"""

import configparser
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

PLAYBOOKS = Path(__file__).resolve().parents[3] / "src" / "orchestrator" / "playbooks" / "mtu"
SET_MTU = PLAYBOOKS / "set_mtu_9000.yml"
TEST_PATH = PLAYBOOKS / "test_mtu_path.yml"
ANSIBLE = shutil.which("ansible-playbook") or str(Path(sys.executable).parent / "ansible-playbook")
MAC = "aa:bb:cc:00:00:01"
ADMIN = "192.0.2.10"
STUB = """#!/usr/bin/env python3
import json, os, sys
name, args, path = os.path.basename(sys.argv[0]), sys.argv[1:], os.environ["STUB_STATE"]
st = json.load(open(path))
st["calls"].append([name] + args)
def link(ifname):
    return next(item for item in st["links"] if item["ifname"] == ifname)
code = 0
if name == "ip":
    if args[:4] == ["-details", "-json", "addr", "show"]:
        print(json.dumps(st["links"]))
    elif args[:3] == ["-json", "link", "show"]:
        print(json.dumps([link(args[4])]))
    elif args[:3] == ["link", "set", "dev"]:
        if st["reject_mtu"]:
            print("RTNETLINK answers: Invalid argument", file=sys.stderr)
            code = 2
        else:
            link(args[3])["mtu"] = int(args[5])
elif name == "nmcli":
    if args[:2] == ["--get-values", "GENERAL.CON-UUID"]:
        print(st["uuid"].get(args[4], ""))
    elif args[:2] == ["--get-values", "802-3-ethernet.mtu"]:
        print(st["profile_mtu"][args[5]])
    elif args[:2] == ["connection", "modify"]:
        st["profile_mtu"][args[3]] = args[5]
    elif args[:2] == ["device", "reapply"] and st["reapply_carries"]:
        link(args[2])["mtu"] = int(st["profile_mtu"][st["uuid"][args[2]]])
elif name == "ping":
    code = st["ping_rc"]
json.dump(st, open(path, "w"))
sys.exit(code)
"""
SYSTEM_TOOLS = ("sh", "bash", "mkdir", "rm", "chmod", "sleep", "cat", "dirname", "basename",
                "uname", "id", "env", "touch", "mv", "cp", "ls", "sed", "tr", "date", "readlink",
                "mktemp")
needs_ansible = pytest.mark.skipif(not os.path.exists(ANSIBLE), reason="ansible-playbook missing")


def nic(ifname, mac=MAC, address=None, **extra):
    """Describe one interface the way ``ip -details -json addr show`` does."""
    item = {"ifname": ifname, "link_type": "ether", "address": mac, "mtu": 1500,
            "addr_info": [{"family": "inet", "local": address}] if address else []}
    item.update(extra)
    return item


ADMIN_NIC = nic("eth0", "aa:bb:cc:00:00:00", ADMIN)


class Node:
    """A node simulated by stub commands, with an ansible-playbook runner."""

    def __init__(self, tmp_path, links, **state):
        self.dir = tmp_path
        self.state_file = tmp_path / "state.json"
        self.state = {"links": links, "uuid": {"eth1": "uuid-1"}, "profile_mtu": {"uuid-1": "auto"},
                      "reapply_carries": True, "reject_mtu": False, "ping_rc": 0, "calls": []}
        self.state.update(state)
        self.save()
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        (self.bin / "stub.py").write_text(STUB, encoding="utf-8")
        (self.bin / "stub.py").chmod(0o755)
        for tool in ("ip", "nmcli", "ping"):
            (self.bin / tool).symlink_to("stub.py")
        (self.bin / "python3").symlink_to(sys.executable)
        for tool in SYSTEM_TOOLS:
            if shutil.which(tool):
                (self.bin / tool).symlink_to(shutil.which(tool))
        (tmp_path / "hosts").write_text(f"nid0001 ansible_connection=local ansible_host={ADMIN}\n",
                                        encoding="utf-8")

    def save(self):
        """Write the simulated state."""
        self.state_file.write_text(json.dumps(self.state), encoding="utf-8")

    def load(self):
        """Read the simulated state back."""
        return json.loads(self.state_file.read_text(encoding="utf-8"))

    def mtu(self, ifname="eth1"):
        """Return the runtime MTU of an interface."""
        return next(item for item in self.load()["links"] if item["ifname"] == ifname)["mtu"]

    def commands(self, tool, verb):
        """Return the logged calls of a tool that start with a verb."""
        return [call for call in self.load()["calls"] if call[0] == tool and verb in call[1:3]]

    def run(self, playbook, *extra, tools=("ip", "nmcli", "ping")):
        """Run a playbook; return the exit status and its output."""
        for tool in {"ip", "nmcli", "ping"} - set(tools):
            (self.bin / tool).unlink()
        env = {"PATH": str(self.bin), "STUB_STATE": str(self.state_file), "HOME": str(self.dir),
               "ANSIBLE_INTERPRETER_PYTHON": sys.executable, "ANSIBLE_NOCOLOR": "1",
               "ANSIBLE_LOCALHOST_WARNING": "false", "ANSIBLE_LOG_PATH": str(self.dir / "a.log")}
        result = subprocess.run(
            [ANSIBLE, "-i", str(self.dir / "hosts"), str(playbook),
             "-e", f"mtu_interface_mac={MAC}", *extra],
            env=env, capture_output=True, text=True, check=False, timeout=120)
        return result.returncode, result.stdout


def secondary():
    """Interfaces of a node with an admin interface and one secondary physical interface."""
    return [ADMIN_NIC, nic("eth1", MAC, "198.51.100.5")]


@pytest.fixture(name="node")
def node_fixture(tmp_path):
    """A node with eth0 as admin interface and eth1 as a secondary physical interface."""
    return Node(tmp_path, secondary())


@pytest.mark.parametrize("playbook", [SET_MTU, TEST_PATH])
def test_playbooks_use_fqcn_and_hardcode_their_values(playbook):
    """ORCH_UT_530: every task uses a fully qualified module and the values are in the file."""
    text = playbook.read_text(encoding="utf-8")
    tasks = yaml.safe_load(text)[0]["tasks"]
    modules = [key for task in tasks for key in task if key.startswith("ansible.")]
    assert len(modules) == len(tasks)
    assert all(key.startswith("ansible.builtin.") for key in modules)
    assert ("mtu_value: 9000" in text) or ("mtu_payload_bytes: 8972" in text)


def test_direct_run_configuration_verifies_ssh_host_keys():
    """ORCH_UT_542: running the playbooks directly keeps SSH host-key checking enabled."""
    config = configparser.ConfigParser()
    config.read(PLAYBOOKS / "ansible.cfg", encoding="utf-8")
    assert config["defaults"].getboolean("host_key_checking") is True


@needs_ansible
def test_mtu_is_set_and_a_second_run_changes_nothing(node):
    """ORCH_UT_531: the interface ends at 9000 and a repeated run changes nothing."""
    status, out = node.run(SET_MTU)
    assert status == 0, out
    assert node.mtu() == 9000 and node.load()["profile_mtu"]["uuid-1"] == "9000"
    assert node.mtu("eth0") == 1500
    before = len(node.commands("nmcli", "modify"))
    status, out = node.run(SET_MTU)
    assert status == 0 and "changed=0" in out
    assert len(node.commands("nmcli", "modify")) == before


@needs_ansible
def test_admin_interface_is_refused_and_unchanged(tmp_path):
    """ORCH_UT_532: the interface that carries the admin address is protected (AC-004)."""
    node = Node(tmp_path, [nic("eth1", MAC, ADMIN)])
    status, out = node.run(SET_MTU)
    assert status != 0 and "protected" in out
    assert node.mtu() == 1500 and not node.commands("nmcli", "modify")


def _kind(name):
    """Return the ``linkinfo`` of a virtual interface kind."""
    return {"info_kind": name}


UNSUPPORTED = {
    "infiniband": ([ADMIN_NIC, nic("ib0", MAC, link_type="infiniband")], "InfiniBand"),
    "vlan": ([ADMIN_NIC, nic("eth1.5", MAC, linkinfo=_kind("vlan"), link="eth0")],
             "a VLAN sub-interface"),
    "bond": ([ADMIN_NIC, nic("bond0", MAC, linkinfo=_kind("bond"))], "a bond"),
    "bridge": ([ADMIN_NIC, nic("br0", MAC, linkinfo=_kind("bridge"))], "a bridge"),
    "bond member": ([ADMIN_NIC, nic("eth1", MAC, master="bond0",
                                    linkinfo={"info_slave_kind": "bond"}),
                     nic("bond0", MAC, linkinfo=_kind("bond"))], "member of bond"),
    "vlan parent": ([ADMIN_NIC, nic("eth1", MAC),
                     nic("eth1.5", MAC, linkinfo=_kind("vlan"), link="eth1")], "parent of a VLAN"),
}


@needs_ansible
@pytest.mark.parametrize("kind", UNSUPPORTED)
def test_unsupported_interface_types_are_refused(tmp_path, kind):
    """ORCH_UT_533: each unsupported type fails with a message naming it; nothing changes."""
    links, message = UNSUPPORTED[kind]
    node = Node(tmp_path, links)
    status, out = node.run(SET_MTU)
    assert status != 0 and message in out
    assert not node.commands("nmcli", "modify") and not node.commands("ip", "set")


@needs_ansible
def test_unknown_mac_fails_and_names_it(node):
    """ORCH_UT_534: a MAC address that is not on the host fails and changes nothing."""
    status, out = node.run(SET_MTU, "-e", "mtu_interface_mac=aa:bb:cc:ff:ff:ff")
    assert status != 0 and "aa:bb:cc:ff:ff:ff" in out and not node.commands("nmcli", "modify")


@needs_ansible
def test_missing_nmcli_fails_before_any_change(node):
    """ORCH_UT_535: a host without nmcli is refused before any command runs."""
    status, out = node.run(SET_MTU, tools=("ip", "ping"))
    assert status != 0 and "nmcli" in out and node.load()["calls"] == []


@needs_ansible
def test_unedited_playbook_asks_for_the_mac(node):
    """ORCH_UT_536: the shipped playbook has no MAC address and says so."""
    status, out = node.run(SET_MTU, "-e", "mtu_interface_mac=")
    assert status != 0 and "Set mtu_interface_mac" in out


@needs_ansible
def test_device_level_fallback_when_reapply_does_not_carry_the_mtu(tmp_path):
    """ORCH_UT_537: the MTU is set on the device when the live reapply does not carry it."""
    node = Node(tmp_path, secondary(), reapply_carries=False)
    status, out = node.run(SET_MTU)
    assert status == 0, out
    assert node.mtu() == 9000 and node.commands("ip", "set")


@needs_ansible
def test_rejected_mtu_stops_and_does_not_restore(tmp_path):
    """ORCH_UT_538: a driver that rejects the MTU fails the play, naming the interface."""
    node = Node(tmp_path, secondary(), reapply_carries=False, reject_mtu=True)
    status, out = node.run(SET_MTU)
    assert status != 0 and "eth1 did not take MTU 9000" in out and "not restored" in out
    assert node.load()["profile_mtu"]["uuid-1"] == "9000" and node.mtu() == 1500


@needs_ansible
def test_ping_is_dont_fragment_from_the_changed_interface(node):
    """ORCH_UT_539: one don't-fragment 8972-byte ping leaves through the changed interface."""
    status, out = node.run(TEST_PATH, "-e", "mtu_probe_target=198.51.100.1")
    assert status == 0, out
    ping = node.commands("ping", "-4")[0]
    assert ping[1:] == ["-4", "-c", "1", "-W", "5", "-M", "do", "-s", "8972", "-I", "eth1",
                        "198.51.100.1"]


@needs_ansible
def test_unanswered_ping_fails_the_test(tmp_path):
    """ORCH_UT_540: a path limited to a smaller MTU gets no answer and the test fails."""
    node = Node(tmp_path, secondary(), ping_rc=1)
    status, out = node.run(TEST_PATH, "-e", "mtu_probe_target=198.51.100.1")
    assert status != 0 and "No answer from 198.51.100.1" in out


@needs_ansible
def test_interface_without_ipv4_address_fails_the_test(tmp_path):
    """ORCH_UT_541: the ping cannot be sent from an interface without an IPv4 address."""
    node = Node(tmp_path, [ADMIN_NIC, nic("eth1", MAC)])
    status, out = node.run(TEST_PATH, "-e", "mtu_probe_target=198.51.100.1")
    assert status != 0 and "cannot be sent" in out and not node.commands("ping", "-4")
