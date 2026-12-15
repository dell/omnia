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

"""Unit tests for the OME/OMRS inventory module (TC-UT-005, TC-UT-006, TC-UT-007).

The console client is exercised with a stubbed HTTP session: authentication,
retry, pagination, group and location maps and the extraction of one server. The
module entry point runs with a stub of ``AnsibleModule`` so that every success
and failure message of the selected console is checked.
"""

# Pytest injects fixtures by reusing fixture function names as test arguments,
# and descriptive test names make per-test docstrings redundant.
# pylint: disable=missing-function-docstring,missing-class-docstring,redefined-outer-name,protected-access,too-few-public-methods,too-many-public-methods

import importlib.util
from pathlib import Path
from unittest import mock

import pytest
import requests

from ut.ansible_stub import ModuleExit, StubModule

MODULE_PATH = (
    Path(__file__).resolve().parents[3]
    / "src" / "discovery" / "plugins" / "modules" / "ome_server_inventory.py"
)
_spec = importlib.util.spec_from_file_location("ome_server_inventory_coverage", str(MODULE_PATH))
inventory = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(inventory)


class Reply:
    """A stub of an HTTP response."""

    def __init__(self, status=200, body=None, headers=None):
        self.status_code = status
        self._body = {} if body is None else body
        self.headers = headers or {}

    def json(self):
        return self._body


def make_client(mechanism="ome", page_size=2):
    client = inventory.OMEClient(
        "10.0.0.5", "admin", "secret", False, page_size, None, mechanism
    )
    client.session = mock.MagicMock()
    return client


# ─── Client construction and authentication ──────────────────────────────────


class TestAuthentication:
    def test_unsupported_mechanism_is_rejected(self):
        with pytest.raises(ValueError, match="Unsupported discovery_mechanism 'other'"):
            inventory.OMEClient("10.0.0.5", "u", "p", discovery_mechanism="other")

    def test_page_size_is_clamped(self):
        assert inventory.OMEClient("10.0.0.5", "u", "p", page_size=0).page_size == 1
        assert inventory.OMEClient("10.0.0.5", "u", "p", page_size=99999).page_size == 1000

    def test_insecure_connection_warns_through_the_module(self):
        module = StubModule({})
        inventory.OMEClient("10.0.0.5", "u", "p", False, 10, module)
        assert any("SSL verification disabled" in w for w in module.warnings)

    @pytest.mark.parametrize("status", [200, 201])
    def test_successful_login_keeps_the_token_and_clears_the_password(self, status):
        client = make_client()
        client.session.post.return_value = Reply(status, headers={"X-Auth-Token": "tok"})
        assert client.authenticate() is True
        assert client.auth_token == "tok"
        assert client.password is None
        client.session.headers.update.assert_called_with({"X-Auth-Token": "tok"})

    def test_failed_login_records_the_status_and_still_clears_the_password(self):
        client = make_client()
        client.session.post.return_value = Reply(401)
        assert client.authenticate() is False
        assert client.auth_status == 401
        assert client.password is None
        assert client.auth_token is None

    def test_logout_deletes_the_session_and_ignores_errors(self):
        client = make_client()
        client.auth_token = "tok"
        client.session.delete.side_effect = RuntimeError("gone")
        client.logout()
        client.session.delete.assert_called_once()
        client.session.cookies.clear.assert_called_once()

    def test_logout_without_a_token_does_nothing(self):
        client = make_client()
        client.logout()
        client.session.delete.assert_not_called()


# ─── Retry and pagination ────────────────────────────────────────────────────


class TestRequestRetry:
    def test_server_errors_are_retried_and_the_last_response_is_returned(self):
        client = make_client()
        client.session.request.return_value = Reply(503)
        with mock.patch.object(inventory.time, "sleep") as sleep:
            result = client._request_with_retry("GET", "https://10.0.0.5/api/x")
        assert result.status_code == 503
        assert client.session.request.call_count == client.MAX_RETRIES
        assert sleep.call_count == client.MAX_RETRIES - 1

    def test_a_transient_error_followed_by_success_returns_the_success(self):
        client = make_client()
        client.session.request.side_effect = [requests.exceptions.Timeout(), Reply(200)]
        with mock.patch.object(inventory.time, "sleep"):
            assert client._request_with_retry("GET", "u").status_code == 200

    def test_exhausted_connection_errors_are_raised(self):
        client = make_client()
        client.session.request.side_effect = requests.exceptions.ConnectionError()
        with mock.patch.object(inventory.time, "sleep"):
            with pytest.raises(requests.exceptions.ConnectionError):
                client._request_with_retry("GET", "u")

    def test_client_errors_are_not_retried(self):
        client = make_client()
        client.session.request.return_value = Reply(404)
        assert client._request_with_retry("GET", "u").status_code == 404
        assert client.session.request.call_count == 1


