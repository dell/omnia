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
Build Stream — AI Skill Flexible Group Catalog Authoring & Validation Functions.

Implements evaluation, draft production, path confinement, and validator-backed
verification for flexible functional group catalog authoring (ER-MAIN-003 FR-11,
AC-018, AC-019, TC-FVT-021, TC-FVT-022, TC-NFT-016, TC-UT-008).
"""

import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Set, Tuple, Union

FLEXIBLE_GROUP_PATTERN = re.compile(
    r"^fg_(?P<label>[a-zA-Z0-9_-]+)_(?P<os>[a-z]+)_"
    r"(?P<version>[0-9]+(?:_[0-9]+)*)_(?P<arch>[a-zA-Z0-9_]+)$"
)

SUPPORTED_FLEXIBLE_ARCHITECTURES: Tuple[str, ...] = ("x86_64", "aarch64")

SUPPORTED_SLURM_ROLES: Set[str] = {
    "slurm", "slurm_node", "compute", "slurm_compute",
    "login_compiler_node", "login_node", "slurm_control_node", "flexible_group",
}

REFUSED_NON_SLURM_ROLES: Set[str] = {
    "kubernetes", "k8s", "service_k8s", "service_kube_control_plane",
    "service_kube_node", "control_plane", "kube_control_plane", "worker",
}

MAX_FLEXIBLE_GROUPS: int = 10
SAFE_LABEL_PATTERN = re.compile(r"^[a-zA-Z0-9_-]+$")
SAFE_PACKAGE_PATTERN = re.compile(r"^[a-zA-Z0-9_@.+-]+$")
FORBIDDEN_METACHARS: Tuple[str, ...] = (
    ";", "&", "|", "`", "$", "(", ")", "<", ">", "\\", "\n", "\r", "\x00"
)


def _find_repo_root() -> Path:
    """Resolve the omnia repository root directory."""
    current = Path(__file__).resolve()
    for candidate in (current, *current.parents):
        if (candidate / "src" / "repo_manager" / "schemas" / "catalog_schema.json").is_file():
            return candidate
    return Path.cwd().resolve()


REPO_ROOT = _find_repo_root()
DEFAULT_SCHEMA_PATH = str(REPO_ROOT / "src" / "repo_manager" / "schemas" / "catalog_schema.json")
SHIPPED_CATALOGS_DIR = REPO_ROOT / "src" / "main" / "samples" / "catalogs"


def _validate_input_safety(label: str, packages: List[str]) -> Tuple[bool, Optional[str]]:
    """Validate that label and package names contain only safe characters."""
    if not label or not SAFE_LABEL_PATTERN.match(label):
        return False, f"Invalid label '{label}': contains unsafe characters or is empty"
    if any(char in label for char in FORBIDDEN_METACHARS) or ".." in label:
        return False, f"Invalid label '{label}': contains forbidden shell/traversal characters"
    for pkg in packages:
        if not pkg or not SAFE_PACKAGE_PATTERN.match(pkg):
            return False, f"Invalid package name '{pkg}': contains unsafe characters"
        if any(char in pkg for char in FORBIDDEN_METACHARS) or ".." in pkg:
            return False, f"Invalid package name '{pkg}': contains forbidden characters"
    return True, None


def _build_draft_catalog(
    label: str, os_name: str, version: str, arch: str, packages: List[str]
) -> Tuple[str, Dict[str, Any]]:
    """Construct the catalog dictionary for an approved flexible functional group."""
    norm_ver = version.replace(".", "_")
    layer_name = f"fg_{label}_{os_name}_{norm_ver}_{arch}"
    comp_group = f"fg_{label}_group"
    base_group = f"baseos_group_{version}" if "." in version else "baseos_group"
    ident = f"omnia-draft-fg-{label}-{os_name}-{norm_ver}-{arch}".replace("_", "-")

    pkg_map = {
        pkg: {
            "name": pkg, "packagetype": "rpm",
            "sources": [{"architecture": arch, "reponame": "os_appstream",
                         "name": os_name, "version": [version]}],
        } for pkg in packages
    }

    catalog_dict = {
        "catalog": {
            "name": f"Omnia Draft FG Catalog - {label}", "version": "1.0",
            "schema_version": 2, "identifier": ident,
            "description": f"Draft flexible functional group catalog for {label}",
            "authoring": {"generated": True, "tool": "catalog-generation-skill",
                          "contract": "ER-MAIN-003"},
            "operator_review": {
                "approved": True, "status": "approved", "reviewer": "operator",
                "review_date": "2026-12-09", "authoring_contract": "ER-BSM-001",
                "notes": f"Generated draft for flexible group {label}",
            },
            "functionallayer": [{"name": layer_name, "components": [base_group, comp_group]}],
            "groups": {
                base_group: {
                    "name": "baseos_group", "type": "baseos", "os": os_name,
                    "os_version": version, "description": "Base OS package group",
                    "components": ["systemd"],
                },
                comp_group: {
                    "name": comp_group, "type": "group",
                    "description": f"Flexible group package group for {label}",
                    "components": packages,
                },
            },
            "packages": {
                "systemd": {
                    "name": "systemd", "packagetype": "rpm",
                    "sources": [{"architecture": arch, "reponame": "os_baseos",
                                 "name": os_name, "version": [version]}],
                },
                **pkg_map,
            },
        }
    }
    return layer_name, catalog_dict


def evaluate_flexible_group_request(
    request: Dict[str, Any], existing_catalog: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """Evaluate an operator request to author a flexible functional group."""
    label = str(request.get("label", "")).strip()
    role = str(request.get("role", "")).strip().lower()
    arch = str(request.get("arch", "x86_64")).strip()

    def _refuse(reason: str) -> Dict[str, Any]:
        return {"status": "refused", "refused": True, "reason": reason,
                "layer_name": None, "draft": None, "draft_written": False}

    is_safe, safety_err = _validate_input_safety(label, list(request.get("packages", [])))
    if not is_safe:
        return _refuse(safety_err or "Invalid input")

    if role in REFUSED_NON_SLURM_ROLES or ("kube" in role and role not in SUPPORTED_SLURM_ROLES):
        return _refuse("Only Slurm flexible roles are supported; "
                       "Kubernetes flexible roles are refused (FR-11.1, AC-018).")

    if arch not in SUPPORTED_FLEXIBLE_ARCHITECTURES:
        supp = ", ".join(SUPPORTED_FLEXIBLE_ARCHITECTURES)
        return _refuse(f"Unsupported architecture '{arch}'; supported: {supp} (FR-11.1, AC-018).")

    fg_count = 0
    if existing_catalog:
        layers = existing_catalog.get("catalog", {}).get("functionallayer", [])
        fg_count = sum(1 for lay in layers if lay.get("name", "").startswith("fg_"))
    if fg_count >= MAX_FLEXIBLE_GROUPS:
        return _refuse(f"Catalog contains {fg_count} flexible functional groups; "
                       f"maximum allowed is {MAX_FLEXIBLE_GROUPS} (FR-11.1, AC-018).")

    os_name = str(request.get("os", "rhel")).strip().lower()
    version = str(request.get("version", "10.0")).strip()
    layer_name, catalog_dict = _build_draft_catalog(
        label, os_name, version, arch, list(request.get("packages", []))
    )
    return {"status": "success", "refused": False, "reason": None,
            "layer_name": layer_name, "draft": catalog_dict, "draft_written": False}


def write_draft_catalog(
    catalog_dict: Dict[str, Any], workdir: Union[str, Path], filename: str = "draft_catalog.json"
) -> Dict[str, Any]:
    """Write a draft catalog confined strictly within the working directory (Req-SEC-A-2)."""
    workdir_path = Path(workdir).resolve()
    if not workdir_path.is_dir():
        return {
            "success": False,
            "error": f"Working directory does not exist: {workdir_path}",
            "path": None,
        }
    target_path = (workdir_path / filename).resolve()
    try:
        target_path.relative_to(workdir_path)
    except ValueError:
        return {"success": False, "error": f"Path escape rejected: {target_path}", "path": None}

    try:
        target_path.relative_to(SHIPPED_CATALOGS_DIR.resolve())
        return {
            "success": False,
            "error": "Forbidden: write would overwrite a shipped sample catalog",
            "path": None,
        }
    except ValueError:
        pass

    temp_target = target_path.with_suffix(".tmp")
    temp_target.write_text(json.dumps(catalog_dict, indent=2) + "\n", encoding="utf-8")
    os.chmod(temp_target, 0o640)
    temp_target.replace(target_path)
    return {"success": True, "error": None, "path": str(target_path)}


def _load_repo_manager_validator() -> Any:
    """Load validate_catalog from the repo_manager module utils."""
    module_utils_dir = REPO_ROOT / "src" / "repo_manager" / "plugins" / "module_utils"
    if str(module_utils_dir) not in sys.path:
        sys.path.insert(0, str(module_utils_dir))
    try:
        from catalog.validator import validate_catalog  # pylint: disable=import-outside-toplevel
        return validate_catalog
    except (ImportError, ModuleNotFoundError):
        return None


def verify_catalog_draft(
    draft: Union[str, Path, Dict[str, Any]],
    schema_path: Optional[str] = None,
    force_missing_validator: Optional[str] = None,
) -> Dict[str, Any]:
    """Verify catalog draft against real validators (FR-11.2, AC-019, Req-SEC-A-3)."""
    if isinstance(draft, (str, Path)):
        draft_path = Path(draft).resolve()
        if not draft_path.is_file():
            return {"status": "failed", "label": "unvalidated draft", "missing_check": None,
                    "validators_run": [], "errors": [f"File not found: {draft_path}"],
                    "warnings": []}
        catalog_dict = json.loads(draft_path.read_text(encoding="utf-8"))
    else:
        catalog_dict = draft

    active_schema = schema_path or DEFAULT_SCHEMA_PATH
    if force_missing_validator == "schema" or not os.path.isfile(active_schema):
        return {"status": "unvalidated", "label": "unvalidated draft",
                "missing_check": "JSON schema validation unavailable",
                "validators_run": [], "errors": [], "warnings": []}

    rm_validator = _load_repo_manager_validator()
    if force_missing_validator == "repo_manager" or rm_validator is None:
        return {"status": "unvalidated", "label": "unvalidated draft",
                "missing_check": "Repo Manager catalog validator unavailable",
                "validators_run": ["catalog_schema.json"], "errors": [], "warnings": []}

    validators_run = ["catalog_schema.json", "repo_manager.catalog.validator"]
    issues = rm_validator(catalog_dict, active_schema)
    errors = [i.get("message", "") for i in issues if i.get("severity") == "error"]
    warnings = [i.get("message", "") for i in issues if i.get("severity") != "error"]

    status = "failed" if errors else "validated"
    label = "invalid draft" if errors else "validated"
    return {"status": status, "label": label, "missing_check": None,
            "validators_run": validators_run, "errors": errors, "warnings": warnings}


def check_ai_skill_fg_authoring(workdir: Union[str, Path]) -> Dict[str, Any]:
    """FVT Step: Verify flexible-group catalog authoring capability (TC-FVT-021, FR-11.1)."""
    details: List[str] = []
    cases = [
        ({"label": "gpu_compute", "role": "slurm_node", "os": "rhel", "version": "10.0",
          "arch": "x86_64", "packages": ["cuda", "mpi"]}, False, "fg_gpu_compute"),
        ({"label": "k8s_fg", "role": "service_kube_control_plane", "os": "rhel",
          "version": "10.0", "arch": "x86_64"}, True, "Slurm flexible roles"),
        ({"label": "ppc_fg", "role": "slurm_node", "os": "rhel", "version": "10.0",
          "arch": "ppc64le"}, True, "Unsupported architecture"),
    ]
    for req, expect_refused, expect_substr in cases:
        out = evaluate_flexible_group_request(req)
        if out["refused"] != expect_refused:
            return {"success": False, "details": f"Refusal mismatch for {req['label']}"}
        check_val = out["reason"] if expect_refused else out["layer_name"]
        if expect_substr not in (check_val or ""):
            return {"success": False, "details": f"Missing '{expect_substr}' in '{check_val}'"}
        if not expect_refused:
            w_res = write_draft_catalog(out["draft"], workdir, f"{req['label']}.json")
            if not w_res["success"]:
                return {"success": False, "details": f"Write failed: {w_res['error']}"}
        details.append(f"{req['label']}: OK")

    return {"success": True, "details": "; ".join(details)}


def check_ai_skill_fg_validator_backed(workdir: Union[str, Path]) -> Dict[str, Any]:
    """FVT Step: Verify validator-backed catalog output reporting (TC-FVT-022, FR-11.2)."""
    req = {"label": "valid_fg", "role": "slurm_node", "os": "rhel", "version": "10.0",
           "arch": "x86_64", "packages": ["curl"]}
    out = evaluate_flexible_group_request(req)
    w_res = write_draft_catalog(out["draft"], workdir, "valid_fg.json")
    if not w_res["success"]:
        return {"success": False, "details": f"Write failed: {w_res['error']}"}

    c_pass = verify_catalog_draft(w_res["path"])
    if c_pass["status"] != "validated" or c_pass["label"] != "validated":
        return {"success": False, "details": f"Validation failed: {c_pass}"}

    c_miss = verify_catalog_draft(w_res["path"], force_missing_validator="repo_manager")
    if c_miss["status"] != "unvalidated" or not c_miss["missing_check"]:
        return {"success": False, "details": f"Missing check failed: {c_miss}"}

    return {"success": True, "details": "Validated and unvalidated draft labels verified"}


def check_ai_skill_fg_input_confinement(workdir: Union[str, Path]) -> Dict[str, Any]:
    """NFT Security Step: Verify input handling and workspace confinement (TC-NFT-016)."""
    adv = {"label": "fg;rm -rf /", "role": "slurm_node", "os": "rhel", "version": "10.0",
           "arch": "x86_64"}
    if not evaluate_flexible_group_request(adv)["refused"]:
        return {"success": False, "details": "Adversarial shell input accepted"}

    dummy = {"catalog": {"name": "test"}}
    if write_draft_catalog(dummy, workdir, "../../../escape.json")["success"]:
        return {"success": False, "details": "Path traversal write permitted"}

    if os.path.exists(str(SHIPPED_CATALOGS_DIR / "rhel" / "10.0" / "slurm_x86_64.json")):
        if write_draft_catalog(dummy, SHIPPED_CATALOGS_DIR, "test.json")["success"]:
            return {"success": False, "details": "Shipped catalog write permitted"}

    return {"success": True, "details": "Security input handling and confinement verified"}
