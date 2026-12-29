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

"""
ER-UTIL-002 FR-1.1 / FR-1.2 (TC-UT-001, TC-UT-002, AC-001..AC-003): the Slurm
configuration utility reads the dual-stack node mapping.

``parse_pxe_mapping.yml`` is run through ansible-playbook on small mapping files.
CSV: ADMIN_IPV4 (or the deprecated ADMIN_IP) is read by name and IPv6 columns
stay out of the IPv4 map. YAML: the ``management`` address is selected, else the
first IPv4 address, and ``admin_ipv6`` is ignored.
"""

# pylint: disable=missing-function-docstring,redefined-outer-name

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest
import yaml

SRC_DIR = Path(__file__).resolve().parents[3] / "src" / "utils"
ROLE_DIR = SRC_DIR / "roles" / "slurm_config_common"

CANONICAL_HEADER = (
    "FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,HOSTNAME,ADMIN_MAC,"
    "ADMIN_IPV4,BMC_MAC,BMC_IPV4,IB_NIC_NAME,IB_IPV4,IB_IPV6,ADMIN_IPV6,BMC_IPV6,XNAME"
)
OLD_HEADER = (
    "FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,HOSTNAME,ADMIN_MAC,"
    "ADMIN_IP,BMC_MAC,BMC_IP,IB_NIC_NAME,IB_IP,XNAME"
)
CANONICAL_ROWS = [
    "slurm_control_node_x86_64,g,T1,,slurm-ctl1,aa:aa,172.16.107.43,bb:bb,10.0.0.43,,,,fd00::43,fd00:10::43,x1",
    "slurm_node_x86_64,g,T2,,slurm-n1,cc:cc,172.16.107.44,dd:dd,10.0.0.44,,,,fd00::44,fd00:10::44,x2",
]
OLD_ROWS = [
    "slurm_control_node_x86_64,g,T1,,slurm-ctl1,aa:aa,172.16.107.43,bb:bb,10.0.0.43,,,x1",
    "slurm_node_x86_64,g,T2,,slurm-n1,cc:cc,172.16.107.44,dd:dd,10.0.0.44,,,x2",
]
EXPECTED_MAP = {"slurm-ctl1": "172.16.107.43", "slurm-n1": "172.16.107.44"}
EXPECTED_GROUPS = {"slurm_control_node_x86_64": ["slurm-ctl1"], "slurm_node_x86_64": ["slurm-n1"]}

PLAYBOOK = """\
- hosts: localhost
  connection: local
  gather_facts: false
  vars_files:
    - {role_dir}/vars/main.yml
  vars:
    pxe_mapping_path_effective: "{path}"
  tasks:
    - ansible.builtin.include_tasks: {role_dir}/tasks/parse_pxe_mapping.yml
    - ansible.builtin.debug:
        msg: "RESULT={{{{ {{'host': slurm_controller_hostname, 'ip': slurm_controller_ip,
          'map': ip_name_map, 'groups': grouped_nodes}} | to_json }}}}"
"""

pytestmark = pytest.mark.skipif(
    shutil.which("ansible-playbook") is None, reason="ansible-playbook not installed"
)


def run_parser(tmp_path, name, text):
    mapping = tmp_path / name
    mapping.write_text(text, encoding="utf-8")
    playbook = tmp_path / "parse.yml"
    playbook.write_text(PLAYBOOK.format(role_dir=ROLE_DIR, path=mapping), encoding="utf-8")
    env = dict(os.environ, ANSIBLE_LOG_PATH=os.devnull, ANSIBLE_STDOUT_CALLBACK="default")
    proc = subprocess.run(
        ["ansible-playbook", str(playbook)],
        cwd=SRC_DIR, env=env, capture_output=True, text=True, check=False, timeout=180,
    )
    output = " ".join((proc.stdout + proc.stderr).split()).replace('\\"', '"')
    found = re.search(r'RESULT=(\{.*?\})"', output)
    return proc.returncode, output, json.loads(found.group(1)) if found else None


def csv_text(header, rows):
    return "\n".join([header, *rows]) + "\n"


def nodes_yaml(*nodes):
    return yaml.safe_dump({"nodes": list(nodes)})


def node(name, group, addresses):
    return {
        "name": name, "group": group, "xname": "x1", "bmc_ip": "10.0.0.1",
        "interfaces": [{"mac_addr": "aa:aa", "ip_addrs": [
            {"network": network, "ip_addr": address} for network, address in addresses
        ]}],
    }


