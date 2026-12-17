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

"""Unit tests for OME feed prerequisites.

OME sends telemetry only for devices in power monitoring and alerts only when
it raises one. The source decides: a category OME logged a transfer of (done or
failed), or a topic that holds records, is expected to carry data; only when OME
sent nothing is the check skipped with the reason. When OME or Kafka cannot be
read, nothing is skipped.
"""

import importlib.util
import itertools
import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from library.functions import ome_func

# pylint: disable=protected-access  # the tests exercise private helpers

OME_FVT = (
    Path(__file__).resolve().parents[1] / "fvt/deploy/sources/test_ome.py"
)
KAFKA_CREATED = datetime(2026, 12, 16, 19, 0)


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


def _license(kind="Perpetual", status="1000"):
    """Build the license inventory OME returns for one device."""
    return {"InventoryInfo": [{
        "LicenseType": {"Name": kind}, "LicenseStatus": status,
    }]}


def _fake_ome(devices, licenses, monitored=()):
    """Build a fake ``_ome_get`` for the device, license and monitoring paths."""
    def fake_get(_host, _ip, _user, _secret, path):
        if path.startswith("DeviceService/Devices?"):
            return {"value": [{"Id": i} for i in devices]}, "ok"
        if path.startswith("PowerService/MonitoredDevices?"):
            return {"value": [{"Id": i} for i in monitored]}, "ok"
        if path.startswith("DataForwardingService/CategoryTypes"):
            return {"value": [{"CategoryType": 7, "Name": "Telemetry"}]}, "ok"
        for device_id, answer in licenses.items():
            if f"Devices({device_id})/InventoryDetails" in path:
                return answer
        return None, "unreachable"
    return fake_get


def test_add_ome_monitored_devices_posts_every_device_id(monkeypatch):
    """Only properly licensed, unmonitored devices are added; OME requests are right."""
    calls = []
    licenses = {
        10102: (_license(), "ok"),
        10103: (_license("Subscription"), "ok"),
        10104: (_license("Evaluation"), "ok"),
    }
    monkeypatch.setattr(ome_func, "_ome_get", _fake_ome(licenses, licenses))

    def fake_run(_host, template, _user, _secret, *args):
        calls.append((template, args))
        return _curl('{"Status": "SUCCESS"}HTTP_CODE:200')

    monkeypatch.setattr(ome_func, "_run_ome_api_command", fake_run)

    result = ome_func.add_ome_monitored_devices(None, "ome", "admin", "secret")

    assert result == {
        "success": True, "added": 2, "already": 0, "rejected": 0,
        "unlicensed": 1, "error": "",
    }
    template, args = calls[0]
    assert template == "ome_add_power_devices"
    assert json.loads(args[0]) == {"Ids": [10102, 10103]}
    assert args[1].endswith("/api/PowerService/Actions/PowerService.AddDevices")

    # A device that is already monitored is not added again.
    calls.clear()
    monkeypatch.setattr(
        ome_func, "_ome_get", _fake_ome(licenses, licenses, monitored=[10102]),
    )
    already = ome_func.add_ome_monitored_devices(None, "ome", "admin", "secret")
    assert json.loads(calls[0][1][0]) == {"Ids": [10103]}
    assert already["already"] == 1

    # Everything licensed is already monitored: no request is sent at all.
    calls.clear()
    monkeypatch.setattr(
        ome_func, "_ome_get",
        _fake_ome(licenses, licenses, monitored=[10102, 10103]),
    )
    nothing = ome_func.add_ome_monitored_devices(None, "ome", "admin", "secret")
    assert (nothing["success"], nothing["added"], nothing["already"]) == (True, 0, 2)
    assert not calls

    # One device OME cannot monitor rejects the whole request: add one by one.
    calls.clear()
    monkeypatch.setattr(ome_func, "_ome_get", _fake_ome(licenses, licenses))

    def reject_bulk(_host, _template, _user, _secret, *args):
        ids = json.loads(args[0])["Ids"]
        calls.append(ids)
        if len(ids) > 1 or ids == [10103]:
            return _curl('{"error": {}}HTTP_CODE:400')
        return _curl('{"Status": "SUCCESS"}HTTP_CODE:200')

    monkeypatch.setattr(ome_func, "_run_ome_api_command", reject_bulk)

    partial = ome_func.add_ome_monitored_devices(None, "ome", "admin", "secret")

    assert (
        partial["success"], partial["added"], partial["rejected"],
        partial["unlicensed"],
    ) == (True, 1, 1, 1)
    assert calls == [[10102, 10103], [10102], [10103]]

    # The telemetry on-demand transfer uses the category type OME reports.
    calls.clear()

    def fake_transfer(_host, template, _user, _secret, *args):
        calls.append((template, args))
        return _curl('0HTTP_CODE:200')

    monkeypatch.setattr(ome_func, "_run_ome_api_command", fake_transfer)

    assert ome_func.request_ome_telemetry_transfer(
        None, "ome", "admin", "secret",
    ) == {"success": True, "error": ""}
    assert json.loads(calls[0][1][0]) == {
        "Id": 10, "CategoryType": 7, "TransferType": "Delta",
    }
    assert calls[0][1][1].endswith("DataForwardingService.OnDemandTransfer")


