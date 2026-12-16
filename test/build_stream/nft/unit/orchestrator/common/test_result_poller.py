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

# pylint: disable=C0302,C0415,R0903,R0914,W0212,W0613,W0621
# C0302: Comprehensive test file with many test cases
# C0415: Import outside toplevel for test-specific patterns
# R0903: Test fixtures naturally have few public methods
# R0914: Test helper functions may have many local variables
# W0212: Test code accesses protected members of class under test
# W0613,W0621: Pre-existing unused arguments and redefined names in tests

"""Unit tests for common ResultPoller."""

import copy
import json
import uuid
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core.artifacts.entities import ArtifactRecord
from core.artifacts.value_objects import (
    ArtifactKey,
    ArtifactKind,
    ArtifactDigest,
    ArtifactRef,
)
from core.image_group.entities import ImageGroup
from core.image_group.value_objects import ImageGroupId, ImageGroupStatus
from core.jobs.entities import Job, Stage
from core.jobs.value_objects import (
    ClientId,
    JobId,
    JobState,
    StageName,
    StageState,
)
from core.localrepo.entities import PlaybookResult
from core.localrepo.services import PlaybookQueueResultService
from orchestrator.common.result_poller import ResultPoller


# --- Mock dependencies ---

class MockResultService:
    def __init__(self):
        self.callback = None
        self.results_to_deliver = []

    def poll_results(self, callback):
        self.callback = callback
        count = 0
        for result in self.results_to_deliver:
            callback(result)
            count += 1
        self.results_to_deliver = []
        return count


class MockStageRepo:
    def __init__(self):
        self._stages = {}

    def save(self, stage):
        key = (str(stage.job_id), stage.stage_name.value)
        self._stages[key] = stage

    def find_by_job_and_name(self, job_id, stage_name):
        return self._stages.get((str(job_id), stage_name.value))


class MockAuditRepo:
    def __init__(self):
        self._events = []

    def save(self, event):
        self._events.append(event)

    def find_by_job(self, job_id):
        return [e for e in self._events if str(e.job_id) == str(job_id)]


class MockJobRepo:
    def __init__(self):
        self._jobs = {}

    def find_by_id(self, job_id):
        return self._jobs.get(str(job_id))

    def save(self, job):
        self._jobs[str(job.job_id)] = job


class MockUUIDGenerator:
    def generate(self):
        return uuid.uuid4()


# --- Fixtures ---

@pytest.fixture
def mock_result_service():
    return MockResultService()


@pytest.fixture
def mock_stage_repo():
    return MockStageRepo()


@pytest.fixture
def mock_audit_repo():
    return MockAuditRepo()


@pytest.fixture
def mock_job_repo():
    return MockJobRepo()


@pytest.fixture
def mock_uuid_gen():
    return MockUUIDGenerator()


@pytest.fixture
def result_poller(
    mock_result_service, mock_job_repo, mock_stage_repo, mock_audit_repo, mock_uuid_gen
):
    """Create ResultPoller instance with mocked dependencies."""
    return ResultPoller(
        result_service=mock_result_service,
        job_repo=mock_job_repo,
        stage_repo=mock_stage_repo,
        audit_repo=mock_audit_repo,
        uuid_generator=mock_uuid_gen,
        poll_interval=1,
    )


# --- Tests ---

class TestResultPoller:
    """Tests for common ResultPoller."""

    @pytest.mark.asyncio
    async def test_start_starts_polling(self, result_poller, mock_result_service):
        """Poller should start and begin polling."""
        await result_poller.start()
        assert result_poller._running is True
        assert result_poller._task is not None
        await result_poller.stop()

    @pytest.mark.asyncio
    async def test_stop_stops_polling(self, result_poller):
        """Poller should stop cleanly."""
        await result_poller.start()
        await result_poller.stop()
        assert result_poller._running is False

    @pytest.mark.asyncio
    async def test_double_start_is_safe(self, result_poller):
        """Starting twice should not create duplicate tasks."""
        await result_poller.start()
        await result_poller.start()  # Should log warning, not error
        assert result_poller._running is True
        await result_poller.stop()

    @pytest.mark.asyncio
    async def test_stop_without_start_is_safe(self, result_poller):
        """Stopping without starting should be a no-op."""
        await result_poller.stop()
        assert result_poller._running is False

    def test_on_result_success(
        self, result_poller, mock_stage_repo, mock_audit_repo
    ):
        """Successful result should complete the stage and emit audit event."""
        job_id = JobId(str(uuid.uuid4()))
        stage = Stage(
            job_id=job_id,
            stage_name=StageName("validate"),
            stage_state=StageState.IN_PROGRESS,
            attempt=1,
        )
        mock_stage_repo.save(stage)

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="validate",
            request_id=str(uuid.uuid4()),
            status="success",
            exit_code=0,
            duration_seconds=120,
        )

        result_poller._on_result_received(result)

        saved = mock_stage_repo.find_by_job_and_name(
            str(job_id), StageName("validate")
        )
        assert saved.stage_state == StageState.COMPLETED
        assert len(mock_audit_repo._events) == 1
        assert mock_audit_repo._events[0].event_type == "STAGE_COMPLETED"

    def test_on_result_failure(
        self, result_poller, mock_stage_repo, mock_audit_repo
    ):
        """Failed result should fail the stage and emit audit event."""
        job_id = JobId(str(uuid.uuid4()))
        stage = Stage(
            job_id=job_id,
            stage_name=StageName("validate"),
            stage_state=StageState.IN_PROGRESS,
            attempt=1,
        )
        mock_stage_repo.save(stage)

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="validate",
            request_id=str(uuid.uuid4()),
            status="failed",
            exit_code=1,
            error_code="PLAYBOOK_EXECUTION_FAILED",
            error_summary="Playbook exited with code 1",
        )

        result_poller._on_result_received(result)

        saved = mock_stage_repo.find_by_job_and_name(
            str(job_id), StageName("validate")
        )
        assert saved.stage_state == StageState.FAILED
        assert len(mock_audit_repo._events) == 1
        assert mock_audit_repo._events[0].event_type == "STAGE_FAILED"

    def test_on_result_stage_not_found(
        self, result_poller, mock_stage_repo, mock_audit_repo
    ):
        """Missing stage should be handled gracefully (no crash)."""
        result = PlaybookResult(
            job_id=str(uuid.uuid4()),
            stage_name="validate",
            request_id=str(uuid.uuid4()),
            status="success",
            exit_code=0,
        )

        # Should not raise
        result_poller._on_result_received(result)
        assert len(mock_audit_repo._events) == 0

    def test_backward_compatibility_alias(self):
        """LocalRepoResultPoller should be an alias for ResultPoller."""
        from orchestrator.local_repo.result_poller import LocalRepoResultPoller
        assert LocalRepoResultPoller is ResultPoller


