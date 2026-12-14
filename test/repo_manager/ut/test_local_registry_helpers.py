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

"""The pure helpers of the local user-registry FVT (ER-REPO-001 FR-2.4).

The registries section the tests write, the URL guard of the Pulp sync and the command that
creates the registry are checked without a target.
"""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
TEST_ROOT = REPOSITORY_ROOT / "test" / "repo_manager"
SHARED_PLUGIN_ROOT = REPOSITORY_ROOT / "test" / "plugins"

for import_root in (TEST_ROOT, SHARED_PLUGIN_ROOT):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))

from library.functions import local_registry_func as lr  # noqa: E402  pylint: disable=C0413

WHO = {"name": "omniacp.omnia.test", "ipv4": "10.41.12.150", "ipv6": "fd00::150"}


class RegistriesBlockTest(unittest.TestCase):
    """The configuration the tests give Repo Manager."""

    def test_dual_stack_block_has_a_hostname_and_a_bracketed_ipv6_registry(self):
        """Both registries use the port of the container and the generated CA."""
        block = yaml.safe_load(lr.registries_block(WHO))["registries"]
        hostname_entry = block[lr.CONFIG_KEYS["hostname"]]
        self.assertEqual(hostname_entry["base_url"], "https://omniacp.omnia.test")
        self.assertEqual(block[lr.CONFIG_KEYS["ipv6"]]["base_url"], "https://[fd00::150]")
        for entry in block.values():
            self.assertEqual(entry["port"], lr.PORT)
            self.assertEqual(entry["auth"], {"type": "none"})
            self.assertEqual(entry["tls"], {"ca_path": lr.ca_file(), "insecure": False})

    def test_ipv4_only_block_has_no_ipv6_registry(self):
        """Without an OIM IPv6 only the hostname registry is configured."""
        block = yaml.safe_load(lr.registries_block({**WHO, "ipv6": ""}))["registries"]
        self.assertEqual(list(block), [lr.CONFIG_KEYS["hostname"]])


class PulpUrlGuardTest(unittest.TestCase):
    """Only a plain https URL of the registry reaches the shell."""

    def sync_with(self, url):
        """Run pulp_sync with the target faked and return the first command it would run."""
        commands = []

        def record(_host, command):
            commands.append(command)
            return SimpleNamespace(rc=0, stdout="[]", stderr="")

        with patch.object(lr, "run_on_host", record):
            try:
                lr.pulp_sync(object(), "form", url)
            except (RuntimeError, KeyError, IndexError):
                pass
        return commands

    def test_a_bracketed_ipv6_url_is_accepted(self):
        """The IPv6 registry URL passes the guard and is quoted into the command."""
        commands = self.sync_with("https://[fd00::150]:5444")
        self.assertTrue(any("--url 'https://[fd00::150]:5444'" in command for command in commands))

    def test_a_url_with_shell_metacharacters_never_reaches_the_shell(self):
        """A value with a separator is refused before any command runs."""
        for url in ("https://host:5444; rm -rf /", "https://host:5444 && id", "http://host:5444"):
            with self.subTest(url):
                with self.assertRaises(ValueError):
                    lr.pulp_sync(object(), "form", url)


class CreateRegistryTest(unittest.TestCase):
    """The registry certificate carries every identity the tests connect to."""

    def create_command(self, who):
        """Return the command create_registry runs on a fake target."""
        commands = []

        def record(_host, command):
            commands.append(command)
            return SimpleNamespace(rc=0, stdout="", stderr="")

        with patch.object(lr, "run_on_host", record):
            lr.create_registry(object(), who, "docker.io/library/registry:3.1.2")
        return commands[0]

    def test_the_certificate_names_the_hostname_ipv4_and_ipv6(self):
        """DNS, IPv4 and IPv6 subject alternative names are all requested."""
        command = self.create_command(WHO)
        for san in ("DNS:omniacp.omnia.test", "IP:10.41.12.150", "IP:fd00::150"):
            self.assertIn(san, command)

    def test_an_ipv4_only_certificate_has_no_ipv6_name(self):
        """No IPv6 name is requested when the OIM declares none."""
        self.assertNotIn("fd00::150", self.create_command({**WHO, "ipv6": ""}))

    def test_the_registry_listens_on_its_own_port_with_tls(self):
        """The container publishes the test port and is given the certificate and key."""
        command = self.create_command(WHO)
        self.assertIn(f"-p {lr.PORT}:5000", command)
        self.assertIn("REGISTRY_HTTP_TLS_CERTIFICATE=/certs/server.crt", command)
        self.assertIn("REGISTRY_HTTP_TLS_KEY=/certs/server.key", command)


if __name__ == "__main__":
    unittest.main()
