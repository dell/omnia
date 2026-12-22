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

# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-CERT-001.1, CG-CERT-001.4, CG-CRYPTO-001.8, CG-INPUT-001.5
# ****

# pylint: disable=redefined-outer-name

"""Regression tests for Build Stream TLS verification (GH-1985, CWE-295).

Guards that no Build Stream code disables certificate verification, that
every hosted GitLab call verifies against the hosted GitLab CA, and that the
hosted GitLab and BSM certificates carry server-only usage flags and verify
under strict X.509 checks.
"""

import importlib.util
import re
import shlex
import shutil
import socket
import ssl
import subprocess  # nosec B404 - runs openssl with fixed arguments
import threading
from pathlib import Path
from unittest import mock

import jinja2
import pytest
import yaml

pytestmark = pytest.mark.unit

ROOT = Path(__file__).parents[5]
BS = ROOT / "src" / "build_stream"
HOSTED = BS / "roles" / "hosted_gitlab"
UPLOAD = BS / "roles" / "pxe_buildstream_manager"
BSM = BS / "roles" / "deploy_bsm"
SYNC_PLAYBOOK = BS / "playbooks" / "build" / "sync_gitlab_files.yml"
WATCHER = BS / "app" / "playbook-watcher" / "cadence_manager.py"
CONTAINERFILE = BS / "containers" / "omnia_build_stream" / "Containerfile"
CI_TEMPLATES = sorted((HOSTED / "files").glob(".gitlab-ci*.yml"))
GITLAB_CLIENT = BS / "plugins" / "module_utils" / "external_gitlab" / "gitlab_client.py"
TOKEN_HEADERS = re.compile(r"PRIVATE-TOKEN|Authorization|_egl_headers|_ecl_headers")

HOST_IP = "127.0.0.1"
OIM_CA_SUFFIX = "/build_stream/ssl/gitlab_ca.crt"

# Forms that disable TLS certificate or host verification.
INSECURE_FORMS = (
    re.compile(r"validate_certs:\s*(false|no|False)\b"),
    re.compile(r"verify\s*=\s*False\b"),
    re.compile(r"\bcurl\b[^\n]*\s(--insecure|-[a-zA-Z]*k[a-zA-Z]*)\b"),
    re.compile(r"nosec\s+B501"),
    re.compile(r"GIT_SSL_NO_VERIFY|sslVerify\s*[=:]\s*false", re.IGNORECASE),
    re.compile(r"gitlab_upload_validate_certs"),
)
SCANNED_SUFFIXES = {".yml", ".yaml", ".j2", ".py", ".sh", ""}

STRICT_X509 = ssl.VERIFY_X509_STRICT

needs_openssl = pytest.mark.skipif(
    shutil.which("openssl") is None, reason="openssl is required"
)


def _text(path):
    return Path(path).read_text(encoding="utf-8")


def _logical_lines(text):
    """Yield (line number, line) with backslash continuations joined into one line."""
    start, parts = None, []
    for number, line in enumerate(text.splitlines(), 1):
        start = start or number
        if line.rstrip().endswith("\\"):
            parts.append(line.rstrip()[:-1])
            continue
        parts.append(line)
        yield start, " ".join(part.strip() for part in parts)
        start, parts = None, []
    if parts:
        yield start, " ".join(part.strip() for part in parts)


def _shell_commands(text, word):
    """Return every shell command that starts with ``word``, up to its unquoted end.

    Follows backslash continuations and newlines inside quotes, so a curl call
    with a multi-line JSON body is read as one command.
    """
    commands = []
    for match in re.finditer(rf"(?<![\w-]){re.escape(word)}\s", text):
        line_start = text.rfind("\n", 0, match.start()) + 1
        prefix = text[line_start:match.start()].strip()
        if prefix.startswith("#") or "echo" in prefix or "command -v" in prefix:
            continue
        quote, depth, pos = None, 0, match.start()
        while pos < len(text):
            char = text[pos]
            if char == "\\" and quote != "'":
                pos += 2
                continue
            if quote:
                quote = None if char == quote else quote
            elif char in "\"'":
                quote = char
            elif char == "(":
                depth += 1
            elif char == ")":
                if depth == 0:
                    break
                depth -= 1
            elif char == "\n":
                break
            pos += 1
        commands.append((text.count("\n", 0, match.start()) + 1, text[match.start():pos]))
    return commands