# --- Mock artifact dependencies ---

class MockArtifactStore:
    """In-memory artifact store for testing."""

    def __init__(self):
        self._store = {}

    def store(self, hint, kind, content=None, **kwargs):
        key = ArtifactKey(
            f"{hint.namespace}/{hint.tags.get('job_id', 'x')}/{hint.label}"
        )
        digest = ArtifactDigest("a" * 64)
        ref = ArtifactRef(
            key=key, digest=digest, size_bytes=len(content or b""), uri=f"mem://{key}"
        )
        self._store[key.value] = content
        return ref

    def retrieve(self, key, kind, destination=None):
        return self._store.get(key.value, self._store.get(str(key), None))


class MockArtifactMetadataRepo:
    """In-memory artifact metadata repository for testing."""

    def __init__(self):
        self._records = {}

    def save(self, record):
        key = (str(record.job_id), record.stage_name.value, record.label)
        self._records[key] = record

    def find_by_job_stage_and_label(self, job_id, stage_name, label):
        return self._records.get((str(job_id), stage_name.value, label))

    def list_by_job_id(self, job_id):
        return [
            r for r in self._records.values()
            if str(r.job_id) == str(job_id)
        ]


class MockImageGroupRepo:
    """In-memory ImageGroup repository for testing."""

    def __init__(self):
        self._groups = {}
        self.session = type(
            "MockSession",
            (),
            {"commit": lambda self: None, "flush": lambda self: None},
        )()

    def save(self, image_group):
        self._groups[str(image_group.id)] = image_group

    def find_by_job_id(self, job_id):
        for ig in self._groups.values():
            if str(ig.job_id) == str(job_id):
                return ig
        return None

    def update_status(self, image_group_id, new_status):
        key = str(image_group_id)
        if key in self._groups:
            self._groups[key].status = new_status

    def list_by_status_all(self, status):
        return [ig for ig in self._groups.values() if ig.status == status]


class MockImageRepo:
    """In-memory Image repository for testing."""

    def __init__(self):
        self._images = []

    def save_batch(self, images):
        self._images.extend(images)

    def find_by_image_group_id(self, image_group_id):
        return [i for i in self._images if i.image_group_id == str(image_group_id)]


# --- Fixtures for build-image tests ---

def _store_catalog_metadata(artifact_store, artifact_metadata_repo, job_id, metadata):
    """Helper: persist a catalog-metadata artifact the way parse-catalog does."""
    content = json.dumps(metadata).encode("utf-8")
    ref = artifact_store.store(
        hint=type("H", (), {
            "namespace": "catalog",
            "label": "catalog-metadata",
            "tags": {"job_id": str(job_id)},
        })(),
        kind=ArtifactKind.FILE,
        content=content,
    )
    record = ArtifactRecord(
        id=str(uuid.uuid4()),
        job_id=JobId(str(job_id)),
        stage_name=StageName("parse-catalog"),
        label="catalog-metadata",
        artifact_ref=ref,
        kind=ArtifactKind.FILE,
        content_type="application/json",
    )
    artifact_metadata_repo.save(record)


