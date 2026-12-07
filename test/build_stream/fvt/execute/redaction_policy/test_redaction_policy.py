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
Execute — Configurable redaction policy (ER-BSM-003 FR-3.3, AC-010; one test case per check).

target    none: no pipeline job is needed. Every check runs a probe inside the
          running omnia_build_stream container (the code the API and the audit
          logs use) or reads the service state of the OIM.
read-only nothing outside a temporary directory is written; probes use only
          synthetic values and report rule ids and reasons, never a secret or
          a pattern text.
checks    baseline file shipped and loadable (V113); API and watcher running
          with no policy error (V114); installed config builds the policy and
          redacts baseline data, additional key names applied (V115); invalid
          operator additions skipped and reported by id (V116); broken baseline
          and unsafe patterns refused (V117); job and event audit logs redacted
          with the shared policy (V118).
Markers: log_observability; sanity.
"""

import pytest

from library.functions import (
    run_step,
    verify_audit_logs_use_policy,
    verify_baseline_shipped,
    verify_fail_closed,
    verify_invalid_additions_isolated,
    verify_live_policy,
    verify_services_use_policy,
)
from library.vars import TEST_CASES as TC


@pytest.mark.log_observability
@pytest.mark.sanity
@pytest.mark.order(42101)
def test_redaction_policy_baseline_shipped(host):
    """The baseline policy file is deployed and loads with the documented rules."""
    run_step(TC["redaction_policy_baseline_shipped"], "Redaction baseline",
             verify_baseline_shipped, host)


@pytest.mark.log_observability
@pytest.mark.sanity
@pytest.mark.order(42102)
def test_redaction_policy_services_start(host):
    """The API and the playbook watcher are active with no policy failure in their journal."""
    run_step(TC["redaction_policy_services_start"], "Services use the policy",
             verify_services_use_policy, host)


@pytest.mark.log_observability
@pytest.mark.sanity
@pytest.mark.order(42103)
def test_redaction_policy_live_policy(host):
    """The installed build_stream_config.yml builds a policy that redacts baseline data."""
    run_step(TC["redaction_policy_live_policy"], "Installed redaction policy",
             verify_live_policy, host)


@pytest.mark.log_observability
@pytest.mark.sanity
@pytest.mark.order(42104)
def test_redaction_policy_invalid_additions(host):
    """Invalid operator additions are skipped and reported by id; valid ones still apply."""
    run_step(TC["redaction_policy_invalid_additions"], "Invalid additions",
             verify_invalid_additions_isolated, host)


@pytest.mark.log_observability
@pytest.mark.sanity
@pytest.mark.order(42105)
def test_redaction_policy_fail_closed(host):
    """A broken baseline raises; backtracking-prone and unsafe patterns get their reason."""
    run_step(TC["redaction_policy_fail_closed"], "Fail-closed policy", verify_fail_closed, host)


@pytest.mark.log_observability
@pytest.mark.sanity
@pytest.mark.order(42106)
def test_redaction_policy_audit_logs(host):
    """Job and event audit logs hold only redacted values (key name kept in events.log)."""
    run_step(TC["redaction_policy_audit_logs"], "Audit log redaction",
             verify_audit_logs_use_policy, host)
