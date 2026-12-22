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

"""Throwaway LoadBalancer service for MetalLB BGP reachability checks (ER-ORCH-012)."""

import secrets
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from ..vars.pxeboot_vars import KUBERNETES_TEST_IMAGE_DEFAULT, PXEBOOT_COMMANDS
from ._pxeboot_helpers import remote_command, remote_json

_NAME = "fvt-lb"
_PORT = "8080"
_IP_ATTEMPTS = 12
_REACH_ATTEMPTS = 12
_POLL_SECONDS = 5
_POD_WAIT_SECONDS = 120


def _external_ip(svc: dict[str, Any]) -> str:
    ingress = svc.get("status", {}).get("loadBalancer", {}).get("ingress", [])
    return str(ingress[0].get("ip", "")) if ingress else ""


def _wait_for_ip(host, control, namespace: str) -> str:
    """Poll until the throwaway service has an external IP (empty when none is assigned)."""
    for _ in range(_IP_ATTEMPTS):
        payload = remote_json(host, control, PXEBOOT_COMMANDS["metallb_svc_lb"])
        for svc in payload.get("items", []):
            meta = svc.get("metadata", {})
            if meta.get("name") == _NAME and meta.get("namespace") == namespace and _external_ip(svc):
                return _external_ip(svc)
        time.sleep(_POLL_SECONDS)
    return ""


def _wait_until_reachable(host, control, ip: str) -> None:
    """Give BGP time to advertise the new address before the caller probes each rack."""
    for _ in range(_REACH_ATTEMPTS):
        if remote_command(host, control, PXEBOOT_COMMANDS["metallb_curl_svc"] % (ip, _PORT)).rc == 0:
            return
        time.sleep(_POLL_SECONDS)


@contextmanager
def temporary_lb_service(host, control, tag: str, fields: list) -> Iterator[dict[str, str]]:
    """Create a namespace, an HTTP deployment and a LoadBalancer service; always delete them.

    Yields ``{"ip", "port", "name", "namespace", "error"}``. ``error`` is empty on success; on
    failure ``ip`` is empty and ``error`` says which step failed. The namespace is removed on exit.
    """
    namespace = f"omnia-fvt-{tag}-{secrets.token_hex(4)}"
    info = {"ip": "", "port": _PORT, "name": _NAME, "namespace": namespace, "error": ""}
    created = False
    try:
        if remote_command(host, control, PXEBOOT_COMMANDS["kubernetes_namespace_create"] % namespace).rc != 0:
            info["error"] = "Could not create the test namespace"
        else:
            created = True
            steps = (
                (PXEBOOT_COMMANDS["kubernetes_create_deployment"] % (_NAME, namespace, KUBERNETES_TEST_IMAGE_DEFAULT),
                 "Could not create the test deployment"),
                (PXEBOOT_COMMANDS["kubernetes_expose_deployment"] % (_NAME, namespace),
                 "Could not create the test LoadBalancer service"),
            )
            for command, message in steps:
                if remote_command(host, control, command).rc != 0:
                    info["error"] = message
                    break
            if not info["error"]:
                remote_command(host, control, PXEBOOT_COMMANDS["kubernetes_wait_pods"] % (namespace, _POD_WAIT_SECONDS))
                info["ip"] = _wait_for_ip(host, control, namespace)
                if info["ip"]:
                    _wait_until_reachable(host, control, info["ip"])
                else:
                    info["error"] = "The test LoadBalancer service was not given an external IP"
        yield info
    finally:
        if created:
            try:
                result = remote_command(
                    host, control, PXEBOOT_COMMANDS["kubernetes_namespace_delete"] % namespace
                )
                fields.append(("Cleanup", "test namespace removed" if result.rc == 0 else "test namespace left"))
            except (OSError, RuntimeError) as exc:
                fields.append(("Cleanup", f"error: {exc}"))
