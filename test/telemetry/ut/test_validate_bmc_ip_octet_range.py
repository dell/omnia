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

"""Unit tests for BMC IP address octet-range validation.

The production module validate_bmc_group_data.is_valid_ip previously used a
regex that checked only digit length (1-3 per octet) without verifying that
each octet falls in 0-255. This allowed addresses like 999.999.999.999 to
pass validation. The fix replaces the regex with ipaddress.ip_address() and
also rejects unspecified (0.0.0.0), broadcast (255.255.255.255), multicast,
and loopback addresses that are never valid BMC targets.
"""

import sys
from pathlib import Path
import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = REPO_ROOT / "src" / "telemetry" / "plugins" / "modules"
sys.path.insert(0, str(MODULE_PATH))

from validate_bmc_group_data import is_valid_ip, validate_bmc_group_data  # noqa: E402


HEADERS = ["BMC_IP", "GROUP_NAME", "PARENT"]
HEADER_LINE = ",".join(HEADERS)


class TestIsValidIp:
    """Direct tests for the is_valid_ip helper."""

    @pytest.mark.parametrize("ip", [
        "192.168.1.1",
        "10.0.0.1",
        "1.2.3.4",
        "172.16.0.100",
    ])
    def test_valid_ipv4_accepted(self, ip):
        """Verify that standard valid IPv4 addresses pass validation."""
        assert is_valid_ip(ip), f"{ip} should be accepted"

    @pytest.mark.parametrize("ip,reason", [
        ("999.999.999.999", "all octets exceed 255"),
        ("256.0.0.1", "first octet exceeds 255"),
        ("10.0.0.256", "last octet exceeds 255"),
        ("10.300.0.1", "second octet exceeds 255"),
        ("10.0.400.1", "third octet exceeds 255"),
    ])
    def test_out_of_range_octets_rejected(self, ip, reason):
        """Verify that IPv4 octets outside the 0-255 range are rejected."""
        assert not is_valid_ip(ip), f"{ip} should be rejected ({reason})"

    @pytest.mark.parametrize("ip,reason", [
        ("0.0.0.0", "unspecified address"),
        ("255.255.255.255", "broadcast address"),
        ("127.0.0.1", "loopback address"),
        ("224.0.0.1", "multicast address"),
        ("239.255.255.255", "multicast upper bound"),
    ])
    def test_non_routable_bmc_addresses_rejected(self, ip, reason):
        """Verify that unspecified, broadcast, loopback and multicast are rejected."""
        assert not is_valid_ip(ip), f"{ip} should be rejected ({reason})"

    @pytest.mark.parametrize("ip,reason", [
        ("", "empty string"),
        ("not-an-ip", "alphabetic string"),
        ("10.0.0", "only three octets"),
        ("10.0.0.1.5", "five octets"),
        ("10.0.0.1/24", "CIDR notation"),
        ("::1", "IPv6 loopback"),
        ("2001:db8::1", "IPv6 address"),
    ])
    def test_malformed_input_rejected(self, ip, reason):
        """Verify that non-IP, malformed strings and IPv6 are rejected."""
        assert not is_valid_ip(ip), f"{ip} should be rejected ({reason})"

    def test_none_input_rejected(self):
        """Verify that None input returns False without raising an exception."""
        assert not is_valid_ip(None)

    def test_integer_input_rejected(self):
        """Verify that integer input returns False without raising an exception."""
        assert not is_valid_ip(12345)


class TestValidateBmcGroupDataIpRange:
    """Integration tests ensuring validate_bmc_group_data rejects out-of-range IPs."""

    def test_valid_entries_accepted(self):
        """Verify that valid BMC IP entries in CSV data are accepted."""
        data = [HEADER_LINE, "10.0.0.1,group1,SVC-001", "10.0.0.2,,"]
        result = validate_bmc_group_data(data, HEADERS, "/tmp/test.csv", ["10.0.0.1", "10.0.0.2"])
        assert result["bmc_dict_list"][0]["BMC_IP"] == "10.0.0.1"
        assert result["bmc_dict_list"][1]["BMC_IP"] == "10.0.0.2"

    def test_out_of_range_ip_raises_valueerror(self):
        """Verify that octets > 255 (e.g. 999.999.999.999) raise ValueError."""
        data = [HEADER_LINE, "999.999.999.999,group1,SVC-001"]
        with pytest.raises(ValueError, match="Invalid BMC_IP.*999.999.999.999"):
            validate_bmc_group_data(data, HEADERS, "/tmp/test.csv", [])

    def test_256_octet_raises_valueerror(self):
        """Verify that boundary value 256.0.0.1 raises ValueError."""
        data = [HEADER_LINE, "256.0.0.1,group1,SVC-001"]
        with pytest.raises(ValueError, match="Invalid BMC_IP.*256.0.0.1"):
            validate_bmc_group_data(data, HEADERS, "/tmp/test.csv", [])

    def test_mixed_valid_and_invalid_reports_all_invalid(self):
        """Verify that all invalid IPs are aggregated into the error message."""
        data = [
            HEADER_LINE,
            "10.0.0.1,group1,SVC-001",
            "999.0.0.1,,",
            "10.0.300.1,,",
        ]
        with pytest.raises(ValueError, match="Invalid BMC_IP") as exc_info:
            validate_bmc_group_data(data, HEADERS, "/tmp/test.csv", ["10.0.0.1"])
        assert "999.0.0.1" in str(exc_info.value)
        assert "10.0.300.1" in str(exc_info.value)

    def test_empty_bmc_data_raises_valueerror(self):
        """Verify that completely empty data raises ValueError."""
        with pytest.raises(ValueError, match="BMC group data is empty"):
            validate_bmc_group_data([], HEADERS, "/tmp/test.csv", [])

    def test_no_entries_after_header_raises_valueerror(self):
        """Verify that data with only headers raises ValueError."""
        with pytest.raises(ValueError, match="No BMC entries found"):
            validate_bmc_group_data([HEADER_LINE], HEADERS, "/tmp/test.csv", [])
