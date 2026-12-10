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

"""Unit tests for the PowerVault telemetry exporter against a fake array API."""

import base64
import importlib.util
import json
import shutil
import ssl
import subprocess
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl not installed")

REPO_ROOT = Path(__file__).resolve().parents[3]
EXPORTER = REPO_ROOT / "src/telemetry/roles/deploy_powervault/files/powervault_exporter.py"

spec = importlib.util.spec_from_file_location("powervault_exporter", EXPORTER)
exporter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exporter)

SESSION_KEY = "abc123sessionkey"
USER, PASSWORD = "monitor", "s3cret"

SYSTEM_RESPONSE = {
    "system": [{
        "object-name": "system-information",
        "meta": "/meta/system",
        "system-name": "ME5024-A",
        "midplane-serial-number": "00C0FFEE1234",
        "health": "OK",
        "health-numeric": 0,
        "health-reason": "",
        "number-of-controllers": "2",
        "total-size": "123456789",
    }],
    "status": [{"response-type": "Success", "response": "Command completed.", "return-code": 0}],
}
CONTROLLER_STATS = {
    "controller-statistics": [
        {"object-name": "controller-statistic", "durable-id": "controller_A", "iops": "150",
         "bytes-per-second-numeric": 2048, "time-stamp": "2026-12-08 10:00:00",
         "cpu-load": "12"},
        {"object-name": "controller-statistic", "durable-id": "controller_B", "iops": "75",
         "bytes-per-second-numeric": 1024, "time-stamp": "2026-12-08 10:00:00",
         "cpu-load": "7"},
    ],
    "status": [{"response-type": "Success", "response": "Command completed.", "return-code": 0}],
}


REAL_SYSTEM_RESPONSE = json.loads(
    (REPO_ROOT / "test/telemetry/ut/data/powervault_show_system.json").read_text(encoding="utf-8"))
DATA = REPO_ROOT / "test/telemetry/ut/data"
REAL_CONTROLLER_RESPONSE = json.loads((DATA / "powervault_show_controller_statistics.json").read_text(encoding="utf-8"))
REAL_DISKS_RESPONSE = json.loads((DATA / "powervault_show_disks.json").read_text(encoding="utf-8"))
REAL_VOLUMES_RESPONSE = json.loads((DATA / "powervault_show_volumes.json").read_text(encoding="utf-8"))
REAL_SENSORS_RESPONSE = json.loads((DATA / "powervault_show_sensor_status.json").read_text(encoding="utf-8"))
REAL_PORTS_RESPONSE = json.loads((DATA / "powervault_show_ports.json").read_text(encoding="utf-8"))
REAL_FANS_RESPONSE = json.loads((DATA / "powervault_show_fans.json").read_text(encoding="utf-8"))
INVALID_SESSION_RESPONSE = json.loads(
    (REPO_ROOT / "test/telemetry/ut/data/powervault_invalid_session.json").read_text(encoding="utf-8"))


class FakeArray(BaseHTTPRequestHandler):
    """Minimal PowerVault ME API: /api/login and /api/show/*."""

    logins = 0
    reject_next_session = False
    reject_with_json_200 = False

    def log_message(self, fmt, *args):
        return

    def _send(self, body, code=200):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        if self.path == "/api/login":
            expected = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
            if self.headers.get("Authorization") != expected:
                self._send({"status": [{"response-type": "Error", "response": "Authentication failure"}]}, 401)
                return
            type(self).logins += 1
            self._send({"status": [{"response-type": "Success", "response": SESSION_KEY, "return-code": 1}]})
            return
        if type(self).reject_with_json_200:
            type(self).reject_with_json_200 = False
            self._send(INVALID_SESSION_RESPONSE)
            return
        if type(self).reject_next_session:
            type(self).reject_next_session = False
            self._send({"status": [{"response-type": "Error", "response": "Invalid sessionKey"}]}, 401)
            return
        if self.headers.get("sessionKey") != SESSION_KEY or self.headers.get("datatype") != "json":
            self._send({"status": [{"response-type": "Error", "response": "Invalid sessionKey"}]}, 401)
            return
        if self.path == "/api/show/system":
            self._send(SYSTEM_RESPONSE)
        elif self.path == "/api/show/system-full":
            self._send(REAL_SYSTEM_RESPONSE)
        elif self.path == "/api/show/controller-statistics-full":
            self._send(REAL_CONTROLLER_RESPONSE)
        elif self.path == "/api/show/sensor-status":
            self._send(REAL_SENSORS_RESPONSE)
        elif self.path == "/api/show/ports":
            self._send(REAL_PORTS_RESPONSE)
        elif self.path == "/api/show/fans":
            self._send(REAL_FANS_RESPONSE)
        elif self.path == "/api/show/volumes":
            self._send(REAL_VOLUMES_RESPONSE)
        elif self.path == "/api/show/disks":
            self._send(REAL_DISKS_RESPONSE)
        elif self.path == "/api/show/controller-statistics":
            self._send(CONTROLLER_STATS)
        else:
            self._send({"status": [{"response-type": "Error", "response": "Unknown command"}]})


