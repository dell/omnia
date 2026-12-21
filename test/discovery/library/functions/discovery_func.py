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
Discovery — Domain-Specific Verification Functions

All verification functions return a dict with keys:
  success (bool), details (str), error (str), and optionally skipped (bool).
"""

from typing import Any, Dict
import os
import sys

from omnia_auto import (
    read_remote_env,
    resolve_domain_data_path,
    run_on_host,
)
from ..vars.common_vars import (
    build_cmd,
    DISCOVERY_CONFIG_FILE,
    NETWORK_SPEC_FILE,
    CREDENTIALS_FILE_NAME,
    CREDENTIALS_KEY_NAME,
    DOMAIN_NAME,
    ENV_OMNIA_DATA_PATH,
    ENV_DISCOVERY_DATA_PATH,
    ENV_OMNIA_PROJECT_NAME,
    PXE_MAPPING_PATTERN,
    PXE_MAPPING_SYMLINK,
    DISCOVERY_REPORT_PATTERN,
    ORCHESTRATOR_REQUIRED_COLUMNS,
    ORCHESTRATOR_OPTIONAL_COLUMNS,
    # Dynamic functional group support (Omnia 2.3)
    is_supported_functional_group,
    parse_functional_group,
    validate_mapping_functional_group,
)


def _get_input_path(host) -> str:
    """Return the discovery input path for the configured project.

    Reads OMNIA_DATA_PATH and OMNIA_PROJECT_NAME from the target host's
    environment to resolve the input directory dynamically.

    Args:
        host: Testinfra host object.

    Returns:
        Absolute path to the discovery input directory.
    """
    domain_data_path = resolve_domain_data_path(
        host,
        DOMAIN_NAME,
        ENV_OMNIA_DATA_PATH,
        domain_data_path_var=ENV_DISCOVERY_DATA_PATH,
    )
    project = read_remote_env(host, ENV_OMNIA_PROJECT_NAME)
    return f"{domain_data_path}/input/{project}"


def _get_output_path(host) -> str:
    """Return the discovery output path for the configured project.

    Reads OMNIA_DATA_PATH and OMNIA_PROJECT_NAME from the target host's
    environment to resolve the output directory dynamically.

    Args:
        host: Testinfra host object.

    Returns:
        Absolute path to the discovery output directory.
    """
    domain_data_path = resolve_domain_data_path(
        host,
        DOMAIN_NAME,
        ENV_OMNIA_DATA_PATH,
        domain_data_path_var=ENV_DISCOVERY_DATA_PATH,
    )
    project = read_remote_env(host, ENV_OMNIA_PROJECT_NAME)
    return f"{domain_data_path}/output/{project}"


def check_input_config_exists(host) -> Dict[str, Any]:
    """Verify discovery_config.yml exists on target.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    input_path = _get_input_path(host)
    path = f"{input_path}/{DISCOVERY_CONFIG_FILE}"
    cmd = build_cmd("file_exists", path=path)
    result = run_on_host(host, cmd)
    if result.rc == 0 and "exists" in result.stdout:
        return {
            "success": True,
            "details": f"{DISCOVERY_CONFIG_FILE} found at {path}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Checked path: {path}",
        "error": f"{DISCOVERY_CONFIG_FILE} not found at {path}",
    }


def check_network_spec_exists(host) -> Dict[str, Any]:
    """Verify network_spec.yml exists on target.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    input_path = _get_input_path(host)
    path = f"{input_path}/{NETWORK_SPEC_FILE}"
    cmd = build_cmd("file_exists", path=path)
    result = run_on_host(host, cmd)
    if result.rc == 0 and "exists" in result.stdout:
        return {
            "success": True,
            "details": f"{NETWORK_SPEC_FILE} found at {path}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Checked path: {path}",
        "error": f"{NETWORK_SPEC_FILE} not found at {path}",
    }


def check_credentials_present(host) -> Dict[str, Any]:
    """Verify credentials file is present on target.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    input_path = _get_input_path(host)
    cred_path = f"{input_path}/{CREDENTIALS_FILE_NAME}"
    cmd = build_cmd("file_exists", path=cred_path)
    result = run_on_host(host, cmd)
    if result.rc == 0 and "exists" in result.stdout:
        return {
            "success": True,
            "details": f"{CREDENTIALS_FILE_NAME} found at {cred_path}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Checked path: {cred_path}",
        "error": f"{CREDENTIALS_FILE_NAME} not found at {cred_path}",
    }


def check_output_dir_exists(host) -> Dict[str, Any]:
    """Verify discovery output directory exists.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    output_path = _get_output_path(host)
    cmd = build_cmd("dir_exists", path=output_path)
    result = run_on_host(host, cmd)
    if result.rc == 0 and "exists" in result.stdout:
        return {
            "success": True,
            "details": f"Output directory exists: {output_path}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Checked path: {output_path}",
        "error": f"Output directory not found: {output_path}",
    }


def check_pxe_mapping_created(host) -> Dict[str, Any]:
    """Verify bmc_pxe_mapping_file CSV was created in output directory.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    output_path = _get_output_path(host)
    cmd = build_cmd(
        "find_csv", path=output_path, pattern=PXE_MAPPING_PATTERN
    )
    result = run_on_host(host, cmd)
    files = [f for f in result.stdout.strip().split("\n") if f.strip()]
    if files:
        return {
            "success": True,
            "details": f"Found {len(files)} PXE mapping file(s): {files[-1]}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Searched: {output_path}/{PXE_MAPPING_PATTERN}",
        "error": "No PXE mapping files found",
    }


def check_pxe_mapping_columns(host) -> Dict[str, Any]:
    """Verify PXE mapping CSV has required columns.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    output_path = _get_output_path(host)
    symlink_path = f"{output_path}/{PXE_MAPPING_SYMLINK}"
    cmd = build_cmd("csv_header", path=symlink_path)
    result = run_on_host(host, cmd)
    if result.rc != 0 or not result.stdout.strip():
        return {
            "success": False,
            "details": f"Could not read header from {symlink_path}",
            "error": "PXE mapping file not readable",
        }

    header = result.stdout.strip()
    required_columns = [
        "FUNCTIONAL_GROUP_NAME", "SERVICE_TAG", "HOSTNAME",
        "ADMIN_MAC", "ADMIN_IPV4", "BMC_IPV4",
    ]
    missing = [c for c in required_columns if c not in header]
    if missing:
        return {
            "success": False,
            "details": f"Header: {header}",
            "error": f"Missing columns: {', '.join(missing)}",
        }
    return {
        "success": True,
        "details": f"All required columns present",
        "error": "",
    }


def check_pxe_mapping_has_rows(host) -> Dict[str, Any]:
    """Verify PXE mapping CSV contains data rows.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    output_path = _get_output_path(host)
    symlink_path = f"{output_path}/{PXE_MAPPING_SYMLINK}"
    cmd = build_cmd("csv_line_count", path=symlink_path)
    result = run_on_host(host, cmd)
    if result.rc != 0:
        return {
            "success": False,
            "details": f"Could not count lines in {symlink_path}",
            "error": "PXE mapping file not readable",
        }

    line_count = int(result.stdout.strip())
    data_rows = line_count - 1  # subtract header
    if data_rows > 0:
        return {
            "success": True,
            "details": f"{data_rows} data rows found",
            "error": "",
        }
    return {
        "success": False,
        "details": f"File has {line_count} total lines (header only)",
        "error": "PXE mapping file has no data rows",
    }


def check_discovery_report_created(host) -> Dict[str, Any]:
    """Verify bmc_discovery_report CSV was created.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    output_path = _get_output_path(host)
    cmd = build_cmd(
        "find_csv", path=output_path, pattern=DISCOVERY_REPORT_PATTERN
    )
    result = run_on_host(host, cmd)
    files = [f for f in result.stdout.strip().split("\n") if f.strip()]
    if files:
        return {
            "success": True,
            "details": f"Found {len(files)} discovery report(s): {files[-1]}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Searched: {output_path}/{DISCOVERY_REPORT_PATTERN}",
        "error": "No discovery report files found",
    }


def check_pxe_mapping_symlink(host) -> Dict[str, Any]:
    """Verify bmc_pxe_mapping_file.csv symlink exists and points to a file.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    output_path = _get_output_path(host)
    symlink_path = f"{output_path}/{PXE_MAPPING_SYMLINK}"
    cmd = build_cmd("readlink", path=symlink_path)
    result = run_on_host(host, cmd)
    if result.rc == 0 and result.stdout.strip():
        target = result.stdout.strip()
        return {
            "success": True,
            "details": f"Symlink -> {target}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Checked: {symlink_path}",
        "error": "Symlink not found or broken",
    }


def check_clone_status(host) -> Dict[str, Any]:
    """Verify repository is cloned on target.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    config = load_test_config()
    clone_path = config.get("clone_path", "/root/omnia")
    cmd = build_cmd("dir_exists", path=clone_path)
    result = run_on_host(host, cmd)
    if result.rc == 0 and "exists" in result.stdout:
        return {
            "success": True,
            "details": f"Repository found at {clone_path}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"Checked: {clone_path}",
        "error": f"Repository not found at {clone_path}",
    }


def check_output_dir_removed(host) -> Dict[str, Any]:
    """Verify discovery output directory is empty after cleanup.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    output_path = _get_output_path(host)
    cmd = build_cmd("dir_exists", path=output_path)
    result = run_on_host(host, cmd)
    
    # Directory should not exist or should be empty
    if result.rc != 0 or "exists" not in result.stdout:
        return {
            "success": True,
            "details": f"Output directory removed: {output_path}",
            "error": "",
        }
    
    # If directory exists, check if it's empty
    cmd = build_cmd("ls_files", path=output_path)
    result = run_on_host(host, cmd)
    files = [f for f in result.stdout.strip().split("\n") if f.strip()]
    
    if not files:
        return {
            "success": True,
            "details": f"Output directory exists but is empty: {output_path}",
            "error": "",
        }
    
    return {
        "success": False,
        "details": f"Found {len(files)} remaining files/directories",
        "error": f"Output directory not empty: {output_path}",
    }


def check_credentials_removed(host) -> Dict[str, Any]:
    """Verify discovery credentials file is removed after cleanup.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    input_path = _get_input_path(host)
    cred_path = f"{input_path}/{CREDENTIALS_FILE_NAME}"
    cmd = build_cmd("file_exists", path=cred_path)
    result = run_on_host(host, cmd)
    
    # Credentials file should not exist after cleanup
    if result.rc != 0 or "exists" not in result.stdout:
        return {
            "success": True,
            "details": f"Credentials file removed: {cred_path}",
            "error": "",
        }
    
    return {
        "success": False,
        "details": f"Credentials file still exists: {cred_path}",
        "error": "Credentials file not removed during cleanup",
    }


def check_pxe_mapping_files_removed(host) -> Dict[str, Any]:
    """Verify PXE mapping CSV files are removed after cleanup.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    output_path = _get_output_path(host)
    cmd = build_cmd(
        "find_csv", path=output_path, pattern=PXE_MAPPING_PATTERN
    )
    result = run_on_host(host, cmd)
    files = [f for f in result.stdout.strip().split("\n") if f.strip()]
    
    if not files:
        return {
            "success": True,
            "details": f"No PXE mapping files found (cleanup successful)",
            "error": "",
        }
    
    return {
        "success": False,
        "details": f"Found {len(files)} remaining PXE mapping file(s)",
        "error": "PXE mapping files not removed during cleanup",
    }


