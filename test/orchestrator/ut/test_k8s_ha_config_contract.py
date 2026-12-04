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
        "etcd_on_local_disk": False,
        "k8s_cni": "calico",
        "pod_external_ip_range": "192.0.2.0/24",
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
        "pod_external_ip_range": "192.0.2.30-192.0.2.40",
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

    valid = ["0", "1h", "2h", "3h", "24h", "100h", "30m", "45s", "1h30m", "1h30m10s", "2h0m0s", "1m30s"]
    for value in valid:
        assert re.match(pattern, value), f"Expected {value!r} to be accepted"

    invalid = ["", "2H", "-1h", "1d", "2hours", "abc", "1h 30m", "h", "1H30M", "1h30M", "m"]
    for value in invalid:
        assert not re.match(pattern, value), f"Expected {value!r} to be rejected"


def test_omnia_schema_accepts_dual_stack_and_hostname_endpoints():
    """ORCH_UT_106: Schema accepts dual-stack CIDRs, IPv6, and hostname endpoints."""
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
        "etcd_on_local_disk": False,
        "k8s_cni": "calico",
        "pod_external_ip_range": "192.0.2.0/24",
        "k8s_service_addresses": "10.96.0.0/12,fd00:10::/108",
        "k8s_pod_network_cidr": "10.244.0.0/16,fd00:244::/64",
        "nfs_storage_name": "nfs",
        "k8s_crio_storage_size": "100G",
        "enable_k8s_ha": True,
    }

    # Dual-stack CIDRs with IPv4 virtual_ip_address
    assert not list(validator.iter_errors({**base, "virtual_ip_address": "192.0.2.20"}))
    # Dual-stack CIDRs with IPv6 virtual_ip_address
    assert not list(validator.iter_errors({**base, "virtual_ip_address": "2001:db8::1"}))
    # Dual-stack CIDRs with hostname virtual_ip_address
    assert not list(validator.iter_errors({**base, "virtual_ip_address": "k8s-vip.omnia.test"}))
    # Custom hostname for the VIP
    assert not list(
        validator.iter_errors(
            {
                **base,
                "virtual_ip_address": "192.0.2.20",
                "k8s_vip_hostname": "k8s-vip.omnia.test",
            }
        )
    )
    # Dual-stack external IP range
    assert not list(
        validator.iter_errors(
            {
                **base,
                "pod_external_ip_range": "192.0.2.100-192.0.2.150,fd00::100-fd00::150",
                "virtual_ip_address": "192.0.2.20",
            }
        )
    )


def test_single_endpoint_accepts_ipv4_ipv6_and_hostname(tmp_path, monkeypatch):
    """ORCH_UT_107: A single API endpoint field accepts IPv4, IPv6, and resolvable hostnames."""
    import socket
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
    valid_base = {
        "deployment": True,
        "enable_k8s_ha": True,
        "pod_external_ip_range": "192.0.2.30-192.0.2.40",
    }

    # IPv4 endpoint passes
    assert not k8s_ha_validator.validate_deployed_cluster_ha(
        {**valid_base, "virtual_ip_address": "192.0.2.20"}, str(tmp_path)
    )

    # IPv6 endpoint passes
    assert not k8s_ha_validator.validate_deployed_cluster_ha(
        {**valid_base, "virtual_ip_address": "2001:db8::1"}, str(tmp_path)
    )

    # Resolvable hostname endpoint resolving to an IP in control-plane subnet passes
    mock_addrs = [
        (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('192.0.2.25', 0)),
    ]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: mock_addrs)
    assert not k8s_ha_validator.validate_deployed_cluster_ha(
        {**valid_base, "virtual_ip_address": "k8s-vip.omnia.test"}, str(tmp_path)
    )


