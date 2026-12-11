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

"""The OIM IPv6 class allowlist (ER-MAIN-002 FR-1.1) and the validators that must follow it.

Only global unicast (2000::/3) and unique-local (fc00::/7) addresses are accepted. The
Main scripts, the Repo Manager endpoint validator and the Image Build Manager environment
check each implement the rule; this suite runs the same address table through every one so
that they cannot drift apart.
"""

import ast
import contextlib
import importlib.util
import io
import ipaddress
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SRC = REPO_ROOT / "src"
OMNIA_SH = SRC / "main" / "omnia.sh"
OMNIA_CLI = SRC / "main" / "omnia-cli"
IBM_MODULE = SRC / "image_build_manager" / "plugins" / "modules" / "validate_system_environment.py"
REPO_VALIDATOR = SRC / "repo_manager" / "roles" / "pulp_validation" / "files" / "validate_endpoint.py"

ACCEPTED = ["fd00::150", "FD00::150", "fd00:0:0:0:0:0:0:150", "fc00::1", "fdff:ffff::1",
            "2000::1", "2001:db8::1", "2a00:1450::1", "3fff::1"]
REJECTED = {
    "fe80::1": "link-local", "::1": "loopback", "ff02::1": "multicast", "::": "unspecified",
    "::ffff:10.41.12.150": "IPv4-mapped", "4000::1": "outside", "fec0::1": "outside",
    "fe00::1": "outside", "8000::1": "outside", "e000::1": "outside", "f000::1": "outside",
    "fb00::1": "outside", "100::1": "outside", "64:ff9b::1": "outside", "1fff::1": "outside",
}


def canonical(value):
    """Return the compressed lowercase form of an IPv6 address."""
    return str(ipaddress.ip_address(value))


def omnia_sh_result(value):
    """Run oim_ipv6_class_check from omnia.sh and return its first output line."""
    result = subprocess.run(
        ["/usr/bin/bash", "-c", f'source "{OMNIA_SH}"; oim_ipv6_class_check "$1"', "_", value],
        capture_output=True, text=True, check=False)
    return result.stdout.strip()


def omnia_cli_result(value):
    """Run the IPv6 class snippet of omnia-cli load_env and return its output line."""
    text = OMNIA_CLI.read_text(encoding="utf-8")
    start = text.index('_ipv6_result=$(python3 -c "') + len('_ipv6_result=$(python3 -c "')
    code = text[start:text.index('" "$SYSTEM_ADMIN_NIC_IPV6"', start)]
    result = subprocess.run([sys.executable, "-c", code, value], capture_output=True,
                            text=True, check=False)
    return result.stdout.strip()


def ibm_accepts(value):
    """Return whether Image Build Manager's _ipv6_class_error accepts the address."""
    tree = ast.parse(IBM_MODULE.read_text(encoding="utf-8"))
    wanted = {"_ACCEPTED_IPV6_NETWORKS", "_ipv6_class_error"}
    nodes = [node for node in tree.body
             if (isinstance(node, ast.FunctionDef) and node.name in wanted)
             or (isinstance(node, ast.Assign)
                 and any(getattr(target, "id", "") in wanted for target in node.targets))]
    namespace = {"ipaddress": ipaddress}
    exec(compile(ast.Module(nodes, []), str(IBM_MODULE), "exec"), namespace)  # pylint: disable=exec-used
    return namespace["_ipv6_class_error"](value) == ""


def repo_accepts(value):
    """Return whether Repo Manager's validate_endpoint.check_ipv6 accepts the address."""
    spec = importlib.util.spec_from_file_location("validate_endpoint_ut", REPO_VALIDATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            module.check_ipv6(value, None)
    except SystemExit:
        return False
    return True


class OmniaShClassCheckTest(unittest.TestCase):
    """omnia.sh setup validation."""

    def test_accepted_addresses_print_their_canonical_form(self):
        """Global unicast and unique-local addresses pass, in canonical form."""
        for value in ACCEPTED:
            with self.subTest(value):
                self.assertEqual(omnia_sh_result(value), f"OK:{canonical(value)}")

    def test_every_other_range_is_rejected_naming_the_variable(self):
        """Each rejected address is reported with the variable and the accepted classes."""
        for value, reason in REJECTED.items():
            with self.subTest(value):
                out = omnia_sh_result(value)
                self.assertTrue(out.startswith("REJECTED:SYSTEM_ADMIN_NIC_IPV6 ("), out)
                self.assertIn("only global unicast and unique-local addresses are accepted", out)
                if reason != "outside":
                    self.assertIn(reason, out)
                else:
                    self.assertIn("outside the global unicast (2000::/3) and unique-local "
                                  "(fc00::/7) ranges", out)

    def test_malformed_and_non_ipv6_values_are_invalid(self):
        """A malformed value and an IPv4 address are invalid, not rejected."""
        self.assertTrue(omnia_sh_result("fd00::zz").startswith("INVALID:"))
        self.assertIn("is not an IPv6 address", omnia_sh_result("10.41.12.150"))

    def test_setup_uses_the_helper(self):
        """validate_env reads the class through the helper and drops the reserved-only rule."""
        text = OMNIA_SH.read_text(encoding="utf-8")
        self.assertIn('_ipv6_result=$(oim_ipv6_class_check "${SYSTEM_ADMIN_NIC_IPV6}")', text)
        self.assertNotIn("is_reserved", text)


class ValidatorsAgreeTest(unittest.TestCase):
    """All validators give the same answer for every address of the table."""

    def test_omnia_cli_matches_omnia_sh(self):
        """omnia-cli accepts and rejects exactly the addresses omnia.sh does."""
        for value in [*ACCEPTED, *REJECTED]:
            with self.subTest(value):
                self.assertEqual(omnia_cli_result(value).startswith("OK:"),
                                 omnia_sh_result(value).startswith("OK:"))
                if value in ACCEPTED:
                    self.assertEqual(omnia_cli_result(value), f"OK:{canonical(value)}")

    def test_image_build_manager_matches_the_rule(self):
        """The Image Build Manager environment check follows the allowlist."""
        self.assertTrue(re.search(r"_ACCEPTED_IPV6_NETWORKS", IBM_MODULE.read_text(encoding="utf-8")))
        for value in ACCEPTED:
            with self.subTest(value):
                self.assertTrue(ibm_accepts(value))
        for value in REJECTED:
            with self.subTest(value):
                self.assertFalse(ibm_accepts(value))

    def test_repo_manager_matches_the_rule(self):
        """The Repo Manager endpoint validator follows the allowlist."""
        for value in ACCEPTED:
            with self.subTest(value):
                self.assertTrue(repo_accepts(value))
        for value in REJECTED:
            with self.subTest(value):
                self.assertFalse(repo_accepts(value))


if __name__ == "__main__":
    unittest.main()