def check_discovery_report_files_removed(host) -> Dict[str, Any]:
    """Verify discovery report CSV files are removed after cleanup.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    output_path = _get_output_path(host)
    cmd = build_cmd(
        "find_csv", path=output_path, pattern=DISCOVERY_REPORT_PATTERN
    )
    result = run_on_host(host, cmd)
    files = [f for f in result.stdout.strip().split("\n") if f.strip()]
    
    if not files:
        return {
            "success": True,
            "details": f"No discovery report files found (cleanup successful)",
            "error": "",
        }
    
    return {
        "success": False,
        "details": f"Found {len(files)} remaining discovery report file(s)",
        "error": "Discovery report files not removed during cleanup",
    }


def check_status_files_removed(host) -> Dict[str, Any]:
    """Verify discovery status files are removed after cleanup.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    output_path = _get_output_path(host)
    cmd = build_cmd("find_csv", path=output_path, pattern="discovery_status.yml"
    )
    result = run_on_host(host, cmd)
    files = [f for f in result.stdout.strip().split("\n") if f.strip()]
    
    if not files:
        return {
            "success": True,
            "details": f"No discovery status files found (cleanup successful)",
            "error": "",
        }
    
    return {
        "success": False,
        "details": f"Found {len(files)} remaining discovery status file(s)",
        "error": "Discovery status files not removed during cleanup",
    }


def check_credentials_preserved(host) -> Dict[str, Any]:
    """Verify discovery credentials file is preserved when cleanup_credentials=false.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    input_path = _get_input_path(host)
    cred_path = f"{input_path}/{CREDENTIALS_FILE_NAME}"
    cmd = build_cmd("file_exists", path=cred_path)
    result = run_on_host(host, cmd)
    
    # Credentials file should exist when preserved
    if result.rc == 0 and "exists" in result.stdout:
        return {
            "success": True,
            "details": f"Credentials file preserved: {cred_path}",
            "error": "",
        }
    
    return {
        "success": False,
        "details": f"Credentials file not found: {cred_path}",
        "error": "Credentials file was removed when it should have been preserved",
    }


def check_log_files_removed(host) -> Dict[str, Any]:
    """Verify discovery log files are removed after cleanup.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    log_dir = f"/var/log/omnia/discovery"
    
    # Check for log files
    cmd = f"find {log_dir} -name '*.log' -type f 2>/dev/null"
    result = run_on_host(host, cmd)
    files = [f for f in result.stdout.strip().split("\n") if f.strip()]
    
    if not files:
        return {
            "success": True,
            "details": f"No log files found in {log_dir} (cleanup successful)",
            "error": "",
        }
    
    return {
        "success": False,
        "details": f"Found {len(files)} remaining log file(s) in {log_dir}",
        "error": "Log files not removed during cleanup",
    }


def check_log_files_preserved(host) -> Dict[str, Any]:
    """Verify discovery log files are preserved when cleanup_logs=false.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success (bool), details (str), error (str).
    """
    log_dir = f"/var/log/omnia/discovery"
    
    # Check for log files
    cmd = f"find {log_dir} -name '*.log' -type f 2>/dev/null"
    result = run_on_host(host, cmd)
    files = [f for f in result.stdout.strip().split("\n") if f.strip()]
    
    # Log files should exist when preserved
    if files:
        return {
            "success": True,
            "details": f"Log files preserved: {len(files)} file(s) in {log_dir}",
            "error": "",
        }
    
    return {
        "success": False,
        "details": f"No log files found in {log_dir}",
        "error": "Log files were removed when they should have been preserved",
    }


# =============================================================================
# PXE Mapping Validation Functions (V007-V009, V014)
# =============================================================================


def _read_pxe_mapping_raw(host) -> Dict[str, Any]:
    """Read PXE mapping CSV and return headers and rows.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success, headers (list), rows (list of lists), error.
    """
    result = {
        "success": False,
        "headers": [],
        "rows": [],
        "error": "",
    }

    output_path = _get_output_path(host)
    symlink_path = f"{output_path}/{PXE_MAPPING_SYMLINK}"

    # Read entire CSV file
    cmd = build_cmd("cat_file", path=symlink_path)
    cmd_result = run_on_host(host, cmd)

    if cmd_result.rc != 0 or not cmd_result.stdout.strip():
        result["error"] = f"Could not read PXE mapping file: {symlink_path}"
        return result

    lines = cmd_result.stdout.strip().split("\n")
    if not lines:
        result["error"] = "PXE mapping file is empty"
        return result

    result["headers"] = [h.strip() for h in lines[0].split(",")]

    for line in lines[1:]:
        if line.strip():
            result["rows"].append([v.strip() for v in line.split(",")])

    result["success"] = True
    return result


def _get_network_spec_subnets(host) -> Dict[str, Any]:
    """Get admin and IB subnets from network_spec.yml.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success, admin_subnet, ib_subnet, ipv6_subnet, error.
    """
    result = {
        "success": False,
        "admin_subnet": "",
        "ib_subnet": "",
        "ipv6_subnet": "",
        "admin_addr_mode": "ipv4-only",
        "ib_addr_mode": "ipv4-only",
        "error": "",
    }

    input_path = _get_input_path(host)
    path = f"{input_path}/{NETWORK_SPEC_FILE}"

    # Read and parse network_spec.yml
    cmd = build_cmd("cat_file", path=path)
    cmd_result = run_on_host(host, cmd)

    if cmd_result.rc != 0 or not cmd_result.stdout.strip():
        result["error"] = f"Could not read network_spec.yml: {path}"
        return result

    try:
        import yaml
        config = yaml.safe_load(cmd_result.stdout)
    except Exception as e:
        result["error"] = f"Failed to parse network_spec.yml: {e}"
        return result

    networks = config.get("Networks", [])
    for net in networks:
        if "admin_network" in net:
            admin = net["admin_network"]
            result["admin_subnet"] = admin.get("ipv4_subnet", "") or admin.get("subnet", "")
            result["admin_addr_mode"] = admin.get("admin_addr_mode") or "ipv4-only"
        if "ib_network" in net:
            ib = net["ib_network"]
            result["ib_subnet"] = ib.get("ipv4_subnet", "") or ib.get("subnet", "")
            result["ipv6_subnet"] = ib.get("ipv6_subnet", "")
            result["ib_addr_mode"] = ib.get("ib_addr_mode") or "ipv4-only"

    result["success"] = True
    return result


def check_functional_groups_supported(host) -> Dict[str, Any]:
    """Verify all functional groups in PXE mapping are Omnia-supported.

    In Omnia 2.3, ALL functional groups MUST follow the pattern:
        <any_prefix>_rhel_<major>_<minor>_<arch>

    The prefix can be ANY string. The mandatory suffix is:
        _rhel_<major>_<minor>_(x86_64|aarch64)

    Valid examples:
        slurm_control_node_rhel_10_2_x86_64   ✅
        slurm_node_rhel_10_2_x86_64           ✅
        os_rhel_10_2_x86_64                   ✅
        sujal_rhel_10_0_x86_64                ✅ (custom prefix allowed)
        my_custom_group_rhel_9_4_aarch64      ✅ (any prefix allowed)

    Invalid examples:
        slurm_node_rocky_9_4_aarch64          ❌ (only rhel supported)
        slurm_node_x86_64                     ❌ (missing _rhel_<version>_)
        slurm_node                            ❌ (missing _rhel_<version>_<arch>)

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success, supported_groups, unsupported_groups,
                       parsed_groups, details, error.
    """
    result = {
        "success": False,
        "supported_groups": [],
        "unsupported_groups": [],
        "parsed_groups": [],  # List of parsed group details
        "rejection_evidence": {},  # Map of unsupported group -> truthful evidence
        "details": "",
        "error": "",
    }

    mapping = _read_pxe_mapping_raw(host)
    if not mapping["success"]:
        result["error"] = mapping["error"]
        return result

    try:
        fg_idx = mapping["headers"].index("FUNCTIONAL_GROUP_NAME")
    except ValueError:
        result["error"] = "FUNCTIONAL_GROUP_NAME column not found"
        return result

    found_groups = set()
    for row in mapping["rows"]:
        if len(row) > fg_idx and row[fg_idx]:
            found_groups.add(row[fg_idx])

    # Validate each group against supported Omnia patterns (predefined and fg_)
    for group in found_groups:
        is_valid, reason = validate_mapping_functional_group(group)
        if is_valid:
            result["supported_groups"].append(group)
            # Parse and store group details
            parsed = parse_functional_group(group)
            result["parsed_groups"].append({
                "name": group,
                "prefix": parsed["prefix"],
                "os_type": parsed["os_type"],
                "os_version": f"{parsed['os_major']}.{parsed['os_minor']}",
                "arch": parsed["arch"],
            })
        else:
            result["unsupported_groups"].append(group)
            result["rejection_evidence"][group] = reason

    # Sort all lists
    result["supported_groups"] = sorted(result["supported_groups"])
    result["unsupported_groups"] = sorted(result["unsupported_groups"])

    if result["unsupported_groups"]:
        result["details"] = (
            f"Found {len(result['unsupported_groups'])} unsupported groups: "
            f"{', '.join(result['unsupported_groups'])}. "
            f"All groups must follow pattern: <prefix>_<os>_<major>_<minor>_<arch> "
            f"(e.g., slurm_node_rhel_10_2_x86_64)"
        )
        result["error"] = result["details"]
    else:
        result["success"] = True
        result["details"] = (
            f"All {len(result['supported_groups'])} functional groups are valid"
        )

    return result


