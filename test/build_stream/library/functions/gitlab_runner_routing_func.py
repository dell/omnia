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

"""Verification of ER-BSM-005 Runner routing and the Omnia OIM Runner.

Each ``check_*`` reads state only: the input file, the setup journal and the OIM
over the Testinfra host, and the external GitLab over its REST API with verified
TLS (``external_connection``). Tokens stay in this process; results report IDs,
tags, counts and modes. ``override_input`` is the only writer: it changes the
input file for one scenario and always restores the original bytes.
"""

import base64
import contextlib
import re
import shlex
import time
import urllib.parse
from typing import Any, Dict, Iterator, List

import yaml

from .execute_probe_func import data_path, domain_input_path, run_cmd
from .gitlab_external_func import _journal
from .gitlab_mode_func import external_connection, reset_gitlab_mode_cache, resolve_gitlab_mode
from .http_func import http_json
from .probe_func import summarize_probes
from ..vars.execute_vars import (
    BSM_DOMAIN,
    CI_GLOBAL_KEYWORDS,
    OIM_RUNNER_ACCESS_LEVEL,
    OIM_RUNNER_ACCOUNT,
    OIM_RUNNER_CONFIG,
    OIM_RUNNER_CONTAINER,
    OIM_RUNNER_DESCRIPTION,
    OIM_RUNNER_FIREWALL_TABLE,
    OIM_RUNNER_HOME,
    OIM_RUNNER_JOURNAL_TYPES,
    OIM_RUNNER_NETWORK,
    OIM_RUNNER_QUADLET_ROOT,
    OIM_RUNNER_SERVER_MAJOR,
    OIM_RUNNER_SERVICE,
    PARENT_CI_FILE,
    ROOTFUL_PODMAN_SOCKET,
    ROUTED_CI_FILES,
    RUNNER_MODE_DEFAULTS,
    RUNNER_MODE_KEY,
    RUNNER_PREFLIGHT_BUDGET_SECONDS,
    RUNNER_TAGS_KEY,
    SECRET_TOKEN_PATTERN,
)

_INPUT_FILE = "build_stream_config.yml"
_PROTECTED_LEVELS = (0, 40, 60)


# =============================================================================
# INPUTS, API AND SNAPSHOT HELPERS
# =============================================================================


def routing_config(host: Any) -> Dict[str, Any]:
    """Return gitlab_mode, Runner mode, trimmed tags and BSM port of the input file."""
    resolved = resolve_gitlab_mode(host)
    config = resolved.get("config") or {}
    mode = resolved.get("mode", "")
    runner_mode = str(config.get(RUNNER_MODE_KEY) or "").strip()
    tags = [str(tag).strip() for tag in (config.get(RUNNER_TAGS_KEY) or [])]
    return {
        "mode": mode,
        "runner_mode": runner_mode or RUNNER_MODE_DEFAULTS.get(mode, ""),
        "tags": tags if mode == "external" else [],
        "bsm_address": str(config.get("build_stream_host_ip") or "").strip(),
        "bsm_port": int(config.get("build_stream_port") or 8010),
    }


def _get(connection: Dict[str, Any], path: str) -> Any:
    """GET a GitLab API path; returns the decoded data or None."""
    response = http_json(
        connection["tls"], "GET", f"{connection['api']}{path}", headers=connection["headers"]
    )
    return response["data"] if response["success"] else None


def _project_id(connection: Dict[str, Any]) -> str:
    project = _get(connection, f"/projects/{connection['project_ref']}") or {}
    return str(project.get("id", "")) if isinstance(project, dict) else ""


def _branch(connection: Dict[str, Any]) -> str:
    return urllib.parse.quote(connection["settings"].get("branch") or "main", safe="")


