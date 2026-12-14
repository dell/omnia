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

# pylint: disable=missing-function-docstring,redefined-outer-name,protected-access

"""PostgreSQL-backed tests for images.oci_image_name (TC-FVT-005, TC-FVT-006, FR-1.4).

They need a live PostgreSQL at TEST_DATABASE_URL and skip without one. The ORM
round trip and the listing used by GET /api/v1/images run against the real schema.
"""

import os
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from core.image_group.entities import Image, ImageGroup
from core.image_group.value_objects import ImageGroupId, ImageGroupStatus
from core.jobs.value_objects import JobId
from infra.db.models import Base
from infra.db.repositories import SqlImageGroupRepository, SqlImageRepository
from orchestrator.images.use_cases.list_images_use_case import ListImagesUseCase

pytestmark = pytest.mark.unit

GROUP = "oci-name-v1"
NAME = "harbor.example.com/omnia/oim/slurm:1"


@pytest.fixture
def session():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set")
    engine = create_engine(url)
    try:
        with engine.connect():
            pass
    except Exception as exc:  # pylint: disable=broad-except
        pytest.skip(f"Live PostgreSQL not available: {exc}")
    Base.metadata.create_all(engine)
    with engine.connect() as connection:
        transaction = connection.begin()
        db = Session(bind=connection)
        yield db
        db.close()
        transaction.rollback()
    Base.metadata.drop_all(engine)


def _register(db, images):
    job_id = str(uuid.uuid4())
    db.execute(text(
        "INSERT INTO jobs (job_id, client_id, request_client_id, job_state, created_at, updated_at,"
        " version, tombstoned) VALUES (:j, 'c', 'c', 'CREATED', now(), now(), 1, false)"), {"j": job_id})
    now = datetime.now(timezone.utc)
    group = ImageGroup(id=ImageGroupId(GROUP), job_id=JobId(job_id), status=ImageGroupStatus.BUILT,
                       images=[], created_at=now, updated_at=now)
    SqlImageGroupRepository(db).save(group)
    db.flush()
    SqlImageRepository(db).save_batch([
        Image(id=str(uuid.uuid4()), image_group_id=GROUP, role=role, image_name=f"s3://b/{role}/",
              oci_image_name=oci, created_at=now) for role, oci in images])
    db.flush()


def test_oci_image_name_is_stored_and_read_back(session):
    _register(session, [("slurm", NAME), ("login", None)])
    stored = {i.role: i.oci_image_name for i in SqlImageRepository(session).find_by_image_group_id(GROUP)}
    assert stored == {"slurm": NAME, "login": None}


def test_listing_returns_both_names_and_null_without_an_oci_image(session):
    _register(session, [("slurm", NAME), ("login", None)])
    result = ListImagesUseCase(image_group_repo=SqlImageGroupRepository(session)).execute(
        status=ImageGroupStatus.BUILT, limit=10, offset=0, client_id=None)
    images = {i.role: i for i in result.image_groups[0].images}
    assert images["slurm"].oci_image_name == NAME and images["slurm"].image_name == "s3://b/slurm/"
    assert images["login"].oci_image_name is None


def test_database_rejects_a_value_longer_than_512_characters(session):
    _register(session, [("slurm", None)])
    with pytest.raises(Exception, match="too long|value too long"):
        session.execute(text("UPDATE images SET oci_image_name = :v"), {"v": "x" * 513})