class QuietTLSServer(ThreadingHTTPServer):
    """HTTPS test server that ignores failed handshakes (expected in negative tests)."""

    def handle_error(self, request, client_address):
        return


def make_certificate(directory, name, san="IP:127.0.0.1"):
    """Create a self-signed certificate valid for the given subject alternative name."""
    cert, key = directory / f"{name}.crt", directory / f"{name}.key"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", f"/CN={name}",
         "-addext", f"subjectAltName={san}", "-keyout", str(key), "-out", str(cert)],
        check=True, capture_output=True,
    )
    return cert, key


def start_array(directory, san="IP:127.0.0.1"):
    """Start the fake array over HTTPS; the certificate doubles as its own CA."""
    FakeArray.logins = 0
    FakeArray.reject_next_session = False
    FakeArray.reject_with_json_200 = False
    cert, key = make_certificate(directory, "array", san)
    server = QuietTLSServer(("127.0.0.1", 0), FakeArray)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    server.ca_file = str(cert)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture(name="array")
def fixture_array(tmp_path):
    server = start_array(tmp_path)
    yield server
    server.shutdown()


def make_client(server, password=PASSWORD, ca_file=None):
    return exporter.PowerVaultClient({
        "endpoint": "127.0.0.1", "port": server.server_address[1],
        "login_path": "/api/login", "timeout": 5, "ca_file": ca_file or server.ca_file,
        "username": USER, "password": password,
    })


REQUESTS = [
    {"name": "system", "path": "/api/show/system"},
    {"name": "controller_statistics", "path": "/api/show/controller-statistics"},
]


def metrics_text(server, requests=None, password=PASSWORD, ca_file=None):
    samples, extra = exporter.collect(make_client(server, password, ca_file), requests or REQUESTS)
    return exporter.render(samples, extra)


def test_login_and_metric_conversion(array):
    text = metrics_text(array)
    assert "powervault_up 1" in text
    assert 'powervault_request_success{request="system"} 1' in text
    assert ('powervault_system_health_numeric{midplane_serial_number="00C0FFEE1234",'
            'object="system-information",system_name="ME5024-A"} 0') in text
    assert "powervault_system_number_of_controllers" in text
    assert "powervault_system_total_size" in text


def test_numeric_strings_become_values_and_ids_become_labels(array):
    text = metrics_text(array)
    assert 'powervault_controller_statistics_iops{durable_id="controller_A"' in text
    assert 'powervault_controller_statistics_iops{durable_id="controller_B"' in text
    assert "} 150" in text and "} 75" in text
    assert "powervault_controller_statistics_bytes_per_second_numeric" in text


def test_timestamps_are_not_labels(array):
    assert "time_stamp" not in metrics_text(array)


def test_descriptive_text_goes_to_info_metric_not_value_metrics(array):
    text = metrics_text(array, [REQUESTS[0]])
    value_lines = [line for line in text.splitlines() if line.startswith("powervault_system_health_numeric")]
    assert value_lines and all('health="OK"' not in line for line in value_lines)
    assert 'powervault_system_info{health="OK"' in text


FULL = [{"name": "system", "path": "/api/show/system-full"}]


def lines_for(text, prefix):
    return [line for line in text.splitlines() if line.startswith(prefix)]