class TestHttpTimeouts:
    """Every console call is bounded so an unresponsive OME cannot hang the module."""

    def test_authenticate_passes_a_timeout(self):
        client = make_client()
        client.session.post.return_value = Reply(201, headers={"X-Auth-Token": "tok"})
        client.authenticate()
        assert client.session.post.call_args.kwargs["timeout"] == client.HTTP_TIMEOUT

    def test_logout_passes_a_timeout(self):
        client = make_client()
        client.auth_token = "tok"
        client.logout()
        assert client.session.delete.call_args.kwargs["timeout"] == client.HTTP_TIMEOUT

    def test_request_with_retry_passes_a_default_timeout(self):
        client = make_client()
        client.session.request.return_value = Reply(200)
        client._request_with_retry("GET", "u")
        assert client.session.request.call_args.kwargs["timeout"] == client.HTTP_TIMEOUT

    def test_request_with_retry_keeps_an_explicit_timeout(self):
        client = make_client()
        client.session.request.return_value = Reply(200)
        client._request_with_retry("GET", "u", timeout=5)
        assert client.session.request.call_args.kwargs["timeout"] == 5

    def test_inventory_lookups_pass_a_timeout(self):
        client = make_client()
        client.session.get.return_value = Reply(200, {"value": []})
        client.get_device_inventory(1, "serverNetworkInterfaces")
        client.get_device_management_info(1)
        for call in client.session.get.call_args_list:
            assert call.kwargs["timeout"] == client.HTTP_TIMEOUT

    def test_an_unresponsive_console_fails_instead_of_hanging(self):
        client = make_client()
        client.session.request.side_effect = requests.exceptions.ReadTimeout()
        with mock.patch.object(inventory.time, "sleep"):
            with pytest.raises(requests.exceptions.Timeout):
                client._request_with_retry("GET", "u")
        assert client.session.request.call_count == client.MAX_RETRIES


class TestPagination:
    def test_all_pages_are_collected(self):
        client = make_client(page_size=2)
        pages = [
            Reply(200, {"@odata.count": 3, "value": [{"Id": 1}, {"Id": 2}]}),
            Reply(200, {"@odata.count": 3, "value": [{"Id": 3}]}),
        ]
        client.session.request.side_effect = pages
        items, stats = client.get_paginated("https://10.0.0.5/api/x")
        assert [i["Id"] for i in items] == [1, 2, 3]
        assert stats["pages_fetched"] == 2
        assert stats["total_pages"] == 2
        assert stats["devices_retrieved"] == 3

    def test_an_empty_inventory_is_one_empty_page(self):
        client = make_client()
        client.session.request.return_value = Reply(200, {"@odata.count": 0, "value": []})
        items, stats = client.get_paginated("https://10.0.0.5/api/x?a=b")
        assert items == []
        assert stats["total_devices_in_ome"] == 0
        assert "?a=b&$top=" in client.session.request.call_args.args[1]

    def test_collection_stops_when_the_total_is_reached(self):
        client = make_client(page_size=2)
        client.session.request.return_value = Reply(
            200, {"@odata.count": 2, "value": [{"Id": 1}, {"Id": 2}]}
        )
        items, _ = client.get_paginated("https://10.0.0.5/api/x")
        assert len(items) == 2
        assert client.session.request.call_count == 1

    def test_a_failing_later_page_fails_the_whole_collection(self):
        client = make_client(page_size=1)
        client.session.request.side_effect = [
            Reply(200, {"@odata.count": 2, "value": [{"Id": 1}]}),
            Reply(401),
        ]
        with pytest.raises(requests.exceptions.HTTPError, match="HTTP 401"):
            client.get_paginated("https://10.0.0.5/api/x")

    def test_missing_count_is_an_error_naming_the_console(self):
        client = make_client(mechanism="omrs")
        client.session.request.return_value = Reply(200, {"value": []})
        with pytest.raises(ValueError, match="OMRS response.*'@odata.count'"):
            client.get_paginated("https://10.0.0.5/api/v1/x")

    def test_devices_are_filtered_by_type(self):
        client = make_client(page_size=10)
        devices = [{"Id": 1, "Type": 1000}, {"Id": 2, "Type": 2000}]
        client.session.request.return_value = Reply(
            200, {"@odata.count": 2, "value": devices}
        )
        filtered, stats = client.get_all_devices(1000)
        assert [d["Id"] for d in filtered] == [1]
        assert stats["devices_after_type_filter"] == 1
        assert stats["device_type_filter"] == 1000

    def test_devices_without_a_filter_are_all_returned(self):
        client = make_client(page_size=10)
        client.session.request.return_value = Reply(
            200, {"@odata.count": 1, "value": [{"Id": 1}]}
        )
        devices, stats = client.get_all_devices()
        assert len(devices) == 1
        assert "device_type_filter" not in stats


