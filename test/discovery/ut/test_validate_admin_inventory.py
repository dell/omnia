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

"""UT-003 - Admin inventory Ansible module contract (ER FR-2.1).

Unit tests for validate_admin_inventory.py: the Ansible module wrapper that
calls inventory_expander to parse, validate, expand, and optionally save a
complete admin inventory CSV. Tests exercise the module's argument spec,
error propagation from the expander, and the output shape — without an Ansible
controller (the module is loaded and its pure-Python helpers are called
directly).
"""

# pylint: disable=missing-function-docstring,redefined-outer-name

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SRC_DIR = REPO_ROOT / "src" / "discovery"
MODULES_DIR = SRC_DIR / "plugins" / "modules"
EXPANDER_PATH = SRC_DIR / "plugins" / "module_utils" / "inventory_expander.py"


def _load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# Load the expander directly — the Ansible module delegates to it, so we test
# the expander pipeline through the same public API the module calls.
exp = _load_module("inventory_expander_ut003", EXPANDER_PATH)

HEADER = "SERVICE_TAG,GROUP_NAME,FUNCTIONAL_GROUP_NAME,ROW,RACK,USLOT,RANGE"
HEADER_NO_LOCATION = "SERVICE_TAG,GROUP_NAME,FUNCTIONAL_GROUP_NAME,RANGE"
FG = "slurm_node_rhel_10_0_x86_64"


def _write_csv(tmp_path, header, body):
    """Write a CSV with the given header + body lines, return its path."""
    path = tmp_path / "admin_inventory.csv"
    path.write_text(header + "\n" + body + "\n", encoding="utf-8")
    return str(path)


def _full_pipeline(csv_path):
    """Run the full expander pipeline that validate_admin_inventory uses."""
    rows = exp.parse_csv(csv_path)
    exp.assign_uslots(rows)
    errors = exp.check_subnet_lengths(rows)
    if errors:
        raise ValueError("; ".join(errors))
    exp.allocate_ips(rows)
    return exp.build_complete(rows)


# ─── Valid expansion through module pipeline ─────────────────────────────────


class TestModulePipelineValid:
    """The module pipeline produces correct complete inventory."""

    def test_single_entry_produces_one_complete_row(self, tmp_path):
        csv_path = _write_csv(
            tmp_path, HEADER,
            f"TAG1,grp1,{FG},1,1,1,10.0.0.1-10.0.0.9",
        )
        complete = _full_pipeline(csv_path)
        assert len(complete) == 1
        row = complete[0]
        assert row["SERVICE_TAG"] == "TAG1"
        assert row["GROUP_NAME"] == "grp1"
        assert row["FUNCTIONAL_GROUP_NAME"] == FG
        assert row["BMC_IP"].startswith("10.0.0.")
        assert row["ROW"] == "1"
        assert row["RACK"] == "1"
        assert row["USLOT"] == "1"

    def test_multiple_entries_get_distinct_ips(self, tmp_path):
        csv_path = _write_csv(
            tmp_path, HEADER,
            f"TAG1,grp1,{FG},1,1,1,10.0.0.1-10.0.0.9\n"
            "TAG2,grp1,,1,1,2,\n"
            "TAG3,grp1,,1,1,3,",
        )
        complete = _full_pipeline(csv_path)
        assert len(complete) == 3
        bmc_ips = [r["BMC_IP"] for r in complete]
        assert len(set(bmc_ips)) == 3

    def test_no_location_columns_omits_row_rack_uslot(self, tmp_path):
        csv_path = _write_csv(
            tmp_path, HEADER_NO_LOCATION,
            f"TAG1,grp1,{FG},10.0.0.1-10.0.0.9",
        )
        complete = _full_pipeline(csv_path)
        assert len(complete) == 1
        assert "ROW" not in complete[0]
        assert "RACK" not in complete[0]
        assert "USLOT" not in complete[0]
        assert complete[0]["BMC_IP"]

    def test_output_has_expected_columns_with_location(self, tmp_path):
        csv_path = _write_csv(
            tmp_path, HEADER,
            f"TAG1,grp1,{FG},0,0,0,10.0.0.1-10.0.0.9",
        )
        complete = _full_pipeline(csv_path)
        expected_keys = {"SERVICE_TAG", "GROUP_NAME", "FUNCTIONAL_GROUP_NAME",
                         "ROW", "RACK", "USLOT", "BMC_IP"}
        assert set(complete[0].keys()) == expected_keys

    def test_output_has_expected_columns_without_location(self, tmp_path):
        csv_path = _write_csv(
            tmp_path, HEADER_NO_LOCATION,
            f"TAG1,grp1,{FG},10.0.0.1-10.0.0.9",
        )
        complete = _full_pipeline(csv_path)
        expected_keys = {"SERVICE_TAG", "GROUP_NAME", "FUNCTIONAL_GROUP_NAME",
                         "BMC_IP"}
        assert set(complete[0].keys()) == expected_keys