def owned_oim(host: Any) -> Dict[str, Any]:
    """Return the journal-owned OIM Runner IDs, runtime names and user_provided entries."""
    resources = [r for r in _journal(host)["data"].get("resources", []) if isinstance(r, dict)]
    entries = [r for r in resources if r.get("type") in OIM_RUNNER_JOURNAL_TYPES]
    return {
        "runner_ids": [str(r.get("id")) for r in entries if r["type"] == "oim_runner"],
        "runtime": [str(r.get("name")) for r in entries if r["type"] == "oim_runtime"],
        "user_provided": [r for r in resources if r.get("action") == "user_provided"],
    }


def _account(host: Any) -> Dict[str, str]:
    """Return the OIM Runner account's uid and shell ({} when absent)."""
    result = run_cmd(host, "getent_passwd", name=OIM_RUNNER_ACCOUNT)
    fields = result.stdout.strip().split(":") if result.rc == 0 else []
    return {"uid": fields[2], "shell": fields[6]} if len(fields) >= 7 else {}


def _account_podman(host: Any, uid: str, verb: str, *arguments: str) -> Any:
    return run_cmd(
        host, "account_podman", home=OIM_RUNNER_HOME, uid=uid, account=OIM_RUNNER_ACCOUNT,
        verb=verb, arguments=shlex.join(arguments),
    )


def _unit(host: Any, uid: str) -> Any:
    path = f"{OIM_RUNNER_QUADLET_ROOT}/{uid}/{OIM_RUNNER_CONTAINER}.container"
    return run_cmd(host, "cat_file", path=path)


def _egress_rule_absent(host: Any) -> bool:
    return run_cmd(host, "nft_list_table", table=OIM_RUNNER_FIREWALL_TABLE).rc != 0


def project_runners(connection: Dict[str, Any], project_id: str, query: str = "") -> List[Dict]:
    """Project Runners (first 100) for an optional query such as status=online."""
    data = _get(connection, f"/projects/{project_id}/runners?per_page=100&{query}")
    return data if isinstance(data, list) else []


def branch_head(host: Any) -> str:
    """Return the commit SHA of the project's default branch ("" when unreadable)."""
    connection = external_connection(host)
    if not connection["success"]:
        return ""
    path = f"/projects/{connection['project_ref']}/repository/branches/{_branch(connection)}"
    data = _get(connection, path) or {}
    return str((data.get("commit") or {}).get("id", "")) if isinstance(data, dict) else ""


def snapshot(host: Any) -> Dict[str, Any]:
    """Identities that an identical rerun or a refused change must keep (NFR-2.1)."""
    connection = external_connection(host)
    project_id = _project_id(connection) if connection["success"] else ""
    named = [
        r["id"] for r in project_runners(connection, project_id)
        if r.get("description") == OIM_RUNNER_DESCRIPTION
    ] if project_id else []
    return {
        "runner_ids": owned_oim(host)["runner_ids"],
        "named_runner_ids": sorted(named),
        "account": _account(host),
        "branch_head": branch_head(host),
    }


@contextlib.contextmanager
def override_input(host: Any, **changes: Any) -> Iterator[str]:
    """Apply top-level changes to build_stream_config.yml and restore the original bytes."""
    path = f"{domain_input_path(host, BSM_DOMAIN)}/{_INPUT_FILE}"
    original = run_cmd(host, "cat_file", path=path)
    if original.rc != 0:
        raise RuntimeError(f"cannot read {path}")
    document = yaml.safe_load(original.stdout) or {}
    document.update(changes)
    _write(host, path, yaml.safe_dump(document, sort_keys=False))
    reset_gitlab_mode_cache()
    try:
        yield path
    finally:
        _write(host, path, original.stdout)
        reset_gitlab_mode_cache()


def _write(host: Any, path: str, text: str) -> None:
    data = base64.b64encode(text.encode("utf-8")).decode("ascii")
    if run_cmd(host, "write_b64", data=data, path=path).rc != 0:
        raise RuntimeError(f"cannot write {path}")


def _no_connection(name: str, connection: Dict[str, Any]) -> Dict[str, Any]:
    return summarize_probes(name, [("External GitLab", connection["error"], False)])