def test_real_show_system_scalar_values_and_stable_labels(array):
    text = metrics_text(array, FULL)
    assert "powervault_up 1" in text
    health = lines_for(text, "powervault_system_health_numeric{")
    assert len(health) == 1 and health[0].endswith(" 1")
    for label in ('system_name="me4_fall_iscsi"', 'midplane_serial_number="00C0FFAAAAAA"',
                  'current_node_wwn="208000c0ffaaaaaa"', 'object="system-information"'):
        assert label in health[0]
    assert lines_for(text, "powervault_system_enclosure_count{")[0].endswith(" 1")
    assert lines_for(text, "powervault_system_other_MC_status_numeric{")[0].endswith(" 1532")
    assert lines_for(text, "powervault_system_fde_security_status_numeric{")[0].endswith(" 1")


def test_real_show_system_text_is_in_info_metric_only(array):
    text = metrics_text(array, FULL)
    info = lines_for(text, "powervault_system_info{")
    assert len(info) == 1 and info[0].endswith(" 1")
    for label in ('health="Degraded"', 'vendor_name="DELL EMC"', 'product_id="ME4024"',
                  'health_reason="A subcomponent of this component is unhealthy."'):
        assert label in info[0]
    health = lines_for(text, "powervault_system_health_numeric{")[0]
    assert "health_reason" not in health and 'vendor_name' not in health
    assert "supported_locales" not in text
    assert "time_stamp" not in text and "time-stamp" not in text


def test_real_show_system_nested_lists(array):
    text = metrics_text(array, FULL)
    mode = lines_for(text, "powervault_system_redundancy_mode_numeric{")
    assert len(mode) == 1 and mode[0].endswith(" 10")
    assert lines_for(text, "powervault_system_redundancy_controller_b_status_numeric{")[0].endswith(" 2")
    unhealthy = lines_for(text, "powervault_system_unhealthy_component_health_numeric{")
    assert len(unhealthy) == 2 and all(line.endswith(" 2") for line in unhealthy)
    assert any('component_id="Enclosure 0, Controller B"' in line and 'primary_key="controller_b"' in line
               for line in unhealthy)
    assert any('component_id="Enclosure 0, Power Supply 0"' in line and 'primary_key="psu_0.0"' in line
               for line in unhealthy)
    infos = lines_for(text, "powervault_system_unhealthy_component_info{")
    assert any('health_reason="The power supply is not receiving any input power."' in line for line in infos)
    power_supply = [line for line in infos if 'component_id="Enclosure 0, Power Supply 0"' in line]
    assert power_supply and "health_recommendation" not in power_supply[0]
    controller = [line for line in infos if 'component_id="Enclosure 0, Controller B"' in line]
    assert controller and 'health_recommendation="- Install the missing controller module."' in controller[0]


CONTROLLER = [{"name": "controller_statistics", "path": "/api/show/controller-statistics-full"}]
DISKS = [{"name": "disks", "path": "/api/show/disks"}]


def test_real_controller_statistics_values(array):
    text = metrics_text(array, CONTROLLER)
    assert "powervault_up 1" in text
    for controller, reads in (("controller_A", "82393"), ("controller_B", "0")):
        line = (f'powervault_controller_statistics_number_of_reads'
                f'{{durable_id="{controller}",object="controller-statistics"}} {reads}')
        assert line in text
    assert ('powervault_controller_statistics_data_read_numeric'
            '{durable_id="controller_A",object="controller-statistics"} 3821133312') in text
    assert 'powervault_controller_statistics_iops{durable_id="controller_A",object="controller-statistics"} 0' in text
    assert 'powervault_controller_statistics_cpu_load{durable_id="controller_A",object="controller-statistics"} 1' in text
    assert ('powervault_controller_statistics_total_power_on_hours'
            '{durable_id="controller_A",object="controller-statistics"} 49092.12') in text
    assert ('powervault_controller_statistics_reset_time_numeric'
            '{durable_id="controller_A",object="controller-statistics"} 1780332140') in text


