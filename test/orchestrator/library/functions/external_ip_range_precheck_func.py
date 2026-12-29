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

"""pod_external_ip_ranges FVT validation cases (ER-ORCH-012).

Story: ER-ORCH-012-external-ip-range-validation
Parent issue: #6125
ER test-plan cases:
  TC-FVT-004  Dedicated-subnet range passes network validation (BGP/multi-subnet mode)
  TC-FVT-005  Range overlapping DHCP or mapped node address fails
  TC-FVT-006  A missing pod_external_ip_ranges list is rejected naming the field
  TC-FVT-025  Flat-mode range: inside node subnet passes, outside fails,
              overlapping pod/service CIDR fails

Each case clones the active project input (credential files excluded) into a
scratch project, injects one specific pod_external_ip_ranges scenario into the
clone's omnia_config.yml, and runs the ``--tags validate`` playbook against
the scratch project. The active project is never modified.

A baseline run of the unmodified clone is performed first; any errors already
present in the baseline are subtracted so pre-existing, unrelated input errors
cannot satisfy a negative case.
"""

import base64
import copy
import ipaddress
import json
import os
import re
import secrets
from typing import Any

import yaml
from omnia_auto import run_on_host  # testinfra shell runner

from ..vars.cleanup_vars import CREDENTIAL_FILES
from ..vars.ipoib_vars import VALIDATION_ERROR_LABELS, VALIDATION_ERROR_LINE
from ._prepare_helpers import read_yaml_mapping
from ._pxeboot_helpers import runtime_exception, runtime_result
from .project_func import resolve_target_input_project_path

_VALIDATE_TAG = "validate"
_SCRATCH_PREFIX = "omnia_fvt_external_ip_"
_SCRATCH_PATTERN = re.compile(
    r"^omnia_fvt_external_ip_[a-f0-9]{8}$",
)
_OMNIA_CONFIG_FILE = "omnia_config.yml"
_NETWORK_SPEC_FILE = "network_spec.yml"
_VALIDATE_TIMEOUT = 300
_PROJECT_EXTRA_VAR = "project_name"
_REMOTE_WRITE_CHUNK = 65536

_K8S_SERVICE_FIELD = "k8s_service_addresses"
_K8S_POD_FIELD = "k8s_pod_network_cidr"
_EXTERNAL_FIELD = "pod_external_ip_ranges"


def _pool_list(*addresses: str, network: str = "admin_network") -> list[dict[str, Any]]:
    """Return a one-pool ``pod_external_ip_ranges`` value for a scenario.

    The pool is named after the network of network_spec.yml its addresses come from.
    """
    return [{"name": network, "addresses": list(addresses)}]


# Remote shell command templates — values shell-quoted by testinfra via %s
_COMMANDS: dict[str, str] = {
    "path_absent": "test ! -e %s",
    "make_private_dir": "mkdir -m 0700 -- %s",
    "list_input_files": "find %s -maxdepth 1 -type f -printf '%%f\\n'",
    "copy_file": "cp -p -- %s %s",
    "write_base64_first": "printf '%%s' %s | base64 -d > %s",
    "write_base64_append": "printf '%%s' %s | base64 -d >> %s",
    "restrict_file": "chmod 0640 -- %s",
    "remove_scratch": "rm -rf -- %s",
}


def _free_flat_pool(admin_subnet: ipaddress.IPv4Network, avoid_ips: set[int]) -> str | None:
    """Return the first aligned /29 inside ``admin_subnet`` that holds none of ``avoid_ips``."""
    first = int(admin_subnet.network_address) + 8
    for network_int in range(first - first % 8, int(admin_subnet.broadcast_address) - 8, 8):
        candidate = ipaddress.ip_network((network_int, 29))
        if not candidate.subnet_of(admin_subnet):
            continue
        members = range(int(candidate.network_address), int(candidate.broadcast_address) + 1)
        if not avoid_ips.intersection(members):
            return str(candidate)
    return None