# =============================================================================
# FUNCTIONAL CHECKS (BSM_FVT_005_*)
# =============================================================================


def check_runner_mode_selection(host: Any) -> Dict[str, Any]:
    """BSM_FVT_005_013: the resolved Runner mode decides what Omnia owns (AC-005, AC-007)."""
    policy, owned, account = routing_config(host), owned_oim(host), _account(host)
    oim = policy["runner_mode"] == "oim"
    probes = [
        ("gitlab_mode / Runner mode", f"{policy['mode']} / {policy['runner_mode'] or 'unset'}",
         policy["runner_mode"] in ("external", "oim", "gitlab_host")),
        ("Journal-owned OIM Runner", ", ".join(owned["runner_ids"]) or "none",
         bool(owned["runner_ids"]) == oim),
        ("OIM Runner account", account.get("uid", "absent"), bool(account) == oim),
    ]
    if policy["runner_mode"] == "external":
        probes.append(("Customer Runner recorded as user_provided",
                       str(len(owned["user_provided"])), bool(owned["user_provided"])))
    return summarize_probes("runner_mode_selection", probes)


def check_oim_runner_record(host: Any) -> Dict[str, Any]:
    """BSM_FVT_005_001: one online, locked, protected project Runner with exact tags."""
    connection = external_connection(host)
    if not connection["success"]:
        return _no_connection("oim_runner_record", connection)
    policy, owned = routing_config(host), owned_oim(host)
    named = [
        r for r in project_runners(connection, _project_id(connection))
        if r.get("description") == OIM_RUNNER_DESCRIPTION
    ]
    single = len(owned["runner_ids"]) == 1
    runner = _get(connection, f"/runners/{owned['runner_ids'][0]}") if single else None
    runner = runner if isinstance(runner, dict) else {}
    tags = sorted(runner.get("tag_list") or [])
    scope = f"{runner.get('runner_type')} / {runner.get('locked')}"
    return summarize_probes("oim_runner_record", [
        ("Omnia Runners in the project", str(len(named)), len(named) == 1),
        ("Journal Runner ID", ", ".join(owned["runner_ids"]) or "none",
         [str(r["id"]) for r in named] == owned["runner_ids"]),
        ("Status", str(runner.get("status")), runner.get("status") == "online"),
        ("Scope / locked", scope,
         runner.get("runner_type") == "project_type" and runner.get("locked") is True),
        ("Access level", str(runner.get("access_level")),
         runner.get("access_level") == OIM_RUNNER_ACCESS_LEVEL),
        ("Tags", ", ".join(tags) or "none", tags == sorted(policy["tags"])),
        ("Untagged jobs", "accepted" if runner.get("run_untagged") else "rejected",
         runner.get("run_untagged") is (not policy["tags"])),
    ])


