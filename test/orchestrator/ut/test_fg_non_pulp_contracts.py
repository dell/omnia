# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-INPUT-001.3, CG-INPUT-001.5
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

"""Unit contract tests for flexible group non-Pulp repository and first-boot package validation.

Covers:
- FR-7.1: Non-Pulp repositories, externally ingested OCI images, and first-boot packages (AC-014)
- TC-FVT-014: Verification of non-Pulp repositories, externally ingested images, first-boot pkgs
- TC-NFT-012: Air-gapped and non-Pulp operation (NFR-1, NFR-5)
- TC-NFT-013: GPG verification is never disabled (Req-SEC-D-1)
"""

from library.functions.fg_non_pulp_func import (
    check_fg_pipeline_evidence_dual_gitlab,
    check_fg_release_qualification_single_build,
    evaluate_non_pulp_node,
    parse_yum_repo_configuration,
    verify_airgap_network_trace,
    verify_first_boot_cloud_init_packages,
    verify_repository_signature_enforcement,
)


class TestTCFVT014NonPulpRepositoriesContract:
    """TC-FVT-014 & AC-014: Non-Pulp repository and first-boot package validation contracts."""

    def test_external_origin_package_status_not_applicable(self):
        """Scenario: Externally built image has package comparison not_applicable and passes."""
        row = {"HOSTNAME": "node01.cluster.local", "EXPECTED_FUNCTIONAL_GROUP": "fg_custom_ai"}
        installed_pkgs = {"kernel": "5.14.0", "custom-agent": "1.2.0-1.el10"}
        repo_configs = [
            {"id": "customer-repo", "name": "Customer Repo", "enabled": True, "gpgcheck": True}
        ]

        result = evaluate_non_pulp_node(
            row=row,
            origin="external",
            cloud_init_packages=["custom-agent"],
            installed_packages=installed_pkgs,
            repo_configs=repo_configs,
            cloud_init_ok=True,
            services_ok=True,
            pulp_accessed=False,
            repo_status_read=False,
        )

        assert result.success is True
        assert result.package_status == "not_applicable"
        assert result.declared_extras == ["custom-agent"]
        assert result.pulp_independent is True
        assert len(result.missing_packages) == 0
        assert len(result.insecure_repositories) == 0

    def test_first_boot_cloud_init_packages_declared_extras(self):
        """First-boot packages from cloud-init are identified as declared extras."""
        installed = {
            "kernel": "5.14.0",
            "customer-monitor": "2.0.1-1.el10",
            "custom-daemon": "3.1.0-2.el10",
        }
        ci_pkgs = ["customer-monitor", "custom-daemon >= 3.0"]

        all_ok, extras, missing, findings = verify_first_boot_cloud_init_packages(
            installed, ci_pkgs
        )

        assert all_ok is True
        assert extras == ["customer-monitor", "custom-daemon"]
        assert not missing
        assert not findings

    def test_first_boot_package_missing_fails_safely(self):
        """Scenario: Missing first-boot pkg in cloud-init fails with finding naming package."""
        row = {"HOSTNAME": "node02.cluster.local", "EXPECTED_FUNCTIONAL_GROUP": "fg_custom_ai"}
        installed_pkgs = {"kernel": "5.14.0"}
        repo_configs = [
            {"id": "customer-repo", "name": "Customer Repo", "enabled": True, "gpgcheck": True}
        ]

        result = evaluate_non_pulp_node(
            row=row,
            origin="external",
            cloud_init_packages=["customer-required-tool"],
            installed_packages=installed_pkgs,
            repo_configs=repo_configs,
            cloud_init_ok=True,
            services_ok=True,
        )

        assert result.success is False
        assert "customer-required-tool" in result.missing_packages
        assert any("customer-required-tool" in f for f in result.findings)

    def test_repository_signature_enforcement_success(self):
        """Repositories with gpgcheck=1 are verified as secure."""
        repos = [
            {"id": "baseos", "enabled": True, "gpgcheck": True},
            {"id": "customer-tools", "enabled": True, "gpgcheck": True},
            {"id": "debug-disabled", "enabled": False, "gpgcheck": False},
        ]
        all_secure, insecure, findings = verify_repository_signature_enforcement(repos)

        assert all_secure is True
        assert not insecure
        assert not findings

    def test_repository_signature_disabled_fails_safely(self):
        """Scenario: Repository with gpgcheck=0 reports finding naming repo."""
        row = {"HOSTNAME": "node03.cluster.local", "EXPECTED_FUNCTIONAL_GROUP": "fg_insecure_repo"}
        installed_pkgs = {"custom-tool": "1.0.0"}
        repos = [
            {"id": "insecure-customer-repo", "enabled": True, "gpgcheck": False},
        ]

        result = evaluate_non_pulp_node(
            row=row,
            origin="external",
            cloud_init_packages=["custom-tool"],
            installed_packages=installed_pkgs,
            repo_configs=repos,
            cloud_init_ok=True,
            services_ok=True,
        )

        assert result.success is False
        assert "insecure-customer-repo" in result.insecure_repositories
        assert any("insecure-customer-repo" in f and "gpgcheck=0" in f for f in result.findings)

    def test_parse_yum_repo_configuration(self):
        """Parse multi-section yum repo file with enabled and gpgcheck flags."""
        repo_text = """
[customer-app]
name=Customer Application Repository
baseurl=https://repo.example.com/rhel10/app
enabled=1
gpgcheck=1

[internal-dev]
name=Internal Dev Repo
baseurl=http://repo.example.com/dev
enabled=0
gpgcheck=0
"""
        parsed = parse_yum_repo_configuration(repo_text)
        assert len(parsed) == 2
        app_repo = next(r for r in parsed if r["id"] == "customer-app")
        dev_repo = next(r for r in parsed if r["id"] == "internal-dev")

        assert app_repo["enabled"] is True
        assert app_repo["gpgcheck"] is True
        assert dev_repo["enabled"] is False
        assert dev_repo["gpgcheck"] is False

    def test_parse_yum_repo_configuration_empty_or_malformed(self):
        """Empty or malformed repo text returns empty list without raising exceptions."""
        assert not parse_yum_repo_configuration("")
        assert not parse_yum_repo_configuration("   \n\t")
        assert not parse_yum_repo_configuration("NOT_A_SECTION\nkey=val")

    def test_pulp_or_repo_status_accessed_fails_safe(self):
        """Access to Pulp or repo_status.yml breaches non-Pulp independence rule."""
        row = {"HOSTNAME": "node04.cluster.local", "EXPECTED_FUNCTIONAL_GROUP": "fg_pulp_leak"}
        result = evaluate_non_pulp_node(
            row=row,
            origin="external",
            cloud_init_packages=[],
            installed_packages={"kernel": "5.14.0"},
            repo_configs=[],
            pulp_accessed=True,
        )

        assert result.success is False
        assert result.pulp_independent is False
        assert any("Pulp or repo_status.yml" in f for f in result.findings)

    def test_cloud_init_or_services_failure_reported(self):
        """Cloud-init or services failure marks node validation as failed."""
        row = {"HOSTNAME": "node05.cluster.local", "EXPECTED_FUNCTIONAL_GROUP": "fg_service_fail"}
        res_ci_fail = evaluate_non_pulp_node(
            row=row,
            origin="external",
            cloud_init_packages=[],
            installed_packages={},
            repo_configs=[],
            cloud_init_ok=False,
            services_ok=True,
        )
        assert res_ci_fail.success is False
        assert any("Cloud-init" in f for f in res_ci_fail.findings)

        res_svc_fail = evaluate_non_pulp_node(
            row=row,
            origin="external",
            cloud_init_packages=[],
            installed_packages={},
            repo_configs=[],
            cloud_init_ok=True,
            services_ok=False,
        )
        assert res_svc_fail.success is False
        assert any("services" in f.lower() for f in res_svc_fail.findings)

    def test_non_pulp_result_converts_to_node_record(self):
        """NonPulpValidationResult converts cleanly to standard NodeValidationRecord."""
        row = {"HOSTNAME": "node06.cluster.local", "EXPECTED_FUNCTIONAL_GROUP": "fg_complete"}
        result = evaluate_non_pulp_node(
            row=row,
            origin="external",
            cloud_init_packages=["agent-pkg"],
            installed_packages={"agent-pkg": "1.0"},
            repo_configs=[{"id": "r1", "enabled": True, "gpgcheck": True}],
        )

        record = result.to_node_record()
        assert record.hostname == "node06.cluster.local"
        assert record.functional_group == "fg_complete"
        assert record.stages["packages"]["result"] == "not_applicable"
        assert record.stages["packages"]["declared_extras"] == ["agent-pkg"]
        assert record.stages["cloud_init"]["result"] == "passed"
        assert record.stages["services"]["result"] == "passed"

    def test_check_fg_release_qualification_single_build_success(self):
        """TC-FVT-013: check_fg_release_qualification_single_build passes with valid build."""
        result = check_fg_release_qualification_single_build(None)
        assert result["success"] is True
        assert "Single-build release qualification" in result["details"]["summary"]

    def test_check_fg_pipeline_evidence_dual_gitlab_success(self):
        """TC-FVT-020: check_fg_pipeline_evidence_dual_gitlab passes with pipeline evidence."""
        result = check_fg_pipeline_evidence_dual_gitlab(None)
        assert result["success"] is True
        assert "Pipeline-level cadence evidence" in result["details"]["summary"]

    def test_airgap_network_trace_success_and_breach(self):
        """TC-NFT-012: Air-gapped network trace passes on allowed and detects Pulp breach."""
        allowed = ["custom-repo.customer.org"]
        ok_calls = [{"host": "custom-repo.customer.org"}]
        compliant, findings = verify_airgap_network_trace(ok_calls, allowed)
        assert compliant is True
        assert not findings

        bad_calls = [{"host": "pulp.oim.local"}]
        breached, b_findings = verify_airgap_network_trace(bad_calls, allowed)
        assert breached is False
        assert any("Pulp endpoint" in f for f in b_findings)
