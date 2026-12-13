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
"""PXE mapping validator: names, aliases, strict dual-stack and BMC IPv6.

Covers ER-ORCH-013 FR-1.2, FR-1.5 and FR-10.1 for the Orchestrator mapping
validator (TC-UT-015 mapping-reader part): columns located by name, old
names accepted with a warning, mixed old/new names rejected, every row
declared in dual-stack, and the BMC_IPV6 rules.
"""

from __future__ import annotations

import csv
import os
import sys
from pathlib import Path

import pytest
import yaml

PLUGINS_ROOT = Path(__file__).resolve().parents[3] / "src" / "orchestrator" / "plugins"
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

# pylint: disable=wrong-import-position
from module_utils.orchestrator_validation.validators import (  # noqa: E402
    pxe_mapping_validator as validator,
)

pytestmark = pytest.mark.unit

CANONICAL = list(validator.CANONICAL_HEADERS)
OLD = [{"ADMIN_IPV4": "ADMIN_IP", "BMC_IPV4": "BMC_IP"}.get(h, h) for h in CANONICAL]
OLD_TO_NEW = {"ADMIN_IP": "ADMIN_IPV4", "BMC_IP": "BMC_IPV4"}


def node(number, admin_ipv6="", bmc_ipv4=None, bmc_ipv6="", host=None):
    """Return a canonical mapping row as a dict."""
    return {
        "FUNCTIONAL_GROUP_NAME": "slurm_node_rhel_10_2_x86_64",
        "GROUP_NAME": "grp1",
        "SERVICE_TAG": f"TAG{number:03d}",
        "PARENT_SERVICE_TAG": "",
        "HOSTNAME": host or f"slurm-node{number}",
        "ADMIN_MAC": f"aa:bb:cc:dd:ee:{number:02x}",
        "ADMIN_IPV4": f"10.40.7.{100 + number}",
        "BMC_MAC": f"aa:bb:cc:dd:ff:{number:02x}",
        "BMC_IPV4": f"172.17.1.{100 + number}" if bmc_ipv4 is None else bmc_ipv4,
        "IB_NIC_NAME": "",
        "IB_IPV4": "",
        "IB_IPV6": "",
        "ADMIN_IPV6": admin_ipv6,
        "BMC_IPV6": bmc_ipv6,
    }


def admin_network(dual_stack=False, router=""):
    """Return an admin_network with the new field names."""
    admin = {
        "oim_nic_name": "eno8303",
        "ipv4_subnet": "10.40.7.0",
        "ipv4_netmask_bits": "24",
        "primary_oim_admin_ipv4": "10.40.7.253",
        "primary_oim_bmc_ipv4": "",
        "ipv4_router": "10.40.7.253",
        "ipv4_dynamic_range": "10.40.7.201-10.40.7.250",
    }
    if dual_stack:
        admin.update(
            admin_addr_mode="dual-stack",
            ipv6_subnet="fd00:40:7::",
            ipv6_netmask_bits="64",
            primary_oim_admin_ipv6="fd00:40:7::253",
            ipv6_router=router,
        )
    return admin


def project(tmp_path, rows, header=None, admin=None):
    """Write a project directory and return its path."""
    header = header or CANONICAL
    directory = tmp_path / "project"
    directory.mkdir()
    path = directory / "pxe_mapping_file.csv"
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for row in rows:
            writer.writerow([
                row.get(column, row.get(OLD_TO_NEW.get(column, column), ""))
                for column in header
            ])
    os.chmod(path, 0o640)
    spec = {"Networks": [{"admin_network": admin or admin_network()}]}
    (directory / "network_spec.yml").write_text(yaml.safe_dump(spec), encoding="utf-8")
    return str(directory)


def run(project_dir):
    """Run the validator and return (errors, warnings)."""
    warnings: list[str] = []
    errors = validator.validate({"pxe_mapping_file_path": ""}, project_dir, warnings=warnings)
    return errors, warnings


