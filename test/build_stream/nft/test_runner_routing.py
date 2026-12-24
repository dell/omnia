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

"""Non-functional tests for ER-BSM-005 Runner routing and the Omnia OIM Runner.

BSM_NFT_005_001 to BSM_NFT_005_008: preflight budget, tag boundary, secret
evidence, transport fail-closed, idempotency, GitLab 19.x, data root and
runtime isolation. Read-only cases run by default; cases that rerun the
execute tag need ``runner_routing.allow_mutation: true`` and restore the input.
"""

import pytest

from library.functions import (
    TestLogger,
    branch_head,
    check_eligible_runner,
    check_isolation_probes,
    check_oim_runner_runtime,
    check_prerequisite_evidence,
    check_runner_data_root,
    check_secret_free_evidence,
    check_snapshot_unchanged,
    load_test_config,
    mode_applies,
    override_input,
    report_check,
    routing_config,
    run_playbook,
    skip_test,
    snapshot,
)
from library.functions.probe_func import failure_summary, summarize_probes
from library.vars import TEST_CASES as TC
from library.vars.common_vars import TAG_PLAYBOOK_TIMEOUTS
from library.vars.execute_vars import (
    RUNNER_MAX_TAGS,
    RUNNER_ROUTING_DEFAULTS,
    RUNNER_ROUTING_INVALID,
    RUNNER_TAGS_KEY,
)

_TAG = "execute"
_JOB_IMAGE_KEY = "job_image"


def _settings():
    return {**RUNNER_ROUTING_DEFAULTS, **(load_test_config().get("runner_routing") or {})}


def _case(key, host, runner_mode=None, mutation=False):
    tl = TestLogger(TC[key]["title"], TC[key]["id"])
    applies = mode_applies(host, "external")
    if not applies["applies"]:
        pytest.skip(skip_test(tl, applies["reason"]))
    if runner_mode and routing_config(host)["runner_mode"] != runner_mode:
        pytest.skip(skip_test(tl, f"this case verifies gitlab_runner_mode '{runner_mode}'"))
    if mutation and not _settings()["allow_mutation"]:
        pytest.skip(skip_test(tl, "runner_routing.allow_mutation is false"))
    return tl


def _assert(tl, key, result):
    report_check(tl, result)
    assert result["success"], f"{TC[key]['title']} failed: {failure_summary(result)}"


def _execute():
    return run_playbook(tag=_TAG, timeout=TAG_PLAYBOOK_TIMEOUTS[_TAG])


@pytest.mark.nft
@pytest.mark.order(201)
def test_runner_preflight_budget(host):
    """BSM_NFT_005_001: the tag-filtered online Runner query concludes within 60 seconds."""
    tl = _case("runner_preflight_budget", host)
    _assert(tl, "runner_preflight_budget", check_eligible_runner(host))


