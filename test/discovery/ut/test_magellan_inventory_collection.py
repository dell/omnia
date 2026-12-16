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

"""Unit tests for the iDRAC Redfish collection of the Magellan inventory module (TC-UT-005).

A stub BMC answers Redfish paths from a table, so that the collection of one
server (system, manager, network adapters and the Ethernet fallback) and the module
entry point (partial and total failures) run for real without a network.
"""

# Pytest injects fixtures by reusing fixture function names as test arguments,
# and descriptive test names make per-test docstrings redundant.
# pylint: disable=missing-function-docstring,missing-class-docstring,redefined-outer-name,protected-access,too-few-public-methods,too-many-public-methods

import importlib.util
from pathlib import Path
from unittest import mock

import pytest

from ut.ansible_stub import ModuleExit, StubModule

MODULE_PATH = (
    Path(__file__).resolve().parents[3]
    / "src" / "discovery" / "plugins" / "modules" / "magellan_inventory.py"
)
_spec = importlib.util.spec_from_file_location("magellan_inventory_coverage", str(MODULE_PATH))
mag = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mag)


class Reply:
    """A stub of an HTTP response."""

    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = {} if body is None else body

    def json(self):
        return self._body


class StubBmc:
    """A stub Redfish session answering from a path table."""

    def __init__(self, routes):
        self.routes = routes
        self.requested = []
        self.closed = False

    def get(self, url, **_kwargs):
        path = url.split("https://", 1)[1].split("/", 1)[1]
        path = "/" + path
        self.requested.append(path)
        if path not in self.routes:
            return Reply(404)
        value = self.routes[path]
        if isinstance(value, Exception):
            raise value
        return value if isinstance(value, Reply) else Reply(200, value)

    def close(self):
        self.closed = True


def members(*paths):
    return {"Members": [{"@odata.id": p} for p in paths]}


def bmc_tree(**overrides):
    """A complete BMC: one system, one manager, one Ethernet and one InfiniBand function."""
    routes = {
        "/redfish/v1/Systems": members("/redfish/v1/Systems/System.Embedded.1"),
        "/redfish/v1/Systems/System.Embedded.1": {"SKU": "TAG1", "Model": "R760"},
        "/redfish/v1/Managers": members("/redfish/v1/Managers/iDRAC.Embedded.1"),
        "/redfish/v1/Managers/iDRAC.Embedded.1/EthernetInterfaces": members(
            "/redfish/v1/Managers/iDRAC.Embedded.1/EthernetInterfaces/NIC.1"
        ),
        "/redfish/v1/Managers/iDRAC.Embedded.1/EthernetInterfaces/NIC.1": {
            "MACAddress": "aabbccddeeff", "LinkStatus": "LinkUp",
        },
        "/redfish/v1/Systems/System.Embedded.1/NetworkAdapters": members(
            "/redfish/v1/Systems/System.Embedded.1/NetworkAdapters/A1"
        ),
        "/redfish/v1/Systems/System.Embedded.1/NetworkAdapters/A1": {
            "NetworkDeviceFunctions": {"@odata.id": "/funcs/A1"},
        },
        "/funcs/A1": members("/funcs/A1/eth", "/funcs/A1/ib"),
        "/funcs/A1/eth": {
            "Id": "NIC.Slot.1-1", "NetDevFuncType": "Ethernet",
            "Ethernet": {"MACAddress": "11-22-33-44-55-66", "LinkStatus": "Up"},
        },
        "/funcs/A1/ib": {
            "Id": "NIC.InfiniBand.3-1", "NetDevFuncType": "InfiniBand",
            "Ethernet": {"LinkStatus": "Up"},
        },
    }
    routes.update(overrides)
    return routes


ADMIN = {"BMC_IP": "10.9.9.9", "SERVICE_TAG": "TAG1", "ROW": "1", "RACK": "2", "SLOT": "3"}


def collect(routes, admin=None, **kwargs):
    session = StubBmc(routes)
    with mock.patch.object(mag.requests, "Session", return_value=session):
        info = mag.collect_server_inventory(
            admin or ADMIN, "root", "secret", kwargs.pop("ib_subnet", "192.168.2.0"),
            False, 5, 1, **kwargs
        )
    return info, session


# ─── Helpers ─────────────────────────────────────────────────────────────────


