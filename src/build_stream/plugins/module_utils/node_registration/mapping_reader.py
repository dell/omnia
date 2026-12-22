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
"""PXE mapping-file reader of the node-registration roles (ER-BSM-006 FR-8.1)."""

import csv
import io
import ipaddress
from typing import Dict, List

DEPRECATED_ALIASES = {"ADMIN_IP": "ADMIN_IPV4", "BMC_IP": "BMC_IPV4"}
BMC_KEY = "BMC_IPV4"
ADMIN_KEY = "ADMIN_IPV4"
MAPPING_FILE = "pxe_mapping_file.csv"


def _is_ipv4(value: str) -> bool:
    try:
        return ipaddress.ip_address(value).version == 4
    except ValueError:
        return False


def _row_label(row: Dict[str, str]) -> str:
    tag = row.get("SERVICE_TAG") or "<no SERVICE_TAG>"
    hostname = row.get("HOSTNAME")
    return f"SERVICE_TAG {tag}" + (f" (HOSTNAME {hostname})" if hostname else "")


def header_errors(header: List[str]) -> List[str]:
    """Return the errors of a header: an old and a new name for one column, or no BMC column."""
    errors = []
    for old, new in DEPRECATED_ALIASES.items():
        if old in header and new in header:
            errors.append(
                f"{MAPPING_FILE} has both the {old} and the {new} column. Use only {new} "
                f"({old} is the deprecated name of the same column); no node was registered."
            )
    if BMC_KEY not in header and "BMC_IP" not in header:
        errors.append(f"{MAPPING_FILE} has no {BMC_KEY} column (or its deprecated name BMC_IP).")
    return errors


def row_errors(rows: List[Dict[str, str]]) -> List[str]:
    """Return one error naming every row that has no usable BMC IPv4 address."""
    missing = []
    for row in rows:
        value = row.get(BMC_KEY, "")
        if not value:
            ipv6 = row.get("BMC_IPV6", "")
            detail = f" has only BMC_IPV6 {ipv6}" if ipv6 else " has no BMC address"
            missing.append(_row_label(row) + detail)
        elif not _is_ipv4(value):
            missing.append(
                _row_label(row) + f" has {BMC_KEY} '{value}', which is not an IPv4 address")
    if not missing:
        return []
    return [
        "The Build Stream restart path keys nodes on BMC_IPV4, and these rows have no usable "
        f"BMC_IPV4 address: {'; '.join(missing)}. Give each row a BMC_IPV4 address or remove it "
        "from the restart run; no node was registered."
    ]


def read_mapping(text: str) -> Dict[str, object]:
    """Parse the mapping file into rows keyed by canonical column names.

    Returns a dict with ``header`` (the names in the file), ``columns`` (the
    canonical names in the same order), ``rows`` (canonical keys, trimmed
    values), ``deprecated`` (old names in use) and ``errors``.
    """
    reader = csv.reader(io.StringIO(text or ""))
    header = [name.strip() for name in next(reader, [])]
    result: Dict[str, object] = {
        "header": header, "columns": [DEPRECATED_ALIASES.get(name, name) for name in header],
        "rows": [], "deprecated": [name for name in header if name in DEPRECATED_ALIASES],
        "errors": [],
    }
    errors = header_errors(header) if header else [f"{MAPPING_FILE} is empty."]
    if errors:
        result["errors"] = errors
        return result
    columns: List[str] = result["columns"]  # type: ignore[assignment]
    rows = []
    for values in reader:
        if not any(value.strip() for value in values):
            continue
        padded = [value.strip() for value in values] + [""] * (len(columns) - len(values))
        rows.append(dict(zip(columns, padded)))
    result["rows"] = rows
    result["errors"] = row_errors(rows)
    return result


def deprecation_warning(deprecated: List[str]) -> str:
    """Return the warning for old column names, or an empty string."""
    if not deprecated:
        return ""
    pairs = ", ".join(f"{old} (use {DEPRECATED_ALIASES[old]})" for old in deprecated)
    return (f"{MAPPING_FILE} uses deprecated column names: {pairs}. "
            "They are accepted in this release.")