def check_oim_runner_runtime(host: Any) -> Dict[str, Any]:
    """BSM_FVT_005_001 / BSM_NFT_005_008: rootless, confined OIM runtime (RTI-1 to RTI-10)."""
    account = _account(host)
    if not account:
        return summarize_probes("oim_runner_runtime", [("OIM Runner account", "absent", False)])
    uid = account["uid"]
    unit = _unit(host, uid)
    mode = run_cmd(host, "stat_owner_mode", path=OIM_RUNNER_CONFIG).stdout.strip()
    rules = run_cmd(host, "nft_list_table", table=OIM_RUNNER_FIREWALL_TABLE)
    fields = "{{.HostConfig.ReadonlyRootfs}}|{{.HostConfig.Privileged}}|{{.HostConfig.CapDrop}}"
    inspect = _account_podman(host, uid, "inspect", OIM_RUNNER_CONTAINER, "--format", fields)
    readonly, privileged, caps = (inspect.stdout.strip().split("|") + ["", "", ""])[:3]
    capabilities = _account_podman(host, uid, "top", OIM_RUNNER_CONTAINER, "capeff")
    effective_caps = [
        value.strip().lower() for value in capabilities.stdout.splitlines()[1:] if value.strip()
    ]
    caps_dropped = capabilities.rc == 0 and bool(effective_caps) and all(
        value == "none" for value in effective_caps
    )
    service = run_cmd(host, "user_unit_active", account=OIM_RUNNER_ACCOUNT, unit=OIM_RUNNER_SERVICE)
    rootful_writable = run_cmd(
        host, "account_can_write", account=OIM_RUNNER_ACCOUNT, path=ROOTFUL_PODMAN_SOCKET
    ).rc == 0
    mounted = ROOTFUL_PODMAN_SOCKET in unit.stdout
    rule_ok = rules.rc == 0 and f"skuid != {uid} accept" in rules.stdout
    return summarize_probes("oim_runner_runtime", [
        ("Account shell / uid", f"{account['shell']} / {uid}",
         account["shell"].endswith("nologin") and uid != "0"),
        ("Rootless Runner service", service.stdout.strip() or "unknown", service.rc == 0),
        ("Rootful socket not mounted", "MOUNTED" if mounted else "absent",
         unit.rc == 0 and not mounted),
        ("Rootful socket not writable by the account",
         "WRITABLE" if rootful_writable else "denied", not rootful_writable),
        ("Configuration owner|mode", mode, mode == f"{uid}|600"),
        ("Manager read-only / unprivileged / effective caps",
         f"{readonly} / {privileged} / {', '.join(effective_caps) or caps}",
         readonly == "true" and privileged == "false" and caps_dropped),
        ("Egress rule on the account UID", "present" if rule_ok else "MISSING", rule_ok),
    ])


def check_eligible_runner(host: Any) -> Dict[str, Any]:
    """BSM_FVT_005_003/005, BSM_NFT_005_001: an online Runner carries every configured tag."""
    connection = external_connection(host)
    if not connection["success"]:
        return _no_connection("eligible_runner", connection)
    tags = routing_config(host)["tags"]
    query = "status=online"
    if tags:
        query += "&tag_list=" + urllib.parse.quote(",".join(tags), safe="")
    start = time.monotonic()
    eligible = project_runners(connection, _project_id(connection), query)
    elapsed = time.monotonic() - start
    return summarize_probes("eligible_runner", [
        ("Required tags", ", ".join(tags) or "none (untagged)", True),
        ("Eligible online Runners", str(len(eligible)), bool(eligible)),
        ("Query time (s)", f"{elapsed:.1f}", elapsed < RUNNER_PREFLIGHT_BUDGET_SECONDS),
    ])


def _jobs(document: Dict[str, Any]) -> Dict[str, Dict]:
    return {
        k: v for k, v in document.items() if k not in CI_GLOBAL_KEYWORDS and isinstance(v, dict)
    }


def _ci_document(connection: Dict[str, Any], name: str) -> Any:
    path = (f"/projects/{connection['project_ref']}/repository/files/"
            f"{urllib.parse.quote(name, safe='')}/raw?ref={_branch(connection)}")
    raw = _get(connection, path)
    try:
        return yaml.safe_load(raw) if isinstance(raw, str) else None
    except yaml.YAMLError:
        return None


def check_ci_routing(host: Any) -> Dict[str, Any]:
    """BSM_FVT_005_004/005: every routed CI document carries the tags in default."""
    connection = external_connection(host)
    if not connection["success"]:
        return _no_connection("ci_routing", connection)
    tags = routing_config(host)["tags"]
    probes = []
    for name in ROUTED_CI_FILES + (PARENT_CI_FILE,):
        document = _ci_document(connection, name)
        if not isinstance(document, dict):
            probes.append((name, "missing or invalid YAML", False))
            continue
        default = document.get("default")
        default_tags = default.get("tags") if isinstance(default, dict) else None
        overrides = [job for job, body in _jobs(document).items() if "tags" in body]
        expected = list(tags) if tags and name in ROUTED_CI_FILES else None
        state = f"default tags {default_tags or 'none'}; job tags {overrides or 'none'}"
        probes.append((name, state, default_tags == expected and not overrides))
    return summarize_probes("ci_routing", probes)