@pytest.mark.parametrize("devices, licenses, stdout", [
    (({"value": []}, "ok"), {}, ""),
    (({"value": [{"Id": 1}]}, "ok"), {1: (_license(), "ok")},
     '{"error": {}}HTTP_CODE:500'),
    (({"value": [{"Id": 1}]}, "ok"), {1: (_license("Evaluation"), "ok")}, ""),
    ((None, "unreachable"), {}, ""),
])
def test_add_ome_monitored_devices_reports_failures(
        monkeypatch, devices, licenses, stdout):
    """No devices, no proper license, a rejected request or no OME is a failure."""
    def fake_get(_host, _ip, _user, _secret, path):
        if path.startswith("DeviceService/Devices?"):
            return devices
        for device_id, answer in licenses.items():
            if f"Devices({device_id})/InventoryDetails" in path:
                return answer
        return {"value": []}, "ok"

    monkeypatch.setattr(ome_func, "_ome_get", fake_get)
    monkeypatch.setattr(
        ome_func, "_run_ome_api_command", lambda *args: _curl(stdout),
    )

    result = ome_func.add_ome_monitored_devices(None, "ome", "admin", "secret")

    assert result["success"] is False
    assert result["added"] == 0
    assert result["error"]


def test_ome_transfer_history_counts_per_category_and_status(monkeypatch):
    """The sync history is summed per category and status; unreadable is unknown."""
    entries = (
        [{"Category": "Health", "Status": "COMPLETED"}] * 2
        + [{"Category": "Health", "Status": "FAILED"}]
        + [{"Category": "Alerts", "Status": "COMPLETED"}, {"Status": "x"}]
    )
    monkeypatch.setattr(
        ome_func, "_ome_get", lambda *args: ({"value": entries}, "ok"),
    )

    history = ome_func.get_ome_transfer_history(None, "ome", "admin", "secret")

    assert history == {"state": "ok", "transfers": {
        "Health": {"COMPLETED": 2, "FAILED": 1},
        "Alerts": {"COMPLETED": 1},
    }}
    monkeypatch.setattr(
        ome_func, "_ome_get", lambda *args: (None, "unreachable"),
    )
    assert ome_func.get_ome_transfer_history(
        None, "ome", "admin", "secret",
    ) == {"state": "unknown", "transfers": {}}

    # Only transfers since OME began delivering to the current Kafka count: a
    # failure before the first completed transfer proves nothing.
    dated = [
        {"Category": "Alerts", "Status": "COMPLETED",
         "TimeStamp": "2026-12-16 18:17:10.001"},
        {"Category": "Telemetry", "Status": "FAILED",
         "TimeStamp": "2026-12-16 19:05:00.000"},
        {"Category": "Health", "Status": "COMPLETED",
         "TimeStamp": "2026-12-16 19:20:00.000"},
        {"Category": "Telemetry", "Status": "FAILED",
         "TimeStamp": "2026-12-16 19:35:00.000"},
        {"Category": "Health", "Status": "FAILED", "TimeStamp": "not a time"},
    ]
    monkeypatch.setattr(
        ome_func, "_ome_get", lambda *args: ({"value": dated}, "ok"),
    )
    assert ome_func.get_ome_transfer_history(
        None, "ome", "admin", "secret", since=datetime(2026, 12, 16, 19, 0),
    ) == {"state": "ok", "transfers": {
        "Health": {"COMPLETED": 1}, "Telemetry": {"FAILED": 1},
    }}
    assert ome_func.get_ome_transfer_history(
        None, "ome", "admin", "secret", since=datetime(2026, 12, 16, 21, 0),
    ) == {"state": "ok", "transfers": {}}
    assert ome_func.parse_ome_timestamp("2026-12-16T19:00:01Z") == datetime(
        2026, 12, 16, 19, 0, 1,
    )
    assert ome_func.parse_ome_timestamp("yesterday") is None


