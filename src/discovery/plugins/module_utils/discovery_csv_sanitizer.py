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

"""Shared CSV formula-injection sanitizer for the Discovery domain.

CWE-1236: Excel and LibreOffice evaluate cells starting with ``=``, ``+``,
``-``, ``@``, a tab (``\\t``), or a carriage return (``\\r``) as formulas.
``csv.DictWriter`` quoting does **not** prevent this.

Policy: **sanitize** (prefix with ``'``).  Discovery CSV files are write-only
outputs consumed by downstream tools and human review; a ``'`` prefix is safe
because these files are never re-read as input by the pipeline.  A legitimate
value starting with ``-`` or ``@`` will appear as ``'-value`` in the CSV.

Contrast with the Orchestrator domain (``orchestrator_csv_sanitizer``), which
**rejects** dangerous values because it reads and rewrites CSV files.

This module provides a single helper used by every Discovery CSV writer:
- ``generate_pxe_mapping.py``
- ``inventory_expander.py``
"""

# Characters that trigger formula evaluation in Excel / LibreOffice
_CSV_FORMULA_CHARS = ('=', '+', '-', '@', '\t', '\r')


def sanitize_csv_value(value: str) -> str:
    """Prefix CSV values that could trigger formula injection in Excel.

    A leading single-quote forces Excel to treat the cell as text,
    preventing formula injection (CWE-1236).

    Args:
        value: The raw string value to write to CSV.

    Returns:
        The value unchanged if safe, or prefixed with ``'`` if the first
        character is a known formula trigger.
    """
    if not value:
        return value
    if value[0] in _CSV_FORMULA_CHARS:
        return "'" + value
    return value
