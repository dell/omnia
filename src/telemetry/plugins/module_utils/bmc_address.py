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

"""BMC address helpers for iDRAC telemetry dual-stack (IPv4/IPv6) support.

The BMC inventory (bmc_group_data.csv) carries the IPv4 address in the
BMC_IPV4 column (legacy name BMC_IP) and, optionally, the IPv6 address in a
separate BMC_IPV6 column. The helpers here parse that file by header,
validate and canonicalise addresses, select one address per BMC (IPv6 first
when the pod network can reach it, IPv4 otherwise) and format addresses for
use in URLs.
"""

import csv
import ipaddress
import re

BMC_IPV4_COLUMNS = ("BMC_IPV4", "BMC_IP")
BMC_IPV6_COLUMN = "BMC_IPV6"
REQUIRED_COLUMNS = ("GROUP_NAME", "PARENT")
DEFAULT_FIELDNAMES = ["BMC_IP", "GROUP_NAME", "PARENT"]
MGMT_NODE_KEY = "MGMT_node"

FAMILY_IPV4 = "ipv4"
FAMILY_IPV6 = "ipv6"

REASON_IPV6_NOT_EVALUATED = "ipv6_not_evaluated"
REASON_CLUSTER_NOT_IPV6 = "cluster_not_ipv6"
REASON_IPV6_UNREACHABLE = "ipv6_unreachable_from_pods"
REASON_IPV6_VALIDATION_FAILED = "ipv6_validation_failed"
REASON_INVALID_ADDRESS = "invalid_address"

_MAX_REPORTED_VALUE_LEN = 64
_HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*$"
)


def canonical_ipv4(value):
    """Return the canonical IPv4 text for value, or None when it is not IPv4."""
    text = (value or "").strip()
    try:
        return str(ipaddress.IPv4Address(text))
    except ValueError:
        return None


_IPV6_ALLOWED_NETWORKS = (
    ipaddress.IPv6Network("2000::/3"),
    ipaddress.IPv6Network("fc00::/7"),
)


def usable_ipv4(value):
    """Return the canonical IPv4 text when value is a usable BMC address, else None.

    Loopback, unspecified, link-local, multicast and reserved (including the
    limited broadcast) addresses are rejected: BMC credentials must never be
    sent to them because of a typo in the file.
    """
    text = canonical_ipv4(value)
    if text is None:
        return None
    address = ipaddress.IPv4Address(text)
    if (address.is_loopback or address.is_unspecified or address.is_link_local
            or address.is_multicast or address.is_reserved):
        return None
    return text


def canonical_ipv6(value):
    """Return the compressed IPv6 text for a usable BMC IPv6 address, else None.

    Optional surrounding brackets are accepted. Only global unicast
    (2000::/3) and unique-local (fc00::/7) addresses are accepted; zone IDs,
    link-local, loopback, multicast, unspecified, IPv4-mapped and every other
    range are rejected because they cannot be used as a stable, routable BMC
    address or DB key.
    """
    text = (value or "").strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    if not text or "%" in text:
        return None
    try:
        address = ipaddress.IPv6Address(text)
    except ValueError:
        return None
    if not any(address in network for network in _IPV6_ALLOWED_NETWORKS):
        return None
    return address.compressed


def is_valid_hostname(value):
    """Return True when value is an RFC 1123 hostname."""
    return bool(_HOSTNAME_RE.match((value or "").strip()))


def normalize_primary_address(value):
    """Validate a value from the IPv4 column (BMC_IPV4 / BMC_IP).

    Returns the canonical IPv4 text or the hostname unchanged (accepted for
    backward compatibility: earlier releases took any value of this column),
    or None when the value is neither. A value written as a dotted-quad that
    is not a usable IPv4 address (for example 127.0.0.1) is never read as a
    hostname.
    """
    text = (value or "").strip()
    if ":" in text:
        return None
    if all(part.isdigit() for part in text.split(".")):
        return usable_ipv4(text)
    if text.lower() == "localhost":
        return None
    return text if is_valid_hostname(text) else None


