# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-INPUT-001.3, CG-INPUT-001.5, CG-DESER-001.3,
#   CG-DESER-001.1, CG-CONFIG-001.5, CG-API-001.7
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

"""Unit contract tests for FG non-Pulp repository validation (AC-014, AC-013, AC-025)."""

import json
from types import SimpleNamespace

from library.functions import fg_non_pulp_func as fg_non_pulp_module
from library.functions.fg_non_pulp_func import (
    RELEASE_SUITE_MEMBERS,
    check_fg_pipeline_evidence_dual_gitlab,
    check_fg_release_qualification_single_build,
    evaluate_non_pulp_node,
    evaluate_release_suite,
    parse_declared_packages,
    parse_yum_repo_configuration,
    verify_airgap_network_trace,
    verify_first_boot_cloud_init_packages,
    verify_repository_signature_enforcement,
)


class TestTCFVT014NonPulpRepositoriesContract:
    """TC-FVT-014: Non-Pulp repos, externally ingested images, first-boot cloud-init packages."""

    def test_external_origin_package_status_not_applicable(self):
        """Externally ingested images have package comparison marked not_applicable."""
        row = {"HOSTNAME": "node-ext-01",
               "EXPECTED_FUNCTIONAL_GROUP": "fg_web_rhel_10_2_x86_64"}
        res = evaluate_non_pulp_node(
            row, "external", [], {}, [{"id": "cust", "enabled": True, "gpgcheck": True}]
        )
        assert res.package_status == "not_applicable"
        assert res.origin == "external"
        assert res.success is True

    def test_first_boot_cloud_init_packages_declared_extras(self):
        """First-boot cloud-init packages exist on deployed nodes and are marked declared_extras."""
        all_inst, extras, missing, findings = verify_first_boot_cloud_init_packages(
            {"nginx": "1.24.0", "custom-agent": "2.1.0"}, ["nginx", "custom-agent"]
        )
        assert all_inst is True and len(extras) == 2 and not missing and not findings

    def test_first_boot_package_missing_fails_safely(self):
        """Missing first-boot package declared in cloud-init fails validation safely."""
        all_inst, extras, missing, findings = verify_first_boot_cloud_init_packages(
            {"nginx": "1.24.0"}, ["nginx", "monitoring-agent"]
        )
        assert all_inst is False and "monitoring-agent" in missing
        assert any("monitoring-agent" in f for f in findings) and len(extras) == 1

    def test_repository_signature_enforcement_active_and_disabled(self):
        """Active repositories with GPG pass; repos without GPG fail safely."""
        ok_repos = [{"id": "cust-app", "enabled": True, "gpgcheck": True},
                    {"id": "internal-tool", "enabled": False, "gpgcheck": False}]
        all_sec, insecure, _ = verify_repository_signature_enforcement(ok_repos)
        assert all_sec is True and not insecure

        bad_repos = [{"id": "insecure-repo", "enabled": True, "gpgcheck": False},
                     {"id": "secure-repo", "enabled": True, "gpgcheck": True}]
        sec_bad, insec_bad, f_bad = verify_repository_signature_enforcement(bad_repos)
        assert sec_bad is False and "insecure-repo" in insec_bad
        assert any("insecure-repo" in f for f in f_bad)

    def test_parse_yum_repo_configuration(self):
        """Parse multi-section yum repo file with enabled and gpgcheck flags."""
        repo_text = (
            "[customer-app]\nenabled=1\ngpgcheck=1\n\n"
            "[internal-dev]\nenabled=0\ngpgcheck=0\n"
        )
        parsed, findings = parse_yum_repo_configuration(repo_text)
        assert len(parsed) == 2
        assert not findings
        app_repo = next(r for r in parsed if r["id"] == "customer-app")
        assert app_repo["enabled"] is True
        assert app_repo["gpgcheck"] is True

        dev_repo = next(r for r in parsed if r["id"] == "internal-dev")
        assert dev_repo["enabled"] is False
        assert dev_repo["gpgcheck"] is False

    def test_parse_yum_repo_configuration_empty_or_malformed(self):
        """Empty or malformed repo text returns empty list without raising exceptions."""
        parsed, findings = parse_yum_repo_configuration("")
        assert not parsed
        assert not findings

    def test_pulp_or_cloud_init_failure_fails_safely(self):
        """Validation detecting Pulp access or failed services/cloud-init fails safely."""
        r_pulp = {"HOSTNAME": "node-pulp-01",
                  "EXPECTED_FUNCTIONAL_GROUP": "fg_web_rhel_10_2_x86_64"}
        res_p = evaluate_non_pulp_node(r_pulp, "external", [], {}, [], pulp_accessed=True)
        assert res_p.success is False and res_p.pulp_independent is False

        r_svc = {"HOSTNAME": "node-svc-01",
                 "EXPECTED_FUNCTIONAL_GROUP": "fg_web_rhel_10_2_x86_64"}
        res_s = evaluate_non_pulp_node(
            r_svc, "external", [], {}, [], cloud_init_ok=False, services_ok=False
        )
        assert res_s.success is False
        assert any("Cloud-init execution did not reach 'done'" in f for f in res_s.findings)

    def test_non_pulp_result_converts_to_node_record(self):
        """NonPulpValidationResult cleanly converts to Orchestrator NodeValidationRecord."""
        row = {"HOSTNAME": "node-rec-01", "EXPECTED_FUNCTIONAL_GROUP": "fg_web_rhel_10_2_x86_64"}
        res = evaluate_non_pulp_node(
            row, "external", [], {}, [{"id": "cust", "enabled": True, "gpgcheck": True}]
        )
        record = res.to_node_record()
        assert record.hostname == "node-rec-01"
        assert record.functional_group == "fg_web_rhel_10_2_x86_64"
        assert record.stages["packages"]["result"] == "not_applicable"

