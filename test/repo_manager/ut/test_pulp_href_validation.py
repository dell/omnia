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

"""Unit tests: validate_pulp_href accepts only well-formed Pulp hrefs."""

import unittest

import source_loader  # noqa: F401  # pylint: disable=unused-import

from plugins.modules import process_rpm_config

UUID = "01234567-89ab-cdef-0123-456789abcdef"
VALID_HREFS = (
    f"/pulp/api/v3/repositories/rpm/rpm/{UUID}/",
    f"/pulp/api/v3/publications/rpm/rpm/{UUID}/",
    f"/pulp/api/v4/tasks/{UUID}/",
)
INVALID_HREFS = (
    f"/other/api/v3/tasks/{UUID}/",
    "/pulp/api/v3/tasks/01234567-89ab-cdef-0123-456789abcdeg/",
    f"/pulp/api/v3/tasks/{UUID}",
    f"/pulp/api/v3/tasks/{UUID}/ ",
    f"/pulp/api/v3/ta sks/{UUID}/",
    f"/pulp/api/v3/tasks/{UUID}/;id",
    f"/pulp/api/v3/tasks/$(id){UUID}/",
    f"/pulp/api/v3/../tasks/{UUID}/.",
    f"/pulp/api/v3/tasks/{UUID}/\n",
    "",
    "garbage",
)


class ValidatePulpHrefTests(unittest.TestCase):
    """The regex allowlist is the only control; output must equal input."""

    def test_valid_href_is_returned_unchanged(self):
        """A well-formed Pulp href is returned byte-for-byte."""
        for href in VALID_HREFS:
            with self.subTest(href=href):
                self.assertEqual(process_rpm_config.validate_pulp_href(href), href)

    def test_none_returns_none(self):
        """None is passed through so callers can treat it as absent."""
        self.assertIsNone(process_rpm_config.validate_pulp_href(None))

    def test_malformed_or_unsafe_href_is_rejected(self):
        """Bad prefix, id, slash, whitespace, shell metacharacters and newline fail."""
        for href in INVALID_HREFS:
            with self.subTest(href=href):
                with self.assertRaises(ValueError):
                    process_rpm_config.validate_pulp_href(href)


if __name__ == "__main__":
    unittest.main()