# ─── Inventory lookups ───────────────────────────────────────────────────────


class TestInventoryLookups:
    def test_device_inventory_returns_the_object(self):
        client = make_client()
        client.session.get.return_value = Reply(200, {"InventoryInfo": [{"A": 1}]})
        assert client.get_device_inventory(7, "deviceLocation") == {"InventoryInfo": [{"A": 1}]}

    def test_device_inventory_wraps_a_list(self):
        client = make_client()
        client.session.get.return_value = Reply(200, [{"A": 1}])
        assert client.get_device_inventory(7, "deviceNics") == {"InventoryInfo": [{"A": 1}]}

    @pytest.mark.parametrize("reply", [Reply(404), RuntimeError("boom")])
    def test_device_inventory_failure_returns_nothing(self, reply):
        client = make_client()
        if isinstance(reply, Exception):
            client.session.get.side_effect = reply
        else:
            client.session.get.return_value = reply
        assert client.get_device_inventory(7, "deviceNics") == {}

    def test_management_info(self):
        client = make_client()
        client.session.get.return_value = Reply(200, {"value": [{"ManagementType": 2}]})
        assert client.get_device_management_info(7) == [{"ManagementType": 2}]
        client.session.get.return_value = Reply(500)
        assert client.get_device_management_info(7) == []

    def test_group_inventory_details(self):
        client = make_client()
        with mock.patch.object(client, "_request_with_retry") as request:
            request.return_value = Reply(200, {"value": [{"DeviceId": 1}]})
            assert client.get_group_inventory_details(5) == [{"DeviceId": 1}]
            request.return_value = Reply(200, [{"DeviceId": 2}])
            assert client.get_group_inventory_details(5) == [{"DeviceId": 2}]
            request.return_value = Reply(500)
            assert client.get_group_inventory_details(5) == []
            request.side_effect = RuntimeError("boom")
            assert client.get_group_inventory_details(5) == []


def location_entry(device_id, aisle="A1", rack="R2", slot="S3"):
    return {
        "DeviceId": device_id,
        "InventoryDetails": [
            {
                "InventoryType": "deviceLocation",
                "InventoryInfo": [{"Aisle": aisle, "Rack": rack, "Rackslot": slot}],
            }
        ],
    }


class TestLocationMap:
    def test_bulk_group_data_is_used_and_missing_devices_fall_back(self):
        client = make_client()
        with mock.patch.object(
            client, "get_group_inventory_details", return_value=[location_entry(1)]
        ), mock.patch.object(
            client,
            "get_device_inventory",
            side_effect=[
                {"InventoryInfo": [{"Aisle": " B ", "Rack": None, "Rackslot": "9"}]},
                {},
            ],
        ):
            result = client.build_device_location_map([{"Id": 10}, {"Name": "no-id"}], {1, 2, 3})
        assert result[1] == {"aisle": "A1", "rack": "R2", "rackslot": "S3"}
        located = [v for k, v in result.items() if k != 1]
        assert {"aisle": "B", "rack": "", "rackslot": "9"} in located
        assert {"aisle": "", "rack": "", "rackslot": ""} in located

    def test_entries_that_are_not_locations_are_skipped(self):
        client = make_client()
        entries = [
            {"DeviceId": None},
            {"DeviceId": 4, "InventoryDetails": [{"InventoryType": "other"}]},
            location_entry(1),
            location_entry(1, aisle="duplicate"),
        ]
        with mock.patch.object(client, "get_group_inventory_details", return_value=entries):
            result = client.build_device_location_map([{"Id": 10}], {1})
        assert result[1]["aisle"] == "A1"

    def test_a_group_response_that_is_not_a_list_is_ignored(self):
        client = make_client()
        with mock.patch.object(client, "get_group_inventory_details", return_value="bad"):
            assert client.build_device_location_map([{"Id": 10}], set()) == {}