class TestBuildImageSuccess:
    """Tests for ImageGroup/Image creation on build-image success."""

    @patch("orchestrator.common.result_poller._discover_s3_image_paths")
    def test_creates_image_group_and_images_on_build_image_success(
        self, mock_discover
    ):
        """On build-image success with artifact repos wired, ImageGroup + Images are created."""
        def _mock_discover(bucket_uri, job_id, role_names):
            return {
                r: [
                    f"s3://boot-images/{r}/rhel-{r}_{job_id}/",
                    f"s3://boot-images/efi-images/{r}/rhel-{r}_{job_id}/",
                ]
                for r in role_names
            }
        mock_discover.side_effect = _mock_discover

        job_id = JobId(str(uuid.uuid4()))

        stage_repo = MockStageRepo()
        stage = Stage(
            job_id=job_id,
            stage_name=StageName("build-image"),
            stage_state=StageState.IN_PROGRESS,
            attempt=1,
        )
        stage_repo.save(stage)

        ig_repo = MockImageGroupRepo()
        img_repo = MockImageRepo()
        artifact_store = MockArtifactStore()
        artifact_metadata_repo = MockArtifactMetadataRepo()

        # Simulate parse-catalog having stored catalog metadata
        _store_catalog_metadata(
            artifact_store, artifact_metadata_repo, job_id,
            {
                "image_group_id": "test-cluster-v1",
                "roles": ["slurm_node_x86_64", "kube_cp_x86_64"],
                "role_images": {
                    "slurm_node_x86_64": "slurm_node.qcow2",
                    "kube_cp_x86_64": "kube_cp.qcow2",
                },
            },
        )

        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=MockJobRepo(),
            stage_repo=stage_repo,
            audit_repo=MockAuditRepo(),
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
            image_repo=img_repo,
            artifact_store=artifact_store,
            artifact_metadata_repo=artifact_metadata_repo,
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="build-image",
            request_id=str(uuid.uuid4()),
            status="success",
            exit_code=0,
            duration_seconds=300,
        )

        poller._on_result_received(result)

        # ImageGroup should have been created with BUILT status
        ig = ig_repo.find_by_job_id(job_id)
        assert ig is not None, "ImageGroup was not created"
        assert str(ig.id) == "test-cluster-v1"
        assert ig.status == ImageGroupStatus.BUILT

        # One Image per role (paths semicolon-delimited in image_name)
        images = img_repo.find_by_image_group_id("test-cluster-v1")
        assert len(images) == 2
        roles = {i.role for i in images}
        assert roles == {"slurm_node_x86_64", "kube_cp_x86_64"}
        # Each image_name should contain semicolon-delimited paths
        for img in images:
            paths = img.image_name.split(";")
            assert len(paths) == 2
            assert all(p.startswith("s3://") for p in paths)

    def test_fails_stage_when_artifact_repos_missing(self):
        """Without artifact repos the images cannot be registered: stage FAILS."""
        job_id = JobId(str(uuid.uuid4()))

        stage_repo = MockStageRepo()
        stage = Stage(
            job_id=job_id,
            stage_name=StageName("build-image"),
            stage_state=StageState.IN_PROGRESS,
            attempt=1,
        )
        stage_repo.save(stage)

        ig_repo = MockImageGroupRepo()
        img_repo = MockImageRepo()

        # Deliberately omit artifact_store and artifact_metadata_repo
        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=MockJobRepo(),
            stage_repo=stage_repo,
            audit_repo=MockAuditRepo(),
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
            image_repo=img_repo,
            # artifact_store=None,            -- the bug
            # artifact_metadata_repo=None,    -- the bug
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="build-image",
            request_id=str(uuid.uuid4()),
            status="success",
            exit_code=0,
            duration_seconds=300,
        )

        poller._on_result_received(result)

        # Stage must not report success without registered images
        saved = stage_repo.find_by_job_and_name(
            str(job_id), StageName("build-image")
        )
        assert saved.stage_state == StageState.FAILED
        assert saved.error_code == "IMAGE_GROUP_REGISTRATION_FAILED"

        # And ImageGroup should NOT have been created
        ig = ig_repo.find_by_job_id(job_id)
        assert ig is None, "ImageGroup should not be created without artifact repos"

    @patch("orchestrator.common.result_poller._discover_s3_image_paths")
    def test_discovered_paths_contain_job_id(
        self, mock_discover
    ):
        """Image paths discovered via s3cmd grep must contain the job_id."""
        def _mock_discover(bucket_uri, job_id, role_names):
            return {
                r: [
                    f"s3://boot-images/{r}/rhel-{r}_{job_id}-image-build-v39/",
                    f"s3://boot-images/efi-images/{r}/rhel-{r}_{job_id}-image-build-v39/",
                ]
                for r in role_names
            }
        mock_discover.side_effect = _mock_discover

        job_id = JobId(str(uuid.uuid4()))

        stage_repo = MockStageRepo()
        stage = Stage(
            job_id=job_id,
            stage_name=StageName("build-image"),
            stage_state=StageState.IN_PROGRESS,
            attempt=1,
        )
        stage_repo.save(stage)

        ig_repo = MockImageGroupRepo()
        img_repo = MockImageRepo()
        artifact_store = MockArtifactStore()
        artifact_metadata_repo = MockArtifactMetadataRepo()

        _store_catalog_metadata(
            artifact_store, artifact_metadata_repo, job_id,
            {
                "image_group_id": "image-build-v39",
                "roles": ["slurm_node_x86_64"],
                "role_images": {
                    "slurm_node_x86_64": "slurm_node.qcow2",
                },
            },
        )

        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=MockJobRepo(),
            stage_repo=stage_repo,
            audit_repo=MockAuditRepo(),
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
            image_repo=img_repo,
            artifact_store=artifact_store,
            artifact_metadata_repo=artifact_metadata_repo,
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="build-image",
            request_id=str(uuid.uuid4()),
            status="success",
            exit_code=0,
            duration_seconds=300,
        )

        poller._on_result_received(result)

        # Images should have been created with deterministic paths
        images = img_repo.find_by_image_group_id("image-build-v39")
        assert len(images) == 1, "Image record was not created"
        img = images[0]
        assert img.role == "slurm_node_x86_64"

        # image_name must contain both regular and EFI paths with
        # job_id and image_key embedded (semicolon-delimited).
        paths = img.image_name.split(";")
        assert len(paths) == 2, "Expected regular + EFI path"
        assert str(job_id) in paths[0], "job_id missing from regular path"
        assert "image-build-v39" in paths[0], "image_key missing from regular path"
        assert "efi-images" in paths[1], "EFI prefix missing from EFI path"
        assert str(job_id) in paths[1], "job_id missing from EFI path"

    def test_no_image_group_for_non_build_image_stage(self):
        """Non-build-image stages should not trigger ImageGroup creation."""
        job_id = JobId(str(uuid.uuid4()))

        stage_repo = MockStageRepo()
        stage = Stage(
            job_id=job_id,
            stage_name=StageName("create-local-repository"),
            stage_state=StageState.IN_PROGRESS,
            attempt=1,
        )
        stage_repo.save(stage)

        ig_repo = MockImageGroupRepo()
        img_repo = MockImageRepo()

        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=MockJobRepo(),
            stage_repo=stage_repo,
            audit_repo=MockAuditRepo(),
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
            image_repo=img_repo,
            artifact_store=MockArtifactStore(),
            artifact_metadata_repo=MockArtifactMetadataRepo(),
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="create-local-repository",
            request_id=str(uuid.uuid4()),
            status="success",
            exit_code=0,
        )

        poller._on_result_received(result)

        ig = ig_repo.find_by_job_id(job_id)
        assert ig is None, "ImageGroup should not be created for non-build-image stages"


