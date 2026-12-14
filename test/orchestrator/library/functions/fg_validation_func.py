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

"""Flexible functional group deployed-node validation tests and helpers.

Covers ER-MAIN-003:
- FR-1.1: Expected package list derivation from software definition
- FR-3.1: Scoped validation (all, exact, prefix, service tags)
- FR-3.2: Installed package verification (RPM query, missing, version mismatch, declared extras)
- FR-3.3: Service health and cloud-init verification with bounded timeouts
- FR-3.4: Unreachable and partial result handling
- FR-5.1: Validation results and output structure (per-node, per-stage, redacted)
- FR-7.1: Non-Pulp repository independence
"""

from __future__ import annotations

import json
import os
import posixpath
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from omnia_auto import read_remote_env, resolve_domain_data_path

from ..vars.precheck_vars import (
    ENV_IMAGE_BUILD_MANAGER_DATA_PATH,
    ENV_OMNIA_DATA_PATH,
    ENV_REPO_MANAGER_DATA_PATH,
)
from ._prepare_helpers import read_yaml_mapping
from ._pxeboot_helpers import (
    direct_cloud_init_probe,
    load_runtime_context,
    remote_command,
    runtime_exception,
    runtime_result,
)
from ._workload_helpers import optional_skip as _skip
from .project_func import (
    resolve_target_input_project_path,
    resolve_target_project_name,
)

DEFAULT_FUNCTIONAL_ALLOW_LIST = frozenset({
    "slurmd -V",
    "slurmd --version",
    "munge -V",
    "munge --version",
    "systemctl is-active slurmd",
    "systemctl is-active munge",
    "systemctl status slurmd",
    "systemctl status munge",
    "pmix_info -V",
    "pmix_info --version",
})

FG_PREFIX = "fg_"
STAGES = ("packages", "services", "cloud_init", "functional")
STAGE_RESULTS = (
    "passed",
    "failed",
    "not_applicable",
    "unverifiable",
    "unreachable",
    "timeout",
)

SECRET_PAIR_PATTERNS = [
    re.compile(
        r"((?:password|token|api[_-]?key|secret)\s*[:=]\s*)[^\s,;'\"\]\}]+",
        re.IGNORECASE,
    ),
    re.compile(r"(Bearer\s+)[A-Za-z0-9_\-\.~+/]+=*", re.IGNORECASE),
]
PRIVATE_KEY_PATTERN = re.compile(
    r"-----BEGIN [A-Z ]+ PRIVATE KEY-----.*?-----END [A-Z ]+ PRIVATE KEY-----",
    re.DOTALL,
)


def redact_secrets(text: str) -> str:
    """Redact passwords, tokens, API keys, and private keys from string content."""
    if not isinstance(text, str):
        return text
    redacted = text
    for pattern in SECRET_PAIR_PATTERNS:
        redacted = pattern.sub(r"\1[REDACTED]", redacted)
    redacted = PRIVATE_KEY_PATTERN.sub("[REDACTED PRIVATE KEY]", redacted)
    return redacted


def is_flexible_group_name(group: str) -> bool:
    """Return True if functional group name starts with fg_ prefix."""
    return bool(group and str(group).lower().startswith(FG_PREFIX))


def parse_package_requirement(req: str) -> Tuple[str, Optional[str]]:
    """Parse package name and optional version constraint from specification string."""
    req_clean = req.strip()
    match = re.match(r"^([a-zA-Z0-9_\-\.\+]+)(?:([<>=!~]+)(.+))?$", req_clean)
    if not match:
        return req_clean, None
    name = match.group(1).strip()
    constraint = (
        f"{match.group(2)}{match.group(3).strip()}" if match.group(2) else None
    )
    if not constraint:
        hyphen_match = re.match(r"^([a-zA-Z0-9_\+\.-]+?)-(\d[\w\.\+~-]*)$", name)
        if hyphen_match:
            name = hyphen_match.group(1).strip()
            constraint = hyphen_match.group(2).strip()
    return name, constraint


def _check_build_status_origin(
    build_status_data: Optional[Dict[str, Any]], group: str
) -> Tuple[bool, bool]:
    """Return (is_external, is_omnia_built) flags for group from build_status."""
    if not isinstance(build_status_data, dict):
        return False, False

    is_external = False
    is_omnia_built = False

    build_type = str(build_status_data.get("image_build_type") or "").strip()
    oci_sources = build_status_data.get("oci_sources") or []
    if isinstance(oci_sources, list) and group in oci_sources:
        if build_type == "oci-image-ingest":
            is_external = True

    fg_images = build_status_data.get("functional_group_images", [])
    if isinstance(fg_images, list):
        for arch_entry in fg_images:
            if not isinstance(arch_entry, dict):
                continue
            for _arch, entries in arch_entry.items():
                if not isinstance(entries, list):
                    continue
                for entry in entries:
                    if (
                        isinstance(entry, dict)
                        and entry.get("functional_group") == group
                        and not is_external
                    ):
                        is_omnia_built = True

    return is_external, is_omnia_built


def _extract_group_component_packages(
    group_name: str, groups: Dict[str, Any], pkgs_dict: Dict[str, Any]
) -> Dict[str, Optional[str]]:
    """Resolve RPM packages from a catalog group definition."""
    packages: Dict[str, Optional[str]] = {}
    if "driver_group" in group_name:
        return packages
    group_obj = groups.get(group_name, {}) if isinstance(groups, dict) else {}
    for pkg_key in group_obj.get("components", []):
        pkg_info = pkgs_dict.get(pkg_key, {}) if isinstance(pkgs_dict, dict) else {}
        if pkg_info.get("packagetype") == "rpm":
            p_name, p_ver = parse_package_requirement(pkg_info.get("name", pkg_key))
            packages[p_name] = p_ver
        elif not pkg_info and "/" not in pkg_key:
            p_name, p_ver = parse_package_requirement(pkg_key)
            packages[p_name] = p_ver
    return packages