# ─── Group map ───────────────────────────────────────────────────────────────


class TestGroupMap:
    def groups(self, client, all_groups, devices_by_url):
        def paginated(url):
            if url.endswith("/GroupService/Groups"):
                return all_groups, {}
            return devices_by_url.get(url, []), {}

        return mock.patch.object(client, "get_paginated", side_effect=paginated)

    def test_groups_under_the_static_container_are_mapped(self):
        client = make_client()
        all_groups = [
            {"Id": 1, "Name": "Static Groups"},
            {"Id": 11, "Name": "slurm_node", "ParentId": 1},
            {"Id": 12, "Name": "empty_group", "ParentId": 1},
            {"Id": 99, "Name": "elsewhere", "ParentId": 2},
        ]
        urls = {f"{client.api_url}/GroupService/Groups(11)/Devices": [{"Id": 100}, {"Id": 101}, {}]}
        with self.groups(client, all_groups, urls):
            mapping, conflicts, debug, targets = client.build_device_group_map()
        assert mapping == {100: "slurm_node", 101: "slurm_node"}
        assert conflicts == {}
        assert debug["static_container_found"] is True
        assert debug["empty_groups"] == ["empty_group"]
        assert [g["Name"] for g in targets] == ["slurm_node", "empty_group"]

    def test_a_device_in_two_groups_is_a_conflict(self):
        client = make_client()
        all_groups = [
            {"Id": 1, "Name": "Static Groups"},
            {"Id": 11, "Name": "a", "ParentId": 1},
            {"Id": 12, "Name": "b", "ParentId": 1},
        ]
        urls = {
            f"{client.api_url}/GroupService/Groups(11)/Devices": [{"Id": 100}],
            f"{client.api_url}/GroupService/Groups(12)/Devices": [{"Id": 100}],
        }
        with self.groups(client, all_groups, urls):
            mapping, conflicts, debug, _ = client.build_device_group_map()
        assert mapping == {100: "a"}
        assert conflicts == {100: ["a", "b"]}
        assert debug["conflicting_device_count"] == 1

    def test_without_the_container_system_groups_are_skipped(self):
        client = make_client()
        all_groups = [
            {"Id": 1, "Name": "All Devices"},
            {"Id": 2, "Name": "custom_group"},
            {"Id": 3, "Name": ""},
        ]
        urls = {f"{client.api_url}/GroupService/Groups(2)/Devices": [{"Id": 5}]}
        with self.groups(client, all_groups, urls):
            mapping, _, debug, targets = client.build_device_group_map()
        assert mapping == {5: "custom_group"}
        assert debug["static_container_found"] is False
        assert debug["static_container_id"] is None
        assert [g["Name"] for g in targets] == ["custom_group", ""]

    def test_a_navigation_link_of_the_same_console_is_followed(self):
        client = make_client()
        link = "/api/GroupService/Groups(11)/Devices?x=1"
        all_groups = [
            {"Id": 1, "Name": "Static Groups"},
            {"Id": 11, "Name": "a", "ParentId": 1, "Devices@odata.navigationLink": link},
        ]
        urls = {f"https://10.0.0.5{link}": [{"Id": 7}]}
        with self.groups(client, all_groups, urls):
            mapping, _, _, _ = client.build_device_group_map()
        assert mapping == {7: "a"}

    def test_a_foreign_navigation_link_is_replaced_by_the_console_url(self):
        client = make_client()
        all_groups = [
            {"Id": 1, "Name": "Static Groups"},
            {
                "Id": 11,
                "Name": "a",
                "ParentId": 1,
                "Devices@odata.navigationLink": "https://evil.example.com/steal",
            },
        ]
        urls = {f"{client.api_url}/GroupService/Groups(11)/Devices": [{"Id": 7}]}
        with self.groups(client, all_groups, urls) as patched:
            mapping, _, _, _ = client.build_device_group_map()
        assert mapping == {7: "a"}
        requested = [call.args[0] for call in patched.call_args_list]
        assert not any("evil.example.com" in url for url in requested)


# ─── Extraction of one server ────────────────────────────────────────────────


