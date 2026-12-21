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

"""Contracts for the node-local HAProxy failover, reload and reboot checks."""

from types import SimpleNamespace

import pytest
from library.functions import _kubernetes_helpers as helpers
from library.functions import kubernetes_haproxy_recovery_pxeboot_func as recovery
from library.vars.pxeboot_vars import (
    KUBERNETES_HAPROXY_CONFIG_BACKUP,
    KUBERNETES_HAPROXY_CONFIG_SEPARATOR,
    PXEBOOT_COMMANDS,
)

CONTROL = "service_kube_control_plane_first_rhel_10_2_x86_64"
CONTROL_SECONDARY = "service_kube_control_plane_rhel_10_2_x86_64"
WORKER = "service_kube_node_rhel_10_2_x86_64"
NETWORK_SPEC = {
    "Networks": [
        {
            "admin_network": {
                "subnet": "192.0.2.0",
                "netmask_bits": "24",
                "additional_subnets": [
                    {"subnet": "198.51.100.0", "netmask_bits": "24"},
                    {"subnet": "203.0.113.0", "netmask_bits": "24"},
                ],
            }
        }
    ]
}
HEALTHY = "manifest=present\nkube_vip=missing\ntls=ok\nsan=ok\nreadyz=ok\n"
ORIGINAL_MD5 = "a" * 32
VALID_MD5 = "b" * 32
INVALID_MD5 = "c" * 32
CONFIG = (
    "frontend apiserver\n  bind 127.0.0.1:16443\nbackend apiservers\n"
    "  server cp-1 192.0.2.10:6443\n  server cp-2 198.51.100.30:6443\n"
)


def _row(name, address, group=WORKER):
    return {"HOSTNAME": name, "ADMIN_IP": address, "EXPECTED_FUNCTIONAL_GROUP": group}


MULTI_ROWS = [
    _row("cp-1", "192.0.2.10", CONTROL),
    _row("cp-2", "198.51.100.30", CONTROL_SECONDARY),
    _row("worker-1", "198.51.100.20"),
    _row("worker-2", "203.0.113.30"),
]
WORKERS_ELSEWHERE_ROWS = [
    _row("cp-1", "192.0.2.10", CONTROL),
    _row("worker-1", "198.51.100.20"),
]


def test_backend_state_reads_the_last_haproxy_server_line():
    """ORCH_UT_540: A DOWN or UP server line is recognised and anything else is empty."""
    down = "[WARNING] (8) : Server apiservers/cp-2 is DOWN, reason: Layer4 timeout."
    up = "[WARNING] (8) : Server apiservers/cp-2 is UP, reason: Layer7 check passed, code: 200."
    assert helpers.haproxy_backend_state(down) == "down"
    assert helpers.haproxy_backend_state(up) == "up"
    assert helpers.haproxy_backend_state("") == ""
    assert helpers.haproxy_backend_state("Server other/cp-2 is DOWN") == ""


def test_reloader_outcome_distinguishes_reload_from_rejection():
    """ORCH_UT_541: The reloader line for one checksum is a reload, a rejection or nothing."""
    log = (
        f"watching /etc/haproxy/haproxy.cfg (md5 {ORIGINAL_MD5})\n"
        f"reloaded haproxy through the master socket (md5 {VALID_MD5})\n"
        f"invalid config md5 {INVALID_MD5}, keeping the running configuration"
    )
    assert helpers.reloader_outcome(log, VALID_MD5) == "reloaded"
    assert helpers.reloader_outcome(log, INVALID_MD5) == "invalid"
    assert helpers.reloader_outcome(log, ORIGINAL_MD5) == ""
    assert helpers.reloader_outcome("", VALID_MD5) == ""