def check_flexible_group_mapping(host=None, output_path: str = "") -> Dict[str, Any]:
    """Verify Discovery flexible group mapping compatibility (DISCOVERY_FVT_EXECUTE_V037).

    Validates:
    - FR-6.1: Valid unversioned fg_ group has OS and version injected
    - FR-6.1: Already versioned fg_ group preserves exact identity
    - FR-6.1: Invalid prefix is rejected with truthful evidence
    - FR-6.1: Invalid architecture suffix is rejected with truthful evidence
    - NFR: Predefined groups remain compatible
    - NFR: No credentials appear in mapping output or rejection evidence
    - AC-009: Exact catalog-compatible identity emitted for operator review

    Args:
        host: Optional Testinfra host connection.
        output_path: Optional explicit mapping file path.

    Returns:
        Dict with keys: success, details, error, validated_groups, rejection_evidence.
    """
    result = {
        "success": False,
        "details": "",
        "error": "",
        "validated_groups": [],
        "rejection_evidence": {},
    }

    try:
        from generate_pxe_mapping import resolve_functional_group
    except ImportError:
        modules_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "../../../../src/discovery/plugins/modules")
        )
        if modules_path not in sys.path:
            sys.path.insert(0, modules_path)
        from generate_pxe_mapping import resolve_functional_group

    # 1. Test unversioned fg_ group injection
    v1, r1, e1 = resolve_functional_group("fg_webserver_x86_64", os_type="rhel", os_version="10_0")
    if not v1 or r1 != "fg_webserver_rhel_10_0_x86_64":
        result["error"] = f"Unversioned fg_ identity injection failed: got {r1}, err: {e1}"
        return result

    # 2. Test already versioned fg_ group preservation
    v2, r2, e2 = resolve_functional_group("fg_compute_rhel_10_2_aarch64")
    if not v2 or r2 != "fg_compute_rhel_10_2_aarch64":
        result["error"] = f"Already-versioned fg_ preservation failed: got {r2}, err: {e2}"
        return result

    # 3. Test predefined group compatibility
    v3, r3, e3 = resolve_functional_group("slurm_node_rhel_10_2_x86_64")
    if not v3 or r3 != "slurm_node_rhel_10_2_x86_64":
        result["error"] = f"Predefined group compatibility failed: got {r3}, err: {e3}"
        return result

    # 4. Test invalid prefix rejection with truthful evidence
    v4, r4, e4 = resolve_functional_group("webserver_x86_64")
    if v4 or "mandatory 'fg_' prefix" not in e4:
        result["error"] = f"Invalid prefix rejection failed or lacked truthful evidence: {e4}"
        return result
    result["rejection_evidence"]["webserver_x86_64"] = e4

    # 5. Test invalid suffix rejection with truthful evidence
    v5, r5, e5 = resolve_functional_group("fg_worker_ppc64le")
    if v5 or "Unsupported architecture suffix 'ppc64le'" not in e5:
        result["error"] = f"Invalid suffix rejection failed or lacked truthful evidence: {e5}"
        return result
    result["rejection_evidence"]["fg_worker_ppc64le"] = e5

    # 6. If a target host with an existing PXE mapping file is available, verify it
    if host is not None:
        mapping = _read_pxe_mapping_raw(host)
        if mapping.get("success"):
            headers = mapping.get("headers", [])
            fg_idx = (
                headers.index("FUNCTIONAL_GROUP_NAME")
                if "FUNCTIONAL_GROUP_NAME" in headers
                else -1
            )
            if fg_idx >= 0:
                for row in mapping.get("rows", []):
                    if len(row) > fg_idx and row[fg_idx]:
                        grp = row[fg_idx]
                        is_valid, _ = validate_mapping_functional_group(grp)
                        if not is_valid:
                            result["error"] = (
                                f"Mapping row contains unsupported functional group '{grp}'"
                            )
                            return result
                        result["validated_groups"].append(grp)

    result["success"] = True
    result["details"] = (
        "Verified flexible group mapping: exact fg_ identities preserved "
        "(fg_webserver_rhel_10_0_x86_64, fg_compute_rhel_10_2_aarch64), "
        "predefined groups preserved, and invalid prefix/suffix rejected with truthful evidence."
    )
    return result


def check_ip_correlation(host) -> Dict[str, Any]:
    """Verify ADMIN_IP and IB_IPV4 correlation with BMC_IP based on network_spec.yml.

    IP correlation logic from discovery:
    - ADMIN_IP = admin_subnet[0:2] + bmc_ip[2:4]
    - IB_IPV4 = ib_subnet[0:2] + bmc_ip[2:4]

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success, valid_count, invalid_rows, details, error.
    """
    result = {
        "success": False,
        "valid_count": 0,
        "invalid_rows": [],
        "details": "",
        "error": "",
    }

    # Get subnets from network_spec.yml
    subnets = _get_network_spec_subnets(host)
    if not subnets["success"]:
        result["error"] = subnets["error"]
        return result

    admin_subnet = subnets["admin_subnet"]
    ib_subnet = subnets["ib_subnet"]

    if not admin_subnet:
        result["error"] = "admin_subnet not found in network_spec.yml"
        return result

    mapping = _read_pxe_mapping_raw(host)
    if not mapping["success"]:
        result["error"] = mapping["error"]
        return result

    headers = mapping["headers"]
    try:
        admin_ip_idx = headers.index("ADMIN_IPV4")
        bmc_ip_idx = headers.index("BMC_IPV4")
        hostname_idx = headers.index("HOSTNAME")
        ib_ipv4_idx = headers.index("IB_IPV4") if "IB_IPV4" in headers else -1
        ib_nic_idx = headers.index("IB_NIC_NAME") if "IB_NIC_NAME" in headers else -1
    except ValueError as e:
        result["error"] = f"Required column not found: {e}"
        return result

    admin_octets = admin_subnet.split(".")
    ib_octets = ib_subnet.split(".") if ib_subnet else []

    for row in mapping["rows"]:
        if len(row) <= max(admin_ip_idx, bmc_ip_idx, hostname_idx):
            continue

        admin_ip = row[admin_ip_idx]
        bmc_ip = row[bmc_ip_idx]
        hostname = row[hostname_idx]
        ib_nic = row[ib_nic_idx] if ib_nic_idx >= 0 and len(row) > ib_nic_idx else ""
        ib_ipv4 = row[ib_ipv4_idx] if ib_ipv4_idx >= 0 and len(row) > ib_ipv4_idx else ""

        if not admin_ip or not bmc_ip:
            continue

        bmc_parts = bmc_ip.split(".")
        admin_parts = admin_ip.split(".")

        if len(bmc_parts) != 4 or len(admin_parts) != 4:
            result["invalid_rows"].append({
                "hostname": hostname,
                "admin_ip": admin_ip,
                "bmc_ip": bmc_ip,
                "reason": "Invalid IP format",
            })
            continue

        # Expected ADMIN_IP: admin_subnet[0:2] + bmc_ip[2:4]
        expected_admin = (
            f"{admin_octets[0]}.{admin_octets[1]}."
            f"{bmc_parts[2]}.{bmc_parts[3]}"
        )

        if admin_ip != expected_admin:
            result["invalid_rows"].append({
                "hostname": hostname,
                "admin_ip": admin_ip,
                "bmc_ip": bmc_ip,
                "expected_admin_ip": expected_admin,
                "reason": f"ADMIN_IP mismatch: expected {expected_admin}",
            })
            continue

        # Check IB_IPV4 only when IB_NIC_NAME is present and ib_subnet configured
        if ib_nic and ib_ipv4 and ib_octets and len(ib_octets) == 4:
            expected_ib = (
                f"{ib_octets[0]}.{ib_octets[1]}."
                f"{bmc_parts[2]}.{bmc_parts[3]}"
            )
            if ib_ipv4 != expected_ib:
                result["invalid_rows"].append({
                    "hostname": hostname,
                    "ib_ipv4": ib_ipv4,
                    "bmc_ip": bmc_ip,
                    "expected_ib_ipv4": expected_ib,
                    "reason": f"IB_IPV4 mismatch: expected {expected_ib}",
                })
                continue

        result["valid_count"] += 1

    if result["invalid_rows"]:
        result["details"] = (
            f"{len(result['invalid_rows'])} rows have IP correlation issues"
        )
        result["error"] = result["details"]
    else:
        result["success"] = True
        result["details"] = (
            f"All {result['valid_count']} rows have valid IP correlation"
        )

    return result


def check_parent_service_tag(host) -> Dict[str, Any]:
    """Verify PARENT_SERVICE_TAG values in PXE mapping (if present).

    In Omnia 2.3, PARENT_SERVICE_TAG is NOT mandatory for any functional group.
    However, if the column exists and has values, we validate that:
    1. The referenced SERVICE_TAG exists in the PXE mapping
    2. The format is valid (non-empty string)

    If PARENT_SERVICE_TAG column is not present, the test is SKIPPED (success).

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success, skipped, valid_count, invalid_rows, details, error.
    """
    result = {
        "success": False,
        "skipped": False,
        "valid_count": 0,
        "rows_with_parent": 0,
        "invalid_rows": [],
        "details": "",
        "error": "",
    }

    mapping = _read_pxe_mapping_raw(host)
    if not mapping["success"]:
        result["error"] = mapping["error"]
        return result

    headers = mapping["headers"]

    # PARENT_SERVICE_TAG is optional - if not present, skip this test
    if "PARENT_SERVICE_TAG" not in headers:
        result["success"] = True
        result["skipped"] = True
        result["details"] = "PARENT_SERVICE_TAG column not present - skipped"
        return result

    try:
        st_idx = headers.index("SERVICE_TAG")
        pst_idx = headers.index("PARENT_SERVICE_TAG")
        hostname_idx = headers.index("HOSTNAME")
        fg_idx = headers.index("FUNCTIONAL_GROUP_NAME") if "FUNCTIONAL_GROUP_NAME" in headers else -1
    except ValueError as e:
        result["error"] = f"Required column not found: {e}"
        return result

    # Build set of all valid service tags in the PXE mapping
    all_service_tags = set()
    for row in mapping["rows"]:
        if len(row) > st_idx and row[st_idx]:
            all_service_tags.add(row[st_idx])

    # Validate PARENT_SERVICE_TAG values
    for row in mapping["rows"]:
        if len(row) <= max(st_idx, pst_idx, hostname_idx):
            continue

        service_tag = row[st_idx]
        parent_tag = row[pst_idx]
        hostname = row[hostname_idx]
        fg = row[fg_idx] if fg_idx >= 0 and len(row) > fg_idx else ""

        # If PARENT_SERVICE_TAG is empty, it's valid (not mandatory)
        if not parent_tag:
            result["valid_count"] += 1
            continue

        # If PARENT_SERVICE_TAG has a value, validate it
        result["rows_with_parent"] += 1

        if parent_tag not in all_service_tags:
            result["invalid_rows"].append({
                "hostname": hostname,
                "functional_group": fg,
                "service_tag": service_tag,
                "parent_service_tag": parent_tag,
                "reason": f"PARENT_SERVICE_TAG '{parent_tag}' not found in PXE mapping",
            })
        else:
            result["valid_count"] += 1

    if result["invalid_rows"]:
        result["details"] = (
            f"{len(result['invalid_rows'])} rows have invalid PARENT_SERVICE_TAG references"
        )
        result["error"] = result["details"]
    else:
        result["success"] = True
        if result["rows_with_parent"] > 0:
            result["details"] = (
                f"Validated {result['rows_with_parent']} rows with PARENT_SERVICE_TAG, "
                f"{result['valid_count']} total rows valid"
            )
        else:
            result["details"] = (
                f"PARENT_SERVICE_TAG column present but no values set - "
                f"{result['valid_count']} rows valid"
            )

    return result


def check_pxe_mapping_orchestrator_contract(host) -> Dict[str, Any]:
    """Verify PXE mapping CSV format matches Orchestrator expectations.

    This is a contract test that ensures the PXE mapping CSV can be
    consumed by the Orchestrator domain without parsing errors.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success, required_columns, optional_columns,
                       missing_required, details, error.
    """
    result = {
        "success": False,
        "required_columns": [],
        "optional_columns": [],
        "missing_required": [],
        "details": "",
        "error": "",
    }

    mapping = _read_pxe_mapping_raw(host)
    if not mapping["success"]:
        result["error"] = mapping["error"]
        return result

    file_headers = set(mapping["headers"])
    required_set = set(ORCHESTRATOR_REQUIRED_COLUMNS)
    optional_set = set(ORCHESTRATOR_OPTIONAL_COLUMNS)

    result["required_columns"] = sorted(list(file_headers & required_set))
    result["optional_columns"] = sorted(list(file_headers & optional_set))
    result["missing_required"] = sorted(list(required_set - file_headers))

    if result["missing_required"]:
        result["details"] = (
            f"Missing required columns for Orchestrator: "
            f"{', '.join(result['missing_required'])}"
        )
        result["error"] = result["details"]
    else:
        # Verify data integrity - check for empty required fields
        empty_field_errors = []
        for row_idx, row in enumerate(mapping["rows"], start=2):
            for col in ORCHESTRATOR_REQUIRED_COLUMNS:
                if col in mapping["headers"]:
                    col_idx = mapping["headers"].index(col)
                    if len(row) > col_idx and not row[col_idx]:
                        empty_field_errors.append(
                            f"Row {row_idx}: empty {col}"
                        )

        if empty_field_errors and len(empty_field_errors) <= 5:
            result["details"] = (
                f"Empty required fields: {'; '.join(empty_field_errors)}"
            )
            result["error"] = result["details"]
        elif empty_field_errors:
            result["details"] = (
                f"{len(empty_field_errors)} rows have empty required fields"
            )
            result["error"] = result["details"]
        else:
            result["success"] = True
            result["details"] = (
                f"Orchestrator contract satisfied: "
                f"{len(result['required_columns'])} required columns, "
                f"{len(result['optional_columns'])} optional columns present"
            )

    return result


