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

"""Unit tests for the discovery_mechanism (ome | omrs | idrac) parameter.

Covers the live L2 validation flow, the per-mechanism behavior of the
inventory client (REST API prefix, labels, session handling), and the
contract that keeps every component's mechanism table aligned.

ome and omrs are console mechanisms reached at a console IP and served by
ome_server_inventory. magellan is a non-console mechanism: it discovers iDRACs
directly over Redfish, has no console IP, and is not handled by
ome_server_inventory. The contract tests below treat the console mechanisms as a
subset of the full registry accordingly.
"""

# Pytest injects fixtures by reusing fixture function names as test arguments,
# and descriptive test names make per-test docstrings redundant.
# pylint: disable=missing-function-docstring,redefined-outer-name,protected-access

import importlib.util
import json
import logging
import sys
from pathlib import Path
from unittest import mock

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
SRC_DIR = REPO_ROOT / "src" / "discovery"
VALIDATION_ROOT = SRC_DIR / "plugins" / "module_utils" / "discovery_validation"
LOGGER = logging.getLogger(__name__)


def _load_module(name, path):
    """Load a source file as an importable module without installing it."""
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


flow = _load_module(
    "discovery_validation_flow_under_test",
    VALIDATION_ROOT / "discovery_validation_flow.py",
)
inventory = _load_module(
    "ome_server_inventory_under_test",
    SRC_DIR / "plugins" / "modules" / "ome_server_inventory.py",
)


# ─── Live L2 validation flow (discovery_validation_flow.py) ──────────────────


