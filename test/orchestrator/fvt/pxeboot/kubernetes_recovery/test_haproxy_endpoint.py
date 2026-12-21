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

"""Fault-injection and reboot contracts for the node-local HAProxy Kubernetes API endpoint.

Each case runs only in a multi-subnet (HAProxy) cluster and only when its opt-in marker
is selected: ``fault_injection`` stops one API server or changes the shared haproxy.cfg
for a bounded time, ``reboot`` reboots one worker and one control plane. Every change is
restored before the case ends.
"""

import pytest
from library.functions import (
    TestLogger,
    check_kubernetes_haproxy_api_server_failover,
    check_kubernetes_haproxy_config_reload,
    check_kubernetes_haproxy_reboot_invalid_config,
    check_kubernetes_haproxy_reboot_recovery,
)
from library.vars import TEST_CASES as TC

from fvt.result import verify_pxeboot


@pytest.mark.fault_injection
@pytest.mark.kubernetes
@pytest.mark.order(42203)
def test_kubernetes_haproxy_api_server_failover(host):
    """TC-FVT-017: the API stays reachable through 127.0.0.1:16443 when one API server stops."""
    tc = TC["kubernetes_haproxy_api_server_failover"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_haproxy_api_server_failover)


@pytest.mark.fault_injection
@pytest.mark.kubernetes
@pytest.mark.order(42204)
def test_kubernetes_haproxy_config_reload(host):
    """TC-FVT-030: the config-reloader reloads a valid haproxy.cfg and rejects an invalid one."""
    tc = TC["kubernetes_haproxy_config_reload"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_haproxy_config_reload)


@pytest.mark.reboot
@pytest.mark.kubernetes
@pytest.mark.order(42205)
def test_kubernetes_haproxy_reboot_recovery(host):
    """AC-022: a rebooted worker and control plane return with a working local endpoint."""
    tc = TC["kubernetes_haproxy_reboot_recovery"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_haproxy_reboot_recovery)


@pytest.mark.reboot
@pytest.mark.fault_injection
@pytest.mark.kubernetes
@pytest.mark.order(42206)
def test_kubernetes_haproxy_reboot_invalid_config(host):
    """Story open question: a worker reboots while the shared haproxy.cfg is invalid.

    Needs both opt-in markers: ``--marker reboot,fault_injection``.
    """
    tc = TC["kubernetes_haproxy_reboot_invalid_config"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_haproxy_reboot_invalid_config)
