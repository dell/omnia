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

"""The existing live checks follow the hostname and dual-stack contract (ER-REPO-001).

``check_pulp_endpoint_reachable`` probes the endpoint hostname over verified TLS once per address
family, and the user-registry checks reach and inspect an IPv6 registry. The target is faked, so
no Pulp, registry or network state is needed; the IPv6 registry check uses a real loopback listener.
"""

import socket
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

from library.functions import repo_manager_func  # noqa: E402  pylint: disable=wrong-import-position


def _result(stdout="", return_code=0):
    """Build the command result shape returned by run_on_host."""
    return SimpleNamespace(rc=return_code, stdout=stdout, stderr="")


class FakeTarget:  # pylint: disable=too-few-public-methods
    """Answer the commands of the endpoint check from a table of values."""

    def __init__(self, explicit=("", ""), env=None, statuses=None):
        self.explicit = explicit
        self.env = {"SYSTEM_HOSTNAME": "omniacp", "SYSTEM_DOMAIN_NAME": "omnia.test",
                    "SYSTEM_ADMIN_NIC_IPV6": "fd00::150", **(env or {})}
        self.statuses = statuses or {}
        self.curls = []

    def __call__(self, _host, command):
        if "yaml.safe_load" in command:
            return _result("\n".join(self.explicit) + "\n")
        if command.startswith("sed -n"):
            key = command.split("^")[1].split("=")[0]
            return _result(self.env.get(key, "") + "\n")
        if command.startswith("curl"):
            self.curls.append(command)
            flag = command.split()[1]
            return _result(self.statuses.get(flag, "200"))
        raise AssertionError(command)


class PulpEndpointReachableTest(unittest.TestCase):
    """TC-FVT-004 and TC-FVT-021 context: the prepare check no longer uses an address."""

    def check(self, target):
        """Run the check against the fake target."""
        with patch.object(repo_manager_func, "run_on_host", target):
            return repo_manager_func.check_pulp_endpoint_reachable(object())

    def test_dual_stack_probes_the_hostname_once_per_family_with_verified_tls(self):
        """One curl over IPv4 and one over IPv6, by name, against the Pulp certificate."""
        target = FakeTarget()
        result = self.check(target)
        self.assertTrue(result["success"], result)
        self.assertEqual([command.split()[1] for command in target.curls], ["-4", "-6"])
        for command in target.curls:
            self.assertIn("https://omniacp.omnia.test:2225/pulp/api/v3/status/", command)
            self.assertIn("--cacert", command)
            self.assertNotIn(" -k ", command)
        self.assertIn("IPv4 and IPv6", result["details"])

    def test_ipv4_only_probes_one_family(self):
        """Without an OIM IPv6 only the IPv4 probe runs."""
        target = FakeTarget(env={"SYSTEM_ADMIN_NIC_IPV6": ""})
        self.assertTrue(self.check(target)["success"])
        self.assertEqual([command.split()[1] for command in target.curls], ["-4"])

    def test_an_ipv6_failure_is_named_although_ipv4_answers(self):
        """A broken IPv6 path fails the check and names the family."""
        result = self.check(FakeTarget(statuses={"-6": "000"}))
        self.assertFalse(result["success"])
        self.assertIn("IPv6", result["error"])
        self.assertNotIn("IPv4", result["error"])

    def test_explicit_hostname_and_ipv6_win_over_the_environment(self):
        """The endpoint configuration decides the name and whether IPv6 is probed."""
        target = FakeTarget(explicit=("pulp.omnia.test", "fd00::151"),
                            env={"SYSTEM_ADMIN_NIC_IPV6": ""})
        self.assertTrue(self.check(target)["success"])
        self.assertEqual(len(target.curls), 2)
        self.assertIn("https://pulp.omnia.test:2225/", target.curls[0])

    def test_no_hostname_fails_instead_of_using_an_address(self):
        """With no name the check fails naming the input and runs no probe."""
        target = FakeTarget(env={"SYSTEM_HOSTNAME": "", "SYSTEM_DOMAIN_NAME": ""})
        result = self.check(target)
        self.assertFalse(result["success"])
        self.assertIn("pulp_server_hostname", result["details"])
        self.assertEqual(target.curls, [])


class IPv6RegistryTest(unittest.TestCase):
    """TC-FVT-008 context: an IPv6 registry is reachable and inspected with brackets."""

    def reachability(self, base_url):
        """Run the reachability check for one registry."""
        registries = {"private": {"base_url": base_url, "port": 443}}
        with patch.object(repo_manager_func, "_read_registries_section",
                          return_value={"success": True, "details": registries, "error": ""}):
            return repo_manager_func.check_user_registry_reachability(object())

    def test_an_ipv6_registry_is_reachable_over_ipv6(self):
        """The reachability check opens an IPv6 connection to a bracketed base_url."""
        try:
            server = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
            server.bind(("::1", 0))
        except OSError as error:
            raise unittest.SkipTest(f"no IPv6 loopback: {error}") from error
        self.addCleanup(server.close)
        server.listen(1)
        result = self.reachability(f"https://[::1]:{server.getsockname()[1]}")
        self.assertTrue(result["success"], result)

    def test_an_ipv4_registry_is_still_reachable(self):
        """The change keeps IPv4 and hostname registries working."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.bind(("127.0.0.1", 0))
        self.addCleanup(server.close)
        server.listen(1)
        result = self.reachability(f"https://127.0.0.1:{server.getsockname()[1]}")
        self.assertTrue(result["success"], result)

    def test_a_closed_port_is_reported_unreachable(self):
        """An address nobody listens on is still reported."""
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
        probe.close()
        result = self.reachability(f"https://127.0.0.1:{port}")
        self.assertFalse(result["success"])
        self.assertIn("private", result["details"])

    def certificate_command(self, base_url):
        """Return the openssl command the certificate check builds for one registry."""
        commands = []

        def record(_host, command):
            commands.append(command)
            return _result("Subject Alternative Name: IP Address:fd00::95")

        registries = {"private": {"base_url": base_url, "port": 443}}
        with patch.object(repo_manager_func, "_read_registries_section",
                          return_value={"success": True, "details": registries, "error": ""}), \
                patch.object(repo_manager_func, "run_on_host", record):
            result = repo_manager_func.check_user_registry_https_cert_no_cn(object())
        self.assertTrue(result["success"], result)
        return commands[0]

    def test_the_certificate_check_brackets_an_ipv6_address_and_sends_no_server_name(self):
        """openssl needs [addr]:port, and an address is not a server name."""
        command = self.certificate_command("https://[fd00::95]")
        self.assertIn("-connect '[fd00::95]:443'", command)
        self.assertNotIn("-servername", command)

    def test_the_certificate_check_sends_the_server_name_for_a_hostname(self):
        """A DNS name keeps SNI."""
        command = self.certificate_command("https://registry.site.example")
        self.assertIn("-connect registry.site.example:443", command)
        self.assertIn("-servername registry.site.example", command)

    def test_an_ipv4_address_sends_no_server_name(self):
        """An IPv4 literal is an address too."""
        self.assertNotIn("-servername", self.certificate_command("https://10.0.0.5"))


if __name__ == "__main__":
    unittest.main()
