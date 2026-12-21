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

"""Integration tests for DELETE job API endpoint."""

# pylint: disable=too-few-public-methods
# pylint: disable=duplicate-code

import uuid
from unittest.mock import MagicMock

import pytest

from core.cleanup.exceptions import CleanupSubmissionFailedError



class TestDeleteJobSuccess:
    """Tests for successful job deletion scenarios."""

    def test_delete_job_without_image_group_returns_404(self, client, auth_headers):
        """Delete a freshly created job (no image_group) returns 404.

        The cleanup use case requires an image_group to exist.
        Jobs that have not reached the build-image stage have no
        image_group, so the API returns 404.
        """
        create_payload = {"client_id": "client-123", "client_name": "test-client"}
        create_response = client.post("/api/v1/jobs", json=create_payload, headers=auth_headers)
        assert create_response.status_code == 201
        job_id = create_response.json()["job_id"]

        delete_headers = {
            "Authorization": auth_headers["Authorization"],
            "X-Correlation-Id": auth_headers["X-Correlation-Id"],
        }
        delete_response = client.delete(f"/api/v1/jobs/{job_id}", headers=delete_headers)

        assert delete_response.status_code == 404

    def test_delete_job_is_idempotent(self, client, auth_headers):
        """Repeated delete on a job without image_group returns 404 consistently."""
        create_payload = {"client_id": "client-123", "client_name": "test-client"}
        create_response = client.post("/api/v1/jobs", json=create_payload, headers=auth_headers)
        job_id = create_response.json()["job_id"]

        delete_headers = {
            "Authorization": auth_headers["Authorization"],
            "X-Correlation-Id": auth_headers["X-Correlation-Id"],
        }

        delete_response1 = client.delete(f"/api/v1/jobs/{job_id}", headers=delete_headers)
        assert delete_response1.status_code == 404

        delete_response2 = client.delete(f"/api/v1/jobs/{job_id}", headers=delete_headers)
        assert delete_response2.status_code in [404, 412]

    def test_job_retrievable_after_failed_delete(self, client, auth_headers):
        """Job remains retrievable after a failed delete (no image_group)."""
        create_payload = {"client_id": "client-123", "client_name": "test-client"}
        create_response = client.post("/api/v1/jobs", json=create_payload, headers=auth_headers)
        job_id = create_response.json()["job_id"]

        headers = {
            "Authorization": auth_headers["Authorization"],
            "X-Correlation-Id": auth_headers["X-Correlation-Id"],
        }

        delete_response = client.delete(f"/api/v1/jobs/{job_id}", headers=headers)
        assert delete_response.status_code == 404

        get_response = client.get(f"/api/v1/jobs/{job_id}", headers=headers)
        assert get_response.status_code == 200


class TestDeleteJobNotFound:
    """Tests for job deletion when job doesn't exist."""

    def test_delete_nonexistent_job_returns_404(self, client, auth_headers):
        """Delete nonexistent job should return 404 Not Found."""
        nonexistent_job_id = "019bf590-1234-7890-abcd-ef1234567890"

        delete_headers = {
            "Authorization": auth_headers["Authorization"],
            "X-Correlation-Id": auth_headers["X-Correlation-Id"],
        }
        response = client.delete(f"/api/v1/jobs/{nonexistent_job_id}", headers=delete_headers)

        assert response.status_code == 404

    def test_delete_job_invalid_uuid_format_returns_400(self, client, auth_headers):
        """Delete job with invalid UUID format should return 400 Bad Request."""
        invalid_job_id = "not-a-valid-uuid"

        delete_headers = {
            "Authorization": auth_headers["Authorization"],
            "X-Correlation-Id": auth_headers["X-Correlation-Id"],
        }
        response = client.delete(f"/api/v1/jobs/{invalid_job_id}", headers=delete_headers)

        assert response.status_code == 400


class TestDeleteJobAuthentication:
    """Tests for authentication in job deletion."""

    def test_delete_job_missing_authorization_returns_422(self, unauth_client, unique_correlation_id):
        """Delete job without auth header should return 401 Unauthorized."""
        job_id = "019bf590-1234-7890-abcd-ef1234567890"
        headers = {"X-Correlation-Id": unique_correlation_id}

        response = unauth_client.delete(f"/api/v1/jobs/{job_id}", headers=headers)

        assert response.status_code == 401

    def test_delete_job_invalid_auth_format_returns_401(
        self, unauth_client, unique_correlation_id
    ):
        """Delete job with invalid auth format should return 401 Unauthorized."""
        job_id = "019bf590-1234-7890-abcd-ef1234567890"
        headers = {
            "Authorization": "InvalidFormat test-token",
            "X-Correlation-Id": unique_correlation_id,
        }

        response = unauth_client.delete(f"/api/v1/jobs/{job_id}", headers=headers)

        assert response.status_code == 401


class TestDeleteJobClientIsolation:
    """Tests for client isolation in job deletion."""

    def test_different_client_cannot_delete_job(
        self, client, unique_idempotency_key, unique_correlation_id
    ):
        """Different client should not be able to delete another client's job."""
        create_headers = {
            "Authorization": "Bearer client-a",
            "X-Correlation-Id": unique_correlation_id,
            "Idempotency-Key": unique_idempotency_key,
        }
        create_payload = {"client_id": "client-123", "client_name": "test-client"}
        create_response = client.post("/api/v1/jobs", json=create_payload, headers=create_headers)
        assert create_response.status_code == 201
        job_id = create_response.json()["job_id"]

        delete_headers = {
            "Authorization": "Bearer client-b",
            "X-Correlation-Id": unique_correlation_id,
        }
        delete_response = client.delete(f"/api/v1/jobs/{job_id}", headers=delete_headers)

        assert delete_response.status_code in [403, 404]

        verify_headers = {
            "Authorization": "Bearer client-a",
            "X-Correlation-Id": unique_correlation_id,
        }
        verify_response = client.get(f"/api/v1/jobs/{job_id}", headers=verify_headers)
        assert verify_response.status_code == 200


@pytest.mark.unit
class TestDeleteJobQueueUnavailable:
    """A configured queue that rejects cleanup returns a retryable 503."""

    def test_submission_failure_returns_503(self, client, auth_headers):
        from api.cleanup.dependencies import (  # pylint: disable=import-outside-toplevel
            get_cleanup_job_use_case,
        )
        from main import app  # pylint: disable=import-outside-toplevel

        use_case = MagicMock()
        use_case.execute.side_effect = CleanupSubmissionFailedError("group-1")
        app.dependency_overrides[get_cleanup_job_use_case] = lambda: use_case

        response = client.delete(
            f"/api/v1/jobs/{uuid.uuid4()}",
            headers={
                "Authorization": auth_headers["Authorization"],
                "X-Correlation-Id": auth_headers["X-Correlation-Id"],
            },
        )

        assert response.status_code == 503
        assert response.json()["detail"]["error"] == "CLEANUP_SUBMISSION_FAILED"
        use_case.execute.assert_called_once()
