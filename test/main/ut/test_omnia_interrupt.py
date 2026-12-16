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

"""An interrupt stops omnia.sh setup (ER-MAIN-002 TC-NFT-004, NFR-2.5).

The trap lines of ``setup_venv`` are taken from omnia.sh and run in a small harness: INT and TERM
must end the script with the signal's exit status, and the interruption must be reported once.
A handler that only printed would let setup carry on after Ctrl-C and exit 0.
"""

import os
import re
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

OMNIA_SH = Path(__file__).resolve().parents[3] / "src" / "main" / "omnia.sh"


def trap_lines():
    """Return the trap commands that setup_venv registers before it does any work."""
    text = OMNIA_SH.read_text(encoding="utf-8")
    body = text[text.index("setup_venv() {"):]
    registration = body[body.index("trap cleanup_on_failure"):body.index("install_system_env")]
    return [line.strip() for line in registration.splitlines() if line.strip().startswith("trap ")]


class SetupInterruptTest(unittest.TestCase):
    """The production trap lines, run in a harness that loops until it is signalled."""

    def run_harness(self, signal_number):
        """Run the harness, send *signal_number* to its process group and return the result."""
        script = "\n".join([
            'cleanup_on_failure() { echo "CLEANUP"; }',
            *trap_lines(),
            'echo "READY"',
            "i=0",
            'while [ "$i" -lt 100 ]; do sleep 0.05; i=$((i + 1)); done',
            'echo "FINISHED"',
        ])
        with tempfile.NamedTemporaryFile("w+", suffix=".log", delete=False,
                                         encoding="utf-8") as log:
            # A shell's background job starts with SIGINT ignored; preexec_fn restores the default.
            # pylint: disable-next=consider-using-with,subprocess-popen-preexec-fn
            proc = subprocess.Popen(
                ["bash", "-c", script], stdin=subprocess.DEVNULL, stdout=log,
                stderr=subprocess.STDOUT, start_new_session=True,
                preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
        self.addCleanup(os.unlink, log.name)
        deadline = time.time() + 10
        while time.time() < deadline and "READY" not in Path(log.name).read_text(encoding="utf-8"):
            time.sleep(0.02)
        os.killpg(proc.pid, signal_number)
        code = proc.wait(timeout=20)
        return code, Path(log.name).read_text(encoding="utf-8")

    def test_the_traps_are_registered_before_any_work(self):
        """The three traps exist: EXIT reports, INT and TERM exit."""
        lines = trap_lines()
        self.assertIn("trap cleanup_on_failure EXIT", lines)
        self.assertIn("trap 'exit 130' INT", lines)
        self.assertIn("trap 'exit 143' TERM", lines)

    def test_sigint_stops_the_script_with_130_and_reports_once(self):
        """Ctrl-C ends the run with exit status 130 and reports the interruption once."""
        code, output = self.run_harness(signal.SIGINT)
        self.assertEqual(code, 130, output)
        self.assertEqual(len(re.findall("CLEANUP", output)), 1, output)
        self.assertNotIn("FINISHED", output)

    def test_sigterm_stops_the_script_with_143_and_reports_once(self):
        """A termination request ends the run with exit status 143 and reports once."""
        code, output = self.run_harness(signal.SIGTERM)
        self.assertEqual(code, 143, output)
        self.assertEqual(len(re.findall("CLEANUP", output)), 1, output)
        self.assertNotIn("FINISHED", output)


if __name__ == "__main__":
    unittest.main()