class TestHelpers:
    @pytest.mark.parametrize(
        ("server", "keys", "expected"),
        [
            ({"BMC_IP": "a"}, ("BMC_IP",), "a"),
            ({"bmc_ip": "b"}, ("BMC_IP",), "b"),
            ({"BMC_IP": "c"}, ("bmc_ip",), "c"),
            ({"SLOT": "s"}, ("USLOT", "SLOT"), "s"),
            ({}, ("BMC_IP",), None),
        ],
    )
    def test_values_are_found_case_insensitively(self, server, keys, expected):
        assert mag._get_value(server, *keys) == expected

    @pytest.mark.parametrize(
        ("value", "expected"),
        [("5", "5"), ("Rack12", "12"), ("abc", ""), ("", ""), (None, ""), (7, "7")],
    )
    def test_numbers_are_taken_from_labels(self, value, expected):
        assert mag._extract_number(value) == expected

    @pytest.mark.parametrize(
        ("function_id", "port", "expected"),
        [
            ("", "", ""),
            ("InfiniBand.Slot.2-1", "", "InfiniBand.Slot.2-1"),
            ("InfiniBand.Single-2", "", "InfiniBand.Single-2"),
            ("NIC.Slot.4-2", "", "InfiniBand.Slot.4-2"),
            ("NIC.PCIe.Slot.b-1", "", "InfiniBand.Slot.b-1"),
            ("NIC.Embedded-1", "", "InfiniBand.Single-1"),
            ("NIC.Slot.-3", "", "InfiniBand.Single-3"),
            ("InfiniBand.Mezz-2", "", "InfiniBand.Single-2"),
            ("InfiniBand.Slot.5", "", "InfiniBand.Slot.5-1"),
            ("something-else", "", "InfiniBand.Single-1"),
            ("", "NIC.Slot.6-1", "InfiniBand.Slot.6-1"),
        ],
    )
    def test_infiniband_names_are_converted(self, function_id, port, expected):
        assert mag.format_ib_nic_name(function_id, port) == expected

    @pytest.mark.parametrize(
        ("func", "adapter", "expected"),
        [
            ({"NetDevFuncType": "InfiniBand"}, {}, True),
            ({"NetDevFuncType": "Ethernet", "Id": "InfiniBand.1"}, {}, False),
            ({"Id": "InfiniBand.Slot.1-1"}, {}, True),
            ({"Id": "x"}, {"Name": "ConnectX InfiniBand"}, True),
            ({"Id": "x"}, {"Id": "a", "Model": "InfiniBand HCA"}, True),
            ({"Id": "x"}, {"Name": "Mellanox NVIDIA"}, False),
        ],
    )
    def test_infiniband_functions_are_recognized_by_explicit_signals_only(
        self, func, adapter, expected
    ):
        assert mag.is_infiniBand_function(func, adapter) is expected


class TestRedfishGet:
    def test_the_last_server_error_is_returned_after_the_retries(self):
        session = mock.Mock()
        session.get.return_value = Reply(503)
        with mock.patch.object(mag.time, "sleep"):
            reply = mag.redfish_get(session, "https://b", "/p", ("u", "p"), False, 5, 2)
        assert reply.status_code == 503
        assert session.get.call_count == 2

    def test_a_transient_error_is_retried_and_then_raised(self):
        session = mock.Mock()
        session.get.side_effect = mag.requests.exceptions.Timeout()
        with mock.patch.object(mag.time, "sleep"):
            with pytest.raises(mag.requests.exceptions.Timeout):
                mag.redfish_get(session, "https://b", "/p", ("u", "p"), False, 5, 2)
        assert session.get.call_count == 2


# ─── Collection of one server ────────────────────────────────────────────────


