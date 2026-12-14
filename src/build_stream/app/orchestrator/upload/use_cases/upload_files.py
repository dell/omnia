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

"""Upload files use case implementation."""

import hashlib
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import List

from api.logging_utils import log_secure_info
from common.config import BuildStreamConfig, load_config
from core.artifacts.entities import ArtifactRecord
from core.artifacts.exceptions import ArtifactAlreadyExistsError
from core.artifacts.interfaces import ArtifactMetadataRepository, ArtifactStore
from core.artifacts.value_objects import ArtifactKind, StoreHint
from core.jobs.repositories import JobRepository, StageRepository, AuditEventRepository
from core.jobs.exceptions import JobNotFoundError, TerminalStateViolationError, StageNotFoundError
from core.jobs.value_objects import StageName, StageType, StageState
from core.jobs.entities import AuditEvent
from infra.id_generator import UUIDGenerator

from orchestrator.upload.commands.upload_files import UploadFilesCommand
from orchestrator.upload.results.upload_files import (
    UploadFilesResult,
    UploadedFileInfo,
    FileChangeStatus,
    UploadSummary,
)
from orchestrator.upload.exceptions import InvalidFilenameError, FileSizeExceededError


# Base data path and project name — read from environment (sourced from omnia.env).
# Every derived path below uses these instead of hardcoding /opt/omnia.
_OMNIA_DATA_PATH = os.getenv("OMNIA_DATA_PATH", "/opt/omnia")
_raw_project = os.getenv("OMNIA_PROJECT_NAME", "project_default")
if (
    not _raw_project
    or _raw_project in ('.', '..')
    or os.path.basename(_raw_project) != _raw_project
    or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,254}', _raw_project)
):
    log_secure_info("warning", "Invalid OMNIA_PROJECT_NAME; using project_default")
    _raw_project = "project_default"
_OMNIA_PROJECT_NAME = _raw_project

# Directory for uploaded files that belong to no domain. It is inside the build_stream
# domain, in the API runtime data, so no folder is created next to the domain folders.
DEFAULT_PLAYBOOK_INPUT_DIR = os.path.join(
    _OMNIA_DATA_PATH, "build_stream", "build_stream_root", "input", _OMNIA_PROJECT_NAME, ""
)

# Restart state directory where the playbook reads failed_nodes.json for retry logic.
# Derived from NFS_ARTIFACT_BASE (set in container env) or OMNIA_DATA_PATH.
RESTART_STATE_DIR = os.path.join(
    os.getenv("NFS_ARTIFACT_BASE", os.path.join(_OMNIA_DATA_PATH, "build_stream", "build_stream_root")),
    "restart_state",
)

# System-wide Omnia environment file path
OMNIA_ENV_SYSTEM_PATH = "/etc/omnia/omnia.env"

# Catalog directory (OMNIA_DATA_PATH/catalog/)
CATALOG_DIR = os.path.join(_OMNIA_DATA_PATH, "catalog")

# Domain-segregated input directories
# Each domain's playbook reads from: <OMNIA_DATA_PATH>/<domain>/input/<project>/
DOMAIN_INPUT_DIRS = {
    "repo_manager": os.path.join(
        _OMNIA_DATA_PATH, "repo_manager", "input", _OMNIA_PROJECT_NAME
    ),
    "image_build_manager": os.path.join(
        _OMNIA_DATA_PATH, "image_build_manager", "input", _OMNIA_PROJECT_NAME
    ),
    "orchestrator": os.path.join(
        _OMNIA_DATA_PATH, "orchestrator", "input", _OMNIA_PROJECT_NAME
    ),
}

