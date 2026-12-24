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

# pylint: disable=line-too-long
"""Flat-mode (control planes in one subnet) FVT checks (ER-ORCH-012).

Story: ER-ORCH-012-flat-network-regression-verification
ER test-plan cases: TC-FVT-007, TC-FVT-011
"""

import ipaddress
from typing import Any, Dict

from ..vars.pxeboot_vars import PXEBOOT_COMMANDS
from ._kubernetes_helpers import is_haproxy_endpoint_mode
from ._pxeboot_helpers import (
    remote_command,
    remote_json,
    runtime_exception,
    runtime_result,
)
from ._workload_helpers import kubernetes_context as _context
from ._workload_helpers import optional_skip as _skip

_MULTI_SUBNET_REASON = "Multi-subnet cluster: the flat-mode checks do not apply"


def check_flat_mode_resources(host) -> Dict[str, Any]:  # pylint: disable=too-many-locals
    """TC-FVT-007: a flat cluster has an IPAddressPool per pool, an L2Advertisement and no BGP resources.

    Read-only. Verifies in flat mode:
    - At least one IPAddressPool and one L2Advertisement exist
    - No BGPPeer and no BGPAdvertisement exist
    """
    summary = "Flat cluster keeps L2: address pools and an L2Advertisement, no BGP resources"
    try:
        workload, rows, control, _config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        if is_haproxy_endpoint_mode(rows, workload.get("network_spec") or {}):
            return _skip(summary, _MULTI_SUBNET_REASON)
        counts = {
            label: len(remote_json(host, control, PXEBOOT_COMMANDS[key]).get("items", []))
            for label, key in (
                ("IPAddressPool", "metallb_ip_address_pools"),
                ("L2Advertisement", "metallb_l2_advertisements"),
                ("BGPPeer", "metallb_bgp_peers"),
                ("BGPAdvertisement", "metallb_bgp_advertisements"),
            )
        }
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    failures = [f"No {label} exists" for label in ("IPAddressPool", "L2Advertisement") if not counts[label]]
    failures += [f"{counts[label]} {label} object(s) exist in a flat cluster" for label in ("BGPPeer", "BGPAdvertisement") if counts[label]]
    return runtime_result(not failures, summary, list(counts.items()), "; ".join(failures))


def check_flat_vip_certificate(host) -> Dict[str, Any]:
    """TC-FVT-011: the kube-vip VIP answers on 6443 and the API certificate is valid for its address.

    Read-only. From the primary control plane, connects to the VIP address and
    verifies the certificate against the cluster CA for that IP address.
    """
    summary = "Flat-mode VIP answers on 6443 with a certificate valid for its IP"
    try:
        workload, rows, control, config = _context(host)
        if not rows:
            return _skip(summary, "No Kubernetes nodes are mapped")
        if is_haproxy_endpoint_mode(rows, workload.get("network_spec") or {}):
            return _skip(summary, _MULTI_SUBNET_REASON)
        vip = str(ipaddress.IPv4Address(str((config or {}).get("virtual_ip_address", ""))))
        result = remote_command(host, control, PXEBOOT_COMMANDS["kubernetes_vip_certificate"].format(vip=vip))
    except (OSError, RuntimeError, TypeError, ValueError, KeyError) as exc:
        return runtime_exception(summary, exc)

    verified = "Verify return code: 0 (ok)" in result.stdout
    fields: list[tuple[str, object]] = [("Virtual IP", vip), ("Certificate check", "valid for the VIP" if verified else "failed")]
    return runtime_result(
        verified,
        summary,
        fields,
        "" if verified else f"The certificate presented at {vip}:6443 is not valid for that IP address",
    )