class FakeCluster:  # pylint: disable=too-few-public-methods
    """Answer the fixed node commands of the HAProxy checks from one in-memory cluster."""

    def __init__(self, rows, *, reload_invalid=False, never_down=False):
        self.rows = rows
        self.md5 = ORIGINAL_MD5
        self.reload_invalid = reload_invalid
        self.never_down = never_down
        self.parked = False
        self.log = []
        self.reloader_last = f"watching /etc/haproxy/haproxy.cfg (md5 {ORIGINAL_MD5})"

    def remote(
        self, _host, row, command
    ):  # pylint: disable=too-many-return-statements,too-many-branches
        """Return the canned reply of one fixed node command."""
        self.log.append((row["HOSTNAME"], command))
        ok = SimpleNamespace(rc=0, stdout="", stderr="")
        cmds = PXEBOOT_COMMANDS
        if command == cmds["kubernetes_endpoint_probe"]:
            return SimpleNamespace(rc=0, stdout=HEALTHY, stderr="")
        if command == cmds["kubernetes_haproxy_central_config"]:
            out = (
                f"config_dir=/d\nconfig_md5={self.md5}\nconfig_valid=ok\n"
                f"{KUBERNETES_HAPROXY_CONFIG_SEPARATOR}\n{CONFIG}"
            )
            return SimpleNamespace(rc=0, stdout=out, stderr="")
        if command == cmds["kubernetes_apiserver_park"]:
            self.parked = True
            return ok
        if command == cmds["kubernetes_apiserver_unpark"]:
            self.parked = False
            return ok
        if command == cmds["kubernetes_apiserver_ready"] % row["ADMIN_IP"]:
            stopped = self.parked and row["HOSTNAME"] == "cp-2"
            return SimpleNamespace(rc=1 if stopped else 0, stdout="", stderr="")
        if command == cmds["kubernetes_haproxy_backend_state"] % "cp-2":
            down = self.parked and not self.never_down
            state = "DOWN" if down else "UP"
            return SimpleNamespace(
                rc=0, stdout=f"Server apiservers/cp-2 is {state}, reason: x\n", stderr=""
            )
        if command in (
            cmds["kubernetes_nodes_through_local_endpoint"],
            cmds["kubernetes_readyz_through_kubelet_endpoint"],
        ):
            nodes = command == cmds["kubernetes_nodes_through_local_endpoint"]
            return SimpleNamespace(
                rc=0, stdout="node/cp-1\nnode/cp-2\n" if nodes else "ok", stderr=""
            )
        if command == cmds["kubernetes_haproxy_config_backup"]:
            return ok
        if command == cmds["kubernetes_haproxy_config_restore"]:
            self.md5 = ORIGINAL_MD5
            self.reloader_last = f"reloaded haproxy through the master socket (md5 {ORIGINAL_MD5})"
            return ok
        if "haproxy.cfg.fvt-new" in command and "echo '" in command:
            invalid = "omnia-fvt-invalid-directive" in command
            self.md5 = INVALID_MD5 if invalid else VALID_MD5
            if invalid and not self.reload_invalid:
                self.reloader_last = (
                    f"invalid config md5 {self.md5}, keeping the running configuration"
                )
            else:
                self.reloader_last = f"reloaded haproxy through the master socket (md5 {self.md5})"
            return ok
        if command == cmds["kubernetes_haproxy_node_sync"]:
            out = (
                f"config_md5={self.md5}\nhaproxy=running\nreloader=running\n"
                f"reloader_last={self.reloader_last}\n"
            )
            return SimpleNamespace(rc=0, stdout=out, stderr="")
        if command == cmds["kubernetes_haproxy_container_id"]:
            return SimpleNamespace(rc=0, stdout="container-1\n", stderr="")
        raise AssertionError(f"unexpected command: {command}")


@pytest.fixture(name="cluster")
def _cluster(monkeypatch):
    """Wire the recovery module to a fake multi-subnet cluster with no real waiting."""

    def wire(rows=None, markers="fault_injection,reboot", **options):
        rows = rows or MULTI_ROWS
        fake = FakeCluster(rows, **options)
        monkeypatch.setenv("OMNIA_FVT_AUTHORIZED_MARKERS", markers)
        monkeypatch.setattr(
            recovery, "_context", lambda host: ({"network_spec": NETWORK_SPEC}, rows, rows[0], {})
        )
        monkeypatch.setattr(recovery, "remote_command", fake.remote)
        monkeypatch.setattr(recovery, "_central_config", _fake_central(fake))
        monkeypatch.setattr(recovery.time, "sleep", lambda _seconds: None)
        for name in (
            "KUBERNETES_HAPROXY_FAILOVER_WINDOW_SECONDS",
            "KUBERNETES_APISERVER_STOP_TIMEOUT_SECONDS",
            "KUBERNETES_APISERVER_RESTORE_TIMEOUT_SECONDS",
            "KUBERNETES_HAPROXY_RELOAD_WINDOW_SECONDS",
        ):
            monkeypatch.setattr(recovery, name, 0)
        return fake

    return wire


