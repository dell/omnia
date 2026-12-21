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
Build Stream — Test Case Registry: hosted GitLab dual-stack (ER-BSM-006).

TC IDs and titles of the ``gitlab_dual_stack`` execute suite (TC-FVT-006,
TC-FVT-007, TC-FVT-008 and TC-FVT-012). They are merged into ``TEST_CASES`` by
``library.vars`` so the central registry module stays below the module size
limit. Keys match test function names without the ``test_`` prefix.
"""

from typing import Dict

GITLAB_DUAL_STACK_CASES: Dict[str, Dict[str, str]] = {
    "gitlab_https_families": {
        "id": "BSM_FVT_EXECUTE_V130",
        "title": "TC-FVT-006: Hosted GitLab answers HTTPS at gitlab_host over each "
                 "declared address family",
    },
    "gitlab_certificate_names_host": {
        "id": "BSM_FVT_EXECUTE_V131",
        "title": "TC-FVT-006: The GitLab certificate names gitlab_host (IP entry only for a "
                 "literal, DNS entry for a hostname) and passes the openssl reissue check",
    },
    "gitlab_nginx_listen": {
        "id": "BSM_FVT_EXECUTE_V132",
        "title": "TC-FVT-006: external_url brackets an IPv6 literal; nginx listens on [::] "
                 "when the GitLab host has IPv6",
    },
    "ipv6_literal_not_reissued": {
        "id": "BSM_FVT_EXECUTE_V133",
        "title": "TC-FVT-006: A certificate that names an IPv6 literal passes the openssl "
                 "-checkip reissue check (stand-in)",
    },
    "oim_identities_only_on_oim": {
        "id": "BSM_FVT_EXECUTE_V134",
        "title": "TC-FVT-007: OIM name and OIM IPv6 are in the GitLab certificate only when "
                 "GitLab runs on the OIM",
    },
    "literal_not_on_host_fails": {
        "id": "BSM_FVT_EXECUTE_V135",
        "title": "TC-FVT-007: Hosted mode refuses an IPv6 gitlab_host, and an IPv4 gitlab_host "
                 "not assigned on the GitLab host fails the precheck naming the host and address",
    },
    "gitlab_urls_bracketed": {
        "id": "BSM_FVT_EXECUTE_V136",
        "title": "TC-FVT-007: The playbooks, upload role and scheduling service bracket an "
                 "IPv6 gitlab_host (https://[fd00::60]:443)",
    },
    "gitlab_ssh_pinned": {
        "id": "BSM_FVT_EXECUTE_V137",
        "title": "TC-FVT-008: The GitLab host key is pinned for gitlab_host and strict SSH "
                 "succeeds over each declared family",
    },
    "host_key_mismatch_stops": {
        "id": "BSM_FVT_EXECUTE_V138",
        "title": "TC-FVT-008: A host key that differs from the pinned key is refused "
                 "(stand-in)",
    },
    "external_url_forms": {
        "id": "BSM_FVT_EXECUTE_V139",
        "title": "TC-FVT-012: gitlab_external_url accepts a bracketed IPv6 literal and "
                 "rejects an unbracketed one",
    },
}
