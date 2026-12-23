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

import jinja2
import yaml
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
    speakers = "".join(f"    - {ip}\n" for _, ip in rows)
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


def _setup_k8s_ha_project(
    tmp_path,
    additional_subnets=None,
    ipv6_subnet="fd00:192:2::",
    ipv6_netmask_bits="64",
):
    _write_mapping(tmp_path / "pxe_mapping_file.csv", "service_kube_control_plane_rhel_10_0_x86_64")
    (tmp_path / "orchestrator_config.yml").write_text("pxe_mapping_file_path: ''\n", encoding="utf-8")
    sub = (
        f"\n      additional_subnets:\n        - subnet: {additional_subnets}\n          netmask_bits: '24'\n"
        if additional_subnets
        else "\n      additional_subnets: []\n"
    )
    v6 = (
        f"\n      admin_addr_mode: dual-stack\n      ipv6_subnet: '{ipv6_subnet}'\n      ipv6_netmask_bits: '{ipv6_netmask_bits}'\n"
        if ipv6_subnet and ipv6_netmask_bits
        else ""
    )
    (tmp_path / "network_spec.yml").write_text(
        "Networks:\n  - admin_network:\n      subnet: 192.0.2.0\n      netmask_bits: '24'\n"
        f"      primary_oim_admin_ip: 192.0.2.1\n      primary_oim_bmc_ip: ''\n      dynamic_range: 192.0.2.100-192.0.2.150{sub}{v6}",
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


def test_omnia_schema_accepts_dual_stack_and_hostname_endpoints():
    """ORCH_UT_559: Schema accepts dual-stack CIDRs, VIP pairs, and hostname endpoints."""
    schema = json.loads((ORCHESTRATOR_ROOT / "plugins/module_utils/orchestrator_validation/schema/omnia_config.json").read_text(encoding="utf-8"))
    v = Draft7Validator({"$ref": "#/definitions/serviceK8sCluster", "definitions": schema["definitions"]}, format_checker=FormatChecker())
    b = {"cluster_name": "service", "deployment": True, "k8s_cni": "calico", "pod_external_ip_range": "192.0.2.0/24", "k8s_service_addresses": "10.96.0.0/12,fd00:10::/108", "k8s_pod_network_cidr": "10.244.0.0/16,fd00:244::/64", "nfs_storage_name": "nfs", "k8s_crio_storage_size": "100G", "enable_k8s_ha": True}
    for extra in ({"virtual_ip_address": "192.0.2.20"}, {"virtual_ip_address": "192.0.2.20,fd00:192:2::20"}, {"virtual_ip_address": "k8s-vip.omnia.test"}, {"virtual_ip_address": "192.0.2.20", "k8s_vip_hostname": "k8s-vip.omnia.test"}, {"virtual_ip_address": "192.0.2.20", "pod_external_ip_ranges": [{"name": "default", "auto_assign": True, "addresses": ["192.0.2.100-192.0.2.150", "fd00::/64"]}]}):
        assert not list(v.iter_errors({**b, **extra})), f"Schema rejected {extra}"


def _ha_validate(cluster, path):
    return k8s_ha_validator.validate_deployed_cluster_ha(cluster, str(path))


def _ha_err(cluster, path, pattern):
    return any(pattern in e for e in _ha_validate(cluster, path))


def test_endpoint_validation_and_ipv6_only_rejection(tmp_path, monkeypatch):
    """ORCH_UT_560: VIP validation accepts IPv4, VIP pairs, and hostnames; rejects IPv6-only VIPs."""
    _setup_k8s_ha_project(tmp_path)
    b = {"deployment": True, "enable_k8s_ha": True, "pod_external_ip_range": "192.0.2.30-192.0.2.40"}
    assert not _ha_validate({**b, "virtual_ip_address": "192.0.2.20"}, tmp_path)
    assert not _ha_validate({**b, "virtual_ip_address": "192.0.2.20,fd00:192:2::20"}, tmp_path)
    assert _ha_err({**b, "virtual_ip_address": "fd00:192:2::20"}, tmp_path, "IPv6-only")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('192.0.2.25', 0))])
    assert not _ha_validate({**b, "virtual_ip_address": "k8s-vip.omnia.test"}, tmp_path)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(socket.AF_INET6, socket.SOCK_STREAM, 6, '', ('fd00:192:2::25', 0, 0, 0))])
    assert _ha_err({**b, "virtual_ip_address": "k8s-vip.omnia.test"}, tmp_path, "IPv6-only")