class TestCollection:
    def test_a_complete_bmc_gives_the_full_inventory(self):
        info, session = collect(bmc_tree(), default_group_name="grp7")
        assert info["service_tag"] == "TAG1"
        assert info["model"] == "R760"
        assert info["idrac_mac"] == "AA:BB:CC:DD:EE:FF"
        assert info["idrac_link_status"] == "LinkUp"
        assert (info["first_nic_name"], info["first_nic_mac"]) == (
            "NIC.Slot.1-1", "11:22:33:44:55:66"
        )
        assert info["ib_nic_name"] == "NIC.InfiniBand.3-1"
        assert info["ib_nic_link_status"] == "Up"
        assert (info["row"], info["rack"], info["uslot"]) == ("1", "2", "3")
        assert info["group_name"] == "grp7"
        assert session.closed is True

    def test_the_infiniband_name_is_left_empty_without_an_infiniband_subnet(self):
        info, _ = collect(bmc_tree(), ib_subnet="")
        assert info["ib_nic_name"] == ""

    def test_the_admin_inventory_group_wins_over_the_defaults(self):
        admin = dict(ADMIN, GROUP_NAME="SU3", FUNCTIONAL_GROUP_NAME="fg_gpu_x86_64")
        info, _ = collect(bmc_tree(), admin=admin, default_group_name="grp0")
        assert (info["group_name"], info["functional_group"]) == ("SU3", "fg_gpu_x86_64")

    def test_a_bmc_without_an_address_is_rejected(self):
        with pytest.raises(ValueError, match="missing BMC_IP"):
            mag.collect_server_inventory({}, "u", "p", "", False, 5, 1)

    def test_a_fixed_system_endpoint_is_used_directly(self):
        routes = bmc_tree()
        routes.pop("/redfish/v1/Systems")
        info, session = collect(routes, system_endpoint="/redfish/v1/Systems/System.Embedded.1")
        assert info["service_tag"] == "TAG1"
        assert "/redfish/v1/Systems" not in session.requested

    def test_a_failing_system_endpoint_names_the_status(self):
        with pytest.raises(ValueError, match="Failed to fetch system endpoint /s: HTTP 404"):
            collect({}, system_endpoint="/s")

    def test_a_failing_systems_collection_names_the_status(self):
        with pytest.raises(ValueError, match="Failed to fetch Systems collection .*HTTP 404"):
            collect({})

    def test_a_systems_collection_without_members_is_rejected(self):
        with pytest.raises(ValueError, match="No Systems member found"):
            collect(bmc_tree(**{"/redfish/v1/Systems": {"Members": [{}]}}))

    def test_a_service_tag_mismatch_is_rejected_naming_both_values(self):
        with pytest.raises(ValueError, match="inventory says TAG1, BMC reports OTHER"):
            collect(bmc_tree(**{"/redfish/v1/Systems/System.Embedded.1": {"SKU": "OTHER"}}))

    def test_the_service_tag_field_and_the_serial_number_are_used(self):
        routes = bmc_tree(**{"/redfish/v1/Systems/System.Embedded.1": {"Custom": "TAG1"}})
        info, _ = collect(routes, service_tag_field="Custom")
        assert info["service_tag"] == "TAG1"
        routes = bmc_tree(**{"/redfish/v1/Systems/System.Embedded.1": {"SerialNumber": "SER9"}})
        info, _ = collect(routes, admin={"BMC_IP": "10.9.9.9"})
        assert info["service_tag"] == "SER9"

    def test_the_manager_is_derived_from_the_attributes_endpoint(self):
        routes = bmc_tree()
        routes.pop("/redfish/v1/Managers")
        info, _ = collect(
            routes, manager_attributes_endpoint="/redfish/v1/Managers/iDRAC.Embedded.1/Attributes/"
        )
        assert info["idrac_mac"] == "AA:BB:CC:DD:EE:FF"

    def test_a_fixed_manager_endpoint_and_ethernet_collection_are_used(self):
        routes = bmc_tree()
        routes.pop("/redfish/v1/Managers")
        info, _ = collect(
            routes,
            manager_endpoint="/redfish/v1/Managers/iDRAC.Embedded.1",
            manager_ethernet_interfaces_endpoint=(
                "/redfish/v1/Managers/iDRAC.Embedded.1/EthernetInterfaces"
            ),
        )
        assert info["idrac_mac"] == "AA:BB:CC:DD:EE:FF"

    def test_the_idrac_manager_is_preferred_among_several(self):
        routes = bmc_tree(
            **{
                "/redfish/v1/Managers": members(
                    "/redfish/v1/Managers/Other", "/redfish/v1/Managers/iDRAC.Embedded.1"
                )
            }
        )
        info, _ = collect(routes)
        assert info["idrac_mac"] == "AA:BB:CC:DD:EE:FF"

    def test_missing_managers_leave_the_idrac_mac_empty(self):
        routes = bmc_tree()
        routes.pop("/redfish/v1/Managers")
        info, _ = collect(routes)
        assert info["idrac_mac"] == ""

    def test_interfaces_without_a_mac_or_path_are_skipped(self):
        routes = bmc_tree(
            **{
                "/redfish/v1/Managers/iDRAC.Embedded.1/EthernetInterfaces": {
                    "Members": [
                        {},
                        {"@odata.id": "/m/none"},
                        {"@odata.id": "/m/perm"},
                    ]
                },
                "/m/none": {"MACAddress": ""},
                "/m/perm": {"PermanentMACAddress": "112233445566"},
            }
        )
        info, _ = collect(routes)
        assert info["idrac_mac"] == "11:22:33:44:55:66"
        assert info["idrac_link_status"] == "Unknown"

    def test_a_link_up_ethernet_function_beats_the_first_one_with_a_mac(self):
        routes = bmc_tree(
            **{
                "/funcs/A1": members("/funcs/A1/down", "/funcs/A1/up", "/funcs/A1/ib"),
                "/funcs/A1/down": {
                    "Id": "NIC.Slot.0-1",
                    "Ethernet": {"MACAddress": "00:00:00:00:00:01", "LinkStatus": "Down"},
                },
                "/funcs/A1/up": {
                    "Id": "NIC.Slot.1-1", "NetDevFuncType": "Ethernet",
                    "Ethernet": {"MACAddress": "00:00:00:00:00:02", "LinkStatus": "Up"},
                },
            }
        )
        info, _ = collect(routes)
        assert info["first_nic_name"] == "NIC.Slot.1-1"

    def test_the_first_ethernet_function_with_a_mac_is_the_fallback(self):
        routes = bmc_tree(
            **{
                "/funcs/A1": members("/funcs/A1/down"),
                "/funcs/A1/down": {
                    "Id": "NIC.Slot.0-1",
                    "Ethernet": {"MACAddress": "00:00:00:00:00:01", "LinkStatus": "Down"},
                },
            }
        )
        info, _ = collect(routes)
        assert (info["first_nic_name"], info["first_nic_link_status"]) == ("NIC.Slot.0-1", "Down")

    def test_an_infiniband_function_that_is_down_is_kept_when_none_is_up(self):
        routes = bmc_tree(
            **{
                "/funcs/A1": members("/funcs/A1/ib"),
                "/funcs/A1/ib": {
                    "Id": "NIC.InfiniBand.3-1", "NetDevFuncType": "InfiniBand",
                    "Status": {"Health": "Warning"},
                },
            }
        )
        info, _ = collect(routes)
        assert (info["ib_nic_name"], info["ib_nic_link_status"]) == (
            "NIC.InfiniBand.3-1", "Warning"
        )

    def test_unreadable_adapters_and_functions_are_skipped(self):
        routes = bmc_tree(
            **{
                "/redfish/v1/Systems/System.Embedded.1/NetworkAdapters": members(
                    "",
                    "/adapters/broken",
                    "/adapters/no-functions",
                    "/adapters/bad-functions",
                    "/redfish/v1/Systems/System.Embedded.1/NetworkAdapters/A1",
                ),
                "/adapters/broken": RuntimeError("boom"),
                "/adapters/no-functions": {},
                "/adapters/bad-functions": {"NetworkDeviceFunctions": {"@odata.id": "/funcs/bad"}},
                "/funcs/bad": Reply(500),
                "/funcs/A1": {
                    "Members": [
                        {}, {"@odata.id": "/funcs/A1/broken"}, {"@odata.id": "/funcs/A1/eth"}
                    ]
                },
                "/funcs/A1/broken": RuntimeError("boom"),
            }
        )
        info, _ = collect(routes)
        assert info["first_nic_mac"] == "11:22:33:44:55:66"

    def test_the_system_ethernet_interfaces_are_the_last_fallback(self):
        routes = bmc_tree(
            **{
                "/redfish/v1/Systems/System.Embedded.1/NetworkAdapters": Reply(404),
                "/redfish/v1/Systems/System.Embedded.1/EthernetInterfaces": members(
                    "", "/e/none", "/e/one"
                ),
                "/e/none": {},
                "/e/one": {"Id": "NIC.Embedded.1", "MACAddress": "aabbccddee01"},
            }
        )
        info, _ = collect(routes)
        assert (info["first_nic_name"], info["first_nic_mac"]) == (
            "NIC.Embedded.1", "AA:BB:CC:DD:EE:01"
        )
        assert info["first_nic_link_status"] == "Unknown"

    def test_the_ethernet_fallback_gives_up_when_the_bmc_has_none(self):
        routes = bmc_tree(**{"/redfish/v1/Systems/System.Embedded.1/NetworkAdapters": Reply(404)})
        info, _ = collect(routes)
        assert info["first_nic_mac"] == ""


