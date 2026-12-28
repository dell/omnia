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

"""Unit contracts for the standalone ER-BSM-005 lab GitLab host tool."""

import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

TOOLS = Path(__file__).parents[3] / "tools"
SCRIPT = TOOLS / "prepare_external_gitlab_rhel.sh"
README = TOOLS / "README.md"


def _run(*arguments: str, **environment: str) -> subprocess.CompletedProcess:
    env = {"PATH": os.environ["PATH"], "CI": "true", **environment}
    return subprocess.run(
        [str(SCRIPT), *arguments], capture_output=True, text=True, env=env, check=False
    )


def test_tool_accepts_only_check_and_install_actions():
    """GIVEN the governed action contract THEN an additional action fails before host checks."""
    result = _run(
        GITLAB_PREP_ACTION="bootstrap",
        GITLAB_PREP_VERSION="19.6.1",
        GITLAB_PREP_URL="https://gitlab.example.test",
        GITLAB_PREP_SOURCE_CIDR="10.20.0.0/16",
        GITLAB_PREP_TLS_MODE="lab",
    )
    assert result.returncode != 0
    assert "must be 'check' or 'install'" in result.stderr


def test_tool_rejects_command_line_configuration():
    """GIVEN a command-line option THEN it is refused before reading host state."""
    result = _run("--action=check")
    assert result.returncode != 0
    assert "command-line configuration is not accepted" in result.stderr


@pytest.mark.parametrize("version", ["18.11.0", "20.0.0", "19", "19.6", "19.6.1-1"])
def test_tool_rejects_unpinned_or_non_19_versions(version):
    """GIVEN an unsupported package version THEN it fails before host mutation."""
    result = _run(
        GITLAB_PREP_ACTION="check",
        GITLAB_PREP_VERSION=version,
        GITLAB_PREP_URL="https://gitlab.example.test",
        GITLAB_PREP_SOURCE_CIDR="10.20.0.0/16",
        GITLAB_PREP_TLS_MODE="lab",
    )
    assert result.returncode != 0
    assert "pinned GitLab 19.x.y version" in result.stderr


def test_check_path_contains_no_mutating_dispatch():
    """GIVEN the check action THEN install and identity mutation stay behind action guards."""
    source = SCRIPT.read_text(encoding="utf-8")
    main = source[source.index("main() {") :]
    assert 'if [[ "${ACTION}" == "install" ]]' in main
    assert 'if [[ "${ACTION}" == "check" ]]; then run_identity check; else run_identity apply; fi' in main
    assert "install_repository" in main and "configure_firewall" in main


def test_prerequisite_matrix_covers_every_governed_boundary():
    """GIVEN the internal matrix THEN every required host boundary is represented."""
    matrix = README.read_text(encoding="utf-8")
    for boundary in (
        "RHEL 10.x",
        "4 CPU, 8 GiB, 20 GiB",
        "SELinux enforcing",
        "Clock synchronized",
        "GPG-verified repository",
        "TLS 1.2+",
        "source network",
        "Health check",
        "Automation account",
        "api` and `write_repository",
        "`external` Runner mode",
        "`oim` Runner mode",
    ):
        assert boundary in matrix
