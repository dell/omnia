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

"""Local SVT actions of the ``discovery_mechanism_selection`` theme (TEST-DISC-MECH-SEL).

Each action is a cross-domain assertion the plan asks for and that no single FVT makes:
the Discovery mapping and status contract, the XNAME values Discovery writes, what the
Orchestrator precheck makes of them (its temp mapping with the XNAME column filled), the
durations of earlier steps, the scenario inputs and the evidence of a run.

Every action returns ``{"success": bool, "output": str, "error": str}``; ``"skipped": reason``
reports a case as not evidenced (never as passed).
"""

import csv
import glob
import hashlib
import ipaddress
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import yaml

from .fvt_func import read_env_file
from ..vars.common_vars import MODULE_ROOT, TEST_ROOT

THEME = "discovery_mechanism_selection"
CANONICAL_PREFIX = ("FUNCTIONAL_GROUP_NAME", "GROUP_NAME", "SERVICE_TAG", "PARENT_SERVICE_TAG",
                    "HOSTNAME", "ADMIN_MAC", "ADMIN_IP", "BMC_MAC", "BMC_IP", "IB_NIC_NAME",
                    "IB_IPV4", "IB_IPV6")
XNAME_RE = re.compile(r"^x(\d{1,4})c([0-7])s(\d{1,3})b(\d{1,3})n0$")
MAX_SLOT = 255
ORIG = ".svt_orig"
RESULTS_FILE = os.path.join(MODULE_ROOT, "reports", ".dms_results.json")
SECRET_KEY_RE = re.compile(r"(password|passwd|token|secret|api[_-]?key)\s*[:=]\s*\S{3,}", re.I)
PROMPT_TEXT = "is a [MANDATORY] credential"
MECHANISMS = ("ome", "omrs", "magellan")
SERVER_STATE: Dict[str, Any] = {}
Result = Dict[str, Any]


def _ok(output: str) -> Result:
    return {"success": True, "output": output, "error": ""}


def _fail(error: str) -> Result:
    return {"success": False, "output": error, "error": error}


def _skip(reason: str) -> Result:
    return {"success": True, "skipped": reason, "output": reason, "error": ""}


def _env() -> Dict[str, str]:
    return read_env_file()


def _data(domain: str) -> str:
    env = _env()
    return env.get(f"{domain.upper()}_DATA_PATH") or os.path.join(env.get("OMNIA_DATA_PATH", ""),
                                                                   domain)


def _project() -> str:
    return _env().get("OMNIA_PROJECT_NAME", "project_default")


def output_dir() -> str:
    """Discovery output folder."""
    return os.path.join(_data("discovery"), "output", _project())


def input_dir() -> str:
    """Discovery input folder."""
    return os.path.join(_data("discovery"), "input", _project())


def orchestrator_input() -> str:
    """Orchestrator input folder."""
    return os.path.join(_data("orchestrator"), "input", _project())


def functional_groups_config() -> str:
    """The functional-group config the Orchestrator precheck generates from the mapping."""
    return os.path.join(_data("orchestrator"), "output", _project(), ".data",
                        "functional_groups_config.yml")


def temp_mapping() -> str:
    """The Orchestrator precheck's temp mapping (the XNAME column filled)."""
    return os.path.join(_env().get("OMNIA_DATA_PATH", ""), "openchami", "temp_pxe_file.csv")


