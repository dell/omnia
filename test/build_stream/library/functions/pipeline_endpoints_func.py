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
Build Stream — Hostname pipeline endpoints, identity propagation and field names.

ER-BSM-006 FR-4.1, FR-4.2, FR-6.1, FR-7.1 and FR-8.1 (TC-FVT-009, TC-FVT-010,
TC-FVT-011, TC-FVT-013, TC-FVT-019, TC-FVT-022). Every check reads the live
deployment only. The mode comes from omnia.env (SYSTEM_ADMIN_NIC_IPV6 empty
means IPv4-only); IPv6 probes run only in dual-stack mode. The product rules
(host_rule.py, mapping_reader.py) use the standard library only and are
loaded from the source tree. A missing prerequisite is a skip with a reason.
"""

import importlib.util
import shlex
from pathlib import Path
from typing import Any, Dict, List

from omnia_auto import read_remote_yaml, run_on_host

from library.functions._config_helpers import resolve_build_stream_input_path
from library.functions.gitlab_dual_stack_func import HOST_RULE, _env, _mode_label, _result, _skip, oim_mode
from library.functions.gitlab_ssh_func import url_host
from library.functions.probe_func import Probe, domain_input_path, domain_output_path
from library.vars.common_vars import (
    BSM_CONTAINER_NAME,
    BUILD_STREAM_STATUS_FILE,
    DOMAIN_NAME,
    PLAYBOOK_WATCHER_SERVICE_NAME,
    QUADLET_DIR,
)

_READER_PATH = (Path(__file__).resolve().parents[4] / "src" / "build_stream" / "plugins" / "module_utils"
                / "node_registration" / "mapping_reader.py")
_SPEC = importlib.util.spec_from_file_location("bsm_fvt_mapping_reader", _READER_PATH)
MAPPING_READER = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(MAPPING_READER)


def _run(host: Any, cmd: str) -> str:
    return (run_on_host(host, cmd).stdout or "").strip()


def _settings(host: Any) -> Dict[str, Any]:
    """Return build_stream_config.yml, build_stream_status.yml and the expected API hostname."""
    config = read_remote_yaml(host, f"{resolve_build_stream_input_path(host)}/build_stream_config.yml") or {}
    status = read_remote_yaml(host, f"{domain_output_path(host, DOMAIN_NAME)}/{BUILD_STREAM_STATUS_FILE}") or {}
    mode = oim_mode(host)
    value = str(config.get("build_stream_host") or "")
    kind, _ = HOST_RULE.classify_host(value)
    # FR-4.1: the API hostname is the hostname input, else SYSTEM_OIM_HOSTNAME (no other fallback).
    expected = value if kind == "hostname" else (_env(host, "SYSTEM_OIM_HOSTNAME") if kind else "")
    return {"config": config, "status": status, "mode": mode, "value": value, "kind": kind,
            "api_host": expected,
            "port": str(status.get("build_stream_port") or config.get("build_stream_port") or 8010)}


# --------------------------------------------------------------------------- TC-FVT-009
def check_api_hostname_endpoints(host: Any) -> Dict[str, Any]:
    """The status host is the API hostname; the API answers it per family; MinIO is reached by name."""
    name = "api_hostname_endpoints"
    s = _settings(host)
    if not s["status"]:
        return _skip(name, f"{BUILD_STREAM_STATUS_FILE} is missing: run build_stream.yml --tags prepare")
    status_host = str(s["status"].get("build_stream_host") or "")
    probes: List[Probe] = [("Mode", _mode_label(s["mode"]), True),
                           (f"build_stream_host input ({s['kind'] or 'invalid'})", s["value"] or "unset",
                            bool(s["kind"])),
                           ("Status build_stream_host is the API hostname", status_host,
                            status_host == s["api_host"] and HOST_RULE.classify_host(status_host)[0] == "hostname")]
    cert = f"{_env(host, 'OMNIA_DATA_PATH').rstrip('/')}/build_stream/ssl/bs_cert.pem"
    url = f"https://{url_host(status_host)}:{s['port']}/health"
    for flag, label in (("-4", "IPv4"), ("-6", "IPv6")):
        if flag == "-6" and not s["mode"]["dual_stack"]:
            probes.append((f"{url} over {label}", "not probed (IPv4-only mode)", True))
            continue
        code = _run(host, f"curl -s -o /dev/null -w '%{{http_code}}' {flag} --cacert {shlex.quote(cert)} "
                          f"--max-time 15 {shlex.quote(url)}")
        probes.append((f"{url} over {label}", f"HTTP {code or 'no answer'}", code == "200"))
    quadlet = _run(host, f"grep -h '^Environment=MINIO_HOST=' {QUADLET_DIR}/{BSM_CONTAINER_NAME}.container")
    minio = quadlet.split("=", 2)[-1] if quadlet else ""
    want = f"{s['mode']['name'] or s['mode']['ipv4']}:9000"
    probes.append(("API MinIO endpoint", minio or "MISSING", minio == want))
    return _result(name, probes)


# --------------------------------------------------------------------------- TC-FVT-010
def check_status_file_hostnames(host: Any) -> Dict[str, Any]:
    """bsm_api_url is empty or the hostname URL; it never carries an address given in build_stream_host."""
    name = "status_file_hostnames"
    s = _settings(host)
    if not s["status"]:
        return _skip(name, f"{BUILD_STREAM_STATUS_FILE} is missing: run build_stream.yml --tags prepare")
    url = str(s["status"].get("bsm_api_url") or "")
    expected = f"https://{url_host(s['api_host'])}:{s['port']}"
    probes: List[Probe] = [("bsm_api_url", url or "empty (published by the execute step)", url in ("", expected))]
    if s["kind"] in ("ipv4", "ipv6"):
        probes.append(("Address input not in bsm_api_url", s["value"], s["value"] not in url))
    if not s["api_host"]:
        probes.append(("SYSTEM_OIM_HOSTNAME for an address input", "MISSING", False))
    return _result(name, probes)


# --------------------------------------------------------------------------- TC-FVT-011
def check_watcher_identity(host: Any) -> Dict[str, Any]:
    """The watcher unit and the API container carry the OIM name and IPv6 of omnia.env (FR-4.2)."""
    name = "watcher_identity"
    mode = oim_mode(host)
    unit = _run(host, f"systemctl show {PLAYBOOK_WATCHER_SERVICE_NAME} -p Environment --value")
    if not unit:
        return _skip(name, f"{PLAYBOOK_WATCHER_SERVICE_NAME} is not deployed")
    env = dict(word.partition("=")[::2] for word in shlex.split(unit) if "=" in word)
    env_format = "'{{range .Config.Env}}{{println .}}{{end}}'"
    api = _run(host, f"podman inspect {BSM_CONTAINER_NAME} --format {env_format}")
    api_env = dict(line.partition("=")[::2] for line in api.splitlines() if "=" in line)
    want = {"SYSTEM_OIM_HOSTNAME": _env(host, "SYSTEM_OIM_HOSTNAME"), "SYSTEM_ADMIN_NIC_IPV6": mode["ipv6"]}
    probes: List[Probe] = [("Mode", _mode_label(mode), True)]
    for key, value in want.items():
        probes.append((f"watcher {key}", env.get(key, "<unset>") or "<empty>", env.get(key, "") == value))
        probes.append((f"API container {key}", api_env.get(key, "<unset>") or "<empty>", api_env.get(key, "") == value))
    return _result(name, probes)


# --------------------------------------------------------------------------- TC-FVT-013
def check_ipv4_only_listeners(host: Any) -> Dict[str, Any]:
    """IPv4-only: the API publishes no IPv6 port; the only delta is the hostname contract (FR-6.1)."""
    name = "ipv4_only_listeners"
    mode = oim_mode(host)
    if mode["dual_stack"]:
        return _skip(name, "dual-stack mode: the IPv4-only regression runs on an IPv4-only OIM")
    ports = _run(host, f"grep -h '^PublishPort=' {QUADLET_DIR}/{BSM_CONTAINER_NAME}.container").splitlines()
    probes: List[Probe] = [("Mode", _mode_label(mode), True),
                           ("Published API ports", ", ".join(ports) or "NONE", bool(ports)),
                           ("No IPv6 published port", "none" if not any("[" in p for p in ports) else "PRESENT",
                            not any("[" in p for p in ports))]
    return _result(name, probes)


# --------------------------------------------------------------------------- TC-FVT-019
def check_mapping_reader_headers(host: Any) -> Dict[str, Any]:
    """The staged mapping file reads with the product reader; the old header gives the same keys (FR-8.1)."""
    name = "mapping_reader_headers"
    path = f"{domain_input_path(host, 'orchestrator')}/pxe_mapping_file.csv"
    text = run_on_host(host, f"cat {shlex.quote(path)}").stdout or ""
    if not text.strip():
        return _skip(name, f"no PXE mapping file staged at {path}")
    result = MAPPING_READER.read_mapping(text)
    old_header = [{"ADMIN_IPV4": "ADMIN_IP", "BMC_IPV4": "BMC_IP"}.get(c, c) for c in result["columns"]]
    old = MAPPING_READER.read_mapping("\n".join([",".join(old_header)] + text.splitlines()[1:]))
    keys = [row.get("BMC_IPV4") for row in result["rows"]]
    probes: List[Probe] = [("Reader errors", " ".join(result["errors"]) or "none", not result["errors"]),
                           ("Rows keyed on BMC_IPV4", str(len(keys)), all(keys)),
                           ("Old header gives the same keys", "yes" if [r.get("BMC_IPV4") for r in old["rows"]] == keys
                            else "NO", [r.get("BMC_IPV4") for r in old["rows"]] == keys)]
    mixed = MAPPING_READER.read_mapping(",".join(result["columns"] + ["BMC_IP"]) + "\n")
    probes.append(("Mixed BMC_IP and BMC_IPV4 header fails", " ".join(mixed["errors"])[:90] or "ACCEPTED",
                   bool(mixed["errors"])))
    return _result(name, probes)


# --------------------------------------------------------------------------- TC-FVT-022
def check_removed_host_field(host: Any) -> Dict[str, Any]:
    """build_stream_host is set; build_stream_host_ip is absent; the removed name fails naming both (FR-7.1)."""
    name = "removed_host_field"
    s = _settings(host)
    message = HOST_RULE.removed_host_field_message("172.16.107.254")
    both = HOST_RULE.removed_host_field_message("172.16.107.254", "172.16.107.254")
    probes: List[Probe] = [
        ("build_stream_host set", s["value"] or "MISSING", bool(s["value"])),
        ("build_stream_host_ip absent", "absent" if "build_stream_host_ip" not in s["config"] else "PRESENT",
         "build_stream_host_ip" not in s["config"]),
        ("Removed name names both fields and the value",
         message, all(t in message for t in ("build_stream_host_ip", "build_stream_host", "172.16.107.254"))),
        ("Both names set fails", both, "Both fields are set" in both),
    ]
    return _result(name, probes)
