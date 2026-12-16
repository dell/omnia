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
"""FR-8.1 golden comparison: a legacy IPv4-only input set renders unchanged.

The fixture under ``datasets/golden_ipv4_only`` keeps the pre-ER-ORCH-013
names (``subnet``, ``primary_oim_admin_ip``, ``ADMIN_IP``, ``BMC_IP``, old
additional-subnet keys). ``expected/`` holds the artifacts rendered from the
same inputs by the previous release's templates, stored verbatim as
``<artifact>.golden`` snapshots: they are template output compared as exact
text, not Ansible content, so they carry no ``.yaml`` extension for the
linters to pick up. This test renders the
current templates after the current alias normalization and requires the
result to equal the golden files, apart from the deltas D1-D6 of FR-8.1
(none of which applies to these artifacts in ipv4-only mode).

Covers TC-FVT-042/043 at unit level ("Only listed deltas differ",
"Unlisted difference fails the comparison", "Old producers feed the new
Orchestrator").
"""

from __future__ import annotations

import csv
import difflib
import ipaddress
import re
import sys
from pathlib import Path

import jinja2
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
ROLES = REPO_ROOT / "src" / "orchestrator" / "roles"
PLUGINS_ROOT = REPO_ROOT / "src" / "orchestrator" / "plugins"
FIXTURE = REPO_ROOT / "test" / "orchestrator" / "datasets" / "golden_ipv4_only"
GOLDEN_SUFFIX = ".golden"
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

from module_utils.orchestrator_validation import network_spec_fields, pxe_mapping_fields  # noqa: E402

pytestmark = pytest.mark.unit

# Artifact name -> template path relative to the roles directory.
ARTIFACTS = {
    "coredhcp.yaml": "deploy_openchami/templates/coredhcp/coredhcp.yaml.j2",
    "configs.yaml": "deploy_openchami/templates/configs.yaml.j2",
    "Corefile": "deploy_openchami/templates/coredns/Corefile.j2",
    "nodes.yaml": "provision_common/templates/nodes/nodes.yaml.j2",
    "bmc_group_data.csv": "generate_inventories/templates/nodes/bmc_group_data.csv.j2",
}

# Field names the playbooks read (canonical) and the names the previous release read.
CANONICAL_FIELDS = {
    "admin_ip": "primary_oim_admin_ipv4",
    "netmask_bits": "ipv4_netmask_bits",
    "router": "ipv4_router",
    "dynamic_range": "ipv4_dynamic_range",
}


def _ipaddr(value: str, query: str = "") -> str:
    """Subset of ansible.utils.ipaddr used by the rendered templates."""
    interface = ipaddress.ip_interface(value)
    return {
        "netmask": str(interface.network.netmask),
        "network": str(interface.network.network_address),
        "network/prefix": str(interface.network),
    }.get(query, str(interface))


def environment(template_root: Path) -> jinja2.Environment:
    """Return a Jinja environment with the Ansible filters these templates use."""
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(template_root)),
        trim_blocks=True,
        keep_trailing_newline=True,
    )
    env.filters.update(
        {
            "split": lambda value, sep=None: str(value).split(sep),
            "regex_replace": lambda value, pattern, repl="": re.sub(pattern, repl, str(value)),
            "bool": lambda value: str(value).lower() in ("1", "true", "yes", "on"),
            "ansible.utils.ipaddr": _ipaddr,
        }
    )
    env.tests["regex"] = lambda value, pattern: re.search(pattern, str(value)) is not None
    return env