def test_invalid_vip_pairs_rejected(tmp_path):
    """ORCH_UT_561: Rejects invalid VIP pairs (IPv6 first, duplicate family, >2, bad class, out of prefix)."""
    _setup_k8s_ha_project(tmp_path)
    b = {"deployment": True, "enable_k8s_ha": True, "pod_external_ip_range": "192.0.2.30-192.0.2.40"}
    bad = (("fd00:192:2::20,192.0.2.20", "IPv4 address must be first"), ("192.0.2.20,192.0.2.21", "duplicate address family"), ("fd00::1,fd00::2", "invalid VIP pair"), ("192.0.2.20,fd00::1,fd00::2", "must contain exactly two addresses"), ("192.0.2.20,fe80::1", "not a usable unicast address"), ("192.0.2.20,::1", "not a usable unicast address"), ("192.0.2.20,ff02::1", "not a usable unicast address"), ("192.0.2.20,::", "not a usable unicast address"), ("192.0.2.20,::ffff:192.0.2.5", "not a usable unicast address"), ("192.0.2.20,fd00:999::1", "does not sit in any admin network IPv6 prefix"))
    for vip, pat in bad:
        assert _ha_err({**b, "virtual_ip_address": vip}, tmp_path, pat), f"Expected '{pat}' for VIP '{vip}'"
    _setup_k8s_ha_project(tmp_path, ipv6_subnet=None, ipv6_netmask_bits=None)
    assert _ha_err({**b, "virtual_ip_address": "192.0.2.20,fd00:192:2::20"}, tmp_path, "no IPv6 prefix configured")


def test_conflicting_vip_hostname_rejected(tmp_path, monkeypatch):
    """ORCH_UT_562: When virtual_ip_address is a hostname and k8s_vip_hostname conflicts, fail."""
    _setup_k8s_ha_project(tmp_path)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('192.0.2.25', 0))])
    assert _ha_err({"deployment": True, "enable_k8s_ha": True, "pod_external_ip_range": "192.0.2.30-192.0.2.40", "virtual_ip_address": "k8s-api.omnia.test", "k8s_vip_hostname": "different.omnia.test"}, tmp_path, "conflicting with k8s_vip_hostname")


def test_unreachable_endpoint_fails_validation_before_change(tmp_path):
    """ORCH_UT_563: An unreachable endpoint fails before any change."""
    _setup_k8s_ha_project(tmp_path)
    assert _ha_err({"deployment": True, "enable_k8s_ha": True, "pod_external_ip_range": "192.0.2.30-192.0.2.40", "virtual_ip_address": "nonexistent-k8s-vip.mylab.invalid."}, tmp_path, "cannot be resolved")


def test_hostname_endpoint_resolves_both_families(monkeypatch):
    """ORCH_UT_564: When an endpoint resolves to both IPv4 and IPv6, both are returned."""
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('192.0.2.20', 0)), (socket.AF_INET6, socket.SOCK_STREAM, 6, '', ('fd00:192:2::20', 0, 0, 0))])
    ok, resolved = k8s_ha_validator.check_endpoint_reachability("dual-stack-vip.omnia.test")
    assert ok and len(resolved) == 2 and ipaddress.IPv4Address("192.0.2.20") in resolved