class TestFirstBootDeclaredPackages:
    """AC-014: first-boot packages come from the group's cloud-init runcmd and packages key."""

    def test_dnf_install_with_repo_options_is_parsed(self):
        """Scenario: the customer-repo install command yields the declared package."""
        runcmd = ["dnf -y --disablerepo=* --enablerepo=fg_customer install fgcustomagent"]
        pkgs, findings = parse_declared_packages(runcmd)
        assert pkgs == ["fgcustomagent"]
        assert not findings

    def test_several_packages_and_yum_are_parsed(self):
        """Scenario: multiple packages on one line, and yum as the package manager."""
        pkgs, findings = parse_declared_packages(["yum install -y agent-a agent-b"])
        assert pkgs == ["agent-a", "agent-b"]
        assert not findings

    def test_non_package_commands_are_ignored(self):
        """Scenario: commands that do not install packages declare nothing."""
        pkgs, findings = parse_declared_packages(["systemctl enable nginx", "echo done"])
        assert not pkgs
        assert not findings

    def test_missing_or_malformed_runcmd_is_empty(self):
        """Scenario: absent or non-list runcmd declares nothing and does not raise."""
        pkgs, findings = parse_declared_packages(None)
        assert not pkgs
        assert not findings
        pkgs2, _ = parse_declared_packages("dnf install x")
        assert not pkgs2

    def test_missing_functional_group_config_declares_nothing(self, monkeypatch):
        """Catalog-only FG deployments have no functional_group_config.yml; no error is raised."""
        host = SimpleNamespace(file=lambda _path: SimpleNamespace(is_file=False))
        monkeypatch.setattr(
            fg_non_pulp_module, "resolve_target_input_project_path", lambda _host: "/input"
        )
        declared_fn = getattr(fg_non_pulp_module, "_declared_first_boot_packages")
        pkgs, findings = declared_fn(host, "fg_web_rhel_10_2_x86_64")
        assert not pkgs
        assert not findings

    def test_nogpgcheck_flag_in_runcmd_detected_as_finding(self):
        """Install command using --nogpgcheck is detected as a security finding (C1)."""
        runcmd = ["dnf install --nogpgcheck -y insecure-agent"]
        pkgs, findings = parse_declared_packages(runcmd)
        assert pkgs == ["insecure-agent"]
        assert any("--nogpgcheck bypass" in f for f in findings)

    def test_shell_operators_and_native_packages_key(self):
        """Runcmd with chained shell commands and native packages key are parsed correctly (C6)."""
        runcmd = ["dnf install -y agent-c && systemctl enable agent-c; echo done"]
        native_pkgs = ["monitoring-agent"]
        pkgs, findings = parse_declared_packages(runcmd, packages_key=native_pkgs)
        assert "monitoring-agent" in pkgs
        assert "agent-c" in pkgs
        assert "systemctl" not in pkgs
        assert "done" not in pkgs
        assert not findings

    def test_chained_and_setopt_nogpgcheck_detected(self):
        """Chained commands and --setopt=gpgcheck=0 are detected across segments (R2-O4)."""
        runcmd = [
            "dnf makecache && dnf install -y agent-d --setopt=gpgcheck=0",
            "yum install -y agent-e --setopt=*.gpgcheck=0",
        ]
        pkgs, findings = parse_declared_packages(runcmd)
        assert "agent-d" in pkgs
        assert "agent-e" in pkgs
        assert len(findings) == 2
        assert all("--nogpgcheck bypass" in f for f in findings)


