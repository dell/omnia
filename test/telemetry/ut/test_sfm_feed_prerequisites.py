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

SFM produces the transceiver (DOM) metrics only on some builds and switches.
The test asks SFM's own Prometheus first: it skips when SFM holds none and fails
when SFM has them but VictoriaMetrics does not. A probe that cannot run never
skips. The housekeeping metrics are verified by their own test case.
"""

import json

import pytest

from library.functions import sfm_func, sfm_metrics_func
from library.vars.sfm_vars import (
    SFM_HOUSEKEEPING_IDENTITY_LABELS,
    SFM_HOUSEKEEPING_METRICS,
    SFM_METRIC_IDENTITY_LABELS,
)

# pylint: disable=protected-access  # the tests exercise private helpers


def _answer(result):
    """Build a successful Prometheus instant query answer."""
    return json.dumps({
        "status": "success",
        "data": {"resultType": "vector", "result": result},
    })


@pytest.mark.parametrize("output, expected", [
    (_answer([]), 0),
    (_answer([{"metric": {}, "value": [1797357623, "3"]}]), 3),
    ("noise\n" + _answer([{"metric": {}, "value": [1, "2"]}]) + "\n", 2),
    (json.dumps({"status": "error", "data": {}}), None),
    ("not an answer", None),
    ("", None),
])
def test_parse_prometheus_series_count(output, expected):
    """The SFM Prometheus answer gives its series count, or None if unreadable."""
    assert sfm_func.parse_prometheus_series_count(output) == expected


def test_housekeeping_metrics_need_only_the_feed_labels():
    """Housekeeping metrics carry the feed labels only, with no switch or interface."""
    labels = {"instance": "sfm:9191", "job": "telegraf_feed"}

    assert sfm_metrics_func._identity(
        labels, SFM_HOUSEKEEPING_IDENTITY_LABELS,
    ) is not None
    assert sfm_metrics_func._identity(labels, SFM_METRIC_IDENTITY_LABELS) is None
    assert all('{job="telegraf_feed"}' in metric for metric in SFM_HOUSEKEEPING_METRICS)


def _missing_in_victoria(*_args, **_kwargs):
    """Fake poll that finds none of the transceiver metrics."""
    raise sfm_metrics_func._SfmMetricError(
        "Missing SFM metrics in VictoriaMetrics: transceiver_dom_voltage_value"
    )


def _patch_probe(monkeypatch, probe):
    """Make the SFM source probe return ``probe``."""
    monkeypatch.setattr(sfm_metrics_func, "load_sfm_context", lambda **_: {})
    monkeypatch.setattr(
        sfm_metrics_func, "count_sfm_prometheus_series",
        lambda _context, _metrics: probe,
    )


def test_transceiver_metrics_skip_when_sfm_produces_none(monkeypatch):
    """SFM Prometheus holds none: skip with the image, never poll Victoria."""
    _patch_probe(monkeypatch, {
        "series": 0, "image": "snf-telegraf:2.0.0.0072", "error": "",
    })

    def fail_poll(*_args, **_kwargs):
        raise AssertionError("VictoriaMetrics must not be polled")

    monkeypatch.setattr(sfm_metrics_func, "_poll_metrics", fail_poll)

    result = sfm_metrics_func.verify_sfm_metrics_in_victoria(None)

    assert result["skipped"] is True
    assert "snf-telegraf:2.0.0.0072" in result["details"]


def test_transceiver_metrics_fail_when_sfm_has_them_but_victoria_does_not(
        monkeypatch):
    """SFM produces the metrics, so a gap in VictoriaMetrics is a failure."""
    _patch_probe(monkeypatch, {"series": 3, "image": "x", "error": ""})
    monkeypatch.setattr(sfm_metrics_func, "_poll_metrics", _missing_in_victoria)

    result = sfm_metrics_func.verify_sfm_metrics_in_victoria(None)

    assert result["success"] is False
    assert "Missing SFM metrics" in result["error"]


@pytest.mark.parametrize("ssh_fails", [False, True])
def test_transceiver_metrics_fail_not_skip_when_the_probe_cannot_run(
        monkeypatch, ssh_fails):
    """An unreadable SFM (query error or no SSH values) never skips."""
    def context(require_ssh=False, **_):
        if require_ssh and ssh_fails:
            raise ValueError("SFM SSH credentials are missing")
        return {}

    monkeypatch.setattr(sfm_metrics_func, "load_sfm_context", context)
    monkeypatch.setattr(
        sfm_metrics_func, "count_sfm_prometheus_series",
        lambda _context, _metrics: {"series": None, "image": "x", "error": "e"},
    )
    monkeypatch.setattr(sfm_metrics_func, "_poll_metrics", _missing_in_victoria)

    result = sfm_metrics_func.verify_sfm_metrics_in_victoria(None)

    assert result["success"] is False
    assert not result.get("skipped")


def test_transceiver_metrics_pass_when_sfm_and_victoria_have_them(monkeypatch):
    """Metrics produced by SFM and present in VictoriaMetrics pass."""
    _patch_probe(monkeypatch, {"series": 3, "image": "x", "error": ""})
    monkeypatch.setattr(
        sfm_metrics_func, "_poll_metrics",
        lambda *_args, **_kwargs: {"success": True, "details": "ok"},
    )

    assert sfm_metrics_func.verify_sfm_metrics_in_victoria(None)["success"]
