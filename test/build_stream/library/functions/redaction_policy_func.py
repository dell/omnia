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

"""Configurable redaction policy of the deployed BuildStream (ER-BSM-003 FR-3.3, AC-010).

The Tier 1 and Tier 2 rules come from ``core/logs/redaction_baseline.yml``
plus the validated ``redaction`` section of ``build_stream_config.yml``. Each
check runs a small Python probe inside the running ``omnia_build_stream``
container, so the code under test is the code the API and the audit logs use.
Probes only use synthetic values, write nothing outside a temporary
directory and print one ``FVT_RESULT=<json>`` line; no probe prints a secret.
"""

import json
from typing import Any, Callable, Dict, List, Optional

from .execute_probe_func import run_cmd
from .log_query_func import add_check, finish, new_result
from ..vars.execute_vars import BSM_CONTAINER, BSM_PLAYBOOK_WATCHER_SERVICE

Emit = Callable[[str], None]

RESULT_PREFIX = "FVT_RESULT="
BSM_SERVICE = "omnia_build_stream.service"
JOURNAL_LINES = 2000
POLICY_ERROR_MARKER = "RedactionPolicyError"
MAX_ERROR_TEXT = 300

BASELINE_SCHEMA_VERSION = 1
BASELINE_SECRET_IDS = ("gitlab-token", "jwt", "bearer", "url-credentials")
BASELINE_IDENTIFIER_IDS = ("ipv4", "ipv6", "email")
# Built in next to the baseline file: the private-key block and the key = value rule.
BUILT_IN_SECRET_RULES = 2

PASSWORD_MARKER = "password=***REDACTED***"  # gitleaks:allow

# Synthetic values (RFC 5737 / example domains); none is a real credential.
_JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJmdnQifQ.c2lnbmF0dXJlZnZ0"  # gitleaks:allow
_GITLAB_TOKEN = "glpat-fvtpolicy0001"  # gitleaks:allow
_PASSWORD = "hunter2-fvt"  # gitleaks:allow
_API_KEY = "abcd-fvt-1234"  # gitleaks:allow
_URL_PASSWORD = "fvt-pass-1"  # gitleaks:allow
_URL = "https://svc:{}@git.example.com/r.git"
PROBE_LINES = (
    ("password", f"password={_PASSWORD}", (_PASSWORD,), PASSWORD_MARKER),
    ("api_key", f"api_key: {_API_KEY}", (_API_KEY,), "api_key: ***REDACTED***"),
    ("gitlab-token", f"token {_GITLAB_TOKEN}", (_GITLAB_TOKEN,), "***REDACTED***"),
    ("jwt", f"jwt {_JWT}", (_JWT,), "jwt ***REDACTED***"),
    ("bearer", f"Authorization: Bearer {_JWT}", (_JWT,), "Bearer ***REDACTED***"),
    ("url-credentials", _URL.format(_URL_PASSWORD), (_URL_PASSWORD,),
     _URL.format("***REDACTED***")),
    ("ipv4", "host 192.0.2.10 up", ("192.0.2.10",), "<REDACTED_IP>"),
    ("email", "mail ops@example.com sent", ("ops@example.com",), "<REDACTED_EMAIL>"),
)

# Probes run by ``python3 -c`` in the container (cwd = the BuildStream app directory).
_PROBE_HEADER = (
    "import json, tempfile\n"
    "from pathlib import Path\n"
    "import yaml\n"
    "from core.logs.redaction import RedactionService, RedactionTier\n"
    "from core.logs import redaction_policy as rp\n"
    f"PREFIX = {RESULT_PREFIX!r}\n"
    "def emit(data):\n"
    "    print(PREFIX + json.dumps(data))\n"
    f"PROBES = {[line for _, line, _, _ in PROBE_LINES]!r}\n"
)

BASELINE_PROBE = _PROBE_HEADER + (
    "data = yaml.safe_load(rp.BASELINE_POLICY_PATH.read_text(encoding='utf-8'))\n"
    "loaded = rp.load_baseline()\n"
    "emit({'path': str(rp.BASELINE_POLICY_PATH),\n"
    "      'schema_version': data['schema_version'],\n"
    "      'key_names': len(data['secret_key_names']),\n"
    "      'secret_ids': [item['id'] for item in data['secret_patterns']],\n"
    "      'identifier_ids': [item['id'] for item in data['identifier_patterns']],\n"
    "      'secret_rules': len(loaded.secret_rules),\n"
    "      'identifier_rules': len(loaded.identifier_rules)})\n"
)

