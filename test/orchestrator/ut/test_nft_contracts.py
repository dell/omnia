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

"""Unit contracts for Orchestrator NFT configuration and recap parsing."""

import pytest
from library.functions.nft_func import (
    persistent_changed_count,
    resolve_nft_thresholds,
)


def _threshold_config(**overrides):
    values = {
        "precheck": 60,
        "prepare": 300,
        "provision": 1800,
        "cleanup": 180,
    }
    values.update(overrides)
    return {"nft_performance_threshold_seconds": values}


def test_nft_thresholds_accept_complete_positive_integer_mapping():
    """ORCH_UT_030: Complete positive lifecycle thresholds are accepted."""
    assert resolve_nft_thresholds(_threshold_config())["provision"] == 1800


def test_nft_thresholds_reject_missing_lifecycle():
    """ORCH_UT_031: Missing lifecycle thresholds fail closed."""
    config = _threshold_config()
    del config["nft_performance_threshold_seconds"]["cleanup"]

    with pytest.raises(ValueError, match="missing: cleanup"):
        resolve_nft_thresholds(config)


@pytest.mark.parametrize("invalid", [True, 0, -1, 2.5, "60"])
def test_nft_thresholds_reject_invalid_values(invalid):
    """ORCH_UT_032: Non-positive or non-integer thresholds are rejected."""
    with pytest.raises(TypeError, match="precheck must be a positive integer"):
        resolve_nft_thresholds(_threshold_config(precheck=invalid))


def test_persistent_change_count_excludes_inventory_only_change():
    """ORCH_UT_033: In-memory inventory updates are excluded from the recap."""
    output = """
TASK [orchestrator_setup : Create OIM host group] *****************************
changed: [localhost]
TASK [prepare : Inspect state] ************************************************
ok: [localhost]
localhost : ok=2 changed=1 unreachable=0 failed=0 skipped=0 rescued=0 ignored=0
oim : ok=1 changed=0 unreachable=0 failed=0 skipped=0 rescued=0 ignored=0
"""
    assert persistent_changed_count(output) == 0


def test_persistent_change_count_requires_ansible_recap():
    """ORCH_UT_034: Missing recap evidence cannot prove idempotency."""
    with pytest.raises(ValueError, match="no changed= recap"):
        persistent_changed_count("playbook output unavailable")


def test_no_log_scan_flags_credential_tasks_without_no_log():
    """ORCH_UT_683: TC-NFT-007 flags join, password, secret and token values that lack no_log."""
    from library.functions import multi_subnet_nft_func as nft  # pylint: disable=import-outside-toplevel
    tasks = "\n".join([
        "- name: Join worker", "  ansible.builtin.command: kubeadm join --token abc",
        "- name: Set db password", "  ansible.builtin.set_fact:", "    pw: \"{{ vault_db_password }}\"",
        "- name: Call API", "  ansible.builtin.uri:", "    headers:",
        "      Authorization: \"Bearer {{ openchami_access_token }}\"",
        "- name: Write key", "  ansible.builtin.lineinfile:",
        "    line: \"{{ lookup('password', '/dev/null length=32') }}\"",
        "- name: Refresh token", "  ansible.builtin.command: gen_access_token",
        "  register: retry_token_result",
        "- name: Check tokensmith", "  ansible.builtin.command: systemctl is-active tokensmith",
        "  register: tokensmith_status",
        "- name: Use secret", "  ansible.builtin.debug:", "    msg: \"{{ api_secret }}\"", "  no_log: true",
        "- name: Describe only", "  ansible.builtin.debug:",
        "    msg: \"{{ k8s_bootstrap_token_ttl }} {{ ssh_private_key_path }} {{ token_fail_msg }}\"",
    ])
    violations, allowed = nft._no_log_violations("roles/x/tasks/main.yml", tasks)  # pylint: disable=protected-access
    names = [v.split("'")[1] for v in violations]
    assert names == ["Join worker", "Set db password", "Call API", "Write key", "Refresh token"]
    assert allowed == 0


def test_no_log_scan_honours_reviewed_allow_list():
    """ORCH_UT_684: a reviewed task passing its credential to a no_log parameter is not flagged."""
    from library.functions import multi_subnet_nft_func as nft  # pylint: disable=import-outside-toplevel
    task = ("- name: Set boot option from pxe\n  dellemc.openmanage.idrac_boot:\n"
            "    idrac_password: \"{{ bmc_password }}\"\n")
    result = nft._no_log_violations("roles/idrac_pxe_boot/tasks/main.yml", task)  # pylint: disable=protected-access
    assert result == ([], 1)
    violations, _ = nft._no_log_violations("roles/other/tasks/main.yml", task)  # pylint: disable=protected-access
    assert len(violations) == 1