class TestDeployFailureDoesNotMarkImageGroupFailed:
    """Deploy failure must NOT transition ImageGroup to FAILED.

    Deploy failures are job-level failures (configuration issues, queue
    problems, etc.) and do not indicate anything wrong with the images.
    Only validate failure should mark ImageGroup FAILED.
    """

    def test_deploy_failure_does_not_mark_image_group_failed(self):
        """Failed deploy result should NOT transition ImageGroup to FAILED."""
        job_id = JobId(str(uuid.uuid4()))

        stage_repo = MockStageRepo()
        stage = Stage(
            job_id=job_id,
            stage_name=StageName("deploy"),
            stage_state=StageState.IN_PROGRESS,
            attempt=1,
        )
        stage_repo.save(stage)

        ig_repo = MockImageGroupRepo()
        ig = ImageGroup(
            id=ImageGroupId("test-cluster-v1"),
            job_id=job_id,
            status=ImageGroupStatus.DEPLOYING,
        )
        ig_repo.save(ig)

        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=MockJobRepo(),
            stage_repo=stage_repo,
            audit_repo=MockAuditRepo(),
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="deploy",
            request_id=str(uuid.uuid4()),
            status="failed",
            exit_code=1,
            error_code="DEPLOY_PLAYBOOK_FAILED",
            error_summary="Provision playbook exited with code 1",
        )

        poller._on_result_received(result)

        saved_ig = ig_repo.find_by_job_id(job_id)
        assert saved_ig.status == ImageGroupStatus.DEPLOYING, (
            "Deploy failure must NOT transition ImageGroup to FAILED; "
            "ImageGroup should remain in DEPLOYING state"
        )

    def test_deploy_failure_without_image_group_does_not_crash(self):
        """Deploy failure with no ImageGroup should be handled gracefully."""
        job_id = JobId(str(uuid.uuid4()))

        stage_repo = MockStageRepo()
        stage = Stage(
            job_id=job_id,
            stage_name=StageName("deploy"),
            stage_state=StageState.IN_PROGRESS,
            attempt=1,
        )
        stage_repo.save(stage)

        ig_repo = MockImageGroupRepo()
        # No ImageGroup saved — simulates edge case

        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=MockJobRepo(),
            stage_repo=stage_repo,
            audit_repo=MockAuditRepo(),
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="deploy",
            request_id=str(uuid.uuid4()),
            status="failed",
            exit_code=1,
            error_code="DEPLOY_FAILED",
            error_summary="Deploy failed",
        )

        # Should not raise
        poller._on_result_received(result)

        saved_stage = stage_repo.find_by_job_and_name(str(job_id), StageName("deploy"))
        assert saved_stage.stage_state == StageState.FAILED


class TestRestartFailureDoesNotMarkImageGroupFailed:
    """Restart failure must NOT transition ImageGroup to FAILED.

    Restart failures are job-level failures (configuration issues, queue
    problems, etc.) and do not indicate anything wrong with the images.
    Only validate failure should mark ImageGroup FAILED.
    """

    def test_restart_failure_does_not_mark_image_group_failed(self):
        """Failed restart result should NOT transition ImageGroup to FAILED."""
        job_id = JobId(str(uuid.uuid4()))

        stage_repo = MockStageRepo()
        stage = Stage(
            job_id=job_id,
            stage_name=StageName("restart"),
            stage_state=StageState.IN_PROGRESS,
            attempt=1,
        )
        stage_repo.save(stage)

        ig_repo = MockImageGroupRepo()
        ig = ImageGroup(
            id=ImageGroupId("test-cluster-v1"),
            job_id=job_id,
            status=ImageGroupStatus.RESTARTING,
        )
        ig_repo.save(ig)

        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=MockJobRepo(),
            stage_repo=stage_repo,
            audit_repo=MockAuditRepo(),
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="restart",
            request_id=str(uuid.uuid4()),
            status="failed",
            exit_code=1,
            error_code="RESTART_FAILED",
            error_summary="Restart playbook exited with code 1",
        )

        poller._on_result_received(result)

        saved_ig = ig_repo.find_by_job_id(job_id)
        assert saved_ig.status == ImageGroupStatus.RESTARTING, (
            "Restart failure must NOT transition ImageGroup to FAILED; "
            "ImageGroup should remain in RESTARTING state"
        )

    def test_restart_failure_without_image_group_does_not_crash(self):
        """Restart failure with no ImageGroup should be handled gracefully."""
        job_id = JobId(str(uuid.uuid4()))

        stage_repo = MockStageRepo()
        stage = Stage(
            job_id=job_id,
            stage_name=StageName("restart"),
            stage_state=StageState.IN_PROGRESS,
            attempt=1,
        )
        stage_repo.save(stage)

        ig_repo = MockImageGroupRepo()

        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=MockJobRepo(),
            stage_repo=stage_repo,
            audit_repo=MockAuditRepo(),
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="restart",
            request_id=str(uuid.uuid4()),
            status="failed",
            exit_code=1,
            error_code="RESTART_FAILED",
            error_summary="Restart failed",
        )

        # Should not raise
        poller._on_result_received(result)

        saved_stage = stage_repo.find_by_job_and_name(str(job_id), StageName("restart"))
        assert saved_stage.stage_state == StageState.FAILED