CONTROL = "slurm_control_node_rhel_10_2_x86_64"
COMPUTE = "slurm_node_rhel_10_2_x86_64"


# --- CSV (TC-UT-001) ---------------------------------------------------------


def test_canonical_header_maps_hostname_to_admin_ipv4(tmp_path):
    code, _, result = run_parser(tmp_path, "pxe.csv", csv_text(CANONICAL_HEADER, CANONICAL_ROWS))
    assert code == 0
    assert result["map"] == EXPECTED_MAP
    assert result["groups"] == EXPECTED_GROUPS
    assert (result["host"], result["ip"]) == ("slurm-ctl1", "172.16.107.43")


def test_ipv6_values_stay_out_of_the_ipv4_map(tmp_path):
    _, output, result = run_parser(tmp_path, "pxe.csv", csv_text(CANONICAL_HEADER, CANONICAL_ROWS))
    assert "fd00" not in json.dumps(result["map"])
    assert "DEPRECATION" not in output


def test_old_header_gives_the_same_result_with_a_deprecation_warning(tmp_path):
    code, output, result = run_parser(tmp_path, "pxe.csv", csv_text(OLD_HEADER, OLD_ROWS))
    assert code == 0
    assert result["map"] == EXPECTED_MAP and result["groups"] == EXPECTED_GROUPS
    assert "DEPRECATION WARNING: the 'ADMIN_IP' column" in output


def test_canonical_header_without_the_ipv6_columns_still_works(tmp_path):
    header = "FUNCTIONAL_GROUP_NAME,HOSTNAME,ADMIN_IPV4,BMC_IPV4"
    rows = ["slurm_control_node_x86_64,slurm-ctl1,172.16.107.43,10.0.0.43"]
    code, _, result = run_parser(tmp_path, "pxe.csv", csv_text(header, rows))
    assert code == 0 and result["ip"] == "172.16.107.43"


def test_mixed_header_fails_naming_both_columns_before_any_change(tmp_path):
    header = CANONICAL_HEADER.replace("ADMIN_IPV4", "ADMIN_IPV4,ADMIN_IP")
    rows = [row.replace("172.16.107.43", "172.16.107.43,172.16.107.43") for row in CANONICAL_ROWS]
    code, output, result = run_parser(tmp_path, "pxe.csv", csv_text(header, rows))
    assert code != 0 and result is None
    assert "has both 'ADMIN_IP' and 'ADMIN_IPV4' columns" in output
    assert "pxe.csv" in output
    assert "Add Slurm controller as dynamic host" not in output


def test_missing_admin_column_fails_naming_the_file_and_columns(tmp_path):
    header = "FUNCTIONAL_GROUP_NAME,HOSTNAME,BMC_IPV4"
    code, output, _ = run_parser(
        tmp_path, "pxe.csv", csv_text(header, ["slurm_control_node_x86_64,slurm-ctl1,10.0.0.43"])
    )
    assert code != 0
    assert "neither an 'ADMIN_IPV4' nor an 'ADMIN_IP' column" in output
    assert "FUNCTIONAL_GROUP_NAME, HOSTNAME, BMC_IPV4" in output


def test_missing_required_column_fails_naming_it(tmp_path):
    header = "FUNCTIONAL_GROUP_NAME,ADMIN_IPV4"
    code, output, _ = run_parser(
        tmp_path, "pxe.csv", csv_text(header, ["slurm_control_node_x86_64,172.16.107.43"])
    )
    assert code != 0
    assert "missing the required column(s): HOSTNAME" in output


@pytest.mark.parametrize(("value", "label"), [
    ("fd00::43", "an IPv6 address"),
    ("not-an-ip", "a malformed value"),
    ("", "an empty value"),
])
def test_invalid_csv_admin_address_fails_naming_the_node_and_value(tmp_path, value, label):
    rows = [CANONICAL_ROWS[0].replace("172.16.107.43", value), CANONICAL_ROWS[1]]
    code, output, result = run_parser(tmp_path, "pxe.csv", csv_text(CANONICAL_HEADER, rows))
    assert code != 0 and result is None, label
    assert "column 'ADMIN_IPV4' must hold an IPv4 address" in output
    assert f"slurm-ctl1='{value}'" in output
    assert "pxe.csv" in output
    assert "Add Slurm controller as dynamic host" not in output


