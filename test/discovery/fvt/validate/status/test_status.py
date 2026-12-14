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
Discovery Validate — Input Verification Tests.

DISCOVERY_FVT_VALIDATE_V001: Verify discovery_config.yml exists on target
DISCOVERY_FVT_VALIDATE_V002: Verify network_spec.yml exists on target
DISCOVERY_FVT_VALIDATE_V003: Verify credentials file present on target
"""

import pytest

from library.functions import (
    TestLogger,
    check_input_config_exists,
    check_network_spec_exists,
    check_credentials_present,
)
from library.messages import (
    TEST_NAMES,
    TEST_LOG_MSGS as LOG,
    TEST_ASSERT_MSGS as ASSERT,
)
from library.vars.test_case_vars import TEST_CASES as TC


@pytest.mark.sanity
@pytest.mark.order(20101)
def test_input_config_exists(host):
    """DISCOVERY_FVT_VALIDATE_V001: Verify discovery_config.yml exists on target."""
    tc = TC["input_config_exists"]
    tl = TestLogger(TEST_NAMES["input_config_exists"], tc["id"])
    result = check_input_config_exists(host)

    if result["success"]:
        tl.passed(LOG["input_config_ok"], result["details"])
    else:
        tl.failed(LOG["input_config_missing"], result["details"])

    assert result["success"], ASSERT["input_config_missing"]


@pytest.mark.sanity
@pytest.mark.order(20102)
def test_network_spec_exists(host):
    """DISCOVERY_FVT_VALIDATE_V002: Verify network_spec.yml exists on target."""
    tc = TC["network_spec_exists"]
    tl = TestLogger(TEST_NAMES["network_spec_exists"], tc["id"])
    result = check_network_spec_exists(host)

    if result["success"]:
        tl.passed(LOG["network_spec_ok"], result["details"])
    else:
        tl.failed(LOG["network_spec_missing"], result["details"])

    assert result["success"], ASSERT["network_spec_missing"]


@pytest.mark.sanity
@pytest.mark.order(20103)
def test_credentials_present(host):
    """DISCOVERY_FVT_VALIDATE_V003: Verify credentials file present on target."""
    tc = TC["credentials_present"]
    tl = TestLogger(TEST_NAMES["credentials_present"], tc["id"])
    result = check_credentials_present(host)

    if result["success"]:
        tl.passed(LOG["credentials_present_ok"], result["details"])
    else:
        tl.failed(LOG["credentials_missing"], result["details"])

    assert result["success"], result["details"]
