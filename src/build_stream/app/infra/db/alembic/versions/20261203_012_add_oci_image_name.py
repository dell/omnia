# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
#  Licensed under the Apache License, Version 2.0 (the "License");
#  you may not use this file except in compliance with the License.
#  You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.

# pylint: disable=C0103,E0401,E1101
# C0103: Module name and constant names follow Alembic migration naming conventions
# E0401: Import errors due to pylint running outside package context
# E1101: Alembic op functions are dynamically added

"""Add images.oci_image_name.

ER-BSM-004 FR-1.4: store the OCI image reference of each image next to the S3
``image_name``.
  - images: oci_image_name (nullable string, 512)

The column is nullable, so existing rows are unchanged. Downgrade drops it.

Revision ID: 012
Revises: 011
Create Date: 2026-12-03
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "012"
down_revision: Union[str, None] = "011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the nullable oci_image_name column to images."""
    with op.batch_alter_table("images") as batch:
        batch.add_column(sa.Column("oci_image_name", sa.String(512), nullable=True))


def downgrade() -> None:
    """Drop the oci_image_name column from images."""
    with op.batch_alter_table("images") as batch:
        batch.drop_column("oci_image_name")
