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

"""Failover, reload and reboot verification for the node-local HAProxy API endpoint.

Covers the ER-ORCH-012 HAProxy failover and reboot evidence Story:

- TC-FVT-017: the API stays reachable through 127.0.0.1:16443 when one API server stops
  (``fault_injection``)
- TC-FVT-030: the config-reloader hot-reloads a valid shared ``haproxy.cfg`` and keeps the
  running configuration when the file is invalid (``fault_injection``)
- AC-022 reboot evidence: a rebooted worker and a rebooted control plane return with a
  working local endpoint and the central configuration (``reboot``)
- The same endpoint and configuration checks after the ordered all-node reboot (``reboot``)

Every mutation restores the original state in a ``finally`` block and reports a failed
restore so the operator can finish it by hand.
"""

import time
from typing import Any, Callable, Dict

from ..vars.pxeboot_vars import (
    KUBERNETES_APISERVER_MANIFEST,
    KUBERNETES_APISERVER_PARKED_MANIFEST,
    KUBERNETES_APISERVER_RESTORE_TIMEOUT_SECONDS,
    KUBERNETES_APISERVER_STOP_TIMEOUT_SECONDS,
    KUBERNETES_CONTROL_PLANE_PREFIX,
    KUBERNETES_HAPROXY_CONFIG_BACKUP,
    KUBERNETES_HAPROXY_FAILOVER_WINDOW_SECONDS,
    KUBERNETES_HAPROXY_INVALID_BOOT_OBSERVE_SECONDS,
    KUBERNETES_HAPROXY_RELOAD_WINDOW_SECONDS,
    KUBERNETES_LOCAL_ENDPOINT_URL,
    PXEBOOT_COMMANDS,
    RECOVERY_POLL_SECONDS,
    RECOVERY_WAIT_TIMEOUT_SECONDS,
)
from ._kubernetes_helpers import (
    endpoint_probe_problems,
    haproxy_backend_state,
    haproxy_sync_problems,
    is_haproxy_endpoint_mode,
    parse_endpoint_probe,
    reloader_outcome,
)
from ._pxeboot_helpers import (
    group_fields,
    marker_is_authorized,
    remote_command,
    report_poll_progress,
    runtime_exception,
    runtime_result,
    wait_for_cloud_init,
    wait_for_remote_command,
)
from ._workload_helpers import kubernetes_context as _context
from ._workload_helpers import optional_skip as _skip
from .kubernetes_endpoint_pxeboot_func import (
    _central_config,
    check_kubernetes_api_endpoint,
    check_kubernetes_haproxy_central_config,
    check_kubernetes_haproxy_config_sync,
)
from .kubernetes_recovery_pxeboot_func import (
    _cluster_node_name,
    _wait_for_etcd_health,
    _wait_for_new_boot,
)

_FLAT_REASON = "Kubernetes control planes share one admin subnet; the kube-vip endpoint is used"
_FAULT_POLL_SECONDS = 5
_VALID_RELOAD_LINE = "# omnia-fvt reload probe"
_INVALID_RELOAD_LINE = "omnia-fvt-invalid-directive"

Outcomes = dict[str, tuple[bool, str]]


def _gate(host, marker: str, action: str):
    """Return ``(skip_reason, rows, control)``; the reason is empty when the test may run."""
    if not marker_is_authorized(marker):
        return f"Select the {marker} marker to authorize {action}", None, None
    context, rows, control, _config = _context(host)
    if not rows:
        return "No Kubernetes nodes are mapped", None, None
    if not is_haproxy_endpoint_mode(rows, context.get("network_spec") or {}):
        return _FLAT_REASON, None, None
    return "", rows, control


def _is_control(row) -> bool:
    return row["EXPECTED_FUNCTIONAL_GROUP"].startswith(KUBERNETES_CONTROL_PLANE_PREFIX)


def _poll(
    condition: Callable[[], bool],
    timeout: int,
    label: str,
    interval: int = _FAULT_POLL_SECONDS,
) -> bool:
    """Poll ``condition`` until it is true or ``timeout`` seconds pass."""
    started = time.monotonic()
    attempt = 0
    while not condition():
        if time.monotonic() - started >= timeout:
            return False
        attempt += 1
        report_poll_progress(label, attempt, started, timeout)
        time.sleep(interval)
    return True