def test_unreachable_endpoint_fails_validation_before_change(tmp_path):
    """ORCH_UT_108: An unreachable endpoint fails before any change."""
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
    valid_base = {
        "deployment": True,
        "enable_k8s_ha": True,
        "pod_external_ip_range": "192.0.2.30-192.0.2.40",
    }

    # Unresolvable hostname endpoint fails with unreachable error
    errors = k8s_ha_validator.validate_deployed_cluster_ha(
        {**valid_base, "virtual_ip_address": "nonexistent-k8s-vip.mylab.invalid."},
        str(tmp_path),
    )
    assert any("unreachable" in error for error in errors)

    # Unreachable probe via reachability_checker fails
    errors_probe = k8s_ha_validator.validate_deployed_cluster_ha(
        {**valid_base, "virtual_ip_address": "192.0.2.20"},
        str(tmp_path),
        reachability_checker=lambda ep: False,
    )
    assert any("unreachable" in error for error in errors_probe)


def test_hostname_endpoint_resolves_ipv6_first(monkeypatch):
    """ORCH_UT_109: When an endpoint resolves to both IPv4 and IPv6, IPv6 is ordered first."""
    import socket
    import ipaddress

    mock_addrs = [
        (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('192.0.2.20', 0)),
        (socket.AF_INET6, socket.SOCK_STREAM, 6, '', ('2001:db8::20', 0, 0, 0)),
    ]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: mock_addrs)

    reachable, resolved = k8s_ha_validator.check_endpoint_reachability("dual-stack-vip.omnia.test")
    assert reachable is True
    assert len(resolved) == 2
    # First resolved address MUST be IPv6
    assert isinstance(resolved[0], ipaddress.IPv6Address)
    assert str(resolved[0]) == "2001:db8::20"
    # Second resolved address is IPv4
    assert isinstance(resolved[1], ipaddress.IPv4Address)
    assert str(resolved[1]) == "192.0.2.20"


def test_cloud_init_node_identity_is_hostname_based():
    """ORCH_UT_110: Cloud-init templates use local_hostname rather than local_ipv4 for node identity."""
    template_dir = (
        ORCHESTRATOR_ROOT
        / "roles"
        / "provision_common"
        / "templates"
        / "metadata_svc"
    )
    cp_first = (template_dir / "ms-group-service_kube_control_plane_first_x86_64.yaml.j2").read_text(encoding="utf-8")
    cp = (template_dir / "ms-group-service_kube_control_plane_x86_64.yaml.j2").read_text(encoding="utf-8")
    worker = (template_dir / "ms-group-service_kube_node_x86_64.yaml.j2").read_text(encoding="utf-8")

    # --node-name and NODE_NAME use local_hostname
    assert '--node-name {{ "{{" }} ds.meta_data.instance_data.v1.local_hostname {{ "}}" }}' in cp_first
    assert 'NODE_NAME="{{ "{{" }} ds.meta_data.instance_data.v1.local_hostname {{ "}}" }}"' in cp
    assert 'NODE_NAME="{{ "{{" }} ds.meta_data.instance_data.v1.local_hostname {{ "}}" }}"' in worker

    # NFS mount directories use local_hostname
    for text in (cp_first, cp, worker):
        assert '{{ "{{" }} ds.meta_data.instance_data.v1.local_hostname {{ "}}" }}/kubelet' in text
        assert '{{ "{{" }} ds.meta_data.instance_data.v1.local_hostname {{ "}}" }}/kubernetes' in text
        assert '{{ "{{" }} ds.meta_data.instance_data.v1.local_hostname {{ "}}" }}/pod-logs' in text
        # None of the NFS paths should use local_ipv4 anymore
        assert '{{ "{{" }} ds.meta_data.instance_data.v1.local_ipv4 {{ "}}" }}/kubelet' not in text
        assert '{{ "{{" }} ds.meta_data.instance_data.v1.local_ipv4 {{ "}}" }}/kubernetes' not in text

    # KCM_POD uses local_hostname
    assert 'KCM_POD="kube-controller-manager-{{ "{{" }} ds.meta_data.instance_data.v1.local_hostname {{ "}}" }}"' in cp


def test_custom_vip_hostname_validation(tmp_path):
    """ORCH_UT_111: Custom VIP hostname input is validated for form and reachability."""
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
    valid_base = {
        "deployment": True,
        "enable_k8s_ha": True,
        "virtual_ip_address": "192.0.2.20",
        "pod_external_ip_range": "192.0.2.30-192.0.2.40",
    }

    # Invalid custom hostname format fails
    errors_invalid = k8s_ha_validator.validate_deployed_cluster_ha(
        {**valid_base, "k8s_vip_hostname": "invalid@hostname"},
        str(tmp_path),
    )
    assert any("not a valid hostname" in error for error in errors_invalid)

    # Unreachable custom hostname fails
    errors_unreachable = k8s_ha_validator.validate_deployed_cluster_ha(
        {**valid_base, "k8s_vip_hostname": "nonexistent-vip.mylab.invalid."},
        str(tmp_path),
    )
    assert any("unreachable" in error for error in errors_unreachable)