class TestHeaderByName:
    """FR-1.2 / FR-10.1: columns by name, old names with a warning."""

    def test_canonical_header_passes_without_warning(self, tmp_path):
        """A canonical header with one valid row produces no errors or warnings."""
        assert run(project(tmp_path, [node(1)])) == ([], [])

    def test_old_header_passes_with_deprecation_warning(self, tmp_path):
        """An old header passes and reports one warning naming both old columns."""
        errors, warnings = run(project(tmp_path, [node(1)], header=OLD))
        assert errors == []
        assert len(warnings) == 1
        assert "ADMIN_IP (use ADMIN_IPV4)" in warnings[0]
        assert "BMC_IP (use BMC_IPV4)" in warnings[0]

    def test_column_order_is_not_significant(self, tmp_path):
        """Columns are located by name, so reordering the header is accepted."""
        assert run(project(tmp_path, [node(1)], header=list(reversed(CANONICAL)))) == ([], [])

    def test_header_without_ipv6_columns_passes(self, tmp_path):
        """A header that omits the optional IPv6 columns is accepted."""
        assert run(project(tmp_path, [node(1)], header=CANONICAL[:12]))[0] == []

    def test_trailing_xname_accepted(self, tmp_path):
        """An extra trailing XNAME column is accepted."""
        row = {**node(1), "XNAME": "x1000c0s0b0n0"}
        assert run(project(tmp_path, [row], header=CANONICAL + ["XNAME"]))[0] == []

    def test_mixed_old_and_new_name_fails_naming_both(self, tmp_path):
        """A header with ADMIN_IP and ADMIN_IPV4 fails, naming both columns."""
        header = CANONICAL + ["ADMIN_IP"]
        errors, _ = run(project(tmp_path, [node(1)], header=header))
        assert len(errors) == 1
        assert "ADMIN_IP and ADMIN_IPV4" in errors[0]

    def test_unknown_column_fails(self, tmp_path):
        """An unrecognized column is reported as a header error."""
        errors, _ = run(project(tmp_path, [node(1)], header=CANONICAL + ["EXTRA"]))
        assert errors and "header" in errors[0].lower()

    def test_missing_required_column_fails(self, tmp_path):
        """Omitting a required column fails validation."""
        header = [h for h in CANONICAL if h != "ADMIN_IPV4"]
        errors, _ = run(project(tmp_path, [node(1)], header=header))
        assert errors

    def test_duplicate_bmc_ipv4_fails(self, tmp_path):
        """Two rows with the same BMC_IPV4 address fail, naming the address."""
        rows = [node(1, bmc_ipv4="172.17.1.5"), node(2, bmc_ipv4="172.17.1.5")]
        errors, _ = run(project(tmp_path, rows))
        assert any("BMC_IPV4" in e and "172.17.1.5" in e for e in errors)


class TestStrictDualStack:
    """FR-1.2: in dual-stack every row has ADMIN_IPV6."""

    def test_all_rows_declared_pass(self, tmp_path):
        """Every row with an ADMIN_IPV6 address passes in dual-stack mode."""
        rows = [node(1, "fd00:40:7::101"), node(2, "fd00:40:7::102")]
        assert run(project(tmp_path, rows, admin=admin_network(True)))[0] == []

    def test_missing_rows_listed_in_one_error(self, tmp_path):
        """Rows without ADMIN_IPV6 are reported together in a single error."""
        rows = [node(1, "fd00:40:7::101"), node(2), node(3)]
        errors, _ = run(project(tmp_path, rows, admin=admin_network(True)))
        assert len(errors) == 1
        assert "slurm-node2" in errors[0] and "slurm-node3" in errors[0]

    def test_ipv4_only_rejects_admin_ipv6(self, tmp_path):
        """An ADMIN_IPV6 value is rejected when the admin mode is IPv4-only."""
        errors, _ = run(project(tmp_path, [node(1, "fd00:40:7::101")]))
        assert any("requires 'dual-stack'" in e for e in errors)

    def test_admin_ipv6_equal_to_router_fails(self, tmp_path):
        """An ADMIN_IPV6 address that equals the IPv6 router fails."""
        admin = admin_network(True, router="fd00:40:7::1")
        errors, _ = run(project(tmp_path, [node(1, "fd00:40:7::1")], admin=admin))
        assert any("equals admin_network.ipv6_router" in e for e in errors)

    def test_old_network_spec_names_still_read(self, tmp_path):
        """Old subnet and netmask names in network_spec.yml are still read."""
        admin = admin_network(True)
        for old, new in (("subnet", "ipv4_subnet"), ("netmask_bits", "ipv4_netmask_bits")):
            admin[old] = admin.pop(new)
        assert run(project(tmp_path, [node(1, "fd00:40:7::101")], admin=admin))[0] == []


