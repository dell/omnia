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

"""pod_external_ip_range FVT validation input cases (ER-ORCH-012).

Story: ER-ORCH-012-external-ip-range-validation
Validates:
  TC-FVT-004  Dedicated-subnet range passes network validation (BGP/multi-subnet mode)
  TC-FVT-005  Range overlapping DHCP range or mapped node address fails
  TC-FVT-006  The removed pod_external_ip_range key is rejected naming the field
  TC-FVT-025  Flat-mode placement: inside node subnet passes, outside fails,
              overlapping pod/service CIDR fails
"""

import pytest
from library.functions import (
    TestLogger,
    check_external_ip_range_dedicated_subnet_passes,
    check_external_ip_range_flat_mode_placement,
    check_external_ip_range_list_rejected,
    check_external_ip_range_overlap_rejected,
)
from library.vars import TEST_CASES as TC

from fvt.result import verify_precheck_input


# ---------------------------------------------------------------------------
# TC-FVT-004: Dedicated-subnet range passes (BGP mode)
# ---------------------------------------------------------------------------


@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(10601)
def test_external_ip_range_dedicated_subnet_passes(host):
    """A pool in a declared pod_external network passes validation (BGP mode).

    Covers ER-ORCH-012 TC-FVT-004: in multi-subnet (BGP) mode, an external IP
    pool placed in a pod_external network declared in network_spec.yml, outside
    every node subnet, must pass the validator with no errors.  Skipped on flat clusters.
    """
    tc = TC["external_ip_range_dedicated_subnet_passes"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_precheck_input(
        test_log, tc, host, check_external_ip_range_dedicated_subnet_passes,
    )


# ---------------------------------------------------------------------------
# TC-FVT-005: Overlap with DHCP or mapped node is rejected
# ---------------------------------------------------------------------------


@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(10602)
def test_external_ip_range_overlap_rejected(host):
    """pod_external_ip_range overlapping DHCP or mapped node is rejected.

    Covers ER-ORCH-012 TC-FVT-005:
    (a) range overlapping the DHCP pool in network_spec.yml produces an error
        naming the DHCP range.
    (b) range containing a mapped node's admin IP produces an error naming
        the conflicting address.
    """
    tc = TC["external_ip_range_overlap_rejected"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_precheck_input(
        test_log, tc, host, check_external_ip_range_overlap_rejected,
    )


# ---------------------------------------------------------------------------
# TC-FVT-006: Removed pod_external_ip_range key rejected
# ---------------------------------------------------------------------------


@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(10603)
def test_external_ip_range_list_rejected(host):
    """The removed pod_external_ip_range key is rejected naming the field.

    Covers ER-ORCH-012 TC-FVT-006: supplying the single-string
    pod_external_ip_range instead of pod_external_ip_ranges causes the
    validator to emit an error naming the field 'pod_external_ip_range'.
    """
    tc = TC["external_ip_range_list_rejected"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_precheck_input(
        test_log, tc, host, check_external_ip_range_list_rejected,
    )


# ---------------------------------------------------------------------------
# TC-FVT-025: Flat-mode placement rules
# ---------------------------------------------------------------------------


@pytest.mark.sanity
@pytest.mark.kubernetes
@pytest.mark.order(10604)
def test_external_ip_range_flat_mode_placement(host):
    """pod_external_ip_range flat-mode placement validation.

    Covers ER-ORCH-012 TC-FVT-025:
    (a) range inside the node subnet passes
    (b) range outside the node subnet fails naming the range
    (c) range overlapping pod or service CIDR fails naming both values
    Skipped on multi-subnet (BGP) clusters.
    """
    tc = TC["external_ip_range_flat_mode_placement"]
    test_log = TestLogger(tc["title"], tc["id"])
    verify_precheck_input(
        test_log, tc, host, check_external_ip_range_flat_mode_placement,
    )
