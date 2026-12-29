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

# pylint: disable=line-too-long,missing-function-docstring
"""A flat cluster (kube-vip and MetalLB L2) with pools named after their network (ER-ORCH-012).

A flat cluster keeps its control planes in one subnet, wherever the workers are. The input
validation of a deployment runs the network check (``_validate_k8s_networks``: the network a
pool is named after, overlaps) and the HA check (``validate_deployed_cluster_ha``: the VIP and the
pool inside the control-plane subnet). These tests run both on the same flat inputs, and render
the flat MetalLB resources, to show that naming a pool after its network leaves the flat path
working and the flat rules in force.
"""

import sys
from pathlib import Path

import pytest
import yaml

from .test_metallb_bgp import FIRST_CP, _render_first_cp
from .test_metallb_pools import _section

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "src" / "orchestrator" / "plugins"))

from module_utils import metallb_bgp as bgp  # noqa: E402  # pylint: disable=C0413,C0411
from module_utils.orchestrator_validation.validators import (  # noqa: E402  # pylint: disable=C0413,C0411
    k8s_ha_validator as ha,
)
from module_utils.orchestrator_validation.validators.omnia_config_validator import (  # noqa: E402  # pylint: disable=C0413,C0411
    _validate_k8s_networks,
    load_pxe_mapping_rows,
)

CP = "service_kube_control_plane_rhel_10_2_x86_64"
WK = "service_kube_node_rhel_10_2_x86_64"
HEADER = (
    "FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,HOSTNAME,ADMIN_MAC,ADMIN_IP,"
    "BMC_MAC,BMC_IP,IB_NIC_NAME,IB_IPV4,IB_IPV6\n"
)


def _project(tmp_path, workers_elsewhere=False, extra_network=""):
    """Write a flat project: three control planes in 192.0.2.0/24, one worker in it or in 198.51.100.0/24."""
    rows = [(CP, f"cp{index}", f"192.0.2.{10 + index}") for index in (1, 2, 3)]
    rows.append((WK, "w1", "198.51.100.10" if workers_elsewhere else "192.0.2.14"))
    lines = [
        f"{group},grp,tag-{host},,{host},00:11:22:33:44:{index:02x},{ip},00:11:22:33:55:{index:02x},,,,\n"
        for index, (group, host, ip) in enumerate(rows, 1)
    ]
    (tmp_path / "pxe_mapping_file.csv").write_text(HEADER + "".join(lines), encoding="utf-8")
    (tmp_path / "orchestrator_config.yml").write_text("pxe_mapping_file_path: ''\n", encoding="utf-8")
    additional = (
        "      additional_subnets:\n"
        "      - {subnet: 198.51.100.0, netmask_bits: '24', router: 198.51.100.1, dynamic_range: 198.51.100.100-198.51.100.150}\n"
        if workers_elsewhere
        else "      additional_subnets: []\n"
    )
    (tmp_path / "network_spec.yml").write_text(
        "Networks:\n  - admin_network:\n      subnet: 192.0.2.0\n      netmask_bits: '24'\n"
        "      primary_oim_admin_ip: 192.0.2.1\n      primary_oim_bmc_ip: ''\n      router: 192.0.2.254\n"
        "      dynamic_range: 192.0.2.100-192.0.2.150\n" + additional + extra_network,
        encoding="utf-8",
    )
    return str(tmp_path)


def _validate(project, pools):
    cluster = {
        "cluster_name": "service_cluster",
        "deployment": True,
        "enable_k8s_ha": True,
        "virtual_ip_address": "192.0.2.20",
        "k8s_service_addresses": "10.96.0.0/12",
        "k8s_pod_network_cidr": "10.244.0.0/16",
        "pod_external_ip_ranges": pools,
    }
    errors: list[str] = []
    _validate_k8s_networks([cluster], project, load_pxe_mapping_rows(project), errors, None)
    warnings: list[str] = []
    errors += ha.validate_deployed_cluster_ha(cluster, project, None, warnings)
    return errors, warnings


@pytest.mark.parametrize("workers_elsewhere", [False, True], ids=["all nodes in one subnet", "workers in another subnet"])
def test_a_flat_cluster_with_a_pool_named_after_admin_network_passes_every_check(tmp_path, workers_elsewhere):
    """ORCH_UT_677: the network check and the HA check accept a pool of admin_network inside the control-plane subnet, with no warning."""
    project = _project(tmp_path, workers_elsewhere)
    errors, warnings = _validate(project, [{"name": "admin_network", "addresses": ["192.0.2.30-192.0.2.40"]}])
    assert not errors and not warnings


def test_a_flat_cluster_still_needs_the_pool_inside_the_control_plane_subnet(tmp_path):
    """ORCH_UT_678: a pool of a declared network that is outside the control-plane subnet is rejected in flat mode."""
    project = _project(tmp_path, extra_network="  - pod_external:\n      subnet: 10.50.0.0\n      netmask_bits: '16'\n")
    errors, _warnings = _validate(project, [{"name": "pod_external", "addresses": ["10.50.10.0/28"]}])
    assert errors and any("10.50.10.0/28" in error and "control-plane subnet" in error for error in errors)
    other = tmp_path / "workers"
    other.mkdir()
    project = _project(other, workers_elsewhere=True)
    errors, _warnings = _validate(project, [{"name": "admin_network", "addresses": ["198.51.100.0/28"]}])
    assert any("198.51.100.0/28" in error and "control-plane subnet" in error for error in errors)


def test_a_flat_pool_must_be_named_after_a_declared_network(tmp_path):
    """ORCH_UT_679: a pool name that is no network of network_spec.yml fails the network check of a flat cluster too."""
    errors, _warnings = _validate(_project(tmp_path), [{"name": "main", "addresses": ["192.0.2.30-192.0.2.40"]}])
    assert len(errors) == 1 and "'main'" in errors[0] and "admin_network" in errors[0]


def test_flat_resources_are_created_with_the_dashed_pool_name():
    """ORCH_UT_680: the L2 pool of admin_network is the IPAddressPool admin-network, listed by the L2Advertisement."""
    pools = bgp.normalize_pools([{"name": "admin_network", "addresses": ["192.0.2.30-192.0.2.40"]}])
    rendered = _render_first_cp(FIRST_CP, metallb_pools=pools)
    documents = list(yaml.safe_load_all(_section(rendered, "/tmp/ipaddress_pool.yaml")))
    assert [d["metadata"]["name"] for d in documents] == ["admin-network"]
    assert documents[0]["spec"] == {"autoAssign": True, "addresses": ["192.0.2.30-192.0.2.40"]}
    advertisement = yaml.safe_load(_section(rendered, "/tmp/l2advertisement.yaml"))
    assert advertisement["spec"]["ipAddressPools"] == ["admin-network"]