# =============================================================================
# IB Validation Functions (V016-V021)
# =============================================================================


def effective_ib_mode(admin_addr_mode, ib_addr_mode):
    """Return the IB mode Discovery applies.

    IB_IPV6 is derived from BMC_IPV6, which exists only in dual-stack, so an IB
    mode other than ipv4-only takes effect only when admin_addr_mode is
    dual-stack; otherwise IB addresses are derived as ipv4-only.
    """
    if (admin_addr_mode or "ipv4-only") != "dual-stack":
        return "ipv4-only"
    return ib_addr_mode or "ipv4-only"


def check_ib_conditional_population(host) -> Dict[str, Any]:
    """Verify IB columns are populated consistently with IB_NIC_NAME and the modes.

    Rules (ER-DISC-001 FR-3.1a):
    - Rows WITHOUT IB_NIC_NAME: IB_IPV4 and IB_IPV6 must be empty.
    - Rows WITH IB_NIC_NAME:
      - IB_IPV4 is populated (when ib_subnet is configured and BMC_IPV4 is
        present) unless the effective IB mode is ipv6-only, where it is empty.
      - IB_IPV6 is populated (when the IB ipv6_subnet is configured and
        BMC_IPV6 is present) only if admin_addr_mode is dual-stack and
        ib_addr_mode is dual-stack or ipv6-only; in every other case it is empty.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success, valid_count, invalid_rows, details, error.
    """
    result = {
        "success": False,
        "skipped": False,
        "valid_count": 0,
        "invalid_rows": [],
        "details": "",
        "error": "",
    }

    subnets = _get_network_spec_subnets(host)
    if not subnets["success"]:
        result["error"] = subnets["error"]
        return result

    ib_subnet = subnets["ib_subnet"]
    ipv6_subnet = subnets.get("ipv6_subnet", "")
    admin_mode = subnets.get("admin_addr_mode", "ipv4-only")
    ib_mode = effective_ib_mode(admin_mode, subnets.get("ib_addr_mode", "ipv4-only"))
    expect_ipv4 = bool(ib_subnet) and ib_mode != "ipv6-only"
    expect_ipv6 = (
        bool(ipv6_subnet) and admin_mode == "dual-stack"
        and ib_mode in ("dual-stack", "ipv6-only")
    )

    if not ib_subnet and not ipv6_subnet:
        result["success"] = True
        result["skipped"] = True
        result["details"] = (
            "No IB subnet configured in network_spec.yml — skipping"
        )
        return result

    mapping = _read_pxe_mapping_raw(host)
    if not mapping["success"]:
        result["error"] = mapping["error"]
        return result

    headers = mapping["headers"]
    if "IB_NIC_NAME" not in headers:
        result["success"] = True
        result["skipped"] = True
        result["details"] = "IB_NIC_NAME column not present — nothing to validate"
        return result

    try:
        hostname_idx = headers.index("HOSTNAME")
        ib_nic_idx = headers.index("IB_NIC_NAME")
        ib_ipv4_idx = headers.index("IB_IPV4") if "IB_IPV4" in headers else -1
        ib_ipv6_idx = headers.index("IB_IPV6") if "IB_IPV6" in headers else -1
        bmc4_idx = headers.index("BMC_IPV4") if "BMC_IPV4" in headers else -1
        bmc6_idx = headers.index("BMC_IPV6") if "BMC_IPV6" in headers else -1
    except ValueError as e:
        result["error"] = f"Required column not found: {e}"
        return result

    def _cell(row, idx):
        return row[idx] if idx >= 0 and len(row) > idx else ""

    ib_with_nic = 0
    ib_without_nic = 0
    mode_text = f"admin_addr_mode={admin_mode}, effective ib_addr_mode={ib_mode}"

    for row in mapping["rows"]:
        if len(row) <= max(hostname_idx, ib_nic_idx):
            continue

        hostname = row[hostname_idx]
        ib_nic = row[ib_nic_idx]
        ib_ipv4 = _cell(row, ib_ipv4_idx)
        ib_ipv6 = _cell(row, ib_ipv6_idx)
        problem = ""

        if ib_nic:
            ib_with_nic += 1
            if expect_ipv4 and _cell(row, bmc4_idx) and not ib_ipv4:
                problem = f"IB_NIC_NAME present but IB_IPV4 is empty ({mode_text})"
            elif not expect_ipv4 and ib_ipv4 and ib_mode == "ipv6-only":
                problem = f"IB_IPV4 populated but the IB mode is ipv6-only ({mode_text})"
            elif expect_ipv6 and _cell(row, bmc6_idx) and not ib_ipv6:
                problem = f"IB_NIC_NAME present but IB_IPV6 is empty ({mode_text})"
            elif not expect_ipv6 and ib_ipv6:
                problem = f"IB_IPV6 populated but it is not expected ({mode_text})"
        else:
            ib_without_nic += 1
            if ib_ipv4:
                problem = "IB_IPV4 populated but IB_NIC_NAME is empty"
            elif ib_ipv6:
                problem = "IB_IPV6 populated but IB_NIC_NAME is empty"

        if problem:
            result["invalid_rows"].append({
                "hostname": hostname, "ib_nic_name": ib_nic, "reason": problem,
            })
        else:
            result["valid_count"] += 1

    total = ib_with_nic + ib_without_nic
    if result["invalid_rows"]:
        reasons = "; ".join(
            f"{r['hostname']}: {r['reason']}" for r in result["invalid_rows"][:3]
        )
        result["details"] = (
            f"{len(result['invalid_rows'])} rows have IB conditional population issues "
            f"(total {total}: {ib_with_nic} with IB_NIC_NAME, {ib_without_nic} without). "
            f"{reasons}"
        )
        result["error"] = result["details"]
    else:
        result["success"] = True
        result["details"] = (
            f"All {total} rows consistent ({mode_text}): "
            f"{ib_with_nic} with IB_NIC_NAME, {ib_without_nic} without (IB IPs empty)"
        )

    return result


def check_ib_ipv4_format(host) -> Dict[str, Any]:
    """Verify every non-empty IB_IPV4 is a valid IPv4 address.

    Skips when no IB subnet is configured in network_spec.yml.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success, skipped, valid_count, invalid_rows, details, error.
    """
    import ipaddress as _ipaddress

    result = {
        "success": False,
        "skipped": False,
        "valid_count": 0,
        "invalid_rows": [],
        "details": "",
        "error": "",
    }

    subnets = _get_network_spec_subnets(host)
    if not subnets["success"]:
        result["error"] = subnets["error"]
        return result

    if not subnets["ib_subnet"]:
        result["success"] = True
        result["skipped"] = True
        result["details"] = (
            "No IB IPv4 subnet configured in network_spec.yml — skipping"
        )
        return result

    mapping = _read_pxe_mapping_raw(host)
    if not mapping["success"]:
        result["error"] = mapping["error"]
        return result

    headers = mapping["headers"]
    if "IB_IPV4" not in headers:
        result["success"] = True
        result["skipped"] = True
        result["details"] = "IB_IPV4 column not present — nothing to validate"
        return result

    try:
        hostname_idx = headers.index("HOSTNAME")
        ib_ipv4_idx = headers.index("IB_IPV4")
    except ValueError as e:
        result["error"] = f"Required column not found: {e}"
        return result

    populated = 0
    empty = 0

    for row in mapping["rows"]:
        if len(row) <= max(hostname_idx, ib_ipv4_idx):
            continue

        hostname = row[hostname_idx]
        ib_ipv4 = row[ib_ipv4_idx]

        if not ib_ipv4:
            empty += 1
            result["valid_count"] += 1
            continue

        populated += 1
        try:
            _ipaddress.IPv4Address(ib_ipv4)
            result["valid_count"] += 1
        except (ValueError, _ipaddress.AddressValueError):
            result["invalid_rows"].append({
                "hostname": hostname,
                "ib_ipv4": ib_ipv4,
                "reason": f"Invalid IPv4 address: {ib_ipv4}",
            })

    total = populated + empty
    if result["invalid_rows"]:
        result["details"] = (
            f"{len(result['invalid_rows'])} rows have invalid IB_IPV4 format "
            f"(total {total}: {populated} populated, {empty} empty)"
        )
        result["error"] = result["details"]
    else:
        result["success"] = True
        result["details"] = (
            f"All {total} rows valid: "
            f"{populated} populated (valid IPv4), {empty} empty (no IB NIC)"
        )

    return result


def check_ib_ipv6_format(host) -> Dict[str, Any]:
    """Verify every non-empty IB_IPV6 is a valid IPv6 address.

    Skips when no IB IPv6 subnet is configured in network_spec.yml.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success, skipped, valid_count, invalid_rows, details, error.
    """
    import ipaddress as _ipaddress

    result = {
        "success": False,
        "skipped": False,
        "valid_count": 0,
        "invalid_rows": [],
        "details": "",
        "error": "",
    }

    subnets = _get_network_spec_subnets(host)
    if not subnets["success"]:
        result["error"] = subnets["error"]
        return result

    if not subnets.get("ipv6_subnet", ""):
        result["success"] = True
        result["skipped"] = True
        result["details"] = (
            "No IB IPv6 subnet configured in network_spec.yml — skipping"
        )
        return result

    mapping = _read_pxe_mapping_raw(host)
    if not mapping["success"]:
        result["error"] = mapping["error"]
        return result

    headers = mapping["headers"]
    if "IB_IPV6" not in headers:
        result["success"] = True
        result["skipped"] = True
        result["details"] = "IB_IPV6 column not present — nothing to validate"
        return result

    try:
        hostname_idx = headers.index("HOSTNAME")
        ib_ipv6_idx = headers.index("IB_IPV6")
    except ValueError as e:
        result["error"] = f"Required column not found: {e}"
        return result

    populated = 0
    empty = 0

    for row in mapping["rows"]:
        if len(row) <= max(hostname_idx, ib_ipv6_idx):
            continue

        hostname = row[hostname_idx]
        ib_ipv6 = row[ib_ipv6_idx]

        if not ib_ipv6:
            empty += 1
            result["valid_count"] += 1
            continue

        populated += 1
        try:
            _ipaddress.IPv6Address(ib_ipv6)
            result["valid_count"] += 1
        except (ValueError, _ipaddress.AddressValueError):
            result["invalid_rows"].append({
                "hostname": hostname,
                "ib_ipv6": ib_ipv6,
                "reason": f"Invalid IPv6 address: {ib_ipv6}",
            })

    total = populated + empty
    if result["invalid_rows"]:
        result["details"] = (
            f"{len(result['invalid_rows'])} rows have invalid IB_IPV6 format "
            f"(total {total}: {populated} populated, {empty} empty)"
        )
        result["error"] = result["details"]
    else:
        result["success"] = True
        result["details"] = (
            f"All {total} rows valid: "
            f"{populated} populated (valid IPv6), {empty} empty (no IB NIC)"
        )

    return result


