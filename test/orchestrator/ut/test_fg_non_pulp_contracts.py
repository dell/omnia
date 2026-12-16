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
import os
import subprocess
import sys
from types import SimpleNamespace

from library.functions import fg_non_pulp_func as fg_non_pulp_module
from library.functions._dnf_repo_probe import EFFECTIVE_REPO_PROBE_SCRIPT
from library.functions.fg_non_pulp_func import (
    evaluate_non_pulp_node,
    is_customer_repository,
    parse_declared_packages,
    parse_effective_repo_probe,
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

class TestCustomerRepositorySignatureRule:
    """Req-SEC-D-1: customer repositories must enforce gpgcheck; only the OIM mirror is exempt."""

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


_AIRGAP_COVERAGE = {"candidate_build_id": "b-1", "build": True, "deploy": True, "validate": True}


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

        compliant, findings = verify_airgap_network_trace(
            ok_calls, allowed, _AIRGAP_COVERAGE, "b-1"
        )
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
        compliant, findings = verify_airgap_network_trace(calls, allowed, _AIRGAP_COVERAGE, "b-1")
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

    def test_airgap_empty_trace_without_coverage_not_verified(self):
        """Same rule as the pipeline evaluator: an uncovered empty capture is not compliant."""
        compliant, findings = verify_airgap_network_trace([], ["repo.example"])
        assert compliant is False
        assert any("Trace coverage is missing" in f for f in findings)

    def test_airgap_partial_or_foreign_coverage_rejected(self):
        """Coverage must span build, deploy and validate for the expected candidate."""
        partial = {"candidate_build_id": "b-1", "build": True}
        foreign = dict(_AIRGAP_COVERAGE, candidate_build_id="b-0")
        ok1, f1 = verify_airgap_network_trace([], ["repo.example"], partial, "b-1")
        ok2, f2 = verify_airgap_network_trace([], ["repo.example"], foreign, "b-1")
        assert ok1 is False and any("['deploy', 'validate']" in f for f in f1)
        assert ok2 is False and any("does not match expected 'b-1'" in f for f in f2)

    def test_airgap_configured_pulp_endpoint_rejected(self):
        """A configured Pulp endpoint on an allowed OIM host is still a breach."""
        calls = [{"host": "192.0.2.10", "port": 9443}, {"host": "192.0.2.10", "port": 53}]
        compliant, findings = verify_airgap_network_trace(
            calls, ["192.0.2.10"], _AIRGAP_COVERAGE, "b-1", pulp_endpoints=["192.0.2.10:9443"]
        )
        assert compliant is False
        assert sum("Pulp endpoint" in f for f in findings) == 1


def _write(root, relative, text):
    path = os.path.join(str(root), *relative.strip("/").split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _run_probe(root, extra_env=None, pythonpath=None):
    """Run the node-side probe locally against a fake filesystem root."""
    env = dict(os.environ)
    env["OMNIA_REPO_PROBE_ROOT"] = str(root)
    env.setdefault("OMNIA_REPO_PROBE_FORCE_FILES", "1")
    env.pop("PYTHONPATH", None)
    if pythonpath:
        env["PYTHONPATH"] = str(pythonpath)
    env.update(extra_env or {})
    done = subprocess.run(
        [sys.executable, "-c", EFFECTIVE_REPO_PROBE_SCRIPT],
        capture_output=True, text=True, env=env, check=False, timeout=60,
    )
    assert done.returncode == 0, done.stderr
    repos, findings = parse_effective_repo_probe(done.stdout)
    assert repos is not None, findings
    return {r["id"]: r for r in repos}, findings, done.stdout


def _probe_payload(root):
    """Run the probe in file mode and return the parsed (repos, findings), repos may be None."""
    env = dict(os.environ, OMNIA_REPO_PROBE_ROOT=str(root), OMNIA_REPO_PROBE_FORCE_FILES="1")
    env.pop("PYTHONPATH", None)
    done = subprocess.run(
        [sys.executable, "-c", EFFECTIVE_REPO_PROBE_SCRIPT],
        capture_output=True, text=True, env=env, check=False, timeout=60,
    )
    assert done.returncode == 0, done.stderr
    return parse_effective_repo_probe(done.stdout)


class TestEffectiveDnfRepositories:
    """R4/R5: V727 inspects DNF's effective repositories, not only /etc/yum.repos.d."""

    def test_unsafe_repo_in_other_default_reposdir_is_caught(self, tmp_path):
        """Safe repo in /etc/yum.repos.d plus gpgcheck=0 repo in /etc/yum/repos.d -> caught."""
        _write(tmp_path, "/etc/dnf/dnf.conf", "[main]\ngpgcheck=1\n")
        _write(tmp_path, "/etc/yum.repos.d/safe.repo",
               "[safe]\nbaseurl=https://repo.example.com/safe\ngpgcheck=1\n")
        _write(tmp_path, "/etc/yum/repos.d/unsafe.repo",
               "[unsafe]\nbaseurl=https://repo.example.com/unsafe\ngpgcheck=0\n")

        repos, findings, _ = _run_probe(tmp_path)
        secure, insecure, _ = verify_repository_signature_enforcement(list(repos.values()))

        assert not findings
        assert set(repos) == {"safe", "unsafe"}
        assert secure is False
        assert insecure == ["unsafe"]

    def test_configured_reposdir_replaces_the_default_directories(self, tmp_path):
        """reposdir override: DNF reads only the configured directory, so only it is judged."""
        _write(tmp_path, "/etc/dnf/dnf.conf", "[main]\ngpgcheck=1\nreposdir=/opt/customer/repos\n")
        _write(tmp_path, "/etc/yum.repos.d/safe.repo",
               "[safe]\nbaseurl=https://repo.example.com/safe\ngpgcheck=1\n")
        _write(tmp_path, "/opt/customer/repos/unsafe.repo",
               "[unsafe]\nbaseurl=https://repo.example.com/unsafe\ngpgcheck=0\n")

        repos, _, _ = _run_probe(tmp_path)
        secure, insecure, _ = verify_repository_signature_enforcement(list(repos.values()))

        assert set(repos) == {"unsafe"}
        assert secure is False and insecure == ["unsafe"]

    def test_gpgcheck_inherits_main_and_dnf_default(self, tmp_path):
        """[main] gpgcheck=0 is inherited; with no [main] gpgcheck DNF's default (False) applies."""
        _write(tmp_path, "/etc/dnf/dnf.conf", "[main]\ngpgcheck=0\n")
        _write(tmp_path, "/etc/yum.repos.d/a.repo", "[a]\nbaseurl=https://r/a\n")
        repos, _, _ = _run_probe(tmp_path)
        assert repos["a"]["gpgcheck"] is False

        _write(tmp_path, "/etc/dnf/dnf.conf", "[main]\nkeepcache=1\n")
        repos, _, _ = _run_probe(tmp_path)
        assert repos["a"]["gpgcheck"] is False

        _write(tmp_path, "/etc/dnf/dnf.conf", "[main]\ngpgcheck=1\n")
        repos, _, _ = _run_probe(tmp_path)
        assert repos["a"]["gpgcheck"] is True

    def test_repository_defined_in_dnf_conf_is_included(self, tmp_path):
        """A repository section inside dnf.conf itself is part of the effective set."""
        _write(tmp_path, "/etc/dnf/dnf.conf",
               "[main]\ngpgcheck=1\n\n[inline]\nbaseurl=https://r/inline\ngpgcheck=0\n")

        repos, _, _ = _run_probe(tmp_path)

        assert "main" not in repos
        assert repos["inline"]["gpgcheck"] is False

    def test_duplicate_repo_id_across_files_is_reported(self, tmp_path):
        """The same repository ID in two files is reported (R2-O9)."""
        _write(tmp_path, "/etc/yum.repos.d/one.repo", "[dup]\nbaseurl=https://r/1\ngpgcheck=1\n")
        _write(tmp_path, "/etc/distro.repos.d/two.repo", "[dup]\nbaseurl=https://r/2\ngpgcheck=1\n")

        _, findings, _ = _run_probe(tmp_path)

        assert any("Duplicate repository id 'dup'" in f for f in findings)

    def test_unparsable_repo_file_is_reported(self, tmp_path):
        """A malformed .repo file is a finding, not a silent skip."""
        _write(tmp_path, "/etc/yum.repos.d/bad.repo", "baseurl=https://r/no-section\n")

        _, findings, _ = _run_probe(tmp_path)

        assert any("Cannot parse" in f and "bad.repo" in f for f in findings)

    def test_dnf_api_is_preferred_when_available(self, tmp_path):
        """With the DNF Python API present the probe reports DNF's own effective values."""
        fake = tmp_path / "fakepkgs" / "dnf"
        fake.mkdir(parents=True)
        (fake / "__init__.py").write_text(
            "class _Repo:\n"
            "    def __init__(self, rid, gpg):\n"
            "        self.id, self.enabled, self.gpgcheck = rid, True, gpg\n"
            "        self.baseurl = ['https://r/' + rid]\n"
            "        self.mirrorlist, self.metalink = None, None\n"
            "class _Repos:\n"
            "    def all(self):\n"
            "        return [_Repo('api-safe', True), _Repo('api-unsafe', False)]\n"
            "class _Conf:\n"
            "    def read(self):\n"
            "        return None\n"
            "class Base:\n"
            "    def __init__(self):\n"
            "        self.conf, self.repos = _Conf(), _Repos()\n"
            "    def read_all_repos(self):\n"
            "        return None\n",
            encoding="utf-8",
        )

        repos, _, stdout = _run_probe(
            tmp_path, {"OMNIA_REPO_PROBE_FORCE_FILES": "0"}, tmp_path / "fakepkgs"
        )

        assert '"source": "dnf-api"' in stdout
        assert repos["api-unsafe"]["gpgcheck"] is False
        assert repos["api-safe"]["gpgcheck"] is True

    def test_probe_output_validation(self):
        """Missing, invalid or malformed probe output leaves the node not verified."""
        marker = "OMNIA_EFFECTIVE_REPOS="
        assert parse_effective_repo_probe("noise only")[0] is None
        assert parse_effective_repo_probe(marker + "{not json")[0] is None
        assert parse_effective_repo_probe(marker + json.dumps({"repos": [{"id": ""}]}))[0] is None
        repos, findings = parse_effective_repo_probe(
            "warning\n" + marker + json.dumps(
                {"source": "files", "complete": True, "repos": [], "findings": ["f1"]})
        )
        assert repos == [] and findings == ["f1"]
        assert parse_effective_repo_probe(
            marker + json.dumps({"source": "other", "complete": True, "repos": []}))[0] is None
        assert parse_effective_repo_probe(
            marker + json.dumps({"source": "files", "repos": []}))[0] is None

    def test_dnf5_repository_override_is_not_verified(self, tmp_path):
        """R6: a DNF5 override (config-manager setopt) the file view ignores is not a pass."""
        _write(tmp_path, "/etc/dnf/dnf.conf", "[main]\ngpgcheck=1\n")
        _write(tmp_path, "/etc/yum.repos.d/safe.repo",
               "[safe]\nbaseurl=https://repo.example.com/safe\ngpgcheck=1\n")
        _write(tmp_path, "/etc/dnf/repos.override.d/99-config_manager.repo",
               "[safe]\ngpgcheck=0\n")

        repos, findings = _probe_payload(tmp_path)

        assert repos is None
        assert any("not verified" in f and "repos.override.d" in f for f in findings)

    def test_dnf5_binary_makes_file_view_incomplete(self, tmp_path):
        """R6: on a DNF5 node without the DNF4 API the file view is never trusted."""
        _write(tmp_path, "/etc/yum.repos.d/safe.repo",
               "[safe]\nbaseurl=https://repo.example.com/safe\ngpgcheck=1\n")
        _write(tmp_path, "/usr/bin/dnf5", "#!/bin/sh\n")

        repos, findings = _probe_payload(tmp_path)

        assert repos is None
        assert any("/usr/bin/dnf5" in f for f in findings)


class TestNotVerifiedNodes:
    """R2-O5 / R5: nodes that cannot be inspected fail without fabricated stage results."""

    def test_probe_failure_returns_not_verified(self, monkeypatch):
        """A failing effective-repository probe marks the node not verified."""
        def remote(_h, _r, cmd):
            if "rpm -qa" in cmd:
                return SimpleNamespace(rc=0, stdout="pkg-a|1.0-1\n")
            return SimpleNamespace(rc=127, stdout="")
        monkeypatch.setattr(fg_non_pulp_module, "remote_command", remote)
        monkeypatch.setattr(fg_non_pulp_module, "_declared_first_boot_packages",
                            lambda _h, _fg: ([], []))

        fn = getattr(fg_non_pulp_module, "_process_node_non_pulp")
        res, msg = fn(SimpleNamespace(), {"HOSTNAME": "n1", "EXPECTED_FUNCTIONAL_GROUP": "fg_1"},
                      None, {}, ["192.0.2.1"])

        assert res.success is False and res.verified is False
        assert "Effective DNF repository probe failed (exit 127)" in msg

    def test_node_without_repositories_returns_not_verified(self, monkeypatch):
        """A probe that finds no repositories at all leaves the node not verified."""
        marker = "OMNIA_EFFECTIVE_REPOS="

        def remote(_h, _r, cmd):
            if "rpm -qa" in cmd:
                return SimpleNamespace(rc=0, stdout="pkg-a|1.0-1\n")
            return SimpleNamespace(rc=0, stdout=marker + json.dumps(
                {"source": "dnf-api", "complete": True, "repos": []}))
        monkeypatch.setattr(fg_non_pulp_module, "remote_command", remote)
        monkeypatch.setattr(fg_non_pulp_module, "_declared_first_boot_packages",
                            lambda _h, _fg: ([], []))

        fn = getattr(fg_non_pulp_module, "_process_node_non_pulp")
        res, msg = fn(SimpleNamespace(), {"HOSTNAME": "n1", "EXPECTED_FUNCTIONAL_GROUP": "fg_1"},
                      None, {}, ["192.0.2.1"])

        assert res.verified is False
        assert "No DNF repositories are configured" in msg

    def test_not_verified_record_does_not_claim_service_or_cloud_init_failure(self):
        """The node record fails packages and marks unchecked stages as not evaluated."""
        res = getattr(fg_non_pulp_module, "_not_verified_result")(
            {"HOSTNAME": "n1"}, "fg_1", "probe failed"
        )

        stages = res.to_node_record().stages

        assert stages["packages"]["result"] == "failed"
        assert stages["packages"]["findings"] == ["probe failed"]
        assert stages["services"] == {"result": "not_evaluated", "findings": []}
        assert stages["cloud_init"] == {"result": "not_evaluated", "findings": []}

    def test_unresolved_oim_address_is_not_verified(self, monkeypatch):
        """Without an OIM admin address no node is judged; the check is not verified."""
        monkeypatch.setattr(fg_non_pulp_module, "load_runtime_context",
                            lambda _h: {"rows": [{"HOSTNAME": "n1",
                                                  "EXPECTED_FUNCTIONAL_GROUP": "fg_1"}]})
        monkeypatch.setattr(fg_non_pulp_module, "resolve_fg_scope", lambda _s, rows: rows)
        monkeypatch.setattr(fg_non_pulp_module, "_resolve_build_status", lambda _h: None)
        monkeypatch.setattr(fg_non_pulp_module, "_resolve_oim_admin_ip", lambda _h, _c: "")

        result = fg_non_pulp_module.check_fg_non_pulp_repositories(SimpleNamespace())

        assert result["success"] is False
        assert "Unable to resolve OIM admin address" in str(result["details"]["fields"])


class TestOimPulpMirrorExemption:
    """Only the OIM's own Pulp mirror is exempt from the customer GPG rule."""

    def test_oim_pulp_mirror_gpgcheck_off_is_accepted(self, monkeypatch):
        """The OIM mirror (admin address + /pulp/content/) may run with gpgcheck=0."""
        monkeypatch.delenv("SYSTEM_ADMIN_NIC_IPV4", raising=False)
        repos = [{"id": "offline", "baseurl": "https://192.0.2.10:2225/pulp/content/x/",
                  "enabled": True, "gpgcheck": False}]
        ok, insecure, _ = verify_repository_signature_enforcement(repos, ["192.0.2.10"])
        assert ok is True and not insecure

    def test_pulp_path_on_other_host_is_not_exempt(self, monkeypatch):
        """A Pulp-like path on another host is a customer repository."""
        monkeypatch.delenv("SYSTEM_ADMIN_NIC_IPV4", raising=False)
        repos = [{"id": "spoof", "baseurl": "https://198.51.100.7:2225/pulp/content/x/",
                  "enabled": True, "gpgcheck": False}]
        ok, insecure, _ = verify_repository_signature_enforcement(repos, ["192.0.2.10"])
        assert ok is False and insecure == ["spoof"]

    def test_unset_oim_address_is_fail_closed(self, monkeypatch):
        """Without any OIM address no repository is exempt."""
        monkeypatch.delenv("SYSTEM_ADMIN_NIC_IPV4", raising=False)
        repos = [{"id": "offline", "baseurl": "https://192.0.2.10:2225/pulp/content/x/",
                  "enabled": True, "gpgcheck": False}]
        ok, _, _ = verify_repository_signature_enforcement(repos)
        assert ok is False

    def test_mixed_baseurls_or_mirrorlist_are_not_exempt(self, monkeypatch):
        """A repository is exempt only when every source is the OIM Pulp mirror."""
        monkeypatch.delenv("SYSTEM_ADMIN_NIC_IPV4", raising=False)
        oim = ["192.0.2.10"]
        mixed = {"baseurl": "https://192.0.2.10:2225/pulp/content/x/ https://evil.example/x/"}
        mirror = {"baseurl": "https://192.0.2.10:2225/pulp/content/x/",
                  "mirrorlist": "https://evil.example/list"}
        only_oim = {"baseurl": "https://192.0.2.10:2225/pulp/content/a/ "
                               "https://192.0.2.10:2225/pulp/content/b/"}
        assert is_customer_repository(mixed, oim) is True
        assert is_customer_repository(mirror, oim) is True
        assert is_customer_repository(only_oim, oim) is False
