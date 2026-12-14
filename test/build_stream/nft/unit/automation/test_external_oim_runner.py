# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-AUTH-001.4, CG-AUTH-001.1, CG-AUTH-001.7,
# CG-AUTH-001.10, CG-SECRETS-001.5, CG-SECRETS-001.6, CG-CERT-001.1,
# CG-CERT-001.2, CG-INPUT-001.2, CG-CONFIG-001.5, CG-CONFIG-001.2,
# CG-DOCKER-001.4, CG-DOCKER-001.2, CG-DOCKER-001.3, CG-INFRA-001.1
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

"""Unit tests for the external GitLab with OIM-managed Runner POC."""

import json
from pathlib import Path

import pytest
from jsonschema import Draft7Validator

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[5]
BUILD_STREAM = ROOT / "src" / "build_stream"
SCHEMA_PATH = (
    BUILD_STREAM
    / "plugins"
    / "module_utils"
    / "input_validation"
    / "schema"
    / "build_stream_config.json"
)


def _schema_errors(config):
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return list(Draft7Validator(schema).iter_errors(config))


def _external_config(**overrides):
    config = {
        "enable_build_stream": True,
        "build_stream_host_ip": "10.0.0.1",
        "build_stream_port": 8010,
        "gitlab_mode": "external",
        "gitlab_external_url": "https://gitlab.example.test",
        "gitlab_project_namespace": "infra",
    }
    config.update(overrides)
    return config


def _hosted_config(**overrides):
    config = {
        "enable_build_stream": True,
        "build_stream_host_ip": "10.0.0.1",
        "build_stream_port": 8010,
        "gitlab_mode": "hosted",
        "gitlab_host": "10.0.0.2",
    }
    config.update(overrides)
    return config


class TestRunnerModeSchema:
    """The Runner lifecycle is orthogonal to the GitLab server mode."""

    @pytest.mark.parametrize("runner_mode", ["external", "oim"])
    def test_external_supports_operator_and_oim_runners(self, runner_mode):
        """External GitLab accepts either external or OIM Runner ownership."""
        assert not _schema_errors(_external_config(gitlab_runner_mode=runner_mode))

    def test_existing_external_config_keeps_compatibility_default(self):
        """Omitting the new key remains valid for existing external deployments."""
        assert not _schema_errors(_external_config())

    def test_hosted_supports_gitlab_host_runner_only(self):
        """The POC does not silently move a hosted Runner onto OIM."""
        assert not _schema_errors(_hosted_config(gitlab_runner_mode="gitlab_host"))
        assert _schema_errors(_hosted_config(gitlab_runner_mode="oim"))
        assert _schema_errors(_hosted_config(gitlab_runner_mode="external"))

    @pytest.mark.parametrize("runner_mode", ["gitlab_host", "managed", "hybrid", ""])
    def test_external_rejects_ambiguous_runner_modes(self, runner_mode):
        """External GitLab fails closed for unsupported Runner ownership."""
        assert _schema_errors(_external_config(gitlab_runner_mode=runner_mode))

    def test_deployed_host_key_fingerprint_input_remains_schema_compatible(self):
        """The schema accepts the documented empty or strict SHA256 SSH fingerprint."""
        assert not _schema_errors(_external_config(gitlab_host_key_fingerprint=""))
        assert not _schema_errors(
            _external_config(gitlab_host_key_fingerprint="SHA256:" + "A" * 43)
        )
        assert _schema_errors(_external_config(gitlab_host_key_fingerprint="SHA256:short"))


