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
"""Regression tests of the HTML report and of the built wheel.

The retry badge and the earlier attempts are checked in the generated page. The page's own
``applyFilters()`` runs in a JavaScript engine (gjs or node) on a small fake DOM, against the
plugin source and against the wheel in ``dist/``, so a stale wheel is caught. The wheel is
also compared file by file with the source.
"""

import json
import os
import pathlib
import shutil
import subprocess
import sys
import zipfile

import pytest

from omnia_auto.functions import report_func, report_html

PLUGIN_ROOT = pathlib.Path(__file__).resolve().parents[1]
WHEEL = PLUGIN_ROOT / "dist" / "omnia_auto-1.0.0-py3-none-any.whl"
JS_ENGINE = shutil.which("gjs") or shutil.which("node")

PAGE_SCRIPT = (
    "import json, sys\n"
    "from omnia_auto.functions.report_html import generate_html\n"
    "sys.stdout.write(generate_html(json.load(open(sys.argv[1], encoding='utf-8'))))\n"
)

FAKE_DOM = r"""
function El(cls, attrs, text) {
  this.cls = cls; this.attrs = attrs || {}; this.children = []; this.hidden = false;
  this.style = {}; this.textContent = text || ''; this.innerHTML = ''; this.value = '';
  this.classList = { toggle: function () {} };
}
El.prototype.getAttribute = function (k) { return this.attrs[k]; };
El.prototype.setAttribute = function (k, v) { this.attrs[k] = v; };
El.prototype.all = function (test) {
  var out = [];
  this.children.forEach(function (c) { if (test(c)) out.push(c); out = out.concat(c.all(test)); });
  return out;
};
function matcher(sel) {
  var open = sel.indexOf(':not([hidden])') !== -1;
  var cls = sel.replace(':not([hidden])', '').split('.').pop();
  return function (el) { return el.cls.split(' ').indexOf(cls) !== -1 && !(open && el.hidden); };
}
El.prototype.querySelectorAll = function (sel) { return this.all(matcher(sel)); };
El.prototype.querySelector = function (sel) { return this.querySelectorAll(sel)[0] || null; };
El.prototype.scrollIntoView = function () {};

function row(status, text, id) {
  return new El('test-row', { 'data-status': status, 'data-log': 'log-' + id }, text);
}
function section(rows) {
  var run = new El('run-section'), scenario = new El('scenario-section');
  var runBody = new El('run-body'), scenarioBody = new El('scenario-body');
  runBody.id = 'run-' + rows[0].attrs['data-log']; scenarioBody.id = 'sc-' + rows[0].attrs['data-log'];
  rows.forEach(function (r) { scenario.children.push(r); });
  scenario.children.push(new El('scenario-shown'), scenarioBody);
  run.children.push(runBody, scenario);
  return { run: run, scenario: scenario };
}
var rows = [row('pass', 'alpha passes', 1), row('fail', 'beta fails', 2), row('pass', 'gamma passes', 3)];
var first = section(rows.slice(0, 2)), second = section(rows.slice(2));
var container = new El('container');
[first, second].forEach(function (s) { container.children.push(s.run); });
var ids = { searchBox: new El('box'), filterCount: new El('count'), noMatches: new El('none'),
            detailedPanel: null, scenarioContainer: container };
var doc = {
  documentElement: new El('html'),
  getElementById: function (id) { return ids[id] || new El('x'); },
  querySelectorAll: function (sel) {
    return sel === '.filter-btn' ? [] : container.querySelectorAll(sel.split(' ').pop());
  },
};
var page = new Function('document', SCRIPT + '\nreturn {filter: filterByStatus, apply: applyFilters};')(doc);
function state() {
  return {
    rows: rows.map(function (r) { return !r.hidden; }),
    sections: [first.scenario, second.scenario].map(function (s) { return !s.hidden; }),
    label: first.scenario.querySelector('scenario-shown').textContent,
    counter: ids.filterCount.hidden ? '' : ids.filterCount.textContent,
    noMatches: !ids.noMatches.hidden,
  };
}
var out = {};
page.filter('fail', null); out.fail = state();
ids.searchBox.value = 'beta'; page.filter('pass', null); out.pass_beta = state();
ids.searchBox.value = 'gamma'; page.filter('all', null); out.all_gamma = state();
ids.searchBox.value = ''; page.filter('all', null); out.all = state();
(typeof print === 'function' ? print : console.log)(JSON.stringify(out));
"""


