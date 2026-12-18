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

# pylint: disable=line-too-long,protected-access,import-outside-toplevel,multiple-imports,wrong-import-position

"""Contracts for Kubernetes HA fields on the deployed service_k8s_cluster entry."""

import ipaddress
import json
import re
import socket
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
    omnia_config_validator,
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


def _setup_k8s_ha_project(tmp_path, additional_subnets=None):
    _write_mapping(tmp_path / "pxe_mapping_file.csv", "service_kube_control_plane_rhel_10_0_x86_64")
    (tmp_path / "orchestrator_config.yml").write_text("pxe_mapping_file_path: ''\n", encoding="utf-8")
    sub = (
        f"\n      additional_subnets:\n        - subnet: {additional_subnets}\n          netmask_bits: '24'\n"
        if additional_subnets
        else "\n      additional_subnets: []\n"
    )
    (tmp_path / "network_spec.yml").write_text(
        "Networks:\n  - admin_network:\n      subnet: 192.0.2.0\n      netmask_bits: '24'\n"
        f"      primary_oim_admin_ip: 192.0.2.1\n      primary_oim_bmc_ip: ''\n      dynamic_range: 192.0.2.100-192.0.2.150{sub}",
        encoding="utf-8",
    )


def test_omnia_schema_accepts_dual_stack_and_hostname_endpoints():
    """ORCH_UT_106: Schema accepts dual-stack CIDRs, VIP pairs, and hostname endpoints."""
    schema_path = ORCHESTRATOR_ROOT / "plugins/module_utils/orchestrator_validation/schema/omnia_config.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = Draft7Validator({"$ref": "#/definitions/serviceK8sCluster", "definitions": schema["definitions"]}, format_checker=FormatChecker())
    base = {
        "cluster_name": "service", "deployment": True, "k8s_cni": "calico", "pod_external_ip_range": "192.0.2.0/24",
        "k8s_service_addresses": "10.96.0.0/12,fd00:10::/108", "k8s_pod_network_cidr": "10.244.0.0/16,fd00:244::/64",
        "nfs_storage_name": "nfs", "k8s_crio_storage_size": "100G", "enable_k8s_ha": True,
    }
    assert not list(validator.iter_errors({**base, "virtual_ip_address": "192.0.2.20"}))
    assert not list(validator.iter_errors({**base, "virtual_ip_address": "192.0.2.20,fd00:192:2::20"}))
    assert not list(validator.iter_errors({**base, "virtual_ip_address": "k8s-vip.omnia.test"}))
    assert not list(validator.iter_errors({**base, "virtual_ip_address": "192.0.2.20", "k8s_vip_hostname": "k8s-vip.omnia.test"}))
    assert not list(validator.iter_errors({**base, "virtual_ip_address": "192.0.2.20", "pod_external_ip_ranges": [{"name": "default", "auto_assign": True, "addresses": ["192.0.2.100-192.0.2.150", "fd00::/64"]}]}))


def test_endpoint_validation_and_ipv6_only_rejection(tmp_path, monkeypatch):
    """ORCH_UT_107: VIP validation accepts IPv4, VIP pairs, and hostnames; rejects IPv6-only VIPs."""
    _setup_k8s_ha_project(tmp_path)
    base = {"deployment": True, "enable_k8s_ha": True, "pod_external_ip_range": "192.0.2.30-192.0.2.40"}
    assert not k8s_ha_validator.validate_deployed_cluster_ha({**base, "virtual_ip_address": "192.0.2.20"}, str(tmp_path))
    assert not k8s_ha_validator.validate_deployed_cluster_ha({**base, "virtual_ip_address": "192.0.2.20,fd00:192:2::20"}, str(tmp_path))
    err_v6 = k8s_ha_validator.validate_deployed_cluster_ha({**base, "virtual_ip_address": "fd00:192:2::20"}, str(tmp_path))
    assert any("IPv6-only" in e for e in err_v6)

    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('192.0.2.25', 0))])
    assert not k8s_ha_validator.validate_deployed_cluster_ha({**base, "virtual_ip_address": "k8s-vip.omnia.test"}, str(tmp_path))

    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(socket.AF_INET6, socket.SOCK_STREAM, 6, '', ('fd00:192:2::25', 0, 0, 0))])
    assert any("IPv6-only" in e for e in k8s_ha_validator.validate_deployed_cluster_ha({**base, "virtual_ip_address": "k8s-vip.omnia.test"}, str(tmp_path)))


