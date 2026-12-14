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

"""Podman IPv6 prompt, skip states and removal advisory of omnia.sh (ER-MAIN-002 FR-2.3, FR-3.2).

ER test case TC-UT-006 (Podman network manager): subnet detection, the prompt with a closed,
piped and terminal input, adding the fixed subnet, the flag-only network and the advisory.

The prompt and the subnet detection run for real against a stubbed podman and a temporary
network file; only the shell text of the advisory and summary is checked as text.
"""

import json
import os
from pathlib import Path
import pty
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[3]
OMNIA_SH = REPO_ROOT / "src" / "main" / "omnia.sh"
IPV4_ONLY_NETWORK = {"name": "podman", "ipv6_enabled": False,
                     "subnets": [{"subnet": "10.88.0.0/16", "gateway": "10.88.0.1"}]}
FLAG_ONLY_NETWORK = {"name": "podman", "ipv6_enabled": True,
                     "subnets": [{"subnet": "10.88.0.0/16", "gateway": "10.88.0.1"}]}
IPV6_SUBNET_NETWORK = {"name": "podman", "ipv6_enabled": False,
                       "subnets": [{"subnet": "10.88.0.0/16", "gateway": "10.88.0.1"},
                                   {"subnet": "fd00:99::/64", "gateway": "fd00:99::1"}]}


def omnia_text():
    """Return the omnia.sh source."""
    return OMNIA_SH.read_text(encoding="utf-8")


def function_text(name):
    """Return the source of one shell function of omnia.sh."""
    text = omnia_text()
    start = text.index(f"{name}() {{")
    return text[start:text.index("\n}\n", start)]