# Maps each config file to its owning domain.
# Files not listed here use the legacy flat DEFAULT_PLAYBOOK_INPUT_DIR.
DOMAIN_FILE_ROUTING = {
    # repo_manager domain
    "repo_manager_config.yml": "repo_manager",
    "repo_manager_endpoint_config.yml": "repo_manager",
    # image_build_manager domain
    "image_build_config.yml": "image_build_manager",
    "package_groups.yml": "image_build_manager",
    # orchestrator domain
    "orchestrator_config.yml": "orchestrator",
    "additional_cloud_init.yml": "orchestrator",
    "omnia_config.yml": "orchestrator",
    "network_spec.yml": "orchestrator",
    "security_config.yml": "orchestrator",
    "storage_config.yml": "orchestrator",
    "pxe_mapping_file.csv": "orchestrator",
    "set_pxe_boot_config.yml": "orchestrator",
}

# Whitelist of allowed configuration files
ALLOWED_CONFIG_FILES = {
    # Legacy / shared files
    "local_repo_config.yml",
    "provision_config.yml",
    "telemetry_config.yml",
    "telemetry_storage_config.yml",
    "build_stream_config.yml",
    "failed_nodes.json",
    "catalog_rhel.json",
    "omnia.env",
    # repo_manager domain
    "repo_manager_config.yml",
    "repo_manager_endpoint_config.yml",
    # image_build_manager domain
    "image_build_config.yml",
    "package_groups.yml",
    # orchestrator domain
    "orchestrator_config.yml",
    "additional_cloud_init.yml",
    "omnia_config.yml",
    "network_spec.yml",
    "security_config.yml",
    "storage_config.yml",
    "pxe_mapping_file.csv",
    "set_pxe_boot_config.yml",
}


