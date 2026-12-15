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

from types import SimpleNamespace

from library.functions import fg_non_pulp_func as fg_non_pulp_module
from library.functions.fg_non_pulp_func import (
    evaluate_non_pulp_node,
    parse_declared_packages,
    parse_yum_repo_configuration,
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