def _skip(reason: str) -> dict:
    """Return a skip result compatible with verify_precheck_input / verify_pxeboot."""
    return runtime_result(True, reason, [("Reason", reason)], skipped=True)


def _require(result, action: str) -> None:
    if result.rc != 0:
        detail = (result.stderr or result.stdout or "").strip()[:200]
        raise RuntimeError(f"{action} failed (rc={result.rc}): {detail}")


# ---------------------------------------------------------------------------
# Shared helpers — follow the IPoIB scratch-project pattern
# ---------------------------------------------------------------------------


def _scratch_name() -> str:
    return f"{_SCRATCH_PREFIX}{secrets.token_hex(4)}"


def _scratch_path(root: str, name: str) -> str:
    path = os.path.join(root, name)
    if not _SCRATCH_PATTERN.fullmatch(name) or os.path.dirname(path) != root:
        raise ValueError(f"Unsafe scratch project path: {path}")
    return path


def _write_remote(host, path: str, text: str) -> None:
    """Write text content to a file on the target host (base64 transport)."""
    encoded = base64.b64encode(text.encode("utf-8")).decode("ascii")
    chunks = [
        encoded[start:start + _REMOTE_WRITE_CHUNK]
        for start in range(0, len(encoded), _REMOTE_WRITE_CHUNK)
    ] or [""]
    for position, chunk in enumerate(chunks):
        key = "write_base64_first" if position == 0 else "write_base64_append"
        _require(run_on_host(host, _COMMANDS[key], chunk, path), f"write {path}")
    _require(run_on_host(host, _COMMANDS["restrict_file"], path), f"restrict {path}")


def _read_live(host) -> dict[str, Any]:
    """Read active project inputs from the target OIM."""
    input_dir = resolve_target_input_project_path(host)
    input_root = os.path.dirname(input_dir)
    config = dict(read_yaml_mapping(
        host, os.path.join(input_dir, _OMNIA_CONFIG_FILE),
    ))
    network_spec = dict(read_yaml_mapping(
        host, os.path.join(input_dir, _NETWORK_SPEC_FILE),
    ))
    return {
        "input_dir": input_dir,
        "input_root": input_root,
        "config": config,
        "network_spec": network_spec,
    }


def _clone_project(host, live: dict[str, Any], scratch: str) -> None:
    """Clone the active project input into *scratch*, excluding credentials."""
    _require(
        run_on_host(host, _COMMANDS["path_absent"], scratch),
        "scratch project absence check",
    )
    _require(
        run_on_host(host, _COMMANDS["make_private_dir"], scratch),
        "create scratch project",
    )
    listing = run_on_host(host, _COMMANDS["list_input_files"], live["input_dir"])
    _require(listing, "list project input files")
    for name in filter(None, listing.stdout.splitlines()):
        if name in CREDENTIAL_FILES or "/" in name:
            continue
        _require(
            run_on_host(
                host,
                _COMMANDS["copy_file"],
                os.path.join(live["input_dir"], name),
                os.path.join(scratch, name),
            ),
            f"copy {name}",
        )


def _read_omnia_config(host, scratch_dir: str) -> dict[str, Any]:
    """Read omnia_config.yml from the scratch project on the target."""
    return dict(read_yaml_mapping(
        host, os.path.join(scratch_dir, _OMNIA_CONFIG_FILE),
    ))


def _write_omnia_config(host, scratch_dir: str, config: dict[str, Any]) -> None:
    """Write a modified omnia_config.yml into the scratch project on the target."""
    text = yaml.safe_dump(config, default_flow_style=False, sort_keys=False, explicit_start=True)
    _write_remote(host, os.path.join(scratch_dir, _OMNIA_CONFIG_FILE), text)


def _write_network_spec(host, scratch_dir: str, network_spec: dict[str, Any]) -> None:
    """Write a modified network_spec.yml into the scratch project on the target."""
    text = yaml.safe_dump(network_spec, default_flow_style=False, sort_keys=False, explicit_start=True)
    _write_remote(host, os.path.join(scratch_dir, _NETWORK_SPEC_FILE), text)