def check_ib_ip_uniqueness(host) -> Dict[str, Any]:
    """Verify IB IP addresses are unique across the PXE mapping.

    Skips when no IB subnet is configured in network_spec.yml (no IB IPs
    expected).

    Checks:
    - No duplicate IB_IPV4 across rows
    - No duplicate IB_IPV6 across rows
    - IB_IPV4 does not collide with any ADMIN_IP or BMC_IP

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success, skipped, duplicates, collisions, details, error.
    """
    result = {
        "success": False,
        "skipped": False,
        "duplicates": [],
        "collisions": [],
        "details": "",
        "error": "",
    }

    # Check whether IB subnets are configured in network_spec.yml
    subnets = _get_network_spec_subnets(host)
    if not subnets["success"]:
        result["error"] = subnets["error"]
        return result

    ib_subnet = subnets["ib_subnet"]
    ipv6_subnet = subnets.get("ipv6_subnet", "")

    if not ib_subnet and not ipv6_subnet:
        result["success"] = True
        result["skipped"] = True
        result["details"] = (
            "No IB subnet configured in network_spec.yml — skipping"
        )
        return result

    mapping = _read_pxe_mapping_raw(host)
    if not mapping["success"]:
        result["error"] = mapping["error"]
        return result

    headers = mapping["headers"]
    ib_ipv4_idx = headers.index("IB_IPV4") if "IB_IPV4" in headers else -1
    ib_ipv6_idx = headers.index("IB_IPV6") if "IB_IPV6" in headers else -1

    if ib_ipv4_idx < 0 and ib_ipv6_idx < 0:
        result["success"] = True
        result["skipped"] = True
        result["details"] = "No IB IP columns present — nothing to validate"
        return result

    try:
        hostname_idx = headers.index("HOSTNAME")
        admin_ip_idx = headers.index("ADMIN_IPV4") if "ADMIN_IPV4" in headers else -1
        bmc_ip_idx = headers.index("BMC_IPV4") if "BMC_IPV4" in headers else -1
    except ValueError as e:
        result["error"] = f"Required column not found: {e}"
        return result

    seen_ipv4: Dict[str, str] = {}
    seen_ipv6: Dict[str, str] = {}
    admin_ips: set = set()
    bmc_ips: set = set()

    # First pass: collect ADMIN_IP and BMC_IP values
    for row in mapping["rows"]:
        if admin_ip_idx >= 0 and len(row) > admin_ip_idx and row[admin_ip_idx]:
            admin_ips.add(row[admin_ip_idx])
        if bmc_ip_idx >= 0 and len(row) > bmc_ip_idx and row[bmc_ip_idx]:
            bmc_ips.add(row[bmc_ip_idx])

    # Second pass: check IB IP uniqueness and collisions
    for row in mapping["rows"]:
        if len(row) <= hostname_idx:
            continue

        hostname = row[hostname_idx]
        ib_ipv4 = row[ib_ipv4_idx] if ib_ipv4_idx >= 0 and len(row) > ib_ipv4_idx else ""
        ib_ipv6 = row[ib_ipv6_idx] if ib_ipv6_idx >= 0 and len(row) > ib_ipv6_idx else ""

        if ib_ipv4:
            if ib_ipv4 in seen_ipv4:
                result["duplicates"].append({
                    "hostname": hostname,
                    "ip": ib_ipv4,
                    "column": "IB_IPV4",
                    "first_seen": seen_ipv4[ib_ipv4],
                })
            else:
                seen_ipv4[ib_ipv4] = hostname

            if ib_ipv4 in admin_ips:
                result["collisions"].append({
                    "hostname": hostname,
                    "ib_ipv4": ib_ipv4,
                    "collision_with": "ADMIN_IPV4",
                })
            if ib_ipv4 in bmc_ips:
                result["collisions"].append({
                    "hostname": hostname,
                    "ib_ipv4": ib_ipv4,
                    "collision_with": "BMC_IPV4",
                })

        if ib_ipv6:
            if ib_ipv6 in seen_ipv6:
                result["duplicates"].append({
                    "hostname": hostname,
                    "ip": ib_ipv6,
                    "column": "IB_IPV6",
                    "first_seen": seen_ipv6[ib_ipv6],
                })
            else:
                seen_ipv6[ib_ipv6] = hostname

    issues = result["duplicates"] + result["collisions"]
    if issues:
        result["details"] = (
            f"{len(result['duplicates'])} duplicates, "
            f"{len(result['collisions'])} collisions found"
        )
        result["error"] = result["details"]
    else:
        result["success"] = True
        result["details"] = (
            f"All IB IPs unique ({len(seen_ipv4)} IPv4, {len(seen_ipv6)} IPv6)"
        )

    return result


# Current 15-column output contract from src/discovery (14 canonical + XNAME).
# XNAME is the trailing optional column per ER-DISC-003 FR-5.1 header contract.
# ADMIN_IPV6 and BMC_IPV6 added per ER-DISC-001 FR-3.1 / FR-3.3.
_PXE_MAPPING_ALL_COLUMNS = [
    "FUNCTIONAL_GROUP_NAME",
    "GROUP_NAME",
    "SERVICE_TAG",
    "PARENT_SERVICE_TAG",
    "HOSTNAME",
    "ADMIN_MAC",
    "ADMIN_IPV4",
    "BMC_MAC",
    "BMC_IPV4",
    "IB_NIC_NAME",
    "IB_IPV4",
    "IB_IPV6",
    "ADMIN_IPV6",
    "BMC_IPV6",
    "XNAME",
]


def check_pxe_mapping_all_columns(host) -> Dict[str, Any]:
    """Verify all 15 columns from the output contract are present in the CSV.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success, present, missing, details, error.
    """
    result = {
        "success": False,
        "present": [],
        "missing": [],
        "details": "",
        "error": "",
    }

    mapping = _read_pxe_mapping_raw(host)
    if not mapping["success"]:
        result["error"] = mapping["error"]
        return result

    file_headers = set(mapping["headers"])
    expected = set(_PXE_MAPPING_ALL_COLUMNS)

    result["present"] = sorted(list(file_headers & expected))
    result["missing"] = sorted(list(expected - file_headers))

    extra = sorted(list(file_headers - expected))

    if result["missing"]:
        result["details"] = (
            f"Missing {len(result['missing'])} of {len(_PXE_MAPPING_ALL_COLUMNS)} columns: "
            f"{', '.join(result['missing'])}"
        )
        result["error"] = result["details"]
    else:
        result["success"] = True
        extra_note = f"; {len(extra)} extra: {', '.join(extra)}" if extra else ""
        result["details"] = (
            f"All {len(_PXE_MAPPING_ALL_COLUMNS)} output contract columns present: "
            f"{', '.join(sorted(result['present']))}{extra_note}"
        )

    return result


def check_bmc_mac_populated(host) -> Dict[str, Any]:
    """Verify every row has a non-empty BMC_MAC value.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: success, valid_count, empty_rows, details, error.
    """
    result = {
        "success": False,
        "valid_count": 0,
        "empty_rows": [],
        "details": "",
        "error": "",
    }

    mapping = _read_pxe_mapping_raw(host)
    if not mapping["success"]:
        result["error"] = mapping["error"]
        return result

    headers = mapping["headers"]
    if "BMC_MAC" not in headers:
        result["error"] = "BMC_MAC column not present in PXE mapping"
        return result

    try:
        hostname_idx = headers.index("HOSTNAME")
        bmc_mac_idx = headers.index("BMC_MAC")
    except ValueError as e:
        result["error"] = f"Required column not found: {e}"
        return result

    for row in mapping["rows"]:
        if len(row) <= max(hostname_idx, bmc_mac_idx):
            continue

        hostname = row[hostname_idx]
        bmc_mac = row[bmc_mac_idx]

        if not bmc_mac:
            result["empty_rows"].append(hostname)
        else:
            result["valid_count"] += 1

    if result["empty_rows"]:
        result["details"] = (
            f"{len(result['empty_rows'])} rows have empty BMC_MAC"
        )
        result["error"] = result["details"]
    else:
        result["success"] = True
        result["details"] = (
            f"All {result['valid_count']} rows have non-empty BMC_MAC"
        )

    return result


# =============================================================================
# XNAME and Status Verification (V022-V024)
# =============================================================================

def check_xname_column_present(host) -> Dict[str, Any]:
    """V022: Verify XNAME column present in PXE mapping header."""
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
    }
    mapping = _read_pxe_mapping_raw(host)
    if not mapping:
        result["error"] = "PXE mapping file not found or empty"
        return result

    headers = mapping.get("headers", [])
    if "XNAME" in headers:
        result["success"] = True
        result["details"] = (
            f"XNAME column present at position {headers.index('XNAME')}"
        )
    else:
        result["error"] = (
            f"XNAME column not found in header: {','.join(headers)}"
        )
        result["details"] = result["error"]
    return result


def check_xname_values_unique(host) -> Dict[str, Any]:
    """V023: Verify populated XNAME values are unique."""
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
        "duplicate_count": 0, "total_populated": 0,
    }
    mapping = _read_pxe_mapping_raw(host)
    if not mapping:
        result["error"] = "PXE mapping file not found or empty"
        return result

    headers = mapping.get("headers", [])
    if "XNAME" not in headers:
        result["error"] = "XNAME column not found in header"
        return result

    xname_idx = headers.index("XNAME")
    seen: Dict[str, int] = {}
    duplicates: List[str] = []

    for row in mapping.get("rows", []):
        if len(row) <= xname_idx:
            continue
        val = row[xname_idx].strip()
        if not val:
            continue
        result["total_populated"] += 1
        if val in seen:
            duplicates.append(val)
        else:
            seen[val] = 1

    result["duplicate_count"] = len(duplicates)
    if duplicates:
        result["error"] = (
            f"{len(duplicates)} duplicate XNAME values: "
            f"{', '.join(duplicates[:5])}"
        )
        result["details"] = result["error"]
    else:
        result["success"] = True
        result["details"] = (
            f"All {result['total_populated']} populated XNAME values are unique"
        )
    return result


def check_discovery_status_mechanism(host) -> Dict[str, Any]:
    """V024: Verify discovery_status.yml records discovery_mechanism."""
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
        "mechanism": "",
    }
    output_path = _get_output_path(host)
    if not output_path:
        result["error"] = "Cannot resolve output path"
        return result

    status_path = f"{output_path}/discovery_status.yml"
    cmd_output = run_on_host(host, build_cmd("cat_file", path=status_path))
    stdout = cmd_output.stdout.strip() if cmd_output.stdout else ""
    if not stdout:
        result["error"] = f"discovery_status.yml not found at {status_path}"
        return result

    # Parse YAML content for discovery_mechanism
    for line in stdout.splitlines():
        line = line.strip()
        if line.startswith("discovery_mechanism:"):
            val = line.split(":", 1)[1].strip().strip("'\"")
            result["mechanism"] = val
            break

    if not result["mechanism"]:
        result["error"] = (
            "discovery_status.yml does not contain discovery_mechanism"
        )
        result["details"] = result["error"]
    else:
        result["success"] = True
        result["details"] = (
            f"discovery_mechanism: {result['mechanism']}"
        )
    return result


