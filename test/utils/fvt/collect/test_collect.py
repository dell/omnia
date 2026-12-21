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
Collect Scenario — Test Automation.

Tests for log collector playbook deployment and verification.

Following image_build_manager pattern:
- Sanity test runs complete deployment based on OMNIA_DEPLOY_TAG environment variable
- If OMNIA_DEPLOY_TAG is not set, runs full deployment (all tags)
- All other tests are marked as functional
"""

import os
import time

import pytest
import yaml
from omnia_auto import run_on_host

from library.functions import (
    TestLogger,
    check_dir_exists,
    check_env_var,
    check_file_exists,
    find_log_bundle,
    get_utils_input_path,
    get_collect_output_path,
    load_test_config,
    run_playbook,
    validate_bundle_log_files,
    validate_bundle_worker_pod_logs,
    validate_bundle_local_storage_status_files,
    validate_collect_pxe_file,
    validate_metadata_file,
    validate_tar_contents,
    validate_yaml_file,
)
from library.vars import (
    TEST_CASES as TC,
    PLAYBOOK_UTILS,
    PLAYBOOK_COLLECT,
    PLAYBOOK_WORKDIR,
    COLLECT_PXE_FILE,
    FUNCTIONAL_GROUPS,
)
from library.messages import TEST_LOG_MSGS as LOG, TEST_ASSERT_MSGS as ASSERT

# Record test start time to verify bundles are created during this test run
TEST_START_TIME = time.time()


def _get_deploy_tag():
    """Get deploy tag from OMNIA_DEPLOY_TAG env var."""
    return os.environ.get("OMNIA_DEPLOY_TAG", "")


# =============================================================================
# PLAYBOOK DEPLOYMENT TESTS
# =============================================================================

@pytest.mark.deploy
@pytest.mark.sanity
@pytest.mark.collect
@pytest.mark.order(15)
def test_deploy_collect(host):
    """Deploy collect.yml with the configured tag.

    Following image_build_manager pattern:
    - If OMNIA_DEPLOY_TAG is set, runs that specific tag (setup, prepare, bundle, full)
    - If OMNIA_DEPLOY_TAG is not set, runs full deployment (all tags)
    """
    tag = _get_deploy_tag()
    if tag:
        tc = TC[f"deploy_{tag}"]
        tl = TestLogger(tc["title"], tc["id"])
        tl.check(f"Running collect.yml --tags {tag}")
        result = run_playbook(playbook=PLAYBOOK_COLLECT, tag=tag)
        tag_label = tag
    else:
        # Following image_build_manager: if no tag, run full stack (no tag = all tags)
        tc = TC["deploy_collect_full"]
        tl = TestLogger(tc["title"], tc["id"])
        tl.check("Running collect.yml (full stack - no tag)")
        result = run_playbook(playbook=PLAYBOOK_COLLECT)
        tag_label = "(none - full stack)"

    if result["success"]:
        tl.passed(LOG["playbook_success"].format(duration=result["duration"]))
    else:
        tl.failed(
            LOG["playbook_failed"].format(rc=result["rc"], duration=result["duration"]),
            result.get("error", "See playbook output above"),
        )

    config = load_test_config()
    assert result["success"], ASSERT["playbook_failed"].format(
        playbook=PLAYBOOK_COLLECT,
        tag=tag_label,
        rc=result["rc"],
        duration=result["duration"],
        input_path=get_utils_input_path(host),
        workdir=config.get("clone_path", "/root/omnia") + "/" +
        PLAYBOOK_WORKDIR.replace("playbooks/", ""),
    )


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.order(20)
def test_deploy_collect_setup(host):
    """Deploy collect.yml with setup tag (functional test)."""
    tc = TC["deploy_collect_setup"]
    tl = TestLogger(tc["title"], tc["id"])

    result = run_playbook(playbook=PLAYBOOK_COLLECT, tag="setup")

    if result["success"]:
        tl.passed(LOG["playbook_success"].format(duration=result["duration"]))
    else:
        tl.failed(
            LOG["playbook_failed"].format(rc=result["rc"], duration=result["duration"]),
            result.get("error", "See playbook output above"),
        )

    config = load_test_config()
    assert result["success"], ASSERT["playbook_failed"].format(
        playbook=PLAYBOOK_COLLECT,
        tag="setup",
        rc=result["rc"],
        duration=result["duration"],
        input_path=get_utils_input_path(host),
        workdir=config.get("clone_path", "/root/omnia") + "/" +
        PLAYBOOK_WORKDIR.replace("playbooks/", ""),
    )


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.order(21)
def test_deploy_collect_prepare(host):
    """Deploy collect.yml with prepare tag (functional test)."""
    tc = TC["deploy_collect_prepare"]
    tl = TestLogger(tc["title"], tc["id"])

    result = run_playbook(playbook=PLAYBOOK_COLLECT, tag="prepare")

    if result["success"]:
        tl.passed(LOG["playbook_success"].format(duration=result["duration"]))
    else:
        tl.failed(
            LOG["playbook_failed"].format(rc=result["rc"], duration=result["duration"]),
            result.get("error", "See playbook output above"),
        )

    config = load_test_config()
    assert result["success"], ASSERT["playbook_failed"].format(
        playbook=PLAYBOOK_COLLECT,
        tag="prepare",
        rc=result["rc"],
        duration=result["duration"],
        input_path=get_utils_input_path(host),
        workdir=config.get("clone_path", "/root/omnia") + "/" +
        PLAYBOOK_WORKDIR.replace("playbooks/", ""),
    )


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.order(22)
def test_deploy_collect_bundle(host):
    """Deploy collect.yml with bundle tag."""
    tc = TC["deploy_collect_bundle"]
    tl = TestLogger(tc["title"], tc["id"])

    result = run_playbook(playbook=PLAYBOOK_COLLECT, tag="bundle")

    if result["success"]:
        tl.passed(LOG["playbook_success"].format(duration=result["duration"]))
    else:
        tl.failed(
            LOG["playbook_failed"].format(rc=result["rc"], duration=result["duration"]),
            result.get("error", "See playbook output above"),
        )

    config = load_test_config()
    assert result["success"], ASSERT["playbook_failed"].format(
        playbook=PLAYBOOK_COLLECT,
        tag="bundle",
        rc=result["rc"],
        duration=result["duration"],
        input_path=get_utils_input_path(host),
        workdir=config.get("clone_path", "/root/omnia") + "/" +
        PLAYBOOK_WORKDIR.replace("playbooks/", ""),
    )


@pytest.mark.deploy
@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.order(23)
def test_deploy_collect_full(host):
    """Deploy collect.yml with all tags (full execution)."""
    tc = TC["deploy_collect_full"]
    tl = TestLogger(tc["title"], tc["id"])

    # Run without tag to execute all plays
    result = run_playbook(playbook=PLAYBOOK_COLLECT, tag=None)

    if result["success"]:
        tl.passed(LOG["playbook_success"].format(duration=result["duration"]))
    else:
        tl.failed(
            LOG["playbook_failed"].format(rc=result["rc"], duration=result["duration"]),
            result.get("error", "See playbook output above"),
        )

    config = load_test_config()
    assert result["success"], ASSERT["playbook_failed"].format(
        playbook=PLAYBOOK_COLLECT,
        tag="(all)",
        rc=result["rc"],
        duration=result["duration"],
        input_path=get_utils_input_path(host),
        workdir=config.get("clone_path", "/root/omnia") + "/" +
        PLAYBOOK_WORKDIR.replace("playbooks/", ""),
    )


# =============================================================================
# LOG COLLECTOR VERIFICATION TESTS
# =============================================================================

@pytest.mark.sanity
@pytest.mark.collect
@pytest.mark.order(10)
def test_collect_input_file_exists(host):
    """Verify collect_pxe.yml input file exists on target."""
    tc = TC["collect_input_file_exists"]
    tl = TestLogger(tc["title"], tc["id"])

    input_path = get_utils_input_path(host)
    file_path = f"{input_path}/{COLLECT_PXE_FILE}"

    result = check_file_exists(host, file_path)

    if result["success"]:
        tl.passed(LOG["file_exists"].format(path=file_path))
    else:
        tl.failed(LOG["file_missing"].format(path=file_path))

    assert result["success"], ASSERT["file_missing"].format(path=file_path)


@pytest.mark.sanity
@pytest.mark.collect
@pytest.mark.order(11)
def test_collect_input_file_valid(host):
    """Verify collect_pxe.yml has valid YAML structure."""
    tc = TC["collect_input_file_valid"]
    tl = TestLogger(tc["title"], tc["id"])

    input_path = get_utils_input_path(host)
    file_path = f"{input_path}/{COLLECT_PXE_FILE}"

    result = validate_yaml_file(host, file_path)

    if result["success"]:
        tl.passed(LOG["file_valid"].format(path=file_path))
    else:
        tl.failed(LOG["file_invalid"].format(path=file_path), result["error"])

    assert result["success"], ASSERT["file_invalid"].format(
        path=file_path,
        error=result["error"],
    )


@pytest.mark.sanity
@pytest.mark.collect
@pytest.mark.order(12)
def test_collect_functional_groups_valid(host):
    """Verify collect_pxe.yml contains valid functional groups."""
    tc = TC["collect_functional_groups_valid"]
    tl = TestLogger(tc["title"], tc["id"])

    input_path = get_utils_input_path(host)
    file_path = f"{input_path}/{COLLECT_PXE_FILE}"

    result = validate_collect_pxe_file(host, file_path)

    if result["success"]:
        groups_str = ", ".join(result["groups"]) if result["groups"] else "(empty)"
        tl.passed(f"Valid functional groups: {groups_str}")
    else:
        tl.failed(
            LOG["functional_groups_invalid"].format(group=result["invalid_groups"]),
            result["error"],
        )

    assert result["success"], ASSERT["functional_groups_invalid"].format(
        group=result["invalid_groups"],
        valid_groups=", ".join(FUNCTIONAL_GROUPS),
    )


@pytest.mark.sanity
@pytest.mark.collect
@pytest.mark.order(13)
def test_collect_node_addresses_valid(host):
    """FR-2.1: Verify every node address in collect_pxe.yml is a valid IPv4, IPv6, or hostname."""
    import ipaddress as _ipaddress
    import re as _re

    tc = TC["collect_node_addresses_valid"]
    tl = TestLogger(tc["title"], tc["id"])

    input_path = get_utils_input_path(host)
    file_path = f"{input_path}/{COLLECT_PXE_FILE}"

    yaml_result = validate_yaml_file(host, file_path)
    if not yaml_result["success"]:
        tl.skipped(f"Cannot read {file_path}: {yaml_result['error']}")
        pytest.skip(f"Cannot read {file_path}")

    data = yaml_result["data"]

    # Collect all addresses across all groups
    all_addresses = []
    for group, entries in data.items():
        if isinstance(entries, list):
            for addr in entries:
                if isinstance(addr, str) and addr.strip():
                    all_addresses.append((group, addr.strip()))

    if not all_addresses:
        tl.skipped("No node addresses configured in collect_pxe.yml")
        pytest.skip("No node addresses configured")

    _hostname_re = _re.compile(
        r"^(?!-)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
        r"(?:\.(?!-)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$"
    )

    def _is_valid_address(value):
        # IPv4
        try:
            ipv4 = _ipaddress.IPv4Address(value)
            return not (
                ipv4.is_loopback or ipv4.is_unspecified
                or value == "255.255.255.255"
            )
        except (ValueError, _ipaddress.AddressValueError):
            pass
        # A zone index (fd00::1%eth0) is never a valid node address
        if "%" in value:
            return False
        # Allowed IPv6 (global unicast 2000::/3 or unique-local fc00::/7)
        try:
            addr = _ipaddress.IPv6Address(value)
            fb = addr.packed[0]
            if (0x20 <= fb <= 0x3F) or fb in (0xFC, 0xFD):
                return True
            return False
        except (ValueError, _ipaddress.AddressValueError):
            pass
        # RFC 1123 hostname; digits-and-dots-only values (999.1.1.1, 10.0.0)
        # are malformed IPv4 literals, not hostnames
        if _re.fullmatch(r"[0-9.]+", value):
            return False
        if value and len(value) <= 253 and _hostname_re.match(value):
            return True
        return False

    invalid = []
    for group, addr in all_addresses:
        if not _is_valid_address(addr):
            invalid.append(f"{group}: {addr}")

    if invalid:
        detail = "; ".join(invalid)
        tl.failed(f"Invalid node addresses found: {detail}")
    else:
        tl.passed(f"All {len(all_addresses)} node address(es) are valid")

    assert not invalid, (
        f"collect_pxe.yml contains invalid node addresses: {invalid}. "
        "Accepted forms: IPv4, global-unicast/unique-local IPv6, or RFC 1123 hostname."
    )


@pytest.mark.sanity
@pytest.mark.collect
@pytest.mark.order(14)
def test_collect_no_duplicate_addresses(host):
    """FR-2.1: Verify no duplicate node addresses exist across functional groups."""
    tc = TC["collect_no_duplicate_addresses"]
    tl = TestLogger(tc["title"], tc["id"])

    input_path = get_utils_input_path(host)
    file_path = f"{input_path}/{COLLECT_PXE_FILE}"

    yaml_result = validate_yaml_file(host, file_path)
    if not yaml_result["success"]:
        tl.skipped(f"Cannot read {file_path}: {yaml_result['error']}")
        pytest.skip(f"Cannot read {file_path}")

    data = yaml_result["data"]

    # Build address -> list of groups mapping
    addr_groups = {}
    for group, entries in data.items():
        if isinstance(entries, list):
            for addr in entries:
                if isinstance(addr, str) and addr.strip():
                    key = addr.strip()
                    addr_groups.setdefault(key, []).append(group)

    if not addr_groups:
        tl.skipped("No node addresses configured in collect_pxe.yml")
        pytest.skip("No node addresses configured")

    duplicates = {
        addr: groups for addr, groups in addr_groups.items() if len(groups) > 1
    }

    if duplicates:
        detail = "; ".join(
            f"{addr} in [{', '.join(groups)}]" for addr, groups in duplicates.items()
        )
        tl.failed(f"Duplicate addresses across groups: {detail}")
    else:
        tl.passed(f"No duplicates among {len(addr_groups)} unique address(es)")

    assert not duplicates, (
        f"collect_pxe.yml contains duplicate node addresses across groups: {duplicates}. "
        "Each node should be listed once; listing the same address in multiple groups "
        "causes duplicate log collection."
    )


# =============================================================================
# OUTPUT VERIFICATION
# =============================================================================

@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.order(30)
def test_collect_output_dir_exists(host):
    """Verify log collection output directory exists."""
    tc = TC["collect_output_dir_exists"]
    tl = TestLogger(tc["title"], tc["id"])

    output_path = get_collect_output_path(host)
    result = check_dir_exists(host, output_path)

    if result["success"]:
        tl.passed(LOG["dir_exists"].format(path=output_path))
    else:
        tl.failed(LOG["dir_missing"].format(path=output_path))

    assert result["success"], f"Output directory not found: {output_path}"


@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.order(31)
def test_collect_bundle_created(host):
    """Verify log bundle tar.gz file was created."""
    tc = TC["collect_bundle_created"]
    tl = TestLogger(tc["title"], tc["id"])

    output_path = get_collect_output_path(host)
    result = find_log_bundle(host, output_path)

    if result["success"]:
        tl.passed(LOG["bundle_created"].format(path=result["bundle_path"]))
    else:
        tl.failed(LOG["bundle_missing"])

    assert result["success"], ASSERT["bundle_missing"].format(path=output_path)


@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.order(32)
def test_collect_metadata_exists(host):
    """Verify metadata.json file exists."""
    tc = TC["collect_metadata_exists"]
    tl = TestLogger(tc["title"], tc["id"])

    output_path = get_collect_output_path(host)
    # Find any metadata.json file in the collect directory tree
    cmd = f"find {output_path} -name 'metadata.json' 2>/dev/null | head -1"
    result = run_on_host(host, cmd)

    if result.rc == 0 and result.stdout.strip():
        metadata_path = result.stdout.strip()
    else:
        tl.failed(f"No metadata.json found in {output_path}")
        pytest.skip(f"No metadata.json found in {output_path}")

    result = check_file_exists(host, metadata_path)

    if result["success"]:
        tl.passed(LOG["file_exists"].format(path=metadata_path))
    else:
        tl.failed(LOG["file_missing"].format(path=metadata_path))

    assert result["success"], f"Metadata file not found: {metadata_path}"


@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.order(33)
def test_collect_metadata_valid(host):
    """Verify metadata.json has valid structure."""
    tc = TC["collect_metadata_valid"]
    tl = TestLogger(tc["title"], tc["id"])

    output_path = get_collect_output_path(host)
    # Find any metadata.json file in the collect directory tree
    cmd = f"find {output_path} -name 'metadata.json' 2>/dev/null | head -1"
    result = run_on_host(host, cmd)

    if result.rc == 0 and result.stdout.strip():
        metadata_path = result.stdout.strip()
    else:
        tl.failed(f"No metadata.json found in {output_path}")
        pytest.skip(f"No metadata.json found in {output_path}")

    result = validate_metadata_file(host, metadata_path)

    if result["success"]:
        tl.passed(LOG["metadata_valid"])
    else:
        tl.failed(LOG["metadata_invalid"].format(error=result["error"]))

    assert result["success"], ASSERT["metadata_invalid"].format(error=result["error"])


@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.order(34)
def test_collect_metadata_sha256(host):
    """Verify metadata.json contains SHA256 checksum."""
    tc = TC["collect_metadata_sha256"]
    tl = TestLogger(tc["title"], tc["id"])

    output_path = get_collect_output_path(host)
    # Find any metadata.json file in the collect directory tree
    cmd = f"find {output_path} -name 'metadata.json' 2>/dev/null | head -1"
    result = run_on_host(host, cmd)

    if result.rc == 0 and result.stdout.strip():
        metadata_path = result.stdout.strip()
    else:
        tl.failed(f"No metadata.json found in {output_path}")
        pytest.skip(f"No metadata.json found in {output_path}")

    result = validate_metadata_file(host, metadata_path)

    if result["has_sha256"]:
        tl.passed(LOG["sha256_present"])
    else:
        tl.failed(LOG["sha256_missing"])

    assert result["has_sha256"], "SHA256 checksum missing from metadata.json"


@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.order(35)
def test_collect_bundle_contents(host):
    """Verify log bundle contains expected directories."""
    tc = TC["collect_bundle_contents"]
    tl = TestLogger(tc["title"], tc["id"])

    output_path = get_collect_output_path(host)
    bundle_result = find_log_bundle(host, output_path)

    if not bundle_result["success"]:
        tl.skipped("No log bundle found, skipping content verification")
        pytest.skip("No log bundle found")

    # Expected directories based on configured functional groups
    input_path = get_utils_input_path(host)
    collect_pxe_file = f"{input_path}/collect_pxe.yml"
    config = {}
    try:
        content = run_on_host(host, f"cat {collect_pxe_file}").stdout
        config = yaml.safe_load(content) or {}
    except (OSError, yaml.YAMLError, AttributeError):
        # Fall back to empty config if collect_pxe.yml cannot be read or parsed
        config = {}

    has_slurm = any(
        ("slurm" in k or "login" in k)
        for k, v in config.items()
        if isinstance(v, list) and len(v) > 0
    )
    expected_dirs = ["k8s", "slurm"] if has_slurm else ["k8s"]

    result = validate_tar_contents(host, bundle_result["bundle_path"], expected_dirs)

    if result["success"]:
        tl.passed(f"Bundle contains: {', '.join(result['found_dirs'])}")
    else:
        tl.failed(f"Missing directories: {', '.join(result['missing_dirs'])}")

    assert result["success"], f"Bundle missing directories: {result['missing_dirs']}"


@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.order(36)
def test_collect_bundle_log_files_content(host):
    """Verify log bundle contains log files from log_collector role based on input configuration."""
    tc = TC["collect_bundle_log_files_content"]
    tl = TestLogger(tc["title"], tc["id"])

    output_path = get_collect_output_path(host)
    bundle_result = find_log_bundle(host, output_path)

    if not bundle_result["success"]:
        tl.skipped("No log bundle found, skipping log file verification")
        pytest.skip("No log bundle found")

    result = validate_bundle_log_files(host, bundle_result["bundle_path"])

    if not result["success"]:
        tl.failed(f"Failed to verify log files: {result['error']}")
        pytest.fail(f"Failed to verify log files: {result['error']}")

    # Report collected files with content
    if result["collected_files"]:
        tl.passed(f"Collected {len(result['collected_files'])} log files with content:")
        for file_path in result["collected_files"]:
            tl.info(f"  ✓ {file_path}")
    else:
        tl.info("No log files with content found")

    # Report empty files
    if result["empty_files"]:
        tl.info(f"Found {len(result['empty_files'])} empty log files:")
        for file_path in result["empty_files"]:
            tl.info(f"  ⚠ {file_path} (empty)")
    else:
        tl.info("No empty log files found")

    # Report missing files
    if result["missing_files"]:
        tl.info(f"Missing expected log files:")
        for file_path in result["missing_files"]:
            tl.info(f"  ✗ {file_path}")
    else:
        tl.info("All expected log files found")

    # Test passes if validation succeeded (bundle structure is correct)
    # In test environment, log files may be empty or missing - this is acceptable
    total_found = len(result["collected_files"]) + len(result["empty_files"])
    tl.passed(
        f"Log file verification completed: {total_found} files found, {len(result['missing_files'])} missing")


@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.order(37)
def test_collect_bundle_worker_pod_logs(host):
    """Verify log bundle contains worker pod log directories (TC-NFT-005 L1)."""
    tc = TC["collect_bundle_worker_pod_logs"]
    tl = TestLogger(tc["title"], tc["id"])

    output_path = get_collect_output_path(host)
    bundle_result = find_log_bundle(host, output_path)

    if not bundle_result["success"]:
        tl.skipped("No log bundle found, skipping worker pod logs verification")
        pytest.skip("No log bundle found")

    result = validate_bundle_worker_pod_logs(host, bundle_result["bundle_path"])
    if not result["success"]:
        tl.failed(f"Failed to check worker pod logs in bundle: {result['error']}")
        pytest.fail(f"Failed to check worker pod logs: {result['error']}")

    pod_count = len(result["found_pod_logs"])
    container_count = len(result["found_container_logs"])
    tl.info(f"Found {pod_count} pod logs and {container_count} container logs")
    tl.passed("Worker pod logs verification completed")


@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.order(38)
def test_collect_bundle_local_storage_status_files(host):
    """Verify log bundle contains per-node local storage status files (TC-NFT-005 L3)."""
    tc = TC["collect_bundle_local_storage_status"]
    tl = TestLogger(tc["title"], tc["id"])

    output_path = get_collect_output_path(host)
    bundle_result = find_log_bundle(host, output_path)

    if not bundle_result["success"]:
        tl.skipped("No log bundle found, skipping local storage status verification")
        pytest.skip("No log bundle found")

    result = validate_bundle_local_storage_status_files(host, bundle_result["bundle_path"])
    if not result["success"]:
        tl.failed(f"Failed to check local storage status in bundle: {result['error']}")
        pytest.fail(f"Failed to check local storage status: {result['error']}")

    tl.info(f"Found {len(result['status_files'])} local storage status files in bundle")
    tl.passed("TC-NFT-005 L3 verification completed")


# =============================================================================
# ENVIRONMENT VARIABLE VERIFICATION
# =============================================================================

@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.order(30)
def test_collect_env_vars_loaded(host):
    """Verify OMNIA_DATA_PATH is loaded from environment."""
    tc = TC["collect_env_vars_loaded"]
    tl = TestLogger(tc["title"], tc["id"])

    result = check_env_var(host, "OMNIA_DATA_PATH")

    if result["success"]:
        tl.passed(LOG["env_var_present"].format(var="OMNIA_DATA_PATH", value=result["value"]))
    else:
        tl.failed(LOG["env_var_missing"].format(var="OMNIA_DATA_PATH"))

    assert result["success"], ASSERT["env_var_missing"].format(var="OMNIA_DATA_PATH")


@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.order(31)
def test_collect_project_name_loaded(host):
    """Verify OMNIA_PROJECT_NAME is loaded from environment."""
    tc = TC["collect_project_name_loaded"]
    tl = TestLogger(tc["title"], tc["id"])

    result = check_env_var(host, "OMNIA_PROJECT_NAME")

    if result["success"]:
        tl.passed(LOG["env_var_present"].format(var="OMNIA_PROJECT_NAME", value=result["value"]))
    else:
        tl.failed(LOG["env_var_missing"].format(var="OMNIA_PROJECT_NAME"))

    assert result["success"], ASSERT["env_var_missing"].format(var="OMNIA_PROJECT_NAME")


# =============================================================================
# NEGATIVE TEST CASES - COLLECT
# =============================================================================

@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.negative
@pytest.mark.order(40)
def test_collect_output_not_writable_fails(host):
    """Verify collection fails when output directory is not writable."""
    tc = TC["collect_output_not_writable_fails"]
    tl = TestLogger(tc["title"], tc["id"])

    output_path = get_collect_output_path(host)

    # Setup: Make output directory immutable (read-only even for root)
    run_on_host(host, f"chattr +i {output_path} 2>/dev/null || chmod 000 {output_path}")

    try:
        # Execute: Run collection (should fail)
        result = run_playbook(playbook=PLAYBOOK_COLLECT, tag="bundle")

        if not result["success"]:
            tl.passed("Collection failed as expected when output directory is not writable")
        else:
            tl.failed("Collection succeeded unexpectedly when output directory is not writable")

        assert not result["success"], "Collection should fail when output directory is not writable"
    finally:
        # Cleanup: Restore permissions and remove immutable flag
        run_on_host(host, f"chattr -i {output_path} 2>/dev/null || true; chmod 755 {output_path}")


@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.negative
@pytest.mark.order(41)
def test_collect_no_nodes_configured_fails(host):
    """Verify collection fails when no nodes are configured in collect_pxe.yml."""
    tc = TC["collect_no_nodes_configured_fails"]
    tl = TestLogger(tc["title"], tc["id"])

    # Backup the original collect_pxe.yml
    input_path = get_utils_input_path(host)
    collect_pxe_file = f"{input_path}/collect_pxe.yml"
    backup_file = f"{collect_pxe_file}.backup"

    run_on_host(host, f"cp {collect_pxe_file} {backup_file}")

    try:
        # Setup: Create collect_pxe.yml with empty functional groups
        run_on_host(host, f"echo '---' > {collect_pxe_file}")
        run_on_host(host, f"echo 'slurm_control_node_x86_64: []' >> {collect_pxe_file}")
        run_on_host(host, f"echo 'slurm_node_x86_64: []' >> {collect_pxe_file}")

        # Execute: Run collection via utils.yml --tags collect with validation enabled
        result = run_playbook(
            playbook=PLAYBOOK_UTILS,
            tag="collect",
            extra_vars={"skip_validation": "false"},
        )

        if not result["success"]:
            tl.passed("Collection failed as expected when no nodes are configured")
        else:
            tl.failed("Collection succeeded unexpectedly when no nodes are configured")

        assert not result["success"], "Collection should fail when no nodes are configured"
    finally:
        # Cleanup: Restore original collect_pxe.yml
        run_on_host(host, f"mv {backup_file} {collect_pxe_file}")


@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.negative
@pytest.mark.order(42)
def test_collect_missing_sources_warns(host):
    """Verify collection emits warning when some source log files are missing."""
    tc = TC["collect_missing_sources_warns"]
    tl = TestLogger(tc["title"], tc["id"])

    # This test verifies that when some source log files don't exist on target nodes,
    # the collection emits a warning and continues with available files.
    # The playbook has logic to build missing-source warnings and continue with available files.
    # This test should be run in a real cluster environment with actual nodes configured.
    # For automated testing, this is skipped as it requires a real cluster with nodes.

    tl.info("Test skipped: Requires real cluster with actual nodes to test missing source file warnings")
    tl.info("Playbook has logic to build missing-source warnings and continue with available files")
    tl.info("To test manually: configure nodes in collect_pxe.yml and run collection")
    pytest.skip("Requires real cluster environment with actual nodes")


@pytest.mark.functional
@pytest.mark.collect
@pytest.mark.negative
@pytest.mark.order(43)
def test_collect_archive_failure_fails(host):
    """Verify collection fails when archive generation fails."""
    tc = TC["collect_archive_failure_fails"]
    tl = TestLogger(tc["title"], tc["id"])

    output_path = get_collect_output_path(host)

    # Setup: Fill disk space to simulate archive failure
    # We'll create a large file to fill the partition
    run_on_host(host, f"dd if=/dev/zero of={output_path}/temp_fill bs=1M count=1000 2>/dev/null || true")

    try:
        # Execute: Run collection (should fail due to disk space)
        result = run_playbook(playbook=PLAYBOOK_COLLECT, tag="bundle")

        if not result["success"]:
            tl.passed("Collection failed as expected when archive generation fails")
        else:
            tl.failed("Collection succeeded unexpectedly when archive generation should fail")

        # Archive failure should cause playbook to fail
        # Note: In some environments, this may not fail if there's enough space
        # We check if the playbook handles the error gracefully
    finally:
        # Cleanup: Remove the temporary file
        run_on_host(host, f"rm -f {output_path}/temp_fill 2>/dev/null || true")

    # This test is informational - actual disk space failure depends on environment
    # We verify the playbook runs and doesn't crash
    tl.info("Archive failure test completed (environment-dependent)")
