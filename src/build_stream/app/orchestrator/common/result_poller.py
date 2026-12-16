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

"""Common result poller for processing playbook execution results from NFS queue.

This module provides a shared ResultPoller that can be used by all stage APIs
(local_repo, build_image, validate, etc.) to poll the NFS result
queue and update stage states accordingly.

Enhanced (S1-4 Part B): On build-image success, creates ImageGroup (BUILT)
and Image records from catalog metadata persisted during create-local-repository.
"""

import json
import asyncio
import os
import stat
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy.exc import IntegrityError

from api.logging_utils import log_secure_info

from core.image_group.entities import Image, ImageGroup
from core.image_group.repositories import ImageGroupRepository, ImageRepository
from core.image_group.value_objects import ImageGroupId, ImageGroupStatus
from core.artifacts.entities import ArtifactRecord
from core.artifacts.exceptions import ArtifactNotFoundError
from core.artifacts.interfaces import ArtifactMetadataRepository, ArtifactStore
from core.artifacts.value_objects import ArtifactKind, StoreHint
from core.jobs.entities import AuditEvent
from core.jobs.entities.stage import StageState
from core.jobs.repositories import (
    AuditEventRepository,
    JobRepository,
    StageRepository,
    UUIDGenerator,
)
from core.jobs.services import JobStateHelper
from core.jobs.value_objects import JobId, StageName, StageType
from core.localrepo.entities import PlaybookResult
from core.localrepo.services import PlaybookQueueResultService

from orchestrator.common.build_status_reader import (
    BuildStatusError,
    BuildStatusOci,
    read_oci_names,
)


# S3 bucket URI used to construct complete image paths stored in
# ``images.image_name``. The CleanUp API reads this column verbatim
# and passes it directly to ``s3cmd del --recursive --force``.
DEFAULT_S3_BUCKET_URI = "s3://boot-images"
DEFAULT_NFS_ARTIFACT_BASE = os.path.join(
    os.getenv("OMNIA_DATA_PATH", "/opt/omnia"), "build_stream", "build_stream_root"
)

# Per-job files the playbooks write under <NFS_ARTIFACT_BASE>/artifacts/<job_id>/.
JOB_ARTIFACT_NAMES = frozenset({
    "node_results.json",
    "failed_nodes.json",
    "build_image_meta.json",
})
MAX_JOB_ARTIFACT_BYTES = 5 * 1024 * 1024

# Stage error codes used when a successful build-image result cannot be
# registered as an ImageGroup with Images.
CATALOG_METADATA_MISSING = "CATALOG_METADATA_MISSING"
CATALOG_METADATA_INVALID = "CATALOG_METADATA_INVALID"
BUILD_STATUS_MISSING = "BUILD_STATUS_MISSING"
IMAGE_GROUP_REGISTRATION_FAILED = "IMAGE_GROUP_REGISTRATION_FAILED"

_NEW_JOB_HINT = (
    "The images built by this job are not registered and cannot be deployed. "
    "Submit a new job to rebuild and register them."
)


class ImageRegistrationError(Exception):
    """A successful build-image result could not be registered.

    Raised by the build-image completion handler so the result poller fails
    the stage instead of completing it without ImageGroup/Image records.
    """

    def __init__(self, error_code: str, error_summary: str) -> None:
        super().__init__(f"{error_code}: {error_summary}")
        self.error_code = error_code
        self.error_summary = error_summary


def _job_artifact_file(job_id: str, name: str) -> Optional[Path]:
    """Return a job's artifact file, or None if it is absent or not acceptable.

    The path is always derived from the validated job id and a fixed file
    name. Paths reported inside result files are never opened, because the
    result directory is a shared queue. Symlinks, non-regular files, files
    that resolve outside the artifacts directory and oversized files are
    rejected.

    Args:
        job_id: Job identifier (UUID).
        name: One of :data:`JOB_ARTIFACT_NAMES`.

    Returns:
        Path to the file, or None.
    """
    if name not in JOB_ARTIFACT_NAMES:
        return None
    try:
        safe_job_id = JobId(str(job_id)).value
    except ValueError:
        return None
    base = Path(os.environ.get("NFS_ARTIFACT_BASE", DEFAULT_NFS_ARTIFACT_BASE)) / "artifacts"
    path = base / safe_job_id / name
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_JOB_ARTIFACT_BYTES:
            return None
        if not path.resolve().is_relative_to(base.resolve()):
            return None
    except OSError:
        return None
    return path