@pytest.mark.parametrize("counts, attempted", [
    ({"COMPLETED": 1}, True),
    ({"FAILED": 3}, True),
    ({}, False),
])
def test_ome_category_attempted_counts_done_and_failed_transfers(
        counts, attempted):
    """A failed transfer is an attempt too; no entry means OME sent nothing."""
    history = {"state": "ok", "transfers": {"Alerts": counts} if counts else {}}

    assert ome_func.ome_category_attempted(history, "Alerts") is attempted


@pytest.mark.parametrize("answer, expected", [
    (({"value": [{"TimeStamp": "2026-12-16 18:16:48.955"}]}, "ok"),
     "2026-12-16 18:16:48.955"),
    (({"value": []}, "ok"), "none"),
    ((None, "unreachable"), "unknown"),
])
def test_ome_newest_alert(monkeypatch, answer, expected):
    """The newest alert is read, or reported as none or unknown."""
    monkeypatch.setattr(ome_func, "_ome_get", lambda *args: answer)

    assert ome_func.get_ome_newest_alert(
        None, "ome", "admin", "secret",
    ) == expected


def _fvt_with(monkeypatch, transfers, records=False, monitoring=None,
              auto_add=False, added=None, history_state="ok", attempts=1,
              kafka_script=None, transfer_ok=True, clock_step=100):
    """Load the OME FVT module with fake OME and Kafka answers.

    ``transfers`` is the per-category history; ``records`` tells whether the
    topic holds records; the returned module records the Kafka probes.
    """
    module = _load_ome_fvt()
    module.kafka_probes = []
    monkeypatch.setattr(
        module, "_get_ome_credentials", lambda: ("ome", "admin", "secret"),
    )
    module.history_since = "unset"

    def history(*_args, since=None):
        module.history_since = since
        return {"state": history_state, "transfers": transfers}

    monkeypatch.setattr(module, "get_ome_transfer_history", history)
    monkeypatch.setattr(
        module, "get_kafka_created_at", lambda _host: KAFKA_CREATED,
    )
    monkeypatch.setattr(
        module, "get_ome_pipeline_context", lambda _host: {"identifier": "ome"},
    )

    script = list(kafka_script) if kafka_script else []

    def probe(_host, topic, timeout_seconds):
        module.kafka_probes.append((topic, timeout_seconds))
        success = script.pop(0) if script else records
        return {"success": success, "attempts": attempts}

    monkeypatch.setattr(module, "verify_ome_data_in_kafka", probe)
    states = list(monitoring) if isinstance(monitoring, list) else [
        monitoring or {"state": "none", "monitored_count": 0},
    ]
    monkeypatch.setattr(
        module, "get_ome_power_monitoring",
        lambda *args: states.pop(0) if len(states) > 1 else states[0],
    )
    clock = itertools.count(0, clock_step)
    module.time = SimpleNamespace(monotonic=lambda: next(clock), sleep=lambda _s: None)
    monkeypatch.setattr(
        module, "get_ome_newest_alert", lambda *args: "2026-12-09 18:16:48.499",
    )
    monkeypatch.setattr(
        module, "load_test_config",
        lambda: {"ome_auto_add_monitored_devices": auto_add},
    )
    module.transfers = []

    def transfer(*_args):
        module.transfers.append(True)
        return {"success": transfer_ok, "error": ""}

    monkeypatch.setattr(module, "request_ome_telemetry_transfer", transfer)
    monkeypatch.setattr(
        module, "add_ome_monitored_devices",
        lambda *args: added or {
            "success": True, "added": 12, "already": 0, "rejected": 0,
            "unlicensed": 3, "error": "",
        },
    )
    return module


@pytest.mark.parametrize("counts", [{"COMPLETED": 1}, {"FAILED": 5}])
def test_feed_is_expected_when_ome_logged_a_transfer(monkeypatch, counts):
    """A logged transfer, done or failed, means data is expected: no probing."""
    module = _fvt_with(monkeypatch, {"Telemetry": counts})

    assert module._ome_feed_reason(None, "ome.telemetry") == ""
    assert not module.kafka_probes


def test_feed_is_expected_when_kafka_holds_records_anyway(monkeypatch):
    """Records in Kafka prove OME sent data even if its history rolled over."""
    module = _fvt_with(monkeypatch, {}, records=True)

    assert module._ome_feed_reason(None, "ome.telemetry") == ""
    assert module.kafka_probes[0][0] == "ome.telemetry"


def test_telemetry_is_not_expected_without_a_power_service(monkeypatch):
    """OME sent nothing and has no PowerService: skip and name the version."""
    module = _fvt_with(
        monkeypatch, {}, monitoring={"state": "unsupported", "version": "4.1.0"},
    )

    reason = module._ome_feed_reason(None, "ome.telemetry")

    assert "no Telemetry data" in reason
    assert "4.1.0" in reason