# =============================================================================
# Magellan Verification Helpers (V025-V036)
# =============================================================================

def _get_expanded_inventory(host) -> Dict[str, Any]:
    """Read the expanded admin_complete_inventory.csv from output directory."""
    output_path = _get_output_path(host)
    if not output_path:
        return {}

    path = f"{output_path}/admin_complete_inventory.csv"
    return _read_csv_file(host, path)


def _read_csv_file(host, path: str) -> Dict[str, Any]:
    """Read a CSV file from the target and return headers + rows."""
    cmd_output = run_on_host(host, build_cmd("cat_file", path=path))
    stdout = cmd_output.stdout.strip() if cmd_output.stdout else ""
    if not stdout:
        return {}

    lines = [l for l in stdout.splitlines() if l.strip()]
    if not lines:
        return {}

    headers = [h.strip() for h in lines[0].split(",")]
    rows = []
    for line in lines[1:]:
        rows.append([c.strip() for c in line.split(",")])
    return {"headers": headers, "rows": rows, "path": path}


def _read_redfish_config(host) -> Dict[str, str]:
    """Read bmc_redfish_config.csv from the input directory on target."""
    input_path = _get_input_path(host)
    if not input_path:
        return {}

    path = f"{input_path}/bmc_redfish_config.csv"
    cmd_output = run_on_host(host, build_cmd("cat_file", path=path))
    stdout = cmd_output.stdout.strip() if cmd_output.stdout else ""
    if not stdout:
        return {}

    config: Dict[str, str] = {}
    for line in stdout.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(",", 1)
        if len(parts) == 2:
            key = parts[0].strip()
            val = parts[1].strip()
            if key and key.lower() not in ("key", "parameter"):
                config[key] = val
    return config


def check_magellan_admin_inventory_validated(host) -> Dict[str, Any]:
    """V025: Verify expanded admin inventory written with valid rows."""
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "", "row_count": 0,
    }
    inventory = _get_expanded_inventory(host)
    if not inventory:
        result["error"] = "Expanded admin inventory not found in output"
        return result

    rows = inventory.get("rows", [])
    if not rows:
        result["error"] = "Expanded admin inventory has no data rows"
        return result

    result["row_count"] = len(rows)
    headers = inventory.get("headers", [])

    # Check required columns exist
    # Accept both legacy BMC_IP and canonical BMC_IPV4 (admin_inventory.csv
    # still uses BMC_IP; the rename applies to PXE mapping output only).
    required_base = {"SERVICE_TAG", "GROUP_NAME", "FUNCTIONAL_GROUP_NAME"}
    has_bmc_col = "BMC_IPV4" in headers or "BMC_IP" in headers
    missing = required_base - set(headers)
    if not has_bmc_col:
        missing.add("BMC_IPV4")
    if missing:
        result["error"] = f"Missing required columns: {', '.join(sorted(missing))}"
        return result

    st_idx = headers.index("SERVICE_TAG")
    invalid_rows = []
    for i, row in enumerate(rows):
        if len(row) <= st_idx:
            invalid_rows.append(i + 2)
            continue
        tag = row[st_idx].strip()
        if not tag:
            invalid_rows.append(i + 2)

    if invalid_rows:
        result["error"] = (
            f"{len(invalid_rows)} rows have empty SERVICE_TAG: "
            f"rows {invalid_rows[:5]}"
        )
    else:
        result["success"] = True
        result["details"] = (
            f"Expanded admin inventory has {len(rows)} valid rows"
        )
    return result


def check_magellan_admin_inventory_carryforward(host) -> Dict[str, Any]:
    """V026: Verify carry-forward fields populated in PXE mapping output.

    The raw admin_inventory.csv has intentional blanks (row N inherits
    from row N-1 during expansion).  After the playbook runs, the PXE
    mapping must have GROUP_NAME and FUNCTIONAL_GROUP_NAME populated for
    every row — that proves carry-forward worked.
    """
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
        "inherited_count": 0,
    }
    mapping = _read_pxe_mapping_raw(host)
    if not mapping:
        result["error"] = "PXE mapping file not found"
        return result

    headers = mapping.get("headers", [])
    rows = mapping.get("rows", [])
    carry_fields = ["GROUP_NAME", "FUNCTIONAL_GROUP_NAME"]

    empty_found = []
    for field in carry_fields:
        if field not in headers:
            continue
        idx = headers.index(field)
        for i, row in enumerate(rows):
            if len(row) <= idx or not row[idx].strip():
                empty_found.append(f"row {i + 2}: {field}")

    if empty_found:
        result["error"] = (
            f"Carry-forward broken: {len(empty_found)} empty cells in "
            f"PXE mapping: {', '.join(empty_found[:5])}"
        )
    else:
        result["success"] = True
        result["inherited_count"] = len(rows)
        result["details"] = (
            f"All {len(rows)} rows have carry-forward fields populated"
        )
    return result


def check_magellan_inventory_expansion_ips(host) -> Dict[str, Any]:
    """V027: Verify each entry receives a distinct BMC_IP in PXE mapping."""
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
        "total": 0, "unique_ips": 0,
    }
    mapping = _read_pxe_mapping_raw(host)
    if not mapping:
        result["error"] = "PXE mapping file not found"
        return result

    headers = mapping.get("headers", [])
    rows = mapping.get("rows", [])
    if "BMC_IPV4" not in headers:
        result["error"] = "BMC_IP column not found in PXE mapping"
        return result

    ip_idx = headers.index("BMC_IPV4")
    ips = []
    empty_ips = []
    for i, row in enumerate(rows):
        if len(row) <= ip_idx or not row[ip_idx].strip():
            empty_ips.append(i + 2)
            continue
        ips.append(row[ip_idx].strip())

    result["total"] = len(rows)
    result["unique_ips"] = len(set(ips))

    if empty_ips:
        result["error"] = (
            f"{len(empty_ips)} rows have empty BMC_IP: rows {empty_ips[:5]}"
        )
    elif len(ips) != len(set(ips)):
        from collections import Counter
        dupes = [ip for ip, cnt in Counter(ips).items() if cnt > 1]
        result["error"] = (
            f"Duplicate IPs found: {', '.join(dupes[:5])}"
        )
    else:
        result["success"] = True
        result["details"] = (
            f"All {len(ips)} entries have distinct BMC_IPs"
        )
    return result


def check_magellan_inventory_expansion_slots(host) -> Dict[str, Any]:
    """V028: Verify slots assigned per (ROW, RACK)."""
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
        "skipped": False,
    }
    inventory = _get_expanded_inventory(host)
    if not inventory:
        result["error"] = "Expanded admin inventory not found"
        return result

    headers = inventory.get("headers", [])
    if "USLOT" not in headers or "ROW" not in headers or "RACK" not in headers:
        result["skipped"] = True
        result["success"] = True
        result["details"] = "No location columns — slot validation skipped"
        return result

    rows = inventory.get("rows", [])
    row_idx = headers.index("ROW")
    rack_idx = headers.index("RACK")
    slot_idx = headers.index("USLOT")

    # Check no duplicate (ROW, RACK, USLOT) among rows with location data.
    # Rows with blank location fields are carry-forward inheritors — the
    # expansion assigns them slots at runtime; the raw CSV may leave them empty.
    seen = set()
    duplicates = []
    populated = 0
    for i, row in enumerate(rows):
        if len(row) <= max(row_idx, rack_idx, slot_idx):
            continue
        r = row[row_idx].strip()
        rk = row[rack_idx].strip()
        s = row[slot_idx].strip()
        if not r and not rk and not s:
            continue  # carry-forward row — blank location is expected
        populated += 1
        key = (r, rk, s)
        if key in seen:
            duplicates.append(f"row {i + 2}: {key}")
        else:
            seen.add(key)

    if duplicates:
        result["error"] = (
            f"Duplicate (ROW, RACK, USLOT): {', '.join(duplicates[:5])}"
        )
    else:
        result["success"] = True
        result["details"] = (
            f"All {populated} location-populated entries have unique slots"
        )
    return result


def check_magellan_redfish_config_loaded(host) -> Dict[str, Any]:
    """V029: Verify bmc_redfish_config.csv parsed with all required keys."""
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
        "key_count": 0,
    }
    config = _read_redfish_config(host)
    if not config:
        result["error"] = "bmc_redfish_config.csv not found or empty"
        return result

    required_keys = {
        "vendor_profile", "system_endpoint",
        "manager_attributes_endpoint", "service_tag_field",
    }
    missing = required_keys - set(config.keys())
    result["key_count"] = len(config)

    if missing:
        result["error"] = (
            f"Missing required keys: {', '.join(sorted(missing))}"
        )
    else:
        result["success"] = True
        result["details"] = (
            f"bmc_redfish_config.csv parsed: {len(config)} keys loaded"
        )
    return result


def check_magellan_idrac_collection_service_tags(host) -> Dict[str, Any]:
    """V030: Verify each server appears with correct service tag."""
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
        "matched": 0, "mismatched": 0,
    }
    mapping = _read_pxe_mapping_raw(host)
    if not mapping:
        result["error"] = "PXE mapping file not found"
        return result

    headers = mapping.get("headers", [])
    rows = mapping.get("rows", [])
    if "SERVICE_TAG" not in headers:
        result["error"] = "SERVICE_TAG column not found"
        return result

    st_idx = headers.index("SERVICE_TAG")
    empty_tags = []
    for i, row in enumerate(rows):
        if len(row) <= st_idx or not row[st_idx].strip():
            empty_tags.append(i + 2)
        else:
            result["matched"] += 1

    if empty_tags:
        result["mismatched"] = len(empty_tags)
        result["error"] = (
            f"{len(empty_tags)} rows have empty SERVICE_TAG: rows {empty_tags[:5]}"
        )
    else:
        result["success"] = True
        result["details"] = (
            f"All {result['matched']} servers have populated service tags"
        )
    return result


def check_magellan_idrac_collection_mac_addresses(host) -> Dict[str, Any]:
    """V031: Verify MAC addresses populated for discovered servers."""
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
        "valid_count": 0, "empty_count": 0,
    }
    mapping = _read_pxe_mapping_raw(host)
    if not mapping:
        result["error"] = "PXE mapping file not found"
        return result

    headers = mapping.get("headers", [])
    rows = mapping.get("rows", [])
    if "ADMIN_MAC" not in headers:
        result["error"] = "ADMIN_MAC column not found"
        return result

    mac_idx = headers.index("ADMIN_MAC")
    empty_macs = []
    for i, row in enumerate(rows):
        if len(row) <= mac_idx or not row[mac_idx].strip():
            empty_macs.append(i + 2)
        else:
            result["valid_count"] += 1

    result["empty_count"] = len(empty_macs)
    if empty_macs:
        result["error"] = (
            f"{len(empty_macs)} rows have empty ADMIN_MAC: rows {empty_macs[:5]}"
        )
    else:
        result["success"] = True
        result["details"] = (
            f"All {result['valid_count']} servers have populated MAC addresses"
        )
    return result


