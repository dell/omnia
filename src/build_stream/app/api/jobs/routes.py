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

"""FastAPI routes for job lifecycle operations."""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from core.cleanup.exceptions import (
    AlreadyCleanedError,
    CleanupNfsFailedError,
    CleanupS3FailedError,
    CleanupStateInvalidError,
    CleanupSubmissionFailedError,
)
from core.jobs.exceptions import (
    IdempotencyConflictError,
    InvalidStateTransitionError,
    JobNotFoundError,
)
from orchestrator.cleanup.commands.cleanup_job import CleanupJobCommand
from orchestrator.cleanup.use_cases.cleanup_job import CleanupJobUseCase
from core.jobs.repositories import AuditEventRepository
from core.jobs.value_objects import (
    ClientId,
    CorrelationId,
    IdempotencyKey,
    JobId,
    JobState,
)
from orchestrator.jobs.commands import CreateJobCommand
from orchestrator.jobs.use_cases import CreateJobUseCase
from orchestrator.logs.use_cases import StageLogMetadataService

from api.cleanup.dependencies import get_cleanup_job_use_case
from api.dependencies import (
    get_db_session,
    require_job_read,
    require_job_write,
    verify_token,
)
from api.logging_utils import create_job_log_file, log_secure_info, remove_job_logger
from api.logs.dependencies import get_stage_log_metadata_service
from api.jobs.dependencies import (
    get_audit_repo,
    get_correlation_id,
    get_create_job_use_case,
    get_idempotency_key,
    get_job_repo,
    get_stage_repo,
)
from api.jobs.schemas import (
    CreateJobRequest,
    CreateJobResponse,
    CreateStageResponse,
    ErrorResponse,
    GetJobResponse,
    GetStageResponse,
)
router = APIRouter(prefix="/jobs", tags=["Jobs"])


def _map_job_state_to_api_state(internal_state: JobState) -> str:
    """Map internal job state to API response state."""
    state_mapping = {
        JobState.CREATED: "PENDING",
        JobState.IN_PROGRESS: "RUNNING",
        JobState.COMPLETED: "SUCCEEDED",
        JobState.FAILED: "FAILED",
        JobState.CANCELLED: "CLEANED",
    }
    return state_mapping.get(internal_state, "UNKNOWN")


def _build_error_response(
    error_code: str,
    message: str,
    correlation_id: str,
) -> ErrorResponse:
    return ErrorResponse(
        error=error_code,
        message=message,
        correlation_id=correlation_id,
        timestamp=datetime.now(timezone.utc).isoformat() + "Z",
    )


