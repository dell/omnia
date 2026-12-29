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
Discovery — Output Verification Tests.

DISCOVERY_FVT_EXECUTE_V001: Verify output directory exists
DISCOVERY_FVT_EXECUTE_V002: Verify PXE mapping CSV created
DISCOVERY_FVT_EXECUTE_V003: Verify PXE mapping CSV has required columns
DISCOVERY_FVT_EXECUTE_V004: Verify PXE mapping CSV has data rows
DISCOVERY_FVT_EXECUTE_V005: Verify PXE mapping symlink points to latest
DISCOVERY_FVT_EXECUTE_V006: Verify discovery report CSV created
DISCOVERY_FVT_EXECUTE_V022: Verify XNAME column present in PXE mapping header
DISCOVERY_FVT_EXECUTE_V023: Verify populated XNAME values are unique
DISCOVERY_FVT_EXECUTE_V024: Verify discovery_status.yml records discovery_mechanism
"""

import pytest

from library.functions import (
    TestLogger,
    check_output_dir_exists,
    check_pxe_mapping_created,
    check_pxe_mapping_columns,
    check_pxe_mapping_has_rows,
    check_pxe_mapping_symlink,
    check_discovery_report_created,
    check_xname_column_present,
    check_xname_values_unique,
    check_discovery_status_mechanism,
)
from library.messages import (
    TEST_NAMES,
    TEST_LOG_MSGS as LOG,
    TEST_ASSERT_MSGS as ASSERT,
)
from library.vars.test_case_vars import TEST_CASES as TC


@pytest.mark.sanity
@pytest.mark.order(40101)
def test_output_dir_exists(host):
    """DISCOVERY_FVT_EXECUTE_V001: Verify output directory exists."""
    tc = TC["output_dir_exists"]
    tl = TestLogger(TEST_NAMES["output_dir_exists"], tc["id"])
    result = check_output_dir_exists(host)

    if result["success"]:
        tl.passed(LOG["output_dir_ok"], result["details"])
    else:
        tl.failed(LOG["output_dir_missing"], result["details"])

    assert result["success"], result["error"]


@pytest.mark.sanity
@pytest.mark.order(40102)
def test_pxe_mapping_created(host):
    """DISCOVERY_FVT_EXECUTE_V002: Verify PXE mapping CSV created."""
    tc = TC["pxe_mapping_created"]
    tl = TestLogger(TEST_NAMES["pxe_mapping_created"], tc["id"])
    result = check_pxe_mapping_created(host)

    if result["success"]:
        tl.passed(LOG["pxe_mapping_ok"], result["details"])
    else:
        tl.failed(LOG["pxe_mapping_missing"], result["details"])

    assert result["success"], ASSERT["pxe_mapping_missing"]


@pytest.mark.functional
@pytest.mark.order(40103)
def test_pxe_mapping_columns(host):
    """DISCOVERY_FVT_EXECUTE_V003: Verify PXE mapping CSV has required columns."""
    tc = TC["pxe_mapping_columns"]
    tl = TestLogger(TEST_NAMES["pxe_mapping_columns"], tc["id"])
    result = check_pxe_mapping_columns(host)

    if result["success"]:
        tl.passed(LOG["pxe_mapping_columns_ok"].format(
            columns="FUNCTIONAL_GROUP_NAME, SERVICE_TAG, HOSTNAME, "
                    "ADMIN_MAC, ADMIN_IPV4, BMC_IPV4"
        ), result["details"])
    else:
        tl.failed(LOG["pxe_mapping_columns_missing"].format(
            missing=result["error"]
        ), result["details"])

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(40104)
def test_pxe_mapping_has_rows(host):
    """DISCOVERY_FVT_EXECUTE_V004: Verify PXE mapping CSV has data rows."""
    tc = TC["pxe_mapping_has_rows"]
    tl = TestLogger(TEST_NAMES["pxe_mapping_has_rows"], tc["id"])
    result = check_pxe_mapping_has_rows(host)

    if result["success"]:
        tl.passed(LOG["pxe_mapping_rows_ok"].format(
            count=result["details"]
        ))
    else:
        tl.failed(LOG["pxe_mapping_rows_empty"], result["details"])

    assert result["success"], result["error"]


@pytest.mark.sanity
@pytest.mark.order(40105)
def test_pxe_mapping_symlink(host):
    """DISCOVERY_FVT_EXECUTE_V005: Verify PXE mapping symlink points to latest."""
    tc = TC["pxe_mapping_symlink"]
    tl = TestLogger(TEST_NAMES["pxe_mapping_symlink"], tc["id"])
    result = check_pxe_mapping_symlink(host)

    if result["success"]:
        tl.passed(LOG["pxe_symlink_ok"], result["details"])
    else:
        tl.failed(LOG["pxe_symlink_missing"], result["details"])

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(40106)
def test_discovery_report_created(host):
    """DISCOVERY_FVT_EXECUTE_V006: Verify discovery report CSV created."""
    tc = TC["discovery_report_created"]
    tl = TestLogger(TEST_NAMES["discovery_report_created"], tc["id"])
    result = check_discovery_report_created(host)

    if result["success"]:
        tl.passed(LOG["discovery_report_ok"], result["details"])
    else:
        tl.failed(LOG["discovery_report_missing"], result["details"])

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(40107)
def test_xname_column_present(host):
    """DISCOVERY_FVT_EXECUTE_V022: Verify XNAME column present in PXE mapping header."""
    tc = TC["xname_column_present"]
    tl = TestLogger(TEST_NAMES["xname_column_present"], tc["id"])
    result = check_xname_column_present(host)

    if result["success"]:
        tl.passed(LOG["xname_column_ok"], result["details"])
    else:
        tl.failed(LOG["xname_column_missing"], result["details"])

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(40109)
def test_xname_values_unique(host):
    """DISCOVERY_FVT_EXECUTE_V023: Verify populated XNAME values are unique."""
    tc = TC["xname_values_unique"]
    tl = TestLogger(TEST_NAMES["xname_values_unique"], tc["id"])
    result = check_xname_values_unique(host)

    if result["success"]:
        tl.passed(LOG["xname_unique_ok"].format(
            count=result.get("total_populated", 0)
        ), result["details"])
    else:
        tl.failed(LOG["xname_duplicate_found"].format(
            count=result.get("duplicate_count", 0)
        ), result["details"])

    assert result["success"], result["error"]


@pytest.mark.functional
@pytest.mark.order(40111)
def test_discovery_status_mechanism(host):
    """DISCOVERY_FVT_EXECUTE_V024: Verify discovery_status.yml records discovery_mechanism."""
    tc = TC["discovery_status_mechanism"]
    tl = TestLogger(TEST_NAMES["discovery_status_mechanism"], tc["id"])
    result = check_discovery_status_mechanism(host)

    if result["success"]:
        tl.passed(LOG["status_mechanism_ok"].format(
            mechanism=result.get("mechanism", "")
        ), result["details"])
    else:
        tl.failed(LOG["status_mechanism_missing"], result["details"])

    assert result["success"], result["error"]