def _fake_central(fake):
    def central(host, control):
        text = fake.remote(
            host, control, PXEBOOT_COMMANDS["kubernetes_haproxy_central_config"]
        ).stdout
        values, config = helpers.split_haproxy_config_probe(text)
        return values, helpers.parse_haproxy_config(config)

    return central


def test_failover_checks_are_skipped_without_their_marker(cluster):
    """ORCH_UT_542: No fault is injected unless the fault_injection marker is selected."""
    fake = cluster(markers="")
    for check in (
        recovery.check_kubernetes_haproxy_api_server_failover,
        recovery.check_kubernetes_haproxy_config_reload,
    ):
        result = check(None)
        assert result["success"] and result["skipped"]
        assert "fault_injection" in str(result["details"]["fields"])
    result = recovery.check_kubernetes_haproxy_reboot_recovery(None)
    assert result["skipped"] and "reboot" in str(result["details"]["fields"])
    assert fake.log == []


def test_checks_are_skipped_when_the_control_planes_share_one_subnet(cluster):
    """ORCH_UT_543: Control planes in one subnet use kube-vip, so no HAProxy check runs."""
    fake = cluster(rows=WORKERS_ELSEWHERE_ROWS)
    for check in (
        recovery.check_kubernetes_haproxy_api_server_failover,
        recovery.check_kubernetes_haproxy_config_reload,
        recovery.check_kubernetes_haproxy_reboot_recovery,
        recovery.check_kubernetes_haproxy_after_ordered_reboot,
    ):
        result = check(None)
        assert result["success"] and result["skipped"]
        assert "kube-vip" in str(result["details"]["fields"])
    assert fake.log == []


def test_failover_passes_when_every_node_keeps_the_api_and_sees_the_backend_down(cluster):
    """ORCH_UT_544: One API server stops, the others serve the API, and it is restored."""
    fake = cluster()
    result = recovery.check_kubernetes_haproxy_api_server_failover(None)
    assert result["success"], result["error"]
    fields = str(result["details"]["fields"])
    assert "cp-2" in fields and "cp-1" in fields and "worker-2" in fields
    assert not fake.parked
    parked_nodes = [
        name
        for name, command in fake.log
        if command == PXEBOOT_COMMANDS["kubernetes_apiserver_park"]
    ]
    assert parked_nodes == ["cp-2"]


def test_failover_fails_when_haproxy_never_marks_the_backend_down_and_still_restores(cluster):
    """ORCH_UT_545: A backend that stays UP fails the case, and the API server is still restored."""
    fake = cluster(never_down=True)
    result = recovery.check_kubernetes_haproxy_api_server_failover(None)
    assert not result["success"]
    assert "not failed over" in result["error"]
    assert not fake.parked


def test_failover_restores_the_api_server_when_a_probe_raises(cluster, monkeypatch):
    """ORCH_UT_546: An unexpected error after the fault still puts the API server back."""
    fake = cluster()

    def broken(_host, _row):
        raise RuntimeError("probe broke")

    monkeypatch.setattr(recovery, "_api_through_endpoint", broken)
    result = recovery.check_kubernetes_haproxy_api_server_failover(None)
    assert not result["success"] and "probe broke" in result["error"]
    assert not fake.parked


