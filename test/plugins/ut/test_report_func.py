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
"""Regression tests of the shared test reporter (``omnia_auto.functions.report_func``).

Every test domain records its results through this reporter, so these tests cover the
failure modes of the retry history, the teardown error matching, the playbook failure
de-duplication and the redaction of the JSON report.
"""

import json

from omnia_auto.functions import report_func

NODE_A, NODE_B = "fvt/a/test_x.py::test_x", "fvt/b/test_x.py::test_x"

# Secret-looking values are assembled at run time, so the source holds no literal credential.
PW = "".join(["hunt", "er2", "xyz"])
TOKEN = "".join(["abc", "1234", "5secret"])
API = "".join(["zzz", "999", "secret"])
SECRET = "".join(["top", "secret", "value"])
OLD = "".join(["old", "1secret"])


def _report(tmp_path, run_id="1", server="localhost"):
    """Return a report of module ``mod`` that is saved as ``r.json`` in ``tmp_path``."""
    return report_func.TestReport("mod", str(tmp_path), "r", server, run_id=run_id)


def _results(tmp_path, server="localhost", module="mod"):
    """Return the saved results of one module, by test name."""
    data = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    modules = [m for run in data["servers"][server]["runs"] for m in run["modules"]]
    return {r["test_name"]: r for m in modules if m["module"] == module for r in m["results"]}


def test_retry_keeps_the_first_cause_and_flags_a_pass_on_retry(tmp_path):
    """A test that failed and then passed keeps why it failed, redacted and short."""
    first = _report(tmp_path)
    first.add_result({
        "test_name": "t", "node_id": "f.py::t", "status": "FAILED",
        "error": "E   AssertionError: compute-1 cloud-init timed out at 10.1.2.3 "
                 "password=" + PW + " " + "x" * 400,
    })
    first.add_result({"test_name": "clean", "node_id": "f.py::clean", "status": "PASSED"})
    first.save()
    retry = _report(tmp_path)
    retry.add_result({"test_name": "t", "node_id": "f.py::t", "status": "PASSED"})
    retry.save()

    results = _results(tmp_path)
    retried, attempt = results["t"], results["t"]["previous_attempts"][0]

    assert (retried["status"], retried["passed_on_retry"]) == ("PASSED", True)
    assert attempt["status"] == "FAILED"
    assert "compute-1 cloud-init timed out" in attempt["cause"]
    assert PW not in attempt["cause"]
    assert "10.1.2.3" not in attempt["cause"]
    assert len(attempt["cause"]) <= 240
    assert "passed_on_retry" not in results["clean"]
    assert "previous_attempts" not in results["clean"]


def test_teardown_error_goes_to_the_result_of_its_node_id(tmp_path):
    """Two tests with one short name are never mixed up, and the latest attempt wins."""
    report = _report(tmp_path)
    for node in (NODE_A, NODE_B):
        report.add_result({"test_name": "test_x", "node_id": node, "status": "PASSED"})

    report.record_teardown_failure("test_x", "boom", node_id=NODE_B)
    states = {r["node_id"]: r["status"] for r in report.results}
    assert states == {NODE_A: "PASSED", NODE_B: "FAILED"}
    assert "boom" in report.results[1]["error"]

    # A node ID nothing recorded, and a bare name two results share, add a result
    # and leave the others alone.
    report.record_teardown_failure("test_x", "late", node_id="fvt/c/test_x.py::test_x")
    report.record_teardown_failure("test_x", "bare")
    assert len(report.results) == 4
    assert [r["status"] for r in report.results[:2]] == ["PASSED", "FAILED"]

    # Another attempt of one node: the latest result takes the error.
    report.add_result({"test_name": "test_x", "node_id": NODE_A, "status": "PASSED"})
    report.record_teardown_failure("test_x", "again", node_id=NODE_A)
    node_a = [r for r in report.results if r.get("node_id") == NODE_A]
    assert [r["status"] for r in node_a] == ["PASSED", "FAILED"]


def test_teardown_error_falls_back_to_the_test_case_id(tmp_path):
    """Without a node ID the test name and test case ID find the result."""
    report = _report(tmp_path)
    for tc_id in ("TC_1", "TC_2"):
        report.add_result({"test_name": "test_x", "tc_id": tc_id, "status": "PASSED"})

    report.record_teardown_failure("test_x", "boom", tc_id="TC_2")

    assert [r["status"] for r in report.results] == ["PASSED", "FAILED"]


