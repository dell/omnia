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
"""Hostname-mode checks of the existing suites (ER-IMG-001 FR-2.1, FR-3.1; ER-MAIN-002 FR-1.1).

In this release every client reaches MinIO and the registry by the OIM name, in IPv4-only and in
dual-stack mode, and only the IPv6 parts depend on the mode. The functions here take a testinfra
host (local or remote) and apply one rule: the name resolves to the declared addresses, and the
services answer by that name over every declared family.
"""

import ipaddress
import shlex
from typing import Any, Dict, List

import yaml

from omnia_auto import read_remote_env

from ._config_helpers import _load_remote_ibm_config
from .build_status_func import (
    _get_project_name,
    _get_shared_path,
)  # pylint: disable=protected-access
from ..vars.common_vars import REGISTRY_PORT

MINIO_PORT = 9000


def declared(host) -> Dict[str, str]:
    """Return the OIM name, IPv4 and IPv6 of the target's omnia.env (empty when not set)."""

    def value(key: str) -> str:
        return read_remote_env(host, key, required=False) or ""

    name = value("SYSTEM_OIM_HOSTNAME")
    if not name and value("SYSTEM_HOSTNAME") and value("SYSTEM_DOMAIN_NAME"):
        name = f"{value('SYSTEM_HOSTNAME')}.{value('SYSTEM_DOMAIN_NAME')}"
    return {
        "name": name,
        "ipv4": value("SYSTEM_ADMIN_NIC_IPV4"),
        "ipv6": value("SYSTEM_ADMIN_NIC_IPV6"),
    }


def canonical(address: str) -> str:
    """Return the canonical text form of an IP address, or the input when it is not one."""
    try:
        return str(ipaddress.ip_address(address.strip().strip("[]")))
    except ValueError:
        return address.strip()


def resolved_addresses(host, name: str) -> List[str]:
    """Return the canonical addresses *name* resolves to on the target (getent ahosts)."""
    result = host.run(f"getent ahosts {shlex.quote(name)}")
    found = {canonical(line.split()[0]) for line in result.stdout.splitlines() if line.split()}
    return sorted(found)


def check_name_resolution(host) -> Dict[str, Any]:
    """The OIM name resolves to the declared IPv4 and, when declared, the IPv6 address."""
    ident = declared(host)
    if not ident["name"]:
        return {
            "success": False,
            "details": "  OIM name: (not available)",
            "error": (
                "No OIM name; set SYSTEM_HOSTNAME and SYSTEM_DOMAIN_NAME," " or SYSTEM_OIM_HOSTNAME"
            ),
        }
    found = resolved_addresses(host, ident["name"])
    wanted = [canonical(ident[key]) for key in ("ipv4", "ipv6") if ident[key]]
    missing = [address for address in wanted if address not in found]
    return {
        "success": bool(wanted) and not missing,
        "name": ident["name"],
        "resolved": found,
        "missing": missing,
        "details": (
            f"  {ident['name']} resolves to {', '.join(found) or '(nothing)'}; "
            f"declared {', '.join(wanted)}"
        ),
        "error": (
            None
            if wanted and not missing
            else f"{ident['name']} does not resolve to "
            f"{', '.join(missing) or 'a declared address'}. "
            "Fix: add the name to DNS or /etc/hosts for every declared OIM address"
        ),
    }


def check_admin_ipv6(host) -> Dict[str, Any]:
    """SYSTEM_ADMIN_NIC_IPV6, when declared, is assigned to a local interface."""
    ipv6 = declared(host)["ipv6"]
    if not ipv6:
        return {
            "success": True,
            "declared": False,
            "details": "  SYSTEM_ADMIN_NIC_IPV6: (not set)",
            "error": None,
        }
    result = host.run("ip -6 -o addr show")
    assigned = {
        canonical(token.split("/")[0])
        for line in result.stdout.splitlines()
        for token in line.split()
        if ":" in token
    }
    ok = canonical(ipv6) in assigned
    return {
        "success": ok,
        "declared": True,
        "details": f"  SYSTEM_ADMIN_NIC_IPV6: {ipv6} ({'assigned' if ok else 'NOT assigned'})",
        "error": None if ok else f"SYSTEM_ADMIN_NIC_IPV6 ({ipv6}) is not assigned to any interface",
    }