class TestExternalOrchestration:
    """The external role branches only at the Runner lifecycle step."""

    @staticmethod
    def _read(relative):
        return (BUILD_STREAM / relative).read_text(encoding="utf-8")

    def test_external_main_selects_one_runner_path(self):
        """OIM mode deploys while compatibility mode verifies a provided Runner."""
        text = self._read("roles/external_gitlab/tasks/main.yml")
        assert "name: oim_gitlab_runner" in text
        assert "when: _egl_runner_mode == 'oim'" in text
        assert "include_tasks: verify_runner.yml" in text
        assert "when: _egl_runner_mode == 'external'" in text

    def test_project_adoption_rejects_deletion_redirects(self):
        """A scheduled-deletion route must not be adopted as the requested project path."""
        text = self._read("roles/external_gitlab/tasks/create_or_adopt_project.yml")
        assert "Fail closed when the resolved project path is not exact" in text
        assert "path_with_namespace" in text
        assert "Refusing to adopt a renamed or deletion-scheduled project" in text

    def test_new_role_reuses_existing_runner_implementation(self):
        """The topology role composes existing host prerequisites and Runner deployment."""
        text = self._read("roles/oim_gitlab_runner/tasks/main.yml")
        assert "tasks_from: install_packages.yml" in text
        assert "tasks_from: deploy_runner.yml" in text
        assert "name: hosted_gitlab" in text

    def test_runner_is_project_scoped_and_tls_verified(self):
        """The POC creates a locked project Runner over verified HTTPS."""
        text = self._read("roles/oim_gitlab_runner/tasks/main.yml")
        assert "/api/v4/user/runners" in text
        assert "runner_type: project_type" in text
        assert "locked: true" in text
        assert "run_untagged: true" in text
        assert "validate_certs: true" in text
        assert "no_log: true" in text

    def test_registration_token_is_not_a_command_argument(self):
        """Registration reads the token from root-only tmpfs into CI_SERVER_TOKEN."""
        text = self._read("roles/hosted_gitlab/tasks/deploy_runner.yml")
        registration = text[text.index("- name: Register GitLab Runner using"):]
        registration = registration[:registration.index("- name: Protect the Runner configuration")]
        assert 'export CI_SERVER_TOKEN="$(cat /run/secrets/runner-token)"' in registration
        assert "RUNNER_TOKEN" not in registration, "gitlab-runner ignores RUNNER_TOKEN"
        assert "CI_SERVER_URL=" in registration
        assert "- --token" not in registration
        assert "env:" not in registration
        assert "gitlab_runner_token_tmpfs_path" in registration
        assert "replace(':', ',')" in registration
        assert "state: absent" in registration
        assert "no_log: true" in registration

    def test_runner_can_reach_podman_socket_under_selinux(self):
        """SELinux denies container_t connectto container_runtime_t; label must be disabled."""
        text = self._read("roles/hosted_gitlab/templates/gitlab_runner.container.j2")
        assert "SecurityLabelDisable=true" in text
        assert "Volume={{ podman_socket_path }}:{{ docker_socket_path }}\n" in text
        assert "docker_socket_path }}{{ gitlab_runner_volume_suffix" not in text

    def test_deployment_does_not_delete_unrelated_runner_images(self):
        """OIM deployment must not force-remove images used by other Runners."""
        text = self._read("roles/hosted_gitlab/tasks/deploy_runner.yml")
        assert "podman rmi -f" not in text
        assert "Remove ALL existing GitLab runner images" not in text

    def test_runner_credentials_are_root_only(self):
        """Runner token persistence is restricted to root on the OIM."""
        text = self._read("roles/hosted_gitlab/tasks/deploy_runner.yml")
        assert "- name: Protect the Runner configuration" in text
        assert 'mode: "0600"' in text
        assert "mode: '0700'" in text

    def test_runner_token_is_not_journaled(self):
        """Only the Runner ID, placement and ownership action enter the journal."""
        role = self._read("roles/oim_gitlab_runner/tasks/main.yml")
        assert "name: external_gitlab" in role
        assert "tasks_from: record_oim_runner.yml" in role
        record = self._read("roles/external_gitlab/tasks/record_oim_runner.yml")
        assert "runner_id:" in record
        assert "placement: oim" in record
        assert "runner_token" not in record

    def test_registration_uses_container_path_for_external_gitlab_ca(self):
        """--tls-ca-file must name the CA inside the container, not the OIM host path."""
        deploy = self._read("roles/hosted_gitlab/tasks/deploy_runner.yml")
        assert "--tls-ca-file {{ gitlab_runner_tls_ca_file | quote }}" in deploy
        role = self._read("roles/oim_gitlab_runner/tasks/main.yml")
        assert "gitlab_runner_tls_ca_file:" in role
        assert "'/etc/gitlab-runner/certs/'" in role
        assert "gitlab_ca_cert_file:" not in role

    def test_journal_accepts_non_secret_runner_ownership_fields(self):
        """Runner ID and placement survive journaling for cleanup and compensation."""
        text = self._read("roles/external_gitlab/library/journal.py")
        allowed_fields = text[
            text.index("ALLOWED_RESOURCE_FIELDS"):text.index("SECRET_FIELD_HINTS")
        ]
        assert '"runner_id"' in allowed_fields
        assert '"placement"' in allowed_fields

    def test_cleanup_targets_only_created_oim_runner(self):
        """Cleanup filters journal ownership before touching local Runner state."""
        text = self._read("roles/cleanup_gitlab/tasks/cleanup_external_oim_runner.yml")
        assert "selectattr('action', 'equalto', 'created')" in text
        assert "selectattr('placement', 'equalto', 'oim')" in text
        assert "/api/v4/runners/{{ item.runner_id }}" in text
        assert "validate_certs: true" in text

    def test_compensation_knows_the_runner_api_path(self):
        """A failed setup can delete the exact Runner created in that run."""
        text = self._read("roles/external_gitlab/tasks/compensate_resource.yml")
        assert "runner: \"/runners/{{ _egl_item.runner_id | default('') }}\"" in text
        assert "_egl_item.placement | default('') == 'oim'" in text

    def test_project_compensation_completes_delayed_deletion(self):
        """Rollback permanently removes its project and waits for API absence."""
        text = self._read("roles/external_gitlab/tasks/compensate_resource.yml")
        assert "permanently_remove=true" in text
        assert "path_with_namespace" in text
        assert "until: _egl_comp_project_absent.status == 404" in text
        assert "Mark project compensation failed when deletion is incomplete" in text
