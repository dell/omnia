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

"""Orchestrator external-contract (Phase 3) test messages."""

_BORDER = "\u2550" * 74

TEST_LOG_MSGS = {
    "contract_remote_oim_ready": "External OIM ready: {details}",
    "contract_remote_oim_failed": "External OIM not ready: {error}",
    "contract_remote_repo_manager_started": (
        "Running repo_manager on external OIM {ip} (tags={tags})"
    ),
    "contract_remote_repo_manager_failed": (
        "repo_manager failed on external OIM (rc={rc}, duration={duration:.1f}s)"
    ),
    "contract_remote_fetch_failed": (
        "Failed to fetch repo_status.yml from external OIM: {error}"
    ),
    "contract_remote_imgbm_failed": (
        "image_build_manager failed on external OIM (rc={rc}, error={error})"
    ),
    "contract_remote_build_fetch_failed": (
        "Failed to fetch build_status.yml from external OIM: {error}"
    ),
    "orchestrator_config_update_failed": (
        "Failed to update orchestrator config with external contract paths: {error}"
    ),
}

TEST_ASSERT_MSGS = {
    "contract_remote_oim_not_ready": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 EXTERNAL OIM IS NOT READY\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 {error}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Verify the external OIM IP in test_config.yml (external_oim.ip)\n"
        "\u2551   2. Verify SSH credentials in test_creds.yml (external_oim_password)\n"
        "\u2551   3. Verify Omnia source and venv exist on the external OIM\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),
    "contract_remote_repo_manager_failed": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 REPO MANAGER FAILED ON EXTERNAL OIM\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 External OIM: {ip}\n"
        "\u2551 Tags: {tags}\n"
        "\u2551 Exit code: {rc}\n"
        "\u2551 Duration: {duration:.1f}s\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. SSH to {ip} and check repo_manager logs\n"
        "\u2551   2. Verify Pulp is running on the external OIM\n"
        "\u2551   3. Try running repo_manager manually on {ip}\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),
    "contract_remote_fetch_failed": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 FAILED TO FETCH repo_status.yml FROM EXTERNAL OIM\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 External OIM: {ip}\n"
        "\u2551 Remote path: {remote_path}\n"
        "\u2551 Error: {error}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. SSH to {ip} and check if {remote_path} exists\n"
        "\u2551   2. Verify repo_manager completed successfully\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),
    "contract_remote_imgbm_failed": (
        "image_build_manager failed on external OIM (rc={rc})\n"
        "HOW TO FIX:\n"
        "  1. SSH to the external OIM and check image_build_manager logs\n"
        "  2. Verify repo_manager completed and repo_status.yml exists on the external OIM\n"
        "  3. Verify registry and MinIO are prepared on the external OIM"
    ),
    "contract_remote_build_fetch_failed": (
        "Failed to fetch build_status.yml from external OIM: {error}\n"
        "HOW TO FIX:\n"
        "  1. SSH to the external OIM and check if build_status.yml exists\n"
        "  2. Verify image_build_manager completed successfully on the external OIM"
    ),
    "orchestrator_config_update_failed": (
        "Failed to update orchestrator_config.yml with external contract paths: {error}\n"
        "HOW TO FIX:\n"
        "  1. Check that the orchestrator config file exists at the OMNIA_DATA_PATH\n"
        "  2. Verify file permissions allow write access"
    ),
}