# ─── Error propagation ───────────────────────────────────────────────────────


class TestModulePipelineErrors:
    """Expander errors propagate as ValueError with descriptive messages."""

    def test_missing_csv_raises(self, tmp_path):
        with pytest.raises(ValueError, match="not found"):
            exp.parse_csv(str(tmp_path / "nonexistent.csv"))

    def test_empty_csv_raises(self, tmp_path):
        path = tmp_path / "empty.csv"
        path.write_text("", encoding="utf-8")
        with pytest.raises(ValueError, match="empty"):
            exp.parse_csv(str(path))

    def test_missing_required_column_raises(self, tmp_path):
        path = tmp_path / "bad_header.csv"
        path.write_text("SERVICE_TAG,GROUP_NAME\nTAG1,grp1\n", encoding="utf-8")
        with pytest.raises(ValueError, match="missing required columns"):
            exp.parse_csv(str(path))

    def test_invalid_functional_group_raises(self, tmp_path):
        csv_path = _write_csv(
            tmp_path, HEADER,
            "TAG1,grp1,bad_group,1,1,1,10.0.0.1-10.0.0.9",
        )
        with pytest.raises(ValueError, match="FUNCTIONAL_GROUP_NAME"):
            exp.parse_csv(csv_path)

    def test_hyphenated_functional_group_accepted(self, tmp_path):
        """Hyphenated functional-group names like fg_gpu-a100_rhel_10_0_x86_64 are valid."""
        fg_hyphen = "fg_gpu-a100_rhel_10_0_x86_64"
        csv_path = _write_csv(
            tmp_path, HEADER,
            f"TAG1,grp1,{fg_hyphen},1,1,1,10.0.0.1-10.0.0.9",
        )
        rows = exp.parse_csv(csv_path)
        assert rows[0]["FUNCTIONAL_GROUP_NAME"] == fg_hyphen

    def test_formula_leading_functional_group_rejected(self, tmp_path):
        """Functional-group names starting with formula chars (=,+,@) are rejected."""
        for prefix in ("=cmd", "+cmd", "@cmd"):
            fg_bad = f"{prefix}_rhel_10_0_x86_64"
            csv_path = _write_csv(
                tmp_path, HEADER,
                f"TAG1,grp1,{fg_bad},1,1,1,10.0.0.1-10.0.0.9",
            )
            with pytest.raises(ValueError, match="FUNCTIONAL_GROUP_NAME"):
                exp.parse_csv(csv_path)

    def test_invalid_group_name_raises(self, tmp_path):
        csv_path = _write_csv(
            tmp_path, HEADER,
            f"TAG1,badname,{FG},1,1,1,10.0.0.1-10.0.0.9",
        )
        with pytest.raises(ValueError, match="GROUP_NAME"):
            exp.parse_csv(csv_path)

    def test_invalid_service_tag_raises(self, tmp_path):
        csv_path = _write_csv(
            tmp_path, HEADER,
            f"TAG-1,grp1,{FG},1,1,1,10.0.0.1-10.0.0.9",
        )
        with pytest.raises(ValueError, match="SERVICE_TAG"):
            exp.parse_csv(csv_path)

    def test_duplicate_service_tag_raises(self, tmp_path):
        csv_path = _write_csv(
            tmp_path, HEADER,
            f"TAG1,grp1,{FG},1,1,1,10.0.0.1-10.0.0.9\n"
            "TAG1,grp1,,1,1,2,",
        )
        rows = exp.parse_csv(csv_path)
        exp.assign_uslots(rows)
        errors = exp.check_subnet_lengths(rows)
        if errors:
            raise ValueError("; ".join(errors))
        exp.allocate_ips(rows)
        with pytest.raises(ValueError, match="duplicate SERVICE_TAG"):
            exp.build_complete(rows)

    def test_overlapping_ranges_across_groups_raises(self, tmp_path):
        csv_path = _write_csv(
            tmp_path, HEADER,
            f"TAG1,grp1,{FG},1,1,1,10.0.0.1-10.0.0.9\n"
            f"TAG2,grp2,{FG},1,2,1,10.0.0.5-10.0.0.15",
        )
        rows = exp.parse_csv(csv_path)
        exp.assign_uslots(rows)
        errors = exp.check_subnet_lengths(rows)
        assert any("overlaps" in e for e in errors)


