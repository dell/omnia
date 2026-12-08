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

"""Unit tests for the mechanism-aware OME/OMRS console helpers of the FVT (TC-FVT-011).

The helpers read the console of the selected mechanism: the REST root and the
credential keys come from the mechanism profile, and a device lookup that finds
nothing is reported as a clear failure instead of a KeyError.
"""

# pylint: disable=missing-function-docstring,too-few-public-methods

from unittest import mock

import pytest

from library.functions import ome_func

PROFILES = [
    ("ome", "OME", "/api", "ome_username", "ome_password"),
    ("omrs", "OMRS", "/api/v1", "omrs_username", "omrs_password"),
]


class TestMechanismProfile:
    """The selected mechanism decides the REST root and the credential keys."""

    @pytest.mark.parametrize(("mechanism", "label", "prefix", "user_key", "pass_key"), PROFILES)
    def test_profile_follows_the_selected_mechanism(
        self, mechanism, label, prefix, user_key, pass_key
    ):
        with mock.patch.object(
            ome_func, "load_test_config", return_value={"discovery_mechanism": mechanism}
        ):
            profile = ome_func.get_mechanism_profile()
        assert profile["label"] == label
        assert profile["api_prefix"] == prefix
        assert profile["username_key"] == user_key
        assert profile["password_key"] == pass_key

    def test_unsupported_mechanism_is_rejected_naming_the_allowed_values(self):
        with mock.patch.object(
            ome_func, "load_test_config", return_value={"discovery_mechanism": "other"}
        ):
            with pytest.raises(ValueError, match="Allowed: ome, omrs"):
                ome_func.get_discovery_mechanism()


class TestDeviceLookupWithoutMatch:
    """A lookup that finds no device fails clearly for the helpers that use it."""

    def test_device_not_found_is_a_clear_failure(self):
        with mock.patch.object(
            ome_func, "get_ome_session", return_value={"success": True, "ome_ip": "10.0.0.5", "token": "t"}
        ), mock.patch.object(
            ome_func, "_ome_api_request", return_value={"success": True, "response": {"value": []}}
        ):
            result = ome_func.get_ome_device_details(mock.MagicMock(), "NOSUCHTAG")
        assert result["success"] is False
        assert result["error"] == "Device 'NOSUCHTAG' not found in OME"

    def test_admin_mac_check_reports_the_missing_device_instead_of_raising(self):
        mapping = {
            "success": True,
            "headers": ["SERVICE_TAG", "ADMIN_MAC", "HOSTNAME"],
            "rows": [["NOSUCHTAG", "AA:BB:CC:DD:EE:FF", "node1"]],
        }
        missing = {"success": False, "error": "Device 'NOSUCHTAG' not found in OME"}
        with mock.patch.object(
            ome_func, "_get_ome_config", return_value={"success": True}
        ), mock.patch.object(
            ome_func, "_read_pxe_mapping_raw", return_value=mapping
        ), mock.patch.object(
            ome_func, "get_ome_device_details", return_value=missing
        ):
            result = ome_func.check_admin_mac_validation(mock.MagicMock())
        assert result["success"] is False
        assert result["error"] == "1 MAC mismatches"
        assert "node1" in result["mac_mismatches"][0]
        assert "not found in OME" in result["mac_mismatches"][0]