LIVE_POLICY_PROBE = _PROBE_HEADER + (
    "from orchestrator.cleanup.retention_config import build_stream_config_path\n"
    "config = build_stream_config_path()\n"
    "policy = rp.load_policy(config)\n"
    "baseline = rp.load_baseline()\n"
    "section = {}\n"
    "if config.is_file():\n"
    "    document = yaml.safe_load(config.read_text(encoding='utf-8')) or {}\n"
    "    section = document.get('redaction') or {}\n"
    "patterns = section.get('additional_secret_patterns')\n"
    "names = [name for name in section.get('additional_secret_key_names') or []\n"
    "         if isinstance(name, str)]\n"
    "service = RedactionService(policy.secret_rules, policy.identifier_rules)\n"
    "emit({'config': str(config), 'config_exists': config.is_file(),\n"
    "      'operator_errors': policy.operator_errors,\n"
    "      'configured_patterns': len(patterns) if isinstance(patterns, list) else 0,\n"
    "      'extra_rules': len(policy.secret_rules) - len(baseline.secret_rules),\n"
    "      'probes': [service.redact(line, RedactionTier.FULL) for line in PROBES],\n"
    "      'key_name_probes': {name: service.redact(name + ': fvt-value-77',\n"
    "                                               RedactionTier.FULL) for name in names}})\n"
)

ADDITIONS_PROBE = _PROBE_HEADER + (
    "with tempfile.TemporaryDirectory() as tmp:\n"
    "    path = Path(tmp) / 'build_stream_config.yml'\n"
    "    path.write_text(yaml.safe_dump({'redaction': {\n"
    "        'additional_secret_key_names': ['vault_pass', 'bad name'],\n"
    "        'additional_secret_patterns': [\n"
    "            {'id': 'acme-token', 'pattern': 'acme-[A-Za-z0-9]{16}'},\n"
    "            {'id': 'gitlab-token', 'pattern': 'Zq9Reserved[0-9]{4}'},\n"
    "            {'id': 'zq-unbounded', 'pattern': 'Zq9Unbounded.*'}]}}), encoding='utf-8')\n"
    "    policy = rp.load_policy(path)\n"
    "service = RedactionService(policy.secret_rules, policy.identifier_rules)\n"
    f"line = 'vault_pass: s3cret-fvt acme-0123456789abcdef password={_PASSWORD} "
    "Zq9Reserved1234'\n"
    "emit({'errors': policy.operator_errors,\n"
    "      'redacted': service.redact(line, RedactionTier.SECRETS_ONLY)})\n"
)

FAIL_CLOSED_PROBE = _PROBE_HEADER + (
    "def outcome(call):\n"
    "    try:\n"
    "        call()\n"
    "    except rp.RedactionPolicyError as exc:\n"
    "        return 'RedactionPolicyError'\n"
    "    return 'loaded'\n"
    "with tempfile.TemporaryDirectory() as tmp:\n"
    "    shipped = yaml.safe_load(rp.BASELINE_POLICY_PATH.read_text(encoding='utf-8'))\n"
    "    control = Path(tmp) / 'control.yml'\n"
    "    control.write_text(yaml.safe_dump(shipped), encoding='utf-8')\n"
    "    broken = Path(tmp) / 'baseline.yml'\n"
    "    broken.write_text(yaml.safe_dump({**shipped, 'schema_version': 2}), encoding='utf-8')\n"
    "    garbage = Path(tmp) / 'garbage.yml'\n"
    "    garbage.write_text('schema_version: [unclosed\\n', encoding='utf-8')\n"
    "    states = {'unsupported schema_version': outcome(lambda: rp.load_policy(None, broken)),\n"
    "              'not valid YAML': outcome(lambda: rp.load_baseline(garbage)),\n"
    "              'missing file': outcome(lambda: rp.load_baseline(Path(tmp) / 'absent.yml'))}\n"
    "    control_state = outcome(lambda: rp.load_baseline(control))\n"
    "vectors = {'(?:a|aa){1,40}b': rp.check_pattern_safety('(?:a|aa){1,40}b'),\n"
    "           '\\\\d{1,200}\\\\d{1,200}x':\n"
    "           rp.check_pattern_safety('\\\\d{1,200}\\\\d{1,200}x'),\n"
    "           'a*': rp.check_pattern_safety('a*'),\n"
    "           '(a)\\\\1': rp.check_pattern_safety('(a)\\\\1'),\n"
    "           '(?:a{1,3}){2,5}': rp.check_pattern_safety('(?:a{1,3}){2,5}'),\n"
    "           '(?=a)': rp.check_pattern_safety('(?=a)'),\n"
    "           'REDACTED': rp.check_pattern_safety('REDACTED'),\n"
    "           '': rp.check_pattern_safety(''),\n"
    "           'acme-[A-Za-z0-9]{16}': rp.check_pattern_safety('acme-[A-Za-z0-9]{16}')}\n"
    "emit({'baseline_states': states, 'control': control_state, 'vectors': vectors})\n"
)

