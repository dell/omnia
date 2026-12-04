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

"""Kubernetes dual-stack (IPv4/IPv6) post-boot verification."""

import pytest
from library.functions import (
    TestLogger,
    check_kubernetes_dual_stack_calico,
    check_kubernetes_dual_stack_cidrs,
    check_kubernetes_dual_stack_firewall,
    check_kubernetes_dual_stack_node_identity,
    check_kubernetes_dual_stack_services,
)
from library.vars import TEST_CASES as TC

from fvt.result import verify_pxeboot


@pytest.mark.buildstream
@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(40809)
def test_kubernetes_dual_stack_cidrs(host):
    """Verify kubeadm ClusterConfiguration carries dual-stack pod and service CIDRs."""
    tc = TC["kubernetes_dual_stack_cidrs"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_dual_stack_cidrs)


@pytest.mark.buildstream
@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(40810)
def test_kubernetes_dual_stack_calico(host):
    """Verify Calico has both IPv4 and IPv6 IP pools."""
    tc = TC["kubernetes_dual_stack_calico"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_dual_stack_calico)


@pytest.mark.buildstream
@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(40811)
def test_kubernetes_dual_stack_node_identity(host):
    """Verify Kubernetes nodes are registered by hostname, not IP address."""
    tc = TC["kubernetes_dual_stack_node_identity"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_dual_stack_node_identity)


@pytest.mark.buildstream
@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(40812)
def test_kubernetes_dual_stack_services(host):
    """Verify Kubernetes services receive both IPv4 and IPv6 ClusterIPs."""
    tc = TC["kubernetes_dual_stack_services"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_dual_stack_services)


@pytest.mark.buildstream
@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(40813)
def test_kubernetes_dual_stack_firewall(host):
    """Verify firewall trusted zone includes both IPv4 and IPv6 pod/service CIDRs."""
    tc = TC["kubernetes_dual_stack_firewall"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_dual_stack_firewall)
