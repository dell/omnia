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
Discovery — Non-Functional Idempotency Tests.

Verifies that running the discovery playbook twice produces no errors:
  Precheck is idempotent (second run succeeds)
  Execute is idempotent (TC-NFT-003: equivalent outputs, nothing else changes)
  Cleanup is idempotent (second run succeeds, output stays clean)
"""

import pytest

from library.functions import (
    TestLogger,
    get_discovery_mechanism,
    run_on_host,
    run_playbook,
    check_output_dir_removed,
    check_credentials_removed,
)
from library.functions.discovery_func import (  # pylint: disable=protected-access
    _get_input_path,
    _get_output_path,
)
from library.functions.nft_func import verify
from library.vars import TEST_CASES as TC
from library.vars.common_vars import (
    CREDENTIALS_FILE_NAME,
    PLAYBOOK_ENTRY_POINT,
    PXE_MAPPING_SYMLINK,
)


@pytest.mark.nft
@pytest.mark.idempotency
@pytest.mark.order(70002)
def test_precheck_idempotent(host):
    """DISCOVERY_NFT_004: Verify running precheck twice does not produce errors."""
    tc = TC["precheck_idempotent"]
    tl = TestLogger(tc["title"], tc["id"])

    # First run
    result1 = run_playbook(
        playbook=PLAYBOOK_ENTRY_POINT,
        tag="precheck",
    )
    if not result1["success"]:
        tl.failed(f"First precheck failed (rc={result1['rc']})")
        pytest.fail(f"First precheck failed (rc={result1['rc']})")

    # Second run
    result2 = run_playbook(
        playbook=PLAYBOOK_ENTRY_POINT,
        tag="precheck",
    )

    if result2["success"]:
        tl.passed(
            f"Precheck idempotent: "
            f"run1={result1['duration']:.1f}s, "
            f"run2={result2['duration']:.1f}s."
        )
    else:
        tl.failed(
            f"Precheck not idempotent. "
            f"rc={result2.get('rc')}"
        )

    assert result2["success"], (
        f"Second precheck run failed (rc={result2['rc']})"
    )


# The timestamp and the name of the mapping file (which carries the timestamp) differ on every run.
RUN_SPECIFIC_STATUS_KEYS = ("timestamp:", "bmc_pxe_mapping_file:")


def _execute_state(host):
    """Return what a second run must reproduce: mapping rows, status, credential file hash."""
    output_path = _get_output_path(host)
    mapping = run_on_host(host, f"cat '{output_path}/{PXE_MAPPING_SYMLINK}'").stdout or ""
    status = run_on_host(host, f"cat '{output_path}/discovery_status.yml'").stdout or ""
    digest = run_on_host(
        host, f"sha256sum '{_get_input_path(host)}/{CREDENTIALS_FILE_NAME}'"
    ).stdout or ""
    return {
        "mapping_rows": sorted(line for line in mapping.splitlines() if line.strip()),
        "status": sorted(
            line
            for line in status.splitlines()
            if line.strip() and not line.startswith(RUN_SPECIFIC_STATUS_KEYS)
        ),
        "credentials_sha256": digest.split()[0] if digest.split() else "",
    }


@pytest.mark.nft
@pytest.mark.idempotency
@pytest.mark.order(70004)
def test_execute_idempotent(host):
    """DISCOVERY_NFT_006: Require a second execute run to give equivalent outputs and change nothing else."""
    tc = TC["execute_idempotent"]
    tl = TestLogger(tc["title"], tc["id"])

    mechanism = {"discovery_mechanism": get_discovery_mechanism()}

    # Earlier NFT cleanup runs remove the credentials, so make sure they exist first.
    prepared = run_playbook(
        playbook=PLAYBOOK_ENTRY_POINT, tag="credentials", extra_vars=mechanism
    )
    verify(
        tl,
        prepared["success"],
        "Credentials available for the execute runs.",
        f"Credentials could not be prepared (rc={prepared['rc']})",
    )
    result1 = run_playbook(playbook=PLAYBOOK_ENTRY_POINT, tag="execute", extra_vars=mechanism)
    verify(
        tl,
        result1["success"],
        "First execute run succeeded.",
        f"First execute run failed (rc={result1['rc']})",
    )
    first = _execute_state(host)

    result2 = run_playbook(playbook=PLAYBOOK_ENTRY_POINT, tag="execute", extra_vars=mechanism)
    second = _execute_state(host)

    verify(
        tl,
        result2["success"] and first == second and bool(first["mapping_rows"]),
        f"Execute idempotent: {len(first['mapping_rows'])} mapping rows, status and "
        f"credential file identical (run1={result1['duration']:.1f}s, "
        f"run2={result2['duration']:.1f}s).",
        f"Execute not idempotent: rc={result2['rc']}, "
        f"changed={[key for key, value in first.items() if value != second[key]]}",
    )


@pytest.mark.nft
@pytest.mark.idempotency
@pytest.mark.order(70006)
def test_cleanup_idempotent(host):
    """DISCOVERY_NFT_005: Verify running cleanup twice leaves a clean state."""
    tc = TC["cleanup_idempotent"]
    tl = TestLogger(tc["title"], tc["id"])

    # First cleanup
    result1 = run_playbook(
        playbook=PLAYBOOK_ENTRY_POINT,
        tag="cleanup",
    )
    if not result1["success"]:
        tl.failed(f"First cleanup failed (rc={result1['rc']})")
        pytest.fail(f"First cleanup failed (rc={result1['rc']})")

    # Second cleanup
    result2 = run_playbook(
        playbook=PLAYBOOK_ENTRY_POINT,
        tag="cleanup",
    )

    # Post-check: output and credentials should be removed
    output_check = check_output_dir_removed(host)
    creds_check = check_credentials_removed(host)

    all_ok = (
        result2["success"]
        and output_check["success"]
        and creds_check["success"]
    )

    if all_ok:
        tl.passed(
            f"Cleanup idempotent: "
            f"run1={result1['duration']:.1f}s, "
            f"run2={result2['duration']:.1f}s. "
            f"Output and credentials clean."
        )
    else:
        tl.failed(
            f"Cleanup not idempotent. "
            f"rc={result2.get('rc')}, "
            f"output_clean={output_check['success']}, "
            f"creds_clean={creds_check['success']}"
        )

    assert result2["success"], (
        f"Second cleanup run failed (rc={result2['rc']})"
    )
    assert output_check["success"], "Output directory not clean after cleanup"
    assert creds_check["success"], "Credentials not removed after cleanup"
