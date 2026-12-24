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
Pytest configuration for Repo Manager FVT and deterministic unit tests.

Provides:
- host fixture (testinfra connection to target)
- Custom markers: sanity, functional, deploy, positive, destructive
- Marker expression: '+' for AND, ',' for OR
- Test ordering via @pytest.mark.order(n)
- Credential auto-encryption
"""

import sys
import os
import re
from datetime import datetime

import pytest

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if _TEST_DIR not in sys.path:
    sys.path.insert(0, _TEST_DIR)

# The UT suites share source_loader.py from their own directory. Pytest invoked
# through ValidationRunner receives an absolute test path, so it does not add
# that directory to sys.path automatically as unittest discovery does.
_UT_DIR = os.path.join(_TEST_DIR, "ut")
if _UT_DIR not in sys.path:
    sys.path.insert(0, _UT_DIR)

# Add plugins directory to path for omnia_auto
_PLUGINS_DIR = os.path.join(os.path.dirname(_TEST_DIR), "plugins")
if _PLUGINS_DIR not in sys.path:
    sys.path.insert(0, _PLUGINS_DIR)

# --- Load Omnia environment variables into the current Python process ---
# Ansible playbooks run by tests inherit this environment.
_OMNIA_ENV_FILE = "/etc/omnia/omnia.env"
if os.path.exists(_OMNIA_ENV_FILE):
    try:
        with open(_OMNIA_ENV_FILE, "r", encoding="utf-8") as _f:
            for _line in _f:
                _line = _line.strip()
                # Skip comments and empty lines
                if not _line or _line.startswith("#"):
                    continue
                # Parse KEY=VALUE pairs
                if "=" in _line and not _line.startswith("_"):
                    _key, _val = _line.split("=", 1)
                    _key = _key.strip()
                    _val = _val.strip()
                    # Remove quotes if present
                    if _val.startswith('"') and _val.endswith('"'):
                        _val = _val[1:-1]
                    elif _val.startswith("'") and _val.endswith("'"):
                        _val = _val[1:-1]
                    # Expand environment variables in the value (e.g., ${OMNIA_DATA_PATH})
                    # This handles simple ${VAR} and $VAR expansions
                    def _expand_vars(match):
                        var_name = match.group(1) or match.group(2)
                        return os.environ.get(var_name, match.group(0))
                    _val = re.sub(r'\$\{([^}]+)\}|\$([a-zA-Z_][a-zA-Z0-9_]*)', _expand_vars, _val)
                    # Only set if not already in environment
                    if _key and _key not in os.environ:
                        os.environ[_key] = _val
    except (IOError, OSError):
        # If file cannot be read, skip silently
        pass

# --- Initialize omnia_auto BEFORE any imports that use it ---
import omnia_auto  # pylint: disable=wrong-import-position
omnia_auto.configure(
    module_root=_TEST_DIR,
    config_file="test_config.yml",
    credentials_file="test_creds.yml",
    credentials_key=".test_creds.key",
)

# --- Common functions from omnia_auto ---
from omnia_auto import (  # pylint: disable=wrong-import-position
    get_testinfra_host,
    is_local_execution,
    load_test_config,
    TestReport,
    set_current_report,
    get_current_report,
    get_test_output,
    get_last_tc_id,
    build_report_name,
    report_module_name,
    log,
    add_session_result,
    print_summary_table,
    get_last_detail_fields,
)

# --- Module-specific functions ---
from library.functions import host_func  # pylint: disable=wrong-import-position
from library.functions.validation_func import (  # pylint: disable=wrong-import-position
    ConfigValidationError,
    validate_all,
)
from library.vars import TEST_CASES, UT_TEST_CASE_IDS  # pylint: disable=wrong-import-position


# =============================================================================
# DATASET OVERRIDES
# =============================================================================

def _apply_dataset_overrides(config):
    """Apply dataset/sync overrides from environment variables.

    Environment variables (set by run_validation.sh --config mode):
      OMNIA_DATASET_OVERRIDE      — override config["dataset"]
      OMNIA_SYNC_INPUT_OVERRIDE   — override config["sync_repo_manager_input"]

    Args:
        config: Test configuration dict from load_test_config().

    Returns:
        dict: Updated config dict (mutated in place).
    """
    ds_override = os.environ.get("OMNIA_DATASET_OVERRIDE", "")
    if ds_override:
        log(f"Dataset override: {config.get('dataset')} -> {ds_override}", "INFO")
        config["dataset"] = ds_override

    si_override = os.environ.get("OMNIA_SYNC_INPUT_OVERRIDE", "")
    if si_override:
        log(
            "Sync input override: "
            f"{config.get('sync_repo_manager_input')} -> {si_override}",
            "INFO",
        )
        config["sync_repo_manager_input"] = si_override.lower() == "true"

    return config


# =============================================================================
# SESSION STARTUP — ENCRYPT, CLONE, SYNC
# =============================================================================

def pytest_sessionstart(session):
    """Session startup: validate config, encrypt creds, sync files, init report."""
    _ = session
    if os.environ.get("OMNIA_COMMAND_TYPE") == "ut":
        return
    config = load_test_config()

    try:
        validation_result = validate_all(config)
        for warning in validation_result.get("warnings", []):
            log(f"Config warning: {warning}", "WARN")
    except ConfigValidationError as exc:
        log(str(exc), "FAIL")
        pytest.exit(str(exc), returncode=1)

    # Apply dataset/sync overrides from env vars (set by --config mode)
    config = _apply_dataset_overrides(config)

    target_host = get_testinfra_host()

    if not is_local_execution():
        sync_result = host_func.sync_project_to_remote()
        if sync_result["success"]:
            log(sync_result["details"], "OK")
        else:
            log(f"Project sync failed: {sync_result['error']}", "WARN")

    if config.get("sync_repo_manager_input", False):
        sync_result = host_func.sync_repo_manager_input(target_host, config)
        if sync_result["success"]:
            log(sync_result["details"], "OK")
        else:
            message = f"Input sync failed: {sync_result['error']}"
            log(message, "FAIL")
            pytest.exit(message, returncode=1)


# --- Session-scoped test report ---
@pytest.fixture(scope="session", autouse=True)
def test_report():
    """Create a session-wide test report."""
    config = load_test_config()
    report_path = config.get("report_path", "/automation")
    oim_ip = config.get("oim_server_ip", "")
    if not oim_ip:
        oim_ip = "localhost"
    configured_id = str(config.get("run_id") or "").strip()
    run_id = configured_id or datetime.now().strftime("%Y%m%d_%H%M%S")
    os.environ["RUN_ID"] = run_id
    base_name = str(config.get("report_name", "repo_manager_test_report"))
    report_name = build_report_name(
        base_name=base_name,
    )
    report = TestReport(
        module_name=report_module_name("repo_manager"),
        report_path=report_path,
        report_name=report_name,
        server_ip=oim_ip,
        run_id=run_id,
    )
    set_current_report(report)
    yield report


# =============================================================================
def pytest_addoption(parser):
    """Add --marker option for custom marker expression filtering."""
    parser.addoption(
        "--marker",
        action="store",
        default="",
        help=(
            "Marker filter expression. "
            "Use '+' for AND (all required): sanity+positive. "
            "Use ',' for OR (any match): sanity,positive. "
            "Example: sanity+positive or sanity,functional"
        ),
    )


# =============================================================================
def pytest_configure(config):
    """Register custom markers."""
    config.addinivalue_line(
        "filterwarnings", "ignore::pytest.PytestCollectionWarning"
    )
    markers = {
        "order(n)": "Specify test execution order (lower first)",
        "nft": "Non-functional verification",
        "performance": "Performance and response-time verification",
        "idempotency": "Repeated execution stability verification",
        "security": "Security and permission verification",
        "sanity": "Baseline verification (must-pass)",
        "functional": "Functional verification",
        "positive": "Positive test cases",
        "destructive": "Explicit opt-in cleanup tests",
        "deploy": "Playbook deployment tests",
        "x86_64": "x86_64 architecture tests",
        "aarch64": "aarch64 architecture tests",
        "repo_resync": "Catalog-scoped RPM exact-mirror reconciliation",
    }
    for name, desc in markers.items():
        config.addinivalue_line("markers", f"{name}: {desc}")


# =============================================================================
def pytest_collection_modifyitems(config, items):
    """Apply custom marker expression filtering."""
    marker_expr = config.getoption("--marker")
    if not marker_expr:
        return

    # Translate expression into a nodeid-style deselect set:
    #   'sanity+positive' => keep items marked with BOTH sanity AND positive
    #   'sanity,positive' => keep items marked with sanity OR positive
    selected = []
    deselected = []

    for item in items:
        item_markers = {m.name for m in item.iter_markers()}
        or_groups = marker_expr.split(",")
        matched = False
        for group in or_groups:
            required = {m.strip() for m in group.split("+") if m.strip()}
            if required and required.issubset(item_markers):
                matched = True
                break
        if matched:
            selected.append(item)
        else:
            deselected.append(item)

    config.hook.pytest_deselected(items=deselected)
    items[:] = selected


# =============================================================================
def pytest_sessionfinish(session, exitstatus):
    """Save report and print summary table after all tests complete."""
    _ = session, exitstatus
    report = get_current_report()
    if report and report.results:
        # Ensure report directory exists (may have been removed by cleanup)
        os.makedirs(report.report_path, exist_ok=True)
        report.save()

    print_summary_table()


_DEPLOY_TC_IDS = {f"test_{key}": tc["id"] for key, tc in TEST_CASES.items()
                  if key.startswith("deploy_")}


def _ut_test_node_key(item):
    """Return the stable registry key for a Repo Manager UT item."""
    normalized_node_id = item.nodeid.replace("\\", "/")
    if "ut/" not in normalized_node_id:
        return ""
    return normalized_node_id.split("ut/", 1)[1].split("[", 1)[0]


def _registered_test_case_id(item):
    """Resolve a stable UT, NFT, or FVT ID without global logger state."""
    ut_tc_id = UT_TEST_CASE_IDS.get(_ut_test_node_key(item), "")
    if ut_tc_id:
        return ut_tc_id

    doc = getattr(item.obj, "__doc__", "") or ""
    match = re.match(r"^\s*(RM_(?:UT|FVT|NFT)_[A-Z0-9_]+):", doc)
    if match:
        return match.group(1)
    return _DEPLOY_TC_IDS.get(item.name, "") or get_last_tc_id()


@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Capture test results and output for the HTML report + summary."""
    _ = call
    outcome = yield
    result = outcome.get_result()

    if result.when == "teardown":
        # A fixture teardown error arrives after the test body already passed.
        if result.failed:
            teardown_report = get_current_report()
            if teardown_report:
                teardown_report.record_teardown_failure(
                    item.name, str(result.longrepr), node_id=item.nodeid
                )
        return

    if result.when not in {"call", "setup"}:
        return

    if result.when == "setup" and result.passed:
        return

    status = "PASSED" if result.passed else (
        "SKIPPED" if result.skipped else "FAILED"
    )

    output = get_test_output(item.name)
    details = output if output else ""
    detail_fields = get_last_detail_fields()
    skip_reason = ""

    if result.skipped:
        if hasattr(result, "wasxfail"):
            status = "SKIPPED"
        rep_text = str(result.longrepr) if result.longrepr else ""
        if "Skipped:" in rep_text:
            skip_reason = rep_text.split("Skipped:", 1)[-1].strip()
        elif "SKIP" in rep_text:
            skip_reason = rep_text.split("SKIP", 1)[-1].strip()

    if result.skipped and hasattr(result, "wasxfail"):
        xfail_reason = str(result.wasxfail or skip_reason).strip()
        skip_reason = "expected failure (xfail)" + (f": {xfail_reason}" if xfail_reason else "")

    if status == "SKIPPED" and skip_reason:
        details = (
            (details + "\n" if details else "")
            + f"SKIPPED: {skip_reason}"
        )

    tc_id = _registered_test_case_id(item)
    if tc_id.startswith("RM_UT_") and not details:
        description = " ".join(
            (getattr(item.obj, "__doc__", "") or item.name).split()
        )
        details = (
            f"Test case: {tc_id}\n"
            f"Node: {item.nodeid}\n"
            f"Description: {description}"
        )

    add_session_result(
        test_name=item.name,
        status=status,
        duration=getattr(result, "duration", 0),
        tc_id=tc_id,
    )

    report = get_current_report()
    if report:
        report_payload = {
            "tc_id": tc_id,
            "test_name": item.name,
            "node_id": item.nodeid,
            "status": status,
            "duration": getattr(result, "duration", 0),
            "details": details,
            "error": (
                str(result.longrepr) if result.failed else ""
            ),
        }
        if detail_fields:
            report_payload["detail_fields"] = detail_fields
        report.add_result(report_payload)


# =============================================================================
# SUPPRESS PYTEST DOT OUTPUT (TestLogger already provides detail)
# =============================================================================
def pytest_report_teststatus(report, config):
    """Replace pytest's default . s F characters with empty strings."""
    if report.when == "call":
        if report.passed:
            return "passed", "", ""
        elif report.failed:
            return "failed", "", ""
    if report.skipped:
        return "skipped", "", ""


@pytest.fixture(scope="session")
def host():
    """Return a testinfra host connection to the target."""
    return get_testinfra_host()