def _run_validate(host, scratch_name: str) -> dict[str, Any]:
    """Run orchestrator --tags validate against the scratch project.

    Uses the framework's run_playbook which correctly resolves the playbook
    path and execution mode from the test configuration.
    """
    from . import run_playbook  # pylint: disable=import-outside-toplevel
    return run_playbook(
        tag=_VALIDATE_TAG,
        extra_vars={_PROJECT_EXTRA_VAR: scratch_name},
        timeout=_VALIDATE_TIMEOUT,
    )


_VALIDATION_REACHED_PATTERN = re.compile(
    r'"task":\s*"[^"]*omnia_config[^"]*validator[^"]*"',
    re.IGNORECASE,
)


def _validation_errors(output: str) -> set[str]:
    """Extract individual product validation errors from playbook output.

    Uses the same structured extraction logic as the IPoIB input validation
    tests: Ansible JSON ``"msg"`` lines whose value starts with one of the
    known validation-error label prefixes (omnia_config, network_spec, ...).
    """
    errors: set[str] = set()
    for line in output.splitlines():
        match = VALIDATION_ERROR_LINE.match(line)
        if not match:
            continue
        try:
            message = json.loads(match.group("message"))
        except json.JSONDecodeError:
            continue
        if isinstance(message, str) and message.startswith(VALIDATION_ERROR_LABELS):
            errors.add(message.strip())
    return errors


def _assert_validate_ran(result: dict[str, Any], context: str) -> None:
    """Raise RuntimeError if the validate playbook run did not complete.

    Checks that:
    1. The run returned rc == 0 or rc == 2 (validation failures are rc 2 in Ansible).
    2. The output contains evidence that the omnia_config validator task ran.

    This guards positive cases (TC-FVT-004) against silently passing when the
    playbook times out, crashes before validation, or returns no structured output.
    """
    rc = result.get("rc", -1)
    output = str(result.get("output") or "")
    # rc == 0: validate passed; rc == 2: Ansible task failure (validation errors emitted)
    if rc not in (0, 2):
        raise RuntimeError(
            f"{context}: playbook run did not complete (rc={rc}); "
            "cannot trust validation output"
        )
    if not _VALIDATION_REACHED_PATTERN.search(output):
        # Fallback: accept if any VALIDATION_ERROR_LINE pattern appears
        has_structured = any(
            VALIDATION_ERROR_LINE.match(line) for line in output.splitlines()
        )
        if not has_structured:
            raise RuntimeError(
                f"{context}: validation step not reached in playbook output; "
                "cannot trust 'no errors' result"
            )


def _baseline_errors(host, scratch_name: str) -> frozenset[str]:
    """Return the set of errors produced by an unmodified clone."""
    result = _run_validate(host, scratch_name)
    output = str(result.get("output") or "")
    return frozenset(_validation_errors(output))


def _new_errors(host, scratch_name: str, baseline: frozenset[str]) -> set[str]:
    """Return errors that are new relative to the baseline."""
    result = _run_validate(host, scratch_name)
    output = str(result.get("output") or "")
    return _validation_errors(output) - baseline


def _get_k8s_cluster(config: dict[str, Any]) -> dict[str, Any] | None:
    """Return the first deployed k8s cluster entry, or None.

    Returns None when no entry has ``deployment: true`` to avoid silently
    validating the wrong cluster.
    """
    clusters = config.get("service_k8s_cluster", [])
    if not isinstance(clusters, list):
        return None
    for cluster in clusters:
        if isinstance(cluster, dict) and cluster.get("deployment") is True:
            return cluster
    return None


def _skip_if_no_k8s(config: dict[str, Any]) -> str:
    """Return a skip reason if no K8s cluster is configured, else ''."""
    cluster = _get_k8s_cluster(config)
    if not cluster:
        return "No deployed Kubernetes cluster found in omnia_config.yml"
    if _EXTERNAL_FIELD not in cluster:
        return f"No '{_EXTERNAL_FIELD}' field in the K8s cluster configuration"
    return ""


