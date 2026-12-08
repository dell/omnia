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

"""UT-004 - BMC Redfish config validation contract (ER FR-3.1).

Unit tests for validate_bmc_redfish_config.py: CSV parsing, required-key
enforcement, endpoint path validation, and documented error paths.
The Ansible module wrapper is not invoked; the pure-Python ``read_csv`` and
``validate`` functions are tested directly.
"""

# pylint: disable=missing-function-docstring,redefined-outer-name

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
BMC_CONFIG_MODULE = (
    REPO_ROOT
    / "src" / "discovery" / "plugins" / "modules" / "validate_bmc_redfish_config.py"
)


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


bmc = _load_module("validate_bmc_redfish_config_under_test", BMC_CONFIG_MODULE)

# Minimal valid CSV content matching required keys
VALID_CSV = """\
key,value
vendor_profile,dell_idrac
system_endpoint,/redfish/v1/Systems/System.Embedded.1
manager_attributes_endpoint,/redfish/v1/Managers/iDRAC.Embedded.1/Attributes
service_tag_field,SKU
"""

# Full CSV with endpoint and optional keys
FULL_CSV = """\
key,value
vendor_profile,dell_idrac
system_endpoint,/redfish/v1/Systems/System.Embedded.1
systems_collection_endpoint,/redfish/v1/Systems
system_network_adapters_endpoint,/redfish/v1/Systems/System.Embedded.1/NetworkAdapters
system_ethernet_interfaces_endpoint,/redfish/v1/Systems/System.Embedded.1/EthernetInterfaces
manager_endpoint,/redfish/v1/Managers/iDRAC.Embedded.1
managers_collection_endpoint,/redfish/v1/Managers
manager_attributes_endpoint,/redfish/v1/Managers/iDRAC.Embedded.1/Attributes
manager_ethernet_interfaces_endpoint,/redfish/v1/Managers/iDRAC.Embedded.1/EthernetInterfaces
service_tag_field,SKU
"""


def _write_csv(tmp_path, content, name="bmc_redfish_config.csv"):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return str(path)


# ─── CSV parsing ─────────────────────────────────────────────────────────────


class TestReadCSV:
    """read_csv parses two-column key-value CSVs correctly."""

    def test_valid_csv_returns_dict(self, tmp_path):
        data = bmc.read_csv(_write_csv(tmp_path, VALID_CSV))
        assert data["vendor_profile"] == "dell_idrac"
        assert data["system_endpoint"] == "/redfish/v1/Systems/System.Embedded.1"
        assert data["service_tag_field"] == "SKU"

    def test_csv_without_header_row(self, tmp_path):
        content = "vendor_profile,dell_idrac\nservice_tag_field,SKU\n"
        data = bmc.read_csv(_write_csv(tmp_path, content))
        assert data["vendor_profile"] == "dell_idrac"
        assert data["service_tag_field"] == "SKU"

    def test_csv_with_header_row_skips_it(self, tmp_path):
        data = bmc.read_csv(_write_csv(tmp_path, VALID_CSV))
        assert "key" not in data

    def test_empty_csv_raises(self, tmp_path):
        path = tmp_path / "empty.csv"
        path.write_text("", encoding="utf-8")
        with pytest.raises(ValueError, match="empty"):
            bmc.read_csv(str(path))

    def test_single_column_row_raises(self, tmp_path):
        content = "key,value\nvendor_profile\n"
        with pytest.raises(ValueError, match="two columns"):
            bmc.read_csv(_write_csv(tmp_path, content))

    def test_blank_rows_are_skipped(self, tmp_path):
        content = "key,value\nvendor_profile,dell_idrac\n\nservice_tag_field,SKU\n"
        data = bmc.read_csv(_write_csv(tmp_path, content))
        assert len(data) == 2

    def test_blank_key_rows_are_skipped(self, tmp_path):
        content = "key,value\n,ignored_value\nvendor_profile,dell_idrac\n"
        data = bmc.read_csv(_write_csv(tmp_path, content))
        assert "" not in data
        assert data["vendor_profile"] == "dell_idrac"

    def test_whitespace_is_stripped(self, tmp_path):
        content = "key,value\n  vendor_profile  ,  dell_idrac  \n"
        data = bmc.read_csv(_write_csv(tmp_path, content))
        assert data["vendor_profile"] == "dell_idrac"

    def test_full_csv_parses_all_keys(self, tmp_path):
        data = bmc.read_csv(_write_csv(tmp_path, FULL_CSV))
        assert len(data) >= 10