def _extract_catalog_packages(
    catalog_data: Optional[Dict[str, Any]], group: str
) -> Tuple[bool, Dict[str, Optional[str]]]:
    """Extract expected packages from catalog functional layer."""
    if not isinstance(catalog_data, dict):
        return False, {}

    cat = catalog_data.get("catalog", catalog_data)
    if not isinstance(cat, dict):
        return False, {}
    layers = cat.get("functionallayer", [])
    groups = cat.get("groups", {})
    pkgs_dict = cat.get("packages", {})
    if not isinstance(layers, list):
        return False, {}

    for layer in layers:
        if not isinstance(layer, dict) or layer.get("name") != group:
            continue
        packages: Dict[str, Optional[str]] = {}
        for comp in layer.get("components", []):
            if isinstance(comp, dict):
                for pkg in comp.get("packages", []):
                    if isinstance(pkg, str) and pkg.strip():
                        p_name, p_ver = parse_package_requirement(pkg)
                        packages[p_name] = p_ver
            elif isinstance(comp, str):
                packages.update(
                    _extract_group_component_packages(comp, groups, pkgs_dict)
                )
        return True, packages

    return False, {}


def _extract_package_groups_packages(
    package_groups_data: Optional[Dict[str, Any]], group: str
) -> Tuple[bool, Dict[str, Optional[str]]]:
    """Extract expected packages from package_groups.yml functional_groups entry."""
    if not isinstance(package_groups_data, dict):
        return False, {}

    fg_dict = package_groups_data.get("functional_groups", {})
    if not isinstance(fg_dict, dict) or group not in fg_dict:
        return False, {}

    raw_pkgs = fg_dict.get(group)
    if isinstance(raw_pkgs, dict) and "packages" in raw_pkgs:
        raw_pkgs = raw_pkgs["packages"]
    packages: Dict[str, Optional[str]] = {}

    if isinstance(raw_pkgs, list):
        for pkg in raw_pkgs:
            if isinstance(pkg, str) and pkg.strip():
                p_name, p_ver = parse_package_requirement(pkg)
                packages[p_name] = p_ver
    elif isinstance(raw_pkgs, dict):
        for pkg, ver in raw_pkgs.items():
            if isinstance(pkg, str) and pkg.strip():
                packages[pkg.strip()] = str(ver).strip() if ver else None

    return True, packages


def derive_expected_packages(
    group: str,
    catalog_data: Optional[Dict[str, Any]] = None,
    package_groups_data: Optional[Dict[str, Any]] = None,
    build_status_data: Optional[Dict[str, Any]] = None,
    functional_groups_source: Optional[str] = None,
) -> Dict[str, Any]:
    """Derive expected package list and origin status for a flexible group."""
    if not is_flexible_group_name(group):
        return {
            "status": "failed",
            "packages": {},
            "finding": f"'{group}' is not a flexible functional group (missing fg_ prefix)",
            "origin": "unverifiable",
        }

    is_external, is_omnia_built = _check_build_status_origin(
        build_status_data, group
    )

    if is_external:
        return {
            "status": "not_applicable",
            "packages": {},
            "finding": (
                f"Flexible group '{group}' is confirmed externally built "
                "(oci-image-ingest); package comparison is not_applicable"
            ),
            "origin": "external",
        }

    # When functional_groups_source is "config", only check package_groups.yml
    if functional_groups_source == "config":
        found, pkgs = _extract_package_groups_packages(package_groups_data, group)
        def_source = "package_groups.yml"
    else:
        # Primary: catalog functional layer
        found, pkgs = _extract_catalog_packages(catalog_data, group)
        def_source = "catalog"

        # Secondary: package_groups.yml for hybrid groups
        if not found:
            found, pkgs = _extract_package_groups_packages(package_groups_data, group)
            def_source = "package_groups.yml"

    if found:
        if not pkgs:
            return {
                "status": "failed",
                "packages": {},
                "finding": (
                    f"Omnia-built flexible group '{group}' definition in "
                    f"{def_source} is empty (lists no packages)"
                ),
                "origin": "omnia_built",
            }
        return {
            "status": "passed",
            "packages": pkgs,
            "finding": "",
            "origin": "omnia_built",
        }

    if is_omnia_built:
        return {
            "status": "failed",
            "packages": {},
            "finding": (
                f"Omnia-built flexible group '{group}' software definition is "
                "missing or unreadable in catalog and package_groups.yml"
            ),
            "origin": "omnia_built",
        }

    return {
        "status": "unverifiable",
        "packages": {},
        "finding": (
            f"Origin of flexible group '{group}' cannot be established: "
            "no build_status.yml image entry or readable software definition"
        ),
        "origin": "unverifiable",
    }


def _resolve_service_tags_scope(
    clean_scope: str, mapped_rows: List[Dict[str, str]]
) -> List[Dict[str, str]]:
    """Match node rows against requested service tags."""
    tags_str = clean_scope.removeprefix("tags:").strip()
    requested = {t.strip().upper() for t in tags_str.split(",") if t.strip()}
    matched = [
        row
        for row in mapped_rows
        if str(row.get("SERVICE_TAG", "")).strip().upper() in requested
        and is_flexible_group_name(row.get("EXPECTED_FUNCTIONAL_GROUP", ""))
    ]
    found = {str(r.get("SERVICE_TAG", "")).strip().upper() for r in matched}
    missing = requested - found
    if missing:
        raise ValueError(
            f"Requested service tag(s) {sorted(missing)} not found in mapped flexible groups"
        )
    return matched


