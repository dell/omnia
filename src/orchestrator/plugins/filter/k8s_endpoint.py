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
"""Ansible filter plugin for resolving Kubernetes cluster endpoint addresses."""

from __future__ import annotations

import ipaddress
import socket
from typing import Any


def resolve_k8s_endpoint(
    vip_input: Any, custom_hostname: Any = "", domain: Any = "omnia.test"
) -> dict[str, str]:
    """Resolve virtual_ip_address input into endpoint dictionary."""
    raw = str(vip_input or "").strip()
    c_host = str(custom_hostname or "").strip()
    dom = str(domain or "omnia.test").strip()
    _r = lambda v4, v6, host: {"kube_vip": v4, "k8s_vip_ipv6": v6, "k8s_vip_hostname": c_host or host, "cluster_api_hostname": host}

    if "," in raw:
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        return _r(parts[0] if parts else "", parts[1] if len(parts) > 1 else "", c_host or f"k8s-api.{dom}")
    try:
        ip = ipaddress.ip_address(raw)
        v4 = str(ip) if isinstance(ip, ipaddress.IPv4Address) else ""
        v6 = str(ip) if isinstance(ip, ipaddress.IPv6Address) else ""
        return _r(v4, v6, c_host or f"k8s-api.{dom}")
    except ValueError:
        pass
    v4, v6 = "", ""
    try:
        for _, _, _, _, sockaddr in socket.getaddrinfo(raw, None, socket.AF_UNSPEC, socket.SOCK_STREAM):
            try:
                parsed = ipaddress.ip_address(sockaddr[0])
                if isinstance(parsed, ipaddress.IPv4Address) and not v4:
                    v4 = str(parsed)
                elif isinstance(parsed, ipaddress.IPv6Address) and not v6:
                    v6 = str(parsed)
            except ValueError:
                continue
    except (socket.gaierror, socket.herror, OSError):
        pass
    if not v4:
        raise ValueError(
            f"Kubernetes endpoint hostname '{raw}' could not be resolved to an IPv4 address for kube-vip."
        )
    return _r(v4, v6, raw)


class FilterModule:  # pylint: disable=too-few-public-methods
    """Ansible filter plugin for resolving Kubernetes endpoints."""

    def filters(self) -> dict[str, Any]:
        """Return filter name mapping."""
        return {"resolve_k8s_endpoint": resolve_k8s_endpoint}
