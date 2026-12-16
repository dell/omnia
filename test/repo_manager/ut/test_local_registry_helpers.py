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

import shutil
import socket
import subprocess
import sys
import tempfile
import time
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


class FakeLab:
    """A tiny model of the target: which paths and containers exist, and what was done."""

    def __init__(self, stale_state=False, stale_registry=False, stale_container=False,
                 fail_create=False, fail_copy=False):
        self.paths = set()
        self.container = stale_container
        self.fail_create, self.fail_copy = fail_create, fail_copy
        self.events = []
        if stale_state:
            self.paths.update({lr.STATE_DIR, f"{lr.STATE_DIR}/.saved"})
        if stale_registry:
            self.paths.add(lr.DIRECTORY)

    # pylint: disable-next=too-many-return-statements,too-many-branches
    def __call__(self, _host, command):
        """Answer one command of the lifecycle."""
        ok = SimpleNamespace(rc=0, stdout="", stderr="")
        bad = SimpleNamespace(rc=1, stdout="", stderr="no")
        if command.startswith(f"mkdir -m 700 {lr.STATE_DIR}"):
            if lr.STATE_DIR in self.paths:
                return bad
            self.paths.add(lr.STATE_DIR)
            return ok
        if command.startswith("cp -a ") and lr.STATE_DIR in command and "touch" in command:
            if self.fail_copy:
                return bad
            self.paths.add(f"{lr.STATE_DIR}/.saved")
            return ok
        if command == f"test -e {lr.STATE_DIR}/.saved":
            return ok if f"{lr.STATE_DIR}/.saved" in self.paths else bad
        if command.startswith(f"cp -a {lr.STATE_DIR}/"):
            self.events.append("restored")
            return ok
        if command == f"rm -rf {lr.STATE_DIR}":
            self.paths -= {lr.STATE_DIR, f"{lr.STATE_DIR}/.saved"}
            self.events.append("state removed")
            return ok
        if command == f"podman container exists {lr.NAME}":
            return ok if self.container else bad
        if command == f"test -e {lr.DIRECTORY}":
            return ok if lr.DIRECTORY in self.paths else bad
        if "openssl req" in command:
            self.paths.add(lr.DIRECTORY)
            self.container = not self.fail_create
            self.events.append("created")
            return bad if self.fail_create else ok
        if command.startswith(f"podman rm -f {lr.NAME}"):
            self.container = False
            self.paths.discard(lr.DIRECTORY)
            self.events.append("registry removed")
            return ok
        if command.startswith("bash -c") and "deadline=" in command:
            self.events.append("ready")
            return ok
        if command.startswith(("ip ", "sed -n")):
            return ok
        raise AssertionError(command)

    def run(self):
        """Enter and leave the lifecycle; return the exception it raised, if any."""
        try:
            with patch.object(lr, "run_on_host", self):
                with lr.lab(object(), WHO, "registry:3"):
                    self.events.append("body")
        except RuntimeError as error:
            return error
        return None


