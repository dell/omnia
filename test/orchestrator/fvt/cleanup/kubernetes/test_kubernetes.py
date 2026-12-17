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

"""Kubernetes storage postconditions produced by full cleanup."""

import pytest
from library.functions import (
    TestLogger,
    check_cleanup_etcd_local_storage,
    check_cleanup_kafka_local_storage,
    check_cleanup_kubernetes,
)
from library.vars import TEST_CASES as TC

from fvt.result import verify_cleanup


@pytest.mark.sanity
@pytest.mark.destructive
@pytest.mark.order(50401)
def test_kubernetes_cleanup(host):
    """Verify Kubernetes's selected data policy and storage detachment."""
    tc = TC["cleanup_kubernetes"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_cleanup(test_log, host, "Kubernetes cleanup", check_cleanup_kubernetes)


@pytest.mark.sanity
@pytest.mark.destructive
@pytest.mark.order(50402)
def test_kafka_local_storage_cleanup(host):
    """Verify Kafka local storage teardown postconditions."""
    tc = TC["cleanup_kafka_local_storage"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_cleanup(
        test_log, host, "Kafka local storage cleanup", check_cleanup_kafka_local_storage
    )


@pytest.mark.sanity
@pytest.mark.destructive
@pytest.mark.order(50403)
def test_etcd_local_storage_cleanup(host):
    """Verify etcd local storage teardown postconditions."""
    tc = TC["cleanup_etcd_local_storage"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_cleanup(
        test_log, host, "Etcd local storage cleanup", check_cleanup_etcd_local_storage
    )
