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

# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-CERT-001.5
# ****

"""The BSM API tells clients to use HTTPS only (GH-1985, CG-CERT-001.5)."""

import pytest
from fastapi.testclient import TestClient

from main import app

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("path", ["/health", "/", "/no-such-route"])
def test_every_https_response_carries_hsts(path):
    """GIVEN an HTTPS request WHEN the API answers THEN Strict-Transport-Security is set."""
    response = TestClient(app, base_url="https://testserver").get(path)

    assert response.headers["Strict-Transport-Security"] == (
        "max-age=63072000; includeSubDomains; preload"
    )


def test_plain_http_response_has_no_hsts():
    """GIVEN a plain HTTP request THEN HSTS is not sent (it is only valid over HTTPS)."""
    response = TestClient(app, base_url="http://testserver").get("/health")

    assert "Strict-Transport-Security" not in response.headers
