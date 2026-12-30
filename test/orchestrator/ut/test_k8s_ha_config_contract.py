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

"""Contracts for Kubernetes HA fields on the deployed service_k8s_cluster entry."""

import json
import re
import sys
from pathlib import Path

from jsonschema import Draft7Validator, FormatChecker


REPO_ROOT = Path(__file__).resolve().parents[3]
ORCHESTRATOR_ROOT = REPO_ROOT / "src" / "orchestrator"
SOURCE_PLUGIN_ROOT = ORCHESTRATOR_ROOT / "plugins"
if str(SOURCE_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_PLUGIN_ROOT))

from module_utils.orchestrator_validation.validators import (  # noqa: E402
    k8s_ha_validator,
)


def _write_mapping(path, functional_group="research_rhel_10_0_x86_64"):
    path.write_text(
        "FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,"
        "HOSTNAME,ADMIN_MAC,ADMIN_IP,BMC_MAC,BMC_IP,IB_NIC_NAME,IB_IPV4,IB_IPV6\n"
        f"{functional_group},group-a,tag-1,,node-1,00:11:22:33:44:55,"
        "192.0.2.10,00:11:22:33:44:66,192.0.2.11,,,\n",
        encoding="utf-8",
    )


def test_omnia_schema_types_deployed_cluster_ha_fields():
    """ORCH_UT_100: The schema types HA fields; L2 owns workload-aware presence."""
    schema_path = (
        ORCHESTRATOR_ROOT
        / "plugins/module_utils/orchestrator_validation/schema/omnia_config.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    cluster_schema = {
        "$ref": "#/definitions/serviceK8sCluster",
        "definitions": schema["definitions"],
    }
    validator = Draft7Validator(cluster_schema, format_checker=FormatChecker())
    base = {
        "cluster_name": "service",
        "deployment": True,
        "k8s_cni": "calico",
        "pod_external_ip_ranges": [{"name": "pool", "addresses": ["192.0.2.0/24"]}],
        "k8s_service_addresses": "10.96.0.0/12",
        "k8s_pod_network_cidr": "10.244.0.0/16",
        "nfs_storage_name": "nfs",
        "k8s_crio_storage_size": "100G",
    }

    assert not list(validator.iter_errors(base))
    assert not list(validator.iter_errors({**base, "virtual_ip_address": ""}))
    assert list(validator.iter_errors({**base, "enable_k8s_ha": "yes"}))
    assert list(validator.iter_errors({**base, "virtual_ip_address": "bogus"}))
    assert not list(
        validator.iter_errors(
            {**base, "enable_k8s_ha": True, "virtual_ip_address": "192.0.2.20"}
        )
    )


def test_relocated_ha_network_checks_use_the_deployed_cluster(tmp_path):
    """ORCH_UT_101: Merged HA fields retain VIP collision/subnet validation."""
    mapping = tmp_path / "pxe_mapping_file.csv"
    _write_mapping(mapping, "service_kube_control_plane_rhel_10_0_x86_64")
    (tmp_path / "orchestrator_config.yml").write_text(
        "pxe_mapping_file_path: ''\n", encoding="utf-8"
    )
    (tmp_path / "network_spec.yml").write_text(
        "Networks:\n"
        "  - admin_network:\n"
        "      subnet: 192.0.2.0\n"
        "      netmask_bits: '24'\n"
        "      primary_oim_admin_ip: 192.0.2.1\n"
        "      primary_oim_bmc_ip: ''\n"
        "      dynamic_range: 192.0.2.100-192.0.2.150\n"
        "      additional_subnets: []\n",
        encoding="utf-8",
    )
    valid_cluster = {
        "deployment": True,
        "enable_k8s_ha": True,
        "virtual_ip_address": "192.0.2.20",
        "pod_external_ip_ranges": [{"name": "pool", "addresses": ["192.0.2.30-192.0.2.40"]}],
    }

    assert not k8s_ha_validator.validate_deployed_cluster_ha(
        valid_cluster, str(tmp_path)
    )
    errors = k8s_ha_validator.validate_deployed_cluster_ha(
        {**valid_cluster, "virtual_ip_address": "192.0.2.10"},
        str(tmp_path),
    )
    assert any("ADMIN_IP" in error and "conflicts" in error for error in errors)

    for field_name, cluster in (
        ("enable_k8s_ha", {k: v for k, v in valid_cluster.items() if k != "enable_k8s_ha"}),
        ("virtual_ip_address", {**valid_cluster, "enable_k8s_ha": False, "virtual_ip_address": ""}),
    ):
        errors = k8s_ha_validator.validate_deployed_cluster_ha(cluster, str(tmp_path))
        assert any(field_name in error and "must be set" in error for error in errors)

    _write_mapping(mapping, "slurm_node_rhel_10_0_x86_64")
    assert not k8s_ha_validator.is_applicable(str(tmp_path))
    assert not k8s_ha_validator.validate_deployed_cluster_ha(
        {"deployment": True}, str(tmp_path)
    )