def _uri_tasks(items):
    """Yield every ansible.builtin.uri task, including nested blocks and plays."""
    for item in items or []:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("ansible.builtin.uri"), dict):
            yield item
        for key in ("tasks", "block", "rescue", "always"):
            yield from _uri_tasks(item.get(key))


def _task(path, name):
    def walk(items):
        for item in items or []:
            if item.get("name") == name:
                return item
            for key in ("block", "rescue", "always"):
                found = walk(item.get(key))
                if found:
                    return found
        return None

    found = walk(yaml.safe_load(_text(path)))
    assert found, f"task {name!r} not found in {path}"
    return found


def _render(template, **context):
    env = jinja2.Environment(undefined=jinja2.StrictUndefined)
    env.filters["quote"] = lambda value: shlex.quote(str(value))
    env.filters["regex_escape"] = re.escape
    env.filters["regex_search"] = lambda value, pattern: re.search(pattern, value)
    return env.from_string(template).render(**context)


def _run(command):
    return subprocess.run(  # nosec B603 - fixed openssl argv
        command, check=True, capture_output=True, text=True, timeout=120
    )


def _extensions(cert):
    return _run(
        ["openssl", "x509", "-noout", "-ext",
         "basicConstraints,keyUsage,extendedKeyUsage,subjectAltName", "-in", str(cert)]
    ).stdout


def _handshake(cert_and_key, cafile, server_name):
    """Serve a (cert, key) pair once and connect with strict verification against ``cafile``."""
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.load_cert_chain(*cert_and_key)
    listener = socket.create_server((HOST_IP, 0))
    port = listener.getsockname()[1]

    def serve():
        conn, _ = listener.accept()
        try:
            with server_ctx.wrap_socket(conn, server_side=True):
                pass
        except (ssl.SSLError, OSError):
            pass

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    client_ctx = ssl.create_default_context(cafile=str(cafile))
    client_ctx.verify_flags = client_ctx.verify_flags | STRICT_X509
    try:
        with socket.create_connection((HOST_IP, port), timeout=10) as sock:
            with client_ctx.wrap_socket(sock, server_hostname=server_name) as tls:
                return tls.version()
    finally:
        thread.join(timeout=10)
        listener.close()