@router.post(
    "",
    response_model=CreateJobResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"description": "Idempotent replay", "model": CreateJobResponse},
        201: {"description": "Job created", "model": CreateJobResponse},
        400: {"description": "Invalid request", "model": ErrorResponse},
        401: {"description": "Unauthorized", "model": ErrorResponse},
        409: {"description": "Idempotency conflict", "model": ErrorResponse},
        422: {"description": "Validation error", "model": ErrorResponse},
        500: {"description": "Internal error", "model": ErrorResponse},
    },
)
async def create_job(
    request: CreateJobRequest,
    response: Response,
    token_data: Annotated[dict, Depends(verify_token)],
    _: None = Depends(require_job_write),
    correlation_id: CorrelationId = Depends(get_correlation_id),
    idempotency_key: str = Depends(get_idempotency_key),
    use_case: CreateJobUseCase = Depends(get_create_job_use_case),
    stage_repo = Depends(get_stage_repo),
) -> CreateJobResponse:
    """Create a job, handling idempotency and domain errors."""
    # pylint: disable=too-many-arguments,too-many-positional-arguments
    client_id = ClientId(token_data["client_id"])

    log_secure_info(
        "info",
        f"Create job request: client_name={request.client_name}, "
        f"correlation_id={correlation_id.value}",
        identifier=idempotency_key,
    )

    try:
        command = CreateJobCommand(
            client_id=client_id,
            request_client_id=request.client_id,
            client_name=request.client_name,
            correlation_id=correlation_id,
            idempotency_key=IdempotencyKey(idempotency_key),
        )
        log_secure_info(
            "debug",
            f"Create job executing: client_id={client_id.value}, "
            f"client_name={request.client_name}, idempotency_key={idempotency_key}",
        )
        result = use_case.execute(command)

        if result.is_new:
            response.status_code = status.HTTP_201_CREATED
            log_path = create_job_log_file(result.job_id)
            log_secure_info(
                "info",
                f"Job created: job_id={result.job_id}, "
                f"client_name={request.client_name}, log_file={log_path}",
                identifier=correlation_id.value,
                job_id=result.job_id,
            )
        else:
            response.status_code = status.HTTP_200_OK
            log_secure_info(
                "info",
                f"Idempotent replay: job_id={result.job_id}, "
                f"job_state={result.job_state}",
                identifier=correlation_id.value,
                job_id=result.job_id,
            )

        stages_entities = stage_repo.find_all_by_job(JobId(result.job_id))  # pylint: disable=no-member
        stages = [
            CreateStageResponse(
                stage_name=str(s.stage_name),
                stage_state=s.stage_state.value,
                started_at=s.started_at.isoformat() + "Z" if s.started_at else None,
                ended_at=s.ended_at.isoformat() + "Z" if s.ended_at else None,
                error_code=s.error_code,
                error_summary=s.error_summary,
            )
            for s in stages_entities
        ]
        log_secure_info(
            "info",
            f"Create job response: job_id={result.job_id}, "
            f"job_state={result.job_state}, status=201",
            job_id=result.job_id,
            end_section=True,
        )
        return CreateJobResponse(
            job_id=result.job_id,
            correlation_id=correlation_id.value,
            job_state=result.job_state,
            created_at=result.created_at,
            stages=stages,
        )

    except IdempotencyConflictError as e:
        log_secure_info(
            "warning",
            f"Create job failed: reason=idempotency_conflict, status=409",
            job_id=None,
            end_section=True,
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=_build_error_response(
                "IDEMPOTENCY_CONFLICT",
                e.message,
                correlation_id.value,
            ).model_dump(),
        ) from e

    except Exception as e:
        log_secure_info(
            "error",
            "Create job failed: reason=unexpected_error, status=500",
            exc_info=True,
            end_section=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=_build_error_response(
                "INTERNAL_ERROR",
                "An unexpected error occurred",
                correlation_id.value,
            ).model_dump(),
        ) from e


