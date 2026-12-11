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

"""Cross-rack pod networking for multi-subnet Kubernetes clusters (ER-ORCH-012)."""

import pytest
from library.functions import (
    TestLogger,
    check_kubernetes_cross_rack_pod_networking,
)
from library.vars import TEST_CASES as TC

from fvt.result import verify_pxeboot


@pytest.mark.functional
@pytest.mark.kubernetes
@pytest.mark.order(40816)
def test_kubernetes_cross_rack_pod_networking(host):
    """TC-FVT-018: pods reach each other across racks; IPIP is used only between racks.

    Creates three probe pods in an isolated namespace (two nodes in one rack,
    one in another), checks HTTP between them and the route each path takes
    on the source node, then removes the namespace. Skipped on flat clusters.
    """
    tc = TC["kubernetes_cross_rack_pod_networking"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_pxeboot(test_log, tc, host, check_kubernetes_cross_rack_pod_networking)
