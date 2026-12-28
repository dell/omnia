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

"""Unit tests for XNAME population and identity preference (ER-DISC-003).

Covers TC-UT-009 from the ER test plan:
|- XNAME derivation and validation contract
|- Orchestrator XNAME population and identity preference contract
"""

from __future__ import annotations

import csv
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock
from unittest.mock import MagicMock

import pytest

src_path = os.path.abspath(
    os.path.join(os.path.dirname(__file__),
                 '../../../src/orchestrator/plugins/modules')
)
sys.path.insert(0, src_path)
import generate_xname_in_mapping_file as xname_module  # noqa: E402

identity_path = os.path.abspath(
    os.path.join(os.path.dirname(__file__),
                 '../../../src/orchestrator/plugins/module_utils/openchami')
)
sys.path.insert(0, identity_path)
import identity as identity_module  # noqa: E402

# pxe_mapping_validator import — requires ansible mock
_REPO_ROOT = Path(__file__).resolve().parents[3]
_PLUGIN_ROOT = _REPO_ROOT / "src" / "orchestrator" / "plugins"
_MODULE_UTILS = _PLUGIN_ROOT / "module_utils"
for _p in (str(_PLUGIN_ROOT), str(_MODULE_UTILS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
sys.modules.setdefault("ansible", mock.MagicMock())
sys.modules.setdefault("ansible.module_utils", mock.MagicMock())
sys.modules.setdefault("ansible.module_utils.basic", mock.MagicMock())

from orchestrator_validation.validators.pxe_mapping_validator import (  # noqa: E402
    BASE_HEADERS,
    CANONICAL_HEADERS,
    LEGACY_HEADERS,
    validate,
)
from orchestrator_csv_sanitizer import check_csv_injection  # noqa: E402

pytestmark = pytest.mark.unit


def test_sequential_xname_format_valid():
    result = xname_module._generate_sequential_xname(0)  # noqa: W0212
    assert result == "x1000c0s0b0n0"
    assert result.startswith("x")
    assert "c0" in result

    result = xname_module._generate_sequential_xname(255)  # noqa: W0212
    assert result == "x1000c0s255b0n0"

    result = xname_module._generate_sequential_xname(256)  # noqa: W0212
    assert result == "x1000c1s0b0n0"

    result = xname_module._generate_sequential_xname(2047)  # noqa: W0212
    assert result == "x1000c7s255b0n0"

    result = xname_module._generate_sequential_xname(2048)  # noqa: W0212
    assert result == "x1001c0s0b0n0"

    result = xname_module._generate_sequential_xname(800)  # noqa: W0212
    assert result == "x1000c3s32b0n0"
    chassis = int(result.split("c")[1].split("s")[0])
    assert 0 <= chassis <= 7


def test_sequential_xname_uniqueness():
    generated = set()
    for i in range(1000):
        xname = xname_module._generate_sequential_xname(i)  # noqa: W0212
        assert xname not in generated, f"Duplicate XNAME at index {i}: {xname}"
        generated.add(xname)


def _create_test_mapping_file(fieldnames, rows):
    fd, path = tempfile.mkstemp(suffix=".csv", text=True)
    with open(fd, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_xname_column_added_when_missing():
    fieldnames = ["SERVICE_TAG", "HOSTNAME", "ADMIN_IP"]
    rows = [
        {"SERVICE_TAG": "ABC123", "HOSTNAME": "node001", "ADMIN_IP": "10.0.0.1"},
        {"SERVICE_TAG": "DEF456", "HOSTNAME": "node002", "ADMIN_IP": "10.0.0.2"},
    ]
    path = _create_test_mapping_file(fieldnames, rows)

    mock_module = MagicMock()
    mock_module.fail_json = MagicMock()
    mock_module.exit_json = MagicMock()
    mock_module.warn = MagicMock()

    xname_module.generate_xname_in_mapping_file(path, mock_module)

    assert mock_module.exit_json.called

    with open(path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        assert "XNAME" in reader.fieldnames
        for row in reader:
            assert row["XNAME"]

    os.unlink(path)


def test_valid_discovery_xname_kept():
    fieldnames = ["SERVICE_TAG", "HOSTNAME", "XNAME"]
    rows = [
        {"SERVICE_TAG": "ABC123", "HOSTNAME": "node001", "XNAME": "x1002c1s1b3n0"},
        {"SERVICE_TAG": "DEF456", "HOSTNAME": "node002", "XNAME": "x1002c1s2b4n0"},
    ]
    path = _create_test_mapping_file(fieldnames, rows)

    mock_module = MagicMock()
    mock_module.fail_json = MagicMock()
    mock_module.exit_json = MagicMock()
    mock_module.warn = MagicMock()

    xname_module.generate_xname_in_mapping_file(path, mock_module)

    assert mock_module.exit_json.called

    with open(path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows_after = list(reader)
        assert rows_after[0]["XNAME"] == "x1002c1s1b3n0"
        assert rows_after[1]["XNAME"] == "x1002c1s2b4n0"

    result = mock_module.exit_json.call_args[1]
    assert result["xnames_from_discovery"] == 2
    assert result["xnames_from_sequential"] == 0

    os.unlink(path)


def test_malformed_xname_rejected():
    fieldnames = ["SERVICE_TAG", "HOSTNAME", "XNAME"]
    rows = [
        {"SERVICE_TAG": "ABC123", "HOSTNAME": "node001", "XNAME": "invalid"},
        {"SERVICE_TAG": "DEF456", "HOSTNAME": "node002", "XNAME": "x1002c1s1b3n0"},
    ]
    path = _create_test_mapping_file(fieldnames, rows)

    mock_module = MagicMock()
    mock_module.fail_json = MagicMock()
    mock_module.exit_json = MagicMock()

    xname_module.generate_xname_in_mapping_file(path, mock_module)

    assert mock_module.fail_json.called
    error_msg = mock_module.fail_json.call_args[1]["msg"]
    assert "invalid XNAME format" in error_msg
    assert "Row 2" in error_msg

    os.unlink(path)


def test_duplicate_xname_rejected_before_fill():
    fieldnames = ["SERVICE_TAG", "HOSTNAME", "XNAME"]
    rows = [
        {"SERVICE_TAG": "ABC123", "HOSTNAME": "node001", "XNAME": "x1002c1s1b3n0"},
        {"SERVICE_TAG": "DEF456", "HOSTNAME": "node002", "XNAME": "x1002c1s1b3n0"},
    ]
    path = _create_test_mapping_file(fieldnames, rows)

    mock_module = MagicMock()
    mock_module.fail_json = MagicMock()
    mock_module.exit_json = MagicMock()

    xname_module.generate_xname_in_mapping_file(path, mock_module)

    assert mock_module.fail_json.called
    error_msg = mock_module.fail_json.call_args[1]["msg"]
    assert "Duplicate XNAME" in error_msg
    assert "x1002c1s1b3n0" in error_msg

    os.unlink(path)


def test_empty_xname_filled_sequentially():
    fieldnames = ["SERVICE_TAG", "HOSTNAME", "XNAME"]
    rows = [
        {"SERVICE_TAG": "ABC123", "HOSTNAME": "node001", "XNAME": "x1002c1s1b3n0"},
        {"SERVICE_TAG": "DEF456", "HOSTNAME": "node002", "XNAME": ""},
    ]
    path = _create_test_mapping_file(fieldnames, rows)

    mock_module = MagicMock()
    mock_module.fail_json = MagicMock()
    mock_module.exit_json = MagicMock()
    mock_module.warn = MagicMock()

    xname_module.generate_xname_in_mapping_file(path, mock_module)

    assert mock_module.exit_json.called

    with open(path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows_after = list(reader)
        assert rows_after[0]["XNAME"] == "x1002c1s1b3n0"
        assert rows_after[1]["XNAME"] != ""
        assert rows_after[1]["XNAME"] != "x1002c1s1b3n0"

    result = mock_module.exit_json.call_args[1]
    assert result["xnames_from_discovery"] == 1
    assert result["xnames_from_sequential"] == 1

    os.unlink(path)


def test_sequential_fill_no_reuse():
    fieldnames = ["SERVICE_TAG", "HOSTNAME", "XNAME"]
    rows = [
        {"SERVICE_TAG": "ABC123", "HOSTNAME": "node001", "XNAME": "x1000c0s0b0n0"},
        {"SERVICE_TAG": "DEF456", "HOSTNAME": "node002", "XNAME": ""},
        {"SERVICE_TAG": "GHI789", "HOSTNAME": "node003", "XNAME": ""},
    ]
    path = _create_test_mapping_file(fieldnames, rows)

    mock_module = MagicMock()
    mock_module.fail_json = MagicMock()
    mock_module.exit_json = MagicMock()
    mock_module.warn = MagicMock()

    xname_module.generate_xname_in_mapping_file(path, mock_module)

    assert mock_module.exit_json.called

    with open(path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows_after = list(reader)
        xnames = [row["XNAME"] for row in rows_after]
        assert len(set(xnames)) == 3
        assert "x1000c0s0b0n0" in xnames
        assert rows_after[1]["XNAME"] != "x1000c0s0b0n0"
        assert rows_after[2]["XNAME"] != "x1000c0s0b0n0"

    os.unlink(path)


def test_widened_format_accepted():
    fieldnames = ["SERVICE_TAG", "HOSTNAME", "XNAME"]
    rows = [
        {"SERVICE_TAG": "ABC123", "HOSTNAME": "node001", "XNAME": "x1002c0s10b10n0"},
        {"SERVICE_TAG": "DEF456", "HOSTNAME": "node002", "XNAME": "x1002c7s255b255n0"},
    ]
    path = _create_test_mapping_file(fieldnames, rows)

    mock_module = MagicMock()
    mock_module.fail_json = MagicMock()
    mock_module.exit_json = MagicMock()

    xname_module.generate_xname_in_mapping_file(path, mock_module)

    assert mock_module.exit_json.called

    with open(path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows_after = list(reader)
        assert rows_after[0]["XNAME"] == "x1002c0s10b10n0"
        assert rows_after[1]["XNAME"] == "x1002c7s255b255n0"

    os.unlink(path)


def test_duplicate_after_fill_rejected():
    fieldnames = ["SERVICE_TAG", "HOSTNAME", "XNAME"]
    rows = [
        {"SERVICE_TAG": "ABC123", "HOSTNAME": "node001", "XNAME": "x1000c0s0b0n0"},
        {"SERVICE_TAG": "DEF456", "HOSTNAME": "node002", "XNAME": "x1000c0s1b0n0"},
        {"SERVICE_TAG": "GHI789", "HOSTNAME": "node003", "XNAME": "x1000c0s0b0n0"},
    ]
    path = _create_test_mapping_file(fieldnames, rows)

    mock_module = MagicMock()
    mock_module.fail_json = MagicMock()
    mock_module.exit_json = MagicMock()

    xname_module.generate_xname_in_mapping_file(path, mock_module)

    assert mock_module.fail_json.called
    error_msg = mock_module.fail_json.call_args[1]["msg"]
    assert "Duplicate XNAME" in error_msg
    assert "after sequential fill" in error_msg

    os.unlink(path)


# ---------------------------------------------------------------------------
# identity.py — sequential_xname and _allocate_xname tests (FR-6.2, AC-006)
# ---------------------------------------------------------------------------

class _FakeSMDClient:
    """Minimal stub that returns empty collections for identity resolution."""

    def __init__(self, interfaces=None, components=None, hardware=None):
        self._interfaces = interfaces or []
        self._components = components or []
        self._hardware = hardware or []

    def interfaces(self):
        return list(self._interfaces)

    def components(self):
        return list(self._components)

    def hardware_inventory(self):
        return list(self._hardware)

    def create_hardware_inventory(self, records):
        for record in records:
            self._hardware.append({
                "ID": record["ID"],
                "Type": "Node",
                "PopulatedFRU": record.get("PopulatedFRU", {}),
            })


def test_identity_sequential_xname_format_valid():
    """sequential_xname produces valid HMS xnames for index 0, 800, 2047, 2048."""
    cases = [
        (0, "x1000c0s0b0n0"),
        (255, "x1000c0s255b0n0"),
        (256, "x1000c1s0b0n0"),
        (800, "x1000c3s32b0n0"),
        (2047, "x1000c7s255b0n0"),
        (2048, "x1001c0s0b0n0"),
    ]
    for index, expected in cases:
        result = identity_module.sequential_xname(index)
        assert result == expected, f"index {index}: got {result}, expected {expected}"
        assert identity_module.XNAME_RE.fullmatch(result), (
            f"index {index}: {result} does not match XNAME_RE"
        )


def test_identity_sequential_xname_chassis_always_0_to_7():
    """Every sequential xname has a chassis value between 0 and 7."""
    for i in range(3000):
        xname = identity_module.sequential_xname(i)
        match = identity_module.XNAME_RE.fullmatch(xname)
        assert match, f"index {i}: {xname} does not match XNAME_RE"
        chassis = int(match.group("c"))
        assert 0 <= chassis <= 7, f"index {i}: chassis {chassis} out of range"


def test_identity_sequential_xname_uniqueness_2000():
    """2000 sequential xnames are all unique (FR-6.1 scenario)."""
    generated = set()
    for i in range(2000):
        xname = identity_module.sequential_xname(i)
        assert xname not in generated, f"Duplicate at index {i}: {xname}"
        generated.add(xname)


def test_identity_sequential_xname_overflow_raises():
    """Exceeding the cabinet maximum raises IdentityError."""
    overflow_index = (9999 - 1000 + 1) * 2048
    with pytest.raises(identity_module.IdentityError, match="cabinet.*exceeds"):
        identity_module.sequential_xname(overflow_index)


def test_allocate_xname_801st_valid():
    """The 801st sequential allocation stays within chassis 0-7 (FR-6.2)."""
    used_nodes = {identity_module.sequential_xname(i) for i in range(800)}
    used_components = {identity_module.node_bmc_xname(x) for x in used_nodes}
    result = identity_module.SMDIdentityResolver._allocate_xname(
        used_nodes, used_components
    )
    assert identity_module.XNAME_RE.fullmatch(result), (
        f"801st allocation {result} does not match XNAME_RE"
    )
    chassis = int(identity_module.XNAME_RE.fullmatch(result).group("c"))
    assert 0 <= chassis <= 7, f"801st allocation chassis {chassis} out of range"


def test_allocate_xname_skips_used():
    """Allocation skips xnames already present in the used sets."""
    first = identity_module.sequential_xname(0)  # x1000c0s0b0n0
    used_nodes = {first}
    used_components = {identity_module.node_bmc_xname(first)}
    result = identity_module.SMDIdentityResolver._allocate_xname(
        used_nodes, used_components
    )
    assert result != first
    assert identity_module.XNAME_RE.fullmatch(result)


def test_widened_xnames_accepted_by_regex():
    """Widened xnames x1002c0s10b10n0 and x1002c7s255b255n0 pass XNAME_RE."""
    assert identity_module.XNAME_RE.fullmatch("x1002c0s10b10n0")
    assert identity_module.XNAME_RE.fullmatch("x1002c7s255b255n0")
    assert identity_module.node_bmc_xname("x1002c0s10b10n0") == "x1002c0s10b10"
    assert identity_module.node_bmc_xname("x1002c7s255b255n0") == "x1002c7s255b255"


def test_chassis_8_rejected_by_regex():
    """An xname with chassis 8 is rejected by the XNAME pattern."""
    assert not identity_module.XNAME_RE.fullmatch("x1000c8s0b0n0")
    with pytest.raises(identity_module.IdentityError, match="Unsupported"):
        identity_module.node_bmc_xname("x1000c8s0b0n0")


def test_mapping_xname_used_when_valid_and_free():
    """Identity resolution uses the mapping XNAME when valid and free (FR-6.2)."""
    hint_xname = "x1002c1s1b3n0"
    smd = _FakeSMDClient()
    resolver = identity_module.SMDIdentityResolver(smd)
    nodes = [{
        "SERVICE_TAG": "ABC123",
        "ADMIN_MAC": "B0:7B:25:D8:4A:F4",
        "BMC_MAC": "B8:CE:F6:57:89:D0",
        "ADMIN_IP": "172.16.0.101",
        "BMC_IP": "172.16.0.201",
        "XNAME": hint_xname,
    }]
    result = resolver.resolve_nodes(nodes, check_mode=True)
    assert result["nodes"][0]["XNAME"] == hint_xname


def test_used_xname_falls_back_to_sequential():
    """When mapping XNAME is already used, identity allocates sequentially (FR-6.2)."""
    hint_xname = "x1002c1s1b3n0"
    # The hint xname is occupied by an existing node that already has
    # hardware inventory (Service Tag), so unclaimed_existing is empty
    # and the allocator can run, but the hint itself is taken.
    smd = _FakeSMDClient(
        components=[{"ID": hint_xname, "Type": "Node"}],
        hardware=[{
            "ID": hint_xname,
            "Type": "Node",
            "PopulatedFRU": {
                "NodeFRUInfo": {"SerialNumber": "EXISTING1"}
            },
        }],
    )
    resolver = identity_module.SMDIdentityResolver(smd)
    nodes = [{
        "SERVICE_TAG": "ABC123",
        "ADMIN_MAC": "B0:7B:25:D8:4A:F4",
        "BMC_MAC": "B8:CE:F6:57:89:D0",
        "ADMIN_IP": "172.16.0.101",
        "BMC_IP": "172.16.0.201",
        "XNAME": hint_xname,
    }]
    result = resolver.resolve_nodes(nodes, check_mode=True)
    resolved_xname = result["nodes"][0]["XNAME"]
    # Should NOT be the hint since it was already used by EXISTING1
    assert resolved_xname != hint_xname
    assert identity_module.XNAME_RE.fullmatch(resolved_xname)


def test_encodings_agree():
    """identity.sequential_xname and xname_module._generate_sequential_xname agree."""
    for i in range(3000):
        from_identity = identity_module.sequential_xname(i)
        from_xname_mod = xname_module._generate_sequential_xname(i)  # noqa: W0212
        assert from_identity == from_xname_mod, (
            f"index {i}: identity={from_identity} vs module={from_xname_mod}"
        )


# ---------------------------------------------------------------------------
# pxe_mapping_validator — XNAME header tolerance tests (FR-5.1, FR-6.2)
# ---------------------------------------------------------------------------

def _write_validator_csv(tmp_path, header, rows):
    """Write a CSV for the pxe_mapping_validator and return its path."""
    path = os.path.join(tmp_path, "pxe_mapping_file.csv")
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)
    os.chmod(path, 0o600)
    return path


def _sample_canonical_row():
    """Return a valid data row matching CANONICAL_HEADERS."""
    return [
        "slurm_node_rhel_10_0_x86_64", "SU01", "ABC123", "",
        "node001", "B0:7B:25:D8:4A:F4", "172.16.0.101",
        "B8:CE:F6:57:89:D0", "172.16.0.201",
        "", "", "",
    ]


def _sample_legacy_row():
    """Return a valid data row matching LEGACY_HEADERS."""
    return [
        "slurm_node_rhel_10_0_x86_64", "SU01", "ABC123", "",
        "node001", "B0:7B:25:D8:4A:F4", "172.16.0.101",
        "B8:CE:F6:57:89:D0", "172.16.0.201",
        "", "",
    ]


def _sample_base_row():
    """Return a valid data row matching BASE_HEADERS."""
    return [
        "slurm_node_rhel_10_0_x86_64", "SU01", "ABC123", "",
        "node001", "B0:7B:25:D8:4A:F4", "172.16.0.101",
        "B8:CE:F6:57:89:D0", "172.16.0.201",
    ]


def test_validator_accepts_canonical_plus_xname(tmp_path):
    """Validator accepts canonical 12-column header with trailing XNAME."""
    header = list(CANONICAL_HEADERS) + ["XNAME"]
    row = _sample_canonical_row() + ["x1002c1s1b3n0"]
    path = _write_validator_csv(str(tmp_path), header, [row])
    config = {"pxe_mapping_file_path": path}
    errors = validate(config, str(tmp_path))
    header_errors = [e for e in errors if "header" in e.lower() or "layout" in e.lower()]
    assert not header_errors, f"Header rejected: {header_errors}"


def test_validator_accepts_canonical_without_xname(tmp_path):
    """Validator accepts canonical 12-column header without XNAME."""
    header = list(CANONICAL_HEADERS)
    row = _sample_canonical_row()
    path = _write_validator_csv(str(tmp_path), header, [row])
    config = {"pxe_mapping_file_path": path}
    errors = validate(config, str(tmp_path))
    header_errors = [e for e in errors if "header" in e.lower() or "layout" in e.lower()]
    assert not header_errors, f"Header rejected: {header_errors}"


def test_validator_accepts_legacy_plus_xname(tmp_path):
    """Validator accepts legacy 11-column header with trailing XNAME."""
    header = list(LEGACY_HEADERS) + ["XNAME"]
    row = _sample_legacy_row() + ["x1000c0s0b0n0"]
    path = _write_validator_csv(str(tmp_path), header, [row])
    config = {"pxe_mapping_file_path": path}
    errors = validate(config, str(tmp_path))
    header_errors = [e for e in errors if "header" in e.lower() or "layout" in e.lower()]
    assert not header_errors, f"Header rejected: {header_errors}"


def test_validator_accepts_base_plus_xname(tmp_path):
    """Validator accepts base 9-column header with trailing XNAME."""
    header = list(BASE_HEADERS) + ["XNAME"]
    row = _sample_base_row() + ["x1000c0s0b0n0"]
    path = _write_validator_csv(str(tmp_path), header, [row])
    config = {"pxe_mapping_file_path": path}
    errors = validate(config, str(tmp_path))
    header_errors = [e for e in errors if "header" in e.lower() or "layout" in e.lower()]
    assert not header_errors, f"Header rejected: {header_errors}"


def test_validator_rejects_unknown_layout(tmp_path):
    """Validator rejects an unknown header layout naming the header read."""
    header = ["WRONG_COL", "BAD_COL", "HOSTNAME"]
    row = ["val1", "val2", "node001"]
    path = _write_validator_csv(str(tmp_path), header, [row])
    config = {"pxe_mapping_file_path": path}
    errors = validate(config, str(tmp_path))
    assert errors, "Expected validation errors for unknown layout"
    combined = " ".join(errors)
    assert "WRONG_COL" in combined or "header" in combined.lower(), (
        f"Error should name the header read: {errors}"
    )


# ---------------------------------------------------------------------------
# check_csv_injection unit tests
# ---------------------------------------------------------------------------


def test_check_csv_injection_detects_each_trigger():
    for char in ('=', '+', '-', '@', '\t', '\r'):
        rows = [{"HOSTNAME": f"{char}cmd", "ADMIN_IP": "10.0.0.1"}]
        errors = check_csv_injection(rows)
        assert errors, f"Expected error for trigger char '{repr(char)}'"
        assert "CWE-1236" in errors[0]


def test_check_csv_injection_clean_rows():
    rows = [
        {"HOSTNAME": "node001", "ADMIN_IP": "10.0.0.1"},
        {"HOSTNAME": "node002", "ADMIN_IP": "10.0.0.2"},
    ]
    errors = check_csv_injection(rows)
    assert errors == []


def test_check_csv_injection_empty_and_none_cells():
    rows = [{"HOSTNAME": "", "ADMIN_IP": None}]
    errors = check_csv_injection(rows)
    assert errors == []


def test_check_csv_injection_columns_filter():
    rows = [{"HOSTNAME": "=cmd", "ADMIN_IP": "10.0.0.1"}]
    errors = check_csv_injection(rows, columns=["ADMIN_IP"])
    assert errors == []
    errors = check_csv_injection(rows, columns=["HOSTNAME"])
    assert len(errors) == 1


def test_xname_module_rejects_formula_injection():
    fieldnames = ["SERVICE_TAG", "HOSTNAME", "ADMIN_IP"]
    rows = [
        {"SERVICE_TAG": "ABC123", "HOSTNAME": "=cmd", "ADMIN_IP": "10.0.0.1"},
    ]
    path = _create_test_mapping_file(fieldnames, rows)

    mock_module = MagicMock()
    mock_module.fail_json = MagicMock()
    mock_module.exit_json = MagicMock()

    xname_module.generate_xname_in_mapping_file(path, mock_module)

    assert mock_module.fail_json.called
    error_msg = mock_module.fail_json.call_args[1]["msg"]
    assert "CWE-1236" in error_msg

    os.unlink(path)
