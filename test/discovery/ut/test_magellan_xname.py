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

"""UT-008 - XNAME derivation and validation contract (ER FR-6.1).

Unit tests for construct_xname(), the location-based XNAME derivation shared by
Magellan (ROW/RACK/USLOT) and OME (aisle/rack/rackslot) discovery. The format is
``x{1000+row}c{rack%8}s{rack//8}b{uslot}n0`` and out-of-range or non-numeric
location yields no XNAME (empty string). Sequential fallback and duplicate
rejection are exercised on the Orchestrator side (UT-009).
"""

# pylint: disable=missing-function-docstring,redefined-outer-name

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
PXE_GEN = (
    REPO_ROOT / "src" / "discovery" / "plugins" / "modules" / "generate_pxe_mapping.py"
)


def _load_module(name, path):
    """Load a source file as an importable module without installing it."""
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


pxe = _load_module("generate_pxe_mapping_under_test", PXE_GEN)
construct_xname = pxe.construct_xname


class TestLocationBasedXname:
    """Valid location fields derive a well-formed XNAME."""

    @pytest.mark.parametrize(
        ("row", "rack", "uslot", "expected"),
        [
            # row -> cabinet 1000+row, rack -> chassis rack%8 + slot rack//8
            (0, 0, 0, "x1000c0s0b0n0"),
            (1, 1, 1, "x1001c1s0b1n0"),
            (0, 8, 0, "x1000c0s1b0n0"),      # rack 8 -> chassis 0, slot 1
            (0, 15, 0, "x1000c7s1b0n0"),     # rack 15 -> chassis 7, slot 1
            (8999, 2047, 255, "x9999c7s255b255n0"),  # all maxima
            ("3", "12", "5", "x1003c4s1b5n0"),       # numeric strings accepted
        ],
    )
    def test_valid_location_yields_expected_xname(self, row, rack, uslot, expected):
        assert construct_xname(row, rack, uslot) == expected

    def test_output_matches_the_shared_format(self):
        # Every derived XNAME must match the canonical pattern used by both
        # Discovery and Orchestrator validation.
        import re
        pattern = re.compile(r"^x[0-9]{1,4}c[0-7]s[0-9]+b[0-9]+n0$")
        assert pattern.match(construct_xname(8999, 2047, 255))
        assert pattern.match(construct_xname(0, 0, 0))


class TestInvalidLocationYieldsNoXname:
    """Out-of-range or non-numeric location yields an empty XNAME (not an error)."""

    @pytest.mark.parametrize(
        ("row", "rack", "uslot"),
        [
            (9000, 0, 0),      # row above 8999
            (-1, 0, 0),        # row below 0
            (0, 2048, 0),      # rack above 2047
            (0, -1, 0),        # rack below 0
            (0, 0, 256),       # uslot above 255
            (0, 0, -1),        # uslot below 0
        ],
    )
    def test_out_of_range_location_yields_empty(self, row, rack, uslot):
        assert construct_xname(row, rack, uslot) == ""

    @pytest.mark.parametrize(
        ("row", "rack", "uslot"),
        [
            ("", "", ""),          # blank -> no location
            ("abc", 0, 0),         # non-numeric string
            (None, 0, 0),          # missing value
            (0, None, 0),
            (0, 0, "x"),           # non-numeric uslot
        ],
    )
    def test_non_numeric_location_yields_empty(self, row, rack, uslot):
        # Non-numeric or missing location is caught (ValueError/TypeError) and
        # returns an empty XNAME rather than raising.
        assert construct_xname(row, rack, uslot) == ""
