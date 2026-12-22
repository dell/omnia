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

"""Story #4 — Discovery report with ADMIN_IPV6/BMC_IPV6 columns (FR-3.2).

Unit tests for generate_discovery_report.py:
  - Report headers include IPv6 columns
  - PXE mapping data merged into report by SERVICE_TAG
  - ADMIN_IPV6_STATUS column populated from derivation status
  - Backward compatibility when pxe_mapping_rows is empty
"""

# pylint: disable=missing-function-docstring,redefined-outer-name

import csv
import importlib.util
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
REPORT_MODULE = (
    REPO_ROOT / "src" / "discovery" / "plugins" / "modules" / "generate_discovery_report.py"
)


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


report = _load_module("generate_discovery_report_ut", REPORT_MODULE)


# ─── Report headers ─────────────────────────────────────────────────────────


class TestReportHeaders:
    """FR-3.2: Report includes ADMIN_IP, ADMIN_IPV6, BMC_IPV6, ADMIN_IPV6_STATUS."""

    def test_headers_include_ipv6_columns(self):
        assert "ADMIN_IPV4" in report.REPORT_HEADERS
        assert "ADMIN_IPV6" in report.REPORT_HEADERS
        assert "BMC_IPV6" in report.REPORT_HEADERS
        assert "ADMIN_IPV6_STATUS" in report.REPORT_HEADERS

    def test_header_count(self):
        assert len(report.REPORT_HEADERS) == 12

    def test_ipv6_columns_after_ib(self):
        ib_idx = report.REPORT_HEADERS.index("IB_NIC_LINK_STATUS")
        admin_ip_idx = report.REPORT_HEADERS.index("ADMIN_IPV4")
        assert admin_ip_idx > ib_idx


# ─── Report generation with PXE mapping data ────────────────────────────────


class TestReportWithPxeData:
    """FR-3.2: Report merges PXE mapping data by SERVICE_TAG."""

    def _servers(self):
        return [
            {"service_tag": "SVC001", "idrac_mac": "AA:BB:CC:DD:EE:01",
             "idrac_ip": "10.5.3.1", "idrac_link_status": "Up",
             "first_nic_mac": "11:22:33:44:55:01", "first_nic_link_status": "Up",
             "ib_nic_name": "", "ib_nic_link_status": ""},
            {"service_tag": "SVC002", "idrac_mac": "AA:BB:CC:DD:EE:02",
             "idrac_ip": "10.5.3.2", "idrac_link_status": "Up",
             "first_nic_mac": "11:22:33:44:55:02", "first_nic_link_status": "Up",
             "ib_nic_name": "", "ib_nic_link_status": ""},
        ]

    def _pxe_rows(self):
        return [
            {"SERVICE_TAG": "SVC001", "ADMIN_IPV4": "172.16.3.1",
             "ADMIN_IPV6": "fd00::301", "BMC_IPV6": "fd00:10::1"},
            {"SERVICE_TAG": "SVC002", "ADMIN_IPV4": "172.16.3.2",
             "ADMIN_IPV6": "", "BMC_IPV6": ""},
        ]

    def _status(self):
        return {"SVC001": "derived", "SVC002": "skipped: collision"}

    def test_report_contains_pxe_data(self):
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as f:
            path = f.name
        report.generate_report(self._servers(), path, self._pxe_rows(), self._status())
        with open(path, 'r') as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        assert rows[0]["ADMIN_IPV4"] == "172.16.3.1"
        assert rows[0]["ADMIN_IPV6"] == "fd00::301"
        assert rows[0]["BMC_IPV6"] == "fd00:10::1"
        assert rows[0]["ADMIN_IPV6_STATUS"] == "derived"
        assert rows[1]["ADMIN_IPV6"] == ""
        assert rows[1]["ADMIN_IPV6_STATUS"] == "skipped: collision"

    def test_report_without_pxe_data_backward_compatible(self):
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as f:
            path = f.name
        report.generate_report(self._servers(), path)
        with open(path, 'r') as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        assert len(rows) == 2
        assert rows[0]["ADMIN_IPV4"] == ""
        assert rows[0]["ADMIN_IPV6"] == ""
        assert rows[0]["BMC_IPV6"] == ""
        assert rows[0]["ADMIN_IPV6_STATUS"] == ""

    def test_report_server_count(self):
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as f:
            path = f.name
        _, count = report.generate_report(self._servers(), path, self._pxe_rows(), self._status())
        assert count == 2

    def test_ipv4_only_all_not_requested(self):
        status = {"SVC001": "not requested", "SVC002": "not requested"}
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as f:
            path = f.name
        report.generate_report(self._servers(), path, [], status)
        with open(path, 'r') as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        assert rows[0]["ADMIN_IPV6_STATUS"] == "not requested"
        assert rows[1]["ADMIN_IPV6_STATUS"] == "not requested"
        assert rows[0]["ADMIN_IPV6"] == ""
