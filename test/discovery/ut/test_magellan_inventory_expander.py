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

"""UT-002 - Inventory expander contract (ER FR-2.1, FR-2.2).

Unit tests for inventory_expander: carry-forward of blank cells, per-(ROW,RACK)
slot assignment, sequential BMC_IP allocation per group's RANGE, and the
documented error paths (range too small, duplicate slot, missing/invalid fields,
malformed CSV rows). The filesystem is exercised only through tmp_path CSVs; no
BMC or network access is involved.
"""

# pylint: disable=missing-function-docstring,redefined-outer-name

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
EXPANDER = (
    REPO_ROOT
    / "src" / "discovery" / "plugins" / "module_utils" / "inventory_expander.py"
)


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


exp = _load_module("inventory_expander_under_test", EXPANDER)

HEADER = "SERVICE_TAG,GROUP_NAME,FUNCTIONAL_GROUP_NAME,ROW,RACK,USLOT,RANGE"
FG = "slurm_node_rhel_10_0_x86_64"


def _write_csv(tmp_path, body):
    """Write a CSV with the standard header + body lines, return its path."""
    path = tmp_path / "admin_inventory.csv"
    path.write_text(HEADER + "\n" + body + "\n", encoding="utf-8")
    return str(path)


def _expand(csv_path):
    """Run the full expander pipeline, returning the complete inventory."""
    rows = exp.parse_csv(csv_path)
    exp.assign_uslots(rows)
    errors = exp.check_subnet_lengths(rows)
    if errors:
        raise ValueError("; ".join(errors))
    exp.allocate_ips(rows)
    return exp.build_complete(rows)


class TestValidExpansion:
    """Carry-forward, slots and addresses are assigned as documented."""

    def test_blank_cells_carry_forward(self, tmp_path):
        # Row 2 leaves GROUP_NAME, FUNCTIONAL_GROUP_NAME and RANGE blank; they
        # carry forward from row 1.
        csv_path = _write_csv(
            tmp_path,
            f"TAG1,grp1,{FG},1,1,1,10.0.0.1-10.0.0.9\n"
            "TAG2,,,1,1,2,",
        )
        complete = _expand(csv_path)
        assert len(complete) == 2
        assert all(r["GROUP_NAME"] == "grp1" for r in complete)
        assert all(r["FUNCTIONAL_GROUP_NAME"] == FG for r in complete)

    def test_addresses_assigned_distinct_from_range(self, tmp_path):
        csv_path = _write_csv(
            tmp_path,
            f"TAG1,grp1,{FG},1,1,1,10.0.0.1-10.0.0.9\n"
            "TAG2,grp1,,1,1,2,",
        )
        complete = _expand(csv_path)
        bmc_ips = [r["BMC_IP"] for r in complete]
        assert len(set(bmc_ips)) == 2                     # distinct
        for ip in bmc_ips:
            last = int(ip.rsplit(".", 1)[1])
            assert ip.startswith("10.0.0.") and 1 <= last <= 9   # within RANGE

    def test_slots_assigned_per_row_rack(self, tmp_path):
        # Two explicit USLOTs in the same (ROW, RACK) are kept distinct.
        csv_path = _write_csv(
            tmp_path,
            f"TAG1,grp1,{FG},1,1,1,10.0.0.1-10.0.0.9\n"
            "TAG2,grp1,,1,1,2,",
        )
        complete = _expand(csv_path)
        slots = sorted(int(r["USLOT"]) for r in complete)
        assert slots == [1, 2]


class TestInvalidExpansion:
    """Documented error paths fail clearly, before any connection."""

    def test_range_too_small_names_group_and_shortfall(self, tmp_path):
        csv_path = _write_csv(
            tmp_path,
            f"T1,grp1,{FG},1,1,1,10.0.0.1-10.0.0.2\n"
            "T2,grp1,,1,1,2,\n"
            "T3,grp1,,1,1,3,",
        )
        rows = exp.parse_csv(csv_path)
        exp.assign_uslots(rows)
        errors = exp.check_subnet_lengths(rows)
        assert errors, "expected a range-too-small error"
        assert any("grp1" in e and "usable" in e for e in errors)

    def test_duplicate_slot_is_rejected(self, tmp_path):
        csv_path = _write_csv(
            tmp_path,
            f"T1,grp1,{FG},1,1,5,10.0.0.1-10.0.0.9\n"
            "T2,grp1,,1,1,5,",
        )
        rows = exp.parse_csv(csv_path)
        with pytest.raises(ValueError):
            exp.assign_uslots(rows)

    def test_missing_required_range_is_rejected(self, tmp_path):
        csv_path = _write_csv(tmp_path, f"T1,grp1,{FG},1,1,1,")
        with pytest.raises(ValueError, match="RANGE"):
            exp.parse_csv(csv_path)

    def test_trailing_empty_comma_is_tolerated(self, tmp_path):
        # A stray trailing comma (empty extra column) must not crash.
        csv_path = _write_csv(tmp_path, f"T1,grp1,{FG},1,1,1,10.0.0.1-10.0.0.9,")
        rows = exp.parse_csv(csv_path)
        assert len(rows) == 1

    def test_extra_nonempty_column_is_rejected(self, tmp_path):
        csv_path = _write_csv(tmp_path, f"T1,grp1,{FG},1,1,1,10.0.0.1-10.0.0.9,JUNK")
        with pytest.raises(ValueError, match="more columns"):
            exp.parse_csv(csv_path)

    def test_out_of_range_rack_is_rejected(self, tmp_path):
        csv_path = _write_csv(tmp_path, f"T1,grp1,{FG},1,9999,1,10.0.0.1-10.0.0.9")
        with pytest.raises(ValueError, match="RACK"):
            exp.parse_csv(csv_path)
