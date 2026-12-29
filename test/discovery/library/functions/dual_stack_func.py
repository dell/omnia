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
Discovery — Dual-Stack Input Validation Check Functions

FVT-level checks for FR-1.1 (console address forms) and FR-2.1 (admin
IPv6 network_spec fields).  These run the production L2 validators
against real input files or crafted inputs and verify accept/reject
behaviour.

All functions return the standard FVT result dict:
    {"success": bool, "details": str, "error": str}
and optionally ``"skipped": True`` when the scenario cannot run in the
current environment (e.g. IPv6 console address on an IPv4-only lab).
"""

import csv
import importlib.util
import json
import logging
import sys
import types
from pathlib import Path
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------------------
# Bootstrap the production validators without requiring an Ansible install.
# ---------------------------------------------------------------------------
_REPO_ROOT = Path(__file__).resolve().parents[4]  # omnia/
_VALIDATION_ROOT = (
    _REPO_ROOT / "src" / "discovery" / "plugins" / "module_utils"
    / "discovery_validation"
)
_SCHEMA_DIR = _VALIDATION_ROOT / "schema"


def _ensure_validators():
    """Lazy-import the production validators into the module namespace."""
    pkg = "discovery_validation"
    if pkg in sys.modules:
        return

    root_pkg = types.ModuleType(pkg)
    root_pkg.__path__ = [str(_VALIDATION_ROOT)]
    root_pkg.__package__ = pkg
    sys.modules[pkg] = root_pkg

    for sub in ("core", "messages", "validators"):
        sub_path = _VALIDATION_ROOT / sub
        sub_full = f"{pkg}.{sub}"
        sub_pkg = types.ModuleType(sub_full)
        sub_pkg.__path__ = [str(sub_path)]
        sub_pkg.__package__ = sub_full
        sys.modules[sub_full] = sub_pkg
        setattr(root_pkg, sub, sub_pkg)

    msgs_spec = importlib.util.spec_from_file_location(
        f"{pkg}.messages.discovery_messages",
        _VALIDATION_ROOT / "messages" / "discovery_messages.py",
    )
    msgs_mod = importlib.util.module_from_spec(msgs_spec)
    msgs_mod.__package__ = f"{pkg}.messages"
    sys.modules[f"{pkg}.messages.discovery_messages"] = msgs_mod
    msgs_spec.loader.exec_module(msgs_mod)

    for mod_name, file_name in (
        ("discovery_config_validator", "discovery_config_validator.py"),
        ("network_spec_validator", "network_spec_validator.py"),
    ):
        fqn = f"{pkg}.validators.{mod_name}"
        spec = importlib.util.spec_from_file_location(
            fqn, _VALIDATION_ROOT / "validators" / file_name,
        )
        mod = importlib.util.module_from_spec(spec)
        mod.__package__ = f"{pkg}.validators"
        sys.modules[fqn] = mod
        spec.loader.exec_module(mod)


def _config_validator():
    _ensure_validators()
    return sys.modules["discovery_validation.validators.discovery_config_validator"]


def _network_spec_validator():
    _ensure_validators()
    return sys.modules["discovery_validation.validators.network_spec_validator"]


def _load_json_schema(name: str) -> dict:
    """Load a JSON schema from the production schema directory."""
    with open(_SCHEMA_DIR / name, encoding="utf-8") as fh:
        return json.load(fh)


_logger = logging.getLogger(__name__)


# =====================================================================
# Real-input readers — read actual config files from the target host
# =====================================================================

def read_real_discovery_config(host) -> Dict[str, Any]:
    """Read and parse the real discovery_config.yml from the target host.

    Returns dict with keys: success, config (dict), error.
    """
    from .discovery_func import _get_input_path, run_on_host
    from ..vars.common_vars import build_cmd, DISCOVERY_CONFIG_FILE

    result: Dict[str, Any] = {"success": False, "config": {}, "error": ""}
    input_path = _get_input_path(host)
    path = f"{input_path}/{DISCOVERY_CONFIG_FILE}"
    cmd_result = run_on_host(host, build_cmd("cat_file", path=path))
    if cmd_result.rc != 0 or not cmd_result.stdout.strip():
        result["error"] = f"Could not read {DISCOVERY_CONFIG_FILE}: {path}"
        return result
    try:
        import yaml
        result["config"] = yaml.safe_load(cmd_result.stdout) or {}
    except Exception as exc:
        result["error"] = f"Failed to parse {DISCOVERY_CONFIG_FILE}: {exc}"
        return result
    result["success"] = True
    return result


def read_real_network_spec(host) -> Dict[str, Any]:
    """Read and parse the real network_spec.yml from the target host.

    Returns dict with keys: success, admin_network (dict), error.
    """
    from .discovery_func import _get_input_path, run_on_host
    from ..vars.common_vars import build_cmd, NETWORK_SPEC_FILE

    result: Dict[str, Any] = {"success": False, "admin_network": {}, "error": ""}
    input_path = _get_input_path(host)
    path = f"{input_path}/{NETWORK_SPEC_FILE}"
    cmd_result = run_on_host(host, build_cmd("cat_file", path=path))
    if cmd_result.rc != 0 or not cmd_result.stdout.strip():
        result["error"] = f"Could not read {NETWORK_SPEC_FILE}: {path}"
        return result
    try:
        import yaml
        config = yaml.safe_load(cmd_result.stdout) or {}
    except Exception as exc:
        result["error"] = f"Failed to parse {NETWORK_SPEC_FILE}: {exc}"
        return result
    networks = config.get("Networks", [])
    for net in networks:
        if "admin_network" in net:
            result["admin_network"] = net["admin_network"]
            break
    result["success"] = True
    return result


def read_real_pxe_mapping(host) -> Dict[str, Any]:
    """Read the real PXE mapping CSV via the symlink (latest run) from the
    target host's output directory.

    Returns dict with keys: success, headers (list), rows (list of dicts),
    path (str), error.
    """
    from .discovery_func import _get_output_path, run_on_host
    from ..vars.common_vars import build_cmd, PXE_MAPPING_SYMLINK

    result: Dict[str, Any] = {
        "success": False, "headers": [], "rows": [], "path": "", "error": "",
    }
    output_path = _get_output_path(host)
    symlink_path = f"{output_path}/{PXE_MAPPING_SYMLINK}"
    result["path"] = symlink_path
    cmd_result = run_on_host(host, build_cmd("cat_file", path=symlink_path))
    if cmd_result.rc != 0 or not cmd_result.stdout.strip():
        result["error"] = f"Could not read PXE mapping via symlink: {symlink_path}"
        return result
    lines = cmd_result.stdout.strip().split("\n")
    if not lines:
        result["error"] = "PXE mapping file is empty"
        return result
    result["headers"] = [h.strip() for h in lines[0].split(",")]
    for line in lines[1:]:
        if line.strip():
            vals = [v.strip() for v in line.split(",")]
            row = dict(zip(result["headers"], vals))
            result["rows"].append(row)
    result["success"] = True
    return result


# =====================================================================
# Real-input validation checks
# =====================================================================

def check_real_console_address(host) -> Dict[str, Any]:
    """V004: Read the real ome_host from discovery_config.yml and validate it.

    Returns standard FVT result dict with 'skipped' if ome_host is empty.
    """
    dc = read_real_discovery_config(host)
    if not dc["success"]:
        return {"success": False, "details": "", "error": dc["error"]}
    config = dc["config"]
    # Accept ome_host or ome_ip (deprecated alias)
    ome_host = (config.get("ome_host") or config.get("ome_ip") or "").strip()
    if not ome_host:
        return {
            "success": True, "skipped": True,
            "details": "ome_host/ome_ip is empty — skipping console address validation",
            "error": "",
        }
    return check_console_address_accepted(ome_host, mechanism="ome")


def check_real_network_spec_validation(host) -> Dict[str, Any]:
    """V006: Read the real network_spec.yml and validate its admin_network.

    Checks:
    - If addr_mode is dual-stack: ipv6_subnet, ipv6_netmask_bits, primary_oim_admin_ipv6 present
    - If addr_mode is ipv4-only: validation passes without IPv6 fields
    """
    ns = read_real_network_spec(host)
    if not ns["success"]:
        return {"success": False, "details": "", "error": ns["error"]}
    admin = ns["admin_network"]
    if not admin:
        return {"success": False, "details": "", "error": "No admin_network in network_spec.yml"}
    addr_mode = admin.get("admin_addr_mode", "ipv4-only") or "ipv4-only"
    return check_dual_stack_network_spec_valid(admin)


def check_real_network_spec_prefix(host) -> Dict[str, Any]:
    """V007: Read the real network_spec.yml and validate IPv6 prefix config.

    If not dual-stack, skip. If dual-stack, verify:
    - ipv6_subnet is a valid IPv6 network address
    - ipv6_netmask_bits is in the valid range (64-120)
    - primary_oim_admin_ipv6 is within the prefix (if set)
    """
    import ipaddress as _ipa

    ns = read_real_network_spec(host)
    if not ns["success"]:
        return {"success": False, "details": "", "error": ns["error"]}
    admin = ns["admin_network"]
    addr_mode = admin.get("admin_addr_mode", "ipv4-only") or "ipv4-only"
    if addr_mode != "dual-stack":
        return {
            "success": True, "skipped": True,
            "details": f"addr_mode={addr_mode} — prefix validation not applicable",
            "error": "",
        }
    failures = []
    details_parts = []

    # Check ipv6_subnet
    ipv6_subnet = (admin.get("ipv6_subnet") or "").strip()
    if not ipv6_subnet:
        failures.append("ipv6_subnet is empty in dual-stack mode")
    else:
        try:
            _ipa.ip_address(ipv6_subnet)
            details_parts.append(f"ipv6_subnet={ipv6_subnet}")
        except ValueError:
            failures.append(f"ipv6_subnet='{ipv6_subnet}' is not a valid IPv6 address")

    # Check ipv6_netmask_bits
    ipv6_bits = admin.get("ipv6_netmask_bits", "")
    if ipv6_bits:
        try:
            bits = int(ipv6_bits)
            if 64 <= bits <= 120:
                details_parts.append(f"ipv6_netmask_bits={bits}")
            else:
                failures.append(
                    f"ipv6_netmask_bits={bits} outside valid range 64-120"
                )
        except (ValueError, TypeError):
            failures.append(f"ipv6_netmask_bits='{ipv6_bits}' is not a valid integer")
    else:
        failures.append("ipv6_netmask_bits is empty in dual-stack mode")

    # Check primary_oim_admin_ipv6 is within prefix (if set)
    admin_ipv6 = (admin.get("primary_oim_admin_ipv6") or "").strip()
    if admin_ipv6 and ipv6_subnet and ipv6_bits:
        try:
            network = _ipa.ip_network(f"{ipv6_subnet}/{ipv6_bits}", strict=False)
            addr = _ipa.ip_address(admin_ipv6)
            if addr in network:
                details_parts.append(f"primary_oim_admin_ipv6={admin_ipv6} in {network}")
            else:
                failures.append(
                    f"primary_oim_admin_ipv6={admin_ipv6} not in {network}"
                )
        except ValueError as exc:
            failures.append(f"prefix check error: {exc}")
    elif admin_ipv6:
        details_parts.append(f"primary_oim_admin_ipv6={admin_ipv6} (prefix check skipped)")

    if failures:
        msg = "; ".join(failures)
        return {"success": False, "details": msg, "error": msg}
    return {
        "success": True,
        "details": "; ".join(details_parts) if details_parts else "dual-stack prefix config valid",
        "error": "",
    }


def check_real_omrs_console_address(host) -> Dict[str, Any]:
    """V008: Read the real omrs_host from discovery_config.yml and validate it.

    Returns standard FVT result dict with 'skipped' if omrs not configured.
    """
    dc = read_real_discovery_config(host)
    if not dc["success"]:
        return {"success": False, "details": "", "error": dc["error"]}
    config = dc["config"]
    mechanism = (config.get("discovery_mechanism") or "").strip().lower()
    omrs_host = (config.get("omrs_host") or config.get("omrs_ip") or "").strip()
    if mechanism != "omrs" or not omrs_host:
        return {
            "success": True, "skipped": True,
            "details": "OMRS not configured — skipping OMRS console validation",
            "error": "",
        }
    return check_console_address_accepted(omrs_host, mechanism="omrs")


def check_real_idrac_bmc_ipv6(host) -> Dict[str, Any]:
    """V011: Read the real PXE mapping and check iDRAC BMC_IPV6 behavior.

    Skipped unless the mechanism is idrac (or the deprecated magellan).
    ipv4-only: BMC_IPV6, ADMIN_IPV6 and IB_IPV6 are empty for every row.
    dual-stack: every populated BMC_IPV6 is a global-unicast or unique-local
    IPv6, a row without BMC_IPV6 has empty ADMIN_IPV6 and IB_IPV6, and every
    populated ADMIN_IPV6 shares the last 16 bits of its BMC_IPV6.
    BMC_IPV4 is populated in both modes.
    """
    import ipaddress as _ipa
    from .discovery_func import check_discovery_status_mechanism

    status = check_discovery_status_mechanism(host)
    mechanism = status.get("mechanism", "")
    if mechanism not in ("idrac", "magellan"):
        return {
            "success": True, "skipped": True,
            "details": f"Mechanism is '{mechanism}' — iDRAC BMC_IPV6 check not applicable",
            "error": "",
        }
    ns = read_real_network_spec(host)
    if not ns["success"]:
        return {"success": False, "details": "", "error": ns["error"]}
    admin_mode = (ns["admin_network"].get("admin_addr_mode") or "ipv4-only")
    mapping = read_real_pxe_mapping(host)
    if not mapping["success"]:
        return {"success": False, "details": "", "error": mapping["error"]}

    allowed = (_ipa.IPv6Network("2000::/3"), _ipa.IPv6Network("fc00::/7"))
    failures = []
    for row in mapping["rows"]:
        svc = row.get("SERVICE_TAG", "?")
        bmc_ipv6 = row.get("BMC_IPV6", "").strip()
        admin_ipv6 = row.get("ADMIN_IPV6", "").strip()
        ib_ipv6 = row.get("IB_IPV6", "").strip()
        bmc_ipv4 = (row.get("BMC_IPV4") or row.get("BMC_IP") or "").strip()
        if not bmc_ipv4:
            failures.append(f"{svc}: BMC_IPV4 is empty")
        if admin_mode != "dual-stack":
            for name, value in (("BMC_IPV6", bmc_ipv6), ("ADMIN_IPV6", admin_ipv6),
                                ("IB_IPV6", ib_ipv6)):
                if value:
                    failures.append(f"{svc}: {name}='{value}' (ipv4-only: should be empty)")
            continue
        if not bmc_ipv6:
            for name, value in (("ADMIN_IPV6", admin_ipv6), ("IB_IPV6", ib_ipv6)):
                if value:
                    failures.append(f"{svc}: {name}='{value}' without a BMC_IPV6")
            continue
        try:
            addr = _ipa.IPv6Address(bmc_ipv6)
        except ValueError:
            failures.append(f"{svc}: BMC_IPV6='{bmc_ipv6}' is not valid IPv6")
            continue
        if not any(addr in net for net in allowed):
            failures.append(
                f"{svc}: BMC_IPV6='{bmc_ipv6}' is not global unicast or unique-local"
            )
        if admin_ipv6:
            try:
                admin_low = int(_ipa.IPv6Address(admin_ipv6)) & 0xFFFF
            except ValueError:
                failures.append(f"{svc}: ADMIN_IPV6='{admin_ipv6}' is not valid IPv6")
            else:
                if admin_low != (int(addr) & 0xFFFF):
                    failures.append(
                        f"{svc}: ADMIN_IPV6='{admin_ipv6}' does not share the last 16 bits "
                        f"of BMC_IPV6='{bmc_ipv6}'"
                    )
    if failures:
        msg = "; ".join(failures[:5])
        return {"success": False, "details": msg, "error": msg}
    return {
        "success": True,
        "details": f"All {len(mapping['rows'])} rows consistent for admin_addr_mode={admin_mode}",
        "error": "",
    }


def check_real_canonical_header(host) -> Dict[str, Any]:
    """V012: Read the real PXE mapping and verify canonical header layout.

    Checks ADMIN_IPV6/BMC_IPV6 present, correct order, 15 columns.
    """
    mapping = read_real_pxe_mapping(host)
    if not mapping["success"]:
        return {"success": False, "details": "", "error": mapping["error"]}
    headers = mapping["headers"]
    failures = []
    for col in ("ADMIN_IPV6", "BMC_IPV6"):
        if col not in headers:
            failures.append(f"{col} missing from header")
    if len(headers) != 15:
        failures.append(f"Expected 15 columns, got {len(headers)}")
    if "IB_IPV6" in headers:
        idx = headers.index("IB_IPV6")
        if idx + 3 < len(headers):
            if (headers[idx + 1] != "ADMIN_IPV6" or
                    headers[idx + 2] != "BMC_IPV6" or
                    headers[idx + 3] != "XNAME"):
                failures.append(
                    f"Order wrong: expected IB_IPV6->ADMIN_IPV6->BMC_IPV6->XNAME, "
                    f"got {headers[idx:idx + 4]}")
        else:
            failures.append(
                f"Order wrong: IB_IPV6 is column {idx + 1} of {len(headers)}; "
                f"ADMIN_IPV6, BMC_IPV6 and XNAME must follow it")
    if failures:
        msg = "; ".join(failures)
        return {"success": False, "details": msg, "error": msg}
    return {
        "success": True,
        "details": f"Header has {len(headers)} canonical columns in correct order",
        "error": "",
    }


def check_real_console_address_not_invalid(host) -> Dict[str, Any]:
    """V005: Read the real ome_host from discovery_config.yml and verify it
    is NOT an invalid address (link-local, loopback, multicast, malformed).

    - If ome_host is empty: skip.
    - If ome_host is a valid address: pass.
    - If ome_host is link-local/loopback/multicast/malformed: fail.
    """
    import ipaddress as _ipa

    dc = read_real_discovery_config(host)
    if not dc["success"]:
        return {"success": False, "details": "", "error": dc["error"]}
    config = dc["config"]
    ome_host = (config.get("ome_host") or config.get("ome_ip") or "").strip()
    if not ome_host:
        return {
            "success": True, "skipped": True,
            "details": "ome_host/ome_ip is empty — skipping invalid address check",
            "error": "",
        }
    return _validate_address_not_invalid(ome_host, "ome_host")


def check_real_omrs_address_not_invalid(host) -> Dict[str, Any]:
    """V009: Read the real omrs_host from discovery_config.yml and verify it
    is NOT an invalid address.

    - If OMRS not configured: skip.
    - If omrs_host is valid: pass.
    - If omrs_host is link-local/loopback/multicast/malformed: fail.
    """
    dc = read_real_discovery_config(host)
    if not dc["success"]:
        return {"success": False, "details": "", "error": dc["error"]}
    config = dc["config"]
    mechanism = (config.get("discovery_mechanism") or "").strip().lower()
    omrs_host = (config.get("omrs_host") or config.get("omrs_ip") or "").strip()
    if mechanism != "omrs" or not omrs_host:
        return {
            "success": True, "skipped": True,
            "details": "OMRS not configured — skipping invalid address check",
            "error": "",
        }
    return _validate_address_not_invalid(omrs_host, "omrs_host")


def _validate_address_not_invalid(value: str, field: str) -> Dict[str, Any]:
    """Check that an address is not link-local, loopback, multicast, or malformed."""
    import ipaddress as _ipa

    # Brackets belong to URLs, not to a configured address; the product validator rejects them.
    if value.startswith("[") or value.endswith("]"):
        msg = f"{field}='{value}' is malformed (brackets are not part of an address)"
        return {"success": False, "details": msg, "error": msg}

    # Try parsing as IP address
    try:
        addr = _ipa.ip_address(value)
        issues = []
        if addr.is_link_local:
            issues.append("link-local")
        if addr.is_loopback:
            issues.append("loopback")
        if addr.is_multicast:
            issues.append("multicast")
        if issues:
            msg = f"{field}='{value}' is {', '.join(issues)}"
            return {"success": False, "details": msg, "error": msg}
        return {
            "success": True,
            "details": f"{field}='{value}' is a valid {type(addr).__name__}",
            "error": "",
        }
    except ValueError:
        pass

    # Not a raw IP — could be a hostname; validate it's not obviously malformed
    if not value or " " in value or "!" in value:
        msg = f"{field}='{value}' is malformed"
        return {"success": False, "details": msg, "error": msg}

    return {
        "success": True,
        "details": f"{field}='{value}' is a valid hostname/address",
        "error": "",
    }


def check_real_alias_conflict(host) -> Dict[str, Any]:
    """V021: Read real discovery_config.yml and check for ome_host/ome_ip conflict.

    - If both ome_host and ome_ip present with DIFFERENT values: fail.
    - If both present with same value: pass (deprecated but not conflicting).
    - If only one or neither present: pass.
    - Also checks omrs_host/omrs_ip the same way.
    """
    dc = read_real_discovery_config(host)
    if not dc["success"]:
        return {"success": False, "details": "", "error": dc["error"]}
    config = dc["config"]
    conflicts = []

    # Check ome_host vs ome_ip
    ome_host = (config.get("ome_host") or "").strip()
    ome_ip = (config.get("ome_ip") or "").strip()
    if ome_host and ome_ip and ome_host != ome_ip:
        conflicts.append(
            f"ome_host='{ome_host}' vs ome_ip='{ome_ip}' — values differ"
        )

    # Check omrs_host vs omrs_ip
    omrs_host = (config.get("omrs_host") or "").strip()
    omrs_ip = (config.get("omrs_ip") or "").strip()
    if omrs_host and omrs_ip and omrs_host != omrs_ip:
        conflicts.append(
            f"omrs_host='{omrs_host}' vs omrs_ip='{omrs_ip}' — values differ"
        )

    if conflicts:
        msg = "; ".join(conflicts)
        return {"success": False, "details": msg, "error": msg}

    details_parts = []
    if ome_host and ome_ip:
        details_parts.append(f"ome_host=ome_ip='{ome_host}' (same, no conflict)")
    elif ome_host:
        details_parts.append(f"ome_host='{ome_host}' (canonical only, no alias)")
    elif ome_ip:
        details_parts.append(f"ome_ip='{ome_ip}' (deprecated alias only)")
    else:
        details_parts.append("OME not configured")

    if omrs_host and omrs_ip:
        details_parts.append(f"omrs_host=omrs_ip='{omrs_host}' (same, no conflict)")
    elif omrs_host:
        details_parts.append(f"omrs_host='{omrs_host}' (canonical only)")
    elif omrs_ip:
        details_parts.append(f"omrs_ip='{omrs_ip}' (deprecated alias only)")

    return {
        "success": True,
        "details": "; ".join(details_parts) if details_parts else "No aliases configured",
        "error": "",
    }


# =====================================================================
# TC-FVT-001: Console address accepted (FR-1.1 / AC-001)
# =====================================================================

def check_console_address_accepted(
    value: str,
    mechanism: str = "ome",
) -> Dict[str, Any]:
    """Verify that *value* is accepted as a valid console address.

    For IPv4 addresses this always works.  For IPv6 or hostname the
    validator accepts the form; actual reachability needs the dual-stack
    lab.

    Returns:
        Standard FVT result dict.
    """
    validator = _config_validator()
    ip_key = "ome_ip" if mechanism == "ome" else "omrs_ip"
    config = {"discovery_mechanism": mechanism, ip_key: value}
    errors: List[str] = []
    validator.validate(config, errors)

    if not errors:
        return {
            "success": True,
            "details": f"'{value}' accepted for {ip_key}",
            "error": "",
        }
    return {
        "success": False,
        "details": f"'{value}' rejected: {'; '.join(errors)}",
        "error": f"Expected '{value}' to be accepted but got: {errors}",
    }


# =====================================================================
# TC-FVT-002: Invalid console address rejected (FR-1.1 / AC-001)
# =====================================================================

def check_console_address_rejected(
    value: str,
    expected_keyword: str = "",
    mechanism: str = "ome",
) -> Dict[str, Any]:
    """Verify that *value* is rejected before any console connection.

    Args:
        value: The invalid address to test.
        expected_keyword: A substring that must appear in the error
            (e.g. "link-local", "loopback").  Empty means any error.
        mechanism: Discovery mechanism ("ome" or "omrs").

    Returns:
        Standard FVT result dict.
    """
    validator = _config_validator()
    ip_key = "ome_ip" if mechanism == "ome" else "omrs_ip"
    config = {"discovery_mechanism": mechanism, ip_key: value}
    errors: List[str] = []
    validator.validate(config, errors)

    if not errors:
        return {
            "success": False,
            "details": f"'{value}' was accepted — expected rejection",
            "error": f"Invalid address '{value}' passed validation",
        }

    error_text = "; ".join(errors)
    if expected_keyword and expected_keyword not in error_text:
        return {
            "success": False,
            "details": (
                f"'{value}' rejected but keyword '{expected_keyword}' "
                f"not in error: {error_text}"
            ),
            "error": (
                f"Expected '{expected_keyword}' in error for '{value}': "
                f"{error_text}"
            ),
        }

    return {
        "success": True,
        "details": f"'{value}' correctly rejected: {error_text}",
        "error": "",
    }


# =====================================================================
# TC-FVT-003: Dual-stack network_spec valid (FR-2.1 / AC-002)
# =====================================================================

def check_dual_stack_network_spec_valid(
    admin_config: Dict[str, Any],
) -> Dict[str, Any]:
    """Verify that a dual-stack admin_network block passes L2 validation.

    Args:
        admin_config: The admin_network dict (e.g. with admin_addr_mode,
            ipv6_subnet, ipv6_netmask_bits, primary_oim_admin_ipv6).

    Returns:
        Standard FVT result dict.
    """
    validator = _network_spec_validator()
    config_data = {"Networks": [{"admin_network": admin_config}]}
    errors: List[str] = []
    validator.validate(config_data, errors)

    if not errors:
        mode = admin_config.get("admin_addr_mode", "ipv4-only")
        return {
            "success": True,
            "details": (
                f"admin_addr_mode='{mode}' network_spec passes L2 validation"
            ),
            "error": "",
        }
    return {
        "success": False,
        "details": f"L2 errors: {'; '.join(errors)}",
        "error": f"Expected validation to pass but got: {errors}",
    }


def check_network_spec_rejected(
    admin_config: Dict[str, Any],
    expected_keyword: str = "",
) -> Dict[str, Any]:
    """Verify that the admin_network block is rejected by L2 validation.

    Args:
        admin_config: The admin_network dict with invalid fields.
        expected_keyword: Substring that must appear in the error.

    Returns:
        Standard FVT result dict.
    """
    validator = _network_spec_validator()
    config_data = {"Networks": [{"admin_network": admin_config}]}
    errors: List[str] = []
    validator.validate(config_data, errors)

    if not errors:
        return {
            "success": False,
            "details": "Config was accepted — expected rejection",
            "error": f"Expected rejection for {admin_config} but got no errors",
        }

    error_text = "; ".join(errors)
    if expected_keyword and expected_keyword not in error_text:
        return {
            "success": False,
            "details": (
                f"Rejected but keyword '{expected_keyword}' not in: "
                f"{error_text}"
            ),
            "error": (
                f"Expected '{expected_keyword}' in error: {error_text}"
            ),
        }

    return {
        "success": True,
        "details": f"Correctly rejected: {error_text}",
        "error": "",
    }


# =====================================================================
# TC-FVT-013 / V010: OMRS IPv6 URL bracketing (FR-1.2 / AC-001)
# =====================================================================

def check_omrs_ipv6_url_bracketed(
    ip: str,
    expected_base: str,
    expected_api: str,
) -> Dict[str, Any]:
    """Verify that OMEClient brackets IPv6 in OMRS URLs.

    Imports OMEClient with mocked requests/urllib3 and checks that
    base_url and api_url are correctly formed for the OMRS mechanism.

    Args:
        ip: The console address to pass to OMEClient.
        expected_base: Expected base_url (e.g. "https://[fd00::101]").
        expected_api: Expected api_url (e.g. "https://[fd00::101]/api/v1").

    Returns:
        Standard FVT result dict.
    """
    import importlib
    from unittest.mock import MagicMock

    # Mock requests and urllib3 to prevent real HTTP connections
    mock_requests = MagicMock()
    mock_urllib3 = MagicMock()

    import sys as _sys
    orig_requests = _sys.modules.get("requests")
    orig_urllib3 = _sys.modules.get("urllib3")
    orig_ome = _sys.modules.get("ome_server_inventory")
    _sys.modules["requests"] = mock_requests
    _sys.modules["urllib3"] = mock_urllib3

    try:
        mod_path = str(_REPO_ROOT / "src" / "discovery" / "plugins" / "modules")
        if mod_path not in _sys.path:
            _sys.path.insert(0, mod_path)

        if "ome_server_inventory" in _sys.modules:
            del _sys.modules["ome_server_inventory"]
        ome_mod = importlib.import_module("ome_server_inventory")
        client = ome_mod.OMEClient(
            ip, "admin", "pass", discovery_mechanism="omrs",
        )

        if client.base_url != expected_base:
            return {
                "success": False,
                "details": f"base_url={client.base_url}, expected={expected_base}",
                "error": f"OMRS base_url mismatch: {client.base_url} != {expected_base}",
            }
        if client.api_url != expected_api:
            return {
                "success": False,
                "details": f"api_url={client.api_url}, expected={expected_api}",
                "error": f"OMRS api_url mismatch: {client.api_url} != {expected_api}",
            }

        return {
            "success": True,
            "details": f"OMRS URL correctly formed: base={client.base_url}, api={client.api_url}",
            "error": "",
        }
    except Exception as exc:
        return {
            "success": False,
            "details": f"Exception during URL check: {exc}",
            "error": str(exc),
        }
    finally:
        if orig_requests is not None:
            _sys.modules["requests"] = orig_requests
        elif "requests" in _sys.modules:
            del _sys.modules["requests"]
        if orig_urllib3 is not None:
            _sys.modules["urllib3"] = orig_urllib3
        elif "urllib3" in _sys.modules:
            del _sys.modules["urllib3"]
        # the module imported above is bound to the mocks: put back the one that was there, or drop it
        if orig_ome is not None:
            _sys.modules["ome_server_inventory"] = orig_ome
        else:
            _sys.modules.pop("ome_server_inventory", None)


# ── iDRAC BMC_IPV6 checks (FR-1.3 / TC-FVT-014) ─────────────────────────────


def check_idrac_bmc_ipv6_empty(
    pxe_mapping_path: str,
) -> Dict[str, Any]:
    """Check that BMC_IPV6 is empty for every row in an ipv4-only iDRAC PXE mapping.

    Reads the CSV at *pxe_mapping_path* and asserts that every data row
    has an empty ``BMC_IPV6`` column.  Returns the standard FVT result
    dict with ``non_empty_rows`` listing any offending service tags.
    """
    import csv

    try:
        with open(pxe_mapping_path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if "BMC_IPV6" not in (reader.fieldnames or []):
                return {
                    "success": False,
                    "details": "BMC_IPV6 column missing from CSV header",
                    "error": "BMC_IPV6 column missing from CSV header",
                }
            non_empty: List[str] = []
            for row in reader:
                bmc_ipv6 = row.get("BMC_IPV6", "").strip()
                if bmc_ipv6:
                    non_empty.append(
                        f"{row.get('SERVICE_TAG', '?')}={bmc_ipv6}"
                    )
            if non_empty:
                detail = f"Non-empty BMC_IPV6 in {len(non_empty)} row(s): {non_empty}"
                return {
                    "success": False,
                    "details": detail,
                    "error": detail,
                    "non_empty_rows": non_empty,
                }
            return {
                "success": True,
                "details": "All BMC_IPV6 values are empty",
                "error": "",
            }
    except Exception as exc:
        return {
            "success": False,
            "details": str(exc),
            "error": str(exc),
        }


def check_canonical_header_layout(
    pxe_mapping_path: str,
) -> Dict[str, Any]:
    """Check that the PXE mapping CSV header includes ADMIN_IPV6 and BMC_IPV6
    in the canonical order (..., IB_IPV6, ADMIN_IPV6, BMC_IPV6, XNAME).
    """
    import csv

    try:
        with open(pxe_mapping_path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            header = next(reader, [])

        for col in ("IB_IPV6", "ADMIN_IPV6", "BMC_IPV6"):
            if col not in header:
                return {
                    "success": False,
                    "details": f"Missing {col} in header: {header}",
                    "error": f"Missing {col} in header: {header}",
                }

        idx_ib = header.index("IB_IPV6")
        idx_admin = header.index("ADMIN_IPV6")
        idx_bmc = header.index("BMC_IPV6")

        if not (idx_ib < idx_admin < idx_bmc):
            return {
                "success": False,
                "details": (
                    f"Column order wrong: IB_IPV6={idx_ib}, "
                    f"ADMIN_IPV6={idx_admin}, BMC_IPV6={idx_bmc}"
                ),
                "error": "Column order does not match canonical layout",
            }

        return {
            "success": True,
            "details": "Header layout matches canonical order",
            "error": "",
        }
    except Exception as exc:
        return {
            "success": False,
            "details": str(exc),
            "error": str(exc),
        }
