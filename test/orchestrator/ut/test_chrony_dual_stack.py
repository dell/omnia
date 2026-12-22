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

"""TC-UT-010: chrony allows the admin IPv6 prefix, checks upstreams per family, nodes sync by name.

Covers ER-ORCH-013 FR-6.3 for ``configure_ntp.yml`` (OIM) and the node
``chrony.conf`` written by the metadata-service group templates.
"""

import os
import re
import stat

import pytest
import yaml

from ut import dual_stack_node_support as support

# Test methods are named for what they check; class docstrings state the rule.
# pylint: disable=missing-function-docstring,too-few-public-methods
pytestmark = pytest.mark.unit

NTP_TASKS = support.load_yaml(
    support.ROLES / "deploy_openchami" / "tasks" / "configs" / "configure_ntp.yml"
)
TEMPLATES = support.ROLES / "provision_common" / "templates" / "metadata_svc"
ALLOW_STEPS = (
    "Build list of additional subnets allowed by chrony",
    "Build list of IPv6 prefixes allowed by chrony in dual-stack",
    "Build complete list of subnets allowed by chrony",
    "Flatten chrony allowed subnets",
)
REACH_STEPS = (
    "Check reachability of configured NTP servers over the address family of each server",
    "Build list of reachable NTP servers",
    "Report NTP servers skipped as unreachable",
)
STUBS = {
    "hashed_password_output": {"stdout": "x"},
    "oim_timezone": "UTC",
    "domain_name": "omnia.test",
    "admin_nic_ip": "10.43.1.100",
    "cluster_boot_ip": "10.43.1.100",
    "cluster_name": "omniacp",
    "cluster_domain": "omnia.test",
    "oim_canonical_name": "omniacp.omnia.test",
    "admin_ipv6": "fd00:10:43:1::100",
    "admin_ipv6_netmask_bits": "64",
    "admin_ipv6_router": "fd00:10:43:1::1",
    "hostvars": {
        "localhost": {"language": "en_US.UTF-8", "keyboard": "us"},
        "oim": {"oim_timezone": "UTC"},
    },
}


def _network(mode, additional=None, ipv6=True):
    admin = {
        "admin_addr_mode": mode,
        "ipv4_subnet": "10.43.1.0",
        "ipv4_netmask_bits": "24",
        "additional_subnets": additional or [],
    }
    if ipv6:
        admin.update({"ipv6_subnet": "fd00:10:43:1::", "ipv6_netmask_bits": "64"})
    return {"admin_network": admin}


