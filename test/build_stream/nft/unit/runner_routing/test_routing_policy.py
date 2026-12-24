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

"""BSM_UT_005_001 / BSM_UT_005_002: Runner mode, tags and strict policy (ER-BSM-005 FR-1, FR-3).

HLD BSM-005-C1, BSM-005-C2, IF-4, IF-6, D3, D4, D5, D6. Pure functions, no external calls.
"""

import json

import jsonschema
import pytest
import yaml

from .conftest import PLUGINS, SRC

pytestmark = pytest.mark.unit

SCHEMA = json.loads(
    (
        PLUGINS / "module_utils" / "input_validation" / "schema" / "build_stream_config.json"
    ).read_text(encoding="utf-8")
)


def _config(mode="external", **extra):
    base = {
        "enable_build_stream": True,
        "build_stream_host_ip": "10.0.0.1",
        "build_stream_port": 8010,
        "gitlab_mode": mode,
    }
    if mode == "external":
        base.update(
            gitlab_external_url="https://gitlab.example.test",
            gitlab_project_namespace="infra/builds",
        )
    else:
        base["gitlab_host"] = "10.0.0.2"
    base.update(extra)
    return base


def _schema_errors(config):
    return list(jsonschema.Draft7Validator(SCHEMA).iter_errors(config))


# --- BSM_UT_005_001: validate and normalize the routing input ----------------


@pytest.mark.parametrize("value", [None, "", []])
def test_omitted_or_empty_tags_resolve_to_empty_policy(bs, value):
    """GIVEN omitted, null or empty tags THEN the policy is empty and untagged (AC-005)."""
    tags, errors = bs.util("runner_routing").normalize_tags(value)
    assert tags == () and errors == []


def test_valid_tags_keep_operator_order_after_trimming(bs):
    """GIVEN ' on-prem ' and 'hpc-cluster' THEN two trimmed tags in operator order (AC-001)."""
    tags, errors = bs.util("runner_routing").normalize_tags([" on-prem ", "hpc-cluster"])
    assert errors == [] and tags == ("on-prem", "hpc-cluster")


def test_ten_tags_accepted_and_eleven_rejected(bs):
    """GIVEN the 10-tag boundary THEN 10 pass and 11 fail before mutation (NFR-1.1)."""
    rr = bs.util("runner_routing")
    assert rr.normalize_tags([f"t{i}" for i in range(10)])[1] == []
    tags, errors = rr.normalize_tags([f"t{i}" for i in range(11)])
    assert tags == () and "at most 10" in errors[0]


@pytest.mark.parametrize(
    "value,rule",
    [
        (["ok", ""], "is empty"),
        (["ok", "   "], "is empty"),
        (["a", "A"], "duplicates"),
        (["a", " a "], "duplicates"),
        (["bad\ninjected"], "control"),
        (["bad\u2028sep"], "control"),
        (["zero\u200bwidth"], "control"),
        (["-dash"], "must start"),
        (["has space"], "must start"),
        (["comma,tag"], "must start"),
        (["x" * 65], "longer than 64"),
        ([7], "must be a string"),
        ([True], "must be a string"),
    ],
)
def test_unsafe_tags_fail_with_position_only(bs, value, rule):
    """GIVEN an unsafe entry THEN a position/rule error that never echoes the value (AC-001)."""
    tags, errors = bs.util("runner_routing").normalize_tags(value)
    assert tags == ()
    assert any(rule in error and "gitlab_runner_tags[" in error for error in errors)
    assert not any(
        str(item) in error
        for error in errors
        for item in value
        if len(str(item)) > 2 and str(item) not in ("ok",)
    )


def test_non_list_tags_are_rejected(bs):
    """GIVEN a comma string instead of a list THEN validation fails."""
    assert bs.util("runner_routing").normalize_tags("a,b")[1] == [
        "gitlab_runner_tags must be a list of strings"
    ]


@pytest.mark.parametrize(
    "gitlab_mode,value,expected",
    [
        ("hosted", None, "gitlab_host"),
        ("hosted", "", "gitlab_host"),
        ("hosted", "gitlab_host", "gitlab_host"),
        ("external", None, "external"),
        ("external", " ", "external"),
        ("external", "external", "external"),
        ("external", "oim", "oim"),
    ],
)
def test_runner_mode_defaults_and_allowed_values(bs, gitlab_mode, value, expected):
    """GIVEN an omitted or allowed Runner mode THEN it resolves to the mode default (AC-005,
    AC-007)."""
    assert bs.util("runner_routing").resolve_runner_mode(gitlab_mode, value) == (expected, None)


@pytest.mark.parametrize(
    "gitlab_mode,value",
    [
        ("hosted", "oim"),
        ("hosted", "external"),
        ("external", "gitlab_host"),
        ("external", "cloud"),
        ("external", 5),
    ],
)
def test_invalid_runner_mode_combinations_fail(bs, gitlab_mode, value):
    """GIVEN hosted+oim or external+gitlab_host THEN validation fails before mutation (AC-001)."""
    mode, error = bs.util("runner_routing").resolve_runner_mode(gitlab_mode, value)
    assert mode == "" and error