class TestNoInsecureTls:
    """AC: src/build_stream contains no form that turns verification off."""

    def test_no_insecure_tls_form_in_build_stream(self):
        """GIVEN src/build_stream WHEN scanned THEN no insecure TLS form is found."""
        findings = []
        for path in sorted(BS.rglob("*")):
            if not path.is_file() or path.suffix not in SCANNED_SUFFIXES:
                continue
            if "__pycache__" in path.parts:
                continue
            for number, line in _logical_lines(_text(path)):
                if any(form.search(line) for form in INSECURE_FORMS):
                    findings.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()[:160]}")
        assert not findings, "Insecure TLS settings found:\n" + "\n".join(findings)

    def test_guard_reads_continued_commands(self):
        """GIVEN a curl -k on a continuation line THEN the guard still reports it."""
        text = 'X=$(curl -s -o out \\\n  -k "https://x")\n'
        assert any(form.search(line) for _, line in _logical_lines(text) for form in INSECURE_FORMS)

    def test_token_bearing_calls_never_follow_redirects(self):
        """GIVEN any uri call that sends a GitLab token THEN redirects are not followed."""
        missing = []
        for path in sorted(BS.rglob("*.yml")):
            data = yaml.safe_load(_text(path))
            for task in _uri_tasks(data if isinstance(data, list) else []):
                uri = task["ansible.builtin.uri"]
                if TOKEN_HEADERS.search(str(uri.get("headers", ""))) and \
                        uri.get("follow_redirects") != "none":
                    missing.append(f"{path.relative_to(ROOT)}: {task.get('name')}")
        assert not missing, "Token-bearing calls that follow redirects:\n" + "\n".join(missing)

    def test_gitlab_client_does_not_follow_redirects(self):
        """GIVEN the external GitLab client THEN open_url verifies and never follows a redirect."""
        pytest.importorskip("ansible.module_utils.urls")
        spec = importlib.util.spec_from_file_location("bs_gitlab_client", GITLAB_CLIENT)
        client_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(client_module)
        response = mock.Mock(getcode=mock.Mock(return_value=200),
                             read=mock.Mock(return_value=b"{}"))
        with mock.patch.object(client_module, "open_url", return_value=response) as open_url:
            client = client_module.GitLabClient("https://gitlab.example.test", "t", "/ca.pem")
            assert client.get("/version") == (200, {})
        kwargs = open_url.call_args.kwargs
        assert kwargs["follow_redirects"] == "none"
        assert kwargs["validate_certs"] is True and kwargs["ca_path"] == "/ca.pem"

    def test_bsm_ci_calls_pin_the_bsm_certificate(self):
        """GIVEN the CI templates THEN every BSM API call verifies with BSM_API_CERT."""
        unpinned = []
        for path in CI_TEMPLATES:
            text = _text(path)
            for word in ("curl", "api_call_with_retry"):
                for number, command in _shell_commands(text, word):
                    if "BSM_API_URL" in command and "--cacert" not in command \
                            and "_LOG_CA_ARG" not in command:
                        unpinned.append(f"{path.name}:{number}: {command[:120]}")
        assert not unpinned, "BSM calls without --cacert:\n" + "\n".join(unpinned)

    @pytest.mark.parametrize("line", [
        "    validate_certs: false", "verify=False,", "  CMD curl -fsk https://localhost:8443/x",
        "curl --insecure https://x", "verify=verify,  # nosec B501"])
    def test_guard_detects_known_bad_input(self, line):
        """GIVEN a known insecure form WHEN scanned THEN the guard reports it."""
        assert any(form.search(line) for form in INSECURE_FORMS)

    def test_guard_ignores_verified_forms(self):
        """GIVEN verified settings WHEN scanned THEN the guard stays quiet."""
        for line in ("validate_certs: true", "curl -fsS --cacert ca.pem https://x",
                     "verify=verify,", "curl -sfL https://x"):
            assert not any(form.search(line) for form in INSECURE_FORMS), line

    def test_health_check_uses_the_service_certificate(self):
        """GIVEN the Containerfile THEN HEALTHCHECK verifies with --cacert over localhost."""
        text = _text(CONTAINERFILE)
        check = text[text.index("HEALTHCHECK"):].split("\n\n", 1)[0]
        assert '--cacert "${SSL_CERTFILE}"' in check
        assert "https://localhost:" in check


