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
"""network_spec field aliases and admin IPv6 inputs (ER-ORCH-013 FR-1.1, FR-1.4, FR-10.1).

Covers TC-UT-017 (field aliases) and the network_spec part of the FR-1.1 and
FR-1.4 rules: ``ipv6_router``, ``dns`` addresses only, ``ntp_servers``
address forms, and the JSON schema accepting old and new names.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest
from jsonschema import Draft7Validator

ORCHESTRATOR_ROOT = Path(__file__).resolve().parents[3] / "src" / "orchestrator"
PLUGINS_ROOT = ORCHESTRATOR_ROOT / "plugins"
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

# pylint: disable=wrong-import-position
from module_utils.orchestrator_validation import network_spec_fields as fields  # noqa: E402
from module_utils.orchestrator_validation.validators import (  # noqa: E402
    network_spec_validator as validator,
)

pytestmark = pytest.mark.unit

SCHEMA = json.loads(
    (PLUGINS_ROOT / "module_utils/orchestrator_validation/schema/network_spec.json").read_text()
)

NEW_ADMIN = {
    "oim_nic_name": "eno8303",
    "ipv4_subnet": "10.40.7.0",
    "ipv4_netmask_bits": "24",
    "primary_oim_admin_ipv4": "10.40.7.253",
    "primary_oim_bmc_ipv4": "",
    "ipv4_router": "10.40.7.253",
    "ipv4_dynamic_range": "10.40.7.201-10.40.7.250",
    "dns": [],
    "ntp_servers": [],
    "additional_subnets": [],
}

OLD_ADMIN = {
    "oim_nic_name": "eno8303",
    "subnet": "10.40.7.0",
    "netmask_bits": "24",
    "primary_oim_admin_ip": "10.40.7.253",
    "primary_oim_bmc_ip": "",
    "router": "10.40.7.253",
    "dynamic_range": "10.40.7.201-10.40.7.250",
    "dns": [],
    "ntp_servers": [],
    "additional_subnets": [],
}

DUAL_STACK = {
    "admin_addr_mode": "dual-stack",
    "ipv6_subnet": "fd00:40:7::",
    "ipv6_netmask_bits": "64",
    "primary_oim_admin_ipv6": "fd00:40:7::253",
}


def spec(admin):
    """Wrap an admin_network mapping in a network_spec document."""
    return {"Networks": [{"admin_network": admin}]}


def run(admin):
    """Run the L2 validator and return (errors, warnings)."""
    warnings: list[str] = []
    errors = validator.validate(spec(admin), warnings=warnings)
    return errors, warnings


class TestFieldAliases:
    """TC-UT-017: new names silent, old names warn, conflicts fail."""

    def test_new_names_pass_without_warnings(self):
        """Only the new field names produce no errors and no warnings."""
        assert run(NEW_ADMIN) == ([], [])

    def test_old_names_pass_with_one_warning_per_field(self):
        """Each old admin field name yields exactly one deprecation warning."""
        errors, warnings = run(OLD_ADMIN)
        assert errors == []
        assert len(warnings) == len(fields.ADMIN_FIELD_ALIASES)
        for old, new in fields.ADMIN_FIELD_ALIASES.items():
            assert any(f".{old} is deprecated" in w and f".{new}" in w for w in warnings)

    def test_both_names_equal_pass_with_warning(self):
        """An old and a new name with the same value pass with one warning."""
        errors, warnings = run({**NEW_ADMIN, "netmask_bits": "24"})
        assert errors == []
        assert len(warnings) == 1 and "netmask_bits is deprecated" in warnings[0]

    def test_both_names_different_fail_naming_both(self):
        """An old and a new name with different values fail, naming both."""
        errors, warnings = run({**NEW_ADMIN, "netmask_bits": "23"})
        assert any(
            "netmask_bits ('23')" in e and "ipv4_netmask_bits ('24')" in e for e in errors
        )
        assert not warnings

    def test_additional_subnet_entry_keys_renamed(self):
        """Additional subnet entries accept the new IPv4 keys without warnings."""
        entry = {
            "ipv4_subnet": "10.40.1.0",
            "ipv4_netmask_bits": "24",
            "ipv4_router": "10.40.1.1",
            "ipv4_dynamic_range": "10.40.1.100-10.40.1.200",
        }
        assert run({**NEW_ADMIN, "additional_subnets": [entry]}) == ([], [])

    def test_additional_subnet_old_keys_warn_with_entry_label(self):
        """Old keys in an additional subnet entry warn with the entry's label."""
        entry = {"subnet": "10.40.1.0", "netmask_bits": "24", "router": "10.40.1.1",
                 "dynamic_range": "10.40.1.100-10.40.1.200"}
        errors, warnings = run({**NEW_ADMIN, "additional_subnets": [entry]})
        assert errors == []
        assert len(warnings) == 4
        assert all("admin_network.additional_subnets[0]." in w for w in warnings)

    def test_additional_subnet_conflict_fails(self):
        """An additional subnet entry with conflicting old and new subnet keys fails."""
        entry = {"ipv4_subnet": "10.40.1.0", "subnet": "10.40.2.0", "ipv4_netmask_bits": "24",
                 "ipv4_router": "10.40.1.1", "ipv4_dynamic_range": "10.40.1.100-10.40.1.200"}
        errors, _ = run({**NEW_ADMIN, "additional_subnets": [entry]})
        assert any("additional_subnets[0].subnet" in e for e in errors)

    def test_old_names_still_validated(self):
        """Old names are still validated against the admin subnet, not skipped."""
        errors, _ = run({**OLD_ADMIN, "router": "10.40.8.1"})
        assert any("ipv4_router '10.40.8.1' is outside" in e for e in errors)


