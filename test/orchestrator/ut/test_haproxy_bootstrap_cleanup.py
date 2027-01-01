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

# pylint: disable=line-too-long,too-many-arguments,too-many-positional-arguments,too-many-instance-attributes,missing-function-docstring
"""Failure cleanup of the node-local HAProxy bootstrap script (ER-ORCH-012).

Story: ER-ORCH-012-node-local-haproxy-endpoint (risk R-4) and
ER-ORCH-012-haproxy-failover-and-reboot-evidence (open question 1).

The rendered ``k8s-apiserver-lb.sh`` runs in a sandbox: its absolute paths point into a
temporary root and ``podman``, ``systemctl`` and ``sleep`` are stubs, so each case checks
which files and kubelet actions a failed or repeated run leaves behind.
"""

import os
import socket
import stat
import subprocess
import textwrap
import threading
from contextlib import contextmanager
from pathlib import Path

import pytest
import yaml

from .test_haproxy_endpoint_templates import PROVISION_COMMON, _render

SCRIPT = PROVISION_COMMON / "templates" / "k8s-scripts" / "k8s-apiserver-lb.sh.j2"
OLD_MANIFEST = "kind: Pod\nmetadata:\n  name: old-haproxy-apiserver\n"
JOINED_KUBELET_CONFIG = "kind: KubeletConfiguration\n# written by kubeadm join\n"


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@contextmanager
def _listener(port: int, enabled: bool):
    """Listen on the load balancer port for the duration of one run when ``enabled``."""
    if not enabled:
        yield
        return
    server = socket.socket()
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", port))
    server.listen()
    stop = threading.Event()

    def accept():
        server.settimeout(0.2)
        while not stop.is_set():
            try:
                server.accept()[0].close()
            except OSError:
                continue

    thread = threading.Thread(target=accept, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=2)
        server.close()


class Node:
    """A sandboxed node root with stubbed podman, systemctl and sleep."""

    def __init__(self, root: Path):
        self.root = root
        self.port = _free_port()
        self.manifest = root / "etc/kubernetes/manifests/haproxy-apiserver.yaml"
        self.staging = root / "etc/kubernetes/haproxy-apiserver.yaml.new"
        self.previous = root / "etc/kubernetes/haproxy-apiserver.yaml.prev"
        self.kubelet_config = root / "var/lib/kubelet/config.yaml"
        self.dropin = root / "etc/systemd/system/kubelet.service.d/20-standalone.conf"
        self.central = root / "mnt/k8s/haproxy/haproxy.cfg"
        self.calls = root / "systemctl.log"
        self.active = root / "kubelet.active"
        self.bin = root / "bin"
        self.bin.mkdir(parents=True)
        self.central.parent.mkdir(parents=True)
        self._stub("sleep", "exit 0")
        self._stub("podman", 'exit "${PODMAN_RC:-0}"')
        self._stub(
            "systemctl",
            textwrap.dedent(
                f"""\
                echo "$*" >> "{self.calls}"
                case "$1" in
                  is-active) [ -f "{self.active}" ] ;;
                  restart) [ "${{RESTART_FAILS:-0}}" = 1 ] && exit 1; touch "{self.active}" ;;
                  stop) rm -f "{self.active}" ;;
                  *) exit 0 ;;
                esac
                """
            ),
        )

    def _stub(self, name: str, body: str) -> None:
        path = self.bin / name
        path.write_text("#!/bin/bash\n" + body + "\n", encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IEXEC)

    def render(self) -> str:
        text = _render(
            SCRIPT,
            haproxy_image="docker.io/library/haproxy:3.4.9-alpine",
            k8s_apiserver_lb_port=self.port,
            k8s_client_mount_path=str(self.root / "mnt/k8s"),
        )
        for absolute in ("/etc/kubernetes", "/var/lib/kubelet", "/etc/systemd/system", "/tmp/crio-storage"):
            text = text.replace(absolute, f"{self.root}{absolute}")
        return text

    def run(self, *, listener: bool = True, podman_rc: int = 0, restart_fails: bool = False):
        script = self.root / "lb.sh"
        script.write_text(self.render(), encoding="utf-8")
        env = {
            **os.environ,
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "PODMAN_RC": str(podman_rc),
            "RESTART_FAILS": "1" if restart_fails else "0",
        }
        with _listener(self.port, listener):
            return subprocess.run(
                ["bash", str(script)], capture_output=True, text=True, timeout=60, check=False, env=env
            )

    def systemctl(self) -> list[str]:
        """Every systemctl call of the runs so far."""
        return self.calls.read_text(encoding="utf-8").splitlines() if self.calls.exists() else []

    def changes(self) -> list[str]:
        """The systemctl calls that change state; the read-only is-active query is left out."""
        return [call for call in self.systemctl() if not call.startswith("is-active")]

    def leftovers(self) -> list[str]:
        """Files of an earlier or failed run that must not be left behind."""
        return [str(path.name) for path in (self.staging, self.previous) if path.exists()]

    def join(self, manifest: str | None = OLD_MANIFEST) -> None:
        """Make this node look like an already joined one."""
        self.kubelet_config.parent.mkdir(parents=True, exist_ok=True)
        self.kubelet_config.write_text(JOINED_KUBELET_CONFIG, encoding="utf-8")
        self.active.touch()
        if manifest is not None:
            self.manifest.parent.mkdir(parents=True, exist_ok=True)
            self.manifest.write_text(manifest, encoding="utf-8")


@pytest.fixture(name="node")
def node_fixture(tmp_path):
    sandbox = Node(tmp_path)
    sandbox.central.write_text("global\n  daemon\n", encoding="utf-8")
    return sandbox


