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
"""The HAProxy FVT node commands read the HAProxy static pod, not a same-named container (ER-ORCH-012).

Telemetry's vmagent pods run a sidecar that is also called ``config-reloader``. The FVT
commands pick the container by name on the node, so they must be scoped to the HAProxy
static pod. A fake ``crictl`` with both containers shows which one each command reads.
"""

import re
import stat
import subprocess

import pytest

from library.vars.pxeboot_vars import PXEBOOT_COMMANDS

SCOPED_COMMANDS = (
    "kubernetes_haproxy_central_config",
    "kubernetes_haproxy_node_sync",
    "kubernetes_haproxy_backend_state",
    "kubernetes_haproxy_container_state",
    "kubernetes_haproxy_container_id",
)
HAPROXY_LOG = "watching /etc/haproxy/haproxy.cfg (md5 1f9ba8e738769bb0d038978035a78808)"
VMAGENT_LOG = "2026/12/28 INFO: metrics: disable exposing PSI metrics because of failed init: open /sys/fs/cgroup/cpu.pressure"

FAKE_CRICTL = """#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
containers = [  # id, pod, name, log; the vmagent sidecar is listed first, as the newest container
    ("vmreloader", "PODVM", "config-reloader", os.environ["VMAGENT_LOG"]),
    ("hareloader", "PODHAP", "config-reloader", os.environ["HAPROXY_LOG"]),
    ("hacontainer", "PODHAP", "haproxy", "Server apiservers/10.40.1.112 is UP"),
]
def option(name):
    return args[args.index(name) + 1] if name in args else None
if args[0] == "pods":
    assert option("--state") == "Ready", "pod lookup must ask for the Ready sandbox"
    if os.environ.get("HAPROXY_POD") == "1":
        print("PODHAP")
elif args[0] == "ps":
    pod, name = option("--pod"), option("--name")
    for cid, cpod, cname, _ in containers:
        if (pod is None or pod == cpod) and (name is None or re.fullmatch(name, cname)):
            print(cid)
elif args[0] == "logs":
    for cid, _, _, log in containers:
        if cid == args[-1]:
            print(log)
elif args[0] == "inspect":
    print("running")
"""


@pytest.fixture(name="run_on_node")
def run_on_node_fixture(tmp_path):
    crictl = tmp_path / "crictl"
    crictl.write_text(FAKE_CRICTL.replace("import os, sys", "import os, re, sys"), encoding="utf-8")
    crictl.chmod(crictl.stat().st_mode | stat.S_IEXEC)

    def run(key: str, haproxy_pod: bool = True) -> dict[str, str]:
        command = PXEBOOT_COMMANDS[key]
        command = command[command.index("P=$(crictl pods"):]
        command = command.replace("%s", "10.40.1.112")
        env = {
            "PATH": f"{tmp_path}:/usr/bin:/bin",
            "HAPROXY_POD": "1" if haproxy_pod else "0",
            "HAPROXY_LOG": HAPROXY_LOG,
            "VMAGENT_LOG": VMAGENT_LOG,
        }
        done = subprocess.run(["bash", "-c", command], capture_output=True, text=True, env=env, check=False, timeout=30)
        return {"stdout": done.stdout.strip(), "rc": str(done.returncode)}

    return run


def test_node_sync_reads_the_haproxy_reloader_and_not_a_vmagent_sidecar(run_on_node):
    """ORCH_UT_655: the reloader line comes from the HAProxy pod even when a vmagent sidecar has the same name."""
    values = dict(line.split("=", 1) for line in run_on_node("kubernetes_haproxy_node_sync")["stdout"].splitlines())
    assert values["haproxy"] == "running" and values["reloader"] == "running"
    assert values["reloader_last"] == HAPROXY_LOG
    assert "failed" not in values["reloader_last"]


def test_node_sync_reports_both_containers_missing_without_the_haproxy_pod(run_on_node):
    """ORCH_UT_656: with no HAProxy static pod the node is reported missing, never another pod's container."""
    values = dict(line.split("=", 1) for line in run_on_node("kubernetes_haproxy_node_sync", haproxy_pod=False)["stdout"].splitlines())
    assert values["haproxy"] == "missing" and values["reloader"] == "missing"
    assert not values.get("reloader_last")


def test_container_id_and_backend_state_use_the_haproxy_container(run_on_node):
    """ORCH_UT_657: the container id and the backend log lookups resolve inside the HAProxy pod."""
    assert run_on_node("kubernetes_haproxy_container_id")["stdout"] == "hacontainer"
    assert run_on_node("kubernetes_haproxy_container_id", haproxy_pod=False)["stdout"] == ""
    assert "apiservers/10.40.1.112 is UP" in run_on_node("kubernetes_haproxy_backend_state")["stdout"]
    assert run_on_node("kubernetes_haproxy_container_state")["stdout"] == "running"


@pytest.mark.parametrize("key", SCOPED_COMMANDS)
def test_every_haproxy_container_lookup_is_scoped_to_the_pod(key):
    """ORCH_UT_658: no crictl ps call in a HAProxy FVT command is left unscoped."""
    command = PXEBOOT_COMMANDS[key]
    ps_calls = re.findall(r"crictl ps [^|)]*", command)
    assert ps_calls, key
    assert all('--pod "$P"' in call for call in ps_calls), ps_calls
    assert "--state Ready" in command
