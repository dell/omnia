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
Execute GitLab Runner Routing — ER-BSM-005 (gitlab_mode: external).

Verifies what ``build_stream.yml --tags execute`` leaves when Runner routing is
configured: the resolved ``gitlab_runner_mode``, the Omnia OIM Runner record
and its rootless runtime (``oim``), the strict all-tags preflight, the
``default`` tags of every routed CI document and the jobs that ran.

Read-only checks run by default. Scenarios that rerun the execute tag with a
changed input (mismatch, untrusted CA, compensation, policy change, mode
switch, rerun identity) run only with ``runner_routing.allow_mutation: true``
in test_config.yml; each restores the input file and the prior state.
"""

import pytest

from library.functions import (
    TestLogger,
    branch_head,
    check_ci_routing,
    check_eligible_runner,
    check_hosted_isolation,
    check_oim_runner_record,
    check_oim_runner_runtime,
    check_prerequisite_evidence,
    check_routed_jobs,
    check_runner_mode_selection,
    check_snapshot_unchanged,
    load_test_config,
    mode_applies,
    override_input,
    report_check,
    report_tag_playbook,
    routing_config,
    run_playbook,
    skip_test,
    snapshot,
)
from library.functions.probe_func import failure_summary, summarize_probes
from library.vars import TEST_CASES as TC
from library.vars.common_vars import TAG_PLAYBOOK_TIMEOUTS
from library.vars.execute_vars import (
    RUNNER_MODE_KEY,
    RUNNER_MODE_SWITCH_REFUSED,
    RUNNER_PREFLIGHT_MISMATCH,
    RUNNER_ROUTING_DEFAULTS,
    RUNNER_TAGS_KEY,
)

_TAG = "execute"

pytestmark = pytest.mark.external_only


def _logger(key):
    return TestLogger(TC[key]["title"], TC[key]["id"])


def _verify(key, result):
    tl = _logger(key)
    report_check(tl, result)
    assert result["success"], f"{TC[key]['title']} failed: {failure_summary(result)}"


def _settings():
    return {**RUNNER_ROUTING_DEFAULTS, **(load_test_config().get("runner_routing") or {})}


def _require(host, key, runner_mode=None, mutation=False):
    """Skip unless the mode (and, for scenarios, the mutation flag) applies."""
    tl = TestLogger(TC[key]["title"], TC[key]["id"])
    applies = mode_applies(host, "external")
    if not applies["applies"]:
        pytest.skip(skip_test(tl, applies["reason"]))
    current = routing_config(host)["runner_mode"]
    if runner_mode and current != runner_mode:
        pytest.skip(
            skip_test(tl, f"gitlab_runner_mode is '{current}'; this test verifies '{runner_mode}'")
        )
    if mutation and not _settings()["allow_mutation"]:
        pytest.skip(
            skip_test(
                tl,
                "runner_routing.allow_mutation is false: set it to true to rerun "
                "the execute tag with a changed input",
            )
        )
    return tl


def _execute(tl, extra_vars=None):
    result = run_playbook(tag=_TAG, timeout=TAG_PLAYBOOK_TIMEOUTS[_TAG], extra_vars=extra_vars)
    report_tag_playbook(tl, _TAG, result)
    return result


def _refused(tl, result, text):
    """The playbook failed with the expected sanitized diagnostic."""
    output = str(result.get("output", ""))
    probes = [
        ("execute tag", "failed" if not result["success"] else "PASSED", not result["success"]),
        ("Diagnostic", "present" if text in output else "MISSING", text in output),
    ]
    report_check(tl, summarize_probes("refused", probes))
    return not result["success"] and text in output


# --- Read-only checks --------------------------------------------------------


@pytest.mark.sanity
@pytest.mark.order(41401)
def test_runner_mode_selection(host):
    """BSM_FVT_005_013: oim owns one OIM Runner; external (default) owns none."""
    _require(host, "runner_mode_selection")
    _verify("runner_mode_selection", check_runner_mode_selection(host))


@pytest.mark.sanity
@pytest.mark.order(41402)
def test_oim_runner_record(host):
    """BSM_FVT_005_001: one online, locked, protected project Runner with the exact tags."""
    _require(host, "oim_runner_record", runner_mode="oim")
    _verify("oim_runner_record", check_oim_runner_record(host))


@pytest.mark.sanity
@pytest.mark.order(41403)
def test_oim_runner_runtime(host):
    """BSM_FVT_005_001: rootless account, no rootful socket, 0600 config, egress rule."""
    _require(host, "oim_runner_runtime", runner_mode="oim")
    _verify("oim_runner_runtime", check_oim_runner_runtime(host))


@pytest.mark.sanity
@pytest.mark.order(41404)
def test_eligible_runner(host):
    """BSM_FVT_005_003/005: an online project Runner carries every configured tag."""
    _require(host, "eligible_runner")
    _verify("eligible_runner", check_eligible_runner(host))


@pytest.mark.sanity
@pytest.mark.order(41405)
def test_ci_routing(host):
    """BSM_FVT_005_004/005: default tags in every routed document, none in jobs or when empty."""
    _require(host, "ci_routing")
    _verify("ci_routing", check_ci_routing(host))

@pytest.mark.external_only
@pytest.mark.order(41406)
def test_routed_jobs(host):
    """BSM_FVT_005_002: jobs of the pipelines run so far used Runners carrying every tag."""
    _require(host, "routed_jobs")
    _verify("routed_jobs", check_routed_jobs(host))


@pytest.mark.sanity
@pytest.mark.order(41407)
def test_runner_prerequisites(host):
    """BSM_FVT_005_012: PAT scopes, GitLab version (19.x for oim) and Maintainer branch
    protection."""
    _require(host, "runner_prerequisites")
    _verify("runner_prerequisites", check_prerequisite_evidence(host))


@pytest.mark.hosted_only
@pytest.mark.sanity
@pytest.mark.order(41408)
def test_hosted_isolation(host):
    """BSM_FVT_005_006: hosted GitLab owns no OIM Runner, egress rule or tags."""
    tl = _logger("hosted_isolation")
    applies = mode_applies(host, "hosted")
    if not applies["applies"]:
        pytest.skip(skip_test(tl, applies["reason"]))
    _verify("hosted_isolation", check_hosted_isolation(host))


# --- Scenarios (rerun the execute tag; opt-in) -------------------------------

@pytest.mark.external_only
@pytest.mark.order(41420)
def test_runner_rerun_identity(host):
    """BSM_FVT_005_007: an identical rerun keeps one Runner record and one runtime."""
    tl = _require(host, "runner_rerun_identity", mutation=True)
    before = snapshot(host)
    assert _execute(tl)["success"], "identical rerun of the execute tag failed"
    _verify(
        "runner_rerun_identity", check_snapshot_unchanged("rerun_identity", before, snapshot(host))
    )

@pytest.mark.external_only
@pytest.mark.order(41421)
def test_runner_tag_mismatch(host):
    """BSM_FVT_005_003: a tag no customer Runner carries stops setup before CI sync."""
    tl = _require(host, "runner_tag_mismatch", runner_mode="external", mutation=True)
    tags = routing_config(host)["tags"] + [_settings()["absent_tag"]]
    head = branch_head(host)
    with override_input(host, **{RUNNER_TAGS_KEY: tags}):
        refused = _refused(tl, _execute(tl), RUNNER_PREFLIGHT_MISMATCH)
    assert refused, "setup did not stop with the all-tags mismatch diagnostic"
    assert branch_head(host) == head, "the repository changed although preflight failed"


@pytest.mark.external_only
@pytest.mark.order(41422)
def test_runner_untrusted_ca(host):
    """BSM_FVT_005_008: an untrusted CA fails closed; nothing is created or pushed."""
    tl = _require(host, "runner_untrusted_ca", mutation=True)
    ca_path = _settings()["untrusted_ca_path"]
    if not ca_path:
        pytest.skip(
            skip_test(
                tl,
                "runner_routing.untrusted_ca_path is empty: set it to a PEM CA on the OIM "
                "that did not sign the GitLab certificate",
            )
        )
    before, head = snapshot(host), branch_head(host)
    with override_input(host, gitlab_ca_cert_path=ca_path):
        result = _execute(tl)
    assert not result["success"], "setup succeeded with an untrusted CA"
    assert branch_head(host) == head
    _verify("runner_untrusted_ca", check_snapshot_unchanged("untrusted_ca", before, snapshot(host)))


@pytest.mark.external_only
@pytest.mark.order(41423)
def test_runner_compensation(host):
    """BSM_FVT_005_009: readiness failing after registration leaves no current-run resource."""
    tl = _require(host, "runner_compensation", runner_mode="oim", mutation=True)
    before, head = snapshot(host), branch_head(host)
    try:
        # BSM unreachable from the Runner network: readiness fails after the record exists.
        result = _execute(tl, extra_vars={"oim_runner_bsm_port": "1"})
        assert not result["success"], "setup succeeded although BSM was unreachable"
        after = snapshot(host)
        assert after["branch_head"] == head, "CI files were pushed although readiness failed"
        _verify("runner_compensation", check_snapshot_unchanged("compensation", before, after))
    finally:
        assert _execute(tl)["success"], "restoring setup after the compensation scenario failed"


@pytest.mark.external_only
@pytest.mark.order(41424)
def test_runner_policy_change(host):
    """BSM_FVT_005_010: a new tag reaches the Runner record and every routed CI document."""
    tl = _require(host, "runner_policy_change", runner_mode="oim", mutation=True)
    tags = routing_config(host)["tags"] + ["omnia-fvt-policy"]
    try:
        with override_input(host, **{RUNNER_TAGS_KEY: tags}):
            assert _execute(tl)["success"], "setup with the changed tag policy failed"
            record, routing = check_oim_runner_record(host), check_ci_routing(host)
        _verify(
            "runner_policy_change",
            summarize_probes(
                "policy_change",
                [
                    (
                        "Runner record",
                        "updated" if record["success"] else failure_summary(record),
                        record["success"],
                    ),
                    (
                        "CI routing",
                        "updated" if routing["success"] else failure_summary(routing),
                        routing["success"],
                    ),
                ],
            ),
        )
    finally:
        assert _execute(tl)["success"], "restoring the original tag policy failed"


@pytest.mark.external_only
@pytest.mark.order(41425)
def test_runner_mode_switch(host):
    """BSM_FVT_005_010 / AC-008: switching to external with an owned OIM Runner is refused."""
    tl = _require(host, "runner_mode_switch", runner_mode="oim", mutation=True)
    before = snapshot(host)
    with override_input(host, **{RUNNER_MODE_KEY: "external"}):
        refused = _refused(tl, _execute(tl), RUNNER_MODE_SWITCH_REFUSED)
    assert refused, "the Runner mode switch was not refused"
    _verify("runner_mode_switch", check_snapshot_unchanged("mode_switch", before, snapshot(host)))