def format_url_host(address):
    """Return address formatted for the host part of a URL.

    IPv6 literals are wrapped in brackets (RFC 3986); IPv4 addresses and
    hostnames are returned unchanged.
    """
    text = (address or "").strip()
    if text.startswith("["):
        return text
    if ":" in text:
        try:
            ipaddress.IPv6Address(text.split("%", 1)[0])
            return f"[{text}]"
        except ValueError:
            return text
    return text


def _short(value):
    """Shorten a value for inclusion in messages."""
    text = str(value)
    if len(text) > _MAX_REPORTED_VALUE_LEN:
        return text[:_MAX_REPORTED_VALUE_LEN] + "..."
    return text


def resolve_header(fieldnames):
    """Return (ipv4_column, ipv6_column_or_None) for a CSV header.

    Raises ValueError when the header lacks GROUP_NAME, PARENT or an IPv4
    address column (BMC_IPV4 or BMC_IP). Unknown extra columns are allowed.
    """
    names = [name.strip() for name in (fieldnames or [])]
    missing = [column for column in REQUIRED_COLUMNS if column not in names]
    primary = next((column for column in BMC_IPV4_COLUMNS if column in names), None)
    if primary is None:
        missing.insert(0, "BMC_IPV4 (or BMC_IP)")
    if missing:
        raise ValueError(
            f"missing required column(s): {', '.join(missing)}; found: {', '.join(names) or 'none'}"
        )
    ipv6 = BMC_IPV6_COLUMN if BMC_IPV6_COLUMN in names else None
    return primary, ipv6


