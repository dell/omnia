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

"""Build Stream — Variables Package."""

from library.vars.common_vars import (
    DOMAIN_NAME,
    PLAYBOOK_ENTRY_POINT,
    PLAYBOOK_WORKDIR,
    CMDS,
)
from library.vars.gitlab_dual_stack_cases import GITLAB_DUAL_STACK_CASES
from library.vars.pipeline_endpoints_cases import PIPELINE_ENDPOINT_CASES
from library.vars.test_case_vars import TEST_CASES

# ER-BSM-006: the gitlab_dual_stack suite keeps its cases in its own module so
# test_case_vars.py stays below the module size limit. Every key must be new.
for _cases in (GITLAB_DUAL_STACK_CASES, PIPELINE_ENDPOINT_CASES):
    _DUPLICATE_KEYS = sorted(set(TEST_CASES) & set(_cases))
    if _DUPLICATE_KEYS:
        raise ValueError(f"Duplicate test case keys: {', '.join(_DUPLICATE_KEYS)}")
    TEST_CASES.update(_cases)

__all__ = [
    "DOMAIN_NAME",
    "PLAYBOOK_ENTRY_POINT",
    "PLAYBOOK_WORKDIR",
    "CMDS",
    "TEST_CASES",
]
