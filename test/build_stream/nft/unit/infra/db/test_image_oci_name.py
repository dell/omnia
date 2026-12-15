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

# pylint: disable=missing-function-docstring,redefined-outer-name

"""Unit tests for images.oci_image_name: mapper, migration, use case and API schema (FR-1.4)."""

import importlib.util
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from api.images.schemas import ImageResponse
from core.image_group.entities import Image, ImageGroup
from core.image_group.value_objects import ImageGroupId, ImageGroupStatus
from core.jobs.value_objects import JobId
from infra.db.mappers import ImageMapper
from orchestrator.images.use_cases.list_images_use_case import ListImagesUseCase

pytestmark = pytest.mark.unit

VERSIONS = Path(__file__).resolve().parents[6] / "src/build_stream/app/infra/db/alembic/versions"


def _image(oci=None):
    return Image(
        id=str(uuid.uuid4()), image_group_id="g-v1", role="slurm", image_name="s3://b/slurm/",
        oci_image_name=oci, created_at=datetime.now(timezone.utc),
    )


def test_mapper_round_trips_the_oci_image_name():
    name = "harbor.example.com/omnia/oim/slurm:1"
    model = ImageMapper.to_orm(_image(name))
    assert model.oci_image_name == name
    assert ImageMapper.to_domain(model).oci_image_name == name


def test_null_oci_image_name_stays_null():
    model = ImageMapper.to_orm(_image())
    assert model.oci_image_name is None and ImageMapper.to_domain(model).oci_image_name is None


def test_name_of_512_characters_is_stored():
    assert ImageMapper.to_orm(_image("x" * 512)).oci_image_name == "x" * 512


@pytest.mark.parametrize("bad", ["x" * 513, 123, ["a"]])
def test_over_length_or_non_string_name_is_rejected(bad):
    with pytest.raises(ValueError, match="oci_image_name"):
        ImageMapper.to_orm(_image(bad))


def _migration():
    spec = importlib.util.spec_from_file_location(
        "m012", VERSIONS / "20261203_012_add_oci_image_name.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _columns(conn):
    return {col["name"]: col for col in sa.inspect(conn).get_columns("images")}


def test_migration_is_reversible_and_keeps_existing_rows():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(sa.text("CREATE TABLE images (id VARCHAR(36) PRIMARY KEY, image_name VARCHAR(512))"))
        conn.execute(sa.text("INSERT INTO images VALUES ('a', 's3://x')"))
        migration = _migration()
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
        assert _columns(conn)["oci_image_name"]["nullable"] is True
        assert conn.execute(sa.text("SELECT image_name, oci_image_name FROM images")).one() == ("s3://x", None)
        with Operations.context(MigrationContext.configure(conn)):
            migration.downgrade()
        assert "oci_image_name" not in _columns(conn)
        assert conn.execute(sa.text("SELECT image_name FROM images")).scalar() == "s3://x"


def test_migration_follows_revision_011():
    migration = _migration()
    assert (migration.revision, migration.down_revision) == ("012", "011")


class _Repo:
    def __init__(self, group):
        self.group = group

    def list_by_status(self, status, limit, offset, client_id=None):
        return [self.group], 1


def _group(images):
    now = datetime.now(timezone.utc)
    return ImageGroup(id=ImageGroupId("g-v1"), job_id=JobId(str(uuid.uuid4())),
                      status=ImageGroupStatus.BUILT, images=images, created_at=now, updated_at=now)


def test_listing_returns_image_name_and_oci_image_name():
    group = _group([_image("harbor.example.com/omnia/oim/slurm:1")])
    result = ListImagesUseCase(image_group_repo=_Repo(group)).execute(
        status="BUILT", limit=10, offset=0, client_id=None)
    image = result.image_groups[0].images[0]
    assert image.image_name == "s3://b/slurm/"
    assert image.oci_image_name == "harbor.example.com/omnia/oim/slurm:1"


def test_listing_returns_null_when_there_is_no_oci_image():
    result = ListImagesUseCase(image_group_repo=_Repo(_group([_image()]))).execute(
        status="BUILT", limit=10, offset=0, client_id=None)
    assert result.image_groups[0].images[0].oci_image_name is None


def test_response_schema_serialises_a_null_name():
    assert ImageResponse(role="r", image_name="n").model_dump() == {
        "role": "r", "image_name": "n", "oci_image_name": None}