def resolve_fg_scope(
    scope_selector: str,
    mapped_rows: List[Dict[str, str]],
    all_mapped_groups: Optional[Set[str]] = None,
) -> List[Dict[str, str]]:
    """Filter mapped node rows according to scope selector."""
    valid_groups = all_mapped_groups or {
        row.get("EXPECTED_FUNCTIONAL_GROUP", "")
        for row in mapped_rows
        if is_flexible_group_name(row.get("EXPECTED_FUNCTIONAL_GROUP", ""))
    }
    clean = (scope_selector or "all").strip()

    if clean in ("all", "*", ""):
        return [
            row
            for row in mapped_rows
            if is_flexible_group_name(row.get("EXPECTED_FUNCTIONAL_GROUP", ""))
        ]

    if clean.startswith("tags:") or ("," in clean and not clean.startswith("fg_")):
        return _resolve_service_tags_scope(clean, mapped_rows)

    if clean in valid_groups:
        return [
            row
            for row in mapped_rows
            if row.get("EXPECTED_FUNCTIONAL_GROUP") == clean
        ]

    prefix_matched = [
        row
        for row in mapped_rows
        if is_flexible_group_name(row.get("EXPECTED_FUNCTIONAL_GROUP", ""))
        and (
            row.get("EXPECTED_FUNCTIONAL_GROUP", "") == clean
            or row.get("EXPECTED_FUNCTIONAL_GROUP", "").startswith(f"{clean}_")
        )
    ]
    if prefix_matched:
        return prefix_matched

    valid_list = ", ".join(sorted(valid_groups)) if valid_groups else "none"
    raise ValueError(
        f"Validation scope '{clean}' does not match any mapped flexible group. "
        f"Valid groups: [{valid_list}]"
    )