def nic(name, mac, status="Up", port_id=None):
    port = {"Partitions": [{"CurrentMacAddress": mac}], "LinkStatus": status}
    if port_id:
        port["PortId"] = port_id
    return {"NicId": name, "Ports": [port]}


class FakeClient:
    """A client returning canned inventory for extract_server_info."""

    def __init__(self, nics=None, device_nics=None, management=None):
        self.nics = nics or []
        self.device_nics = device_nics or []
        self.management = management or []

    def get_device_management_info(self, _device_id):
        return self.management

    def get_device_inventory(self, _device_id, inventory_type):
        if inventory_type == "serverNetworkInterfaces":
            return {"InventoryInfo": self.nics}
        return {"InventoryInfo": self.device_nics}


class TestExtractServerInfo:
    def device(self, **extra):
        base = {"Id": 1, "Identifier": "TAG1", "DeviceName": "node1", "Model": "R760"}
        base.update(extra)
        return base

    def test_management_address_of_the_device_is_used(self):
        mgmt = [
            {"ManagementType": 1},
            {
                "ManagementType": 2,
                "NetworkAddress": "10.1.1.1",
                "MacAddress": "AA:AA",
                "DnsName": "idrac-1",
            },
        ]
        info = inventory.extract_server_info(FakeClient(), self.device(DeviceManagement=mgmt))
        assert info["idrac_ip"] == "10.1.1.1"
        assert info["idrac_mac"] == "AA:AA"
        assert info["idrac_hostname"] == "idrac-1"
        assert info["idrac_link_status"] == "Up"

    def test_management_endpoint_is_the_fallback(self):
        client = FakeClient(
            management=[
                {"ManagementType": 2, "NetworkAddress": "10.2.2.2", "InstrumentationName": "i2"}
            ]
        )
        info = inventory.extract_server_info(client, self.device())
        assert info["idrac_ip"] == "10.2.2.2"
        assert info["idrac_hostname"] == "i2"

    def test_the_first_nic_with_link_up_is_preferred(self):
        client = FakeClient(
            nics=[nic("NIC.Slot.1", "11:11", "Down"), nic("NIC.Slot.2", "22:22", "Up")]
        )
        info = inventory.extract_server_info(client, self.device())
        assert (info["first_nic_name"], info["first_nic_mac"]) == ("NIC.Slot.2", "22:22")
        assert info["first_nic_link_status"] == "Up"

    @pytest.mark.xfail(
        strict=True,
        reason="DEFECT: the iDRAC exclusion compares 'iDRAC' with an upper-cased NicId, "
        "so an iDRAC NIC is never skipped",
    )
    def test_an_idrac_nic_is_never_the_first_nic(self):
        client = FakeClient(nics=[nic("iDRAC.Embedded.1", "00:00"), nic("NIC.Slot.2", "22:22")])
        info = inventory.extract_server_info(client, self.device())
        assert info["first_nic_name"] == "NIC.Slot.2"

    def test_the_first_nic_is_the_fallback_when_no_link_is_up(self):
        client = FakeClient(
            nics=[
                {"NicId": "NIC.Slot.0", "Ports": [{"Partitions": []}]},
                {"NicId": "NIC.Slot.9", "Ports": [{"Partitions": [{"CurrentMacAddress": ""}]}]},
                nic("NIC.Slot.1", "11:11", "Down"),
                nic("NIC.Slot.2", "22:22", None),
            ]
        )
        info = inventory.extract_server_info(client, self.device())
        assert (info["first_nic_name"], info["first_nic_mac"]) == ("NIC.Slot.1", "11:11")
        assert info["first_nic_link_status"] == "Down"

    def test_the_device_nic_inventory_is_the_last_fallback(self):
        client = FakeClient(device_nics=[{"NicId": "NIC.Embedded.1", "MacAddress": "33:33"}])
        info = inventory.extract_server_info(client, self.device())
        assert (info["first_nic_name"], info["first_nic_mac"]) == ("NIC.Embedded.1", "33:33")

    def test_infiniband_port_with_link_up_wins(self):
        client = FakeClient(
            nics=[
                nic("InfiniBand.Slot.1", "aa", "Down", "InfiniBand.Slot.1-1"),
                nic("InfiniBand.Slot.2", "bb", "Up", "InfiniBand.Slot.2-1"),
            ]
        )
        info = inventory.extract_server_info(client, self.device())
        assert info["ib_nic_name"] == "InfiniBand.Slot.2-1"
        assert info["ib_nic_link_status"] == "Up"

    def test_infiniband_unknown_is_preferred_over_down(self):
        client = FakeClient(
            nics=[
                nic("InfiniBand.Slot.1", "aa", "Down", "InfiniBand.Slot.1-1"),
                nic("InfiniBand.Slot.2", "bb", "Unknown", "InfiniBand.Slot.2-1"),
            ]
        )
        info = inventory.extract_server_info(client, self.device())
        assert info["ib_nic_name"] == "InfiniBand.Slot.2-1"
        assert info["ib_nic_link_status"] == "Unknown"

    def test_infiniband_name_falls_back_to_the_nic_id_without_a_port_id(self):
        client = FakeClient(nics=[nic("NIC.InfiniBand.3-1", "aa", "Up")])
        assert inventory.extract_server_info(client, self.device())["ib_nic_name"] == (
            "NIC.InfiniBand.3-1"
        )

    def test_a_malformed_infiniband_name_is_rejected(self):
        client = FakeClient(nics=[nic("InfiniBand.Slot.1", "aa", "Up", "$(echo pwned)")])
        info = inventory.extract_server_info(client, self.device())
        assert info["ib_nic_name"] == ""

    def test_group_and_location_are_added_from_the_prebuilt_maps(self):
        info = inventory.extract_server_info(
            FakeClient(),
            self.device(),
            {1: "slurm_node"},
            {1: {"aisle": "A", "rack": "R", "rackslot": "S"}},
        )
        assert info["group_name"] == "slurm_node"
        assert (info["aisle"], info["rack"], info["rackslot"]) == ("A", "R", "S")

    def test_the_service_tag_falls_back_to_the_device_service_tag(self):
        device = {"Id": 2, "DeviceServiceTag": "TAG2"}
        assert inventory.extract_server_info(FakeClient(), device)["service_tag"] == "TAG2"