class TestHostedGitLabCalls:
    """AC: every hosted GitLab API call verifies against the hosted GitLab CA."""

    FILES = sorted((HOSTED / "tasks").glob("*.yml")) + [SYNC_PLAYBOOK]

    def _calls(self):
        calls = []
        for path in self.FILES:
            for task in _uri_tasks(yaml.safe_load(_text(path))):
                calls.append((path.name, task))
        return calls

    def test_every_call_verifies_with_the_hosted_ca(self):
        """GIVEN hosted mode WHEN a GitLab API call runs THEN it uses the shared CA path."""
        calls = self._calls()
        # 54 before the BSM_API_CERT runner gate; its four calls live in publish_bsm_api_url.yml.
        assert len(calls) == 58
        for name, task in calls:
            uri = task["ansible.builtin.uri"]
            assert uri.get("validate_certs") is True, (name, task["name"])
            assert uri.get("ca_path") == "{{ gitlab_ca_cert_file }}", (name, task["name"])

    def test_every_token_bearing_call_hides_its_arguments(self):
        """GIVEN a call that sends PRIVATE-TOKEN THEN no_log keeps the token out of logs."""
        for name, task in self._calls():
            if "PRIVATE-TOKEN" in (task["ansible.builtin.uri"].get("headers") or {}):
                assert task.get("no_log") is True, (name, task["name"])

    def test_one_ca_path_from_generation_to_every_client(self):
        """GIVEN the hosted CA THEN generation, the OIM copy, cleanup, upload and watcher agree."""
        role_vars = yaml.safe_load(_text(HOSTED / "vars" / "main.yml"))
        assert role_vars["gitlab_ca_cert_file"] == "{{ gitlab_cert_dir }}/ca.crt"
        assert role_vars["gitlab_oim_ca_cert_path"].endswith(OIM_CA_SUFFIX)
        assert min(role_vars["gitlab_ca_key_bits"], role_vars["gitlab_server_key_bits"]) >= 3072
        fetch = _task(HOSTED / "tasks" / "generate_tls_certs.yml",
                      "Publish the hosted GitLab CA to the OIM")["ansible.builtin.fetch"]
        assert fetch == {"src": "{{ gitlab_ca_cert_file }}",
                         "dest": "{{ gitlab_oim_ca_cert_path }}", "flat": True}
        cleanup_vars = yaml.safe_load(_text(BS / "roles" / "cleanup_gitlab" / "vars" / "main.yml"))
        upload_vars = yaml.safe_load(_text(UPLOAD / "vars" / "main.yml"))
        assert cleanup_vars["gitlab_oim_ca_cert_path"] == role_vars["gitlab_oim_ca_cert_path"]
        assert upload_vars["gitlab_hosted_ca_cert_path"].endswith(OIM_CA_SUFFIX)
        assert 'Path("build_stream") / "ssl" / "gitlab_ca.crt"' in _text(WATCHER)

    def test_upload_role_verifies_every_call(self):
        """GIVEN pxe_buildstream_manager THEN every call verifies and a missing CA is named."""
        upload = UPLOAD / "tasks" / "upload_to_gitlab.yml"
        calls = list(_uri_tasks(yaml.safe_load(_text(upload))))
        assert len(calls) == 6
        for task in calls:
            assert task["ansible.builtin.uri"]["validate_certs"] is True, task["name"]
            assert "gitlab_upload_ca_path" in task["ansible.builtin.uri"]["ca_path"]
        hosted = _task(upload, "Set root API token fact")["ansible.builtin.set_fact"]
        assert hosted["gitlab_upload_ca_path"] == "{{ gitlab_hosted_ca_cert_path }}"
        check = _task(upload, "Fail when the hosted GitLab CA is missing")
        assert check["when"] == "not _gitlab_hosted_ca_stat.stat.exists"
        upload_vars = yaml.safe_load(_text(UPLOAD / "vars" / "main.yml"))
        assert "build_stream.yml" in upload_vars["gitlab_hosted_ca_missing_msg"]