def check_routed_jobs(host: Any, limit: int = 50) -> Dict[str, Any]:
    """BSM_FVT_005_002: recent jobs ran on Runners carrying every tag (OIM Runner in oim)."""
    connection = external_connection(host)
    if not connection["success"]:
        return _no_connection("routed_jobs", connection)
    policy, owned = routing_config(host), owned_oim(host)
    jobs = _get(connection, f"/projects/{connection['project_ref']}/jobs?per_page={limit}") or []
    ran = [j for j in jobs if isinstance(j, dict) and j.get("runner")]
    wrong = [
        str(j.get("id")) for j in ran
        if not set(policy["tags"]) <= set(j.get("tag_list") or [])
        or (policy["runner_mode"] == "oim"
            and str((j["runner"] or {}).get("id")) not in owned["runner_ids"])
    ]
    return summarize_probes("routed_jobs", [
        ("Recent jobs with a Runner", str(len(ran)), bool(ran)),
        ("Jobs not routed by the policy", ", ".join(wrong) or "none", not wrong),
    ])


def check_prerequisite_evidence(host: Any) -> Dict[str, Any]:
    """BSM_FVT_005_012, BSM_NFT_005_006: PAT scopes, server version and branch protection."""
    connection = external_connection(host)
    if not connection["success"]:
        return _no_connection("runner_prerequisites", connection)
    policy = routing_config(host)
    version = str((_get(connection, "/version") or {}).get("version", ""))
    scopes = sorted((_get(connection, "/personal_access_tokens/self") or {}).get("scopes", []))
    path = f"/projects/{connection['project_ref']}/protected_branches/{_branch(connection)}"
    protection = _get(connection, path)
    levels = [
        rule.get("access_level")
        for key in ("push_access_levels", "merge_access_levels")
        for rule in (protection or {}).get(key, [])
    ] if isinstance(protection, dict) else []
    major = version.split(".", 1)[0]
    allowed = (str(OIM_RUNNER_SERVER_MAJOR),) if policy["runner_mode"] == "oim" else (
        "17", "18", "19")
    return summarize_probes("runner_prerequisites", [
        ("PAT scopes", ", ".join(scopes), {"api", "write_repository"} <= set(scopes)),
        ("GitLab version", version or "unknown", major in allowed),
        ("Default branch push/merge levels", ", ".join(map(str, levels)) or "unprotected",
         bool(levels) and all(level in _PROTECTED_LEVELS for level in levels)),
    ])


def check_hosted_isolation(host: Any) -> Dict[str, Any]:
    """BSM_FVT_005_006: hosted mode owns no OIM Runner and needs no tags (AC-006)."""
    policy, account = routing_config(host), _account(host)
    return summarize_probes("hosted_isolation", [
        ("Runner mode", policy["runner_mode"], policy["runner_mode"] == "gitlab_host"),
        ("OIM Runner account", "PRESENT" if account else "absent", not account),
        ("OIM egress rule", "absent", _egress_rule_absent(host)),
    ])


def check_snapshot_unchanged(
    name: str,
    before: Dict[str, Any],
    after: Dict[str, Any],
    keys: tuple = ("runner_ids", "named_runner_ids", "account"),
) -> Dict[str, Any]:
    """Compare two snapshots on the identities an operation must preserve."""
    return summarize_probes(name, [
        (key, f"{before.get(key)} -> {after.get(key)}", before.get(key) == after.get(key))
        for key in keys
    ])


