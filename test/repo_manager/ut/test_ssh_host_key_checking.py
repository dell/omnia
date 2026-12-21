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

"""Regression tests for SSH host-key checking configuration.

Covers CG-159 and CG-391/392/393: host_key_checking must not be disabled
in any repo_manager ansible.cfg, and the OIM cleanup validation play must
use connection: local since the oim group is always localhost.
"""

import configparser
import unittest
from pathlib import Path

import yaml


REPO_ROOT = Path(__file__).resolve().parents[3]
REPO_MANAGER = REPO_ROOT / "src" / "repo_manager"


class HostKeyCheckingTests(unittest.TestCase):
    """No repo_manager ansible.cfg may disable SSH host-key verification."""

    def _ansible_cfgs(self):
        """Return every ansible.cfg under repo_manager."""
        return sorted(REPO_MANAGER.rglob("ansible.cfg"))

    def test_no_ansible_cfg_disables_host_key_checking(self):
        """host_key_checking = false must not appear in any ansible.cfg."""
        violations = []
        for cfg_path in self._ansible_cfgs():
            config = configparser.ConfigParser()
            config.read(cfg_path, encoding="utf-8")
            value = config.get("defaults", "host_key_checking", fallback=None)
            if value is not None and value.strip().lower() in ("false", "0", "no"):
                violations.append(str(cfg_path.relative_to(REPO_ROOT)))
        self.assertEqual(
            violations, [],
            "ansible.cfg files must not set host_key_checking = false: "
            + ", ".join(violations),
        )

    def test_at_least_one_ansible_cfg_exists(self):
        """Guard against glob returning empty if paths are restructured."""
        self.assertGreater(len(self._ansible_cfgs()), 0)


class CleanupValidateConnectionTests(unittest.TestCase):
    """cleanup_pulp_validate.yml must use connection: local for oim."""

    VALIDATE_PLAYBOOK = (
        REPO_MANAGER / "playbooks" / "cleanup" / "cleanup_pulp_validate.yml"
    )

    def test_oim_play_uses_local_connection(self):
        """The oim play must not use connection: ssh."""
        with open(self.VALIDATE_PLAYBOOK, "r", encoding="utf-8") as f:
            plays = yaml.safe_load(f)

        oim_plays = [
            play for play in plays
            if isinstance(play, dict) and play.get("hosts") == "oim"
        ]
        self.assertGreater(len(oim_plays), 0, "No oim play found")

        for play in oim_plays:
            connection = play.get("connection", "")
            self.assertEqual(
                connection, "local",
                f"oim play must use connection: local, found: {connection!r}",
            )


if __name__ == "__main__":
    unittest.main()
