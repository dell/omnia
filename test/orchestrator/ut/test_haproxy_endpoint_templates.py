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

"""Contracts for the node-local HAProxy API endpoint templates and publication tasks."""

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml
from jinja2 import Environment, StrictUndefined

REPO_ROOT = Path(__file__).resolve().parents[3]
ORCHESTRATOR_ROOT = REPO_ROOT / "src" / "orchestrator"
PROVISION_COMMON = ORCHESTRATOR_ROOT / "roles" / "provision_common"
K8S_CONFIG = ORCHESTRATOR_ROOT / "roles" / "k8s_config"
CATALOG_ROOT = REPO_ROOT / "src" / "main" / "samples"

HAPROXY_IMAGE = "docker.io/library/haproxy:3.4.9-alpine"
MOUNT_PATH = "/mnt/k8s"
LB_PORT = 16443
MASTER_SOCKET = "/var/run/haproxy/haproxy-master.sock"
CONFIG_PATH = "/etc/haproxy/haproxy.cfg"
PUBLISH_BLOCK_NAME = "Publish the central API server load balancer configuration"


def _ansible_bool(value: Any) -> bool:
    """Mirror Ansible's bool filter, which plain Jinja2 does not have."""
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("true", "yes", "1", "on")


def _render(path: Path, **variables: Any) -> str:
    """Render a role template with strict variables and an Ansible-style template lookup."""
    environment = Environment(undefined=StrictUndefined, keep_trailing_newline=True)
    environment.filters["bool"] = _ansible_bool

    def lookup(kind: str, name: str) -> str:
        assert kind == "template"
        return _render(PROVISION_COMMON / name, **variables)

    environment.globals["lookup"] = lookup
    return environment.from_string(path.read_text(encoding="utf-8")).render(**variables)


def _pod_variables() -> dict[str, Any]:
    return {
        "haproxy_image": HAPROXY_IMAGE,
        "k8s_apiserver_lb_port": LB_PORT,
        "k8s_client_mount_path": MOUNT_PATH,
    }


def _static_pod() -> dict[str, Any]:
    rendered = _render(
        PROVISION_COMMON / "templates" / "haproxy" / "haproxy-apiserver.yaml.j2",
        **_pod_variables(),
    )
    return yaml.safe_load(rendered)


