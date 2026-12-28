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

"""Unit contract tests for reference Slurm node FG and allow-list (TC-FVT-012).

Covers:
- Parent ER-MAIN-003 FR-6.2 (AC-012): Reference Slurm node FG validation and allow-list
  version comparison
- Security allow-list enforcement: commands outside allow-list are refused
- Daemon version extraction and comparison logic
- Error path: version mismatch fails at functional stage with expected/observed versions
"""

from unittest.mock import MagicMock

from library.functions.fg_validation_func import (
    DEFAULT_FUNCTIONAL_ALLOW_LIST,
    _check_node_functional,
    _check_node_services_and_ci_stages,
    check_fg_reference_slurm_node,
    compare_daemon_version,
    extract_slurm_custom_url,
    extract_slurm_version_from_url,
    fetch_slurm_version_from_custom_url,
    is_reference_slurm_node_group,
    parse_daemon_version,
)


class TestTCFVT012ReferenceSlurmNodeFunctionalCheck:
    """TC-FVT-012: Reference Slurm node FG functional check and allow-list verification."""

    def test_reference_slurm_group_identification(self):
        """Verify is_reference_slurm_node_group identifies reference FG correctly."""
        assert is_reference_slurm_node_group("fg_slurmnode_rhel_10_2_x86_64") is True
        assert is_reference_slurm_node_group("fg_slurm_node_x86_64") is True
        assert is_reference_slurm_node_group("fg_slurm_control_node_x86_64") is False
        assert is_reference_slurm_node_group("slurm_node") is False
        assert is_reference_slurm_node_group("fg_webserver_x86_64") is False

    def test_allow_list_permits_daemon_and_service_commands(self):
        """Verify DEFAULT_FUNCTIONAL_ALLOW_LIST includes required commands."""
        assert "slurmd -V" in DEFAULT_FUNCTIONAL_ALLOW_LIST
        assert "slurmd --version" in DEFAULT_FUNCTIONAL_ALLOW_LIST
        assert "munge -V" in DEFAULT_FUNCTIONAL_ALLOW_LIST
        assert "systemctl is-active slurmd" in DEFAULT_FUNCTIONAL_ALLOW_LIST
        assert "rm -rf /" not in DEFAULT_FUNCTIONAL_ALLOW_LIST

    def test_non_allowlisted_command_rejected(self):
        """GIVEN a command outside the allow-list, THEN execution is refused."""
        mock_host = MagicMock()
        row = {"HOSTNAME": "node1", "EXPECTED_FUNCTIONAL_GROUP": "fg_slurmnode_rhel_10_2_x86_64"}
        ok, detail, stage = _check_node_functional(
            mock_host,
            row,
            expected_packages={"slurm-slurmd": "23.02.7"},
            command_override="cat /etc/shadow",
        )
        assert ok is False
        assert "not in functional allow-list" in detail
        assert stage["result"] == "failed"
        mock_host.run.assert_not_called()

    def test_daemon_version_parsing(self):
        """Verify daemon version extraction from tool output."""
        assert parse_daemon_version("slurm 23.02.7") == "23.02.7"
        assert parse_daemon_version("slurm-slurmd 24.05.0-1.el10") == "24.05.0-1.el10"
        assert parse_daemon_version("munge 0.5.15") == "0.5.15"
        assert parse_daemon_version("") is None

    def test_compare_daemon_version(self):
        """Verify daemon version matching logic."""
        assert compare_daemon_version("23.02.7", "23.02.7") is True
        assert compare_daemon_version("23.02.7", "23.02.7-1.el10") is True
        assert compare_daemon_version("23.02.7", None) is True
        assert compare_daemon_version("23.02.7", "24.05.0") is False

    def test_functional_check_succeeds_when_version_matches(self, monkeypatch):
        """GIVEN matching daemon version, THEN functional check passes."""
        from library.functions import fg_validation_func

        mock_cmd = MagicMock()
        mock_cmd.rc = 0
        mock_cmd.stdout = "slurm 23.02.7\n"
        mock_cmd.stderr = ""
        monkeypatch.setattr(fg_validation_func, "remote_command", lambda *args: mock_cmd)

        mock_host = MagicMock()
        row = {"HOSTNAME": "node1", "EXPECTED_FUNCTIONAL_GROUP": "fg_slurmnode_rhel_10_2_x86_64"}
        ok, detail, stage = _check_node_functional(
            mock_host,
            row,
            expected_packages={"slurm-slurmd": "23.02.7"},
        )
        assert ok is True
        assert "verified" in detail
        assert stage["result"] == "passed"
        assert stage["observed_version"] == "23.02.7"

    def test_functional_check_fails_on_version_mismatch(self, monkeypatch):
        """GIVEN daemon version mismatch with expected package version,
        THEN node fails at functional stage."""
        from library.functions import fg_validation_func

        mock_cmd = MagicMock()
        mock_cmd.rc = 0
        mock_cmd.stdout = "slurm 22.05.8\n"
        mock_cmd.stderr = ""
        monkeypatch.setattr(fg_validation_func, "remote_command", lambda *args: mock_cmd)

        mock_host = MagicMock()
        row = {"HOSTNAME": "node1", "EXPECTED_FUNCTIONAL_GROUP": "fg_slurmnode_rhel_10_2_x86_64"}
        ok, detail, stage = _check_node_functional(
            mock_host,
            row,
            expected_packages={"slurm-slurmd": "23.02.7"},
        )
        assert ok is False
        assert "Version mismatch" in detail
        assert stage["result"] == "failed"
        assert any("expected 23.02.7, observed 22.05.8" in f for f in stage["findings"])

    def test_functional_check_unverifiable_when_no_expected_version(self, monkeypatch):
        """GIVEN package list with unversioned slurm-slurmd and no expected version,
        THEN functional check returns unverifiable rather than passing."""
        from library.functions import fg_validation_func

        mock_cmd = MagicMock()
        mock_cmd.rc = 0
        mock_cmd.stdout = "slurm 23.02.7\n"
        mock_cmd.stderr = ""
        monkeypatch.setattr(fg_validation_func, "remote_command", lambda *args: mock_cmd)

        mock_host = MagicMock()
        row = {"HOSTNAME": "node1", "EXPECTED_FUNCTIONAL_GROUP": "fg_slurmnode_rhel_10_2_x86_64"}
        ok, detail, stage = _check_node_functional(
            mock_host,
            row,
            expected_packages={"slurm-slurmd": None},
        )
        assert ok is False
        assert "No expected version defined" in detail
        assert stage["result"] == "unverifiable"

    def test_extract_slurm_custom_url(self):
        """Verify extraction of slurm_custom repo URL from repo_manager_config structures."""
        cfg = {
            "repositories": {
                "10.2": {
                    "x86_64": {
                        "user_repos": {
                            "slurm_custom": {
                                "url": "http://mirror.example.com/slurm/25.05.2/with_gpu/"
                            }
                        }
                    }
                }
            }
        }
        assert (
            extract_slurm_custom_url(cfg, "x86_64")
            == "http://mirror.example.com/slurm/25.05.2/with_gpu/"
        )
        assert extract_slurm_custom_url({}, "x86_64") is None
        assert extract_slurm_custom_url(None) is None

    def test_extract_slurm_version_from_url(self):
        """Verify extraction of Slurm version from various URL patterns."""
        assert (
            extract_slurm_version_from_url(
                "http://<mirror>/omnia/rhel10.2/x86_64/slurm/25.05.2/with_gpu/"
            )
            == "25.05.2"
        )
        assert (
            extract_slurm_version_from_url(
                "http://10.0.0.1/slurm-23.02.7/el10/x86_64/"
            )
            == "23.02.7"
        )
        assert (
            extract_slurm_version_from_url(
                "https://packages.example.com/slurm/24.05.0/"
            )
            == "24.05.0"
        )
        assert extract_slurm_version_from_url("") is None
        assert extract_slurm_version_from_url(None) is None

    def test_services_and_cloud_init_stages_decoupled(self, monkeypatch):
        """GIVEN cloud-init failure but active services, THEN cloud_init fails and services pass."""
        from library.functions import fg_validation_func

        monkeypatch.setattr(
            fg_validation_func,
            "direct_cloud_init_probe",
            lambda host, row: (False, "status: error (details in log)"),
        )
        mock_cmd = MagicMock()
        mock_cmd.rc = 0
        mock_cmd.stdout = "active\n"
        monkeypatch.setattr(fg_validation_func, "remote_command", lambda *args: mock_cmd)

        mock_host = MagicMock()
        row = {"HOSTNAME": "node1"}
        ci_ok, ci_stage, svc_ok, svc_stage, _ = (
            _check_node_services_and_ci_stages(mock_host, row)
        )
        assert ci_ok is False
        assert ci_stage["result"] == "failed"
        assert any("Cloud-init verification failed" in f for f in ci_stage["findings"])
        assert svc_ok is True
        assert svc_stage["result"] == "passed"
        assert not svc_stage["findings"]

    def test_services_failure_does_not_fail_cloud_init(self, monkeypatch):
        """GIVEN successful cloud-init but inactive service,
        THEN services fails and cloud_init passes."""
        from library.functions import fg_validation_func

        monkeypatch.setattr(
            fg_validation_func,
            "direct_cloud_init_probe",
            lambda host, row: (True, "status: done"),
        )

        def mock_remote_cmd(_host, _row, cmd):
            res = MagicMock()
            if "sshd" in cmd:
                res.rc = 1
                res.stdout = "inactive\n"
            else:
                res.rc = 0
                res.stdout = "active\n"
            return res

        monkeypatch.setattr(fg_validation_func, "remote_command", mock_remote_cmd)

        mock_host = MagicMock()
        row = {"HOSTNAME": "node1"}
        ci_ok, ci_stage, svc_ok, svc_stage, _ = (
            _check_node_services_and_ci_stages(mock_host, row)
        )
        assert ci_ok is True
        assert ci_stage["result"] == "passed"
        assert not ci_stage["findings"]
        assert svc_ok is False
        assert svc_stage["result"] == "failed"
        assert any("sshd" in f for f in svc_stage["findings"])

    def test_reference_slurm_node_handles_non_passed_derivation(self, monkeypatch):
        """GIVEN package derivation is unverifiable or not_applicable,
        THEN functional stage reflects that status instead of passing."""
        from library.functions import fg_validation_func

        mock_host = MagicMock()
        monkeypatch.setattr(
            fg_validation_func,
            "load_runtime_context",
            lambda host: {
                "rows": [
                    {
                        "HOSTNAME": "node1",
                        "SERVICE_TAG": "TAG1",
                        "EXPECTED_FUNCTIONAL_GROUP": "fg_slurmnode_rhel_10_2_x86_64",
                    }
                ]
            },
        )
        monkeypatch.setattr(
            fg_validation_func,
            "_check_node_packages",
            lambda *args: (False, "package check unverifiable"),
        )
        monkeypatch.setattr(
            fg_validation_func,
            "_check_node_services_and_ci_stages",
            lambda *args: (
                True,
                {"result": "passed", "findings": []},
                True,
                {"result": "passed", "findings": []},
                [],
            ),
        )
        monkeypatch.setattr(
            fg_validation_func,
            "derive_expected_packages",
            lambda *args: {"status": "unverifiable", "packages": {}},
        )

        res = check_fg_reference_slurm_node(mock_host)
        assert res["success"] is False
        assert any(
            k == "  node1 functional" and "unverifiable" in v
            for k, v in res["details"]["fields"]
        )

    def test_reference_slurm_node_resolves_version_from_slurm_custom_url(self, monkeypatch):
        """GIVEN unversioned slurm-slurmd and slurm_custom URL in repo_manager_config,
        THEN check_fg_reference_slurm_node derives expected version and verifies matching daemon."""
        from library.functions import fg_validation_func

        mock_host = MagicMock()
        monkeypatch.setattr(
            fg_validation_func,
            "load_runtime_context",
            lambda host: {
                "rows": [
                    {
                        "HOSTNAME": "node1",
                        "SERVICE_TAG": "TAG1",
                        "EXPECTED_FUNCTIONAL_GROUP": "fg_slurmnode_x86_64",
                    }
                ]
            },
        )
        monkeypatch.setattr(
            fg_validation_func,
            "_resolve_package_groups",
            lambda host: {
                "functional_groups": {
                    "fg_slurmnode_x86_64": {
                        "packages": ["slurm-slurmd", "slurm-pam_slurm"]
                    }
                }
            },
        )
        monkeypatch.setattr(
            fg_validation_func,
            "_resolve_repo_manager_config",
            lambda host: {
                "user_repos": {
                    "slurm_custom": {
                        "url": "http://mirror.lan/omnia/rhel10.2/x86_64/slurm/25.05.2/with_gpu/"
                    }
                }
            },
        )
        monkeypatch.setattr(
            fg_validation_func,
            "_check_node_packages",
            lambda *args: (True, "packages verified"),
        )
        monkeypatch.setattr(
            fg_validation_func,
            "_check_node_services_and_ci_stages",
            lambda *args: (
                True,
                {"result": "passed", "findings": []},
                True,
                {"result": "passed", "findings": []},
                [],
            ),
        )

        mock_cmd = MagicMock()
        mock_cmd.rc = 0
        mock_cmd.stdout = "slurm 25.05.2\n"
        mock_cmd.stderr = ""
        monkeypatch.setattr(fg_validation_func, "remote_command", lambda *args: mock_cmd)

        res = check_fg_reference_slurm_node(mock_host)
        assert res["success"] is True
        assert any(
            k == "  node1 functional" and "25.05.2 verified" in v
            for k, v in res["details"]["fields"]
        )

    def test_fetch_slurm_version_from_custom_url_probing(self, monkeypatch):
        """GIVEN custom repository URL without version in path,
        THEN probing the index extracts the Slurm RPM package version."""
        # 1. URL without slurm in path does not extract version from path or match IP
        pmix_url = "http://192.0.2.66/omnia/rhel10.2/x86_64/pmix/without_gpu/"
        assert extract_slurm_version_from_url(pmix_url) is None

        # 2. Mocking HTTP response with index containing slurm-slurmd RPM
        mock_html = (
            "<html><body>"
            "<a href='slurm-25.05.2-1.el10.x86_64.rpm'>slurm</a>"
            "<a href='slurm-slurmd-25.05.2-1.el10.x86_64.rpm'>slurmd</a>"
            "</body></html>"
        )
        mock_resp = MagicMock()
        mock_resp.read.return_value = mock_html.encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = None

        import urllib.request
        monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: mock_resp)

        ver = fetch_slurm_version_from_custom_url(pmix_url)
        assert ver == "25.05.2"

    def test_reference_slurm_node_handles_failed_derivation_propagates_finding(self, monkeypatch):
        """GIVEN package derivation status is failed with finding reason,
        THEN functional stage records failed with the finding preserved."""
        from library.functions import fg_validation_func

        mock_host = MagicMock()
        monkeypatch.setattr(
            fg_validation_func,
            "load_runtime_context",
            lambda host: {
                "rows": [
                    {
                        "HOSTNAME": "node1",
                        "SERVICE_TAG": "TAG1",
                        "EXPECTED_FUNCTIONAL_GROUP": "fg_slurmnode_rhel_10_2_x86_64",
                    }
                ]
            },
        )
        monkeypatch.setattr(
            fg_validation_func,
            "_check_node_packages",
            lambda *args: (True, "packages ok"),
        )
        monkeypatch.setattr(
            fg_validation_func,
            "_check_node_services_and_ci_stages",
            lambda *args: (
                True,
                {"result": "passed", "findings": []},
                True,
                {"result": "passed", "findings": []},
                [],
            ),
        )
        monkeypatch.setattr(
            fg_validation_func,
            "derive_expected_packages",
            lambda *args: {
                "status": "failed",
                "packages": {},
                "finding": "definition missing or unreadable in catalog",
            },
        )

        recorded_nodes = []
        monkeypatch.setattr(
            fg_validation_func.ValidationResultAggregator,
            "add_node_record",
            lambda self, record: recorded_nodes.append(record),
        )

        res = check_fg_reference_slurm_node(mock_host)
        assert res["success"] is False
        assert any(
            k == "  node1 functional" and "functional check failed" in v
            for k, v in res["details"]["fields"]
        )
        assert len(recorded_nodes) == 1
        func_stage = recorded_nodes[0].stages["functional"]
        assert func_stage["result"] == "failed"
        assert any(
            "definition missing or unreadable in catalog" in f
            for f in func_stage["findings"]
        )