def test_invalid_vip_pairs_rejected(tmp_path):
    """ORCH_UT_108: Rejects invalid VIP pairs (IPv6 first, duplicate family, >2 addresses)."""
    _setup_k8s_ha_project(tmp_path)
    base = {"deployment": True, "enable_k8s_ha": True, "pod_external_ip_range": "192.0.2.30-192.0.2.40"}
    assert any("IPv4 address must be first" in e for e in k8s_ha_validator.validate_deployed_cluster_ha({**base, "virtual_ip_address": "fd00:192:2::20,192.0.2.20"}, str(tmp_path)))
    assert any("duplicate address family" in e for e in k8s_ha_validator.validate_deployed_cluster_ha({**base, "virtual_ip_address": "192.0.2.20,192.0.2.21"}, str(tmp_path)))
    assert any("invalid VIP pair" in e for e in k8s_ha_validator.validate_deployed_cluster_ha({**base, "virtual_ip_address": "fd00::1,fd00::2"}, str(tmp_path)))
    assert any("must contain exactly two addresses" in e for e in k8s_ha_validator.validate_deployed_cluster_ha({**base, "virtual_ip_address": "192.0.2.20,fd00::1,fd00::2"}, str(tmp_path)))


def test_conflicting_vip_hostname_rejected(tmp_path, monkeypatch):
    """ORCH_UT_109: When virtual_ip_address is a hostname and k8s_vip_hostname conflicts, fail."""
    _setup_k8s_ha_project(tmp_path)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('192.0.2.25', 0))])
    base = {"deployment": True, "enable_k8s_ha": True, "pod_external_ip_range": "192.0.2.30-192.0.2.40", "virtual_ip_address": "k8s-api.omnia.test", "k8s_vip_hostname": "different.omnia.test"}
    assert any("conflicting with k8s_vip_hostname" in e for e in k8s_ha_validator.validate_deployed_cluster_ha(base, str(tmp_path)))


def test_unreachable_endpoint_fails_validation_before_change(tmp_path):
    """ORCH_UT_110: An unreachable endpoint fails before any change."""
    _setup_k8s_ha_project(tmp_path)
    base = {"deployment": True, "enable_k8s_ha": True, "pod_external_ip_range": "192.0.2.30-192.0.2.40"}
    assert any("cannot be resolved" in e for e in k8s_ha_validator.validate_deployed_cluster_ha({**base, "virtual_ip_address": "nonexistent-k8s-vip.mylab.invalid."}, str(tmp_path)))


def test_hostname_endpoint_resolves_both_families(monkeypatch):
    """ORCH_UT_111: When an endpoint resolves to both IPv4 and IPv6, both are returned."""
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('192.0.2.20', 0)), (socket.AF_INET6, socket.SOCK_STREAM, 6, '', ('fd00:192:2::20', 0, 0, 0))])
    reachable, resolved = k8s_ha_validator.check_endpoint_reachability("dual-stack-vip.omnia.test")
    assert reachable is True and len(resolved) == 2 and ipaddress.IPv4Address("192.0.2.20") in resolved and ipaddress.IPv6Address("fd00:192:2::20") in resolved


def test_dual_stack_cidrs_validation_and_overlap_detection(tmp_path):
    """ORCH_UT_112: omnia_config_validator validates dual-stack CIDRs and detects IPv6 overlap."""
    _setup_k8s_ha_project(tmp_path)
    base = {"cluster_name": "service_cluster", "deployment": True, "k8s_service_addresses": "10.233.0.0/18,fd00:233::/108", "k8s_pod_network_cidr": "10.233.64.0/18,fd00:233:64::/64", "pod_external_ip_range": "192.0.2.200-192.0.2.220"}
    rows = k8s_ha_validator.load_pxe_mapping_rows(str(tmp_path))
    errs: list[str] = []
    omnia_config_validator._validate_k8s_networks([base], str(tmp_path), rows, errs, None)
    assert not errs

    for mod, expected in (
        ({"k8s_pod_network_cidr": "10.233.64.0/18,fd00:233::/64"}, "overlap"),
        ({"k8s_service_addresses": "fd00:233::/108"}, "invalid"),
        ({"k8s_service_addresses": "10.233.0.0/18,fd00:233::/64"}, "invalid"),
        ({"k8s_cni": "flannel"}, "flannel"),
    ):
        e: list[str] = []
        omnia_config_validator._validate_k8s_networks([{**base, **mod}], str(tmp_path), rows, e, None)
        assert any(expected in msg for msg in e)


