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

"""
Execute — Hosted GitLab dual-stack and external GitLab URL (ER-BSM-006).

TC-FVT-006, TC-FVT-007 (FR-3.1), TC-FVT-008 (FR-3.2) and TC-FVT-012 (FR-5.1).

Runs after build_stream.yml --tags execute in both deployment modes. The mode
comes from omnia.env: IPv6 probes run only when SYSTEM_ADMIN_NIC_IPV6 is
declared, so an IPv4-only run passes without IPv6 checks. GitLab is reached by
the gitlab_host value with an IPv6 literal bracketed. Live services are only
read; the IPv6-literal certificate and the host-key mismatch use throw-away
stand-ins that are removed afterwards. A missing prerequisite is a skip with
its reason, never a product failure.

Markers: dual_stack and sanity on every test; hosted_only on the hosted GitLab cases.
"""

import pytest

from library.functions import TestLogger, report_check
from library.functions.gitlab_dual_stack_func import (
    check_external_url_forms,
    check_gitlab_certificate_names_host,
    check_gitlab_https_families,
    check_gitlab_nginx_listen,
    check_gitlab_ssh_pinned,
    check_gitlab_urls_bracketed,
    check_host_key_mismatch_stops,
    check_ipv6_literal_not_reissued,
    check_literal_not_on_host_fails,
    check_oim_identities_only_on_oim,
)
from library.functions.probe_func import failure_summary
from library.vars import TEST_CASES as TC

pytestmark = pytest.mark.dual_stack


def _verify(case_key, result):
    """Report one check, skip on a missing prerequisite, and assert it passed."""
    tc = TC[case_key]
    tl = TestLogger(tc["title"], tc["id"])
    report_check(tl, result)
    if result.get("skip_reason"):
        pytest.skip(f"{tc['title']} not verified: {result['skip_reason']}")
    assert result["success"], f"{tc['title']} failed: {failure_summary(result)}"


# --------------------------------------------------------------------------- TC-FVT-006
@pytest.mark.hosted_only
@pytest.mark.dual_stack
@pytest.mark.sanity
@pytest.mark.order(41401)
def test_gitlab_https_families(host):
    """GitLab answers at the gitlab_host URL over IPv4, and over IPv6 when declared."""
    _verify("gitlab_https_families", check_gitlab_https_families(host))


@pytest.mark.hosted_only
@pytest.mark.dual_stack
@pytest.mark.sanity
@pytest.mark.order(41402)
def test_gitlab_certificate_names_host(host):
    """The certificate names gitlab_host with the right entry type and passes openssl checks."""
    _verify("gitlab_certificate_names_host", check_gitlab_certificate_names_host(host))


@pytest.mark.hosted_only
@pytest.mark.dual_stack
@pytest.mark.sanity
@pytest.mark.order(41403)
def test_gitlab_nginx_listen(host):
    """external_url is bracketed for an IPv6 literal; nginx listens on [::] when the host has IPv6."""
    _verify("gitlab_nginx_listen", check_gitlab_nginx_listen(host))


@pytest.mark.dual_stack
@pytest.mark.sanity
@pytest.mark.order(41404)
def test_ipv6_literal_not_reissued(host):
    """A stand-in certificate naming an IPv6 literal passes the openssl -checkip reissue check."""
    _verify("ipv6_literal_not_reissued", check_ipv6_literal_not_reissued(host))


# --------------------------------------------------------------------------- TC-FVT-007
@pytest.mark.hosted_only
@pytest.mark.dual_stack
@pytest.mark.sanity
@pytest.mark.order(41405)
def test_oim_identities_only_on_oim(host):
    """The OIM name and IPv6 are certificate identities only when GitLab runs on the OIM."""
    _verify("oim_identities_only_on_oim", check_oim_identities_only_on_oim(host))


@pytest.mark.hosted_only
@pytest.mark.dual_stack
@pytest.mark.sanity
@pytest.mark.order(41406)
def test_literal_not_on_host_fails(host):
    """An unassigned IPv6 gitlab_host fails the precheck naming the host and the address."""
    _verify("literal_not_on_host_fails", check_literal_not_on_host_fails(host))


@pytest.mark.hosted_only
@pytest.mark.dual_stack
@pytest.mark.sanity
@pytest.mark.order(41407)
def test_gitlab_urls_bracketed(host):
    """The status file, the runner and every GitLab URL template bracket an IPv6 literal."""
    _verify("gitlab_urls_bracketed", check_gitlab_urls_bracketed(host))


# --------------------------------------------------------------------------- TC-FVT-008
@pytest.mark.hosted_only
@pytest.mark.dual_stack
@pytest.mark.sanity
@pytest.mark.order(41408)
def test_gitlab_ssh_pinned(host):
    """The host key is pinned for gitlab_host and strict SSH succeeds per declared family."""
    _verify("gitlab_ssh_pinned", check_gitlab_ssh_pinned(host))


@pytest.mark.hosted_only
@pytest.mark.dual_stack
@pytest.mark.sanity
@pytest.mark.order(41409)
def test_host_key_mismatch_stops(host):
    """A stand-in known_hosts with a different key makes strict SSH refuse the GitLab host."""
    _verify("host_key_mismatch_stops", check_host_key_mismatch_stops(host))


# --------------------------------------------------------------------------- TC-FVT-012
@pytest.mark.dual_stack
@pytest.mark.sanity
@pytest.mark.order(41410)
def test_external_url_forms(host):
    """gitlab_external_url accepts https://[fd00::70] and rejects https://fd00::70."""
    _verify("external_url_forms", check_external_url_forms(host))
