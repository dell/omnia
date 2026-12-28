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
import ipaddress
import os
import posixpath
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple
from urllib.parse import urlsplit

from ._prepare_helpers import read_yaml_mapping
from ._pxeboot_helpers import (
    direct_cloud_init_probe,
    load_runtime_context,
    remote_command,
    runtime_exception,
    runtime_result,
)
from ._dnf_repo_probe import EFFECTIVE_REPO_PROBE_COMMAND, parse_effective_repo_probe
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
    verified: bool = True

    def to_node_record(self) -> NodeValidationRecord:
        """Convert result into standard Orchestrator validation node record format.

        A node that could not be inspected fails the packages stage with the reason, and its
        service and cloud-init stages are reported as not evaluated instead of failed.
        """
        pf = list(self.findings) if not self.success else []
        if not self.verified:
            unchecked = {"result": "not_evaluated", "findings": []}
            stages = {
                "packages": {"result": "failed", "findings": pf,
                             "declared_extras": list(self.declared_extras)},
                "services": dict(unchecked),
                "cloud_init": dict(unchecked),
                "functional": {"result": "failed", "findings": []},
            }
            return NodeValidationRecord(
                self.hostname, f"TAG_{self.hostname}", self.functional_group, stages
            )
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
    default_gpgcheck: bool = False,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Parse YUM/DNF repository INI text into structured repo descriptors.

    Duplicate section names inside ``repo_content`` are reported as findings instead of
    dropping every entry. Duplicates across separate files are detected by the effective
    repository probe (``EFFECTIVE_REPO_PROBE_SCRIPT``), which reads each file separately.

    Args:
        repo_content: Raw text content of one or more repository sections.
        default_gpgcheck: Inherited gpgcheck value; DNF's built-in default is False
            (dnf.conf(5)), overridden by ``[main] gpgcheck``.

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

    The mirror is identified by the OIM admin address and a /pulp/content/ path on every
    baseurl. A repository with any other baseurl, a mirrorlist or metalink, an unknown host,
    or an empty baseurl is a customer repository and must enable gpgcheck.
    """
    if str(repo.get("mirrorlist") or "").strip() or str(repo.get("metalink") or "").strip():
        return True
    urls = str(repo.get("baseurl", "")).split()
    oim_candidates = {ip.strip() for ip in allowed_oim_ips if str(ip).strip()}
    env_ip = os.getenv("SYSTEM_ADMIN_NIC_IPV4", "").strip()
    if env_ip:
        oim_candidates.add(env_ip)
    if not urls or not oim_candidates:
        return True
    for url in urls:
        parts = urlsplit(url)
        if parts.hostname not in oim_candidates or not parts.path.startswith("/pulp/content/"):
            return True
    return False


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


def _read_effective_repo_configs(
    host,
    row: Dict[str, str],
) -> Tuple[bool, List[Dict[str, Any]], List[str]]:
    """Return (read_ok, repos, findings) for DNF's effective repositories on one node."""
    probe = remote_command(host, row, EFFECTIVE_REPO_PROBE_COMMAND)
    if probe.rc != 0:
        return False, [], [f"Effective DNF repository probe failed (exit {probe.rc})"]
    repos, findings = parse_effective_repo_probe(probe.stdout)
    if repos is None:
        return False, [], findings
    if not repos:
        return False, [], ["No DNF repositories are configured on the node"]
    return True, repos, findings


def _not_verified_result(row: Dict[str, str], fg: str, reason: str) -> NonPulpValidationResult:
    """Return a failed result for a node whose configuration could not be inspected."""
    return NonPulpValidationResult(
        success=False,
        hostname=row.get("HOSTNAME", "unknown"),
        functional_group=fg,
        origin="unverifiable",
        package_status="unverifiable",
        findings=[reason],
        verified=False,
    )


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
        return _not_verified_result(row, fg, err), f"✗ not verified: {err}"

    installed_pkgs = parse_rpm_query_output(rpm_cmd.stdout)
    read_ok, repo_configs, repo_read_findings = _read_effective_repo_configs(host, row)
    if not read_ok:
        err = "; ".join(repo_read_findings)
        return _not_verified_result(row, fg, err), f"✗ not verified: {err}"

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


