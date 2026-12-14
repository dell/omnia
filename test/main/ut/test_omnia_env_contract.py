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

"""Unit tests of the OIM environment contract of omnia.sh and omnia-cli (ER-MAIN-002).

TC-UT-002 load_env: defaults, the derived OIM name and caller precedence.
TC-UT-003 validate_env: every failure path stops before any change and reports the
          errors together with a count; a passing run is checked against temporary
          files (a copy of omnia.sh that writes a temporary hosts file, and the
          PODMAN_NETWORK_CONF that omnia.sh already honours).
TC-UT-007 exporter: a child process started after load_env receives the identity.

``hostname``, ``ip`` and ``podman`` are replaced by shims, and every test checks that
the real /etc/hosts, Podman network file and omnia.env are unchanged.
"""

import hashlib
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
OMNIA_SH = REPO_ROOT / "src" / "main" / "omnia.sh"
OMNIA_CLI = REPO_ROOT / "src" / "main" / "omnia-cli"
ANSI = re.compile(r"\x1b\[[0-9;]*m")
PROTECTED_FILES = ("/etc/hosts", "/etc/containers/networks/podman.json",
                   "/etc/omnia/omnia.env")

HOSTNAME_SHIM = """#!/usr/bin/bash
case "$1" in
    -s) echo "${SHIM_HOST_SHORT-unitoim}" ;;
    -d) echo "${SHIM_HOST_DOMAIN-unit.example}" ;;
    -I) echo "${SHIM_HOST_IPS-10.20.30.40}" ;;
    *) echo "${SHIM_HOST_SHORT-unitoim}.${SHIM_HOST_DOMAIN-unit.example}" ;;
esac
"""

PODMAN_SHIM = """#!/usr/bin/bash
if [ -n "${SHIM_PODMAN_JSON:-}" ] && [ -f "$SHIM_PODMAN_JSON" ]; then cat "$SHIM_PODMAN_JSON"; exit 0; fi
exit 1
"""

IP_SHIM = """#!/usr/bin/bash
args="$*"
case "$args" in
    "-o addr show") printf '%s\\n' "${SHIM_IP_ALL-2: eth0    inet 10.20.30.40/24 brd 10.20.30.255 scope global eth0}" ;;
    "-6 addr show dev "*" scope global") printf '%s\\n' "${SHIM_IP6_DEV-    inet6 fd00::150/64 scope global}" ;;
    "-6 addr show scope global") printf '%s\\n' "${SHIM_IP6_ALL-    inet6 fd00::150/64 scope global}" ;;
    "-4 -o addr show to "*) printf '%s\\n' "${SHIM_CLI_IP4-2: eth0    inet 10.20.30.40/24 scope global eth0}" ;;
    "-6 -o addr show to "*) printf '%s\\n' "${SHIM_CLI_IP6-2: eth0    inet6 fd00::150/64 scope global}" ;;
esac
exit 0
"""


def clean(text):
    """Return *text* without terminal colour sequences."""
    return ANSI.sub("", text)