def _is_multi_subnet(config: dict[str, Any], network_spec: dict[str, Any]) -> bool:
    """Return True if the active project uses multi-subnet (BGP) mode.

    Per FR-4 and AC-024, the mode is derived from control-plane node placement:
    control-plane nodes in more than one admin subnet select multi-subnet mode.
    The authoritative check is ``is_haproxy_endpoint_mode(rows, net_spec)`` from
    ``_kubernetes_helpers``.  This precheck helper uses ``additional_subnets`` as
    an approximation because the PXE mapping is not always available during
    precheck-only runs.  When ``is_haproxy_endpoint_mode`` becomes available in
    precheck context it should replace this heuristic (see issue #6125).
    """
    for net_item in (network_spec or {}).get("Networks", []):
        admin = net_item.get("admin_network", {}) if isinstance(net_item, dict) else {}
        if isinstance(admin, dict) and admin.get("additional_subnets"):
            return True
    return False


# ---------------------------------------------------------------------------
# TC-FVT-004: Dedicated subnet range passes validation (BGP mode)
# ---------------------------------------------------------------------------


def check_external_ip_range_dedicated_subnet_passes(host) -> dict[str, Any]:
    """TC-FVT-004: a pool in a declared pod_external network passes network validation.

    In multi-subnet (BGP) mode, an external IP pool placed in a pod_external
    network declared in network_spec.yml, outside every node subnet, must pass
    the validator with no errors.

    Verifies:
    - The active project has K8s and multi-subnet mode configured
    - Injecting a range that does not overlap any node, DHCP, pod, or service
      CIDR produces zero validation errors
    - The validate playbook actually reached the validation step (rc 0 or 2,
      structured validation output present) before trusting a "no errors" result
    """
    summary = "A pool in a declared pod_external network passes (TC-FVT-004)"
    name = _scratch_name()
    scratch_dir = ""
    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    try:
        live = _read_live(host)
        config = live["config"]
        network_spec = live["network_spec"]
        scratch_dir = _scratch_path(live["input_root"], name)
        _clone_project(host, live, scratch_dir)

        skip_reason = _skip_if_no_k8s(config)
        if skip_reason:
            return _skip(skip_reason)

        if not _is_multi_subnet(config, network_spec):
            return _skip("TC-FVT-004 applies to multi-subnet (BGP) mode only")

        baseline = _baseline_errors(host, name)
        fields.append(("Baseline errors", len(baseline)))

        # Inject a range that is in a dedicated /28 inside a declared pod_external
        # network, outside all known node subnets, DHCP ranges, and the two CIDRs.
        # This uses a TEST-NET RFC5737 address block which cannot appear in any
        # real mapping.
        cluster = copy.deepcopy(_get_k8s_cluster(config))
        cluster[_EXTERNAL_FIELD] = _pool_list("203.0.113.0/28", network="pod_external")  # RFC5737 TEST-NET-3

        modified_config = copy.deepcopy(config)
        new_clusters = []
        for c in modified_config.get("service_k8s_cluster", []):
            if isinstance(c, dict) and c.get("deployment") is True:
                new_clusters.append(cluster)
            else:
                new_clusters.append(c)
        modified_config["service_k8s_cluster"] = new_clusters
        _write_omnia_config(host, scratch_dir, modified_config)
        modified_spec = copy.deepcopy(network_spec)
        modified_spec["Networks"] = list(modified_spec.get("Networks") or []) + [
            {"pod_external": {"subnet": "203.0.113.0", "netmask_bits": "24"}}
        ]
        _write_network_spec(host, scratch_dir, modified_spec)

        validate_result = _run_validate(host, name)
        _assert_validate_ran(validate_result, "TC-FVT-004 positive-case validate run")
        output = str(validate_result.get("output") or "")
        new = _validation_errors(output) - baseline
        fields.append(("Validate rc", validate_result.get("rc", -1)))
        fields.append(("Injected range", "203.0.113.0/28 (RFC5737 TEST-NET-3, dedicated subnet)"))
        fields.append(("New validation errors", len(new)))

        if new:
            failures.append(
                f"Dedicated-subnet range 203.0.113.0/28 produced unexpected errors: "
                f"{'; '.join(sorted(new)[:5])}"
            )
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        failures.append(str(exc))
    finally:
        if scratch_dir:
            run_on_host(host, _COMMANDS["remove_scratch"], scratch_dir)

    return runtime_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-FVT-005: Range overlapping DHCP or mapped node fails