class LabLifecycleTest(unittest.TestCase):
    """The lifecycle undoes what it did, and only that."""

    def test_a_failed_creation_still_removes_the_registry_and_restores_the_state(self):
        """The keys, the container and the saved state are cleaned although creation failed."""
        lab = FakeLab(fail_create=True)
        self.assertIsNotNone(lab.run())
        self.assertFalse(lab.container)
        self.assertEqual(lab.paths, set())
        self.assertEqual(lab.events[0], "created")
        self.assertIn("registry removed", lab.events)
        self.assertIn("restored", lab.events)
        self.assertNotIn("body", lab.events)

    def test_a_successful_run_removes_everything_after_the_body(self):
        """The registry and the saved state are removed once the tests are done."""
        lab = FakeLab()
        self.assertIsNone(lab.run())
        self.assertLess(lab.events.index("body"), lab.events.index("registry removed"))
        self.assertEqual(lab.paths, set())
        self.assertFalse(lab.container)

    def test_a_stale_state_directory_stops_the_run_and_is_left_alone(self):
        """An earlier run's saved copy is not reused, restored or deleted."""
        lab = FakeLab(stale_state=True)
        error = lab.run()
        self.assertIn(lr.STATE_DIR, str(error))
        self.assertIn("by hand", str(error))
        self.assertEqual(lab.events, [])
        self.assertIn(f"{lr.STATE_DIR}/.saved", lab.paths)

    def test_a_stale_registry_stops_the_run_without_removing_it(self):
        """A registry directory or container that is already there is neither reused nor removed."""
        for kwargs in ({"stale_registry": True}, {"stale_container": True}):
            with self.subTest(kwargs):
                lab = FakeLab(**kwargs)
                self.assertIn("by hand", str(lab.run()))
                self.assertNotIn("created", lab.events)
                self.assertNotIn("registry removed", lab.events)
                self.assertTrue(lab.container or lr.DIRECTORY in lab.paths)
                self.assertIn("restored", lab.events)
                self.assertNotIn(lr.STATE_DIR, lab.paths)

    def test_a_failed_copy_removes_only_the_directory_it_just_created(self):
        """When the state cannot be saved, the half-made directory goes and nothing is restored."""
        lab = FakeLab(fail_copy=True)
        self.assertIn("could not be saved", str(lab.run()))
        self.assertEqual(lab.paths, set())
        self.assertNotIn("restored", lab.events)


class ReadinessDeadlineTest(unittest.TestCase):
    """wait_until_ready is bounded by one elapsed-time deadline, not by a count of probes."""

    @classmethod
    def setUpClass(cls):
        """Create a throw-away CA file that curl can load; skip without openssl or curl."""
        if not (shutil.which("openssl") and shutil.which("curl")):
            raise unittest.SkipTest("openssl and curl are needed")
        cls.directory = tempfile.mkdtemp(prefix="rm-fvt-ready-")
        certs = Path(cls.directory) / "certs"
        certs.mkdir()
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-keyout", str(certs / "ca.key"), "-out", str(certs / "ca.crt"),
             "-subj", "/CN=localhost"],
            check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        """Remove the CA directory."""
        shutil.rmtree(cls.directory, ignore_errors=True)

    @staticmethod
    def run_locally(_host, command):
        """Run a command of the helper on this machine instead of a target."""
        proc = subprocess.run(
            ["bash", "-c", command], capture_output=True, text=True, check=False
        )
        return SimpleNamespace(rc=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)

    def wait(self, port, seconds):
        """Call wait_until_ready against localhost:*port*; return (error, elapsed seconds)."""
        started = time.time()
        error = None
        with patch.object(lr, "run_on_host", self.run_locally), \
                patch.object(lr, "DIRECTORY", self.directory):
            try:
                lr.wait_until_ready(object(), {"name": "localhost"}, seconds=seconds, port=port)
            except RuntimeError as caught:
                error = str(caught)
        return error, time.time() - started

    def test_a_listener_that_never_answers_cannot_stretch_the_wait(self):
        """A stalled connection is cut at the deadline; the old loop allowed 120 probes of 3 s."""
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(16)
        self.addCleanup(server.close)
        error, elapsed = self.wait(server.getsockname()[1], seconds=2)
        self.assertIsNotNone(error)
        self.assertLess(elapsed, 4.5, f"took {elapsed:.1f}s for a 2 s deadline")
        self.assertRegex(error, r"after [23]s \(last status 000\)")

    def test_a_refused_port_fails_at_the_deadline_with_the_real_elapsed_time(self):
        """A port nobody listens on is retried until the deadline and the error says how long."""
        probe = socket.socket()
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        error, elapsed = self.wait(port, seconds=2)
        self.assertIsNotNone(error)
        self.assertGreaterEqual(elapsed, 1.9)
        self.assertLess(elapsed, 4.0)
        self.assertRegex(error, r"after [23]s \(last status 000\)")


if __name__ == "__main__":
    unittest.main()
