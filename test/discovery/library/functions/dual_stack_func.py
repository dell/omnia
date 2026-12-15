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
against crafted inputs and verify accept/reject behaviour.

All functions return the standard FVT result dict:
    {"success": bool, "details": str, "error": str}
and optionally ``"skipped": True`` when the scenario cannot run in the
current environment (e.g. IPv6 console address on an IPv4-only lab).
"""

import importlib.util
import json
import sys
import types
from pathlib import Path
from typing import Any, Dict, List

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


# ── Magellan BMC_IPV6 checks (FR-1.3 / TC-FVT-014) ─────────────────────────


def check_magellan_bmc_ipv6_empty(
    pxe_mapping_path: str,
) -> Dict[str, Any]:
    """Check that BMC_IPV6 is empty for every row in a Magellan PXE mapping.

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


def check_admin_ipv6_derivation(
    pxe_mapping_path: str,
    admin_ipv6_subnet: str = "fd00::",
) -> Dict[str, Any]:
    """Check that ADMIN_IPV6 is derived correctly for rows with BMC_IP.

    Reads the CSV, recomputes the expected ADMIN_IPV6 from each row's
    BMC_IP using the same formula (subnet + octet3*256 + octet4), and
    compares with the actual value.  Collisions are allowed to be empty.
    """
    import csv
    import ipaddress as _ipa

    try:
        with open(pxe_mapping_path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            mismatches: List[str] = []
            for row in reader:
                bmc_ip = row.get("BMC_IPV4", "").strip()
                actual = row.get("ADMIN_IPV6", "").strip()
                svc = row.get("SERVICE_TAG", "?")
                if not bmc_ip:
                    if actual:
                        mismatches.append(f"{svc}: no BMC_IP but ADMIN_IPV6='{actual}'")
                    continue
                # Empty is acceptable (collision cleared).
                if not actual:
                    continue
                # Recompute expected value.
                parts = bmc_ip.split(".")
                if len(parts) != 4:
                    continue
                offset = int(parts[2]) * 256 + int(parts[3])
                base = _ipa.IPv6Address(admin_ipv6_subnet)
                expected = str(base + offset)
                if actual != expected:
                    mismatches.append(
                        f"{svc}: expected '{expected}', got '{actual}'"
                    )

        if mismatches:
            return {
                "success": False,
                "details": f"Derivation mismatches: {mismatches}",
                "error": "; ".join(mismatches),
            }
        return {
            "success": True,
            "details": "All ADMIN_IPV6 values match the derivation formula",
            "error": "",
        }
    except Exception as exc:
        return {"success": False, "details": str(exc), "error": str(exc)}


def check_admin_ipv6_collisions_cleared(
    pxe_mapping_path: str,
) -> Dict[str, Any]:
    """Check that duplicate ADMIN_IPV6 values are cleared (both rows empty).

    Scans the CSV for any ADMIN_IPV6 value that appears more than once
    (which should not happen after collision resolution).
    """
    import csv
    from collections import Counter

    try:
        with open(pxe_mapping_path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            values = [
                row.get("ADMIN_IPV6", "").strip()
                for row in reader
            ]
        non_empty = [v for v in values if v]
        counts = Counter(non_empty)
        duplicates = {v: c for v, c in counts.items() if c > 1}
        if duplicates:
            return {
                "success": False,
                "details": f"Duplicate ADMIN_IPV6 values not cleared: {duplicates}",
                "error": f"Duplicates found: {duplicates}",
            }
        return {
            "success": True,
            "details": "No duplicate ADMIN_IPV6 values in the mapping",
            "error": "",
        }
    except Exception as exc:
        return {"success": False, "details": str(exc), "error": str(exc)}


def check_discovery_report_ipv6_columns(
    report_path: str,
) -> Dict[str, Any]:
    """Check that the discovery report CSV has the FR-3.2 IPv6 columns."""
    import csv

    try:
        with open(report_path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            header = next(reader, [])
        required = {"ADMIN_IPV4", "ADMIN_IPV6", "BMC_IPV6", "ADMIN_IPV6_STATUS"}
        missing = required - set(header)
        if missing:
            return {
                "success": False,
                "details": f"Missing columns: {missing}",
                "error": f"Report missing: {missing}",
            }
        return {
            "success": True,
            "details": "Report includes all FR-3.2 IPv6 columns",
            "error": "",
        }
    except Exception as exc:
        return {"success": False, "details": str(exc), "error": str(exc)}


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

        if "ADMIN_IPV6" not in header or "BMC_IPV6" not in header:
            return {
                "success": False,
                "details": f"Missing ADMIN_IPV6 or BMC_IPV6 in header: {header}",
                "error": f"Missing ADMIN_IPV6 or BMC_IPV6 in header: {header}",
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
