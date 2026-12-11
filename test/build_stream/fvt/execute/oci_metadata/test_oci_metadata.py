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
# Applicable rules used: CG-DOCKER-001.4, CG-DOCKER-001.2
# ****

"""
Execute — OCI image name (ER-BSM-004; TC-FVT-005 and TC-FVT-006).

target    the image groups and rows in the live build_stream_db, the BuildStream
          API, and each composite-id build_status.yml on the OIM
          (TC-FVT-005 read-only checks).
reader    the production reader inside the BuildStream container, given
          synthetic files in a temporary directory (TC-FVT-005).
migration a disposable database created and dropped by the test; the production
          database is never migrated (TC-FVT-006).
Markers: oci_metadata; sanity on the read-only checks.
"""

import pytest

from library.functions import run_step
from library.functions.oci_metadata_func import (
    verify_migration_round_trip,
    verify_oci_api_names,
    verify_oci_registered_names,
    verify_reader_contract,
)
from library.vars import TEST_CASES as TC


@pytest.mark.oci_metadata
@pytest.mark.sanity
@pytest.mark.order(41301)
def test_oci_registered_names(host):
    """TC-FVT-005: stored oci_image_name matches each group's build_status.yml."""
    run_step(TC["oci_registered_names"], "OCI names in the images table",
             verify_oci_registered_names, host)


@pytest.mark.oci_metadata
@pytest.mark.sanity
@pytest.mark.order(41302)
def test_oci_api_names(host):
    """TC-FVT-005: GET /api/v1/images returns the same names as the table."""
    run_step(TC["oci_api_names"], "OCI names from GET /api/v1/images", verify_oci_api_names, host)


@pytest.mark.oci_metadata
@pytest.mark.sanity
@pytest.mark.order(41303)
def test_oci_reader_contract(host):
    """TC-FVT-005: the production reader's selection and rejection rules."""
    run_step(TC["oci_reader_contract"], "build_status reader contract",
             verify_reader_contract, host)


@pytest.mark.oci_metadata
@pytest.mark.order(41304)
def test_oci_migration_round_trip(host):
    """TC-FVT-006: migration 012 upgrade and downgrade on a disposable database."""
    run_step(TC["oci_migration_round_trip"], "Alembic round trip on a scratch database",
             verify_migration_round_trip, host)
