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
Cleanup Omnia OIM Runner — ER-BSM-005 (gitlab_mode: external, gitlab_runner_mode: oim).

``build_stream.yml --tags cleanup`` removes the journal-owned OIM Runner local
first: the rootless service, its units and images, the ``omnia-gl-runner``
account with its configuration and the egress rule; then the owned Runner
record. Customer Runners and unowned records are never touched. Skipped in
hosted mode and when the input selects another Runner mode.
"""

import pytest

from library.functions import (
    TestLogger,
    check_oim_runner_removed,
    mode_applies,
    report_check,
    routing_config,
    skip_test,
)
from library.functions.probe_func import failure_summary
from library.vars import TEST_CASES as TC


@pytest.mark.sanity
@pytest.mark.order(90130)
def test_oim_runner_cleanup(host):
    """BSM_FVT_005_011: no OIM Runner account, egress rule or Omnia OIM Runner record remains."""
    tc = TC["oim_runner_cleanup"]
    tl = TestLogger(tc["title"], tc["id"])
    applies = mode_applies(host, "external")
    if not applies["applies"]:
        pytest.skip(skip_test(tl, applies["reason"]))
    if routing_config(host)["runner_mode"] != "oim":
        pytest.skip(skip_test(tl, "gitlab_runner_mode is not 'oim'; Omnia deployed no OIM Runner"))
    result = check_oim_runner_removed(host)
    report_check(tl, result)
    assert result["success"], f"{tc['title']} failed: {failure_summary(result)}"