def test_real_controller_statistics_formatted_text_is_not_exported(array):
    text = metrics_text(array, CONTROLLER)
    for formatted in ("3821.1MB", "13.5GB", 'bytes_per_second="', "2026-06-01", "2026-12-09", "N/A"):
        assert formatted not in text


def test_real_disks_value_metrics_have_only_stable_labels(array):
    text = metrics_text(array, DISKS)
    value_lines = [line for line in text.splitlines()
                   if line.startswith("powervault_disks_") and not line.startswith("powervault_disks_info")
                   and not line.startswith("#")]
    assert len(value_lines) > 40
    for line in value_lines:
        labels = line[line.index("{") + 1:line.index("}")]
        assert labels in ('durable_id="disk_00.00",object="drive"', 'durable_id="disk_00.01",object="drive"'), line
    assert 'powervault_disks_temperature_numeric{durable_id="disk_00.00",object="drive"} 26' in text
    assert 'powervault_disks_temperature_numeric{durable_id="disk_00.01",object="drive"} 25' in text
    assert 'powervault_disks_health_numeric{durable_id="disk_00.00",object="drive"} 0' in text
    assert 'powervault_disks_power_on_hours{durable_id="disk_00.00",object="drive"} 43149' in text
    assert 'powervault_disks_avg_rsp_time{durable_id="disk_00.01",object="drive"} 25251' in text
    assert 'powervault_disks_current_job_completion{durable_id="disk_00.00",object="drive"} 54' in text


def test_real_disks_descriptive_text_is_in_info_metric(array):
    text = metrics_text(array, DISKS)
    info = [line for line in text.splitlines() if line.startswith("powervault_disks_info{")]
    assert len(info) == 2 and all(line.endswith(" 1") for line in info)
    first = [line for line in info if 'durable_id="disk_00.00"' in line][0]
    for label in ('model="AL15SEB24EQY"', 'vendor="TOSHIBA"', 'health="OK"', 'state="VIRTUAL POOL"',
                  'slot="0"', 'enclosure_id="0"', 'disk_group="Lun_01"', 'serial_number="SERIAL'):
        assert label in first, label
    for formatted in ('temperature="26 C"', 'size="2400.4GB"', 'total_data_transferred="28.1KB"'):
        assert formatted not in first


VOLUMES = [{"name": "volumes", "path": "/api/show/volumes"}]


def test_real_volumes_value_metrics_carry_id_and_name_only(array):
    text = metrics_text(array, VOLUMES)
    value_lines = [line for line in text.splitlines()
                   if line.startswith("powervault_volumes_") and not line.startswith("powervault_volumes_info")]
    assert len(value_lines) > 100
    for line in value_lines:
        labels = line[line.index("{") + 1:line.index("}")]
        keys = [part.split("=")[0] for part in labels.split('",')]
        assert sorted(keys) == ["durable_id", "object", "volume_name"], line
    base = 'durable_id="V0",object="volume",volume_name="slurm_rc2"'
    assert f"powervault_volumes_size_numeric{{{base}}} 195305472" in text
    assert f"powervault_volumes_allocated_size_numeric{{{base}}} 172032" in text
    assert f"powervault_volumes_blocksize{{{base}}} 512" in text
    assert f"powervault_volumes_health_numeric{{{base}}} 0" in text
    assert f"powervault_volumes_read_ahead_size_numeric{{{base}}} -1" in text
    assert f"powervault_volumes_progress{{{base}}} 0" in text


def test_real_volumes_percent_with_space_and_formatted_sizes(array):
    text = metrics_text(array, VOLUMES)
    assert 'powervault_volumes_threshold_percent_of_pool{durable_id="V0",object="volume",volume_name="slurm_rc2"} 10' in text
    assert len([line for line in text.splitlines()
                if line.startswith("powervault_volumes_threshold_percent_of_pool{") and line.endswith(" 100")]) == 2
    for formatted in ("99.9GB", "88.0MB", "10.00 %", "100.00 %"):
        assert formatted not in text