def test_dual_stack_cidrs_validation_and_overlap_detection(tmp_path):
    """ORCH_UT_112: omnia_config_validator validates dual-stack CIDRs and detects IPv6 overlap."""
    from module_utils.orchestrator_validation.validators import omnia_config_validator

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
    mapping = tmp_path / "pxe_mapping_file.csv"
    _write_mapping(mapping, "service_kube_control_plane_rhel_10_0_x86_64")
    (tmp_path / "orchestrator_config.yml").write_text(
        "pxe_mapping_file_path: ''\n", encoding="utf-8"
    )

    valid_cluster = {
        "cluster_name": "service_cluster",
        "deployment": True,
        "k8s_service_addresses": "10.233.0.0/18,fd00:233::/108",
        "k8s_pod_network_cidr": "10.233.64.0/18,fd00:233:64::/64",
        "pod_external_ip_range": "192.0.2.200-192.0.2.220",
    }
    errors = []
    mapping_rows = k8s_ha_validator.load_pxe_mapping_rows(str(tmp_path))
    omnia_config_validator._validate_k8s_networks(
        [valid_cluster], str(tmp_path), mapping_rows, errors, None
    )
    assert errors == []

    # Overlapping IPv6 CIDRs are rejected
    overlapping_cluster = {
        **valid_cluster,
        "k8s_pod_network_cidr": "10.233.64.0/18,fd00:233::/64",  # overlaps fd00:233::/108
    }
    errors_overlap = []
    omnia_config_validator._validate_k8s_networks(
        [overlapping_cluster], str(tmp_path), mapping_rows, errors_overlap, None
    )
    assert any("overlap" in error for error in errors_overlap)


def test_k8s_ha_vip_collision_and_subnet_errors(tmp_path):
    """ORCH_UT_113: Validate VIP collisions (OIM, DHCP, external pool) and subnet boundaries."""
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
        "      additional_subnets:\n"
        "        - subnet: 192.0.3.0\n"
        "          netmask_bits: '24'\n"
        "          dynamic_range: 192.0.3.100-192.0.3.150\n",
        encoding="utf-8",
    )
    valid_base = {
        "deployment": True,
        "enable_k8s_ha": True,
        "pod_external_ip_range": "192.0.2.30-192.0.2.40",
    }

    # 1. Collision with OIM address
    errors = k8s_ha_validator.validate_deployed_cluster_ha(
        {**valid_base, "virtual_ip_address": "192.0.2.1"}, str(tmp_path)
    )
    assert any("primary_oim_admin_ip" in error for error in errors)

    # 2. Collision with DHCP pool
    errors = k8s_ha_validator.validate_deployed_cluster_ha(
        {**valid_base, "virtual_ip_address": "192.0.2.120"}, str(tmp_path)
    )
    assert any("DHCP" in error for error in errors)

    # 3. Collision with external pool
    errors = k8s_ha_validator.validate_deployed_cluster_ha(
        {**valid_base, "virtual_ip_address": "192.0.2.35"}, str(tmp_path)
    )
    assert any("pod_external_ip_range" in error for error in errors)

    # 4. VIP outside control plane subnet
    errors = k8s_ha_validator.validate_deployed_cluster_ha(
        {**valid_base, "virtual_ip_address": "10.0.0.1"}, str(tmp_path)
    )
    assert any("control-plane subnet" in error for error in errors)

    # 5. External pool outside control plane subnet
    errors = k8s_ha_validator.validate_deployed_cluster_ha(
        {**valid_base, "virtual_ip_address": "192.0.2.20", "pod_external_ip_range": "10.0.0.1-10.0.0.10"},
        str(tmp_path),
    )
    assert any("pod_external_ip_range" in error and "control-plane subnet" in error for error in errors)

    # 6. Invalid endpoint form
    errors = k8s_ha_validator.validate_deployed_cluster_ha(
        {**valid_base, "virtual_ip_address": "invalid@format!"}, str(tmp_path)
    )
    assert any("not a valid endpoint" in error for error in errors)

    # 7. cluster_api_endpoint alias
    assert not k8s_ha_validator.validate_deployed_cluster_ha(
        {"deployment": True, "enable_k8s_ha": True, "cluster_api_endpoint": "192.0.2.20", "pod_external_ip_range": "192.0.2.30-192.0.2.40"},
        str(tmp_path),
    )


