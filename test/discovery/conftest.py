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
Pytest configuration for discovery FVT.

Provides:
- host fixture (testinfra connection to OIM target)
- Custom markers: sanity, functional, regression, deploy
- Marker expression: '+' for AND, ',' for OR
- Test ordering via @pytest.mark.order(n)
- Credential auto-encryption
- Remote clone and dataset sync on session startup
"""

import sys
import os
import re
from datetime import datetime

import pytest

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if _TEST_DIR not in sys.path:
    sys.path.insert(0, _TEST_DIR)

# --- Initialize omnia_auto BEFORE any imports that use it ---
import omnia_auto  # noqa: E402
omnia_auto.configure(
    module_root=_TEST_DIR,
    config_file="test_config.yml",
    credentials_file="test_creds.yml",
    credentials_key=".test_creds.key",
)

# --- Common functions from omnia_auto ---
from omnia_auto import (  # noqa: E402
    get_testinfra_host,
    is_local_execution,
    load_test_config,
    TestReport,
    set_current_report,
    get_current_report,
    get_test_output,
    get_last_tc_id,
    encrypt_test_credentials,
    build_report_name,
    report_module_name,
    log,
    set_verbose_mode,
    add_session_result,
    print_summary_table,
)

# --- Module-specific functions ---
from library.functions.host_func import (  # noqa: E402
    sync_project_to_remote,
    sync_discovery_input,
)
from library.functions.validation_func import (  # noqa: E402
    validate_all,
    ConfigValidationError,
)
from library.vars import UT_TEST_CASE_IDS  # noqa: E402


# =============================================================================
# CUSTOM CLI OPTIONS
# =============================================================================

TC_ID_PATTERN = re.compile(r"DISCOVERY_(?:FVT_[A-Z_]+_[EV]\d{3}|NFT_\d{3})\b")


def pytest_addoption(parser):
    """Add --marker option for custom marker expression filtering."""
    parser.addoption(
        "--marker",
        action="store",
        default="",
        help=(
            "Marker filter expression. "
            "Use '+' for AND (both required): sanity+functional. "
            "Use ',' for OR (either matches): sanity,functional."
        ),
    )


# =============================================================================
# MARKER REGISTRATION
# =============================================================================

def pytest_configure(config):
    """Register custom markers and set verbose mode."""
    # Enable verbose logging when pytest -v is used or OMNIA_VERBOSE is set
    if config.option.verbose > 0 or os.environ.get("OMNIA_VERBOSE"):
        set_verbose_mode(True)
    config.addinivalue_line(
        "filterwarnings", "ignore::pytest.PytestCollectionWarning"
    )
    markers = {
        "order(n)": "Specify test execution order (lower first)",
        "fvt": "Functional verification tests",
        "sanity": "Baseline verification (must-pass)",
        "functional": "Functional verification",
        "regression": "Regression tests",
        "deploy": "Playbook deployment tests",
        "nft": "Non-functional quality-contract checks",
        "performance": "Lifecycle duration checks",
        "idempotency": "Repeated lifecycle execution checks",
        "resilience": "Fault-injection checks of failure handling and link integrity",
        "security": "Credential protection checks",
        "supportability": "Console naming checks in tasks, failures, logs and status",
        "compatibility": "Previous-release surface checks",
        "contract": "Contract tests (verify interface compatibility)",
        "ome": "OME/OMRS console tests (require console connectivity)",
        "omrs": "OME/OMRS console tests (require console connectivity)",
        "magellan": "Magellan-only tests (require magellan discovery_mechanism)",
        "fg_handoff": (
            "Flexible-group Discovery-to-Orchestrator mapping handoff: "
            "fg_ identity preserved across domain boundary (BR-21709)"
        ),
    }
    for name, desc in markers.items():
        config.addinivalue_line("markers", f"{name}: {desc}")


# =============================================================================
# MARKER EXPRESSION FILTERING
# =============================================================================

def _parse_marker_expression(expr):
    """Parse marker expression into (mode, marker_list)."""
    expr = expr.strip()
    if not expr:
        return ("none", [])
    if "+" in expr:
        return ("and", [m.strip() for m in expr.split("+")])
    if "," in expr:
        return ("or", [m.strip() for m in expr.split(",")])
    return ("single", [expr])


def _item_has_marker(item, marker_name):
    """Check if a test item has a specific marker."""
    return item.get_closest_marker(marker_name) is not None


def pytest_collection_modifyitems(session, config, items):
    """Filter by --marker expression and sort by order marker."""
    marker_expr = config.getoption("--marker", default="")
    mode, markers = _parse_marker_expression(marker_expr)

    if mode != "none" and markers:
        filtered = []
        for item in items:
            if mode == "and":
                match = all(_item_has_marker(item, m) for m in markers)
            elif mode == "or":
                match = any(_item_has_marker(item, m) for m in markers)
            else:
                match = _item_has_marker(item, markers[0])

            if not match:
                reason = (
                    f"Marker filter: "
                    f"{'+'.join(markers) if mode == 'and' else ','.join(markers)}"
                )
                item.add_marker(pytest.mark.skip(reason=reason))
            filtered.append(item)
        items[:] = filtered

    def _get_order(item):
        marker = item.get_closest_marker("order")
        if marker and marker.args:
            return marker.args[0]
        return 999

    items.sort(key=_get_order)


# =============================================================================
# SESSION STARTUP
# =============================================================================

def _apply_dataset_overrides(config):
    """Apply dataset/sync overrides from environment variables."""
    ds_override = os.environ.get("OMNIA_DATASET_OVERRIDE", "")
    if ds_override:
        log(f"Dataset override: {config.get('dataset')} -> {ds_override}", "INFO")
        config["dataset"] = ds_override

    si_override = os.environ.get("OMNIA_SYNC_INPUT_OVERRIDE", "")
    if si_override:
        config["sync_discovery_input"] = si_override.lower() == "true"

    return config


def pytest_sessionstart(session):
    """Session startup: validate, encrypt, clone, sync, init report."""
    # Validate config first
    try:
        result = validate_all()
        for warn in result.get("warnings", []):
            log(f"Config warning: {warn}", "WARN")
    except ConfigValidationError as exc:
        log(str(exc), "FAIL")
        pytest.exit(str(exc), returncode=1)

    try:
        encrypt_test_credentials()
    except (ValueError, OSError):
        pass

    config = load_test_config()
    config = _apply_dataset_overrides(config)

    host = get_testinfra_host()

    if not is_local_execution():
        sync_result = sync_project_to_remote(host)
        if sync_result["success"]:
            log(sync_result["details"], "OK")
        else:
            log(f"Project sync failed: {sync_result['error']}", "WARN")

    if config.get("sync_discovery_input", False):
        sync_result = sync_discovery_input(host)
        if sync_result["success"]:
            log(sync_result["details"], "OK")
        else:
            log(f"Input sync failed: {sync_result['error']}", "ERROR")

    # Initialize test report
    valid_scenarios = {"discovery", "validate"}
    module_name = "discovery"
    test_paths = session.config.args if hasattr(session.config, 'args') else []
    for path in test_paths:
        for part in path.replace("\\", "/").split("/"):
            if part in valid_scenarios:
                module_name = part
                break

    module_name = report_module_name("discovery", module_name)
    configured_id = str(config.get("run_id") or "").strip()
    run_id = configured_id or datetime.now().strftime("%Y%m%d_%H%M%S")
    os.environ["RUN_ID"] = run_id
    base_name = str(config.get("report_name", "discovery_test_report"))
    report_name = build_report_name(
        base_name=base_name,
    )
    report = TestReport(
        module_name=module_name,
        report_path=str(
            config.get(
                "report_path",
                os.environ.get("OMNIA_DATA_PATH", "/opt/omnia") + "/reports",
            )
        ),
        report_name=report_name,
        server_ip=str(config.get("oim_server_ip", "localhost")),
        run_id=run_id,
    )
    set_current_report(report)


@pytest.hookimpl(trylast=True)
def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """Print report saved box and summary table AFTER pytest failure output."""
    report = get_current_report()
    if report and report.results:
        try:
            report.save()
        except (OSError, IOError) as exc:
            log(f"Report save failed: {exc}", "WARN")

    print_summary_table()


def _ut_test_node_key(item):
    """Return the stable registry key (file::class::method) of a unit test item."""
    node_id = item.nodeid.replace("\\", "/")
    if "/ut/" not in f"/{node_id}":
        return ""
    return f"/{node_id}".split("/ut/", 1)[1].split("[", 1)[0]


@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Capture test results and output for the HTML report + summary."""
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

    tc_id = UT_TEST_CASE_IDS.get(_ut_test_node_key(item), "") or get_last_tc_id()
    if not tc_id:
        # run_playbook starts its own logger and clears the ID, so deploy tests
        # carry their ID at the start of the docstring.
        doc_id = TC_ID_PATTERN.match((getattr(item.obj, "__doc__", "") or "").strip())
        tc_id = doc_id.group(0) if doc_id else ""

    add_session_result(
        test_name=item.name,
        status=status,
        duration=getattr(result, "duration", 0),
        tc_id=tc_id,
    )

    report = get_current_report()
    if report:
        report.add_result({
            "test_name": item.name,
            "node_id": item.nodeid,
            "status": status,
            "duration": getattr(result, "duration", 0),
            "details": details,
            "error": str(result.longrepr) if result.failed else "",
        })


# =============================================================================
# SUPPRESS PYTEST DOT OUTPUT (TestLogger already provides detail)
# =============================================================================

def pytest_report_teststatus(report, config):
    """Replace pytest's default . s F characters with empty strings."""
    if report.when == "call":
        if report.passed:
            return "passed", "", ""
        if report.failed:
            return "failed", "", ""
    if report.skipped:
        return "skipped", "", ""


# =============================================================================
# SESSION CLEANUP
# =============================================================================

def pytest_sessionfinish(session, exitstatus):
    """Clean up resources at end of test session."""
    # Close OME session if one was opened (follows src pattern)
    try:
        from library.functions import close_ome_session
        host = get_testinfra_host()
        close_ome_session(host)
    except Exception:
        # Best-effort cleanup - don't fail tests due to cleanup issues
        pass


# =============================================================================
# HOST FIXTURE
# =============================================================================

@pytest.fixture(scope="session")
def host():
    """Testinfra host connected to the OIM target server."""
    return get_testinfra_host()
