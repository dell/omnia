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

# pylint: disable=redefined-outer-name

"""Contract tests: Slurm controller PID/log files and StateSaveLocation permissions.

CG-768/769: PID and log files must not be world-readable (0755).
CG-417: StateSaveLocation must be restricted to the Slurm user (0700).
CG-290/292: Shell variables must be quoted in mkdir, chown, chmod, touch.

These tests parse the generated cloud-init template to verify that:
1. chmod uses 0640 for PID/log files and 0700 for StateSaveLocation.
2. All shell variable references in mkdir/chown/chmod/touch are double-quoted.
"""

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
TEMPLATE_PATH = (
    REPO_ROOT
    / "src"
    / "orchestrator"
    / "roles"
    / "provision_common"
    / "templates"
    / "metadata_svc"
    / "ms-group-slurm_control_node_x86_64.yaml.j2"
)


@pytest.fixture(scope="module")
def template_content():
    """Read the Slurm control node cloud-init template."""
    return TEMPLATE_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def slurmdbd_script(template_content):
    """Extract the 02_slurmdbd_setup.sh script content."""
    match = re.search(
        r"02_slurmdbd_setup\.sh.*?content:\s*\|\n(.*?)(?=\n\s+- path:|\Z)",
        template_content,
        re.DOTALL,
    )
    assert match, "Could not find 02_slurmdbd_setup.sh in template"
    return match.group(1)


@pytest.fixture(scope="module")
def slurmctld_script(template_content):
    """Extract the 03_slurmctld_setup.sh script content."""
    match = re.search(
        r"03_slurmctld_setup\.sh.*?content:\s*\|\n(.*?)(?=\n\s+- path:|\Z)",
        template_content,
        re.DOTALL,
    )
    assert match, "Could not find 03_slurmctld_setup.sh in template"
    return match.group(1)


class TestSlurmdbdPermissions:
    """CG-768/769: SlurmDBD PID and log file permissions."""

    def test_pid_file_mode_is_0640(self, slurmdbd_script):
        """Verify that SlurmDBD PidFile mode is set to 0640."""
        matches = re.findall(r'chmod\s+-v\s+(\S+)\s+.*PidFile', slurmdbd_script)
        assert matches, "No chmod for PidFile found in slurmdbd script"
        for mode in matches:
            mode_clean = mode.strip('"')
            assert mode_clean == "0640", (
                f"SlurmDBD PidFile mode must be 0640, got {mode_clean}"
            )

    def test_log_file_mode_is_0640(self, slurmdbd_script):
        """Verify that SlurmDBD LogFile mode is set to 0640."""
        matches = re.findall(r'chmod\s+-v\s+(\S+)\s+.*LogFile', slurmdbd_script)
        assert matches, "No chmod for LogFile found in slurmdbd script"
        for mode in matches:
            mode_clean = mode.strip('"')
            assert mode_clean == "0640", (
                f"SlurmDBD LogFile mode must be 0640, got {mode_clean}"
            )


class TestSlurmctldPermissions:
    """CG-768/769/417: Slurmctld permissions."""

    def test_state_save_location_mode_is_0700(self, slurmctld_script):
        """Verify that Slurmctld StateSaveLocation mode is set to 0700 (CG-417)."""
        matches = re.findall(
            r'chmod\s+-v\s+(\S+)\s+.*StateSaveLocation', slurmctld_script
        )
        assert matches, "No chmod for StateSaveLocation found"
        for mode in matches:
            mode_clean = mode.strip('"')
            assert mode_clean == "0700", (
                f"StateSaveLocation mode must be 0700, got {mode_clean}"
            )

    def test_pid_file_mode_is_0640(self, slurmctld_script):
        """Verify that Slurmctld PidFile mode is set to 0640 (CG-768/769)."""
        matches = re.findall(
            r'chmod\s+-v\s+(\S+)\s+.*SlurmctldPidFile', slurmctld_script
        )
        assert matches, "No chmod for SlurmctldPidFile found"
        for mode in matches:
            mode_clean = mode.strip('"')
            assert mode_clean == "0640", (
                f"SlurmctldPidFile mode must be 0640, got {mode_clean}"
            )

    def test_log_file_mode_is_0640(self, slurmctld_script):
        """Verify that Slurmctld LogFile mode is set to 0640 (CG-768/769)."""
        matches = re.findall(
            r'chmod\s+-v\s+(\S+)\s+.*SlurmctldLogFile', slurmctld_script
        )
        assert matches, "No chmod for SlurmctldLogFile found"
        for mode in matches:
            mode_clean = mode.strip('"')
            assert mode_clean == "0640", (
                f"SlurmctldLogFile mode must be 0640, got {mode_clean}"
            )


class TestShellVariableQuoting:
    """CG-290/292: Shell variables in mkdir/chown/chmod/touch must be quoted."""

    DANGEROUS_CMDS = ["mkdir", "chmod", "chown", "touch"]

    @pytest.mark.parametrize("script_fixture", ["slurmdbd_script", "slurmctld_script"])
    def test_no_unquoted_variables_in_dangerous_commands(
        self, script_fixture, request
    ):
        """Verify that all shell variables and command substitutions in
        mkdir/chown/chmod/touch are quoted."""
        script = request.getfixturevalue(script_fixture)
        violations = []
        for i, line in enumerate(script.splitlines(), 1):
            stripped = line.strip()
            if not any(stripped.startswith(cmd) for cmd in self.DANGEROUS_CMDS):
                continue
            # Check for unquoted $Variable references
            unquoted_vars = re.findall(r'(?<!")\$\w+(?!")', stripped)
            for var in unquoted_vars:
                quoted_pattern = f'"[^"]*\\{var}[^"]*"'
                if not re.search(quoted_pattern, stripped):
                    violations.append(
                        f"Line {i}: {stripped} (unquoted var: {var})"
                    )
            # Check for unquoted command substitutions $(...) not inside
            # double quotes. A properly quoted form is "$(dirname "$Var")".
            for match in re.finditer(r'\$\(', stripped):
                pos = match.start()
                # Walk backwards to see if we are inside double quotes
                in_quotes = False
                for ch in stripped[:pos]:
                    if ch == '"':
                        in_quotes = not in_quotes
                if not in_quotes:
                    violations.append(
                        f"Line {i}: {stripped} "
                        f"(unquoted command substitution at col {pos})"
                    )
        assert not violations, (
            "Unquoted shell variables or command substitutions "
            "in dangerous commands:\n" + "\n".join(violations)
        )