def test_k8s_bootstrap_token_ttl_pattern():
    """ORCH_UT_105: k8s_bootstrap_token_ttl regex accepts valid Go durations and rejects invalid ones."""
    schema_path = (
        ORCHESTRATOR_ROOT
        / "plugins/module_utils/orchestrator_validation/schema/omnia_config.json"
    )
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    pattern = schema["definitions"]["serviceK8sCluster"]["properties"]["k8s_bootstrap_token_ttl"]["pattern"]

    valid = ["1h", "2h", "3h", "24h", "100h", "30m", "45s", "1h30m", "1h30m10s", "2h0m0s", "1m30s"]
    for value in valid:
        assert re.match(pattern, value), f"Expected {value!r} to be accepted"

    invalid = ["0", "", "2H", "-1h", "1d", "2hours", "abc", "1h 30m", "h", "1H30M", "1h30M", "m"]
    for value in invalid:
        assert not re.match(pattern, value), f"Expected {value!r} to be rejected"


def _write_two_subnet_inputs(tmp_path, rows):
    header = (
        "FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,"
        "HOSTNAME,ADMIN_MAC,ADMIN_IP,BMC_MAC,BMC_IP,IB_NIC_NAME,IB_IPV4,IB_IPV6\n"
    )
    body = "".join(
        f"{group},grp0,tag-{index},,node-{index},00:11:22:33:44:{index:02d},"
        f"{ip},00:11:22:33:55:{index:02d},192.0.2.{200 + index},,,\n"
        for index, (group, ip) in enumerate(rows, start=1)
    )
    (tmp_path / "pxe_mapping_file.csv").write_text(header + body, encoding="utf-8")
    (tmp_path / "orchestrator_config.yml").write_text(
        "pxe_mapping_file_path: ''\n", encoding="utf-8"
    )
    speakers = "".join(f'    - {{node: "{ip}", bgp_id: "{ip}"}}\n' for _, ip in rows)
    (tmp_path / "network_spec.yml").write_text(
        "Networks:\n"
        "  - admin_network:\n"
        "      subnet: 192.0.2.0\n"
        "      netmask_bits: '24'\n"
        "      router: 192.0.2.254\n"
        "      primary_oim_admin_ip: 192.0.2.1\n"
        "      primary_oim_bmc_ip: ''\n"
        "      dynamic_range: 192.0.2.100-192.0.2.150\n"
        "      additional_subnets:\n"
        "        - subnet: 198.51.100.0\n"
        "          netmask_bits: '24'\n"
        "          router: 198.51.100.1\n"
        "          dynamic_range: 198.51.100.100-198.51.100.150\n"
        "k8s_bgp:\n  my_asn: 64513\n  peer_asn: 65000\n  speakers:\n" + speakers,
        encoding="utf-8",
    )


def test_api_endpoint_mode_follows_node_subnets_and_flat_keeps_vip(tmp_path):
    """ORCH_UT_390: one control-plane subnet keeps the VIP path; several select HAProxy."""
    control_plane = "service_kube_control_plane_rhel_10_2_x86_64"
    worker = "service_kube_node_rhel_10_2_x86_64"
    networks = [
        k8s_ha_validator.ipaddress.ip_network("192.0.2.0/24"),
        k8s_ha_validator.ipaddress.ip_network("198.51.100.0/24"),
    ]
    flat = [
        {"FUNCTIONAL_GROUP_NAME": control_plane, "ADMIN_IP": "192.0.2.10"},
        {"FUNCTIONAL_GROUP_NAME": worker, "ADMIN_IP": "192.0.2.11"},
    ]
    workers_elsewhere = flat + [{"FUNCTIONAL_GROUP_NAME": worker, "ADMIN_IP": "198.51.100.11"}]
    split = flat + [{"FUNCTIONAL_GROUP_NAME": control_plane, "ADMIN_IP": "198.51.100.10"}]
    assert k8s_ha_validator.resolve_api_endpoint_mode(flat, networks) == "vip"
    assert k8s_ha_validator.resolve_api_endpoint_mode(workers_elsewhere, networks) == "vip"
    assert k8s_ha_validator.resolve_api_endpoint_mode(split, networks) == "haproxy"

    _write_two_subnet_inputs(
        tmp_path, [(control_plane, "192.0.2.10"), (worker, "192.0.2.11")]
    )
    flat_errors = k8s_ha_validator.validate_deployed_cluster_ha(
        {"deployment": True}, str(tmp_path)
    )
    assert any("enable_k8s_ha" in error for error in flat_errors)