AUDIT_PROBE = _PROBE_HEADER + (
    "import logging\n"
    "from api import logging_utils as lu\n"
    "job = 'fvt-redaction-policy'\n"
    f"message = 'key password={_PASSWORD} bearer JWT_VALUE from 192.0.2.10 "
    "by ops@example.com'\n"
    "with tempfile.TemporaryDirectory() as tmp:\n"
    "    lu._LOG_BASE = Path(tmp)\n"
    "    lu._event_logger = None\n"
    "    lu.create_job_log_file(job)\n"
    "    lu.log_secure_info('info', message, job_id=job)\n"
    f"    lu.log_auth_info('info', 'client password={_PASSWORD} from 192.0.2.10')\n"
    "    lu.remove_job_logger(job)\n"
    "    events = logging.getLogger('build_stream.events')\n"
    "    for handler in list(events.handlers):\n"
    "        handler.close()\n"
    "        events.removeHandler(handler)\n"
    "    job_text = (Path(tmp) / job / (job + '.log')).read_text(encoding='utf-8')\n"
    "    event_text = (Path(tmp) / 'events.log').read_text(encoding='utf-8')\n"
    "emit({'job_log': job_text, 'events_log': event_text})\n"
).replace("JWT_VALUE", _JWT)


def run_probe(host: Any, code: str) -> Dict[str, Any]:
    """Run a probe in the BuildStream container and return its JSON result.

    Returns:
        Dict with keys: ok, data (the probe result), error.
    """
    result = run_cmd(host, "container_python", container=BSM_CONTAINER, code=code)
    for line in result.stdout.splitlines():
        if line.startswith(RESULT_PREFIX):
            try:
                return {"ok": True, "data": json.loads(line[len(RESULT_PREFIX):]), "error": ""}
            except ValueError:
                break
    detail = (result.stderr.strip().splitlines() or ["no output"])[-1][:MAX_ERROR_TEXT]
    return {"ok": False, "data": {}, "error": f"probe failed (rc={result.rc}): {detail}"}


def _probe_or_fail(host: Any, result: Dict[str, Any], code: str,
                   label: str) -> Optional[Dict[str, Any]]:
    """Run ``code``; record a failed check and return None when it did not report."""
    probe = run_probe(host, code)
    if not add_check(result, probe["ok"], label, "reported" if probe["ok"] else probe["error"]):
        return None
    return probe["data"]


def _check_probes(result: Dict[str, Any], outputs: List[str]) -> None:
    """Check each baseline probe line: no secret fragment left, expected marker present."""
    for (name, _line, fragments, expected), output in zip(PROBE_LINES, outputs):
        leaked = [fragment for fragment in fragments if fragment in output]
        add_check(result, not leaked and expected in output, f"{name} redacted",
                  output if not leaked else "a secret fragment is still present",
                  f"{name}: a secret fragment is still present" if leaked
                  else f"{name}: output {output!r} lacks the expected marker {expected!r}")


def verify_baseline_shipped(host: Any, settings: Dict[str, Any], emit: Emit) -> Dict[str, Any]:
    """The baseline file is deployed and loads with the documented rules."""
    del settings
    result = new_result()
    emit("loading core/logs/redaction_baseline.yml in the BuildStream container")
    data = _probe_or_fail(host, result, BASELINE_PROBE, "Baseline policy loads")
    if data is None:
        return finish(result)
    add_check(result, data["schema_version"] == BASELINE_SCHEMA_VERSION, "schema_version",
              data["schema_version"], f"schema_version is {data['schema_version']}, "
              f"expected {BASELINE_SCHEMA_VERSION}")
    missing = [rule for rule in BASELINE_SECRET_IDS if rule not in data["secret_ids"]]
    add_check(result, not missing, "Tier 1 baseline rules", ", ".join(data["secret_ids"]),
              f"baseline secret rules missing: {', '.join(missing)}")
    missing = [rule for rule in BASELINE_IDENTIFIER_IDS if rule not in data["identifier_ids"]]
    add_check(result, not missing, "Tier 2 baseline rules", ", ".join(data["identifier_ids"]),
              f"baseline identifier rules missing: {', '.join(missing)}")
    expected = len(data["secret_ids"]) + BUILT_IN_SECRET_RULES
    add_check(result, data["secret_rules"] == expected, "Loaded Tier 1 rules",
              f"{data['secret_rules']} (baseline + private key + key=value)",
              f"{data['secret_rules']} Tier 1 rules loaded, expected {expected}")
    add_check(result, data["identifier_rules"] == len(data["identifier_ids"]),
              "Loaded Tier 2 rules", data["identifier_rules"],
              f"{data['identifier_rules']} Tier 2 rules loaded for "
              f"{len(data['identifier_ids'])} baseline entries")
    add_check(result, data["key_names"] > 0, "Baseline secret key names", data["key_names"],
              "the baseline lists no secret key names")
    return finish(result)


