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
"""FVT: dual-stack additional subnets (ER-ORCH-013 FR-11.1, TC-FVT-052).

Runs the network_spec and mapping validators, then renders the node
configuration, the SMD node list and the CoreDNS Corefile for a node of an
additional subnet. No cluster and no multi-subnet hardware are needed; the
run on a multi-subnet cluster is TC-FVT-053.
"""

from __future__ import annotations

import yaml
import pytest
from library.functions import TestLogger
from library.messages import VALIDATE_TEST_LOG_MSGS as VALIDATE_LOG
from library.vars import TEST_CASES as TC

from ut.test_multi_subnet_dual_stack import (
    COREFILE_TEMPLATE,
    IPV6_2,
    NODES_TEMPLATE,
    SUBNET_2,
    SUBNET_3,
    admin,
    mapping_errors,
    mapping_node,
    node,
    render,
    render_node_script,
    run_node_script,
    spec_errors,
)

pytestmark = [pytest.mark.functional, pytest.mark.unit]

ADMIN_NODE = ("10.40.7.10", "fd00:41:13::10")
SUBNET_2_ROUTER = {**SUBNET_2, **IPV6_2, "ipv6_router": "fd00:41:14::1"}


def _passed(test_log, tc):
    """Record the pass line of a case."""
    test_log.passed(VALIDATE_LOG["check_passed"].format(component=tc["component"]))


class TestAdditionalSubnetDualStack:
    """TC-FVT-052: FR-11.1 acceptance scenarios (AC-013)."""

    @pytest.mark.order(70201)
    def test_node_ipv6_in_subnet_prefix(self, tmp_path):
        """ORCH_FVT_IPV6_E050: the node address shows in the node config, SMD and DNS.

        Scenario: Node in an additional subnet gets its IPv6 inside the subnet prefix
          GIVEN an additional subnet 172.16.2.0/24 with ipv6_subnet fd00:41:14::/64
          AND a node with ADMIN_IPV4 172.16.2.10 and ADMIN_IPV6 fd00:41:14::10
          WHEN the orchestrator validates and renders the node configuration
          THEN the node configuration, SMD and DNS show fd00:41:14::10
        """
        tc = TC["multi_subnet_node_ipv6_in_subnet_prefix"]
        test_log = TestLogger(tc["title"], tc["id"])
        config = admin(SUBNET_2_ROUTER)
        rows = [node(1, *ADMIN_NODE), node(2, "172.16.2.10", "fd00:41:14::10")]
        assert spec_errors(config) == []
        assert mapping_errors(tmp_path, rows, config) == []

        script = render_node_script([SUBNET_2_ROUTER])
        applied = run_node_script(tmp_path, script, ["172.16.2.10", "fd00:41:14::10"])
        modify = " ".join(next(c for c in applied if "ipv6.method manual" in c).split())
        assert "ipv6.addresses fd00:41:14::10/64" in modify
        assert "ipv6.gateway fd00:41:14::1" in modify

        published = [mapping_node(1, *ADMIN_NODE, "rack1-n1"),
                     mapping_node(2, "172.16.2.10", "fd00:41:14::10", "rack2-n1")]
        smd = {n["name"]: [a["ip_addr"] for i in n["interfaces"] for a in i["ip_addrs"]]
               for n in yaml.safe_load(render(NODES_TEMPLATE, mapping_nodes=published))["nodes"]}
        assert smd["rack2-n1"] == ["172.16.2.10", "fd00:41:14::10"]

        corefile = render(
            COREFILE_TEMPLATE, cluster_boot_ip="10.40.7.253", admin_ipv6="fd00:41:13::253",
            dns_forwarders=["8.8.8.8"], ochami_base_url="https://oim", ca_cert_path="/ca",
            cluster_domain="cluster.test", cluster_shortname="nid", cluster_nidlength=3,
            cluster_name="oim", mapping_nodes=published,
        )
        assert "fd00:41:14::10 rack2-n1.cluster.test" in corefile
        _passed(test_log, tc)

    @pytest.mark.order(70202)
    def test_admin_ipv6_outside_subnet_prefix_rejected(self, tmp_path):
        """ORCH_FVT_IPV6_E051: ADMIN_IPV6 outside the prefix of its subnet fails.

        Scenario: ADMIN_IPV6 outside the prefix of its subnet
          GIVEN a node with ADMIN_IPV4 172.16.2.10 and ADMIN_IPV6 fd00:41:13::10
          WHEN validation runs
          THEN validation fails naming the node, the address and fd00:41:14::/64
        """
        tc = TC["multi_subnet_admin_ipv6_outside_prefix"]
        test_log = TestLogger(tc["title"], tc["id"])
        rows = [node(2, "172.16.2.10", "fd00:41:13::10", host="rack2-n1")]
        errors = mapping_errors(tmp_path, rows, admin(SUBNET_2_ROUTER))
        assert len(errors) == 1
        for text in ("rack2-n1", "fd00:41:13::10", "fd00:41:14::/64"):
            assert text in errors[0]
        _passed(test_log, tc)

    @pytest.mark.order(70203)
    def test_overlapping_prefixes_rejected(self):
        """ORCH_FVT_IPV6_E052: two additional entries with one prefix fail.

        Scenario: Overlapping additional prefixes
          GIVEN two additional subnets with the same ipv6_subnet
          WHEN validation runs
          THEN validation fails naming both entries
        """
        tc = TC["multi_subnet_overlapping_prefixes"]
        test_log = TestLogger(tc["title"], tc["id"])
        errors = spec_errors(admin({**SUBNET_2, **IPV6_2}, {**SUBNET_3, **IPV6_2}))
        assert len(errors) == 1
        assert "additional_subnets[0]" in errors[0] and "additional_subnets[1]" in errors[0]
        _passed(test_log, tc)

    @pytest.mark.order(70204)
    def test_node_without_subnet_prefix_rejected(self, tmp_path):
        """ORCH_FVT_IPV6_E053: a dual-stack node in a prefix-less entry fails.

        Scenario: Node in an additional subnet without an IPv6 prefix
          GIVEN dual-stack and an entry with only ipv4_subnet that holds node login1
          WHEN validation runs
          THEN validation fails naming the entry and login1
        """
        tc = TC["multi_subnet_node_without_subnet_prefix"]
        test_log = TestLogger(tc["title"], tc["id"])
        rows = [node(3, "172.16.3.10", "", host="login1")]
        errors = mapping_errors(tmp_path, rows, admin(SUBNET_2_ROUTER, SUBNET_3))
        assert len(errors) == 1
        assert "login1" in errors[0] and "additional_subnets[1]" in errors[0]
        assert "no ipv6_subnet" in errors[0]
        _passed(test_log, tc)

    @pytest.mark.order(70205)
    def test_ipv6_in_ipv4_only_rejected(self):
        """ORCH_FVT_IPV6_E054: IPv6 fields of an additional subnet fail in ipv4-only.

        Scenario: IPv6 attributes in ipv4-only
          GIVEN ipv4-only and an additional subnet with ipv6_subnet
          WHEN validation runs
          THEN validation fails naming the field
        """
        tc = TC["multi_subnet_ipv6_in_ipv4_only"]
        test_log = TestLogger(tc["title"], tc["id"])
        errors = spec_errors(admin({**SUBNET_2, "ipv6_subnet": "fd00:41:14::"}, dual=False))
        assert len(errors) == 1 and "additional_subnets[0].ipv6_subnet" in errors[0]
        _passed(test_log, tc)