@pytest.mark.unit
class TestCleanupResultHandling:
    """Regression tests: cleanup playbook results must finalize the
    CleanupJobUseCase's async submission, since "cleanup" is not a
    pipeline Stage and would otherwise raise inside the generic
    Stage-based dispatch (StageName("cleanup") is not a valid StageType)."""

    @staticmethod
    def _finalize_cleanup(job_state):
        """Run a successful cleanup result for a real Job in ``job_state``."""
        job_id = JobId(str(uuid.uuid4()))
        client = ClientId(str(uuid.uuid4()))
        job = Job(job_id=job_id, client_id=client, request_client_id=str(client),
                  job_state=job_state)
        job_repo = MockJobRepo()
        job_repo.save(job)

        ig_repo = MockImageGroupRepo()
        ig_repo.save(ImageGroup(
            id=ImageGroupId("cleanup-test-group"),
            job_id=job_id,
            status=ImageGroupStatus.CLEANING,
        ))
        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=job_repo,
            stage_repo=MockStageRepo(),
            audit_repo=MockAuditRepo(),
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
        )
        poller._on_result_received(PlaybookResult(
            job_id=str(job_id),
            stage_name="cleanup",
            request_id=str(uuid.uuid4()),
            status="success",
            exit_code=0,
        ))
        return job_repo.find_by_id(job_id), ig_repo.find_by_job_id(job_id)

    @pytest.mark.parametrize("job_state", [JobState.CREATED, JobState.IN_PROGRESS])
    def test_cleanup_success_cancels_non_terminal_job(self, job_state):
        """Issue 1477: a cleaned job must not stay CREATED or IN_PROGRESS."""
        job, image_group = self._finalize_cleanup(job_state)

        assert image_group.status == ImageGroupStatus.CLEANED
        assert job.tombstoned is True
        assert job.job_state == JobState.CANCELLED

    @pytest.mark.parametrize(
        "job_state", [JobState.COMPLETED, JobState.FAILED, JobState.CANCELLED]
    )
    def test_cleanup_success_keeps_terminal_job_state(self, job_state):
        """Issue 1477: COMPLETED and FAILED jobs keep their state when cleaned."""
        job, image_group = self._finalize_cleanup(job_state)

        assert image_group.status == ImageGroupStatus.CLEANED
        assert job.tombstoned is True
        assert job.job_state == job_state

    def test_job_save_failure_keeps_result_queued_until_retry_succeeds(self):
        """A failed job update leaves the group CLEANING and the result
        unarchived; the next poll finalizes both."""
        job_id = JobId(str(uuid.uuid4()))
        client = ClientId(str(uuid.uuid4()))
        stored = Job(job_id=job_id, client_id=client, request_client_id=str(client),
                     job_state=JobState.IN_PROGRESS)

        class FailingOnceJobRepo:
            """Stores copies and fails the first save, like a lost DB write."""

            def __init__(self):
                self.session = MagicMock()
                self.fail_next_save = True

            def find_by_id(self, _job_id):
                return copy.deepcopy(stored_jobs["job"])

            def save(self, job):
                if self.fail_next_save:
                    self.fail_next_save = False
                    raise RuntimeError("database unavailable")
                stored_jobs["job"] = copy.deepcopy(job)

        stored_jobs = {"job": stored}
        job_repo = FailingOnceJobRepo()
        ig_repo = MockImageGroupRepo()
        ig_repo.save(ImageGroup(
            id=ImageGroupId("cleanup-test-group"),
            job_id=job_id,
            status=ImageGroupStatus.CLEANING,
        ))
        audit_repo = MockAuditRepo()
        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=job_repo,
            stage_repo=MockStageRepo(),
            audit_repo=audit_repo,
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
        )

        result_repo = MagicMock()
        result_repo.is_available.return_value = True
        result_repo.get_unprocessed_results.return_value = [Path("/results/cleanup.json")]
        result_repo.read_result.return_value = PlaybookResult(
            job_id=str(job_id),
            stage_name="cleanup",
            request_id=str(uuid.uuid4()),
            status="success",
            exit_code=0,
        )
        queue = PlaybookQueueResultService(result_repo=result_repo)

        assert queue.poll_results(callback=poller._on_result_received) == 0
        result_repo.archive_result.assert_not_called()
        job_repo.session.rollback.assert_called_once()
        assert ig_repo.find_by_job_id(job_id).status == ImageGroupStatus.CLEANING
        assert stored_jobs["job"].job_state == JobState.IN_PROGRESS
        assert stored_jobs["job"].tombstoned is False
        assert not audit_repo._events

        assert queue.poll_results(callback=poller._on_result_received) == 1
        result_repo.archive_result.assert_called_once()
        assert ig_repo.find_by_job_id(job_id).status == ImageGroupStatus.CLEANED
        assert stored_jobs["job"].job_state == JobState.CANCELLED
        assert stored_jobs["job"].tombstoned is True
        assert [e.event_type for e in audit_repo._events] == ["JOB_CLEANED"]

    def test_cleanup_success_transitions_cleaning_to_cleaned_and_tombstones_job(self):
        job_id = JobId(str(uuid.uuid4()))
        client = ClientId(str(uuid.uuid4()))

        job_repo = MockJobRepo()
        job = Job(job_id=job_id, client_id=client, request_client_id=str(client))
        job_repo.save(job)

        ig_repo = MockImageGroupRepo()
        ig = ImageGroup(
            id=ImageGroupId("cleanup-test-group"),
            job_id=job_id,
            status=ImageGroupStatus.CLEANING,
        )
        ig_repo.save(ig)

        audit_repo = MockAuditRepo()
        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=job_repo,
            stage_repo=MockStageRepo(),
            audit_repo=audit_repo,
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="cleanup",
            request_id=str(uuid.uuid4()),
            status="success",
            exit_code=0,
        )

        # Must not raise (StageName("cleanup") would raise ValueError if
        # this fell through to the generic Stage-based dispatch).
        poller._on_result_received(result)

        saved_ig = ig_repo.find_by_job_id(job_id)
        assert saved_ig.status == ImageGroupStatus.CLEANED
        assert job.tombstoned is True
        assert any(e.event_type == "JOB_CLEANED" for e in audit_repo._events)

    def test_cleanup_failure_leaves_image_group_in_cleaning_for_retry(self):
        job_id = JobId(str(uuid.uuid4()))

        job_repo = MockJobRepo()
        job = type(
            "FakeJob", (), {"job_id": job_id, "tombstoned": False,
                             "tombstone": lambda self: setattr(self, "tombstoned", True)}
        )()
        job_repo.save(job)

        ig_repo = MockImageGroupRepo()
        ig = ImageGroup(
            id=ImageGroupId("cleanup-test-group"),
            job_id=job_id,
            status=ImageGroupStatus.CLEANING,
        )
        ig_repo.save(ig)

        audit_repo = MockAuditRepo()
        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=job_repo,
            stage_repo=MockStageRepo(),
            audit_repo=audit_repo,
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="cleanup",
            request_id=str(uuid.uuid4()),
            status="failed",
            exit_code=1,
            error_code="PLAYBOOK_FAILED",
            error_summary="s3cmd del failed",
        )

        poller._on_result_received(result)

        saved_ig = ig_repo.find_by_job_id(job_id)
        assert saved_ig.status == ImageGroupStatus.CLEANUP_FAILED
        assert saved_ig.status != ImageGroupStatus.CLEANED
        assert job.tombstoned is False
        assert any(e.event_type == "JOB_CLEANUP_FAILED" for e in audit_repo._events)

    def test_cleanup_result_for_missing_image_group_does_not_raise(self):
        job_id = JobId(str(uuid.uuid4()))
        ig_repo = MockImageGroupRepo()  # empty, nothing saved

        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=MockJobRepo(),
            stage_repo=MockStageRepo(),
            audit_repo=MockAuditRepo(),
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="cleanup",
            request_id=str(uuid.uuid4()),
            status="success",
            exit_code=0,
        )

        # Should not raise
        poller._on_result_received(result)

    def test_cleanup_result_ignored_when_image_group_already_finalized(self):
        """A duplicate/late result after a retry already finalized the
        ImageGroup should be a no-op, not double-tombstone or overwrite."""
        job_id = JobId(str(uuid.uuid4()))

        ig_repo = MockImageGroupRepo()
        ig = ImageGroup(
            id=ImageGroupId("cleanup-test-group"),
            job_id=job_id,
            status=ImageGroupStatus.CLEANED,
        )
        ig_repo.save(ig)

        audit_repo = MockAuditRepo()
        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=MockJobRepo(),
            stage_repo=MockStageRepo(),
            audit_repo=audit_repo,
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="cleanup",
            request_id=str(uuid.uuid4()),
            status="success",
            exit_code=0,
        )

        poller._on_result_received(result)

        assert ig_repo.find_by_job_id(job_id).status == ImageGroupStatus.CLEANED
        assert len(audit_repo._events) == 0


