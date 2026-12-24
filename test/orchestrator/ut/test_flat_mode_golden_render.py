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

"""Golden-output checks that the flat (single control-plane subnet) render is unchanged.

ER-ORCH-012 FR-4 / AC-006: when all control-plane nodes are in one subnet, the kube-vip
configuration, the ``L2Advertisement`` and the node naming are the same as before the ER, and no
HAProxy or BGP resource is rendered. The fixtures in ``fixtures/flat_mode`` were rendered from
``main`` before any ER-ORCH-012 change (see the README next to them). The templates are rendered
without a cluster, with fixed inputs.
"""

import difflib
import shlex
from pathlib import Path
from typing import Any

import pytest
import yaml
from jinja2 import Environment, FileSystemLoader, StrictUndefined

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATES = REPO_ROOT / "src" / "orchestrator" / "roles" / "provision_common" / "templates"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "flat_mode"

FIRST_CP = "ms-group-service_kube_control_plane_first_x86_64.yaml.j2"
OTHER_CP = "ms-group-service_kube_control_plane_x86_64.yaml.j2"
WORKER = "ms-group-service_kube_node_x86_64.yaml.j2"
VIP = "10.40.2.10"
POOL = "10.40.2.201-10.40.2.220"
NODE_IP_EXPRESSION = "{{ ds.meta_data.instance_data.v1.local_ipv4 }}"
MULTI_SUBNET_MARKERS = (
    "haproxy",
    "16443",
    "bgp",
    "frr",
    "speaker",
    "omnia.dell.com",
    "k8s-apiserver-lb",
    "k8s-label-nodes",
    "metallb-bgp-sync",
)


def _ansible_bool(value: Any) -> bool:
    """Mirror Ansible's bool filter, which plain Jinja2 does not have."""
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "yes", "1", "on")


def _environment() -> Environment:
    environment = Environment(
        loader=FileSystemLoader(str(TEMPLATES)),
        undefined=StrictUndefined,
        keep_trailing_newline=True,
        trim_blocks=True,
    )
    environment.filters["bool"] = _ansible_bool
    environment.filters["quote"] = lambda value: shlex.quote(str(value))
    # Sub-templates pulled in with lookup() are not part of the flat contract; keep a marker so a
    # call that should not happen in flat mode is visible in the output.
    environment.globals["lookup"] = lambda kind, name: f"<<{kind}:{name}>>"
    return environment