# --- YAML (TC-UT-002) --------------------------------------------------------


def test_management_address_is_selected_when_listed_first(tmp_path):
    text = nodes_yaml(
        node("slurm-control-node1", CONTROL, [("management", "10.43.1.103"), ("admin_ipv6", "fd00:10:43:1::102")]),
        node("slurm-node1", COMPUTE, [("management", "10.43.1.104"), ("admin_ipv6", "fd00:10:43:1::101")]),
    )
    code, _, result = run_parser(tmp_path, "nodes_slurm.yaml", text)
    assert code == 0
    assert (result["host"], result["ip"]) == ("slurm-control-node1", "10.43.1.103")
    assert result["map"] == {"slurm-control-node1": "10.43.1.103", "slurm-node1": "10.43.1.104"}
    assert result["groups"] == {CONTROL: ["slurm-control-node1"], COMPUTE: ["slurm-node1"]}


def test_management_address_is_selected_when_admin_ipv6_is_listed_first(tmp_path):
    text = nodes_yaml(
        node("slurm-control-node1", CONTROL, [("admin_ipv6", "fd00::43"), ("management", "172.16.107.43")]),
    )
    code, _, result = run_parser(tmp_path, "nodes_slurm.yaml", text)
    assert code == 0 and result["ip"] == "172.16.107.43"


def test_ipv4_only_node_entry(tmp_path):
    text = nodes_yaml(node("slurm-control-node1", CONTROL, [("management", "172.16.107.43")]))
    code, _, result = run_parser(tmp_path, "nodes_slurm.yaml", text)
    assert code == 0 and result["ip"] == "172.16.107.43"


def test_first_ipv4_address_is_used_when_the_name_is_absent(tmp_path):
    text = nodes_yaml(
        node("slurm-control-node1", CONTROL, [("admin_ipv6", "fd00::43"), ("admin", "172.16.107.43")]),
    )
    code, _, result = run_parser(tmp_path, "nodes_slurm.yaml", text)
    assert code == 0 and result["ip"] == "172.16.107.43"


def test_node_with_only_an_ipv6_address_fails_naming_the_node(tmp_path):
    text = nodes_yaml(
        node("slurm-control-node1", CONTROL, [("admin_ipv6", "fd00::43")]),
        node("slurm-node1", COMPUTE, [("management", "172.16.107.44")]),
    )
    code, output, result = run_parser(tmp_path, "nodes_slurm.yaml", text)
    assert code != 0 and result is None
    assert "node(s) slurm-control-node1 have no IPv4 admin address" in output
    assert "An IPv4 admin address is required" in output
    assert "Add Slurm controller as dynamic host" not in output


def test_yaml_without_nodes_fails(tmp_path):
    code, output, _ = run_parser(tmp_path, "nodes_slurm.yaml", "other: []\n")
    assert code != 0
    assert "has no 'nodes' list" in output


def test_yaml_node_without_name_or_group_fails_naming_its_position(tmp_path):
    complete = node("slurm-node1", COMPUTE, [("management", "172.16.107.44")])
    no_name = node("", CONTROL, [("management", "172.16.107.43")])
    del no_name["name"]
    code, output, result = run_parser(tmp_path, "nodes_slurm.yaml", nodes_yaml(complete, no_name))
    assert code != 0 and result is None
    assert "node(s) at position(s) 2 of the 'nodes' list have no 'name' or no 'group'" in output


# --- scale -------------------------------------------------------------------


def test_two_thousand_nodes_parse_quickly(tmp_path):
    rows = [CANONICAL_ROWS[0]] + [
        f"slurm_node_x86_64,g,T{i},,slurm-n{i},cc:cc,172.16.{i // 250}.{i % 250 + 1},dd:dd,10.0.0.1,,,,fd00::{i},fd00:10::{i},x{i}"
        for i in range(1999)
    ]
    started = time.monotonic()
    code, _, result = run_parser(tmp_path, "pxe.csv", csv_text(CANONICAL_HEADER, rows))
    elapsed = time.monotonic() - started
    assert code == 0 and len(result["map"]) == 2000
    assert elapsed < 10, f"parsing 2,000 nodes took {elapsed:.1f}s, the budget is 10s (NFR-1)"