def _playbook_log(tmp_path, name, host):
    """Write a failed playbook log that names ``host``."""
    path = tmp_path / name
    path.write_text(f"TASK [x]\nfatal: [{host}]: FAILED! => boom\nPLAY RECAP\n", encoding="utf-8")
    return str(path)


def test_playbook_failure_is_deduplicated_per_target_and_content(tmp_path):
    """Another target's failure, or a different attempt, is kept; the same one is not."""
    common = {
        "module_name": "mod", "report_path": str(tmp_path), "report_name": "r",
        "run_id": "1", "command_type": "deploy",
    }
    log = _playbook_log(tmp_path, "a.log", "compute-1")
    report_func.record_playbook_failure(server_ip="target-a", log_file=log, **common)
    report_func.record_playbook_failure(server_ip="target-b", log_file=log, **common)
    report_func.record_playbook_failure(server_ip="target-a", log_file=log, **common)

    for target in ("target-a", "target-b"):
        assert list(_results(tmp_path, target)) == ["playbook_deploy_mod"]
    assert "previous_attempts" not in _results(tmp_path, "target-a")["playbook_deploy_mod"]

    report_func.record_playbook_failure(
        server_ip="target-a", log_file=_playbook_log(tmp_path, "b.log", "compute-2"), **common,
    )
    failure = _results(tmp_path, "target-a")["playbook_deploy_mod"]
    assert "compute-2" in failure["error"]
    assert "compute-1" in failure["previous_attempts"][0]["cause"]


def test_json_report_is_redacted_but_keeps_the_target(tmp_path):
    """The saved JSON holds no password, token or IP, also in older results."""
    report = _report(tmp_path)
    report.add_result({
        "test_name": "t", "status": "FAILED", "error": "login failed password: " + PW,
        "details": "node 10.9.8.7 token=" + TOKEN,
        "detail_fields": [{"key": "k", "value": "api_key=" + API}],
    })
    report.playbook_logs = "fatal: host 10.9.8.7 secret=" + SECRET
    report.save()
    path = tmp_path / "r.json"

    text = path.read_text(encoding="utf-8")
    for leaked in (PW, "10.9.8.7", TOKEN, API, SECRET):
        assert leaked not in text
    assert "***REDACTED***" in text
    assert '"localhost"' in text

    data = json.loads(text)
    first = data["servers"]["localhost"]["runs"][0]["modules"][0]["results"][0]
    first["error"] = "password=" + OLD
    path.write_text(json.dumps(data), encoding="utf-8")
    other = _report(tmp_path, run_id="2")
    other.add_result({"test_name": "u", "status": "PASSED"})
    other.save()
    assert OLD not in path.read_text(encoding="utf-8")


def _rerun(tmp_path, status, run_id="1"):
    """Record one more attempt of the test ``t`` in the saved report."""
    report = _report(tmp_path, run_id=run_id)
    report.add_result({
        "test_name": "t", "node_id": "f.py::t", "status": status,
        "error": f"E   AssertionError: attempt {status}" if status == "FAILED" else "",
    })
    report.save()


def test_retry_history_is_capped_and_the_dropped_attempts_are_counted(tmp_path):
    """Many reruns keep only the last attempts and count the earlier ones."""
    for _ in range(report_func.MAX_ATTEMPTS_KEPT + 3):
        _rerun(tmp_path, "FAILED")
    result = _results(tmp_path)["t"]
    assert len(result["previous_attempts"]) == report_func.MAX_ATTEMPTS_KEPT
    assert result["earlier_attempts"] == 2

    _rerun(tmp_path, "PASSED")
    result = _results(tmp_path)["t"]
    assert len(result["previous_attempts"]) == report_func.MAX_ATTEMPTS_KEPT
    assert result["earlier_attempts"] == 3
    assert (result["status"], result["passed_on_retry"]) == ("PASSED", True)


def test_short_history_has_no_earlier_count(tmp_path):
    """Up to the limit nothing is dropped and no count is written."""
    for _ in range(report_func.MAX_ATTEMPTS_KEPT):
        _rerun(tmp_path, "FAILED")
    _rerun(tmp_path, "PASSED")
    result = _results(tmp_path)["t"]

    assert len(result["previous_attempts"]) == report_func.MAX_ATTEMPTS_KEPT
    assert "earlier_attempts" not in result