def _variables(**overrides: Any) -> dict[str, Any]:
    """Return fixed flat-mode inputs: three control planes in one subnet and a VIP."""
    group = "service_kube_control_plane_first_rhel_10_2_x86_64"
    variables: dict[str, Any] = {
        "admin_netmask_bits": "24",
        "admin_nic_ip": "10.40.2.60",
        "calico_cidr": "10.40.0.0/16",
        "calico_package": "calico-v3.31",
        "cluster_boot_ip": "10.40.2.60",
        "cp_first_ip_list": ["10.40.2.113"],
        "cp_ip_list": ["10.40.2.113", "10.40.2.123", "10.40.2.117"],
        "worker_ip_list": ["10.40.2.114", "10.40.3.122"],
        "dns": ["10.40.2.1"],
        "dns_enabled": False,
        "domain_name": "omnia.test",
        "etcd_disk_entry": None,
        "etcd_model_arg": "",
        "file_mode_755": "0755",
        "functional_group_name": group,
        "hashed_password_output": {"stdout": "HASH"},
        "helm_version": "3.18.0",
        "hostvars": {
            "localhost": {
                "admin_nic_ip": "10.40.2.60",
                "enable_powerscale_csi": False,
                "catalog_image_refs": {},
            },
            "oim": {"oim_timezone": "UTC"},
        },
        "k8s_api_endpoint_mode": "vip",
        "k8s_apiserver_lb_port": 16443,
        "k8s_bootstrap_token_ttl": "2h",
        "k8s_client_mount_path": "/opt/omnia/k8s_mount",
        "k8s_control_ssh_patterns": "*",
        "k8s_crio_storage_size": "20G",
        "k8s_nfs_custom_mnt_opts": "",
        "k8s_nfs_default_mnt_opts": "nolock,vers=4.2",
        "k8s_nfs_mnt_opts": None,
        "k8s_nfs_server_path": "10.43.3.91:/ifs/k8s",
        "k8s_pip_packages": [],
        "k8s_pod_network_cidr": "10.233.64.0/18",
        "k8s_service_addresses": "10.233.0.0/18",
        "kafka_disk_entry": None,
        "kafka_model_arg": "",
        "kube_proxy_image_ref_file": "/opt/omnia/kube-proxy-image",
        "kube_vip": VIP,
        "kube_vip_image": "ghcr.io/kube-vip/kube-vip:v1.0.0",
        "kubeadm_patch_dir": "/opt/omnia/kubeadm-patches",
        "local_storage": [],
        "metadata_svc_groups_dict": {group: {"powervault_scripts": []}},
        "metallb_frr_package": "metallb-frr-v0.16.2",
        "metallb_package": "metallb-native-v0.16.2",
        "metallb_pools": [{"name": "first-pool", "addresses": [POOL], "auto_assign": True}],
        "multus_package": "multus",
        "nfs_provisioner_image_tag": "v4.0.2",
        "nfs_subdir_external_provisioner_pkg": "nfs-subdir",
        "offline_pip_module_path": "/opt/omnia/pip",
        "pulp_mirror": "10.40.1.60:2225",
        "pulp_server_ip": "10.40.1.60",
        "read_ssh_key": {"stdout": "ssh-rsa AAA"},
        "read_ssh_private_key": {"stdout": "KEY"},
        "service_k8s_version": "1.35.1",
        "user_registry": [],
    }
    variables.update(overrides)
    return variables


def _render(name: str, **overrides: Any) -> str:
    template = _environment().get_template(f"metadata_svc/{name}")
    return template.render(**_variables(**overrides))


def _cloud_config(name: str, **overrides: Any) -> dict[str, Any]:
    """Return the cloud-config of one group template (metadata document, then its content)."""
    document = yaml.safe_load(_render(name, **overrides))
    return yaml.safe_load(document[0]["file"]["content"])


def _write_file(config: dict[str, Any], path: str) -> str:
    matches = [entry for entry in config["write_files"] if entry["path"] == path]
    assert len(matches) == 1, f"{path} is not written exactly once"
    return matches[0]["content"]


def _assert_matches_golden(resource: str, fixture: str, rendered: str) -> None:
    """Fail with the resource name and the first differing lines when the render drifted."""
    expected = (FIXTURES / fixture).read_text(encoding="utf-8")
    if rendered == expected:
        return
    diff = "\n".join(
        list(
            difflib.unified_diff(
                expected.splitlines(),
                rendered.splitlines(),
                f"golden/{fixture}",
                "rendered",
                lineterm="",
                n=1,
            )
        )[:20]
    )
    raise AssertionError(f"The flat-mode {resource} differs from the golden output:\n{diff}")


def test_flat_kube_vip_manifest_matches_the_golden_output() -> None:
    """ORCH_UT_570 (AC-006): the kube-vip static pod manifest is unchanged in flat mode."""
    config = _cloud_config(FIRST_CP)
    _assert_matches_golden(
        "kube-vip manifest", "kube-vip.yaml.golden", _write_file(config, "/tmp/kube-vip.yaml")
    )


def test_flat_l2_advertisement_matches_the_golden_output() -> None:
    """ORCH_UT_571 (AC-006): the L2Advertisement is unchanged and no BGP resource is written."""
    config = _cloud_config(FIRST_CP)
    _assert_matches_golden(
        "L2Advertisement",
        "l2advertisement.yaml.golden",
        _write_file(config, "/tmp/l2advertisement.yaml"),
    )
    paths = {entry["path"] for entry in config["write_files"]}
    assert not {path for path in paths if "bgp" in path.lower() or "frr" in path.lower()}


