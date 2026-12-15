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

"""Unit tests for SFM feed prerequisites.

SFM produces the transceiver (DOM) metrics only when its telegraf collector has
a transceiver subscription or plugin. The tests must tell that case from a
real failure and keep the default metrics verified on their own.
"""

import pytest

from library.functions import sfm_func, sfm_metrics_func
from library.vars.sfm_vars import (
    SFM_DEFAULT_METRIC_IDENTITY_LABELS,
    SFM_METRIC_IDENTITY_LABELS,
)

# pylint: disable=protected-access  # the tests exercise private helpers


def _failing_poll(*_args, **_kwargs):
    """Fake poll that finds none of the transceiver metrics."""
    raise sfm_metrics_func._SfmMissingMetricsError("Missing SFM metrics")

@pytest.mark.parametrize("output, expected", [
    ("3", 3),
    ("0", 0),
    ("noise\n  2  \n", 2),
    ("no number here", None),
    ("", None),
])
def test_parse_transceiver_hits(output, expected):
    """The collector probe reads the printed reference count."""
    assert sfm_func.parse_transceiver_hits(output) == expected

def test_default_metrics_need_only_the_common_labels():
    """Default SFM metrics have no interface label, transceiver ones do."""
    labels = {"instance": "sfm:9191", "job": "telegraf_feed", "switch_id": "AI-1"}

    assert sfm_metrics_func._identity(
        labels, SFM_DEFAULT_METRIC_IDENTITY_LABELS,
    ) is not None
    assert sfm_metrics_func._identity(labels, SFM_METRIC_IDENTITY_LABELS) is None

def test_transceiver_metrics_skip_when_the_collector_has_no_support(
        monkeypatch):
    """Missing DOM metrics skip with the evidence when the collector lacks them."""
    monkeypatch.setattr(sfm_metrics_func, "load_sfm_context", lambda **_: {})
    monkeypatch.setattr(sfm_metrics_func, "_poll_metrics", _failing_poll)
    monkeypatch.setattr(
        sfm_metrics_func, "detect_sfm_transceiver_support",
        lambda _context: {
            "supported": False, "hits": 0, "image": "snf-telegraf:2.0.0.0072",
        },
    )

    result = sfm_metrics_func.verify_sfm_metrics_in_victoria(None)

    assert result["skipped"] is True
    assert "snf-telegraf:2.0.0.0072" in result["details"]

@pytest.mark.parametrize("supported", [True, None])
def test_transceiver_metrics_fail_when_support_exists_or_is_unknown(
        monkeypatch, supported):
    """Missing DOM metrics still fail if the collector could produce them."""
    monkeypatch.setattr(sfm_metrics_func, "load_sfm_context", lambda **_: {})
    monkeypatch.setattr(sfm_metrics_func, "_poll_metrics", _failing_poll)
    monkeypatch.setattr(
        sfm_metrics_func, "detect_sfm_transceiver_support",
        lambda _context: {"supported": supported, "hits": 1, "image": "x"},
    )

    result = sfm_metrics_func.verify_sfm_metrics_in_victoria(None)

    assert result["success"] is False
    assert "Missing SFM metrics" in result["error"]

def test_transceiver_metrics_pass_without_probing_the_collector(monkeypatch):
    """Present metrics pass and never open the SFM SSH session."""
    monkeypatch.setattr(sfm_metrics_func, "load_sfm_context", lambda **_: {})
    monkeypatch.setattr(
        sfm_metrics_func, "_poll_metrics",
        lambda *_args, **_kwargs: {"success": True, "details": "ok"},
    )

    def fail_probe(_context):
        raise AssertionError("collector probe must not run")

    monkeypatch.setattr(
        sfm_metrics_func, "detect_sfm_transceiver_support", fail_probe,
    )

    assert sfm_metrics_func.verify_sfm_metrics_in_victoria(None)["success"]
