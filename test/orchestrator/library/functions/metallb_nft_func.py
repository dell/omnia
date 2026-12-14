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

"""MetalLB BGP non-functional checks for multi-subnet clusters (ER-ORCH-012)."""

import re
import shlex
from typing import Any

from ._kubernetes_helpers import is_haproxy_endpoint_mode
from ._pxeboot_helpers import remote_command
from ._workload_helpers import kubernetes_context
from .kubernetes_storage_pxeboot_func import kubernetes_nfs_storage

METALLB_RENDERED_FILES = ("bgp-resources.yaml", "node-labels.txt")
_CREDENTIAL_KEY = re.compile(
    r"^[\s-]*[\"']?(password|passwd|passwordSecret|secret|secretRef|token|bearerToken|"
    r"privateKey|private_key|apiKey)[\"']?\s*:",
    re.IGNORECASE | re.MULTILINE,
)
_SECRET_KIND = re.compile(r"^kind:\s*Secret\s*$", re.MULTILINE)
_SUMMARY = "MetalLB rendered resources contain no credentials"


def credential_findings(name: str, text: str) -> list[str]:
    """Return ``file:line key`` for every credential key or Secret object in ``text``."""
    findings = []
    for pattern in (_CREDENTIAL_KEY, _SECRET_KIND):
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            findings.append(f"{name}:{line} {match.group(0).strip()}")
    return sorted(findings)


def _result(success: bool, fields: list[tuple[str, object]], error: str = "") -> dict[str, Any]:
    return {"success": success, "details": _SUMMARY, "fields": fields, "error": error}


def check_metallb_rendered_no_credentials(host) -> dict[str, Any]:
    """TC-NFT-005: scan the published MetalLB BGP resources for credential keys.

    The files are read on the primary control plane from the Kubernetes NFS
    share. Flat clusters publish no BGP resources and are skipped; a
    multi-subnet cluster whose files are missing fails.
    """
    try:
        context, rows, control, config = kubernetes_context(host)
        if not rows:
            return {"skipped": True, "reason": "No Kubernetes nodes are mapped"}
        if not is_haproxy_endpoint_mode(rows, context.get("network_spec") or {}):
            return {"skipped": True, "reason": "Flat cluster: MetalLB BGP resources are not published"}
        metallb_dir = f"{kubernetes_nfs_storage(context, config)['mount_point']}/metallb"
    except (ValueError, TypeError, KeyError, RuntimeError) as exc:
        return _result(False, [], str(exc))
    fields: list[tuple[str, object]] = [("Directory", metallb_dir)]
    findings: list[str] = []
    missing: list[str] = []
    for name in METALLB_RENDERED_FILES:
        path = f"{metallb_dir}/{name}"
        probe = remote_command(host, control, f"test -f {shlex.quote(path)} && cat {shlex.quote(path)}")
        if probe.rc != 0:
            missing.append(name)
            continue
        findings.extend(credential_findings(name, probe.stdout))
    if missing:
        return _result(False, [*fields, ("Missing", ", ".join(missing))],
                       "multi-subnet cluster but MetalLB BGP resources were not published")
    fields.append(("Files scanned", len(METALLB_RENDERED_FILES)))
    if findings:
        return _result(False, [*fields, ("Findings", "; ".join(findings))],
                       "credential keys found in rendered MetalLB resources")
    return _result(True, fields)