def test_dual_stack_cidrs_validation_and_overlap_detection(tmp_path):
    """ORCH_UT_565: omnia_config_validator validates dual-stack CIDRs and detects IPv6 overlap."""
    _setup_k8s_ha_project(tmp_path)
    b = {"cluster_name": "svc", "deployment": True, "k8s_service_addresses": "10.233.0.0/18,fd00:233::/108", "k8s_pod_network_cidr": "10.233.64.0/18,fd00:233:64::/64", "pod_external_ip_range": "192.0.2.200-192.0.2.220"}
    rows = k8s_ha_validator.load_pxe_mapping_rows(str(tmp_path))
    errs: list[str] = []
    omnia_config_validator._validate_k8s_networks([b], str(tmp_path), rows, errs, None)
    assert not errs
    for mod, pat in (({"k8s_pod_network_cidr": "10.233.64.0/18,fd00:233::/64"}, "overlap"), ({"k8s_service_addresses": "fd00:233::/108"}, "invalid"), ({"k8s_service_addresses": "10.233.0.0/18,fd00:233::/64"}, "invalid"), ({"k8s_cni": "flannel"}, "flannel")):
        e: list[str] = []
        omnia_config_validator._validate_k8s_networks([{**b, **mod}], str(tmp_path), rows, e, None)
        assert any(pat in m for m in e), f"Expected '{pat}' for {mod}"


def test_structured_pod_external_ip_ranges_validation(tmp_path):
    """ORCH_UT_566: Validate structured pod_external_ip_ranges pools and auto_assign rules."""
    _setup_k8s_ha_project(tmp_path)
    rows = k8s_ha_validator.load_pxe_mapping_rows(str(tmp_path))
    b = {"cluster_name": "svc", "deployment": True, "k8s_service_addresses": "10.233.0.0/18,fd00:233::/108", "k8s_pod_network_cidr": "10.233.64.0/18,fd00:233:64::/64"}
    pools = [{"name": "pool1", "auto_assign": True, "addresses": ["192.0.2.200-192.0.2.220", "fd00:233:10::/64"]}, {"name": "pool2", "auto_assign": False, "addresses": ["192.0.2.230-192.0.2.240"]}]
    errs: list[str] = []
    omnia_config_validator._validate_k8s_networks([{**b, "pod_external_ip_ranges": pools}], str(tmp_path), rows, errs, None)
    assert not errs
    for pool_cfg, pat in (([{"name": "p", "auto_assign": False, "addresses": ["192.0.2.1-192.0.2.2"]}, {"name": "p", "auto_assign": False, "addresses": ["192.0.2.3-192.0.2.4"]}], "duplicate pool name"), ([{"name": "p1", "auto_assign": True, "addresses": ["192.0.2.1-192.0.2.2"]}, {"name": "p2", "auto_assign": True, "addresses": ["192.0.2.3-192.0.2.4"]}], "multiple auto_assign pools defined for IPv4")):
        e: list[str] = []
        omnia_config_validator._validate_k8s_networks([{**b, "pod_external_ip_ranges": pool_cfg}], str(tmp_path), rows, e, None)
        assert any(pat in m for m in e), f"Expected '{pat}'"


