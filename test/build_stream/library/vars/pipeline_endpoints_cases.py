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
Build Stream — Test Case Registry: hostname pipeline endpoints (ER-BSM-006).

TC IDs and titles of the ``pipeline_endpoints`` execute suite (TC-FVT-009,
TC-FVT-010, TC-FVT-011, TC-FVT-013, TC-FVT-019 and TC-FVT-022). Merged into
``TEST_CASES`` by ``library.vars``. Keys match test function names without the
``test_`` prefix.
"""

from typing import Dict

PIPELINE_ENDPOINT_CASES: Dict[str, Dict[str, str]] = {
    "api_hostname_endpoints": {
        "id": "BSM_FVT_EXECUTE_V140",
        "title": "TC-FVT-009: The status build_stream_host is the API hostname, the API answers it "
                 "over each declared family and MinIO is reached by the OIM name",
    },
    "status_file_hostnames": {
        "id": "BSM_FVT_EXECUTE_V141",
        "title": "TC-FVT-010: bsm_api_url is empty or the hostname URL and never an address input",
    },
    "watcher_identity": {
        "id": "BSM_FVT_EXECUTE_V142",
        "title": "TC-FVT-011: The playbook watcher and the API container carry the OIM name and IPv6",
    },
    "ipv4_only_listeners": {
        "id": "BSM_FVT_EXECUTE_V143",
        "title": "TC-FVT-013: On an IPv4-only OIM the API publishes no IPv6 port",
    },
    "mapping_reader_headers": {
        "id": "BSM_FVT_EXECUTE_V144",
        "title": "TC-FVT-019: The staged mapping file reads with canonical and old headers alike; "
                 "a mixed header fails",
    },
    "removed_host_field": {
        "id": "BSM_FVT_EXECUTE_V145",
        "title": "TC-FVT-022: build_stream_host is set, build_stream_host_ip is absent and the removed "
                 "name fails validation naming both fields",
    },
}
