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

"""Contracts for the SMD group handling of flexible groups (issues 2324 and 2343).

2324: a standalone ``manage-functional-group add`` must add the targeted nodes to the
shared SMD groups (ssh, chrony, ...) and must not replace the members it does not know.
2343: SMD lowercases group labels, so the reconciler matches labels in lowercase and a
flexible group name with an uppercase letter is rejected by validation.
"""

# pylint: disable=wrong-import-position,missing-function-docstring,redefined-outer-name

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

SRC_DIR = Path(__file__).resolve().parents[3] / "src" / "orchestrator"
_PLUGIN_ROOT = str(SRC_DIR / "plugins")
if _PLUGIN_ROOT not in sys.path:
    sys.path.insert(0, _PLUGIN_ROOT)

from module_utils.openchami.reconciler import OpenChamiReconciler  # noqa: E402
from module_utils.orchestrator_validation.messages import orchestrator_messages as msg  # noqa: E402


class FakeSMD:
    """SMD double that records the calls and applies them like the real service."""

    def __init__(self, groups):
        self._groups = {g["label"]: list(g["members"]["ids"]) for g in groups}
        self.calls = []

    def groups(self):
        return [{"label": k, "members": {"ids": list(v)}} for k, v in self._groups.items()]

    def create_group(self, payload):
        self.calls.append(("create", payload["label"], list(payload["members"]["ids"])))
        self._groups[payload["label"]] = list(payload["members"]["ids"])

    def add_group_member(self, label, xname):
        self.calls.append(("add", label, xname))
        if xname in self._groups[label]:
            return False
        self._groups[label].append(xname)
        return True

    def set_group_members(self, label, xnames):
        self.calls.append(("set", label, list(xnames)))
        self._groups[label] = list(xnames)


def reconciler(smd):
    instance = object.__new__(OpenChamiReconciler)
    instance.smd = smd
    return instance


def group(label, *members):
    return {"label": label, "members": {"ids": list(members)}}


# --- 2324: the reconciler adds members and never removes any -------------------


def test_add_group_members_keeps_the_existing_members():
    smd = FakeSMD([group("ssh", "n1", "n2")])
    result = reconciler(smd).add_group_members([group("ssh", "n3")])
    assert smd._groups["ssh"] == ["n1", "n2", "n3"]
    assert result == {"changed": True, "created": [], "added": {"ssh": ["n3"]}, "unchanged": []}
    assert not [call for call in smd.calls if call[0] == "set"]


def test_add_group_members_twice_changes_nothing():
    smd = FakeSMD([group("ssh", "n1", "n2")])
    reconciler(smd).add_group_members([group("ssh", "n3")])
    calls_after_first_run = len(smd.calls)
    result = reconciler(smd).add_group_members([group("ssh", "n3")])
    assert result["changed"] is False and result["unchanged"] == ["ssh"]
    assert len(smd.calls) == calls_after_first_run


def test_add_group_members_creates_a_missing_group_with_the_members():
    smd = FakeSMD([])
    result = reconciler(smd).add_group_members([group("chrony", "n3")])
    assert smd._groups["chrony"] == ["n3"]
    assert result["created"] == ["chrony"] and result["changed"] is True


# --- 2343: SMD stores labels in lowercase ---------------------------------------


def test_reconcile_matches_a_mixed_case_label_to_the_lowercase_group():
    smd = FakeSMD([group("fg_web_rhel_10_2_x86_64", "n1")])
    result = reconciler(smd).reconcile_groups([group("fg_Web_rhel_10_2_x86_64", "n1")])
    assert result["unchanged"] == ["fg_web_rhel_10_2_x86_64"]
    assert not smd.calls


def test_case_variant_labels_fail_as_one_duplicate_group():
    smd = FakeSMD([])
    desired = [group("fg_web_rhel_10_2_x86_64", "n1"), group("fg_Web_rhel_10_2_x86_64", "n2")]
    with pytest.raises(ValueError, match="same group as 'fg_web_rhel_10_2_x86_64'"):
        reconciler(smd).reconcile_groups(desired)
    assert not smd.calls


