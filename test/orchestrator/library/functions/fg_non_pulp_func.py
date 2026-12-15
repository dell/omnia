# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-INPUT-001.3, CG-INPUT-001.5, CG-DESER-001.3,
#   CG-DESER-001.1, CG-CONFIG-001.5, CG-API-001.7
# ****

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

# pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-instance-attributes,too-many-locals

"""Flexible functional group non-Pulp repository and first-boot package validation (ER-MAIN-003).

Covers:
- FR-7.1: Non-Pulp repository workflows, externally ingested images, first-boot cloud-init packages.
- FR-6.3: Single-build release qualification suite execution and aggregation.
- FR-10.3: Pipeline-level evidence on hosted and external GitLab modes.
- TC-FVT-014: Non-Pulp repositories, external images, first-boot packages.
- TC-FVT-013: Single-build release qualification suite evaluation.
- TC-FVT-020: Dual GitLab cadence pipeline evidence verification.
- TC-NFT-012: Air-gapped and non-Pulp operation with zero unconfigured network calls.
"""

from __future__ import annotations

import configparser
import io
import os
import posixpath
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
from urllib.parse import urlsplit

from ._prepare_helpers import read_yaml_mapping
from ._pxeboot_helpers import (
    direct_cloud_init_probe,
    load_runtime_context,
    remote_command,
    runtime_exception,
    runtime_result,
)
from ._workload_helpers import optional_skip as _skip
from .fg_validation_func import (
    _check_build_status_origin,
    _check_node_services_and_ci,
    _resolve_build_status,
    NodeValidationRecord,
    ValidationResultAggregator,
    parse_rpm_query_output,
    resolve_fg_scope,
)
from .project_func import resolve_target_input_project_path


@dataclass
class NonPulpValidationResult:
    """Detailed validation result for an individual non-Pulp / external FG node."""

    success: bool
    hostname: str
    functional_group: str
    origin: str  # 'external', 'omnia_built', 'unverifiable'
    package_status: str  # 'not_applicable', 'not_evaluated', 'failed', 'unverifiable'
    declared_extras: List[str] = field(default_factory=list)
    missing_packages: List[str] = field(default_factory=list)
    insecure_repositories: List[str] = field(default_factory=list)
    findings: List[str] = field(default_factory=list)
    cloud_init_passed: bool = True
    services_passed: bool = True
    pulp_independent: bool = True

    def to_node_record(self) -> NodeValidationRecord:
        """Convert result into standard Orchestrator validation node record format."""
        pf = list(self.findings) if not self.success else []
        stages = {
            "packages": {"result": self.package_status if self.success else "failed",
                         "findings": pf, "declared_extras": list(self.declared_extras)},
            "services": {"result": "passed" if self.services_passed else "failed",
                         "findings": [] if self.services_passed else ["Service check failed"]},
            "cloud_init": {"result": "passed" if self.cloud_init_passed else "failed",
                           "findings": [] if self.cloud_init_passed else ["Cloud-init incomplete"]},
            "functional": {"result": "passed" if self.success else "failed", "findings": []},
        }
        return NodeValidationRecord(
            self.hostname, f"TAG_{self.hostname}", self.functional_group, stages
        )


def verify_first_boot_cloud_init_packages(
    installed_packages: Dict[str, str],
    cloud_init_packages: Sequence[str],
) -> Tuple[bool, List[str], List[str], List[str]]:
    """Verify first-boot packages declared in cloud-init exist on deployed nodes (AC-014).

    Args:
        installed_packages: Dict of package name -> version on the node.
        cloud_init_packages: List of packages declared for installation at first boot.

    Returns:
        Tuple of (all_installed, declared_extras, missing_packages, findings).
    """
    declared_extras: List[str] = []
    missing_packages: List[str] = []
    findings: List[str] = []
    for pkg_spec in (p.strip() for p in cloud_init_packages if p.strip()):
        base = re.split(r"[<>=]", pkg_spec, maxsplit=1)[0].strip()
        if base in installed_packages:
            declared_extras.append(base)
        else:
            missing_packages.append(base)
            findings.append(f"First-boot package '{base}' declared in cloud-init is not installed")
    return not missing_packages, declared_extras, missing_packages, findings