def _allow(tmp_path, network):
    tasks = [support.find_task(NTP_TASKS, name) for name in ALLOW_STEPS]
    result, values = support.run_tasks(
        tmp_path, tasks, {"network_data": network}, outputs=("_ntp_allow_cidrs",)
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return values["_ntp_allow_cidrs"]


@pytest.mark.skipif(not support.HAS_ANSIBLE, reason="ansible-playbook not installed")
class TestOimAllowDirectives:
    """The OIM chrony serves the IPv4 subnets and, in dual-stack, the IPv6 prefixes."""

    def test_dual_stack_adds_the_admin_ipv6_prefix(self, tmp_path):
        assert _allow(tmp_path, _network("dual-stack")) == ["10.43.1.0/24", "fd00:10:43:1::/64"]

    def test_additional_subnet_prefixes_follow_the_admin_prefix(self, tmp_path):
        extra = [
            {
                "ipv4_subnet": "10.44.0.0",
                "ipv4_netmask_bits": "24",
                "ipv6_subnet": "fd00:44::",
                "ipv6_netmask_bits": "64",
            },
            {"ipv4_subnet": "10.45.0.0", "ipv4_netmask_bits": "24", "ipv6_subnet": ""},
        ]
        assert _allow(tmp_path, _network("dual-stack", extra)) == [
            "10.43.1.0/24",
            "10.44.0.0/24",
            "10.45.0.0/24",
            "fd00:10:43:1::/64",
            "fd00:44::/64",
        ]

    def test_ipv4_only_keeps_only_ipv4(self, tmp_path):
        assert _allow(tmp_path, _network("ipv4-only", ipv6=False)) == ["10.43.1.0/24"]

    def test_ipv4_only_ignores_leftover_ipv6_fields(self, tmp_path):
        assert _allow(tmp_path, _network("ipv4-only")) == ["10.43.1.0/24"]


def _fake_ping(tmp_path):
    """Put a ping stand-in first in PATH: it logs its arguments and fails for one address."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "ping.log"
    script = bin_dir / "ping"
    script.write_text(
        f'#!/bin/sh\necho "$@" >> "{log}"\ncase "$*" in *dead*) exit 1;; esac\nexit 0\n',
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return log, {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}


@pytest.mark.skipif(not support.HAS_ANSIBLE, reason="ansible-playbook not installed")
class TestUpstreamReachability:
    """Each upstream is checked over its own address family and a skipped one is reported."""

    SERVERS = [
        {"address": "fd00:10:43:1::200", "type": "server"},
        {"address": "192.0.2.10", "type": "server"},
        {"address": "ntp.example.test", "type": "pool"},
        {"address": "fd00:dead::1", "type": "server"},
    ]

    def test_family_flags_and_skipped_report(self, tmp_path):
        log, env = _fake_ping(tmp_path)
        tasks = [support.find_task(NTP_TASKS, name) for name in REACH_STEPS]
        result, values = support.run_tasks(
            tmp_path,
            tasks,
            {"_ntp_servers": self.SERVERS},
            outputs=("_reachable_ntp_servers",),
            env=env,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        calls = log.read_text(encoding="utf-8").splitlines()
        assert "-6 -c 1 fd00:10:43:1::200" in calls
        assert "-4 -c 1 192.0.2.10" in calls
        assert "-c 1 ntp.example.test" in calls
        assert [s["address"] for s in values["_reachable_ntp_servers"]] == [
            "fd00:10:43:1::200",
            "192.0.2.10",
            "ntp.example.test",
        ]
        assert "Skipping NTP server fd00:dead::1 (IPv6): unreachable." in result.stdout


def _chrony_entry(rendered):
    entries = yaml.safe_load(rendered)
    entry = next(item for item in entries if item["name"] == "chrony")
    body = yaml.safe_load(entry["file"]["content"].replace("## template: jinja", ""))
    return {item["path"]: item["content"] for item in body["write_files"]}


def _common(**flags):
    context = {**STUBS, **flags}
    return _chrony_entry(support.render_file(TEMPLATES / "ms-group-common.yaml.j2", **context))


class TestNodeChronyConfig:
    """Nodes sync from the OIM name in dual-stack and keep the IPv4 line otherwise."""

    def test_dual_stack_uses_the_oim_name(self):
        files = _common(admin_dual_stack=True, dns_enabled=True)
        assert "server omniacp.omnia.test iburst" in files["/etc/chrony.conf"]
        assert "10.43.1.100" not in files["/etc/chrony.conf"]
        assert "/etc/hosts" not in files

    def test_dual_stack_without_dns_writes_only_the_oim_name_to_hosts(self):
        files = _common(admin_dual_stack=True, dns_enabled=False)
        assert "server omniacp.omnia.test iburst" in files["/etc/chrony.conf"]
        hosts = [line for line in files["/etc/hosts"].splitlines() if not line.startswith("#")]
        assert hosts == ["10.43.1.100 omniacp.omnia.test", "fd00:10:43:1::100 omniacp.omnia.test"]

    def test_ipv4_only_keeps_the_ipv4_server_line(self):
        files = _common(admin_dual_stack=False, dns_enabled=False)
        assert "server 10.43.1.100 iburst" in files["/etc/chrony.conf"]
        assert "omniacp" not in files["/etc/chrony.conf"]
        assert "/etc/hosts" not in files

    def test_kube_control_plane_first_follows_the_same_rule(self):
        text = (TEMPLATES / "ms-group-service_kube_control_plane_first_x86_64.yaml.j2").read_text(
            encoding="utf-8"
        )
        chunk = re.search(r"- path: /etc/chrony\.conf.*?(?=\n        - path:)", text, re.S).group(0)
        dual = support.render_text(chunk, **{**STUBS, "admin_dual_stack": True})
        single = support.render_text(chunk, **{**STUBS, "admin_dual_stack": False})
        assert "server omniacp.omnia.test iburst" in dual
        assert "server 10.43.1.100 iburst" in single