TRACE_REQUIRED_PHASES: Tuple[str, ...] = ("build", "deploy", "validate")

DEFAULT_PULP_PORTS: Tuple[int, ...] = (2225, 24817)


def _normalize_host(raw_host: str) -> str:
    clean = raw_host.strip().lower().strip('[]')
    try:
        ip = ipaddress.ip_address(clean)
        return ip.exploded.lower()
    except ValueError:
        return clean

def _parse_url_dest(url: str) -> Tuple[Optional[str], Optional[int], str, Optional[str]]:
    try:
        p = urlsplit(url)
    except ValueError as exc:
        return None, None, '', f"Malformed destination URL '{url}': {exc}"
    h = (p.hostname or '').lower().strip()
    try:
        port = p.port or (443 if p.scheme == 'https' else (80 if p.scheme == 'http' else None))
    except ValueError:
        return None, None, '', f"Malformed port in destination URL '{url}'"
    return _normalize_host(h) if h else None, port, p.path.lower(), None

def _parse_raw_host_dest(
    raw_host: str, port_val: Any
) -> Tuple[Optional[str], Optional[int], str, Optional[str]]:
    port = None
    if port_val is not None:
        try:
            port = int(str(port_val).strip())
            if not 1 <= port <= 65535:
                return None, None, '', f"Invalid port range in destination: '{port_val}'"
        except (ValueError, TypeError):
            return None, None, '', f"Malformed port in destination: '{port_val}'"
    raw = raw_host.strip()
    if raw.startswith('[') and ']:' in raw:
        h_part, p_part = raw[1:].split(']:', 1)
        if p_part.isdigit():
            return _normalize_host(h_part), int(p_part), '', None
    elif raw.startswith('[') and raw.endswith(']'):
        return _normalize_host(raw[1:-1]), port, '', None
    elif ':' in raw and raw.count(':') == 1:
        h_part, p_part = raw.rsplit(':', 1)
        if p_part.isdigit():
            return _normalize_host(h_part), int(p_part), '', None
    return _normalize_host(raw), port, '', None

def _parse_destination(
    call: Dict[str, Any],
) -> Tuple[Optional[str], Optional[int], str, Optional[str]]:
    url = str(call.get('url') or '').strip()
    if url:
        return _parse_url_dest(url)
    raw_host = str(call.get('host') or '').strip()
    if not raw_host:
        return None, None, '', 'Missing destination host and URL in call record'
    return _parse_raw_host_dest(raw_host, call.get('port'))

def _parse_allowed_endpoint(endpoint: str) -> Tuple[str, Optional[int]]:
    ep = str(endpoint or '').strip()
    if '://' in ep:
        p = urlsplit(ep)
        port = p.port or (443 if p.scheme == 'https' else (80 if p.scheme == 'http' else None))
        return _normalize_host(p.hostname or ''), port
    if ep.startswith('[') and ']:' in ep:
        h, p = ep[1:].split(']:', 1)
        if p.isdigit():
            return _normalize_host(h), int(p)
    elif ep.startswith('[') and ep.endswith(']'):
        return _normalize_host(ep[1:-1]), None
    elif ':' in ep and ep.count(':') == 1:
        h, p = ep.rsplit(':', 1)
        if p.isdigit():
            return _normalize_host(h), int(p)
    return _normalize_host(ep), None

def _verify_trace_coverage(
    trace_coverage: Optional[Mapping[str, Any]],
    expected_candidate_build_id: str,
) -> List[str]:
    """Return findings unless the capture spans every required phase of the expected candidate."""
    if not isinstance(trace_coverage, Mapping) or not trace_coverage:
        return [
            "Trace coverage is missing; the capture cannot be shown to span "
            f"{', '.join(TRACE_REQUIRED_PHASES)}"
        ]
    findings: List[str] = []
    missing = [phase for phase in TRACE_REQUIRED_PHASES if trace_coverage.get(phase) is not True]
    if missing:
        findings.append(f"Trace capture does not cover required phase(s): {missing}")
    clean_candidate = str(expected_candidate_build_id or "").strip()
    coverage_candidate = str(trace_coverage.get("candidate_build_id") or "").strip()
    if not clean_candidate:
        findings.append("Expected candidate build ID must be provided to bind the trace capture")
    elif coverage_candidate != clean_candidate:
        findings.append(
            f"Trace capture candidate '{coverage_candidate or 'missing'}' "
            f"does not match expected '{clean_candidate}'"
        )
    return findings