def test_multi_subnet_does_not_require_vip(tmp_path):
    """ORCH_UT_391: HAProxy mode needs no VIP; nodes must still sit in declared subnets."""
    control_plane = "service_kube_control_plane_rhel_10_2_x86_64"
    worker = "service_kube_node_rhel_10_2_x86_64"
    _write_two_subnet_inputs(
        tmp_path, [(control_plane, "192.0.2.10"), (control_plane, "198.51.100.10")]
    )
    assert not k8s_ha_validator.validate_deployed_cluster_ha(
        {"deployment": True, "enable_k8s_ha": True}, str(tmp_path)
    )

    _write_two_subnet_inputs(
        tmp_path,
        [
            (control_plane, "192.0.2.10"),
            (control_plane, "198.51.100.10"),
            (worker, "203.0.113.5"),
        ],
    )
    errors = k8s_ha_validator.validate_deployed_cluster_ha(
        {"deployment": True, "enable_k8s_ha": True}, str(tmp_path)
    )
    assert any("203.0.113.5" in error for error in errors)


def test_multi_subnet_without_control_plane_is_rejected(tmp_path):
    """ORCH_UT_409 (TC-UT-011): Multi-subnet nodes without a control plane leave no backend."""
    worker = "service_kube_node_rhel_10_2_x86_64"
    _write_two_subnet_inputs(
        tmp_path, [(worker, "192.0.2.11"), (worker, "198.51.100.11")]
    )
    errors = k8s_ha_validator.validate_deployed_cluster_ha(
        {"deployment": True, "enable_k8s_ha": True}, str(tmp_path)
    )
    assert k8s_ha_validator.msg.HA_CONTROL_PLANE_REQUIRED_MSG in errors


def test_multi_subnet_with_enable_k8s_ha_false_is_rejected(tmp_path):
    """ORCH_UT_509: enable_k8s_ha: false on a multi-subnet cluster must error immediately.

    A multi-subnet cluster selects HAProxy mode for the Kubernetes API endpoint.
    Setting enable_k8s_ha: false conflicts with this requirement because HAProxy
    routing requires HA to be enabled.  Validation must reject the configuration
    before attempting BGP or placement checks.
    """
    control_plane = "service_kube_control_plane_rhel_10_2_x86_64"
    worker = "service_kube_node_rhel_10_2_x86_64"
    _write_two_subnet_inputs(
        tmp_path,
        [
            (control_plane, "192.0.2.10"),
            (control_plane, "198.51.100.10"),
            (worker, "198.51.100.11"),
        ],
    )
    errors = k8s_ha_validator.validate_deployed_cluster_ha(
        {"deployment": True, "enable_k8s_ha": False}, str(tmp_path)
    )
    assert errors, "Expected validation to fail but it passed"
    assert any("enable_k8s_ha" in e for e in errors), (
        f"Expected error naming enable_k8s_ha; got: {errors}"
    )
    assert any("multi-subnet" in e for e in errors), (
        f"Expected error mentioning multi-subnet; got: {errors}"
    )
    assert any("true" in e for e in errors), (
        f"Expected error saying 'true' is required; got: {errors}"
    )


def test_multi_subnet_with_enable_k8s_ha_true_is_accepted(tmp_path):
    """ORCH_UT_510: enable_k8s_ha: true on a multi-subnet cluster passes the HA gate.

    With enable_k8s_ha: true the multi-subnet guard is satisfied.  The remaining
    checks (BGP, node placement) continue normally and the cluster is valid when
    all other inputs are correct.
    """
    control_plane = "service_kube_control_plane_rhel_10_2_x86_64"
    worker = "service_kube_node_rhel_10_2_x86_64"
    _write_two_subnet_inputs(
        tmp_path,
        [
            (control_plane, "192.0.2.10"),
            (control_plane, "198.51.100.10"),
            (worker, "198.51.100.11"),
        ],
    )
    errors = k8s_ha_validator.validate_deployed_cluster_ha(
        {"deployment": True, "enable_k8s_ha": True}, str(tmp_path)
    )
    assert not errors, f"Expected no errors but got: {errors}"


def test_multi_subnet_with_enable_k8s_ha_absent_is_rejected(tmp_path):
    """ORCH_UT_511: enable_k8s_ha absent on a multi-subnet cluster must error.

    enable_k8s_ha is mandatory and must be a boolean.  For a multi-subnet cluster
    it must specifically be true.  When the field is entirely missing (None),
    validation must fail with the same error as an explicit False — the operator
    must set enable_k8s_ha: true to proceed.
    """
    control_plane = "service_kube_control_plane_rhel_10_2_x86_64"
    worker = "service_kube_node_rhel_10_2_x86_64"
    _write_two_subnet_inputs(
        tmp_path,
        [
            (control_plane, "192.0.2.10"),
            (control_plane, "198.51.100.10"),
            (worker, "198.51.100.11"),
        ],
    )
    errors = k8s_ha_validator.validate_deployed_cluster_ha(
        {"deployment": True}, str(tmp_path)
    )
    assert errors, "Expected validation to fail when enable_k8s_ha is absent"
    assert any("enable_k8s_ha" in e for e in errors), (
        f"Expected error naming enable_k8s_ha; got: {errors}"
    )
    assert any("multi-subnet" in e for e in errors), (
        f"Expected error mentioning multi-subnet; got: {errors}"
    )