class PodmanHarness(unittest.TestCase):
    """Run omnia.sh Podman helpers with a stubbed podman and a temporary network file."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.conf = self.dir / "podman.json"
        self.stub_json = self.dir / "inspect.json"
        stub = self.dir / "podman"
        stub.write_text("#!/usr/bin/bash\ncat \"$PODMAN_STUB_JSON\"\n", encoding="utf-8")
        stub.chmod(0o755)

    def run_call(self, network, call, stdin="devnull", answer=b""):
        """Source omnia.sh and run one call; stdin is devnull, a pipe or a terminal."""
        self.stub_json.write_text(json.dumps([network]), encoding="utf-8")
        env = dict(os.environ, PATH=f"{self.dir}:{os.environ['PATH']}",
                   PODMAN_STUB_JSON=str(self.stub_json), PODMAN_NETWORK_CONF=str(self.conf),
                   SYSTEM_ADMIN_NIC_IPV6="fd00::150")
        script = f'source "{OMNIA_SH}"; {call}; echo "STATE=${{PODMAN_IPV6_STATE:-}}"'
        cmd = ["/usr/bin/bash", "-c", script]
        if stdin == "tty":
            master, slave = pty.openpty()
            self.addCleanup(os.close, master)
            os.write(master, answer)
            result = subprocess.run(cmd, stdin=slave, capture_output=True, text=True,
                                    env=env, check=False)
            os.close(slave)
            return result
        return subprocess.run(
            cmd, input=answer.decode() if stdin == "pipe" else None,
            stdin=subprocess.DEVNULL if stdin == "devnull" else None,
            capture_output=True, text=True, env=env, check=False)

    def state(self, result):
        """Return the PODMAN_IPV6_STATE printed by run_call."""
        return [line for line in result.stdout.splitlines()
                if line.startswith("STATE=")][-1][len("STATE="):]


class PodmanIpv6PromptTest(PodmanHarness):
    """Only an operator answering on a terminal can enable the IPv6 subnet."""

    call = "podman_ipv6_prompt_and_enable"

    def test_closed_stdin_skips_without_changing_the_network(self):
        """Closed standard input is a non-interactive skip."""
        result = self.run_call(IPV4_ONLY_NETWORK, self.call, stdin="devnull")
        self.assertEqual(self.state(result), "skipped-noninteractive",
                         result.stdout + result.stderr)
        self.assertFalse(self.conf.exists())

    def test_piped_yes_does_not_enable_ipv6(self):
        """A 'y' on a pipe is not an acknowledgement of the warning."""
        result = self.run_call(IPV4_ONLY_NETWORK, self.call, stdin="pipe", answer=b"y\n")
        self.assertEqual(self.state(result), "skipped-noninteractive",
                         result.stdout + result.stderr)
        self.assertFalse(self.conf.exists())

    def test_terminal_yes_adds_the_ipv6_subnet_and_keeps_ipv4(self):
        """A terminal 'y' adds fd00:88::/64 next to the IPv4 subnet."""
        result = self.run_call(IPV4_ONLY_NETWORK, self.call, stdin="tty", answer=b"y\n")
        self.assertEqual(self.state(result), "enabled", result.stdout + result.stderr)
        config = json.loads(self.conf.read_text(encoding="utf-8"))
        subnets = [entry["subnet"] for entry in config["subnets"]]
        self.assertEqual(subnets, ["10.88.0.0/16", "fd00:88::/64"])
        self.assertTrue(config["ipv6_enabled"])

    def test_terminal_no_declines_and_leaves_the_network_unchanged(self):
        """A terminal 'n' declines and says containers stay IPv4-only."""
        result = self.run_call(IPV4_ONLY_NETWORK, self.call, stdin="tty", answer=b"n\n")
        self.assertEqual(self.state(result), "declined")
        self.assertFalse(self.conf.exists())
        self.assertIn("will not be reachable over IPv6", result.stdout)

    def test_prompt_warns_about_forwarding_ra_and_redeploy(self):
        """The warning is printed before the question."""
        result = self.run_call(IPV4_ONLY_NETWORK, self.call, stdin="tty", answer=b"n\n")
        out = result.stdout + result.stderr
        for text in ("global IPv6 forwarding", "Router Advertisement", "must be redeployed"):
            self.assertIn(text, out)
        self.assertLess(out.index("global IPv6 forwarding"),
                        out.index("Enable IPv6 on the default Podman network?"))

    def test_existing_ipv6_subnet_is_accepted_without_a_prompt(self):
        """A subnet already on the network counts as enabled even when the flag is false."""
        result = self.run_call(IPV6_SUBNET_NETWORK, self.call, stdin="devnull")
        self.assertEqual(self.state(result), "unchanged")
        self.assertNotIn("Enable IPv6 on the default Podman network?", result.stdout)
        self.assertFalse(self.conf.exists())

    def test_flag_only_network_is_not_treated_as_enabled(self):
        """The ipv6_enabled flag without an IPv6 subnet does not count as IPv6 present."""
        result = self.run_call(FLAG_ONLY_NETWORK, 'echo "PRESENT=$(podman_ipv6_present)"')
        self.assertIn("PRESENT=False", result.stdout)

    def test_flag_only_network_is_prompted_and_repaired(self):
        """A flag-only network gets the prompt and, on 'y', the IPv6 subnet next to IPv4."""
        result = self.run_call(FLAG_ONLY_NETWORK, self.call, stdin="tty", answer=b"y\n")
        self.assertEqual(self.state(result), "enabled", result.stdout + result.stderr)
        config = json.loads(self.conf.read_text(encoding="utf-8"))
        subnets = [entry["subnet"] for entry in config["subnets"]]
        self.assertEqual(subnets, ["10.88.0.0/16", "fd00:88::/64"])
        self.assertTrue(config["ipv6_enabled"])

    def test_flag_only_note_names_the_flag_and_the_missing_subnet(self):
        """The note says ipv6_enabled is set but the subnet is missing, not just 'not enabled'."""
        result = self.run_call(FLAG_ONLY_NETWORK, self.call, stdin="tty", answer=b"n\n")
        out = " ".join((result.stdout + result.stderr).split())
        self.assertIn("has ipv6_enabled set but no IPv6 subnet", out)
        self.assertIn("cannot get IPv6 addresses yet", out)
        self.assertNotIn("does not have IPv6 enabled", out)

    def test_network_without_the_flag_keeps_the_not_enabled_note(self):
        """A network with neither the flag nor a subnet is described as not IPv6-enabled."""
        result = self.run_call(IPV4_ONLY_NETWORK, self.call, stdin="tty", answer=b"n\n")
        out = " ".join((result.stdout + result.stderr).split())
        self.assertIn("does not have IPv6 enabled", out)
        self.assertNotIn("ipv6_enabled set", out)

    def test_flag_helper_reads_only_the_flag(self):
        """podman_ipv6_flag_set is True for the flag, False without it, whatever the subnets."""
        for network, expected in ((FLAG_ONLY_NETWORK, "True"), (IPV4_ONLY_NETWORK, "False"),
                                  (IPV6_SUBNET_NETWORK, "False")):
            result = self.run_call(network, 'echo "FLAG=$(podman_ipv6_flag_set)"')
            self.assertIn(f"FLAG={expected}", result.stdout)

    def test_one_helper_reports_the_subnet_for_summary_and_advisory(self):
        """The same helper finds the subnet for detection, the summary and the advisory."""
        result = self.run_call(IPV6_SUBNET_NETWORK, 'echo "PRESENT=$(podman_ipv6_present)"; '
                               'echo "SUBNET=$(podman_ipv6_subnet)"')
        self.assertIn("PRESENT=True", result.stdout)
        self.assertIn("SUBNET=fd00:99::/64", result.stdout)
        absent = self.run_call(IPV4_ONLY_NETWORK, 'echo "PRESENT=$(podman_ipv6_present)"')
        self.assertIn("PRESENT=False", absent.stdout)


class PodmanIpv6SourceTest(unittest.TestCase):
    """Text of the summary and the removal advisory, and the absence of unwanted actions."""

    def test_script_has_valid_bash_syntax(self):
        """omnia.sh parses."""
        result = subprocess.run(["bash", "-n", str(OMNIA_SH)], check=False,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_summary_states_unchanged_network_and_the_missing_confirmation(self):
        """Both skip variants say the network was not changed and what confirmation is needed."""
        text = omnia_text()
        for variant in ("(operator declined)", "(non-interactive run)"):
            line = next(entry for entry in text.splitlines()
                        if "IPv6 is declared but the Podman network was not changed" in entry
                        and variant in entry)
            self.assertIn("until the operator confirms enablement", line)

    def test_summary_and_advisory_use_the_shared_subnet_check(self):
        """The summary and the advisory no longer read only the ipv6_enabled flag."""
        validate_env = function_text("validate_env")
        self.assertNotIn("get('ipv6_enabled',False)", validate_env)
        self.assertGreaterEqual(validate_env.count("podman_ipv6_present"), 2)

    def test_no_router_advertisement_service_is_started(self):
        """Setup never starts a Router Advertisement daemon."""
        text = omnia_text().lower()
        for daemon in ("radvd", "systemctl start radvd", "dnsmasq --enable-ra"):
            self.assertNotIn(daemon, text)

    def advisory(self):
        """Return the text printed when IPv6 is unset but the subnet remains."""
        text = function_text("validate_env")
        return text[text.index("SYSTEM_ADMIN_NIC_IPV6 is not set"):]

    def test_removal_advisory_states_residual_exposure_and_ports(self):
        """The state is named and the affected published ports are listed."""
        advisory = self.advisory()
        self.assertIn("IPv4 identity with residual IPv6 exposure", advisory)
        for service in ("MinIO 9000/9001", "registry 5000", "OpenLDAP 389/636", "Pulp",
                        "Build Stream"):
            self.assertIn(service, advisory)

    def test_removal_advisory_gives_the_supported_sequence(self):
        """The advisory describes re-creating the network and verifying afterwards."""
        advisory = self.advisory()
        for text in ("re-create the default Podman", "redeploy the domains",
                     "verify that no published port"):
            self.assertIn(text, advisory)
        self.assertNotIn("--subnet-remove", advisory)
        self.assertIn("does not", advisory)

    def test_setup_never_removes_the_subnet(self):
        """No code path deletes the IPv6 subnet from the Podman network."""
        text = omnia_text()
        for command in ("podman network rm", "--subnet-remove"):
            self.assertNotIn(command, text)


if __name__ == "__main__":
    unittest.main()
