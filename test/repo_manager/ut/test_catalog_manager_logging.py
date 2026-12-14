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

"""catalog_manager.setup_logging redacts URL credentials and restricts the log file (Coverity CID 705765)."""

import os
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest

from source_loader import REPO_MANAGER_ROOT

CATALOG_MANAGER = str(
    REPO_MANAGER_ROOT / "plugins" / "module_utils" / "catalog" / "catalog_manager.py"
)

# Runs in a fresh interpreter so the root logger configured by setup_logging
# does not leak into other tests; run_path does not trigger the CLI main().
_SCRIPT = textwrap.dedent("""
    import logging, runpy, sys
    module = runpy.run_path(sys.argv[1])
    module["setup_logging"](sys.argv[2])
    log = logging.getLogger("catalog_test")
    log.info("Pulling https://admin:" + "S3cret" + "@registry.example.com/repo")
    log.debug("Added %s to group %s components", "pkg_a", "group_b")
""")


class SetupLoggingHardeningTests(unittest.TestCase):
    """The catalog log file must not expose credentials or be world-readable."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()  # pylint: disable=consider-using-with
        self.addCleanup(self._tmp.cleanup)
        result = subprocess.run(
            [sys.executable, "-c", _SCRIPT, CATALOG_MANAGER, self._tmp.name],
            check=False, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.log_path = os.path.join(self._tmp.name, "catalog_manager.log")
        with open(self.log_path, encoding="utf-8") as stream:
            self.content = stream.read()

    def test_url_credentials_are_redacted(self):
        self.assertNotIn("S3cret", self.content)
        self.assertIn("https://******@registry.example.com/repo", self.content)

    def test_normal_debug_messages_are_kept(self):
        self.assertIn("Added pkg_a to group group_b components", self.content)

    def test_log_file_is_not_world_readable(self):
        self.assertEqual(stat.S_IMODE(os.stat(self.log_path).st_mode), 0o640)


if __name__ == "__main__":
    unittest.main()