def verify_services_use_policy(host: Any, settings: Dict[str, Any],
                               emit: Emit) -> Dict[str, Any]:
    """The API and the watcher run, and neither reports a policy failure."""
    del settings
    result = new_result()
    for unit in (BSM_SERVICE, BSM_PLAYBOOK_WATCHER_SERVICE):
        emit(f"checking {unit}")
        state = run_cmd(host, "systemctl_is_active", unit=unit).stdout.strip() or "unknown"
        add_check(result, state == "active", f"{unit} active", state,
                  f"{unit} is {state}: a broken redaction baseline stops it at start")
        journal = run_cmd(host, "journal_tail", unit=unit, lines=JOURNAL_LINES)
        if not add_check(result, journal.rc == 0, f"{unit} journal", f"last {JOURNAL_LINES} lines",
                         f"{unit}: cannot read the journal (rc={journal.rc})"):
            continue
        hits = [line for line in journal.stdout.splitlines() if POLICY_ERROR_MARKER in line]
        add_check(result, not hits, f"{unit} policy errors", f"{len(hits)} {POLICY_ERROR_MARKER}",
                  f"{unit}: {len(hits)} {POLICY_ERROR_MARKER} line(s); first: "
                  f"{(hits or [''])[0][:MAX_ERROR_TEXT]}")
    return finish(result)


def verify_live_policy(host: Any, settings: Dict[str, Any], emit: Emit) -> Dict[str, Any]:
    """The installed config builds a policy that redacts baseline data and applies additions."""
    del settings
    result = new_result()
    emit("building the policy from the installed build_stream_config.yml")
    data = _probe_or_fail(host, result, LIVE_POLICY_PROBE, "Policy builds from the install")
    if data is None:
        return finish(result)
    add_check(result, data["config_exists"], "Installed config found", data["config"],
              f"{data['config']} does not exist: the policy was built without operator "
              "additions (check OMNIA_DATA_PATH and OMNIA_PROJECT_NAME)")
    errors = data["operator_errors"]
    add_check(result, not errors, "Operator additions accepted",
              data["config"] if not errors else "; ".join(errors),
              "the redaction section of build_stream_config.yml has rejected entries (rule "
              f"ids and reasons only): {'; '.join(errors)}")
    _check_probes(result, data["probes"])
    for name, output in sorted(data["key_name_probes"].items()):
        redacted = "fvt-value-77" not in output and "***REDACTED***" in output
        add_check(result, redacted, f"additional key name {name}",
                  output if redacted else "value not redacted",
                  f"additional_secret_key_names entry {name} does not redact its value")
    rejected = sum(error.startswith("additional_secret_patterns") for error in errors)
    expected = data["configured_patterns"] - rejected
    add_check(result, data["extra_rules"] == expected, "Additional pattern rules",
              f"{data['extra_rules']} of {data['configured_patterns']} configured entries loaded"
              f" ({rejected} rejected)",
              f"{data['extra_rules']} extra rules loaded, expected {expected} "
              f"({data['configured_patterns']} configured, {rejected} rejected)")
    return finish(result)