def test_telemetry_is_not_expected_without_monitored_devices(monkeypatch):
    """OME sent nothing and monitors no device: the skip tells how to add them."""
    module = _fvt_with(monkeypatch, {})

    reason = module._ome_feed_reason(None, "ome.telemetry")

    assert "AddDevices" in reason
    assert "ome_auto_add_monitored_devices" in reason


def test_telemetry_waits_for_the_next_transfer_when_monitored(
        monkeypatch, capsys):
    """Monitored devices: ask OME now, check Kafka every minute, print the progress."""
    monitored = {"state": "monitored", "monitored_count": 3}
    module = _fvt_with(monkeypatch, {}, monitoring=monitored)

    reason = module._ome_feed_reason(None, "ome.telemetry")

    assert module.transfers == [True]
    assert "3 device(s)" in reason
    assert "16 minutes" in reason
    assert "every 15 minutes" in reason
    assert "Waiting for OME telemetry in 'ome.telemetry': not there yet" in (
        capsys.readouterr().out
    )

    # The telemetry arrives on a later check: it is expected, and the output says so.
    module = _fvt_with(
        monkeypatch, {}, monitoring=monitored, kafka_script=[False, False, True],
    )
    assert module._ome_feed_reason(None, "ome.telemetry") == ""
    assert "OME telemetry reached 'ome.telemetry'" in capsys.readouterr().out
    assert module.kafka_probes[-1][1] == 60

    # Without devices in power monitoring nothing is requested or waited for.
    module = _fvt_with(monkeypatch, {})
    module._ome_feed_reason(None, "ome.telemetry")
    assert module.transfers == []
    assert len(module.kafka_probes) == 1


def test_auto_add_adds_the_devices_and_says_so(monkeypatch, capsys):
    """The opt-in adds the licensed devices, prints the counts and then waits."""
    states = [
        {"state": "none", "monitored_count": 0},
        {"state": "monitored", "monitored_count": 12},
    ]
    module = _fvt_with(monkeypatch, {}, auto_add=True, monitoring=states)

    reason = module._ome_feed_reason(None, "ome.telemetry")

    printed = capsys.readouterr().out
    assert "12 device(s) added, 0 already monitored, 3 not attempted" in printed
    assert "12 device(s) added" in reason
    assert "3 not attempted" in reason
    assert module.transfers == [True]

    # With everything added before, the opt-in only reports it.
    module = _fvt_with(
        monkeypatch, {}, auto_add=True,
        monitoring={"state": "monitored", "monitored_count": 9},
        added={
            "success": True, "added": 0, "already": 9, "rejected": 0,
            "unlicensed": 3, "error": "",
        },
    )
    module._ome_feed_reason(None, "ome.telemetry")
    assert "0 device(s) added, 9 already monitored" in capsys.readouterr().out


def test_auto_add_failure_keeps_the_reason_and_the_error(monkeypatch):
    """A rejected AddDevices still skips and tells why."""
    module = _fvt_with(
        monkeypatch, {}, auto_add=True,
        added={
            "success": False, "added": 0, "already": 0, "rejected": 12,
            "unlicensed": 0, "error": "HTTP 403",
        },
    )

    reason = module._ome_feed_reason(None, "ome.telemetry")

    assert "HTTP 403" in reason
    assert "AddDevices" in reason


def test_alerts_are_not_expected_when_ome_sent_none(monkeypatch):
    """No alert transfer and no records: skip and show the newest OME alert."""
    module = _fvt_with(monkeypatch, {})

    reason = module._ome_feed_reason(None, "ome.alerts")

    assert "no Alerts data" in reason
    assert "2026-12-09 18:16:48.499" in reason
    assert module.history_since == KAFKA_CREATED


@pytest.mark.parametrize("history_state, attempts", [("unknown", 1), ("ok", 0)])
def test_feed_is_expected_when_ome_or_kafka_cannot_be_read(
        monkeypatch, history_state, attempts):
    """An unreadable OME history or Kafka probe never turns a gap into a skip."""
    module = _fvt_with(
        monkeypatch, {}, history_state=history_state, attempts=attempts,
    )

    assert module._ome_feed_reason(None, "ome.telemetry") == ""


@pytest.mark.parametrize("topic", [
    "ome.inventory", "ome.health", "ome.auditlogs", "ldms",
])
def test_other_topics_are_always_expected(monkeypatch, topic):
    """Only telemetry and alerts depend on OME having such data."""
    module = _fvt_with(monkeypatch, {})

    assert module._ome_feed_reason(None, topic) == ""
    assert not module.kafka_probes