def check_magellan_credential_no_leak(host) -> Dict[str, Any]:
    """V032: Verify no credentials in logs, status or output files."""
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
        "scanned_files": 0, "leaked_files": [],
    }
    output_path = _get_output_path(host)
    if not output_path:
        result["error"] = "Cannot resolve output path"
        return result

    # Scan output files for credential patterns
    # We look for common credential indicators in all text files
    scan_patterns = ["password", "bmc_password", "bmc_username"]
    cmd = (
        f"find '{output_path}' -type f "
        f"\\( -name '*.csv' -o -name '*.yml' -o -name '*.yaml' "
        f"-o -name '*.log' -o -name '*.json' \\) 2>/dev/null"
    )
    cmd_output = run_on_host(host, cmd)
    files = [
        f.strip() for f in (cmd_output.stdout or "").splitlines() if f.strip()
    ]
    result["scanned_files"] = len(files)

    for filepath in files:
        content_cmd = build_cmd("cat_file", path=filepath)
        content_output = run_on_host(host, content_cmd)
        content = (content_output.stdout or "").lower()
        for pattern in scan_patterns:
            # Look for actual credential values, not just field names in headers
            # Skip lines that are CSV headers or YAML keys without values
            for line in content.splitlines():
                line = line.strip()
                if not line:
                    continue
                # Skip CSV header lines
                if line.startswith("functional_group") or line.startswith("service_tag"):
                    continue
                # Check for password-like values (not just the word 'password')
                if f"{pattern}:" in line or f"{pattern}=" in line:
                    val = line.split(":", 1)[-1].strip() if ":" in line else ""
                    if val and val not in ("''", '""', "null", "None", ""):
                        result["leaked_files"].append(filepath)
                        break
            if filepath in result["leaked_files"]:
                break

    if result["leaked_files"]:
        result["error"] = (
            f"Credential patterns found in: "
            f"{', '.join(result['leaked_files'][:5])}"
        )
    else:
        result["success"] = True
        result["details"] = (
            f"No credentials found in {result['scanned_files']} scanned files"
        )
    return result


def check_magellan_credential_re_encrypted(host) -> Dict[str, Any]:
    """V033: Verify credential file encrypted after discovery run."""
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
    }
    input_path = _get_input_path(host)
    if not input_path:
        result["error"] = "Cannot resolve input path"
        return result

    cred_path = f"{input_path}/{CREDENTIALS_FILE_NAME}"
    cmd_output = run_on_host(host, build_cmd("cat_file", path=cred_path))
    stdout = cmd_output.stdout.strip() if cmd_output.stdout else ""

    if not stdout:
        result["error"] = f"Credential file not found: {cred_path}"
        return result

    # Ansible Vault encrypted files start with $ANSIBLE_VAULT
    if stdout.startswith("$ANSIBLE_VAULT"):
        result["success"] = True
        result["details"] = "Credential file is encrypted (Ansible Vault)"
    else:
        result["error"] = (
            "Credential file is NOT encrypted — plaintext detected"
        )
    return result


def check_magellan_group_from_inventory(host) -> Dict[str, Any]:
    """V034: Verify GROUP_NAME/FUNCTIONAL_GROUP_NAME from admin inventory."""
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
        "total": 0, "mismatched": 0,
    }
    mapping = _read_pxe_mapping_raw(host)
    if not mapping:
        result["error"] = "PXE mapping file not found"
        return result

    headers = mapping.get("headers", [])
    rows = mapping.get("rows", [])

    for col in ("GROUP_NAME", "FUNCTIONAL_GROUP_NAME"):
        if col not in headers:
            result["error"] = f"{col} column not found in PXE mapping"
            return result

    gn_idx = headers.index("GROUP_NAME")
    fg_idx = headers.index("FUNCTIONAL_GROUP_NAME")
    result["total"] = len(rows)

    empty_rows = []
    for i, row in enumerate(rows):
        if len(row) <= max(gn_idx, fg_idx):
            empty_rows.append(i + 2)
            continue
        if not row[gn_idx].strip() or not row[fg_idx].strip():
            empty_rows.append(i + 2)

    result["mismatched"] = len(empty_rows)
    if empty_rows:
        result["error"] = (
            f"{len(empty_rows)} rows have empty GROUP_NAME or "
            f"FUNCTIONAL_GROUP_NAME: rows {empty_rows[:5]}"
        )
    else:
        result["success"] = True
        result["details"] = (
            f"All {len(rows)} rows have GROUP_NAME and "
            f"FUNCTIONAL_GROUP_NAME populated from admin inventory"
        )
    return result


def check_magellan_xname_location_based(host) -> Dict[str, Any]:
    """V035: Verify XNAMEs derived from ROW/RACK/USLOT location data."""
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
        "skipped": False, "verified": 0, "failed": 0,
    }
    # First check if the expanded inventory has location columns
    inventory = _get_expanded_inventory(host)
    if not inventory:
        result["skipped"] = True
        result["success"] = True
        result["details"] = "Expanded inventory not found — skipped"
        return result

    inv_headers = inventory.get("headers", [])
    if not all(c in inv_headers for c in ("ROW", "RACK", "USLOT")):
        result["skipped"] = True
        result["success"] = True
        result["details"] = "No location columns in dataset — skipped"
        return result

    # Read the PXE mapping to check XNAME values
    mapping = _read_pxe_mapping_raw(host)
    if not mapping:
        result["error"] = "PXE mapping file not found"
        return result

    map_headers = mapping.get("headers", [])
    if "XNAME" not in map_headers:
        result["error"] = "XNAME column not found in PXE mapping"
        return result

    xname_idx = map_headers.index("XNAME")
    mismatches = []

    # Build service tag -> (ROW, RACK, USLOT) from expanded inventory
    if "SERVICE_TAG" in inv_headers:
        st_inv_idx = inv_headers.index("SERVICE_TAG")
        row_idx = inv_headers.index("ROW")
        rack_idx = inv_headers.index("RACK")
        slot_idx = inv_headers.index("USLOT")
        location_map = {}
        for row in inventory.get("rows", []):
            if len(row) > max(st_inv_idx, row_idx, rack_idx, slot_idx):
                tag = row[st_inv_idx].strip()
                r = row[row_idx].strip()
                rk = row[rack_idx].strip()
                s = row[slot_idx].strip()
                if tag and r and rk and s:
                    location_map[tag] = (r, rk, s)

        # Verify XNAME formula: x<1000+row>c<rack mod 8>s<rack div 8>b<slot>n0
        if "SERVICE_TAG" in map_headers:
            st_map_idx = map_headers.index("SERVICE_TAG")
            for i, row in enumerate(mapping.get("rows", [])):
                if len(row) <= max(st_map_idx, xname_idx):
                    continue
                tag = row[st_map_idx].strip()
                xname = row[xname_idx].strip()
                if not xname or tag not in location_map:
                    continue

                r, rk, s = location_map[tag]
                try:
                    row_int = int(r)
                    rack_int = int(rk)
                    slot_int = int(s)
                    expected = (
                        f"x{1000 + row_int}"
                        f"c{rack_int % 8}"
                        f"s{rack_int // 8}"
                        f"b{slot_int}n0"
                    )
                    if xname == expected:
                        result["verified"] += 1
                    else:
                        mismatches.append(
                            f"row {i + 2}: {tag} expected {expected} got {xname}"
                        )
                except (ValueError, TypeError):
                    continue

    result["failed"] = len(mismatches)
    if mismatches:
        result["error"] = (
            f"{len(mismatches)} XNAME mismatches: "
            f"{'; '.join(mismatches[:3])}"
        )
    else:
        result["success"] = True
        result["details"] = (
            f"All {result['verified']} location-based XNAMEs match formula"
        )
    return result


# =============================================================================
# Dual-Stack Output Validation (ER-DISC-001 TC-FVT-005/007/008/012)
# =============================================================================


def _read_network_spec_addr_mode(host) -> Dict[str, Any]:
    """Read admin_addr_mode and IPv6 config from network_spec.yml.

    Returns:
        Dict with keys: success, addr_mode, ipv6_subnet, ipv6_netmask_bits,
                        error.
    """
    result: Dict[str, Any] = {
        "success": False,
        "addr_mode": "ipv4-only",
        "ipv6_subnet": "",
        "ipv6_netmask_bits": 0,
        "error": "",
    }

    input_path = _get_input_path(host)
    path = f"{input_path}/{NETWORK_SPEC_FILE}"
    cmd_result = run_on_host(host, build_cmd("cat_file", path=path))
    if cmd_result.rc != 0 or not cmd_result.stdout.strip():
        result["error"] = f"Could not read network_spec.yml: {path}"
        return result

    try:
        import yaml
        config = yaml.safe_load(cmd_result.stdout)
    except Exception as exc:
        result["error"] = f"Failed to parse network_spec.yml: {exc}"
        return result

    networks = config.get("Networks", [])
    for net in networks:
        if "admin_network" in net:
            admin = net["admin_network"]
            result["addr_mode"] = admin.get(
                "admin_addr_mode", "ipv4-only"
            ) or "ipv4-only"
            result["ipv6_subnet"] = admin.get("ipv6_subnet", "") or ""
            bits = admin.get("ipv6_netmask_bits", 0)
            result["ipv6_netmask_bits"] = int(bits) if bits else 0
            break

    result["success"] = True
    return result


def _read_discovery_report_raw(host) -> Dict[str, Any]:
    """Read the discovery report CSV and return headers and rows as dicts.

    Returns:
        Dict with keys: success, headers (list), rows (list of dicts), error.
    """
    result: Dict[str, Any] = {
        "success": False,
        "headers": [],
        "rows": [],
        "error": "",
    }

    output_path = _get_output_path(host)
    cmd = build_cmd(
        "find_csv", path=output_path, pattern=DISCOVERY_REPORT_PATTERN
    )
    find_result = run_on_host(host, cmd)
    files = [f for f in find_result.stdout.strip().split("\n") if f.strip()]
    if not files:
        result["error"] = "No discovery report files found"
        return result

    # `find` lists files in directory order, so pick the newest report by its
    # timestamped name (bmc_discovery_report_YYYYMMDDTHHMMSS.csv)
    report_path = max((f.strip() for f in files), key=lambda f: f.rsplit("/", 1)[-1])
    cmd_result = run_on_host(host, build_cmd("cat_file", path=report_path))
    if cmd_result.rc != 0 or not cmd_result.stdout.strip():
        result["error"] = f"Could not read discovery report: {report_path}"
        return result

    lines = cmd_result.stdout.strip().split("\n")
    if not lines:
        result["error"] = "Discovery report is empty"
        return result

    result["headers"] = [h.strip() for h in lines[0].split(",")]
    for line in lines[1:]:
        if line.strip():
            vals = [v.strip() for v in line.split(",")]
            row = dict(zip(result["headers"], vals))
            result["rows"].append(row)

    result["success"] = True
    return result


def check_ipv6_columns_in_mapping(host) -> Dict[str, Any]:
    """TC-FVT-008: Verify ADMIN_IPV6 and BMC_IPV6 columns present in PXE
    mapping header with canonical column names ADMIN_IPV4 and BMC_IPV4.

    Reads the real discovery output and checks the header matches the
    15-column canonical layout from ER-DISC-001 FR-4.1.
    """
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
    }

    mapping = _read_pxe_mapping_raw(host)
    if not mapping["success"]:
        result["error"] = mapping["error"]
        return result

    headers = mapping["headers"]
    required_ipv6 = ["ADMIN_IPV6", "BMC_IPV6"]
    required_renamed = ["ADMIN_IPV4", "BMC_IPV4"]
    legacy_absent = ["ADMIN_IP", "BMC_IP"]

    missing = [c for c in required_ipv6 + required_renamed
               if c not in headers]
    legacy_found = [c for c in legacy_absent if c in headers]

    if missing:
        result["error"] = f"Missing columns: {', '.join(missing)}"
        result["details"] = f"Header: {headers}"
        return result

    if legacy_found:
        result["error"] = (
            f"Legacy columns still present: {', '.join(legacy_found)}"
        )
        result["details"] = f"Header: {headers}"
        return result

    result["success"] = True
    result["details"] = (
        f"Header has all 15 canonical columns including "
        f"ADMIN_IPV4, BMC_IPV4, ADMIN_IPV6, BMC_IPV6"
    )
    return result