def check_oim_runner_removed(host: Any) -> Dict[str, Any]:
    """BSM_FVT_005_011: the owned local runtime and Runner record are gone (AC-007).

    Runs after cleanup, when the journal is gone: the project (if it still exists)
    must hold no Runner with the Omnia OIM Runner description.
    """
    connection = external_connection(host)
    project_id = _project_id(connection) if connection["success"] else ""
    left = [
        str(r["id"]) for r in project_runners(connection, project_id)
        if r.get("description") == OIM_RUNNER_DESCRIPTION
    ] if project_id else []
    if project_id:
        remote = ", ".join(left) or "none"
    elif connection["success"]:
        remote = "project deleted with its Runners"
    else:
        remote = f"not verified ({connection['error']})"
    account = _account(host)
    return summarize_probes("oim_runner_removed", [
        ("OIM Runner account", "PRESENT" if account else "absent", not account),
        ("OIM egress rule", "absent", _egress_rule_absent(host)),
        ("Omnia OIM Runner records in the project", remote, not left),
    ])


# =============================================================================
# NON-FUNCTIONAL CHECKS (BSM_NFT_005_*)
# =============================================================================


def check_secret_free_evidence(host: Any, extra_text: str = "") -> Dict[str, Any]:
    """BSM_NFT_005_003: no token in process arguments, journal, units or test output."""
    pattern = re.compile(SECRET_TOKEN_PATTERN)
    account = _account(host)
    surfaces = {
        "process arguments": run_cmd(host, "ps_args").stdout,
        "setup journal": _journal(host)["text"],
        "test output": extra_text,
    }
    if account:
        surfaces["Runner Quadlet"] = _unit(host, account["uid"]).stdout
    return summarize_probes("secret_free_evidence", [
        (surface, "TOKEN FOUND" if pattern.search(text or "") else "clean",
         not pattern.search(text or ""))
        for surface, text in surfaces.items()
    ])


def check_runner_data_root(host: Any) -> Dict[str, Any]:
    """BSM_NFT_005_007: journal under OMNIA_DATA_PATH, token local, images digest pinned."""
    account, journal, root = _account(host), _journal(host), data_path(host)
    unit = _unit(host, account["uid"]).stdout if account else ""
    images = re.findall(r"^Image=(\S+)", unit, re.MULTILINE)
    return summarize_probes("runner_data_root", [
        ("Setup journal", journal["path"], journal["rc"] == 0 and journal["path"].startswith(root)),
        ("Runner configuration (token) on local storage", OIM_RUNNER_CONFIG,
         not OIM_RUNNER_CONFIG.startswith(root)),
        ("Runner image pinned by digest", ", ".join(images) or "none",
         bool(images) and all("@sha256:" in image for image in images)),
    ])


def check_isolation_probes(
    host: Any, denied_ports: List[int], image: str, bsm_address: str, bsm_port: int
) -> Dict[str, Any]:
    """BSM_NFT_005_008: a confined job reaches BSM but no other OIM service port (RTI-10)."""
    account = _account(host)
    if not account or not bsm_address:
        missing = [("OIM Runner account / BSM address", "absent", False)]
        return summarize_probes("isolation_probes", missing)

    def probe(port: int) -> int:
        return run_cmd(
            host, "account_tcp_probe", home=OIM_RUNNER_HOME, uid=account["uid"],
            account=OIM_RUNNER_ACCOUNT, network=OIM_RUNNER_NETWORK, image=image,
            address=bsm_address, port=port,
        ).rc

    bsm = probe(bsm_port)
    probes = [(f"BSM port {bsm_port}", "reachable" if bsm == 0 else "BLOCKED", bsm == 0)]
    for port in denied_ports:
        code = probe(port)
        probes.append((f"OIM port {port}", "REACHABLE" if code == 0 else "refused", code != 0))
    return summarize_probes("isolation_probes", probes)


__all__ = [
    "branch_head",
    "check_ci_routing",
    "check_eligible_runner",
    "check_hosted_isolation",
    "check_isolation_probes",
    "check_oim_runner_record",
    "check_oim_runner_removed",
    "check_oim_runner_runtime",
    "check_prerequisite_evidence",
    "check_routed_jobs",
    "check_runner_data_root",
    "check_runner_mode_selection",
    "check_secret_free_evidence",
    "check_snapshot_unchanged",
    "override_input",
    "owned_oim",
    "routing_config",
    "snapshot",
]
