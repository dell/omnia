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

# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-CERT-001.1, CG-API-001.4, CG-API-001.10,
# CG-LOGGING-001.2, CG-SECRETS-001.5
# ****

"""Bounded, fail-closed discovery of online project Runners (ER-BSM-005 FR-3).

The project Runner list is filtered by ``status=online`` and the full canonical
tag list, so GitLab itself returns only Runners carrying every tag; Omnia adds no
substring, case-folding or any-tag matching. Only connection failures, timeouts,
HTTP 429 and HTTP 5xx are retried, inside one deadline (NFR-1.2, NFR-2.2).
Redirects, authentication, authorization, unsupported API, malformed responses
and certificate errors fail immediately. Errors carry the failure class, HTTP
status and request phase only, never the token or a response body.
"""

import json
import ssl
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import quote

from ansible.module_utils.urls import open_url

DEADLINE_SECONDS = 60
REQUEST_TIMEOUT = 15
PER_PAGE = 100
MAX_PAGES = 10
RETRY_DELAYS = (1, 2, 4, 8, 16)
TRANSIENT_STATUSES = (429, 500, 502, 503, 504)


class DiscoveryError(Exception):
    """Fail-closed discovery failure; ``kind`` classifies it for diagnostics."""

    def __init__(self, kind: str, phase: str, status: int = 0) -> None:
        detail = f" (HTTP {status})" if status else ""
        super().__init__(f"{phase}: {kind}{detail}")
        self.kind = kind
        self.phase = phase
        self.status = status


def _is_tls_error(exc: BaseException) -> bool:
    """True for certificate or TLS handshake failures, which are never retried."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, (ssl.SSLError, ssl.CertificateError)):
            return True
        exc = getattr(exc, "reason", None) or exc.__cause__ or exc.__context__
    return False


class RunnerDiscovery:
    """GitLab project Runner queries sharing one deadline and request counter."""

    # pylint: disable=too-many-arguments,too-many-positional-arguments
    def __init__(
        self,
        base_url: str,
        token: str,
        ca_path: Optional[str] = None,
        deadline: float = DEADLINE_SECONDS,
        opener: Callable = open_url,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._base = base_url.rstrip("/") + "/api/v4"
        self._headers = {"PRIVATE-TOKEN": token, "Accept": "application/json"}
        self._ca_path = ca_path or None
        self._opener = opener
        self._clock = clock
        self._sleep = sleep
        self._deadline = clock() + deadline
        self.requests = 0

    def _remaining(self) -> float:
        return self._deadline - self._clock()

    def _once(self, path: str, phase: str) -> Tuple[Any, Dict[str, str]]:
        """One verified GET; returns (parsed JSON, lower-cased headers)."""
        remaining = self._remaining()
        if remaining <= 0:
            raise DiscoveryError("timeout", phase)
        self.requests += 1
        try:
            resp = self._opener(
                self._base + path,
                method="GET",
                headers=dict(self._headers),
                ca_path=self._ca_path,
                validate_certs=True,
                # A redirect would resend PRIVATE-TOKEN to another location.
                follow_redirects="none",
                timeout=max(1, min(REQUEST_TIMEOUT, int(remaining))),
            )
            status = resp.getcode()
            headers = {k.lower(): v for k, v in (resp.headers or {}).items()}
            raw = resp.read()
        except Exception as exc:  # pylint: disable=broad-exception-caught
            status = int(getattr(exc, "code", 0) or 0)
            if status:
                raise self._http_error(status, phase) from None
            if _is_tls_error(exc):
                raise DiscoveryError("tls", phase) from None
            raise DiscoveryError("transport", phase) from None
        if status != 200:
            raise self._http_error(status, phase)
        try:
            return json.JSONDecoder().decode(raw.decode("utf-8")), headers
        except (ValueError, UnicodeDecodeError, AttributeError):
            raise DiscoveryError("malformed", phase) from None

    @staticmethod
    def _http_error(status: int, phase: str) -> DiscoveryError:
        if 300 <= status < 400:
            return DiscoveryError("redirect", phase, status)
        if status in (401, 403):
            return DiscoveryError("unauthorized", phase, status)
        if status == 404:
            return DiscoveryError("unsupported", phase, status)
        if status in TRANSIENT_STATUSES:
            return DiscoveryError("transient", phase, status)
        return DiscoveryError("http", phase, status)

    def get(self, path: str, phase: str) -> Tuple[Any, Dict[str, str]]:
        """GET with bounded retries for transient failures only."""
        for delay in RETRY_DELAYS + (None,):
            try:
                return self._once(path, phase)
            except DiscoveryError as exc:
                if exc.kind not in ("transient", "transport") or delay is None:
                    raise
                if self._remaining() <= delay:
                    raise DiscoveryError("timeout", phase, exc.status) from None
                self._sleep(delay)
        raise DiscoveryError("timeout", phase)  # pragma: no cover

    def online_runners(self, project_id: str, tags: Sequence[str], phase: str) -> List[Dict]:
        """All online project-available Runners carrying every tag, across pages."""
        query = f"status=online&per_page={PER_PAGE}"
        if tags:
            query += "&tag_list=" + quote(",".join(tags), safe="")
        runners: List[Dict] = []
        page = 1
        for _ in range(MAX_PAGES):
            data, headers = self.get(
                f"/projects/{quote(str(project_id), safe='')}/runners?{query}&page={page}", phase
            )
            runners.extend(_validated_page(data, phase))
            next_page = str(headers.get("x-next-page", "")).strip()
            if not next_page:
                return runners
            if not next_page.isdigit() or int(next_page) <= page:
                raise DiscoveryError("malformed", phase)
            page = int(next_page)
        raise DiscoveryError("inventory_too_large", phase)


def _validated_page(data: Any, phase: str) -> List[Dict]:
    """Reject anything but a list of Runner objects with integer ids."""
    if not isinstance(data, list):
        raise DiscoveryError("malformed", phase)
    page = []
    for item in data:
        if (
            not isinstance(item, dict)
            or isinstance(item.get("id"), bool)
            or not isinstance(item.get("id"), int)
        ):
            raise DiscoveryError("malformed", phase)
        if item.get("status", "online") != "online" or item.get("paused") is True:
            continue
        page.append({"id": item["id"], "runner_type": str(item.get("runner_type", ""))[:32]})
    return page


def verify(discovery: RunnerDiscovery, project_id: str, tags: Sequence[str]) -> Dict[str, Any]:
    """Return the sanitized preflight result; raises DiscoveryError on unsafe evidence."""
    eligible = discovery.online_runners(project_id, tags, "eligible runner query")
    result: Dict[str, Any] = {
        "eligible_count": len(eligible),
        "eligible_ids": sorted(r["id"] for r in eligible),
        "online_count": len(eligible),
        "missing_tags": [],
        "tag_count": len(tags),
    }
    if eligible or not tags:
        return result
    result["online_count"] = len(discovery.online_runners(project_id, (), "online runner query"))
    for tag in tags:
        if not discovery.online_runners(project_id, (tag,), "per-tag diagnostic query"):
            result["missing_tags"].append(tag)
    return result