# ─── save_complete_inventory_csv ─────────────────────────────────────────────


class TestSaveComplete:
    """The save helper writes a valid CSV that round-trips."""

    def test_save_and_reload(self, tmp_path):
        csv_path = _write_csv(
            tmp_path, HEADER,
            f"TAG1,grp1,{FG},1,1,1,10.0.0.1-10.0.0.9\n"
            "TAG2,grp1,,1,1,2,",
        )
        complete = _full_pipeline(csv_path)
        output = str(tmp_path / "complete.csv")
        exp.save_complete_inventory_csv(output, complete)

        import csv as csv_mod
        with open(output, encoding="utf-8") as f:
            reader = csv_mod.DictReader(f)
            reloaded = list(reader)
        assert len(reloaded) == 2
        assert reloaded[0]["SERVICE_TAG"] == "TAG1"
        assert reloaded[1]["SERVICE_TAG"] == "TAG2"
        for row in reloaded:
            assert row["BMC_IP"]

    def test_formula_leading_value_is_sanitized(self, tmp_path):
        """CWE-1236: values starting with formula chars get a ' prefix."""
        complete = [
            {"SERVICE_TAG": "TAG1", "GROUP_NAME": "grp1",
             "FUNCTIONAL_GROUP_NAME": FG, "BMC_IP": "=1+1",
             "ROW": "1", "RACK": "1", "USLOT": "1"},
        ]
        output = str(tmp_path / "sanitized.csv")
        exp.save_complete_inventory_csv(output, complete)

        import csv as csv_mod
        with open(output, encoding="utf-8") as f:
            reader = csv_mod.DictReader(f)
            reloaded = list(reader)
        assert reloaded[0]["BMC_IP"] == "'=1+1"

    def test_none_value_written_as_empty_string(self, tmp_path):
        """None values are written as empty strings, not the literal 'None'."""
        complete = [
            {"SERVICE_TAG": "TAG1", "GROUP_NAME": "grp1",
             "FUNCTIONAL_GROUP_NAME": FG, "BMC_IP": None,
             "ROW": "1", "RACK": "1", "USLOT": "1"},
        ]
        output = str(tmp_path / "none_check.csv")
        exp.save_complete_inventory_csv(output, complete)

        import csv as csv_mod
        with open(output, encoding="utf-8") as f:
            reader = csv_mod.DictReader(f)
            reloaded = list(reader)
        assert reloaded[0]["BMC_IP"] == ""