def test_cloud_init_templates_render_declarative_v1beta4_and_tls_probes():
    """ORCH_UT_567: Templates render parseable declarative v1beta4 YAML, super-admin, and TLS probes."""
    tdir = ORCHESTRATOR_ROOT / "roles" / "provision_common" / "templates" / "metadata_svc"
    cp1 = (tdir / "ms-group-service_kube_control_plane_first_x86_64.yaml.j2").read_text(encoding="utf-8")
    cp = (tdir / "ms-group-service_kube_control_plane_x86_64.yaml.j2").read_text(encoding="utf-8")
    wk = (tdir / "ms-group-service_kube_node_x86_64.yaml.j2").read_text(encoding="utf-8")
    assert "apiVersion: kubeadm.k8s.io/v1beta4" in cp1 and 'controlPlaneEndpoint: "{{ cluster_api_hostname }}:6443"' in cp1
    assert "kubeadm init --config /etc/kubernetes/kubeadm-config.yaml" in cp1 and "/etc/kubernetes/super-admin.conf" in cp1
    curl_tls = 'curl -4 -s -o /dev/null -w "%{http_code}" --cacert "$CA_CERT_FILE" "https://{{ cluster_api_hostname }}:6443/livez"'  # gitleaks:allow
    for t in (cp, wk):
        assert curl_tls in t and "apiVersion: kubeadm.k8s.io/v1beta4" in t and 'kubeadm join --config "$LOCAL_PATH"' in t
    ipv4_ref = '{{ "{{" }} ds.meta_data.instance_data.v1.local_ipv4 {{ "}}" }}'
    for t in (cp1, cp, wk):
        for suffix in ("/kubelet", "/kubernetes", "/pod-logs"):
            assert f"{ipv4_ref}{suffix}" in t
    start, end = "cat << 'EOF' > /etc/kubernetes/kubeadm-config.yaml\n", "\n            EOF\n"
    assert start in cp1 and end in cp1
    cfg_tmpl = jinja2.Environment(trim_blocks=True, lstrip_blocks=False).from_string(cp1.split(start)[1].split(end)[0])
    bv = {"service_k8s_version": "v1.35.1", "cluster_api_hostname": "k8s-api.omnia.test", "kube_vip": "192.0.2.20", "k8s_pod_network_cidr": "10.244.0.0/16,fd00:244::/64", "k8s_service_addresses": "10.96.0.0/12,fd00:10::/108", "cluster_domain": "omnia.test"}  # gitleaks:allow

    def _parse(rendered):
        return list(yaml.safe_load_all("\n".join(l[12:] if l.startswith(" " * 12) else l for l in rendered.splitlines())))

    for extra, check in (({}, lambda d: "192.0.2.20" in d[1]["apiServer"]["certSANs"]), ({"k8s_vip_ipv6": "fd00:192:2::20"}, lambda d: "fd00:192:2::20" in d[1]["apiServer"]["certSANs"]), ({"k8s_vip_ipv6": "fd00:192:2::20", "k8s_vip_hostname": "custom-api.omnia.test"}, lambda d: "custom-api.omnia.test" in d[1]["apiServer"]["certSANs"]), ({"k8s_api_endpoint_mode": "haproxy", "k8s_apiserver_lb_port": 16443}, lambda d: d[1]["controlPlaneEndpoint"] == "127.0.0.1:16443")):
        docs = _parse(cfg_tmpl.render(**bv, **extra))
        assert len(docs) == 2 and docs[0]["apiVersion"] == "kubeadm.k8s.io/v1beta4" and check(docs), f"Failed for {extra}"
    # Verify conditional IPv6 node-ip detection uses correct command, dual-stack gate, and exact-match regex
    ipv6_cmd = 'ip -6 -o addr show dev "$ADMIN_NIC" scope global'
    exact_match = '{split($4,a,"/")} a[1]==ip'
    dual_stack_gate = "is_dual_stack = (',' in k8s_service_addresses"
    for t in (cp1, cp, wk):
        assert "ip -6 addr show scope global up" not in t, "Old broken ip -6 addr command still present"
        assert dual_stack_gate in t, "Dual-stack gate (CIDR or VIP) not found"
        assert exact_match in t, "Exact-match regex for admin NIC lookup not found"
    for t in (cp, wk):
        assert ipv6_cmd in t, f"Correct IPv6 addr command not found in join template"
    assert ipv6_cmd in cp1, "Correct IPv6 addr command not found in first CP template"
    # Verify the node-ip block uses {% if is_dual_stack %} not {% if k8s_vip_ipv6 | default('') %}
    for t in (cp1, cp, wk):
        node_ip_block = t[t.find("NODE_IP") : t.find("NODE_IP") + 500] if "NODE_IP" in t else ""
        if node_ip_block and "is_dual_stack" in node_ip_block:
            assert "{% if is_dual_stack %}" in node_ip_block, "Node-ip block doesn't use is_dual_stack gate"
            assert "{% if k8s_vip_ipv6 | default('') %}" not in node_ip_block.replace("{% set is_dual_stack", ""), "Node-ip block still uses VIP-only gate"


