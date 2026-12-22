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

"""TC-UT-012: node-side Pulp references come from repo_status, with the IPv4 fallback.

Covers ER-ORCH-013 FR-6.1 and FR-6.2: ``pulp_mirror`` (registries.conf), pip
``--trusted-host`` and the HPC and Slurm helper scripts use the hostname the
Repo Manager publishes, fall back to the IPv4 address when it has none, and no
service setting keeps the raw admin IPv4 literal. Dual-stack nodes list both OIM
resolvers.
"""

import re

import pytest

from ut import dual_stack_node_support as support

# Test methods are named for what they check; class docstrings state the rule.
# pylint: disable=missing-function-docstring,too-few-public-methods
pytestmark = pytest.mark.unit

ROLES = support.ROLES
SETUP_TASKS = support.load_yaml(ROLES / "orchestrator_setup" / "tasks" / "main.yml")
NODE_TEMPLATES = ROLES / "provision_common" / "templates" / "metadata_svc"
HOST, ADMIN_IP, DOMAIN = "omniacp.omnia.test", "10.43.1.100", "omnia.test"
MIRROR_SOURCES = (
    ROLES / "provision_common" / "tasks" / "configure_metadata_svc.yml",
    ROLES / "k8s_config" / "tasks" / "create_k8s_config_nfs.yml",
    ROLES / "slurm_config" / "tasks" / "hpc_tools.yml",
    ROLES / "slurm_config" / "vars" / "main.yml",
)
HELPER_SCRIPTS = (
    ROLES / "slurm_config" / "templates" / "pull_benchmarks.sh.j2",
    ROLES / "slurm_config" / "templates" / "download_container_image.sh.j2",
    ROLES / "provision_common" / "templates" / "hpc_tools" / "install_ucx.sh.j2",
    ROLES / "provision_common" / "templates" / "hpc_tools" / "install_openmpi.sh.j2",
)
RESOLVER_TEMPLATES = sorted(
    p.name
    for p in NODE_TEMPLATES.glob("ms-group-*.yaml.j2")
    if any(
        k in p.name
        for k in ("slurm_node", "slurm_control_node", "login_node", "login_compiler_node")
    )
)


def _hostvars(host=HOST, port=None):
    localhost = {"admin_nic_ip": ADMIN_IP}
    if host is not None:
        localhost["pulp_server_host"] = host
    if port is not None:
        localhost["pulp_port"] = port
    return {"localhost": localhost}


def _mirror_values(path):
    loaded = support.load_yaml(path)
    return support.find_values(loaded, "pulp_mirror")


class TestPulpServerHostFact:
    """pulp_server_host is the published hostname, else the IPv4 address, bracketed for IPv6."""

    @staticmethod
    def _host(repo_manager):
        task = support.find_task(SETUP_TASKS, "Set repo_manager facts from repo_status.yml")
        expression = task["ansible.builtin.set_fact"]["pulp_server_host"]
        return support.evaluate(expression, repo_manager=repo_manager, admin_nic_ip=ADMIN_IP)

    def test_published_hostname_is_used(self):
        assert self._host({"hostname": HOST}) == HOST

    def test_no_hostname_falls_back_to_the_ipv4_address(self):
        assert self._host({"port": 2225}) == ADMIN_IP
        assert self._host({"hostname": "  "}) == ADMIN_IP

    def test_an_ipv4_literal_from_the_producer_is_kept(self):
        assert self._host({"hostname": "172.16.107.254"}) == "172.16.107.254"

    def test_an_ipv6_literal_is_bracketed_once(self):
        assert self._host({"hostname": "fd00::150"}) == "[fd00::150]"
        assert self._host({"hostname": "[fd00::150]"}) == "[fd00::150]"

    def test_default_when_repo_status_is_not_required(self):
        task = support.find_task(SETUP_TASKS, "Set default repo_manager facts when not required")
        expression = task["ansible.builtin.set_fact"]["pulp_server_host"]
        assert support.evaluate(expression, admin_nic_ip=ADMIN_IP) == ADMIN_IP


class TestPulpMirror:
    """Every pulp_mirror definition is host:port with the IPv4 fallback."""

    @pytest.mark.parametrize("path", MIRROR_SOURCES, ids=lambda p: p.parent.parent.name)
    @pytest.mark.parametrize(
        "host, port, expected",
        [
            (HOST, None, f"{HOST}:2225"),
            (HOST, 2226, f"{HOST}:2226"),
            (None, None, f"{ADMIN_IP}:2225"),
            ("[fd00::150]", None, "[fd00::150]:2225"),
        ],
    )
    def test_mirror_value(self, path, host, port, expected):
        values = _mirror_values(path)
        assert values, f"no pulp_mirror in {path}"
        for expression in values:
            assert support.evaluate(expression, hostvars=_hostvars(host, port)) == expected


