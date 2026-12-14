# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-SECRETS-001.5, CG-SECRETS-001.4, CG-CERT-001.1,
# CG-CERT-001.5, CG-CICD-001.2, CG-CICD-001.6, CG-PATH-001.1,
# CG-PATH-001.2, CG-PATH-001.4
# ****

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

"""Unit tests for the external GitLab bare-metal prerequisite script."""

import os
import stat
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[5]
SCRIPT = ROOT / "src" / "build_stream" / "scripts" / "prepare_external_gitlab_rhel.sh"
HANDBOOK = ROOT / "src" / "build_stream" / "docs" / "external-gitlab-oim-runner-handbook.md"
TEXT = SCRIPT.read_text(encoding="utf-8")
HANDBOOK_TEXT = HANDBOOK.read_text(encoding="utf-8")


class TestPrerequisiteScriptInterface:
    """The operator-facing interface is deterministic and secret-safe."""

    def test_script_is_executable_and_help_is_non_mutating(self):
        """Help works without root, configuration or host changes."""
        assert SCRIPT.stat().st_mode & stat.S_IXUSR
        result = subprocess.run(
            [str(SCRIPT), "--help"],
            check=False,
            capture_output=True,
            text=True,
            env={"PATH": os.environ["PATH"]},
        )
        assert result.returncode == 0
        assert "GITLAB_PREREQ_ACTION" in result.stdout
        assert "explicit generate-poc mode" in result.stdout

    def test_command_line_configuration_is_rejected(self):
        """Values are not accepted as argv where tokens could later leak."""
        result = subprocess.run(
            [str(SCRIPT), "--external-url", "https://gitlab.example.test"],
            check=False,
            capture_output=True,
            text=True,
            env={"PATH": os.environ["PATH"]},
        )
        assert result.returncode != 0
        assert "accepts no command-line configuration" in result.stderr