def test_hostname_endpoint_resolves_vip_and_sets_cluster_api_hostname(monkeypatch):
    """ORCH_UT_568: resolve_k8s_endpoint filter turns hostname into VIP addresses."""
    from filter import k8s_endpoint
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.20", 0)), (socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("fd00:192:2::20", 0, 0, 0))])
    r = k8s_endpoint.resolve_k8s_endpoint("k8s-vip.omnia.test")
    assert r["kube_vip"] == "192.0.2.20" and r["k8s_vip_ipv6"] == "fd00:192:2::20" and r["cluster_api_hostname"] == "k8s-vip.omnia.test"


def test_ipv6_node_ip_shell_snippet_extracts_address_not_interface():
    """ORCH_UT_570: The IPv6 node-ip shell snippet extracts address, not interface name, and uses exact-match regex."""
    import subprocess
    tdir = ORCHESTRATOR_ROOT / "roles" / "provision_common" / "templates" / "metadata_svc"
    cp1 = (tdir / "ms-group-service_kube_control_plane_first_x86_64.yaml.j2").read_text(encoding="utf-8")
    # Extract the admin NIC lookup command from the template (exact-match regex)
    assert "split($4,a," in cp1 and "a[1]==ip" in cp1, "Exact-match regex not found in template"
    # Test the exact-match regex with sample ip -o addr output
    ip_output = "2: eno8303    inet 172.16.0.11/24 brd 172.16.0.255 scope global eno8303\n2: eno8304    inet 172.16.0.110/24 brd 172.16.0.255 scope global eno8304\n2: eno8305    inet 172.16.0.1/24 brd 172.16.0.255 scope global eno8305"
    # Test that 172.16.0.11 matches eno8303, not eno8305 (which has 172.16.0.1 containing the substring)
    cmd = f'echo "{ip_output}" | awk -v ip="172.16.0.11" \'{{split($4,a,"/")}} a[1]==ip {{print $2; exit}}\''
    result = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, check=True)
    nic = result.stdout.strip()
    assert nic == "eno8303", f"Expected eno8303 for 172.16.0.11, got '{nic}'"
    # Test that 172.16.0.1 matches eno8305, not eno8303 (substring bug with old regex)
    cmd = f'echo "{ip_output}" | awk -v ip="172.16.0.1" \'{{split($4,a,"/")}} a[1]==ip {{print $2; exit}}\''
    result = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, check=True)
    nic = result.stdout.strip()
    assert nic == "eno8305", f"Expected eno8305 for 172.16.0.1, got '{nic}'"
    # Test the IPv6 address extraction pipeline
    ipv6_output = "2: eno8303    inet6 fd00:172:16::11/64 scope global noprefixroute\n2: eno8303    inet6 2001:db8::11/64 scope global temporary"
    cmd = f'echo "{ipv6_output}" | awk \'{{print $4}}\' | cut -d/ -f1 | head -n1'
    result = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, check=True)
    addr = result.stdout.strip()
    assert addr == "fd00:172:16::11", f"Expected fd00:172:16::11, got '{addr}'"


def test_unresolvable_hostname_endpoint_raises_error(monkeypatch):
    """ORCH_UT_569: resolve_k8s_endpoint raises ValueError when hostname cannot be resolved."""
    import pytest
    from filter import k8s_endpoint
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: (_ for _ in ()).throw(socket.gaierror("Name or service not known")))
    with pytest.raises(ValueError, match="could not be resolved to an IPv4 address"):
        k8s_endpoint.resolve_k8s_endpoint("unresolvable-k8s.omnia.invalid")