# ─── Module entry point ──────────────────────────────────────────────────────


PARAMS = {
    "discovery_mechanism": "omrs",
    "console_ip": "10.0.0.8",
    "console_username": "admin",
    "console_password": "secret",
    "device_type": 1000,
    "verify_ssl": False,
    "page_size": 200,
}


class MainClient:
    """A stub OMEClient driven by the test through class attributes."""

    label = "OMRS"
    api_url = "https://10.0.0.8/api/v1"
    auth_status = 200
    authenticated = True
    devices = []
    group_result = ({}, {}, {"static_container_found": True, "target_group_names": ["g"],
                             "empty_groups": []}, [])
    error = None
    logged_out = False

    def __init__(self, *_args, **_kwargs):
        pass

    def authenticate(self):
        return type(self).authenticated

    def get_all_devices(self, _device_type):
        if type(self).error:
            raise type(self).error  # pylint: disable=raising-bad-type
        return type(self).devices, {"pages_fetched": 1}

    def build_device_group_map(self):
        return type(self).group_result

    def build_device_location_map(self, _groups, _ids):
        return {}

    def logout(self):
        type(self).logged_out = True


CLIENT_DEFAULTS = {
    "authenticated": True,
    "auth_status": 200,
    "devices": [],
    "group_result": (
        {}, {},
        {"static_container_found": True, "target_group_names": ["g"], "empty_groups": []},
        [],
    ),
    "error": None,
    "logged_out": False,
}


@pytest.fixture
def run_main(monkeypatch):
    def run(params=None, **overrides):
        for key, value in dict(CLIENT_DEFAULTS, **overrides).items():
            setattr(MainClient, key, value)
        module = StubModule(dict(PARAMS, **(params or {})))
        monkeypatch.setattr(inventory, "AnsibleModule", lambda **_kwargs: module)
        monkeypatch.setattr(inventory, "OMEClient", MainClient)
        with pytest.raises(ModuleExit) as exited:
            inventory.main()
        return exited.value, module

    yield run
    for key, value in CLIENT_DEFAULTS.items():
        setattr(MainClient, key, value)


