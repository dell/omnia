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
"""The pxe_boot_inventory role reads either PXE mapping header (ER-ORCH-013 FR-10.1).

The role runs the real Ansible tasks against a one-node file. The run is
expected to stop at the SMD identity lookup (no OIM in a unit test); the
assertions are that the column, address and uniqueness checks before it pass
for the old header (``ADMIN_IP``, ``BMC_IP``) and for the new header
(``ADMIN_IPV4``, ``BMC_IPV4``).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ORCHESTRATOR = Path(__file__).resolve().parents[3] / "src" / "orchestrator"
ANSIBLE_PLAYBOOK = shutil.which("ansible-playbook", path=str(Path(sys.executable).parent)) \
    or shutil.which("ansible-playbook")

netaddr = pytest.importorskip("netaddr", reason="ansible.utils filters need netaddr")

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(ANSIBLE_PLAYBOOK is None, reason="ansible-playbook is not installed"),
]

HEADER = (
    "FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,HOSTNAME,"
    "ADMIN_MAC,ADMIN_IPV4,BMC_MAC,BMC_IPV4,IB_NIC_NAME,IB_IPV4,IB_IPV6"
)
ROW = "slurm_node_x86_64,grp1,ABCD12,,node1,aa:bb:cc:dd:ee:01,172.16.1.10,aa:bb:cc:dd:ee:02,172.17.1.10,,,"
OLD_HEADER = HEADER.replace("ADMIN_IPV4", "ADMIN_IP").replace("BMC_IPV4", "BMC_IP").replace(
    "IB_IPV4", "IB_IP"
)

CHECKS = (
    "Use canonical PXE mapping column names",
    "Validate required inventory columns",
    "Validate PXE inventory node addresses",
    "Validate PXE inventory addresses are unique",
)
SMD_STEP = "Generate access token for SMD identity lookup"


def run_role(tmp_path, header, row=ROW):
    """Run the role on a one-node mapping file and return the playbook output."""
    csv_path = tmp_path / "pxe_mapping_file.csv"
    csv_path.write_text(f"{header}\n{row}\n", encoding="utf-8")
    playbook = tmp_path / "play.yml"
    playbook.write_text(
        "- hosts: localhost\n  gather_facts: false\n  connection: local\n"
        "  roles:\n    - pxe_boot_inventory\n",
        encoding="utf-8",
    )
    env = {
        **os.environ,
        "ANSIBLE_ROLES_PATH": str(ORCHESTRATOR / "roles"),
        "ANSIBLE_FILTER_PLUGINS": str(ORCHESTRATOR / "plugins" / "filter"),
        "ANSIBLE_LIBRARY": str(ORCHESTRATOR / "plugins" / "modules"),
        "ANSIBLE_MODULE_UTILS": str(ORCHESTRATOR / "plugins" / "module_utils"),
        "ANSIBLE_LOCAL_TEMP": str(tmp_path / "ansible_tmp"),
        "ANSIBLE_LOCALHOST_WARNING": "False",
        "ANSIBLE_NOCOLOR": "1",
    }
    result = subprocess.run(
        [ANSIBLE_PLAYBOOK, str(playbook), "-e", f"pxeboot_inventory={csv_path}"],
        capture_output=True, text=True, env=env, check=False, timeout=180,
    )
    output = result.stdout + result.stderr
    if "couldn't resolve module/action 'community.general.read_csv'" in output:
        pytest.skip("community.general collection is not installed")
    return output


@pytest.mark.parametrize(
    "header", [OLD_HEADER, HEADER], ids=["old_header", "new_header"]
)
def test_role_accepts_either_header(tmp_path, header):
    """The column, address and uniqueness checks pass and the run reaches SMD."""
    output = run_role(tmp_path, header)
    assert "is missing required column" not in output
    assert "Invalid PXE inventory row" not in output
    for task in (*CHECKS, SMD_STEP):
        assert f"TASK [pxe_boot_inventory : {task}]" in output, task


def with_bmc_ipv6(address):
    """Return the new-header file content with BMC_IPV6 set on the node."""
    return f"{HEADER},ADMIN_IPV6,BMC_IPV6", f"{ROW},,{address}"


@pytest.mark.parametrize("address", ["fe80::1", "::1", "ff02::1", "10.1.1.1"])
def test_role_rejects_a_bmc_ipv6_of_the_wrong_class(tmp_path, address):
    """Link-local, loopback, multicast and non-IPv6 values stop the address check."""
    header, row = with_bmc_ipv6(address)
    output = run_role(tmp_path, header, row)
    assert "Invalid PXE inventory row for node1" in output
    assert f"TASK [pxe_boot_inventory : {SMD_STEP}]" not in output


@pytest.mark.parametrize("address", ["fd00:10:43:1::12", "2001:db8::12"])
def test_role_accepts_unique_local_and_global_bmc_ipv6(tmp_path, address):
    """Unique-local and global unicast addresses pass and the run reaches SMD."""
    header, row = with_bmc_ipv6(address)
    output = run_role(tmp_path, header, row)
    assert "Invalid PXE inventory row" not in output
    assert f"TASK [pxe_boot_inventory : {SMD_STEP}]" in output