# ─── Module entry point ──────────────────────────────────────────────────────


@pytest.fixture
def run_main(monkeypatch):
    def run(inventory, results=None, check_mode=False):
        params = {
            "admin_inventory": inventory,
            "bmc_username": "root",
            "bmc_password": "secret",
            "default_functional_group": "slurm_node_rhel_10_0_aarch64",
            "default_group_name": "grp0",
            "ib_subnet": "",
            "verify_ssl": False,
            "timeout": 5,
            "max_retries": 1,
            "service_tag_field": "",
            "system_endpoint": "",
            "systems_collection_endpoint": "/redfish/v1/Systems",
            "system_network_adapters_endpoint": "",
            "system_ethernet_interfaces_endpoint": "",
            "manager_attributes_endpoint": "",
            "manager_endpoint": "",
            "managers_collection_endpoint": "/redfish/v1/Managers",
            "manager_ethernet_interfaces_endpoint": "",
        }
        module = StubModule(params, check_mode)
        monkeypatch.setattr(mag, "AnsibleModule", lambda **_kwargs: module)

        def collect_stub(entry, *_args):
            outcome = (results or {})[entry["BMC_IP"]]
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        monkeypatch.setattr(mag, "collect_server_inventory", collect_stub)
        with pytest.raises(ModuleExit) as exited:
            mag.main()
        return exited.value, module

    return run