class TestLiveValidationFlow:
    """The flow module is the validator the Ansible module actually calls."""

    def test_default_mechanism_requires_ome_host(self):
        errors, _warnings = flow.validate_discovery_config({}, LOGGER)
        assert errors == [
            "discovery_config: ome_host is required when discovery_mechanism is 'ome'."
        ]

    def test_omrs_mechanism_requires_omrs_host(self):
        errors, _warnings = flow.validate_discovery_config(
            {"discovery_mechanism": "omrs", "ome_host": "10.0.0.1"}, LOGGER
        )
        assert errors == [
            "discovery_config: omrs_host is required when discovery_mechanism "
            "is 'omrs'."
        ]

    def test_omrs_mechanism_ignores_ome_host(self):
        config = {
            "discovery_mechanism": "omrs",
            "omrs_host": "192.168.1.101",
            "ome_host": "",
        }
        errors, _warnings = flow.validate_discovery_config(config, LOGGER)
        assert not errors

    def test_idrac_mechanism_needs_no_console_ip(self):
        # idrac discovers iDRACs directly over Redfish; it has no console IP,
        # so a config with only the mechanism set is valid (ER FR-1.2).
        errors, warnings = flow.validate_discovery_config(
            {"discovery_mechanism": "idrac"}, LOGGER
        )
        assert not errors
        assert not warnings

    def test_magellan_is_a_deprecated_alias_of_idrac(self):
        errors, warnings = flow.validate_discovery_config(
            {"discovery_mechanism": "magellan"}, LOGGER
        )
        assert not errors
        assert len(warnings) == 1
        assert "'magellan' is deprecated" in warnings[0]
        assert "use 'idrac' instead" in warnings[0]

    def test_the_alias_is_not_listed_as_an_allowed_value(self):
        errors, _warnings = flow.validate_discovery_config(
            {"discovery_mechanism": "bogus"}, LOGGER
        )
        assert "magellan" not in errors[0]

    def test_magellan_mechanism_ignores_console_ips(self):
        # A stray, empty ome_host/omrs_host must not make magellan require anything.
        config = {
            "discovery_mechanism": "idrac",
            "ome_host": "",
            "omrs_host": "",
        }
        errors, _warnings = flow.validate_discovery_config(config, LOGGER)
        assert not errors

    def test_unsupported_mechanism_is_reported(self):
        errors, _warnings = flow.validate_discovery_config(
            {"discovery_mechanism": "bogus", "ome_host": "10.0.0.1"}, LOGGER
        )
        assert len(errors) == 1
        assert "'bogus' is not supported" in errors[0]
        assert "ome, omrs, idrac" in errors[0]

    @pytest.mark.parametrize(
        "target",
        [("ome", "ome_host", "OME"), ("omrs", "omrs_host", "OMRS")],
    )
    @pytest.mark.parametrize(
        ("address", "description"),
        [
            ("127.0.0.1", "loopback"),
            ("169.254.1.1", "link-local"),
            ("240.0.0.1", "reserved"),
            ("224.0.0.1", "multicast"),
            ("0.0.0.0", "unspecified"),
        ],
    )
    def test_unusable_addresses_are_rejected(self, target, address, description):
        mechanism, ip_key, label = target
        errors, _warnings = flow.validate_discovery_config(
            {"discovery_mechanism": mechanism, ip_key: address}, LOGGER
        )
        assert len(errors) == 1
        assert description in errors[0]
        assert f"Provide the actual {label} appliance address." in errors[0]

    @pytest.mark.parametrize(
        "address",
        ["192.168.1.100", "ome.site.example", "fd00::100", "2600:1f18::1"],
    )
    def test_valid_addresses_accepted_by_flow(self, address):
        errors, _warnings = flow.validate_discovery_config({"ome_host": address}, LOGGER)
        assert not errors

    @pytest.mark.parametrize(
        "address",
        ["192.168.1.101", "omrs.omnia.test", "fd00::101", "2600:1f18::2"],
    )
    def test_omrs_valid_addresses_accepted_by_flow(self, address):
        errors, _warnings = flow.validate_discovery_config(
            {"discovery_mechanism": "omrs", "omrs_host": address}, LOGGER
        )
        assert not errors

    @pytest.mark.parametrize(
        ("address", "keyword"),
        [
            ("fe80::100", "link-local"),
            ("ff02::1", "multicast"),
            ("::1", "loopback"),
        ],
    )
    def test_unusable_ipv6_rejected_by_flow(self, address, keyword):
        errors, _warnings = flow.validate_discovery_config({"ome_host": address}, LOGGER)
        assert len(errors) == 1
        assert keyword in errors[0]

    @pytest.mark.parametrize(
        ("address", "keyword"),
        [
            ("fe80::101", "link-local"),
            ("ff02::2", "multicast"),
            ("::1", "loopback"),
        ],
    )
    def test_omrs_unusable_ipv6_rejected_by_flow(self, address, keyword):
        errors, _warnings = flow.validate_discovery_config(
            {"discovery_mechanism": "omrs", "omrs_host": address}, LOGGER
        )
        assert len(errors) == 1
        assert keyword in errors[0]

    def test_invalid_string_rejected_by_flow(self):
        errors, _warnings = flow.validate_discovery_config(
            {"ome_host": "not an ip!!"}, LOGGER
        )
        assert len(errors) == 1
        assert "not a valid hostname" in errors[0]

    def test_omrs_invalid_string_rejected_by_flow(self):
        errors, _warnings = flow.validate_discovery_config(
            {"discovery_mechanism": "omrs", "omrs_host": "not an ip!!"}, LOGGER
        )
        assert len(errors) == 1
        assert "not a valid hostname" in errors[0]

    def test_deprecated_ome_ip_accepted_with_warning(self):
        errors, warnings = flow.validate_discovery_config(
            {"ome_ip": "10.0.0.1"}, LOGGER
        )
        assert not errors
        assert any("ome_ip" in w and "deprecated" in w.lower() for w in warnings)

    def test_both_names_different_values_fails(self):
        errors, _warnings = flow.validate_discovery_config(
            {"ome_host": "10.0.0.1", "ome_ip": "10.0.0.2"}, LOGGER
        )
        assert errors
        assert any("ome_ip" in e and "ome_host" in e for e in errors)


# ─── Inventory client (ome_server_inventory.py) ──────────────────────────────


def _client(mechanism="ome"):
    return inventory.OMEClient(
        "10.0.0.5", "admin", "secret", discovery_mechanism=mechanism
    )


def _response(status_code, headers=None):
    response = mock.MagicMock()
    response.status_code = status_code
    response.headers = headers or {}
    return response


