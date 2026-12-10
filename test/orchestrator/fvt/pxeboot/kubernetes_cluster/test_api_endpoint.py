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

"""Read-only node-local API endpoint checks for multi-subnet Kubernetes clusters."""

import pytest
from library.functions import (
    TestLogger,
    check_kubernetes_api_endpoint,
    check_kubernetes_endpoint_clients,
    check_kubernetes_haproxy_central_config,
    check_kubernetes_haproxy_config_sync,
)
from library.vars import TEST_CASES as TC

from fvt.result import verify_pxeboot


@pytest.mark.buildstream
@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(40814)
def test_kubernetes_api_endpoint(host):
    """Verify the local proxy, certificate, and readiness on every node."""
    tc = TC["kubernetes_api_endpoint"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_api_endpoint)


@pytest.mark.buildstream
@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(40815)
def test_kubernetes_endpoint_clients(host):
    """Verify the cluster configuration and worker kubelets use the local endpoint."""
    tc = TC["kubernetes_endpoint_clients"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_endpoint_clients)


@pytest.mark.buildstream
@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(40816)
def test_kubernetes_haproxy_central_config(host):
    """TC-FVT-030: the central haproxy.cfg lists the mapped control planes and passes haproxy -c."""
    tc = TC["kubernetes_haproxy_central_config"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_haproxy_central_config)


@pytest.mark.buildstream
@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(40817)
def test_kubernetes_haproxy_config_sync(host):
    """TC-FVT-030: every node serves the central checksum through a healthy config-reloader."""
    tc = TC["kubernetes_haproxy_config_sync"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_haproxy_config_sync)
