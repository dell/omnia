# Report — `TestReport`, `build_report_name()`, `record_playbook_failure()`

**Source file:** `src/omnia_auto/functions/report_func.py`

## What is this?

An enterprise-grade test report generator that produces **JSON** and **HTML**
report files. The HTML report includes:

- Dark/light theme toggle with localStorage persistence
- Overall status banner: `PASSED`, `FAILED`, or `NO TESTS RUN` when nothing executed (for example every test skipped)
- Summary cards (Total, Passed, Failed, Skipped, Pass Rate, Duration)
- CSS conic-gradient donut chart
- Suite breakdown table with progress bars
- Detailed test results with a combined status filter and search box, and collapse by run_id (see [Filtering the HTML report](#filtering-the-html-report))
- Sensitive data redaction (IPs, passwords, secrets, paths)
- Pipeline-aware report naming (pipelineId_reportName for CI, reportName for CLI)
- Multiple test run segregation by run_id (collapsible sections)

The JSON report also includes:
- Playbook execution logs (when playbooks are run from pipeline)
- Playbook failure details (via `record_playbook_failure()`)
- Log issue counts (CRITICAL/WARNING occurrences)

Reports are organized **by server IP** so you can run tests against
multiple servers and all results accumulate in the same report file.

---

## `build_report_name(base_name="")`

Build a pipeline-aware report filename.

| Parameter | Type | Required? | What to give | Example |
|-----------|------|-----------|--------------|---------|
| `base_name` | `str` | No | Report name from test_config.yml. | `"repo_manager_test_report"` |

**Returns:** Report base filename without extension.

### Naming logic

| Context | Format | Example |
|---------|--------|---------|
| GitLab CI (`CI_PIPELINE_ID` set) | `<pipeline_id>_<base_name>` | `12345_repo_manager_test_report` |
| Local run (CLI) | `<base_name>` | `repo_manager_test_report` |

For CLI runs, the report filename is the plain `report_name` from `test_config.yml` with no prefix.

### Run ID (inside the report)

The Run ID shown inside the HTML report (e.g., "Run ID: a1b2c3d4") is always a randomly
generated 8-character UUID. This ensures that re-running the same tests creates separate
entries in the report instead of appending to a previous run.

### Usage in conftest.py

```python
from omnia_auto import build_report_name, TestReport, set_current_report

report_name = build_report_name(
    base_name=config.get("report_name", "repo_manager_test_report"),
)
report = TestReport(
    module_name=module_name,
    report_path=report_path,
    report_name=report_name,
    server_ip=oim_ip,
    report_id=report_id,
)
set_current_report(report)
```

---

## `TestReport(module_name, report_path, report_name, server_ip, ...)`

### Constructor parameters

| Parameter | Type | Required? | What to give | Example |
|-----------|------|-----------|--------------|---------|
| `module_name` | `str` | **Yes** | A name for the scenario or module being tested. This appears as a label in the report. | `"build"` or `"validate"` |
| `report_path` | `str` | **Yes** | Absolute path to the directory where JSON and HTML files will be saved. The directory is created automatically if it doesn't exist. | `"/automation"` |
| `report_name` | `str` | **Yes** | Base filename for the report (without extension). Two files are created: `<report_name>.json` and `<report_name>.html`. | `"image_test_report"` |
| `server_ip` | `str` | **Yes** | The IP address of the target server. Results in the report are grouped by this IP. | `"10.20.0.100"` |
| `report_id` | `str` | No | A unique identifier for this test run. If not given, an auto-generated timestamp is used (e.g., `"20260730120000"`). Pass a shared `report_id` across multiple modules to group them in the same run. | `"20260730120000"` |
| `server_hostname` | `str` | No | The hostname of the target server. If not given, it is resolved from `server_ip` automatically. | `"image-thrillhouse"` |
| `suite` | `str` | No | Suite label shown in the report (informational). Defaults to the `OMNIA_SUITE` environment variable or `"all"`. | `"build"` |
| `marker` | `str` | No | Marker label shown in the report (informational). Defaults to `OMNIA_MARKER` env var. | `"sanity"` |
| `exec_command` | `str` | No | Command label shown in the report (informational). Defaults to `OMNIA_COMMAND_TYPE` env var. | `"test"` |

### Methods

| Method | What it does |
|--------|-------------|
| `report.add_result(...)` | Add a single test result to the report. See below. |
| `report.save() -> str` | Write the JSON and HTML files. Returns the HTML file path. |
| `report.results` | List of all accumulated result dicts (read-only access). |

---

## `report.add_result(...)` — adding test results

There are two ways to add results:

### Way 1: Pass a dict

```python
report.add_result({
    "tc_id": "IMGBM_FVT_BUILD_V006",
    "test_name": "test_s3_images_x86_64",
    "status": "PASSED",           # "PASSED", "FAILED", or "SKIPPED"
    "duration": 1.58,             # seconds (also accepts "duration_seconds")
    "details": "All 2 images found in S3",
    "error": "",                  # empty for passed tests
    "markers": ["sanity"],        # optional — for marker breakdown in report
})
```

### Way 2: Pass keyword arguments

```python
report.add_result(
    tc_id="IMGBM_FVT_BUILD_V006",
    test_name="test_s3_images_x86_64",
    status="PASSED",
    duration=1.58,
    details="All 2 images found in S3",
)
```

### `add_result` parameters (keyword form)

| Parameter | Type | Required? | What to give | Example |
|-----------|------|-----------|--------------|---------|
| `tc_id` | `str` | No | Stable test-case ID stored in JSON and shown with the HTML test name. | `"IMGBM_FVT_BUILD_V006"` |
| `node_id` | `str` | No | Full pytest node ID (`item.nodeid`). It tells apart tests that share a short name and is used to find the result of a teardown failure. | `"fvt/a/test_x.py::test_y[1]"` |
| `test_name` | `str` | **Yes** | Name of the test. | `"test_s3_images_x86_64"` |
| `passed` | `bool` | No | `True` for pass, `False` for fail. Only used if `status` is not given. | `True` |
| `status` | `str` | No | `"PASSED"`, `"FAILED"`, or `"SKIPPED"`. Overrides `passed`. | `"PASSED"` |
| `duration` | `float` | No | Duration in seconds. Default: `0.0`. | `1.58` |
| `details` | `str` | No | Multi-line output from the test (shown in expandable section). | `"PASS: All images found"` |
| `error` | `str` | No | Error message (shown in red box in the report). | `"AssertionError: ..."` |

### What is recorded for each pytest phase

A domain `conftest.py` records one result per test through `pytest_runtest_makereport`:

| Phase and outcome | Recorded as |
|-------------------|-------------|
| `call` passed, failed or skipped | `PASSED`, `FAILED` or `SKIPPED` |
| `setup` skipped (marker, fixture skip) | `SKIPPED` with the skip reason |
| `setup` failed or errored (for example a fixture raises) | `FAILED` with the error. A setup error is never silently dropped. |
| `teardown` failed after the test body ran | The test's result becomes `FAILED` and the teardown error is appended to its error text, using `report.record_teardown_failure(test_name, error, node_id=item.nodeid)`. The result is found by the full pytest node ID (its latest attempt), so two tests that share a short name are never mixed up. Without a node ID the test name and `tc_id` decide, and a bare name only matches when a single result has it. With no matching result, a new `FAILED` result is added. |
| `xfail` (expected failure) | `SKIPPED` with the details line `expected failure (xfail): <reason>` |

### Retries keep their history

When a test is saved again in the same run (same `run_id`, module and the same test:
the pytest `node_id`, else test name and `tc_id`), the new result replaces the old one.
The replaced attempts are kept on the new result as `previous_attempts`: the `status` and
`timestamp` of each, and for an attempt that did not pass a short `cause` (one line,
redacted, at most 240 characters, taken from the error or the output). A result that
passed after an earlier failure also gets `"passed_on_retry": true`.

The HTML shows such a test with a `PASSED ON RETRY` badge and a `passed on retry,
earlier: FAILED` tag, and the expanded row lists the earlier attempts with their cause, so
a flaky test is not shown as a clean pass and the first failure is not lost. The counts
still treat it as one passed test.

Only the last 5 attempts are kept, so a report that is run again and again does not grow
without limit. The attempts that were dropped are counted in `earlier_attempts`, and the
HTML shows them as `+N earlier` next to the retry tag and the attempt list.

### Tests of the reporter

The reporter is shared by every test domain, so its failure modes have regression tests in
`test/plugins/ut/`: the retry history and its cause, the cap on that history, the teardown
error matching by node ID, the per-target playbook failure de-duplication, the redaction of
the JSON report, the retry badge of the HTML page, the page's combined status and search
filter (its own `applyFilters()` runs in `gjs` or `node` on a fake DOM, against the plugin
source and against the wheel in `dist/`), and that the wheel holds the plugin source file by
file. The CI workflows do not run them, so run them with
`python3 -m pytest test/plugins/ut -q`; rebuild the wheel with `build_wheel.sh` after a
change of the plugin source, otherwise the wheel test fails. `build_wheel.sh` also writes a
source distribution, which is git-ignored: only the wheel is committed.

### Skip classification

When a test is skipped (`status="SKIPPED"`), the report automatically classifies
the skip reason into one of three categories:

| Classification | Meaning | Examples |
|---------------|---------|---------|
| `expected` | Feature not enabled/configured, known skip | "not enabled", "not configured", "requires X" |
| `unexpected` | No clear reason found | Empty skip reason, unrecognized message |
| `framework` | Test infrastructure issue | "fixture error", "import error", "conftest" |

The classification appears as a colored badge next to the SKIP status in the
HTML report.

---

## Filtering the HTML report

The Pass, Fail and Skip buttons, the summary cards and the search box all feed one
filter (`applyFilters()`), so they combine:

- A row is shown only when it matches the chosen status **and** the search text.
- Runs and suites with no matching row are hidden, so choosing **Fail** lists only the
  suites that have failures.
- Runs and suites that have a match are expanded, and open log rows are closed.
- Each filtered suite header shows `showing N of M`, and a line above the list shows
  `Showing X of Y tests`. A filter with no match shows a short message instead of an empty page.
- **All** with an empty search box restores the full report.

### Reading failures

- A long error keeps its first 600 characters and its end, with the omitted size
  between them, because pytest prints the assertion at the end of the text.
- `PASS:`, `FAIL:` and `SKIP:` in the output are coloured only as whole words, so
  `BYPASS:` is left alone.
- Playbook output counts as failed when the recap shows a non-zero `failed=` or
  `unreachable=` count (`failed=2`, `unreachable=1`), or a `fatal:` or `failed: [` line.
  `failed=0` and `unreachable=0` are normal and are not failures.

---

## `report.save() -> str`

Writes two files:
- `<report_path>/<report_name>.json` — structured JSON with all results
- `<report_path>/<report_name>.html` — interactive HTML report

**Returns:** the path to the HTML file.

**Important:** If a report file already exists, new results are **merged** into it.
Multiple runs and multiple modules accumulate in the same report, organized by
server IP and report ID.

### Sensitive data redaction

When generating the HTML report, the following data is automatically redacted:
- **IP addresses** — replaced with `***REDACTED_IP***`
- **Passwords/secrets/keys/tokens** — field values replaced with `***REDACTED***`
- **NFS share paths** — replaced with `***REDACTED***`
- **Hostnames/domain names** — field values replaced with `***REDACTED***`

The same redaction is applied to the free-text fields of the **JSON** report before it
is written: `details`, `error`, the values of `detail_fields`, the `cause` of
`previous_attempts` and `playbook_logs` (also in results saved by earlier runs). Server
keys, IPs and hostnames stay as they are, because they identify the target.

This ensures no sensitive infrastructure information leaks into shared reports.

### Playbook log analysis

If playbook execution logs are available (via `OMNIA_LOG_FILE` environment
variable), they are included in the report with:
- CRITICAL occurrences highlighted in red
- WARNING occurrences highlighted in amber
- Count badges showing total CRITICAL/WARNING counts per suite

### Terminal output when `save()` is called

```
┌────────────────────────────────────────────────────────────────────┐
│  REPORT SAVED                                                     │
├────────────────────────────────────────────────────────────────────┤
│  Server:        10.20.0.100                                        │
│  Report ID:     20260730120000                                     │
│  Duration:      5.48s                                               │
│  Results:       4 passed, 0 failed, 1 skipped                      │
├────────────────────────────────────────────────────────────────────┤
│  JSON: /automation/image_test_report.json                    │
│  HTML: /automation/image_test_report.html                    │
└────────────────────────────────────────────────────────────────────┘
```

---

## `set_current_report(report)` / `get_current_report() -> TestReport`

These are global getter/setter functions.  They let you set a "current"
report object so that hooks like `pytest_runtest_makereport` can access
it without passing it around.

### `set_current_report(report)`

| Parameter | Type | Required? | What to give |
|-----------|------|-----------|--------------|
| `report` | `TestReport` | **Yes** | The report instance to set as active. |

### `get_current_report() -> TestReport or None`

Returns the current active report, or `None` if none was set.

---

## `record_playbook_failure(...)`

Records a playbook/domain execution failure in the test report when the
playbook fails **before** pytest/verify runs. This ensures playbook failures
appear in the report even when no test results exist.

### Parameters

| Parameter | Type | Required? | What to give | Example |
|-----------|------|-----------|--------------|---------|
| `module_name` | `str` | **Yes** | Domain name. | `"repo_manager"` |
| `report_path` | `str` | **Yes** | Directory for JSON/HTML output. | `"/automation"` |
| `report_name` | `str` | **Yes** | Base filename without extension. | `"repo_manager_fvt"` |
| `server_ip` | `str` | **Yes** | Target server IP address. | `"localhost"` |
| `report_id` | `str` | **Yes** | Shared report ID (e.g., CI_PIPELINE_ID). | `"12345"` |
| `log_file` | `str` | No | Path to playbook log file. | `"/tmp/deploy.log"` |
| `command_type` | `str` | No | Command that failed. Default: `"deploy"`. | `"deploy"` |

### Usage in GitLab CI pipeline

```yaml
- |
  if [ "$STAGE_RC" -ne 0 ]; then
    echo "ERROR: repo_manager playbook failed"
    $SSH_CMD $TARGET "
      cd $OMNIA_INSTALL_PATH/test/repo_manager
      source .venv/bin/activate 2>/dev/null || true
      python3 -c '
from omnia_auto.functions.report_func import record_playbook_failure
record_playbook_failure(
    module_name=\"repo_manager\",
    report_path=\"/automation\",
    report_name=\"repo_manager_fvt\",
    server_ip=\"localhost\",
    report_id=\"${CI_PIPELINE_ID:-manual}\",
    command_type=\"deploy\",
)
'
    "
    exit 1
  fi
```

### Behavior

- Skips only when this same failure is already in the report: same run, module, command (`playbook_<command_type>_<module>`), **target (`server_ip`)** and content, so calling it twice adds nothing. Another target's failure, or a different attempt of the same target (it replaces the earlier result, which stays in `previous_attempts`), is recorded. A module that already has test results still gets the playbook failure recorded, because a playbook can fail after some tests passed.
- Creates a `TestReport` with the given parameters
- Reads the log file (if provided) and extracts failure context
- Adds a single FAILED result with playbook failure details
- Saves the JSON and HTML report

---

## Full example in `conftest.py`

```python
import os, pytest
from omnia_auto import (
    TestReport, set_current_report, get_current_report,
    build_report_name, load_test_config, get_test_output,
    get_last_tc_id, add_session_result, print_summary_table,
)

_TEST_DIR = os.path.dirname(os.path.abspath(__file__))


def pytest_sessionstart(session):
    config = load_test_config()

    # Build pipeline-aware report name
    report_name = build_report_name(
        base_name=config.get("report_name", "image_test_report"),
    )

    # Create the report
    report = TestReport(
        module_name="build",
        report_path=config.get("report_path", "/automation"),
        report_name=report_name,
        server_ip=config.get("oim_server_ip", "localhost"),
    )
    set_current_report(report)


@pytest.hookimpl(tryfirst=True, hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    result = outcome.get_result()

    if result.when == "teardown":
        # A fixture teardown error arrives after the test body already passed.
        if result.failed and get_current_report():
            get_current_report().record_teardown_failure(
                item.name, str(result.longrepr), node_id=item.nodeid
            )
        return

    # Record the call, a skipped setup, and a failed setup (a passed setup is silent).
    if result.when == "call" or (result.when == "setup" and not result.passed):
        tc_id = get_last_tc_id()
        # Determine status
        if result.passed:
            status = "PASSED"
        elif result.skipped:
            status = "SKIPPED"
        else:
            status = "FAILED"

        # Add to report
        report = get_current_report()
        if report:
            report.add_result({
                "tc_id": tc_id,
                "test_name": item.name,
                "node_id": item.nodeid,
                "status": status,
                "duration": getattr(result, "duration", 0),
                "details": get_test_output(),
                "error": str(result.longrepr) if result.failed else "",
            })

        # Add to session summary table
        add_session_result(
            test_name=item.name,
            status=status,
            duration=getattr(result, "duration", 0),
        )


def pytest_sessionfinish(session, exitstatus):
    # Save the report
    report = get_current_report()
    if report and report.results:
        report.save()

    # Print summary table
    print_summary_table()
```

---

## Using Playbook Failure Data in Email Notifications

When a pipeline stage fails (e.g., `repo_manager` deploy fails), the failure
details are captured in the JSON report via `record_playbook_failure()`. You can
extract this information for email notifications:

### JSON Report Structure

```json
{
  "servers": {
    "10.20.0.100": {
      "runs": [
        {
          "report_id": "20260909_143022_12345_repo_manager_report",
          "modules": [
            {
              "module": "repo_manager",
              "command_type": "deploy",
              "playbook_logs": "... full playbook output ...",
              "log_issues": {
                "critical": 2,
                "warning": 5
              },
              "results": [
                {
                  "test_name": "playbook_deploy_repo_manager",
                  "status": "FAILED",
                  "details": "... failure context ...",
                  "error": "fatal: [host]: FAILED! => {...}"
                }
              ]
            }
          ]
        }
      ]
    }
  }
}
```

### Email Template Example

```python
import json

with open("/automation/repo_manager_fvt.json") as f:
    report = json.load(f)

for server_ip, server_data in report["servers"].items():
    for run in server_data["runs"]:
        for module in run["modules"]:
            if module["results"] and module["results"][0]["status"] == "FAILED":
                # Extract failure details
                stage = module["module"]
                command = module.get("command_type", "unknown")
                error = module["results"][0].get("error", "No error details")
                critical_count = module.get("log_issues", {}).get("critical", 0)
                warning_count = module.get("log_issues", {}).get("warning", 0)
                
                # Build email body
                email_body = f"""
                Stage: {stage}
                Command: {command}
                Status: FAILED
                
                Critical Issues: {critical_count}
                Warnings: {warning_count}
                
                Error Details:
                {error}
                """
```

---

## Prerequisite summary

| Function | What you need first |
|----------|-------------------|
| `build_report_name(...)` | Nothing — just pass domain_name |
| `TestReport(...)` | Nothing — just pass the required parameters |
| `report.add_result(...)` | A `TestReport` instance |
| `report.save()` | A `TestReport` instance with at least one result |
| `set_current_report()` | A `TestReport` instance |
| `get_current_report()` | `set_current_report()` called earlier |
| `record_playbook_failure(...)` | Nothing — standalone function |
