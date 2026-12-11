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

"""Mappers for domain ↔ ORM model conversion.

Explicit mapping between domain entities and ORM models.
No domain logic lives here — only data transformation.
"""

from typing import Dict, Any

from core.jobs.entities.audit import AuditEvent
from core.jobs.entities.idempotency import IdempotencyRecord
from core.jobs.entities.job import Job
from core.jobs.entities.stage import Stage
from core.jobs.value_objects import (
    ClientId,
    CorrelationId,
    IdempotencyKey,
    JobId,
    JobState,
    RequestFingerprint,
    StageName,
    StageState,
)
from core.image_group.entities import ImageGroup, Image
from core.image_group.value_objects import ImageGroupId, ImageGroupStatus
from .models import (
    AuditEventModel,
    IdempotencyKeyModel,
    ImageGroupModel,
    ImageModel,
    JobModel,
    StageModel,
)


class JobMapper:
    """Mapper for Job entity ↔ JobModel ORM."""

    @staticmethod
    def to_orm(job: Job) -> JobModel:
        """Convert Job domain entity to ORM model.

        Args:
            job: Job domain entity.

        Returns:
            JobModel ORM instance.
        """
        return JobModel(
            job_id=str(job.job_id),
            client_id=str(job.client_id),
            request_client_id=job.request_client_id,
            client_name=job.client_name,
            job_state=job.job_state.value,
            composite_image_group_id=job.composite_image_group_id,
            catalog_identifier=job.catalog_identifier,
            catalog_version=job.catalog_version,
            catalog_schema_version=job.catalog_schema_version,
            created_at=job.created_at,
            updated_at=job.updated_at,
            version=job.version,
            tombstoned=job.tombstoned,
        )

    @staticmethod
    def to_domain(model: JobModel) -> Job:
        """Convert JobModel ORM to Job domain entity.

        Args:
            model: JobModel ORM instance.

        Returns:
            Job domain entity.
        """
        return Job(
            job_id=JobId(model.job_id),
            client_id=ClientId(model.client_id),
            request_client_id=model.request_client_id,
            client_name=model.client_name,
            job_state=JobState(model.job_state),
            composite_image_group_id=model.composite_image_group_id,
            catalog_identifier=model.catalog_identifier,
            catalog_version=model.catalog_version,
            catalog_schema_version=model.catalog_schema_version,
            created_at=model.created_at,
            updated_at=model.updated_at,
            version=model.version,
            tombstoned=model.tombstoned,
        )


class StageMapper:
    """Mapper for Stage entity ↔ StageModel ORM."""

    @staticmethod
    def to_orm(stage: Stage) -> StageModel:
        """Convert Stage domain entity to ORM model.

        Args:
            stage: Stage domain entity.

        Returns:
            StageModel ORM instance.
        """
        return StageModel(
            job_id=str(stage.job_id),
            stage_name=stage.stage_name.value,
            stage_state=stage.stage_state.value,
            attempt=stage.attempt,
            started_at=stage.started_at,
            ended_at=stage.ended_at,
            last_attempt_at=stage.last_attempt_at,
            error_code=stage.error_code,
            error_summary=stage.error_summary,
            log_file_path=stage.log_file_path,
            result_detail=stage.result_detail,
            version=stage.version,
        )

    @staticmethod
    def to_domain(model: StageModel) -> Stage:
        """Convert StageModel ORM to Stage domain entity.

        Args:
            model: StageModel ORM instance.

        Returns:
            Stage domain entity.
        """
        return Stage(
            job_id=JobId(model.job_id),
            stage_name=StageName(model.stage_name),
            stage_state=StageState(model.stage_state),
            attempt=model.attempt,
            started_at=model.started_at,
            ended_at=model.ended_at,
            last_attempt_at=model.last_attempt_at,
            error_code=model.error_code,
            error_summary=model.error_summary,
            log_file_path=model.log_file_path,
            result_detail=model.result_detail,
            version=model.version,
        )


class IdempotencyRecordMapper:
    """Mapper for IdempotencyRecord entity ↔ IdempotencyKeyModel ORM."""

    @staticmethod
    def to_orm(record: IdempotencyRecord) -> IdempotencyKeyModel:
        """Convert IdempotencyRecord domain entity to ORM model.

        Args:
            record: IdempotencyRecord domain entity.

        Returns:
            IdempotencyKeyModel ORM instance.
        """
        return IdempotencyKeyModel(
            idempotency_key=str(record.idempotency_key),
            job_id=str(record.job_id),
            request_fingerprint=str(record.request_fingerprint),
            client_id=str(record.client_id),
            created_at=record.created_at,
            expires_at=record.expires_at,
        )

    @staticmethod
    def to_domain(model: IdempotencyKeyModel) -> IdempotencyRecord:
        """Convert IdempotencyKeyModel ORM to IdempotencyRecord domain entity.

        Args:
            model: IdempotencyKeyModel ORM instance.

        Returns:
            IdempotencyRecord domain entity.
        """
        return IdempotencyRecord(
            idempotency_key=IdempotencyKey(model.idempotency_key),
            job_id=JobId(model.job_id),
            request_fingerprint=RequestFingerprint(model.request_fingerprint),
            client_id=ClientId(model.client_id),
            created_at=model.created_at,
            expires_at=model.expires_at,
        )