class TestMain:
    def test_success_lists_only_devices_with_a_service_tag(self, run_main):
        devices = [{"Id": 1, "Identifier": "TAG1"}, {"Id": 2}]
        with mock.patch.object(
            inventory, "extract_server_info",
            side_effect=lambda _c, d, *_a: {"service_tag": d.get("Identifier", "")},
        ):
            exited, _ = run_main(devices=devices)
        assert not exited.failed
        assert exited.result["device_count"] == 1
        assert exited.result["changed"] is False
        assert MainClient.logged_out is True

    def test_failed_login_names_the_console_and_the_credential_keys(self, run_main):
        exited, _ = run_main(authenticated=False, auth_status=401)
        assert exited.failed
        message = exited.result["msg"]
        assert "Failed to authenticate with OMRS at 10.0.0.8" in message
        assert "HTTP 401" in message
        assert "omrs_username" in message and "omrs_password" in message

    def test_conflicting_static_groups_fail_with_the_device_tags(self, run_main):
        group_result = (
            {}, {1: ["a", "b"]},
            {"static_container_found": True, "target_group_names": ["a", "b"], "empty_groups": []},
            [],
        )
        exited, _ = run_main(devices=[{"Id": 1, "Identifier": "TAG1"}], group_result=group_result)
        assert exited.failed
        assert "Conflicting OMRS static group assignments" in exited.result["msg"]
        assert "Device TAG1: member of groups [a, b]" in exited.result["msg"]

    @pytest.mark.parametrize(
        ("debug", "expected"),
        [
            ({"static_container_found": False, "target_group_names": [], "empty_groups": []},
             "'Static Groups' container not found"),
            ({"static_container_found": True, "target_group_names": [], "empty_groups": []},
             "contains no groups"),
            ({"static_container_found": True, "target_group_names": ["g"], "empty_groups": ["g"]},
             "Static group 'g' exists but has no devices"),
        ],
    )
    def test_group_problems_are_warnings_naming_the_console(self, run_main, debug, expected):
        exited, module = run_main(group_result=({}, {}, debug, []))
        assert not exited.failed
        assert any("OMRS" in w and expected in w for w in module.warnings)

    @pytest.mark.parametrize(
        ("error", "expected"),
        [
            (inventory.ConnectionError(), "Failed to connect to OMRS"),
            (inventory.Timeout(), "Connection to OMRS timed out"),
            (inventory.TooManyRedirects(), "Too many redirects"),
            (inventory.RequestException(), "Failed to communicate with OMRS"),
            (RuntimeError("secret detail"), "An unexpected error occurred"),
        ],
    )
    def test_collection_errors_name_the_console_without_leaking_details(
        self, run_main, error, expected
    ):
        exited, _ = run_main(error=error)
        assert exited.failed
        assert "Error collecting OMRS inventory" in exited.result["msg"]
        assert expected in exited.result["msg"]
        assert "secret detail" not in exited.result["msg"]
        assert MainClient.logged_out is True

    @pytest.mark.xfail(
        strict=True,
        reason="DEFECT: SSLError is a ConnectionError, so the SSL branch of main() is unreachable "
        "and a certificate failure is reported as a connection failure",
    )
    def test_a_certificate_failure_is_reported_as_one(self, run_main):
        exited, _ = run_main(error=inventory.SSLError())
        assert "SSL certificate validation failed" in exited.result["msg"]

    def test_an_http_error_names_the_status(self, run_main):
        response = mock.Mock(status_code=503)
        exited, _ = run_main(error=inventory.HTTPError(response=response))
        assert exited.failed
        assert "OMRS returned HTTP error 503" in exited.result["msg"]

    def test_missing_requests_library_fails_before_any_connection(self, monkeypatch):
        monkeypatch.setattr(inventory, "HAS_REQUESTS", False)
        with pytest.raises(ModuleExit) as exited:
            module = StubModule(dict(PARAMS))
            monkeypatch.setattr(inventory, "AnsibleModule", lambda **_kwargs: module)
            inventory.main()
        assert exited.value.failed
        assert "'requests' Python library is required" in exited.value.result["msg"]


# ─── Story #4: BMC_IPV6 extraction from OME management (FR-3.3) ─────────────