@router.get(
    "/{job_id}",
    response_model=GetJobResponse,
    responses={
        200: {"description": "Job retrieved", "model": GetJobResponse},
        400: {"description": "Invalid job_id", "model": ErrorResponse},
        401: {"description": "Unauthorized", "model": ErrorResponse},
        404: {"description": "Job not found", "model": ErrorResponse},
        500: {"description": "Internal error", "model": ErrorResponse},
    },
)
async def get_job(
    job_id: str,
    token_data: Annotated[dict, Depends(verify_token)],
    _: None = Depends(require_job_read),
    correlation_id: CorrelationId = Depends(get_correlation_id),
    job_repo = Depends(get_job_repo),
    stage_repo = Depends(get_stage_repo),
    audit_repo = Depends(get_audit_repo),
    stage_log_metadata: StageLogMetadataService = Depends(get_stage_log_metadata_service),
) -> GetJobResponse:
    """Return a job if it exists for the requesting client."""

    client_id = ClientId(token_data["client_id"])

    log_secure_info(
        "info",
        f"Get job request: job_id={job_id}, correlation_id={correlation_id.value}",
        identifier=client_id.value,
        job_id=job_id,
    )

    try:
        validated_job_id = JobId(job_id)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_build_error_response(
                "INVALID_JOB_ID",
                f"Invalid job_id format: {job_id}",
                correlation_id.value,
            ).model_dump(),
        ) from e

    try:
        log_secure_info(
            "debug",
            f"Get job lookup: job_id={job_id}, client_id={client_id.value}",
            job_id=job_id,
        )
        job = job_repo.find_by_id(validated_job_id)  # pylint: disable=no-member
        if job is None or job.tombstoned:
            raise JobNotFoundError(job_id, correlation_id.value)

        if job.client_id != client_id:
            raise JobNotFoundError(job_id, correlation_id.value)

        # Get stage breakdown — include all stages (architecture filtering
        # is handled by image_build_manager domain playbook directly)
        stages_entities = stage_repo.find_all_by_job(validated_job_id)  # pylint: disable=no-member
        log_metadata = await run_in_threadpool(
            lambda: [stage_log_metadata.describe(str(validated_job_id), s) for s in stages_entities]
        )

        stages = [
            GetStageResponse(
                stage_name=str(s.stage_name),
                stage_state=s.stage_state.value,
                started_at=s.started_at.isoformat() + "Z" if s.started_at else None,
                ended_at=s.ended_at.isoformat() + "Z" if s.ended_at else None,
                error_code=s.error_code,
                error_summary=s.error_summary,
                attempt=s.attempt,
                log_file_path=s.log_file_path,
                result_detail=s.result_detail,
                has_log=meta.has_log,
                log_lines=meta.log_lines,
            )
            for s, meta in zip(stages_entities, log_metadata)
        ]
        
        # Get audit events for state change timestamps
        audit_events = audit_repo.find_by_job(validated_job_id)  # pylint: disable=no-member
        state_timestamps = {}
        for event in audit_events:
            if event.event_type.startswith("JOB_"):
                state_name = event.event_type.replace("JOB_", "")
                if state_name in ["CREATED", "IN_PROGRESS", "COMPLETED", "FAILED", "CANCELLED"]:
                    state_timestamps[state_name] = event.timestamp.isoformat() + "Z"
        
        # Always include creation timestamp
        if "CREATED" not in state_timestamps and job.created_at:
            state_timestamps["CREATED"] = job.created_at.isoformat() + "Z"
        
        log_secure_info(
            "info",
            f"Get job success: job_id={job_id}, "
            f"job_state={_map_job_state_to_api_state(job.job_state)}, "
            f"status=200",
            job_id=job_id,
            end_section=True,
        )
        return GetJobResponse(
            job_id=str(job.job_id),
            correlation_id=correlation_id.value,
            job_state=_map_job_state_to_api_state(job.job_state),
            created_at=job.created_at.isoformat() + "Z",
            updated_at=job.updated_at.isoformat() + "Z" if job.updated_at else None,
            tombstone=job.tombstoned,
            stages=stages,
            state_timestamps=state_timestamps if state_timestamps else None,
        )

    except JobNotFoundError as e:
        log_secure_info(
            "warning",
            f"Get job failed: job_id={job_id}, "
            f"reason=not_found, status=404",
            job_id=job_id,
            end_section=True,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=_build_error_response(
                "JOB_NOT_FOUND",
                e.message,
                correlation_id.value,
            ).model_dump(),
        ) from e

    except Exception as e:
        log_secure_info(
            "error",
            f"Get job failed: job_id={job_id}, "
            f"reason=unexpected_error, status=500",
            job_id=job_id,
            exc_info=True,
            end_section=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=_build_error_response(
                "INTERNAL_ERROR",
                "An unexpected error occurred",
                correlation_id.value,
            ).model_dump(),
        ) from e