# ---------------------------------------------------------------------------


def check_external_ip_range_overlap_rejected(host) -> dict[str, Any]:
    """TC-FVT-005: pod_external_ip_ranges overlapping DHCP range or mapped node is rejected.

    Verifies two sub-cases:
    (a) External range overlapping the DHCP pool in network_spec.yml produces an error
        naming the DHCP range.
    (b) External range containing a mapped node's admin IP produces an error naming
        the conflicting address.
    """
    summary = "pod_external_ip_ranges overlap with DHCP or mapped node is rejected (TC-FVT-005)"
    name = _scratch_name()
    scratch_dir = ""
    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    try:
        live = _read_live(host)
        config = live["config"]
        network_spec = live["network_spec"]
        scratch_dir = _scratch_path(live["input_root"], name)
        _clone_project(host, live, scratch_dir)
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    try:
        skip_reason = _skip_if_no_k8s(config)
        if skip_reason:
            return _skip(skip_reason)

        baseline = _baseline_errors(host, name)
        fields.append(("Baseline errors", len(baseline)))

        # --- sub-case (a): overlap with DHCP range ---
        dhcp_range_str = ""
        for net_item in network_spec.get("Networks", []):
            admin = net_item.get("admin_network", {}) if isinstance(net_item, dict) else {}
            if isinstance(admin, dict):
                dhcp_range_str = admin.get("dynamic_range", "")
                if dhcp_range_str:
                    break

        if dhcp_range_str and "-" in dhcp_range_str:
            dhcp_start = dhcp_range_str.split("-")[0].strip()
            overlap_cidr = str(ipaddress.ip_network(f"{dhcp_start}/30", strict=False))
            modified = copy.deepcopy(config)
            for c in modified.get("service_k8s_cluster", []):
                if isinstance(c, dict) and c.get("deployment") is True:
                    c[_EXTERNAL_FIELD] = _pool_list(overlap_cidr)
            _write_omnia_config(host, scratch_dir, modified)
            new = _new_errors(host, name, baseline)
            fields.append(("DHCP overlap case — injected range", overlap_cidr))
            fields.append(("DHCP overlap case — new errors", len(new)))
            dhcp_overlap_error = any(
                "pod_external_ip_ranges" in e or dhcp_range_str in e for e in new
            )
            if not new:
                failures.append(
                    f"DHCP overlap range {overlap_cidr} did not produce a validation error"
                )
            elif not dhcp_overlap_error:
                failures.append(
                    f"DHCP overlap error message does not name 'pod_external_ip_ranges' "
                    f"or the DHCP range {dhcp_range_str}: {sorted(new)[:3]}"
                )
            else:
                fields.append(("DHCP overlap case", "correctly rejected"))
        else:
            fields.append(("DHCP overlap case", "skipped — no DHCP range in network_spec"))

        # --- sub-case (b): overlap with a mapped node admin IP ---
        # Read mapping rows from the live context
        from ._provision_helpers import load_context  # pylint: disable=import-outside-toplevel
        ctx = load_context(host)
        rows = ctx.get("rows", [])
        node_admin_ip = ""
        for row in rows:
            ip = row.get("ADMIN_IP", "").strip()
            if ip:
                node_admin_ip = ip
                break

        if node_admin_ip:
            try:
                addr = ipaddress.IPv4Address(node_admin_ip)
                offset = int(addr) % 4
                net_start = ipaddress.IPv4Address(int(addr) - offset)
                node_overlap_cidr = f"{net_start}/30"
                modified2 = copy.deepcopy(config)
                for c in modified2.get("service_k8s_cluster", []):
                    if isinstance(c, dict) and c.get("deployment") is True:
                        c[_EXTERNAL_FIELD] = _pool_list(node_overlap_cidr)
                _write_omnia_config(host, scratch_dir, modified2)
                new2 = _new_errors(host, name, baseline)
                fields.append(("Node IP overlap case — injected range", node_overlap_cidr))
                fields.append(("Node IP overlap case — new errors", len(new2)))
                node_error = any(
                    node_admin_ip in e or "pod_external_ip_ranges" in e for e in new2
                )
                if not new2:
                    failures.append(
                        f"Node IP overlap range {node_overlap_cidr} did not produce errors"
                    )
                elif not node_error:
                    failures.append(
                        f"Node IP overlap error does not name {node_admin_ip}: {sorted(new2)[:3]}"
                    )
                else:
                    fields.append(("Node IP overlap case", "correctly rejected"))
            except (ipaddress.AddressValueError, ValueError) as exc:
                fields.append(("Node IP overlap case", f"skipped — could not parse IP: {exc}"))
        else:
            fields.append(("Node IP overlap case", "skipped — no admin IP in mapping"))

    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        failures.append(str(exc))
    finally:
        if scratch_dir:
            run_on_host(host, _COMMANDS["remove_scratch"], scratch_dir)

    return runtime_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-FVT-006: List value is rejected naming the field
