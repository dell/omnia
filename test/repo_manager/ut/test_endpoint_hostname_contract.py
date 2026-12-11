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
    """FR-1.1 and FR-2.1 validation helper."""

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
        for value in ("fe80::1", "::1", "ff02::1", "::"):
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
    """FR-2.1 and FR-2.2 status generation."""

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
    """FR-2.1 and FR-3.1 task contracts."""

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

    def test_incomplete_certificate_is_regenerated(self):
        """Verify incomplete certificate is regenerated."""
        text = PREPARE_TLS.read_text()
        self.assertIn("_pulp_cert_missing_identities | length == 0", text)
        self.assertIn("Report Pulp certificate regeneration and trust impact", text)
        self.assertNotIn("existing certificate kept", text.lower())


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
    """FR-2.3 and FR-6.1 schema rules."""

    def test_rejected_ipv6_classes(self):
        """Verify rejected ipv6 classes."""
        for value in ("fe80::1", "fea0::1", "::1", "ff02::1", "::"):
            document = {"pulp_server_port": 2225, "pulp_server_ipv6": value}
            self.assertTrue(schema_errors(document), value)

    def test_accepted_ipv6_classes(self):
        """Verify accepted ipv6 classes."""
        for value in ("fd00::150", "2001:db8::1"):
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
    """FR-2.4 and FR-1.1 contracts."""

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