@needs_openssl
class TestHostedGitLabCertificates:
    """Hosted GitLab CA and server certificate, generated with the role's commands."""

    @pytest.fixture
    def generated(self, tmp_path):
        """Run the role's openssl commands for a CA and a server certificate."""
        context = {
            "gitlab_cert_dir": str(tmp_path), "gitlab_host": HOST_IP,
            "gitlab_ca_key_bits": 2048, "gitlab_server_key_bits": 2048,
            "gitlab_ca_validity_days": 90, "gitlab_cert_validity_days": 90,
            "gitlab_ca_subject": "/O=Omnia/CN=Omnia Internal CA",
            "gitlab_additional_dns_sans": [], "gitlab_additional_ip_sans": [],
            # Planned by plan_gitlab_identity.yml (ER-BSM-006 FR-3.1): a literal
            # gitlab_host is an IP entry only.
            "_gitlab_san_dns": [], "_gitlab_san_ips": [HOST_IP], "_gitlab_cert_subject": HOST_IP,
        }
        (tmp_path / "san.cnf").write_text(
            _render(_text(HOSTED / "templates" / "san.cnf.j2"), **context), encoding="utf-8"
        )
        tasks = HOSTED / "tasks" / "generate_tls_certs.yml"
        for name in ("Generate CA private key", "Generate CA certificate",
                     "Generate server key", "Generate CSR", "Sign server certificate"):
            _run(shlex.split(_render(_task(tasks, name)["ansible.builtin.command"], **context)))
        return tmp_path

    def test_ca_can_only_sign_end_entity_certificates(self, generated):
        """GIVEN a new CA THEN it is CA:TRUE with pathlen:0 and only signing key usages."""
        ext = _extensions(generated / "ca.crt")
        assert "CA:TRUE, pathlen:0" in ext
        assert "Certificate Sign, CRL Sign" in ext

    def test_server_certificate_is_a_server_leaf(self, generated):
        """GIVEN the server certificate THEN it is CA:FALSE, serverAuth and names gitlab_host."""
        ext = _extensions(generated / f"{HOST_IP}.crt")
        assert "CA:FALSE" in ext
        assert "TLS Web Server Authentication" in ext
        assert f"IP Address:{HOST_IP}" in ext

    def test_server_certificate_verifies_strictly(self, generated):
        """GIVEN the CA WHEN a client connects to gitlab_host THEN strict verification passes."""
        assert _handshake((generated / f"{HOST_IP}.crt", generated / f"{HOST_IP}.key"),
                          generated / "ca.crt", HOST_IP)

    def test_wrong_ca_fails_the_handshake(self, generated, tmp_path_factory):
        """GIVEN a CA that did not sign the certificate THEN the connection is refused."""
        other = tmp_path_factory.mktemp("other")
        _run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
              "-subj", "/CN=Other CA", "-keyout", str(other / "k"), "-out", str(other / "c")])
        with pytest.raises(ssl.SSLCertVerificationError):
            _handshake((generated / f"{HOST_IP}.crt", generated / f"{HOST_IP}.key"),
                       other / "c", HOST_IP)

    def test_openssl_identity_check_drives_reissue(self, generated):
        """GIVEN the role's openssl identity check THEN it matches gitlab_host exactly, not a
        longer address (ER-BSM-006 FR-3.1 replaced the SAN text search)."""
        task = _task(HOSTED / "tasks" / "generate_tls_certs.yml",
                     "Check the server certificate names every planned identity")
        context = {"gitlab_cert_dir": str(generated), "gitlab_host": HOST_IP}
        outputs = {}
        for value in (HOST_IP, "127.0.0.12"):
            item = {"flag": "-checkip", "value": value}
            argv = [_render(part, item=item, **context) for part in task["ansible.builtin.command"]["argv"]]
            outputs[value] = subprocess.run(  # nosec B603 - fixed openssl argv
                argv, capture_output=True, text=True, check=False, timeout=60).stdout
        assert "does match" in outputs[HOST_IP]
        assert "does match" not in outputs["127.0.0.12"]
        assert "IP Address:" in _extensions(generated / f"{HOST_IP}.crt")
        assert "DNS:" not in _extensions(generated / f"{HOST_IP}.crt")

    @staticmethod
    def _validity_failures(cert_dir, ca_file):
        """Run the role's chain and expiry checks; return the failing command names."""
        role_vars = yaml.safe_load(_text(HOSTED / "vars" / "main.yml"))
        task = _task(HOSTED / "tasks" / "generate_tls_certs.yml",
                     "Check the server certificate chains to the CA and is not expiring")
        context = {"gitlab_ca_cert_file": str(ca_file), "gitlab_cert_dir": str(cert_dir),
                   "gitlab_host": HOST_IP,
                   "gitlab_cert_renew_before_seconds":
                       role_vars["gitlab_cert_renew_before_seconds"]}
        context["_server_cert_file"] = _render(task["vars"]["_server_cert_file"], **context)
        failures = []
        for argv in task["loop"]:
            command = [_render(part, **context) for part in argv]
            result = subprocess.run(  # nosec B603 - fixed openssl argv
                command, capture_output=True, text=True, check=False, timeout=60
            )
            if result.returncode != 0:
                failures.append(command[1])
        return failures

    @staticmethod
    def _ca_needs_upgrade(ca_file):
        """Run the role's CA checks and evaluate its re-creation decision."""
        role_vars = yaml.safe_load(_text(HOSTED / "vars" / "main.yml"))
        path = HOSTED / "tasks" / "generate_tls_certs.yml"
        checks = _task(path, "Inspect the existing CA certificate")
        context = {"gitlab_ca_cert_file": str(ca_file),
                   "gitlab_cert_renew_before_seconds":
                       role_vars["gitlab_cert_renew_before_seconds"]}
        results = []
        for argv in checks["loop"]:
            result = subprocess.run(  # nosec B603 - fixed openssl argv
                [_render(part, **context) for part in argv],
                capture_output=True, text=True, check=False, timeout=60,
            )
            results.append({"rc": result.returncode, "stdout": result.stdout})
        decision = _task(path, "Determine if the CA certificate must be re-created")
        rendered = _render(decision["ansible.builtin.set_fact"]["_ca_cert_needs_upgrade"],
                           _ca_cert_stat={"stat": {"exists": True}},
                           _ca_key_stat={"stat": {"exists": True}},
                           _ca_cert_checks={"results": results})
        return rendered.strip() == "True"

    def test_new_ca_is_kept(self, generated):
        """GIVEN a CA with pathlen:0 and signing key usages THEN it is not re-created."""
        assert not self._ca_needs_upgrade(generated / "ca.crt")

    def test_earlier_release_ca_is_recreated(self, generated):
        """GIVEN a CA from an earlier release (no keyUsage, no pathlen) THEN it is re-created."""
        _run(["openssl", "req", "-x509", "-new", "-nodes", "-key", str(generated / "ca.key"),
              "-sha256", "-days", "90", "-subj", "/O=Omnia/CN=Omnia Internal CA",
              "-out", str(generated / "old_ca.crt")])
        assert self._ca_needs_upgrade(generated / "old_ca.crt")

    def test_recreated_ca_triggers_leaf_reissue(self):
        """GIVEN the CA is re-created THEN the server certificate is re-issued from it."""
        path = HOSTED / "tasks" / "generate_tls_certs.yml"
        reissue = _task(path, "Determine if the server certificate must be re-issued")
        assert "_ca_cert_needs_upgrade" in reissue["ansible.builtin.set_fact"][
            "_server_cert_needs_reissue"]
        ca_task = _task(path, "Generate CA certificate")
        assert "_ca_cert_needs_upgrade" in ca_task["when"]
        runner = _task(HOSTED / "tasks" / "deploy_runner.yml",
                       "Enable and start GitLab runner service via quadlet")
        assert "_gitlab_runner_ca_copy is changed" in runner["ansible.builtin.systemd_service"][
            "state"] or "_runner_should_restart" in runner["ansible.builtin.systemd_service"][
            "state"]

    def test_valid_leaf_passes_chain_and_expiry_checks(self, generated):
        """GIVEN a fresh server certificate THEN no re-issue is triggered."""
        assert not self._validity_failures(generated, generated / "ca.crt")

    def test_expiring_leaf_is_reissued(self, generated):
        """GIVEN a server certificate inside the renewal window THEN it is re-issued."""
        _run(["openssl", "x509", "-req", "-in", str(generated / f"{HOST_IP}.csr"),
              "-CA", str(generated / "ca.crt"), "-CAkey", str(generated / "ca.key"),
              "-CAcreateserial", "-out", str(generated / f"{HOST_IP}.crt"), "-days", "2",
              "-extensions", "server_ext", "-extfile", str(generated / "san.cnf")])
        assert self._validity_failures(generated, generated / "ca.crt") == ["x509"]

    def test_leaf_from_another_ca_is_reissued(self, generated, tmp_path_factory):
        """GIVEN a server certificate that does not chain to the CA THEN it is re-issued."""
        other = tmp_path_factory.mktemp("other")
        _run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
              "-subj", "/CN=Other CA", "-addext", "keyUsage=critical,keyCertSign",
              "-keyout", str(other / "k"), "-out", str(other / "c")])
        assert self._validity_failures(generated, other / "c") == ["verify"]

    def test_earlier_release_leaf_is_detected_for_reissue(self, generated):
        """GIVEN a leaf signed with the old SAN-only section THEN it lacks the server flags."""
        _run(["openssl", "x509", "-req", "-in", str(generated / f"{HOST_IP}.csr"),
              "-CA", str(generated / "ca.crt"), "-CAkey", str(generated / "ca.key"),
              "-CAcreateserial", "-out", str(generated / "old.crt"), "-days", "1",
              "-extensions", "req_ext", "-extfile", str(generated / "san.cnf")])
        ext = _extensions(generated / "old.crt")
        assert "CA:FALSE" not in ext and "TLS Web Server Authentication" not in ext


