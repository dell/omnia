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

"""External OIM helpers for the Orchestrator external-contract flow (Phase 3).

Shared SSH/SFTP infrastructure (connection, remote playbook execution, SFTP
fetch, host-key verification) is imported from the canonical implementation
in ``test/image_build_manager/library/functions/contract_remote_func.py`` to
avoid code duplication and drift between the two domains.

Orchestrator-specific helpers (``run_remote_image_build_manager``,
``fetch_build_status``, ``update_orchestrator_config``) are defined here.
"""

import importlib.util
import os
import pathlib
from typing import Any, Dict, Optional

import yaml

# ── Load the canonical module from image_build_manager ─────────────────
# importlib.util avoids sys.path / sys.modules collisions between the two
# domains' ``library.functions`` packages.
_IMGBM_PATH = (pathlib.Path(__file__).resolve().parents[3]
               / "image_build_manager" / "library" / "functions"
               / "contract_remote_func.py")
_spec = importlib.util.spec_from_file_location("_imgbm_contract_remote", str(_IMGBM_PATH))
_imgbm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_imgbm)

# ── Re-export shared public API ────────────────────────────────────────
external_oim_secret = _imgbm.external_oim_secret
external_oim_config = _imgbm.external_oim_config
run_remote_repo_manager = _imgbm.run_remote_repo_manager
fetch_repo_status = _imgbm.fetch_repo_status
verify_remote_oim_ready = _imgbm.verify_remote_oim_ready

# Shared internals needed by orchestrator-specific functions below.
_connect = _imgbm._connect
_remote_env = _imgbm._remote_env
_run_remote_playbook = _imgbm._run_remote_playbook
_SSH_ERRORS = _imgbm._SSH_ERRORS
_BUILD_STATUS_FILENAME = _imgbm._BUILD_STATUS_FILENAME

# ── Orchestrator-specific constants ────────────────────────────────────
_IMGBM_DEFAULT_TIMEOUT = 7200  # full image_build_manager run


# ── Orchestrator-specific helpers ──────────────────────────────────────

def run_remote_image_build_manager(
    oim_cfg: Dict[str, Any], password: str, tags: str = "prepare,build",
    timeout: Optional[int] = None, log_callback=None,
) -> Dict[str, Any]:
    """Run ``image_build_manager.yml --tags <tags>`` on the external OIM (OIM1)."""
    return _run_remote_playbook(oim_cfg, password, "image_build_manager",
                                "image_build_manager.yml", tags,
                                timeout or _IMGBM_DEFAULT_TIMEOUT, log_callback)


def fetch_build_status(
    oim_cfg: Dict[str, Any], password: str, local_dest: str,
) -> Dict[str, Any]:
    """Fetch ``build_status.yml`` from the external OIM by SFTP.

    Returns ``{success, path, remote_path[, error]}``.
    """
    remote_path = ""

    def outcome(error: str = "", path: str = "") -> Dict[str, Any]:
        out = {"success": not error, "path": path, "remote_path": remote_path}
        return {**out, "error": error} if error else out

    try:
        client = _connect(oim_cfg, password)
    except _SSH_ERRORS as exc:
        return outcome(f"SSH connection failed: {exc}")
    try:
        data_path = _remote_env(client, oim_cfg).get("OMNIA_DATA_PATH", "")
        if not data_path:
            return outcome("no OMNIA_DATA_PATH in omnia.env on the external OIM")
        remote_path = os.path.join(data_path, "image_build_manager", "output",
                                   oim_cfg["project_name"], _BUILD_STATUS_FILENAME)
        sftp = client.open_sftp()
        os.makedirs(local_dest, exist_ok=True)
        local_path = os.path.join(local_dest, _BUILD_STATUS_FILENAME)
        try:
            sftp.get(remote_path, local_path)
        except FileNotFoundError:
            return outcome(f"build_status.yml not found on external OIM at {remote_path}")
        with open(local_path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        if not isinstance(data, dict) or "overall_status" not in data:
            return outcome("Fetched file is not a valid build_status.yml", local_path)
        sftp.close()
        return outcome(path=local_path)
    except (*_SSH_ERRORS, yaml.YAMLError) as exc:
        return outcome(str(exc))
    finally:
        client.close()


def update_orchestrator_config(
    repo_status_path: str, build_status_path: str,
    config_path: str = "",
) -> Dict[str, Any]:
    """Update the orchestrator config to point at the fetched external contracts.

    If *config_path* is empty, it defaults to
    ``$OMNIA_DATA_PATH/orchestrator/input/project_default/orchestrator_config.yml``.

    Returns ``{success, config_path, error}``.
    """
    if not config_path:
        data_path = os.environ.get("OMNIA_DATA_PATH", "/opt/omnia")
        config_path = os.path.join(data_path, "orchestrator", "input",
                                   "project_default", "orchestrator_config.yml")
    try:
        with open(config_path, "r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
        data["repo_manager_output_path"] = repo_status_path
        data["image_build_manager_output_path"] = build_status_path
        with open(config_path, "w", encoding="utf-8") as fh:
            yaml.dump(data, fh, default_flow_style=False)
    except (OSError, yaml.YAMLError) as exc:
        return {"success": False, "config_path": config_path, "error": str(exc)}
    return {"success": True, "config_path": config_path, "error": ""}