class TestResolveAliasesHelper:
    """Normalization used by the playbooks (keep_deprecated for the transition)."""

    def test_keep_deprecated_fills_both_names(self):
        """keep_deprecated=True keeps the old names alongside the new ones."""
        data, _, _ = fields.resolve_admin_network(NEW_ADMIN, keep_deprecated=True)
        assert data["subnet"] == data["ipv4_subnet"] == "10.40.7.0"
        assert data["primary_oim_admin_ip"] == "10.40.7.253"

    def test_without_keep_deprecated_old_names_removed(self):
        """By default old names are removed and reported as deprecated."""
        data, deprecated, _ = fields.resolve_admin_network(OLD_ADMIN)
        assert "subnet" not in data and data["ipv4_subnet"] == "10.40.7.0"
        assert ("admin_network", "subnet", "ipv4_subnet") in deprecated

    def test_normalize_networks_list_and_merged_dict(self):
        """Both the list and the merged-dict network layouts are normalized."""
        as_list = fields.normalize_networks([{"admin_network": OLD_ADMIN}, {"ib_network": {}}])
        assert as_list[0]["admin_network"]["ipv4_router"] == "10.40.7.253"
        assert as_list[1] == {"ib_network": {}}
        merged = fields.normalize_networks({"admin_network": OLD_ADMIN, "ib_network": {}})
        assert merged["admin_network"]["ipv4_dynamic_range"] == "10.40.7.201-10.40.7.250"

    def test_normalize_networks_raises_on_conflict(self):
        """Conflicting old and new values raise ValueError naming the new field."""
        with pytest.raises(ValueError, match="ipv4_router"):
            fields.normalize_networks({"admin_network": {**NEW_ADMIN, "router": "10.40.7.1"}})

    def test_input_not_modified(self):
        """Resolving aliases does not mutate the caller's mapping."""
        original = copy.deepcopy(OLD_ADMIN)
        fields.resolve_admin_network(OLD_ADMIN, keep_deprecated=True)
        assert OLD_ADMIN == original


class TestIpv6Router:
    """FR-1.1: optional ipv6_router rules."""

    @pytest.mark.parametrize("router", ["", "fe80::1", "fd00:40:7::1"])
    def test_accepted(self, router):
        """Empty, link-local, and in-prefix routers are accepted."""
        errors, _ = run({**NEW_ADMIN, **DUAL_STACK, "ipv6_router": router})
        assert errors == []

    def test_global_router_outside_prefix_fails(self):
        """A global router outside the admin IPv6 prefix fails."""
        errors, _ = run({**NEW_ADMIN, **DUAL_STACK, "ipv6_router": "fd01::1"})
        assert any("ipv6_router 'fd01::1'" in e and "fd00:40:7::/64" in e for e in errors)

    def test_router_equal_to_oim_fails(self):
        """The router may not be the same address as the OIM."""
        errors, _ = run({**NEW_ADMIN, **DUAL_STACK, "ipv6_router": "fd00:40:7::253"})
        assert any("equals primary_oim_admin_ipv6" in e for e in errors)

    def test_router_in_ipv4_only_fails(self):
        """An IPv6 router is rejected when the admin mode is IPv4-only."""
        errors, _ = run({**NEW_ADMIN, "ipv6_router": "fe80::1"})
        assert any("'ipv6_router' is set but admin_addr_mode is 'ipv4-only'" in e for e in errors)

    def test_invalid_router_fails(self):
        """A value that is not an IP address is rejected as a router."""
        errors, _ = run({**NEW_ADMIN, **DUAL_STACK, "ipv6_router": "not-an-address"})
        assert any("ipv6_router 'not-an-address'" in e for e in errors)