@needs_openssl
class TestBuildStreamServiceCertificate:
    """S3: the BSM self-signed certificate is a server leaf, not a CA.

    ER-BSM-006 FR-1.2: the certificate is generated only on a fresh install (or
    after the operator removed it); an installed certificate that is expiring,
    CA:TRUE or lacks serverAuth stops the run instead of being regenerated.
    """

    TASK = "Generate self-signed API certificate (fresh install or after cleanup)"
    SAN = "DNS:oim.omnia.test,DNS:localhost,IP:127.0.0.1"

    @staticmethod
    def _cert_identity():
        path = BS / "plugins" / "module_utils" / "build_stream_api" / "cert_identity.py"
        spec = importlib.util.spec_from_file_location("bsm_tls_cert_identity", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    @pytest.fixture
    def generated(self, tmp_path):
        """Run the role's openssl command for the BSM self-signed certificate."""
        argv = _task(BSM / "tasks" / "deploy_build_stream.yml", self.TASK)[
            "ansible.builtin.command"]["argv"]
        context = {
            "build_stream_ssl_days": 30,
            "build_stream_ssl_key": str(tmp_path / "bs_key.pem"),
            "build_stream_ssl_cert": str(tmp_path / "bs_cert.pem"),
            "build_stream_ssl_subject": "oim.omnia.test",
            "build_stream_ssl_san": self.SAN,
        }
        _run([_render(str(arg), **context) for arg in argv])
        return tmp_path

    def _usage_ok(self, cert):
        return self._cert_identity().is_server_leaf(str(cert))

    def test_certificate_is_a_server_leaf(self, generated):
        """GIVEN a new BSM certificate THEN it is CA:FALSE, serverAuth and names localhost."""
        ext = _extensions(generated / "bs_cert.pem")
        assert "CA:FALSE" in ext
        assert "TLS Web Server Authentication" in ext
        assert "DNS:localhost" in ext
        assert self._usage_ok(generated / "bs_cert.pem")

    def test_pinned_certificate_verifies_strictly(self, generated):
        """GIVEN BSM_API_CERT as the trust anchor THEN a strict client accepts localhost."""
        assert _handshake((generated / "bs_cert.pem", generated / "bs_key.pem"),
                          generated / "bs_cert.pem", "localhost")

    def test_installed_certificate_is_flagged_before_expiry(self, generated):
        """GIVEN the BSM certificate THEN an installed one is flagged at least 30 days before expiry."""
        cert_identity = self._cert_identity()
        assert cert_identity.EXPIRY_WINDOW_SECONDS >= 30 * 86400
        assert cert_identity.expires_soon(str(generated / "bs_cert.pem"))  # 30-day certificate

    def test_earlier_release_certificate_stops_the_run(self, tmp_path):
        """GIVEN a CA:TRUE certificate from an earlier release THEN it is invalid, not regenerated."""
        _run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "400",
              "-subj", "/CN=oim", "-addext", "basicConstraints=critical,CA:TRUE",
              "-addext", "subjectAltName=DNS:oim,DNS:localhost,IP:127.0.0.1",
              "-keyout", str(tmp_path / "k"), "-out", str(tmp_path / "c")])
        assert not self._usage_ok(tmp_path / "c")
        state = self._cert_identity().certificate_state(
            str(tmp_path / "c"), str(tmp_path / "k"), ["oim", "localhost"], ["127.0.0.1"])
        assert state["state"] == "invalid" and state["missing"] == []
        assert any("not a TLS server leaf" in reason for reason in state["reasons"])