class TestPrerequisiteScriptSecurity:
    """Static controls guard package, TLS, path and firewall handling."""

    def test_tls_verification_is_never_disabled(self):
        """All HTTPS checks use the supplied CA and no insecure curl option."""
        assert "--cacert" in TEXT
        assert "curl -k" not in TEXT
        assert "--insecure" not in TEXT
        assert "sslverify=1" in TEXT

    def test_certificates_are_validated_before_installation(self):
        """Chain, SAN, expiry, permissions and certificate/key pairing are mandatory."""
        assert "openssl verify -CAfile" in TEXT
        assert "(( (8#${cert_mode} & 8#022) == 0 ))" in TEXT
        assert "(( (8#${key_mode} & 8#077) == 0 ))" in TEXT
        assert "openssl x509 -checkend 2592000" in TEXT
        assert "openssl x509 -checkhost" in TEXT
        assert "openssl x509 -checkip" in TEXT
        assert "openssl pkey" in TEXT

    def test_poc_private_keys_are_generated_only_in_the_fixed_root_only_tree(self):
        """Explicit POC mode generates SAN certificates without exposing private keys."""
        assert 'TLS_MODE="${GITLAB_TLS_MODE:-provided}"' in TEXT
        assert 'readonly POC_CERT_DIR="/etc/gitlab/poc-ca"' in TEXT
        assert "openssl genpkey -algorithm RSA" in TEXT
        assert 'install -d -o root -g root -m 0700 "${POC_CERT_DIR}"' in TEXT
        assert 'chmod 0600 "${POC_CERT_DIR}/omnia-poc-ca.key"' in TEXT
        assert 'chmod 0600 "${TLS_KEY_INPUT}"' in TEXT
        assert "subjectAltName=${san_type}:${host}" in TEXT
        assert "never copy either private key" in TEXT

    def test_provided_certificate_mode_remains_the_default(self):
        """Production does not silently generate a private CA or fall back after bad PKI."""
        assert 'TLS_MODE="${GITLAB_TLS_MODE:-provided}"' in TEXT
        assert 'if [[ "${TLS_MODE}" == "generate-poc" ]]' in TEXT
        assert 'canonicalize_input_file "${TLS_CERT_INPUT}"' in TEXT
        assert "Server certificate does not validate against the supplied CA bundle" in TEXT

    def test_package_and_metadata_signatures_are_enforced(self):
        """The script installs a pinned CE or EE package without a vendor bootstrap script."""
        assert "script.rpm.sh" not in TEXT
        assert "gpgcheck=1" in TEXT
        assert "repo_gpgcheck=1" in TEXT
        assert 'PACKAGE_NAME="gitlab-${EDITION}"' in TEXT
        assert 'repoquery --available "${PACKAGE_NAME}-${PACKAGE_VERSION}*"' in TEXT
        assert 'dnf -y install "${PACKAGE_NAME}-${PACKAGE_VERSION}*"' in TEXT
        assert '"${installed_version}" == "${PACKAGE_VERSION}"*' in TEXT
        assert "systemctl enable --now gitlab-runsvdir.service" in TEXT
        assert '[[ "${EDITION}" == "ee" || "${EDITION}" == "ce" ]]' in TEXT
        assert "latest" not in TEXT.lower()

    def test_input_paths_are_canonicalized_and_jailed(self):
        """Certificate paths resolve into explicitly permitted root-owned trees."""
        assert "realpath -e" in TEXT
        assert "/etc/pki/*|/etc/gitlab/*|/root/gitlab-certs/*" in TEXT
        assert "must be owned by root" in TEXT
        assert "must not be a symbolic link" in TEXT
        assert "must resolve to a regular, non-symlink file" in TEXT

    def test_firewall_rejects_unrestricted_exposure(self):
        """HTTPS requires an explicit source CIDR and rejects the internet-wide CIDR."""
        assert '[[ "${ALLOWED_CIDR}" != "0.0.0.0/0" ]]' in TEXT
        assert "source address=${ALLOWED_CIDR}" in TEXT
        assert "port=443" in TEXT
        assert "--query-service=https" in TEXT
        assert "--query-port=443/tcp" in TEXT

    def test_rhel_systemd_boolean_forms_are_accepted_for_ntp(self):
        """RHEL 10 reports NTPSynchronized=yes while other systemd versions may report true."""
        assert "grep -Eqx 'yes|true'" in TEXT

    def test_host_control_relaxation_is_explicitly_poc_only(self):
        """SELinux/firewall relaxation cannot combine with administrator-provided production PKI."""
        assert 'RELAX_HOST_CONTROLS="${GITLAB_POC_RELAX_HOST_CONTROLS:-false}"' in TEXT
        assert '"${RELAX_HOST_CONTROLS}" != "true" || "${TLS_MODE}" == "generate-poc"' in TEXT
        assert "Host-control relaxation is accepted only with generate-poc TLS" in TEXT
        assert "POC override accepts SELinux state" in TEXT
        assert "POC override preserves the existing firewall exposure" in TEXT

    def test_health_validation_retries_bounded_startup_failures(self):
        """Normal Puma/Workhorse startup does not cause an immediate false failure."""
        assert "for attempt in $(seq 1 60)" in TEXT
        assert '[[ "${health_response}" == "GitLab OK" ]]' in TEXT
        assert "sleep 5" in TEXT
        assert "GitLab services did not become healthy over verified TLS" in TEXT

    def test_monitoring_is_restricted_and_avoids_cockpit_port(self):
        """OIM can query health while bundled Prometheus avoids Cockpit on TCP 9090."""
        assert "gitlab_rails['monitoring_whitelist']" in TEXT
        assert "'${ALLOWED_CIDR}'" in TEXT
        assert "prometheus['listen_address'] = '127.0.0.1:9091'" in TEXT
        assert "gitlab_rails['prometheus_address'] = 'http://127.0.0.1:9091'" in TEXT

    def test_hsts_and_modern_tls_are_configured(self):
        """GitLab serves TLS 1.2+ and a complete two-year HSTS policy."""
        assert "TLSv1.2 TLSv1.3" in TEXT
        assert "max-age=63072000; includeSubDomains; preload" in TEXT
        assert "-tls1" in TEXT


class TestTopologyHandbook:
    """The POC handbook reaches a demonstrable Build pipeline."""

    def test_handbook_installs_ce_or_ee_and_covers_both_tls_modes(self):
        """Bare-metal steps cover package edition and explicit POC/production PKI choices."""
        assert "GITLAB_EDITION=ee" in HANDBOOK_TEXT
        assert "GITLAB_EDITION=ce" in HANDBOOK_TEXT
        assert "GITLAB_TLS_MODE=generate-poc" in HANDBOOK_TEXT
        assert "GITLAB_TLS_MODE=provided" in HANDBOOK_TEXT
        assert "/etc/gitlab/poc-ca/omnia-poc-ca.crt" in HANDBOOK_TEXT

    def test_handbook_runs_each_omnia_phase_and_build_pipeline(self):
        """Operators receive exact validation, prepare, execute and pipeline-selection steps."""
        for tag in ("credentials", "validate", "prepare", "execute"):
            assert f"--tags {tag}" in HANDBOOK_TEXT
        assert "PIPELINE_TYPE" in HANDBOOK_TEXT
        assert "value `build`" in HANDBOOK_TEXT
        assert "BSM job ID" in HANDBOOK_TEXT

    def test_handbook_proves_runner_locality_without_revealing_secrets(self):
        """Evidence ties GitLab identity to OIM service and ephemeral Podman containers."""
        assert "systemctl is-active gitlab-runner.service" in HANDBOOK_TEXT
        assert "podman inspect gitlab-runner" in HANDBOOK_TEXT
        assert "podman exec gitlab-runner gitlab-runner verify" in HANDBOOK_TEXT
        assert "journalctl -u gitlab-runner.service" in HANDBOOK_TEXT
        assert "Do not capture CI variable values" in HANDBOOK_TEXT
