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

"""The ER-MAIN-002 unit test cases (TC-UT-002 to 007) stay mapped to their test files.

Each ER test case is named in the docstring of the file that implements it, and the
README table lists the same pairs, so a result recorded against a case ID points at the
file that produced it.
"""

import re
import unittest
from pathlib import Path

UT_DIR = Path(__file__).resolve().parent
CASE_FILES = {
    "TC-UT-002": "test_omnia_env_contract.py",
    "TC-UT-003": "test_omnia_env_contract.py",
    "TC-UT-004": "test_omnia_ipv6_class.py",
    "TC-UT-005": "test_omnia_hosts_check.py",
    "TC-UT-006": "test_omnia_podman_ipv6.py",
    "TC-UT-007": "test_omnia_env_contract.py",
}


class UnitCaseMapTest(unittest.TestCase):
    """The case IDs, the files and the README agree."""

    def test_each_file_names_its_cases_in_its_docstring(self):
        """The module docstring of the implementing file contains the case ID."""
        for case, name in CASE_FILES.items():
            with self.subTest(case):
                text = (UT_DIR / name).read_text(encoding="utf-8")
                docstring = text.split('"""')[1]
                self.assertIn(case, docstring)

    def test_no_other_file_claims_a_case(self):
        """A case ID appears in the docstring of exactly the files of the table."""
        for path in UT_DIR.glob("test_*.py"):
            if path.name == Path(__file__).name:
                continue
            docstring = path.read_text(encoding="utf-8").split('"""')[1]
            claimed = set(re.findall(r"TC-UT-\d{3}", docstring))
            expected = {case for case, name in CASE_FILES.items() if name == path.name}
            with self.subTest(path.name):
                self.assertEqual(claimed, expected)

    def test_readme_table_lists_every_pair(self):
        """The README map has one row per case with the same file."""
        readme = (UT_DIR / "README.md").read_text(encoding="utf-8")
        for case, name in CASE_FILES.items():
            with self.subTest(case):
                self.assertRegex(readme, rf"\| {case} \|[^\n]*`{re.escape(name)}`")


if __name__ == "__main__":
    unittest.main()