def _status_code(host, family_flag: str, url: str) -> str:
    result = host.run(
        f"curl {family_flag} -s -o /dev/null -w '%{{http_code}}' --max-time 10 {shlex.quote(url)}"
    )
    return result.stdout.strip() or "000"


def check_services_by_name(host) -> Dict[str, Any]:
    """The registry (and MinIO, for the minio provider) answer by the OIM name per family."""
    ident = declared(host)
    if not ident["name"]:
        return {
            "success": False,
            "probes": {},
            "details": "  OIM name: (not available)",
            "error": "No OIM name is available",
        }
    provider = str(
        ((_load_remote_ibm_config(host) or {}).get("s3_configurations") or {}).get("provider")
        or "minio"
    ).lower()
    families = [("IPv4", "-4")] + ([("IPv6", "-6")] if ident["ipv6"] else [])
    targets = [("registry", f"http://{ident['name']}:{REGISTRY_PORT}/v2/")]
    if provider == "minio":
        targets.append(("minio", f"http://{ident['name']}:{MINIO_PORT}/minio/health/live"))
    probes = {
        f"{label} {family}": _status_code(host, flag, url)
        for label, url in targets
        for family, flag in families
    }
    failed = [key for key, code in probes.items() if code != "200"]
    return {
        "success": not failed,
        "probes": probes,
        "provider": provider,
        "details": "\n".join(f"  {key}: HTTP {code}" for key, code in probes.items()),
        "error": (
            None if not failed else f"No HTTP 200 by name {ident['name']} for: {', '.join(failed)}"
        ),
    }


def check_status_endpoints(host) -> Dict[str, Any]:  # pylint: disable=too-many-locals
    """build_status.yml has hostname endpoints for local services; an external S3 passes through."""
    ident = declared(host)
    path = f"{_get_shared_path(host)}/output/{_get_project_name(host)}/build_status.yml"
    result = host.run(f"cat {shlex.quote(path)}")
    if result.rc != 0:
        return {
            "success": False,
            "not_found": True,
            "details": f"  {path}: not found",
            "error": f"{path} not found",
        }
    status = yaml.safe_load(result.stdout) or {}
    s3_status = status.get("s3_configurations") or {}
    configured = (_load_remote_ibm_config(host) or {}).get("s3_configurations") or {}
    provider = str(configured.get("provider") or "minio").lower()
    problems: List[str] = []
    if "boot_endpoint_url" not in s3_status:
        problems.append("boot_endpoint_url is not written")
    endpoint = str(s3_status.get("endpoint_url") or "")
    boot = str(s3_status.get("boot_endpoint_url") or "")
    if provider == "minio":
        expected = f"http://{ident['name']}:{MINIO_PORT}"
        if endpoint != expected:
            problems.append(
                f"endpoint_url is '{endpoint}', expected the hostname form '{expected}'"
            )
        if boot:
            problems.append(f"boot_endpoint_url is '{boot}', expected empty for the local MinIO")
    else:
        passed = str(configured.get("endpoint_url") or "")
        if endpoint != passed:
            problems.append(
                f"endpoint_url is '{endpoint}', expected the configured value '{passed}' unchanged"
            )
        wanted_boot = str(configured.get("boot_endpoint_url") or "") if "://[" in passed else ""
        if boot != wanted_boot:
            problems.append(f"boot_endpoint_url is '{boot}', expected '{wanted_boot}'")
    for arch_entries in status.get("functional_group_images") or []:
        for images in (arch_entries or {}).values():
            for image in images or []:
                oci = (image or {}).get("oci") or {}
                reference = str(oci.get("reference") or "")
                if oci.get("registry_mode") == "local" and not reference.startswith(
                    f"{ident['name']}:{REGISTRY_PORT}/"
                ):
                    problems.append(
                        f"local OCI reference '{reference}' does not start with "
                        f"{ident['name']}:{REGISTRY_PORT}/"
                    )
    return {
        "success": not problems,
        "provider": provider,
        "endpoint_url": endpoint,
        "boot_endpoint_url": boot,
        "details": (
            f"  provider={provider} endpoint_url={endpoint} "
            f"boot_endpoint_url={boot or '(empty)'}"
        ),
        "error": None if not problems else "; ".join(problems),
    }
