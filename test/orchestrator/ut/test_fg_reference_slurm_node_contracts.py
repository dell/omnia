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
- Parent ER-MAIN-003 FR-6.2 (AC-012): Reference Slurm node FG validation and allow-list version comparison
- Security allow-list enforcement: commands outside allow-list are refused
- Daemon version extraction and comparison logic
- Error path: version mismatch fails at functional stage with expected/observed versions
"""

from unittest.mock import MagicMock

import pytest

from library.functions.fg_validation_func import (
    DEFAULT_FUNCTIONAL_ALLOW_LIST,
    _check_node_functional,
    compare_daemon_version,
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