class TestAdminIpv6Class:  # pylint: disable=too-few-public-methods
    """FR-1.1: admin IPv6 values are global unicast or unique-local."""

    def test_link_local_oim_ipv6_fails(self):
        """A link-local OIM address and subnet each fail the global-unicast rule."""
        admin = {**NEW_ADMIN, **DUAL_STACK, "ipv6_subnet": "fe80::",
                 "primary_oim_admin_ipv6": "fe80::253"}
        errors, _ = run(admin)
        assert sum("must be a global unicast" in e for e in errors) == 2


class TestServiceLists:
    """FR-1.4: dns takes addresses only; ntp_servers takes address or hostname."""

    @pytest.mark.parametrize("value", ["10.40.7.1", "fd00:40:7::53", "2001:db8::53"])
    def test_dns_addresses_accepted(self, value):
        """IPv4 and IPv6 DNS addresses are accepted."""
        assert run({**NEW_ADMIN, "dns": [value]})[0] == []

    @pytest.mark.parametrize("value", ["dns.site.example", "fe80::53", "ff02::1"])
    def test_dns_hostname_link_local_or_multicast_rejected(self, value):
        """DNS hostnames, link-local, and multicast entries are rejected."""
        errors, _ = run({**NEW_ADMIN, "dns": [value]})
        assert any(f"admin_network.dns[0] '{value}'" in e for e in errors)

    @pytest.mark.parametrize("value", ["172.16.10.80", "fd00:40:7::123", "ntp.site.example"])
    def test_ntp_forms_accepted(self, value):
        """NTP servers may be IPv4, IPv6, or a hostname."""
        assert run({**NEW_ADMIN, "ntp_servers": [{"address": value, "type": "server"}]})[0] == []

    @pytest.mark.parametrize("value", ["fe80::123", "-bad-.example"])
    def test_ntp_invalid_forms_rejected(self, value):
        """Link-local NTP addresses and malformed hostnames are rejected."""
        errors, _ = run({**NEW_ADMIN, "ntp_servers": [{"address": value, "type": "server"}]})
        assert any("ntp_servers[0].address" in e for e in errors)


class TestSchema:
    """The JSON schema accepts old and new names and the new IPv6 inputs."""

    validator = Draft7Validator(SCHEMA)

    def errors(self, admin):
        """Return the JSON-schema error messages for an admin_network mapping."""
        return [e.message for e in self.validator.iter_errors(spec(admin))]

    def test_new_names_valid(self):
        """The new field names satisfy the schema."""
        assert self.errors(NEW_ADMIN) == []

    def test_old_names_valid(self):
        """The deprecated field names still satisfy the schema."""
        assert self.errors(OLD_ADMIN) == []

    def test_missing_both_names_invalid(self):
        """Omitting both the old and the new subnet name fails the schema."""
        admin = dict(NEW_ADMIN)
        admin.pop("ipv4_subnet")
        assert self.errors(admin)

    def test_dual_stack_with_router_and_ipv6_services_valid(self):
        """A dual-stack admin network with IPv6 router, DNS, and NTP is valid."""
        admin = {**NEW_ADMIN, **DUAL_STACK, "ipv6_router": "fe80::1",
                 "dns": ["fd00:40:7::53"],
                 "ntp_servers": [{"address": "fd00:40:7::123", "type": "server"},
                                 {"address": "ntp.site.example", "type": "pool"}]}
        assert self.errors(admin) == []

    def test_ipv6_node_policy_removed(self):
        """The removed ipv6_node_policy key is rejected by the schema."""
        assert self.errors({**NEW_ADMIN, **DUAL_STACK, "ipv6_node_policy": "allow-partial"})

    def test_dual_stack_additional_subnet_entry_valid(self):
        """An additional subnet with IPv4 and IPv6 keys is valid."""
        entry = {"ipv4_subnet": "10.40.1.0", "ipv4_netmask_bits": "24",
                 "ipv4_router": "10.40.1.1", "ipv4_dynamic_range": "10.40.1.100-10.40.1.200",
                 "ipv6_subnet": "fd00:40:1::", "ipv6_netmask_bits": "64",
                 "ipv6_router": "fe80::1"}
        assert self.errors({**NEW_ADMIN, **DUAL_STACK, "additional_subnets": [entry]}) == []
