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
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[3]
RM_SRC = REPO_ROOT / "src" / "repo_manager"
VALIDATE = RM_SRC / "roles" / "pulp_validation" / "files" / "validate_endpoint.py"
MODULE = RM_SRC / "plugins" / "modules" / "generate_local_repo_access.py"
PREPARE_TLS = RM_SRC / "roles" / "deploy_pulp" / "tasks" / "prepare_tls.yml"
READ_ENDPOINT = RM_SRC / "roles" / "pulp_validation" / "tasks" / "read_endpoint_config.yml"
VALID_ACCEPTED = "global unicast or unique-local"


def run_validate(*extra, hostname="localhost", ipv4="127.0.0.1"):
    """Run validate_endpoint.py and return (returncode, stdout)."""
    cmd = [sys.executable, str(VALIDATE), "--hostname", hostname, "--ipv4", ipv4, *extra]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return result.returncode, result.stdout.strip()


class TestValidateEndpoint(unittest.TestCase):
    """FR-1.1 and FR-2.1 validation helper."""

    def test_hostname_resolving_to_declared_ipv4_passes(self):
        self.assertEqual(run_validate(), (0, "ok"))

    def test_hostname_not_resolving_to_declared_address_fails_naming_all_values(self):
        code, out = run_validate(ipv4="10.0.0.9")
        self.assertEqual(code, 1)
        for text in ("localhost", "10.0.0.9", "Resolved", "Expected"):
            self.assertIn(text, out)

    def test_ipv6_not_resolved_by_hostname_fails(self):
        code, out = run_validate("--ipv6", "fd00::150", "--local-ipv6", json.dumps(["fd00::150"]))
        self.assertEqual(code, 1)
        self.assertIn("fd00::150", out)

    def test_rejected_ipv6_classes_name_field_and_accepted_classes(self):
        for value in ("fe80::1", "::1", "ff02::1", "::"):
            code, out = run_validate("--ipv6", value)
            self.assertEqual(code, 1, value)
            self.assertIn("pulp_server_ipv6", out)
            self.assertIn(VALID_ACCEPTED, out)

    def test_invalid_ipv6_is_rejected(self):
        code, out = run_validate("--ipv6", "not-an-address")
        self.assertEqual(code, 1)
        self.assertIn("not a valid IPv6", out)

    def test_ipv6_not_assigned_to_host_is_rejected(self):
        code, out = run_validate("--ipv6", "fd00::150", "--local-ipv6", json.dumps(["fd00::151"]))
        self.assertEqual(code, 1)
        self.assertIn("not assigned to this host", out)
        self.assertIn("fd00::151", out)

    def test_local_ipv6_check_skipped_when_facts_unavailable(self):
        code, out = run_validate("--ipv6", "fd00::150", "--local-ipv6", "null")
        self.assertEqual(code, 1)
        self.assertNotIn("not assigned", out)


def load_module():
    """Import the status module with the repo_manager module_utils on the path."""
    # pylint: disable=import-outside-toplevel
    import ansible.module_utils as module_utils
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
        gen = make_generator(self.module, "omniacp.omnia.test", "fd00::150")
        self.assertEqual(gen.base_url, "https://omniacp.omnia.test:2225")

    def test_endpoint_fields_published(self):
        gen = make_generator(self.module, "omniacp.omnia.test", "fd00::150")
        data = gen._build_status_data("success", {"10.2": "success"}, {})  # pylint: disable=protected-access
        endpoint = data["repo_manager"]
        self.assertEqual(endpoint["hostname"], "omniacp.omnia.test")
        self.assertEqual(endpoint["ipv6"], "fd00::150")
        self.assertEqual(endpoint["port"], 2225)
        self.assertIn("certificates", endpoint)

    def test_ipv6_empty_when_absent(self):
        gen = make_generator(self.module, "omniacp.omnia.test", "")
        data = gen._build_status_data("success", {}, {})  # pylint: disable=protected-access
        self.assertEqual(data["repo_manager"]["ipv6"], "")

    def test_authority_param_removed(self):
        self.assertNotIn("'pulp_endpoint_authority': {", MODULE.read_text())


class TestPlaybookContracts(unittest.TestCase):
    """FR-2.1 and FR-3.1 task contracts."""

    def test_ipv4_ownership_check_is_unconditional(self):
        text = READ_ENDPOINT.read_text()
        block = text.split("Validate Pulp endpoint IP belongs to this host")[1].split("- name:")[0]
        self.assertNotIn("pulp_server_hostname", block)

    def test_hostname_is_mandatory_and_authority(self):
        text = READ_ENDPOINT.read_text()
        self.assertIn("Require a Pulp endpoint hostname", text)
        self.assertIn('pulp_endpoint_authority: "{{ pulp_server_hostname }}"', text)

    def test_no_ipv4_authority_fallback_in_tls_or_resolution(self):
        text = PREPARE_TLS.read_text()
        self.assertNotIn("pulp_endpoint_authority", text)
        self.assertNotIn("_pulp_cert_has_hostname_san", text)
        self.assertFalse((RM_SRC / "roles" / "pulp_validation" / "tasks"
                          / "resolve_cert_aware_authority.yml").exists())

    def test_incomplete_certificate_is_regenerated(self):
        text = PREPARE_TLS.read_text()
        self.assertIn("_pulp_cert_missing_identities | length == 0", text)
        self.assertIn("Report Pulp certificate regeneration and trust impact", text)
        self.assertNotIn("existing certificate kept", text.lower())


if __name__ == "__main__":
    unittest.main()
