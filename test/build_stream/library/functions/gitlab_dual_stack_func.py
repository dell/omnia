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
Build Stream — Hosted GitLab dual-stack and external GitLab URL verification.

ER-BSM-006 FR-3.1, FR-3.2 and FR-5.1 (TC-FVT-006, TC-FVT-007, TC-FVT-008,
TC-FVT-012). The checks work in both deployment modes:

* the mode comes from omnia.env: SYSTEM_ADMIN_NIC_IPV6 empty means IPv4-only;
  IPv6 probes run only when it is declared;
* GitLab is reached by the gitlab_host value (hostname, IPv4 or IPv6 literal),
  never by localhost; an IPv6 literal is bracketed in every URL;
* live services are only read. Destructive scenarios (a certificate that names
  an IPv6 literal, a host key that does not match) use throw-away stand-ins in
  a temporary directory that is removed in a ``finally`` block;
* a missing prerequisite (no GitLab host, no AAAA record, external mode) is a
  skip with a reason, not a product failure.

Every result is a dict with ``name``, ``success``, ``fields``, ``failures``,
``error`` and, when the check could not run, ``skip_reason``.
"""

import importlib.util
import ipaddress
import re
import shlex
from pathlib import Path
from typing import Any, Dict, List, Tuple

from omnia_auto import read_remote_env, read_remote_yaml, run_on_host

from library.functions.gitlab_mode_func import resolve_gitlab_mode
from library.functions.gitlab_ssh_func import get_gitlab_config, ssh_to_gitlab, url_host
from library.functions.probe_func import Probe, domain_output_path, run_cmd, summarize_probes
from library.vars.common_vars import (
    BUILD_STREAM_STATUS_FILE,
    DOMAIN_NAME,
    DUAL_STACK_BRACKET_RULE,
    DUAL_STACK_STANDIN_EXTERNAL_IPV6,
    DUAL_STACK_STANDIN_IPV6,
    ENV_OMNIA_DATA_PATH,
    GITLAB_KNOWN_HOSTS,
    GITLAB_OIM_CA_RELATIVE,
    GITLAB_RB_PATH,
    GITLAB_RUNNER_CONFIG_FILE,
    GITLAB_SSH_KEY,
    GITLAB_SSL_DIR,
    GITLAB_VERSION_CODES,
    GITLAB_VERSION_PATH,
)
from library.vars.execute_vars import GITLAB_MODE_EXTERNAL, GITLAB_MODE_HOSTED

# The product rules (host_rule.py uses the standard library only).
_HOST_RULE_PATH = (
    Path(__file__).resolve().parents[4] / "src" / "build_stream" / "plugins" / "module_utils"
    / "input_validation" / "validators" / "host_rule.py"
)
_PRODUCT_TASKS = Path(__file__).resolve().parents[4] / "src" / "build_stream"


def _load_host_rule():
    spec = importlib.util.spec_from_file_location("bsm_fvt_dual_stack_host_rule", _HOST_RULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HOST_RULE = _load_host_rule()


# --------------------------------------------------------------------------- helpers
def _result(name: str, probes: List[Probe], skip_reason: str = "") -> Dict[str, Any]:
    result = summarize_probes(name, probes)
    if skip_reason:
        result["skip_reason"] = skip_reason
    return result


def _skip(name: str, reason: str) -> Dict[str, Any]:
    return _result(name, [("Prerequisite", reason, True)], reason)


def _env(host: Any, name: str) -> str:
    try:
        return read_remote_env(host, name, required=False) or ""
    except ValueError:
        return ""


def oim_mode(host: Any) -> Dict[str, Any]:
    """Return the OIM identity of omnia.env and the deployment mode.

    Returns:
        Dict with keys: name (SYSTEM_OIM_HOSTNAME, else SYSTEM_HOSTNAME.SYSTEM_DOMAIN_NAME),
        ipv4, ipv6, dual_stack (True when SYSTEM_ADMIN_NIC_IPV6 is declared).
    """
    short, domain = _env(host, "SYSTEM_HOSTNAME"), _env(host, "SYSTEM_DOMAIN_NAME")
    name = _env(host, "SYSTEM_OIM_HOSTNAME") or (f"{short}.{domain}" if short and domain else "")
    ipv6 = _env(host, "SYSTEM_ADMIN_NIC_IPV6")
    return {"name": name, "ipv4": _env(host, "SYSTEM_ADMIN_NIC_IPV4"), "ipv6": ipv6,
            "dual_stack": bool(ipv6)}


def _mode_label(mode: Dict[str, Any]) -> str:
    return "dual-stack" if mode["dual_stack"] else "IPv4-only (SYSTEM_ADMIN_NIC_IPV6 not declared)"


def _hosted_settings(host: Any) -> Tuple[Dict[str, str], str]:
    """Return (settings, skip reason). Settings: gitlab_host, kind, port, fingerprint."""
    mode = resolve_gitlab_mode(host)
    if mode["mode"] != GITLAB_MODE_HOSTED:
        return {}, f"gitlab_mode is '{mode['mode'] or 'unset'}', not hosted"
    config = get_gitlab_config(host)
    gitlab_host = config.get("gitlab_host", "")
    kind, _ = HOST_RULE.classify_host(gitlab_host)
    if not gitlab_host or kind is None:
        return {}, f"gitlab_host '{gitlab_host}' is not a usable hosted GitLab host in {config.get('_config_path')}"
    port = str(config.get("gitlab_https_port") or "443")
    return {"gitlab_host": gitlab_host, "kind": kind, "port": port,
            "fingerprint": config.get("gitlab_host_key_fingerprint", "") or "",
            "user": config.get("gitlab_ansible_user", "") or "root"}, ""


def _gitlab_url(settings: Dict[str, str], with_default_port: bool = False) -> str:
    port = settings["port"]
    suffix = f":{port}" if (port != "443" or with_default_port) else ""
    return f"https://{url_host(settings['gitlab_host'])}{suffix}"


def _resolve(host: Any, name: str) -> Dict[str, List[str]]:
    """Return the IPv4 and IPv6 addresses the OIM resolver gives for *name*."""
    result = {}
    for family, database in (("ipv4", "ahostsv4"), ("ipv6", "ahostsv6")):
        out = run_cmd(host, "dual_stack_getent", database=database, name=name).stdout or ""
        addresses = []
        for line in out.split():
            try:
                address = ipaddress.ip_address(line.strip())
            except ValueError:
                continue
            if family == "ipv6" and (address.version != 6 or address.ipv4_mapped is not None):
                continue
            addresses.append(str(address))
        result[family] = addresses
    return result


def gitlab_host_addresses(host: Any) -> Tuple[List[str], str]:
    """Return (global addresses of the GitLab host, error) read over the pinned SSH key."""
    ssh = ssh_to_gitlab(host, "ip -o address show scope global")
    if not ssh["success"]:
        return [], ssh["error"]
    addresses = []
    for line in ssh["stdout"].splitlines():
        match = re.search(r"\binet6?\s+([0-9A-Fa-f:.]+)/", line)
        if match:
            addresses.append(str(ipaddress.ip_address(match.group(1))))
    return addresses, ""


def _cert_path(settings: Dict[str, str]) -> str:
    return f"{GITLAB_SSL_DIR}/{settings['gitlab_host']}.crt"


def _openssl_check(host: Any, settings: Dict[str, str], flag: str, value: str) -> bool:
    """Run the reissue check of hosted_gitlab (openssl -checkhost/-checkip) on the GitLab host."""
    cmd = f"openssl x509 -noout -in {shlex.quote(_cert_path(settings))} {flag} {shlex.quote(value)}"
    ssh = ssh_to_gitlab(host, cmd)
    return ssh["success"] and "does match" in ssh["stdout"]


def _on_oim(addresses: List[str], mode: Dict[str, Any]) -> bool:
    oim = {HOST_RULE.normalize_address(v) for v in (mode["ipv4"], mode["ipv6"]) if v}
    return bool(oim & set(addresses))


# --------------------------------------------------------------------------- TC-FVT-006
def check_gitlab_https_families(host: Any) -> Dict[str, Any]:
    """GitLab answers HTTPS at the gitlab_host URL over each declared family (FR-3.1).

    IPv4 is probed in both modes; IPv6 only when SYSTEM_ADMIN_NIC_IPV6 is declared
    and gitlab_host names an IPv6 address. The OIM copy of the hosted GitLab CA
    verifies the certificate for gitlab_host.
    """
    name = "gitlab_https_families"
    settings, skip = _hosted_settings(host)
    if skip:
        return _skip(name, skip)
    mode = oim_mode(host)
    try:
        ca = f"{read_remote_env(host, ENV_OMNIA_DATA_PATH).rstrip('/')}/{GITLAB_OIM_CA_RELATIVE}"
    except ValueError as exc:
        return _skip(name, f"OMNIA_DATA_PATH is not set in omnia.env: {exc}")
    url = f"{_gitlab_url(settings)}{GITLAB_VERSION_PATH}"
    probes: List[Probe] = [("Mode", _mode_label(mode), True), ("URL", url, True)]
    kind = settings["kind"]
    if kind == "hostname":
        resolved = _resolve(host, settings["gitlab_host"])
        families = {"-4": bool(resolved["ipv4"]), "-6": bool(resolved["ipv6"])}
        probes.append(("Resolves on the OIM", ", ".join(resolved["ipv4"] + resolved["ipv6"]) or "NOTHING",
                       bool(resolved["ipv4"] or resolved["ipv6"])))
    else:
        families = {"-4": kind == "ipv4", "-6": kind == "ipv6"}
    probed = 0
    for flag, label in (("-4", "IPv4"), ("-6", "IPv6")):
        if flag == "-6" and not mode["dual_stack"]:
            probes.append((f"HTTPS over {label}", "not probed (IPv4-only mode)", True))
            continue
        if not families[flag]:
            probes.append((f"HTTPS over {label}", f"not applicable (gitlab_host names no {label} address)", True))
            continue
        code = (run_cmd(host, "dual_stack_https_code", family=flag, ca=ca, url=url).stdout or "").strip()
        probed += 1
        probes.append((f"HTTPS over {label}", f"HTTP {code or 'no answer'}"
                       + ("" if code in GITLAB_VERSION_CODES else
                          f" — check nginx listen_addresses in {GITLAB_RB_PATH}, the firewall and DNS"),
                       code in GITLAB_VERSION_CODES))
    if not probed:
        return _result(name, probes, "no address family of gitlab_host is declared on this OIM")
    return _result(name, probes)


def check_gitlab_certificate_names_host(host: Any) -> Dict[str, Any]:
    """The GitLab certificate names gitlab_host: IP entry only for a literal, DNS for a name (FR-3.1).

    Each identity passes the openssl -checkhost/-checkip check that the reissue
    decision uses, so a rerun keeps the certificate.
    """
    name = "gitlab_certificate_names_host"
    settings, skip = _hosted_settings(host)
    if skip:
        return _skip(name, skip)
    gitlab_host, kind = settings["gitlab_host"], settings["kind"]
    san = ssh_to_gitlab(host, f"openssl x509 -noout -ext subjectAltName -in {shlex.quote(_cert_path(settings))}")
    if not san["success"]:
        return _result(name, [("Certificate", f"{_cert_path(settings)} unreadable: {san['error']}", False)])
    text = san["stdout"]
    probes: List[Probe] = [("subjectAltName", " ".join(text.split()), True)]
    dns_entries = [entry.strip()[4:].strip().lower() for entry in text.replace("\n", ",").split(",")
                   if entry.strip().upper().startswith("DNS:")]
    if kind == "hostname":
        has_name = gitlab_host.lower() in dns_entries
        probes.append((f"DNS entry {gitlab_host}", "present" if has_name else "MISSING", has_name))
        ok = _openssl_check(host, settings, "-checkhost", gitlab_host)
    else:
        literal = HOST_RULE.normalize_address(gitlab_host)
        has_dns = literal in dns_entries or gitlab_host.lower() in dns_entries
        probes.append((f"No DNS entry for {gitlab_host}", "DNS entry PRESENT" if has_dns else "none", not has_dns))
        ok = _openssl_check(host, settings, "-checkip", literal)
    probes.append((f"openssl {'-checkhost' if kind == 'hostname' else '-checkip'} {gitlab_host}",
                   "does match (rerun keeps the certificate)" if ok
                   else "does NOT match — the reissue check would reissue the certificate", ok))
    return _result(name, probes)


def check_gitlab_nginx_listen(host: Any) -> Dict[str, Any]:
    """gitlab.rb external_url uses the bracketed form; nginx listens on [::] iff the host has IPv6 (FR-3.1)."""
    name = "gitlab_nginx_listen"
    settings, skip = _hosted_settings(host)
    if skip:
        return _skip(name, skip)
    addresses, error = gitlab_host_addresses(host)
    if error:
        return _result(name, [("GitLab host addresses", error, False)])
    host_ipv6 = any(":" in address for address in addresses)
    rb = ssh_to_gitlab(host, f"grep -E \"^(external_url|nginx\\['listen_addresses'\\])\" {GITLAB_RB_PATH}")
    if not rb["success"] and not rb["stdout"]:
        return _result(name, [(GITLAB_RB_PATH, f"unreadable: {rb['error']}", False)])
    lines = rb["stdout"]
    expected_url = _gitlab_url(settings)
    probes: List[Probe] = [
        ("GitLab host addresses", ", ".join(addresses) or "none", True),
        ("external_url", expected_url if f"external_url '{expected_url}'" in lines else f"NOT '{expected_url}': {lines.strip()}",
         f"external_url '{expected_url}'" in lines),
    ]
    listen_line = next((line for line in lines.splitlines() if line.startswith("nginx['listen_addresses']")), "")
    if host_ipv6:
        probes.append(("nginx listen_addresses include [::]", listen_line or "MISSING", "[::]" in listen_line))
        listeners = ssh_to_gitlab(host, "ss -ltnH")
        port = settings["port"]
        listening = bool(re.search(rf"\[::\]:{port}\b", listeners["stdout"]))
        probes.append((f"nginx listens on [::]:{port}", "yes" if listening else "NO IPv6 listener — run 'gitlab-ctl reconfigure'",
                       listening))
    else:
        probes.append(("nginx listen_addresses (GitLab host has no IPv6)", listen_line or "default (IPv4 only)",
                       "[::]" not in listen_line))
    return _result(name, probes)


def check_ipv6_literal_not_reissued(host: Any) -> Dict[str, Any]:
    """Stand-in: a certificate that names an IPv6 literal passes the openssl reissue check (FR-3.1).

    openssl prints the IPv6 SAN in expanded form, so the text search used before
    this change would not match it and would reissue it on every run.
    """
    name = "ipv6_literal_not_reissued"
    address = DUAL_STACK_STANDIN_IPV6
    temp = (run_cmd(host, "dual_stack_mktemp").stdout or "").strip()
    if not temp:
        return _skip(name, "cannot create a temporary directory on the OIM for the stand-in certificate")
    try:
        out = run_cmd(host, "dual_stack_ipv6_cert_standin", address=address, dir=temp).stdout or ""
        match = "does match" in out and "NOT match" not in out
        expanded = re.search(r"IP Address:([0-9A-Fa-f:]+)", out)
        probes: List[Probe] = [
            (f"openssl -checkip {address}", "does match" if match else f"FAILED: {' '.join(out.split())}", match),
            ("SAN printed by openssl", expanded.group(1) if expanded else "none", bool(expanded)),
            ("Text search of the SAN for the literal",
             "would miss it (why openssl -checkip is used)"
             if expanded and f"IP Address:{address}" not in out else "matches", True),
        ]
    finally:
        run_cmd(host, "dual_stack_rmdir", path=temp)
    left = run_cmd(host, "path_exists", path=temp).rc == 0
    probes.append(("Stand-in removed", "yes" if not left else f"{temp} LEFT BEHIND", not left))
    return _result(name, probes)


# --------------------------------------------------------------------------- TC-FVT-007
def check_oim_identities_only_on_oim(host: Any) -> Dict[str, Any]:
    """The GitLab certificate carries the OIM name and OIM IPv6 only when GitLab runs on the OIM (FR-3.1)."""
    name = "oim_identities_only_on_oim"
    settings, skip = _hosted_settings(host)
    if skip:
        return _skip(name, skip)
    mode = oim_mode(host)
    if not mode["name"]:
        return _skip(name, "omnia.env sets neither SYSTEM_OIM_HOSTNAME nor SYSTEM_HOSTNAME and SYSTEM_DOMAIN_NAME")
    addresses, error = gitlab_host_addresses(host)
    if error:
        return _result(name, [("GitLab host addresses", error, False)])
    same = _on_oim(addresses, mode)
    probes: List[Probe] = [("Mode", _mode_label(mode), True),
                           ("GitLab runs on the OIM", "yes" if same else "no (separate server)", True)]
    has_name = _openssl_check(host, settings, "-checkhost", mode["name"])
    if same:
        probes.append((f"DNS entry {mode['name']}", "present" if has_name else "MISSING", has_name))
    elif mode["name"].lower() != settings["gitlab_host"].lower():
        probes.append((f"No entry for the OIM name {mode['name']}", "PRESENT" if has_name else "absent", not has_name))
    if mode["dual_stack"]:
        has_v6 = _openssl_check(host, settings, "-checkip", HOST_RULE.normalize_address(mode["ipv6"]))
        if same:
            probes.append((f"IP entry {mode['ipv6']}", "present" if has_v6 else "MISSING", has_v6))
        else:
            probes.append((f"No entry for the OIM IPv6 {mode['ipv6']}", "PRESENT" if has_v6 else "absent", not has_v6))
    else:
        probes.append(("OIM IPv6", "not declared (IPv4-only mode)", True))
    return _result(name, probes)


def _unassigned_literal(addresses: List[str], ipv4: bool = False) -> str:
    """Return a literal that the GitLab host does not carry."""
    candidates = (("192.0.2.61", "198.51.100.61", "203.0.113.61") if ipv4
                  else ("fd00::61", "fd00::6161", "fd00:0:0:61::61"))
    for candidate in candidates:
        if candidate not in addresses:
            return candidate
    return "192.0.2.161" if ipv4 else "fd00:dead:beef::61"


def _ipv6_refused_probes(host_label: str, addresses: List[str]) -> List[Probe]:
    """Return a probe per IPv6 literal the plan must refuse (assigned or not)."""
    probes: List[Probe] = []
    assigned = next((address for address in addresses if ":" in address), "")
    for literal in filter(None, (_unassigned_literal(addresses), assigned)):
        plan = HOST_RULE.plan_hosted_gitlab(literal, addresses, host_label=host_label)
        message = " ".join(plan["errors"])
        probes.append((f"IPv6 gitlab_host {literal} is refused",
                       message or "ACCEPTED (expected a failure)",
                       bool(plan["errors"]) and literal in message))
    return probes


def check_literal_not_on_host_fails(host: Any) -> Dict[str, Any]:
    """Hosted mode refuses an IPv6 gitlab_host, and an IPv4 literal must be on the host (FR-3.1).

    Runs the product plan (hosted_gitlab_plan / host_rule.plan_hosted_gitlab)
    with the real addresses of the GitLab host; no configuration is changed.
    GitLab Omnibus cannot serve an IPv6 literal: it brackets the literal in
    external_url and renders it into gitlab.yml unquoted, where YAML reads host
    as a list and 'gitlab-ctl reconfigure' aborts.
    """
    name = "literal_not_on_host_fails"
    settings, skip = _hosted_settings(host)
    if skip:
        return _skip(name, skip)
    addresses, error = gitlab_host_addresses(host)
    if error:
        return _result(name, [("GitLab host addresses", error, False)])
    probes: List[Probe] = [("GitLab host addresses", ", ".join(addresses) or "none", True)]
    probes.extend(_ipv6_refused_probes(settings["gitlab_host"], addresses))

    # An IPv4 literal that the host does not carry fails naming both.
    unassigned_v4 = _unassigned_literal(addresses, ipv4=True)
    plan = HOST_RULE.plan_hosted_gitlab(unassigned_v4, addresses, host_label=settings["gitlab_host"])
    message = " ".join(plan["errors"])
    named = unassigned_v4 in message and settings["gitlab_host"] in message
    probes.append((f"Precheck for gitlab_host {unassigned_v4}",
                   message or "PASSED (expected a failure)", bool(plan["errors"])))
    probes.append(("Message names the host and the address", "yes" if named else "NO", named))

    assigned_v4 = next((a for a in addresses if ":" not in a), "")
    if assigned_v4:
        ok_plan = HOST_RULE.plan_hosted_gitlab(assigned_v4, addresses, host_label=settings["gitlab_host"])
        probes.append((f"Precheck for an assigned literal {assigned_v4}",
                       "passes" if not ok_plan["errors"] else " ".join(ok_plan["errors"]), not ok_plan["errors"]))
    return _result(name, probes)


def check_gitlab_urls_bracketed(host: Any) -> Dict[str, Any]:
    """Every GitLab base URL Build Stream builds brackets an IPv6 literal (FR-3.1).

    Live: the status file gitlab_url and the runner registration URL use the
    gitlab_host form. Stand-in: the playbook, upload role and scheduling service
    templates give https://[fd00::60]:443 for gitlab_host fd00::60.
    """
    name = "gitlab_urls_bracketed"
    settings, skip = _hosted_settings(host)
    if skip:
        return _skip(name, skip)
    probes: List[Probe] = []
    expected = HOST_RULE.gitlab_base_url(settings["gitlab_host"], settings["port"])
    try:
        status = read_remote_yaml(host, f"{domain_output_path(host, DOMAIN_NAME)}/{BUILD_STREAM_STATUS_FILE}") or {}
        value = str(status.get("gitlab_url", "") or "")
        probes.append(("build_stream_status.yml gitlab_url", value or "MISSING", value == expected))
    except (OSError, RuntimeError, ValueError) as exc:
        probes.append(("build_stream_status.yml gitlab_url", f"unreadable: {exc}", False))
    runner = ssh_to_gitlab(host, f"grep -E '^[[:space:]]*url[[:space:]]*=' {GITLAB_RUNNER_CONFIG_FILE}")
    runner_url = f"{_gitlab_url(settings)}/"
    probes.append(("Runner registration URL", runner["stdout"].strip() or runner["error"] or "MISSING",
                   f'"{runner_url}"' in runner["stdout"]))
    standin = DUAL_STACK_STANDIN_IPV6
    want = f"https://[{standin}]:443"
    rendered = render_gitlab_url_tasks(standin, 443)
    rendered["scheduling service"] = HOST_RULE.gitlab_base_url(standin, 443)
    for label, url in rendered.items():
        probes.append((f"Stand-in {label} URL for {standin}", url, url == want))
    return _result(name, probes)


def render_gitlab_url_tasks(gitlab_host: str, port: int) -> Dict[str, str]:
    """Render the GitLab base URL tasks of the playbook and the upload role for a host value."""
    import jinja2  # pylint: disable=import-outside-toplevel
    import yaml  # pylint: disable=import-outside-toplevel

    sources = {
        "playbook (sync_gitlab_files.yml)": (_PRODUCT_TASKS / "playbooks" / "build" / "sync_gitlab_files.yml",
                                             "Set GitLab external URL"),
        "upload role (upload_to_gitlab.yml)": (_PRODUCT_TASKS / "roles" / "pxe_buildstream_manager" / "tasks"
                                               / "upload_to_gitlab.yml", "Set external URL"),
    }
    rendered = {}
    for label, (path, task_name) in sources.items():
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        tasks = [t for play in data for t in play.get("tasks", [])] if "hosts" in data[0] else data
        task = next(t for t in _walk(tasks) if t.get("name") == task_name)
        template = task["ansible.builtin.set_fact"]["gitlab_external_url_computed"]
        rendered[label] = jinja2.Template(template).render(gitlab_host=gitlab_host, gitlab_https_port=port).strip()
    return rendered


def _walk(tasks):
    for task in tasks or []:
        if isinstance(task, dict):
            yield task
            for key in ("block", "rescue", "always"):
                yield from _walk(task.get(key))


# --------------------------------------------------------------------------- TC-FVT-008
def check_gitlab_ssh_pinned(host: Any) -> Dict[str, Any]:
    """The GitLab host key is pinned for gitlab_host and strict SSH succeeds (FR-3.2).

    IPv4 SSH runs in both modes; IPv6 SSH only in dual-stack mode when gitlab_host
    names an IPv6 address.
    """
    name = "gitlab_ssh_pinned"
    settings, skip = _hosted_settings(host)
    if skip:
        return _skip(name, skip)
    mode = oim_mode(host)
    gitlab_host = settings["gitlab_host"]
    target = f"{settings['user']}@{gitlab_host}"
    known = run_cmd(host, "dual_stack_known_host", name=gitlab_host, known_hosts=GITLAB_KNOWN_HOSTS).rc == 0
    probes: List[Probe] = [("Mode", _mode_label(mode), True),
                           (f"known_hosts entry for {gitlab_host}", "present" if known else
                            f"MISSING in {GITLAB_KNOWN_HOSTS} — rerun build_stream.yml --tags execute", known)]
    if settings["fingerprint"]:
        fps = run_cmd(host, "dual_stack_known_fingerprints", name=gitlab_host, known_hosts=GITLAB_KNOWN_HOSTS).stdout or ""
        pinned = settings["fingerprint"] in fps
        probes.append(("Known key matches gitlab_host_key_fingerprint", "yes" if pinned else "NO", pinned))
    if settings["kind"] == "hostname":
        resolved = _resolve(host, gitlab_host)
        families = [("-4", "IPv4", bool(resolved["ipv4"])), ("-6", "IPv6", bool(resolved["ipv6"]))]
    else:
        families = [("-4", "IPv4", settings["kind"] == "ipv4"), ("-6", "IPv6", settings["kind"] == "ipv6")]
    for flag, label, applies in families:
        if flag == "-6" and not mode["dual_stack"]:
            probes.append((f"Strict SSH over {label}", "not probed (IPv4-only mode)", True))
            continue
        if not applies:
            probes.append((f"Strict SSH over {label}", f"not applicable (gitlab_host names no {label} address)", True))
            continue
        out = run_cmd(host, "dual_stack_ssh_family", family=flag, key=GITLAB_SSH_KEY,
                      known_hosts=GITLAB_KNOWN_HOSTS, target=target)
        probes.append((f"Strict SSH over {label}", "succeeds" if out.rc == 0 else
                       f"FAILED (rc={out.rc}): {' '.join((out.stdout or '').split())[:200]}", out.rc == 0))
    return _result(name, probes)


def check_host_key_mismatch_stops(host: Any) -> Dict[str, Any]:
    """Stand-in: a host key that differs from the pinned one is refused (FR-3.2).

    A temporary known_hosts pins a freshly generated key for gitlab_host; strict
    SSH must refuse the real host key, and the product fingerprint comparison
    (pin_host_key.yml) must not find the stand-in fingerprint among the real keys.
    The real known_hosts file is not modified.
    """
    name = "host_key_mismatch_stops"
    settings, skip = _hosted_settings(host)
    if skip:
        return _skip(name, skip)
    gitlab_host = settings["gitlab_host"]
    temp = (run_cmd(host, "dual_stack_mktemp").stdout or "").strip()
    if not temp:
        return _skip(name, "cannot create a temporary directory on the OIM for the stand-in known_hosts")
    try:
        out = run_cmd(host, "dual_stack_wrong_key_standin", dir=temp, name=gitlab_host, key=GITLAB_SSH_KEY,
                      target=f"{settings['user']}@{gitlab_host}").stdout or ""
        refused = "ssh_rc=0" not in out and ("Host key verification failed" in out
                                              or "REMOTE HOST IDENTIFICATION HAS CHANGED" in out)
        wrong_fp = re.search(r"(SHA256:[A-Za-z0-9+/]{43})", out.split("ssh_rc=")[-1])
        real = run_cmd(host, "dual_stack_known_fingerprints", name=gitlab_host, known_hosts=GITLAB_KNOWN_HOSTS).stdout or ""
        compared = bool(wrong_fp) and wrong_fp.group(1) not in real
        probes: List[Probe] = [
            ("Strict SSH with a different pinned key", "refused (host key verification failed)" if refused
             else f"NOT REFUSED: {' '.join(out.split())[:200]}", refused),
            ("Stand-in fingerprint absent from the real host keys (product mismatch check fails)",
             "yes" if compared else "NO", compared),
        ]
    finally:
        run_cmd(host, "dual_stack_rmdir", path=temp)
    left = run_cmd(host, "path_exists", path=temp).rc == 0
    probes.append(("Stand-in removed", "yes" if not left else f"{temp} LEFT BEHIND", not left))
    return _result(name, probes)


# --------------------------------------------------------------------------- TC-FVT-012
def check_external_url_forms(host: Any) -> Dict[str, Any]:
    """gitlab_external_url accepts a bracketed IPv6 literal and rejects an unbracketed one (FR-5.1).

    The product rule is applied to both stand-in values (no configuration is
    changed). In external mode the configured URL must pass the rule and the
    status file must carry it unchanged, so API calls use it as written.
    """
    name = "external_url_forms"
    bracketed = f"https://[{DUAL_STACK_STANDIN_EXTERNAL_IPV6}]"
    unbracketed = f"https://{DUAL_STACK_STANDIN_EXTERNAL_IPV6}"
    accept = HOST_RULE.external_url_error(bracketed)
    reject = HOST_RULE.external_url_error(unbracketed)
    probes: List[Probe] = [
        (f"Validation of {bracketed}", "passes" if not accept else accept, not accept),
        (f"Validation of {unbracketed}", reject or "PASSED (expected a failure)",
         DUAL_STACK_BRACKET_RULE in reject and "gitlab_external_url" in reject),
    ]
    for value in ("https://gitlab.example.com", "https://192.0.2.70:8443"):
        error = HOST_RULE.external_url_error(value)
        probes.append((f"Validation of {value}", "passes" if not error else error, not error))
    mode = resolve_gitlab_mode(host)
    if mode["mode"] == GITLAB_MODE_EXTERNAL:
        configured = str(mode["config"].get("gitlab_external_url", "") or "").strip().rstrip("/")
        error = HOST_RULE.external_url_error(configured)
        probes.append((f"Configured gitlab_external_url {configured}", "passes" if not error else error, not error))
        try:
            status = read_remote_yaml(host, f"{domain_output_path(host, DOMAIN_NAME)}/{BUILD_STREAM_STATUS_FILE}") or {}
            used = str(status.get("gitlab_url", "") or "").rstrip("/")
            probes.append(("API base URL in build_stream_status.yml", used or "MISSING", used == configured))
        except (OSError, RuntimeError, ValueError) as exc:
            probes.append(("API base URL in build_stream_status.yml", f"unreadable: {exc}", False))
    else:
        probes.append(("Configured external URL", f"not checked (gitlab_mode is '{mode['mode'] or 'unset'}')", True))
    return _result(name, probes)