class TestCreateLocalRepoSuccess:
    """Tests for catalog metadata persistence on create-local-repository success."""

    def test_skips_when_no_catalog_uploaded(self):
        """If no catalog was uploaded, metadata persistence
        should be skipped gracefully."""
        job_id = JobId(str(uuid.uuid4()))

        stage_repo = MockStageRepo()
        stage = Stage(
            job_id=job_id,
            stage_name=StageName("create-local-repository"),
            stage_state=StageState.IN_PROGRESS,
            attempt=1,
        )
        stage_repo.save(stage)

        artifact_store = MockArtifactStore()
        artifact_metadata_repo = MockArtifactMetadataRepo()
        # No catalog uploaded

        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=MockJobRepo(),
            stage_repo=stage_repo,
            audit_repo=MockAuditRepo(),
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            artifact_store=artifact_store,
            artifact_metadata_repo=artifact_metadata_repo,
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="create-local-repository",
            request_id=str(uuid.uuid4()),
            status="success",
            exit_code=0,
        )

        # Should not raise
        poller._on_result_received(result)

        md = artifact_metadata_repo.find_by_job_stage_and_label(
            job_id,
            StageName("create-local-repository"),
            "catalog-metadata",
        )
        assert md is None

    def test_skips_when_artifact_repos_not_available(self):
        """If artifact repos are not wired, metadata persistence
        should be skipped gracefully."""
        job_id = JobId(str(uuid.uuid4()))

        stage_repo = MockStageRepo()
        stage = Stage(
            job_id=job_id,
            stage_name=StageName("create-local-repository"),
            stage_state=StageState.IN_PROGRESS,
            attempt=1,
        )
        stage_repo.save(stage)

        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=MockJobRepo(),
            stage_repo=stage_repo,
            audit_repo=MockAuditRepo(),
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            # No artifact_store or artifact_metadata_repo
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="create-local-repository",
            request_id=str(uuid.uuid4()),
            status="success",
            exit_code=0,
        )

        # Should not raise
        poller._on_result_received(result)

