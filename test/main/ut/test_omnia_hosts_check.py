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

"""Unit tests for the OIM /etc/hosts check of omnia.sh setup (ER-MAIN-002 FR-2.2).

ER test case TC-UT-005 (Hosts manager).

``oim_hosts_check`` is sourced from omnia.sh and run against a temporary hosts file.
An unmarked line matches when its address equals a declared address (IPv6 in canonical
form) and the canonical name is its first name; an undeclared address, or the canonical
name only as a later alias, is a conflict.
"""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
OMNIA_SH = REPO_ROOT / "src" / "main" / "omnia.sh"
FQDN = "omniacp.omnia.test"
IPV4 = "10.41.12.150"
IPV6 = "fd00::150"
MARKER = "# Omnia OIM dual-stack hostname"


class OimHostsCheckTest(unittest.TestCase):
    """Run oim_hosts_check against temporary hosts files."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.hosts = self.dir / "hosts"

    def check(self, content, ipv6=IPV6):
        """Return the first output line and the conflict lines for the given hosts text."""
        self.hosts.write_text(content, encoding="utf-8")
        script = (f'source "{OMNIA_SH}"; oim_hosts_check "{self.hosts}" "{MARKER}" '
                  f'"{FQDN}" "{IPV4}" "{ipv6}"')
        result = subprocess.run(["/usr/bin/bash", "-c", script], capture_output=True,
                                text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        return lines[0], lines[1:]

    def test_missing_hosts_file_is_ok(self):
        """A host without /etc/hosts has nothing to conflict with."""
        script = (f'source "{OMNIA_SH}"; oim_hosts_check "{self.dir}/absent" "{MARKER}" '
                  f'"{FQDN}" "{IPV4}" ""')
        result = subprocess.run(["/usr/bin/bash", "-c", script], capture_output=True,
                                text=True, check=False)
        self.assertEqual(result.stdout.strip(), "OK")

    def test_lines_without_the_name_are_ignored(self):
        """Operator lines for other names are never conflicts."""
        status, _ = self.check("127.0.0.1 localhost\n::1 localhost\n10.0.0.9 other.test\n")
        self.assertEqual(status, "OK:")

    def test_matching_ipv4_line_without_a_short_alias_is_kept(self):
        """A missing short-hostname alias is not a conflict."""
        status, _ = self.check(f"{IPV4} {FQDN}\n")
        self.assertEqual(status, "OK:v4_match")

    def test_matching_line_with_extra_aliases_is_kept(self):
        """Extra aliases after the canonical name are not a conflict."""
        status, _ = self.check(f"{IPV4} {FQDN} oim extra\n")
        self.assertEqual(status, "OK:v4_match")

    def test_ipv6_spelling_is_compared_in_canonical_form(self):
        """FD00::150 and the expanded form equal the declared fd00::150."""
        for spelling in ("FD00::150", "fd00:0:0:0:0:0:0:150", "fd00::0150"):
            with self.subTest(spelling):
                status, _ = self.check(f"{spelling} {FQDN}\n")
                self.assertEqual(status, "OK:v6_match")

    def test_both_families_match(self):
        """One line per declared address reports both matches."""
        status, _ = self.check(f"{IPV4} {FQDN} oim\nFD00::150 {FQDN}\n")
        self.assertEqual(status, "OK:v4_match,v6_match")

    def test_canonical_name_as_a_later_alias_stops_setup(self):
        """A declared address that lists the name after another name is a conflict."""
        status, conflicts = self.check(f"{IPV4} gateway {FQDN}\n")
        self.assertEqual(status, "CONFLICT")
        self.assertEqual(len(conflicts), 1)
        self.assertIn("line 1", conflicts[0])
        self.assertIn("later alias after gateway", conflicts[0])

    def test_undeclared_address_stops_setup_and_names_the_line(self):
        """An address that is not declared is a conflict that names the line."""
        status, conflicts = self.check(f"127.0.0.1 localhost\n10.0.0.9 {FQDN}\n")
        self.assertEqual(status, "CONFLICT")
        self.assertIn("line 2", conflicts[0])
        self.assertIn(f"maps {FQDN} to 10.0.0.9", conflicts[0])

    def test_two_disagreeing_lines_are_both_named(self):
        """Two unmarked lines that disagree are both reported."""
        status, conflicts = self.check(f"10.0.0.9 {FQDN}\n10.0.0.10 {FQDN}\n")
        self.assertEqual(status, "CONFLICT")
        self.assertEqual(len(conflicts), 2)

    def test_ipv6_is_a_conflict_when_it_is_not_declared(self):
        """An IPv6 line for the name conflicts when no IPv6 is declared."""
        status, conflicts = self.check(f"fd00::150 {FQDN}\n", ipv6="")
        self.assertEqual(status, "CONFLICT")
        self.assertIn("line 1", conflicts[0])

    def test_name_comparison_ignores_case(self):
        """DNS names are case-insensitive."""
        status, _ = self.check(f"{IPV4} {FQDN.upper()}\n")
        self.assertEqual(status, "OK:v4_match")

    def test_inline_comments_are_not_names(self):
        """A trailing comment that repeats the name is not a second mention."""
        status, _ = self.check(f"10.0.0.9 other.test  # was {FQDN}\n")
        self.assertEqual(status, "OK:")

    def test_omnia_marked_lines_are_ignored(self):
        """Lines Omnia wrote earlier are replaced, never conflicts."""
        status, _ = self.check(f"10.0.0.9  {FQDN} oim  {MARKER}\n")
        self.assertEqual(status, "OK:")

    def test_setup_validation_calls_the_helper(self):
        """validate_env reads the hosts file through oim_hosts_check."""
        text = OMNIA_SH.read_text(encoding="utf-8")
        self.assertIn('_hosts_result=$(oim_hosts_check "$hosts_file"', text)
        self.assertNotIn("matching_v4 = False", text)


if __name__ == "__main__":
    unittest.main()