def test_flat_ip_address_pool_keeps_the_pool_content() -> None:
    """ORCH_UT_572 (AC-006): the IPAddressPool follows the pool list, same content as before."""
    config = _cloud_config(FIRST_CP)
    rendered = yaml.safe_load(_write_file(config, "/tmp/ipaddress_pool.yaml"))
    golden = yaml.safe_load((FIXTURES / "ipaddress_pool.yaml.golden").read_text(encoding="utf-8"))
    assert rendered == golden
    assert rendered["spec"]["addresses"] == [POOL]


def test_flat_node_naming_and_api_endpoint_are_unchanged() -> None:
    """ORCH_UT_573 (AC-006): the node name stays the admin IP and the endpoint stays the VIP."""
    config = _cloud_config(FIRST_CP)
    setup = _write_file(config, "/usr/local/bin/k8s-cluster-setup.sh")
    assert f"--node-name {NODE_IP_EXPRESSION}" in setup
    assert f"--control-plane-endpoint={NODE_IP_EXPRESSION}:6443" in setup
    scripts = "\n".join(
        [entry.get("content", "") for entry in config["write_files"]]
        + [
            command if isinstance(command, str) else " ".join(command)
            for command in config["runcmd"]
        ]
    )
    assert f'API_ENDPOINT="{VIP}:6443"' in scripts
    assert f'kube_vip="{VIP}"' in scripts


@pytest.mark.parametrize("name", [FIRST_CP, OTHER_CP, WORKER])
def test_flat_render_has_no_haproxy_or_bgp_content(name: str) -> None:
    """ORCH_UT_574 (AC-006, AC-024): a flat render carries no HAProxy, BGP or speaker content."""
    rendered = _render(name).lower()
    leaked = [marker for marker in MULTI_SUBNET_MARKERS if marker in rendered]
    assert not leaked, f"{name} renders multi-subnet content in flat mode: {leaked}"


@pytest.mark.parametrize("name", [FIRST_CP, OTHER_CP, WORKER])
def test_flat_render_does_not_depend_on_multi_subnet_inputs(name: str) -> None:
    """ORCH_UT_575 (AC-006): HAProxy and FRR inputs cannot change what a flat cluster renders."""
    poisoned = {"k8s_apiserver_lb_port": 65000, "metallb_frr_package": "poisoned-frr-package"}
    assert _render(name) == _render(name, **poisoned)


def test_the_golden_check_is_sensitive_to_the_mode() -> None:
    """ORCH_UT_576 (AC-006): the HAProxy mode renders differently, so the checks above can fail."""
    flat = _render(FIRST_CP)
    haproxy = _render(FIRST_CP, k8s_api_endpoint_mode="haproxy")
    assert flat != haproxy
    assert "k8s-apiserver-lb" in haproxy and "k8s-apiserver-lb" not in flat


def test_a_differing_flat_render_fails_and_names_the_resource() -> None:
    """ORCH_UT_577 (AC-006): a changed render fails the comparison and names the resource."""
    config = _cloud_config(FIRST_CP)
    changed = _write_file(config, "/tmp/l2advertisement.yaml").replace("first-pool", "other-pool")
    with pytest.raises(AssertionError) as error:
        _assert_matches_golden("L2Advertisement", "l2advertisement.yaml.golden", changed)
    message = str(error.value)
    assert "flat-mode L2Advertisement differs" in message
    assert "-  - first-pool" in message and "+  - other-pool" in message


def test_flat_l2_advertisement_differs_only_by_the_selector_when_workers_are_elsewhere() -> None:
    """ORCH_UT_623 (AC-006, AC-024): workers outside the subnet add the control-plane selector and nothing else."""
    config = _cloud_config(FIRST_CP, k8s_workers_outside_control_plane="True")
    golden = (FIXTURES / "l2advertisement.yaml.golden").read_text(encoding="utf-8")
    assert _write_file(config, "/tmp/l2advertisement.yaml") == (
        golden
        + '  nodeSelectors:\n  - matchLabels:\n      node-role.kubernetes.io/control-plane: ""\n'
    )