def _endpoint_problems(host, row) -> list[str]:
    """Return the problems of one node's local API endpoint (empty when healthy)."""
    result = remote_command(host, row, PXEBOOT_COMMANDS["kubernetes_endpoint_probe"])
    if result.rc != 0:
        return [f"endpoint probe failed (rc={result.rc})"]
    return endpoint_probe_problems(parse_endpoint_probe(result.stdout))


def _api_through_endpoint(host, row) -> bool:
    """Return whether this node reaches the API through its own local proxy.

    A control plane lists nodes with the admin kubeconfig; a worker reads /readyz with its
    kubelet identity, which is not allowed to list nodes.
    """
    if _is_control(row):
        result = remote_command(
            host, row, PXEBOOT_COMMANDS["kubernetes_nodes_through_local_endpoint"]
        )
        return result.rc == 0 and bool(result.stdout.strip())
    result = remote_command(
        host, row, PXEBOOT_COMMANDS["kubernetes_readyz_through_kubelet_endpoint"]
    )
    return result.rc == 0 and result.stdout.strip() == "ok"


def _backend_state(host, row, backend: str) -> str:
    """Return ``up``, ``down`` or empty: the last state this node's HAProxy logged."""
    command = PXEBOOT_COMMANDS["kubernetes_haproxy_backend_state"] % backend
    return haproxy_backend_state(remote_command(host, row, command).stdout)


def _api_server_ready(host, row) -> bool:
    command = PXEBOOT_COMMANDS["kubernetes_apiserver_ready"] % row["ADMIN_IP"]
    return remote_command(host, row, command).rc == 0


def _backend_name(config: dict, row) -> str:
    """Return the HAProxy backend name of a control plane from the central configuration."""
    for name, address, _port in config["backends"]:
        if address == row["ADMIN_IP"]:
            return name
    raise ValueError(f"{row['HOSTNAME']} ({row['ADMIN_IP']}) is not a backend in haproxy.cfg")


def _manual_restore_hint(victim) -> str:
    return (
        f"MANUAL ACTION: on {victim['HOSTNAME']} run "
        f"'mv {KUBERNETES_APISERVER_PARKED_MANIFEST} {KUBERNETES_APISERVER_MANIFEST}'"
    )


def _restore_api_server(host, victim) -> bool:
    """Put the API server manifest back and wait until it is ready."""
    try:
        remote_command(host, victim, PXEBOOT_COMMANDS["kubernetes_apiserver_unpark"])
        return _poll(
            lambda: _api_server_ready(host, victim),
            KUBERNETES_APISERVER_RESTORE_TIMEOUT_SECONDS,
            f"{victim['HOSTNAME']} API server restore",
        )
    except (OSError, RuntimeError, ValueError):
        return False


def _observe_failover(host, survivors, backend: str, stopped: bool) -> Outcomes:
    """Poll every surviving node until it serves the API and logs the backend DOWN."""
    if not stopped:
        return {row["HOSTNAME"]: (False, "fault was not injected") for row in survivors}
    outcomes: Outcomes = {}
    started = time.monotonic()
    pending = list(survivors)
    while pending:
        for row in list(pending):
            if _api_through_endpoint(host, row) and _backend_state(host, row, backend) == "down":
                elapsed = int(time.monotonic() - started)
                detail = f"API reachable, {backend} DOWN after {elapsed}s"
                outcomes[row["HOSTNAME"]] = (True, detail)
                pending.remove(row)
        if not pending or time.monotonic() - started >= KUBERNETES_HAPROXY_FAILOVER_WINDOW_SECONDS:
            break
        time.sleep(_FAULT_POLL_SECONDS)
    for row in pending:
        reachable = "reachable" if _api_through_endpoint(host, row) else "NOT reachable"
        state = _backend_state(host, row, backend) or "no state logged"
        outcomes[row["HOSTNAME"]] = (False, f"API {reachable}, backend state: {state}")
    return outcomes