class TestExtractIdracManagement:
    """FR-3.3: _extract_idrac_management extracts IPv4 and IPv6 from
    DeviceManagement entries."""

    def _info(self):
        return {
            "idrac_ip": "",
            "idrac_mac": "",
            "idrac_link_status": "",
            "idrac_hostname": "",
            "bmc_ipv6": "",
        }

    def test_ipv4_only_entry(self):
        mgmt = [{"ManagementType": 2, "NetworkAddress": "10.1.1.1",
                  "MacAddress": "AA:BB", "DnsName": "idrac-1"}]
        info = self._info()
        inventory._extract_idrac_management(mgmt, info)
        assert info["idrac_ip"] == "10.1.1.1"
        assert info["idrac_mac"] == "AA:BB"
        assert info["idrac_hostname"] == "idrac-1"
        assert info["bmc_ipv6"] == ""

    def test_ipv6_only_entry(self):
        mgmt = [{"ManagementType": 2, "NetworkAddress": "fd00:10::43",
                  "MacAddress": "CC:DD"}]
        info = self._info()
        inventory._extract_idrac_management(mgmt, info)
        assert info["idrac_ip"] == ""
        assert info["bmc_ipv6"] == "fd00:10::43"

    def test_ipv4_and_ipv6_entries(self):
        mgmt = [
            {"ManagementType": 2, "NetworkAddress": "10.1.1.1",
             "MacAddress": "AA:BB", "DnsName": "idrac-1"},
            {"ManagementType": 2, "NetworkAddress": "fd00:10::43",
             "MacAddress": "AA:BB"},
        ]
        info = self._info()
        inventory._extract_idrac_management(mgmt, info)
        assert info["idrac_ip"] == "10.1.1.1"
        assert info["bmc_ipv6"] == "fd00:10::43"
        assert info["idrac_hostname"] == "idrac-1"

    def test_link_local_ipv6_rejected(self):
        mgmt = [{"ManagementType": 2, "NetworkAddress": "fe80::1",
                  "MacAddress": "CC:DD"}]
        info = self._info()
        inventory._extract_idrac_management(mgmt, info)
        assert info["bmc_ipv6"] == ""

    def test_loopback_ipv6_rejected(self):
        mgmt = [{"ManagementType": 2, "NetworkAddress": "::1",
                  "MacAddress": "CC:DD"}]
        info = self._info()
        inventory._extract_idrac_management(mgmt, info)
        assert info["bmc_ipv6"] == ""

    def test_multicast_ipv6_rejected(self):
        mgmt = [{"ManagementType": 2, "NetworkAddress": "ff02::1",
                  "MacAddress": "CC:DD"}]
        info = self._info()
        inventory._extract_idrac_management(mgmt, info)
        assert info["bmc_ipv6"] == ""

    def test_non_idrac_management_type_ignored(self):
        mgmt = [{"ManagementType": 1, "NetworkAddress": "fd00::1"}]
        info = self._info()
        inventory._extract_idrac_management(mgmt, info)
        assert info["bmc_ipv6"] == ""
        assert info["idrac_ip"] == ""

    def test_empty_mgmt_list(self):
        info = self._info()
        inventory._extract_idrac_management([], info)
        assert info["idrac_ip"] == ""
        assert info["bmc_ipv6"] == ""

    def test_first_valid_ipv6_wins(self):
        mgmt = [
            {"ManagementType": 2, "NetworkAddress": "fd00:10::1"},
            {"ManagementType": 2, "NetworkAddress": "fd00:10::2"},
        ]
        info = self._info()
        inventory._extract_idrac_management(mgmt, info)
        assert info["bmc_ipv6"] == "fd00:10::1"

    def test_global_unicast_ipv6_accepted(self):
        mgmt = [{"ManagementType": 2, "NetworkAddress": "2001:db8::1"}]
        info = self._info()
        inventory._extract_idrac_management(mgmt, info)
        assert info["bmc_ipv6"] == "2001:db8::1"

    def test_bracketed_ipv6_stripped(self):
        """OME wraps IPv6 in brackets (e.g. '[fd00::13]'); brackets must be stripped."""
        mgmt = [{"ManagementType": 2, "NetworkAddress": "[fd00:10:43:1::13]",
                  "MacAddress": "EC:2A:72:3B:A8:52", "InstrumentationName": "nid0004"}]
        info = self._info()
        inventory._extract_idrac_management(mgmt, info)
        assert info["bmc_ipv6"] == "fd00:10:43:1::13"
        assert info["idrac_mac"] == "EC:2A:72:3B:A8:52"

    def test_ipv6_only_hostname_fallback(self):
        """When only IPv6 management exists, hostname is extracted from that entry."""
        mgmt = [{"ManagementType": 2, "NetworkAddress": "[fd00:10:43:1::13]",
                  "MacAddress": "EC:2A", "InstrumentationName": "nid0004"}]
        info = self._info()
        inventory._extract_idrac_management(mgmt, info)
        assert info["idrac_hostname"] == "nid0004"
        assert info["idrac_ip"] == ""
