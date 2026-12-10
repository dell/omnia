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

"""Unit tests for the kube_vip control-plane fallback in input validation.

Multi-subnet clusters have no floating VIP, so the orchestrator inventory
carries a blank kube_vip_group address. Validation must then use the first
SSH-reachable service_kube_control_plane_* host, preferring the primary
(service_kube_control_plane_first_*) group.

Telemetry and repo_manager both define ansible.module_utils.input_validation,
so run this file in its own pytest process.
"""

import logging
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
import ansible.module_utils

MODULE_UTILS = (
    Path(__file__).resolve().parents[3] / "src" / "telemetry" / "plugins" / "module_utils"
)
if str(MODULE_UTILS) not in ansible.module_utils.__path__:
    ansible.module_utils.__path__.insert(0, str(MODULE_UTILS))

# pylint: disable=wrong-import-position,import-error,no-name-in-module,protected-access
from ansible.module_utils.input_validation.validators import (  # noqa: E402
    telemetry_validation as tv,
)

LOGGER = logging.getLogger("test_kube_vip_control_plane_fallback")
PRIMARY = "service_kube_control_plane_first_rhel_10_2_x86_64"
SECONDARY = "service_kube_control_plane_rhel_10_2_x86_64"
WORKERS = "service_kube_node_rhel_10_2_x86_64"


def _inventory(kube_vip=None, primary=None, secondary=None):
    """Build an orchestrator-style inventory.

    kube_vip=None omits kube_vip_group; "" writes it with a blank address.
    """
    children = {}
    if kube_vip is not None:
        children["kube_vip_group"] = {
            "hosts": {"kube-vip": {"ansible_host": kube_vip, "ansible_user": "root"}}
        }
    if primary:
        children[PRIMARY] = {"hosts": {f"m{i}": {"ansible_host": ip}
                                       for i, ip in enumerate(primary)}}
    if secondary:
        children[SECONDARY] = {"hosts": {f"s{i}": {"ansible_host": ip}
                                         for i, ip in enumerate(secondary)}}
    children[WORKERS] = {"hosts": {"w0": {"ansible_host": "10.0.9.1"}}}
    return {"all": {"children": children}}


@pytest.fixture(name="ssh")
def fixture_ssh(monkeypatch):
    """Replace the SSH probe; hosts in ``up`` answer, the rest do not."""
    state = SimpleNamespace(up=set(), probed=[])

    def _probe(host):
        state.probed.append(host)
        return SimpleNamespace(returncode=0 if host in state.up else 255)

    monkeypatch.setattr(tv, "_check_ssh_reachability", _probe)
    return state


def test_vip_address_wins_without_probing(ssh):
    """TEL_UT_203: A set kube_vip_group address is used as-is."""
    vip, _ = tv._resolve_kube_vip(
        _inventory("10.0.0.10", primary=["10.0.1.1"]), LOGGER
    )
    assert vip == "10.0.0.10"
    assert not ssh.probed


@pytest.mark.parametrize("kube_vip", ["", None], ids=["blank-address", "no-group"])
def test_primary_control_plane_used(ssh, kube_vip):
    """TEL_UT_204: Blank or missing VIP selects the primary control plane."""
    ssh.up = {"10.0.1.1", "10.0.2.1"}
    vip, _ = tv._resolve_kube_vip(
        _inventory(kube_vip, primary=["10.0.1.1"], secondary=["10.0.2.1"]), LOGGER
    )
    assert vip == "10.0.1.1"
    assert ssh.probed == ["10.0.1.1"]


def test_chain_skips_unreachable_primary(ssh):
    """TEL_UT_205: A down primary falls through to the next control plane."""
    ssh.up = {"10.0.3.1"}
    vip, _ = tv._resolve_kube_vip(
        _inventory("", primary=["10.0.1.1"], secondary=["10.0.2.1", "10.0.3.1"]),
        LOGGER,
    )
    assert vip == "10.0.3.1"
    assert ssh.probed == ["10.0.1.1", "10.0.2.1", "10.0.3.1"]


def test_primary_group_ordered_first(ssh):
    """TEL_UT_206: The primary group is tried before others regardless of key order."""
    inventory = {"all": {"children": {
        "kube_vip_group": {"hosts": {"kube-vip": {"ansible_host": ""}}},
        SECONDARY: {"hosts": {"s0": {"ansible_host": "10.0.2.1"}}},
        PRIMARY: {"hosts": {"m0": {"ansible_host": "10.0.1.1"}}},
    }}}
    assert tv._control_plane_candidates(inventory["all"]["children"]) == [
        "10.0.1.1", "10.0.2.1",
    ]
    ssh.up = {"10.0.1.1", "10.0.2.1"}
    assert tv._resolve_kube_vip(inventory, LOGGER)[0] == "10.0.1.1"

    # A node listed in a secondary group first still keeps primary priority.
    inventory["all"]["children"][SECONDARY]["hosts"] = {
        "s0": {"ansible_host": "10.0.2.1"}, "s1": {"ansible_host": "10.0.1.1"},
    }
    assert tv._control_plane_candidates(inventory["all"]["children"]) == [
        "10.0.1.1", "10.0.2.1",
    ]


def test_none_reachable_returns_first_candidate(ssh):
    """TEL_UT_207: With no reachable control plane, the first is reported."""
    vip, _ = tv._resolve_kube_vip(
        _inventory("", primary=["10.0.1.1"], secondary=["10.0.2.1"]), LOGGER
    )
    assert vip == "10.0.1.1"
    assert ssh.probed == ["10.0.1.1", "10.0.2.1"]


def test_no_control_planes_stays_blank(ssh):
    """TEL_UT_208: No control-plane groups leaves kube_vip blank."""
    vip, _ = tv._resolve_kube_vip(_inventory(""), LOGGER)
    assert vip == ""
    assert not ssh.probed


def test_probe_errors_are_tolerated(monkeypatch):
    """TEL_UT_209: A probe exception moves on to the next candidate."""
    def _probe(host):
        if host == "10.0.1.1":
            raise subprocess.TimeoutExpired(cmd="ssh", timeout=15)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(tv, "_check_ssh_reachability", _probe)
    vip, _ = tv._resolve_kube_vip(
        _inventory("", primary=["10.0.1.1"], secondary=["10.0.2.1"]), LOGGER
    )
    assert vip == "10.0.2.1"


def test_invalid_addresses_not_probed(ssh):
    """TEL_UT_210: Non-IPv4 candidates are skipped, never passed to SSH."""
    ssh.up = {"10.0.2.1"}
    vip, _ = tv._resolve_kube_vip(
        _inventory("", primary=["-oProxyCommand=x"], secondary=["10.0.2.1"]), LOGGER
    )
    assert vip == "10.0.2.1"
    assert ssh.probed == ["10.0.2.1"]