def _restore_report(host, victim, survivors, backend: str) -> tuple[list, list[str]]:
    """Restore the API server, confirm the backend comes back, and report both."""
    restored = _restore_api_server(host, victim)
    fields: list = [("API server restored", "passed" if restored else "FAILED")]
    if not restored:
        return fields, [f"the API server did not return; {_manual_restore_hint(victim)}"]
    observer = survivors[0]
    back = _poll(
        lambda: _backend_state(host, observer, backend) == "up",
        KUBERNETES_APISERVER_RESTORE_TIMEOUT_SECONDS,
        f"{backend} backend UP",
    )
    state = "passed" if back else "FAILED"
    fields.append((f"HAProxy marks {backend} UP", f"{state} ({observer['HOSTNAME']})"))
    return fields, [] if back else [f"HAProxy did not mark {backend} UP again"]


def _failure_hint(host, victim) -> str:
    """Restore the API server after an unexpected error; return a hint when that fails."""
    return "" if _restore_api_server(host, victim) else f"; {_manual_restore_hint(victim)}"


def _failover_target(host, rows, control):
    """Return ``(victim, backend, survivors)`` after checking every endpoint is healthy."""
    candidates = [r for r in rows if _is_control(r) and r["HOSTNAME"] != control["HOSTNAME"]]
    if not candidates:
        return None
    victim = candidates[0]
    backend = _backend_name(_central_config(host, control)[1], victim)
    unhealthy = [r["HOSTNAME"] for r in rows if _endpoint_problems(host, r)]
    if unhealthy:
        raise RuntimeError(f"Local endpoint not healthy before the fault: {unhealthy}")
    survivors = [r for r in rows if r["HOSTNAME"] != victim["HOSTNAME"]]
    stale = [r["HOSTNAME"] for r in survivors if _backend_state(host, r, backend) == "down"]
    if stale:
        raise RuntimeError(f"{backend} is already logged DOWN on {stale}; wait for it to come UP")
    return victim, backend, survivors


def _failover_result(summary: str, target: tuple, outcomes: Outcomes, restore: tuple):
    """Build the failover result from the per-node outcomes and the restore report."""
    victim, backend, survivors = target
    failed = sorted(name for name, (ok, _detail) in outcomes.items() if not ok)
    window = KUBERNETES_HAPROXY_FAILOVER_WINDOW_SECONDS
    error = restore[1] + (
        [f"not failed over within {window}s: {', '.join(failed)}"] if failed else []
    )
    fields = [
        ("Stopped API server", f"{victim['HOSTNAME']} ({victim['ADMIN_IP']})"),
        ("HAProxy backend", backend),
        ("Window", f"{window}s"),
        ("Local endpoint", KUBERNETES_LOCAL_ENDPOINT_URL),
        *group_fields(survivors, outcomes),
        *restore[0],
    ]
    return runtime_result(not error, summary, fields, "; ".join(error))


def check_kubernetes_haproxy_api_server_failover(host) -> Dict[str, Any]:
    """TC-FVT-017: stop one API server and prove every other node still reaches the API."""
    summary = "Kubernetes API failover through the node-local HAProxy"
    parked = False
    victim = None
    try:
        reason, rows, control = _gate(host, "fault_injection", "stopping one API server")
        if reason:
            return _skip(summary, reason)
        target = _failover_target(host, rows, control)
        if target is None:
            return _skip(summary, "At least two control-plane nodes are required")
        victim, backend, survivors = target
        if remote_command(host, victim, PXEBOOT_COMMANDS["kubernetes_apiserver_park"]).rc != 0:
            raise RuntimeError(f"Could not stop the API server on {victim['HOSTNAME']}")
        parked = True
        stopped = _poll(
            lambda: not _api_server_ready(host, victim),
            KUBERNETES_APISERVER_STOP_TIMEOUT_SECONDS,
            f"{victim['HOSTNAME']} API server stop",
        )
        outcomes = _observe_failover(host, survivors, backend, stopped)
        restore = _restore_report(host, victim, survivors, backend)
        parked = False
        return _failover_result(summary, (victim, backend, survivors), outcomes, restore)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        hint = _failure_hint(host, victim) if parked else ""
        return runtime_exception(summary, RuntimeError(f"{exc}{hint}"))