def test_real_volumes_info_metric(array):
    text = metrics_text(array, VOLUMES)
    info = [line for line in text.splitlines() if line.startswith("powervault_volumes_info{")]
    assert len(info) == 6 and all(line.endswith(" 1") for line in info)
    first = [line for line in info if 'volume_name="slurm_rc2"' in line][0]
    for label in ('durable_id="V0"', 'health="OK"', 'owner="A"', 'preferred_owner="A"', 'write_policy="write-back"',
                  'storage_pool_name="A"', 'raidtype="RAID0"', 'storage_type="Virtual"', 'serial_number="00c0ffaaaa',
                  'wwn="600C0FFAAAA', 'volume_group="UNGROUPEDVOLUMES"'):
        assert label in first, label


SENSORS = [{"name": "sensors", "path": "/api/show/sensor-status", "label_keys": ["sensor-type"]}]
PORTS = [{"name": "ports", "path": "/api/show/ports", "label_keys": ["port"]}]
FANS = [{"name": "fans", "path": "/api/show/fans"}]


def test_real_sensors_unit_text_becomes_value_and_unit_label(array):
    text = metrics_text(array, SENSORS)
    temperature = ('powervault_sensors_value{durable_id="sensor_temp_ctrl_A.1",object="sensor",'
                   'sensor_name="CPU Temperature-Ctlr A",sensor_type="Temperature"} 64')
    assert temperature in text
    assert ('powervault_sensors_value{durable_id="sensor_volt_psu_0.1.0",object="sensor",'
            'sensor_name="Voltage 12V Rail Loc: right-PSU",sensor_type="Voltage"} 12.18') in text
    assert ('powervault_sensors_value{durable_id="sensor_curr_psu_0.1.0",object="sensor",'
            'sensor_name="Current 12V Rail Loc: right-PSU",sensor_type="Current"} 7.85') in text
    charge = [line for line in text.splitlines() if 'sensor_name="Capacitor Charge-Ctlr A"' in line
              and line.startswith("powervault_sensors_value{")]
    assert charge and charge[0].endswith(" 96")
    unit = [line for line in text.splitlines() if line.startswith("powervault_sensors_info{")
            and 'durable_id="sensor_temp_ctrl_A.1"' in line][0]
    assert 'value_unit="C"' in unit


def test_real_sensors_status_is_exported_even_without_a_reading(array):
    text = metrics_text(array, SENSORS)
    left_psu = [line for line in text.splitlines()
                if line.startswith("powervault_sensors_status_numeric{") and "Voltage 12V Rail Loc: left-PSU" in line]
    assert left_psu
    assert not [line for line in text.splitlines()
                if line.startswith("powervault_sensors_value{") and "Voltage 12V Rail Loc: left-PSU" in line]
    overall = [line for line in text.splitlines() if line.startswith("powervault_sensors_info{")
               and 'sensor_name="Overall Unit Status"' in line][0]
    assert 'status="Critical"' in overall and 'value="Error"' in overall


def test_real_ports_values_with_port_label_and_nested_iscsi_details(array):
    text = metrics_text(array, PORTS)
    base = 'durable_id="hostport_A0",object="ports",port="A0"'
    assert f"powervault_ports_status_numeric{{{base}}} 6" in text
    assert f"powervault_ports_health_numeric{{{base}}} 4" in text
    assert f"powervault_ports_fan_out{{{base}}} 1" in text
    nested = 'durable_id="hostport_A0",object="port-details",port="A0"'
    assert f"powervault_ports_iscsi_port_sfp_status_numeric{{{nested}}} 2" in text
    assert f"powervault_ports_iscsi_port_sfp_cable_length{{{nested}}} 0" in text
    info = [line for line in text.splitlines() if line.startswith("powervault_ports_info{")]
    assert len(info) == 4
    first = [line for line in info if 'port="A0"' in line][0]
    assert 'status="Disconnected"' in first and 'target_id="iqn.' in first and 'controller="A"' in first


def test_real_ports_part_numbers_and_addresses_are_text_not_values(array):
    text = metrics_text(array, PORTS)
    assert "part_number" not in "".join(line.split("{")[0] for line in text.splitlines())
    details = [line for line in text.splitlines()
               if line.startswith("powervault_ports_iscsi_port_info{") and 'port="A3"' in line][0]
    for label in ('sfp_part_number="616740003"', 'ip_address="192.0.2.14"', 'mac_address="00:C0:FF:00:00:03"',
                  'sfp_vendor="Amphenol"'):
        assert label in details, label