class TestPipTrustedHost:
    """pip trusts the Pulp host name, not a variable that holds the admin IPv4."""

    @pytest.mark.parametrize(
        "name",
        [
            "ms-group-service_kube_control_plane_first_x86_64.yaml.j2",
            "ms-group-service_kube_control_plane_x86_64.yaml.j2",
        ],
    )
    def test_trusted_host_uses_pulp_server_host(self, name):
        text = (NODE_TEMPLATES / name).read_text(encoding="utf-8")
        assert '--trusted-host "{{ pulp_server_host }}"' in text
        assert "pulp_server_ip" not in text

    def test_the_kube_fact_defaults_to_ipv4_without_a_hostname(self):
        tasks = support.load_yaml(
            ROLES / "provision_common" / "tasks" / "configure_metadata_svc.yml"
        )
        expression = support.find_values(tasks, "pulp_server_host")[0]
        assert support.evaluate(expression, hostvars=_hostvars(HOST)) == HOST
        assert support.evaluate(expression, hostvars=_hostvars(None)) == ADMIN_IP


class TestHelperScripts:
    """The HPC and Slurm helper scripts pull from the Pulp host name."""

    @pytest.mark.parametrize("path", HELPER_SCRIPTS, ids=lambda p: p.name)
    def test_script_targets_the_published_host(self, path):
        text = support.render_file(path, hostvars=_hostvars(HOST), omnia_run_tags=[])
        assert f"{HOST}:2225" in text
        assert ADMIN_IP not in text

    @pytest.mark.parametrize("path", HELPER_SCRIPTS, ids=lambda p: p.name)
    def test_script_falls_back_to_ipv4_without_a_hostname(self, path):
        text = support.render_file(path, hostvars=_hostvars(None), omnia_run_tags=[])
        assert f"{ADMIN_IP}:2225" in text

    def test_download_container_image_follows_the_published_port(self):
        path = ROLES / "slurm_config" / "templates" / "download_container_image.sh.j2"
        assert f'PULP_SERVER="{HOST}:2226"' in support.render_file(
            path, hostvars=_hostvars(HOST, 2226)
        )


def _resolver_block(name):
    text = (NODE_TEMPLATES / name).read_text(encoding="utf-8")
    start = text.index("{% if dns_enabled | default(true) | bool %}")
    end = text.index("{% else %}", start)
    return text[start:end] + "{% endif %}\n"


def _resolver_printf(name):
    text = (NODE_TEMPLATES / name).read_text(encoding="utf-8")
    return next(
        line for line in text.splitlines() if "printf 'search" in line and "nameserver" in line
    )


class TestNodeResolver:
    """Dual-stack nodes list the OIM IPv6 resolver after the IPv4 one."""

    CONTEXT = {
        "domain_name": DOMAIN,
        "admin_nic_ip": ADMIN_IP,
        "admin_ipv6": "fd00:10:43:1::100",
        "dns_enabled": True,
    }

    @pytest.mark.parametrize("name", RESOLVER_TEMPLATES)
    def test_write_files_resolver_in_dual_stack(self, name):
        text = support.render_text(_resolver_block(name), **self.CONTEXT, admin_dual_stack=True)
        lines = [line.strip() for line in text.splitlines() if "nameserver" in line]
        assert lines == [f"nameserver {ADMIN_IP}", "nameserver fd00:10:43:1::100"]

    @pytest.mark.parametrize("name", RESOLVER_TEMPLATES)
    def test_write_files_resolver_in_ipv4_only(self, name):
        text = support.render_text(_resolver_block(name), **self.CONTEXT, admin_dual_stack=False)
        assert [line.strip() for line in text.splitlines() if "nameserver" in line] == [
            f"nameserver {ADMIN_IP}"
        ]

    @pytest.mark.parametrize("name", RESOLVER_TEMPLATES)
    def test_restored_resolv_conf_matches(self, name):
        line = _resolver_printf(name)
        dual = support.render_text(line, **self.CONTEXT, admin_dual_stack=True)
        single = support.render_text(line, **self.CONTEXT, admin_dual_stack=False)
        assert "\\nnameserver 10.43.1.100\\nnameserver fd00:10:43:1::100\\noptions" in dual
        assert "\\nnameserver 10.43.1.100\\noptions" in single and "fd00" not in single


class TestNoRawAdminIpInServiceSettings:
    """No repository, mirror, pip or Pulp setting reads the admin IPv4 variable directly."""

    SERVICE = re.compile(r"pulp|mirror|trusted-host|PULP", re.I)

    def test_templates_and_tasks_use_the_published_host(self):
        offenders = []
        for root in (ROLES / "provision_common", ROLES / "slurm_config", ROLES / "k8s_config"):
            for path in root.rglob("*"):
                if not path.is_file() or path.suffix not in {".j2", ".yml"}:
                    continue
                for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                    if (
                        self.SERVICE.search(line)
                        and "admin_nic_ip" in line
                        and "pulp_server_host" not in line
                    ):
                        offenders.append(f"{path.relative_to(ROLES)}:{number}")
        assert not offenders
