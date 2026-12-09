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

"""Unit tests for GitLab runner validate setup and credential redaction.

Covers ER-MAIN-003 FR-10.2, AC-023, NFR-3, TC-FVT-019, TC-NFT-011:
- Hosted runner setup and readiness.
- External runner setup, CA trust validation, and TLS enforcement.
- Credential leak detection, redaction, and error sanitization.
"""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

pytest.importorskip("omnia_auto", reason="FVT toolchain (omnia_auto plugin) is not installed")

# pylint: disable=wrong-import-position
from library.functions import (
    check_gitlab_runner_token_redaction,
    check_gitlab_runner_validate_setup,
    redact_gitlab_credentials,
    verify_custom_ca_trust,
)

pytestmark = pytest.mark.unit


def _token(prefix: str) -> str:
    """Return a token-shaped test value built dynamically (no literal secret in source)."""
    return f"{prefix}-" + "abcdefghij" + "1234567890"


class TestGitlabRunnerValidateSetup:
    """Unit test suite for check_gitlab_runner_validate_setup (TC-FVT-019)."""

    def test_hosted_runner_online_success(self):
        """Hosted mode: running runner container yields READY status."""
        host = object()
        mode_data = {"success": True, "mode": "hosted", "config": {}}
        container_data = {
            "success": True,
            "container": "gitlab-runner",
            "details": "Container running: Up 2 hours",
        }

        with patch(
            "library.functions.gitlab_runner_validate_func.resolve_gitlab_mode",
            return_value=mode_data,
        ), patch(
            "library.functions.gitlab_func.check_gitlab_runner_container",
            return_value=container_data,
        ):
            res = check_gitlab_runner_validate_setup(host)

        assert res["success"] is True
        assert not res["failures"]
        field_dict = dict(res["fields"])
        readiness_key = [k for k in field_dict if "Validate stage execution readiness" in k][0]
        assert field_dict[readiness_key] == "READY"

    def test_hosted_runner_container_stopped_fails(self):
        """Hosted mode: stopped runner container yields NOT READY and failure."""
        host = object()
        mode_data = {"success": True, "mode": "hosted", "config": {}}
        container_data = {
            "success": False,
            "container": "gitlab-runner",
            "error": "Container exists but not running",
        }

        with patch(
            "library.functions.gitlab_runner_validate_func.resolve_gitlab_mode",
            return_value=mode_data,
        ), patch(
            "library.functions.gitlab_func.check_gitlab_runner_container",
            return_value=container_data,
        ):
            res = check_gitlab_runner_validate_setup(host)

        assert res["success"] is False
        assert any("not running" in f.lower() for f in res["failures"])

    def test_external_runner_online_with_custom_ca_success(self):
        """External mode: valid CA trust and online runner yield READY status."""
        host = object()
        mode_data = {
            "success": True,
            "mode": "external",
            "config": {"gitlab_ca_cert_path": "/etc/pki/tls/certs/gitlab-ca.pem"},
        }
        runner_data = {"success": True, "failures": []}

        def fake_cmd(_h, cmd_key, **_kw):
            if cmd_key == "file_stat":
                return SimpleNamespace(rc=0, stdout="0 0644\n")
            if cmd_key == "ca_cert_format":
                return SimpleNamespace(
                    rc=0,
                    stdout="-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n",
                )
            return SimpleNamespace(rc=1, stdout="")

        with patch(
            "library.functions.gitlab_runner_validate_func.resolve_gitlab_mode",
            return_value=mode_data,
        ), patch(
            "library.functions.gitlab_external_func.check_external_runner",
            return_value=runner_data,
        ), patch(
            "library.functions.gitlab_runner_validate_func.run_cmd",
            side_effect=fake_cmd,
        ):
            res = check_gitlab_runner_validate_setup(host)

        assert res["success"] is True
        field_dict = dict(res["fields"])
        tls_key = [k for k in field_dict if "TLS certificate validation" in k][0]
        assert "enforced" in field_dict[tls_key]

    def test_external_runner_no_online_runner_fails(self):
        """External mode: zero online runners reports clear actionable failure."""
        host = object()
        mode_data = {"success": True, "mode": "external", "config": {}}
        runner_data = {
            "success": False,
            "failures": ["Online runners: NONE ONLINE"],
        }

        with patch(
            "library.functions.gitlab_runner_validate_func.resolve_gitlab_mode",
            return_value=mode_data,
        ), patch(
            "library.functions.gitlab_external_func.check_external_runner",
            return_value=runner_data,
        ):
            res = check_gitlab_runner_validate_setup(host)

        assert res["success"] is False
        assert any("NONE ONLINE" in f for f in res["failures"])

    def test_external_runner_invalid_ca_ownership_fails(self):
        """External mode: non-root owned CA certificate bundle is rejected."""
        host = object()
        mode_data = {
            "success": True,
            "mode": "external",
            "config": {"gitlab_ca_cert_path": "/certs/ca.pem"},
        }
        runner_data = {"success": True, "failures": []}

        def fake_cmd(_h, cmd_key, **_kw):
            if cmd_key == "file_stat":
                return SimpleNamespace(rc=0, stdout="1000 0644\n")
            return SimpleNamespace(rc=0, stdout="-----BEGIN CERTIFICATE-----\n")

        with patch(
            "library.functions.gitlab_runner_validate_func.resolve_gitlab_mode",
            return_value=mode_data,
        ), patch(
            "library.functions.gitlab_external_func.check_external_runner",
            return_value=runner_data,
        ), patch(
            "library.functions.gitlab_runner_validate_func.run_cmd",
            side_effect=fake_cmd,
        ):
            res = check_gitlab_runner_validate_setup(host)

        assert res["success"] is False
        assert any("root-owned" in f for f in res["failures"])

    def test_external_runner_permissive_ca_mode_fails(self):
        """External mode: overly permissive CA permissions (>0644) are rejected."""
        host = object()
        mode_data = {
            "success": True,
            "mode": "external",
            "config": {"gitlab_ca_cert_path": "/certs/ca.pem"},
        }
        runner_data = {"success": True, "failures": []}

        def fake_cmd(_h, _k, **_kw):
            return SimpleNamespace(rc=0, stdout="0 0777\n")

        with patch(
            "library.functions.gitlab_runner_validate_func.resolve_gitlab_mode",
            return_value=mode_data,
        ), patch(
            "library.functions.gitlab_external_func.check_external_runner",
            return_value=runner_data,
        ), patch(
            "library.functions.gitlab_runner_validate_func.run_cmd",
            side_effect=fake_cmd,
        ):
            res = check_gitlab_runner_validate_setup(host)

        assert res["success"] is False
        assert any("exceeds 0644" in f for f in res["failures"])

    def test_unsupported_gitlab_mode_fails_safely(self):
        """Unsupported or invalid mode is caught and reported safely."""
        host = object()
        mode_data = {"success": True, "mode": "kubernetes", "config": {}}

        with patch(
            "library.functions.gitlab_runner_validate_func.resolve_gitlab_mode",
            return_value=mode_data,
        ):
            res = check_gitlab_runner_validate_setup(host)

        assert res["success"] is False
        assert any("unsupported" in f for f in res["failures"])

    def test_mode_resolution_failure_is_reported_safely(self):
        """Failure to resolve gitlab_mode returns structured blocked result."""
        host = object()
        mode_data = {
            "success": False,
            "error": "Failed to read build_stream_config.yml",
        }

        with patch(
            "library.functions.gitlab_runner_validate_func.resolve_gitlab_mode",
            return_value=mode_data,
        ):
            res = check_gitlab_runner_validate_setup(host)

        assert res["success"] is False
        assert any("build_stream_config.yml" in f for f in res["failures"])