def _parse_endpoint_list(
    endpoints: Sequence[str],
    label: str,
) -> Tuple[List[Tuple[str, Optional[int]]], List[str]]:
    """Parse configured endpoints, reporting malformed entries instead of raising."""
    parsed: List[Tuple[str, Optional[int]]] = []
    findings: List[str] = []
    for endpoint in endpoints or ():
        if not endpoint or not str(endpoint).strip():
            continue
        try:
            parsed.append(_parse_allowed_endpoint(endpoint))
        except ValueError:
            findings.append(f"Malformed {label} endpoint '{endpoint}'")
    return parsed, findings


def _is_pulp_destination(
    host: str,
    port: Optional[int],
    path: str,
    pulp_parsed: Sequence[Tuple[str, Optional[int]]],
) -> bool:
    """Return True when a destination is a configured Pulp endpoint or a known Pulp pattern."""
    if "/pulp/" in path or port in DEFAULT_PULP_PORTS or host.endswith(".pulp.internal"):
        return True
    return any(host == h and (p is None or port == p) for h, p in pulp_parsed)


def _evaluate_trace_call(
    call: Any,
    allowed_parsed: Sequence[Tuple[str, Optional[int]]],
    pulp_parsed: Sequence[Tuple[str, Optional[int]]],
) -> Optional[str]:
    """Return the finding for one observed network call, or None when it is allowed."""
    if not isinstance(call, dict):
        return f"Invalid call record: expected dict, got {type(call).__name__}"

    dest_host, dest_port, dest_path, parse_err = _parse_destination(call)
    if parse_err:
        return f"Air-gap breach: {parse_err}"
    if not dest_host:
        return f"Invalid call record with missing destination: {call}"
    if _is_pulp_destination(dest_host, dest_port, dest_path, pulp_parsed):
        return f"Air-gap breach: unexpected network call to Pulp endpoint '{dest_host}'"
    if any(dest_host == h and (p is None or dest_port == p) for h, p in allowed_parsed):
        return None
    dest_repr = f"{dest_host}:{dest_port}" if dest_port else dest_host
    return f"Air-gap breach: unconfigured external network call to '{dest_repr}'"


def verify_airgap_network_trace(
    network_calls: Optional[Sequence[Dict[str, Any]]],
    configured_endpoints: Sequence[str],
    trace_coverage: Optional[Mapping[str, Any]] = None,
    expected_candidate_build_id: str = "",
    pulp_endpoints: Sequence[str] = (),
) -> Tuple[bool, List[str]]:
    """Verify air-gapped operation has zero unconfigured network calls (TC-NFT-012, NFR-5).

    A missing capture is not verified. A capture, empty or not, is only compliant when its
    coverage proves it spans build, deploy and validate for the expected candidate build.

    Args:
        network_calls: Observed network calls with destination keys ('host', 'port', 'url').
        configured_endpoints: Explicitly configured allowed endpoints/hosts.
        trace_coverage: Capture coverage, e.g. ``{"candidate_build_id": "b-1", "build": True,
            "deploy": True, "validate": True}``.
        expected_candidate_build_id: Candidate build the capture must belong to.
        pulp_endpoints: Configured Pulp endpoints (e.g. ``"<oim_admin_ip>:<pulp_port>"``);
            any call to them is a breach in non-Pulp mode.

    Returns:
        Tuple of (is_airgap_compliant, findings).
    """
    findings: List[str] = []

    if network_calls is None:
        findings.append("Network capture is missing; air-gap compliance cannot be verified")
        return False, findings

    findings.extend(_verify_trace_coverage(trace_coverage, expected_candidate_build_id))
    allowed_parsed, allowed_errors = _parse_endpoint_list(configured_endpoints, "configured")
    pulp_parsed, pulp_errors = _parse_endpoint_list(pulp_endpoints, "Pulp")
    findings.extend(allowed_errors + pulp_errors)

    for call in network_calls:
        finding = _evaluate_trace_call(call, allowed_parsed, pulp_parsed)
        if finding:
            findings.append(finding)

    is_compliant = len(findings) == 0
    return is_compliant, findings