class UploadFilesUseCase:
    """Use case for uploading configuration files to a job.

    This use case implements the multi-destination storage strategy:
    1. Immutable storage in ArtifactStore (for audit trail)
    2. Job-scoped NFS directory (for job-specific context)
    3. Shared input directory (for playbook consumption)

    Change detection is performed via SHA-256 hash comparison to optimize
    storage operations and provide accurate change status to clients.
    """

    def __init__(
        self,
        job_repository: JobRepository,
        stage_repository: StageRepository,
        audit_repository: AuditEventRepository,
        artifact_store: ArtifactStore,
        artifact_metadata_repo: ArtifactMetadataRepository,
        uuid_generator: UUIDGenerator,
        config: BuildStreamConfig,
    ):
        """Initialize use case with dependencies.

        Args:
            job_repository: Repository for job entities.
            stage_repository: Repository for stage entities.
            audit_repository: Repository for audit events.
            artifact_store: Store for immutable artifacts.
            artifact_metadata_repo: Repository for artifact metadata.
            uuid_generator: UUID generator for events.
            config: BuildStream configuration.
        """
        self._job_repo = job_repository
        self._stage_repo = stage_repository
        self._audit_repo = audit_repository
        self._artifact_store = artifact_store
        self._artifact_metadata_repo = artifact_metadata_repo
        self._uuid_generator = uuid_generator
        self._config = config

    def execute(self, command: UploadFilesCommand) -> UploadFilesResult:
        """Execute upload files operation.

        Args:
            command: Upload files command.

        Returns:
            Upload result with summary and file details.

        Raises:
            JobNotFoundError: If job does not exist.
            TerminalStateViolationError: If job is in terminal state.
            InvalidFilenameError: If any filename is not in whitelist.
            FileSizeExceededError: If any file exceeds size limit.
        """
        log_secure_info('info', f"Executing upload files for job_id={command.job_id}")

        # Validate job exists, belongs to the caller and is in valid state
        self._current_job = self._validate_job(command.job_id, command.client_id)

        # Retrieve and validate upload stage
        stage = self._get_upload_stage(command.job_id)

        # Validate all files before processing (fail-fast)
        self._validate_all_files(command.files)

        # Reset stage if in a terminal state (FAILED/COMPLETED) to allow retry
        if stage.stage_state in {StageState.FAILED, StageState.COMPLETED}:
            stage.reset()
            self._stage_repo.save(stage)

        # Mark stage as started (transitions PENDING -> IN_PROGRESS)
        if stage.stage_state == StageState.PENDING:
            # Collect filenames for audit event
            filenames = [filename for filename, _ in command.files]
            self._mark_stage_started(stage, command, filenames)

        # Process each file
        uploaded_files: List[UploadedFileInfo] = []
        changed_count = 0
        unchanged_count = 0

        for filename, content in command.files:
            file_info = self._process_file(command.job_id, filename, content)
            uploaded_files.append(file_info)

            if file_info.status == FileChangeStatus.CHANGED:
                changed_count += 1
            else:
                unchanged_count += 1

        # Emit audit event for file upload
        if stage.stage_state != StageState.COMPLETED:
            # First upload: mark stage as completed
            self._mark_stage_completed(stage)

        # Always emit audit event with file details (for all uploads)
        self._emit_upload_files_audit_event(command, uploaded_files)

        # Copy software_config.json from job artifacts to shared input directory.
        # NOTE (Omnia 2.3+): the generate-input-files stage that produced this
        # file has been retired, so no stage writes it any more and this call
        # is a no-op on current pipelines. Retained only to keep pre-2.3 job
        # artifacts working; safe to drop once those are aged out.
        self._copy_software_config_from_artifacts(str(command.job_id))

        # Build result
        summary = UploadSummary(
            total_files=len(uploaded_files),
            changed_files=changed_count,
            unchanged_files=unchanged_count,
        )

        result = UploadFilesResult(
            job_id=str(command.job_id),
            upload_summary=summary,
            files=uploaded_files,
        )

        log_secure_info(
            'info',
            f"Upload completed: job_id={command.job_id}, total={summary.total_files}, changed={summary.changed_files}, unchanged={summary.unchanged_files}"
        )

        return result

    def _validate_job(self, job_id, client_id):
        """Validate job exists, is owned by the caller and is not terminal.

        A job owned by another client is reported as not found, as in the
        other stage use cases, so the response does not reveal that it exists.

        Args:
            job_id: Job identifier.
            client_id: Client identifier from the access token.

        Returns:
            Job entity.

        Raises:
            JobNotFoundError: If job does not exist or belongs to another client.
            TerminalStateViolationError: If job is in terminal state.
        """
        job = self._job_repo.find_by_id(job_id)
        if job is None or job.client_id != client_id:
            raise JobNotFoundError(f"Job not found: {job_id}")

        if job.is_cancelled():
            raise TerminalStateViolationError(
                entity_type="Job",
                entity_id=str(job_id),
                state=job.job_state.value
            )

        return job

    def _validate_all_files(self, files: List[tuple]):
        """Validate all files before processing (fail-fast).

        Args:

        Raises:
            InvalidFilenameError: If any filename is invalid.
            FileSizeExceededError: If any file exceeds size limit.
        """
        for filename, content in files:
            self._validate_filename(filename)
            self._validate_file_size(content, filename)

    def _validate_filename(self, filename: str):
        """Validate filename is in allowed whitelist.

        Args:
            filename: Filename to validate.

        Raises:
            InvalidFilenameError: If filename is not in whitelist.
        """
        if filename not in ALLOWED_CONFIG_FILES:
            raise InvalidFilenameError(
                f"Filename '{filename}' is not in allowed whitelist. "
                f"Allowed files: {sorted(ALLOWED_CONFIG_FILES)}"
            )

    def _validate_file_size(self, content: bytes, filename: str):
        """Validate file size is within limits.

        Args:
            content: File content.
            filename: Filename for error message.

        Raises:
            FileSizeExceededError: If file exceeds maximum size.
        """
        max_size = self._config.artifact_store.max_file_size_bytes
        file_size = len(content)

        if file_size > max_size:
            raise FileSizeExceededError(
                f"File '{filename}' size ({file_size} bytes) exceeds "
                f"maximum size ({max_size} bytes)"
            )

    def _process_file(
        self,
        job_id,
        filename: str,
        content: bytes,
    ) -> UploadedFileInfo:
        """Process a single file upload.

        Args:
            job_id: Job identifier.
            filename: Filename.
            content: File content.

        Returns:
            Uploaded file information.
        """
        # Compute SHA-256 digest for change detection
        current_digest = hashlib.sha256(content).hexdigest()

        # Check for previous upload
        previous_record = self._artifact_metadata_repo.find_by_job_stage_and_label(
            job_id=job_id,
            stage_name=StageName(StageType.UPLOAD.value),
            label=filename,
        )

        # Determine change status
        if previous_record and previous_record.artifact_ref.digest.value == current_digest:
            status = FileChangeStatus.UNCHANGED
            log_secure_info('debug', f"File unchanged: {filename} (digest: {current_digest[:12]})")
        else:
            status = FileChangeStatus.CHANGED
            log_secure_info('debug', f"File changed: {filename} (digest: {current_digest[:12]})")

            # Store in ArtifactStore only for changed files
            self._store_in_artifact_store(job_id, filename, content)

        # failed_nodes.json is playbook output in the artifact directory.  On
        # retry, only refresh its job-specific restart-state copy below.
        if filename != "failed_nodes.json":
            self._write_to_nfs_job_directory(job_id, filename, content)

        # Route files to their correct destinations
        if filename == "failed_nodes.json":
            # ONLY write to job-specific restart_state directory
            self._write_to_restart_state_directory(str(job_id), filename, content)
        elif filename == "catalog_rhel.json":
            # Write to catalog directory (OMNIA_DATA_PATH/catalog/)
            self._write_to_directory(Path(CATALOG_DIR), filename, content)
            log_secure_info('info', f"Catalog file written to {CATALOG_DIR}/{filename}")
        elif filename == "omnia.env":
            # Write to system-wide location (/etc/omnia/omnia.env)
            self._write_omnia_env(content)
        elif filename in DOMAIN_FILE_ROUTING:
            # Domain-segregated file — write to the owning domain's input dir
            domain = DOMAIN_FILE_ROUTING[filename]
            domain_dir = DOMAIN_INPUT_DIRS[domain]
            self._write_to_directory(Path(domain_dir), filename, content)
            log_secure_info(
                'info',
                f"Domain file written: {domain}/{filename} -> {domain_dir}/{filename}",
            )
        else:
            self._write_to_shared_input_directory(filename, content)

        return UploadedFileInfo(
            filename=filename,
            status=status,
            size_bytes=len(content),
        )

    def _store_in_artifact_store(self, job_id, filename: str, content: bytes):
        """Store file in immutable ArtifactStore and save metadata.

        Args:
            job_id: Job identifier.
            filename: Filename.
            content: File content.
        """
        hint = StoreHint(
            namespace="config-files",
            label=filename,
            tags={"job_id": str(job_id)},
        )

        try:
            artifact_ref = self._artifact_store.store(
                hint=hint,
                kind=ArtifactKind.FILE,
                content=content,
                content_type="application/octet-stream",
            )

            # Save metadata
            record = ArtifactRecord(
                id=self._generate_id(),
                job_id=job_id,
                stage_name=StageName(StageType.UPLOAD.value),
                label=filename,
                artifact_ref=artifact_ref,
                kind=ArtifactKind.FILE,
                content_type="application/octet-stream",
                tags={"filename": filename},
                created_at=None,  # Will be set by repository
            )

            self._artifact_metadata_repo.save(record)

            log_secure_info(
                'debug',
                f"Stored in ArtifactStore: {filename} (key: {artifact_ref.key})"
            )
        except ArtifactAlreadyExistsError:
            log_secure_info(
                'debug',
                f"Artifact already exists in store: {filename} (skipping storage)"
            )

    def _write_to_nfs_job_directory(self, job_id, filename: str, content: bytes):
        """Write file to job-scoped NFS directory.

        Path: ``{file_store.base_path}/{job_id}/{filename}``

        Args:
            job_id: Job identifier.
            filename: Filename.
            content: File content.
        """
        base_path = Path(self._config.file_store.base_path)
        target_dir = base_path / str(job_id)
        target_dir.mkdir(parents=True, exist_ok=True)

        target_file = target_dir / filename
        target_file.write_bytes(content)

        log_secure_info('debug', f"Wrote to NFS job directory: {target_file}")

    def _write_to_shared_input_directory(self, filename: str, content: bytes):
        """Write file to shared input directory.

        Args:
            filename: Filename.
            content: File content.
        """
        self._write_to_directory(Path(DEFAULT_PLAYBOOK_INPUT_DIR), filename, content)

    @staticmethod
    def _write_to_directory(directory: Path, filename: str, content: bytes):
        """Write file to an arbitrary directory.

        Args:
            directory: Target directory.
            filename: Filename.
            content: File content.
        """
        directory.mkdir(parents=True, exist_ok=True)
        target_file = directory / filename
        # Replace atomically instead of rewriting in place: the playbook
        # watcher keeps uploaded inputs root-owned and not group-writable, so
        # only directory access (not write access to the file) is needed.
        fd, temp_name = tempfile.mkstemp(dir=directory, prefix=f".{filename}.")
        try:
            with os.fdopen(fd, "wb") as temp_file:
                temp_file.write(content)
            os.chmod(temp_name, 0o640)
            os.replace(temp_name, target_file)
        except BaseException:
            Path(temp_name).unlink(missing_ok=True)
            raise
        log_secure_info('debug', f"Wrote to directory: {target_file}")



    def _write_to_restart_state_directory(self, job_id: str, filename: str, content: bytes):
        """Write file to job-specific restart_state directory for playbook consumption.

        The BuildStream pre-PXE playbook reads failed_nodes.json from
        ``{RESTART_STATE_DIR}/{job_id}/`` for retry filtering.
        When the GitLab pipeline uploads failed_nodes.json via PUT /upload,
        it must also land in this job-specific directory.

        This ensures:
        - New job_id = fresh start (no previous state)
        - Same job_id re-run = uses previous failed_nodes.json for retry

        Args:
            job_id: Job identifier.
            filename: Filename.
            content: File content.
        """
        restart_state_path = Path(RESTART_STATE_DIR) / job_id
        restart_state_path.mkdir(parents=True, exist_ok=True)

        target_file = restart_state_path / filename
        target_file.write_bytes(content)

        log_secure_info('debug', f"Wrote {filename} to job-specific restart_state directory: {target_file}")

    @staticmethod
    def _write_omnia_env(content: bytes):
        """Write omnia.env to the system-wide location.

        Copies the uploaded omnia.env to /etc/omnia/omnia.env so that
        services on the OIM host (playbook watcher, venv sessions) pick
        up environment variables like CATALOG_FILE_PATH.

        Args:
            content: File content bytes.
        """
        env_dir = Path(OMNIA_ENV_SYSTEM_PATH).parent
        env_dir.mkdir(parents=True, exist_ok=True)

        env_path = Path(OMNIA_ENV_SYSTEM_PATH)
        env_path.write_bytes(content)

        log_secure_info(
            'info',
            f"omnia.env written to {OMNIA_ENV_SYSTEM_PATH}"
        )

    def _generate_id(self) -> str:
        """Generate unique identifier for artifact record.

        Returns:
            UUID string.
        """
        import uuid
        return str(uuid.uuid4())

    def _get_upload_stage(self, job_id):
        """Retrieve upload stage for the job.

        Args:
            job_id: Job identifier.

        Returns:
            Upload stage entity.

        Raises:
            StageNotFoundError: If upload stage does not exist.
        """
        stage = self._stage_repo.find_by_job_and_name(
            job_id=job_id,
            stage_name=StageName(StageType.UPLOAD.value),
        )

        if stage is None:
            raise StageNotFoundError(
                job_id=str(job_id),
                stage_name=StageType.UPLOAD.value,
            )

        return stage

    def _mark_stage_started(self, stage, command: UploadFilesCommand, filenames: List[str]):
        """Transition stage to IN_PROGRESS.

        Args:
            stage: Stage entity.
            command: Upload files command.
            filenames: List of filenames being uploaded.
        """
        stage.start()
        self._stage_repo.save(stage)
        self._emit_audit_event(
            command,
            "STAGE_STARTED",
            {
                "stage_name": "upload",
                "files": filenames,
                "file_count": len(filenames),
            }
        )
        log_secure_info('info', f"Upload stage started: job_id={stage.job_id}, files={filenames}")

    def _mark_stage_completed(self, stage):
        """Transition stage to COMPLETED.

        Args:
            stage: Stage entity.
        """
        stage.complete()
        self._stage_repo.save(stage)
        log_secure_info('info', f"Upload stage marked as completed: job_id={stage.job_id}")

    def _emit_upload_files_audit_event(
        self,
        command: UploadFilesCommand,
        uploaded_files: List[UploadedFileInfo]
    ):
        """Emit audit event for file upload.

        Args:
            command: Upload files command.
            uploaded_files: List of uploaded file information.
        """
        # Build file details for audit event
        file_details = [
            {
                "filename": file_info.filename,
                "status": file_info.status.value,
                "size_bytes": file_info.size_bytes,
            }
            for file_info in uploaded_files
        ]

        # Count changed vs unchanged
        changed_count = sum(1 for f in uploaded_files if f.status == FileChangeStatus.CHANGED)
        unchanged_count = sum(1 for f in uploaded_files if f.status == FileChangeStatus.UNCHANGED)

        self._emit_audit_event(
            command,
            "STAGE_COMPLETED",
            {
                "stage_name": "upload",
                "files": file_details,
                "total_files": len(uploaded_files),
                "changed_files": changed_count,
                "unchanged_files": unchanged_count,
            }
        )

        log_secure_info(
            'info',
            f"Files uploaded: job_id={command.job_id}, total={len(uploaded_files)}, changed={changed_count}, unchanged={unchanged_count}"
        )

    def _copy_software_config_from_artifacts(self, job_id: str) -> None:
        """Copy software_config.json from job artifacts to shared input directory.

        Historically the generate-input-files stage produced
        software_config.json in the job-specific artifacts directory
        (artifacts/{job_id}/input/), and this method copied it to the shared
        playbook input directory so the deploy pipeline used the software
        config matching the catalog the image was built from.

        That stage was retired in Omnia 2.3 and nothing writes the file today,
        so for jobs created on 2.3+ the source never exists and the copy is
        silently skipped.

        Args:
            job_id: Job identifier.
        """
        try:
            config = load_config()
            artifacts_base = Path(config.file_store.base_path)
            source = artifacts_base / job_id / "input" / "software_config.json"

            if not source.exists():
                log_secure_info(
                    'debug',
                    "software_config.json not found in job artifacts, skipping copy",
                    job_id=job_id,
                )
                return

            shared_input_dir = Path(DEFAULT_PLAYBOOK_INPUT_DIR)
            shared_input_dir.mkdir(parents=True, exist_ok=True)
            dest = shared_input_dir / "software_config.json"

            shutil.copy2(source, dest)
            log_secure_info(
                'info',
                f"Copied software_config.json from {source} to {dest}",
                job_id=job_id,
            )
        except Exception as exc:
            log_secure_info(
                'warning',
                f"Failed to copy software_config.json from job artifacts: {exc}",
                job_id=job_id,
                exc_info=True,
            )

    def _emit_audit_event(
        self,
        command: UploadFilesCommand,
        event_type: str,
        details: dict,
    ) -> None:
        """Emit an audit event.

        Args:
            command: Upload files command.
            event_type: Type of audit event.
            details: Additional event details.
        """
        event = AuditEvent(
            event_id=str(self._uuid_generator.generate()),
            job_id=command.job_id,
            event_type=event_type,
            correlation_id=command.correlation_id,
            client_id=command.client_id,
            timestamp=datetime.now(timezone.utc),
            details=details,
        )
        self._audit_repo.save(event)
