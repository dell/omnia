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
"""bmc_group_data.csv for Telemetry (ER-ORCH-013 FR-10.1, FR-8.1 delta D2).

The file keeps BMC_IP,GROUP_NAME,PARENT; the trailing BMC_IPV6 column is
added only when a node has BMC_IPV6, and a node without BMC_IPV4 is left out.
"""

from __future__ import annotations

from pathlib import Path

import jinja2
import pytest

TEMPLATE = (
    Path(__file__).resolve().parents[3]
    / "src/orchestrator/roles/generate_inventories/templates/nodes/bmc_group_data.csv.j2"
)

pytestmark = pytest.mark.unit

GROUPS = {"grp1": {"parent": "SVC1"}, "grp0": {}}


def render(nodes, admin):
    """Render the template like the generate_inventories role does."""
    env = jinja2.Environment(trim_blocks=True)
    template = env.from_string(TEMPLATE.read_text(encoding="utf-8"))
    items = [{"key": f"m{i}", "value": value} for i, value in enumerate(nodes)]
    return template.render(
        hostvars={"localhost": {"Networks": [{"admin_network": admin}]}},
        mapping_nodes_var=items,
        group_data=GROUPS,
    ).splitlines()


def row(xname, ipv4, ipv6="", group="grp1"):
    """Return a normalized mapping row."""
    return {"XNAME": xname, "BMC_IPV4": ipv4, "BMC_IPV6": ipv6, "GROUP_NAME": group}


def test_ipv4_only_output_unchanged():
    """An IPv4-only mapping renders the original three-column layout."""
    lines = render(
        [row("x1", "172.17.1.104"), row("x2", "172.17.0.209", group="grp0")],
        {"primary_oim_bmc_ip": "172.17.1.102"},
    )
    assert lines == [
        "BMC_IP,GROUP_NAME,PARENT",
        "172.17.1.102,,",
        "172.17.1.104,grp1,SVC1",
        "172.17.0.209,grp0,",
    ]


def test_bmc_ipv6_adds_trailing_column():
    """A BMC_IPV6 address adds a trailing BMC_IPV6 column to every row."""
    lines = render(
        [row("x1", "172.17.1.104", "fd00:10:43:1::12"),
         row("x2", "172.17.0.209", group="grp0")],
        {"primary_oim_bmc_ipv4": "172.17.1.102"},
    )
    assert lines[0] == "BMC_IP,GROUP_NAME,PARENT,BMC_IPV6"
    assert lines[1:] == [
        "172.17.1.102,,,",
        "172.17.1.104,grp1,SVC1,fd00:10:43:1::12",
        "172.17.0.209,grp0,,",
    ]


def test_node_without_bmc_ipv4_is_left_out():
    """A node with only a BMC_IPV6 address is not written to the file."""
    lines = render(
        [row("x1", "172.17.1.104", "fd00:10:43:1::12"),
         row("x3", "", "fd00:10:43:1::14")],
        {},
    )
    assert all(line.split(",")[0] for line in lines[1:])
    assert not any("fd00:10:43:1::14" in line for line in lines)


def test_no_oim_row_when_oim_bmc_unset():
    """The OIM row is omitted when the OIM BMC address is empty."""
    assert render([row("x1", "172.17.1.104")], {"primary_oim_bmc_ipv4": ""}) == [
        "BMC_IP,GROUP_NAME,PARENT",
        "172.17.1.104,grp1,SVC1",
    ]