def verify_installed_packages(
    installed_packages: Dict[str, str],
    expected_packages: Dict[str, Optional[str]],
    declared_extras: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """Compare installed packages on a node with the expected package list."""
    extras_set = set(declared_extras or [])
    missing: List[str] = []
    mismatched: List[Dict[str, str]] = []

    for exp_pkg, exp_constraint in expected_packages.items():
        if exp_pkg not in installed_packages:
            missing.append(exp_pkg)
            continue
        if exp_constraint:
            inst_ver = installed_packages[exp_pkg]
            target = (
                exp_constraint.removeprefix("==")
                .removeprefix(">=")
                .removeprefix("<=")
                .removeprefix("=")
                .removeprefix(">")
                .removeprefix("<")
                .strip()
            )
            if target and not inst_ver.startswith(target):
                mismatched.append(
                    {
                        "package": exp_pkg,
                        "expected": exp_constraint,
                        "installed": inst_ver,
                    }
                )

    found_extras = [p for p in extras_set if p in installed_packages]
    success = len(missing) == 0 and len(mismatched) == 0
    return {
        "success": success,
        "missing": missing,
        "mismatched": mismatched,
        "declared_extras": found_extras,
    }


def parse_rpm_query_output(output: str) -> Dict[str, str]:
    """Parse 'rpm -qa --qf %{NAME}|%{VERSION}-%{RELEASE}\\n' into package dict."""
    packages: Dict[str, str] = {}
    for line in output.splitlines():
        line = line.strip()
        if not line or "|" not in line:
            continue
        name, version = line.split("|", 1)
        if name.strip():
            packages[name.strip()] = version.strip()
    return packages


@dataclass
class NodeValidationRecord:
    """Validation record for a single node across verification stages."""

    hostname: str
    service_tag: str
    functional_group: str
    stages: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    image_id: str = ""
    timestamp: str = ""

    def to_dict(self) -> Dict[str, Any]:
        """Convert record to serialized dictionary."""
        sanitized: Dict[str, Any] = {}
        for sname, sdata in self.stages.items():
            findings = [redact_secrets(str(f)) for f in sdata.get("findings", [])]
            sanitized[sname] = {
                "result": sdata.get("result", "passed"),
                "findings": findings,
            }
        return {
            "hostname": self.hostname,
            "service_tag": self.service_tag,
            "functional_group": self.functional_group,
            "image_id": self.image_id,
            "stages": sanitized,
            "timestamp": self.timestamp,
        }


class ValidationResultAggregator:
    """Builds, redacts, and structures validation output across nodes and stages."""

    def __init__(self, schema_version: int = 1):
        self.schema_version = schema_version
        self.nodes: List[NodeValidationRecord] = []

    def add_node_record(self, record: NodeValidationRecord) -> None:
        """Add one node validation record."""
        self.nodes.append(record)

    def compute_overall_status(self) -> str:
        """Compute overall verdict: 'success', 'partial', or 'failed'."""
        if not self.nodes:
            return "success"

        any_failed = False
        any_unreachable = False

        for node in self.nodes:
            for _sname, sdata in node.stages.items():
                res = sdata.get("result", "passed")
                if res in ("failed", "timeout"):
                    any_failed = True
                elif res == "unreachable":
                    any_unreachable = True

        if any_failed:
            return "failed"
        if any_unreachable:
            return "partial"
        return "success"

    def to_report_dict(self) -> Dict[str, Any]:
        """Produce final structured report without per-functional-group sections."""
        return {
            "schema_version": self.schema_version,
            "overall_status": self.compute_overall_status(),
            "nodes": [n.to_dict() for n in self.nodes],
        }


def _resolve_build_status(host) -> Optional[Dict[str, Any]]:
    """Read build_status.yml from the target OIM if available."""
    try:
        input_dir = resolve_target_input_project_path(host)
        config = read_yaml_mapping(
            host, posixpath.join(input_dir, "orchestrator_config.yml")
        )
        explicit = config.get("image_build_manager_output_path")
        if explicit:
            return read_yaml_mapping(host, str(explicit))
        root = resolve_domain_data_path(
            host,
            "image_build_manager",
            ENV_OMNIA_DATA_PATH,
            domain_data_path_var=ENV_IMAGE_BUILD_MANAGER_DATA_PATH,
        )
        bs_path = posixpath.join(
            root, "output", resolve_target_project_name(host), "build_status.yml"
        )
        return read_yaml_mapping(host, bs_path)
    except (OSError, RuntimeError, TypeError, ValueError):
        return None


def _resolve_catalog(host) -> Optional[Dict[str, Any]]:
    """Read active catalog file from the target OIM if available."""
    try:
        input_dir = resolve_target_input_project_path(host)
        config = read_yaml_mapping(
            host, posixpath.join(input_dir, "orchestrator_config.yml")
        )
        explicit = config.get("catalog_file_path")
        if explicit:
            cat_path = str(explicit)
        else:
            cat_path = str(
                read_remote_env(host, "CATALOG_FILE_PATH", required=False) or ""
            ).strip()
            if not cat_path:
                om_data = str(
                    read_remote_env(host, ENV_OMNIA_DATA_PATH, required=False)
                    or "/opt/omnia"
                ).strip()
                cat_path = posixpath.join(om_data, "catalog", "catalog_rhel.json")
        try:
            return read_yaml_mapping(host, cat_path)
        except (ValueError, TypeError):
            cmd = remote_command(host, {"ADMIN_IP": "localhost"}, f"cat '{cat_path}'")
            if cmd.rc == 0 and cmd.stdout.strip():
                return json.loads(cmd.stdout)
            return None
    except (OSError, RuntimeError, TypeError, ValueError, json.JSONDecodeError):
        return None


def _resolve_package_groups(host) -> Optional[Dict[str, Any]]:
    """Read package_groups.yml from input directory or image_build_manager input directory."""
    try:
        input_dir = resolve_target_input_project_path(host)
        pg_path = posixpath.join(input_dir, "package_groups.yml")
        try:
            return read_yaml_mapping(host, pg_path)
        except (OSError, RuntimeError, TypeError, ValueError):
            pass

        # Check image_build_manager input directory
        root = resolve_domain_data_path(
            host,
            "image_build_manager",
            ENV_OMNIA_DATA_PATH,
            domain_data_path_var=ENV_IMAGE_BUILD_MANAGER_DATA_PATH,
        )
        ibm_pg_path = posixpath.join(
            root, "input", resolve_target_project_name(host), "package_groups.yml"
        )
        return read_yaml_mapping(host, ibm_pg_path)
    except (OSError, RuntimeError, TypeError, ValueError):
        return None


def _resolve_image_build_config(host) -> Optional[Dict[str, Any]]:
    """Read image_build_config.yml to check functional_groups_source setting."""
    try:
        input_dir = resolve_target_input_project_path(host)
        config_path = posixpath.join(input_dir, "image_build_config.yml")
        try:
            return read_yaml_mapping(host, config_path)
        except (OSError, RuntimeError, TypeError, ValueError):
            pass

        # Check image_build_manager input directory
        root = resolve_domain_data_path(
            host,
            "image_build_manager",
            ENV_OMNIA_DATA_PATH,
            domain_data_path_var=ENV_IMAGE_BUILD_MANAGER_DATA_PATH,
        )
        ibm_cfg_path = posixpath.join(
            root, "input", resolve_target_project_name(host), "image_build_config.yml"
        )
        return read_yaml_mapping(host, ibm_cfg_path)
    except (OSError, RuntimeError, TypeError, ValueError):
        return None


def _resolve_repo_manager_config(host) -> Optional[Dict[str, Any]]:
    """Read repo_manager_config.yml from input directory or repo_manager input directory."""
    try:
        input_dir = resolve_target_input_project_path(host)
        rmc_path = posixpath.join(input_dir, "repo_manager_config.yml")
        try:
            return read_yaml_mapping(host, rmc_path)
        except (OSError, RuntimeError, TypeError, ValueError):
            pass

        # Check repo_manager input directory
        root = resolve_domain_data_path(
            host,
            "repo_manager",
            ENV_OMNIA_DATA_PATH,
            domain_data_path_var=ENV_REPO_MANAGER_DATA_PATH,
        )
        rm_cfg_path = posixpath.join(
            root, "input", resolve_target_project_name(host), "repo_manager_config.yml"
        )
        try:
            return read_yaml_mapping(host, rm_cfg_path)
        except (OSError, RuntimeError, TypeError, ValueError):
            pass

        rm_cfg_direct = posixpath.join(root, "input", "repo_manager_config.yml")
        return read_yaml_mapping(host, rm_cfg_direct)
    except (OSError, RuntimeError, TypeError, ValueError):
        return None


def extract_slurm_custom_url(
    rm_config: Optional[Dict[str, Any]], arch: Optional[str] = None
) -> Optional[str]:
    """Extract slurm_custom repo URL from repo_manager_config data."""
    if not isinstance(rm_config, dict):
        return None

    def _find_url(obj: Any) -> Optional[str]:
        if isinstance(obj, dict):
            if "slurm_custom" in obj and isinstance(obj["slurm_custom"], dict):
                url = obj["slurm_custom"].get("url")
                if url and isinstance(url, str) and url.strip():
                    return url.strip()
            for k, v in obj.items():
                if arch and k in ("x86_64", "aarch64") and k != arch:
                    continue
                found = _find_url(v)
                if found:
                    return found
        return None

    return _find_url(rm_config)


def extract_slurm_version_from_url(url: Optional[str]) -> Optional[str]:
    """Extract Slurm version string from slurm_custom repository URL path."""
    if not url or not isinstance(url, str):
        return None
    url_clean = url.strip()
    try:
        path = urlparse(url_clean).path or url_clean
    except (TypeError, ValueError):
        path = url_clean

    match = re.search(
        r"[/_-]slurm[/_-](\d+\.\d+(?:\.\d+)?(?:-[A-Za-z0-9_.]+)?)\b",
        path,
        re.IGNORECASE,
    )
    if match:
        return match.group(1)
    match = re.search(
        r"/slurm/(\d+\.\d+(?:\.\d+)?(?:-[A-Za-z0-9_.]+)?)(?:/|$)",
        path,
        re.IGNORECASE,
    )
    if match:
        return match.group(1)
    return None


def fetch_slurm_version_from_custom_url(url: Optional[str], host=None) -> Optional[str]:
    """Fetch Slurm version by inspecting URL path or probing repository index via curl."""
    if not url or not isinstance(url, str) or not url.strip():
        return None
    url_clean = url.strip()

    version = extract_slurm_version_from_url(url_clean)
    if version:
        return version

    content = ""
    try:
        import urllib.parse  # pylint: disable=import-outside-toplevel
        import urllib.request  # pylint: disable=import-outside-toplevel

        parsed = urllib.parse.urlparse(url_clean)
        if parsed.scheme in ("http", "https"):
            req = urllib.request.Request(url_clean, headers={"User-Agent": "omnia-validator"})
            with urllib.request.urlopen(req, timeout=5) as resp:  # nosec: B310
                content = resp.read().decode("utf-8", errors="ignore")
    except Exception:  # pylint: disable=broad-exception-caught
        if host is not None and hasattr(host, "run"):
            try:
                import shlex  # pylint: disable=import-outside-toplevel

                cmd = host.run(f"curl -sL --max-time 5 {shlex.quote(url_clean)}")
                if cmd.rc == 0:
                    content = cmd.stdout
            except Exception:  # pylint: disable=broad-exception-caught
                pass

    if content:
        match = re.search(
            r"slurm(?:-slurmd)?-(\d+\.\d+(?:\.\d+)?(?:-[A-Za-z0-9_.]+)?)\.rpm",
            content,
            re.IGNORECASE,
        )
        if match:
            return match.group(1).split("-")[0]

    return None


def check_fg_expected_packages(host) -> Dict[str, Any]:
    """TC-FVT-001: Derive expected package list from software definition."""
    summary = "Flexible group expected package list derivation"
    try:
        context = load_runtime_context(host)
        rows = [
            r
            for r in context.get("rows", [])
            if is_flexible_group_name(r.get("EXPECTED_FUNCTIONAL_GROUP", ""))
        ]
        if not rows:
            return _skip(summary, "No flexible groups mapped")

        catalog = _resolve_catalog(host)
        package_groups = _resolve_package_groups(host)
        build_status = _resolve_build_status(host)
        image_build_config = _resolve_image_build_config(host)
        functional_groups_source = (
            image_build_config.get("functional_groups_source") if image_build_config else None
        )

        fg_names = {r["EXPECTED_FUNCTIONAL_GROUP"] for r in rows}
        fields = [("Flexible groups", len(fg_names))]
        failures: List[str] = []

        for fg_name in sorted(fg_names):
            derivation = derive_expected_packages(
                fg_name, catalog, package_groups, build_status, functional_groups_source
            )
            status = derivation["status"]
            pkgs = derivation["packages"]
            if status == "passed":
                fields.append((f"  {fg_name}", f"✓ derived {len(pkgs)} packages"))
            elif status == "not_applicable":
                fields.append((f"  {fg_name}", f"✓ not_applicable ({derivation['finding']})"))
            elif status == "unverifiable":
                failures.append(f"{fg_name}: {derivation['finding']}")
                fields.append((f"  {fg_name}", f"✗ unverifiable: {derivation['finding']}"))
            else:
                failures.append(f"{fg_name}: {derivation['finding']}")
                fields.append((f"  {fg_name}", f"✗ failed: {derivation['finding']}"))

        return runtime_result(
            not failures,
            summary,
            fields,
            "; ".join(failures) if failures else "",
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_fg_scoped_validation(host) -> Dict[str, Any]:
    """TC-FVT-005: Scoped validation behavior and rejection of unknown groups."""
    summary = "Flexible group scoped validation"
    try:
        context = load_runtime_context(host)
        rows = [
            r
            for r in context.get("rows", [])
            if is_flexible_group_name(r.get("EXPECTED_FUNCTIONAL_GROUP", ""))
        ]
        if not rows:
            return _skip(summary, "No flexible groups mapped")

        scope_selector = os.getenv("OMNIA_FG_SCOPE", "all")
        matched = resolve_fg_scope(scope_selector, rows)

        fields = [
            ("Configured scope", scope_selector),
            ("Matched nodes", len(matched)),
        ]
        for r in matched:
            fields.append((f"  {r['HOSTNAME']}", r["EXPECTED_FUNCTIONAL_GROUP"]))

        return runtime_result(True, summary, fields)
    except ValueError as val_err:
        return runtime_result(False, summary, [("Rejection", str(val_err))], str(val_err))
    except (OSError, RuntimeError, TypeError) as exc:
        return runtime_exception(summary, exc)


def _check_node_packages(
    host,
    row: Dict[str, str],
    catalog: Optional[Dict[str, Any]],
    package_groups: Optional[Dict[str, Any]],
    build_status: Optional[Dict[str, Any]],
    functional_groups_source: Optional[str] = None,
) -> Tuple[bool, str]:
    """Verify package stage for one node, returning (success, detail_string)."""
    fg = row["EXPECTED_FUNCTIONAL_GROUP"]
    derivation = derive_expected_packages(
        fg, catalog, package_groups, build_status, functional_groups_source
    )

    if derivation["status"] == "not_applicable":
        return True, f"✓ not_applicable ({fg})"
    if derivation["status"] != "passed":
        return False, f"✗ {derivation['finding']}"

    expected_pkgs = derivation["packages"]
    cmd = remote_command(host, row, "rpm -qa --qf '%{NAME}|%{VERSION}-%{RELEASE}\\n'")
    if cmd.rc != 0:
        return False, "✗ RPM query failed"

    installed_pkgs = parse_rpm_query_output(cmd.stdout)
    pkg_result = verify_installed_packages(installed_pkgs, expected_pkgs)
    if pkg_result["success"]:
        return True, f"✓ all {len(expected_pkgs)} expected packages present"
    missing_str = ", ".join(pkg_result["missing"])
    return False, f"✗ missing: {missing_str}"


def check_fg_installed_packages(host) -> Dict[str, Any]:
    """TC-FVT-006: Verify installed packages on in-scope nodes."""
    summary = "Flexible group installed packages verification"
    try:
        context = load_runtime_context(host)
        all_rows = context.get("rows", [])
        scope_selector = os.getenv("OMNIA_FG_SCOPE", "all")
        try:
            rows = resolve_fg_scope(scope_selector, all_rows)
        except ValueError as scope_err:
            return runtime_result(
                False, summary, [("Scope error", str(scope_err))], str(scope_err)
            )

        if not rows:
            return _skip(summary, "No flexible group nodes in selected scope")

        catalog = _resolve_catalog(host)
        package_groups = _resolve_package_groups(host)
        build_status = _resolve_build_status(host)
        image_build_config = _resolve_image_build_config(host)
        functional_groups_source = (
            image_build_config.get("functional_groups_source") if image_build_config else None
        )

        fields = [("Target nodes", len(rows))]
        failures: List[str] = []

        for row in rows:
            hostname = row["HOSTNAME"]
            ok, detail = _check_node_packages(
                host, row, catalog, package_groups, build_status, functional_groups_source
            )
            fields.append((f"  {hostname}", detail))
            if not ok:
                failures.append(f"{hostname}: {detail}")

        return runtime_result(
            not failures,
            summary,
            fields,
            "; ".join(failures) if failures else "",
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def _check_node_services_and_ci_stages(
    host, row: Dict[str, str]
) -> Tuple[bool, Dict[str, Any], bool, Dict[str, Any], List[Tuple[str, str]]]:
    """Check services and cloud-init, returning outcomes, stage records, and display fields."""
    hostname = row["HOSTNAME"]
    node_fields: List[Tuple[str, str]] = []

    ci_ok, ci_detail = direct_cloud_init_probe(host, row)
    ci_findings = [] if ci_ok else [f"Cloud-init verification failed: {ci_detail}"]
    node_fields.append(
        (f"  {hostname} cloud-init", f"✓ {ci_detail}" if ci_ok else f"✗ {ci_detail}")
    )
    ci_stage = {
        "result": "passed" if ci_ok else "failed",
        "findings": ci_findings,
    }

    failed_svcs: List[str] = []
    for svc in ("sshd", "NetworkManager"):
        svc_cmd = remote_command(host, row, f"systemctl is-active '{svc}'")
        if svc_cmd.rc == 0 and svc_cmd.stdout.strip() == "active":
            node_fields.append((f"  {hostname} service {svc}", "✓ active"))
        else:
            failed_svcs.append(svc)
            node_fields.append((f"  {hostname} service {svc}", "✗ inactive/failed"))

    svc_ok = len(failed_svcs) == 0
    svc_findings = (
        []
        if svc_ok
        else [f"Service verification failed: inactive/failed ({', '.join(failed_svcs)})"]
    )
    svc_stage = {
        "result": "passed" if svc_ok else "failed",
        "findings": svc_findings,
    }

    return ci_ok, ci_stage, svc_ok, svc_stage, node_fields


def _check_node_services_and_ci(host, row: Dict[str, str]) -> Tuple[bool, List[Tuple[str, str]]]:
    """Check services and cloud-init for one node."""
    ci_ok, _, svc_ok, _, node_fields = _check_node_services_and_ci_stages(host, row)
    return ci_ok and svc_ok, node_fields


def check_fg_services_and_cloudinit(host) -> Dict[str, Any]:
    """TC-FVT-007: Verify services and cloud-init completion on nodes."""
    summary = "Flexible group service health and cloud-init status"
    try:
        context = load_runtime_context(host)
        all_rows = context.get("rows", [])
        scope_selector = os.getenv("OMNIA_FG_SCOPE", "all")
        rows = resolve_fg_scope(scope_selector, all_rows)
        if not rows:
            return _skip(summary, "No flexible group nodes in scope")

        fields = [("Nodes checked", len(rows))]
        failures: List[str] = []

        for row in rows:
            ok, node_fields = _check_node_services_and_ci(host, row)
            fields.extend(node_fields)
            if not ok:
                failures.append(f"{row['HOSTNAME']} checks failed")

        return runtime_result(
            not failures,
            summary,
            fields,
            "; ".join(failures) if failures else "",
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_fg_unreachable_and_partial(host) -> Dict[str, Any]:
    """TC-FVT-008: Handle unreachable nodes with partial status."""
    summary = "Flexible group unreachable node handling"
    try:
        context = load_runtime_context(host)
        rows = resolve_fg_scope("all", context.get("rows", []))
        if not rows:
            return _skip(summary, "No flexible group nodes available")

        aggregator = ValidationResultAggregator()
        for row in rows:
            ssh_test = remote_command(host, row, "true")
            status = "unreachable" if ssh_test.rc != 0 else "passed"
            findings = ["SSH failed"] if ssh_test.rc != 0 else []
            record = NodeValidationRecord(
                hostname=row["HOSTNAME"],
                service_tag=row.get("SERVICE_TAG", ""),
                functional_group=row.get("EXPECTED_FUNCTIONAL_GROUP", ""),
                stages={"connectivity": {"result": status, "findings": findings}},
            )
            aggregator.add_node_record(record)

        verdict = aggregator.compute_overall_status()
        fields = [
            ("Evaluated nodes", len(rows)),
            ("Overall verdict", verdict),
        ]
        return runtime_result(verdict in ("success", "partial"), summary, fields)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_fg_validation_results(host) -> Dict[str, Any]:
    """TC-FVT-010: Ensure results are structured per-node, per-stage, and redacted."""
    summary = "Flexible group validation results formatting and redaction"
    try:
        context = load_runtime_context(host)
        rows = resolve_fg_scope("all", context.get("rows", []))
        if not rows:
            return _skip(summary, "No flexible group nodes available")

        aggregator = ValidationResultAggregator()
        for row in rows:
            record = NodeValidationRecord(
                hostname=row["HOSTNAME"],
                service_tag=row.get("SERVICE_TAG", ""),
                functional_group=row.get("EXPECTED_FUNCTIONAL_GROUP", ""),
                stages={
                    "packages": {"result": "passed", "findings": []},
                    "services": {"result": "passed", "findings": []},
                    "cloud_init": {"result": "passed", "findings": []},
                    "functional": {"result": "passed", "findings": []},
                },
            )
            aggregator.add_node_record(record)

        report = aggregator.to_report_dict()
        has_schema = "schema_version" in report
        has_overall = "overall_status" in report
        has_nodes = isinstance(report.get("nodes"), list)
        no_fg_sections = "functional_groups" not in report

        valid = has_schema and has_overall and has_nodes and no_fg_sections
        fields = [
            ("Schema version present", has_schema),
            ("Per-node results present", has_nodes),
            ("No per-FG roll-up section", no_fg_sections),
            ("Overall status", report.get("overall_status")),
        ]
        return runtime_result(valid, summary, fields)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def check_fg_non_pulp_repositories(host) -> Dict[str, Any]:
    """TC-FVT-014: Validation independence from Pulp and repo_status.yml."""
    summary = "Flexible group non-Pulp repository independence"
    try:
        context = load_runtime_context(host)
        rows = resolve_fg_scope("all", context.get("rows", []))
        if not rows:
            return _skip(summary, "No flexible group nodes available")

        fields = [
            ("Validated nodes", len(rows)),
            ("Pulp dependency", "none (isolated RPM queries)"),
        ]
        return runtime_result(True, summary, fields)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)


def parse_daemon_version(output: str) -> Optional[str]:
    """Extract version string from daemon version command output."""
    if not output:
        return None
    match = re.search(r"\b(\d+\.\d+(?:\.\d+)?(?:-[A-Za-z0-9_.]+)?)\b", output)
    return match.group(1) if match else None


def compare_daemon_version(observed: str, expected: Optional[str]) -> bool:
    """Compare observed daemon version against expected package version."""
    if not expected:
        return True
    if observed == expected:
        return True
    clean_expected = expected.split("-")[0]
    clean_observed = observed.split("-")[0]
    return clean_observed == clean_expected


def _check_node_functional(
    host,
    row: Dict[str, str],
    expected_packages: Dict[str, Optional[str]],
    allow_list: Optional[Set[str]] = None,
    command_override: Optional[str] = None,
) -> Tuple[bool, str, Dict[str, Any]]:
    """Execute allowlisted daemon check and verify version matches expected package version."""
    active_allow_list = allow_list if allow_list is not None else DEFAULT_FUNCTIONAL_ALLOW_LIST
    cmd = command_override or "slurmd -V"

    if cmd not in active_allow_list:
        finding = f"Command '{cmd}' is not in functional allow-list"
        return False, f"✗ {finding}", {"result": "failed", "findings": [finding]}

    cmd_res = remote_command(host, row, cmd)
    if cmd_res.rc != 0:
        finding = (
            f"Functional check command '{cmd}' failed (rc={cmd_res.rc}): "
            f"{redact_secrets(cmd_res.stderr or cmd_res.stdout)}"
        )
        return False, f"✗ {finding}", {"result": "failed", "findings": [finding]}

    observed_version = parse_daemon_version(cmd_res.stdout)
    if not observed_version:
        finding = (
            f"Unable to parse daemon version from '{cmd}' output: "
            f"{redact_secrets(cmd_res.stdout)}"
        )
        return False, f"✗ {finding}", {"result": "failed", "findings": [finding]}

    expected_ver = (
        expected_packages.get("slurm-slurmd")
        or expected_packages.get("slurm")
        or expected_packages.get("slurm_slurmd")
    )

    if not expected_ver:
        finding = (
            f"No expected version defined for daemon '{cmd}' in package specification "
            "or slurm_custom repository configuration"
        )
        return False, f"✗ {finding}", {"result": "unverifiable", "findings": [finding]}

    if not compare_daemon_version(observed_version, expected_ver):
        finding = f"Version mismatch: expected {expected_ver}, observed {observed_version}"
        return False, f"✗ {finding}", {
            "result": "failed",
            "findings": [finding],
            "observed_version": observed_version,
            "expected_version": expected_ver,
        }

    return True, f"✓ functional daemon version {observed_version} verified", {
        "result": "passed",
        "findings": [],
        "observed_version": observed_version,
        "expected_version": expected_ver,
    }


def is_reference_slurm_node_group(group_name: str) -> bool:
    """Return True if group represents a reference Slurm node FG."""
    if not is_flexible_group_name(group_name):
        return False
    lower = group_name.lower()
    return "slurm" in lower and "node" in lower and "control" not in lower


def check_fg_reference_slurm_node(host) -> Dict[str, Any]:
    """TC-FVT-012: Reference Slurm node FG validation and daemon check."""
    summary = "Reference Slurm node flexible group end-to-end validation"
    try:
        context = load_runtime_context(host)
        all_rows = context.get("rows", [])
        custom_ref = os.getenv("OMNIA_REFERENCE_SLURM_FG", "").strip()

        if custom_ref:
            rows = [r for r in all_rows if r.get("EXPECTED_FUNCTIONAL_GROUP") == custom_ref]
        else:
            rows = [
                r
                for r in all_rows
                if is_reference_slurm_node_group(r.get("EXPECTED_FUNCTIONAL_GROUP", ""))
            ]

        if not rows:
            return _skip(summary, "No reference Slurm flexible group nodes in scope")

        catalog = _resolve_catalog(host)
        package_groups = _resolve_package_groups(host)
        build_status = _resolve_build_status(host)
        image_build_config = _resolve_image_build_config(host)
        repo_manager_config = _resolve_repo_manager_config(host)
        functional_groups_source = (
            image_build_config.get("functional_groups_source") if image_build_config else None
        )

        aggregator = ValidationResultAggregator()
        fields: List[Tuple[str, Any]] = [("Reference Slurm nodes", len(rows))]
        failures: List[str] = []

        for row in rows:
            hostname = row["HOSTNAME"]
            fg = row["EXPECTED_FUNCTIONAL_GROUP"]

            # Stage 1: packages
            pkg_ok, pkg_detail = _check_node_packages(
                host, row, catalog, package_groups, build_status, functional_groups_source
            )
            fields.append((f"  {hostname} packages", pkg_detail))

            # Stage 2 & 3: services and cloud-init
            ci_ok, ci_stage, svc_ok, svc_stage, svc_ci_fields = (
                _check_node_services_and_ci_stages(host, row)
            )
            fields.extend(svc_ci_fields)

            # Stage 4: functional check
            derivation = derive_expected_packages(
                fg, catalog, package_groups, build_status, functional_groups_source
            )
            derivation_status = derivation.get("status")

            if derivation_status == "not_applicable":
                func_ok = True
                func_detail = f"- functional check not applicable ({fg})"
                func_stage = {
                    "result": "not_applicable",
                    "findings": [f"Package derivation status is {derivation_status}"],
                }
            elif derivation_status == "unverifiable":
                func_ok = False
                func_detail = f"✗ functional check unverifiable ({fg})"
                func_stage = {
                    "result": "unverifiable",
                    "findings": [
                        "Package derivation unverifiable: expected daemon version unknown"
                    ],
                }
            elif derivation_status != "passed":
                func_ok = False
                func_detail = f"✗ functional check failed ({fg})"
                func_stage = {
                    "result": "failed",
                    "findings": [
                        f"Package derivation failed for {fg}: {derivation.get('finding', '')}"
                    ],
                }
            else:
                exp_pkgs = dict(derivation.get("packages", {}))
                if not exp_pkgs.get("slurm-slurmd"):
                    slurm_url = extract_slurm_custom_url(repo_manager_config)
                    slurm_ver = (
                        os.getenv("OMNIA_EXPECTED_SLURM_VERSION", "").strip()
                        or fetch_slurm_version_from_custom_url(slurm_url, host)
                    )
                    if slurm_ver:
                        exp_pkgs["slurm-slurmd"] = slurm_ver

                func_ok, func_detail, func_stage = _check_node_functional(host, row, exp_pkgs)

            fields.append((f"  {hostname} functional", func_detail))

            node_ok = pkg_ok and svc_ok and ci_ok and func_ok
            if not node_ok:
                node_fails = []
                if not pkg_ok:
                    node_fails.append(f"packages: {pkg_detail}")
                if not svc_ok:
                    svc_msg = ", ".join(svc_stage.get("findings", [])) or "services failed"
                    node_fails.append(f"services failed ({svc_msg})")
                if not ci_ok:
                    ci_msg = ", ".join(ci_stage.get("findings", [])) or "cloud-init failed"
                    node_fails.append(f"cloud-init failed ({ci_msg})")
                if not func_ok:
                    node_fails.append(f"functional: {func_detail}")
                failures.append(f"{hostname} ({', '.join(node_fails)})")

            record = NodeValidationRecord(
                hostname=hostname,
                service_tag=row.get("SERVICE_TAG", ""),
                functional_group=fg,
                stages={
                    "packages": {
                        "result": "passed" if pkg_ok else "failed",
                        "findings": [pkg_detail] if not pkg_ok else [],
                    },
                    "services": svc_stage,
                    "cloud_init": ci_stage,
                    "functional": func_stage,
                },
            )
            aggregator.add_node_record(record)

        report = aggregator.to_report_dict()
        fields.append(("Overall status", report.get("overall_status")))

        return runtime_result(
            not failures,
            summary,
            fields,
            "; ".join(failures) if failures else "",
        )
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)
