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

"""Published repository URLs are verified after the endpoint form changes (ER-REPO-001 FR-2.1).

When a run moves repo_status.yml from one URL authority to another (for example from the
IPv4 address of an earlier release to the OIM hostname), every published repository URL
must answer HTTP 200 before the new file is written, without a re-sync.
"""

import http.server
import importlib.util
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
RM_SRC = REPO_ROOT / "src" / "repo_manager"
MODULE = RM_SRC / "plugins" / "modules" / "generate_local_repo_access.py"
OLD_BASE = "https://192.0.2.10:2225"
NEW_BASE = "https://omniacp.omnia.test:2225"
RPM_PATH = "/pulp/content/offline_repo/cluster/x86_64/rhel/10.0/rpms/x86_64_rhel_10.0_baseos/"
FILE_PATH = "/pulp/content/offline_repo/cluster/x86_64/rhel/10.0/tarball/helm/"


def load_module():
    """Import the status module with the repo_manager module_utils on the path."""
    # pylint: disable=import-outside-toplevel
    from ansible import module_utils
    extra = str(RM_SRC / "plugins" / "module_utils")
    if extra not in module_utils.__path__:
        module_utils.__path__.append(extra)
    spec = importlib.util.spec_from_file_location("generate_local_repo_access_url_ut", MODULE)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def status_document(base):
    """Return a repo_status.yml mapping whose URLs use the given base."""
    return {
        "overall_status": "success",
        "repo_manager": {"port": 2225, "hostname": "omniacp.omnia.test"},
        "repositories": {"10.0": {"x86_64": {"baseos": {"url": base + RPM_PATH, "priority": 1}}}},
        "file_repos": {"10.0": {"x86_64": {"tarball": {"helm": base + FILE_PATH}}}},
        "registries": {"private_registry": {"base_url": "https://registry.example.com"}},
        "base_urls": {"10.0": {"x86_64": {"tarball": base + "/pulp/content/x/"}}},
    }


class UrlFormTestCase(unittest.TestCase):
    """Build generators that write their status under a temporary directory."""

    @classmethod
    def setUpClass(cls):
        cls.module = load_module()

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.status = self.dir / "repo_status.yml"
        params = {
            "pulp_server_ip": "10.0.0.5", "pulp_server_hostname": "omniacp.omnia.test",
            "pulp_server_ipv6": "", "pulp_server_port": 2225, "cluster_os_type": "rhel",
            "cluster_os_version": "10.0", "architectures": ["x86_64"],
            "output_path": str(self.status), "pulp_cli_executable": "pulp",
            "local_repo_config_path": "", "repo_config": "partial",
            "overall_status": "success", "execution_contexts": [], "execution_results": [],
        }
        fake = mock.MagicMock()
        fake.params = params
        self.generator = self.module.LocalRepoAccessGenerator(fake)

    def write_previous(self, document):
        """Write the status file of an earlier run."""
        self.status.write_text(yaml.safe_dump(document), encoding="utf-8")


class TestUrlFormDetection(UrlFormTestCase):
    """Which URLs are published and when the endpoint form has changed."""

    def test_only_repository_and_file_repository_urls_are_published_urls(self):
        """Registries and the base URL prefixes are not repository URLs."""
        urls = self.module._published_urls(status_document(NEW_BASE))  # pylint: disable=protected-access
        self.assertEqual(urls, [NEW_BASE + RPM_PATH, NEW_BASE + FILE_PATH])

    def test_ip_to_hostname_is_a_form_change(self):
        """An earlier release published IPv4 URLs; the hostname URLs are a new form."""
        self.write_previous(status_document(OLD_BASE))
        urls = self.module._published_urls(status_document(NEW_BASE))  # pylint: disable=protected-access
        self.assertTrue(self.generator.url_form_changed(urls))

    def test_same_authority_is_not_a_form_change(self):
        """A rerun with the same endpoint does not verify again."""
        self.write_previous(status_document(NEW_BASE))
        urls = self.module._published_urls(status_document(NEW_BASE))  # pylint: disable=protected-access
        self.assertFalse(self.generator.url_form_changed(urls))

    def test_port_change_is_a_form_change(self):
        """The authority includes the port."""
        self.write_previous(status_document("https://omniacp.omnia.test:2226"))
        urls = self.module._published_urls(status_document(NEW_BASE))  # pylint: disable=protected-access
        self.assertTrue(self.generator.url_form_changed(urls))

    def test_no_previous_file_is_not_a_form_change(self):
        """A first run has nothing to compare with."""
        urls = self.module._published_urls(status_document(NEW_BASE))  # pylint: disable=protected-access
        self.assertFalse(self.generator.url_form_changed(urls))

    def test_unreadable_or_url_less_previous_file_is_not_a_form_change(self):
        """A damaged or failed earlier status cannot show an earlier form."""
        urls = self.module._published_urls(status_document(NEW_BASE))  # pylint: disable=protected-access
        self.status.write_text("repositories: [unterminated", encoding="utf-8")
        self.assertFalse(self.generator.url_form_changed(urls))
        self.write_previous({"overall_status": "failed", "repositories": {}})
        self.assertFalse(self.generator.url_form_changed(urls))


