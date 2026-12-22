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
Pytest configuration for image_build_manager FVT.

Provides:
- host fixture (testinfra connection to target)
- Custom markers: x86_64, aarch64, sanity, functional, deploy
- Marker expression: '+' for AND, ',' for OR
- Test ordering via @pytest.mark.order(n)
- Credential auto-encryption
- Remote clone and dataset sync on session startup
"""

import sys
import os
import inspect
from datetime import datetime

import pytest

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))
if _TEST_DIR not in sys.path:
    sys.path.insert(0, _TEST_DIR)

# --- Initialize omnia_auto BEFORE any imports that use it ---
import omnia_auto  # noqa: E402 - configure after adding the module root

omnia_auto.configure(
    module_root=_TEST_DIR,
    config_file="test_config.yml",
    credentials_file="test_creds.yml",
    credentials_key=".test_creds.key",
)

# --- Common functions from omnia_auto ---
from omnia_auto import (  # noqa: E402 - configure omnia_auto before consumers
    get_testinfra_host,
    is_local_execution,
    load_test_config,
    TestReport,
    set_current_report,
    get_current_report,
    get_test_output,
    get_last_tc_id,
    get_last_detail_fields,
    encrypt_test_credentials,
    build_report_name,
    report_module_name,
    log,
    add_session_result,
    print_summary_table,
)

# --- Module-specific functions ---
from library.functions.host_func import (  # noqa: E402 - depends on configuration
    sync_project_to_remote,
    sync_image_build_input,
    sync_repo_manager_output,
)
from library.functions.build_image_func import (  # noqa: E402 - configured import
    check_target_connectivity,
)
from library.functions.validation_func import (  # noqa: E402 - configured import
    validate_all,
    ConfigValidationError,
)
from library.vars import (  # noqa: E402 - configured module import
    TEST_CASES,
    UT_TEST_CASE_IDS,
)

# FVT phases and suites have independent local ``@pytest.mark.order(n)``
# sequences. Apply lifecycle and suite ranks first so equal local order values
# do not interleave during an untagged verification run.
_FVT_SCENARIO_ORDER = {
    "precheck": 0,
    "validate": 1,
    "prepare": 2,
    "build": 3,
    "cleanup_images": 4,
    "cleanup": 5,
}

_FVT_SUITE_ORDER = {
    "precheck": {"": 0, "connectivity": 1},
    "validate": {"": 0, "status": 1, "contract": 2, "contract_cleanup": 3,
                 "contract_orchestrator": 4},
    "prepare": {"": 0, "container": 1, "s3": 2},
    "build": {
        "": 0,
        "aarch64": 1,
        "s3": 2,
        "registry": 3,
        "naming": 4,
        "image_verification": 5,
        "catalog_reuse": 6,
    },
    "cleanup_images": {"": 0, "cleanup_images": 1},
    "cleanup": {"": 0, "cleanup": 1},
}

# Build test-function-name → TC ID map for summary table fallback.
# Auto-generates from TEST_CASES keys (e.g. "deploy_build" → "test_deploy_build")
# plus explicit overrides where function name differs from key.
_TC_ID_MAP = {f"test_{key}": tc["id"] for key, tc in TEST_CASES.items()}
_TC_ID_MAP.update(
    {
        "test_credentials_present": TEST_CASES["credentials_present_vl"]["id"],
        "test_storage_backend_after_prepare": TEST_CASES["storage_backend"]["id"],
        "test_registry_after_prepare": TEST_CASES["registry_container_running"]["id"],
        "test_s3_buckets_after_prepare": TEST_CASES["s3_buckets_created"]["id"],
        "test_build_status": TEST_CASES["build_status_file"]["id"],
        "test_image_packages_x86_64": TEST_CASES["packages_x86_64"]["id"],
        "test_image_packages_aarch64": TEST_CASES["packages_aarch64"]["id"],
        "test_registry_naming_image_thrillhouse_x86_64": TEST_CASES[
            "registry_naming_th_x86_64"
        ]["id"],
        "test_s3_naming_image_thrillhouse_x86_64": TEST_CASES[
            "s3_naming_th_x86_64"
        ]["id"],
        "test_target_config_validates_on_oim": TEST_CASES["oci_target_config"]["id"],
        "test_external_registry_variant": TEST_CASES["oci_registry_variants"]["id"],
    }
)


def _ut_test_node_key(item):
    """Return the stable registry key for an Image Build Manager UT item."""
    normalized_node_id = item.nodeid.replace("\\", "/")
    if "ut/" not in normalized_node_id:
        return ""
    return normalized_node_id.split("ut/", 1)[1].split("[", 1)[0]


def _registered_test_case_id(item):
    """Resolve a stable UT, NFT, or FVT ID without process-global state."""
    ut_tc_id = UT_TEST_CASE_IDS.get(_ut_test_node_key(item), "")
    if ut_tc_id:
        return ut_tc_id

    if item.name == "test_deploy_image_build_manager":
        deploy_tag = os.environ.get("OMNIA_DEPLOY_TAG", "")
        deploy_key = f"deploy_{deploy_tag}" if deploy_tag else "deploy_full"
        return TEST_CASES.get(deploy_key, {}).get("id", "")

    return _TC_ID_MAP.get(item.name) or _TC_ID_MAP.get(getattr(item, "originalname", ""), "")


# =============================================================================
# CUSTOM CLI OPTIONS
# =============================================================================
def pytest_addoption(parser):
    """Add --marker option for custom marker expression filtering."""
    parser.addoption(
        "--marker",
        action="store",
        default="",
        help=(
            "Marker filter expression. "
            "Use '+' for AND (both required): x86_64+sanity. "
            "Use ',' for OR (either matches): x86_64,aarch64."
        ),
    )


# =============================================================================
# MARKER REGISTRATION
# =============================================================================


def pytest_configure(config):
    """Register custom markers."""
    config.addinivalue_line("filterwarnings", "ignore::pytest.PytestCollectionWarning")
    markers = {
        "order(n)": "Specify test execution order (lower first)",
        "x86_64": "Test applies to x86_64 architecture",
        "aarch64": "Test applies to aarch64 architecture",
        "sanity": "Baseline verification (must-pass)",
        "functional": "Functional verification",
        "regression": "Regression tests",
        "deploy": "Playbook deployment tests",
        "nft": "Non-functional tests (performance, idempotency)",
        "destructive": "Opt-in tests that remove deployed state",
        "security": "Security verification (permissions, credentials)",
        "live_file": ("Needs the real repo_status.yml of a repo_manager run; skipped when "
                      "absent unless REQUIRE_LIVE_REPO_STATUS=1"),
        "phase1": ("External contract: run repo_manager on an external OIM, fetch its "
                   "contract, build images on this OIM"),
        "phase2": ("Phase 2 cleanup: clean external OIM and local staging"),
        "phase3": ("Phase 3: run repo_manager + image_build_manager on external OIM, "
                   "fetch both contracts for orchestrator"),
    }
        
    for name, desc in markers.items():
        config.addinivalue_line("markers", f"{name}: {desc}")


# =============================================================================
# MARKER EXPRESSION FILTERING
# =============================================================================


def _parse_marker_expression(expr):
    """Parse marker expression into (mode, marker_list).

    '+' => AND (all markers must be present)
    ',' => OR  (any marker must be present)
    Single marker => exact match

    Returns:
        Tuple of ('and'|'or'|'single', list_of_markers)
    """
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


_CATALOG_REUSE_DIR = os.path.realpath(
    os.path.join(_TEST_DIR, "fvt", "build", "catalog_reuse")
)

# Contract suites (validate/contract*) own their lifecycle and must be selected
# explicitly with ``--suite contract`` (or contract_cleanup, contract_orchestrator).
# A bare ``validate exec`` must not collect them: on a local OIM the contract tests
# find the local repo_status.yml and fail _assert_external because the repos do not
# point to an external host.
_CONTRACT_SUITE_DIRS = tuple(
    os.path.realpath(os.path.join(_TEST_DIR, "fvt", "validate", name))
    for name in ("contract", "contract_cleanup", "contract_orchestrator")
)


def _is_within(path, root):
    """Return whether *path* equals or is below *root*."""
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        return False


def _suite_explicitly_selected(config, suite_dirs):
    """Return whether pytest was pointed at any of *suite_dirs*.

    The runner passes e.g. fvt/validate/contract only for
    ``validate <command> --suite contract``. The default lifecycle passes
    fvt/validate, which must not pull in the self-owned suites.
    """
    invocation_params = getattr(config, "invocation_params", None)
    invocation_dir = str(getattr(invocation_params, "dir", "") or os.getcwd())
    for arg in getattr(config, "args", None) or []:
        target = os.path.realpath(
            os.path.join(invocation_dir, str(arg).split("::", 1)[0])
        )
        for suite_dir in suite_dirs:
            if _is_within(target, suite_dir):
                return True
    return False


def _catalog_reuse_explicitly_selected(config):
    """Return whether pytest was pointed at the catalog_reuse suite itself.

    The runner passes fvt/build/catalog_reuse only for
    ``build <command> --suite catalog_reuse``. The default lifecycle passes
    fvt/build, which must not pull in the self-owned E2E suite.
    """
    return _suite_explicitly_selected(config, (_CATALOG_REUSE_DIR,))


def _contract_explicitly_selected(config):
    """Return whether pytest was pointed at a contract suite (contract, contract_cleanup, ...)."""
    return _suite_explicitly_selected(config, _CONTRACT_SUITE_DIRS)


def _in_catalog_reuse_suite(item):
    """Return whether a collected item belongs to the catalog_reuse suite."""
    item_path = getattr(item, "path", None)
    if item_path is None:
        item_path = os.path.join(_TEST_DIR, item.nodeid.split("::", 1)[0])
    return _is_within(os.path.realpath(str(item_path)), _CATALOG_REUSE_DIR)


def _in_contract_suite(item):
    """Return whether a collected item belongs to a contract suite."""
    item_path = getattr(item, "path", None)
    if item_path is None:
        item_path = os.path.join(_TEST_DIR, item.nodeid.split("::", 1)[0])
    real = os.path.realpath(str(item_path))
    return any(_is_within(real, d) for d in _CONTRACT_SUITE_DIRS)


def pytest_collection_modifyitems(session, config, items):
    """Filter markers and sort by FVT phase plus local order marker."""
    marker_expr = config.getoption("--marker", default="")
    mode, markers = _parse_marker_expression(marker_expr)

    if mode != "none" and markers:
        filtered = []
        for item in items:
            if mode == "and":
                if all(_item_has_marker(item, m) for m in markers):
                    filtered.append(item)
                else:
                    item.add_marker(
                        pytest.mark.skip(
                            reason=(
                                f"Missing marker(s) for AND expression: "
                                f"{'+'.join(markers)}"
                            )
                        )
                    )
                    filtered.append(item)
            elif mode == "or":
                if any(_item_has_marker(item, m) for m in markers):
                    filtered.append(item)
                else:
                    item.add_marker(
                        pytest.mark.skip(
                            reason=(
                                f"No matching marker for OR expression: "
                                f"{','.join(markers)}"
                            )
                        )
                    )
                    filtered.append(item)
            elif mode == "single":
                if _item_has_marker(item, markers[0]):
                    filtered.append(item)
                else:
                    item.add_marker(
                        pytest.mark.skip(reason=f"Missing marker: {markers[0]}")
                    )
                    filtered.append(item)
        items[:] = filtered

    # Destructive NFT cases are retained for explicit performance testing but
    # must never run as part of the default NFT suite.
    destructive_opt_in = "destructive" in markers
    # The catalog_reuse E2E suite owns its own build lifecycle and runs only
    # when selected explicitly with --suite catalog_reuse.
    catalog_reuse_opt_in = _catalog_reuse_explicitly_selected(config)
    # Contract suites own their lifecycle (suite_exec_owners) and need an
    # external OIM; a bare ``validate exec`` must not collect them.
    contract_opt_in = _contract_explicitly_selected(config)
    for item in items:
        node_parts = item.nodeid.replace("\\", "/").split("/")
        if (
            "nft" in node_parts
            and _item_has_marker(item, "destructive")
            and not destructive_opt_in
        ):
            item.add_marker(
                pytest.mark.skip(
                    reason=(
                        "Destructive NFT cleanup is opt-in; rerun with "
                        "--marker destructive"
                    )
                )
            )
        if not catalog_reuse_opt_in and _in_catalog_reuse_suite(item):
            item.add_marker(
                pytest.mark.skip(
                    reason=(
                        "catalog_reuse E2E suite is opt-in; run "
                        "'fvt_image_build_manager build test "
                        "--suite catalog_reuse'"
                    )
                )
            )
        if not contract_opt_in and _in_contract_suite(item):
            item.add_marker(
                pytest.mark.skip(
                    reason=(
                        "Contract suite is opt-in; run "
                        "'fvt_image_build_manager validate exec "
                        "--suite contract'"
                    )
                )
            )

    def _get_order(item):
        marker = item.get_closest_marker("order")
        local_order = marker.args[0] if marker and marker.args else 999

        node_parts = item.nodeid.replace("\\", "/").split("/")
        scenario = ""
        suite = ""
        if "fvt" in node_parts:
            fvt_index = node_parts.index("fvt")
            if len(node_parts) > fvt_index + 1:
                scenario = node_parts[fvt_index + 1]
            if len(node_parts) > fvt_index + 2:
                candidate = node_parts[fvt_index + 2]
                if not candidate.startswith("test_"):
                    suite = candidate

        suite_order = _FVT_SUITE_ORDER.get(scenario, {}).get(suite, 999)
        return (
            _FVT_SCENARIO_ORDER.get(scenario, 999),
            suite_order,
            local_order,
        )

    items.sort(key=_get_order)


# =============================================================================
# SESSION STARTUP — ENCRYPT, CLONE, SYNC
# =============================================================================


def _apply_dataset_overrides(config):
    """Apply dataset/sync overrides from environment variables.

    Environment variables (set by run_validation.sh --config mode):
      OMNIA_DATASET_OVERRIDE      — override config["dataset"]
      OMNIA_SYNC_INPUT_OVERRIDE   — override config["sync_image_build_input"]
      OMNIA_SYNC_OUTPUT_OVERRIDE  — override config["sync_output"]

    Args:
        config: Test configuration dict from load_test_config().

    Returns:
        dict: Updated config dict (mutated in place).
    """
    ds_override = os.environ.get("OMNIA_DATASET_OVERRIDE", "")
    if ds_override:
        log(f"Dataset override: {config.get('dataset')} → {ds_override}", "INFO")
        config["dataset"] = ds_override

    si_override = os.environ.get("OMNIA_SYNC_INPUT_OVERRIDE", "")
    if si_override:
        config["sync_image_build_input"] = si_override.lower() == "true"

    so_override = os.environ.get("OMNIA_SYNC_OUTPUT_OVERRIDE", "")
    if so_override:
        config["sync_output"] = so_override.lower() == "true"

    return config


def pytest_sessionstart(session):
    """Validate config, prepare the target, and initialize the test report."""
    # Validate config first — fail fast with clear errors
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

    # Apply dataset/sync overrides from env vars (set by --config mode)
    config = _apply_dataset_overrides(config)

    host = get_testinfra_host()

    # Pre-flight connectivity check (remote mode only)
    if not is_local_execution():
        conn_result = check_target_connectivity(host)
        if conn_result["success"]:
            log("Pre-flight: target is reachable", "OK")
        else:
            log(
                f"Pre-flight: {conn_result['error']}",
                "FAIL",
            )
            pytest.exit(
                f"Target unreachable: {conn_result['error']}",
                returncode=1,
            )

    if not is_local_execution():
        sync_result = sync_project_to_remote(host)
        if sync_result["success"]:
            log(sync_result["details"], "OK")
        else:
            message = f"Project sync failed: {sync_result['error']}"
            log(message, "FAIL")
            pytest.exit(message, returncode=1)

    if config.get("sync_image_build_input", False):
        sync_result = sync_image_build_input(host, config)
        if sync_result["success"]:
            log(sync_result["details"], "OK")
        else:
            message = f"Input sync failed: {sync_result['error']}"
            log(message, "FAIL")
            pytest.exit(message, returncode=1)

    if config.get("sync_output", False):
        out_result = sync_repo_manager_output(host, config)
        if out_result["success"]:
            log(out_result["details"], "OK")
        else:
            message = f"Output sync failed: {out_result['error']}"
            log(message, "FAIL")
            pytest.exit(message, returncode=1)

    # Initialize test report
    # Detect scenario name from test paths (fvt/<scenario>/...)
    valid_scenarios = {
        "image_build_manager",
        "validate",
        "prepare",
        "build",
        "cleanup",
        "precheck",
    }
    module_name = "image_build_manager"
    test_paths = session.config.args if hasattr(session.config, "args") else []
    for p in test_paths:
        for part in p.replace("\\", "/").split("/"):
            if part in valid_scenarios:
                module_name = part
                break

    module_name = report_module_name("image_build_manager", module_name)
    configured_id = str(config.get("run_id") or "").strip()
    run_id = configured_id or datetime.now().strftime("%Y%m%d_%H%M%S")
    os.environ["RUN_ID"] = run_id
    base_name = str(config.get("report_name", "test_report"))
    report_name_args = {"base_name": base_name}
    if "domain_name" in inspect.signature(build_report_name).parameters:
        report_name_args["domain_name"] = "image_build_manager"
    report_name = build_report_name(**report_name_args)
    report_args = {
        "module_name": module_name,
        "report_path": str(
            config.get(
                "report_path",
                os.environ.get("OMNIA_DATA_PATH", "/opt/omnia") + "/reports",
            )
        ),
        "report_name": report_name,
        "server_ip": str(config.get("oim_server_ip", "localhost")),
    }
    report_id_argument = (
        "run_id"
        if "run_id" in inspect.signature(TestReport).parameters
        else "report_id"
    )
    report_args[report_id_argument] = run_id
    report = TestReport(
        **report_args,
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

    # Surface live-file test skips so a green run can't hide them
    _report_live_file_skips(terminalreporter)

    # Print summary table (from omnia_auto)
    print_summary_table()


def _report_live_file_skips(terminalreporter):
    """Warn when contract tests skipped for lack of the live repo_status.yml."""
    skipped = [rep.nodeid.rsplit("::", 1)[-1] for rep in terminalreporter.stats.get("skipped", [])
               if "contract" in rep.nodeid and "repo_status" in str(getattr(rep, "longrepr", ""))]
    if not skipped:
        return
    terminalreporter.section("live-file contract tests")
    terminalreporter.write_line(
        f"WARNING: {len(skipped)} live-file test(s) were SKIPPED (repo_status.yml not found).")
    terminalreporter.write_line(
        "A green report with skips does NOT confirm the external-source contract was "
        "validated against a real output file. Set REQUIRE_LIVE_REPO_STATUS=1 to fail instead.")
    for name in skipped:
        terminalreporter.write_line(f"  - {name}")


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

    status = "PASSED" if result.passed else ("SKIPPED" if result.skipped else "FAILED")

    ut_tc_id = UT_TEST_CASE_IDS.get(_ut_test_node_key(item), "")
    registered_tc_id = _registered_test_case_id(item)
    output = "" if ut_tc_id else get_test_output(item.name)
    details = output if output else ""
    detail_fields = [] if ut_tc_id else get_last_detail_fields()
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
        details = (details + "\n" if details else "") + f"SKIPPED: {skip_reason}"

    # Prefer the node/function registry for every test level. TestLogger state
    # remains a compatibility fallback for an unregistered legacy case.
    tc_id = registered_tc_id or get_last_tc_id()

    # Accumulate for summary table (shared via omnia_auto)
    add_session_result(
        test_name=item.name,
        status=status,
        duration=getattr(result, "duration", 0),
        tc_id=tc_id,
    )

    # Store in HTML/JSON report
    report = get_current_report()
    if report:
        report_payload = {
            "tc_id": tc_id,
            "test_name": item.name,
            "node_id": item.nodeid,
            "status": status,
            "duration": getattr(result, "duration", 0),
            "details": details,
            "error": str(result.longrepr) if result.failed else "",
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


# =============================================================================
# HOST FIXTURE
# =============================================================================


@pytest.fixture(scope="session")
def host():
    """Testinfra host connected to the target server."""
    return get_testinfra_host()