def test_reload_accepts_a_valid_change_rejects_an_invalid_one_and_restores(cluster):
    """ORCH_UT_547: Valid reloads, invalid is kept out, and the original file is restored."""
    fake = cluster()
    result = recovery.check_kubernetes_haproxy_config_reload(None)
    assert result["success"], result["error"]
    assert fake.md5 == ORIGINAL_MD5
    commands = [command for _name, command in fake.log]
    assert PXEBOOT_COMMANDS["kubernetes_haproxy_config_backup"] in commands
    assert PXEBOOT_COMMANDS["kubernetes_haproxy_config_restore"] in commands
    assert KUBERNETES_HAPROXY_CONFIG_BACKUP in PXEBOOT_COMMANDS["kubernetes_haproxy_config_restore"]


def test_reload_fails_when_an_invalid_configuration_is_applied(cluster):
    """ORCH_UT_548: A node that reloads an invalid haproxy.cfg fails the case."""
    fake = cluster(reload_invalid=True)
    result = recovery.check_kubernetes_haproxy_config_reload(None)
    assert not result["success"]
    assert "invalid change not handled correctly" in result["error"]
    assert fake.md5 == ORIGINAL_MD5


def test_reload_does_not_start_when_the_shared_configuration_is_invalid(cluster, monkeypatch):
    """ORCH_UT_549: The test refuses to change a shared haproxy.cfg that is already rejected."""
    fake = cluster()
    original = _fake_central(fake)

    def rejected(host, control):
        values, config = original(host, control)
        return {**values, "config_valid": "failed"}, config

    monkeypatch.setattr(recovery, "_central_config", rejected)
    result = recovery.check_kubernetes_haproxy_config_reload(None)
    assert not result["success"] and "must be present and valid" in result["error"]
    assert not any("fvt-new" in command for _name, command in fake.log)


def test_reboot_recovery_reboots_one_worker_and_one_secondary_control_plane(cluster, monkeypatch):
    """ORCH_UT_550: The primary control plane is never rebooted; its observer stays up."""
    fake = cluster()
    rebooted = []
    original = fake.remote

    def remote(host, row, command):
        if command == PXEBOOT_COMMANDS["node_reboot"]:
            rebooted.append(row["HOSTNAME"])
            return SimpleNamespace(rc=0, stdout="", stderr="")
        if command == PXEBOOT_COMMANDS["node_boot_id"]:
            return SimpleNamespace(rc=0, stdout="boot-1\n", stderr="")
        return original(host, row, command)

    monkeypatch.setattr(recovery, "remote_command", remote)
    monkeypatch.setattr(recovery, "_cluster_node_name", lambda host, observer, row: row["HOSTNAME"])
    monkeypatch.setattr(recovery, "_wait_for_new_boot", lambda host, row, previous: True)
    monkeypatch.setattr(recovery, "wait_for_cloud_init", lambda *args: (True, ""))
    monkeypatch.setattr(recovery, "wait_for_remote_command", lambda *args: (True, ""))
    monkeypatch.setattr(recovery, "_wait_for_etcd_health", lambda host: {"success": True})
    fake.md5 = ORIGINAL_MD5
    fake.reloader_last = f"reloaded haproxy through the master socket (md5 {ORIGINAL_MD5})"
    result = recovery.check_kubernetes_haproxy_reboot_recovery(None)
    assert result["success"], result["error"]
    assert rebooted == ["worker-1", "cp-2"]


def test_after_ordered_reboot_reports_every_failed_check(cluster, monkeypatch):
    """ORCH_UT_551: The post-reboot check passes only when all three endpoint checks pass."""
    cluster()
    passed = {"success": True, "skipped": False, "details": {"fields": []}, "error": ""}
    failed = {
        "success": False,
        "skipped": False,
        "details": {"fields": []},
        "error": "node drifted",
    }
    monkeypatch.setattr(recovery, "check_kubernetes_api_endpoint", lambda host: passed)
    monkeypatch.setattr(recovery, "check_kubernetes_haproxy_central_config", lambda host: passed)
    monkeypatch.setattr(recovery, "check_kubernetes_haproxy_config_sync", lambda host: passed)
    assert recovery.check_kubernetes_haproxy_after_ordered_reboot(None)["success"]
    monkeypatch.setattr(recovery, "check_kubernetes_haproxy_config_sync", lambda host: failed)
    result = recovery.check_kubernetes_haproxy_after_ordered_reboot(None)
    assert not result["success"] and "Configuration on every node" in result["error"]
