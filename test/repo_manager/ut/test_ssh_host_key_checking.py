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

Repo Manager playbooks run exclusively on localhost.  These tests ensure
that host_key_checking is never disabled in any ansible.cfg, that no
ssh_args override weakens StrictHostKeyChecking, and that every playbook
play targets localhost or uses connection: local.
"""

import configparser
import re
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

    def test_no_strict_host_key_checking_disabled(self):
        """ssh_args must not contain StrictHostKeyChecking=no."""
        violations = []
        pattern = re.compile(r"StrictHostKeyChecking\s*=\s*no", re.IGNORECASE)
        for cfg_path in self._ansible_cfgs():
            config = configparser.ConfigParser()
            config.read(cfg_path, encoding="utf-8")
            ssh_args = config.get("ssh_connection", "ssh_args", fallback="")
            if pattern.search(ssh_args):
                violations.append(str(cfg_path.relative_to(REPO_ROOT)))
        self.assertEqual(
            violations, [],
            "ansible.cfg ssh_args must not disable StrictHostKeyChecking: "
            + ", ".join(violations),
        )


class PlaybookLocalConnectionTests(unittest.TestCase):
    """Every active play in repo_manager must target localhost."""

    def test_all_plays_use_localhost_or_local_connection(self):
        """Every play must use hosts: localhost or connection: local."""
        violations = []
        for playbook_path in sorted(REPO_MANAGER.glob("playbooks/**/*.yml")):
            try:
                with open(playbook_path, "r", encoding="utf-8") as f:
                    docs = yaml.safe_load(f)
            except yaml.YAMLError:
                continue
            if not isinstance(docs, list):
                continue
            for play in docs:
                if not isinstance(play, dict):
                    continue
                hosts = play.get("hosts")
                if hosts is None:
                    continue
                connection = play.get("connection", "")
                if str(hosts) != "localhost" and connection != "local":
                    violations.append(
                        f"{playbook_path.relative_to(REPO_ROOT)}: "
                        f"hosts={hosts}, connection={connection!r}"
                    )
        self.assertEqual(
            violations, [],
            "All plays must use hosts: localhost or connection: local: "
            + "; ".join(violations),
        )


if __name__ == "__main__":
    unittest.main()