class TestNodeLevelFailureAndGpgDefaults:
    """R2-O1, R2-O2, R2-O3: Node-level failure handling, DNF defaults, and OIM resolution."""

    def test_resolve_dnf_default_gpgcheck_absent_defaults_to_false(self, monkeypatch):
        """When gpgcheck is absent in dnf.conf, default is False per dnf.conf(5) (R2-O1)."""
        host = SimpleNamespace()
        row = {"HOSTNAME": "node-1"}
        cmd_result = SimpleNamespace(rc=0, stdout="[main]\nkeepcache=1\n")
        monkeypatch.setattr(
            fg_non_pulp_module, "remote_command",
            lambda _h, _r, _cmd: cmd_result
        )

        fn = getattr(fg_non_pulp_module, "_resolve_dnf_default_gpgcheck")
        default_val, err = fn(host, row)
        assert default_val is False
        assert err is None

    def test_resolve_dnf_default_gpgcheck_unreadable_reports_not_verified(self, monkeypatch):
        """When /etc/dnf/dnf.conf cannot be read (rc!=0), it returns not verified (R2-O1)."""
        host = SimpleNamespace()
        row = {"HOSTNAME": "node-1"}
        cmd_result = SimpleNamespace(rc=1, stdout="")
        monkeypatch.setattr(
            fg_non_pulp_module, "remote_command",
            lambda _h, _r, _cmd: cmd_result
        )

        fn = getattr(fg_non_pulp_module, "_resolve_dnf_default_gpgcheck")
        default_val, err = fn(host, row)
        assert default_val is False
        assert "Failed to read /etc/dnf/dnf.conf" in err

    def test_process_node_rpm_qa_failure_returns_not_verified(self, monkeypatch):
        """rpm -qa failure returns not verified without fabricated findings (R2-O3, R2-O5)."""
        host = SimpleNamespace()
        row = {"HOSTNAME": "node-1", "EXPECTED_FUNCTIONAL_GROUP": "fg_1"}
        rpm_fail = SimpleNamespace(rc=127, stdout="")
        monkeypatch.setattr(
            fg_non_pulp_module, "remote_command",
            lambda _h, _r, _cmd: rpm_fail
        )
        monkeypatch.setattr(
            fg_non_pulp_module, "_declared_first_boot_packages",
            lambda _h, _fg: (["pkg-a"], [])
        )

        fn = getattr(fg_non_pulp_module, "_process_node_non_pulp")
        res, msg = fn(host, row, None, {}, ["192.0.2.1"])
        assert res.success is False
        assert res.origin == "unverifiable"
        assert "Failed to query installed RPMs" in res.findings[0]
        assert "✗ not verified" in msg
        assert not any("Cloud-init execution did not reach" in f for f in res.findings)

    def test_process_node_repo_read_failure_returns_not_verified(self, monkeypatch):
        """Repo listing or read failure returns not verified cleanly (R2-O3, R2-O5)."""
        host = SimpleNamespace()
        row = {"HOSTNAME": "node-1", "EXPECTED_FUNCTIONAL_GROUP": "fg_1"}

        def mock_remote(_h, _r, cmd):
            if "rpm -qa" in cmd:
                return SimpleNamespace(rc=0, stdout="pkg-a|1.0-1\n")
            if "cat /etc/dnf/dnf.conf" in cmd:
                return SimpleNamespace(rc=0, stdout="[main]\ngpgcheck=1\n")
            if "ls -1 /etc/yum.repos.d" in cmd:
                return SimpleNamespace(rc=1, stdout="")
            return SimpleNamespace(rc=0, stdout="")

        monkeypatch.setattr(fg_non_pulp_module, "remote_command", mock_remote)
        monkeypatch.setattr(
            fg_non_pulp_module, "_declared_first_boot_packages",
            lambda _h, _fg: (["pkg-a"], [])
        )

        fn = getattr(fg_non_pulp_module, "_process_node_non_pulp")
        res, msg = fn(host, row, None, {}, ["192.0.2.1"])
        assert res.success is False
        assert res.origin == "unverifiable"
        assert "✗ not verified" in msg
        assert any("No repository configuration files found" in f for f in res.findings)

    def test_resolve_oim_admin_ip_from_network_spec(self, monkeypatch):
        """OIM admin IP is extracted from network_spec admin_network (R2-O2)."""
        host = SimpleNamespace()
        net_spec_data = {
            "Networks": [
                {"admin_network": {"primary_oim_admin_ip": "192.0.2.100"}}
            ]
        }
        monkeypatch.setattr(
            fg_non_pulp_module, "resolve_target_input_project_path",
            lambda _h: "/target/input"
        )
        monkeypatch.setattr(
            fg_non_pulp_module, "read_yaml_mapping",
            lambda _h, _p: net_spec_data
        )

        fn = getattr(fg_non_pulp_module, "_resolve_oim_admin_ip")
        ip = fn(host, {})
        assert ip == "192.0.2.100"