class TestUrlVerification(UrlFormTestCase):
    """Every URL is requested once and only HTTP 200 passes."""

    def test_all_urls_answering_200_pass(self):
        """No failure is reported and every URL is requested once."""
        urls = [NEW_BASE + RPM_PATH, NEW_BASE + FILE_PATH]
        with mock.patch.object(self.generator, "_fetch_status",
                               return_value=(200, "OK")) as fetch:
            self.assertEqual(self.generator.verify_published_urls(urls), [])
        self.assertEqual(sorted(call.args[0] for call in fetch.call_args_list), sorted(urls))

    def test_a_url_that_does_not_answer_200_is_reported_with_its_reason(self):
        """404 and connection errors both fail and name the URL."""
        urls = [NEW_BASE + RPM_PATH, NEW_BASE + FILE_PATH]
        answers = {urls[0]: (404, "Not Found"), urls[1]: (None, "connection refused")}
        with mock.patch.object(self.generator, "_fetch_status",
                               side_effect=lambda url: answers[url]):
            failures = self.generator.verify_published_urls(urls)
        self.assertEqual(sorted(failures), sorted(
            [(urls[0], 404, "Not Found"), (urls[1], None, "connection refused")]))
        message = self.generator.url_form_failure_message(urls, failures)
        for text in (urls[0], "404", urls[1], "no response", "2 of 2", "omniacp.omnia.test:2225",
                     "repo_status.yml was not updated", "re-sync"):
            self.assertIn(text, message)

    def test_the_failure_message_limits_the_listed_urls(self):
        """A long list names the first ones and counts the rest."""
        urls = [f"{NEW_BASE}/pulp/content/r{index}/" for index in range(14)]
        failures = [(url, 404, "Not Found") for url in urls]
        message = self.generator.url_form_failure_message(urls, failures)
        self.assertIn(urls[9], message)
        self.assertNotIn(urls[10], message)
        self.assertIn("and 4 more", message)


@unittest.skipUnless(shutil.which("openssl"), "openssl required")
class TestUrlFetchOverTls(UrlFormTestCase):
    """The request verifies the certificate of a real local HTTPS server."""

    def setUp(self):
        super().setUp()
        certs = self.dir / "certs"
        certs.mkdir()
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout",
             str(certs / "pulp_webserver.key"), "-out", str(certs / "pulp_webserver.crt"),
             "-days", "2", "-subj", "/CN=localhost", "-addext",
             "subjectAltName=DNS:localhost,IP:127.0.0.1"],
            check=True, capture_output=True)
        self.generator.certs_dir = str(certs)

        class Handler(http.server.BaseHTTPRequestHandler):
            """Answer 200 for /ok/ and 404 for anything else."""

            def do_GET(self):  # pylint: disable=invalid-name
                """Serve the two test paths."""
                self.send_response(200 if self.path == "/ok/" else 404)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_args):
                """Keep the test output quiet."""

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(certs / "pulp_webserver.crt"),
                                str(certs / "pulp_webserver.key"))
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def test_a_published_url_answers_200(self):
        """HTTP 200 over TLS with the hostname in the certificate."""
        status, _ = self.generator._fetch_status(f"https://localhost:{self.port}/ok/")  # pylint: disable=protected-access
        self.assertEqual(status, 200)

    def test_a_missing_url_answers_404(self):
        """The status code of a missing repository is returned."""
        status, _ = self.generator._fetch_status(f"https://localhost:{self.port}/missing/")  # pylint: disable=protected-access
        self.assertEqual(status, 404)

    def test_a_name_the_certificate_lacks_fails_verification(self):
        """The certificate must carry the name in the URL."""
        status, detail = self.generator._fetch_status(f"https://127.0.0.2:{self.port}/ok/")  # pylint: disable=protected-access
        self.assertIsNone(status)
        self.assertTrue(detail)

    def test_an_unreachable_port_is_reported_without_a_status(self):
        """A closed port gives a reason, not a status."""
        self.server.shutdown()
        self.server.server_close()
        status, detail = self.generator._fetch_status(f"https://localhost:{self.port}/ok/")  # pylint: disable=protected-access
        self.assertIsNone(status)
        self.assertTrue(detail)


