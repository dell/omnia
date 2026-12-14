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

"""The Pulp certificate identity check runs in the precheck stage (ER-REPO-001 FR-3.1 rule 2).

An installed certificate that lacks a required identity must stop a deploying run before
credential collection, the firewall and SELinux changes, directories and secrets. The
precheck play runs first, so the check lives in the precheck_environment role.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
RM_SRC = REPO_ROOT / "src" / "repo_manager"
PLAYBOOKS = RM_SRC / "playbooks"
ROLE = RM_SRC / "roles" / "precheck_environment"
MAIN_TASKS = ROLE / "tasks" / "main.yml"
CHECK_TASKS = ROLE / "tasks" / "check_pulp_certificate.yml"
ROLE_VARS = ROLE / "vars" / "main.yml"
TAGS_VAR = "precheck_environment_pulp_certificate_tags"


class TestPrecheckStageContract(unittest.TestCase):
    """Static contract of the precheck wiring."""

    @classmethod
    def setUpClass(cls):
        cls.main = yaml.safe_load(MAIN_TASKS.read_text(encoding="utf-8"))
        cls.check = yaml.safe_load(CHECK_TASKS.read_text(encoding="utf-8"))
        cls.vars = yaml.safe_load(ROLE_VARS.read_text(encoding="utf-8"))
        cls.plays = yaml.safe_load((PLAYBOOKS / "repo_manager.yml").read_text(encoding="utf-8"))

    def test_precheck_play_runs_before_credentials_and_deploy(self):
        """The play that runs precheck_environment comes before the deploy playbook."""
        names = [play.get("name") for play in self.plays]
        precheck = names.index("Repo Manager Orchestrator - Precheck")
        deploy = names.index("Prepare credentials and deploy Pulp server")
        self.assertLess(precheck, deploy)
        roles = self.plays[precheck]["roles"]
        self.assertEqual([role["role"] for role in roles], ["precheck_environment"])

    def test_check_resolves_the_endpoint_then_reads_the_certificate(self):
        """Endpoint input, endpoint configuration and the identity check, in that order."""
        calls = [(task["ansible.builtin.include_role"]["name"],
                  task["ansible.builtin.include_role"].get("tasks_from"))
                 for task in self.check]
        self.assertEqual(calls, [("validate_input", None),
                                 ("pulp_validation", "read_endpoint_config.yml"),
                                 ("deploy_pulp", "check_tls_identity.yml")])
        self.assertEqual(self.check[0]["vars"], {"omnia_run_tags": ["endpoint"]})

    def test_check_is_included_from_the_role_with_the_tag_condition(self):
        """The role includes the check only for the runs that deploy Pulp."""
        include = next(task for task in self.main
                       if task.get("ansible.builtin.include_tasks") == "check_pulp_certificate.yml")
        self.assertIn(TAGS_VAR, include["when"])
        self.assertEqual(self.vars[TAGS_VAR], ["all", "precheck", "prepare", "deploy"])

    def test_check_runs_before_the_rest_of_the_precheck_tasks(self):
        """It is the first change-free gate, before the upstream dependency checks."""
        names = [task.get("name") for task in self.main]
        self.assertLess(
            names.index("Check the installed Pulp TLS certificate before anything is changed"),
            names.index("Check if repo_manager has upstream dependencies"))

    def test_tag_condition_selects_only_deploying_runs(self):
        """The run tags decide: default, precheck, prepare and deploy check; the rest do not."""
        # pylint: disable=import-outside-toplevel
        from ansible.parsing.dataloader import DataLoader
        from ansible.template import Templar
        try:
            from ansible.template import trust_as_template
        except ImportError:  # ansible-core before 2.19 renders every string
            def trust_as_template(text):
                """Return the text unchanged."""
                return text
        include = next(task for task in self.main
                       if task.get("ansible.builtin.include_tasks") == "check_pulp_certificate.yml")
        expected = {("all",): True, ("precheck",): True, ("prepare",): True, ("deploy",): True,
                    ("prepare", "download"): True, ("download",): False, ("status",): False,
                    ("cleanup_repos",): False, ("catalog_validate",): False}
        for tags, runs in expected.items():
            with self.subTest(tags=tags):
                templar = Templar(loader=DataLoader(), variables={
                    "ansible_run_tags": list(tags), TAGS_VAR: self.vars[TAGS_VAR]})
                rendered = templar.template(
                    trust_as_template("{{ " + include["when"].strip() + " }}"))
                self.assertEqual(str(rendered), str(runs))


def _admin_ipv4():
    """Return an IPv4 address of this host, or an empty string."""
    result = subprocess.run(["hostname", "-I"], capture_output=True, text=True, check=False)
    return next((item for item in result.stdout.split() if "." in item), "")


@unittest.skipUnless(shutil.which("ansible-playbook") and shutil.which("openssl")
                     and _admin_ipv4(), "ansible-playbook, openssl and an IPv4 address required")
class TestPrecheckStageBehaviour(unittest.TestCase):
    """Run the real repo_manager.yml against a temporary OMNIA_DATA_PATH."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        data = self.dir / "data"
        self.certs = data / "repo_manager" / "pulp_config" / "settings" / "certs"
        input_dir = data / "repo_manager" / "input" / "p"
        for path in (self.certs, input_dir, data / "catalog"):
            path.mkdir(parents=True)
        (data / "catalog" / "catalog_rhel.json").write_text("{}", encoding="utf-8")
        (input_dir / "repo_manager_endpoint_config.yml").write_text(
            'pulp_server_port: 2225\npulp_server_hostname: "localhost"\n'
            'pulp_server_ipv4: "127.0.0.1"\n', encoding="utf-8")
        shutil.copy(RM_SRC / "input" / "repo_manager_config.yml", input_dir)
        self.data = data
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith(("SYSTEM_", "OMNIA_", "REPO_MANAGER", "CATALOG_",
                                           "ANSIBLE_"))}
        self.env.update({
            "OMNIA_DATA_PATH": str(data), "OMNIA_PROJECT_NAME": "p",
            "SYSTEM_ADMIN_NIC_IPV4": _admin_ipv4(), "SYSTEM_ADMIN_NIC_IPV6": "",
            "SYSTEM_OIM_HOSTNAME": "localhost", "SYSTEM_HOSTNAME": "oimtest",
            "CATALOG_FILE_PATH": str(data / "catalog" / "catalog_rhel.json"),
            "ANSIBLE_LOG_PATH": str(self.dir / "ansible.log"), "ANSIBLE_NOCOLOR": "1",
        })

    def install_certificate(self, san):
        """Install a long-lived certificate with the given subjectAltName."""
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout",
             str(self.certs / "pulp_webserver.key"), "-out",
             str(self.certs / "pulp_webserver.crt"), "-days", "3650", "-subj", "/CN=10.0.0.5",
             "-addext", f"subjectAltName={san}",
             "-addext", "basicConstraints=critical,CA:TRUE",
             "-addext", "keyUsage=digitalSignature,keyEncipherment,keyCertSign",
             "-addext", "extendedKeyUsage=serverAuth"],
            check=True, capture_output=True)

    def run_playbook(self, tags):
        """Run repo_manager.yml with the tags and return the combined output."""
        result = subprocess.run(
            [shutil.which("ansible-playbook"), "repo_manager.yml", "--tags", tags],
            capture_output=True, text=True, check=False, cwd=PLAYBOOKS, env=self.env,
            timeout=240)
        return result.returncode, result.stdout + result.stderr

    def test_prepare_stops_in_the_precheck_stage_before_anything_changes(self):
        """A certificate without the hostname stops a deploying run in the precheck play."""
        self.install_certificate("IP:127.0.0.1,DNS:pulp,DNS:localhost2")
        code, out = self.run_playbook("prepare")
        self.assertNotEqual(code, 0, out)
        self.assertIn("Pulp stopped before any change", out)
        self.assertIn("Missing identities:  DNS:localhost", out)
        self.assertIn("./omnia.sh --run repo_manager --tags cleanup", out)
        self.assertNotIn("collect_repo_credentials", out)
        self.assertNotIn("TASK [common", out)
        self.assertNotIn("Create Pulp runtime directories", out)
        self.assertEqual(sorted(path.name for path in (self.data / "repo_manager" / "input" / "p"
                                                       ).glob("*credential*")), [])

    def test_precheck_without_a_certificate_does_not_stop(self):
        """A fresh OIM has no certificate, so the check passes and the run goes on."""
        _, out = self.run_playbook("precheck")
        self.assertIn("Stop when an installed certificate lacks a required identity", out)
        self.assertNotIn("Pulp stopped before any change", out)

    def test_a_complete_certificate_does_not_stop(self):
        """A certificate with every identity passes the precheck check."""
        self.install_certificate("IP:127.0.0.1,DNS:pulp,DNS:localhost")
        _, out = self.run_playbook("precheck")
        self.assertNotIn("Pulp stopped before any change", out)


if __name__ == "__main__":
    unittest.main()