def _nothing_changed(node: Node) -> bool:
    return not (node.manifest.exists() or node.kubelet_config.exists() or node.dropin.exists() or node.leftovers())


def test_missing_central_configuration_stops_before_any_change(node):
    """ORCH_UT_645 (R-4): a missing central file fails the run and changes nothing."""
    node.central.unlink()
    result = node.run()
    assert result.returncode == 1 and "is missing or empty" in result.stderr
    assert _nothing_changed(node) and node.changes() == []


def test_invalid_haproxy_configuration_stops_before_any_change(node):
    """ORCH_UT_646 (R-4): an invalid configuration fails the run before the manifest or the kubelet is touched."""
    result = node.run(podman_rc=1)
    assert result.returncode != 0
    assert _nothing_changed(node) and node.changes() == []


def test_rebooting_node_with_an_invalid_shared_configuration_keeps_its_state(node):
    """ORCH_UT_647 (failover Story, question 1): a rebooting joined node stops with an error and changes nothing.

    The boot script validates the shared haproxy.cfg first. When it is invalid the run fails before the
    manifest, the kubelet configuration and the kubelet are touched; the proxy itself is restored by
    fixing the file or copying haproxy.cfg.prev back.
    """
    node.join()
    result = node.run(podman_rc=1)
    assert result.returncode != 0
    assert node.manifest.read_text(encoding="utf-8") == OLD_MANIFEST
    assert node.kubelet_config.read_text(encoding="utf-8") == JOINED_KUBELET_CONFIG
    assert node.active.exists() and node.changes() == [] and not node.leftovers()


def test_kubelet_restart_failure_undoes_the_standalone_setup(node):
    """ORCH_UT_648 (R-4): a failed kubelet restart removes the staged manifest, the standalone files and stops the kubelet."""
    result = node.run(restart_fails=True)
    assert result.returncode != 0 and "undoing the changes of this run" in result.stderr
    assert _nothing_changed(node)
    calls = node.systemctl()
    assert calls[-2:] == ["daemon-reload", "stop kubelet.service"] and not node.active.exists()


def test_listener_timeout_undoes_the_standalone_setup(node):
    """ORCH_UT_649 (R-4): when the listener never starts the run removes what it created and stops the kubelet."""
    result = node.run(listener=False)
    assert result.returncode == 1 and "did not start on 127.0.0.1" in result.stderr
    assert _nothing_changed(node) and "stop kubelet.service" in node.systemctl()


def test_successful_retry_after_a_failed_run_ends_in_the_standalone_state(node):
    """ORCH_UT_650 (R-4): a retry after a failed run starts clean and succeeds, with no backup left."""
    assert node.run(listener=False).returncode == 1
    result = node.run()
    assert result.returncode == 0 and "is listening on 127.0.0.1" in result.stdout
    assert node.manifest.exists() and node.kubelet_config.exists() and node.dropin.exists()
    assert not node.leftovers() and node.active.exists()


def test_first_run_success_leaves_no_staging_or_backup(node):
    """ORCH_UT_651: the success path keeps the manifest, the kubelet configuration and the drop-in only."""
    result = node.run()
    assert result.returncode == 0
    assert "kind: Pod" in node.manifest.read_text(encoding="utf-8")
    assert "KUBELET_KUBECONFIG_ARGS" in node.dropin.read_text(encoding="utf-8")
    assert not node.leftovers()


def test_listener_timeout_on_a_joined_node_never_removes_its_kubelet_configuration(node):
    """ORCH_UT_652 (R-4): a reboot of a joined node whose listener fails keeps its kubelet configuration and manifest."""
    node.join()
    first = node.run()
    assert first.returncode == 0
    node.calls.unlink()
    result = node.run(listener=False)
    assert result.returncode == 1
    assert node.kubelet_config.read_text(encoding="utf-8") == JOINED_KUBELET_CONFIG
    assert node.manifest.exists() and node.active.exists()
    assert node.changes() == [] and not node.leftovers()


def test_failed_manifest_change_on_a_joined_node_restores_the_previous_manifest(node):
    """ORCH_UT_653 (R-4): a changed manifest that cannot start is rolled back and the kubelet is restarted on it."""
    node.join()
    result = node.run(listener=False)
    assert result.returncode == 1
    assert node.manifest.read_text(encoding="utf-8") == OLD_MANIFEST
    assert node.kubelet_config.read_text(encoding="utf-8") == JOINED_KUBELET_CONFIG
    assert node.systemctl()[-1] == "restart kubelet.service" and node.active.exists()
    assert not node.leftovers()


def test_restarted_proxy_reads_the_shared_file_and_the_reloader_keeps_the_last_good_configuration():
    """ORCH_UT_654 (failover Story, question 1): the pod reads the shared file on every start; a running proxy ignores an invalid change."""
    pod = _render(
        PROVISION_COMMON / "templates" / "haproxy" / "haproxy-apiserver.yaml.j2",
        haproxy_image="docker.io/library/haproxy:3.4.9-alpine",
        k8s_apiserver_lb_port=16443,
        k8s_client_mount_path="/mnt/k8s",
    )
    spec = yaml.safe_load(pod)["spec"]
    containers = {container["name"]: container for container in spec["containers"]}
    assert containers["haproxy"]["args"][-2:] == ["-f", "/etc/haproxy/haproxy.cfg"]
    assert "livenessProbe" in containers["haproxy"]
    volume = next(item for item in spec["volumes"] if item["name"] == "haproxy-config")
    assert volume["hostPath"]["path"] == "/mnt/k8s/haproxy"
    reloader = containers["config-reloader"]["args"][0]
    check = reloader.index("haproxy -c -f")
    assert check < reloader.index("keeping the running configuration") < reloader.index("echo reload")