def test_validation_message_tells_that_the_name_must_be_lowercase():
    text = msg.pxe_mapping_flexible_group_name_rule_msg("fg_Web_rhel_10_2_x86_64", 3)
    assert "fg_Web_rhel_10_2_x86_64" in text and "row 3" in text and "lowercase" in text


# --- 2324: the real task file, run through ansible-playbook ---------------------

STUB_MODULE = '''\
import json
import os

from ansible.module_utils.basic import AnsibleModule


def main():
    module = AnsibleModule(argument_spec={
        "action": {"type": "str"}, "cluster_uri": {"type": "str"},
        "access_token": {"type": "str", "no_log": True}, "ca_cert": {"type": "path"},
        "smd_groups": {"type": "list", "elements": "dict"},
    })
    with open(os.environ["SMD_STUB_OUT"], "w", encoding="utf-8") as out:
        json.dump({"action": module.params["action"], "smd_groups": module.params["smd_groups"]}, out)
    module.exit_json(changed=True)


main()
'''

PLAYBOOK = {
    "hosts": "localhost",
    "connection": "local",
    "gather_facts": False,
    "vars": {
        "openchami_api_uri": "https://oim:8443",
        "cluster_env_key": "KEY",
        "ochami_env": {"KEY": "token"},
        "common_group_name": "ssh",
        "target_fg_names": ["fg_web_rhel_10_2_x86_64"],
    },
    "tasks": [
        # hostvars only holds facts, so the values the task reads from it are set as facts
        {"ansible.builtin.set_fact": {
            "openchami_ca_cert_path": "/tmp/ca.pem",
            "read_mapping_file": {"dict": {
                "aa": {"FUNCTIONAL_GROUP_NAME": "slurm_control_node_x86_64", "XNAME": "x1000c0s0b0n0"},
                "bb": {"FUNCTIONAL_GROUP_NAME": "slurm_node_x86_64", "XNAME": "x1000c0s1b0n0"},
                "cc": {"FUNCTIONAL_GROUP_NAME": "fg_web_rhel_10_2_x86_64", "XNAME": "x1000c0s2b0n0"},
            }},
        }},
        {"ansible.builtin.include_tasks": str(SRC_DIR / "roles/provision_common/tasks/create_smd_group_common.yml")},
    ],
}


def run_common_group_task(tmp_path, extra_vars):
    library = tmp_path / "library"
    library.mkdir()
    (library / "openchami_reconcile.py").write_text(STUB_MODULE, encoding="utf-8")
    playbook = tmp_path / "run.yml"
    playbook.write_text(yaml.safe_dump([PLAYBOOK]), encoding="utf-8")
    out = tmp_path / "out.json"
    env = dict(os.environ, ANSIBLE_LIBRARY=str(library), ANSIBLE_LOG_PATH=os.devnull, SMD_STUB_OUT=str(out))
    command = ["ansible-playbook", str(playbook), "-e", json.dumps(extra_vars)]
    proc = subprocess.run(command, env=env, capture_output=True, text=True, check=False, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(out.read_text(encoding="utf-8"))


needs_ansible = pytest.mark.skipif(shutil.which("ansible-playbook") is None, reason="ansible-playbook not installed")


@needs_ansible
def test_standalone_add_appends_only_the_targeted_nodes(tmp_path):
    result = run_common_group_task(tmp_path, {"smd_common_group_mode": "append"})
    assert result["action"] == "add_group_members"
    assert result["smd_groups"][0]["members"]["ids"] == ["x1000c0s2b0n0"]


@needs_ansible
def test_provision_flow_still_replaces_with_every_registered_category(tmp_path):
    registered = ["slurm_control_node_x86_64", "slurm_node_x86_64", "fg_web_rhel_10_2_x86_64"]
    result = run_common_group_task(tmp_path, {"registered_fg_names": registered})
    assert result["action"] == "reconcile_groups"
    assert result["smd_groups"][0]["members"]["ids"] == sorted(
        ["x1000c0s0b0n0", "x1000c0s1b0n0", "x1000c0s2b0n0"]
    )


def test_manage_functional_group_uses_the_append_mode():
    playbook = yaml.safe_load((SRC_DIR / "playbooks/functional_groups/manage_functional_group.yml").read_text(encoding="utf-8"))
    assert playbook[0]["vars"]["smd_common_group_mode"] == "append"