@pytest.mark.nft
@pytest.mark.order(202)
def test_runner_tag_boundary(host):
    """BSM_NFT_005_002: eleven tags fail validation before any GitLab or OIM change."""
    tl = _case("runner_tag_boundary", host, mutation=True)
    before, head = snapshot(host), branch_head(host)
    tags = [f"omnia-nft-{index}" for index in range(RUNNER_MAX_TAGS + 1)]
    with override_input(host, **{RUNNER_TAGS_KEY: tags}):
        result = _execute()
    output = str(result.get("output", ""))
    refused = not result["success"] and RUNNER_ROUTING_INVALID in output
    refused = refused and f"at most {RUNNER_MAX_TAGS} are allowed" in output
    after = check_snapshot_unchanged("tag_boundary", before, snapshot(host))
    _assert(
        tl,
        "runner_tag_boundary",
        summarize_probes(
            "tag_boundary",
            [
                ("Eleven tags refused", "refused" if refused else "NOT REFUSED", refused),
                (
                    "Repository unchanged",
                    "yes" if branch_head(host) == head else "CHANGED",
                    branch_head(host) == head,
                ),
                (
                    "Runner state unchanged",
                    "yes" if after["success"] else failure_summary(after),
                    after["success"],
                ),
            ],
        ),
    )


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(203)
def test_runner_secret_evidence(host):
    """BSM_NFT_005_003: no PAT or Runner token in process arguments, journal or units."""
    tl = _case("runner_secret_evidence", host)
    _assert(tl, "runner_secret_evidence", check_secret_free_evidence(host))


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(204)
def test_runner_tls_redirect(host):
    """BSM_NFT_005_004: a plain-HTTP GitLab URL is refused before any change."""
    tl = _case("runner_tls_redirect", host, mutation=True)
    before, head = snapshot(host), branch_head(host)
    url = str(_settings().get("http_url") or "")
    if not url.startswith("http://"):
        pytest.skip(skip_test(tl, "runner_routing.http_url is not set to an http:// GitLab URL"))
    with override_input(host, gitlab_external_url=url):
        result = _execute()
    output = str(result.get("output", ""))
    after = check_snapshot_unchanged("tls_redirect", before, snapshot(host))
    _assert(
        tl,
        "runner_tls_redirect",
        summarize_probes(
            "tls_redirect",
            [
                (
                    "Plain HTTP refused",
                    "refused" if not result["success"] else "ACCEPTED",
                    not result["success"],
                ),
                (
                    "No token in output",
                    "clean" if "glpat-" not in output else "TOKEN FOUND",
                    "glpat-" not in output,
                ),
                ("Repository unchanged", "yes", branch_head(host) == head),
                (
                    "Runner state unchanged",
                    "yes" if after["success"] else failure_summary(after),
                    after["success"],
                ),
            ],
        ),
    )


@pytest.mark.nft
@pytest.mark.resilience
@pytest.mark.order(205)
def test_runner_idempotency(host):
    """BSM_NFT_005_005: three identical reruns keep one Runner record and runtime."""
    tl = _case("runner_idempotency", host, mutation=True)
    before = snapshot(host)
    for attempt in range(3):
        assert _execute()["success"], f"identical rerun {attempt + 1} failed"
    _assert(
        tl, "runner_idempotency", check_snapshot_unchanged("idempotency", before, snapshot(host))
    )


@pytest.mark.nft
@pytest.mark.order(206)
def test_runner_gitlab_version(host):
    """BSM_NFT_005_006: gitlab_runner_mode oim runs against GitLab CE/EE 19.x."""
    tl = _case("runner_gitlab_version", host, runner_mode="oim")
    _assert(tl, "runner_gitlab_version", check_prerequisite_evidence(host))


@pytest.mark.nft
@pytest.mark.order(207)
def test_runner_data_root(host):
    """BSM_NFT_005_007: non-secret state under OMNIA_DATA_PATH, token local, digests pinned."""
    tl = _case("runner_data_root", host, runner_mode="oim")
    _assert(tl, "runner_data_root", check_runner_data_root(host))


@pytest.mark.nft
@pytest.mark.security
@pytest.mark.order(208)
def test_runner_isolation(host):
    """BSM_NFT_005_008: confined manager and jobs; only BSM HTTPS is reachable on the OIM."""
    tl = _case("runner_isolation", host, runner_mode="oim")
    runtime = check_oim_runner_runtime(host)
    settings = _settings()
    image = str(settings.get(_JOB_IMAGE_KEY) or "")
    if not image:
        pytest.skip(skip_test(tl, "runner_routing.job_image is not set to the pinned job image"))
    config = routing_config(host)
    probes = check_isolation_probes(
        host,
        [int(p) for p in settings["denied_oim_ports"]],
        image,
        config["bsm_address"],
        config["bsm_port"],
    )
    _assert(
        tl,
        "runner_isolation",
        summarize_probes(
            "runner_isolation",
            [
                (
                    "Runtime confinement",
                    "ok" if runtime["success"] else failure_summary(runtime),
                    runtime["success"],
                ),
                (
                    "Network probes",
                    "ok" if probes["success"] else failure_summary(probes),
                    probes["success"],
                ),
            ],
        ),
    )
