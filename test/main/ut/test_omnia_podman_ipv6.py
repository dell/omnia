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

"""Podman IPv6 prompt, skip states and removal advisory of omnia.sh (ER-MAIN-002 FR-2.3, FR-3.2)."""

from pathlib import Path
import subprocess
import unittest

REPO_ROOT = Path(__file__).resolve().parents[3]
OMNIA_SH = REPO_ROOT / "src" / "main" / "omnia.sh"


def podman_section():
    """Return the omnia.sh text that handles the Podman IPv6 network."""
    text = OMNIA_SH.read_text(encoding="utf-8")
    start = text.index("# --- Enable IPv6 on the default Podman network")
    end = text.index('echo -e "${GREEN}Environment validated:${NC}"')
    return text[start:end]


class PodmanIpv6PromptTest(unittest.TestCase):
    """The prompt warns about the host-level side effects before asking."""

    def test_script_has_valid_bash_syntax(self):
        """omnia.sh parses."""
        result = subprocess.run(["bash", "-n", str(OMNIA_SH)], check=False,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_prompt_warns_about_forwarding_ra_and_redeploy(self):
        """The prompt states forwarding, Router Advertisement and redeploy consequences."""
        section = podman_section()
        self.assertIn("global IPv6 forwarding", section)
        self.assertIn("Router Advertisement", section)
        self.assertIn("must be redeployed", section)
        self.assertLess(section.index("global IPv6 forwarding"),
                        section.index("Enable IPv6 on the default Podman network?"))

    def test_prompt_defaults_to_no(self):
        """Only an explicit y or Y enables the subnet."""
        self.assertIn("[y/N]", podman_section())
        self.assertIn("=~ ^[Yy]$", podman_section())

    def test_no_router_advertisement_service_is_started(self):
        """Setup never starts a Router Advertisement daemon."""
        text = OMNIA_SH.read_text(encoding="utf-8").lower()
        for daemon in ("radvd", "systemctl start radvd", "dnsmasq --enable-ra"):
            self.assertNotIn(daemon, text)


class PodmanIpv6SkipStateTest(unittest.TestCase):
    """A skipped prompt leaves the network unchanged and says so."""

    def test_end_of_input_is_a_non_interactive_skip(self):
        """A read that fails (closed stdin) is reported, not treated as consent."""
        section = podman_section()
        self.assertIn("if ! read -r -p", section)
        self.assertIn('PODMAN_IPV6_STATE="skipped-noninteractive"', section)
        self.assertIn("non-interactive run", section)

    def test_summary_states_ipv6_declared_but_network_unchanged(self):
        """The summary line states that IPv6 is declared but the network was not changed."""
        text = OMNIA_SH.read_text(encoding="utf-8")
        self.assertIn("IPv6 is declared but the Podman network was not changed", text)
        self.assertIn("(operator declined)", text)
        self.assertIn("(non-interactive run)", text)

    def test_existing_ipv6_subnet_is_accepted_without_a_prompt(self):
        """An IPv6 subnet already on the default network counts as enabled."""
        section = podman_section()
        self.assertIn("has_v6 = any(':' in s.get('subnet', '')", section)
        self.assertIn('if [ "$podman_ipv6_enabled" != "True" ]', section)

    def test_subnet_is_added_only_after_confirmation(self):
        """The network file is written only in the confirmed branch."""
        section = podman_section()
        self.assertLess(section.index("=~ ^[Yy]$"), section.index("conf_path.write_text"))


class PodmanIpv6RemovalAdvisoryTest(unittest.TestCase):
    """Removing the IPv6 value never removes the subnet; the advisory is accurate."""

    def advisory(self):
        """Return the text printed when IPv6 is unset but the subnet remains."""
        section = podman_section()
        return section[section.index("SYSTEM_ADMIN_NIC_IPV6 is not set"):]

    def test_state_is_residual_exposure_not_ipv4_only(self):
        """The state is named IPv4 identity with residual IPv6 exposure."""
        self.assertIn("IPv4 identity with residual IPv6 exposure", self.advisory())

    def test_affected_published_ports_are_listed(self):
        """MinIO, registry, OpenLDAP, Pulp and Build Stream are named."""
        advisory = self.advisory()
        for service in ("MinIO 9000/9001", "registry 5000", "OpenLDAP 389/636", "Pulp",
                        "Build Stream"):
            self.assertIn(service, advisory)

    def test_supported_removal_sequence_is_given(self):
        """The advisory describes re-creating the network and verifying afterwards."""
        advisory = self.advisory()
        self.assertIn("re-create the default Podman", advisory)
        self.assertIn("redeploy the domains", advisory)
        self.assertIn("verify that no published port", advisory)

    def test_unsupported_subnet_remove_command_is_not_suggested(self):
        """podman network update does not remove a subnet, so it is not advised as the fix."""
        advisory = self.advisory()
        self.assertNotIn("--subnet-remove", advisory)
        self.assertIn("does not", advisory)

    def test_subnet_is_never_removed_by_setup(self):
        """No code path deletes the IPv6 subnet from the Podman network."""
        text = OMNIA_SH.read_text(encoding="utf-8")
        for command in ("podman network rm", "subnet-remove", "podman network update"):
            self.assertNotIn(f"{command} podman", text.replace("'podman network update'", ""))


if __name__ == "__main__":
    unittest.main()
