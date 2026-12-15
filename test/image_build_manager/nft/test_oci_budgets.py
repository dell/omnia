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
# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-DOCKER-001.4, CG-DOCKER-001.2
# ****
"""TC-NFT-004: OCI packaging and precheck time budgets, measured from playbook logs.

The logs are read from BSM_NFT_LOG_DIR, or from the lab Build Stream log directory when
that is present. Only runs that packaged or pushed an image are counted.
"""

import os

import pytest

from library.functions import TestLogger
from library.functions.nft_oci_func import BUDGET_SECONDS, image_build_logs, log_dir, measure_run
from library.vars import TEST_CASES as TC


def _measured():
    """Return (run folder, timings) for each run that published an image."""
    found = []
    for path in image_build_logs(log_dir()):
        timings = measure_run(path)
        if timings:
            found.append((os.path.basename(os.path.dirname(path)), timings))
    return found


@pytest.mark.nft
@pytest.mark.order(501)
@pytest.mark.skipif(not log_dir(), reason="no Build Stream log directory configured")
def test_budgets_hold_in_every_run():
    """Every measured run stays within each budget; the maximum over runs is reported."""
    tc = TC["nft_budget_timings"]
    tl = TestLogger(tc["title"], tc["id"])
    measured = _measured()
    if not measured:
        tl.failed("no run with an OCI publish step")
        pytest.skip("no run with an OCI publish step in the log directory")
    worst = {key: max(timings[key] for _, timings in measured) for key in BUDGET_SECONDS}
    breaches = [f"{key}={worst[key]:.1f}s > {limit:.0f}s"
                for key, limit in BUDGET_SECONDS.items() if worst[key] > limit]
    if breaches:
        tl.failed("budget breach: " + "; ".join(breaches))
    else:
        tl.passed(f"{len(measured)} runs; maxima " + ", ".join(f"{k} {v:.1f}s" for k, v in worst.items()))
    assert not breaches, "budget breach: " + "; ".join(breaches)


@pytest.mark.nft
@pytest.mark.order(502)
@pytest.mark.skipif(not log_dir(), reason="no Build Stream log directory configured")
def test_five_runs_measured():
    """The metric is the maximum of five publishing runs."""
    tc = TC["nft_budget_timings"]
    tl = TestLogger(tc["title"], tc["id"])
    count = len(_measured())
    if count >= 5:
        tl.passed(f"{count} publishing runs measured")
    else:
        tl.failed(f"{count} publishing runs measured; five are required")
    assert count >= 5, f"{count} publishing runs measured"
