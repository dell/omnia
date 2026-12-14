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

"""Bootstrap token security and TTL verification after Kubernetes provisioning.

Join credentials are generated in RAM on the first control plane
and distributed to each node over SCP.  The NFS share carries ZERO credential
files.  Tests in this module verify that the legacy files are absent from NFS
and that per-node join configs exist on tmpfs (/run/omnia/join/<ip>/join.yaml)
with correct permissions.
"""

import re
from datetime import datetime, timezone

from ..vars.pxeboot_vars import PXEBOOT_COMMANDS
from ._pxeboot_helpers import (
    remote_command,
    runtime_exception,
    runtime_result,
)
from ._workload_helpers import kubernetes_context as _context
from ._workload_helpers import optional_skip as _skip
from .kubernetes_storage_pxeboot_func import _kubernetes_nfs_storage

# Legacy NFS file names that must be ABSENT
_LEGACY_NFS_FILES = (
    "worker-join-command.sh",
    "control-plane-join-command.sh",
    "generate-control-plane-join.sh",
)

# RAM join config base path on the first control plane
_JOIN_BASE = "/run/omnia/join"

# Refresh script deployed by cloud-init on the first CP
_REFRESH_SCRIPT = "/usr/local/bin/generate-join-configs.sh"

# Tolerance added to configured TTL when checking EXPIRES timestamp
_TTL_TOLERANCE_SECONDS = 120


def _resolve_mount_point(host):
    """Return (context, control_row, mount_point, config) for the deployed k8s cluster."""
    context, rows, control, config = _context(host)
    if not rows:
        return context, None, None, None
    storage = _kubernetes_nfs_storage(context, config)
    return context, control, storage["mount_point"], config


def _resolve_cluster_rows(host):
    """Return (context, rows, control_row, config) for the deployed k8s cluster."""
    context, rows, control, config = _context(host)
    return context, rows, control, config


def _parse_ttl_seconds(ttl_string):
    """Convert a Go duration string (e.g. '2h', '30m', '1h30m') to seconds."""
    total = 0
    for value, unit in re.findall(r"(\d+)([hms])", ttl_string):
        multiplier = {"h": 3600, "m": 60, "s": 1}[unit]
        total += int(value) * multiplier
    return total


def _parse_token_list(output):
    """Parse 'kubeadm token list' output into a dict keyed by token value.

    Returns: {token_value: {"ttl": str, "expires": str, "usages": str}}
    """
    tokens = {}
    lines = output.strip().splitlines()
    if len(lines) < 2:
        return tokens
    for line in lines[1:]:
        parts = line.split()
        if len(parts) < 3:
            continue
        token_value = parts[0]
        ttl = parts[1]
        expires = parts[2]
        tokens[token_value] = {"ttl": ttl, "expires": expires}
    return tokens


def _extract_token_from_join_content(content):
    """Pull the --token value out of a kubeadm join command string."""
    match = re.search(r"--token\s+([a-z0-9]{6}\.[a-z0-9]{16})", content)
    return match.group(1) if match else None