class TestModuleFlow(UrlFormTestCase):
    """The module verifies before it writes, and only when the form changed."""

    CONTENT = yaml.safe_dump(status_document(NEW_BASE))

    def run_main(self, check_mode=False, fetch=(200, "OK"), generation_error=False):
        """Run main() with a fake AnsibleModule and return (exit, fail, write, fetch mocks)."""
        module = mock.MagicMock()
        module.params = {"output_path": str(self.status)}
        module.check_mode = check_mode
        module.exit_json.side_effect = SystemExit("exit")
        module.fail_json.side_effect = SystemExit("fail")
        generated = (self.CONTENT, 1, 1)
        with mock.patch.object(self.module, "AnsibleModule", return_value=module), \
                mock.patch.object(self.module, "LocalRepoAccessGenerator") as generator_class:
            generator = generator_class.return_value
            generator.missing_rpm_repositories = {}
            generator.generate_yaml_content.side_effect = (
                ValueError("live inspection failed") if generation_error else None)
            generator.generate_yaml_content.return_value = generated
            generator.generate_failed_yaml_content.return_value = (
                yaml.safe_dump({"overall_status": "failed"}), 0, 0)
            generator.url_form_changed.side_effect = (
                lambda urls: bool(urls) and self.module._url_authorities(urls)  # pylint: disable=protected-access
                != {"192.0.2.10:2225"})
            generator.verify_published_urls.return_value = (
                [] if fetch[0] == 200 else [(NEW_BASE + RPM_PATH, fetch[0], fetch[1])])
            generator.url_form_failure_message.return_value = "verification failed"
            try:
                self.module.main()
            except SystemExit:
                pass
        return module, generator

    def test_form_change_with_every_url_answering_writes_the_file(self):
        """Verified URLs are written and counted."""
        module, generator = self.run_main()
        generator.verify_published_urls.assert_called_once()
        generator.write_yaml.assert_called_once_with(self.CONTENT)
        module.fail_json.assert_not_called()
        result = module.exit_json.call_args.kwargs
        self.assertTrue(result["url_form_changed"])
        self.assertEqual(result["verified_urls"], 2)

    def test_a_failed_verification_fails_the_module_and_writes_nothing(self):
        """repo_status.yml is never written with an endpoint that failed verification."""
        module, generator = self.run_main(fetch=(404, "Not Found"))
        generator.write_yaml.assert_not_called()
        module.exit_json.assert_not_called()
        kwargs = module.fail_json.call_args.kwargs
        self.assertEqual(kwargs["msg"], "verification failed")
        self.assertEqual(kwargs["failed_urls"], [NEW_BASE + RPM_PATH])

    def test_check_mode_does_not_request_any_url(self):
        """Check mode writes nothing and makes no network request."""
        _, generator = self.run_main(check_mode=True)
        generator.url_form_changed.assert_not_called()
        generator.verify_published_urls.assert_not_called()
        generator.write_yaml.assert_not_called()

    def test_a_fail_closed_status_is_not_verified(self):
        """A status built after live inspection failed has no endpoint to verify."""
        _, generator = self.run_main(generation_error=True)
        generator.verify_published_urls.assert_not_called()
        generator.write_yaml.assert_called_once()


if __name__ == "__main__":
    unittest.main()