def _node_sync_values(host, row) -> dict[str, str]:
    result = remote_command(host, row, PXEBOOT_COMMANDS["kubernetes_haproxy_node_sync"])
    return parse_endpoint_probe(result.stdout) if result.rc == 0 else {}


def _container_ids(host, rows) -> dict[str, str]:
    command = PXEBOOT_COMMANDS["kubernetes_haproxy_container_id"]
    return {r["HOSTNAME"]: remote_command(host, r, command).stdout.strip() for r in rows}


def _wait_for_reloader(host, rows, md5: str, expected: str) -> Outcomes:
    """Wait for every node's config-reloader to report ``expected`` for ``md5``."""
    pending = {r["HOSTNAME"]: r for r in rows}
    outcomes: Outcomes = {}
    started = time.monotonic()
    while pending:
        for name, row in list(pending.items()):
            last = _node_sync_values(host, row).get("reloader_last", "")
            if reloader_outcome(last, md5) == expected:
                del pending[name]
                outcomes[name] = (True, f"reloader: {last}")
        if not pending or time.monotonic() - started >= KUBERNETES_HAPROXY_RELOAD_WINDOW_SECONDS:
            break
        time.sleep(RECOVERY_POLL_SECONDS)
    for name, row in pending.items():
        last = _node_sync_values(host, row).get("reloader_last", "") or "no reloader state"
        outcomes[name] = (False, f"expected {expected}, reloader: {last}")
    return outcomes


def _reload_scenario(host, rows, control, line: str, expected: str) -> Outcomes:
    """Append ``line`` to the shared haproxy.cfg and judge every node's config-reloader."""
    before = _container_ids(host, rows)
    append = PXEBOOT_COMMANDS["kubernetes_haproxy_config_append"] % line
    if remote_command(host, control, append).rc != 0:
        raise RuntimeError("Could not write the shared haproxy.cfg")
    new_md5 = _central_config(host, control)[0].get("config_md5") or ""
    if not new_md5:
        raise RuntimeError("The shared haproxy.cfg checksum could not be read after the change")
    outcomes = _wait_for_reloader(host, rows, new_md5, expected)
    after = _container_ids(host, rows)
    for row in rows:
        name = row["HOSTNAME"]
        if not outcomes[name][0]:
            continue
        if not before[name] or before[name] != after[name]:
            moved = f"{before[name]} -> {after[name]}"
            outcomes[name] = (False, f"haproxy container restarted ({moved})")
        elif _endpoint_problems(host, row):
            outcomes[name] = (False, "local endpoint unhealthy after the change")
    return outcomes


def _restore_shared_config(host, rows, control, original_md5: str) -> tuple[bool, str]:
    """Copy the original haproxy.cfg back and wait until every node reports its checksum."""
    if remote_command(host, control, PXEBOOT_COMMANDS["kubernetes_haproxy_config_restore"]).rc != 0:
        return False, "FAILED to copy the backup back"

    def in_sync() -> bool:
        return not any(
            haproxy_sync_problems(_node_sync_values(host, r), original_md5) for r in rows
        )

    synced = _poll(
        in_sync,
        KUBERNETES_HAPROXY_RELOAD_WINDOW_SECONDS,
        "HAProxy restored configuration",
        RECOVERY_POLL_SECONDS,
    )
    return synced, f"passed, every node on {original_md5}" if synced else "nodes not yet in sync"


def _reload_result(summary: str, rows, scenarios: tuple, restore: tuple):
    """Build the reload result from both scenarios and the restore of the original file."""
    original_md5, valid, invalid = scenarios
    restored, restore_detail = restore
    total = len(rows)
    fields = [
        ("Window", f"{KUBERNETES_HAPROXY_RELOAD_WINDOW_SECONDS}s (reloader polls every 30s)"),
        ("Original checksum", original_md5),
        ("Valid change reloaded, no restart", f"{sum(ok for ok, _d in valid.values())}/{total}"),
        *group_fields(rows, valid),
        ("Invalid change rejected", f"{sum(ok for ok, _d in invalid.values())}/{total}"),
        *group_fields(rows, invalid),
        ("Original configuration restored", restore_detail),
    ]
    error = [
        f"{label} not handled correctly on every node"
        for label, outcomes in (("valid change", valid), ("invalid change", invalid))
        if not all(ok for ok, _detail in outcomes.values())
    ]
    if not restored:
        error.append(f"restore {KUBERNETES_HAPROXY_CONFIG_BACKUP} over the shared haproxy.cfg")
    return runtime_result(not error, summary, fields, "; ".join(error))