class TestGitlabRunnerTokenRedaction:
    """Unit test suite for check_gitlab_runner_token_redaction (TC-NFT-011)."""

    def test_clean_output_passes(self):
        """Logs with standard execution details contain zero problems."""
        clean_text = (
            "2026-12-09 INFO: GitLab runner initialized\n"
            "2026-12-09 INFO: Connected to pipeline endpoint\n"
            "2026-12-09 INFO: Validate stage completed successfully\n"
        )
        res = check_gitlab_runner_token_redaction(object(), candidate_text=clean_text)
        assert res["success"] is True
        assert res["scanned_lines"] == 3
        assert not res["problems"]

    def test_gitlab_personal_access_token_detected(self):
        """Presence of glpat token canary is detected as a budget breach."""
        leaked_token = _token("glpat")
        dirty_text = f"2026-12-09 DEBUG: auth header: token={leaked_token}\n"
        res = check_gitlab_runner_token_redaction(object(), candidate_text=dirty_text)
        assert res["success"] is False
        assert any("GitLab token pattern detected at line 1" in p for p in res["problems"])
        assert leaked_token not in res["error"]

    def test_gitlab_runner_token_detected(self):
        """Presence of glrt runner token canary is detected as a budget breach."""
        leaked_token = _token("glrt")
        dirty_text = f"2026-12-09 INFO: register --token {leaked_token}\n"
        res = check_gitlab_runner_token_redaction(object(), candidate_text=dirty_text)
        assert res["success"] is False
        assert any("GitLab token pattern detected at line 1" in p for p in res["problems"])
        assert leaked_token not in res["error"]

    def test_private_key_detected(self):
        """Presence of private key material is detected as a budget breach."""
        beg = "-----" + "BEGIN RSA PRIVATE KEY" + "-----"
        end = "-----" + "END RSA PRIVATE KEY" + "-----"
        dirty_text = (
            f"2026-12-09 DEBUG: loading key:\n"
            f"{beg}\n"
            f"MIIEowIBAAKCAQEA0\n"
            f"{end}\n"
        )
        res = check_gitlab_runner_token_redaction(object(), candidate_text=dirty_text)
        assert res["success"] is False
        assert any("private key pattern detected at line 2" in p for p in res["problems"])

    def test_redact_gitlab_credentials_sanitizes_values(self):
        """redact_gitlab_credentials sanitizes all sensitive patterns."""
        pat = _token("glpat")
        rt = _token("glrt")
        raw = f"GitLab PAT: {pat}, Runner token: {rt}, Bearer: Bearer secret123456"
        clean = redact_gitlab_credentials(raw)

        assert pat not in clean
        assert rt not in clean
        assert "[REDACTED_GITLAB_TOKEN]" in clean
        assert "[REDACTED_RUNNER_TOKEN]" in clean
        assert "Bearer [REDACTED]" in clean

    def test_verify_custom_ca_trust_empty_path(self):
        """Empty CA path uses system trust store with TLS verified."""
        ok, msg, details = verify_custom_ca_trust(object(), "")
        assert ok is True
        assert "system default trust store" in msg
        assert details["tls_verified"] is True
        assert details["custom_ca"] is False
