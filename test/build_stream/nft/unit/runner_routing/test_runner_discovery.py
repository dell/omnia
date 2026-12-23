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

"""BSM_UT_005_003 / BSM_UT_005_007: fail-closed Runner discovery and sanitized diagnostics.

ER-BSM-005 FR-3, NFR-1.2, NFR-2.2, NFR-5.2; HLD BSM-005-C3, BSM-005-C7, IF-1, IF-10, D9, D10.
The GitLab adapter runs against an in-process fake transport (no network).
"""

import json
import socket
import ssl
import urllib.error
from urllib.parse import parse_qs, urlsplit

import pytest

pytestmark = pytest.mark.unit

# Synthetic sentinels are assembled at run time so secret scanners see no token shape.
SENTINEL = "glpat-" + "sentinel-secret-0123456789"
BODY_SECRET = "glrt-" + "body-secret-sentinel-0001"


class _Resp:
    def __init__(self, status, body, headers=None):
        self._status, self._body, self.headers = status, body, headers or {}

    def getcode(self):
        return self._status

    def read(self):
        return self._body if isinstance(self._body, bytes) else json.dumps(self._body).encode()


class FakeGitLab:
    """Records requests; each route maps a query to a list of responses or exceptions."""

    def __init__(self, inventory=None, pages=1, failures=None):
        self.inventory = inventory or []
        self.pages = pages
        self.failures = list(failures or [])
        self.calls = []

    def __call__(self, url, **kwargs):
        assert kwargs["validate_certs"] is True and kwargs["follow_redirects"] == "none"
        assert kwargs["headers"]["PRIVATE-TOKEN"] == SENTINEL
        self.calls.append(url)
        if self.failures:
            failure = self.failures.pop(0)
            if isinstance(failure, BaseException):
                raise failure
            return failure
        query = parse_qs(urlsplit(url).query)
        wanted = set(query.get("tag_list", [""])[0].split(",")) - {""}
        page = int(query.get("page", ["1"])[0])
        matching = [r for r in self.inventory if r["online"] and wanted <= set(r["tags"])]
        size = -(-len(matching) // self.pages) if matching else 0
        chunk = matching[(page - 1) * size : page * size] if size else []
        headers = {"X-Next-Page": str(page + 1) if page < self.pages else ""}
        return _Resp(
            200,
            [
                {
                    "id": r["id"],
                    "status": "online",
                    "runner_type": "project_type",
                    "description": BODY_SECRET,
                }
                for r in chunk
            ],
            headers,
        )


class Clock:
    """Deterministic monotonic clock advanced by sleeps."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def _discovery(bs, fake, deadline=60, clock=None):
    clock = clock or Clock()
    mod = bs.util("runner_discovery")
    return mod, mod.RunnerDiscovery(
        "https://gitlab.example.test",
        SENTINEL,
        None,
        deadline=deadline,
        opener=fake,
        clock=clock,
        sleep=clock.sleep,
    )


def _runners(count, eligible_index=None):
    runners = [{"id": i + 1, "online": True, "tags": ["on-prem"]} for i in range(count)]
    if eligible_index is not None:
        runners[eligible_index]["tags"] = ["on-prem", "hpc-cluster", "rhel10"]
    return runners


def test_request_filters_by_online_status_and_full_tag_list(bs):
    """GIVEN two tags THEN one query carries status=online and both tags (no client-side match)."""
    fake = FakeGitLab(_runners(3, eligible_index=2))
    mod, disc = _discovery(bs, fake)
    result = mod.verify(disc, "42", ("on-prem", "hpc-cluster"))
    query = parse_qs(urlsplit(fake.calls[0]).query)
    assert query["status"] == ["online"] and query["tag_list"] == ["on-prem,hpc-cluster"]
    assert result["eligible_ids"] == [3] and disc.requests == 1


def test_final_page_match_across_100_runners_within_budget(bs):
    """GIVEN 100 Runners over 4 pages and the match on the last page THEN success (NFR-1.2)."""
    fake = FakeGitLab(_runners(100, eligible_index=99), pages=1)
    inventory = [{"id": i, "online": True, "tags": ["on-prem", "hpc-cluster"]} for i in range(1, 5)]
    paged = FakeGitLab(inventory, pages=4)
    mod, disc = _discovery(bs, paged)
    assert mod.verify(disc, "42", ("on-prem", "hpc-cluster"))["eligible_ids"] == [1, 2, 3, 4]
    assert disc.requests == 4
    mod, disc = _discovery(bs, fake)
    assert mod.verify(disc, "42", ("on-prem", "hpc-cluster"))["eligible_ids"] == [100]


def test_subset_matches_report_missing_tags_and_online_count(bs):
    """GIVEN online Runners that each carry only a subset THEN no match and safe diagnostics
    (AC-003)."""
    inventory = [
        {"id": 1, "online": True, "tags": ["on-prem"]},
        {"id": 2, "online": True, "tags": ["hpc-cluster"]},
        {"id": 3, "online": False, "tags": ["on-prem", "hpc-cluster"]},
    ]
    mod, disc = _discovery(bs, FakeGitLab(inventory))
    result = mod.verify(disc, "42", ("on-prem", "hpc-cluster", "gpu"))
    assert result["eligible_count"] == 0 and result["online_count"] == 2
    assert result["missing_tags"] == ["gpu"]


def test_empty_policy_accepts_any_online_runner(bs):
    """GIVEN no tags and one online Runner THEN success without a tag filter (AC-005)."""
    fake = FakeGitLab([{"id": 9, "online": True, "tags": []}])
    mod, disc = _discovery(bs, fake)
    assert mod.verify(disc, "42", ())["eligible_ids"] == [9]
    assert "tag_list" not in fake.calls[0]


def _http_error(code):
    return urllib.error.HTTPError("https://gitlab.example.test", code, "x", {}, None)


@pytest.mark.parametrize(
    "failure,kind",
    [
        (_http_error(301), "redirect"),
        (_http_error(302), "redirect"),
        (_http_error(308), "redirect"),
        (_http_error(401), "unauthorized"),
        (_http_error(403), "unauthorized"),
        (_http_error(404), "unsupported"),
        (_http_error(400), "http"),
        (urllib.error.URLError(ssl.SSLCertVerificationError("bad cert")), "tls"),
        (ssl.SSLError("handshake"), "tls"),
        (_Resp(200, b"not json"), "malformed"),
        (_Resp(200, {"id": 1}), "malformed"),
        (_Resp(200, [{"id": "1"}]), "malformed"),
        (_Resp(200, [{"id": True}]), "malformed"),
        (_Resp(200, [{"id": 1}], {"X-Next-Page": "1"}), "malformed"),
    ],
)
def test_unsafe_evidence_fails_closed_without_retry(bs, failure, kind):
    """GIVEN redirect, auth, unsupported, TLS or malformed evidence THEN fail at once (NFR-2.2)."""
    fake = FakeGitLab(failures=[failure])
    mod, disc = _discovery(bs, fake)
    with pytest.raises(mod.DiscoveryError) as excinfo:
        mod.verify(disc, "42", ("on-prem",))
    assert excinfo.value.kind == kind and disc.requests == 1


@pytest.mark.parametrize(
    "failure",
    [
        _http_error(500),
        _http_error(503),
        _http_error(429),
        urllib.error.URLError(ConnectionRefusedError()),
        socket.timeout("timed out"),
    ],
)
def test_transient_failures_are_retried_then_succeed(bs, failure):
    """GIVEN one transient failure THEN a bounded retry succeeds."""
    fake = FakeGitLab([{"id": 5, "online": True, "tags": ["on-prem"]}], failures=[failure])
    mod, disc = _discovery(bs, fake)
    assert mod.verify(disc, "42", ("on-prem",))["eligible_ids"] == [5]
    assert disc.requests == 2


def test_persistent_transient_failures_stop_within_the_deadline(bs):
    """GIVEN GitLab answering 503 forever THEN a timeout diagnostic inside 60 s (NFR-1.2)."""
    clock = Clock()
    fake = FakeGitLab(failures=[_http_error(503)] * 50)
    mod, disc = _discovery(bs, fake, deadline=60, clock=clock)
    with pytest.raises(mod.DiscoveryError) as excinfo:
        mod.verify(disc, "42", ("on-prem",))
    assert excinfo.value.kind in ("timeout", "transient") and clock.now <= 60
    assert disc.requests <= 6


def test_inventory_beyond_supported_pages_fails_closed(bs):
    """GIVEN more pages than the supported inventory THEN fail instead of partial evidence."""
    inventory = [{"id": i, "online": True, "tags": ["t"]} for i in range(1, 12)]
    mod, disc = _discovery(bs, FakeGitLab(inventory, pages=11))
    with pytest.raises(mod.DiscoveryError) as excinfo:
        mod.verify(disc, "42", ("t",))
    assert excinfo.value.kind == "inventory_too_large"


def test_paused_or_offline_entries_never_count(bs):
    """GIVEN a paused entry in the online list THEN it is not eligible."""
    fake = FakeGitLab(
        failures=[
            _Resp(
                200, [{"id": 1, "status": "online", "paused": True}, {"id": 2, "status": "offline"}]
            )
        ]
    )
    mod, disc = _discovery(bs, fake)
    assert mod.verify(disc, "42", ())["eligible_count"] == 0


# --- BSM_UT_005_007: diagnostics never carry secrets or forged structure -----


def test_errors_and_results_carry_no_token_or_body(bs):
    """GIVEN sentinel token and secret-bearing bodies THEN no sentinel in any output (NFR-5.2)."""
    mod, disc = _discovery(bs, FakeGitLab([{"id": 1, "online": True, "tags": ["a"]}]))
    result = mod.verify(disc, "42", ("a", "b"))
    assert SENTINEL not in json.dumps(result) and BODY_SECRET not in json.dumps(result)
    for failure in (_http_error(401), _Resp(200, b"{" + BODY_SECRET.encode())):
        mod, disc = _discovery(bs, FakeGitLab(failures=[failure]))
        with pytest.raises(mod.DiscoveryError) as excinfo:
            mod.verify(disc, "42", ("a",))
        assert SENTINEL not in str(excinfo.value) and BODY_SECRET not in str(excinfo.value)


def test_mismatch_message_names_tags_counts_and_remediation_only(bs):
    """GIVEN a mismatch THEN the operator message lists tags, count and remediation (AC-003)."""
    module = bs.module("verify_gitlab_runners")
    text = module.mismatch_message({"missing_tags": ["gpu"], "online_count": 3}, ["on-prem", "gpu"])
    assert "gpu" in text and "observed: 3" in text and "not synchronized" in text
    text = module.mismatch_message({"missing_tags": [], "online_count": 2}, ["a", "b"])
    assert "none carries all" in text
    assert "No online Runner is available" in module.mismatch_message({}, [])
    for kind in ("tls", "redirect", "unauthorized", "unsupported", "malformed"):
        assert SENTINEL not in module.REMEDIATION[kind]


def test_untrusted_scope_names_are_not_echoed(bs):
    """GIVEN a PAT with extra and forged scope names THEN only identifier-like scopes are warned."""
    module = bs.module("validate_external_gitlab")

    class Client:  # pylint: disable=too-few-public-methods
        """Returns a token with additional scopes."""

        @staticmethod
        def get(_path, **_kwargs):
            return 200, {
                "scopes": ["api", "write_repository", "read_user", "x\nFORGED"],
                "expires_at": "2027-01-01",
            }

    info = {}
    assert module.check_token(Client(), info) == []
    assert info["extra_scopes"] == ["read_user"]
    assert "read_user" in module.msg.extra_pat_scopes_warning_msg(info["extra_scopes"])


def test_oim_mode_requires_gitlab_19(bs):
    """GIVEN gitlab_runner_mode oim THEN GitLab 18 fails and 19 passes; external keeps 17-19."""
    module = bs.module("validate_external_gitlab")

    def client(version):
        class Client:  # pylint: disable=too-few-public-methods
            """Returns one GitLab version."""

            @staticmethod
            def get(_path, **_kwargs):
                return 200, {"version": version}

        return Client()

    assert module.check_version(client("18.11.2-ee"), {}, "oim")
    assert module.check_version(client("19.6.1"), {}, "oim") == []
    assert module.check_version(client("17.11.0"), {}, "external") == []