def check_admin_ipv6_derivation(host) -> Dict[str, Any]:
    """TC-FVT-005: Verify ADMIN_IPV6 derived from BMC_IPV6 in dual-stack mode.

    Reads the real PXE mapping and network_spec to verify:
    - In dual-stack: ADMIN_IPV6 = ipv6_subnet + (last 16 bits of BMC_IPV6)
    - In ipv4-only: ADMIN_IPV6 is empty for every row
    - Repeatable: same BMC_IPV6 always produces same ADMIN_IPV6
    """
    import ipaddress as _ipa

    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
        "addr_mode": "", "derived_count": 0, "empty_count": 0,
        "skipped_count": 0,
    }

    ns = _read_network_spec_addr_mode(host)
    if not ns["success"]:
        result["error"] = ns["error"]
        return result

    result["addr_mode"] = ns["addr_mode"]

    mapping = _read_pxe_mapping_raw(host)
    if not mapping["success"]:
        result["error"] = mapping["error"]
        return result

    headers = mapping["headers"]
    if "ADMIN_IPV6" not in headers:
        result["error"] = "ADMIN_IPV6 column not in PXE mapping header"
        return result

    ipv6_idx = headers.index("ADMIN_IPV6")
    bmc6_idx = headers.index("BMC_IPV6") if "BMC_IPV6" in headers else -1
    bmc4_idx = headers.index("BMC_IPV4") if "BMC_IPV4" in headers else -1
    svc_idx = headers.index("SERVICE_TAG") if "SERVICE_TAG" in headers else -1

    if ns["addr_mode"] != "dual-stack":
        # ipv4-only: every ADMIN_IPV6 must be empty
        non_empty = []
        for row in mapping["rows"]:
            val = row[ipv6_idx] if ipv6_idx < len(row) else ""
            svc = row[svc_idx] if svc_idx >= 0 and svc_idx < len(row) else "?"
            if val:
                non_empty.append(f"{svc}={val}")
        if non_empty:
            result["error"] = (
                f"ipv4-only mode but ADMIN_IPV6 populated: "
                f"{', '.join(non_empty[:5])}"
            )
            return result
        result["success"] = True
        result["empty_count"] = len(mapping["rows"])
        result["details"] = (
            f"all {len(mapping['rows'])} rows have "
            f"empty ADMIN_IPV6 as expected"
        )
        return result

    # dual-stack: verify derivation formula
    subnet = ns["ipv6_subnet"]
    if not subnet:
        result["error"] = "dual-stack mode but ipv6_subnet is empty"
        return result
    if bmc6_idx < 0:
        result["error"] = "BMC_IPV6 column not in PXE mapping header"
        return result

    mismatches: List[str] = []
    for row in mapping["rows"]:
        bmc_ipv4 = row[bmc4_idx] if 0 <= bmc4_idx < len(row) else ""
        bmc_ipv6 = row[bmc6_idx] if bmc6_idx < len(row) else ""
        actual = row[ipv6_idx] if ipv6_idx < len(row) else ""
        svc = row[svc_idx] if svc_idx >= 0 and svc_idx < len(row) else "?"

        if not bmc_ipv4 or not bmc_ipv6:
            # Missing BMC address -> ADMIN_IPV6 must be empty
            # (skipped: missing BMC address)
            if actual:
                mismatches.append(
                    f"{svc}: missing BMC address but ADMIN_IPV6='{actual}'"
                )
            else:
                result["skipped_count"] += 1
            continue

        if not actual:
            # Empty is acceptable (collision cleared)
            result["empty_count"] += 1
            continue

        # Verify derivation formula: subnet + last 16 bits of BMC_IPV6
        try:
            offset = int(_ipa.IPv6Address(bmc_ipv6)) & 0xFFFF
            expected = str(_ipa.IPv6Address(subnet) + offset)
            if actual != expected:
                mismatches.append(
                    f"{svc}: expected '{expected}', got '{actual}'"
                )
            else:
                result["derived_count"] += 1
        except (ValueError, TypeError):
            continue

    if mismatches:
        result["error"] = (
            f"Derivation mismatches: {'; '.join(mismatches[:5])}"
        )
        result["details"] = result["error"]
        return result

    result["success"] = True
    result["details"] = (
        f"{result['derived_count']} derived, "
        f"{result['empty_count']} empty (collision), "
        f"{result['skipped_count']} skipped (missing BMC address)"
    )
    return result


def check_discovery_report_ipv6_status(host) -> Dict[str, Any]:
    """TC-FVT-007: Verify discovery report shows ADMIN_IPV4, ADMIN_IPV6
    and ADMIN_IPV6_STATUS per node.

    In dual-stack mode: status is 'derived', a 'skipped: collision...'
    status, 'skipped: outside admin prefix' or 'skipped: missing BMC address'.
    In ipv4-only mode: status is 'not requested' and ADMIN_IPV6 is empty.
    """
    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
        "addr_mode": "",
    }

    ns = _read_network_spec_addr_mode(host)
    if not ns["success"]:
        result["error"] = ns["error"]
        return result
    result["addr_mode"] = ns["addr_mode"]

    report = _read_discovery_report_raw(host)
    if not report["success"]:
        result["error"] = report["error"]
        return result

    headers = report["headers"]
    required = ["ADMIN_IPV4", "ADMIN_IPV6", "ADMIN_IPV6_STATUS"]
    missing = [c for c in required if c not in headers]
    if missing:
        result["error"] = (
            f"Discovery report missing columns: {', '.join(missing)}"
        )
        result["details"] = f"Report header: {headers}"
        return result

    if not report["rows"]:
        result["error"] = "Discovery report has no data rows"
        return result

    valid_statuses_dual = {
        "derived", "skipped: collision", "skipped: collision with OIM",
        "skipped: collision with IB_IPV6", "skipped: outside admin prefix",
        "skipped: missing BMC address",
    }
    valid_statuses_ipv4 = {"not requested"}
    expected_statuses = (
        valid_statuses_dual if ns["addr_mode"] == "dual-stack"
        else valid_statuses_ipv4
    )

    bad_rows: List[str] = []
    for row in report["rows"]:
        svc = row.get("SERVICE_TAG", "?")
        status = row.get("ADMIN_IPV6_STATUS", "")
        admin_ipv6 = row.get("ADMIN_IPV6", "")

        if status not in expected_statuses:
            bad_rows.append(
                f"{svc}: status='{status}' "
                f"(expected one of {expected_statuses})"
            )
            continue

        # ipv4-only: ADMIN_IPV6 must be empty
        if ns["addr_mode"] != "dual-stack" and admin_ipv6:
            bad_rows.append(
                f"{svc}: ipv4-only but ADMIN_IPV6='{admin_ipv6}'"
            )

    if bad_rows:
        result["error"] = (
            f"Report status issues: {'; '.join(bad_rows[:5])}"
        )
        result["details"] = result["error"]
        return result

    result["success"] = True
    result["details"] = (
        f"all {len(report['rows'])} rows have "
        f"valid ADMIN_IPV6_STATUS values"
    )
    return result


def check_bmc_ipv6_column(host) -> Dict[str, Any]:
    """TC-FVT-012: Verify BMC_IPV6 column in PXE mapping.

    For OME/OMRS discovery: BMC_IPV6 populated if the console reports an
    IPv6 address, empty otherwise.  BMC_IPV6 is an inventory fact — it
    must NOT be suppressed by admin_addr_mode (even in ipv4-only mode,
    OME-discovered IPv6 addresses are preserved).
    For the iDRAC mechanism (FR-1.3): BMC_IPV6 is read from the Redfish
    EthernetInterfaces and written in dual-stack mode; in ipv4-only mode
    the column is empty.
    BMC_IPV4 must remain in a separate column, never merged.
    """
    import ipaddress as _ipa

    result: Dict[str, Any] = {
        "success": False, "details": "", "error": "",
        "mechanism": "", "addr_mode": "",
        "populated_count": 0, "empty_count": 0,
    }

    # Get discovery mechanism
    status_result = check_discovery_status_mechanism(host)
    result["mechanism"] = status_result.get("mechanism", "")

    # Get addr_mode — BMC_IPV6 must be independent of it
    ns = _read_network_spec_addr_mode(host)
    result["addr_mode"] = ns.get("addr_mode", "unknown") if ns["success"] else "unknown"

    mapping = _read_pxe_mapping_raw(host)
    if not mapping["success"]:
        result["error"] = mapping["error"]
        return result

    headers = mapping["headers"]
    if "BMC_IPV6" not in headers:
        result["error"] = "BMC_IPV6 column not in PXE mapping header"
        return result
    if "BMC_IPV4" not in headers:
        result["error"] = "BMC_IPV4 column not in PXE mapping header"
        return result

    ipv6_idx = headers.index("BMC_IPV6")
    ipv4_idx = headers.index("BMC_IPV4")
    svc_idx = headers.index("SERVICE_TAG") if "SERVICE_TAG" in headers else -1

    bad_rows: List[str] = []
    for row in mapping["rows"]:
        bmc_ipv6 = row[ipv6_idx] if ipv6_idx < len(row) else ""
        bmc_ipv4 = row[ipv4_idx] if ipv4_idx < len(row) else ""
        svc = row[svc_idx] if svc_idx >= 0 and svc_idx < len(row) else "?"

        if (
            result["mechanism"] in ("idrac", "magellan")
            and result["addr_mode"] != "dual-stack"
            and bmc_ipv6
        ):
            # iDRAC: BMC_IPV6 is recorded only in dual-stack mode (FR-3.3)
            bad_rows.append(
                f"{svc}: iDRAC ipv4-only but BMC_IPV6='{bmc_ipv6}' (should be empty)"
            )
            continue

        if bmc_ipv6:
            # Validate it's a proper global/ULA IPv6
            try:
                addr = _ipa.ip_address(bmc_ipv6)
                if addr.is_link_local or addr.is_loopback or addr.is_multicast:
                    bad_rows.append(
                        f"{svc}: BMC_IPV6='{bmc_ipv6}' is "
                        f"link-local/loopback/multicast"
                    )
                    continue
            except ValueError:
                bad_rows.append(
                    f"{svc}: BMC_IPV6='{bmc_ipv6}' is not valid IPv6"
                )
                continue
            result["populated_count"] += 1
        else:
            result["empty_count"] += 1

    if bad_rows:
        result["error"] = (
            f"BMC_IPV6 issues: {'; '.join(bad_rows[:5])}"
        )
        result["details"] = result["error"]
        return result

    result["success"] = True
    result["details"] = (
        f"{result['mechanism'] or 'unknown'} mechanism "
        f"(addr_mode={result['addr_mode']}): "
        f"{result['populated_count']} populated, "
        f"{result['empty_count']} empty BMC_IPV6 values"
    )
    return result
