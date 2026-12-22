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

"""Unit tests for the discovery_mechanism (ome | omrs | magellan) parameter.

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
import tempfile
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
_validate_flow_raw = flow.validate_discovery_config
inventory = _load_module(
    "ome_server_inventory_under_test",
    SRC_DIR / "plugins" / "modules" / "ome_server_inventory.py",
)


_CA_DIR = tempfile.mkdtemp(prefix="disc_ut_ca_")
CA_CERT = str(Path(_CA_DIR) / "lab-ca.crt")
Path(CA_CERT).write_text("-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n", encoding="utf-8")


def _validate_with_ca(config_data, logger=None):
    """Run the live flow with a valid ome_ca_cert_path unless the test sets it."""
    if "ome_ca_cert_path" not in config_data:
        config_data = {**config_data, "ome_ca_cert_path": CA_CERT}
    return _validate_flow_raw(config_data, logger)


# ─── Live L2 validation flow (discovery_validation_flow.py) ──────────────────


class TestLiveValidationFlow:
    """The flow module is the validator the Ansible module actually calls."""

    def test_default_mechanism_requires_ome_ip(self):
        errors = _validate_with_ca({}, LOGGER)
        assert errors == [
            "discovery_config: ome_ip is required when discovery_mechanism is 'ome'."
        ]

    def test_omrs_mechanism_requires_omrs_ip(self):
        errors = _validate_with_ca(
            {"discovery_mechanism": "omrs", "ome_ip": "10.0.0.1"}, LOGGER
        )
        assert errors == [
            "discovery_config: omrs_ip is required when discovery_mechanism "
            "is 'omrs'."
        ]

    def test_omrs_mechanism_ignores_ome_ip(self):
        config = {
            "discovery_mechanism": "omrs",
            "omrs_ip": "192.168.1.101",
            "ome_ip": "",
        }
        assert not _validate_with_ca(config, LOGGER)

    def test_magellan_mechanism_needs_no_console_ip(self):
        # magellan discovers iDRACs directly over Redfish; it has no console IP,
        # so a config with only the mechanism set is valid (ER FR-1.2).
        assert not _validate_with_ca(
            {"discovery_mechanism": "magellan"}, LOGGER
        )

    def test_magellan_mechanism_ignores_console_ips(self):
        # A stray, empty ome_ip/omrs_ip must not make magellan require anything.
        config = {
            "discovery_mechanism": "magellan",
            "ome_ip": "",
            "omrs_ip": "",
        }
        assert not _validate_with_ca(config, LOGGER)

    def test_unsupported_mechanism_is_reported(self):
        errors = _validate_with_ca(
            {"discovery_mechanism": "bogus", "ome_ip": "10.0.0.1"}, LOGGER
        )
        assert len(errors) == 1
        assert "'bogus' is not supported" in errors[0]
        assert "ome, omrs, magellan" in errors[0]

    @pytest.mark.parametrize(
        "target",
        [("ome", "ome_ip", "OME"), ("omrs", "omrs_ip", "OMRS")],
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
        errors = _validate_with_ca(
            {"discovery_mechanism": mechanism, ip_key: address}, LOGGER
        )
        assert len(errors) == 1
        assert description in errors[0]
        assert f"Provide the actual {label} appliance IP." in errors[0]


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
            expected_url, timeout=client.HTTP_TIMEOUT, allow_redirects=False)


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
            # "no console IP" is spelled "" in common_vars (YAML) and None in the
            # flow registry (Python); both are falsy and mean the same thing.
            assert (profile["ip_var"] or None) == flow.DISCOVERY_MECHANISMS[name]["ip_key"]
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
        assert set(properties["discovery_mechanism"]["enum"]) == set(
            flow.DISCOVERY_MECHANISMS
        )
        for profile in _common_vars()["discovery_mechanism_profiles"].values():
            # Non-console mechanisms (magellan) have no console IP var.
            if profile["ip_var"]:
                assert profile["ip_var"] in properties

    def test_input_template_defaults_to_ome(self):
        data = yaml.safe_load(
            (SRC_DIR / "input" / "discovery_config.yml").read_text("utf-8")
        )
        assert data["discovery_mechanism"] == "ome"
        for profile in _common_vars()["discovery_mechanism_profiles"].values():
            # Non-console mechanisms (magellan) have no console IP var to template.
            if profile["ip_var"]:
                assert profile["ip_var"] in data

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
        guard = names.index("Validate the selected discovery console address is a usable IPv4 address")
        assert guard < names.index("Probe discovery console HTTPS port")

    @pytest.mark.parametrize(
        "caller",
        ["roles/ome_discovery/tasks/main.yml", "roles/precheck_environment/tasks/main.yml"],
    )
    def test_every_entry_point_reaches_the_guard(self, caller):
        text = (SRC_DIR / caller).read_text(encoding="utf-8")
        assert "check_ome_connectivity.yml" in text


class TestCaCertPathFlow:
    def test_ome_requires_the_ca(self):
        errors = _validate_flow_raw({"ome_ip": "10.0.0.1"}, LOGGER)
        assert any("ome_ca_cert_path is required" in e for e in errors)

    def test_omrs_does_not_need_the_ca(self):
        errors = _validate_flow_raw(
            {"discovery_mechanism": "omrs", "omrs_ip": "10.0.0.2", "ome_ca_cert_path": ""}, LOGGER)
        assert not any("ome_ca_cert_path" in e for e in errors)

    def test_missing_or_relative_or_non_pem_ca_is_rejected(self, tmp_path):
        bogus = tmp_path / "x.crt"
        bogus.write_text("nope", encoding="utf-8")
        for value, text in (("rel.crt", "absolute path"), ("/no/such.crt", "does not exist"),
                            (str(bogus), "not a PEM certificate")):
            errors = _validate_flow_raw({"ome_ip": "10.0.0.1", "ome_ca_cert_path": value}, LOGGER)
            assert any(text in e for e in errors), value

    def test_magellan_does_not_need_the_ca(self):
        assert not _validate_flow_raw({"discovery_mechanism": "magellan"}, LOGGER)