def _containers(pod: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {container["name"]: container for container in pod["spec"]["containers"]}


@pytest.mark.parametrize("backend_count", [1, 3])
def test_haproxy_config_lists_every_control_plane_backend(backend_count: int) -> None:
    """ORCH_UT_392 (TC-UT-011): the proxy listens on loopback and lists every control plane."""
    backends = [
        {"name": f"cp-{index}", "ip": f"198.51.{index}.10"}
        for index in range(1, backend_count + 1)
    ]
    rendered = _render(
        K8S_CONFIG / "templates" / "haproxy.cfg.j2",
        k8s_apiserver_lb_port=LB_PORT,
        k8s_apiserver_lb_backends=backends,
    )
    assert f"bind 127.0.0.1:{LB_PORT}" in rendered
    assert "mode tcp" in rendered
    assert "http-check send meth GET uri /readyz" in rendered
    assert "check-ssl verify none" in rendered
    assert "inter 3s fall 3 rise 2" in rendered
    assert re.findall(r"^\s+server (\S+) (\S+)$", rendered, re.M) == [
        (backend["name"], f"{backend['ip']}:6443") for backend in backends
    ]


def test_static_pod_reloads_haproxy_through_the_master_socket() -> None:
    """ORCH_UT_393 (TC-UT-011): HAProxy runs in master-worker mode and reloads over its socket."""
    pod = _static_pod()
    containers = _containers(pod)
    assert set(containers) == {"haproxy", "config-reloader"}
    assert "shareProcessNamespace" not in pod["spec"]
    assert containers["haproxy"]["args"] == [
        "haproxy", "-W", "-S", MASTER_SOCKET, "-f", CONFIG_PATH,
    ]
    reloader = containers["config-reloader"]["args"][0]
    assert f"CFG={CONFIG_PATH}" in reloader
    assert f"SOCK={MASTER_SOCKET}" in reloader
    assert 'haproxy -c -f "$CFG"' in reloader
    assert 'socat stdio "$SOCK"' in reloader and "Success=1" in reloader
    assert "kill -USR2" not in reloader and "pgrep" not in reloader


def test_static_pod_mounts_config_directory_and_socket_volume() -> None:
    """ORCH_UT_394 (TC-UT-011): config directory is read-only; the socket volume is shared."""
    pod = _static_pod()
    volumes = {volume["name"]: volume for volume in pod["spec"]["volumes"]}
    assert volumes["haproxy-config"]["hostPath"] == {
        "path": f"{MOUNT_PATH}/haproxy",
        "type": "Directory",
    }
    assert volumes["haproxy-run"] == {"name": "haproxy-run", "emptyDir": {}}
    for container in pod["spec"]["containers"]:
        assert container["image"] == HAPROXY_IMAGE
        mounts = {mount["name"]: mount for mount in container["volumeMounts"]}
        assert mounts["haproxy-config"]["mountPath"] == "/etc/haproxy"
        assert mounts["haproxy-config"]["readOnly"] is True
        assert mounts["haproxy-run"]["mountPath"] == "/var/run/haproxy"


def test_static_pod_runs_hardened_on_the_host_network() -> None:
    """ORCH_UT_395 (TC-UT-011): non-root, read-only root filesystem, no capabilities."""
    pod = _static_pod()
    assert pod["spec"]["hostNetwork"] is True
    assert pod["spec"]["priorityClassName"] == "system-node-critical"
    for container in pod["spec"]["containers"]:
        security = container["securityContext"]
        assert security["runAsNonRoot"] is True and security["runAsUser"] == 99
        assert security["readOnlyRootFilesystem"] is True
        assert security["allowPrivilegeEscalation"] is False
        assert security["capabilities"] == {"drop": ["ALL"]}


def test_bootstrap_script_checks_config_and_waits_for_the_listener() -> None:
    """ORCH_UT_396 (TC-UT-011): the pre-join script validates the config and stops on failure."""
    script = _render(
        PROVISION_COMMON / "templates" / "k8s-scripts" / "k8s-apiserver-lb.sh.j2",
        **_pod_variables(),
    )
    syntax = subprocess.run(
        ["bash", "-n"], input=script, capture_output=True, text=True, check=False
    )
    assert syntax.returncode == 0, syntax.stderr
    assert f'CENTRAL_DIR="{MOUNT_PATH}/haproxy"' in script
    assert f'IMAGE="{HAPROXY_IMAGE}"' in script
    assert '-v "$CENTRAL_DIR:/etc/haproxy:ro"' in script
    assert 'haproxy -c -f /etc/haproxy/haproxy.cfg' in script
    assert "mv -f \"$STAGING\" \"$MANIFEST\"" in script
    assert "haproxy-apiserver.yaml" in script
    assert script.rstrip().endswith("exit 1")
    assert f"LB_PORT={LB_PORT}" in script


def _publish_tasks() -> list[dict[str, Any]]:
    tasks = yaml.safe_load(
        (K8S_CONFIG / "tasks" / "create_k8s_config_nfs.yml").read_text(encoding="utf-8")
    )
    block = next(task for task in tasks if task.get("name") == PUBLISH_BLOCK_NAME)
    assert block["when"] == "k8s_api_endpoint_mode == 'haproxy'"
    return block["block"]


def test_central_config_is_published_only_when_it_changes() -> None:
    """ORCH_UT_397: publication keeps the previous config and replaces the live file atomically."""
    tasks = _publish_tasks()
    names = [task["name"] for task in tasks]
    assert names[0] == "Create the load balancer configuration directory on the NFS share"
    render = tasks[1]["ansible.builtin.template"]
    assert render["dest"].endswith("/haproxy/haproxy.cfg.new")
    compare = tasks[2]
    assert compare["ansible.builtin.stat"]["checksum_algorithm"] == "sha256"
    assert len(compare["loop"]) == 2
    publish = tasks[3]
    assert "checksum !=" in publish["when"] and "stat.exists" in publish["when"]
    keep_previous, replace_live = publish["block"]
    assert keep_previous["ansible.builtin.copy"]["dest"].endswith("/haproxy/haproxy.cfg.prev")
    assert keep_previous["ansible.builtin.copy"]["remote_src"] is True
    assert keep_previous["when"] == "_haproxy_cfg_stat.results[0].stat.exists"
    assert replace_live["ansible.builtin.copy"]["src"].endswith("/haproxy/haproxy.cfg.new")
    assert replace_live["ansible.builtin.copy"]["dest"].endswith("/haproxy/haproxy.cfg")
    cleanup = tasks[4]["ansible.builtin.file"]
    assert cleanup["path"].endswith("/haproxy/haproxy.cfg.new") and cleanup["state"] == "absent"


def test_fallback_haproxy_image_tag_matches_the_catalogs() -> None:
    """ORCH_UT_398: the fallback tag used without a catalog entry equals the catalog tag."""
    tasks_text = (K8S_CONFIG / "tasks" / "create_k8s_config_nfs.yml").read_text(encoding="utf-8")
    fallback_tags = set(re.findall(r"default\('(\d+\.\d+\.\d+-alpine)'", tasks_text))
    assert len(fallback_tags) == 1
    catalog_tags = set()
    for catalog in CATALOG_ROOT.rglob("*.json"):
        text = catalog.read_text(encoding="utf-8")
        if "docker.io/library/haproxy" not in text:
            continue
        package = json.loads(text)["catalog"]["packages"]["docker.io/library/haproxy"]
        assert package["packagetype"] == "image"
        catalog_tags.add(package["tag"])
    assert catalog_tags == fallback_tags


GENERATE_INVENTORIES = ORCHESTRATOR_ROOT / "roles" / "generate_inventories"
INVENTORY_TEMPLATE = GENERATE_INVENTORIES / "templates" / "nodes" / "orchestrator_inventory.yml.j2"


def _render_inventory(kube_vip: str, write_vip_group: Any = None) -> dict[str, Any]:
    """Render the orchestrator inventory for one control plane and one worker."""
    nodes = [
        {"value": {"FUNCTIONAL_GROUP_NAME": group, "XNAME": xname, "HOSTNAME": host,
                   "ADMIN_IP": ip, "BMC_IP": "10.41.0.1", "SERVICE_TAG": tag, "GROUP_NAME": "grp0"}}
        for group, xname, host, ip, tag in (
            ("service_kube_control_plane_first_rhel_10_2_x86_64", "x1", "cp1", "10.40.1.112", "T1"),
            ("service_kube_node_rhel_10_2_x86_64", "x2", "w1", "10.40.2.114", "T2"),
        )
    ]
    variables: dict[str, Any] = {"mapping_nodes_var": nodes, "inventory_kube_vip": kube_vip}
    if write_vip_group is not None:
        variables["inventory_write_vip_group"] = write_vip_group
    return yaml.safe_load(_render(INVENTORY_TEMPLATE, **variables))["all"]["children"]


def test_inventory_writes_a_blank_kube_vip_group_without_a_floating_vip() -> None:
    """ORCH_UT_520: a multi-subnet (HAProxy) cluster has no VIP: kube_vip_group is written blank."""
    children = _render_inventory("", write_vip_group=True)
    assert children["kube_vip_group"]["hosts"]["kube-vip"]["ansible_host"] == ""
    assert "service_kube_control_plane_first_rhel_10_2_x86_64" in children
    assert "service_kube_node_rhel_10_2_x86_64" in children


def test_inventory_omits_kube_vip_group_when_a_flat_cluster_has_no_vip() -> None:
    """ORCH_UT_527: a single-subnet cluster without a VIP still writes no kube_vip_group."""
    assert "kube_vip_group" not in _render_inventory("")
    assert "kube_vip_group" not in _render_inventory("", write_vip_group="False")


def test_inventory_keeps_kube_vip_group_with_the_vip_for_a_flat_cluster() -> None:
    """ORCH_UT_521: a single-subnet cluster still publishes its VIP in kube_vip_group."""
    children = _render_inventory("10.40.2.10")
    assert children["kube_vip_group"]["hosts"]["kube-vip"]["ansible_host"] == "10.40.2.10"


def test_inventory_derives_the_endpoint_mode_when_no_earlier_play_set_it() -> None:
    """ORCH_UT_522: validate_provisioning.yml runs alone, so the mode is derived here."""
    tasks_file = GENERATE_INVENTORIES / "tasks" / "main.yml"
    tasks = yaml.safe_load(tasks_file.read_text(encoding="utf-8"))
    by_name = {task["name"]: task for task in tasks}
    required = [
        "Load the admin network from network_spec.yml",
        "Resolve Kubernetes API endpoint mode from the node placement",
        "Set kube_vip fact from the deployed cluster entry",
    ]
    missing = [name for name in required if name not in by_name]
    assert not missing, f"generate_inventories/tasks/main.yml no longer has task(s): {missing}"
    resolve = by_name["Resolve Kubernetes API endpoint mode from the node placement"]
    expression = resolve["ansible.builtin.set_fact"]["k8s_api_endpoint_mode"]
    assert "'haproxy' if used | length > 1 else 'vip'" in expression
    assert "k8s_api_endpoint_mode is not defined" in resolve["when"]
    names = [task["name"] for task in tasks]
    assert names.index("Load the admin network from network_spec.yml") < names.index(
        "Resolve Kubernetes API endpoint mode from the node placement"
    ) < names.index("Set kube_vip fact from the deployed cluster entry")
    vip = by_name["Set kube_vip fact from the deployed cluster entry"]
    assert "k8s_api_endpoint_mode | default('vip') != 'haproxy'" in vip["when"]



def _stub_ipaddr(value: Any, query: str | None = None) -> Any:
    """Small stand-in for ansible.utils.ipaddr: normalize a network or test membership."""
    import ipaddress  # pylint: disable=import-outside-toplevel

    if query == "network/prefix":
        return str(ipaddress.ip_interface(str(value)).network)
    network = ipaddress.ip_network(str(query))
    return str(value) if ipaddress.ip_address(str(value)) in network else False


def _ansible_environment() -> Environment:
    environment = Environment(undefined=StrictUndefined)
    environment.filters["ansible.utils.ipaddr"] = _stub_ipaddr
    environment.tests["match"] = lambda value, pattern: re.match(pattern, str(value)) is not None
    return environment


def test_inventory_mode_counts_control_plane_subnets_only() -> None:
    """ORCH_UT_531 (AC-024): workers in other subnets do not select HAProxy in the inventory."""
    tasks_file = GENERATE_INVENTORIES / "tasks" / "main.yml"
    tasks = yaml.safe_load(tasks_file.read_text(encoding="utf-8"))
    resolve = next(
        t for t in tasks if t["name"] == "Resolve Kubernetes API endpoint mode from the node placement"
    )
    expression = resolve["ansible.builtin.set_fact"]["k8s_api_endpoint_mode"]
    admin = {
        "subnet": "10.40.1.0",
        "netmask_bits": "24",
        "additional_subnets": [{"subnet": "10.40.2.0", "netmask_bits": "24"}],
    }

    def mode(*rows: tuple[str, str]) -> str:
        nodes = [{"value": {"FUNCTIONAL_GROUP_NAME": g, "ADMIN_IP": ip}} for g, ip in rows]
        return _ansible_environment().from_string(expression).render(
            inventory_admin_network=admin, mapping_nodes=nodes
        ).strip()

    cp, worker = "service_kube_control_plane_x86_64", "service_kube_node_x86_64"
    assert mode((cp, "10.40.1.10"), (worker, "10.40.2.20")) == "vip"
    assert mode((cp, "10.40.1.10"), (cp, "10.40.2.11")) == "haproxy"


def test_k8s_config_mode_counts_control_plane_subnets_only() -> None:
    """ORCH_UT_532 (AC-024): create_k8s_config_nfs.yml derives the mode from the control-plane subnets."""
    tasks = yaml.safe_load(
        (K8S_CONFIG / "tasks" / "create_k8s_config_nfs.yml").read_text(encoding="utf-8")
    )
    by_name = {task["name"]: task for task in tasks}
    names = [task["name"] for task in tasks]
    cp_task = by_name["Determine the control-plane subnets"]
    mode_task = by_name["Resolve Kubernetes API endpoint mode and HAProxy backends"]
    assert names.index("Determine the control-plane subnets") < names.index(
        "Resolve Kubernetes API endpoint mode and HAProxy backends"
    )
    mode_expression = mode_task["ansible.builtin.set_fact"]["k8s_api_endpoint_mode"]
    assert "k8s_control_plane_cidr" in mode_expression and "calico_cidr" not in mode_expression
    expression = cp_task["ansible.builtin.set_fact"]["k8s_control_plane_cidr"]
    assert "service_kube_node" not in expression

    def render(*rows: tuple[str, str]) -> str:
        context = {
            "pxe_data_for_cidr": {
                "list": [{"FUNCTIONAL_GROUP_NAME": g, "ADMIN_IP": ip} for g, ip in rows]
            },
            "admin_nic_ip": "10.40.1.1",
            "admin_netmask_bits": "24",
            "hostvars": {
                "localhost": {
                    "network_data": {
                        "admin_network": {
                            "additional_subnets": [{"subnet": "10.40.2.0", "netmask_bits": "24"}]
                        }
                    }
                }
            },
        }
        return _ansible_environment().from_string(expression).render(**context).strip()

    cp, worker = "service_kube_control_plane_x86_64", "service_kube_node_x86_64"
    assert render((cp, "10.40.1.10"), (worker, "10.40.2.20")) == "10.40.1.0/24"
    assert render((cp, "10.40.1.10"), (cp, "10.40.2.11")) == "10.40.1.0/24,10.40.2.0/24"


def _inventory_vars(mode: str | None, kube_vip: str | None) -> dict[str, Any]:
    """Evaluate the vars of the 'Generate orchestrator inventory file' task like Ansible does."""
    tasks_file = GENERATE_INVENTORIES / "tasks" / "main.yml"
    tasks = yaml.safe_load(tasks_file.read_text(encoding="utf-8"))
    task = next(t for t in tasks if t["name"] == "Generate orchestrator inventory file")
    environment = Environment(undefined=StrictUndefined)
    environment.filters["bool"] = _ansible_bool
    context: dict[str, Any] = {"mapping_nodes": []}
    if mode is not None:
        context["k8s_api_endpoint_mode"] = mode
    if kube_vip is not None:
        context["kube_vip"] = kube_vip
    values: dict[str, Any] = {}
    for _ in range(3):
        for name, expression in task["vars"].items():
            rendered = environment.from_string(expression).render(**context, **values)
            values[name] = rendered
    return values


def test_inventory_never_publishes_a_stale_vip_in_haproxy_mode() -> None:
    """ORCH_UT_528: a kube_vip set earlier in the run is ignored in HAProxy mode."""
    values = _inventory_vars("haproxy", "10.40.2.10")
    assert values["inventory_kube_vip"] == ""
    assert values["inventory_write_vip_group"] == "True"
    children = _render_inventory(values["inventory_kube_vip"], values["inventory_write_vip_group"])
    assert children["kube_vip_group"]["hosts"]["kube-vip"]["ansible_host"] == ""


def test_inventory_keeps_the_vip_in_flat_mode_and_omits_it_without_k8s() -> None:
    """ORCH_UT_529: flat mode publishes the VIP; no Kubernetes nodes publish no kube_vip_group."""
    flat = _inventory_vars("vip", "10.40.2.10")
    assert flat["inventory_kube_vip"] == "10.40.2.10"
    assert flat["inventory_write_vip_group"] == "True"
    none = _inventory_vars(None, None)
    assert none["inventory_kube_vip"] == ""
    assert none["inventory_write_vip_group"] == "False"
