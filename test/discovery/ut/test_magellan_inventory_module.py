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

"""UT-005 - Redfish inventory module contract (ER FR-4.1).

Unit tests for magellan_inventory.py pure-Python helpers:
  - normalize_mac
  - redfish_get (retry + backoff)
  - is_infiniBand_function (IB classification)
  - format_ib_nic_name
  - collect_server_inventory (mocked Redfish responses)
  - _get_value (case-insensitive lookup)

No Ansible controller or real BMC is involved; ``requests.Session`` is mocked.
"""

# pylint: disable=missing-function-docstring,redefined-outer-name,protected-access

import importlib.util
import sys
import time
from pathlib import Path
from unittest import mock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
MODULE_PATH = (
    REPO_ROOT / "src" / "discovery" / "plugins" / "modules" / "magellan_inventory.py"
)


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


mag = _load_module("magellan_inventory_under_test", MODULE_PATH)


# ─── normalize_mac ───────────────────────────────────────────────────────────


class TestNormalizeMac:
    """MAC normalization handles common BMC formats."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("AA:BB:CC:DD:EE:FF", "AA:BB:CC:DD:EE:FF"),
            ("aa:bb:cc:dd:ee:ff", "AA:BB:CC:DD:EE:FF"),
            ("AA-BB-CC-DD-EE-FF", "AA:BB:CC:DD:EE:FF"),
            ("AABBCCDDEEFF", "AA:BB:CC:DD:EE:FF"),
            ("aabbccddeeff", "AA:BB:CC:DD:EE:FF"),
            ("", ""),
            (None, ""),
        ],
    )
    def test_normalize(self, raw, expected):
        assert mag.normalize_mac(raw) == expected


# ─── _get_value ──────────────────────────────────────────────────────────────


class TestGetValue:
    """Case-insensitive key lookup."""

    def test_exact_key(self):
        assert mag._get_value({"BMC_IP": "10.0.0.1"}, "BMC_IP") == "10.0.0.1"

    def test_lowercase_key(self):
        assert mag._get_value({"bmc_ip": "10.0.0.1"}, "BMC_IP") == "10.0.0.1"

    def test_uppercase_key(self):
        assert mag._get_value({"BMC_IP": "10.0.0.1"}, "bmc_ip") == "10.0.0.1"

    def test_missing_key_returns_none(self):
        assert mag._get_value({"other": "val"}, "BMC_IP") is None

    def test_multiple_keys_returns_first_match(self):
        assert mag._get_value({"USLOT": "5"}, "USLOT", "SLOT") == "5"
        assert mag._get_value({"SLOT": "7"}, "USLOT", "SLOT") == "7"


# ─── redfish_get ─────────────────────────────────────────────────────────────


def _mock_response(status_code, json_data=None):
    resp = mock.MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data or {}
    return resp


class TestRedfishGet:
    """Retry and backoff behaviour."""

    def test_success_on_first_attempt(self):
        session = mock.MagicMock()
        session.get.return_value = _mock_response(200, {"Id": "1"})
        resp = mag.redfish_get(session, "https://10.0.0.1", "/redfish/v1",
                               ("user", "pass"), False, 10, 3)
        assert resp.status_code == 200
        assert session.get.call_count == 1

    def test_4xx_returned_without_retry(self):
        session = mock.MagicMock()
        session.get.return_value = _mock_response(404)
        resp = mag.redfish_get(session, "https://10.0.0.1", "/bad",
                               ("user", "pass"), False, 10, 3)
        assert resp.status_code == 404
        assert session.get.call_count == 1

    @mock.patch("time.sleep")
    def test_5xx_retries_with_backoff(self, mock_sleep):
        session = mock.MagicMock()
        session.get.side_effect = [
            _mock_response(500),
            _mock_response(500),
            _mock_response(200, {"recovered": True}),
        ]
        resp = mag.redfish_get(session, "https://10.0.0.1", "/path",
                               ("user", "pass"), False, 10, 3)
        assert resp.status_code == 200
        assert session.get.call_count == 3
        assert mock_sleep.call_count == 2

    @mock.patch("time.sleep")
    def test_connection_error_retries_with_backoff(self, mock_sleep):
        import requests
        session = mock.MagicMock()
        session.get.side_effect = [
            requests.exceptions.ConnectionError("refused"),
            _mock_response(200),
        ]
        resp = mag.redfish_get(session, "https://10.0.0.1", "/path",
                               ("user", "pass"), False, 10, 2)
        assert resp.status_code == 200
        assert mock_sleep.call_count == 1

    @mock.patch("time.sleep")
    def test_timeout_raises_after_all_retries(self, mock_sleep):
        import requests
        session = mock.MagicMock()
        session.get.side_effect = requests.exceptions.Timeout("timeout")
        with pytest.raises(requests.exceptions.Timeout):
            mag.redfish_get(session, "https://10.0.0.1", "/path",
                            ("user", "pass"), False, 10, 3)
        assert session.get.call_count == 3


# ─── is_infiniBand_function ─────────────────────────────────────────────────


class TestIsInfiniBandFunction:
    """IB classification relies on NetDevFuncType and explicit 'infiniband' signals."""

    def test_explicit_infiniband_type(self):
        assert mag.is_infiniBand_function(
            {"NetDevFuncType": "InfiniBand"}, {}
        ) is True

    def test_explicit_ethernet_type(self):
        assert mag.is_infiniBand_function(
            {"NetDevFuncType": "Ethernet"}, {}
        ) is False

    def test_infiniband_in_function_id(self):
        assert mag.is_infiniBand_function(
            {"Id": "InfiniBand.Slot.1-1"}, {}
        ) is True

    def test_infiniband_in_adapter_name(self):
        assert mag.is_infiniBand_function(
            {}, {"Name": "Mellanox InfiniBand ConnectX-6"}
        ) is True

    def test_infiniband_in_adapter_model(self):
        assert mag.is_infiniBand_function(
            {}, {"Model": "ConnectX-6 InfiniBand HDR"}
        ) is True

    def test_mellanox_manufacturer_alone_is_not_ib(self):
        # This was Issue #6 fix — Mellanox makes both Ethernet and IB NICs.
        assert mag.is_infiniBand_function(
            {}, {"Manufacturer": "Mellanox"}
        ) is False

    def test_mellanox_ethernet_with_no_func_type_is_not_ib(self):
        assert mag.is_infiniBand_function(
            {"Id": "NIC.Slot.1-1"},
            {"Manufacturer": "Mellanox", "Model": "ConnectX-6 Lx"},
        ) is False

    def test_empty_data_is_not_ib(self):
        assert mag.is_infiniBand_function({}, {}) is False


# ─── format_ib_nic_name ─────────────────────────────────────────────────────


class TestFormatIbNicName:
    """IB NIC name formatting for cloud-init compatibility."""

    @pytest.mark.parametrize(
        ("function_id", "expected"),
        [
            ("InfiniBand.PCIe.Slot.1A-1", "InfiniBand.PCIe.Slot.1A-1"),
            ("InfiniBand.Slot.3-2", "InfiniBand.Slot.3-2"),
            ("NIC.InfiniBand.4-1", "NIC.InfiniBand.4-1"),
            ("InfiniBand.Single-1", "InfiniBand.Single-1"),
        ],
    )
    def test_canonical_names_pass_through(self, function_id, expected):
        assert mag.format_ib_nic_name(function_id) == expected

    def test_nic_slot_converts_to_ib_slot(self):
        result = mag.format_ib_nic_name("NIC.Slot.3-1")
        assert result == "InfiniBand.Slot.3-1"

    def test_empty_returns_empty(self):
        assert mag.format_ib_nic_name("") == ""
        assert mag.format_ib_nic_name(None) == ""


# ─── collect_server_inventory (mocked Redfish) ──────────────────────────────


def _build_redfish_responses():
    """Build a dict of path -> response data for a typical iDRAC."""
    return {
        "/redfish/v1/Systems": {
            "Members": [{"@odata.id": "/redfish/v1/Systems/System.Embedded.1"}]
        },
        "/redfish/v1/Systems/System.Embedded.1": {
            "SKU": "ABC1234",
            "Model": "PowerEdge R760",
        },
        "/redfish/v1/Managers": {
            "Members": [{"@odata.id": "/redfish/v1/Managers/iDRAC.Embedded.1"}]
        },
        "/redfish/v1/Managers/iDRAC.Embedded.1/EthernetInterfaces": {
            "Members": [
                {"@odata.id": "/redfish/v1/Managers/iDRAC.Embedded.1/EthernetInterfaces/NIC.1"}
            ]
        },
        "/redfish/v1/Managers/iDRAC.Embedded.1/EthernetInterfaces/NIC.1": {
            "MACAddress": "AA:BB:CC:DD:EE:01",
            "LinkStatus": "LinkUp",
        },
        "/redfish/v1/Systems/System.Embedded.1/NetworkAdapters": {
            "Members": [
                {"@odata.id": "/redfish/v1/Systems/System.Embedded.1/NetworkAdapters/NIC.Integrated.1"}
            ]
        },
        "/redfish/v1/Systems/System.Embedded.1/NetworkAdapters/NIC.Integrated.1": {
            "Name": "Integrated NIC 1",
            "NetworkDeviceFunctions": {
                "@odata.id": "/redfish/v1/Systems/System.Embedded.1/NetworkAdapters/NIC.Integrated.1/NetworkDeviceFunctions"
            },
        },
        "/redfish/v1/Systems/System.Embedded.1/NetworkAdapters/NIC.Integrated.1/NetworkDeviceFunctions": {
            "Members": [
                {"@odata.id": "/redfish/v1/Systems/System.Embedded.1/NetworkAdapters/NIC.Integrated.1/NetworkDeviceFunctions/NIC.Integrated.1-1"}
            ]
        },
        "/redfish/v1/Systems/System.Embedded.1/NetworkAdapters/NIC.Integrated.1/NetworkDeviceFunctions/NIC.Integrated.1-1": {
            "Id": "NIC.Integrated.1-1",
            "NetDevFuncType": "Ethernet",
            "Ethernet": {
                "MACAddress": "AA:BB:CC:DD:EE:02",
                "LinkStatus": "Up",
            },
        },
    }


class TestCollectServerInventory:
    """collect_server_inventory with mocked Redfish responses."""

    def _mock_session(self, responses):
        """Create a mock session that returns the right data for each path."""
        session = mock.MagicMock()

        def get_side_effect(url, **kwargs):
            for path, data in responses.items():
                if url.endswith(path):
                    return _mock_response(200, data)
            return _mock_response(404)

        session.get.side_effect = get_side_effect
        return session

    @mock.patch("time.sleep")
    def test_basic_collection(self, mock_sleep):
        responses = _build_redfish_responses()
        admin_server = {
            "BMC_IP": "10.0.0.1",
            "SERVICE_TAG": "ABC1234",
            "GROUP_NAME": "grp1",
            "FUNCTIONAL_GROUP_NAME": "slurm_node_rhel_10_0_x86_64",
            "ROW": "1",
            "RACK": "1",
            "USLOT": "1",
        }

        with mock.patch("requests.Session") as MockSession:
            MockSession.return_value = self._mock_session(responses)
            info = mag.collect_server_inventory(
                admin_server, "admin", "password", "",
                False, 10, 1,
            )

        assert info["service_tag"] == "ABC1234"
        assert info["idrac_ip"] == "10.0.0.1"
        assert info["group_name"] == "grp1"
        assert info["functional_group"] == "slurm_node_rhel_10_0_x86_64"
        assert info["idrac_mac"] == "AA:BB:CC:DD:EE:01"
        assert info["first_nic_mac"] == "AA:BB:CC:DD:EE:02"
        assert info["row"] == "1"
        assert info["rack"] == "1"
        assert info["uslot"] == "1"

    def test_missing_bmc_ip_raises(self):
        with pytest.raises(ValueError, match="missing BMC_IP"):
            mag.collect_server_inventory({}, "admin", "pass", "", False, 10, 1)

    @mock.patch("time.sleep")
    def test_service_tag_mismatch_raises(self, mock_sleep):
        responses = _build_redfish_responses()
        # BMC reports SKU=ABC1234, but CSV says WRONG_TAG
        admin_server = {
            "BMC_IP": "10.0.0.1",
            "SERVICE_TAG": "WRONG_TAG",
            "GROUP_NAME": "grp1",
            "FUNCTIONAL_GROUP_NAME": "slurm_node_rhel_10_0_x86_64",
        }

        with mock.patch("requests.Session") as MockSession:
            MockSession.return_value = self._mock_session(responses)
            with pytest.raises(ValueError, match="Service tag mismatch"):
                mag.collect_server_inventory(
                    admin_server, "admin", "password", "",
                    False, 10, 1,
                )

    @mock.patch("time.sleep")
    def test_default_group_fallback(self, mock_sleep):
        responses = _build_redfish_responses()
        admin_server = {
            "BMC_IP": "10.0.0.1",
            "SERVICE_TAG": "ABC1234",
            "GROUP_NAME": "",
            "FUNCTIONAL_GROUP_NAME": "",
        }

        with mock.patch("requests.Session") as MockSession:
            MockSession.return_value = self._mock_session(responses)
            info = mag.collect_server_inventory(
                admin_server, "admin", "password", "",
                False, 10, 1,
                default_functional_group="slurm_node_rhel_10_0_x86_64",
                default_group_name="grp5",
            )

        # Issue #2 fix: defaults are now actually used
        assert info["group_name"] == "grp5"
        assert info["functional_group"] == "slurm_node_rhel_10_0_x86_64"

    @mock.patch("time.sleep")
    def test_location_data_comes_from_csv_not_bmc(self, mock_sleep):
        responses = _build_redfish_responses()
        admin_server = {
            "BMC_IP": "10.0.0.1",
            "SERVICE_TAG": "ABC1234",
            "GROUP_NAME": "grp1",
            "FUNCTIONAL_GROUP_NAME": "slurm_node_rhel_10_0_x86_64",
            "ROW": "5",
            "RACK": "12",
            "USLOT": "7",
        }

        with mock.patch("requests.Session") as MockSession:
            MockSession.return_value = self._mock_session(responses)
            info = mag.collect_server_inventory(
                admin_server, "admin", "password", "",
                False, 10, 1,
            )

        assert info["row"] == "5"
        assert info["rack"] == "12"
        assert info["uslot"] == "7"


# ─── iDRAC IPv6 collection (ER-DISC-001 FR-1.3) ────────────────────────────


def _build_redfish_responses_with_ipv6(ipv6_addresses=None):
    """Build Redfish responses with optional IPv6Addresses on the iDRAC NIC."""
    base = _build_redfish_responses()
    nic_data = base["/redfish/v1/Managers/iDRAC.Embedded.1/EthernetInterfaces/NIC.1"]
    if ipv6_addresses is not None:
        nic_data["IPv6Addresses"] = ipv6_addresses
    return base


_ADMIN_SERVER = {
    "BMC_IP": "10.0.0.1",
    "SERVICE_TAG": "ABC1234",
    "GROUP_NAME": "grp1",
    "FUNCTIONAL_GROUP_NAME": "slurm_node_rhel_10_0_x86_64",
    "ROW": "1",
    "RACK": "1",
    "USLOT": "1",
}


class TestIdracIpv6Collection:
    """FR-1.3: Magellan records iDRAC IPv6 from Redfish EthernetInterfaces."""

    def _mock_session(self, responses):
        session = mock.MagicMock()

        def get_side_effect(url, **kwargs):
            for path, data in responses.items():
                if url.endswith(path):
                    return _mock_response(200, data)
            return _mock_response(404)

        session.get.side_effect = get_side_effect
        return session

    @mock.patch("time.sleep")
    def test_global_unicast_ipv6_recorded(self, mock_sleep):
        responses = _build_redfish_responses_with_ipv6([
            {"Address": "fd00::31", "PrefixLength": 64},
        ])
        with mock.patch("requests.Session") as MockSession:
            MockSession.return_value = self._mock_session(responses)
            info = mag.collect_server_inventory(
                _ADMIN_SERVER, "admin", "password", "", False, 10, 1,
            )
        assert info["bmc_ipv6"] == "fd00::31"
        assert info["idrac_ip"] == "10.0.0.1"

    @mock.patch("time.sleep")
    def test_link_local_only_leaves_ipv6_empty(self, mock_sleep):
        responses = _build_redfish_responses_with_ipv6([
            {"Address": "fe80::bace:f6ff:fe57:89d0", "PrefixLength": 64},
        ])
        with mock.patch("requests.Session") as MockSession:
            MockSession.return_value = self._mock_session(responses)
            info = mag.collect_server_inventory(
                _ADMIN_SERVER, "admin", "password", "", False, 10, 1,
            )
        assert info["bmc_ipv6"] == ""
        assert info["idrac_ip"] == "10.0.0.1"

    @mock.patch("time.sleep")
    def test_no_ipv6_addresses_key_leaves_empty(self, mock_sleep):
        responses = _build_redfish_responses()
        with mock.patch("requests.Session") as MockSession:
            MockSession.return_value = self._mock_session(responses)
            info = mag.collect_server_inventory(
                _ADMIN_SERVER, "admin", "password", "", False, 10, 1,
            )
        assert info["bmc_ipv6"] == ""

    @mock.patch("time.sleep")
    def test_empty_ipv6_addresses_list_leaves_empty(self, mock_sleep):
        responses = _build_redfish_responses_with_ipv6([])
        with mock.patch("requests.Session") as MockSession:
            MockSession.return_value = self._mock_session(responses)
            info = mag.collect_server_inventory(
                _ADMIN_SERVER, "admin", "password", "", False, 10, 1,
            )
        assert info["bmc_ipv6"] == ""

    @mock.patch("time.sleep")
    def test_link_local_skipped_global_picked(self, mock_sleep):
        responses = _build_redfish_responses_with_ipv6([
            {"Address": "fe80::1", "PrefixLength": 64},
            {"Address": "fd00::31", "PrefixLength": 64},
        ])
        with mock.patch("requests.Session") as MockSession:
            MockSession.return_value = self._mock_session(responses)
            info = mag.collect_server_inventory(
                _ADMIN_SERVER, "admin", "password", "", False, 10, 1,
            )
        assert info["bmc_ipv6"] == "fd00::31"

    @mock.patch("time.sleep")
    def test_loopback_and_multicast_skipped(self, mock_sleep):
        responses = _build_redfish_responses_with_ipv6([
            {"Address": "::1", "PrefixLength": 128},
            {"Address": "ff02::1", "PrefixLength": 64},
        ])
        with mock.patch("requests.Session") as MockSession:
            MockSession.return_value = self._mock_session(responses)
            info = mag.collect_server_inventory(
                _ADMIN_SERVER, "admin", "password", "", False, 10, 1,
            )
        assert info["bmc_ipv6"] == ""

    @mock.patch("time.sleep")
    def test_invalid_ipv6_address_skipped(self, mock_sleep):
        responses = _build_redfish_responses_with_ipv6([
            {"Address": "not-an-ipv6", "PrefixLength": 64},
            {"Address": "fd00::99", "PrefixLength": 64},
        ])
        with mock.patch("requests.Session") as MockSession:
            MockSession.return_value = self._mock_session(responses)
            info = mag.collect_server_inventory(
                _ADMIN_SERVER, "admin", "password", "", False, 10, 1,
            )
        assert info["bmc_ipv6"] == "fd00::99"

    def test_bmc_ipv6_choice_is_deterministic(self):
        # ER-DISC-001 FR-1.3: link-local and non-preferred addresses are ignored, the origin
        # order is Static, DHCPv6, SLAAC, and the lowest address of the best origin wins.
        addresses = [
            {"Address": "fe80::1", "AddressOrigin": "LinkLocal", "AddressState": "Preferred"},
            {"Address": "fd00:10:43:1::a1b1", "AddressOrigin": "SLAAC", "AddressState": "Tentative"},
            {"Address": "fd00:10:43:1::a1b2", "AddressOrigin": "SLAAC", "AddressState": "Preferred"},
            {"Address": "fd00:10:43:1::7000", "AddressOrigin": "Static", "AddressState": "Preferred"},
            {"Address": "fd00:10:43:1::6b2b", "AddressOrigin": "Static", "AddressState": "Preferred"},
        ]
        assert mag.pick_bmc_ipv6(addresses) == "fd00:10:43:1::6b2b"
        assert mag.pick_bmc_ipv6(list(reversed(addresses))) == "fd00:10:43:1::6b2b"
        # static is preferred over DHCPv6, DHCPv6 over SLAAC; entries without a state still count
        assert mag.pick_bmc_ipv6([
            {"Address": "fd00::3", "AddressOrigin": "SLAAC"},
            {"Address": "fd00::2", "AddressOrigin": "DHCPv6"},
        ]) == "fd00::2"
        assert mag.pick_bmc_ipv6([{"Address": "fe80::1", "AddressOrigin": "LinkLocal"}]) == ""

    @mock.patch("time.sleep")
    def test_non_global_non_ula_addresses_are_skipped(self, mock_sleep):
        for address in ("fec0::1", "::ffff:10.0.0.1", "fd00::1%eth0"):
            responses = _build_redfish_responses_with_ipv6([
                {"Address": address, "PrefixLength": 64},
                {"Address": "fd00::99", "PrefixLength": 64},
            ])
            with mock.patch("requests.Session") as MockSession:
                MockSession.return_value = self._mock_session(responses)
                info = mag.collect_server_inventory(
                    _ADMIN_SERVER, "admin", "password", "", False, 10, 1,
                )
            assert info["bmc_ipv6"] == "fd00::99", address

    @mock.patch("time.sleep")
    def test_bmc_ipv4_unchanged_when_ipv6_collected(self, mock_sleep):
        responses = _build_redfish_responses_with_ipv6([
            {"Address": "2600:1f18::43", "PrefixLength": 64},
        ])
        with mock.patch("requests.Session") as MockSession:
            MockSession.return_value = self._mock_session(responses)
            info = mag.collect_server_inventory(
                _ADMIN_SERVER, "admin", "password", "", False, 10, 1,
            )
        assert info["bmc_ipv6"] == "2600:1f18::43"
        assert info["idrac_ip"] == "10.0.0.1"
        assert info["idrac_mac"] == "AA:BB:CC:DD:EE:01"
