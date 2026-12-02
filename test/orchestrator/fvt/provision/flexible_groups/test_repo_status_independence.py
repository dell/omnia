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

"""
Tests for Flexible Functional Group Repository-Status Independence.

Test Cases:
- ORCH_FVT_PROVISION_V016: Verify flexible functional group add operation proceeds
  without repo_status.yml.
- ORCH_FVT_PROVISION_V017: Verify flexible functional group configure operation
  proceeds without repo_status.yml.
- ORCH_FVT_PROVISION_V015: Verify standard flows retain blocking repo_status requirement.
"""

# pylint: disable=redefined-outer-name

from pathlib import Path
import pytest
import yaml

from library.functions import TestLogger
from library.vars import TEST_CASES as TC

REPO_ROOT = Path(__file__).resolve().parents[5]
ORCHESTRATOR_ROOT = REPO_ROOT / "src" / "orchestrator"
SETUP_VARS_YML = ORCHESTRATOR_ROOT / "roles" / "orchestrator_setup" / "vars" / "main.yml"
SETUP_TASKS_YML = ORCHESTRATOR_ROOT / "roles" / "orchestrator_setup" / "tasks" / "main.yml"
MANAGE_FG_YML = (
    ORCHESTRATOR_ROOT
    / "playbooks"
    / "functional_groups"
    / "manage_functional_group.yml"
)


def _determine_repo_status_required(run_tags: list[str], required_tags: list[str]) -> bool:
    """Evaluate Jinja2 condition for repo_status requirement."""
    if not run_tags:
        return True
    return bool(set(run_tags) & set(required_tags))


@pytest.fixture(scope="module")
def setup_vars() -> dict:
    """Load orchestrator_setup variables."""
    with open(SETUP_VARS_YML, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@pytest.fixture(scope="module")
def manage_fg_playbook() -> list[dict]:
    """Load manage_functional_group playbook."""
    with open(MANAGE_FG_YML, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


@pytest.mark.fvt
@pytest.mark.order(40006)
class TestFlexibleGroupAddRepoStatusIndependence:
    """ORCH_FVT_PROVISION_V016: Flexible functional group add operation proceeds without repo_status."""

    @pytest.mark.fvt
    @pytest.mark.order(40006)
    def test_manage_functional_group_tag_not_in_repo_status_required_tags(self, setup_vars):
        """FR-6.2, AC-008: manage-functional-group is absent from repo_status_required_tags."""
        tc = TC["flexible_group_add"]
        test_log = TestLogger(tc["title"], tc["id"])
        required_tags = setup_vars.get("repo_status_required_tags", [])
        assert "manage-functional-group" not in required_tags
        test_log.passed("manage-functional-group is absent from repo_status_required_tags")

    @pytest.mark.fvt
    @pytest.mark.order(40006)
    def test_repo_status_not_required_for_add_operation(self, setup_vars):
        """FR-6.2, AC-008: Evaluating manage-functional-group determines repo_status unneeded."""
        tc = TC["flexible_group_add"]
        test_log = TestLogger(tc["title"], tc["id"])
        required_tags = setup_vars.get("repo_status_required_tags", [])
        is_required = _determine_repo_status_required(["manage-functional-group"], required_tags)
        assert is_required is False
        test_log.passed("Evaluating manage-functional-group determines repo_status unneeded")

    @pytest.mark.fvt
    @pytest.mark.order(40006)
    def test_manage_functional_group_playbook_no_repo_status_consumption(self, manage_fg_playbook):
        """FR-6.2, AC-008: manage_functional_group.yml has no repo_status tasks or dependencies."""
        tc = TC["flexible_group_add"]
        test_log = TestLogger(tc["title"], tc["id"])
        play = manage_fg_playbook[0]
        play_yaml = yaml.dump(play, default_flow_style=False)
        assert "repo_status_stat" not in play_yaml
        assert "include_vars" not in play_yaml or "repo_status" not in play_yaml
        test_log.passed("manage_functional_group.yml has no repo_status tasks or dependencies")

    @pytest.mark.fvt
    @pytest.mark.order(40006)
    def test_add_operation_defaults(self, manage_fg_playbook):
        """FR-6.2, AC-008: Default operation is 'add' and publishes both boot and cloud_init."""
        tc = TC["flexible_group_add"]
        test_log = TestLogger(tc["title"], tc["id"])
        play = manage_fg_playbook[0]
        play_vars = play.get("vars", {})
        assert play_vars.get("fg_operation") == "add"
        assert play_vars.get("target_category") == "flexible"
        test_log.passed("Default operation is 'add' and targets 'flexible'")


@pytest.mark.fvt
@pytest.mark.order(40008)
class TestFlexibleGroupConfigureRepoStatusIndependence:
    """ORCH_FVT_PROVISION_V017: Flexible group configure operation proceeds without repo_status."""

    @pytest.mark.fvt
    @pytest.mark.order(40008)
    def test_repo_status_not_required_for_configure_operation(self, setup_vars):
        """FR-6.2, AC-008: Configure under manage-functional-group does not require repo_status."""
        tc = TC["flexible_group_configure"]
        test_log = TestLogger(tc["title"], tc["id"])
        required_tags = setup_vars.get("repo_status_required_tags", [])
        is_required = _determine_repo_status_required(["manage-functional-group"], required_tags)
        assert is_required is False
        test_log.passed("Configure under manage-functional-group does not require repo_status")

    @pytest.mark.fvt
    @pytest.mark.order(40008)
    def test_configure_operation_skips_registration(self, manage_fg_playbook):
        """FR-6.2, AC-008: Configure operation sets registration complete to skip."""
        tc = TC["flexible_group_configure"]
        test_log = TestLogger(tc["title"], tc["id"])
        play = manage_fg_playbook[0]
        play_vars = play.get("vars", {})
        assert "provision_common_registration_complete" in play_vars
        registration_gate = play_vars["provision_common_registration_complete"]
        assert "fg_operation == 'configure'" in registration_gate
        test_log.passed("Configure operation sets registration complete to skip")


@pytest.mark.fvt
@pytest.mark.order(40014)
class TestPredefinedFlowsRepoStatusRequirement:
    """ORCH_FVT_PROVISION_V015: Standard flows retain blocking repo_status requirement."""

    @pytest.mark.fvt
    @pytest.mark.order(40014)
    @pytest.mark.parametrize(
        "standard_tag",
        [
            "provision",
            "execute",
            "pxeboot",
            "precheck",
            "all",
        ],
    )
    def test_standard_flows_require_repo_status(self, setup_vars, standard_tag):
        """FR-6.2, AC-008: Standard content-consuming tags require repo_status.yml."""
        tc = TC["flexible_group_standard_regression"]
        test_log = TestLogger(tc["title"], tc["id"])
        required_tags = setup_vars.get("repo_status_required_tags", [])
        assert standard_tag in required_tags
        assert _determine_repo_status_required([standard_tag], required_tags) is True
        test_log.passed(f"Standard tag '{standard_tag}' requires repo_status.yml")

    @pytest.mark.fvt
    @pytest.mark.order(40014)
    def test_default_no_tag_flow_requires_repo_status(self, setup_vars):
        """FR-6.2, AC-008: Default full lifecycle run (no tags) requires repo_status.yml."""
        tc = TC["flexible_group_standard_regression"]
        test_log = TestLogger(tc["title"], tc["id"])
        required_tags = setup_vars.get("repo_status_required_tags", [])
        assert _determine_repo_status_required([], required_tags) is True
        test_log.passed("Default full lifecycle run requires repo_status.yml")