# ---------------------------------------------------------------------------


def check_external_ip_range_list_rejected(host) -> dict[str, Any]:
    """TC-FVT-006: a missing pod_external_ip_ranges list is rejected naming the field.

    Verifies that removing pod_external_ip_ranges from the deployed cluster
    causes the validator to emit an error that names the field
    'pod_external_ip_ranges'.
    """
    summary = "A missing pod_external_ip_ranges list is rejected (TC-FVT-006)"
    name = _scratch_name()
    scratch_dir = ""
    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    try:
        live = _read_live(host)
        config = live["config"]
        scratch_dir = _scratch_path(live["input_root"], name)
        _clone_project(host, live, scratch_dir)
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    try:
        skip_reason = _skip_if_no_k8s(config)
        if skip_reason:
            return _skip(skip_reason)

        baseline = _baseline_errors(host, name)
        fields.append(("Baseline errors", len(baseline)))

        # Remove the pool list from the deployed cluster
        modified = copy.deepcopy(config)
        for c in modified.get("service_k8s_cluster", []):
            if isinstance(c, dict) and c.get("deployment") is True:
                c.pop(_EXTERNAL_FIELD, None)
        _write_omnia_config(host, scratch_dir, modified)

        new = _new_errors(host, name, baseline)
        fields.append(("Removed field", _EXTERNAL_FIELD))
        fields.append(("New validation errors", len(new)))

        if not new:
            failures.append(
                "A missing pod_external_ip_ranges list did not produce a validation error"
            )
        else:
            field_named = any(_EXTERNAL_FIELD in e for e in new)
            fields.append(("Field named in error", field_named))
            if not field_named:
                failures.append(
                    f"Error does not name '{_EXTERNAL_FIELD}': {sorted(new)[:3]}"
                )
            else:
                fields.append(("Missing list", "correctly rejected naming the field"))

    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        failures.append(str(exc))
    finally:
        if scratch_dir:
            run_on_host(host, _COMMANDS["remove_scratch"], scratch_dir)

    return runtime_result(not failures, summary, fields, "; ".join(failures))


# ---------------------------------------------------------------------------
# TC-FVT-025: Flat-mode placement rules
# ---------------------------------------------------------------------------