class TestAutoCleanupDoesNotCleanDeployOrRestartFailures:
    """Automatic cleanup must NOT clean images stuck in DEPLOYING or RESTARTING.

    The auto-cleanup cron queries only ImageGroupStatus.FAILED. Since deploy
    and restart failures no longer transition ImageGroup to FAILED (they
    remain in DEPLOYING/RESTARTING), those images must not appear in the
    cleanup candidate list.
    """

    def test_deploying_image_group_not_in_failed_cleanup_list(self):
        """ImageGroup in DEPLOYING state must not be returned by FAILED query."""
        job_id = JobId(str(uuid.uuid4()))
        ig_repo = MockImageGroupRepo()

        ig = ImageGroup(
            id=ImageGroupId("deploy-stuck-v1"),
            job_id=job_id,
            status=ImageGroupStatus.DEPLOYING,
        )
        ig_repo.save(ig)

        failed_groups = ig_repo.list_by_status_all(ImageGroupStatus.FAILED)
        assert len(failed_groups) == 0, (
            "DEPLOYING ImageGroup must NOT appear in FAILED cleanup list"
        )

    def test_restarting_image_group_not_in_failed_cleanup_list(self):
        """ImageGroup in RESTARTING state must not be returned by FAILED query."""
        job_id = JobId(str(uuid.uuid4()))
        ig_repo = MockImageGroupRepo()

        ig = ImageGroup(
            id=ImageGroupId("restart-stuck-v1"),
            job_id=job_id,
            status=ImageGroupStatus.RESTARTING,
        )
        ig_repo.save(ig)

        failed_groups = ig_repo.list_by_status_all(ImageGroupStatus.FAILED)
        assert len(failed_groups) == 0, (
            "RESTARTING ImageGroup must NOT appear in FAILED cleanup list"
        )

    def test_only_validate_failed_image_group_in_cleanup_list(self):
        """Only ImageGroups set to FAILED (by validate) should be cleaned up."""
        ig_repo = MockImageGroupRepo()

        # Simulate deploy failure — stays in DEPLOYING
        ig_deploy = ImageGroup(
            id=ImageGroupId("deploy-fail-v1"),
            job_id=JobId(str(uuid.uuid4())),
            status=ImageGroupStatus.DEPLOYING,
        )
        ig_repo.save(ig_deploy)

        # Simulate restart failure — stays in RESTARTING
        ig_restart = ImageGroup(
            id=ImageGroupId("restart-fail-v1"),
            job_id=JobId(str(uuid.uuid4())),
            status=ImageGroupStatus.RESTARTING,
        )
        ig_repo.save(ig_restart)

        # Simulate validate failure — correctly set to FAILED
        ig_validate = ImageGroup(
            id=ImageGroupId("validate-fail-v1"),
            job_id=JobId(str(uuid.uuid4())),
            status=ImageGroupStatus.FAILED,
        )
        ig_repo.save(ig_validate)

        failed_groups = ig_repo.list_by_status_all(ImageGroupStatus.FAILED)
        assert len(failed_groups) == 1, (
            f"Only validate-failed ImageGroup should be in cleanup list, "
            f"got {len(failed_groups)}"
        )
        assert str(failed_groups[0].id) == "validate-fail-v1"

    def test_deploy_failure_then_cleanup_query_returns_empty(self):
        """End-to-end: deploy failure via ResultPoller leaves ImageGroup
        in DEPLOYING, and the cleanup FAILED query returns nothing."""
        job_id = JobId(str(uuid.uuid4()))

        stage_repo = MockStageRepo()
        stage = Stage(
            job_id=job_id,
            stage_name=StageName("deploy"),
            stage_state=StageState.IN_PROGRESS,
            attempt=1,
        )
        stage_repo.save(stage)

        ig_repo = MockImageGroupRepo()
        ig = ImageGroup(
            id=ImageGroupId("e2e-deploy-v1"),
            job_id=job_id,
            status=ImageGroupStatus.DEPLOYING,
        )
        ig_repo.save(ig)

        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=MockJobRepo(),
            stage_repo=stage_repo,
            audit_repo=MockAuditRepo(),
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="deploy",
            request_id=str(uuid.uuid4()),
            status="failed",
            exit_code=1,
            error_code="DEPLOY_FAILED",
            error_summary="Deploy playbook failed",
        )

        poller._on_result_received(result)

        # ImageGroup must still be DEPLOYING
        saved_ig = ig_repo.find_by_job_id(job_id)
        assert saved_ig.status == ImageGroupStatus.DEPLOYING

        # Cleanup query must return empty
        failed_groups = ig_repo.list_by_status_all(ImageGroupStatus.FAILED)
        assert len(failed_groups) == 0, (
            "Deploy-failed ImageGroup must NOT be eligible for auto-cleanup"
        )

    def test_restart_failure_then_cleanup_query_returns_empty(self):
        """End-to-end: restart failure via ResultPoller leaves ImageGroup
        in RESTARTING, and the cleanup FAILED query returns nothing."""
        job_id = JobId(str(uuid.uuid4()))

        stage_repo = MockStageRepo()
        stage = Stage(
            job_id=job_id,
            stage_name=StageName("restart"),
            stage_state=StageState.IN_PROGRESS,
            attempt=1,
        )
        stage_repo.save(stage)

        ig_repo = MockImageGroupRepo()
        ig = ImageGroup(
            id=ImageGroupId("e2e-restart-v1"),
            job_id=job_id,
            status=ImageGroupStatus.RESTARTING,
        )
        ig_repo.save(ig)

        poller = ResultPoller(
            result_service=MockResultService(),
            job_repo=MockJobRepo(),
            stage_repo=stage_repo,
            audit_repo=MockAuditRepo(),
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            image_group_repo=ig_repo,
        )

        result = PlaybookResult(
            job_id=str(job_id),
            stage_name="restart",
            request_id=str(uuid.uuid4()),
            status="failed",
            exit_code=1,
            error_code="RESTART_FAILED",
            error_summary="Restart playbook failed",
        )

        poller._on_result_received(result)

        # ImageGroup must still be RESTARTING
        saved_ig = ig_repo.find_by_job_id(job_id)
        assert saved_ig.status == ImageGroupStatus.RESTARTING

        # Cleanup query must return empty
        failed_groups = ig_repo.list_by_status_all(ImageGroupStatus.FAILED)
        assert len(failed_groups) == 0, (
            "Restart-failed ImageGroup must NOT be eligible for auto-cleanup"
        )

    def test_cleanup_allowed_transitions_excludes_deploying_restarting(self):
        """ALLOWED_TRANSITIONS for cleanup must not include DEPLOYING/RESTARTING."""
        from core.image_group.state_machine import ALLOWED_TRANSITIONS

        cleanup_allowed = ALLOWED_TRANSITIONS["cleanup"]
        assert ImageGroupStatus.DEPLOYING not in cleanup_allowed, (
            "DEPLOYING must not be in cleanup ALLOWED_TRANSITIONS"
        )
        assert ImageGroupStatus.RESTARTING not in cleanup_allowed, (
            "RESTARTING must not be in cleanup ALLOWED_TRANSITIONS"
        )