def parse_yum_repo_configuration(
    repo_content: str,
    default_gpgcheck: bool = True,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Parse YUM/DNF repository INI files into structured repo descriptors.

    Handles duplicate sections across separate repo files as configuration findings
    rather than dropping all entries (C1).

    Args:
        repo_content: Raw text content of .repo files (or single file).
        default_gpgcheck: Default gpgcheck setting (derived from /etc/dnf/dnf.conf [main]).

    Returns:
        Tuple of (repos_list, parsing_findings).
    """
    repos: List[Dict[str, Any]] = []
    findings: List[str] = []
    if not repo_content or not repo_content.strip():
        return repos, findings

    sections_seen: Set[str] = set()
    raw_blocks = [b.strip() for b in re.split(r"(?:\n|^)(?=\[)", repo_content) if b.strip()]
    for block in raw_blocks:
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read_file(io.StringIO(block))
        except (configparser.Error, UnicodeDecodeError) as exc:
            findings.append(f"Repository file parsing error: {exc}")
            continue

        for section in parser.sections():
            if section in sections_seen:
                findings.append(f"Duplicate repository section '[{section}]' detected")
            sections_seen.add(section)

            sdict = dict(parser.items(section))
            is_enabled = sdict.get("enabled", "1").strip().lower() in ("1", "true", "yes")
            has_gpgcheck = (
                sdict["gpgcheck"].strip().lower() in ("1", "true", "yes")
                if "gpgcheck" in sdict else default_gpgcheck
            )

            repos.append({
                "id": section,
                "name": sdict.get("name", section),
                "baseurl": sdict.get("baseurl", ""),
                "enabled": is_enabled,
                "gpgcheck": has_gpgcheck,
            })

    return repos, findings


def is_customer_repository(repo: Dict[str, Any], allowed_oim_ips: Sequence[str] = ()) -> bool:
    """Return False only for this OIM's own Pulp mirror.

    The mirror is identified by the OIM admin address and a /pulp/content/ path.
    Every other repository, including unknown hosts and empty baseurl, is a customer
    repository and must enable gpgcheck.
    """
    parts = urlsplit(str(repo.get("baseurl", "")).strip())
    oim_candidates = set(allowed_oim_ips)
    env_ip = os.getenv("SYSTEM_ADMIN_NIC_IPV4", "").strip()
    if env_ip:
        oim_candidates.add(env_ip)
    if parts.hostname and oim_candidates and parts.hostname in oim_candidates:
        return not parts.path.startswith("/pulp/content/")
    return True


def verify_repository_signature_enforcement(
    repo_configs: Sequence[Dict[str, Any]],
    allowed_oim_ips: Sequence[str] = (),
) -> Tuple[bool, List[str], List[str]]:
    """Verify that all enabled customer repositories enforce GPG signature verification.

    Args:
        repo_configs: List of repo configuration dicts.
        allowed_oim_ips: Configured OIM admin IP/hostnames for Pulp mirror exemption.

    Returns:
        Tuple of (all_secure, insecure_repositories, findings).
    """
    insecure_repositories: List[str] = []
    findings: List[str] = []

    for repo in repo_configs:
        if not repo.get("enabled", True):
            continue
        if not is_customer_repository(repo, allowed_oim_ips):
            continue
        repo_id = repo.get("id", "unknown")
        if not repo.get("gpgcheck", False):
            insecure_repositories.append(repo_id)
            findings.append(
                f"Repository '{repo_id}' operates without signature verification (gpgcheck=0)"
            )

    all_secure = len(insecure_repositories) == 0
    return all_secure, insecure_repositories, findings


def evaluate_non_pulp_node(
    row: Dict[str, str],
    origin: str,
    cloud_init_packages: Sequence[str],
    installed_packages: Dict[str, str],
    repo_configs: Sequence[Dict[str, Any]],
    cloud_init_ok: bool = True,
    services_ok: bool = True,
    pulp_accessed: bool = False,
    repo_status_read: bool = False,
    allowed_oim_ips: Sequence[str] = (),
) -> NonPulpValidationResult:
    """Evaluate non-Pulp node validation according to AC-014 and FR-7.1 rules."""
    hostname = row.get("HOSTNAME", "unknown")
    functional_group = row.get("EXPECTED_FUNCTIONAL_GROUP", "")
    findings: List[str] = []
    pulp_independent = True

    if pulp_accessed or repo_status_read:
        pulp_independent = False
        findings.append(
            "Validation accessed Pulp or repo_status.yml contrary to non-Pulp independence rule"
        )

    pkg_map = {"external": "not_applicable", "omnia_built": "not_evaluated"}
    package_status = pkg_map.get(origin, "unverifiable")
    if package_status == "unverifiable":
        findings.append(f"Node origin could not be established from build status ({origin})")

    pkgs_ok, declared_extras, missing_pkgs, pkg_findings = verify_first_boot_cloud_init_packages(
        installed_packages, cloud_init_packages
    )
    repos_ok, insecure_repos, repo_findings = verify_repository_signature_enforcement(
        repo_configs, allowed_oim_ips
    )
    findings.extend(pkg_findings + repo_findings)
    if not cloud_init_ok:
        findings.append("Cloud-init execution did not reach 'done' status")
    if not services_ok:
        findings.append("Node services health check failed")

    overall_success = (
        pulp_independent and origin in pkg_map
        and pkgs_ok and repos_ok and cloud_init_ok and services_ok
    )

    return NonPulpValidationResult(
        success=overall_success,
        hostname=hostname,
        functional_group=functional_group,
        origin=origin,
        package_status=package_status,
        declared_extras=declared_extras,
        missing_packages=missing_pkgs,
        insecure_repositories=insecure_repos,
        findings=findings,
        cloud_init_passed=cloud_init_ok,
        services_passed=services_ok,
        pulp_independent=pulp_independent,
    )


def _extract_runcmd_segments(entry: Any) -> List[List[str]]:
    """Extract argument token lists for every shell segment in a runcmd entry."""
    if isinstance(entry, list):
        tokens = [str(t).strip() for t in entry if str(t).strip()]
        return [tokens] if tokens else []
    if isinstance(entry, str):
        segments = [s.strip() for s in re.split(r"&&|;|\|\||\|", entry) if s.strip()]
        return [seg.split() for seg in segments if seg.split()]
    return []


def _parse_install_tokens(tokens: List[str]) -> Tuple[List[str], bool]:
    """Parse installed packages and detect nogpgcheck flags from command tokens."""
    has_bypass = any(
        "nogpgcheck" in t.lower()
        or "gpgcheck=0" in t.lower()
        or "gpgcheck=false" in t.lower()
        for t in tokens
    )
    if "install" not in tokens:
        return [], has_bypass

    packages = []
    idx = tokens.index("install") + 1
    for tok in tokens[idx:]:
        if tok.startswith("-") or tok in ("group", "module"):
            continue
        if tok.endswith(".rpm") or "://" in tok:
            continue
        packages.append(tok)
    return packages, has_bypass


def parse_declared_packages(
    runcmd: Any,
    packages_key: Any = None,
) -> Tuple[List[str], List[str]]:
    """Return packages and any security findings from cloud-init runcmd and packages keys (AC-014).

    Handles chained shell operators, list-form runcmd entries, native packages key, and detects
    --nogpgcheck / --setopt=*gpgcheck=0 bypasses across all segments (C1, C6, R2-O4).

    Returns:
        Tuple of (declared_packages, security_findings).
    """
    declared: List[str] = []
    findings: List[str] = []

    if isinstance(packages_key, list):
        declared.extend(
            item.strip()
            for item in packages_key
            if isinstance(item, str) and item.strip()
        )

    for entry in runcmd if isinstance(runcmd, list) else []:
        segments = _extract_runcmd_segments(entry)
        for tokens in segments:
            if not tokens or not any(t in ("dnf", "yum") for t in tokens):
                continue
            pkgs, has_bypass = _parse_install_tokens(tokens)
            if has_bypass:
                findings.append("Insecure first-boot install command uses --nogpgcheck bypass")
            declared.extend(pkgs)

    unique_pkgs: List[str] = []
    for p in declared:
        if p not in unique_pkgs:
            unique_pkgs.append(p)

    return unique_pkgs, findings


def _declared_first_boot_packages(host, fg_name: str) -> Tuple[List[str], List[str]]:
    """Read the packages and security findings a flexible group installs on first boot."""
    inp = resolve_target_input_project_path(host)
    cp = posixpath.join(inp, "functional_group_config.yml")
    if not host.file(cp).is_file:
        return [], []
    grp = (read_yaml_mapping(host, cp).get("groups") or {}).get(fg_name) or {}
    cf = str((grp.get("cloud_init") or {}).get("config_file") or "").strip()
    if not cf:
        return [], []
    ci = read_yaml_mapping(host, posixpath.join(inp, cf))
    return parse_declared_packages(ci.get("runcmd"), ci.get("packages"))


def _resolve_oim_admin_ip(host, context: Dict[str, Any]) -> str:
    """Resolve OIM admin IP from context network_spec or network_spec.yml file."""
    spec = context.get("network_spec") or {}
    if isinstance(spec, dict):
        admin_ip = str(spec.get("primary_oim_admin_ip", "")).strip()
        if admin_ip:
            return admin_ip

    try:
        inp = resolve_target_input_project_path(host)
        net_path = posixpath.join(inp, "network_spec.yml")
        net_data = read_yaml_mapping(host, net_path)
        networks = net_data.get("Networks", net_data.get("networks", []))
        if isinstance(networks, list):
            for network in networks:
                if isinstance(network, dict) and isinstance(network.get("admin_network"), dict):
                    ip = str(network["admin_network"].get("primary_oim_admin_ip", "")).strip()
                    if ip:
                        return ip
    except (KeyError, OSError, TypeError, ValueError):
        pass

    env_ip = os.getenv("SYSTEM_ADMIN_NIC_IPV4", "").strip()
    return env_ip


def _resolve_dnf_default_gpgcheck(host, row: Dict[str, str]) -> Tuple[bool, Optional[str]]:
    """Read /etc/dnf/dnf.conf on the node to determine default gpgcheck setting (R2-O1).

    Per dnf.conf(5), built-in default is False (0). If unreadable, reports not verified.
    """
    dnf_cmd = remote_command(host, row, "cat /etc/dnf/dnf.conf 2>/dev/null")
    if dnf_cmd.rc != 0:
        return False, f"Failed to read /etc/dnf/dnf.conf (exit {dnf_cmd.rc})"
    if not dnf_cmd.stdout.strip():
        return False, None
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read_file(io.StringIO(dnf_cmd.stdout))
        if parser.has_option("main", "gpgcheck"):
            return parser.get("main", "gpgcheck").strip().lower() in ("1", "true", "yes"), None
    except (configparser.Error, UnicodeDecodeError) as exc:
        return False, f"Error parsing /etc/dnf/dnf.conf: {exc}"
    return False, None


def _read_all_node_repo_configs(
    host,
    row: Dict[str, str],
    default_gpgcheck: bool,
) -> Tuple[bool, List[Dict[str, Any]], List[str]]:
    """Read each .repo file on the node individually to detect duplicate sections cleanly."""
    list_cmd = remote_command(host, row, "ls -1 /etc/yum.repos.d/*.repo 2>/dev/null || true")
    if list_cmd.rc != 0 or not list_cmd.stdout.strip():
        return False, [], ["No repository configuration files found or read failed on node"]
    all_repos: List[Dict[str, Any]] = []
    all_findings: List[str] = []
    for rf in (f.strip() for f in list_cmd.stdout.splitlines() if f.strip()):
        cat_cmd = remote_command(host, row, f"cat '{rf}' 2>/dev/null")
        if cat_cmd.rc != 0:
            all_findings.append(f"Failed to read repository file '{rf}'")
            continue
        repos, findings = parse_yum_repo_configuration(cat_cmd.stdout, default_gpgcheck)
        all_repos += repos
        all_findings += findings
    return True, all_repos, all_findings


def _process_node_non_pulp(
    host,
    row: Dict[str, str],
    build_status: Optional[Dict[str, Any]],
    fg_cache: Dict[str, Tuple[List[str], List[str]]],
    oim_ips: Sequence[str],
) -> Tuple[NonPulpValidationResult, str]:
    """Execute non-Pulp checks against a single node."""
    fg = row.get("EXPECTED_FUNCTIONAL_GROUP", "")

    if fg not in fg_cache:
        fg_cache[fg] = _declared_first_boot_packages(host, fg)
    declared_pkgs, pkg_syntax_findings = fg_cache[fg]

    rpm_cmd = remote_command(host, row, "rpm -qa --qf '%{NAME}|%{VERSION}-%{RELEASE}\\n'")
    if rpm_cmd.rc != 0:
        err = f"Failed to query installed RPMs (exit {rpm_cmd.rc})"
        res = NonPulpValidationResult(
            success=False,
            hostname=row.get("HOSTNAME", "unknown"),
            functional_group=fg,
            origin="unverifiable",
            package_status="unverifiable",
            findings=[err],
            cloud_init_passed=False,
            services_passed=False,
            pulp_independent=True,
        )
        return res, f"✗ not verified: {err}"

    installed_pkgs = parse_rpm_query_output(rpm_cmd.stdout)
    default_gpg, dnf_err = _resolve_dnf_default_gpgcheck(host, row)
    if dnf_err:
        res = NonPulpValidationResult(
            success=False,
            hostname=row.get("HOSTNAME", "unknown"),
            functional_group=fg,
            origin="unverifiable",
            package_status="unverifiable",
            findings=[dnf_err],
            cloud_init_passed=False,
            services_passed=False,
            pulp_independent=True,
        )
        return res, f"✗ not verified: {dnf_err}"

    read_ok, repo_configs, repo_read_findings = _read_all_node_repo_configs(host, row, default_gpg)
    if not read_ok:
        err = "; ".join(repo_read_findings)
        res = NonPulpValidationResult(
            success=False,
            hostname=row.get("HOSTNAME", "unknown"),
            functional_group=fg,
            origin="unverifiable",
            package_status="unverifiable",
            findings=[err],
            cloud_init_passed=False,
            services_passed=False,
            pulp_independent=True,
        )
        return res, f"✗ not verified: {err}"

    ci_ok, _ = direct_cloud_init_probe(host, row)
    services_ok, _ = _check_node_services_and_ci(host, row)
    is_ext, is_om = _check_build_status_origin(build_status, fg)
    origin_val = "external" if is_ext else ("omnia_built" if is_om else "unverifiable")

    result = evaluate_non_pulp_node(
        row, origin_val, declared_pkgs, installed_pkgs, repo_configs,
        ci_ok, services_ok, False, False, oim_ips
    )
    extra_findings = pkg_syntax_findings + repo_read_findings
    result.findings.extend(extra_findings)
    if extra_findings:
        result.success = False

    msg = (
        f"✓ origin={result.origin}, packages={result.package_status}"
        if result.success else f"✗ {'; '.join(result.findings)}"
    )
    return result, msg


def check_fg_non_pulp_repositories(host) -> Dict[str, Any]:
    """TC-FVT-014: Validation independence from Pulp and repo_status.yml (AC-014)."""
    summary = "Flexible group non-Pulp repository independence"
    try:
        context = load_runtime_context(host)
        rows = resolve_fg_scope("all", context.get("rows", []))
        if not rows:
            return _skip(summary, "No flexible group nodes available")

        aggregator, build_status = ValidationResultAggregator(), _resolve_build_status(host)
        validated_nodes, all_passed = 0, True
        node_details: List[Tuple[str, str]] = []

        admin_ip = _resolve_oim_admin_ip(host, context)
        if not admin_ip:
            return runtime_result(
                False,
                summary,
                [("OIM Admin IP", "unknown"),
                 ("Status", "✗ not verified: Unable to resolve OIM admin address")],
            )
        oim_ips = [admin_ip]
        fg_packages_cache: Dict[str, Tuple[List[str], List[str]]] = {}

        for row in rows:
            res, detail_msg = _process_node_non_pulp(
                host, row, build_status, fg_packages_cache, oim_ips
            )
            aggregator.add_node_record(res.to_node_record())
            validated_nodes += 1
            if not res.success:
                all_passed = False
            node_details.append((f"  {row['HOSTNAME']}", detail_msg))

        sig_status = (
            "enforced on all external/customer repositories"
            if all_passed else "signature verification failed or not verified on one or more nodes"
        )
        fields = [
            ("Validated nodes", validated_nodes),
            ("Pulp dependency", "Pulp repository access not required for external group"),
            ("Signature verification", sig_status),
        ] + node_details

        return runtime_result(all_passed, summary, fields)
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return runtime_exception(summary, exc)