def _page_json(tmp_path):
    """Save a report with a clean pass, a failure and a pass on retry; return its JSON path."""
    first = report_func.TestReport("mod", str(tmp_path), "r", "localhost", run_id="1")
    first.add_result({"test_name": "retried", "node_id": "f.py::retried", "status": "FAILED",
                      "error": "E   AssertionError: compute-1 cloud-init timed out"})
    first.add_result({"test_name": "clean", "node_id": "f.py::clean", "status": "PASSED"})
    first.add_result({"test_name": "broken", "node_id": "f.py::broken", "status": "FAILED"})
    first.save()
    retry = report_func.TestReport("mod", str(tmp_path), "r", "localhost", run_id="1")
    retry.add_result({"test_name": "retried", "node_id": "f.py::retried", "status": "PASSED"})
    retry.save()
    return tmp_path / "r.json"


def _generate(json_path, source):
    """Generate the page in a fresh interpreter from the plugin source or from the wheel."""
    env = dict(os.environ, PYTHONPATH=str(PLUGIN_ROOT if source == "source" else WHEEL))
    done = subprocess.run([sys.executable, "-c", PAGE_SCRIPT, str(json_path)], env=env,
                          capture_output=True, text=True, check=True)
    return done.stdout


def test_retried_pass_is_shown_apart_from_a_clean_pass(tmp_path):
    """A pass on retry has its own badge, its tag and its earlier attempt with the cause."""
    html = report_html.generate_html(json.loads(_page_json(tmp_path).read_text(encoding="utf-8")))

    assert html.count("PASSED ON RETRY") == 1
    assert "passed on retry, earlier: FAILED" in html
    assert "Earlier attempts" in html
    assert "compute-1 cloud-init timed out" in html


def test_capped_history_shows_the_count_of_earlier_attempts(tmp_path):
    """A test rerun beyond the history limit shows ``+N earlier`` next to its attempts."""
    for status in ["FAILED"] * (report_func.MAX_ATTEMPTS_KEPT + 3) + ["PASSED"]:
        report = report_func.TestReport("mod", str(tmp_path), "r", "localhost", run_id="1")
        report.add_result({"test_name": "t", "node_id": "f.py::t", "status": status,
                           "error": "E   AssertionError: boom" if status == "FAILED" else ""})
        report.save()
    html = report_html.generate_html(
        json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    )

    assert "(+3 earlier)" in html
    assert "+3 earlier</span>" in html
    assert html.count("PASSED ON RETRY") == 1


@pytest.mark.skipif(JS_ENGINE is None, reason="gjs or node is needed to run the page script")
@pytest.mark.parametrize("source", ["source", "wheel"])
def test_status_and_search_filters_combine_in_the_browser(tmp_path, source):
    """The page's applyFilters() shows a row only when status and search both match."""
    html = _generate(_page_json(tmp_path), source)
    script = html.split("<script>")[1].split("</script>")[0]
    program = tmp_path / "filters.js"
    program.write_text(f"var SCRIPT = {json.dumps(script)};\n{FAKE_DOM}", encoding="utf-8")

    done = subprocess.run([JS_ENGINE, str(program)], capture_output=True, text=True, check=True)
    state = json.loads(done.stdout.strip().splitlines()[-1])

    assert state["fail"]["rows"] == [False, True, False]
    assert state["fail"]["sections"] == [True, False]
    assert state["fail"]["label"] == "showing 1 of 2"
    assert state["fail"]["counter"] == "Showing 1 of 3 tests"
    assert state["pass_beta"]["rows"] == [False, False, False]
    assert state["pass_beta"]["noMatches"] is True
    assert state["all_gamma"]["rows"] == [False, False, True]
    assert state["all_gamma"]["sections"] == [False, True]
    assert state["all"] == {"rows": [True, True, True], "sections": [True, True],
                            "label": "", "counter": "", "noMatches": False}


def test_wheel_holds_the_source_of_the_plugin():
    """The wheel in dist/ is rebuilt from the plugin source, file by file."""
    with zipfile.ZipFile(WHEEL) as wheel:
        packaged = [
            n for n in wheel.namelist() if n.startswith("omnia_auto/") and n.endswith(".py")
        ]
        assert "omnia_auto/functions/report_func.py" in packaged
        stale = [n for n in packaged if wheel.read(n) != (PLUGIN_ROOT / n).read_bytes()]
    sources = {
        p.relative_to(PLUGIN_ROOT).as_posix() for p in (PLUGIN_ROOT / "omnia_auto").rglob("*.py")
    }

    assert not stale
    assert sources == set(packaged)