def read_bmc_rows(text):
    """Parse BMC CSV text into (header, rows).

    Blank lines and lines starting with '#' are skipped. The first remaining
    line is the header. Each row is a dict of stripped values keyed by the
    stripped header names, plus '_line' with the 1-based line number and
    '_width' with the number of values present on the line.
    """
    content_lines = []
    for number, line in enumerate((text or "").splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        content_lines.append((number, line))
    if not content_lines:
        return [], []

    reader = csv.reader([line for _, line in content_lines])
    parsed = list(reader)
    header = [name.strip() for name in parsed[0]]
    rows = []
    for (number, _), values in zip(content_lines[1:], parsed[1:]):
        row = {name: "" for name in header}
        for index, value in enumerate(values[:len(header)]):
            row[header[index]] = value.strip()
        row["_line"] = number
        row["_width"] = len(values)
        rows.append(row)
    return header, rows


def _required_width(header, primary_column):
    """Number of values a row needs so that all required columns are present."""
    positions = [header.index(primary_column)]
    positions.extend(header.index(column) for column in REQUIRED_COLUMNS)
    return max(positions) + 1


def _address_rows(header, rows):
    """Yield (row, raw_ipv4, raw_ipv6) for data rows, as the legacy parser did.

    Skips rows that are too short to hold the required columns, repeated
    header lines, and rows whose address columns are all empty.
    """
    primary_column, ipv6_column = resolve_header(header)
    width = _required_width(header, primary_column)
    for row in rows:
        if row["_width"] < width:
            continue
        raw_ipv4 = row.get(primary_column, "")
        raw_ipv6 = row.get(ipv6_column, "") if ipv6_column else ""
        if raw_ipv4 == primary_column:
            continue
        if not raw_ipv4 and not raw_ipv6:
            continue
        yield row, raw_ipv4, raw_ipv6


def parse_bmc_entries(text):
    """Parse BMC CSV text into validated entries.

    Returns (header, entries, invalid_entries). Each entry holds the
    canonical 'ipv4' (IPv4 or legacy hostname, may be empty), 'ipv6' (may be
    empty), 'group_name', 'parent' and 'line'. Rows whose address columns are
    all empty are skipped, as before. Rows with no usable address are
    reported in invalid_entries and excluded from entries, but their parent
    still counts for the pod layout (see parent_tags_from_text).
    Raises ValueError for an invalid header.
    """
    header, rows = read_bmc_rows(text)
    if not header:
        return header, [], []
    primary_column, ipv6_column = resolve_header(header)

    entries = []
    invalid = []
    for row, raw_ipv4, raw_ipv6 in _address_rows(header, rows):
        row_invalid = []
        ipv4 = normalize_primary_address(raw_ipv4) if raw_ipv4 else ""
        if raw_ipv4 and ipv4 is None:
            row_invalid.append({
                "line": row["_line"], "column": primary_column,
                "value": _short(raw_ipv4), "reason": REASON_INVALID_ADDRESS,
            })
            ipv4 = ""
        ipv6 = canonical_ipv6(raw_ipv6) if raw_ipv6 else ""
        if raw_ipv6 and ipv6 is None:
            row_invalid.append({
                "line": row["_line"], "column": ipv6_column,
                "value": _short(raw_ipv6), "reason": REASON_INVALID_ADDRESS,
            })
            ipv6 = ""
        invalid.extend(row_invalid)

        if not ipv4 and not ipv6:
            continue

        entries.append({
            "ipv4": ipv4,
            "ipv6": ipv6,
            "group_name": row.get("GROUP_NAME", ""),
            "parent": row.get("PARENT", ""),
            "line": row["_line"],
        })
    return header, entries, invalid


def parent_tags_from_text(text):
    """Return the sorted unique PARENT values of rows that carry any address.

    Matches the legacy pod layout, which counted every row with a non-empty
    address field, so a row's address family never changes the replica count.
    """
    header, rows = read_bmc_rows(text)
    if not header:
        return []
    return sorted({row["PARENT"] for row, _, _ in _address_rows(header, rows) if row.get("PARENT")})


def select_bmc_addresses(entries, evaluate_ipv6=False, cluster_ipv6_capable=False,
                         ipv6_reachable=None, ipv6_validation_failed=None):
    """Select one address per BMC entry, IPv6 first with IPv4 fallback.

    IPv6 is selected only when evaluate_ipv6 is true, the cluster has IPv6
    pod networking (cluster_ipv6_capable), the IPv6 address is in
    ipv6_reachable (proved from the pod network) and it is not in
    ipv6_validation_failed (IPv6 addresses whose authenticated validation
    failed while the IPv4 address of the same BMC passed). Otherwise the IPv4
    address is used. Entries with only an IPv6 address that cannot be
    selected are returned in 'unselected'.

    Returns a dict with:
      bmc_ips_dict  -- {'MGMT_node': [...], <parent>: [...]} of selected addresses
      selection     -- per-entry dicts: ipv4, ipv6, selected, family, reason,
                       group_name, parent
      unselected    -- selection dicts whose 'selected' is empty
    """
    reachable = {canonical_ipv6(address) for address in (ipv6_reachable or [])}
    reachable.discard(None)
    validation_failed = {canonical_ipv6(address) for address in (ipv6_validation_failed or [])}
    validation_failed.discard(None)

    bmc_ips_dict = {MGMT_NODE_KEY: []}
    selection = []
    unselected = []
    for entry in entries:
        ipv4 = entry.get("ipv4", "")
        ipv6 = entry.get("ipv6", "")
        selected = ""
        family = ""
        reason = ""
        if ipv6:
            if not evaluate_ipv6:
                reason = REASON_IPV6_NOT_EVALUATED
            elif not cluster_ipv6_capable:
                reason = REASON_CLUSTER_NOT_IPV6
            elif ipv6 not in reachable:
                reason = REASON_IPV6_UNREACHABLE
            elif ipv6 in validation_failed:
                reason = REASON_IPV6_VALIDATION_FAILED
            else:
                selected, family = ipv6, FAMILY_IPV6
        if not selected and ipv4:
            selected, family = ipv4, FAMILY_IPV4

        record = {
            "ipv4": ipv4, "ipv6": ipv6, "selected": selected, "family": family,
            "reason": reason, "group_name": entry.get("group_name", ""),
            "parent": entry.get("parent", ""),
        }
        selection.append(record)
        if not selected:
            unselected.append(record)
            continue

        key = record["parent"] or MGMT_NODE_KEY
        bmc_ips_dict.setdefault(key, []).append(selected)
    return {"bmc_ips_dict": bmc_ips_dict, "selection": selection, "unselected": unselected}
