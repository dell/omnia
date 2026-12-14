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

"""The saved-state handling of the endpoint contract FVT (ER-REPO-001).

The suite rewrites omnia.env, /etc/hosts and the Repo Manager inputs, so its saved copy must never
be a stale one: an earlier interrupted run's directory stops the run and is left alone.
"""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
TEST_ROOT = REPOSITORY_ROOT / "test" / "repo_manager"
SHARED_PLUGIN_ROOT = REPOSITORY_ROOT / "test" / "plugins"

for import_root in (TEST_ROOT, SHARED_PLUGIN_ROOT):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))

from library.functions import endpoint_func as ef  # noqa: E402  pylint: disable=C0413

OK = SimpleNamespace(rc=0, stdout="10.41.12.150\n", stderr="")
BAD = SimpleNamespace(rc=1, stdout="", stderr="no")


class FakeTarget:  # pylint: disable=too-few-public-methods
    """A tiny model of the state directory and of the commands that touch it."""

    def __init__(self, stale=False, fail_copy=False):
        self.directory = stale
        self.saved = stale
        self.fail_copy = fail_copy
        self.events = []

    def __call__(self, _host, command):  # pylint: disable=too-many-return-statements
        """Answer one command of the state helpers."""
        if command.startswith(f"mkdir -m 700 {ef.STATE_DIR}"):
            if self.directory:
                return BAD
            self.directory = True
            self.events.append("directory created")
            return OK
        if command.startswith("cp -a ") and "touch" in command:
            if self.fail_copy:
                return BAD
            self.saved = True
            self.events.append("saved")
            return OK
        if command == f"test -e {ef.STATE_DIR}/.saved":
            return OK if self.saved else BAD
        if command.startswith(f"cp -a {ef.STATE_DIR}/"):
            self.events.append("restored")
            return OK
        if command == f"rm -rf {ef.STATE_DIR}":
            self.directory = self.saved = False
            self.events.append("directory removed")
            return OK
        if command.startswith(("sed -n", "ip -6 addr del")):
            return OK
        raise AssertionError(command)


class SavedStateTest(unittest.TestCase):
    """save_state and restore_state fail closed."""

    def test_a_fresh_save_creates_a_private_directory_and_restore_removes_it(self):
        """The directory is created with mkdir (no -p), filled, and removed after the restore."""
        target = FakeTarget()
        with patch.object(ef, "run_on_host", target):
            ef.save_state(object())
            self.assertTrue(target.saved)
            ef.restore_state(object())
        self.assertEqual(target.events,
                         ["directory created", "saved", "restored", "directory removed"])

    def test_a_stale_directory_stops_the_run_and_is_never_used_or_deleted(self):
        """An earlier run's copy is neither restored over newer files nor removed."""
        target = FakeTarget(stale=True)
        with patch.object(ef, "run_on_host", target):
            with self.assertRaises(RuntimeError) as caught:
                ef.save_state(object())
        message = str(caught.exception)
        self.assertIn(ef.STATE_DIR, message)
        self.assertIn("by hand", message)
        self.assertEqual(target.events, [])
        self.assertTrue(target.saved)

    def test_a_failed_copy_removes_only_the_directory_it_just_created(self):
        """A half-made copy is not left behind and nothing is restored."""
        target = FakeTarget(fail_copy=True)
        with patch.object(ef, "run_on_host", target):
            with self.assertRaises(RuntimeError) as caught:
                ef.save_state(object())
        self.assertIn("could not be saved", str(caught.exception))
        self.assertEqual(target.events, ["directory created", "directory removed"])

    def test_restore_does_nothing_when_this_run_saved_nothing(self):
        """Without a saved marker the restore touches no file."""
        target = FakeTarget()
        with patch.object(ef, "run_on_host", target):
            ef.restore_state(object())
        self.assertEqual(target.events, [])


if __name__ == "__main__":
    unittest.main()