def _read_csv(path: str) -> Tuple[List[str], List[Dict[str, str]]]:
    with open(path, "r", encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        return list(reader.fieldnames or []), list(reader)


def _write_csv(path: str, header: List[str], rows: List[Dict[str, str]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=header, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _latest_mapping() -> str:
    files = sorted(glob.glob(os.path.join(output_dir(), "bmc_pxe_mapping_file_*.csv")))
    if not files:
        raise ValueError(f"no bmc_pxe_mapping_file_<timestamp>.csv in {output_dir()}")
    return files[-1]


def _status() -> Dict[str, Any]:
    path = os.path.join(output_dir(), "discovery_status.yml")
    with open(path, "r", encoding="utf-8") as stream:
        data = yaml.safe_load(stream)
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a mapping")
    return data


def _config() -> Dict[str, Any]:
    from .config_func import load_svt_config  # pylint: disable=import-outside-toplevel
    return load_svt_config(THEME)


def _sha256(path: str) -> str:
    with open(path, "rb") as stream:
        return hashlib.sha256(stream.read()).hexdigest()


def _backup(path: str) -> None:
    """Keep the first copy of ``path`` as ``path.svt_orig`` (never overwritten)."""
    if os.path.isfile(path) and not os.path.exists(path + ORIG):
        shutil.copy2(path, path + ORIG)


def _restore(path: str) -> bool:
    if os.path.exists(path + ORIG):
        shutil.move(path + ORIG, path)
        return True
    return False


# ------------------------------------------------------------------ results of earlier steps
def record_result(key: str, result: Dict[str, Any]) -> None:
    """Remember the duration and output of the step ``key`` for assert_duration/assert_no_prompt."""
    try:
        with open(RESULTS_FILE, "r", encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, ValueError):
        data = {}
    data[key] = {"duration": float(result.get("duration") or 0.0),
                 "success": bool(result.get("success")),
                 "output": str(result.get("output") or "")[-80000:]}
    try:
        os.makedirs(os.path.dirname(RESULTS_FILE), exist_ok=True)
        with open(RESULTS_FILE, "w", encoding="utf-8") as stream:
            json.dump(data, stream)
    except OSError:
        pass


def _result_of(ref: str) -> Dict[str, Any]:
    with open(RESULTS_FILE, "r", encoding="utf-8") as stream:
        data = json.load(stream)
    key = f"{THEME}_{ref}"
    if key not in data:
        raise KeyError(f"step {key} has not run in this run folder")
    return data[key]


def assert_duration(ref: str, limit: str) -> Result:
    """Assert the duration of step ``ref``: ``600`` (seconds) or ``rel:<config key>:<factor>``."""
    try:
        seen = _result_of(ref)["duration"]
        if limit.startswith("rel:"):
            _, key, factor = limit.split(":")
            baseline = float(_config().get(key) or 0.0)
            if baseline <= 0:
                return _skip(f"not evidenced: no previous-release baseline configured ({key})")
            maximum = baseline * float(factor)
            text = f"{seen:.1f}s vs {factor}x baseline {baseline:.1f}s = {maximum:.1f}s"
        else:
            maximum = float(limit)
            text = f"{seen:.1f}s vs the {maximum:.0f}s target"
    except (KeyError, OSError, ValueError) as exc:
        return _fail(f"cannot assert the duration of {ref}: {exc}")
    return _ok(text) if seen <= maximum else _fail(f"too slow: {text}")


def assert_no_prompt(ref: str) -> Result:
    """Assert the output of step ``ref`` holds no credential prompt (no foreign prompt either)."""
    try:
        output = _result_of(ref)["output"]
    except (KeyError, OSError, ValueError) as exc:
        return _fail(f"cannot read the output of {ref}: {exc}")
    if PROMPT_TEXT in output:
        return _fail(f"a credential prompt occurred in {ref}")
    return _ok(f"no credential prompt in {ref}")


# ----------------------------------------------------------------------- mapping and status
def check_header() -> Result:
    """The newest mapping header is the canonical one plus XNAME as the last column (FR-5.1)."""
    try:
        path = _latest_mapping()
        header, rows = _read_csv(path)
    except (OSError, ValueError) as exc:
        return _fail(str(exc))
    if tuple(header[:len(CANONICAL_PREFIX)]) != CANONICAL_PREFIX:
        return _fail(f"header does not start with the canonical columns: {header}")
    if header[-1] != "XNAME" or header.count("XNAME") != 1:
        return _fail(f"XNAME is not the single last column: {header}")
    if len(header) - 1 not in (12, 14):
        return _fail(f"{len(header) - 1} columns before XNAME, expected 12 or 14")
    return _ok(f"{os.path.basename(path)}: canonical + XNAME, {len(header) - 1}+XNAME columns, "
               f"{len(rows)} row(s)")


def check_rows(count: str) -> Result:
    """The newest mapping holds exactly ``count`` nodes and the status records that count."""
    try:
        _, rows = _read_csv(_latest_mapping())
        recorded = _status().get("servers_discovered", _status().get("server_count"))
    except (OSError, ValueError) as exc:
        return _fail(str(exc))
    if len(rows) != int(count) or int(recorded or -1) != int(count):
        return _fail(f"expected {count} nodes: mapping has {len(rows)}, status {recorded}")
    return _ok(f"{count} nodes in the mapping and in the status")


def check_status(mechanism: str, outcome: str) -> Result:
    """discovery_status.yml records the mechanism, the outcome and the matching details.

    success: result (overall_status), mapping path (bmc_pxe_mapping_file, an existing file) and
    server count (servers_discovered) equal to the mapping rows; failed: failed_task and reason
    (failure_reason). The keys of the implementation are used, the names of the plan are accepted.
    """
    try:
        status = _status()
    except (OSError, ValueError) as exc:
        return _fail(str(exc))
    result = status.get("overall_status", status.get("result"))
    problems: List[str] = []
    if status.get("discovery_mechanism") != mechanism:
        problems.append(f"discovery_mechanism={status.get('discovery_mechanism')!r}")
    if result != outcome:
        problems.append(f"result={result!r}, expected {outcome!r}")
    if outcome == "success":
        path = status.get("bmc_pxe_mapping_file", status.get("mapping_path"))
        count = status.get("servers_discovered", status.get("server_count"))
        if not path or not os.path.isfile(str(path)):
            problems.append(f"mapping path {path!r} is not a file")
        elif len(_read_csv(str(path))[1]) != count:
            problems.append(f"server count {count} differs from the mapping rows")
    else:
        for keys in (("failed_task",), ("failure_reason", "reason")):
            if not any(status.get(key) for key in keys):
                problems.append(f"{keys[0]} is missing")
    leaks = _secret_hits(json.dumps(status))
    problems += [f"secret in the status: {leak}" for leak in leaks]
    return _fail("; ".join(problems)) if problems else _ok(
        f"status: mechanism={mechanism} result={outcome}, keys={sorted(status)}")


def _secret_values() -> List[str]:
    """Return the secret values of the Discovery credential store (for the leak scans)."""
    path, key = (os.path.join(input_dir(), "discovery_credentials.yml"),
                 os.path.join(input_dir(), ".discovery_credentials_key"))
    vault = os.path.join(_env().get("OMNIA_VENV", "/opt/omnia/venv"), "bin", "ansible-vault")
    try:
        text = subprocess.run([vault, "view", "--vault-password-file", key, path], check=True,
                              capture_output=True, text=True, timeout=60).stdout
        data = yaml.safe_load(text) or {}
    except (OSError, subprocess.SubprocessError, yaml.YAMLError):
        return []
    return [str(value) for name, value in data.items() if "password" in name and value]


def _secret_hits(text: str) -> List[str]:
    hits = [f"value of a stored credential ({len(value)} chars)"
            for value in _secret_values() if len(value) >= 6 and value in text]
    hits += [match.group(0)[:12] + "..." for match in SECRET_KEY_RE.finditer(text)
             if "no_log" not in match.group(0) and "<" not in match.group(0)]
    return hits


def check_no_secrets() -> Result:
    """No credential or token in the status, the newest mapping and report or the Discovery logs."""
    files = [os.path.join(output_dir(), "discovery_status.yml")]
    try:
        files.append(_latest_mapping())
    except ValueError:
        pass
    files += sorted(glob.glob(os.path.join(output_dir(), "bmc_discovery_report_*.csv")))[-1:]
    files += glob.glob(os.path.join(_data("discovery"), "log", _project(), "*.log"))
    hits: List[str] = []
    for path in files:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as stream:
                hits += [f"{os.path.basename(path)}: {hit}" for hit in _secret_hits(stream.read())]
        except OSError:
            continue
    return _fail("; ".join(hits[:6])) if hits else _ok(f"no secret in {len(files)} file(s)")


# ------------------------------------------------------------------------------- XNAME checks
def check_xname(mode: str, *expected: str) -> Result:
    """Check the XNAME column of the newest mapping.

    mode ``populated``: every cell filled and valid, unique; ``empty``: every cell empty;
    ``mixed``: valid when filled, unique. ``expected`` XNAMEs must each be present.
    """
    if mode == "configured":
        expected = tuple(_config().get("ome_expected_xnames") or ())
        if not expected:
            return _skip("not evidenced: ome_expected_xnames is not configured")
        mode = "mixed"
    try:
        _, rows = _read_csv(_latest_mapping())
    except (OSError, ValueError) as exc:
        return _fail(str(exc))
    cells = [row.get("XNAME", "") for row in rows]
    filled = [cell for cell in cells if cell]
    bad = [cell for cell in filled if not _valid_xname(cell)]
    problems = [f"invalid XNAME(s): {bad[:5]}"] if bad else []
    if len(set(filled)) != len(filled):
        problems.append("XNAMEs are not unique")
    if mode == "populated" and len(filled) != len(cells):
        problems.append(f"{len(cells) - len(filled)} of {len(cells)} XNAME cells are empty")
    if mode == "empty" and filled:
        problems.append(f"{len(filled)} XNAME cells are populated, expected none")
    problems += [f"expected {value} is missing" for value in expected if value not in filled]
    return _fail("; ".join(problems)) if problems else _ok(
        f"XNAME column ({mode}): {len(filled)} of {len(cells)} filled"
        + (f", found {', '.join(expected)}" if expected else ""))


def _valid_xname(value: str) -> bool:
    match = XNAME_RE.match(value)
    return bool(match) and int(match.group(3)) <= MAX_SLOT and int(match.group(4)) <= MAX_SLOT


def check_filled(mode: str) -> Result:
    """The Orchestrator precheck's temp mapping has every XNAME filled, valid and unique.

    ``preserved``: the XNAMEs Discovery wrote are kept; ``sequential``: the empty cells were
    filled with sequential XNAMEs of chassis 0-7.
    """
    try:
        _, source = _read_csv(_latest_mapping())
        header, rows = _read_csv(temp_mapping())
    except (OSError, ValueError) as exc:
        return _fail(f"cannot read the temp mapping (did the precheck run?): {exc}")
    cells = [row.get("XNAME", "") for row in rows]
    problems = []
    if "XNAME" not in header or not all(cells):
        problems.append("XNAME cells are still empty after the precheck")
    problems += [f"invalid XNAME {cell}" for cell in cells if cell and not _valid_xname(cell)][:3]
    if len(set(cells)) != len(cells):
        problems.append("XNAMEs are not unique")
    by_tag = {row.get("SERVICE_TAG"): row.get("XNAME", "") for row in rows}
    discovered = {row.get("SERVICE_TAG"): row.get("XNAME", "") for row in source
                  if row.get("XNAME")}
    if mode == "preserved":
        problems += [f"{tag}: XNAME {x} replaced by {by_tag.get(tag)}"
                     for tag, x in discovered.items() if by_tag.get(tag) != x]
        if not discovered:
            problems.append("Discovery wrote no XNAME to preserve")
    else:
        sequential = [by_tag[row.get("SERVICE_TAG")] for row in source if not row.get("XNAME")
                      and row.get("SERVICE_TAG") in by_tag]
        if not sequential:
            problems.append("no empty XNAME cell was filled")
    return _fail("; ".join(problems)) if problems else _ok(
        f"temp mapping: {len(cells)} XNAME(s) filled ({mode}), unique and valid")


def duplicate_staged_xname() -> Result:
    """Operator edit of the staged mapping: the second node gets the XNAME of the first.

    Discovery's own inventory validation rejects duplicate locations, so a duplicate XNAME can
    only reach the Orchestrator through an edit between Discovery and the Orchestrator.
    """
    path = os.path.join(orchestrator_input(), "pxe_mapping_file.csv")
    header, rows = _read_csv(path)
    named = [row for row in rows if row.get("XNAME")]
    if len(named) < 2:
        return _fail("need two nodes with an XNAME in the staged mapping")
    named[1]["XNAME"] = named[0]["XNAME"]
    _write_csv(path, header, rows)
    return _ok(f"staged mapping edited: {named[1]['SERVICE_TAG']} now has {named[0]['XNAME']} "
               f"like {named[0]['SERVICE_TAG']}")


def rebaseline_orchestrator() -> Result:
    """Make the current Orchestrator files the ones a stage restores (after a registration).

    Once nodes are registered, the staged mapping, the precheck's temp mapping and the
    functional-group config describe what SMD holds; restoring the copies made before the
    registration would leave the Orchestrator's own verification comparing SMD with stale files.
    """
    done = []
    for path in (os.path.join(orchestrator_input(), "pxe_mapping_file.csv"), temp_mapping(),
                 functional_groups_config()):
        if os.path.isfile(path):
            shutil.copy2(path, path + ORIG)
            done.append(os.path.basename(path))
    return _ok(f"restore point moved to the registered state: {', '.join(done)}")


def snapshot_staged() -> Result:
    """Remember the checksum of the staged mapping (before the validation)."""
    path = os.path.join(orchestrator_input(), "pxe_mapping_file.csv")
    SERVER_STATE["staged"] = (path, _sha256(path))
    os.makedirs(os.path.join(MODULE_ROOT, "reports"), exist_ok=True)
    with open(os.path.join(MODULE_ROOT, "reports", ".dms_staged"), "w", encoding="utf-8") as stream:
        stream.write(f"{path}\n{SERVER_STATE['staged'][1]}\n")
    return _ok(f"staged mapping sha256 {SERVER_STATE['staged'][1][:12]}")


def assert_staged_unchanged() -> Result:
    """The staged mapping is byte-identical to the snapshot (not modified on rejection)."""
    try:
        with open(os.path.join(MODULE_ROOT, "reports", ".dms_staged"), "r",
                  encoding="utf-8") as stream:
            path, expected = stream.read().split()
        actual = _sha256(path)
    except (OSError, ValueError) as exc:
        return _fail(f"no snapshot to compare: {exc}")
    return _ok("staged mapping unchanged") if actual == expected else _fail(
        "the staged mapping was modified by the validation")


# --------------------------------------------------------------------- preflight (section 1.4)
def _build_commit() -> str:
    """Commit of the checkout under test ("unknown" when git cannot tell)."""
    root = os.path.abspath(os.path.join(MODULE_ROOT, "..", ".."))
    try:
        return subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], check=True,
                              capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def record_build() -> Result:
    """Record the commit of the build under test (evidence) and refuse a dirty source of XNAME."""
    root = os.path.abspath(os.path.join(MODULE_ROOT, "..", ".."))
    try:
        commit = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], check=True,
                                capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return _fail(f"cannot read the build commit: {exc}")
    module = os.path.join(root, "src", "orchestrator", "plugins", "modules",
                          "generate_xname_in_mapping_file.py")
    if not os.path.isfile(module):
        return _fail("the build has no Orchestrator XNAME module (dell/omnia#6049)")
    SERVER_STATE["build"] = commit
    return _ok(f"build under test: {commit}")


def _ansible_env(domain: str) -> Dict[str, str]:
    """Environment that lets ansible find the modules and module_utils of ``domain``."""
    root = os.path.abspath(os.path.join(MODULE_ROOT, "..", "..", "src", domain, "plugins"))
    return {**os.environ, "ANSIBLE_LIBRARY": os.path.join(root, "modules"),
            "ANSIBLE_MODULE_UTILS": os.path.join(root, "module_utils"),
            "ANSIBLE_LOCALHOST_WARNING": "False", "ANSIBLE_INVENTORY_UNPARSED_WARNING": "False"}


def _ansible_bin(name: str) -> str:
    return os.path.join(_env().get("OMNIA_VENV", "/opt/omnia/venv"), "bin", name)


def _run_xname_module(rows: List[Dict[str, str]]) -> Tuple[bool, str, List[Dict[str, str]]]:
    """Run the Orchestrator's own XNAME module on a synthetic mapping; return (ok, msg, rows)."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "mapping.csv")
        _write_csv(path, list(CANONICAL_PREFIX) + ["XNAME"], rows)
        done = subprocess.run(
            [_ansible_bin("ansible"), "localhost", "-m", "generate_xname_in_mapping_file", "-a",
             f"mapping_file_path={path}"], capture_output=True, text=True, timeout=300,
            check=False, env=_ansible_env("orchestrator"))
        out = done.stdout + done.stderr
        return done.returncode == 0, out[-400:], (_read_csv(path)[1] if done.returncode == 0
                                                  else [])


def _synthetic(count: int, xnames: Optional[List[str]] = None) -> List[Dict[str, str]]:
    rows = []
    for index in range(count):
        rows.append({"FUNCTIONAL_GROUP_NAME": "slurm_node_rhel_10_2_x86_64", "GROUP_NAME": "g1",
                     "SERVICE_TAG": f"T{index:05d}", "PARENT_SERVICE_TAG": "",
                     "HOSTNAME": f"nid{index + 1:03d}",
                     "ADMIN_MAC": f"aa:00:00:00:{index // 256:02x}:{index % 256:02x}",
                     "ADMIN_IP": f"10.{index // 65536}.{index // 256 % 256}.{index % 256}",
                     "BMC_MAC": "", "BMC_IP": "", "IB_NIC_NAME": "", "IB_IPV4": "",
                     "IB_IPV6": "",
                     "XNAME": xnames[index] if xnames else ""})
    return rows


def preflight_xname_support() -> Result:
    """Section 1.4: the build's Orchestrator accepts a Discovery XNAME, allocates 2,000 valid
    sequential XNAMEs (chassis 0-7) and rejects a duplicate, using its own XNAME module."""
    ok, msg, _ = _run_xname_module(_synthetic(2, ["x1002c1s1b3n0", "x1002c7s255b255n0"]))
    if not ok:
        return _fail(f"the validator rejects x1002c1s1b3n0 / x1002c7s255b255n0: {msg}")
    ok, msg, rows = _run_xname_module(_synthetic(2000))
    cells = [row["XNAME"] for row in rows]
    if not ok or len(set(cells)) != 2000 or not all(_valid_xname(cell) for cell in cells):
        return _fail(f"2,000 sequential XNAMEs are not valid and unique: {msg}")
    if not 0 <= int(XNAME_RE.match(cells[800]).group(2)) <= 7:
        return _fail(f"the 801st sequential XNAME {cells[800]} has a chassis outside 0-7")
    ok, msg, _ = _run_xname_module(_synthetic(2, ["x1002c1s1b3n0", "x1002c1s1b3n0"]))
    if ok or "x1002c1s1b3n0" not in msg:
        return _fail(f"a duplicate XNAME was not rejected naming it: {msg}")
    return _ok("Orchestrator XNAME support: accepts x1002c1s1b3n0 and boundary XNAMEs, "
               "2,000 sequential XNAMEs valid and unique (801st: " + cells[800] + "), "
               "duplicate rejected naming the XNAME")


# ------------------------------------------------------------------------- scenario inputs
def _scope_inventory(rows: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """Keep only the ``node_service_tags`` rows without changing any node's BMC IP.

    Discovery gives each row of a GROUP_NAME the next IP of its RANGE, in row order (location
    order when ROW/RACK are present). The IP of a row is therefore its position in its group:
    the kept rows get a RANGE that starts at the first kept IP (a little longer than the rows,
    never a power of two), and the kept IPs must be consecutive. Without ``node_service_tags``
    the rows are returned unchanged.
    """
    tags = set(_config().get("node_service_tags") or ())
    if not tags:
        return rows
    seen: Dict[str, int] = {}
    kept: List[Tuple[Dict[str, str], int]] = []
    for row in rows:
        position = seen.get(row["GROUP_NAME"], 0)
        seen[row["GROUP_NAME"]] = position + 1
        if row["SERVICE_TAG"] in tags:
            kept.append((row, position))
    missing = tags - {row["SERVICE_TAG"] for row, _ in kept}
    if missing:
        raise ValueError("node_service_tags not in the lab inventory: "
                         + ", ".join(sorted(missing)))
    for group in {row["GROUP_NAME"] for row, _ in kept}:
        members = [(row, pos) for row, pos in kept if row["GROUP_NAME"] == group]
        positions = [pos for _, pos in members]
        if positions != list(range(positions[0], positions[0] + len(positions))):
            raise ValueError(f"group {group}: the kept nodes do not hold consecutive IPs")
        start = members[0][0]["RANGE"].split("-")[0]
        first = int(ipaddress.ip_address(start)) + positions[0]
        # Discovery reserves the first and last address of an aligned power-of-two RANGE
        # (and a one-address RANGE has no usable host): keep a size of 3 or more, not 2^n.
        size = max(len(positions) + 1, 3)
        while size & (size - 1) == 0:
            size += 1
        last = first + size - 1
        for row, _ in members:
            row["RANGE"] = f"{ipaddress.ip_address(first)}-{ipaddress.ip_address(last)}"
    return [row for row, _ in kept]


def prepare_inventory(variant: str) -> Result:
    """Write admin_inventory.csv from the lab's own inventory (kept as .svt_orig).

    ``location``: ROW=2 RACK=9 USLOT=3.. plus one boundary row (RACK=2047, USLOT=255);
    ``no_location``: the ROW/RACK/USLOT columns removed; ``duplicates``: two rows with the same
    ROW/RACK/USLOT; ``unreachable``: every RANGE moved to 192.0.2.0/24 (TEST-NET-1);
    ``scale:<N>``: N servers
    in groups of 250 sharing one RANGE each.
    """
    path = os.path.join(input_dir(), "admin_inventory.csv")
    _backup(path)
    try:
        header, rows = _read_csv(path + ORIG)
    except OSError as exc:
        return _fail(f"cannot read the lab inventory: {exc}")
    if not variant.startswith("scale:"):
        try:
            rows = _scope_inventory(rows)
        except ValueError as exc:
            return _fail(str(exc))
    keep = [name for name in header if name not in ("ROW", "RACK", "USLOT")]
    if variant == "no_location":
        header = keep
    elif variant in ("location", "duplicates"):
        header = keep + ["ROW", "RACK", "USLOT"]
        for index, row in enumerate(rows):
            row.update(ROW="2", RACK="9", USLOT=str(3 + index))
        if variant == "location" and len(rows) > 1:
            rows[-1].update(RACK="2047", USLOT="255")
        if variant == "duplicates":
            if len(rows) > 1:
                rows[1].update(ROW=rows[0]["ROW"], RACK=rows[0]["RACK"], USLOT=rows[0]["USLOT"])
    elif variant.startswith("scale:"):
        total = int(variant.split(":")[1])
        header = keep
        rows = [{"SERVICE_TAG": f"S{index:05d}", "GROUP_NAME": f"SU{index // 250}",
                 "FUNCTIONAL_GROUP_NAME": "slurm_node_rhel_10_2_x86_64",
                 "RANGE": f"10.{100 + index // 250 // 250}.{index // 250 % 250}.1-"
                          f"10.{100 + index // 250 // 250}.{index // 250 % 250}.250"}
                for index in range(total)]
    elif variant == "unreachable":
        for index, row in enumerate(rows):
            row["RANGE"] = f"192.0.2.{10 + 10 * index}-192.0.2.{19 + 10 * index}"
    else:
        return _fail(f"unknown inventory variant {variant!r}")
    _write_csv(path, header, [{name: row.get(name, "") for name in header} for row in rows])
    return _ok(f"admin_inventory.csv: variant {variant}, {len(rows)} row(s), columns {header}")


def restore_inventory() -> Result:
    """Put back everything a stage of this theme changed in the lab (idempotent).

    The Discovery inputs (admin inventory, discovery_config), the Discovery suite's
    test_config.yml, the Orchestrator's staged pxe_mapping_file.csv and what the precheck
    generates from it (the temp mapping and the functional-group config, both read by the
    Orchestrator's provision verification), each from the copy
    ``<file>.svt_orig`` made before the first change.
    """
    paths = [os.path.join(input_dir(), "admin_inventory.csv"),
             os.path.join(input_dir(), "discovery_config.yml"),
             os.path.join(TEST_ROOT, "discovery", "test_config.yml"),
             os.path.join(orchestrator_input(), "pxe_mapping_file.csv"), temp_mapping(),
             functional_groups_config()]
    done = [os.path.basename(path) for path in paths if _restore(path)]
    return _ok(f"restored: {', '.join(done) or 'nothing to restore'}")


def break_config(mechanism: str) -> Result:
    """Make ``mechanism`` fail: its console address is moved to 192.0.2.1 (unreachable)."""
    if mechanism not in ("ome", "omrs"):
        return prepare_inventory("unreachable")
    path = os.path.join(input_dir(), "discovery_config.yml")
    _backup(path)
    with open(path + ORIG, "r", encoding="utf-8") as stream:
        text = stream.read()
    text = re.sub(rf"(?m)^{mechanism}_ip:.*$", f'{mechanism}_ip: "192.0.2.1"', text)
    with open(path, "w", encoding="utf-8") as stream:
        stream.write(text)
    return _ok(f"{mechanism}_ip set to 192.0.2.1 (unreachable)")


def use_previous_release() -> Result:
    """Install the previous-release (OME-only) discovery_config.yml and credential file."""
    source = str(_config().get("previous_release_dir") or "")
    needed = ("discovery_config.yml", "discovery_credentials.yml", ".discovery_credentials_key")
    if not source or not all(os.path.isfile(os.path.join(source, name)) for name in needed):
        return _fail(f"previous_release_dir lacks {', '.join(needed)}")
    with open(os.path.join(source, "discovery_config.yml"), "r", encoding="utf-8") as stream:
        config = yaml.safe_load(stream) or {}
    if "discovery_mechanism" in config or "omrs_ip" in config:
        return _fail("the previous-release discovery_config.yml must hold only ome_ip")
    for name in needed:
        target = os.path.join(input_dir(), name)
        _backup(target)
        shutil.copy2(os.path.join(source, name), target)
    return _ok(f"previous-release inputs installed from {source}")


def restore_previous_release() -> Result:
    """Put the lab's Discovery inputs back after the previous-release scenario."""
    names = ("discovery_config.yml", "discovery_credentials.yml", ".discovery_credentials_key")
    done = [name for name in names if _restore(os.path.join(input_dir(), name))]
    return _ok(f"restored: {', '.join(done) or 'nothing to restore'}")


# ------------------------------------------------------------------------ scale and evidence
def report_scaling() -> Result:
    """Time the Discovery report generator at 500 and 2,000 servers (NFR-1: no serial step).

    Uses the product module on a synthetic server list ("simulator" evidence); the 2,000-node
    time must be under 4x the 500-node time.
    """
    times: Dict[int, float] = {}
    playbook = ("- hosts: localhost\n  gather_facts: false\n  tasks:\n"
                "    - generate_discovery_report:\n        servers: \"{{ servers }}\"\n"
                "        output_file: \"{{ out }}\"\n")
    for count in (500, 2000):
        servers = [{"service_tag": f"T{i:05d}", "bmc_ip": f"10.1.{i // 250}.{i % 250 + 1}",
                    "bmc_mac": "aa:aa:aa:aa:aa:aa", "admin_mac": "bb:bb:bb:bb:bb:bb",
                    "nics": []} for i in range(count)]
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "vars.json"), "w", encoding="utf-8") as stream:
                json.dump({"servers": servers, "out": os.path.join(folder, "r.csv")}, stream)
            with open(os.path.join(folder, "pb.yml"), "w", encoding="utf-8") as stream:
                stream.write(playbook)
            started = time.monotonic()
            done = subprocess.run([_ansible_bin("ansible-playbook"), "-i", "localhost,", "-c",
                                   "local", os.path.join(folder, "pb.yml"), "-e",
                                   f"@{os.path.join(folder, 'vars.json')}"],
                                  capture_output=True, text=True, timeout=900, check=False,
                                  env=_ansible_env("discovery"))
            times[count] = time.monotonic() - started
        if done.returncode != 0:
            return _fail(f"report generation failed at {count} servers: {done.stdout[-300:]}")
    text = f"report generation: 500 servers {times[500]:.2f}s, 2000 servers {times[2000]:.2f}s"
    return _ok(text + " (simulator evidence)") if times[2000] < 4 * times[500] else _fail(
        text + ": not under 4x")