def test_real_fans_speed_and_display_name(array):
    text = metrics_text(array, FANS)
    base = 'durable_id="fan_0.0",name="Fan 0",object="fan-details"'
    assert f"powervault_fans_speed{{{base}}} 4500" in text
    assert f"powervault_fans_status_numeric{{{base}}} 0" in text
    assert f"powervault_fans_health_numeric{{{base}}} 0" in text
    assert 'powervault_fans_speed{durable_id="fan_0.2",name="Fan 2",object="fan-details"} 4680' in text


def test_real_fans_hex_status_flags_are_text(array):
    text = metrics_text(array, FANS)
    assert "powervault_fans_extended_status{" not in text
    info = [line for line in text.splitlines() if line.startswith("powervault_fans_info{")
            and 'durable_id="fan_0.0"' in line][0]
    assert 'extended_status="00000010"' in info and 'location="Enclosure 0, PSU 0 - Left"' in info


def test_session_key_is_reused_and_refreshed(array):
    client = make_client(array)
    client.get("/api/show/system")
    client.get("/api/show/system")
    assert FakeArray.logins == 1
    FakeArray.reject_next_session = True
    assert client.get("/api/show/system")["system"]
    assert FakeArray.logins == 2


def test_invalid_session_json_with_http_200_triggers_relogin(array):
    client = make_client(array)
    client.get("/api/show/system")
    FakeArray.reject_with_json_200 = True
    assert client.get("/api/show/system")["system"]
    assert FakeArray.logins == 2


def test_untrusted_certificate_is_rejected_and_credentials_are_not_sent(array, tmp_path):
    other_ca, _ = make_certificate(tmp_path, "other-ca")
    text = metrics_text(array, ca_file=str(other_ca))
    assert "powervault_up 0" in text
    assert 'powervault_request_success{request="system"} 0' in text
    assert FakeArray.logins == 0


def test_certificate_for_another_host_is_rejected(tmp_path):
    server = start_array(tmp_path, san="IP:192.0.2.55")
    try:
        text = metrics_text(server)
        assert "powervault_up 0" in text
        assert FakeArray.logins == 0
    finally:
        server.shutdown()


def test_plain_http_is_never_used(array):
    client = make_client(array)
    assert client.base_url.startswith("https://")
    assert client.context.verify_mode == ssl.CERT_REQUIRED and client.context.check_hostname


def test_ca_file_is_required(monkeypatch):
    monkeypatch.setenv("POWERVAULT_ENDPOINT", "127.0.0.1")
    monkeypatch.delenv("POWERVAULT_CA_FILE", raising=False)
    with pytest.raises(KeyError):
        exporter.load_config()


def test_bad_credentials_report_down_without_crashing(array):
    text = metrics_text(array, password="wrong")
    assert "powervault_up 0" in text
    assert 'powervault_request_success{request="system"} 0' in text
    assert "wrong" not in text


def test_failed_request_does_not_hide_other_requests(array):
    text = metrics_text(array, [{"name": "bogus", "path": "/api/show/bogus"}] + REQUESTS)
    assert "powervault_up 0" in text
    assert 'powervault_request_success{request="bogus"} 0' in text
    assert 'powervault_request_success{request="system"} 1' in text
    assert "powervault_system_total_size" in text


def test_label_keys_override_forces_label(array):
    request = [{"name": "system", "path": "/api/show/system", "label_keys": ["total-size"]}]
    text = metrics_text(array, request)
    assert "powervault_system_total_size" not in text
    assert 'total_size="123456789"' in text


def test_http_endpoint_serves_metrics(array):
    handler = exporter.make_handler(make_client(array), REQUESTS)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        body = urllib.request.urlopen(base + "/metrics", timeout=5).read().decode()
        assert "powervault_up 1" in body
        assert urllib.request.urlopen(base + "/healthz", timeout=5).read() == b"ok\n"
    finally:
        server.shutdown()


def test_label_value_escaping():
    samples = [("powervault_x", {"a": 'q"uo\\te\nx'}, 1.0)]
    assert 'a="q\\"uo\\\\te\\nx"' in exporter.render(samples, [])
