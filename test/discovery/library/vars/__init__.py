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

"""Discovery — Variables Package."""

from .common_vars import (
    DOMAIN_NAME,
    PLAYBOOK_ENTRY_POINT,
    PLAYBOOK_WORKDIR,
    PLAYBOOK_TAGS,
    CMDS,
    ENV_OMNIA_DATA_PATH,
    ENV_DISCOVERY_DATA_PATH,
    ENV_OMNIA_PROJECT_NAME,
    SRC_INPUT_DIR,
)

from .test_case_vars import ORDER_BLOCK_SIZE, TEST_CASES, TEST_ORDER_BLOCKS
from .ut_test_case_vars import UT_TEST_CASE_IDS

from .domain_vars import (
    DOMAIN_NAME as VALIDATION_DOMAIN,
    FVT_TAGS,
    MARKERS,
    SUITES,
    EXCLUDE_TAGS,
)

__all__ = [
    "DOMAIN_NAME",
    "PLAYBOOK_ENTRY_POINT",
    "PLAYBOOK_WORKDIR",
    "PLAYBOOK_TAGS",
    "CMDS",
    "ENV_OMNIA_DATA_PATH",
    "ENV_DISCOVERY_DATA_PATH",
    "ENV_OMNIA_PROJECT_NAME",
    "SRC_INPUT_DIR",
    "ORDER_BLOCK_SIZE",
    "TEST_CASES",
    "TEST_ORDER_BLOCKS",
    "UT_TEST_CASE_IDS",
    "VALIDATION_DOMAIN",
    "FVT_TAGS",
    "MARKERS",
    "SUITES",
    "EXCLUDE_TAGS",
]
