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
- XNAME derivation and validation contract
- Orchestrator XNAME population and identity preference contract
"""

from __future__ import annotations

import csv
import tempfile
from unittest.mock import MagicMock, patch

import pytest

from ut import source_loader  # noqa: F401
import sys
import os

# Add source path to import the module directly
src_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '../../../src/orchestrator/plugins/modules'))
sys.path.insert(0, src_path)
import generate_xname_in_mapping_file as xname_module

pytestmark = pytest.mark.unit


# =============================================================================
# Test _generate_sequential_xname
# =============================================================================

def test_sequential_xname_format_valid():
    """Verify sequential XNAMEs match the expected format with chassis 0-7."""
    # Test boundary: index 0 should produce x1000c0s0b0n0
    result = xname_module._generate_sequential_xname(0)
    assert result == "x1000c0s0b0n0"
    assert result.startswith("x")
    assert "c0" in result  # chassis 0

    # Test index 255: x1000c0s255b0n0
    result = xname_module._generate_sequential_xname(255)
    assert result == "x1000c0s255b0n0"

    # Test index 256: x1000c1s0b0n0 (chassis rolls to 1)
    result = xname_module._generate_sequential_xname(256)
    assert result == "x1000c1s0b0n0"

    # Test index 2047: x1000c7s255b0n0 (chassis 7, max before roll)
    result = xname_module._generate_sequential_xname(2047)
    assert result == "x1000c7s255b0n0"

    # Test index 2048: x1001c0s0b0n0 (cabinet increments, chassis resets)
    result = xname_module._generate_sequential_xname(2048)
    assert result == "x1001c0s0b0n0"

    # Test 801st allocation (index 800): chassis should be 3 (800 // 256 = 3)
    result = xname_module._generate_sequential_xname(800)
    assert result == "x1000c3s32b0n0"
    # Verify chassis is 0-7
    chassis = int(result.split("c")[1].split("s")[0])
    assert 0 <= chassis <= 7


def test_sequential_xname_uniqueness():
    """Verify sequential XNAMEs are unique across a range."""
    generated = set()
    for i in range(1000):
        xname = xname_module._generate_sequential_xname(i)
        assert xname not in generated, f"Duplicate XNAME at index {i}: {xname}"
        generated.add(xname)


# =============================================================================
# Test generate_xname_in_mapping_file
# =============================================================================

def _create_test_mapping_file(fieldnames, rows):
    """Helper to create a temporary test mapping file."""
    fd, path = tempfile.mkstemp(suffix=".csv", text=True)
    with open(fd, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_xname_column_added_when_missing():
    """Verify XNAME column is added when missing from mapping."""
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

    # Verify exit_json was called (success)
    assert mock_module.exit_json.called

    # Verify XNAME column was added
    with open(path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        assert "XNAME" in reader.fieldnames
        for row in reader:
            assert row["XNAME"]  # Sequential XNAME assigned

    # Cleanup
    import os
    os.unlink(path)


def test_valid_discovery_xname_kept():
    """Verify valid XNAME values from discovery are kept unchanged."""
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

    # Verify exit_json was called
    assert mock_module.exit_json.called

    # Verify discovery XNAMEs were kept
    with open(path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows_after = list(reader)
        assert rows_after[0]["XNAME"] == "x1002c1s1b3n0"
        assert rows_after[1]["XNAME"] == "x1002c1s2b4n0"

    # Verify result counts
    result = mock_module.exit_json.call_args[1]
    assert result["xnames_from_discovery"] == 2
    assert result["xnames_from_sequential"] == 0

    import os
    os.unlink(path)


def test_malformed_xname_rejected():
    """Verify malformed XNAME values are rejected with row number."""
    fieldnames = ["SERVICE_TAG", "HOSTNAME", "XNAME"]
    rows = [
        {"SERVICE_TAG": "ABC123", "HOSTNAME": "node001", "XNAME": "invalid"},
        {"SERVICE_TAG": "DEF456", "HOSTNAME": "node002", "XNAME": "x1002c1s1b3n0"},
    ]
    path = _create_test_mapping_file(fieldnames, rows)

    mock_module = MagicMock()
    mock_module.fail_json = MagicMock()  # Don't raise, just record call
    mock_module.exit_json = MagicMock()

    xname_module.generate_xname_in_mapping_file(path, mock_module)

    # Verify fail_json was called
    assert mock_module.fail_json.called
    error_msg = mock_module.fail_json.call_args[1]["msg"]
    assert "invalid XNAME format" in error_msg
    assert "Row 2" in error_msg  # Names the row with malformed XNAME

    import os
    os.unlink(path)


def test_duplicate_xname_rejected_before_fill():
    """Verify duplicate XNAMEs are rejected before sequential fill."""
    fieldnames = ["SERVICE_TAG", "HOSTNAME", "XNAME"]
    rows = [
        {"SERVICE_TAG": "ABC123", "HOSTNAME": "node001", "XNAME": "x1002c1s1b3n0"},
        {"SERVICE_TAG": "DEF456", "HOSTNAME": "node002", "XNAME": "x1002c1s1b3n0"},  # duplicate
    ]
    path = _create_test_mapping_file(fieldnames, rows)

    mock_module = MagicMock()
    mock_module.fail_json = MagicMock()  # Don't raise, just record call
    mock_module.exit_json = MagicMock()

    xname_module.generate_xname_in_mapping_file(path, mock_module)

    # Verify fail_json was called
    assert mock_module.fail_json.called
    error_msg = mock_module.fail_json.call_args[1]["msg"]
    assert "Duplicate XNAME" in error_msg
    assert "x1002c1s1b3n0" in error_msg

    import os
    os.unlink(path)


def test_empty_xname_filled_sequentially():
    """Verify empty XNAME cells are filled with sequential values."""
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

    # Verify exit_json was called
    assert mock_module.exit_json.called

    # Verify empty cell was filled
    with open(path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows_after = list(reader)
        assert rows_after[0]["XNAME"] == "x1002c1s1b3n0"  # kept
        assert rows_after[1]["XNAME"] != ""  # filled
        assert rows_after[1]["XNAME"] != "x1002c1s1b3n0"  # not duplicate

    # Verify result counts
    result = mock_module.exit_json.call_args[1]
    assert result["xnames_from_discovery"] == 1
    assert result["xnames_from_sequential"] == 1

    import os
    os.unlink(path)


def test_sequential_fill_no_reuse():
    """Verify sequential fill does not reuse existing XNAMEs."""
    fieldnames = ["SERVICE_TAG", "HOSTNAME", "XNAME"]
    rows = [
        {"SERVICE_TAG": "ABC123", "HOSTNAME": "node001", "XNAME": "x1000c0s0b0n0"},
        {"SERVICE_TAG": "DEF456", "HOSTNAME": "node002", "XNAME": ""},
        {"SERVICE_TAG": "GHI789", "HOSTNAME": "node003", "XNAME": ""},
    ]
    path = _create_test_mapping_file(fieldnames, rows)

    mock_module = MagicMock()
    mock_module.fail_json = MagicMock(side_effect=Exception)
    mock_module.exit_json = MagicMock()
    mock_module.warn = MagicMock()

    xname_module.generate_xname_in_mapping_file(path, mock_module)

    # Verify exit_json was called
    assert mock_module.exit_json.called

    # Verify sequential XNAMEs don't reuse x1000c0s0b0n0
    with open(path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows_after = list(reader)
        xnames = [row["XNAME"] for row in rows_after]
        assert len(set(xnames)) == 3  # all unique
        assert "x1000c0s0b0n0" in xnames
        assert rows_after[1]["XNAME"] != "x1000c0s0b0n0"
        assert rows_after[2]["XNAME"] != "x1000c0s0b0n0"

    import os
    os.unlink(path)


def test_widened_format_accepted():
    """Verify widened XNAME format (multi-digit slot/bmc) is accepted."""
    fieldnames = ["SERVICE_TAG", "HOSTNAME", "XNAME"]
    rows = [
        {"SERVICE_TAG": "ABC123", "HOSTNAME": "node001", "XNAME": "x1002c0s10b10n0"},
        {"SERVICE_TAG": "DEF456", "HOSTNAME": "node002", "XNAME": "x1002c7s255b255n0"},
    ]
    path = _create_test_mapping_file(fieldnames, rows)

    mock_module = MagicMock()
    mock_module.fail_json = MagicMock(side_effect=Exception)
    mock_module.exit_json = MagicMock()

    xname_module.generate_xname_in_mapping_file(path, mock_module)

    # Verify exit_json was called (success)
    assert mock_module.exit_json.called

    # Verify widened format was kept
    with open(path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows_after = list(reader)
        assert rows_after[0]["XNAME"] == "x1002c0s10b10n0"
        assert rows_after[1]["XNAME"] == "x1002c7s255b255n0"

    import os
    os.unlink(path)


def test_duplicate_after_fill_rejected():
    """Verify duplicate XNAMEs after sequential fill are rejected."""
    fieldnames = ["SERVICE_TAG", "HOSTNAME", "XNAME"]
    rows = [
        {"SERVICE_TAG": "ABC123", "HOSTNAME": "node001", "XNAME": "x1000c0s0b0n0"},
        {"SERVICE_TAG": "DEF456", "HOSTNAME": "node002", "XNAME": "x1000c0s1b0n0"},
        {"SERVICE_TAG": "GHI789", "HOSTNAME": "node003", "XNAME": "x1000c0s0b0n0"},  # will conflict with sequential fill
    ]
    path = _create_test_mapping_file(fieldnames, rows)

    mock_module = MagicMock()
    mock_module.fail_json = MagicMock()  # Don't raise, just record call
    mock_module.exit_json = MagicMock()

    xname_module.generate_xname_in_mapping_file(path, mock_module)

    # Verify fail_json was called
    assert mock_module.fail_json.called
    error_msg = mock_module.fail_json.call_args[1]["msg"]
    assert "Duplicate XNAME" in error_msg
    assert "after sequential fill" in error_msg

    import os
    os.unlink(path)