def load_inputs() -> tuple[dict, list[dict]]:
    """Return the legacy merged network_data and the legacy mapping rows."""
    spec = (FIXTURE / "network_spec.yml").read_text(encoding="utf-8")
    networks = yaml.safe_load(spec)["Networks"]
    network_data: dict = {}
    for entry in networks:
        network_data.update(entry)
    with open(FIXTURE / "pxe_mapping_file.csv", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for index, row in enumerate(rows):
        row["XNAME"] = f"x1000c0s0b{index}n0"
    return network_data, rows


def render_all(
    template_root: Path, network_data: dict, rows: list[dict], fields: dict
) -> dict[str, str]:
    """Render every artifact the way the playbooks feed the templates."""
    admin = network_data["admin_network"]
    admin_ip = admin[fields["admin_ip"]]
    facts = {
        "network_data": network_data,
        "mapping_nodes": rows,
        "admin_nic_ip": admin_ip,
        "admin_nic": admin["oim_nic_name"],
        "cluster_name": "omniacp",
        "cluster_domain": "omnia.test",
        "oim_node_name": "omniacp",
        "domain_name": "omniacp.omnia.test",
        "cluster_boot_ip": admin_ip,
        "cluster_boot_interface": admin["oim_nic_name"],
        "cluster_shortname": "nid",
        "cluster_nidlength": 3,
        "coredhcp_server_id": admin_ip,
        "coredhcp_dns_server": admin_ip,
        "coredhcp_router": admin[fields["router"]],
        "coredhcp_netmask": _ipaddr(f"{admin_ip}/{admin[fields['netmask_bits']]}", "netmask"),
        "coredhcp_cache_validity": "30s",
        "coredhcp_lease_duration": "3600s",
        "coredhcp_tftp_single_port_mode": False,
        "coredhcp_custom_ipxe": "/root_ca/custom.ipxe",
        "coredhcp_tmp_lease_duration": "300s",
        "default_lease_time": 3600,
        "openchami_work_dir": "/opt/omnia/openchami",
        "additional_subnets": admin.get("additional_subnets", []),
        "dns_forwarders": admin.get("dns", []),
        "dns_enabled": True,
        "ochami_base_url": "https://omniacp.omnia.test:8443",
        "ca_cert_path": "/root_ca/root_ca.crt",
        "hostvars": {"localhost": {"Networks": [{"admin_network": admin}]}},
        "mapping_nodes_var": [{"key": row["ADMIN_MAC"], "value": row} for row in rows],
        "group_data": {"grp0": {}, "grp1": {"parent": "ABCD12"}},
    }
    env = environment(template_root)
    return {name: env.get_template(path).render(**facts) for name, path in ARTIFACTS.items()}


def unlisted_differences(rendered: dict[str, str], expected_dir: Path) -> list[str]:
    """Return one readable entry per artifact that differs from its golden file."""
    problems = []
    for name, text in rendered.items():
        golden = (expected_dir / f"{name}{GOLDEN_SUFFIX}").read_text(encoding="utf-8")
        if text != golden:
            diff = "".join(
                difflib.unified_diff(
                    golden.splitlines(True), text.splitlines(True),
                    fromfile=f"golden/{name}", tofile=f"rendered/{name}",
                )
            )
            problems.append(f"{name} differs from the IPv4-only release:\n{diff}")
    return problems


def current_render() -> dict[str, str]:
    """Render the current templates from the legacy inputs after normalization."""
    network_data, rows = load_inputs()
    network_data = network_spec_fields.normalize_networks(network_data, keep_deprecated=True)
    rows = pxe_mapping_fields.normalize_rows(rows)
    return render_all(ROLES, network_data, rows, CANONICAL_FIELDS)


def test_legacy_inputs_render_like_the_ipv4_only_release():
    """Only listed deltas differ (AC-008): here, none."""
    problems = unlisted_differences(current_render(), FIXTURE / "expected")
    assert not problems, "\n\n".join(problems)


def test_unlisted_difference_fails_naming_the_artifact(tmp_path):
    """Unlisted difference fails the comparison naming the artifact and the difference."""
    for name in ARTIFACTS:
        snapshot = f"{name}{GOLDEN_SUFFIX}"
        text = (FIXTURE / "expected" / snapshot).read_text(encoding="utf-8")
        (tmp_path / snapshot).write_text(text)
    corefile = tmp_path / f"Corefile{GOLDEN_SUFFIX}"
    corefile.write_text(corefile.read_text().replace("172.16.107.52", "172.16.107.99"))
    problems = unlisted_differences(current_render(), tmp_path)
    assert len(problems) == 1
    assert problems[0].startswith("Corefile differs") and "172.16.107.99" in problems[0]


def test_legacy_fixture_keeps_old_names():
    """Guard: the fixture must stay a legacy input set."""
    network_data, rows = load_inputs()
    admin = network_data["admin_network"]
    assert "primary_oim_admin_ip" in admin and "ipv4_subnet" not in admin
    assert "subnet" in admin["additional_subnets"][0]
    assert "ADMIN_IP" in rows[0] and "ADMIN_IPV4" not in rows[0]