class TestMain:
    def test_check_mode_collects_nothing(self, run_main):
        exited, _ = run_main([{"BMC_IP": "10.0.0.1"}], check_mode=True)
        assert not exited.failed
        assert exited.result == {"changed": False, "servers": []}

    def test_servers_are_returned_sorted_by_address(self, run_main):
        results = {"10.0.0.2": {"idrac_ip": "10.0.0.2"}, "10.0.0.1": {"idrac_ip": "10.0.0.1"}}
        exited, module = run_main([{"BMC_IP": "10.0.0.2"}, {"BMC_IP": "10.0.0.1"}], results)
        assert [s["idrac_ip"] for s in exited.result["servers"]] == ["10.0.0.1", "10.0.0.2"]
        assert exited.result["server_count"] == 2
        assert "failed_servers" not in exited.result
        # Only the expected SSL-disabled warning (verify_ssl defaults to false)
        assert all("SSL verification disabled" in w for w in module.warnings)

    def test_unreachable_servers_are_reported_when_others_succeed(self, run_main):
        results = {"10.0.0.1": {"idrac_ip": "10.0.0.1"}, "10.0.0.2": ValueError("HTTP 401")}
        exited, module = run_main([{"BMC_IP": "10.0.0.1"}, {"BMC_IP": "10.0.0.2"}], results)
        assert not exited.failed
        assert exited.result["server_count"] == 1
        assert {"bmc_ip": "10.0.0.2", "error": "HTTP 401"} in exited.result["failed_servers"]
        assert any("Some iDRACs could not be reached" in w for w in module.warnings)

    def test_no_reachable_server_fails_with_every_reason(self, run_main):
        results = {"10.0.0.1": ValueError("HTTP 401"), "10.0.0.2": ValueError("timeout")}
        exited, _ = run_main([{"BMC_IP": "10.0.0.1"}, {"BMC_IP": "10.0.0.2"}], results)
        assert exited.failed
        assert "No servers could be discovered" in exited.result["msg"]
        assert "HTTP 401" in exited.result["msg"] and "timeout" in exited.result["msg"]

    def test_missing_requests_library_fails_before_any_connection(self, run_main, monkeypatch):
        monkeypatch.setattr(mag, "HAS_REQUESTS", False)
        exited, _ = run_main([{"BMC_IP": "10.0.0.1"}])
        assert exited.failed
        assert "'requests' Python library is required" in exited.result["msg"]
