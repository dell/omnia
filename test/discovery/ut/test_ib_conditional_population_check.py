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

"""FVT V016 helper: IB column checks follow the admin and IB addressing modes.

IB_IPV6 derives from BMC_IPV6, so it is expected only when admin_addr_mode is
dual-stack and ib_addr_mode is dual-stack or ipv6-only (ER-DISC-001 FR-3.1a).
"""

# pylint: disable=missing-function-docstring,redefined-outer-name

import types

import pytest

from library.functions import discovery_func as func

HEADERS = ["HOSTNAME", "BMC_IPV4", "IB_NIC_NAME", "IB_IPV4", "IB_IPV6", "BMC_IPV6"]
NIC = "InfiniBand.Slot.3-1"


def _run(monkeypatch, rows, admin="ipv4-only", ib="ipv4-only", ib_subnet="192.168.0.0",
         ipv6_subnet="fd00:1b::"):
    subnets = {
        "success": True, "ib_subnet": ib_subnet, "ipv6_subnet": ipv6_subnet,
        "admin_addr_mode": admin, "ib_addr_mode": ib, "error": "",
    }
    monkeypatch.setattr(func, "_get_network_spec_subnets", lambda host: subnets)
    monkeypatch.setattr(
        func, "_read_pxe_mapping_raw",
        lambda host: {"success": True, "headers": HEADERS, "rows": rows, "error": ""},
    )
    return func.check_ib_conditional_population(types.SimpleNamespace())


def row(name="n1", ib_ipv4="192.168.1.13", ib_ipv6="", bmc6="", nic=NIC):
    return [name, "10.43.1.13", nic, ib_ipv4, ib_ipv6, bmc6]


@pytest.mark.parametrize(("admin", "ib"), [
    ("ipv4-only", "ipv4-only"),
    ("ipv4-only", "dual-stack"),   # IB mode needs dual-stack admin: IB_IPV6 stays empty
    ("ipv4-only", "ipv6-only"),
    ("dual-stack", "ipv4-only"),
])
def test_ib_ipv6_must_be_empty_unless_admin_and_ib_modes_allow_it(monkeypatch, admin, ib):
    assert _run(monkeypatch, [row()], admin, ib)["success"] is True
    bad = _run(monkeypatch, [row(ib_ipv6="fd00:1b::13", bmc6="fd00:10::13")], admin, ib)
    assert bad["success"] is False
    assert "IB_IPV6 populated but it is not expected" in bad["error"]


@pytest.mark.parametrize("ib", ["dual-stack", "ipv6-only"])
def test_ib_ipv6_is_required_in_dual_stack(monkeypatch, ib):
    ok = row(ib_ipv4="192.168.1.13" if ib == "dual-stack" else "",
             ib_ipv6="fd00:1b::13", bmc6="fd00:10::13")
    assert _run(monkeypatch, [ok], "dual-stack", ib)["success"] is True
    missing = row(ib_ipv4="192.168.1.13" if ib == "dual-stack" else "", bmc6="fd00:10::13")
    result = _run(monkeypatch, [missing], "dual-stack", ib)
    assert result["success"] is False
    assert "IB_IPV6 is empty" in result["error"]


def test_a_node_without_bmc_ipv6_may_have_an_empty_ib_ipv6(monkeypatch):
    assert _run(monkeypatch, [row()], "dual-stack", "dual-stack")["success"] is True


def test_ipv6_only_ib_mode_leaves_ib_ipv4_empty(monkeypatch):
    good = row(ib_ipv4="", ib_ipv6="fd00:1b::13", bmc6="fd00:10::13")
    assert _run(monkeypatch, [good], "dual-stack", "ipv6-only")["success"] is True
    bad = row(ib_ipv4="192.168.1.13", ib_ipv6="fd00:1b::13", bmc6="fd00:10::13")
    result = _run(monkeypatch, [bad], "dual-stack", "ipv6-only")
    assert result["success"] is False
    assert "IB mode is ipv6-only" in result["error"]


def test_ib_ipv4_is_required_when_the_mode_derives_it(monkeypatch):
    result = _run(monkeypatch, [row(ib_ipv4="")])
    assert result["success"] is False
    assert "IB_IPV4 is empty" in result["error"]


def test_rows_without_an_ib_nic_must_have_empty_ib_addresses(monkeypatch):
    assert _run(monkeypatch, [row(nic="", ib_ipv4="")])["success"] is True
    assert _run(monkeypatch, [row(nic="")])["success"] is False


def test_the_lab_case_that_failed_before(monkeypatch):
    """Four OME rows: IB NIC, IB_IPV4 set, IB_IPV6 empty, admin ipv4-only, IB subnet with IPv6 prefix."""
    rows = [row(name=f"nid00{i}", ib_ipv4=f"192.168.1.{10 + i}") for i in range(1, 5)]
    result = _run(monkeypatch, rows, "ipv4-only", "ipv4-only")
    assert result["success"] is True
    assert result["valid_count"] == 4


def test_effective_ib_mode_depends_on_the_admin_mode():
    assert func.effective_ib_mode("ipv4-only", "dual-stack") == "ipv4-only"
    assert func.effective_ib_mode("dual-stack", "ipv6-only") == "ipv6-only"
    assert func.effective_ib_mode(None, None) == "ipv4-only"
