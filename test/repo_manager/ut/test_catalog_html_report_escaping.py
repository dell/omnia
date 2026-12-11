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

"""The HTML changelog report escapes catalog values (Coverity CID 705756)."""

import sys
import unittest

from source_loader import MODULE_UTILS_PATH

sys.path.insert(0, str(MODULE_UTILS_PATH))
from catalog.report_renderer import render_html  # pylint: disable=wrong-import-position

PAYLOAD = "<script>alert(1)</script>"


def _empty_section():
    return {"added": [], "removed": [], "changed": []}


def _summary():
    return {
        "packages": {
            "added": [{"key": PAYLOAD, "value": {"name": PAYLOAD, "version": "1.0"}}],
            "removed": [],
            "changed": [],
        },
        "groups": _empty_section(),
        "functionallayer": _empty_section(),
        "catalog_fields": [],
    }


class HtmlReportEscapingTests(unittest.TestCase):
    """Values taken from a catalog must never reach the report as live markup."""

    def setUp(self):
        self.html = render_html(
            PAYLOAD, "future", {"current": "1", "future": "2"}, _summary(),
            [{"severity": "blocking", "constraint_id": "CON-001", "message": PAYLOAD}],
        )
        if self.html is None:
            self.skipTest("jinja2 is not installed")

    def test_script_payload_is_escaped(self):
        self.assertNotIn(PAYLOAD, self.html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", self.html)

    def test_template_markup_is_still_rendered(self):
        self.assertIn("<h1>Catalog Changelog:", self.html)
        self.assertIn("&rarr;", self.html)


if __name__ == "__main__":
    unittest.main()