def check_bounded_concurrency() -> Result:
    """Magellan collection uses a bounded worker pool (a constant max_workers)."""
    root = os.path.abspath(os.path.join(MODULE_ROOT, "..", ".."))
    path = os.path.join(root, "src", "discovery", "plugins", "modules", "magellan_inventory.py")
    with open(path, "r", encoding="utf-8") as stream:
        found = re.findall(r"ThreadPoolExecutor\(max_workers=(\w+)\)", stream.read())
    if not found or not all(value.isdigit() and 1 <= int(value) <= 200 for value in found):
        return _fail(f"worker pool is not a bounded constant: {found}")
    return _ok(f"bounded worker pool: max_workers={', '.join(found)} (no unbounded parallelism)")


def evidence_gate(mechanism: str) -> Result:
    """Only a real appliance counts: a mock is recorded as not evidenced (plan section 5.2)."""
    source = str(_config().get(f"{mechanism}_evidence") or "real")
    if source == "mock":
        return _skip(f"not evidenced: a mock {mechanism.upper()} does not count for this case")
    return _ok(f"evidence source for {mechanism}: {source}")


def collect_evidence(label: str) -> Result:
    """Copy the artifacts of a case into <run folder>/evidence/<label>/ (section 5.2)."""
    from .stage_func import load_run, run_dir  # pylint: disable=import-outside-toplevel
    run = load_run()
    folder = os.path.join(run_dir(run.get("run_id", "svt")), "evidence", label)
    os.makedirs(folder, exist_ok=True)
    copied = []
    sources = [(os.path.join(output_dir(), "discovery_status.yml"), "discovery_status.yml"),
               (temp_mapping(), "orchestrator_temp_mapping.csv"),
               (os.path.join(orchestrator_input(), "pxe_mapping_file.csv"), "staged_mapping.csv")]
    try:
        sources.append((_latest_mapping(), os.path.basename(_latest_mapping())))
    except ValueError:
        pass
    sources += [(path, os.path.basename(path)) for path in glob.glob(os.path.join(
        _data("orchestrator"), "log", _project(), "orchestrator_validation_*.log"))]
    for source, name in sources:
        if os.path.isfile(source):
            shutil.copy2(source, os.path.join(folder, name))
            copied.append(name)
    config = _config()
    with open(os.path.join(folder, "evidence.txt"), "w", encoding="utf-8") as stream:
        stream.write(f"build: {_build_commit()}\n"
                     f"collected: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\n"
                     + "".join(f"{name}_evidence: {config.get(f'{name}_evidence')}\n"
                               for name in ("ome", "omrs", "idrac")))
    return _ok(f"evidence {label}: {', '.join(copied)} -> {folder}") if copied else _fail(
        f"no artifact to collect for {label}")


