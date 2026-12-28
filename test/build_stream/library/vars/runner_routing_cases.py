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

"""Test case registry for ER-BSM-005 Runner routing and the Omnia OIM Runner.

Executable IDs keep the Build Stream convention; each title starts with the
ER-BSM-005 test-plan case it implements.
"""

RUNNER_ROUTING_TEST_CASES = {
    "runner_mode_selection": {
        "id": "BSM_FVT_EXECUTE_V130",
        "title": "BSM_FVT_005_013: Runner placement follows gitlab_runner_mode",
    },
    "oim_runner_record": {
        "id": "BSM_FVT_EXECUTE_V131",
        "title": "BSM_FVT_005_001: One locked, protected OIM project Runner with the exact tags",
    },
    "oim_runner_runtime": {
        "id": "BSM_FVT_EXECUTE_V132",
        "title": "BSM_FVT_005_001: Rootless, confined OIM Runner runtime",
    },
    "eligible_runner": {
        "id": "BSM_FVT_EXECUTE_V133",
        "title": "BSM_FVT_005_003/005: An online project Runner carries every configured tag",
    },
    "ci_routing": {
        "id": "BSM_FVT_EXECUTE_V134",
        "title": "BSM_FVT_005_004/005: Every routed CI document carries the tags in default",
    },
    "routed_jobs": {
        "id": "BSM_FVT_EXECUTE_V135",
        "title": "BSM_FVT_005_002: Recent pipeline jobs ran on Runners carrying every tag",
    },
    "runner_prerequisites": {
        "id": "BSM_FVT_EXECUTE_V136",
        "title": "BSM_FVT_005_012: PAT scope, GitLab version and protected-branch prerequisites",
    },
    "hosted_isolation": {
        "id": "BSM_FVT_EXECUTE_V137",
        "title": "BSM_FVT_005_006: Hosted GitLab owns no OIM Runner and needs no tags",
    },
    "runner_rerun_identity": {
        "id": "BSM_FVT_EXECUTE_V138",
        "title": "BSM_FVT_005_007: An identical rerun keeps one Runner and runtime",
    },
    "runner_tag_mismatch": {
        "id": "BSM_FVT_EXECUTE_V139",
        "title": "BSM_FVT_005_003: A missing tag stops setup before CI synchronization",
    },
    "runner_untrusted_ca": {
        "id": "BSM_FVT_EXECUTE_V140",
        "title": "BSM_FVT_005_008: An untrusted GitLab CA fails closed before mutation",
    },
    "runner_compensation": {
        "id": "BSM_FVT_EXECUTE_V141",
        "title": (
            "BSM_FVT_005_009: A readiness failure after registration removes only "
            "current-run resources"
        ),
    },
    "runner_policy_change": {
        "id": "BSM_FVT_EXECUTE_V142",
        "title": "BSM_FVT_005_010: A tag policy change updates the Runner and CI together",
    },
    "runner_mode_switch": {
        "id": "BSM_FVT_EXECUTE_V143",
        "title": (
            "BSM_FVT_005_010: Switching to external with an owned OIM Runner fails "
            "before mutation"
        ),
    },
    "oim_runner_cleanup": {
        "id": "BSM_FVT_CLEANUP_V035",
        "title": "BSM_FVT_005_011: Cleanup removes only the Omnia-owned OIM Runner",
    },
    "runner_preflight_budget": {
        "id": "BSM_NFT_015",
        "title": "BSM_NFT_005_001: Runner preflight concludes within 60 seconds",
    },
    "runner_tag_boundary": {
        "id": "BSM_NFT_016",
        "title": "BSM_NFT_005_002: Eleven tags are rejected before any mutation",
    },
    "runner_secret_evidence": {
        "id": "BSM_NFT_017",
        "title": "BSM_NFT_005_003: No token in process arguments, journal, units or output",
    },
    "runner_tls_redirect": {
        "id": "BSM_NFT_018",
        "title": "BSM_NFT_005_004: A non-HTTPS GitLab URL is rejected before mutation",
    },
    "runner_idempotency": {
        "id": "BSM_NFT_019",
        "title": "BSM_NFT_005_005: Three identical reruns converge on one Runner",
    },
    "runner_gitlab_version": {
        "id": "BSM_NFT_020",
        "title": "BSM_NFT_005_006: The OIM Runner runs against GitLab 19.x",
    },
    "runner_data_root": {
        "id": "BSM_NFT_021",
        "title": "BSM_NFT_005_007: Runner secrets stay local and images are digest pinned",
    },
    "runner_isolation": {
        "id": "BSM_NFT_022",
        "title": "BSM_NFT_005_008: A confined job reaches BSM but no other OIM service port",
    },
}
