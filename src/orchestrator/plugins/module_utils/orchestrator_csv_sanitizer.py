#!/usr/bin/env python3
# -*- coding: utf-8 -*-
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

"""Shared CSV formula-injection guard for the Orchestrator domain.

CWE-1236: Excel and LibreOffice evaluate cells starting with ``=``, ``+``,
``-``, ``@``, a tab (``\\t``), or a carriage return (``\\r``) as formulas.
``csv.DictWriter`` quoting does **not** prevent this.

Policy: **reject** (fail_json with error).  The Orchestrator reads and
rewrites CSV files, so a ``'`` prefix would corrupt values on the next
read.  Instead this module rejects rows that contain formula-injection
characters, forcing the operator to fix the input.  A legitimate value
starting with ``-`` or ``@`` must be corrected in the source data.

Contrast with the Discovery domain (``discovery_csv_sanitizer``), which
**sanitizes** (prefixes with ``'``) because Discovery CSV files are
write-only outputs never re-read by the pipeline.
"""

# Characters that trigger formula evaluation in Excel / LibreOffice
_CSV_FORMULA_CHARS = ('=', '+', '-', '@', '\t', '\r')


def check_csv_injection(rows, columns=None):
    """Scan CSV rows for formula-injection characters (CWE-1236).

    Args:
        rows: List of dicts (from ``csv.DictReader``).
        columns: Optional list of column names to check.  If ``None``,
                 all columns are checked.

    Returns:
        A list of human-readable error strings, one per offending cell.
        Empty list means the data is clean.
    """
    errors = []
    for i, row in enumerate(rows, start=2):  # row 1 is the header
        check_cols = columns if columns else row.keys()
        for col in check_cols:
            value = row.get(col, "")
            if value and value[0] in _CSV_FORMULA_CHARS:
                errors.append(
                    f"Row {i}, column '{col}': value starts with "
                    f"formula-injection character '{value[0]}' (CWE-1236)"
                )
    return errors