# ─── Validation ──────────────────────────────────────────────────────────────


class TestValidate:
    """validate() enforces required keys and endpoint path rules."""

    def test_valid_data_passes(self, tmp_path):
        data = bmc.read_csv(_write_csv(tmp_path, VALID_CSV))
        bmc.validate(data)

    def test_full_data_passes(self, tmp_path):
        data = bmc.read_csv(_write_csv(tmp_path, FULL_CSV))
        bmc.validate(data)

    @pytest.mark.parametrize("missing_key", [
        "vendor_profile",
        "system_endpoint",
        "manager_attributes_endpoint",
        "service_tag_field",
    ])
    def test_missing_required_key_raises(self, tmp_path, missing_key):
        data = bmc.read_csv(_write_csv(tmp_path, VALID_CSV))
        del data[missing_key]
        with pytest.raises(ValueError, match=f"Missing required key '{missing_key}'"):
            bmc.validate(data)

    @pytest.mark.parametrize("missing_key", [
        "vendor_profile",
        "system_endpoint",
        "manager_attributes_endpoint",
        "service_tag_field",
    ])
    def test_empty_required_key_raises(self, tmp_path, missing_key):
        data = bmc.read_csv(_write_csv(tmp_path, VALID_CSV))
        data[missing_key] = ""
        with pytest.raises(ValueError, match=f"Missing required key '{missing_key}'"):
            bmc.validate(data)

    @pytest.mark.parametrize("endpoint_key", [
        "system_endpoint",
        "systems_collection_endpoint",
        "system_network_adapters_endpoint",
        "manager_endpoint",
        "managers_collection_endpoint",
        "manager_attributes_endpoint",
        "manager_ethernet_interfaces_endpoint",
    ])
    def test_endpoint_without_leading_slash_raises(self, tmp_path, endpoint_key):
        data = bmc.read_csv(_write_csv(tmp_path, FULL_CSV))
        data[endpoint_key] = "redfish/v1/bad"
        with pytest.raises(ValueError, match=f"must start with '/'"):
            bmc.validate(data)

    def test_endpoint_with_leading_slash_passes(self, tmp_path):
        data = bmc.read_csv(_write_csv(tmp_path, FULL_CSV))
        bmc.validate(data)

    def test_empty_optional_endpoint_passes(self, tmp_path):
        data = bmc.read_csv(_write_csv(tmp_path, VALID_CSV))
        data["systems_collection_endpoint"] = ""
        bmc.validate(data)

    def test_multiple_errors_joined(self, tmp_path):
        data = {}
        with pytest.raises(ValueError) as exc_info:
            bmc.validate(data)
        msg = str(exc_info.value)
        assert "vendor_profile" in msg
        assert "system_endpoint" in msg


# ─── REQUIRED_KEYS and ENDPOINT_KEYS constants ──────────────────────────────


class TestConstants:
    """Module constants are defined and consistent."""

    def test_required_keys_defined(self):
        assert len(bmc.REQUIRED_KEYS) == 4
        assert "vendor_profile" in bmc.REQUIRED_KEYS
        assert "service_tag_field" in bmc.REQUIRED_KEYS

    def test_endpoint_keys_defined(self):
        assert len(bmc.ENDPOINT_KEYS) >= 7
        for key in bmc.ENDPOINT_KEYS:
            assert "endpoint" in key.lower() or key == "location_endpoint"

    def test_required_keys_subset_of_endpoint_or_other(self):
        # system_endpoint and manager_attributes_endpoint are both required
        # AND endpoint keys.
        endpoint_required = set(bmc.REQUIRED_KEYS) & set(bmc.ENDPOINT_KEYS)
        assert "system_endpoint" in endpoint_required
        assert "manager_attributes_endpoint" in endpoint_required