def check_contract(outcome: str, *labels: str) -> Result:
    """The collected status files of ``labels`` have the same keys (status contract)."""
    from .stage_func import load_run, run_dir  # pylint: disable=import-outside-toplevel
    run = load_run()
    folder = os.path.join(run_dir(run.get("run_id", "svt")), "evidence")
    keys: Dict[str, Tuple[str, ...]] = {}
    for label in labels:
        path = os.path.join(folder, label, "discovery_status.yml")
        try:
            with open(path, "r", encoding="utf-8") as stream:
                keys[label] = tuple(sorted((yaml.safe_load(stream) or {})))
        except (OSError, yaml.YAMLError) as exc:
            return _fail(f"no {outcome} status for {label}: {exc}")
    if len(set(keys.values())) != 1:
        return _fail(f"status keys differ across mechanisms: {keys}")
    return _ok(f"identical {outcome} status contract for {', '.join(labels)}: "
               f"{list(next(iter(keys.values())))}")


ACTIONS: Dict[str, Callable[..., Result]] = {
    "disc_record_build": record_build,
    "disc_preflight_xname": preflight_xname_support,
    "disc_check_header": check_header,
    "disc_check_rows": check_rows,
    "disc_check_status": check_status,
    "disc_check_no_secrets": check_no_secrets,
    "disc_check_xname": check_xname,
    "orch_check_filled": check_filled,
    "orch_duplicate_staged_xname": duplicate_staged_xname,
    "orch_rebaseline": rebaseline_orchestrator,
    "orch_snapshot_staged": snapshot_staged,
    "orch_assert_staged_unchanged": assert_staged_unchanged,
    "disc_prepare_inventory": prepare_inventory,
    "disc_break_config": break_config,
    "disc_restore_inputs": restore_inventory,
    "disc_use_previous_release": use_previous_release,
    "disc_restore_previous_release": restore_previous_release,
    "svt_assert_duration": assert_duration,
    "svt_assert_no_prompt": assert_no_prompt,
    "disc_report_scaling": report_scaling,
    "disc_check_bounded_concurrency": check_bounded_concurrency,
    "svt_evidence_gate": evidence_gate,
    "svt_collect_evidence": collect_evidence,
    "svt_check_contract": check_contract,
}