class TestReleaseGateAndNegativeCases:
    """Release-gate and negative-case contracts (AC-013, AC-025, Req-SEC-D-1)."""

    def test_release_gate_off_skips_suite_check(self, monkeypatch):
        """Scenario: a non-release run does not claim release evidence."""
        monkeypatch.delenv("OMNIA_RELEASE_GATE", raising=False)
        result = check_fg_release_qualification_single_build(None)
        assert result["skipped"] is True
        assert result["success"] is True

    def test_release_gate_without_results_fails(self, monkeypatch):
        """Scenario: a release gate with no suite evidence is not evidenced."""
        monkeypatch.setenv("OMNIA_RELEASE_GATE", "true")
        monkeypatch.delenv("OMNIA_RELEASE_SUITE_RESULTS", raising=False)
        monkeypatch.delenv("OMNIA_CANDIDATE_BUILD_ID", raising=False)
        result = check_fg_release_qualification_single_build(None)
        assert result["success"] is False
        assert "not evidenced" in result["error"]

    def test_release_suite_passes_on_one_build(self, monkeypatch, tmp_path):
        """Scenario: All members pass on one build."""
        results = [
            {"member": m, "build_id": "b-1", "status": "passed", "job_url": f"https://job/{m}"}
            for m in RELEASE_SUITE_MEMBERS
        ]
        path = tmp_path / "suite.json"
        path.write_text(json.dumps(results), encoding="utf-8")
        monkeypatch.setenv("OMNIA_RELEASE_GATE", "true")
        monkeypatch.setenv("OMNIA_CANDIDATE_BUILD_ID", "b-1")
        monkeypatch.setenv("OMNIA_RELEASE_SUITE_RESULTS", str(path))
        assert check_fg_release_qualification_single_build(None)["success"] is True

    def test_release_suite_order_independence(self):
        """Review item R2-G3: evaluate_release_suite is independent of row order."""
        results_fwd = [
            {"member": m, "build_id": "b-1", "status": "passed", "job_url": f"https://job/{m}"}
            for m in RELEASE_SUITE_MEMBERS
        ]
        results_rev = list(reversed(results_fwd))
        acc_fwd, find_fwd = evaluate_release_suite(results_fwd, "b-1")
        acc_rev, find_rev = evaluate_release_suite(results_rev, "b-1")
        assert acc_fwd is True and acc_rev is True
        assert find_fwd == find_rev

    def test_release_suite_conflicting_attempts_rejected(self):
        """Review item R2-G3: duplicate conflicting attempts for the same member fail suite."""
        results = [
            {"member": m, "build_id": "b-1", "status": "passed", "job_url": "https://job/1"}
            for m in RELEASE_SUITE_MEMBERS
        ]
        results.append({
            "member": RELEASE_SUITE_MEMBERS[0], "build_id": "b-1",
            "status": "failed", "job_url": "https://job/1",
        })
        acc, findings = evaluate_release_suite(results, "b-1")
        assert acc is False
        assert any("conflicting attempt statuses" in f for f in findings)

    def test_release_suite_blank_build_id_rejected(self):
        """Review item R2-G3: blank or empty build_id is rejected as finding."""
        results = [
            {"member": m, "build_id": "", "status": "passed", "job_url": "https://job/1"}
            for m in RELEASE_SUITE_MEMBERS
        ]
        acc, findings = evaluate_release_suite(results, "b-1")
        assert acc is False
        assert any("empty or blank build_id" in f for f in findings)

    def test_release_suite_entry_lacking_provenance_rejected(self):
        """Review item R2-G2: suite entries without pipeline_id/job_url/report_path are rejected."""
        results = [
            {"member": m, "build_id": "b-1", "status": "passed"}
            for m in RELEASE_SUITE_MEMBERS
        ]
        acc, findings = evaluate_release_suite(results, "b-1")
        assert acc is False
        assert any("lacks run identity provenance" in f for f in findings)

    def test_release_suite_entry_invalid_provenance_rejected(self):
        """Review item R3-G3: invalid format for provenance is rejected."""
        results = [
            {"member": m, "build_id": "b-1", "status": "passed", "job_url": "invalid_format"}
            for m in RELEASE_SUITE_MEMBERS
        ]
        acc, findings = evaluate_release_suite(results, "b-1")
        assert acc is False
        assert any("invalid provenance format" in f for f in findings)

    def test_release_suite_mixed_builds_rejected(self, monkeypatch, tmp_path):
        """Scenario: Mixed-build evidence is not accepted."""
        results = [
            {"member": m, "build_id": "b-1", "status": "passed", "job_url": "https://job/1"}
            for m in RELEASE_SUITE_MEMBERS
        ]
        results[0]["build_id"] = "b-0"
        path = tmp_path / "suite.json"
        path.write_text(json.dumps(results), encoding="utf-8")
        monkeypatch.setenv("OMNIA_RELEASE_GATE", "true")
        monkeypatch.setenv("OMNIA_CANDIDATE_BUILD_ID", "b-1")
        monkeypatch.setenv("OMNIA_RELEASE_SUITE_RESULTS", str(path))
        result = check_fg_release_qualification_single_build(None)
        assert result["success"] is False
        assert "non-candidate build(s)" in result["error"]

    def test_release_suite_missing_member_rejected(self, monkeypatch, tmp_path):
        """Scenario: A required member with no result fails the suite."""
        results = [
            {"member": m, "build_id": "b-1", "status": "passed", "job_url": "https://job/1"}
            for m in RELEASE_SUITE_MEMBERS[:-1]
        ]
        path = tmp_path / "suite.json"
        path.write_text(json.dumps(results), encoding="utf-8")
        monkeypatch.setenv("OMNIA_RELEASE_GATE", "true")
        monkeypatch.setenv("OMNIA_CANDIDATE_BUILD_ID", "b-1")
        monkeypatch.setenv("OMNIA_RELEASE_SUITE_RESULTS", str(path))
        result = check_fg_release_qualification_single_build(None)
        assert result["success"] is False
        assert "missing required members" in result["error"]

    def test_pipeline_gate_off_skips(self, monkeypatch):
        """Scenario: Outside a release gate, pipeline evidence is not claimed."""
        monkeypatch.delenv("OMNIA_RELEASE_GATE", raising=False)
        assert check_fg_pipeline_evidence_dual_gitlab(None)["skipped"] is True

    def test_pipeline_missing_cadence_artifact_fails(self, monkeypatch):
        """Scenario: Gate enabled without cadence artifact reports not evidenced (R3-G1)."""
        monkeypatch.setenv("OMNIA_RELEASE_GATE", "true")
        monkeypatch.setenv("OMNIA_CANDIDATE_BUILD_ID", "b-1")
        monkeypatch.delenv("OMNIA_CADENCE_EVIDENCE_PATH", raising=False)
        res = check_fg_pipeline_evidence_dual_gitlab(None)
        assert res["success"] is False
        assert "not evidenced" in res["error"]

    def test_pipeline_both_modes_from_artifact_passes(self, monkeypatch, tmp_path):
        """Scenario: Complete cadence artifact with both modes passes (R3-G1)."""
        artifact = {
            "candidate_build_id": "b-1",
            "hosted_run": {
                "instance_url": "https://gitlab.hosted.local",
                "pipeline_id": "101",
                "stages": {"initialization": "passed", "build-images": "passed",
                           "deploy": "passed", "validate": "passed", "summary": "passed"},
                "fg_test_results": {"test_fg_expected_packages": "passed"},
            },
            "external_run": {
                "instance_url": "https://gitlab.external.local",
                "pipeline_id": "202",
                "stages": {"initialization": "passed", "build-images": "passed",
                           "deploy": "passed", "validate": "passed", "summary": "passed"},
                "fg_test_results": {"test_fg_expected_packages": "passed"},
            },
        }
        art_path = tmp_path / "cadence.json"
        art_path.write_text(json.dumps(artifact), encoding="utf-8")
        monkeypatch.setenv("OMNIA_RELEASE_GATE", "true")
        monkeypatch.setenv("OMNIA_CANDIDATE_BUILD_ID", "b-1")
        monkeypatch.setenv("OMNIA_CADENCE_EVIDENCE_PATH", str(art_path))
        assert check_fg_pipeline_evidence_dual_gitlab(None)["success"] is True

    def test_pipeline_same_instance_rejected(self, monkeypatch, tmp_path):
        """Review item R2-G1, R2-G3: Same GitLab instance URL for both modes is rejected."""
        artifact = {
            "candidate_build_id": "b-1",
            "hosted_run": {
                "instance_url": "https://gitlab.same.local",
                "pipeline_id": "101",
                "stages": {"initialization": "passed", "build-images": "passed",
                           "deploy": "passed", "validate": "passed", "summary": "passed"},
                "fg_test_results": {"test_fg_expected_packages": "passed"},
            },
            "external_run": {
                "instance_url": "https://gitlab.same.local",
                "pipeline_id": "202",
                "stages": {"initialization": "passed", "build-images": "passed",
                           "deploy": "passed", "validate": "passed", "summary": "passed"},
                "fg_test_results": {"test_fg_expected_packages": "passed"},
            },
        }
        art_path = tmp_path / "cadence.json"
        art_path.write_text(json.dumps(artifact), encoding="utf-8")
        monkeypatch.setenv("OMNIA_RELEASE_GATE", "true")
        monkeypatch.setenv("OMNIA_CANDIDATE_BUILD_ID", "b-1")
        monkeypatch.setenv("OMNIA_CADENCE_EVIDENCE_PATH", str(art_path))
        res = check_fg_pipeline_evidence_dual_gitlab(None)
        assert res["success"] is False
        assert "distinct GitLab instance" in res["error"]

    def test_pipeline_stage_failure_in_artifact_rejected(self, monkeypatch, tmp_path):
        """Review item R3-G1: Failed cadence stage in artifact rejects qualification."""
        artifact = {
            "candidate_build_id": "b-1",
            "hosted_run": {
                "instance_url": "https://gitlab.hosted.local",
                "pipeline_id": "101",
                "stages": {"initialization": "passed", "deploy": "failed",
                           "build-images": "passed", "validate": "passed", "summary": "passed"},
                "fg_test_results": {"test_fg_expected_packages": "passed"},
            },
            "external_run": {
                "instance_url": "https://gitlab.external.local",
                "pipeline_id": "202",
                "stages": {"initialization": "passed", "build-images": "passed",
                           "deploy": "passed", "validate": "passed", "summary": "passed"},
                "fg_test_results": {"test_fg_expected_packages": "passed"},
            },
        }
        art_path = tmp_path / "cadence.json"
        art_path.write_text(json.dumps(artifact), encoding="utf-8")
        monkeypatch.setenv("OMNIA_RELEASE_GATE", "true")
        monkeypatch.setenv("OMNIA_CANDIDATE_BUILD_ID", "b-1")
        monkeypatch.setenv("OMNIA_CADENCE_EVIDENCE_PATH", str(art_path))
        res = check_fg_pipeline_evidence_dual_gitlab(None)
        assert res["success"] is False
        assert "Cadence stage 'deploy' failed" in res["error"]

    def test_oim_pulp_mirror_gpgcheck_off_is_accepted(self, monkeypatch):
        """The OIM's own Pulp mirror is exempt from the customer GPG rule."""
        monkeypatch.setenv("SYSTEM_ADMIN_NIC_IPV4", "192.0.2.10")
        repos = [{
            "id": "offline", "baseurl": "https://192.0.2.10:2225/pulp/content/x/",
            "enabled": True, "gpgcheck": False
        }]
        ok, insecure, _ = verify_repository_signature_enforcement(repos)
        assert ok is True
        assert not insecure

    def test_customer_repo_gpgcheck_off_fails(self, monkeypatch):
        """Scenario: A customer repository with gpgcheck=0 fails and is named."""
        monkeypatch.setenv("SYSTEM_ADMIN_NIC_IPV4", "192.0.2.10")
        repos = [{
            "id": "customer", "baseurl": "https://repo.example.com/rhel/",
            "enabled": True, "gpgcheck": False
        }]
        ok, insecure, findings = verify_repository_signature_enforcement(repos)
        assert ok is False
        assert insecure == ["customer"]
        assert "customer" in findings[0]

    def test_pulp_path_on_other_host_is_not_exempt(self, monkeypatch):
        """Only the OIM's own mirror is exempt; a Pulp-like path on another host is not."""
        monkeypatch.setenv("SYSTEM_ADMIN_NIC_IPV4", "192.0.2.10")
        repos = [{
            "id": "spoof", "baseurl": "https://198.51.100.7:2225/pulp/content/x/",
            "enabled": True, "gpgcheck": False
        }]
        ok, insecure, _ = verify_repository_signature_enforcement(repos)
        assert ok is False
        assert insecure == ["spoof"]

    def test_unset_oim_ip_is_fail_closed(self, monkeypatch):
        """Without SYSTEM_ADMIN_NIC_IPV4 no repository is exempt."""
        monkeypatch.delenv("SYSTEM_ADMIN_NIC_IPV4", raising=False)
        repos = [{
            "id": "offline", "baseurl": "https://192.0.2.10:2225/pulp/content/x/",
            "enabled": True, "gpgcheck": False
        }]
        ok, _, _ = verify_repository_signature_enforcement(repos)
        assert ok is False


