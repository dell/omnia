#!/usr/bin/env python3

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

"""Tests for the main-domain cluster root CA (--setup-pki).

The real playbooks run in a temporary OMNIA_DATA_PATH with a fake
update-ca-trust, so the system trust store is never touched.
"""

import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[3]
OMNIA_SH = REPO_ROOT / "src" / "main" / "omnia.sh"
COMPLETION = REPO_ROOT / "src" / "main" / "omnia-bash-completion"
PKI_DIR = REPO_ROOT / "src" / "main" / "pki"

HAVE_TOOLS = bool(shutil.which("ansible-playbook") and shutil.which("openssl"))


def _has_crypto_collection():
    if not shutil.which("ansible-galaxy"):
        return False
    out = subprocess.run(["ansible-galaxy", "collection", "list", "community.crypto"],
                         check=False, capture_output=True, text=True)
    return "community.crypto" in out.stdout


class OmniaShPkiWiringTest(unittest.TestCase):
    """omnia.sh wiring: help, completion, failure propagation, cleanup."""

    def test_help_lists_setup_pki_and_the_external_scope(self):
        out = subprocess.run(["/usr/bin/bash", str(OMNIA_SH), "--help"], check=False,
                             capture_output=True, text=True).stdout
        self.assertIn("CLUSTER PKI COMMANDS", out)
        self.assertIn("--setup-pki", out)
        self.assertIn("External systems", out)

    def test_external_csr_signing_is_not_offered(self):
        """The OIM is not a CA for external systems: no CSR signing anywhere."""
        out = subprocess.run(["/usr/bin/bash", str(OMNIA_SH), "--help"], check=False,
                             capture_output=True, text=True).stdout
        self.assertNotIn("--sign-csr", out)
        self.assertNotIn("--sign-csr", COMPLETION.read_text(encoding="utf-8"))
        self.assertFalse((PKI_DIR / "sign_csr.yml").exists())
        rejected = subprocess.run(["/usr/bin/bash", str(OMNIA_SH), "--sign-csr", "x"],
                                  check=False, capture_output=True, text=True)
        self.assertNotEqual(rejected.returncode, 0)

    def test_completion_offers_pki_commands(self):
        self.assertIn("--setup-pki", COMPLETION.read_text(encoding="utf-8"))

    def _run_setup_with_pki_rc(self, pki_rc):
        script = (
            f'source "{OMNIA_SH}"; '
            'setup_venv(){ :; }; init_domains(){ :; }; copy_catalog(){ :; }; load_env(){ :; }; '
            f'setup_pki(){{ return {pki_rc}; }}; '
            'main -s --skip-catalog --skip-omnia-cli; echo "main_rc=$?"'
        )
        return subprocess.run(["/usr/bin/bash", "-c", script], check=False,
                              capture_output=True, text=True, timeout=60)

    def test_setup_stops_when_pki_setup_fails(self):
        result = self._run_setup_with_pki_rc(3)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("main_rc=0", result.stdout)

    def test_setup_continues_when_pki_setup_succeeds(self):
        result = self._run_setup_with_pki_rc(0)
        self.assertIn("main_rc=0", result.stdout + result.stderr)

    def test_full_cleanup_removes_the_trust_anchor(self):
        text = OMNIA_SH.read_text(encoding="utf-8")
        self.assertIn("/etc/pki/ca-trust/source/anchors/omnia-cluster-ca.crt", text)
        self.assertIn("update-ca-trust extract", text)


@unittest.skipUnless(HAVE_TOOLS and _has_crypto_collection(),
                     "ansible-playbook, openssl and community.crypto are required")
class ClusterPkiPlaybookTest(unittest.TestCase):
    """Run cluster_ca.yml against a temporary data path."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.data = self.tmp / "data"
        self.anchor = self.tmp / "anchor.crt"
        fake_bin = self.tmp / "bin"
        fake_bin.mkdir()
        fake = fake_bin / "update-ca-trust"
        fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake.chmod(0o755)
        self.env = dict(os.environ)
        self.env.update({
            "OMNIA_DATA_PATH": str(self.data),
            "ANSIBLE_CONFIG": str(PKI_DIR / "ansible.cfg"),
            "ANSIBLE_LOG_PATH": str(self.tmp / "pki.log"),
            "PATH": f"{fake_bin}:{os.environ['PATH']}",
        })
        self.ca_dir = self.data / "pki" / "ca"
        self.root_crt = self.ca_dir / "cluster-root-ca.crt"
        self.root_key = self.ca_dir / "cluster-root-ca.key"

    def _play(self, playbook, *extra):
        return subprocess.run(
            ["ansible-playbook", playbook, "-e", f"cluster_ca_trust_anchor={self.anchor}", *extra],
            cwd=PKI_DIR, env=self.env, check=False, capture_output=True, text=True, timeout=240)

    def _setup_root(self):
        result = self._play("cluster_ca.yml")
        self.assertEqual(result.returncode, 0, result.stdout[-2000:])

    @staticmethod
    def _openssl(*args):
        return subprocess.run(["openssl", *args], check=False, capture_output=True, text=True)

    def _fingerprint(self):
        return self._openssl("x509", "-in", str(self.root_crt), "-noout", "-fingerprint",
                             "-sha256").stdout.strip()

    def test_root_ca_is_created_with_secure_permissions(self):
        self._setup_root()
        self.assertTrue(self.root_crt.is_file() and self.root_key.is_file())
        self.assertEqual(stat.S_IMODE(self.root_key.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.ca_dir.stat().st_mode), 0o700)
        info = self._openssl("x509", "-in", str(self.root_crt), "-noout", "-text").stdout
        self.assertIn("CA:TRUE", info)
        self.assertIn("Omnia Cluster Root CA", info)
        self.assertTrue(self.anchor.is_file())

    def test_root_ca_is_reused_not_regenerated(self):
        self._setup_root()
        first = self._fingerprint()
        self._setup_root()
        self.assertEqual(first, self._fingerprint())

    def test_root_ca_is_recreated_after_removal(self):
        self._setup_root()
        first = self._fingerprint()
        shutil.rmtree(self.data / "pki")
        self._setup_root()
        self.assertNotEqual(first, self._fingerprint())


if __name__ == "__main__":
    unittest.main()
