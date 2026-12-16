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

"""Unit tests for the Repo Manager hostname contract (ER-REPO-001).

Covers FR-1.1 (IPv6 ownership/class validation), FR-2.1 (hostname resolution
and hostname-only URLs), FR-2.2 (endpoint fields in repo_status.yml) and
FR-3.1 (certificate regeneration instead of an IPv4 URL fallback).

ER-REPO-001 test cases: TC-UT-002 (read_endpoint_config), TC-UT-003 (pulp_endpoint_authority),
TC-UT-006 (generate_local_repo_access) and TC-UT-007 (URL/host validator); the class
docstrings name the case each class implements.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
RM_SRC = REPO_ROOT / "src" / "repo_manager"
VALIDATE = RM_SRC / "roles" / "pulp_validation" / "files" / "validate_endpoint.py"
MODULE = RM_SRC / "plugins" / "modules" / "generate_local_repo_access.py"
PREPARE_TLS = RM_SRC / "roles" / "deploy_pulp" / "tasks" / "prepare_tls.yml"
READ_ENDPOINT = RM_SRC / "roles" / "pulp_validation" / "tasks" / "read_endpoint_config.yml"
SCHEMA = (
    RM_SRC / "plugins" / "module_utils" / "input_validation" / "schema"
    / "repo_manager_endpoint_config.json"
)
HEALTH_CHECK = RM_SRC / "roles" / "deploy_pulp" / "tasks" / "pulp_health_check.yml"
VALID_ACCEPTED = "global unicast or unique-local"


def run_validate(*extra, hostname="localhost", ipv4="127.0.0.1"):
    """Run validate_endpoint.py and return (returncode, stdout)."""
    cmd = [sys.executable, str(VALIDATE), "--hostname", hostname, "--ipv4", ipv4, *extra]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return result.returncode, result.stdout.strip()


class TestValidateEndpoint(unittest.TestCase):
    """FR-1.1 and FR-2.1 validation helper.

    ER test case TC-UT-002 (read_endpoint_config): IPv6 class, ownership and hostname resolution.
    """

    def test_hostname_resolving_to_declared_ipv4_passes(self):
        """Verify hostname resolving to declared ipv4 passes."""
        self.assertEqual(run_validate(), (0, "ok"))

    def test_hostname_not_resolving_to_declared_address_fails_naming_all_values(self):
        """Verify hostname not resolving to declared address fails naming all values."""
        code, out = run_validate(ipv4="10.0.0.9")
        self.assertEqual(code, 1)
        for text in ("localhost", "10.0.0.9", "Resolved", "Expected"):
            self.assertIn(text, out)

    def test_ipv6_not_resolved_by_hostname_fails(self):
        """Verify ipv6 not resolved by hostname fails."""
        code, out = run_validate("--ipv6", "fd00::150", "--local-ipv6", json.dumps(["fd00::150"]))
        self.assertEqual(code, 1)
        self.assertIn("fd00::150", out)

    def test_rejected_ipv6_classes_name_field_and_accepted_classes(self):
        """Verify rejected ipv6 classes name field and accepted classes."""
        for value in ("fe80::1", "::1", "ff02::1", "::", "::ffff:10.0.0.5", "4000::1", "fec0::1",
                      "fe00::1", "100::1", "8000::1"):
            code, out = run_validate("--ipv6", value)
            self.assertEqual(code, 1, value)
            self.assertIn("pulp_server_ipv6", out)
            self.assertIn(VALID_ACCEPTED, out)

    def test_invalid_ipv6_is_rejected(self):
        """Verify invalid ipv6 is rejected."""
        code, out = run_validate("--ipv6", "not-an-address")
        self.assertEqual(code, 1)
        self.assertIn("not a valid IPv6", out)

    def test_ipv6_not_assigned_to_host_is_rejected(self):
        """Verify ipv6 not assigned to host is rejected."""
        code, out = run_validate("--ipv6", "fd00::150", "--local-ipv6", json.dumps(["fd00::151"]))
        self.assertEqual(code, 1)
        self.assertIn("not assigned to this host", out)
        self.assertIn("fd00::151", out)

    def test_local_ipv6_check_skipped_when_facts_unavailable(self):
        """Verify local ipv6 check skipped when facts unavailable."""
        code, out = run_validate("--ipv6", "fd00::150", "--local-ipv6", "null")
        self.assertEqual(code, 1)
        self.assertNotIn("not assigned", out)


def load_module():
    """Import the status module with the repo_manager module_utils on the path."""
    # pylint: disable=import-outside-toplevel
    from ansible import module_utils
    extra = str(RM_SRC / "plugins" / "module_utils")
    if extra not in module_utils.__path__:
        module_utils.__path__.append(extra)
    spec = importlib.util.spec_from_file_location("generate_local_repo_access_ut", MODULE)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def make_generator(module, hostname, ipv6):
    """Build a generator with mocked Ansible module parameters."""
    params = {
        "pulp_server_ip": "10.0.0.5", "pulp_server_hostname": hostname,
        "pulp_server_ipv6": ipv6, "pulp_server_port": 2225,
        "cluster_os_type": "rhel", "cluster_os_version": "10.2",
        "architectures": ["x86_64"], "output_path": "/tmp/repo_status_ut.yml",
        "pulp_cli_executable": "pulp", "local_repo_config_path": "/tmp/none.yml",
        "repo_config": "partial", "overall_status": "success",
        "execution_contexts": [{"context_id": "rhel_10.2", "os_type": "rhel",
                               "os_version": "10.2", "architectures": ["x86_64"]}],
        "execution_results": [],
    }
    fake = mock.MagicMock()
    fake.params = params
    return module.LocalRepoAccessGenerator(fake)


class TestStatusModule(unittest.TestCase):
    """FR-2.1 and FR-2.2 status generation.

    ER test case TC-UT-006 (generate_local_repo_access): hostname URLs and the additive fields.
    """

    @classmethod
    def setUpClass(cls):
        cls.module = load_module()

    def test_urls_use_hostname_not_ipv4_or_ipv6(self):
        """Verify urls use hostname not ipv4 or ipv6."""
        gen = make_generator(self.module, "omniacp.omnia.test", "fd00::150")
        self.assertEqual(gen.base_url, "https://omniacp.omnia.test:2225")

    def test_endpoint_fields_published(self):
        """Verify endpoint fields published."""
        gen = make_generator(self.module, "omniacp.omnia.test", "fd00::150")
        data = gen._build_status_data("success", {"10.2": "success"}, {})  # pylint: disable=protected-access
        endpoint = data["repo_manager"]
        self.assertEqual(endpoint["hostname"], "omniacp.omnia.test")
        self.assertEqual(endpoint["ipv6"], "fd00::150")
        self.assertEqual(endpoint["port"], 2225)
        self.assertIn("certificates", endpoint)

    def test_ipv6_empty_when_absent(self):
        """Verify ipv6 empty when absent."""
        gen = make_generator(self.module, "omniacp.omnia.test", "")
        data = gen._build_status_data("success", {}, {})  # pylint: disable=protected-access
        self.assertEqual(data["repo_manager"]["ipv6"], "")

    def test_empty_hostname_fails_instead_of_using_ipv4(self):
        """Verify an empty hostname fails and never falls back to the IPv4 address."""
        gen = make_generator(self.module, "", "")
        fake = gen.module
        fake.fail_json.assert_called_once()
        self.assertIn("pulp_server_hostname", fake.fail_json.call_args.kwargs["msg"])
        self.assertNotIn("10.0.0.5", gen.pulp_endpoint_authority)

    def test_authority_param_removed(self):
        """Verify authority param removed."""
        self.assertNotIn("'pulp_endpoint_authority': {", MODULE.read_text())


class TestPlaybookContracts(unittest.TestCase):
    """FR-2.1 and FR-3.1 task contracts.

    ER test case TC-UT-003 (pulp_endpoint_authority): the hostname is the only URL authority.
    """

    def test_ipv4_ownership_check_is_unconditional(self):
        """Verify ipv4 ownership check is unconditional."""
        text = READ_ENDPOINT.read_text()
        block = text.split("Validate Pulp endpoint IP belongs to this host")[1].split("- name:")[0]
        self.assertNotIn("pulp_server_hostname", block)

    def test_hostname_is_mandatory_and_authority(self):
        """Verify hostname is mandatory and authority."""
        text = READ_ENDPOINT.read_text()
        self.assertIn("Require a Pulp endpoint hostname", text)
        self.assertIn('pulp_endpoint_authority: "{{ pulp_server_hostname }}"', text)

    def test_no_ipv4_authority_fallback_in_tls_or_resolution(self):
        """Verify no ipv4 authority fallback in tls or resolution."""
        text = PREPARE_TLS.read_text()
        self.assertNotIn("pulp_endpoint_authority", text)
        self.assertNotIn("_pulp_cert_has_hostname_san", text)
        self.assertFalse((RM_SRC / "roles" / "pulp_validation" / "tasks"
                          / "resolve_cert_aware_authority.yml").exists())

    def test_incomplete_certificate_is_not_regenerated(self):
        """Verify an incomplete certificate stops the run and is never regenerated."""
        check = CHECK_TLS.read_text()
        text = PREPARE_TLS.read_text()
        self.assertIn("_pulp_cert_missing_identities | length == 0", check)
        self.assertIn("Stop when an installed certificate lacks a required identity", check)
        self.assertIn("check_tls_identity.yml", text)
        self.assertNotIn("regenerat", text.lower())
        self.assertNotIn("existing certificate kept", (check + text).lower())


def schema_errors(document):
    """Validate a document against the endpoint schema with format checking."""
    # pylint: disable=import-outside-toplevel
    import jsonschema
    schema = json.loads(SCHEMA.read_text())
    validator = jsonschema.Draft7Validator(
        schema, format_checker=jsonschema.Draft7Validator.FORMAT_CHECKER
    )
    return [error.message for error in validator.iter_errors(document)]


class TestEndpointSchema(unittest.TestCase):
    """FR-2.3 and FR-6.1 schema rules.

    ER test case TC-UT-002 (read_endpoint_config): every schema branch, the alias and its warning.
    """

    def test_rejected_ipv6_classes(self):
        """Verify rejected ipv6 classes."""
        for value in ("fe80::1", "fea0::1", "::1", "ff02::1", "::", "::ffff:10.0.0.5", "4000::1",
                      "fec0::1", "fe00::1", "8000::1", "e000::1", "1fff::1"):
            document = {"pulp_server_port": 2225, "pulp_server_ipv6": value}
            self.assertTrue(schema_errors(document), value)

    def test_accepted_ipv6_classes(self):
        """Verify accepted ipv6 classes."""
        for value in ("fd00::150", "FD00::150", "2001:db8::1", "fc00::1", "fdff::1", "2000::1",
                      "3fff::1"):
            document = {"pulp_server_port": 2225, "pulp_server_ipv6": value}
            self.assertEqual(schema_errors(document), [], value)

    def test_hostname_syntax_is_enforced_without_optional_format_plugins(self):
        """Verify hostname syntax is enforced without optional format plugins."""
        for value in ("bad_host!", "a..b", "-bad.example"):
            document = {"pulp_server_port": 2225, "pulp_server_hostname": value}
            self.assertTrue(schema_errors(document), value)
        for value in ("pulp", "omniacp.omnia.test"):
            document = {"pulp_server_port": 2225, "pulp_server_hostname": value}
            self.assertEqual(schema_errors(document), [], value)

    def test_unknown_keys_rejected_and_ipv4_names_accepted(self):
        """Verify unknown keys rejected and ipv4 names accepted."""
        self.assertTrue(schema_errors({"pulp_server_port": 2225, "unknown": 1}))
        for key in ("pulp_server_ip", "pulp_server_ipv4"):
            self.assertEqual(schema_errors({"pulp_server_port": 2225, key: "10.0.0.1"}), [])

    def test_ipv4_alias_conflict_and_deprecation_are_wired(self):
        """Verify ipv4 alias conflict and deprecation are wired."""
        text = READ_ENDPOINT.read_text()
        self.assertIn("Reject conflicting pulp_server_ip and pulp_server_ipv4 values", text)
        self.assertIn("Warn that pulp_server_ip is deprecated", text)


class TestUrlAndFirewallContracts(unittest.TestCase):
    """FR-2.4 and FR-1.1 contracts.

    ER test case TC-UT-007 (URL/host validator): bracketed IPv6 in URLs and derived host:port.
    """

    @classmethod
    def setUpClass(cls):
        # pylint: disable=import-outside-toplevel
        from ansible import module_utils
        extra = str(RM_SRC / "plugins" / "module_utils")
        if extra not in module_utils.__path__:
            module_utils.__path__.append(extra)
        from ansible.module_utils.repo_manager import registry_utils, security_utils
        cls.security = security_utils
        cls.registry = registry_utils

    def test_unbracketed_ipv6_url_is_rejected_with_actionable_message(self):
        """Verify unbracketed ipv6 url is rejected with actionable message."""
        with self.assertRaises(ValueError) as ctx:
            self.security.validate_repository_url("https://fd00::95/repo")
        self.assertIn("must be bracketed", str(ctx.exception))

    def test_bracketed_ipv6_url_and_hostnames_are_accepted(self):
        """Verify bracketed ipv6 url and hostnames are accepted."""
        for url in ("https://[fd00::95]/repo", "https://[fd00::95]:8443/r", "https://host:8080/r"):
            self.assertEqual(self.security.validate_repository_url(url), url)

    def test_registry_authority_keeps_brackets(self):
        """Verify registry authority keeps brackets."""
        config = {"base_url": "https://[fd00::95]", "port": 443}
        authority = self.registry.get_registry_authority(config)
        self.assertEqual(authority, "[fd00::95]:443")
        with self.assertRaises(ValueError):
            self.registry.get_registry_authority({"base_url": "https://fd00::95", "port": 443})

    def test_firewall_check_uses_service_and_fails_closed(self):
        """Verify firewall check uses service and fails closed."""
        text = HEALTH_CHECK.read_text()
        self.assertIn("--query-service=omnia-pulp", text)
        self.assertNotIn("--query-port", text)
        self.assertIn("Fail if the firewall does not permit the Pulp port over IPv6", text)


CHECK_TLS = RM_SRC / "roles" / "deploy_pulp" / "tasks" / "check_tls_identity.yml"
PREFLIGHT = RM_SRC / "roles" / "deploy_pulp" / "tasks" / "preflight_checks.yml"
DEPLOY_PLAYBOOK = RM_SRC / "playbooks" / "deploy" / "deploy_pulp.yml"
DEPLOY_VARS = RM_SRC / "roles" / "deploy_pulp" / "vars" / "main.yml"


class TestCertificateStopRule(unittest.TestCase):
    """ER-REPO-001 FR-3.1 rule 2: the run stops before any change and writes no backup."""

    @classmethod
    def setUpClass(cls):
        cls.check = CHECK_TLS.read_text(encoding="utf-8")
        cls.prepare = PREPARE_TLS.read_text(encoding="utf-8")
        cls.preflight = PREFLIGHT.read_text(encoding="utf-8")
        cls.vars = yaml.safe_load(DEPLOY_VARS.read_text(encoding="utf-8"))

    def test_identity_check_runs_in_preflight_before_the_common_role(self):
        """The check is in the preflight and the preflight runs before firewall and SELinux."""
        self.assertIn("ansible.builtin.include_tasks: check_tls_identity.yml", self.preflight)
        tasks = yaml.safe_load(DEPLOY_PLAYBOOK.read_text(encoding="utf-8"))[0]["tasks"]
        names = [task.get("name") for task in tasks]
        self.assertLess(names.index("Run Pulp deployment preflight checks"),
                        names.index("Configure SELinux, firewall, and registry access"))
        self.assertLess(self.preflight.index("check_tls_identity.yml"),
                        self.preflight.index("Check if Pulp container exists"))

    def test_check_is_read_only_and_stops_only_for_a_missing_identity(self):
        """The check changes nothing; the stop needs a structurally valid certificate."""
        tasks = yaml.safe_load(self.check)
        modules = {key for task in tasks for key in task
                   if key.startswith(("ansible.builtin.", "community."))}
        self.assertFalse(modules & {"ansible.builtin.copy", "ansible.builtin.file",
                                    "community.crypto.openssl_privatekey",
                                    "community.crypto.x509_certificate"})
        stop = next(task for task in tasks if task["name"].startswith("Stop when"))
        self.assertEqual(stop["ansible.builtin.fail"]["msg"],
                         "{{ deploy_pulp_certificate_identity_stop_msg }}")
        self.assertEqual(stop["when"], ["_pulp_certificate_base_valid | bool",
                                        "_pulp_cert_missing_identities | length > 0"])

    def test_identity_list_covers_hostname_ipv4_and_ipv6(self):
        """The missing identities include the hostname, the IPv4 address and the IPv6 address."""
        text = self.check[self.check.index("Build list of missing certificate identities"):
                          self.check.index("Determine whether the existing certificate can be kept")]
        for identity in ("'DNS:' + pulp_server_hostname", "'IP:' + pulp_server_ip",
                         "'IP:' + pulp_server_ipv6"):
            self.assertIn(identity, text)

    def test_no_backup_restore_or_retention_is_left(self):
        """The generation path has no dated backup, no restore and no retention setting."""
        for text in (self.check, self.prepare):
            for word in ("backup", "rescue:", "Restore the previous", "retention"):
                self.assertNotIn(word, text.replace("No backup", "").replace("no backup", ""))
        self.assertNotIn("pulp_cert_backup_retention", self.vars)

    def test_stop_message_names_what_the_operator_needs(self):
        """The stop message names Pulp, the identities, the fingerprint, holders and cleanup."""
        raw = self.vars["deploy_pulp_certificate_identity_stop_msg"]
        self.assertGreaterEqual(len(raw.splitlines()), 20)
        message = " ".join(raw.split())
        for text in ("Pulp stopped before any change", "_pulp_cert_missing_identities",
                     "Current SHA-256:", "Orchestrator provisioned nodes", "built images",
                     "aarch64 build host", "1. Run repo_manager cleanup:",
                     "./omnia.sh --run repo_manager --tags cleanup",
                     "2. Rerun repo_manager: ./omnia.sh --run repo_manager",
                     "restore the previous value", "no backup was written",
                     "repo_status.yml is unchanged"):
            self.assertIn(text, message)
        for text in ("remove the Pulp certificate and key", "--run orchestrator",
                     "--run image_build_manager", "reprovision"):
            self.assertNotIn(text, message)

    def test_replacement_report_states_the_holder_rule_without_a_backup(self):
        """The replacement report keeps the holder rule and says no backup was written."""
        self.assertIn("complete only after every holder is refreshed", self.prepare)
        self.assertIn("No backup of the previous certificate or key was written", self.prepare)


def _ansible_with_crypto():
    """Return the ansible-playbook path when community.crypto is usable, else None."""
    playbook = shutil.which("ansible-playbook")
    doc = shutil.which("ansible-doc")
    if not playbook or not doc or not shutil.which("openssl"):
        return None
    probe = subprocess.run([doc, "community.crypto.x509_certificate", "-t", "module"],
                           capture_output=True, check=False)
    return playbook if probe.returncode == 0 else None


@unittest.skipUnless(_ansible_with_crypto(),
                     "ansible-playbook with community.crypto and openssl required")
class TestCertificateStopBehaviour(unittest.TestCase):
    """Run the certificate tasks against temporary certificates."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.crt = self.dir / "pulp.crt"
        self.key = self.dir / "pulp.key"
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout",
             str(self.dir / "old.key"), "-out", str(self.dir / "old.crt"), "-days", "30",
             "-subj", "/CN=10.0.0.5", "-addext",
             "subjectAltName=IP:10.0.0.5,DNS:pulp,DNS:localhost",
             "-addext", "basicConstraints=critical,CA:TRUE",
             "-addext", "keyUsage=digitalSignature,keyEncipherment,keyCertSign",
             "-addext", "extendedKeyUsage=serverAuth"],
            check=True, capture_output=True)
        variables = {
            "pulp_server_crt": str(self.crt), "pulp_server_key": str(self.key),
            "pulp_server_csr": str(self.dir / "pulp.csr"), "pulp_server_ip": "10.0.0.5",
            "pulp_server_hostname": "oim.lab.test", "pulp_server_ipv6": "",
            "cert_renewal_threshold_seconds": 3600, "cert_validity_days": 30,
            "pulp_private_key_permissions": "0600", "pulp_csr_permissions": "0600",
            "pulp_certificate_permissions": "0644", "pulp_legacy_ca_trust_files": [],
            "pulp_ca_trust_file": str(self.dir / "trust.crt"),
            "cert_subject_alt_names": ["IP:10.0.0.5", "DNS:pulp", "DNS:localhost",
                                       "DNS:oim.lab.test"],
        }
        messages = {"deploy_pulp_certificate_identity_stop_msg": yaml.safe_load(
            DEPLOY_VARS.read_text(encoding="utf-8"))["deploy_pulp_certificate_identity_stop_msg"]}
        (self.dir / "messages.yml").write_text(yaml.safe_dump(messages), encoding="utf-8")
        for name, task_file in (("generate", PREPARE_TLS), ("check", CHECK_TLS)):
            playbook = {
                "hosts": "localhost", "gather_facts": False,
                "vars": variables,
                "vars_files": [str(self.dir / "messages.yml")],
                "handlers": [{"name": "update pulp certificate trust",
                              "ansible.builtin.debug": {"msg": "trust"}}],
                "tasks": [{"ansible.builtin.include_tasks": str(task_file)}],
            }
            (self.dir / f"{name}.yml").write_text(yaml.safe_dump([playbook]), encoding="utf-8")

    def install_old(self):
        """Install the certificate that lacks the hostname and the IPv6 address."""
        shutil.copy(self.dir / "old.crt", self.crt)
        shutil.copy(self.dir / "old.key", self.key)

    def run_play(self, name, *extra):
        """Run one playbook and return the completed process."""
        return subprocess.run(
            [shutil.which("ansible-playbook"), str(self.dir / f"{name}.yml"), *extra],
            capture_output=True, text=True, check=False, cwd=self.dir,
            env=dict(os.environ, ANSIBLE_NOCOLOR="1", ANSIBLE_LOCALHOST_WARNING="False"))

    def untouched(self):
        """Assert that the installed files, backups and CSR are exactly as installed."""
        self.assertEqual(self.crt.read_bytes(), (self.dir / "old.crt").read_bytes())
        self.assertEqual(self.key.read_bytes(), (self.dir / "old.key").read_bytes())
        self.assertEqual(sorted(path.name for path in self.dir.glob("pulp.*.bak")), [])
        self.assertFalse((self.dir / "pulp.csr").exists())

    def stopped(self, result, *texts):
        """Assert the run stopped with the cleanup message naming the given texts."""
        out = " ".join((result.stdout + result.stderr).split())
        self.assertNotEqual(result.returncode, 0, out)
        for text in ("Pulp stopped before any change", "Run repo_manager cleanup",
                     "--tags cleanup", "Rerun repo_manager", *texts):
            self.assertIn(text, out)
        self.assertRegex(out, r"Current SHA-256: ([0-9A-F]{2}:){31}[0-9A-F]{2} ")

    def test_certificate_without_the_hostname_stops_before_any_change(self):
        """Verify a certificate without the hostname stops before any change."""
        self.install_old()
        result = self.run_play("generate")
        self.stopped(result, "DNS:oim.lab.test")
        self.untouched()

    def test_certificate_without_the_ipv6_identity_stops(self):
        """Verify a certificate without the declared IPv6 identity stops."""
        self.install_old()
        result = self.run_play("generate", "-e", "pulp_server_hostname=pulp",
                               "-e", "pulp_server_ipv6=fd00::150")
        self.stopped(result, "IP:fd00::150")
        self.untouched()

    def test_changed_endpoint_input_stops_and_names_the_input(self):
        """Verify a changed hostname stops and names the endpoint input."""
        self.install_old()
        result = self.run_play("generate", "-e", "pulp_server_hostname=pulp.site.example")
        self.stopped(result, "DNS:pulp.site.example", "pulp_server_hostname",
                     "restore the previous value")
        self.untouched()

    def test_changed_ipv4_address_stops(self):
        """Verify a changed IPv4 address stops instead of replacing the certificate."""
        self.install_old()
        result = self.run_play("generate", "-e", "pulp_server_hostname=pulp",
                               "-e", "pulp_server_ip=10.0.0.9")
        self.stopped(result, "IP:10.0.0.9")
        self.untouched()

    def test_the_read_only_check_stops_on_its_own(self):
        """Verify the preflight check alone stops without touching any file."""
        self.install_old()
        result = self.run_play("check")
        self.stopped(result, "DNS:oim.lab.test")
        self.untouched()

    def test_rerun_after_cleanup_generates_the_full_identity_set(self):
        """Verify the rerun after cleanup generates every identity and reports the fingerprint."""
        self.install_old()
        self.assertNotEqual(self.run_play("generate").returncode, 0)
        self.crt.unlink()
        self.key.unlink()
        identities = ["IP:10.0.0.5", "DNS:pulp", "DNS:localhost", "DNS:oim.lab.test",
                      "IP:fd00::150"]
        result = self.run_play("generate", "-e", json.dumps(
            {"pulp_server_ipv6": "fd00::150", "cert_subject_alt_names": identities}))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertRegex(result.stdout, r"New SHA-256: .*Fingerprint=")
        for check in (["-checkhost", "oim.lab.test"], ["-checkip", "10.0.0.5"],
                      ["-checkip", "fd00::150"]):
            self.assertEqual(subprocess.run(
                ["openssl", "x509", "-noout", "-in", str(self.crt), *check],
                capture_output=True, check=False).returncode, 0, check)
        self.assertEqual(sorted(path.name for path in self.dir.glob("pulp.*.bak")), [])

    def test_a_complete_certificate_is_kept(self):
        """Verify a certificate with every identity is kept and the run does not stop."""
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout",
             str(self.key), "-out", str(self.crt), "-days", "30", "-subj", "/CN=oim.lab.test",
             "-addext", "subjectAltName=IP:10.0.0.5,DNS:pulp,DNS:localhost,DNS:oim.lab.test",
             "-addext", "basicConstraints=critical,CA:TRUE",
             "-addext", "keyUsage=digitalSignature,keyEncipherment,keyCertSign",
             "-addext", "extendedKeyUsage=serverAuth"],
            check=True, capture_output=True)
        before = self.crt.read_bytes()
        result = self.run_play("generate")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.crt.read_bytes(), before)

    def test_an_expiring_certificate_is_replaced_without_a_backup(self):
        """Verify an expiring certificate is replaced, with a plan, a report and no backup."""
        self.install_old()
        result = self.run_play("generate", "-e", "cert_renewal_threshold_seconds=999999999")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PLAN: the installed Pulp TLS certificate will be replaced", result.stdout)
        self.assertIn("The existing Pulp TLS certificate was replaced", result.stdout)
        self.assertNotEqual(self.crt.read_bytes(), (self.dir / "old.crt").read_bytes())
        self.assertEqual(sorted(path.name for path in self.dir.glob("pulp.*.bak")), [])

    def test_unreadable_certificate_prints_unknown_fingerprint(self):
        """Verify a damaged certificate shows 'unknown' instead of an empty old fingerprint."""
        self.crt.write_text("not a certificate", encoding="utf-8")
        shutil.copy(self.dir / "old.key", self.key)
        result = self.run_play("generate")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Old SHA-256: unknown", result.stdout)