def test_structured_pod_external_ip_ranges_validation(tmp_path):
    """ORCH_UT_113: Validate structured pod_external_ip_ranges pools and auto_assign rules."""
    _setup_k8s_ha_project(tmp_path)
    rows = k8s_ha_validator.load_pxe_mapping_rows(str(tmp_path))
    base = {"cluster_name": "service_cluster", "deployment": True, "k8s_service_addresses": "10.233.0.0/18,fd00:233::/108", "k8s_pod_network_cidr": "10.233.64.0/18,fd00:233:64::/64"}
    pools = [{"name": "pool1", "auto_assign": True, "addresses": ["192.0.2.200-192.0.2.220", "fd00:233:10::/64"]}, {"name": "pool2", "auto_assign": False, "addresses": ["192.0.2.230-192.0.2.240"]}]
    errs: list[str] = []
    omnia_config_validator._validate_k8s_networks([{**base, "pod_external_ip_ranges": pools}], str(tmp_path), rows, errs, None)
    assert not errs

    e_dup: list[str] = []
    omnia_config_validator._validate_k8s_networks([{**base, "pod_external_ip_ranges": [{"name": "p", "auto_assign": False, "addresses": ["192.0.2.1-192.0.2.2"]}, {"name": "p", "auto_assign": False, "addresses": ["192.0.2.3-192.0.2.4"]}]}], str(tmp_path), rows, e_dup, None)
    assert any("duplicate pool name" in m for m in e_dup)

    e_multi: list[str] = []
    omnia_config_validator._validate_k8s_networks([{**base, "pod_external_ip_ranges": [{"name": "p1", "auto_assign": True, "addresses": ["192.0.2.1-192.0.2.2"]}, {"name": "p2", "auto_assign": True, "addresses": ["192.0.2.3-192.0.2.4"]}]}], str(tmp_path), rows, e_multi, None)
    assert any("multiple auto_assign pools defined for IPv4" in m for m in e_multi)


def test_cloud_init_templates_render_declarative_v1beta4_and_tls_probes():
    """ORCH_UT_114: Templates contain declarative v1beta4 kubeadm configs, super-admin, and TLS probes."""
    tdir = ORCHESTRATOR_ROOT / "roles" / "provision_common" / "templates" / "metadata_svc"
    cp_first = (tdir / "ms-group-service_kube_control_plane_first_x86_64.yaml.j2").read_text(encoding="utf-8")
    cp = (tdir / "ms-group-service_kube_control_plane_x86_64.yaml.j2").read_text(encoding="utf-8")
    worker = (tdir / "ms-group-service_kube_node_x86_64.yaml.j2").read_text(encoding="utf-8")

    assert "apiVersion: kubeadm.k8s.io/v1beta4" in cp_first and "controlPlaneEndpoint: \"{{ cluster_api_hostname }}:6443\"" in cp_first
    assert "kubeadm init --config /etc/kubernetes/kubeadm-config.yaml" in cp_first and "/etc/kubernetes/super-admin.conf" in cp_first
    assert "cp -f /etc/kubernetes/pki/ca.crt {{ k8s_client_mount_path }}/ca.crt" in cp_first
    assert "curl -4 -s -o /dev/null -w \"%{http_code}\" --cacert \"$CA_CERT_FILE\" \"https://{{ cluster_api_hostname }}:6443/livez\"" in cp
    assert "apiVersion: kubeadm.k8s.io/v1beta4" in cp and "kubeadm join --config /etc/kubernetes/kubeadm-join-config.yaml" in cp
    assert "curl -4 -s -o /dev/null -w \"%{http_code}\" --cacert \"$CA_CERT_FILE\" \"https://{{ cluster_api_hostname }}:6443/livez\"" in worker
    assert "apiVersion: kubeadm.k8s.io/v1beta4" in worker and "kubeadm join --config /etc/kubernetes/kubeadm-join-config.yaml" in worker

    for text in (cp_first, cp, worker):
        assert '{{ "{{" }} ds.meta_data.instance_data.v1.local_ipv4 {{ "}}" }}/kubelet' in text
        assert '{{ "{{" }} ds.meta_data.instance_data.v1.local_ipv4 {{ "}}" }}/kubernetes' in text
        assert '{{ "{{" }} ds.meta_data.instance_data.v1.local_ipv4 {{ "}}" }}/pod-logs' in text
