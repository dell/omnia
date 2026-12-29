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
"""Dual-stack additional subnets: inputs and validation (ER-ORCH-013 FR-11.1).

Covers TC-UT-018: the ``additional_subnets`` IPv6 fields in both schemas, the
network_spec rules (mode, class, overlap, router) and the per-subnet
``ADMIN_IPV6`` rules of the mapping validator.
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft7Validator

SRC_ROOT = Path(__file__).resolve().parents[3] / "src"
PLUGINS_ROOT = SRC_ROOT / "orchestrator" / "plugins"
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

# pylint: disable=wrong-import-position
from module_utils.orchestrator_validation.validators import (  # noqa: E402
    network_spec_validator as spec_validator,
    pxe_mapping_validator as pxe_validator,
)

pytestmark = pytest.mark.unit

ORCHESTRATOR_SCHEMA = SRC_ROOT / "orchestrator/plugins/module_utils/orchestrator_validation/schema"
DISCOVERY_SCHEMA = SRC_ROOT / "discovery/plugins/module_utils/discovery_validation/schema"

ADMIN = {
    "oim_nic_name": "eno8303",
    "ipv4_subnet": "10.40.7.0",
    "ipv4_netmask_bits": "24",
    "primary_oim_admin_ipv4": "10.40.7.253",
    "primary_oim_bmc_ipv4": "",
    "ipv4_router": "10.40.7.253",
    "ipv4_dynamic_range": "10.40.7.201-10.40.7.250",
    "dns": [],
    "ntp_servers": [],
}
DUAL = {
    "admin_addr_mode": "dual-stack",
    "ipv6_subnet": "fd00:41:13::",
    "ipv6_netmask_bits": "64",
    "primary_oim_admin_ipv6": "fd00:41:13::253",
}
SUBNET_2 = {
    "ipv4_subnet": "172.16.2.0",
    "ipv4_netmask_bits": "24",
    "ipv4_router": "172.16.2.1",
    "ipv4_dynamic_range": "172.16.2.100-172.16.2.200",
}
SUBNET_3 = {
    "ipv4_subnet": "172.16.3.0",
    "ipv4_netmask_bits": "24",
    "ipv4_router": "172.16.3.1",
    "ipv4_dynamic_range": "172.16.3.100-172.16.3.200",
}
IPV6_2 = {"ipv6_subnet": "fd00:41:14::", "ipv6_netmask_bits": "64"}


def admin(*subnets, dual=True):
    """Return an admin_network with the given additional subnet entries."""
    return {**ADMIN, **(DUAL if dual else {}), "additional_subnets": list(subnets)}


def spec_errors(admin_network):
    """Run the network_spec validator and return its errors."""
    return spec_validator.validate({"Networks": [{"admin_network": admin_network}]})


class TestSchemas:
    """The IPv6 fields are accepted by the Orchestrator and Discovery schemas."""

    @pytest.mark.parametrize("schema_dir", [ORCHESTRATOR_SCHEMA, DISCOVERY_SCHEMA])
    def test_schema_documents_fields(self, schema_dir):
        """Each schema declares the three optional fields on the entry."""
        text = (schema_dir / "network_spec.json").read_text()
        for name in ("ipv6_subnet", "ipv6_netmask_bits", "ipv6_router"):
            assert text.count(f'"{name}"') >= 1

    def entry_schema(self, schema_dir):
        """Return a validator for one Discovery additional_subnets entry."""
        data = json.loads((schema_dir / "network_spec.json").read_text())
        found = []

        def walk(tree_node):
            if isinstance(tree_node, dict):
                if "additional_subnets" in tree_node.get("properties", {}):
                    found.append(tree_node["properties"]["additional_subnets"])
                for value in tree_node.values():
                    walk(value)
            elif isinstance(tree_node, list):
                for value in tree_node:
                    walk(value)

        walk(data)
        items = found[0]["oneOf"][1]["items"]
        return Draft7Validator(items)

    @pytest.mark.parametrize("schema_dir", [ORCHESTRATOR_SCHEMA, DISCOVERY_SCHEMA])
    def test_entry_accepts_valid_fields(self, schema_dir):
        """A relayed entry with prefix, length and router validates."""
        entry = {
            "subnet": "172.16.2.0", "netmask_bits": "24", "router": "172.16.2.1",
            "dynamic_range": "172.16.2.100-172.16.2.200",
            "ipv6_subnet": "fd00:41:14::", "ipv6_netmask_bits": "64",
            "ipv6_router": "fd00:41:14::1",
        }
        assert list(self.entry_schema(schema_dir).iter_errors(entry)) == []

    @pytest.mark.parametrize("schema_dir", [ORCHESTRATOR_SCHEMA, DISCOVERY_SCHEMA])
    @pytest.mark.parametrize("bits", ["48", "63", "121", "abc"])
    def test_entry_rejects_bad_length(self, schema_dir, bits):
        """ipv6_netmask_bits outside 64 to 120 is rejected."""
        entry = {
            "subnet": "172.16.2.0", "netmask_bits": "24", "router": "172.16.2.1",
            "dynamic_range": "172.16.2.100-172.16.2.200",
            "ipv6_subnet": "fd00:41:14::", "ipv6_netmask_bits": bits,
        }
        assert list(self.entry_schema(schema_dir).iter_errors(entry))


class TestNetworkSpecRules:
    """FR-11.1 network_spec rules for additional subnet entries."""

    def test_dual_stack_entry_with_prefix_and_router_passes(self):
        """A valid prefix and an in-prefix or link-local router pass."""
        for router in ("", "fd00:41:14::1", "fe80::1"):
            entry = {**SUBNET_2, **IPV6_2, "ipv6_router": router}
            assert spec_errors(admin(entry)) == []

    def test_entry_without_ipv6_fields_passes(self):
        """The new fields are optional; the node check handles missing prefixes."""
        assert spec_errors(admin(SUBNET_2)) == []

    @pytest.mark.parametrize("mode", ["ipv4-only", ""])
    def test_fields_rejected_in_ipv4_only(self, mode):
        """Every IPv6 field is rejected in ipv4-only, naming field and entry."""
        entry = {**SUBNET_2, **IPV6_2, "ipv6_router": "fd00:41:14::1"}
        config = {**admin(entry, dual=False), "admin_addr_mode": mode}
        errors = spec_errors(config)
        assert len(errors) == 3
        for name in ("ipv6_subnet", "ipv6_netmask_bits", "ipv6_router"):
            assert any(f"additional_subnets[0].{name}" in e for e in errors)

    def test_prefix_requires_length_and_router_requires_prefix(self):
        """Prefix and length go together, and a router needs the prefix."""
        errors = spec_errors(admin({**SUBNET_2, "ipv6_subnet": "fd00:41:14::"}))
        assert any("ipv6_netmask_bits is required" in e for e in errors)
        errors = spec_errors(admin({**SUBNET_2, "ipv6_netmask_bits": "64"}))
        assert any("ipv6_subnet is required when" in e and "ipv6_netmask_bits" in e for e in errors)
        errors = spec_errors(admin({**SUBNET_2, "ipv6_router": "fd00:41:14::1"}))
        assert any("ipv6_subnet is required when" in e and "ipv6_router" in e for e in errors)

    def test_prefix_class(self):
        """A link-local prefix is neither global unicast nor unique-local."""
        errors = spec_errors(admin({**SUBNET_2, "ipv6_subnet": "fe80::", "ipv6_netmask_bits": "64"}))
        assert any("additional_subnets[0].ipv6_subnet" in e and "unique-local" in e for e in errors)

    @pytest.mark.parametrize(
        "prefix, other",
        [
            ("fd00:41:13::", "admin_network.ipv6_subnet"),
            ("fd00:88::", "Podman reserved prefix"),
        ],
    )
    def test_overlap_with_admin_or_podman(self, prefix, other):
        """An additional prefix cannot overlap the admin or the Podman prefix."""
        errors = spec_errors(admin({**SUBNET_2, "ipv6_subnet": prefix, "ipv6_netmask_bits": "64"}))
        assert any("overlaps" in e and other in e for e in errors)

    def test_overlap_between_additional_prefixes(self):
        """Two additional entries cannot share or nest prefixes."""
        errors = spec_errors(admin(
            {**SUBNET_2, **IPV6_2},
            {**SUBNET_3, "ipv6_subnet": "fd00:41:14::", "ipv6_netmask_bits": "96"},
        ))
        assert len(errors) == 1
        assert "additional_subnets[1].ipv6_subnet" in errors[0]
        assert "additional_subnets[0].ipv6_subnet" in errors[0]

    def test_distinct_prefixes_pass(self):
        """Two entries with distinct prefixes pass."""
        second = {**SUBNET_3, "ipv6_subnet": "fd00:41:15::", "ipv6_netmask_bits": "64"}
        assert spec_errors(admin({**SUBNET_2, **IPV6_2}, second)) == []

    @pytest.mark.parametrize(
        "router, text",
        [
            ("fd00:41:15::1", "inside fd00:41:14::/64"),
            ("2001:db8::1", "inside fd00:41:14::/64"),
            ("not-an-address", "inside fd00:41:14::/64"),
            ("fd00:41:13::253", "primary_oim_admin_ipv6"),
        ],
    )
    def test_router_rules(self, router, text):
        """The router is link-local or inside its own prefix and not the OIM."""
        errors = spec_errors(admin({**SUBNET_2, **IPV6_2, "ipv6_router": router}))
        assert len(errors) == 1 and text in errors[0]
        assert "additional_subnets[0].ipv6_router" in errors[0]

    def test_non_dict_entries_and_non_list_ignored(self):
        """Malformed entries are left to the IPv4 and schema checks."""
        errors: list[str] = []
        spec_validator._validate_additional_ipv6(  # pylint: disable=protected-access
            {"admin_addr_mode": "dual-stack", "additional_subnets": ["x"]}, "a", errors, None
        )
        spec_validator._validate_additional_ipv6(  # pylint: disable=protected-access
            {"additional_subnets": "x"}, "a", errors, None
        )
        assert errors == []

    def test_unparseable_prefix_is_skipped(self):
        """A prefix that cannot be parsed adds no overlap or router error here."""
        entry = {**SUBNET_2, "ipv6_subnet": "fd00:zz::", "ipv6_netmask_bits": "64",
                 "ipv6_router": "fd00::1"}
        errors = spec_errors(admin(entry))
        assert not any("overlaps" in e or "ipv6_router" in e for e in errors)


CANONICAL = list(pxe_validator.CANONICAL_HEADERS)
FIXTURE_CATALOG = {"catalog": {"functionallayer": [{"name": "slurm_node_rhel_10_2_x86_64"}]}}


def node(number, admin_ipv4, admin_ipv6="", host=None):
    """Return a canonical mapping row."""
    return {
        "FUNCTIONAL_GROUP_NAME": "slurm_node_rhel_10_2_x86_64",
        "GROUP_NAME": "grp1",
        "SERVICE_TAG": f"TAG{number:03d}",
        "PARENT_SERVICE_TAG": "",
        "HOSTNAME": host or f"slurm-node{number}",
        "ADMIN_MAC": f"aa:bb:cc:dd:ee:{number:02x}",
        "ADMIN_IPV4": admin_ipv4,
        "BMC_MAC": f"aa:bb:cc:dd:ff:{number:02x}",
        "BMC_IPV4": f"172.17.1.{100 + number}",
        "IB_NIC_NAME": "",
        "IB_IPV4": "",
        "IB_IPV6": "",
        "ADMIN_IPV6": admin_ipv6,
        "BMC_IPV6": "",
    }


def mapping_errors(tmp_path, rows, admin_network):
    """Write a project, run the mapping validator and return its errors."""
    directory = tmp_path / "project"
    directory.mkdir()
    path = directory / "pxe_mapping_file.csv"
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(CANONICAL)
        for row in rows:
            writer.writerow([row.get(column, "") for column in CANONICAL])
    os.chmod(path, 0o640)
    text = yaml.safe_dump({"Networks": [{"admin_network": admin_network}]})
    (directory / "network_spec.yml").write_text(text, encoding="utf-8")
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps(FIXTURE_CATALOG), encoding="utf-8")
    config = {"pxe_mapping_file_path": "", "catalog_file_path": str(catalog)}
    return pxe_validator.validate(config, str(directory))


class TestNodeAddressPerSubnet:
    """FR-11.1 scenarios: ADMIN_IPV6 against the prefix of its own subnet."""

    def config(self):
        """Admin plus one entry with a prefix and one without."""
        return admin({**SUBNET_2, **IPV6_2, "ipv6_router": "fd00:41:14::1"}, SUBNET_3)

    def test_node_inside_its_subnet_prefix_passes(self, tmp_path):
        """Scenario 1: admin and additional-subnet nodes in their own prefixes pass."""
        rows = [node(1, "10.40.7.10", "fd00:41:13::10"),
                node(2, "172.16.2.10", "fd00:41:14::10")]
        assert mapping_errors(tmp_path, rows, self.config()) == []

    def test_node_outside_subnet_prefix_fails(self, tmp_path):
        """Scenario 2: the error names node, address, row and prefix."""
        rows = [node(2, "172.16.2.10", "fd00:41:13::10", host="rack2-n1")]
        errors = mapping_errors(tmp_path, rows, self.config())
        assert len(errors) == 1
        for text in ("rack2-n1", "fd00:41:13::10", "fd00:41:14::/64", "172.16.2.10"):
            assert text in errors[0]

    def test_admin_prefix_still_applies_to_admin_nodes(self, tmp_path):
        """A node of the admin subnet using the additional prefix fails."""
        rows = [node(1, "10.40.7.10", "fd00:41:14::10")]
        errors = mapping_errors(tmp_path, rows, self.config())
        assert len(errors) == 1 and "fd00:41:13::/64" in errors[0]

    def test_subnet_without_prefix_lists_node_and_missing_prefix(self, tmp_path):
        """Scenario 3: an empty ADMIN_IPV6 in a prefix-less subnet names the node."""
        rows = [node(3, "172.16.3.10", "", host="rack3-n1"),
                node(4, "172.16.3.11", "fd00:41:14::11", host="rack3-n2")]
        errors = mapping_errors(tmp_path, rows, self.config())
        assert len(errors) == 1
        assert "rack3-n1" in errors[0] and "rack3-n2" in errors[0]
        assert "additional_subnets[1]" in errors[0] and "no ipv6_subnet" in errors[0]

    @pytest.mark.parametrize(
        "address, text",
        [("fd00:41:13::253", "equals the OIM admin IPv6"), ("ff02::5", "global unicast or unique-local")],
    )
    def test_prefixless_subnet_still_checks_class_and_oim(self, tmp_path, address, text):
        """A node of a prefix-less entry gets the missing-prefix error and the address checks."""
        rows = [node(3, "172.16.3.10", address, host="rack3-n1")]
        errors = mapping_errors(tmp_path, rows, self.config())
        assert len(errors) == 2
        assert any("no ipv6_subnet" in e and "rack3-n1" in e for e in errors)
        assert any(text in e for e in errors)

    def test_router_collision_uses_subnet_router(self, tmp_path):
        """A node cannot take the ipv6_router of its own subnet."""
        rows = [node(2, "172.16.2.10", "fd00:41:14::1")]
        errors = mapping_errors(tmp_path, rows, self.config())
        assert len(errors) == 1
        assert "additional_subnets[0].ipv6_router" in errors[0]

    def test_ipv4_only_is_unchanged(self, tmp_path):
        """ipv4-only rows without ADMIN_IPV6 in any subnet pass; one with it fails once."""
        config = admin(SUBNET_3, dual=False)
        first, second = tmp_path / "a", tmp_path / "b"
        first.mkdir()
        second.mkdir()
        assert mapping_errors(first, [node(3, "172.16.3.10")], config) == []
        errors = mapping_errors(second, [node(3, "172.16.3.10", "fd00::1")], config)
        assert len(errors) == 1 and "ipv4-only" in errors[0]

    def test_additional_subnets_loader(self):
        """The loader reads old and new key names and skips unusable entries."""
        old_entry = {"subnet": "172.16.9.0", "netmask_bits": "24"}
        subnets = pxe_validator._load_additional_subnets(  # pylint: disable=protected-access
            {"additional_subnets": [old_entry, "x", {"subnet": "bad"}, {**SUBNET_2, **IPV6_2}]}
        )
        assert [s["label"] for s in subnets] == [
            "admin_network.additional_subnets[0]",
            "admin_network.additional_subnets[3]",
        ]
        assert subnets[0]["ipv6_prefix"] is None
        assert str(subnets[1]["ipv6_prefix"]) == "fd00:41:14::/64"
        bad = {**SUBNET_2, "ipv6_subnet": "fd00:zz::", "ipv6_netmask_bits": "64"}
        loaded = pxe_validator._load_additional_subnets({"additional_subnets": [bad]})  # pylint: disable=protected-access
        assert loaded[0]["ipv6_prefix"] is None
        assert pxe_validator._load_additional_subnets({"additional_subnets": 5}) == []  # pylint: disable=protected-access
        assert pxe_validator._additional_subnet_of("bad", subnets) is None  # pylint: disable=protected-access


TEMPLATE_DIR = (
    SRC_ROOT / "orchestrator/roles/provision_common/templates/metadata_svc"
)
COMMON_TEMPLATE = TEMPLATE_DIR / "ms-group-common.yaml.j2"
ADMIN_V6 = {"subnet": "fd00:41:13::", "bits": "64", "router": "fd00:41:13::1"}


def render_node_script(additional, admin_v6=None):
    """Render ms-group-common and return the text of configure-admin-ipv6.sh."""
    jinja2 = pytest.importorskip("jinja2")
    admin_v6 = admin_v6 or ADMIN_V6
    env = jinja2.Environment(trim_blocks=True)
    env.filters["bool"] = lambda value: str(value).lower() in ("1", "true", "yes")
    env.filters["to_json"] = json.dumps
    rendered = env.from_string(COMMON_TEMPLATE.read_text(encoding="utf-8")).render(
        admin_ipv6="fd00:41:13::253",
        admin_ipv6_subnet=admin_v6["subnet"],
        admin_ipv6_netmask_bits=admin_v6["bits"],
        admin_ipv6_router=admin_v6["router"],
        cluster_boot_ip="10.40.7.253",
        cluster_name="oim",
        cluster_domain="cluster.test",
        oim_canonical_name="oim.cluster.test",
        admin_dual_stack=True,
        hashed_password_output={"stdout": "hash"},
        hostvars={
            "localhost": {"admin_additional_subnets": additional, "language": "C"},
            "oim": {"oim_timezone": "UTC"},
        },
    )
    entry = next(e for e in yaml.safe_load(rendered) if e["name"] == "configure-admin-ipv6")
    return yaml.safe_load(entry["file"]["content"])["write_files"][0]["content"]


def run_node_script(tmp_path, script, smd_addresses):
    """Run the node script with stubbed ip, curl and nmcli; return the nmcli calls."""
    if shutil.which("jq") is None or shutil.which("python3") is None:
        pytest.skip("jq and python3 are needed to run the node script")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "nmcli.log"
    payload = json.dumps([{"IPAddresses": [{"IPAddress": a} for a in smd_addresses]}])
    stubs = {
        "ip": 'echo "10.40.7.253 dev lo src 10.40.7.10"',
        "curl": f"echo '{payload}'",
        "nmcli": f'if [ "$1" = "-t" ]; then echo "con0:lo"; else echo "$@" >> "{log}"; fi',
    }
    for name, body in stubs.items():
        stub = bin_dir / name
        stub.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
        stub.chmod(0o755)
    path = tmp_path / "configure-admin-ipv6.sh"
    path.write_text(script, encoding="utf-8")
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    result = subprocess.run(["bash", str(path)], env=env, check=False,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


NODE_SUBNETS = [
    {"ipv4_subnet": "172.16.2.0", "ipv4_netmask_bits": "24", "ipv6_subnet": "fd00:41:14::",
     "ipv6_netmask_bits": "64", "ipv6_router": "fd00:41:14::1"},
    {"ipv4_subnet": "172.16.3.0", "ipv4_netmask_bits": "24"},
    {"ipv4_subnet": "172.16.4.0", "ipv4_netmask_bits": "24", "ipv6_subnet": "fd00:41:15::",
     "ipv6_netmask_bits": "96"},
]


class TestNodeScriptPerSubnet:
    """FR-11.1: the node applies the prefix length and router of its own subnet."""

    def test_table_lists_admin_and_prefixed_entries_only(self):
        """The rendered table has the admin row and the rows that carry a prefix."""
        script = render_node_script(NODE_SUBNETS)
        table = script.split('IPV6_SUBNETS="\n', 1)[1].split('"\n', 1)[0].splitlines()
        assert table == [
            "fd00:41:13::|64|fd00:41:13::1",
            "fd00:41:14::|64|fd00:41:14::1",
            "fd00:41:15::|96|",
        ]

    @pytest.mark.parametrize(
        "address, cidr, gateway",
        [
            ("fd00:41:13::10", "fd00:41:13::10/64", "fd00:41:13::1"),
            ("fd00:41:14::10", "fd00:41:14::10/64", "fd00:41:14::1"),
            ("fd00:41:15::10", "fd00:41:15::10/96", ""),
        ],
    )
    def test_each_subnet_gets_its_own_length_and_router(self, tmp_path, address, cidr, gateway):
        """A node in the admin or an additional subnet is configured from its own row."""
        calls = run_node_script(tmp_path, render_node_script(NODE_SUBNETS),
                                ["10.40.7.10", address])
        modify = next(c for c in calls if "ipv6.method manual" in c)
        assert f"ipv6.addresses {cidr}" in modify
        expected = " ".join(f"ipv6.gateway {gateway} ipv6.ip6-privacy".split())
        assert expected in " ".join(modify.split())

    def test_address_outside_every_prefix_stays_link_local(self, tmp_path):
        """An SMD address outside all prefixes (for example fd00:41:13) keeps link-local only."""
        calls = run_node_script(tmp_path, render_node_script(NODE_SUBNETS), ["fd00:41:99::10"])
        assert any("ipv6.method link-local" in c for c in calls)
        assert not any("ipv6.method manual" in c for c in calls)

    def test_admin_only_cluster_is_unchanged(self, tmp_path):
        """Without additional subnets the script behaves as before for the admin subnet."""
        script = render_node_script([])
        assert 'IPV6_SUBNETS="\nfd00:41:13::|64|fd00:41:13::1\n"' in script
        calls = run_node_script(tmp_path, script, ["fd00:41:13::20"])
        modify = next(c for c in calls if "ipv6.method manual" in c)
        assert "ipv6.addresses fd00:41:13::20/64" in modify and "ipv6.gateway fd00:41:13::1" in modify


NODES_TEMPLATE = SRC_ROOT / "orchestrator/roles/provision_common/templates/nodes/nodes.yaml.j2"
COREFILE_TEMPLATE = SRC_ROOT / "orchestrator/roles/deploy_openchami/templates/coredns/Corefile.j2"


def mapping_node(number, admin_ipv4, admin_ipv6, host):
    """Return a mapping node as the publication templates read it."""
    return {
        "HOSTNAME": host, "XNAME": f"x1000c0s{number}b0n0", "SERVICE_TAG": f"TAG{number}",
        "FUNCTIONAL_GROUP_NAME": "slurm_node_x86_64", "BMC_MAC": f"aa:bb:cc:dd:ff:0{number}",
        "BMC_IPV4": f"172.17.1.{number}", "ADMIN_MAC": f"aa:bb:cc:dd:ee:0{number}",
        "ADMIN_IPV4": admin_ipv4, "ADMIN_IPV6": admin_ipv6,
    }


PUBLISHED_NODES = [
    mapping_node(1, "10.40.7.10", "fd00:41:13::10", "rack1-n1"),
    mapping_node(2, "172.16.2.10", "fd00:41:14::10", "rack2-n1"),
    mapping_node(3, "172.16.2.11", "", "rack2-n2"),
]


def render(template, **context):
    """Render a publication template with the Ansible filters it uses."""
    jinja2 = pytest.importorskip("jinja2")
    env = jinja2.Environment(trim_blocks=True)
    env.filters["regex_replace"] = lambda value, pattern, repl: re.sub(pattern, repl, str(value))
    env.tests["regex"] = lambda value, pattern: re.search(pattern, str(value)) is not None
    return env.from_string(template.read_text(encoding="utf-8")).render(**context)


class TestSmdAndDnsPublication:
    """FR-11.1: SMD and CoreDNS carry the per-node address of an additional subnet."""

    def smd_interfaces(self):
        """Return {hostname: [(network, ip), ...]} from the rendered SMD node list."""
        nodes = yaml.safe_load(render(NODES_TEMPLATE, mapping_nodes=PUBLISHED_NODES))["nodes"]
        return {
            n["name"]: [(a["network"], a["ip_addr"])
                        for i in n["interfaces"] for a in i["ip_addrs"]]
            for n in nodes
        }

    def test_smd_registers_both_addresses_of_an_additional_subnet_node(self):
        """The node of 172.16.2.0/24 has its management IPv4 and admin_ipv6 entries."""
        smd = self.smd_interfaces()
        assert smd["rack2-n1"] == [("management", "172.16.2.10"),
                                   ("admin_ipv6", "fd00:41:14::10")]
        assert smd["rack1-n1"][1] == ("admin_ipv6", "fd00:41:13::10")

    def test_smd_has_no_ipv6_entry_without_admin_ipv6(self):
        """A node without ADMIN_IPV6 only has its IPv4 entry."""
        assert self.smd_interfaces()["rack2-n2"] == [("management", "172.16.2.11")]

    def test_coredns_has_a_and_aaaa_for_the_additional_subnet_node(self):
        """The per-node hosts block lists the IPv4 and the IPv6 address of the node."""
        corefile = render(
            COREFILE_TEMPLATE, cluster_boot_ip="10.40.7.253", admin_ipv6="fd00:41:13::253",
            dns_forwarders=["8.8.8.8"], ochami_base_url="https://oim", ca_cert_path="/ca",
            cluster_domain="cluster.test", cluster_shortname="nid", cluster_nidlength=3,
            cluster_name="oim", mapping_nodes=PUBLISHED_NODES,
        )
        block = corefile.split("rack2-n1.cluster.test:53 {", 1)[1].split("}\n", 2)[0]
        assert "172.16.2.10 rack2-n1.cluster.test" in block
        assert "fd00:41:14::10 rack2-n1.cluster.test" in block
        other = corefile.split("rack2-n2.cluster.test:53 {", 1)[1].split("}\n", 2)[0]
        assert "172.16.2.11 rack2-n2.cluster.test" in other and "fd00:41:14" not in other