def check_kubernetes_haproxy_config_reload(host) -> Dict[str, Any]:
    """TC-FVT-030: hot reload a valid change; keep the running configuration on an invalid one."""
    summary = "HAProxy configuration reload through the shared haproxy.cfg"
    backed_up = False
    try:
        reason, rows, control = _gate(
            host, "fault_injection", "changing the shared HAProxy configuration"
        )
        if reason:
            return _skip(summary, reason)
        values, _config = _central_config(host, control)
        original_md5 = values.get("config_md5") or ""
        if not original_md5 or values.get("config_valid") != "ok":
            raise RuntimeError("The shared haproxy.cfg must be present and valid before the test")
        if remote_command(host, control, PXEBOOT_COMMANDS["kubernetes_haproxy_config_backup"]).rc:
            raise RuntimeError(f"Could not back up to {KUBERNETES_HAPROXY_CONFIG_BACKUP}")
        backed_up = True
        # The two appends are cumulative on purpose. The first one writes the original file
        # plus a harmless comment, which every reloader must reload. The second one appends
        # the invalid directive to that already changed file, so the checksum differs from
        # both the original and the first change and the reloaders must reject it while the
        # first change keeps running. Only the final restore returns to the original file.
        valid = _reload_scenario(host, rows, control, _VALID_RELOAD_LINE, "reloaded")
        invalid = _reload_scenario(host, rows, control, _INVALID_RELOAD_LINE, "invalid")
        restored, restore_detail = _restore_shared_config(host, rows, control, original_md5)
        backed_up = not restored
        return _reload_result(
            summary, rows, (original_md5, valid, invalid), (restored, restore_detail)
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        hint = f"; restore {KUBERNETES_HAPROXY_CONFIG_BACKUP} over haproxy.cfg" if backed_up else ""
        return runtime_exception(summary, RuntimeError(f"{exc}{hint}"))


def _post_reboot_problems(host, row, observer, name: str, central_md5: str) -> list[str]:
    """Return what is wrong with a node that has returned from a reboot."""
    problems = []
    if not wait_for_cloud_init(host, row, RECOVERY_WAIT_TIMEOUT_SECONDS, RECOVERY_POLL_SECONDS)[0]:
        problems.append("cloud-init did not complete")
    ready_command = PXEBOOT_COMMANDS["kubernetes_node_ready"] % name
    if not wait_for_remote_command(
        host, observer, ready_command, RECOVERY_WAIT_TIMEOUT_SECONDS, RECOVERY_POLL_SECONDS
    )[0]:
        problems.append("Kubernetes node not Ready")
    settled = _poll(
        lambda: not _endpoint_problems(host, row),
        RECOVERY_WAIT_TIMEOUT_SECONDS,
        f"{row['HOSTNAME']} local endpoint",
        RECOVERY_POLL_SECONDS,
    )
    if not settled:
        problems.extend(_endpoint_problems(host, row))
    problems.extend(haproxy_sync_problems(_node_sync_values(host, row), central_md5))
    if _is_control(row) and not _wait_for_etcd_health(host)["success"]:
        problems.append("etcd endpoint health check failed")
    return problems


def _reboot_and_verify(host, row, observer, central_md5: str) -> tuple[bool, str]:
    """Reboot one node and verify its recovery and its local HAProxy endpoint."""
    name = _cluster_node_name(host, observer, row)
    boot = remote_command(host, row, PXEBOOT_COMMANDS["node_boot_id"])
    previous = boot.stdout.strip()
    if boot.rc != 0 or not previous:
        raise RuntimeError(f"Could not read the boot identity of {row['HOSTNAME']}")
    if remote_command(host, row, PXEBOOT_COMMANDS["node_reboot"]).rc not in {0, 255}:
        raise RuntimeError(f"The reboot request failed on {row['HOSTNAME']}")
    if not _wait_for_new_boot(host, row, previous):
        return False, "node did not return after the reboot"
    problems = _post_reboot_problems(host, row, observer, name, central_md5)
    return not problems, "; ".join(problems) or "working local endpoint and central configuration"


def check_kubernetes_haproxy_reboot_recovery(host) -> Dict[str, Any]:
    """AC-022 reboot evidence: reboot one worker and one control plane, then verify the endpoint."""
    summary = "Kubernetes node reboot recovery with the node-local HAProxy"
    try:
        reason, rows, control = _gate(host, "reboot", "a node reboot")
        if reason:
            return _skip(summary, reason)
        workers = [r for r in rows if not _is_control(r)]
        controls = [r for r in rows if _is_control(r) and r["HOSTNAME"] != control["HOSTNAME"]]
        if not workers or not controls:
            return _skip(summary, "At least one worker and two control-plane nodes are required")
        central_md5 = _central_config(host, control)[0].get("config_md5") or ""
        if not central_md5:
            raise RuntimeError("The central haproxy.cfg checksum could not be read")
        targets = [workers[0], controls[0]]
        outcomes = {
            r["HOSTNAME"]: _reboot_and_verify(host, r, control, central_md5) for r in targets
        }
        failed = [name for name, (ok, _detail) in outcomes.items() if not ok]
        fields = [
            ("Local endpoint", KUBERNETES_LOCAL_ENDPOINT_URL),
            ("Central checksum", central_md5),
            ("Readiness observer", control["HOSTNAME"]),
            *group_fields(targets, outcomes),
        ]
        error = f"Recovery failed on: {', '.join(failed)}" if failed else ""
        return runtime_result(not failed, summary, fields, error)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_kubernetes_haproxy_after_ordered_reboot(host) -> Dict[str, Any]:
    """Re-verify the local endpoint and shared configuration after the ordered all-node reboot."""
    summary = "Kubernetes node-local HAProxy after the ordered cluster reboot"
    try:
        reason, _rows, _control = _gate(host, "reboot", "the ordered cluster reboot")
        if reason:
            return _skip(summary, reason)
        checks = (
            ("Local endpoint on every node", check_kubernetes_api_endpoint),
            ("Central haproxy.cfg", check_kubernetes_haproxy_central_config),
            ("Configuration on every node", check_kubernetes_haproxy_config_sync),
        )
        results = [(label, check(host)) for label, check in checks]
        fields = [
            (label, "passed" if result["success"] else f"FAILED: {result['error']}")
            for label, result in results
        ]
        failed = [label for label, result in results if not result["success"]]
        error = f"Failed after the reboot: {', '.join(failed)}" if failed else ""
        return runtime_result(not failed, summary, fields, error)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def _observe_invalid_boot(host, row) -> tuple[bool, str]:
    """Watch a node that booted with an invalid shared haproxy.cfg.

    Return whether its local endpoint ever answered and the last HAProxy container state.
    """
    answered = False
    state = ""
    started = time.monotonic()
    while True:
        answered = answered or not _endpoint_problems(host, row)
        result = remote_command(host, row, PXEBOOT_COMMANDS["kubernetes_haproxy_container_state"])
        state = result.stdout.strip() or "no container"
        if time.monotonic() - started >= KUBERNETES_HAPROXY_INVALID_BOOT_OBSERVE_SECONDS:
            return answered, state
        time.sleep(RECOVERY_POLL_SECONDS)


def _others_unaffected(host, rows, victim) -> list[str]:
    """Return the other nodes whose local endpoint is unhealthy."""
    return [
        r["HOSTNAME"]
        for r in rows
        if r["HOSTNAME"] != victim["HOSTNAME"] and _endpoint_problems(host, r)
    ]


def _invalid_boot_phase(host, rows, control, victim) -> tuple[list, list[str]]:
    """Write the invalid file, reboot the worker, observe it, and check the other nodes."""
    append = PXEBOOT_COMMANDS["kubernetes_haproxy_config_append"] % _INVALID_RELOAD_LINE
    if remote_command(host, control, append).rc != 0:
        raise RuntimeError("Could not write the shared haproxy.cfg")
    boot = remote_command(host, victim, PXEBOOT_COMMANDS["node_boot_id"])
    previous = boot.stdout.strip()
    if boot.rc != 0 or not previous:
        raise RuntimeError(f"Could not read the boot identity of {victim['HOSTNAME']}")
    if remote_command(host, victim, PXEBOOT_COMMANDS["node_reboot"]).rc not in {0, 255}:
        raise RuntimeError(f"The reboot request failed on {victim['HOSTNAME']}")
    if not _wait_for_new_boot(host, victim, previous):
        raise RuntimeError(f"{victim['HOSTNAME']} did not return after the reboot")
    answered, state = _observe_invalid_boot(host, victim)
    unaffected = _others_unaffected(host, rows, victim)
    fields = [
        (
            "Observed window",
            f"{KUBERNETES_HAPROXY_INVALID_BOOT_OBSERVE_SECONDS}s after the node returned",
        ),
        ("Local endpoint with the invalid file", "answered" if answered else "DOWN"),
        ("HAProxy container state", state),
    ]
    errors = [f"other nodes lost their endpoint: {', '.join(unaffected)}"] if unaffected else []
    return fields, errors


def _back_up_valid_config(host, control) -> str:
    """Return the checksum of the valid shared haproxy.cfg after backing it up."""
    values, _config = _central_config(host, control)
    original_md5 = values.get("config_md5") or ""
    if not original_md5 or values.get("config_valid") != "ok":
        raise RuntimeError("The shared haproxy.cfg must be present and valid before the test")
    if remote_command(host, control, PXEBOOT_COMMANDS["kubernetes_haproxy_config_backup"]).rc:
        raise RuntimeError(f"Could not back up to {KUBERNETES_HAPROXY_CONFIG_BACKUP}")
    return original_md5


def _invalid_boot_result(summary: str, victim, phase: tuple, restored: bool, recovery: list):
    """Build the result of the reboot with an invalid configuration."""
    fields, errors = phase
    errors = list(errors)
    if recovery:
        errors.append(f"{victim['HOSTNAME']} did not recover: {'; '.join(recovery)}")
    if not restored:
        errors.append(f"restore {KUBERNETES_HAPROXY_CONFIG_BACKUP} over the shared haproxy.cfg")
    fields = [
        ("Rebooted worker", f"{victim['HOSTNAME']} ({victim['ADMIN_IP']})"),
        *fields,
        ("Original configuration restored", "passed" if restored else "FAILED"),
        ("Worker recovered after the restore", "FAILED" if recovery else "passed"),
    ]
    return runtime_result(not errors, summary, fields, "; ".join(errors))


def check_kubernetes_haproxy_reboot_invalid_config(host) -> Dict[str, Any]:
    """Reboot a worker while the shared haproxy.cfg is invalid; record behavior and recovery."""
    summary = "Kubernetes worker reboot with an invalid shared haproxy.cfg"
    backed_up = False
    try:
        reason, rows, control = _gate(host, "reboot", "a node reboot")
        if not reason and not marker_is_authorized("fault_injection"):
            reason = "Select the fault_injection marker as well to authorize the invalid file"
        if reason:
            return _skip(summary, reason)
        workers = [r for r in rows if not _is_control(r)]
        if not workers:
            return _skip(summary, "At least one worker is required")
        victim = workers[0]
        original_md5 = _back_up_valid_config(host, control)
        backed_up = True
        node_name = _cluster_node_name(host, control, victim)
        try:
            phase = _invalid_boot_phase(host, rows, control, victim)
        finally:
            restore = remote_command(
                host, control, PXEBOOT_COMMANDS["kubernetes_haproxy_config_restore"]
            )
            backed_up = restore.rc != 0
        recovery = _post_reboot_problems(host, victim, control, node_name, original_md5)
        return _invalid_boot_result(summary, victim, phase, not backed_up, recovery)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        hint = f"; restore {KUBERNETES_HAPROXY_CONFIG_BACKUP} over haproxy.cfg" if backed_up else ""
        return runtime_exception(summary, RuntimeError(f"{exc}{hint}"))