DEPLOY_HTTPS = RM_SRC / "roles" / "deploy_pulp" / "tasks" / "deploy_container_https.yml"
PODMAN_NETWORKS = {
    "no_subnet_no_flag": {"ipv6_enabled": False, "subnets": [{"subnet": "10.88.0.0/16"}]},
    "flag_only": {"ipv6_enabled": True, "subnets": [{"subnet": "10.88.0.0/16"}]},
    "subnet_present": {"ipv6_enabled": True, "subnets": [{"subnet": "10.88.0.0/16"},
                                                         {"subnet": "fd00:88::/64"}]},
    "subnet_without_flag": {"ipv6_enabled": False, "subnets": [{"subnet": "10.88.0.0/16"},
                                                               {"subnet": "fd00:99::/64"}]},
}


class TestHostnameFallbackFromEnvironment(unittest.TestCase):
    """The OIM canonical name when only omnia.env was sourced (FR-2.1, ER-MAIN-002).

    ER test cases TC-UT-002 (read_endpoint_config) and TC-UT-003 (pulp_endpoint_authority).
    The production task runs unchanged in a one-task playbook with a controlled environment.
    """

    TASK = "Resolve system hostname and IPv6 fallbacks from environment"

    @classmethod
    def setUpClass(cls):
        """Build the one-task playbook from the production task file."""
        if shutil.which("ansible-playbook") is None:
            raise unittest.SkipTest("ansible-playbook is required")
        tasks = yaml.safe_load(READ_ENDPOINT.read_text(encoding="utf-8"))
        task = next(item for item in tasks if item.get("name") == cls.TASK)
        cls.directory = Path(tempfile.mkdtemp())
        cls.playbook = cls.directory / "hostname.yml"
        cls.playbook.write_text(yaml.safe_dump([{
            "hosts": "localhost", "gather_facts": False,
            "tasks": [task, {"ansible.builtin.debug": {
                "msg": "HOST=[{{ _env_oim_hostname }}] IPV6=[{{ _env_admin_ipv6 }}]"}}],
        }]), encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        """Remove the temporary playbook."""
        shutil.rmtree(cls.directory, ignore_errors=True)

    def resolve(self, **environment):
        """Run the task with only *environment* set and return the printed values."""
        env = {"PATH": os.environ["PATH"], "HOME": str(self.directory),
               "ANSIBLE_LOCALHOST_WARNING": "False", **environment}
        result = subprocess.run(["ansible-playbook", str(self.playbook)], capture_output=True,
                                text=True, env=env, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout

    def test_the_exported_oim_name_wins(self):
        """SYSTEM_OIM_HOSTNAME is used as is when omnia.sh or omnia-cli exported it."""
        out = self.resolve(SYSTEM_OIM_HOSTNAME="pulp.omnia.test", SYSTEM_HOSTNAME="oim",
                           SYSTEM_DOMAIN_NAME="omnia.cluster")
        self.assertIn("HOST=[pulp.omnia.test]", out)

    def test_name_is_built_from_hostname_and_domain_without_the_export(self):
        """A run that only sourced omnia.env derives <hostname>.<domain>."""
        out = self.resolve(SYSTEM_HOSTNAME="omniacp", SYSTEM_DOMAIN_NAME="omnia.test")
        self.assertIn("HOST=[omniacp.omnia.test]", out)

    def test_a_hostname_without_a_domain_is_not_a_name(self):
        """Half a name is no name: the hostname stays empty so the precheck names the input."""
        self.assertIn("HOST=[]", self.resolve(SYSTEM_HOSTNAME="omniacp"))
        self.assertIn("HOST=[]", self.resolve(SYSTEM_DOMAIN_NAME="omnia.test"))

    def test_nothing_set_leaves_the_name_empty(self):
        """With no identity at all the name is empty and the IPv6 stays empty too."""
        self.assertIn("HOST=[] IPV6=[]", self.resolve())

    def test_the_admin_ipv6_is_read_from_the_environment(self):
        """The IPv6 fallback is unchanged."""
        self.assertIn("IPV6=[fd00::150]", self.resolve(SYSTEM_ADMIN_NIC_IPV6="fd00::150"))


@unittest.skipUnless(shutil.which("ansible-playbook"), "ansible-playbook required")
class TestPodmanIpv6Precheck(unittest.TestCase):
    """Run the real Podman IPv6 precheck block against a stubbed podman network."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        stub = self.dir / "podman"
        stub.write_text('#!/bin/sh\ncat "$PODMAN_STUB_JSON"\n', encoding="utf-8")
        stub.chmod(0o755)

    def precheck(self, network):
        """Return (failed, message) of the precheck for the given network state."""
        tasks = yaml.safe_load(DEPLOY_HTTPS.read_text(encoding="utf-8"))
        block = next(task for task in tasks
                     if task.get("name") == "Validate Podman default network has IPv6 subnet")
        (self.dir / "network.json").write_text(json.dumps([network]), encoding="utf-8")
        (self.dir / "extra.json").write_text(json.dumps({"pulp_server_ipv6": "fd00::150"}),
                                             encoding="utf-8")
        play = [{"hosts": "localhost", "gather_facts": False,
                 "vars_files": [str(RM_SRC / "roles" / "deploy_pulp" / "vars" / "main.yml")],
                 "tasks": [block]}]
        (self.dir / "play.yml").write_text(yaml.safe_dump(play), encoding="utf-8")
        env = dict(os.environ, PATH=f"{self.dir}:{os.environ['PATH']}",
                   PODMAN_STUB_JSON=str(self.dir / "network.json"),
                   ANSIBLE_STDOUT_CALLBACK="json", ANSIBLE_LOCALHOST_WARNING="False",
                   ANSIBLE_NOCOLOR="1")
        result = subprocess.run(
            [shutil.which("ansible-playbook"), "-i", "localhost,", "-c", "local",
             "-e", f"@{self.dir / 'extra.json'}", str(self.dir / "play.yml")],
            capture_output=True, text=True, check=False, cwd=self.dir, env=env)
        outcome = next(entry["hosts"]["localhost"]
                       for play_result in json.loads(result.stdout)["plays"]
                       for entry in play_result["tasks"]
                       if entry["task"]["name"] == "Fail if Podman network lacks IPv6 subnet")
        return outcome.get("failed", False), " ".join(outcome.get("msg", "").split())

    def test_no_subnet_and_no_flag_directs_the_operator_to_setup(self):
        """Verify no subnet and no flag directs the operator to setup."""
        failed, message = self.precheck(PODMAN_NETWORKS["no_subnet_no_flag"])
        self.assertTrue(failed)
        self.assertIn("does not have an IPv6 subnet", message)
        self.assertIn("Run setup (omnia.sh -s)", message)

    def test_flag_only_network_names_the_missing_subnet_and_the_repair(self):
        """Verify a flag-only network names the missing subnet and says to repair first."""
        failed, message = self.precheck(PODMAN_NETWORKS["flag_only"])
        self.assertTrue(failed)
        self.assertIn("ipv6_enabled set but no IPv6 subnet", message)
        self.assertIn("add an IPv6 subnet", message)
        self.assertIn("remove the flag-only IPv6 configuration", message)
        self.assertIn("Repair the network first", message)
        self.assertNotIn("Run setup (omnia.sh -s) to enable", message)

    def test_an_ipv6_subnet_passes_with_or_without_the_flag(self):
        """Verify an IPv6 subnet passes with or without the flag."""
        for name in ("subnet_present", "subnet_without_flag"):
            with self.subTest(name):
                failed, _ = self.precheck(PODMAN_NETWORKS[name])
                self.assertFalse(failed)


if __name__ == "__main__":
    unittest.main()