def _discover_s3_image_paths(
    bucket_uri: str,
    artifact_identity: str,
    role_names: list,
) -> dict:
    """Query S3 using s3cmd ls to discover actual image paths.

    Instead of constructing paths based on conventions, this queries
    S3 directly and filters for the artifact identity to find actual paths.

    Args:
        bucket_uri: S3 bucket URI (e.g., s3://boot-images)
        artifact_identity: Composite image-group ID or legacy Job ID to search.
        role_names: List of role names to discover paths for

    Returns:
        Dict mapping role_name -> list of S3 directory paths
        Example: {"slurm_node": ["s3://boot-images/slurm_node/..."]}
    """
    import subprocess  # nosec B404 - subprocess used safely with list args

    bucket = (bucket_uri or DEFAULT_S3_BUCKET_URI).rstrip("/")
    role_to_paths = {role: [] for role in role_names}

    try:
        # Run s3cmd ls -Hr using safe subprocess with list args (Checkmarx-safe)
        # Filter for the artifact identity in Python instead of using a shell.
        # nosec: fixed executable, list arguments, and no shell.
        result = subprocess.run(  # nosec B602,B603,B607
            ["/usr/bin/s3cmd", "ls", "-Hr", bucket],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

        if result.returncode != 0:
            log_secure_info(
                "warning",
                f"s3cmd ls failed for bucket {bucket}: {result.stderr}",
            )
            return role_to_paths

        # Filter output for the artifact identity in Python.
        # s3cmd ls output format: "DATE SIZE s3://bucket/role/path/file.img"
        # Extract directory paths from file paths
        discovered_paths = set()
        for line in result.stdout.splitlines():
            line = line.strip()
            if not line:
                continue

            if artifact_identity not in line:
                continue

            # Extract S3 file path from line (last column)
            parts = line.split()
            if len(parts) < 4:
                continue

            s3_file_path = parts[-1]  # Last part is the S3 file path

            # Extract directory path from file path
            # s3://boot-images/role/path/file.img -> s3://boot-images/role/path/
            s3_dir_path = s3_file_path.rsplit("/", 1)[0] + "/"

            # Determine which role this path belongs to
            for role in role_names:
                if f"/{role}/" in s3_dir_path:
                    # Store all unique directory paths per role
                    if s3_dir_path not in discovered_paths:
                        discovered_paths.add(s3_dir_path)
                        role_to_paths[role].append(s3_dir_path)
                    break

        return role_to_paths

    except subprocess.TimeoutExpired:
        log_secure_info(
            "error",
            f"s3cmd ls timed out for bucket {bucket}",
        )
        return role_to_paths
    except Exception as exc:  # pylint: disable=broad-except
        log_secure_info(
            "error",
            f"Failed to discover S3 paths for {artifact_identity}: {exc}",
            exc_info=True,
        )
        return role_to_paths


def _resolve_catalog_image_group_id(catalog_metadata: dict) -> str:
    """Return the catalog composite ID with legacy metadata compatibility."""
    composite_id = str(
        catalog_metadata.get("composite_image_group_id", "")
    ).strip()
    if composite_id:
        return composite_id

    identifier = str(catalog_metadata["image_group_id"]).strip()
    version = str(
        catalog_metadata.get(
            "catalog_version", catalog_metadata.get("version", "")
        )
    ).strip()
    version_suffix = f"-v{version}" if version else ""
    if version_suffix and not identifier.endswith(version_suffix):
        return f"{identifier}{version_suffix}"
    return identifier


def _merge_discovered_paths(
    destination: dict,
    discovered: dict,
    role_names: list,
) -> None:
    """Copy non-empty discovered paths for the selected roles."""
    for role_name in role_names:
        paths = discovered.get(role_name, [])
        if paths:
            destination[role_name] = paths


def _apply_catalog_metadata(image_group: ImageGroup, metadata: dict) -> None:
    """Populate catalog fields when the versioned entity model is present."""
    catalog_fields = {
        "catalog_identifier": metadata.get(
            "catalog_identifier", metadata.get("image_group_id")
        ),
        "catalog_version": metadata.get(
            "catalog_version", metadata.get("version")
        ),
        "catalog_schema_version": metadata.get(
            "schema_version", metadata.get("catalog_schema_version")
        ),
    }
    for field_name, value in catalog_fields.items():
        if hasattr(image_group, field_name):
            setattr(image_group, field_name, value)


class ResultPoller:
    """Common poller for processing playbook execution results.

    This poller monitors the NFS result queue and processes results
    by updating stage states and emitting audit events. It handles
    results from all stage types (local_repo, build_image,
    validate, deploy, etc.).

    Attributes:
        result_service: Service for polling NFS result queue.
        job_repo: Job repository for updating job states.
        stage_repo: Stage repository for updating stage states.
        audit_repo: Audit event repository for emitting events.
        uuid_generator: UUID generator for event IDs.
        poll_interval: Interval in seconds between polls.
        running: Flag indicating if poller is running.
    """

    def __init__(
        self,
        result_service: PlaybookQueueResultService,
        job_repo: JobRepository,
        stage_repo: StageRepository,
        audit_repo: AuditEventRepository,
        uuid_generator: UUIDGenerator,
        poll_interval: int = 5,
        image_group_repo: ImageGroupRepository = None,
        image_repo: ImageRepository = None,
        artifact_store: ArtifactStore = None,
        artifact_metadata_repo: ArtifactMetadataRepository = None,
    ) -> None:  # pylint: disable=too-many-arguments,too-many-positional-arguments
        """Initialize result poller.

        Args:
            result_service: Service for polling NFS result queue.
            job_repo: Job repository implementation.
            stage_repo: Stage repository implementation.
            audit_repo: Audit event repository implementation.
            uuid_generator: UUID generator for identifiers.
            poll_interval: Interval in seconds between polls (default: 5).
            image_group_repo: ImageGroup repository for build-image completion.
            image_repo: Image repository for build-image completion.
            artifact_store: Artifact store for retrieving catalog metadata.
            artifact_metadata_repo: Artifact metadata repo for finding artifacts.
        """
        self._result_service = result_service
        self._job_repo = job_repo
        self._stage_repo = stage_repo
        self._audit_repo = audit_repo
        self._uuid_generator = uuid_generator
        self._poll_interval = poll_interval
        self._image_group_repo = image_group_repo
        self._image_repo = image_repo
        self._artifact_store = artifact_store
        self._artifact_metadata_repo = artifact_metadata_repo
        self._running = False
        self._task = None

    async def start(self) -> None:
        """Start the result poller."""
        if self._running:
            log_secure_info("warning", "Result poller is already running")
            return

        self._running = True
        self._task = asyncio.create_task(self._poll_loop())
        log_secure_info("info", f"Result poller started with interval={self._poll_interval}s")

    async def stop(self) -> None:
        """Stop the result poller."""
        if not self._running:
            return

        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        log_secure_info("info", "Result poller stopped")

    async def _poll_loop(self) -> None:
        """Main polling loop."""
        while self._running:
            try:
                processed_count = self._result_service.poll_results(
                    callback=self._on_result_received
                )
                if processed_count > 0:
                    log_secure_info("info", f"Processed {processed_count} playbook results")
            except Exception as exc:  # pylint: disable=broad-except
                log_secure_info("error", f"Error polling results: {exc}", exc_info=True)

            await asyncio.sleep(self._poll_interval)

    def _on_result_received(self, result: PlaybookResult) -> None:
        """Handle received playbook result.

        Args:
            result: Playbook execution result from NFS queue.
        """
        # "cleanup" (image_build_manager.yml --tags cleanup_images) is not
        # a pipeline Stage -- it's a one-off hard-delete request submitted
        # by CleanupJobUseCase with no corresponding Stage row. Handle it
        # separately before the generic Stage-based dispatch below, since
        # StageName(result.stage_name) would raise for "cleanup" (not a
        # member of the canonical StageType set).
        if result.stage_name == "cleanup":
            self._on_cleanup_result(result)
            return

        try:
            # Find stage
            stage_name = StageName(result.stage_name)
            stage = self._stage_repo.find_by_job_and_name(result.job_id, stage_name)

            if stage is None:
                log_secure_info(
                    "error",
                    f"Stage not found for result: job_id={result.job_id}, "
                    f"stage={result.stage_name}",
                    job_id=str(result.job_id),
                )
                return

            # Update stage based on result
            # A service restart may leave a result for an already-finished stage.
            if stage.stage_state in {
                StageState.COMPLETED,
                StageState.FAILED,
                StageState.CANCELLED,
            }:
                log_secure_info(
                    "info",
                    f"Stage already in terminal state: job_id={result.job_id}, "
                    f"stage={result.stage_name}, state={stage.stage_state}, "
                    f"result_status={result.status}, "
                    f"log_file={result.log_file_path or 'N/A'}",
                    job_id=str(result.job_id),
                )
                # The service archives the result file automatically.
                return

            registration_error = None
            if result.status == "success" and self._is_build_image_stage(
                result.stage_name
            ):
                # S1-4: Register ImageGroup + Images BEFORE completing the
                # stage. Registration is part of the build-image success
                # contract; if it cannot be performed the stage must fail
                # instead of reporting success with no registered images.
                try:
                    self._on_build_image_success(result)
                except ImageRegistrationError as exc:
                    registration_error = exc

            if registration_error is not None:
                stage.fail(
                    error_code=registration_error.error_code,
                    error_summary=registration_error.error_summary,
                )
                log_secure_info(
                    "error",
                    f"Stage failed: job_id={result.job_id}, "
                    f"stage={result.stage_name}, "
                    f"error={registration_error.error_code}: "
                    f"{registration_error.error_summary}",
                    job_id=str(result.job_id),
                )
                self._handle_job_stage_failure(
                    result,
                    registration_error.error_code,
                    registration_error.error_summary,
                )
            elif result.status == "success":
                # Populate validation detail before completing the stage.
                if result.stage_name == "validate":
                    stage.result_detail = self._build_validate_result_detail(
                        result, outcome="PASSED"
                    )

                stage.complete()
                log_secure_info(
                    "info",
                    f"Stage completed: job_id={result.job_id}, stage={result.stage_name}",
                    job_id=str(result.job_id),
                )

                # On validate success, mark ImageGroup PASSED
                if result.stage_name == "validate":
                    self._on_validate_success(result)
                    JobStateHelper.handle_job_completion(
                        job_repo=self._job_repo,
                        audit_repo=self._audit_repo,
                        uuid_generator=self._uuid_generator,
                        job_id=JobId(result.job_id),
                        correlation_id=(
                            str(result.correlation_id)
                            if getattr(result, "correlation_id", None)
                            else str(self._uuid_generator.generate())
                        ),
                        client_id=str(result.job_id),
                    )

                # S1-6: On deploy success, transition ImageGroup DEPLOYING -> DEPLOYED
                if result.stage_name == "deploy":
                    self._on_deploy_success(result)

                # S12: On restart completion, persist node_results.json as artifact
                if result.stage_name == "restart":
                    self._on_restart_completed(result)
            else:
                error_code = result.error_code or "PLAYBOOK_FAILED"
                error_summary = result.error_summary or "Playbook execution failed"

                # For validate stage, populate result_detail BEFORE fail() to avoid version conflict
                if result.stage_name == "validate":
                    stage.result_detail = self._build_validate_result_detail(
                        result, outcome="FAILED"
                    )

                stage.fail(error_code=error_code, error_summary=error_summary)
                log_secure_info(
                    "warning",
                    f"Stage failed: job_id={result.job_id}, "
                    f"stage={result.stage_name}, error={error_code}",
                    job_id=str(result.job_id),
                )

                # S12: On restart failure, still persist node_results.json
                if result.stage_name == "restart":
                    self._on_restart_completed(result)

                # On validate failure, mark ImageGroup FAILED
                if result.stage_name == "validate":
                    self._on_validate_failure(result)

                # Update job state to FAILED when stage fails
                self._handle_job_stage_failure(result, error_code, error_summary)

            if self._is_build_image_stage(result.stage_name):
                self._emit_dictionary_hit_events(result)

            # Record the stage log path for every outcome
            if result.log_file_path:
                stage.log_file_path = result.log_file_path
            log_secure_info(
                "info" if result.log_file_path else "warning",
                f"Stage log: job_id={result.job_id}, stage={result.stage_name}, "
                f"attempt={stage.attempt}, status={result.status}, "
                f"log_file={result.log_file_path or 'N/A (not reported by watcher)'}",
                job_id=str(result.job_id),
            )

            # Save updated stage and commit immediately to avoid stale API responses
            self._stage_repo.save(stage)
            if hasattr(self._stage_repo, 'session'):
                self._stage_repo.session.commit()

            # Emit audit event
            stage_completed = stage.stage_state == StageState.COMPLETED
            event_details = {
                "stage_name": result.stage_name,
                "status": result.status,
                "duration_seconds": result.duration_seconds,
                "exit_code": result.exit_code,
                "attempt": stage.attempt,
                "log_file_path": result.log_file_path,
            }
            if registration_error is not None:
                event_details["error_code"] = registration_error.error_code
                event_details["error_summary"] = registration_error.error_summary
            event = AuditEvent(
                event_id=str(self._uuid_generator.generate()),
                job_id=result.job_id,
                event_type="STAGE_COMPLETED" if stage_completed else "STAGE_FAILED",
                correlation_id=(
                    str(result.correlation_id)
                    if getattr(result, "correlation_id", None)
                    else str(self._uuid_generator.generate())
                ),
                client_id=result.job_id,  # Using job_id as client_id placeholder
                timestamp=datetime.now(timezone.utc),
                details=event_details,
            )
            self._audit_repo.save(event)

            # Commit audit event if using SQL
            if hasattr(self._audit_repo, 'session'):
                self._audit_repo.session.commit()

            log_secure_info(
                "info",
                f"Result processed for job {result.job_id}, stage {result.stage_name}",
                result.request_id,
            )

        except Exception as exc:  # pylint: disable=broad-except
            log_secure_info(
                "error",
                f"Error handling result: job_id={result.job_id}, error={exc}",
                job_id=str(result.job_id),
                exc_info=True,
            )

    def _handle_job_stage_failure(
        self, result: PlaybookResult, error_code: str, error_summary: str
    ) -> None:
        """Transition the job to FAILED after one of its stages failed."""
        JobStateHelper.handle_stage_failure(
            job_repo=self._job_repo,
            audit_repo=self._audit_repo,
            uuid_generator=self._uuid_generator,
            job_id=JobId(result.job_id),
            stage_name=result.stage_name,
            error_code=error_code,
            error_summary=error_summary,
            correlation_id=(
                str(result.correlation_id)
                if getattr(result, "correlation_id", None)
                else str(self._uuid_generator.generate())
            ),
            client_id=str(result.job_id),
        )

    # ------------------------------------------------------------------
    # S1-4: Build-image completion — ImageGroup/Image creation
    # ------------------------------------------------------------------

    @staticmethod
    def _is_build_image_stage(stage_name: str) -> bool:
        """Check if the stage is the build-image stage."""
        return stage_name == StageType.BUILD_IMAGE.value

    def _emit_dictionary_hit_events(self, result: PlaybookResult) -> None:
        """Persist one audit event for each catalog image reused by hash."""
        for hit in result.dictionary_hits or []:
            functional_group = hit.get("functional_group", "")
            image_group_id = hit.get("image_group_id", "")
            if not functional_group or not image_group_id:
                continue
            event = AuditEvent(
                event_id=str(self._uuid_generator.generate()),
                job_id=result.job_id,
                event_type="DICTIONARY_HIT",
                correlation_id=(
                    str(result.correlation_id)
                    if result.correlation_id
                    else str(self._uuid_generator.generate())
                ),
                client_id=result.job_id,
                timestamp=datetime.now(timezone.utc),
                details={
                    "stage_name": result.stage_name,
                    "functional_group": functional_group,
                    "image_group_id": image_group_id,
                },
            )
            self._audit_repo.save(event)

    def _on_build_image_success(self, result: PlaybookResult) -> None:
        """Create ImageGroup (BUILT) and Image records on build-image success.

        Loads catalog metadata persisted by the parse-catalog stage,
        creates the ImageGroup with status BUILT, and inserts Image records
        for each constituent role.

        Args:
            result: Playbook execution result from NFS queue.

        Raises:
            ImageRegistrationError: If the catalog metadata cannot be loaded
                or the ImageGroup/Image records cannot be persisted. The
                caller must fail the build-image stage.
        """
        if self._image_group_repo is None or self._image_repo is None:
            log_secure_info(
                "warning",
                f"ImageGroup/Image repos not available; skipping "
                f"ImageGroup creation for job={result.job_id}",
                job_id=str(result.job_id),
            )
            return

        try:
            self._register_build_image(result)
        except ImageRegistrationError:
            self._rollback_registration_sessions()
            raise
        except Exception as exc:  # pylint: disable=broad-except
            self._rollback_registration_sessions()
            log_secure_info(
                "error",
                f"Failed to create ImageGroup/Images for job={result.job_id}: {exc}",
                job_id=str(result.job_id),
                exc_info=True,
            )
            raise ImageRegistrationError(
                IMAGE_GROUP_REGISTRATION_FAILED,
                f"Failed to register the ImageGroup and Images for job "
                f"{result.job_id}: {exc}. {_NEW_JOB_HINT}",
            ) from exc

    def _rollback_registration_sessions(self) -> None:
        """Roll back the poller's registration session(s) after a failure.

        Keeps the shared session usable for the next result.
        """
        seen = set()
        for repo in (
            self._image_group_repo,
            self._image_repo,
            self._artifact_metadata_repo,
        ):
            session = getattr(repo, "session", None)
            if not hasattr(session, "rollback") or id(session) in seen:
                continue
            seen.add(id(session))
            try:
                session.rollback()
            except Exception as exc:  # pylint: disable=broad-except
                log_secure_info(
                    "error",
                    f"Failed to roll back the result poller session: {exc}",
                )

    def _image_group_registered_for_job(self, image_group_id: str, job_id) -> bool:
        """Return True if the ImageGroup already exists for this same job."""
        try:
            existing = self._image_group_repo.find_by_id(
                ImageGroupId(image_group_id)
            )
        except Exception as exc:  # pylint: disable=broad-except
            log_secure_info(
                "error",
                f"Failed to look up existing ImageGroup '{image_group_id}': {exc}",
                job_id=str(job_id),
            )
            return False
        return existing is not None and str(existing.job_id) == str(job_id)

    def _register_build_image(self, result: PlaybookResult) -> None:
        """Build and persist the ImageGroup and Images for a build-image result.

        Raises:
            ImageRegistrationError: If metadata is unavailable or the
                ImageGroup conflicts with a record owned by another job.
        """
        catalog_metadata = self._load_catalog_metadata(result.job_id)

        image_group_id = _resolve_catalog_image_group_id(
            catalog_metadata
        )
        role_images = catalog_metadata.get("role_images", {})

        oci_names = self._read_build_status_oci(result.job_id, image_group_id, catalog_metadata)

        # Create ImageGroup entity
        now = datetime.now(timezone.utc)
        image_group = ImageGroup(
            id=ImageGroupId(image_group_id),
            job_id=JobId(str(result.job_id)),
            status=ImageGroupStatus.BUILT,
            images=[],
            created_at=now,
            updated_at=now,
        )
        _apply_catalog_metadata(image_group, catalog_metadata)

        # Catalog artifacts are named with the composite image-group ID.
        # Legacy builds used the Job ID, so use it only as a fallback.
        # The CleanUp API uses ``images.image_name`` verbatim
        # with ``s3cmd del --recursive --force``.
        bucket_uri = os.environ.get(
            "CLEANUP_S3_BUCKET", DEFAULT_S3_BUCKET_URI
        )

        metadata_has_catalog_identity = bool(
            catalog_metadata.get("composite_image_group_id")
            or catalog_metadata.get("catalog_version")
            or catalog_metadata.get("version")
        )
        primary_identity = (
            image_group_id
            if metadata_has_catalog_identity
            else str(result.job_id)
        )

        log_secure_info(
            "info",
            f"Discovering S3 paths for ImageGroup {image_group_id} "
            f"with artifact_identity={primary_identity}, roles: "
            f"{list(role_images.keys())}",
            job_id=str(result.job_id),
        )

        role_to_paths = _discover_s3_image_paths(
            bucket_uri,
            primary_identity,
            list(role_images.keys()),
        )

        missing_roles = [
            role_name
            for role_name in role_images
            if not role_to_paths.get(role_name)
        ]
        if missing_roles and primary_identity != str(result.job_id):
            legacy_paths = _discover_s3_image_paths(
                bucket_uri,
                str(result.job_id),
                missing_roles,
            )
            _merge_discovered_paths(
                role_to_paths, legacy_paths, missing_roles
            )

        # Dictionary hits deliberately reuse artifacts from an older
        # image group. Resolve those roles against the owning group ID,
        # not the current catalog ID or Job ID.
        dictionary_hits = result.dictionary_hits or []
        for hit in dictionary_hits:
            role_name = hit.get("functional_group", "")
            source_image_group_id = hit.get("image_group_id", "")
            if role_name not in role_images or not source_image_group_id:
                continue
            reused_paths = _discover_s3_image_paths(
                bucket_uri,
                source_image_group_id,
                [role_name],
            )
            _merge_discovered_paths(
                role_to_paths, reused_paths, [role_name]
            )

        # Create Image entities for each role with discovered S3
        # paths (semicolon-delimited).
        # The DB has a unique constraint on (image_group_id, role), so
        # we store all S3 directory paths for a role in a single
        # image_name field.  Cleanup splits on ";" and deletes each.
        images = []
        for role_name in role_images:
            paths = role_to_paths.get(role_name, [])
            combined_path = ";".join(paths) if paths else ""
            image = Image(
                id=str(uuid.uuid4()),
                image_group_id=image_group_id,
                role=role_name,
                image_name=combined_path,
                oci_image_name=oci_names.names.get(role_name),
                created_at=now,
            )
            images.append(image)

        image_group.images = images

        # Persist: ImageGroup first, then Images.
        # In ProdContainer each repo may hold a different DB session
        # (Factory-created via providers.Factory(SessionLocal)).
        # The images table has a FK to image_groups, so the ImageGroup
        # row must be flushed (visible within transaction) before the
        # Image INSERT can satisfy the FK constraint.
        # We use flush() instead of commit() to keep the transaction atomic.
        try:
            self._image_group_repo.save(image_group)
            # Flush to make ImageGroup visible within transaction for FK constraint
            if hasattr(self._image_group_repo, 'session'):
                self._image_group_repo.session.flush()

            self._image_repo.save_batch(images)
            # Commit only after both operations succeed
            if hasattr(self._image_repo, 'session'):
                self._image_repo.session.commit()
        except IntegrityError as integrity_exc:
            self._rollback_registration_sessions()
            # A re-delivered result for the same job finds its own
            # ImageGroup already registered: treat that as success.
            if self._image_group_registered_for_job(image_group_id, result.job_id):
                log_secure_info(
                    "info",
                    f"ImageGroup '{image_group_id}' is already registered for "
                    f"job={result.job_id}; treating build-image registration "
                    f"as complete.",
                    job_id=str(result.job_id),
                )
                return
            log_secure_info(
                "error",
                f"IntegrityError creating ImageGroup '{image_group_id}' "
                f"for job={result.job_id}: {integrity_exc.orig}",
                job_id=str(result.job_id),
            )
            raise ImageRegistrationError(
                IMAGE_GROUP_REGISTRATION_FAILED,
                f"ImageGroup '{image_group_id}' could not be registered for job "
                f"{result.job_id} because it conflicts with an existing record "
                f"(for example, the same catalog Identifier and Version "
                f"registered by another job). {_NEW_JOB_HINT}",
            ) from integrity_exc

        log_secure_info(
            "info",
            f"Build-image SUCCESS for job={result.job_id}. Created ImageGroup "
            f"'{image_group_id}' with {len(images)} images (status=BUILT).",
            job_id=str(result.job_id),
        )

    @staticmethod
    def _read_build_status_oci(job_id, image_group_id: str, catalog_metadata: dict) -> BuildStatusOci:
        """Read the OCI image names of a catalog run from its composite-id build_status.yml.

        Config-mode runs have no composite-id file and skip the read.

        Args:
            job_id: Job identifier, for log correlation.
            image_group_id: Composite image group id, which names the output directory.
            catalog_metadata: Catalog metadata of the job.

        Returns:
            The OCI image names; empty for a config-mode run.

        Raises:
            ImageRegistrationError: ``BUILD_STATUS_MISSING`` when the file is missing,
                unreadable, invalid or does not report ``overall_status`` success.
        """
        if not (
            catalog_metadata.get("composite_image_group_id")
            or catalog_metadata.get("catalog_version")
            or catalog_metadata.get("version")
        ):
            return BuildStatusOci()
        try:
            oci_names = read_oci_names(image_group_id)
        except BuildStatusError as exc:
            raise ImageRegistrationError(
                BUILD_STATUS_MISSING,
                f"The build_status.yml of image group '{image_group_id}' for job {job_id} "
                f"cannot be used: {exc} {_NEW_JOB_HINT}",
            ) from exc
        for warning in oci_names.warnings:
            log_secure_info(
                "warning",
                f"No OCI image name for {warning}; oci_image_name stays null.",
                job_id=str(job_id),
            )
        return oci_names

    def _load_catalog_metadata(self, job_id) -> dict:
        """Load catalog metadata artifact persisted by parse-catalog stage.

        Retrieves the catalog-metadata artifact from the artifact store
        to get image_group_id and role-to-image mappings.

        In Omnia 2.3+, catalog metadata is stored by the parse-catalog stage
        which validates the catalog and extracts image_group_id, roles, etc.

        The metadata is required to register the build-image output, so every
        failure is raised with a specific error code instead of returning None.

        Args:
            job_id: Job identifier.

        Returns:
            Dict with image_group_id, roles, role_images.

        Raises:
            ImageRegistrationError: ``CATALOG_METADATA_MISSING`` when the
                database record or the artifact file does not exist,
                ``CATALOG_METADATA_INVALID`` when the content cannot be used,
                ``IMAGE_GROUP_REGISTRATION_FAILED`` when the lookup or read
                itself fails.
        """
        if self._artifact_metadata_repo is None or self._artifact_store is None:
            raise ImageRegistrationError(
                IMAGE_GROUP_REGISTRATION_FAILED,
                f"Catalog metadata for job {job_id} cannot be loaded because "
                f"the artifact store is not configured for the result poller. "
                f"{_NEW_JOB_HINT}",
            )

        try:
            record = self._artifact_metadata_repo.find_by_job_stage_and_label(
                job_id=job_id,
                stage_name=StageName("parse-catalog"),
                label="catalog-metadata",
            )
        except Exception as exc:  # pylint: disable=broad-except
            raise ImageRegistrationError(
                IMAGE_GROUP_REGISTRATION_FAILED,
                f"Failed to look up the catalog-metadata record for job "
                f"{job_id}: {exc}. {_NEW_JOB_HINT}",
            ) from exc

        if record is None:
            raise ImageRegistrationError(
                CATALOG_METADATA_MISSING,
                f"No catalog-metadata record exists in the database for job "
                f"{job_id} (parse-catalog stage). {_NEW_JOB_HINT}",
            )

        key = record.artifact_ref.key
        key_text = getattr(key, "value", key)
        missing_file_summary = (
            f"The catalog-metadata file '{key_text}' for job {job_id} is "
            f"referenced in the database but was not found in the artifact "
            f"store. The BuildStream artifacts may have been deleted while "
            f"PostgreSQL was retained. {_NEW_JOB_HINT}"
        )
        try:
            raw = self._artifact_store.retrieve(key, ArtifactKind.FILE)
        except ArtifactNotFoundError as exc:
            raise ImageRegistrationError(
                CATALOG_METADATA_MISSING, missing_file_summary
            ) from exc
        except Exception as exc:  # pylint: disable=broad-except
            raise ImageRegistrationError(
                IMAGE_GROUP_REGISTRATION_FAILED,
                f"Failed to read the catalog-metadata file '{key_text}' for job "
                f"{job_id}: {exc}. {_NEW_JOB_HINT}",
            ) from exc

        if raw is None:
            raise ImageRegistrationError(
                CATALOG_METADATA_MISSING, missing_file_summary
            )

        try:
            metadata = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise ImageRegistrationError(
                CATALOG_METADATA_INVALID,
                f"The catalog-metadata file '{key_text}' for job {job_id} is "
                f"not valid JSON: {exc}. {_NEW_JOB_HINT}",
            ) from exc

        if (
            not isinstance(metadata, dict)
            or not (
                metadata.get("composite_image_group_id")
                or metadata.get("image_group_id")
            )
            or not isinstance(metadata.get("role_images", {}), dict)
        ):
            raise ImageRegistrationError(
                CATALOG_METADATA_INVALID,
                f"The catalog-metadata file '{key_text}' for job {job_id} does "
                f"not contain a valid image_group_id and role_images mapping. "
                f"{_NEW_JOB_HINT}",
            )
        return metadata

    # ------------------------------------------------------------------
    # S1-6: Deploy completion — ImageGroup status transitions
    # ------------------------------------------------------------------

    def _on_deploy_success(self, result: PlaybookResult) -> None:
        """Transition ImageGroup from DEPLOYING to DEPLOYED on deploy success."""
        if self._image_group_repo is None:
            log_secure_info(
                "warning",
                f"ImageGroup repo not available; skipping deploy status "
                f"update for job={result.job_id}",
                job_id=str(result.job_id),
            )
            return

        try:
            image_group = self._image_group_repo.find_by_job_id(
                JobId(str(result.job_id))
            )
            if image_group is None:
                log_secure_info(
                    "error",
                    f"Deploy callback: No ImageGroup found for job={result.job_id}.",
                    job_id=str(result.job_id),
                )
                return

            self._image_group_repo.update_status(
                image_group_id=image_group.id,
                new_status=ImageGroupStatus.DEPLOYED,
            )

            # ER-BSM-002 Story 4: Increment deploy_count for retention safety
            self._image_group_repo.increment_deploy_count(
                image_group_id=image_group.id,
            )

            if hasattr(self._image_group_repo, 'session'):
                self._image_group_repo.session.commit()

            log_secure_info(
                "info",
                f"Deploy SUCCESS for job={result.job_id}. "
                f"ImageGroup '{image_group.id}' -> DEPLOYED "
                f"(deploy_count incremented).",
                job_id=str(result.job_id),
            )
        except Exception as exc:  # pylint: disable=broad-except
            log_secure_info(
                "error",
                "Failed to update ImageGroup status on deploy "
                f"success for job={result.job_id}: {exc}",
                job_id=str(result.job_id),
                exc_info=True,
            )

    # ------------------------------------------------------------------
    # CleanUp Job: finalize ImageGroup/Job once the cleanup playbook
    # (image_build_manager.yml --tags cleanup_images) reports back.
    # ------------------------------------------------------------------

    def _on_cleanup_result(self, result: PlaybookResult) -> None:
        """Finalize a hard-delete cleanup once the playbook reports back.

        CleanupJobUseCase submits the cleanup playbook and immediately
        moves the ImageGroup to the non-terminal ``CLEANING`` state
        (see orchestrator.cleanup.use_cases.cleanup_job). This callback
        performs the actual ``CLEANING`` -> ``CLEANED`` transition (and
        Job tombstoning) only once the playbook confirms the S3/registry
        images were actually deleted.

        Args:
            result: Playbook execution result from NFS queue.
        """
        log_secure_info(
            "info" if result.log_file_path else "warning",
            f"Stage log: job_id={result.job_id}, stage=cleanup, "
            f"status={result.status}, "
            f"log_file={result.log_file_path or 'N/A (not reported by watcher)'}",
            job_id=str(result.job_id),
        )

        if self._image_group_repo is None:
            log_secure_info(
                "warning",
                f"Cleanup result: no image_group_repo configured; cannot "
                f"finalize job_id={result.job_id}",
                job_id=str(result.job_id),
            )
            return

        try:
            image_group = self._image_group_repo.find_by_job_id(
                JobId(result.job_id)
            )
        except Exception as exc:  # pylint: disable=broad-except
            log_secure_info(
                "error",
                f"Cleanup result: failed to look up ImageGroup for "
                f"job_id={result.job_id}: {exc}",
                job_id=str(result.job_id),
                exc_info=True,
            )
            return

        if image_group is None:
            log_secure_info(
                "warning",
                f"Cleanup result: no ImageGroup found for "
                f"job_id={result.job_id}; nothing to finalize",
                job_id=str(result.job_id),
            )
            return

        current_status = (
            image_group.status.value
            if hasattr(image_group.status, "value")
            else str(image_group.status)
        )
        if current_status != ImageGroupStatus.CLEANING.value:
            log_secure_info(
                "info",
                f"Cleanup result: ImageGroup for job_id={result.job_id} is "
                f"in status={current_status} (not CLEANING); skipping "
                f"(already finalized or handled elsewhere)",
                job_id=str(result.job_id),
            )
            return

        if result.status == "success":
            self._retire_cleaned_job(result.job_id)
            self._image_group_repo.update_status(
                image_group_id=image_group.id,
                new_status=ImageGroupStatus.CLEANED,
            )
            log_secure_info(
                "info",
                f"Cleanup completed: job_id={result.job_id} finalized to "
                f"CLEANED (image_group={image_group.id})",
                job_id=str(result.job_id),
            )
            event_type = "JOB_CLEANED"
        else:
            # Transition to CLEANUP_FAILED (terminal state) since the playbook failed.
            # This prevents indefinite polling and allows the user to see the failure.
            # Manual intervention or registry configuration fix is required to retry.
            self._image_group_repo.update_status(
                image_group_id=image_group.id,
                new_status=ImageGroupStatus.CLEANUP_FAILED,
            )
            log_secure_info(
                "warning",
                f"Cleanup playbook failed for job_id={result.job_id}: "
                f"error_code={result.error_code}, "
                f"error_summary={result.error_summary}. ImageGroup transitioned "
                f"to CLEANUP_FAILED (terminal state). Manual intervention required.",
                job_id=str(result.job_id),
            )
            event_type = "JOB_CLEANUP_FAILED"

        if hasattr(self._image_group_repo, "session"):
            try:
                self._image_group_repo.session.commit()
            except Exception:  # pylint: disable=broad-except
                # nosec B110 - Best-effort commit, failure is logged separately
                pass

        try:
            event = AuditEvent(
                event_id=str(self._uuid_generator.generate()),
                job_id=result.job_id,
                event_type=event_type,
                correlation_id=(
                    str(result.correlation_id)
                    if getattr(result, "correlation_id", None)
                    else str(self._uuid_generator.generate())
                ),
                client_id=result.job_id,
                timestamp=datetime.now(timezone.utc),
                details={
                    "image_group_id": str(image_group.id),
                    "status": result.status,
                    "error_code": result.error_code,
                    "error_summary": result.error_summary,
                    "log_file_path": result.log_file_path,
                },
            )
            self._audit_repo.save(event)
            if hasattr(self._audit_repo, "session"):
                self._audit_repo.session.commit()
        except Exception:  # pylint: disable=broad-except
            log_secure_info(
                "warning",
                f"Failed to record cleanup-result audit event for "
                f"job_id={result.job_id}",
                job_id=str(result.job_id),
            )

    def _retire_cleaned_job(self, job_id) -> None:
        """Cancel and tombstone the cleaned job before its group is CLEANED.

        A failure is re-raised so the result stays in the queue and is retried
        while the ImageGroup is still ``CLEANING``.
        """
        try:
            job = self._job_repo.find_by_id(JobId(job_id))
            if job is not None:
                JobStateHelper.retire_cleaned_job(self._job_repo, job)
        except Exception as exc:
            if getattr(self._job_repo, "session", None):
                self._job_repo.session.rollback()
            log_secure_info(
                "error",
                f"Cleanup result: failed to cancel and tombstone job "
                f"job_id={job_id}; the result will be retried: {exc}",
                job_id=str(job_id),
            )
            raise

    # ------------------------------------------------------------------
    # S12: Restart completion — persist node_results.json as artifact
    # ------------------------------------------------------------------

    def _on_restart_completed(self, result: PlaybookResult) -> None:
        """Store node_results.json and failed_nodes.json as artifacts on restart completion.

        Both files are created by the BuildStream post-PXE playbook. This
        method reads them from NFS and stores them in ArtifactStore
        so they can be downloaded via the API by GitLab CI.

        Args:
            result: Playbook execution result from NFS queue.
        """
        if self._artifact_store is None or self._artifact_metadata_repo is None:
            log_secure_info(
                "warning",
                f"Artifact store/metadata repo not available; skipping "
                f"artifact persistence for job={result.job_id}",
                job_id=str(result.job_id),
            )
            return

        # The result file only signals that node results exist; the path it
        # reports is not trusted and is never opened.
        if not result.node_results_file_path:
            log_secure_info(
                "info",
                f"No node_results_file_path in restart result for "
                f"job={result.job_id}; nothing to persist",
                job_id=str(result.job_id),
            )
            return

        try:
            path = _job_artifact_file(str(result.job_id), "node_results.json")
            if path is None:
                log_secure_info(
                    "warning",
                    f"node_results.json missing or not acceptable in the "
                    f"artifacts directory for job={result.job_id}",
                    job_id=str(result.job_id),
                )
                return

            raw = path.read_bytes()

            # Validate JSON
            json.JSONDecoder().decode(raw.decode("utf-8"))

            # Store node_results.json in artifact store
            hint = StoreHint(
                namespace=str(result.job_id),
                label="node-results",
                tags={"job_id": str(result.job_id), "stage": "restart"},
            )
            artifact_ref = self._artifact_store.store(
                hint=hint,
                kind=ArtifactKind.FILE,
                content=raw,
                content_type="application/json",
            )

            record = ArtifactRecord(
                id=str(self._uuid_generator.generate()),
                job_id=JobId(str(result.job_id)),
                stage_name=StageName("restart"),
                label="node-results",
                artifact_ref=artifact_ref,
                kind=ArtifactKind.FILE,
                content_type="application/json",
            )
            self._artifact_metadata_repo.save(record)
            self._commit_artifact_metadata()

            log_secure_info(
                "info",
                f"Restart node_results persisted as artifact for "
                f"job={result.job_id} (size={len(raw)} bytes)",
                job_id=str(result.job_id),
            )

            # Store failed_nodes.json (written by the playbook alongside node_results.json)
            failed_nodes_file = _job_artifact_file(
                str(result.job_id), "failed_nodes.json"
            )
            if failed_nodes_file is not None:
                failed_raw = failed_nodes_file.read_bytes()

                # Validate JSON
                failed_data = json.JSONDecoder().decode(failed_raw.decode("utf-8"))

                failed_hint = StoreHint(
                    namespace=str(result.job_id),
                    label="failed-nodes",
                    tags={"job_id": str(result.job_id), "stage": "restart"},
                )
                failed_artifact_ref = self._artifact_store.store(
                    hint=failed_hint,
                    kind=ArtifactKind.FILE,
                    content=failed_raw,
                    content_type="application/json",
                )

                failed_record = ArtifactRecord(
                    id=str(self._uuid_generator.generate()),
                    job_id=JobId(str(result.job_id)),
                    stage_name=StageName("restart"),
                    label="failed-nodes",
                    artifact_ref=failed_artifact_ref,
                    kind=ArtifactKind.FILE,
                    content_type="application/json",
                )
                self._artifact_metadata_repo.save(failed_record)
                self._commit_artifact_metadata()

                log_secure_info(
                    "info",
                    f"Stored failed_nodes.json as artifact for job={result.job_id} "
                    f"({failed_data.get('failure_count', 0)} failed of "
                    f"{failed_data.get('total_nodes', 0)} total)",
                    job_id=str(result.job_id),
                )
            else:
                log_secure_info(
                    "info",
                    f"No failed_nodes.json found alongside node_results for "
                    f"job={result.job_id}; playbook may not have written it",
                    job_id=str(result.job_id),
                )

        except json.JSONDecodeError as jde:
            log_secure_info(
                "error",
                f"JSON artifact is not valid for "
                f"job={result.job_id}: {jde}",
                job_id=str(result.job_id),
            )
        except Exception as exc:  # pylint: disable=broad-except
            log_secure_info(
                "error",
                f"Failed to persist restart artifacts for "
                f"job={result.job_id}: {exc}",
                job_id=str(result.job_id),
                exc_info=True,
            )
            self._rollback_artifact_metadata()

    def _commit_artifact_metadata(self) -> None:
        """Commit the artifact metadata session.

        ``save()`` only adds the row, and this session is shared with the
        image-group repositories. Without a commit the rows stay pending until
        an unrelated result commits the session, so the artifact API answers
        404 for artifacts the poller has already stored.
        """
        session = getattr(self._artifact_metadata_repo, "session", None)
        if session is not None:
            session.commit()

    def _rollback_artifact_metadata(self) -> None:
        """Best-effort rollback so a failed commit does not poison the shared session."""
        session = getattr(self._artifact_metadata_repo, "session", None)
        if session is not None:
            try:
                session.rollback()
            except Exception:  # pylint: disable=broad-except
                pass  # nosec B110 - best-effort rollback

    def _build_validate_result_detail(
        self, result: PlaybookResult, outcome: str
    ) -> dict:
        """Build result_detail JSONB for validate stage per spec §9.3."""
        artifact_dir = result.artifact_dir or ""
        detail = {
            "outcome": outcome,
            "exit_code": result.exit_code,
            "test_summary": result.test_summary
            or {
                "total": 0,
                "passed": 0,
                "failed": 0,
                "skipped": 0,
                "errors": 0,
            },
            "duration_seconds": result.duration_seconds,
            "artifact_dir": artifact_dir,
            "log_path": (
                str(Path(artifact_dir) / "validate_output.log")
                if artifact_dir
                else ""
            ),
            "report_path": (
                str(Path(artifact_dir) / "test_report.json")
                if artifact_dir
                else ""
            ),
            "correlation_id": str(result.request_id),
        }
        if outcome == "FAILED":
            detail["error_message"] = (
                result.error_summary
                or f"Test validation exited with code {result.exit_code}"
            )
        return detail

    def _on_validate_success(self, result: PlaybookResult) -> None:
        """Transition ImageGroup to PASSED on validate success."""
        if self._image_group_repo is None:
            log_secure_info(
                "warning",
                f"ImageGroup repo not available; skipping validate status "
                f"update for job={result.job_id}",
                job_id=str(result.job_id),
            )
            return

        try:
            image_group = self._image_group_repo.find_by_job_id(
                JobId(str(result.job_id))
            )
            if image_group is None:
                log_secure_info(
                    "warning",
                    f"Validate success: No ImageGroup found for job={result.job_id}",
                    job_id=str(result.job_id),
                )
                return

            self._image_group_repo.update_status(
                image_group_id=image_group.id,
                new_status=ImageGroupStatus.PASSED,
            )
            if hasattr(self._image_group_repo, 'session'):
                self._image_group_repo.session.commit()

            log_secure_info(
                "info",
                f"Validate SUCCESS for job={result.job_id}. "
                f"ImageGroup '{image_group.id}' -> PASSED. "
                f"test_summary={result.test_summary}",
                job_id=str(result.job_id),
            )
        except Exception as exc:  # pylint: disable=broad-except
            log_secure_info(
                "error",
                f"Failed to update ImageGroup to PASSED for job={result.job_id}: {exc}",
                job_id=str(result.job_id),
                exc_info=True,
            )

    def _on_validate_failure(self, result: PlaybookResult) -> None:
        """Transition ImageGroup to FAILED on validate failure."""
        if self._image_group_repo is None:
            log_secure_info(
                "warning",
                f"ImageGroup repo not available; skipping validate failure "
                f"update for job={result.job_id}",
                job_id=str(result.job_id),
            )
            return

        try:
            image_group = self._image_group_repo.find_by_job_id(
                JobId(str(result.job_id))
            )
            if image_group is None:
                log_secure_info(
                    "warning",
                    f"Validate failure: No ImageGroup found for job={result.job_id}",
                    job_id=str(result.job_id),
                )
                return

            self._image_group_repo.update_status(
                image_group_id=image_group.id,
                new_status=ImageGroupStatus.FAILED,
            )
            if hasattr(self._image_group_repo, 'session'):
                self._image_group_repo.session.commit()

            log_secure_info(
                "warning",
                f"Validate FAILED for job={result.job_id}. "
                f"ImageGroup '{image_group.id}' -> FAILED. "
                f"exit_code={result.exit_code}, error={result.error_summary}",
                job_id=str(result.job_id),
            )
        except Exception as exc:  # pylint: disable=broad-except
            log_secure_info(
                "error",
                f"Failed to update ImageGroup to FAILED for job={result.job_id}: {exc}",
                job_id=str(result.job_id),
                exc_info=True,
            )


