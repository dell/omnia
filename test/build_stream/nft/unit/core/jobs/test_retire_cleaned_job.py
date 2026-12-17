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

"""Unit tests for JobStateHelper.retire_cleaned_job (issue 1477)."""

from unittest.mock import Mock

import pytest

from core.jobs.entities.job import Job
from core.jobs.services import JobStateHelper
from core.jobs.value_objects import ClientId, JobId, JobState
from infra.db.repositories import SqlJobRepository

pytestmark = pytest.mark.unit


def _sql_repo_holding(job: Job):
    """Return a SqlJobRepository whose stored row matches ``job``.

    The real repository enforces its optimistic lock against this row, so a
    save that skips a version step raises OptimisticLockError.
    """
    row = Mock()
    row.version = job.version
    session = Mock()
    session.get.return_value = row
    return SqlJobRepository(session), row, session


def _job(state: JobState, tombstoned: bool = False) -> Job:
    return Job(
        job_id=JobId("12345678-1234-5678-9abc-123456789abc"),
        client_id=ClientId("client"),
        request_client_id="client",
        job_state=state,
        tombstoned=tombstoned,
    )


@pytest.mark.parametrize("state", [JobState.CREATED, JobState.IN_PROGRESS])
def test_active_job_is_cancelled_and_tombstoned_through_sql_repository(state):
    job = _job(state)
    repo, row, session = _sql_repo_holding(job)

    JobStateHelper.retire_cleaned_job(repo, job)

    assert row.job_state == JobState.CANCELLED.value
    assert row.tombstoned is True
    assert row.version == job.version
    session.commit.assert_called_once()


@pytest.mark.parametrize(
    "state", [JobState.COMPLETED, JobState.FAILED, JobState.CANCELLED]
)
def test_terminal_job_keeps_its_state_and_is_tombstoned(state):
    job = _job(state)
    repo, row, session = _sql_repo_holding(job)

    JobStateHelper.retire_cleaned_job(repo, job)

    assert row.job_state == state.value
    assert row.tombstoned is True
    session.commit.assert_called_once()


def test_already_retired_job_is_not_saved_again():
    job = _job(JobState.CANCELLED, tombstoned=True)
    repo, _row, session = _sql_repo_holding(job)

    JobStateHelper.retire_cleaned_job(repo, job)

    session.flush.assert_not_called()
    assert job.job_state == JobState.CANCELLED


def test_save_failure_is_raised_and_not_committed():
    job = _job(JobState.IN_PROGRESS)
    repo, _row, session = _sql_repo_holding(job)
    session.flush.side_effect = RuntimeError("database unavailable")

    with pytest.raises(RuntimeError):
        JobStateHelper.retire_cleaned_job(repo, job)

    session.commit.assert_not_called()
