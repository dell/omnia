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

"""
Execute — Hostname pipeline endpoints, identity propagation and field names (ER-BSM-006).

TC-FVT-009, TC-FVT-010 (FR-4.1), TC-FVT-011 (FR-4.2), TC-FVT-013 (FR-6.1),
TC-FVT-019 (FR-8.1) and TC-FVT-022 (FR-7.1). Runs after build_stream.yml
--tags execute in both deployment modes and only reads the live deployment.
A missing prerequisite is a skip with its reason, never a product failure.

Markers: dual_stack and sanity on every test.
"""

import pytest

from library.functions import TestLogger, report_check
from library.functions.pipeline_endpoints_func import (
    check_api_hostname_endpoints,
    check_ipv4_only_listeners,
    check_mapping_reader_headers,
    check_removed_host_field,
    check_status_file_hostnames,
    check_watcher_identity,
)
from library.functions.probe_func import failure_summary
from library.vars import TEST_CASES as TC

pytestmark = pytest.mark.dual_stack


def _verify(case_key, result):
    """Report one check, skip on a missing prerequisite, and assert it passed."""
    tc = TC[case_key]
    tl = TestLogger(tc["title"], tc["id"])
    report_check(tl, result)
    if result.get("skip_reason"):
        pytest.skip(f"{tc['title']} not verified: {result['skip_reason']}")
    assert result["success"], f"{tc['title']} failed: {failure_summary(result)}"


@pytest.mark.sanity
@pytest.mark.order(41411)
def test_api_hostname_endpoints(host):
    """TC-FVT-009: status host, API by hostname per family, MinIO by the OIM name."""
    _verify("api_hostname_endpoints", check_api_hostname_endpoints(host))


@pytest.mark.sanity
@pytest.mark.order(41412)
def test_status_file_hostnames(host):
    """TC-FVT-010: bsm_api_url is empty or the hostname URL."""
    _verify("status_file_hostnames", check_status_file_hostnames(host))


@pytest.mark.sanity
@pytest.mark.order(41413)
def test_watcher_identity(host):
    """TC-FVT-011: the watcher and the API container carry the OIM identity of omnia.env."""
    _verify("watcher_identity", check_watcher_identity(host))


@pytest.mark.sanity
@pytest.mark.order(41414)
def test_ipv4_only_listeners(host):
    """TC-FVT-013: an IPv4-only OIM publishes no IPv6 API port."""
    _verify("ipv4_only_listeners", check_ipv4_only_listeners(host))


@pytest.mark.sanity
@pytest.mark.order(41415)
def test_mapping_reader_headers(host):
    """TC-FVT-019: canonical and old headers resolve the same BMC_IPV4 keys."""
    _verify("mapping_reader_headers", check_mapping_reader_headers(host))


@pytest.mark.sanity
@pytest.mark.order(41416)
def test_removed_host_field(host):
    """TC-FVT-022: the removed build_stream_host_ip name is absent and fails validation."""
    _verify("removed_host_field", check_removed_host_field(host))