class ShimmedShell(unittest.TestCase):
    """Run bash snippets with hostname and ip shims in front of PATH."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        for name, body in (("hostname", HOSTNAME_SHIM), ("ip", IP_SHIM),
                           ("podman", PODMAN_SHIM)):
            shim = self.dir / name
            shim.write_text(body, encoding="utf-8")
            shim.chmod(shim.stat().st_mode | stat.S_IEXEC)
        self.hosts = self.dir / "hosts"
        self.hosts.write_text("127.0.0.1 localhost\n", encoding="utf-8")
        self.script = self.dir / "omnia_under_test.sh"
        self.script.write_text(self.copy_with_temporary_hosts_file(), encoding="utf-8")
        self.network = self.dir / "podman.json"
        self.addCleanup(self.assert_system_state_untouched,
                        {path: self.digest(path) for path in PROTECTED_FILES})

    def copy_with_temporary_hosts_file(self):
        """Return omnia.sh with its hosts file path replaced by the temporary file.

        The production script is not changed and has no override: the test copy is the only
        place where the path differs. The copy is refused unless the literal is found once,
        so a change of that line cannot silently send a test run to the real /etc/hosts.
        """
        text = OMNIA_SH.read_text(encoding="utf-8")
        literal = 'local hosts_file="/etc/hosts"'
        self.assertEqual(text.count(literal), 1, "omnia.sh no longer sets the hosts file there")
        return text.replace(literal, f'local hosts_file="{self.hosts}"')

    @staticmethod
    def digest(path):
        """Return a hash of a system file, or an empty string when it does not exist."""
        try:
            return hashlib.sha256(Path(path).read_bytes()).hexdigest()
        except OSError:
            return ""

    def assert_system_state_untouched(self, before):
        """Fail when a test run changed a real system file."""
        after = {path: self.digest(path) for path in before}
        self.assertEqual(after, before, "a unit test changed a real system file")

    def bash(self, script, **env):
        """Run *script* with a minimal environment plus *env*; return the result."""
        base = {"PATH": f"{self.dir}:{os.environ['PATH']}", "HOME": str(self.dir),
                "PODMAN_NETWORK_CONF": str(self.network)}
        base.update(env)
        result = subprocess.run(["/usr/bin/bash", "-c", script], capture_output=True, text=True,
                                env=base, check=False, stdin=subprocess.DEVNULL)
        result.stdout, result.stderr = clean(result.stdout), clean(result.stderr)
        return result


IDENTITY = {"SYSTEM_ADMIN_NIC_IPV4": "10.20.30.40", "SYSTEM_HOSTNAME": "unitoim",
            "SYSTEM_DOMAIN_NAME": "unit.example", "SYSTEM_ADMIN_NIC_IPV6": "fd00::150"}


class OmniaShLoadEnvTest(ShimmedShell):
    """TC-UT-002: omnia.sh load_env."""

    def load(self, **env):
        """Source omnia.sh, run load_env and print the resulting identity."""
        script = (f'source "{self.script}"; load_env; '
                  'printf "NAME=%s\\nDATA=%s\\nPROJECT=%s\\nIPV6=[%s]\\n" '
                  '"$SYSTEM_OIM_HOSTNAME" "$OMNIA_DATA_PATH" "$OMNIA_PROJECT_NAME" '
                  '"${SYSTEM_ADMIN_NIC_IPV6-unset}"')
        return self.bash(script, **env)

    def test_oim_name_is_hostname_dot_domain(self):
        """The canonical name joins the short hostname and the domain."""
        result = self.load(SYSTEM_HOSTNAME="unitoim", SYSTEM_DOMAIN_NAME="unit.example")
        self.assertIn("NAME=unitoim.unit.example", result.stdout)

    def test_defaults_apply_when_the_environment_is_empty(self):
        """Without values: oim.omnia.cluster, /opt/omnia and project_default."""
        result = self.load()
        for text in ("NAME=oim.omnia.cluster", "DATA=/opt/omnia", "PROJECT=project_default"):
            self.assertIn(text, result.stdout)

    def test_ipv6_is_exported_empty_when_not_declared(self):
        """An undeclared IPv6 is exported as an empty value, never left unset."""
        result = self.load()
        self.assertIn("IPV6=[]", result.stdout)

    def test_declared_ipv6_is_kept(self):
        """load_env does not change a declared IPv6 value."""
        result = self.load(SYSTEM_ADMIN_NIC_IPV6="fd00::150")
        self.assertIn("IPV6=[fd00::150]", result.stdout)

    def test_unsafe_data_path_is_refused(self):
        """A data path that resolves to a system directory stops the run."""
        for path in ("/etc", "/usr", "/"):
            with self.subTest(path):
                result = self.load(OMNIA_DATA_PATH=path)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Refusing unsafe path", result.stdout + result.stderr)

    def test_symbolic_link_data_path_is_refused(self):
        """A data path that is a symbolic link stops the run."""
        link = self.dir / "link"
        link.symlink_to(self.dir)
        result = self.load(OMNIA_DATA_PATH=str(link), OMNIA_VENV_PATH=str(self.dir / "venv"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("symbolic link", result.stdout + result.stderr)


class OmniaCliLoadEnvTest(ShimmedShell):
    """TC-UT-002: omnia-cli load_env, extracted from the script and pointed at a temp file."""

    def setUp(self):
        super().setUp()
        text = OMNIA_CLI.read_text(encoding="utf-8")
        body = re.search(r"^load_env\(\) \{\n.*?^\}\n", text, re.S | re.M).group(0)
        self.env_file = self.dir / "omnia.env"
        self.function = body.replace("/etc/omnia/omnia.env", str(self.env_file))

    def write_env(self, **values):
        """Write the installed environment file."""
        self.env_file.write_text("".join(f"{key}={value}\n" for key, value in values.items()),
                                 encoding="utf-8")

    def load(self, **env):
        """Run the extracted load_env and print the identity it exported."""
        script = (f"{self.function}\nload_env; rc=$?; "
                  'printf "RC=%s\\nNAME=%s\\nIPV4=%s\\nIPV6=[%s]\\n" "$rc" '
                  '"$SYSTEM_OIM_HOSTNAME" "$SYSTEM_ADMIN_NIC_IPV4" "$SYSTEM_ADMIN_NIC_IPV6"')
        return self.bash(script, **env)

    def test_the_installed_file_is_the_source(self):
        """Values come from the installed environment file."""
        self.write_env(**IDENTITY)
        result = self.load()
        for text in ("RC=0", "NAME=unitoim.unit.example", "IPV4=10.20.30.40", "IPV6=[fd00::150]"):
            self.assertIn(text, result.stdout)

    def test_caller_values_take_precedence(self):
        """A value exported by the caller wins over the installed file."""
        self.write_env(**IDENTITY)
        result = self.load(SYSTEM_HOSTNAME="callerhost")
        self.assertIn("NAME=callerhost.unit.example", result.stdout)

    def test_ipv6_is_canonicalised(self):
        """An upper-case, zero-padded IPv6 is exported in canonical form."""
        self.write_env(**{**IDENTITY, "SYSTEM_ADMIN_NIC_IPV6": "FD00:0:0:0:0:0:0:0150"})
        result = self.load()
        self.assertIn("IPV6=[fd00::150]", result.stdout)

    def test_rejected_class_stops_with_the_variable_name(self):
        """A rejected class returns an error naming the variable."""
        self.write_env(**{**IDENTITY, "SYSTEM_ADMIN_NIC_IPV6": "fec0::1"})
        result = self.load()
        self.assertIn("RC=1", result.stdout)
        self.assertIn("SYSTEM_ADMIN_NIC_IPV6 (fec0::1)", result.stderr)
        self.assertIn("global unicast (2000::/3) and unique-local (fc00::/7)", result.stderr)

    def test_address_on_another_interface_stops_naming_the_admin_interface(self):
        """The IPv6 must be on the interface of the admin IPv4."""
        self.write_env(**IDENTITY)
        result = self.load(SHIM_CLI_IP6="")
        self.assertIn("RC=1", result.stdout)
        self.assertIn("is not assigned to interface eth0 (the interface of "
                      "SYSTEM_ADMIN_NIC_IPV4)", result.stderr)

    def test_admin_ipv4_not_on_any_interface_stops(self):
        """An admin IPv4 that no interface carries stops the run."""
        self.write_env(**IDENTITY)
        result = self.load(SHIM_CLI_IP4="")
        self.assertIn("RC=1", result.stdout)
        self.assertIn("SYSTEM_ADMIN_NIC_IPV4 (10.20.30.40) not found on any interface",
                      result.stderr)

    def test_without_ipv6_nothing_is_checked(self):
        """IPv4-only: no class or interface check, and the IPv6 export is empty."""
        self.write_env(**{**IDENTITY, "SYSTEM_ADMIN_NIC_IPV6": ""})
        result = self.load(SHIM_CLI_IP6="", SHIM_CLI_IP4="")
        self.assertIn("RC=0", result.stdout)
        self.assertIn("IPV6=[]", result.stdout)


class ValidateEnvFailureTest(ShimmedShell):
    """TC-UT-003: validate_env failure paths (they stop before any change)."""

    def validate(self, **overrides):
        """Run load_env and validate_env with the identity plus *overrides*."""
        env = {**IDENTITY, **overrides}
        env = {key: value for key, value in env.items() if value is not None}
        result = self.bash(f'source "{self.script}"; load_env; validate_env; echo "END=$?"', **env)
        return result, result.stdout + result.stderr

    def test_missing_required_variables_stop_before_anything_else(self):
        """Unset required variables are named and the run exits 1."""
        result, out = self.validate(SYSTEM_ADMIN_NIC_IPV4=None)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SYSTEM_ADMIN_NIC_IPV4 is not set", out)
        self.assertNotIn("END=", out)

    def test_hostname_mismatch_blocks(self):
        """A SYSTEM_HOSTNAME that differs from the host is an error."""
        _, out = self.validate(SYSTEM_HOSTNAME="other")
        self.assertIn("SYSTEM_HOSTNAME (other) does not match actual hostname (unitoim)", out)
        self.assertIn("Environment validation failed with 1 error(s)", out)

    def test_domain_mismatch_only_warns(self):
        """A domain mismatch is counted as a warning, not as an error."""
        _, out = self.validate(SYSTEM_DOMAIN_NAME="other.example", SYSTEM_ADMIN_NIC_IPV4=
                               "10.99.99.99")
        self.assertIn("WARNING: SYSTEM_DOMAIN_NAME (other.example) does not match", out)
        self.assertIn("Environment validation failed with 1 error(s)", out)

    def test_invalid_dns_label_is_an_error(self):
        """An underscore in the domain makes the canonical name invalid."""
        _, out = self.validate(SYSTEM_DOMAIN_NAME="unit_example")
        self.assertIn("contains invalid DNS label 'unit_example'", out)
        self.assertIn("RFC 1123", out)

    def test_rejected_ipv6_class_is_an_error(self):
        """A rejected class names the variable and the accepted classes."""
        _, out = self.validate(SYSTEM_ADMIN_NIC_IPV6="fe80::1")
        self.assertIn("SYSTEM_ADMIN_NIC_IPV6 (fe80::1) is a link-local address", out)
        self.assertIn("only global unicast and unique-local addresses are accepted", out)

    def test_ipv6_on_another_interface_names_the_admin_interface(self):
        """The IPv6 must be on the interface that carries the admin IPv4."""
        _, out = self.validate(SHIM_IP6_DEV="    inet6 fd00::999/64 scope global")
        self.assertIn("SYSTEM_ADMIN_NIC_IPV6 (fd00::150) is not assigned to interface 'eth0'", out)
        self.assertIn("same NIC as SYSTEM_ADMIN_NIC_IPV4 (10.20.30.40)", out)
        self.assertIn("IPv6 addresses on eth0: fd00::999", out)

    def test_interface_without_global_ipv6_is_reported(self):
        """An interface without a global IPv6 says so."""
        _, out = self.validate(SHIM_IP6_DEV="")
        self.assertIn("No global IPv6 addresses found on eth0", out)

    def test_admin_ipv4_not_on_a_local_interface(self):
        """An admin IPv4 that the host does not carry is an error listing the available ones."""
        _, out = self.validate(SYSTEM_ADMIN_NIC_IPV4="10.99.99.99")
        self.assertIn("SYSTEM_ADMIN_NIC_IPV4 (10.99.99.99) is not assigned to any local interface",
                      out)
        self.assertIn("Available IPs: 10.20.30.40", out)

    def test_overlap_with_the_podman_subnet_names_both_prefixes(self):
        """An admin /64 that overlaps fd00:88::/64 is an error naming both."""
        _, out = self.validate(SYSTEM_ADMIN_NIC_IPV6="fd00:88::150",
                               SHIM_IP6_DEV="    inet6 fd00:88::150/64 scope global")
        self.assertIn("Subnet collision", out)
        self.assertIn("fd00:88::/64", out)

    def test_several_errors_are_counted_and_reported_together(self):
        """An invalid domain, an invalid IPv6 and a hostname mismatch are all reported."""
        result, out = self.validate(SYSTEM_DOMAIN_NAME="unit_example",
                                    SYSTEM_ADMIN_NIC_IPV6="fd00::zz", SYSTEM_HOSTNAME="other")
        self.assertIn("does not match actual hostname", out)
        self.assertIn("contains invalid DNS label", out)
        self.assertIn("SYSTEM_ADMIN_NIC_IPV6 (fd00::zz) is not a valid IPv6 address", out)
        self.assertIn("Environment validation failed with 3 error(s)", out)
        self.assertNotEqual(result.returncode, 0)

    def test_a_missing_admin_ipv4_does_not_hide_the_later_checks(self):
        """With IPv6 declared, an admin IPv4 on no interface still reaches the summary."""
        _, out = self.validate(SYSTEM_ADMIN_NIC_IPV4="10.99.99.99", SYSTEM_HOSTNAME="other")
        self.assertIn("is not assigned to any local interface", out)
        self.assertIn("does not match actual hostname", out)
        self.assertIn("Environment validation failed with 2 error(s)", out)

    def test_a_failed_validation_never_reaches_the_changes(self):
        """The hosts entry and Podman steps come after the validation exit."""
        _, out = self.validate(SYSTEM_ADMIN_NIC_IPV6="fe80::1")
        for text in ("Podman", "managed hosts", "/etc/hosts entry", "Enable IPv6"):
            self.assertNotIn(text, out)


class ValidateEnvSuccessTest(ShimmedShell):
    """TC-UT-003: a passing validate_env, redirected to temporary files by the test seams."""

    PODMAN_WITH_IPV6 = (
        '[{"name": "podman", "ipv6_enabled": true, "subnets": ['
        '{"subnet": "10.88.0.0/16", "gateway": "10.88.0.1"}, '
        '{"subnet": "fd00:88::/64", "gateway": "fd00:88::1"}]}]')

    def validate(self, **overrides):
        """Run a passing validation and return the plain output."""
        env = {**IDENTITY, **overrides}
        env = {key: value for key, value in env.items() if value is not None}
        result = self.bash(f'source "{self.script}"; load_env; validate_env; echo "END=$?"', **env)
        out = result.stdout + result.stderr
        self.assertIn("END=0", out, out)
        return out

    def marked(self):
        """Return the Omnia-marked lines of the redirected hosts file."""
        return [line for line in self.hosts.read_text(encoding="utf-8").splitlines()
                if "Omnia OIM dual-stack hostname" in line]

    def test_one_managed_line_per_family_is_written_and_reruns_add_none(self):
        """Both families are written once; a rerun does not duplicate them."""
        out = self.validate()
        first = self.marked()
        self.validate()
        self.assertEqual(len(first), 2)
        self.assertEqual(self.marked(), first)
        self.assertTrue(first[0].startswith("10.20.30.40"))
        self.assertTrue(first[1].startswith("fd00::150"))
        self.assertIn("unitoim.unit.example unitoim", first[0])
        for text in ("FQDN:        unitoim.unit.example", "Admin IPv4:  10.20.30.40",
                     "Admin IPv6:  fd00::150 (verified on interface)"):
            self.assertIn(text, out)

    def test_matching_operator_line_is_kept_and_only_the_other_family_is_added(self):
        """An operator line that matches is left alone."""
        self.hosts.write_text("127.0.0.1 localhost\n10.20.30.40 unitoim.unit.example\n",
                              encoding="utf-8")
        self.validate()
        lines = self.hosts.read_text(encoding="utf-8").splitlines()
        self.assertIn("10.20.30.40 unitoim.unit.example", lines)
        marked = self.marked()
        self.assertEqual(len(marked), 1)
        self.assertTrue(marked[0].startswith("fd00::150"))

    def test_removing_the_ipv6_value_leaves_only_the_ipv4_line(self):
        """After the IPv6 value is removed, only the IPv4 managed line remains."""
        self.validate()
        self.assertEqual(len(self.marked()), 2)
        self.validate(SYSTEM_ADMIN_NIC_IPV6="")
        marked = self.marked()
        self.assertEqual(len(marked), 1)
        self.assertTrue(marked[0].startswith("10.20.30.40"))

    def test_other_hosts_lines_are_never_touched(self):
        """Operator lines for other names survive every run."""
        self.hosts.write_text("127.0.0.1 localhost\n10.1.1.1 other.example\n", encoding="utf-8")
        self.validate()
        lines = self.hosts.read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[:2], ["127.0.0.1 localhost", "10.1.1.1 other.example"])

    def test_a_declined_podman_network_is_summarised_not_changed(self):
        """Without a terminal the network is skipped and the summary says so."""
        out = self.validate()
        self.assertIn("IPv6 is declared but the Podman network was not changed "
                      "(non-interactive run)", out)
        self.assertFalse(self.network.exists())

    def test_an_enabled_podman_network_is_reported_with_its_subnet(self):
        """An existing IPv6 subnet is accepted and shown, with no prompt."""
        podman_json = self.dir / "inspect.json"
        podman_json.write_text(self.PODMAN_WITH_IPV6, encoding="utf-8")
        out = self.validate(SHIM_PODMAN_JSON=str(podman_json))
        self.assertIn("Podman IPv6: enabled (fd00:88::/64)", out)
        self.assertNotIn("Enable IPv6 on the default Podman network?", out)
        self.assertFalse(self.network.exists())

    def test_ipv4_only_prints_no_ipv6_summary(self):
        """No IPv6 value: one managed line and no IPv6 or Podman lines in the summary."""
        out = self.validate(SYSTEM_ADMIN_NIC_IPV6="")
        self.assertEqual(len(self.marked()), 1)
        self.assertNotIn("Admin IPv6", out)
        self.assertNotIn("Enable IPv6", out)


class ExporterTest(ShimmedShell):
    """TC-UT-007: a child process receives what load_env exported."""

    def test_omnia_sh_exports_the_derived_name_and_the_ipv6(self):
        """omnia.sh load_env exports the OIM name and an empty IPv6 to children."""
        script = (f'source "{self.script}"; load_env; '
                  "bash -c 'printf \"NAME=%s\\nIPV6=[%s]\\n\" \"$SYSTEM_OIM_HOSTNAME\" "
                  "\"$SYSTEM_ADMIN_NIC_IPV6\"; env | grep -c \"^SYSTEM_ADMIN_NIC_IPV6=\"'")
        result = self.bash(script, SYSTEM_HOSTNAME="unitoim", SYSTEM_DOMAIN_NAME="unit.example")
        self.assertIn("NAME=unitoim.unit.example", result.stdout)
        self.assertIn("IPV6=[]", result.stdout)
        self.assertTrue(result.stdout.strip().endswith("1"), result.stdout)

    def test_omnia_cli_exports_identity_to_children(self):
        """omnia-cli load_env exports name, IPv4 and the canonical IPv6 to children."""
        text = OMNIA_CLI.read_text(encoding="utf-8")
        body = re.search(r"^load_env\(\) \{\n.*?^\}\n", text, re.S | re.M).group(0)
        env_file = self.dir / "omnia.env"
        env_file.write_text("".join(f"{k}={v}\n" for k, v in {
            **IDENTITY, "SYSTEM_ADMIN_NIC_IPV6": "FD00::150"}.items()), encoding="utf-8")
        script = (body.replace("/etc/omnia/omnia.env", str(env_file))
                  + "\nload_env; bash -c 'printf \"%s %s %s\\n\" \"$SYSTEM_OIM_HOSTNAME\" "
                  "\"$SYSTEM_ADMIN_NIC_IPV4\" \"$SYSTEM_ADMIN_NIC_IPV6\"'")
        result = self.bash(script)
        self.assertEqual(result.stdout.strip(), "unitoim.unit.example 10.20.30.40 fd00::150")

    def test_the_contract_exports_no_credentials(self):
        """The exported variable names of load_env contain no password, secret or token."""
        script = f'source "{self.script}"; load_env; env | cut -d= -f1'
        result = self.bash(script, SYSTEM_HOSTNAME="unitoim")
        names = [line for line in result.stdout.splitlines()
                 if line.startswith(("SYSTEM_", "OMNIA_"))]
        self.assertTrue(names)
        self.assertFalse([name for name in names
                          if re.search(r"PASSWORD|SECRET|TOKEN", name)])


if __name__ == "__main__":
    unittest.main()