def test_schema_accepts_valid_runner_inputs():
    """GIVEN valid mode/tag inputs THEN the JSON schema accepts them."""
    assert not _schema_errors(_config(gitlab_runner_mode="oim", gitlab_runner_tags=["on-prem"]))
    assert not _schema_errors(_config(gitlab_runner_mode="", gitlab_runner_tags=None))
    assert not _schema_errors(_config("hosted", gitlab_runner_mode="gitlab_host"))
    assert not _schema_errors(_config())


@pytest.mark.parametrize(
    "config",
    [
        _config("hosted", gitlab_runner_mode="oim"),
        _config(gitlab_runner_mode="gitlab_host"),
        _config(gitlab_runner_tags=[f"t{i}" for i in range(11)]),
        _config(gitlab_runner_tags=["ok", ""]),
        _config(gitlab_runner_tags="on-prem"),
    ],
)
def test_schema_rejects_invalid_runner_inputs(config):
    """GIVEN an invalid combination, oversize or non-list THEN the schema rejects it."""
    assert _schema_errors(config)


def test_semantic_validator_reports_tag_errors_without_values(
    bs,
):  # pylint: disable=unused-argument
    """GIVEN unsafe tags THEN the L2 validator fails with sanitized messages (AC-001)."""
    # pylint: disable-next=import-outside-toplevel
    from ansible.module_utils.input_validation.validators import (
        build_stream_config_validator as l2,
    )

    errors = l2.validate(_config(gitlab_runner_tags=["Sentinel\x1bForge", "dup", "DUP"]))
    assert len(errors) == 2
    assert all("No GitLab or OIM resource was changed" in e for e in errors)
    assert not any("Sentinel" in e or "\x1b" in e for e in errors)


def test_semantic_validator_hosted_ignores_tags_and_rejects_oim(
    bs,
):  # pylint: disable=unused-argument
    """GIVEN hosted mode THEN tags are ignored and gitlab_runner_mode oim fails (AC-006)."""
    # pylint: disable-next=import-outside-toplevel
    from ansible.module_utils.input_validation.validators import (
        build_stream_config_validator as l2,
    )

    assert l2.validate(_config("hosted", gitlab_runner_tags=["x"])) == []
    assert l2.validate(_config("hosted")) == []
    assert len(l2.validate(_config("hosted", gitlab_runner_mode="oim"))) == 1


def test_policy_module_builds_one_canonical_record(bs):
    """GIVEN the role inputs THEN one policy record feeds every consumer (IF-6)."""
    policy, errors = bs.module("runner_routing_policy").build_policy(
        "external", "oim", [" on-prem", "hpc-cluster "]
    )
    assert errors == []
    assert policy == {
        "gitlab_mode": "external",
        "runner_mode": "oim",
        "tags": ["on-prem", "hpc-cluster"],
        "tag_count": 2,
        "run_untagged": False,
        "fingerprint": policy["fingerprint"],
    }
    hosted, errors = bs.module("runner_routing_policy").build_policy("hosted", "", ["ignored"])
    assert errors == [] and hosted["tags"] == [] and hosted["runner_mode"] == "gitlab_host"


def test_shipped_input_file_keeps_compatible_defaults():
    """GIVEN the sample input THEN Runner mode is blank and tags are empty (upgrade, AC-005)."""
    sample = yaml.safe_load((SRC / "input" / "build_stream_config.yml").read_text(encoding="utf-8"))
    assert sample["gitlab_runner_mode"] == "" and sample["gitlab_runner_tags"] == []
    for mode in ("hosted", "external"):
        assert not _schema_errors({**sample, **_config(mode)})


# --- BSM_UT_005_002: strict all-tags eligibility -----------------------------


@pytest.mark.parametrize(
    "runner_tags,eligible",
    [
        (["on-prem", "hpc-cluster"], True),
        (["hpc-cluster", "on-prem", "rhel10"], True),
        (["on-prem"], False),
        (["On-Prem", "HPC-cluster"], False),
        (["on-prem-x", "hpc-cluster"], False),
        (["on", "prem", "hpc-cluster"], False),
        ([], False),
    ],
)
def test_all_tags_predicate_is_exact_set_containment(bs, runner_tags, eligible):
    """GIVEN exact, superset, subset, case or substring tags THEN only containment matches (D3)."""
    rr = bs.util("runner_routing")
    assert rr.is_eligible(("on-prem", "hpc-cluster"), runner_tags) is eligible
    assert bool(rr.missing_tags(("on-prem", "hpc-cluster"), runner_tags)) is not eligible


def test_empty_policy_accepts_any_runner_and_allows_untagged(bs):
    """GIVEN the empty policy THEN any Runner is eligible and untagged jobs run (D5)."""
    rr = bs.util("runner_routing")
    assert rr.is_eligible((), []) and rr.run_untagged(()) is True
    assert rr.run_untagged(("x",)) is False


def test_fingerprint_is_stable_order_sensitive_and_non_secret(bs):
    """GIVEN the same policy twice THEN the same fingerprint; a reorder changes it."""
    rr = bs.util("runner_routing")
    assert rr.fingerprint(["a", "b"]) == rr.fingerprint(("a", "b"))
    assert rr.fingerprint(["a", "b"]) != rr.fingerprint(["b", "a"])
    assert len(rr.fingerprint([])) == 16
