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

# pylint: disable=line-too-long,dangerous-default-value,unused-argument
"""Unit tests of the flat-mode FVT checks (ER-ORCH-012, TC-FVT-007 and TC-FVT-011).

Story: ER-ORCH-012-flat-network-regression-verification
"""

import importlib
from types import SimpleNamespace

import pytest

from .test_kube_vip_group_inventory import FLAT_ROWS, FLAT_SPEC, MULTI_ROWS, MULTI_SPEC


def _module():
    return importlib.import_module("library.functions.flat_mode_pxeboot_func")


def _flat(monkeypatch, spec=FLAT_SPEC, rows=FLAT_ROWS, config=None):
    module = _module()
    monkeypatch.setattr(
        module,
        "_context",
        lambda host: ({"network_spec": spec}, rows, rows[0] if rows else None, config or {}),
    )
    return module


def _objects(monkeypatch, module, counts):
    answers = {
        module.PXEBOOT_COMMANDS[key]: {"items": [{}] * counts[label]}
        for label, key in (
            ("IPAddressPool", "metallb_ip_address_pools"),
            ("L2Advertisement", "metallb_l2_advertisements"),
            ("BGPPeer", "metallb_bgp_peers"),
            ("BGPAdvertisement", "metallb_bgp_advertisements"),
        )
    }
    monkeypatch.setattr(module, "remote_json", lambda host, row, command: answers[command])


def test_flat_cluster_resources_are_pools_and_l2_without_bgp(monkeypatch):
    """ORCH_UT_638 (TC-FVT-007): pools and an L2Advertisement exist and no BGP object does."""
    module = _flat(monkeypatch)
    _objects(
        monkeypatch,
        module,
        {"IPAddressPool": 2, "L2Advertisement": 1, "BGPPeer": 0, "BGPAdvertisement": 0},
    )
    assert module.check_flat_mode_resources(None)["success"] is True


@pytest.mark.parametrize(
    ("counts", "expected"),
    [
        (
            {"IPAddressPool": 0, "L2Advertisement": 1, "BGPPeer": 0, "BGPAdvertisement": 0},
            "No IPAddressPool",
        ),
        (
            {"IPAddressPool": 1, "L2Advertisement": 0, "BGPPeer": 0, "BGPAdvertisement": 0},
            "No L2Advertisement",
        ),
        (
            {"IPAddressPool": 1, "L2Advertisement": 1, "BGPPeer": 2, "BGPAdvertisement": 0},
            "2 BGPPeer",
        ),
        (
            {"IPAddressPool": 1, "L2Advertisement": 1, "BGPPeer": 0, "BGPAdvertisement": 1},
            "1 BGPAdvertisement",
        ),
    ],
)
def test_flat_cluster_resources_name_what_is_missing_or_unexpected(monkeypatch, counts, expected):
    """ORCH_UT_639 (TC-FVT-007): a missing pool or L2Advertisement, or any BGP object, fails and is named."""
    module = _flat(monkeypatch)
    _objects(monkeypatch, module, counts)
    result = module.check_flat_mode_resources(None)
    assert result["success"] is False and expected in result["error"]


def test_flat_checks_are_skipped_on_a_multi_subnet_cluster(monkeypatch):
    """ORCH_UT_640: both flat-mode checks skip when the control planes are in more than one subnet."""
    module = _flat(monkeypatch, MULTI_SPEC, MULTI_ROWS, {"virtual_ip_address": "10.40.1.10"})
    assert module.check_flat_mode_resources(None).get("skipped") is True
    assert module.check_flat_vip_certificate(None).get("skipped") is True


@pytest.mark.parametrize(
    ("stdout", "success"),
    [
        ("depth=0\n    Verify return code: 0 (ok)\n", True),
        ("    Verify return code: 64 (IP address mismatch)\n", False),
    ],
)
def test_flat_vip_certificate_must_verify_for_the_vip_address(monkeypatch, stdout, success):
    """ORCH_UT_641 (TC-FVT-011): the certificate must verify for the VIP; the command carries the validated address."""
    module = _flat(monkeypatch, config={"virtual_ip_address": "10.40.2.10"})
    seen = []

    def run(host, row, command):
        seen.append(command)
        return SimpleNamespace(rc=0 if success else 1, stdout=stdout, stderr="")

    monkeypatch.setattr(module, "remote_command", run)
    result = module.check_flat_vip_certificate(None)
    assert result["success"] is success
    assert "-connect 10.40.2.10:6443 -verify_ip 10.40.2.10" in seen[0]


def test_flat_vip_certificate_rejects_a_virtual_ip_that_is_not_an_address(monkeypatch):
    """ORCH_UT_642: a VIP that is not an IPv4 address never reaches the command line."""
    module = _flat(monkeypatch, config={"virtual_ip_address": "10.40.2.10; reboot"})
    monkeypatch.setattr(module, "remote_command", lambda *args: pytest.fail("command must not run"))
    assert module.check_flat_vip_certificate(None)["success"] is False