def verify_invalid_additions_isolated(host: Any, settings: Dict[str, Any],
                                      emit: Emit) -> Dict[str, Any]:
    """Invalid operator entries are skipped and reported; valid ones and baseline still apply."""
    del settings
    result = new_result()
    emit("loading a temporary config with one valid and three invalid additions")
    data = _probe_or_fail(host, result, ADDITIONS_PROBE, "Temporary policy loads")
    if data is None:
        return finish(result)
    errors = data["errors"]
    add_check(result, len(errors) == 3, "Rejected entries", f"{len(errors)} reported",
              f"{len(errors)} operator errors, expected 3: {'; '.join(errors)}")
    for rule_id in ("gitlab-token", "zq-unbounded"):
        add_check(result, any(rule_id in error for error in errors), f"{rule_id} reported",
                  "named by its id", f"no operator error names {rule_id}")
    add_check(result, any("additional_secret_key_names[1]" in error for error in errors),
              "Invalid key name reported", "named by its index",
              "no operator error names additional_secret_key_names[1]")
    leaked = [word for word in ("Zq9Reserved", "Zq9Unbounded") if any(word in e for e in errors)]
    add_check(result, not leaked, "Errors hide pattern text", "ids and reasons only",
              f"operator errors repeat pattern text: {', '.join(leaked)}")
    expected = f"vault_pass: ***REDACTED*** ***REDACTED*** {PASSWORD_MARKER} Zq9Reserved1234"
    add_check(result, data["redacted"] == expected, "Valid additions and baseline apply",
              data["redacted"] if data["redacted"] == expected else "redacted line differs",
              "the redacted line differs from the expected one (output withheld: it may hold "
              "an unredacted synthetic value)")
    return finish(result)


def verify_fail_closed(host: Any, settings: Dict[str, Any], emit: Emit) -> Dict[str, Any]:
    """A bad baseline stops the load; unsafe operator patterns are refused with their reason."""
    del settings
    result = new_result()
    emit("loading broken baselines and checking unsafe pattern vectors")
    data = _probe_or_fail(host, result, FAIL_CLOSED_PROBE, "Fail-closed probe")
    if data is None:
        return finish(result)
    add_check(result, data["control"] == "loaded", "Unmodified baseline copy", data["control"],
              "a copy of the shipped baseline did not load, so the schema_version case proves "
              "nothing")
    for case, state in data["baseline_states"].items():
        add_check(result, state == "RedactionPolicyError", f"Baseline {case}", state,
                  f"a baseline with {case} loaded instead of raising RedactionPolicyError")
    expected = {
        "(?:a|aa){1,40}b": "quantified-alternation",
        "\\d{1,200}\\d{1,200}x": "too-complex",
        "a*": "unbounded-quantifier",
        "(a)\\1": "group-reference",
        "(?:a{1,3}){2,5}": "nested-quantifier",
        "(?=a)": "matches-empty",
        "REDACTED": "matches-marker",
        "": "empty",
        "acme-[A-Za-z0-9]{16}": None,
    }
    for pattern, reason in expected.items():
        found = data["vectors"].get(pattern)
        add_check(result, found == reason, f"Pattern {pattern or '<empty>'}",
                  found or "accepted", f"pattern {pattern!r} gave {found!r}, expected {reason!r}")
    return finish(result)


def verify_audit_logs_use_policy(host: Any, settings: Dict[str, Any],
                                 emit: Emit) -> Dict[str, Any]:
    """Job and event audit logs are redacted with the shared policy (temporary directory)."""
    del settings
    result = new_result()
    emit("writing synthetic audit lines to a temporary log directory")
    data = _probe_or_fail(host, result, AUDIT_PROBE, "Audit log probe")
    if data is None:
        return finish(result)
    job_text, event_text = data["job_log"], data["events_log"]
    for fragment in (_PASSWORD, _JWT, "192.0.2.10", "ops@example.com"):
        shown = fragment[:6] + "..."
        add_check(result, fragment not in job_text and fragment not in event_text,
                  f"{shown} not logged", "absent from job and event logs",
                  f"audit logs still hold a synthetic value starting {shown}")
    add_check(result, PASSWORD_MARKER in job_text, "Job log secret marker", PASSWORD_MARKER,
              f"job log lacks {PASSWORD_MARKER}")
    add_check(result, "<REDACTED_IP>" in job_text and "<REDACTED_EMAIL>" in job_text,
              "Job log identifier markers", "<REDACTED_IP>, <REDACTED_EMAIL>",
              "job log lacks the Tier 2 markers")
    add_check(result, PASSWORD_MARKER in event_text, "Event log secret marker", PASSWORD_MARKER,
              f"events.log lacks {PASSWORD_MARKER}")
    add_check(result, "<REDACTED>=" not in event_text, "Key name kept in event log",
              "no '<REDACTED>=' prefix", "log_auth_info replaced the key name with <REDACTED>")
    return finish(result)