class TestRestartArtifactsAreCommitted:
    """The restart artifacts must be visible to the API as soon as they are stored.

    The artifact metadata repository shares the poller's session. ``save()``
    only adds the row, so the poller has to commit it; without the commit the
    rows stay pending until an unrelated result commits the same session and
    ``GET /artifacts/node-results`` answers 404 in the meantime.
    """

    @staticmethod
    def _sessions(tmp_path):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from infra.db.models import Base

        engine = create_engine(f"sqlite:///{tmp_path / 'artifacts.db'}")
        Base.metadata.create_all(engine)
        return sessionmaker(bind=engine, autoflush=False)

    @staticmethod
    def _poller(repo):
        return ResultPoller(
            result_service=MockResultService(),
            job_repo=MockJobRepo(),
            stage_repo=MockStageRepo(),
            audit_repo=MockAuditRepo(),
            uuid_generator=MockUUIDGenerator(),
            poll_interval=1,
            artifact_store=MockArtifactStore(),
            artifact_metadata_repo=repo,
        )

    @staticmethod
    def _write_artifacts(tmp_path, job_id, failed_nodes):
        job_dir = tmp_path / "artifacts" / str(job_id)
        job_dir.mkdir(parents=True)
        (job_dir / "node_results.json").write_text(
            json.dumps({"job_id": str(job_id), "total_nodes": 6})
        )
        if failed_nodes:
            (job_dir / "failed_nodes.json").write_text(
                json.dumps({"failure_count": 0, "total_nodes": 6})
            )

    @staticmethod
    def _restart_result(job_id):
        return PlaybookResult(
            job_id=str(job_id),
            stage_name="restart",
            request_id=str(uuid.uuid4()),
            status="success",
            exit_code=0,
            node_results_file_path="reported-but-never-opened",
        )

    def test_repository_exposes_its_session(self, tmp_path):
        """The poller finds the session through the public attribute."""
        from infra.db.repositories import SqlArtifactMetadataRepository

        session = self._sessions(tmp_path)()
        assert SqlArtifactMetadataRepository(session=session).session is session

    @pytest.mark.parametrize("failed_nodes", [True, False])
    def test_artifacts_are_visible_to_another_session_at_once(
        self, tmp_path, monkeypatch, failed_nodes
    ):
        """node-results (and failed-nodes) are committed when the handler ends."""
        from infra.db.repositories import SqlArtifactMetadataRepository

        monkeypatch.setenv("NFS_ARTIFACT_BASE", str(tmp_path))
        job_id = JobId(str(uuid.uuid4()))
        self._write_artifacts(tmp_path, job_id, failed_nodes)
        factory = self._sessions(tmp_path)
        poller = self._poller(SqlArtifactMetadataRepository(session=factory()))

        poller._on_restart_completed(self._restart_result(job_id))

        api = SqlArtifactMetadataRepository(session=factory())
        for label in ("node-results", "failed-nodes"):
            found = api.find_by_job_stage_and_label(
                job_id=job_id, stage_name=StageName("restart"), label=label
            )
            assert (found is not None) == (label == "node-results" or failed_nodes), label

    def test_failed_commit_rolls_the_shared_session_back(self, tmp_path, monkeypatch):
        """A commit error is logged and the session is rolled back, not left broken."""
        from unittest.mock import MagicMock

        monkeypatch.setenv("NFS_ARTIFACT_BASE", str(tmp_path))
        job_id = JobId(str(uuid.uuid4()))
        self._write_artifacts(tmp_path, job_id, failed_nodes=True)
        repo = MagicMock()
        repo.session.commit.side_effect = RuntimeError("database is down")
        poller = self._poller(repo)

        poller._on_restart_completed(self._restart_result(job_id))

        repo.session.rollback.assert_called_once()
