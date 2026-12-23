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

"""Dual-stack Kubernetes cluster API endpoint, CoreDNS, and kube-vip checks."""

import pytest
from library.functions import (
    TestLogger,
    check_kubernetes_dual_stack_dns_resolution,
    check_kubernetes_dual_stack_endpoint_reachability,
    check_kubernetes_kube_vip_admin_conf_switch,
)
from library.vars import TEST_CASES as TC

from fvt.result import verify_pxeboot


@pytest.mark.buildstream
@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(40818)
def test_kubernetes_dual_stack_dns_resolution(host):
    """TC-FVT-002, TC-FVT-004: CoreDNS resolves cluster API hostname to A and AAAA records."""
    tc = TC["kubernetes_dual_stack_dns"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_dual_stack_dns_resolution)


@pytest.mark.buildstream
@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(40819)
def test_kubernetes_dual_stack_endpoint_reachability(host):
    """TC-FVT-001: Cluster API endpoint is reachable over TLS using cluster API hostname."""
    tc = TC["kubernetes_dual_stack_endpoint"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(
        test_log, tc, host, check_kubernetes_dual_stack_endpoint_reachability
    )


@pytest.mark.buildstream
@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(40820)
def test_kubernetes_kube_vip_admin_conf_switch(host):
    """TC-FVT-014: kube-vip mounts admin.conf post-init, never super-admin.conf."""
    tc = TC["kubernetes_kube_vip_admin_conf"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_kube_vip_admin_conf_switch)
