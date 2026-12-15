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

"""Ansible module to populate the XNAME column in a PXE mapping file.

If the PXE mapping file already has an XNAME column with values (from
discovery location data), those values are validated and kept.  Empty
XNAME cells are filled with sequential fallback xnames.  If the XNAME
column is absent, it is added and all rows receive sequential xnames.
"""

import csv
import re
from ansible.module_utils.basic import AnsibleModule
try:
    from ansible.module_utils.orchestrator_csv_sanitizer import check_csv_injection
except ImportError:
    # Fallback for direct imports outside Ansible (e.g. unit tests).
    import importlib.util as _ilu
    import pathlib as _pl
    _san_path = _pl.Path(__file__).resolve().parent.parent / "module_utils" / "orchestrator_csv_sanitizer.py"
    _san_spec = _ilu.spec_from_file_location("orchestrator_csv_sanitizer", str(_san_path))
    _san_mod = _ilu.module_from_spec(_san_spec)
    _san_spec.loader.exec_module(_san_mod)
    check_csv_injection = _san_mod.check_csv_injection

DOCUMENTATION = r'''
---
module: generate_xname_in_mapping_file
short_description: Populate XNAME column in a PXE mapping file
description:
  - Reads a PXE mapping CSV file and ensures every row has an XNAME value.
  - Rows that already contain a valid XNAME (from discovery) are kept as-is.
  - Rows with an empty or missing XNAME receive a sequential fallback xname.
  - Validates XNAME format and rejects duplicates.
options:
  mapping_file_path:
    description: Path to the PXE mapping CSV file (will be updated in place).
    required: true
    type: str
author:
  - Dell Inc.
'''

EXAMPLES = r'''
- name: Populate xnames in mapping file
  generate_xname_in_mapping_file:
    mapping_file_path: "{{ omnia_data_path }}/openchami/temp_pxe_file.csv"
'''

RETURN = r'''
msg:
  description: Status message indicating success or failure.
  type: str
  returned: always
xnames_from_discovery:
  description: Number of rows that already had a valid XNAME from discovery.
  type: int
  returned: always
xnames_from_sequential:
  description: Number of rows that received a sequential fallback XNAME.
  type: int
  returned: always
'''

XNAME_PATTERN = re.compile(r'^x[0-9]{1,4}c[0-7]s[0-9]+b[0-9]+n0$')


def _generate_sequential_xname(index):
    """Generate a sequential fallback xname for the given index.

    The encoding satisfies CSM/HMS xname validation:
      - cabinet: 1000 + (index // (8 * 256))  -> 1000-9999
      - chassis: (index // 256) % 8            -> 0-7
      - slot:    index % 256                   -> 0-255
      - bmc:     0 (fixed for sequential)
      - node:    0
    """
    cabinet = 1000 + (index // (8 * 256))
    chassis = (index // 256) % 8
    slot = index % 256
    return f"x{cabinet}c{chassis}s{slot}b0n0"


def generate_xname_in_mapping_file(mapping_file_path, module):
    """Populate the XNAME column in the PXE mapping file."""
    try:
        # Read existing CSV
        with open(mapping_file_path, 'r', encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            if reader.fieldnames is None:
                module.fail_json(msg="PXE mapping file is empty or has no header.")
            fieldnames = list(reader.fieldnames)
            rows = list(reader)

        if not rows:
            module.fail_json(msg="PXE mapping file has no data rows.")

        # Reject any cell that starts with a CSV formula-injection
        # character (CWE-1236).  This module rewrites the entire file,
        # so a "'" prefix would corrupt values on the next read.
        injection_errors = check_csv_injection(rows)
        if injection_errors:
            module.fail_json(
                msg="CSV formula-injection characters detected in PXE "
                    "mapping file (CWE-1236). Fix the input before "
                    "retrying:\n" + "\n".join(injection_errors)
            )

        # Determine if XNAME column exists
        has_xname_col = "XNAME" in fieldnames
        if not has_xname_col:
            fieldnames.append("XNAME")

        # Strip whitespace from XNAME values
        for row in rows:
            row["XNAME"] = (row.get("XNAME") or "").strip()

        # Validate existing XNAME values (from discovery)
        discovery_count = 0
        invalid_xnames = []
        for i, row in enumerate(rows):
            xname = row.get("XNAME", "")
            if xname:
                if not XNAME_PATTERN.match(xname):
                    invalid_xnames.append(
                        f"Row {i + 2}: invalid XNAME format '{xname}' "
                        f"(expected pattern: x<digits>c<digits>s<digits>b<digits>n0)"
                    )
                else:
                    discovery_count += 1

        if invalid_xnames:
            module.fail_json(
                msg="Invalid XNAME values found in PXE mapping file:\n"
                    + "\n".join(invalid_xnames)
            )

        # Check for duplicate discovery XNAMEs before filling gaps
        existing_xnames = [row["XNAME"] for row in rows if row.get("XNAME")]
        seen = set()
        duplicates = set()
        for xname in existing_xnames:
            if xname in seen:
                duplicates.add(xname)
            seen.add(xname)

        if duplicates:
            module.fail_json(
                msg="Duplicate XNAME values found in PXE mapping file: "
                    + ", ".join(sorted(duplicates))
            )

        # Fill empty XNAME cells with sequential fallback
        all_used_xnames = set(existing_xnames)
        sequential_idx = 0
        sequential_count = 0
        empty_indices = [i for i, row in enumerate(rows) if not row.get("XNAME")]

        if empty_indices and discovery_count > 0:
            module.warn(
                f"{len(empty_indices)} of {len(rows)} nodes have no XNAME "
                f"from discovery. Assigning sequential XNAME for those nodes."
            )
        elif empty_indices and discovery_count == 0:
            module.warn(
                "No XNAME data from discovery. "
                "Assigning sequential XNAME for all nodes."
            )

        for i in empty_indices:
            # Find next sequential xname that doesn't conflict
            while True:
                candidate = _generate_sequential_xname(sequential_idx)
                sequential_idx += 1
                if candidate not in all_used_xnames:
                    break
            rows[i]["XNAME"] = candidate
            all_used_xnames.add(candidate)
            sequential_count += 1

        # Final duplicate check after all fills
        final_xnames = [row["XNAME"] for row in rows]
        final_seen = set()
        final_dups = set()
        for xname in final_xnames:
            if xname in final_seen:
                final_dups.add(xname)
            final_seen.add(xname)

        if final_dups:
            module.fail_json(
                msg="Duplicate XNAME values after sequential fill: "
                    + ", ".join(sorted(final_dups))
            )

        # Write enriched CSV back
        with open(mapping_file_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

        module.exit_json(
            changed=True,
            msg=f"XNAME column populated: {discovery_count} from discovery, "
                f"{sequential_count} from sequential fallback.",
            xnames_from_discovery=discovery_count,
            xnames_from_sequential=sequential_count,
        )

    except Exception as e:
        module.fail_json(msg=f"Failed to populate XNAME column: {str(e)}")


def main():
    module_args = {
        'mapping_file_path': {'type': 'path', 'required': True},
    }

    module = AnsibleModule(argument_spec=module_args, supports_check_mode=False)
    mapping_file_path = module.params.get('mapping_file_path')

    generate_xname_in_mapping_file(mapping_file_path, module)


if __name__ == "__main__":
    main()