@router.delete(
    "/{job_id}",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        202: {
            "description": (
                "Cleanup accepted: NFS artifacts removed synchronously; "
                "S3 image deletion submitted to the playbook queue and "
                "runs asynchronously. Poll GET /api/v1/images for the "
                "image group to reach status=CLEANED before treating "
                "S3 cleanup as complete."
            )
        },
        204: {
            "description": (
                "Job deleted synchronously (only when no playbook queue "
                "service is configured; e.g. certain dev/test wiring)."
            )
        },
        400: {"description": "Invalid job_id", "model": ErrorResponse},
        401: {"description": "Unauthorized", "model": ErrorResponse},
        404: {"description": "Job not found", "model": ErrorResponse},
        409: {"description": "Image group in active state", "model": ErrorResponse},
        412: {"description": "Already cleaned", "model": ErrorResponse},
        500: {"description": "Internal error", "model": ErrorResponse},
        503: {
            "description": "Cleanup request could not be queued; retry",
            "model": ErrorResponse,
        },
    },
)
async def delete_job(  # pylint: disable=too-many-arguments
    job_id: str,
    token_data: Annotated[dict, Depends(verify_token)],
    _: None = Depends(require_job_write),
    correlation_id: CorrelationId = Depends(get_correlation_id),
    cleanup_use_case: CleanupJobUseCase = Depends(get_cleanup_job_use_case),
) -> Response:
    """Hard delete a Job: remove S3 images, NFS artifacts, transition to CLEANED.

    Resolves the associated ``image_group_id`` via the 1:1 mapping, removes
    the per-Job NFS artifact directory synchronously, and submits
    ``image_build_manager.yml --tags cleanup_images`` to the playbook queue
    to delete the S3 images asynchronously. The Image Group moves to the
    non-terminal ``CLEANING`` state immediately (``202``); the final
    ``CLEANING`` -> ``CLEANED`` transition (and Job tombstoning) happens once
    the playbook watcher reports success, at which point ``GET
    /api/v1/images`` will show the image group as ``CLEANED``.

    Only falls back to an immediate ``204`` + ``CLEANED`` transition when no
    playbook queue service is configured (nothing to asynchronously wait on).
    """
    client_id = ClientId(token_data["client_id"])

    log_secure_info(
        "info",
        f"Delete job request: job_id={job_id}, "
        f"correlation_id={correlation_id.value}",
        identifier=client_id.value,
        job_id=job_id,
    )

    try:
        validated_job_id = JobId(job_id)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_build_error_response(
                "INVALID_JOB_ID",
                f"Invalid job_id format: {job_id}",
                correlation_id.value,
            ).model_dump(),
        ) from e

    command = CleanupJobCommand(
        job_id=validated_job_id,
        client_id=client_id,
        correlation_id=correlation_id,
    )

    try:
        result = cleanup_use_case.execute(command)

        is_final = result.status == "CLEANED"
        log_secure_info(
            "info",
            f"Delete job {'completed' if is_final else 'accepted'}: "
            f"job_id={job_id}, image_group_id={result.image_group_id}, "
            f"status={result.status}, "
            f"nfs_files_deleted={result.nfs_files_deleted}, "
            f"http_status={204 if is_final else 202}",
            job_id=job_id,
            end_section=True,
        )
        if is_final:
            # Synchronous fallback path (no queue service configured).
            remove_job_logger(job_id)
            return Response(status_code=status.HTTP_204_NO_CONTENT)

        # Asynchronous path (common case): S3 deletion is still in
        # progress on the playbook watcher. Do not remove the job logger
        # yet -- ResultPoller finalizes the job once cleanup completes.
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content={
                "job_id": result.job_id,
                "image_group_id": result.image_group_id,
                "status": result.status,
                "correlation_id": correlation_id.value,
                "message": (
                    "NFS artifacts removed. S3 image deletion submitted "
                    "and running asynchronously; poll GET /api/v1/images "
                    "for this image group to reach status=CLEANED."
                ),
            },
        )

    except JobNotFoundError as e:
        log_secure_info(
            "warning",
            f"Delete job failed: job_id={job_id}, "
            f"reason=not_found, status=404",
            job_id=job_id,
            end_section=True,
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=_build_error_response(
                "JOB_NOT_FOUND",
                e.message,
                correlation_id.value,
            ).model_dump(),
        ) from e

    except CleanupStateInvalidError as e:
        log_secure_info(
            "warning",
            f"Delete job failed: job_id={job_id}, "
            f"reason=invalid_state, status=409",
            job_id=job_id,
            end_section=True,
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=_build_error_response(
                "CLEANUP_STATE_INVALID",
                e.message,
                correlation_id.value,
            ).model_dump(),
        ) from e

    except AlreadyCleanedError as e:
        log_secure_info(
            "warning",
            f"Delete job failed: job_id={job_id}, "
            f"reason=already_cleaned, status=412",
            job_id=job_id,
            end_section=True,
        )
        raise HTTPException(
            status_code=status.HTTP_412_PRECONDITION_FAILED,
            detail=_build_error_response(
                "ALREADY_CLEANED",
                e.message,
                correlation_id.value,
            ).model_dump(),
        ) from e

    except CleanupS3FailedError as e:
        log_secure_info(
            "error",
            f"Delete job failed: job_id={job_id}, "
            f"reason=s3_cleanup_failed, status=500",
            job_id=job_id,
            exc_info=True,
            end_section=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=_build_error_response(
                "CLEANUP_S3_FAILED",
                e.message,
                correlation_id.value,
            ).model_dump(),
        ) from e

    except CleanupSubmissionFailedError as e:
        log_secure_info(
            "error",
            f"Delete job failed: job_id={job_id}, "
            f"reason=cleanup_submission_failed, status=503",
            job_id=job_id,
            end_section=True,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=_build_error_response(
                "CLEANUP_SUBMISSION_FAILED",
                e.message,
                correlation_id.value,
            ).model_dump(),
        ) from e

    except CleanupNfsFailedError as e:
        log_secure_info(
            "error",
            f"Delete job failed: job_id={job_id}, "
            f"reason=nfs_cleanup_failed, status=500",
            job_id=job_id,
            exc_info=True,
            end_section=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=_build_error_response(
                "CLEANUP_NFS_FAILED",
                e.message,
                correlation_id.value,
            ).model_dump(),
        ) from e

    except InvalidStateTransitionError as e:
        log_secure_info(
            "warning",
            f"Delete job failed: job_id={job_id}, "
            f"reason=invalid_state_transition, status=400",
            job_id=job_id,
            end_section=True,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_build_error_response(
                "INVALID_STATE_TRANSITION",
                e.message,
                correlation_id.value,
            ).model_dump(),
        ) from e

    except Exception as e:
        log_secure_info(
            "error",
            f"Delete job failed: job_id={job_id}, "
            f"reason=unexpected_error, status=500",
            job_id=job_id,
            exc_info=True,
            end_section=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=_build_error_response(
                "INTERNAL_ERROR",
                "An unexpected error occurred",
                correlation_id.value,
            ).model_dump(),
        ) from e