class TestInventoryClientMechanism:
    """The REST API prefix and labels follow discovery_mechanism."""

    def test_api_prefix_per_mechanism(self):
        assert _client("ome").api_url == "https://10.0.0.5/api"
        assert _client("omrs").api_url == "https://10.0.0.5/api/v1"

    def test_default_mechanism_is_ome(self):
        client = inventory.OMEClient("10.0.0.5", "admin", "secret")
        assert client.discovery_mechanism == "ome"
        assert client.label == "OME"
        assert client.api_url == "https://10.0.0.5/api"

    def test_unsupported_mechanism_raises(self):
        with pytest.raises(ValueError, match="Unsupported discovery_mechanism"):
            _client("bogus")

    def test_magellan_is_not_a_console_mechanism(self):
        # magellan is a valid discovery mechanism but NOT a console mechanism;
        # the OMEClient must reject it because there is no console to connect to.
        with pytest.raises(ValueError, match="Unsupported discovery_mechanism"):
            _client("magellan")

    @pytest.mark.parametrize(
        ("mechanism", "expected_url"),
        [
            ("ome", "https://10.0.0.5/api/SessionService/Sessions"),
            ("omrs", "https://10.0.0.5/api/v1/SessionService/Sessions"),
        ],
    )
    def test_authenticate_uses_mechanism_prefix(self, mechanism, expected_url):
        client = _client(mechanism)
        client.session.post = mock.MagicMock(
            return_value=_response(201, {"X-Auth-Token": "token-1"})
        )
        assert client.authenticate() is True
        assert client.session.post.call_args.args[0] == expected_url
        assert client.auth_token == "token-1"
        assert client.session.headers["X-Auth-Token"] == "token-1"
        assert client.auth_status == 201
        assert client.password is None

    def test_authenticate_records_status_on_rejection(self):
        client = _client("omrs")
        client.session.post = mock.MagicMock(return_value=_response(401))
        assert client.authenticate() is False
        assert client.auth_status == 401
        assert client.auth_token is None

    @pytest.mark.parametrize(
        ("mechanism", "root"),
        [("ome", "/api"), ("omrs", "/api/v1")],
    )
    def test_resource_urls_use_mechanism_prefix(self, mechanism, root):
        client = _client(mechanism)
        base = f"https://10.0.0.5{root}"
        stats = {"total_devices_in_ome": 0}

        with mock.patch.object(
            client, "get_paginated", return_value=([], stats)
        ) as paginated:
            client.get_all_devices()
            client.build_device_group_map()
        assert [call.args[0] for call in paginated.call_args_list] == [
            f"{base}/DeviceService/Devices",
            f"{base}/GroupService/Groups",
        ]

        client.session.get = mock.MagicMock(return_value=_response(404))
        client.get_device_inventory(7, "serverNetworkInterfaces")
        client.get_device_management_info(7)
        assert [call.args[0] for call in client.session.get.call_args_list] == [
            f"{base}/DeviceService/Devices(7)/InventoryDetails"
            "('serverNetworkInterfaces')",
            f"{base}/DeviceService/Devices(7)/DeviceManagement",
        ]

    @pytest.mark.parametrize(
        ("mechanism", "expected_url"),
        [
            ("ome", "https://10.0.0.5/api/SessionService/Sessions('current')"),
            ("omrs", "https://10.0.0.5/api/v1/SessionService/Sessions('current')"),
        ],
    )
    def test_logout_uses_mechanism_prefix(self, mechanism, expected_url):
        client = _client(mechanism)
        client.auth_token = "token-1"
        client.session.delete = mock.MagicMock()
        client.logout()
        client.session.delete.assert_called_once_with(
            expected_url, timeout=client.HTTP_TIMEOUT)


# ─── Cross-component contract ────────────────────────────────────────────────


def _common_vars():
    return yaml.safe_load((SRC_DIR / "vars" / "common_vars.yml").read_text("utf-8"))


