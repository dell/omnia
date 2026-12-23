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
Build Stream — Hosted GitLab Runner Isolation Verification.

Read-only checks of the runner daemon (network, images, security controls)
plus a live probe that runs a minimal CI job and inspects the executor's
build and helper containers. Every command is defined in ``CMDS`` and every
constant in ``common_vars``.
"""

import json
import re
import shlex
from typing import Any, Dict, List

from library.functions.gitlab_ssh_func import (
    get_gitlab_config,
    get_gitlab_root_token,
    ssh_to_gitlab,
    url_host,
)
from library.functions.probe_func import Probe, summarize_probes
from library.vars.common_vars import (
    CMDS,
    GITLAB_CA_CERT,
    GITLAB_IMAGE_DIGEST_PATTERN,
    GITLAB_RUNNER_CONFIG_FILE,
    GITLAB_RUNNER_CONTAINER,
    GITLAB_RUNNER_DROPPED_CAPABILITIES,
    GITLAB_RUNNER_JOB_BUILD_TYPE,
    GITLAB_RUNNER_JOB_HELPER_TYPE,
    GITLAB_RUNNER_NETWORK_NAME,
    GITLAB_RUNNER_NETWORK_QUADLET,
    GITLAB_RUNNER_NO_NEW_PRIVILEGES,
    GITLAB_RUNNER_PROBE_BRANCH_PREFIX,
    GITLAB_RUNNER_PROBE_CI_CONTENT,
    GITLAB_RUNNER_PROBE_CI_FILE,
    GITLAB_RUNNER_PROBE_ERROR_PREFIX,
    GITLAB_RUNNER_PROBE_TIMEOUT_SECONDS,
    GITLAB_RUNNER_QUADLET_DIR,
    GITLAB_RUNNER_QUADLET_FILE,
)

_DIGEST = re.compile(GITLAB_IMAGE_DIGEST_PATTERN)
_DEFAULT_PROJECT = "omnia-catalog"
_DEFAULT_BRANCH = "main"
_HOST_NETWORK_MODE = "host"


def _on_gitlab(host: Any, cmd_key: str, **params: Any) -> str:
    """Run ``CMDS[cmd_key]`` on the GitLab server and return its stripped stdout.

    Args:
        host: Testinfra host connection.
        cmd_key: Key of the command in ``CMDS``.
        **params: Values substituted into the command; each is shell-quoted.

    Returns:
        Stripped stdout, or an empty string when the SSH command fails.
    """
    quoted = {name: shlex.quote(str(value)) for name, value in params.items()}
    result = ssh_to_gitlab(host, CMDS[cmd_key].format(**quoted))
    return result.get("stdout", "").strip() if result.get("success") else ""


def _quadlet_path() -> str:
    """Return the runner Quadlet path on the GitLab server."""
    return f"{GITLAB_RUNNER_QUADLET_DIR}/{GITLAB_RUNNER_QUADLET_FILE}"


def check_gitlab_runner_network(host: Any) -> Dict[str, Any]:
    """Verify the runner daemon uses only its dedicated Podman network.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: name, success, fields, failures, error.
    """
    content = _on_gitlab(host, "runner_read_file", path=_quadlet_path())
    inspected = _on_gitlab(host, "runner_inspect_network", container=GITLAB_RUNNER_CONTAINER)
    mode, _, networks = inspected.partition("|")
    attached = networks.split()
    dedicated = f"Network={GITLAB_RUNNER_NETWORK_QUADLET}" in content
    probes: List[Probe] = [
        ("Runner quadlet host networking", "FOUND" if "Network=host" in content else "absent",
         bool(content) and "Network=host" not in content),
        ("Runner quadlet dedicated network", "configured" if dedicated else "MISSING", dedicated),
        ("Runner runtime network mode", mode or "UNKNOWN", bool(mode) and mode != _HOST_NETWORK_MODE),
        ("Runner attached networks", " ".join(attached) or "none", GITLAB_RUNNER_NETWORK_NAME in attached),
    ]
    return summarize_probes("gitlab_runner_network", probes)


def check_gitlab_runner_images(host: Any) -> Dict[str, Any]:
    """Verify runner, helper and default job images are pinned by digest.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: name, success, fields, failures, error.
    """
    quadlet_image = _on_gitlab(host, "runner_quadlet_image", path=_quadlet_path())
    runtime_image = _on_gitlab(host, "runner_inspect_image", container=GITLAB_RUNNER_CONTAINER)
    configured = _on_gitlab(host, "runner_config_images", path=GITLAB_RUNNER_CONFIG_FILE)
    images = [line.split("=", 1)[1].strip().strip('"') for line in configured.splitlines() if "=" in line]
    probes: List[Probe] = [
        ("Runner quadlet image", quadlet_image or "MISSING", bool(_DIGEST.search(quadlet_image))),
        ("Runner runtime image", runtime_image or "UNKNOWN", bool(_DIGEST.search(runtime_image))),
        ("Default and helper images", " | ".join(images) or "MISSING",
         len(images) == 2 and all(_DIGEST.search(image) for image in images)),
    ]
    return summarize_probes("gitlab_runner_images", probes)


def check_gitlab_runner_security(host: Any) -> Dict[str, Any]:
    """Verify the runner's startup-compatible controls and UID exception.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: name, success, fields, failures, error.
    """
    content = _on_gitlab(host, "runner_read_file", path=_quadlet_path())
    uid = _on_gitlab(host, "runner_uid", container=GITLAB_RUNNER_CONTAINER)
    security = _on_gitlab(host, "runner_inspect_security", container=GITLAB_RUNNER_CONTAINER)
    capabilities_kept = bool(content) and GITLAB_RUNNER_DROPPED_CAPABILITIES not in content
    no_new_privileges = GITLAB_RUNNER_NO_NEW_PRIVILEGES in security
    probes: List[Probe] = [
        ("Runner startup-compatible capabilities",
         "default capabilities" if capabilities_kept else "all dropped", capabilities_kept),
        ("Runner no-new-privileges", security or "UNKNOWN", no_new_privileges),
        ("Runner added capabilities", security or "UNKNOWN",
         security.endswith("|null") or security.endswith("|[]")),
        ("Runner UID or controlled root exception", uid or "UNKNOWN",
         uid.isdigit() and (uid != "0" or no_new_privileges)),
    ]
    return summarize_probes("gitlab_runner_security", probes)


def check_gitlab_runner_job_network(host: Any) -> Dict[str, Any]:
    """Run a minimal CI job and verify its build and helper containers' network.

    A throw-away branch carrying a one-job pipeline is created in the project,
    the executor's containers are sampled while the job runs, and the branch and
    its pipelines are removed afterwards. Both container types must be attached
    only to the dedicated network, never to ``host`` or the default bridge.

    Args:
        host: Testinfra host connection.

    Returns:
        Dict with keys: name, success, fields, failures, error.
    """
    config = get_gitlab_config(host)
    payload = json.dumps({
        "branch": "__BRANCH__",
        "commit_message": "fvt: runner network probe",
        "actions": [{"action": "update", "file_path": GITLAB_RUNNER_PROBE_CI_FILE,
                     "content": GITLAB_RUNNER_PROBE_CI_CONTENT}],
    })
    token = get_gitlab_root_token(host)
    if not token["success"]:
        return summarize_probes("gitlab_runner_job_network",
                                [("Executor probe job", token["error"], False)])
    command = CMDS["runner_job_network_probe"].format(
        ca=shlex.quote(GITLAB_CA_CERT),
        gitlab_host=shlex.quote(url_host(config.get("gitlab_host", ""))),
        project=shlex.quote(f"root%2F{config.get('gitlab_project_name', _DEFAULT_PROJECT)}"),
        ref=shlex.quote(config.get("default_branch", _DEFAULT_BRANCH)),
        branch_prefix=GITLAB_RUNNER_PROBE_BRANCH_PREFIX,
        payload=shlex.quote(payload),
        timeout=GITLAB_RUNNER_PROBE_TIMEOUT_SECONDS,
        error_prefix=GITLAB_RUNNER_PROBE_ERROR_PREFIX,
        build_type=GITLAB_RUNNER_JOB_BUILD_TYPE,
        helper_type=GITLAB_RUNNER_JOB_HELPER_TYPE,
    )
    outcome = ssh_to_gitlab(host, command, stdin_text=token["token"] + "\n")
    lines = outcome.get("stdout", "").strip().splitlines() if outcome.get("success") else []
    if not lines or any(line.startswith(GITLAB_RUNNER_PROBE_ERROR_PREFIX) for line in lines):
        state = lines[0] if lines else outcome.get("error") or "no job container observed"
        return summarize_probes("gitlab_runner_job_network", [("Executor probe job", state, False)])
    observed = {}
    for line in lines:
        kind, _, rest = line.partition("|")
        mode, _, networks = rest.partition("|")
        observed[kind] = (mode, networks.split())
    probes: List[Probe] = []
    for kind in (GITLAB_RUNNER_JOB_BUILD_TYPE, GITLAB_RUNNER_JOB_HELPER_TYPE):
        mode, attached = observed.get(kind, ("", []))
        isolated = (GITLAB_RUNNER_NETWORK_NAME in attached and mode != _HOST_NETWORK_MODE
                    and attached == [GITLAB_RUNNER_NETWORK_NAME])
        state = f"mode={mode} networks={' '.join(attached)}" if kind in observed else "NOT OBSERVED"
        probes.append((f"Executor {kind} container network", state, isolated))
    return summarize_probes("gitlab_runner_job_network", probes)