class TestCertificateTransitionPlan(unittest.TestCase):
    """ER-ORCH-013 FR-8.3: plan first, dated backup, restore on failure."""

    @classmethod
    def setUpClass(cls):
        cls.tasks = PREPARE_TLS.read_text(encoding="utf-8")

    def index(self, name):
        """Return the position of a task name in prepare_tls.yml."""
        return self.tasks.index(f"- name: {name}")

    def test_plan_is_printed_before_any_change(self):
        """The plan and the old fingerprint come before the backup and the regeneration."""
        plan = self.index("Print the certificate transition plan before any change")
        backup = self.index("Preserve the previous Pulp certificate and key as a dated backup")
        self.assertLess(plan, backup)
        self.assertLess(plan, self.index("Generate the Pulp TLS identity"))

    def test_plan_lists_holders_backup_and_new_identities(self):
        """The plan names the holder categories, the backup paths and the new identities."""
        start = self.index("Print the certificate transition plan before any change")
        plan = self.tasks[start:self.index(
            "Preserve the previous Pulp certificate and key as a dated backup")]
        for text in ("Orchestrator provisioned nodes", "built images", "aarch64 build host",
                     "Build Stream", "_pulp_cert_backup_crt", "_pulp_cert_backup_key",
                     "cert_subject_alt_names", "Old SHA-256"):
            self.assertIn(text, plan)

    def test_backup_precedes_regeneration_and_keeps_key_private(self):
        """The previous certificate and key are copied first; the key backup stays 0600."""
        start = self.index("Preserve the previous Pulp certificate and key as a dated backup")
        backup = self.tasks[start:self.index("Generate the Pulp TLS identity")]
        self.assertIn("pulp_private_key_permissions", backup)
        self.assertIn("no_log: true", backup)

    def test_failed_regeneration_restores_the_backup_and_stops(self):
        """A failure restores the old files and fails without advertising a hostname URL."""
        rescue = self.tasks[self.tasks.index("rescue:"):]
        self.assertIn("Restore the previous Pulp certificate and key", rescue)
        self.assertIn("No hostname URL was advertised", rescue)
        self.assertIn("previous repo_status.yml is left in place", rescue)

    def test_report_says_the_transition_needs_every_holder_refreshed(self):
        """The regeneration report names the backup and the incomplete-holder rule."""
        self.assertIn("complete only after every holder is refreshed", self.tasks)
        self.assertIn("Previous certificate and key are kept as", self.tasks)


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
class TestCertificateTransitionBehaviour(unittest.TestCase):
    """Run prepare_tls.yml against temporary certificates (plan, backup, rescue, retention)."""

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
        playbook = {
            "hosts": "localhost", "gather_facts": False,
            "vars": {
                "pulp_server_crt": str(self.crt), "pulp_server_key": str(self.key),
                "pulp_server_csr": str(self.dir / "pulp.csr"), "pulp_server_ip": "10.0.0.5",
                "pulp_server_hostname": "oim.lab.test", "pulp_server_ipv6": "",
                "cert_renewal_threshold_seconds": 3600, "cert_validity_days": 30,
                "pulp_private_key_permissions": "0600", "pulp_csr_permissions": "0600",
                "pulp_certificate_permissions": "0644", "pulp_legacy_ca_trust_files": [],
                "pulp_ca_trust_file": str(self.dir / "trust.crt"),
                "pulp_cert_backup_retention": 2,
                "cert_subject_alt_names": ["IP:10.0.0.5", "DNS:pulp", "DNS:localhost",
                                           "DNS:oim.lab.test"],
            },
            "handlers": [{"name": "update pulp certificate trust",
                          "ansible.builtin.debug": {"msg": "trust"}}],
            "tasks": [{"ansible.builtin.include_tasks": str(PREPARE_TLS)}],
        }
        (self.dir / "play.yml").write_text(yaml.safe_dump([playbook]), encoding="utf-8")

    def install_old(self, with_key=True):
        """Install the certificate that lacks the hostname."""
        shutil.copy(self.dir / "old.crt", self.crt)
        if with_key:
            shutil.copy(self.dir / "old.key", self.key)
        elif self.key.exists():
            self.key.unlink()

    def run_play(self, *extra):
        """Run the playbook and return the completed process."""
        return subprocess.run(
            [shutil.which("ansible-playbook"), str(self.dir / "play.yml"), *extra],
            capture_output=True, text=True, check=False, cwd=self.dir,
            env=dict(os.environ, ANSIBLE_NOCOLOR="1", ANSIBLE_LOCALHOST_WARNING="False"))

    def backups(self):
        """Return the dated backup files next to the live certificate."""
        return sorted(path.name for path in self.dir.glob("pulp.*.bak"))

    def test_missing_hostname_prints_plan_backs_up_and_regenerates(self):
        """The plan comes first, files are backed up and the new certificate has the name."""
        self.install_old()
        result = self.run_play()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertLess(result.stdout.index("PLAN:"), result.stdout.index("Preserve the previous"))
        self.assertIn("missing required identities: DNS:oim.lab.test", result.stdout)
        self.assertEqual(len(self.backups()), 2)
        san = subprocess.run(["openssl", "x509", "-in", str(self.crt), "-noout", "-ext",
                              "subjectAltName"], capture_output=True, text=True, check=True)
        self.assertIn("DNS:oim.lab.test", san.stdout)
        self.assertEqual(self.run_play().returncode, 0)
        self.assertNotIn("PLAN:", self.run_play().stdout)

    def test_failed_regeneration_restores_the_previous_files(self):
        """A failure after the key is rewritten restores the old certificate and key."""
        self.install_old()
        before = (self.crt.read_bytes(), self.key.read_bytes())
        result = self.run_play("-e", "cert_validity_days=bad")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("restored from", result.stdout)
        self.assertIn("No hostname URL was advertised", result.stdout)
        self.assertEqual((self.crt.read_bytes(), self.key.read_bytes()), before)

    def test_missing_key_writes_no_backup_and_reports_it(self):
        """A certificate without its key has nothing to back up; the plan and report say so."""
        self.install_old(with_key=False)
        result = self.run_play()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.backups(), [])
        self.assertIn("no backup can be written", result.stdout)
        self.assertIn("No backup was written", result.stdout)
        self.assertNotIn("kept as", result.stdout)

    def test_failure_without_a_backup_does_not_claim_a_restore(self):
        """The failure message does not say the files were restored when no backup existed."""
        self.install_old(with_key=False)
        result = self.run_play("-e", "cert_validity_days=bad")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("restored from", result.stdout)
        self.assertIn("nothing was restored", result.stdout)

    def test_unreadable_certificate_prints_unknown_fingerprint(self):
        """A damaged certificate shows 'unknown' instead of an empty old fingerprint."""
        self.crt.write_text("not a certificate", encoding="utf-8")
        shutil.copy(self.dir / "old.key", self.key)
        result = self.run_play()
        self.assertIn("Old SHA-256: unknown", result.stdout)

    def test_only_the_newest_backups_are_kept(self):
        """Older dated backups beyond the retention limit are removed with their keys."""
        for _ in range(4):
            self.install_old()
            self.assertEqual(self.run_play().returncode, 0)
            time.sleep(1.1)
        self.assertEqual(len(self.backups()), 4)


DEPLOY_HTTPS = RM_SRC / "roles" / "deploy_pulp" / "tasks" / "deploy_container_https.yml"
PODMAN_NETWORKS = {
    "no_subnet_no_flag": {"ipv6_enabled": False, "subnets": [{"subnet": "10.88.0.0/16"}]},
    "flag_only": {"ipv6_enabled": True, "subnets": [{"subnet": "10.88.0.0/16"}]},
    "subnet_present": {"ipv6_enabled": True, "subnets": [{"subnet": "10.88.0.0/16"},
                                                         {"subnet": "fd00:88::/64"}]},
    "subnet_without_flag": {"ipv6_enabled": False, "subnets": [{"subnet": "10.88.0.0/16"},
                                                               {"subnet": "fd00:99::/64"}]},
}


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