class TestMechanismContract:
    """Every component must agree on the supported mechanisms and keys."""

    def test_profiles_match_across_components(self):
        profiles = _common_vars()["discovery_mechanism_profiles"]
        # ome_server_inventory only handles console mechanisms (ome, omrs);
        # magellan is a non-console mechanism, so the console table is a subset
        # of the full registry. The validation flow knows every mechanism.
        console_mechanisms = set(inventory.DISCOVERY_MECHANISMS)
        assert console_mechanisms <= set(profiles)
        assert set(profiles) == set(flow.DISCOVERY_MECHANISMS)
        for name, profile in profiles.items():
            # "no console address" is spelled "" in common_vars (YAML) and None
            # in the flow registry (Python); both are falsy and mean the same.
            assert (profile["host_var"] or None) == flow.DISCOVERY_MECHANISMS[name]["host_key"]
            assert (profile["alias_var"] or None) == flow.DISCOVERY_MECHANISMS[name]["alias_key"]
            assert profile["label"] == flow.DISCOVERY_MECHANISMS[name]["label"]
            if name in console_mechanisms:
                assert profile["label"] == inventory.DISCOVERY_MECHANISMS[name]["label"]

    def test_default_mechanism_is_ome_everywhere(self):
        assert _common_vars()["discovery_mechanism_default"] == "ome"
        assert flow.DEFAULT_DISCOVERY_MECHANISM == "ome"
        assert inventory.DEFAULT_DISCOVERY_MECHANISM == "ome"

    def test_credential_rules_exist_for_every_mechanism(self):
        rules = json.loads(
            (VALIDATION_ROOT / "schema" / "credential_rules.json").read_text("utf-8")
        )
        for profile in _common_vars()["discovery_mechanism_profiles"].values():
            prefix = profile["credential_prefix"]
            assert f"{prefix}_username" in rules
            assert f"{prefix}_password" in rules

    def test_schema_declares_every_mechanism(self):
        schema = json.loads(
            (VALIDATION_ROOT / "schema" / "discovery_config.json").read_text("utf-8")
        )
        properties = schema["properties"]
        # The selector enum lists every selectable mechanism (the full registry),
        # not just the console subset handled by ome_server_inventory.
        assert set(properties["discovery_mechanism"]["enum"]) == (
            set(flow.DISCOVERY_MECHANISMS) | set(flow.DISCOVERY_MECHANISM_ALIASES)
        )
        for profile in _common_vars()["discovery_mechanism_profiles"].values():
            # Non-console mechanisms (idrac) have no console address var.
            if profile["host_var"]:
                assert profile["host_var"] in properties

    def test_input_template_defaults_to_ome(self):
        data = yaml.safe_load(
            (SRC_DIR / "input" / "discovery_config.yml").read_text("utf-8")
        )
        assert data["discovery_mechanism"] == "ome"
        for profile in _common_vars()["discovery_mechanism_profiles"].values():
            # Non-console mechanisms (idrac) have no console address var.
            if profile["host_var"]:
                assert profile["host_var"] in data

    def test_credential_template_has_every_mechanism(self):
        template = (
            SRC_DIR
            / "roles"
            / "discovery_credentials"
            / "templates"
            / "omnia_credential.j2"
        )
        data = yaml.safe_load(template.read_text("utf-8"))
        for profile in _common_vars()["discovery_mechanism_profiles"].values():
            prefix = profile["credential_prefix"]
            assert data[f"{prefix}_username"] == ""
            assert data[f"{prefix}_password"] == ""


# ─── Selected console address guard (connectivity check) ─────────────────────

COMMON_ROLE = SRC_DIR / "roles" / "discovery_common"
CONNECTIVITY_TASKS = COMMON_ROLE / "tasks" / "check_ome_connectivity.yml"


class TestSelectedAddressGuard:
    """The connectivity check shared by every entry point validates the address."""

    @pytest.fixture(name="patterns")
    def fixture_patterns(self):
        data = yaml.safe_load((COMMON_ROLE / "vars" / "main.yml").read_text(encoding="utf-8"))
        return (
            data["discovery_console_ipv4_pattern"],
            data["discovery_console_loopback_pattern"],
        )

    @pytest.mark.parametrize("address", ["10.0.0.1", "192.168.1.101", "172.16.0.1"])
    def test_usable_address_passes(self, patterns, address):
        import re
        ipv4, loopback = patterns
        assert re.search(ipv4, address) and not re.search(loopback, address)

    @pytest.mark.parametrize(
        "address",
        ["127.0.0.1", "127.1.2.3", "not-an-ip", "999.1.1.1", "192.168.1", "::1", ""],
    )
    def test_unusable_address_is_rejected(self, patterns, address):
        import re
        ipv4, loopback = patterns
        assert not re.search(ipv4, address) or re.search(loopback, address)

    def test_address_check_runs_before_the_probe(self):
        tasks = yaml.safe_load(CONNECTIVITY_TASKS.read_text(encoding="utf-8"))
        names = [task["name"] for task in tasks]
        guard = names.index("Validate the selected discovery console address is a usable hostname, IPv4 or IPv6 address")
        assert guard < names.index("Probe discovery console HTTPS port")

    @pytest.mark.parametrize(
        "caller",
        ["roles/ome_discovery/tasks/main.yml", "roles/precheck_environment/tasks/main.yml"],
    )
    def test_every_entry_point_reaches_the_guard(self, caller):
        text = (SRC_DIR / caller).read_text(encoding="utf-8")
        assert "check_ome_connectivity.yml" in text
