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

"""Unit tests for OME and SFM feed prerequisites.

OME sends telemetry only for devices in power monitoring and alerts only when
it raises one; SFM produces transceiver metrics only when its collector has a
transceiver subscription. The tests must tell those cases from a real failure.
"""

# pylint: disable=protected-access  # the tests exercise private helpers

import importlib.util
import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from library.functions import ome_func, sfm_func, sfm_metrics_func
from library.vars.sfm_vars import (
    SFM_DEFAULT_METRIC_IDENTITY_LABELS,
    SFM_METRIC_IDENTITY_LABELS,
)

OME_FVT = (
    Path(__file__).resolve().parents[1] / "fvt/deploy/sources/test_ome.py"
)


def _load_ome_fvt():
    """Import the OME FVT module without collecting its tests."""
    spec = importlib.util.spec_from_file_location("ome_fvt_under_test", OME_FVT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _curl(stdout, rc=0):
    """Build a fake curl result."""
    return SimpleNamespace(rc=rc, stdout=stdout, stderr="")


def _api_error(message_id, message="A general error has occurred."):
    """Build an OME API error body."""
    return json.dumps({"error": {
        "code": "Base.1.0.GeneralError",
        "message": message,
        "@Message.ExtendedInfo": [{"MessageId": message_id}],
    }})


@pytest.mark.parametrize("stdout, rc, expected", [
    (json.dumps({"value": []}), 0, "ok"),
    (_api_error("CGEN1006"), 0, "unsupported"),
    (_api_error("CGEN1234"), 0, "error"),
    (json.dumps({"error": {"code": "Base", "message": "Unauthorized"}}),
     0, "auth"),
    ("", 7, "unreachable"),
    ("not json", 0, "unreachable"),
])
def test_ome_get_classifies_the_outcome(monkeypatch, stdout, rc, expected):
    """A missing URI is told apart from auth, API and connection errors."""
    monkeypatch.setattr(
        ome_func, "_run_ome_api_command", lambda *args: _curl(stdout, rc),
    )

    _data, status = ome_func._ome_get(None, "ome", "admin", "secret", "x")

    assert status == expected


@pytest.mark.parametrize("answer, state, count", [
    (({"@odata.count": 12, "value": [{}] * 12}, "ok"), "monitored", 12),
    (({"@odata.count": 0, "value": []}, "ok"), "none", 0),
    (({"value": []}, "ok"), "none", 0),
    ((None, "unreachable"), "unknown", 0),
    (({"error": {}}, "auth"), "unknown", 0),
])
def test_ome_power_monitoring_state(monkeypatch, answer, state, count):
    """Only a reachable PowerService decides monitored or none."""
    monkeypatch.setattr(ome_func, "_ome_get", lambda *args: answer)

    result = ome_func.get_ome_power_monitoring(None, "ome", "admin", "secret")

    assert (result["state"], result["monitored_count"]) == (state, count)


def test_ome_power_monitoring_reports_missing_power_service(monkeypatch):
    """An OME without the PowerService is unsupported and names its version."""
    def fake_get(_host, _ip, _user, _secret, path):
        if path == "PowerService/MonitoredDevices":
            return {"error": {}}, "unsupported"
        return {"Version": "4.1.0"}, "ok"

    monkeypatch.setattr(ome_func, "_ome_get", fake_get)

    result = ome_func.get_ome_power_monitoring(None, "ome", "admin", "secret")

    assert result["state"] == "unsupported"
    assert result["version"] == "4.1.0"


def test_add_ome_monitored_devices_posts_every_device_id(monkeypatch):
    """AddDevices receives the id of each OME device and reports the count."""
    calls = []
    monkeypatch.setattr(
        ome_func, "_ome_get",
        lambda *args: ({"value": [{"Id": 10102}, {"Id": 10103}]}, "ok"),
    )

    def fake_run(_host, template, _user, _secret, *args):
        calls.append((template, args))
        return _curl('{"Status": "SUCCESS"}HTTP_CODE:200')

    monkeypatch.setattr(ome_func, "_run_ome_api_command", fake_run)

    result = ome_func.add_ome_monitored_devices(None, "ome", "admin", "secret")

    assert result == {"success": True, "added": 2, "error": ""}
    template, args = calls[0]
    assert template == "ome_add_power_devices"
    assert json.loads(args[0]) == {"Ids": [10102, 10103]}
    assert args[1].endswith("/api/PowerService/Actions/PowerService.AddDevices")


@pytest.mark.parametrize("devices, stdout", [
    (({"value": []}, "ok"), ""),
    (({"value": [{"Id": 1}]}, "ok"), '{"error": {}}HTTP_CODE:500'),
    ((None, "unreachable"), ""),
])
def test_add_ome_monitored_devices_reports_failures(
        monkeypatch, devices, stdout):
    """No devices, a rejected request or an unreachable OME is a failure."""
    monkeypatch.setattr(ome_func, "_ome_get", lambda *args: devices)
    monkeypatch.setattr(
        ome_func, "_run_ome_api_command", lambda *args: _curl(stdout),
    )

    result = ome_func.add_ome_monitored_devices(None, "ome", "admin", "secret")

    assert result["success"] is False
    assert result["added"] == 0
    assert result["error"]


def test_parse_ome_timestamp_accepts_the_ome_formats():
    """OME UTC timestamps parse with or without fractions and an ISO form."""
    assert ome_func.parse_ome_timestamp("2026-12-09 18:16:48.499") == (
        datetime(2026, 12, 9, 18, 16, 48, 499000)
    )
    assert ome_func.parse_ome_timestamp("2026-12-09T18:16:48Z") == (
        datetime(2026, 12, 9, 18, 16, 48)
    )
    assert ome_func.parse_ome_timestamp("yesterday") is None
    assert ome_func.parse_ome_timestamp(None) is None


@pytest.mark.parametrize("newest, since, expected", [
    (None, datetime(2026, 12, 15), False),
    (datetime(2026, 12, 9), datetime(2026, 12, 15), False),
    (datetime(2026, 12, 16), datetime(2026, 12, 15), True),
    (datetime(2026, 12, 9), None, True),
])
def test_ome_alert_forwarding_is_expected_only_for_new_alerts(
        newest, since, expected):
    """A missing or older alert is no failure; unknown timing still fails."""
    assert ome_func.ome_alert_forwarding_expected(newest, since) is expected


def test_ome_alert_state_uses_the_oldest_sync_history_entry(monkeypatch):
    """Forwarding began at the oldest sync history entry of the forwarder."""
    def fake_get(_host, _ip, _user, _secret, path):
        if path.startswith("AlertService/Alerts"):
            return {"value": [{"TimeStamp": "2026-12-09 18:16:48.499"}]}, "ok"
        return {"value": [
            {"TimeStamp": "2026-12-15 18:00:58.938"},
            {"TimeStamp": "2026-12-15 06:55:24.546"},
        ]}, "ok"

    monkeypatch.setattr(ome_func, "_ome_get", fake_get)

    state = ome_func.get_ome_alert_forwarding_state(
        None, "ome", "admin", "secret",
    )

    assert state["expected"] is False
    assert state["newest_alert"] == "2026-12-09 18:16:48.499"
    assert state["forwarding_since"] == "2026-12-15 06:55:24"


def test_ome_alert_state_stays_expected_when_the_api_fails(monkeypatch):
    """An unreadable OME never hides a missing alert topic."""
    monkeypatch.setattr(
        ome_func, "_ome_get", lambda *args: (None, "unreachable"),
    )

    state = ome_func.get_ome_alert_forwarding_state(
        None, "ome", "admin", "secret",
    )

    assert state["expected"] is True
    assert state["error"]


def _fvt_with(monkeypatch, monitoring, auto_add=False, added=None):
    """Load the OME FVT module with fake OME answers."""
    module = _load_ome_fvt()
    monkeypatch.setattr(
        module, "_get_ome_credentials", lambda: ("ome", "admin", "secret"),
    )
    monkeypatch.setattr(
        module, "get_ome_power_monitoring", lambda *args: monitoring,
    )
    monkeypatch.setattr(
        module, "load_test_config",
        lambda: {"ome_auto_add_monitored_devices": auto_add},
    )
    monkeypatch.setattr(
        module, "add_ome_monitored_devices",
        lambda *args: added or {"success": True, "added": 12, "error": ""},
    )
    return module


def test_telemetry_is_not_expected_without_a_power_service(monkeypatch):
    """OME without PowerService cannot send telemetry: skip with its version."""
    module = _fvt_with(
        monkeypatch, {"state": "unsupported", "version": "4.1.0"},
    )

    reason = module._ome_feed_reason(None, "ome.telemetry")

    assert "4.1.0" in reason
    assert "PowerService" in reason


def test_telemetry_is_not_expected_without_monitored_devices(monkeypatch):
    """With no monitored devices the skip tells how to add them."""
    module = _fvt_with(monkeypatch, {"state": "none"})

    reason = module._ome_feed_reason(None, "ome.telemetry")

    assert "AddDevices" in reason
    assert "ome_auto_add_monitored_devices" in reason


def test_telemetry_is_expected_when_devices_are_monitored(monkeypatch):
    """Monitored devices mean telemetry must arrive, so a gap is a failure."""
    module = _fvt_with(monkeypatch, {"state": "monitored"})

    assert module._ome_feed_reason(None, "ome.telemetry") == ""


def test_telemetry_is_expected_when_ome_cannot_be_queried(monkeypatch):
    """An unreadable OME does not turn a real failure into a skip."""
    module = _fvt_with(monkeypatch, {"state": "unknown"})

    assert module._ome_feed_reason(None, "ome.telemetry") == ""


def test_auto_add_enables_the_feed_and_skips_a_just_enabled_failure(
        monkeypatch):
    """The opt-in adds the devices and defers a first-hour data gap."""
    module = _fvt_with(monkeypatch, {"state": "none"}, auto_add=True)

    assert module._ome_feed_reason(None, "ome.telemetry") == ""
    assert module._ome_devices_added == 12
    with pytest.raises(pytest.skip.Exception) as skipped:
        module._skip_if_feed_just_enabled("ome.telemetry")
    assert "12 device(s)" in str(skipped.value)
    module._skip_if_feed_just_enabled("ome.alerts")


def test_auto_add_failure_keeps_the_telemetry_skip_reason(monkeypatch):
    """A rejected AddDevices still skips and tells why."""
    module = _fvt_with(
        monkeypatch, {"state": "none"}, auto_add=True,
        added={"success": False, "added": 0, "error": "HTTP 403"},
    )

    reason = module._ome_feed_reason(None, "ome.telemetry")

    assert "HTTP 403" in reason
    assert module._ome_devices_added == 0


@pytest.mark.parametrize("topic", [
    "ome.inventory", "ome.health", "ome.auditlogs", "ldms",
])
def test_other_topics_are_always_expected(monkeypatch, topic):
    """Only telemetry and alerts depend on OME having such data."""
    module = _fvt_with(monkeypatch, {"state": "none"})

    assert module._ome_feed_reason(None, topic) == ""


def test_alerts_are_not_expected_without_a_new_alert(monkeypatch):
    """No alert since forwarding began skips the alert tests with the date."""
    module = _fvt_with(monkeypatch, {"state": "monitored"})
    monkeypatch.setattr(
        module, "get_ome_alert_forwarding_state",
        lambda *args: {
            "expected": False, "newest_alert": "2026-12-09 18:16:48.499",
            "forwarding_since": "2026-12-15 06:55:24", "error": "",
        },
    )

    reason = module._ome_feed_reason(None, "ome.alerts")

    assert "2026-12-09 18:16:48.499" in reason


def test_alerts_are_expected_when_a_new_alert_exists(monkeypatch):
    """A newer alert with an empty topic must fail, not skip."""
    module = _fvt_with(monkeypatch, {"state": "monitored"})
    monkeypatch.setattr(
        module, "get_ome_alert_forwarding_state",
        lambda *args: {"expected": True, "newest_alert": "x",
                       "forwarding_since": "y", "error": ""},
    )

    assert module._ome_feed_reason(None, "ome.alerts") == ""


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


def _failing_poll(*_args, **_kwargs):
    """Fake poll that finds none of the transceiver metrics."""
    raise sfm_metrics_func._SfmMissingMetricsError("Missing SFM metrics")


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