# Whitelisted artifact labels that can be downloaded
_DOWNLOADABLE_ARTIFACT_LABELS = {"node-results", "failed-nodes", "catalog-metadata"}


@router.get(
    "/{job_id}/artifacts/{label}",
    summary="Download a job artifact by label",
    description=(
        "Retrieve a stored artifact for the given job and label. "
        "Currently supports 'node-results' (restart stage per-node results)."
    ),
    responses={
        200: {"description": "Artifact content (JSON)"},
        400: {"description": "Invalid job_id or label", "model": ErrorResponse},
        401: {"description": "Unauthorized", "model": ErrorResponse},
        404: {"description": "Artifact not found", "model": ErrorResponse},
        500: {"description": "Internal error", "model": ErrorResponse},
    },
)
async def get_artifact(
    job_id: str,
    label: str,
    token_data: Annotated[dict, Depends(verify_token)],
    _: None = Depends(require_job_read),
    correlation_id: CorrelationId = Depends(get_correlation_id),
    job_repo=Depends(get_job_repo),
    db_session=Depends(get_db_session),
) -> Response:
    """Download an artifact by job_id and label.

    The caller must own the job (client_id check). Only whitelisted
    labels are downloadable.
    """
    # pylint: disable=too-many-arguments,too-many-positional-arguments
    # Lazy-load artifact dependencies to avoid import-time errors
    import os  # pylint: disable=import-outside-toplevel
    from container import get_container_class  # pylint: disable=import-outside-toplevel
    from core.artifacts.value_objects import ArtifactKind  # pylint: disable=import-outside-toplevel

    # Local dependency providers
    _ENV = os.getenv("ENV", "prod")

    def _get_container():
        """Get the appropriate container instance based on ENV."""
        return get_container_class()()

    def get_artifact_store():
        """Provide artifact store instance."""
        return _get_container().artifact_store()

    def get_artifact_metadata_repo(db_session):
        """Provide artifact metadata repository with shared session in prod."""
        if _ENV == "prod":
            from infra.db.repositories import SqlArtifactMetadataRepository  # pylint: disable=import-outside-toplevel
            return SqlArtifactMetadataRepository(session=db_session)
        return _get_container().artifact_metadata_repository()

    # Get artifact dependencies
    artifact_store = get_artifact_store()
    artifact_metadata_repo = get_artifact_metadata_repo(db_session)

    client_id = ClientId(token_data["client_id"])

    # Validate label whitelist
    if label not in _DOWNLOADABLE_ARTIFACT_LABELS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_build_error_response(
                "INVALID_LABEL",
                f"Artifact label '{label}' is not downloadable",
                correlation_id.value,
            ).model_dump(),
        )

    # Validate job_id
    try:
        validated_job_id = JobId(job_id)
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_build_error_response(
                "INVALID_JOB_ID",
                f"Invalid job_id format: {job_id}",
                correlation_id.value,
            ).model_dump(),
        ) from e

    # Ownership check
    try:
        job = job_repo.find_by_id(validated_job_id)
        if job is None or job.tombstoned:
            raise JobNotFoundError(job_id, correlation_id.value)
        if job.client_id != client_id:
            raise JobNotFoundError(job_id, correlation_id.value)
    except JobNotFoundError:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=_build_error_response(
                "INTERNAL_ERROR",
                "An unexpected error occurred",
                correlation_id.value,
            ).model_dump(),
        ) from e

    # Label -> stage mapping
    _LABEL_TO_STAGE = {
        "node-results": "restart",
        "failed-nodes": "restart",
        "catalog-metadata": "parse-catalog",
    }
    stage_name = _LABEL_TO_STAGE.get(label)
    if stage_name is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=_build_error_response(
                "INVALID_LABEL",
                f"No stage mapping for label '{label}'",
                correlation_id.value,
            ).model_dump(),
        )

    try:
        from core.jobs.value_objects import StageName  # pylint: disable=import-outside-toplevel
        record = artifact_metadata_repo.find_by_job_stage_and_label(
            job_id=validated_job_id,
            stage_name=StageName(stage_name),
            label=label,
        )
        if record is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=_build_error_response(
                    "ARTIFACT_NOT_FOUND",
                    f"No '{label}' artifact found for job {job_id}",
                    correlation_id.value,
                ).model_dump(),
            )

        raw = artifact_store.retrieve(record.artifact_ref.key, ArtifactKind.FILE)

        log_secure_info(
            "info",
            f"Artifact downloaded: job_id={job_id}, label={label}, "
            f"size={len(raw)} bytes",
            job_id=job_id,
        )

        return Response(
            content=raw,
            media_type=record.content_type or "application/json",
            headers={
                "Content-Disposition": f'attachment; filename="{label}.json"',
            },
        )

    except HTTPException:
        raise
    except Exception as e:
        log_secure_info(
            "error",
            f"Artifact download failed: job_id={job_id}, label={label}, "
            f"error={e}",
            job_id=job_id,
            exc_info=True,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=_build_error_response(
                "INTERNAL_ERROR",
                "An unexpected error occurred",
                correlation_id.value,
            ).model_dump(),
        ) from e
