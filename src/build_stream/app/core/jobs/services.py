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

"""Domain services for Jobs domain."""

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict

from api.logging_utils import log_secure_info

from .entities import AuditEvent, Job
from .repositories import JobRepository, AuditEventRepository, UUIDGenerator
from .value_objects import JobId, JobState, RequestFingerprint



class FingerprintService:
    """Domain service for computing request fingerprints.

    Computes deterministic SHA-256 hash of request payload for idempotency.
    """

    @staticmethod
    def compute(request_body: Dict[str, Any]) -> RequestFingerprint:
        """Compute SHA-256 fingerprint of request payload.

        Creates a deterministic hash by:
        1. Sorting keys alphabetically
        2. JSON serializing with no whitespace
        3. UTF-8 encoding
        4. SHA-256 hashing

        Args:
            request_body: Dictionary of request fields.

        Returns:
            RequestFingerprint value object.

        Example:
            >>> body = {"job_id": "123", "client_id": "abc"}
            >>> fp = FingerprintService.compute(body)
            >>> len(fp.value)
            64
        """
        normalized = json.dumps(request_body, sort_keys=True, separators=(',', ':'))
        digest = hashlib.sha256(normalized.encode('utf-8')).hexdigest()
        return RequestFingerprint(digest)


class JobStateHelper:
    """Static utility for centralized job state management.
    
    Provides methods to update job state when stages fail or complete,
    leveraging existing repository dependencies without requiring new services.
    """

    @staticmethod
    def retire_cleaned_job(job_repo: JobRepository, job: Job) -> None:
        """Cancel an active job and tombstone it once its images are cleaned.

        COMPLETED, FAILED and CANCELLED jobs keep their state. Each transition
        is saved on its own because the repository accepts one version step per
        save. The job session is committed when the repository has one.

        Raises:
            Exception: Any repository failure, so the caller can keep the
                cleanup retryable.
        """
        if not job.job_state.is_terminal():
            job.cancel()
            job_repo.save(job)
        if not job.tombstoned:
            job.tombstone()
            job_repo.save(job)
        if getattr(job_repo, "session", None):
            job_repo.session.commit()

    @staticmethod
    def handle_stage_failure(  # pylint: disable=too-many-arguments,too-many-positional-arguments
        job_repo: JobRepository,
        audit_repo: AuditEventRepository,
        uuid_generator: UUIDGenerator,
        job_id: JobId,
        stage_name: str,
        error_code: str,
        error_summary: str,
        correlation_id: str,
        client_id: str,
    ) -> None:
        """Update job state to FAILED when a stage fails.
        
        This method:
        1. Retrieves the job
        2. Transitions job to FAILED state (if not already terminal)
        3. Saves the updated job
        4. Emits JOB_FAILED audit event
        5. Commits sessions if repositories have active sessions
        
        Args:
            job_repo: Job repository for loading/saving jobs.
            audit_repo: Audit repository for emitting events.
            uuid_generator: UUID generator for event IDs.
            job_id: Job identifier.
            stage_name: Name of the failed stage.
            error_code: Error code from stage failure.
            error_summary: Error summary from stage failure.
            correlation_id: Request correlation ID.
            client_id: Client identifier.
        """
        try:
            job = job_repo.find_by_id(job_id)
            if job is None:
                log_secure_info(
                    'warning',
                    f"Job not found when handling stage failure: "
                    f"job_id={job_id}, stage={stage_name}",
                )
                return

            if job.job_state.is_terminal():
                log_secure_info(
                    'info',
                    f"Job already in terminal state: job_id={job_id}, "
                    f"state={job.job_state.value}, stage={stage_name}",
                )
                return

            job.fail()
            job_repo.save(job)

            event = AuditEvent(
                event_id=str(uuid_generator.generate()),
                job_id=job_id,
                event_type="JOB_FAILED",
                correlation_id=correlation_id,
                client_id=client_id,
                timestamp=datetime.now(timezone.utc),
                details={
                    "failed_stage": stage_name,
                    "error_code": error_code,
                    "error_summary": error_summary,
                },
            )
            audit_repo.save(event)

            # Commit sessions if repositories have active sessions
            if hasattr(job_repo, 'session') and job_repo.session:
                job_repo.session.commit()
            if hasattr(audit_repo, 'session') and audit_repo.session:
                audit_repo.session.commit()

            log_secure_info(
                'info',
                f"Job marked as FAILED: job_id={job_id}, "
                f"failed_stage={stage_name}, error_code={error_code}",
            )

        # Best-effort state update: never propagate failures to the caller.
        except Exception:  # pylint: disable=broad-exception-caught
            log_secure_info(
                'error',
                f"Failed to update job state on stage failure: "
                f"job_id={job_id}, stage={stage_name}",
                exc_info=True,
            )

    @staticmethod
    def handle_job_resume(  # pylint: disable=too-many-arguments,too-many-positional-arguments
        job_repo: JobRepository,
        audit_repo: AuditEventRepository,
        uuid_generator: UUIDGenerator,
        job_id: JobId,
        stage_name: str,
        correlation_id: str,
        client_id: str,
    ) -> None:
        """Resume job from FAILED back to IN_PROGRESS for retry.
        
        Called when a failed stage is being retried. Transitions the job
        from FAILED to IN_PROGRESS so that polling clients see the job
        as active again.
        
        Args:
            job_repo: Job repository for loading/saving jobs.
            audit_repo: Audit repository for emitting events.
            uuid_generator: UUID generator for event IDs.
            job_id: Job identifier.
            stage_name: Name of the stage being retried.
            correlation_id: Request correlation ID.
            client_id: Client identifier.
        """
        try:
            job = job_repo.find_by_id(job_id)
            if job is None:
                log_secure_info(
                    'warning',
                    f"Job not found when handling resume: "
                    f"job_id={job_id}, stage={stage_name}",
                )
                return

            if job.job_state != JobState.FAILED:
                log_secure_info(
                    'info',
                    f"Job not in FAILED state, skip resume: job_id={job_id}, "
                    f"state={job.job_state.value}, stage={stage_name}",
                )
                return

            job.resume()
            job_repo.save(job)

            event = AuditEvent(
                event_id=str(uuid_generator.generate()),
                job_id=job_id,
                event_type="JOB_RESUMED",
                correlation_id=correlation_id,
                client_id=client_id,
                timestamp=datetime.now(timezone.utc),
                details={
                    "resumed_stage": stage_name,
                },
            )
            audit_repo.save(event)

            # Commit sessions if repositories have active sessions
            if hasattr(job_repo, 'session') and job_repo.session:
                job_repo.session.commit()
            if hasattr(audit_repo, 'session') and audit_repo.session:
                audit_repo.session.commit()

            log_secure_info(
                'info',
                f"Job resumed from FAILED to IN_PROGRESS: "
                f"job_id={job_id}, retried_stage={stage_name}",
            )

        # Best-effort state update: never propagate failures to the caller.
        except Exception:  # pylint: disable=broad-exception-caught
            log_secure_info(
                'error',
                f"Failed to resume job state: job_id={job_id}, stage={stage_name}",
                exc_info=True,
            )

    @staticmethod
    def handle_job_completion(  # pylint: disable=too-many-arguments,too-many-positional-arguments
        job_repo: JobRepository,
        audit_repo: AuditEventRepository,
        uuid_generator: UUIDGenerator,
        job_id: JobId,
        correlation_id: str,
        client_id: str,
    ) -> None:
        """Update job state to COMPLETED when final stage completes.
        
        This method:
        1. Retrieves the job
        2. Transitions job to COMPLETED state (if not already terminal)
        3. Saves the updated job
        4. Emits JOB_COMPLETED audit event
        5. Commits sessions if repositories have active sessions
        
        Args:
            job_repo: Job repository for loading/saving jobs.
            audit_repo: Audit repository for emitting events.
            uuid_generator: UUID generator for event IDs.
            job_id: Job identifier.
            correlation_id: Request correlation ID.
            client_id: Client identifier.
        """
        try:
            job = job_repo.find_by_id(job_id)
            if job is None:
                log_secure_info(
                    'warning', f"Job not found when handling completion: job_id={job_id}"
                )
                return

            if job.job_state.is_terminal():
                log_secure_info(
                    'info',
                    f"Job already in terminal state: "
                    f"job_id={job_id}, state={job.job_state.value}",
                )
                return

            job.complete()
            job_repo.save(job)

            event = AuditEvent(
                event_id=str(uuid_generator.generate()),
                job_id=job_id,
                event_type="JOB_COMPLETED",
                correlation_id=correlation_id,
                client_id=client_id,
                timestamp=datetime.now(timezone.utc),
                details={
                    "completion_reason": "All stages completed successfully",
                },
            )
            audit_repo.save(event)

            # Commit sessions if repositories have active  sessions
            if hasattr(job_repo, 'session') and job_repo.session:
                job_repo.session.commit()
            if hasattr(audit_repo, 'session') and audit_repo.session:
                audit_repo.session.commit()

            log_secure_info('info', f"Job marked as COMPLETED: job_id={job_id}")

        # Best-effort state update: never propagate failures to the caller.
        except Exception:  # pylint: disable=broad-exception-caught
            log_secure_info(
                'error',
                f"Failed to update job state on completion: job_id={job_id}",
                exc_info=True,
            )