def check_kubernetes_worker_join_file_permissions(host):
    """Verify worker-join-command.sh is ABSENT from NFS.

    With RAM-based join configs, legacy worker-join-command.sh must not
    exist on the NFS share.  Instead, per-node join configs live in
    /run/omnia/join/<worker_ip>/join.yaml on the first CP (mode 600).
    """
    summary = "Kubernetes worker join file permissions"
    try:
        _context_data, control, mount_point, _config = _resolve_mount_point(host)
        if control is None:
            return _skip(summary, "No Kubernetes nodes are mapped")

        # Legacy file must be absent from NFS
        legacy_path = f"{mount_point}/worker-join-command.sh"
        stat_result = remote_command(
            host, control, PXEBOOT_COMMANDS["join_file_stat"] % legacy_path
        )
        legacy_absent = stat_result.rc != 0
        fields = [
            ("Legacy file absent from NFS", "Yes" if legacy_absent else "No (security risk)"),
        ]

        # Verify at least one RAM join config exists with correct permissions
        ls_result = remote_command(
            host, control,
            f"find {_JOIN_BASE} -name join.yaml -type f 2>/dev/null | head -5",
        )
        join_files = [f for f in ls_result.stdout.strip().splitlines() if f]
        fields.append(("RAM join configs found", str(len(join_files))))

        perms_ok = True
        if join_files:
            first = join_files[0]
            perm_result = remote_command(
                host, control,
                PXEBOOT_COMMANDS["join_file_stat"] % first,
            )
            if perm_result.rc == 0:
                parts = perm_result.stdout.strip().split()
                mode, owner, group = (parts + ["", "", ""])[:3]
                perms_ok = mode == "600" and owner == "root" and group == "root"
                fields.append((f"join.yaml permissions", f"{mode} {owner}:{group}"))
            else:
                perms_ok = False
                fields.append(("join.yaml permissions", "stat failed"))

        ok = legacy_absent and bool(join_files) and perms_ok
        errors = []
        if not legacy_absent:
            errors.append("worker-join-command.sh still exists on NFS")
        if not join_files:
            errors.append(f"no RAM join configs found under {_JOIN_BASE}")
        if not perms_ok:
            errors.append("join.yaml permissions are not 600 root:root")
        return runtime_result(ok, summary, fields, "; ".join(errors) if errors else "")
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_kubernetes_cp_join_file_permissions(host):
    """Verify control-plane-join-command.sh is ABSENT from NFS.

    Legacy CP join script must not exist on the NFS share.  Per-node join
    configs for additional control planes live in
    /run/omnia/join/<cp_ip>/join.yaml on the first CP (mode 600).
    """
    summary = "Kubernetes control-plane join file permissions"
    try:
        _context_data, control, mount_point, _config = _resolve_mount_point(host)
        if control is None:
            return _skip(summary, "No Kubernetes nodes are mapped")

        legacy_path = f"{mount_point}/control-plane-join-command.sh"
        stat_result = remote_command(
            host, control, PXEBOOT_COMMANDS["join_file_stat"] % legacy_path
        )
        legacy_absent = stat_result.rc != 0

        # Also check generate-control-plane-join.sh is absent
        gen_path = f"{mount_point}/generate-control-plane-join.sh"
        gen_result = remote_command(
            host, control, PXEBOOT_COMMANDS["join_file_stat"] % gen_path
        )
        gen_absent = gen_result.rc != 0

        fields = [
            ("CP join script absent from NFS", "Yes" if legacy_absent else "No (security risk)"),
            ("Generate script absent from NFS", "Yes" if gen_absent else "No (security risk)"),
        ]

        ok = legacy_absent and gen_absent
        errors = []
        if not legacy_absent:
            errors.append("control-plane-join-command.sh still exists on NFS")
        if not gen_absent:
            errors.append("generate-control-plane-join.sh still exists on NFS")
        return runtime_result(ok, summary, fields, "; ".join(errors) if errors else "")
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_kubernetes_worker_join_file_format(host):
    """Verify worker RAM join configs are valid JoinConfiguration YAML.

    Each worker has a /run/omnia/join/<worker_ip>/join.yaml on the first CP.
    The YAML must contain kind: JoinConfiguration and must NOT contain
    controlPlane (which would be a CP config).
    """
    summary = "Kubernetes worker join file format"
    try:
        context, rows, control, _config = _resolve_cluster_rows(host)
        if control is None:
            return _skip(summary, "No Kubernetes nodes are mapped")

        worker_rows = [
            row for row in rows
            if "control_plane" not in row.get("EXPECTED_FUNCTIONAL_GROUP", "")
        ]
        if not worker_rows:
            return _skip(summary, "No worker nodes mapped")

        fields = []
        errors = []
        for row in worker_rows:
            ip = row["ADMIN_IP"]
            join_path = f"{_JOIN_BASE}/{ip}/join.yaml"
            content_result = remote_command(
                host, control,
                PXEBOOT_COMMANDS["join_file_content"] % join_path,
            )
            exists = content_result.rc == 0
            content = content_result.stdout.strip() if exists else ""
            has_join_kind = "kind: JoinConfiguration" in content
            has_cp_flags = "controlPlane:" in content
            ok_this = exists and has_join_kind and not has_cp_flags
            status = "valid" if ok_this else "invalid"
            if not exists:
                status = "missing"
            fields.append((f"Worker {ip}", f"{status}"))
            if not ok_this:
                errors.append(f"worker {ip}: {status}")

        return runtime_result(
            not errors, summary, fields,
            "; ".join(errors) if errors else "",
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_kubernetes_cp_join_file_format(host):
    """Verify CP RAM join configs are valid JoinConfiguration YAML.

    Each additional control plane has a /run/omnia/join/<cp_ip>/join.yaml on
    the first CP.  The YAML must contain kind: JoinConfiguration AND
    controlPlane: (certificate-key section).
    """
    summary = "Kubernetes control-plane join file format"
    try:
        context, rows, control, _config = _resolve_cluster_rows(host)
        if control is None:
            return _skip(summary, "No Kubernetes nodes are mapped")

        # Additional CPs (not the first one — it runs kubeadm init, not join)
        cp_rows = [
            row for row in rows
            if "control_plane" in row.get("EXPECTED_FUNCTIONAL_GROUP", "")
            and "first" not in row.get("EXPECTED_FUNCTIONAL_GROUP", "")
        ]
        if not cp_rows:
            return _skip(summary, "No additional control-plane nodes mapped")

        fields = []
        errors = []
        for row in cp_rows:
            ip = row["ADMIN_IP"]
            join_path = f"{_JOIN_BASE}/{ip}/join.yaml"
            content_result = remote_command(
                host, control,
                PXEBOOT_COMMANDS["join_file_content"] % join_path,
            )
            exists = content_result.rc == 0
            content = content_result.stdout.strip() if exists else ""
            has_join_kind = "kind: JoinConfiguration" in content
            has_cp_flags = "controlPlane:" in content
            ok_this = exists and has_join_kind and has_cp_flags
            status = "valid" if ok_this else "invalid"
            if not exists:
                status = "missing"
            fields.append((f"CP {ip}", f"{status}"))
            if not ok_this:
                errors.append(f"cp {ip}: {status}")

        return runtime_result(
            not errors, summary, fields,
            "; ".join(errors) if errors else "",
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_kubernetes_bootstrap_token_ttl(host):
    """Run the RAM-based refresh script, extract tokens, verify TTL.

    Steps:
      1. Execute /usr/local/bin/generate-join-configs.sh on the first CP.
      2. Read RAM join configs from /run/omnia/join/<ip>/join.yaml and
         extract the token: value from each.
      3. Run 'kubeadm token list' and look up each extracted token.
      4. Assert: EXPIRES is not '<forever>' and falls within the configured TTL.
    """
    summary = "Kubernetes bootstrap token TTL"
    try:
        context, rows, control, config = _resolve_cluster_rows(host)
        if control is None:
            return _skip(summary, "No Kubernetes nodes are mapped")

        _context_data, _ctrl, mount_point, _cfg = _resolve_mount_point(host)
        configured_ttl_str = str(config.get("k8s_bootstrap_token_ttl", "2h")).strip()
        configured_ttl_seconds = _parse_ttl_seconds(configured_ttl_str)

        # Run the RAM-based refresh script on the first CP
        run_result = remote_command(
            host, control,
            PXEBOOT_COMMANDS["join_refresh_script"] % _REFRESH_SCRIPT,
        )
        if run_result.rc != 0:
            return runtime_result(
                False, summary,
                [("Refresh script", _REFRESH_SCRIPT),
                 ("Exit code", run_result.rc),
                 ("Output", run_result.stdout.strip()[-300:])],
                f"Refresh script failed (rc={run_result.rc})",
            )

        # Collect tokens from all RAM join configs
        ls_result = remote_command(
            host, control,
            f"find {_JOIN_BASE} -name join.yaml -type f 2>/dev/null",
        )
        join_files = [f for f in ls_result.stdout.strip().splitlines() if f]
        if not join_files:
            return runtime_result(
                False, summary,
                [("Refresh script", _REFRESH_SCRIPT)],
                f"No join configs found under {_JOIN_BASE} after refresh",
            )

        # Extract token from each join config
        extracted_tokens = []
        for join_path in join_files:
            content_result = remote_command(
                host, control,
                PXEBOOT_COMMANDS["join_file_content"] % join_path,
            )
            if content_result.rc == 0:
                # Token is in YAML: token: "abcdef.0123456789abcdef"
                token_match = re.search(
                    r'token:\s*"?([a-z0-9]{6}\.[a-z0-9]{16})"?',
                    content_result.stdout,
                )
                if token_match:
                    node_ip = join_path.split("/")[-2]
                    extracted_tokens.append((node_ip, token_match.group(1)))

        if not extracted_tokens:
            return runtime_result(
                False, summary,
                [("Refresh script", _REFRESH_SCRIPT),
                 ("Join configs", len(join_files))],
                "Could not extract tokens from any RAM join config",
            )

        token_list_result = remote_command(
            host, control, PXEBOOT_COMMANDS["kubeadm_token_list"]
        )
        if token_list_result.rc != 0:
            return runtime_result(
                False, summary,
                [("kubeadm token list", "failed"),
                 ("Error", token_list_result.stderr.strip())],
                "kubeadm token list command failed",
            )

        token_map = _parse_token_list(token_list_result.stdout)
        now = datetime.now(timezone.utc)
        fields = [
            ("Configured TTL", configured_ttl_str),
            ("Refresh script", _REFRESH_SCRIPT),
            ("Join configs found", len(join_files)),
        ]
        errors = []

        for node_ip, token_value in extracted_tokens:
            label = f"Node {node_ip}"
            if token_value not in token_map:
                fields.append((f"{label} ({token_value})", "not found in token list"))
                errors.append(f"{label} token {token_value} not in kubeadm token list")
                continue

            entry = token_map[token_value]
            expires_str = entry["expires"]

            if expires_str in ("<forever>", "<none>", ""):
                fields.append((
                    f"{label} ({token_value})",
                    f"expires={expires_str} (permanent token)",
                ))
                errors.append(f"{label} token has no expiry — --ttl 0 regression")
                continue

            try:
                expires_dt = datetime.fromisoformat(
                    expires_str.replace("Z", "+00:00")
                )
            except ValueError:
                fields.append((
                    f"{label} ({token_value})",
                    f"cannot parse EXPIRES={expires_str!r}",
                ))
                errors.append(f"{label} EXPIRES not parseable: {expires_str!r}")
                continue

            remaining_seconds = (expires_dt - now).total_seconds()
            within_window = (
                0 < remaining_seconds
                <= configured_ttl_seconds + _TTL_TOLERANCE_SECONDS
            )
            fields.append((
                f"{label} ({token_value})",
                f"{'valid' if within_window else 'invalid'} expires={expires_str} "
                f"(~{int(remaining_seconds)}s remaining, configured={configured_ttl_str})",
            ))
            if not within_window:
                errors.append(
                    f"{label} token TTL {int(remaining_seconds)}s outside "
                    f"window (0, {configured_ttl_seconds + _TTL_TOLERANCE_SECONDS}]"
                )

        return runtime_result(
            not errors, summary, fields,
            "; ".join(errors) if errors else "",
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)