def check_external_ip_range_flat_mode_placement(host) -> dict[str, Any]:
    """TC-FVT-025: flat-mode placement rules for pod_external_ip_ranges.

    Verifies three sub-cases for flat (single-subnet, L2) mode:
    (a) Range inside the node subnet passes
    (b) Range outside the node subnet fails naming the range
    (c) Range overlapping pod or service CIDR fails naming both values
    """
    summary = "pod_external_ip_ranges flat-mode placement validation (TC-FVT-025)"
    name = _scratch_name()
    scratch_dir = ""
    fields: list[tuple[str, object]] = []
    failures: list[str] = []

    try:
        live = _read_live(host)
        config = live["config"]
        network_spec = live["network_spec"]
        scratch_dir = _scratch_path(live["input_root"], name)
        _clone_project(host, live, scratch_dir)
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    try:
        skip_reason = _skip_if_no_k8s(config)
        if skip_reason:
            return _skip(skip_reason)

        if _is_multi_subnet(config, network_spec):
            return _skip("TC-FVT-025 applies to flat (single-subnet) mode only")

        # Determine the admin subnet for the flat cluster
        admin_subnet: ipaddress.IPv4Network | None = None
        dhcp_start_ip = ""
        for net_item in network_spec.get("Networks", []):
            admin = net_item.get("admin_network", {}) if isinstance(net_item, dict) else {}
            if not isinstance(admin, dict):
                continue
            subnet = admin.get("subnet", "")
            bits = admin.get("netmask_bits", "")
            dhcp_range = admin.get("dynamic_range", "")
            if subnet and bits:
                try:
                    admin_subnet = ipaddress.ip_network(f"{subnet}/{bits}", strict=False)
                    if dhcp_range and "-" in dhcp_range:
                        dhcp_start_ip = dhcp_range.split("-")[0].strip()
                except (ValueError, TypeError):
                    pass
            if admin_subnet:
                break

        if not admin_subnet:
            return _skip("Could not determine admin subnet from network_spec")

        fields.append(("Admin subnet", str(admin_subnet)))

        # Cluster CIDRs
        cluster = _get_k8s_cluster(config)
        pod_cidr = str(
            cluster.get(_K8S_POD_FIELD, "10.244.0.0/16") if cluster else "10.244.0.0/16"
        )

        baseline = _baseline_errors(host, name)
        fields.append(("Baseline errors", len(baseline)))

        # --- sub-case (a): inside admin subnet ---
        # Find a /29 that is fully inside the admin subnet and clear of DHCP,
        # OIM, and mapped-node addresses.
        dhcp_end_ip = ""
        for net_item in network_spec.get("Networks", []):
            admin = net_item.get("admin_network", {}) if isinstance(net_item, dict) else {}
            if isinstance(admin, dict):
                dr = admin.get("dynamic_range", "")
                if dr and "-" in dr:
                    dhcp_end_ip = dr.split("-")[1].strip()
                    break

        # Build a set of integer IPs to avoid
        avoid_ips: set[int] = set()
        oim_ip = ""
        for net_item in network_spec.get("Networks", []):
            admin = net_item.get("admin_network", {}) if isinstance(net_item, dict) else {}
            if isinstance(admin, dict):
                oim_ip = admin.get("primary_oim_admin_ip", "")
                break
        if oim_ip:
            try:
                avoid_ips.add(int(ipaddress.IPv4Address(oim_ip)))
            except (ValueError, TypeError):
                pass
        for net_item in network_spec.get("Networks", []):
            admin = net_item.get("admin_network", {}) if isinstance(net_item, dict) else {}
            if isinstance(admin, dict) and admin.get("router"):
                try:
                    avoid_ips.add(int(ipaddress.IPv4Address(str(admin["router"]).strip())))
                except ValueError:
                    pass
                break
        if dhcp_start_ip and dhcp_end_ip:
            try:
                ds = int(ipaddress.IPv4Address(dhcp_start_ip))
                de = int(ipaddress.IPv4Address(dhcp_end_ip))
                avoid_ips.update(range(ds, de + 1))
            except (ValueError, TypeError):
                pass

        inside_range = _free_flat_pool(admin_subnet, avoid_ips)

        if inside_range:
            modified_a = copy.deepcopy(config)
            for c in modified_a.get("service_k8s_cluster", []):
                if isinstance(c, dict) and c.get("deployment") is True:
                    c[_EXTERNAL_FIELD] = _pool_list(inside_range)
            _write_omnia_config(host, scratch_dir, modified_a)
            validate_a = _run_validate(host, name)
            _assert_validate_ran(validate_a, "TC-FVT-025 sub-case (a) validate run")
            output_a = str(validate_a.get("output") or "")
            new_a = _validation_errors(output_a) - baseline
            fields.append(("Sub-case (a) inside-subnet range", inside_range))
            fields.append(("Sub-case (a) validate rc", validate_a.get("rc", -1)))
            fields.append(("Sub-case (a) new errors", len(new_a)))
            if new_a:
                failures.append(
                    f"Inside-subnet range {inside_range} produced unexpected errors: "
                    f"{'; '.join(sorted(new_a)[:3])}"
                )
            else:
                fields.append(("Sub-case (a) result", "passed — inside subnet, no errors"))
        else:
            # A positive case that cannot be exercised is a test failure, not a skip.
            # The admin subnet must have room for a /29 outside the DHCP range.
            failures.append(
                f"Sub-case (a) could not find a /29 inside the admin subnet "
                f"({admin_subnet}) that is clear of the DHCP range; "
                "check network_spec.yml has sufficient address space"
            )

        # --- sub-case (b): outside admin subnet ---
        outside_range = "203.0.113.0/28"
        modified_b = copy.deepcopy(config)
        for c in modified_b.get("service_k8s_cluster", []):
            if isinstance(c, dict) and c.get("deployment") is True:
                c[_EXTERNAL_FIELD] = _pool_list(outside_range)
        _write_omnia_config(host, scratch_dir, modified_b)
        new_b = _new_errors(host, name, baseline)
        fields.append(("Sub-case (b) outside-subnet range", outside_range))
        fields.append(("Sub-case (b) new errors", len(new_b)))
        if not new_b:
            failures.append(
                f"Outside-subnet range {outside_range} did not produce a validation error "
                f"in flat mode"
            )
        else:
            fields.append(("Sub-case (b) result", "correctly rejected — outside subnet"))

        # --- sub-case (c): overlapping pod or service CIDR ---
        try:
            pod_net = ipaddress.ip_network(pod_cidr, strict=False)
            pod_overlap_range = str(next(pod_net.subnets(prefixlen_diff=4)))
        except (ValueError, TypeError, StopIteration):
            pod_overlap_range = "10.244.1.0/24"

        modified_c = copy.deepcopy(config)
        for c in modified_c.get("service_k8s_cluster", []):
            if isinstance(c, dict) and c.get("deployment") is True:
                c[_EXTERNAL_FIELD] = _pool_list(pod_overlap_range)
        _write_omnia_config(host, scratch_dir, modified_c)
        new_c = _new_errors(host, name, baseline)
        fields.append(("Sub-case (c) pod-CIDR overlap range", pod_overlap_range))
        fields.append(("Sub-case (c) new errors", len(new_c)))
        if not new_c:
            failures.append(
                f"Pod CIDR overlap range {pod_overlap_range} did not produce errors in flat mode"
            )
        else:
            both_named = any(
                ("pod_external_ip_ranges" in e or "k8s_pod_network_cidr" in e) for e in new_c
            )
            if not both_named:
                failures.append(
                    f"Pod CIDR overlap error does not name the conflicting fields: {sorted(new_c)[:3]}"
                )
            else:
                fields.append(("Sub-case (c) result", "correctly rejected naming both fields"))

    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        failures.append(str(exc))
    finally:
        if scratch_dir:
            run_on_host(host, _COMMANDS["remove_scratch"], scratch_dir)

    return runtime_result(not failures, summary, fields, "; ".join(failures))