class AuditEventMapper:
    """Mapper for AuditEvent entity ↔ AuditEventModel ORM."""

    @staticmethod
    def to_orm(event: AuditEvent) -> AuditEventModel:
        """Convert AuditEvent domain entity to ORM model.

        Args:
            event: AuditEvent domain entity.

        Returns:
            AuditEventModel ORM instance.
        """
        return AuditEventModel(
            event_id=event.event_id,
            job_id=str(event.job_id),
            event_type=event.event_type,
            correlation_id=str(event.correlation_id),
            client_id=str(event.client_id),
            timestamp=event.timestamp,
            details=event.details if event.details else None,
        )

    @staticmethod
    def to_domain(model: AuditEventModel) -> AuditEvent:
        """Convert AuditEventModel ORM to AuditEvent domain entity.

        Args:
            model: AuditEventModel ORM instance.

        Returns:
            AuditEvent domain entity.
        """
        return AuditEvent(
            event_id=model.event_id,
            job_id=JobId(model.job_id),
            event_type=model.event_type,
            correlation_id=CorrelationId(model.correlation_id),
            client_id=ClientId(model.client_id),
            timestamp=model.timestamp,
            details=model.details if model.details else {},
        )


class ImageGroupMapper:
    """Mapper for ImageGroup entity ↔ ImageGroupModel ORM."""

    @staticmethod
    def to_orm(entity: ImageGroup) -> ImageGroupModel:
        """Convert ImageGroup domain entity to ORM model.

        Args:
            entity: ImageGroup domain entity.

        Returns:
            ImageGroupModel ORM instance.
        """
        return ImageGroupModel(
            id=str(entity.id),
            job_id=str(entity.job_id),
            catalog_identifier=entity.catalog_identifier,
            catalog_version=entity.catalog_version,
            catalog_schema_version=entity.catalog_schema_version,
            status=entity.status.value,
            deploy_count=entity.deploy_count,
            is_protected=entity.is_protected,
            created_at=entity.created_at,
            updated_at=entity.updated_at,
            last_deployed_at=entity.last_deployed_at,
        )

    @staticmethod
    def to_domain(model: ImageGroupModel) -> ImageGroup:
        """Convert ImageGroupModel ORM to ImageGroup domain entity.

        Args:
            model: ImageGroupModel ORM instance.

        Returns:
            ImageGroup domain entity.
        """
        images = [ImageMapper.to_domain(img) for img in model.images]
        return ImageGroup(
            id=ImageGroupId(model.id),
            job_id=JobId(model.job_id),
            status=ImageGroupStatus(model.status),
            catalog_identifier=model.catalog_identifier,
            catalog_version=model.catalog_version,
            catalog_schema_version=model.catalog_schema_version,
            deploy_count=model.deploy_count,
            is_protected=model.is_protected,
            images=images,
            created_at=model.created_at,
            updated_at=model.updated_at,
            last_deployed_at=model.last_deployed_at,
        )


MAX_OCI_IMAGE_NAME_LENGTH = 512


def _checked_oci_image_name(value):
    """Return the OCI image name for storage, or raise when it is not storable.

    Args:
        value: The ``oci_image_name`` of an Image entity.

    Returns:
        The value unchanged; None stays None.

    Raises:
        ValueError: When the value is not a string of at most 512 characters.
    """
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > MAX_OCI_IMAGE_NAME_LENGTH:
        raise ValueError(
            f"oci_image_name must be a string of at most {MAX_OCI_IMAGE_NAME_LENGTH} characters"
        )
    return value


class ImageMapper:
    """Mapper for Image entity ↔ ImageModel ORM."""

    @staticmethod
    def to_orm(entity: Image) -> ImageModel:
        """Convert Image domain entity to ORM model.

        Args:
            entity: Image domain entity.

        Returns:
            ImageModel ORM instance.
        """
        return ImageModel(
            id=entity.id,
            image_group_id=entity.image_group_id,
            role=entity.role,
            image_name=entity.image_name,
            manifest_path=entity.manifest_path,
            oci_image_name=_checked_oci_image_name(entity.oci_image_name),
            created_at=entity.created_at,
        )

    @staticmethod
    def to_domain(model: ImageModel) -> Image:
        """Convert ImageModel ORM to Image domain entity.

        Args:
            model: ImageModel ORM instance.

        Returns:
            Image domain entity.
        """
        return Image(
            id=model.id,
            image_group_id=model.image_group_id,
            role=model.role,
            image_name=model.image_name,
            manifest_path=model.manifest_path,
            oci_image_name=model.oci_image_name,
            created_at=model.created_at,
        )
