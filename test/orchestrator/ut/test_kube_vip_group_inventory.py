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

# pylint: disable=line-too-long,unused-argument
"""Unit tests of the kube_vip_group inventory FVT check (ER-ORCH-012, TC-FVT-036).

Story: ER-ORCH-012-haproxy-verification-and-telemetry-alias
"""

import importlib

import pytest

CP = "service_kube_control_plane_first_rhel_10_2_x86_64"
CP2 = "service_kube_control_plane_rhel_10_2_x86_64"
WK = "service_kube_node_rhel_10_2_x86_64"
FLAT_SPEC = {"Networks": [{"admin_network": {"subnet": "10.40.2.0", "netmask_bits": "24"}}]}
MULTI_SPEC = {
    "Networks": [
        {
            "admin_network": {
                "subnet": "10.40.1.0",
                "netmask_bits": "24",
                "additional_subnets": [{"subnet": "10.40.2.0", "netmask_bits": "24"}],
            }
        }
    ]
}
FLAT_ROWS = [
    {"EXPECTED_FUNCTIONAL_GROUP": CP, "ADMIN_IP": "10.40.2.113", "HOSTNAME": "cp1"},
    {"EXPECTED_FUNCTIONAL_GROUP": WK, "ADMIN_IP": "10.40.2.114", "HOSTNAME": "w1"},
]
MULTI_ROWS = [
    {"EXPECTED_FUNCTIONAL_GROUP": CP, "ADMIN_IP": "10.40.1.113", "HOSTNAME": "cp1"},
    {"EXPECTED_FUNCTIONAL_GROUP": CP2, "ADMIN_IP": "10.40.2.113", "HOSTNAME": "cp2"},
    {"EXPECTED_FUNCTIONAL_GROUP": WK, "ADMIN_IP": "10.40.2.114", "HOSTNAME": "w1"},
]


def _inventory(vip, rows, with_group=True):
    children = {}
    if with_group:
        children["kube_vip_group"] = {"hosts": {"kube-vip": {"ansible_host": vip}}}
    for row in rows:
        group = children.setdefault(row["EXPECTED_FUNCTIONAL_GROUP"], {"hosts": {}})
        group["hosts"][row["HOSTNAME"]] = {"ansible_host": row["ADMIN_IP"]}
    return {"all": {"children": children}}


def _check(monkeypatch, spec, rows, inventory, config):
    module = importlib.import_module("library.functions.kube_vip_inventory_pxeboot_func")
    monkeypatch.setattr(
        module,
        "_context",
        lambda host: (
            {"network_spec": spec, "output_dir": "/out"},
            rows,
            rows[0] if rows else None,
            config,
        ),
    )
    monkeypatch.setattr(module, "read_yaml_mapping", lambda host, path: inventory)
    return module.check_kube_vip_group_inventory(None)


def test_multi_subnet_inventory_has_a_blank_vip_and_lists_every_control_plane(monkeypatch):
    """ORCH_UT_628 (TC-FVT-036): a blank kube_vip_group passes although omnia_config still holds a VIP."""
    inventory = _inventory("", MULTI_ROWS)
    result = _check(
        monkeypatch, MULTI_SPEC, MULTI_ROWS, inventory, {"virtual_ip_address": "10.40.1.10"}
    )
    assert result["success"] is True


@pytest.mark.parametrize(
    ("with_group", "vip", "expected"),
    [(True, "10.40.1.10", "publishes 10.40.1.10"), (False, "", "is not written")],
)
def test_multi_subnet_inventory_must_not_publish_a_stale_vip(
    monkeypatch, with_group, vip, expected
):
    """ORCH_UT_629 (TC-FVT-036): a published VIP, or a missing group, fails in multi-subnet mode."""
    inventory = _inventory(vip, MULTI_ROWS, with_group)
    result = _check(
        monkeypatch, MULTI_SPEC, MULTI_ROWS, inventory, {"virtual_ip_address": "10.40.1.10"}
    )
    assert result["success"] is False and expected in result["error"]


def test_multi_subnet_inventory_names_a_control_plane_that_is_not_listed(monkeypatch):
    """ORCH_UT_630 (TC-FVT-036): every mapped control plane must be in a control-plane group."""
    inventory = _inventory("", MULTI_ROWS[:1] + MULTI_ROWS[2:])
    result = _check(
        monkeypatch, MULTI_SPEC, MULTI_ROWS, inventory, {"virtual_ip_address": "10.40.1.10"}
    )
    assert result["success"] is False and "10.40.2.113" in result["error"]


def test_flat_inventory_holds_the_floating_vip(monkeypatch):
    """ORCH_UT_631 (TC-FVT-036): flat mode publishes the configured VIP; any other value fails."""
    config = {"virtual_ip_address": "10.40.2.10"}
    assert _check(monkeypatch, FLAT_SPEC, FLAT_ROWS, _inventory("10.40.2.10", FLAT_ROWS), config)[
        "success"
    ]
    wrong = _check(monkeypatch, FLAT_SPEC, FLAT_ROWS, _inventory("", FLAT_ROWS), config)
    assert wrong["success"] is False and "10.40.2.10" in wrong["error"]


def test_inventory_check_is_skipped_without_kubernetes_nodes(monkeypatch):
    """ORCH_UT_632: a mapping with no Kubernetes node has no inventory to check."""
    result = _check(monkeypatch, FLAT_SPEC, [], {}, {})
    assert result["success"] is True and result.get("skipped") is True