class TestBmcIpv6:
    """FR-1.5: BMC_IPV6 validated, recorded only, notices for IPv6-only BMCs."""

    def test_valid_bmc_ipv6_passes(self, tmp_path):
        """A valid global BMC_IPV6 address passes with no errors or warnings."""
        rows = [node(1, "fd00:40:7::101", bmc_ipv6="fd00:10:43:1::12")]
        assert run(project(tmp_path, rows, admin=admin_network(True))) == ([], [])

    def test_link_local_bmc_ipv6_fails(self, tmp_path):
        """A link-local BMC_IPV6 address is rejected."""
        errors, _ = run(project(tmp_path, [node(1, bmc_ipv6="fe80::12")]))
        assert any("BMC_IPV6 'fe80::12'" in e for e in errors)

    def test_duplicate_bmc_ipv6_in_canonical_form_fails(self, tmp_path):
        """The same BMC_IPV6 written in two notations is a duplicate."""
        rows = [
            node(1, bmc_ipv6="fd00:10:43:1::12"),
            node(2, bmc_ipv6="fd00:10:43:1:0:0:0:12"),
        ]
        errors, _ = run(project(tmp_path, rows))
        assert any("BMC_IPV6" in e for e in errors)

    def test_bmc_ipv6_equal_to_admin_ipv6_of_another_row_fails(self, tmp_path):
        """A BMC_IPV6 address that equals another row's ADMIN_IPV6 fails."""
        rows = [
            node(1, "fd00:40:7::101"),
            node(2, "fd00:40:7::102", bmc_ipv6="fd00:40:7::101"),
        ]
        errors, _ = run(project(tmp_path, rows, admin=admin_network(True)))
        assert any("BMC_IPV6 'fd00:40:7::101'" in e and "ADMIN_IPV6" in e for e in errors)

    def test_bmc_ipv6_equal_to_oim_ipv6_fails(self, tmp_path):
        """A BMC_IPV6 address that equals the OIM's IPv6 address fails."""
        rows = [node(1, "fd00:40:7::101", bmc_ipv6="fd00:40:7::253")]
        errors, _ = run(project(tmp_path, rows, admin=admin_network(True)))
        assert any("primary_oim_admin_ipv6" in e for e in errors)

    def test_bmc_ipv6_without_bmc_ipv4_passes_with_notice(self, tmp_path):
        """A row with only BMC_IPV6 passes and warns that it is left out of the BMC group file."""
        rows = [node(1, bmc_ipv4="", bmc_ipv6="fd00:10:43:1::12")]
        errors, warnings = run(project(tmp_path, rows))
        assert errors == []
        assert len(warnings) == 1
        assert "left out of bmc_group_data.csv" in warnings[0]

    def test_bmc_ipv6_allowed_in_ipv4_only_admin_network(self, tmp_path):
        """BMC_IPV6 is allowed even when the admin network is IPv4-only."""
        assert run(project(tmp_path, [node(1, bmc_ipv6="fd00:10:43:1::12")]))[0] == []


class TestMappingDictRows:
    """Shared reader used by the omnia, storage and k8s validators."""

    def test_old_header_rows_use_new_keys_and_are_padded(self, tmp_path):
        """An old-header file is read with new keys, and short rows are padded."""
        directory = project(tmp_path, [node(1)], header=OLD[:9])
        rows = validator.mapping_dict_rows(os.path.join(directory, "pxe_mapping_file.csv"))
        assert rows[0]["ADMIN_IPV4"] == "10.40.7.101"
        assert rows[0]["BMC_IPV4"] == "172.17.1.101"
        assert rows[0]["ADMIN_IPV6"] == "" and "ADMIN_IP" not in rows[0]

    def test_mixed_header_returns_none(self, tmp_path):
        """A header that mixes old and new names makes the reader return None."""
        directory = project(tmp_path, [node(1)], header=CANONICAL + ["ADMIN_IP"])
        path = os.path.join(directory, "pxe_mapping_file.csv")
        assert validator.mapping_dict_rows(path) is None