class TestAirgapNetworkTraceContracts:
    """TC-NFT-012, NFR-5: Air-gap network trace evaluator contracts."""

    def test_airgap_network_trace_success_and_breach(self):
        """Air-gap trace accepts configured hosts and flags unconfigured or Pulp hosts."""
        allowed = ["custom-repo.customer.org"]
        ok_calls = [{"host": "custom-repo.customer.org", "port": 443}]
        bad_calls = [{"host": "unauthorized.mirror.net", "port": 80}]
        pulp_calls = [
            {"host": "pulp.internal.local", "port": 24817},
            {"host": "oim.local", "port": 2225},
        ]

        compliant, findings = verify_airgap_network_trace(ok_calls, allowed)
        assert compliant is True
        assert not findings

        breached, b_findings = verify_airgap_network_trace(bad_calls, allowed)
        assert breached is False
        assert any("unconfigured external network call" in f for f in b_findings)

        pulp_breach, p_findings = verify_airgap_network_trace(pulp_calls, allowed)
        assert pulp_breach is False
        assert any("Pulp endpoint" in f for f in p_findings)

    def test_airgap_ipv6_normalization_and_explicit_port(self):
        """Review item: raw IPv6 and bracketed IPv6 with explicit port are normalized."""
        allowed = ["[2001:db8::1]:443", "[2001:db8::2]:8443"]
        calls = [
            {"host": "2001:db8:0:0:0:0:0:1", "port": 443},
            {"host": "[2001:db8::2]", "port": 8443},
        ]
        compliant, findings = verify_airgap_network_trace(calls, allowed)
        assert compliant is True
        assert not findings

    def test_airgap_malformed_destination_port_fails_safely(self):
        """Review item: malformed URL port or host port must fail without unhandled exception."""
        allowed = ["repo.example"]
        calls = [
            {"url": "https://repo.example:not_a_port/path"},
            {"host": "repo.example", "port": "invalid_port"},
        ]
        compliant, findings = verify_airgap_network_trace(calls, allowed)
        assert compliant is False
        assert any("Malformed port" in f for f in findings)
