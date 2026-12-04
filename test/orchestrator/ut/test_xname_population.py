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
from unittest.mock import MagicMock

import pytest

src_path = os.path.abspath(
    os.path.join(os.path.dirname(__file__),
                 '../../../src/orchestrator/plugins/modules')
)
sys.path.insert(0, src_path)
import generate_xname_in_mapping_file as xname_module  # noqa: E402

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
