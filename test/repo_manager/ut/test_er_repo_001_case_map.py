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

"""The ER-REPO-001 unit test cases of the hostname contract stay mapped to their classes.

Each ER test case (TC-UT-002, 003, 006, 007) is named in the docstring of the test class that
implements it, and the README table lists the same pairs, so a result recorded against a case ID
points at the tests that produced it.
"""

import ast
import re
import unittest
from pathlib import Path

UT_DIR = Path(__file__).resolve().parent
SOURCE = UT_DIR / "test_endpoint_hostname_contract.py"
CASE_CLASSES = {
    "TC-UT-002": ("TestValidateEndpoint", "TestEndpointSchema",
                  "TestHostnameFallbackFromEnvironment"),
    "TC-UT-003": ("TestPlaybookContracts", "TestHostnameFallbackFromEnvironment"),
    "TC-UT-006": ("TestStatusModule",),
    "TC-UT-007": ("TestUrlAndFirewallContracts",),
}


def class_docstrings():
    """Return the docstring of every test class of the hostname contract file."""
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    return {node.name: ast.get_docstring(node) or ""
            for node in ast.walk(tree) if isinstance(node, ast.ClassDef)}


class ErCaseMapTest(unittest.TestCase):
    """The case IDs, the classes and the README agree."""

    def test_each_class_names_its_cases_in_its_docstring(self):
        """The docstring of an implementing class contains the ER case ID."""
        docstrings = class_docstrings()
        for case, classes in CASE_CLASSES.items():
            for name in classes:
                with self.subTest(case=case, test_class=name):
                    self.assertIn(case, docstrings[name])

    def test_no_other_class_claims_a_case(self):
        """A case ID appears in the docstring of exactly the classes of the table."""
        for name, docstring in class_docstrings().items():
            claimed = set(re.findall(r"TC-UT-\d{3}", docstring))
            expected = {case for case, classes in CASE_CLASSES.items() if name in classes}
            with self.subTest(test_class=name):
                self.assertEqual(claimed, expected)

    def test_readme_table_lists_every_pair(self):
        """The README map has one row per case with the same classes."""
        readme = (UT_DIR / "README.md").read_text(encoding="utf-8")
        for case, classes in CASE_CLASSES.items():
            row = next((line for line in readme.splitlines()
                        if line.startswith(f"| {case} |")), "")
            for name in classes:
                with self.subTest(case=case, test_class=name):
                    self.assertIn(f"`{name}`", row)


if __name__ == "__main__":
    unittest.main()