def test_k8s_ha_control_plane_resolution_errors(tmp_path):
    """ORCH_UT_114: Errors when control plane nodes are missing, unresolved, or split across subnets."""
    mapping = tmp_path / "pxe_mapping_file.csv"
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
        "      additional_subnets:\n"
        "        - subnet: 192.0.3.0\n"
        "          netmask_bits: '24'\n",
        encoding="utf-8",
    )
    valid_base = {
        "deployment": True,
        "enable_k8s_ha": True,
        "virtual_ip_address": "192.0.2.20",
        "pod_external_ip_range": "192.0.2.30-192.0.2.40",
    }

    # 1. No control plane nodes in mapping
    mapping.write_text(
        "FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,HOSTNAME,ADMIN_MAC,ADMIN_IP,BMC_MAC,BMC_IP,IB_NIC_NAME,IB_IPV4,IB_IPV6\n"
        "service_kube_node_rhel_10_0_x86_64,grp,tag,,node,00:11:22:33:44:55,192.0.2.10,00:11:22:33:44:66,192.0.2.11,,,\n",
        encoding="utf-8",
    )
    errors = k8s_ha_validator.validate_deployed_cluster_ha(valid_base, str(tmp_path))
    assert any("service_kube_control_plane" in error for error in errors)

    # 2. Control plane node with unresolved IP (outside any admin subnet)
    mapping.write_text(
        "FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,HOSTNAME,ADMIN_MAC,ADMIN_IP,BMC_MAC,BMC_IP,IB_NIC_NAME,IB_IPV4,IB_IPV6\n"
        "service_kube_control_plane_rhel_10_0_x86_64,grp,tag,,node,00:11:22:33:44:55,10.99.99.99,00:11:22:33:44:66,192.0.2.11,,,\n",
        encoding="utf-8",
    )
    errors = k8s_ha_validator.validate_deployed_cluster_ha(valid_base, str(tmp_path))
    assert any("admin subnet" in error.lower() for error in errors)

    # 3. Control plane nodes split across multiple admin subnets
    mapping.write_text(
        "FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,HOSTNAME,ADMIN_MAC,ADMIN_IP,BMC_MAC,BMC_IP,IB_NIC_NAME,IB_IPV4,IB_IPV6\n"
        "service_kube_control_plane_first_rhel_10_0_x86_64,grp,tag1,,node1,00:11:22:33:44:51,192.0.2.10,00:11:22:33:44:61,192.0.2.11,,,\n"
        "service_kube_control_plane_rhel_10_0_x86_64,grp,tag2,,node2,00:11:22:33:44:52,192.0.3.10,00:11:22:33:44:62,192.0.3.11,,,\n",
        encoding="utf-8",
    )
    errors = k8s_ha_validator.validate_deployed_cluster_ha(valid_base, str(tmp_path))
    assert any("multiple" in error.lower() or "share one admin subnet" in error.lower() for error in errors)


def test_k8s_ha_validator_edge_cases(tmp_path):
    """ORCH_UT_115: Edge cases: non-dict cluster, invalid hostname syntax, reachability checkers."""
    assert k8s_ha_validator.validate_deployed_cluster_ha(None, str(tmp_path)) == []
    assert k8s_ha_validator.validate_deployed_cluster_ha("string", str(tmp_path)) == []
    reachable, ips = k8s_ha_validator.check_endpoint_reachability("invalid!chars!host")
    assert reachable is False
    assert ips == []
    reachable2, _ = k8s_ha_validator.check_endpoint_reachability("host.domain", reachability_checker=lambda h: False)
    assert reachable2 is False




