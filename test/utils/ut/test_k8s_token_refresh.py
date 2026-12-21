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

"""Unit tests and structural contracts for k8s_token_refresh utility role."""

# pylint: disable=missing-function-docstring,redefined-outer-name

import re
from pathlib import Path
import yaml
import pytest


REPO_ROOT = Path(__file__).resolve().parents[3]
UTILS_DIR = REPO_ROOT / "src" / "utils"
PLAYBOOKS_DIR = UTILS_DIR / "playbooks"
ROLES_DIR = UTILS_DIR / "roles"
ROLE_DIR = ROLES_DIR / "k8s_token_refresh"


# =========================================================================
# Fixtures
# =========================================================================

@pytest.fixture
def standalone_playbook():
    """Load the standalone refresh_k8s_tokens.yml playbook."""
    path = PLAYBOOKS_DIR / "refresh_k8s_tokens.yml"
    assert path.is_file(), f"Missing playbook: {path}"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture
def utils_playbook():
    """Load the master utils.yml playbook."""
    path = PLAYBOOKS_DIR / "utils.yml"
    assert path.is_file(), f"Missing playbook: {path}"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture
def role_tasks():
    """Load tasks/main.yml from k8s_token_refresh role."""
    path = ROLE_DIR / "tasks" / "main.yml"
    assert path.is_file(), f"Missing role tasks: {path}"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture
def role_defaults():
    """Load defaults/main.yml from k8s_token_refresh role."""
    path = ROLE_DIR / "defaults" / "main.yml"
    assert path.is_file(), f"Missing role defaults: {path}"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture
def role_vars():
    """Load vars/main.yml from k8s_token_refresh role."""
    path = ROLE_DIR / "vars" / "main.yml"
    assert path.is_file(), f"Missing role vars: {path}"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture
def generate_join_tasks():
    """Load tasks/generate_join_config.yml."""
    path = ROLE_DIR / "tasks" / "generate_join_config.yml"
    assert path.is_file(), f"Missing task file: {path}"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture
def distribute_tasks():
    """Load tasks/distribute_join_files.yml."""
    path = ROLE_DIR / "tasks" / "distribute_join_files.yml"
    assert path.is_file(), f"Missing task file: {path}"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


@pytest.fixture
def utils_setup_vars():
    """Load vars/main.yml from utils_setup role."""
    path = ROLES_DIR / "utils_setup" / "vars" / "main.yml"
    assert path.is_file(), f"Missing utils_setup vars: {path}"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


# =========================================================================
# AC1: Playbook and Tag Contracts
# =========================================================================

class TestPlaybookContracts:
    """Verify playbook structure and tag wiring."""

    def test_standalone_playbook_has_correct_tag(self, standalone_playbook):
        """Standalone playbook must have 'refresh_k8s_tokens' tag, NOT 'never'."""
        assert len(standalone_playbook) >= 1
        play = standalone_playbook[0]
        tags = play.get("tags", [])
        assert "never" not in tags, (
            "Standalone refresh_k8s_tokens.yml must not contain 'never' tag; "
            "only utils.yml should use 'never'."
        )
        assert "refresh_k8s_tokens" in tags

    def test_standalone_playbook_uses_correct_role(self, standalone_playbook):
        """Standalone playbook must reference k8s_token_refresh role."""
        play = standalone_playbook[0]
        roles = play.get("roles", [])
        role_names = [
            r if isinstance(r, str) else r.get("role", "")
            for r in roles
        ]
        assert "k8s_token_refresh" in role_names

    def test_utils_entrypoint_imports_refresh_playbook(self, utils_playbook):
        """utils.yml must import refresh_k8s_tokens.yml with 'never' + tag."""
        import_entry = None
        for play in utils_playbook:
            if "ansible.builtin.import_playbook" in play:
                target = play["ansible.builtin.import_playbook"]
                if "refresh_k8s_tokens.yml" in target:
                    import_entry = play
                    break
        assert import_entry is not None, (
            "utils.yml must import refresh_k8s_tokens.yml"
        )
        tags = import_entry.get("tags", [])
        assert "never" in tags, "Import in utils.yml must have 'never' tag"
        assert "refresh_k8s_tokens" in tags

    def test_utils_setup_supported_tags(self, utils_setup_vars):
        """utils_setup supported_tags must include 'refresh_k8s_tokens'."""
        supported = utils_setup_vars.get("supported_tags", [])
        assert "refresh_k8s_tokens" in supported


# =========================================================================
# AC2: Role Structure and Defaults
# =========================================================================

class TestRoleStructure:
    """Verify role file structure, defaults, and metadata."""

    def test_role_directory_exists(self):
        assert ROLE_DIR.is_dir()

    def test_required_files_exist(self):
        """All required role files must be present."""
        required = [
            "tasks/main.yml",
            "tasks/generate_join_config.yml",
            "tasks/distribute_join_files.yml",
            "defaults/main.yml",
            "vars/main.yml",
            "meta/main.yml",
        ]
        for rel in required:
            path = ROLE_DIR / rel
            assert path.is_file(), f"Missing: {path}"

    def test_defaults_has_operator_overrides(self, role_defaults):
        """Role defaults must define all operator-overridable variables."""
        required_vars = [
            "k8s_control_plane_ip",
            "target_nodes",
            "pxe_mapping_path",
            "omnia_config_path",
            "k8s_bootstrap_token_ttl",
        ]
        for var in required_vars:
            assert var in role_defaults, f"Missing default: {var}"

    def test_defaults_does_not_contain_internal_constants(self, role_defaults):
        """Internal constants must NOT be in defaults (they belong in vars)."""
        internal_vars = [
            "k8s_join_base",
            "k8s_apiserver_lb_port",
            "kubeadm_patch_dir",
            "k8s_cp_ssh_key",
            "k8s_cp_ssh_timeout",
        ]
        for var in internal_vars:
            assert var not in role_defaults, (
                f"Internal constant '{var}' must be in vars/main.yml, not defaults/main.yml"
            )

    def test_vars_has_internal_constants(self, role_vars):
        """Role vars must define all internal constants."""
        required_vars = [
            "k8s_join_base",
            "k8s_apiserver_lb_port",
            "kubeadm_patch_dir",
            "k8s_cp_ssh_key",
            "k8s_cp_ssh_timeout",
            "k8s_client_mount_path_fallback",
        ]
        for var in required_vars:
            assert var in role_vars, f"Missing vars constant: {var}"

    def test_defaults_empty_string_for_auto_detect(self, role_defaults):
        """Auto-detect variables must default to empty string."""
        assert role_defaults["k8s_control_plane_ip"] == ""
        assert role_defaults["target_nodes"] == ""
        assert role_defaults["pxe_mapping_path"] == ""
        assert role_defaults["omnia_config_path"] == ""

    def test_vars_join_base_is_tmpfs(self, role_vars):
        """Join files must be in /run (tmpfs) for VRT-68125 compliance."""
        assert role_vars["k8s_join_base"].startswith("/run/")

    def test_defaults_ttl_empty_for_config_read(self, role_defaults):
        """TTL defaults to empty so it reads from omnia_config.yml."""
        assert role_defaults["k8s_bootstrap_token_ttl"] == ""

    def test_meta_has_valid_galaxy_info(self):
        """Role meta must have valid galaxy_info."""
        meta_path = ROLE_DIR / "meta" / "main.yml"
        with open(meta_path, encoding="utf-8") as f:
            meta = yaml.safe_load(f)
        assert "galaxy_info" in meta
        gi = meta["galaxy_info"]
        assert gi["role_name"] == "k8s_token_refresh"
        assert gi["namespace"] == "omnia"
        assert gi["license"] == "Apache-2.0"


# =========================================================================
# AC3: Task Flow Contracts (Step-by-Step)
# =========================================================================

class TestTaskFlow:
    """Verify the main task flow implements all 13 design steps."""

    @staticmethod
    def _task_names(tasks):
        return [t.get("name", "") for t in tasks]

    def test_step1_resolves_environment(self, role_tasks):
        names = self._task_names(role_tasks)
        assert any("Resolve project paths" in n for n in names)
        assert any("Resolve input file paths" in n for n in names)
        assert any("Read omnia_config" in n for n in names)

    def test_step1_resolves_storage_config(self, role_tasks):
        """k8s_client_mount_path must be resolved from storage_config.yml."""
        names = self._task_names(role_tasks)
        assert any("storage_config.yml exists" in n for n in names)
        assert any("Read storage_config" in n for n in names)
        assert any("nfs_storage_name" in n for n in names)
        assert any("k8s_client_mount_path from storage_config" in n for n in names)

    def test_step1_validates_ttl_nonzero(self, role_tasks):
        names = self._task_names(role_tasks)
        assert any("TTL is non-zero" in n or "VRT-68125" in n for n in names)

    def test_step2_discovers_cp_ips(self, role_tasks):
        names = self._task_names(role_tasks)
        assert any("Extract all control-plane IPs" in n for n in names)
        assert any("Identify first CP and additional CPs" in n for n in names)

    def test_step3_cp_failover(self, role_tasks):
        names = self._task_names(role_tasks)
        assert any("Probe all CPs" in n for n in names)
        assert any("kube-apiserver health" in n for n in names)
        assert any("Select first CP with healthy apiserver" in n for n in names)
        assert any("Fail if no healthy control plane" in n for n in names)

    def test_step3_adds_dynamic_host(self, role_tasks):
        add_host = next(
            (t for t in role_tasks if "Add active CP as dynamic host" in t.get("name", "")),
            None,
        )
        assert add_host is not None
        host_def = add_host.get("ansible.builtin.add_host", {})
        assert host_def.get("name") == "k8s_active_cp"

    def test_step4_discovers_workers_and_candidates(self, role_tasks):
        names = self._task_names(role_tasks)
        assert any("Extract worker IPs" in n for n in names)
        assert any("Build candidate node list" in n for n in names)
        assert any("IP-to-role mapping" in n for n in names)

    def test_step5_filters_target_nodes(self, role_tasks):
        names = self._task_names(role_tasks)
        assert any("Filter to operator-specified target nodes" in n for n in names)
        assert any("cluster_initialized markers" in n for n in names)
        assert any("Filter to unjoined nodes" in n for n in names)
        assert any("Exit cleanly" in n or "nothing to do" in n.lower() for n in names)

    def test_step6_classifies_roles(self, role_tasks):
        names = self._task_names(role_tasks)
        assert any("Classify target nodes" in n for n in names)

    def test_step7_revokes_stale_tokens(self, role_tasks):
        names = self._task_names(role_tasks)
        assert any("List existing bootstrap tokens" in n for n in names)
        assert any("Revoke stale bootstrap tokens" in n for n in names)

    def test_step8_computes_ca_hash(self, role_tasks):
        ca_hash_task = next(
            (t for t in role_tasks if "Compute CA certificate hash" in t.get("name", "")),
            None,
        )
        assert ca_hash_task is not None
        assert ca_hash_task.get("delegate_to") == "k8s_active_cp"
        # Verify it's a read-only openssl operation
        cmd = str(ca_hash_task.get("ansible.builtin.shell", {}).get("cmd", ""))
        assert "openssl x509 -pubkey" in cmd
        assert ca_hash_task.get("changed_when") is False

    def test_step9_detects_haproxy_mode(self, role_tasks):
        names = self._task_names(role_tasks)
        assert any("HAProxy" in n for n in names)
        assert any("API endpoint based on mode" in n for n in names)

    def test_step10_upload_certs_conditional(self, role_tasks):
        upload_task = next(
            (t for t in role_tasks if "Upload certificates" in t.get("name", "")),
            None,
        )
        assert upload_task is not None
        assert upload_task.get("delegate_to") == "k8s_active_cp"
        # Must be conditional on CP targets existing
        when = str(upload_task.get("when", ""))
        assert "target_cps" in when

    def test_step11_generates_per_node_configs(self, role_tasks):
        gen_task = next(
            (t for t in role_tasks if "Generate join config for each target" in t.get("name", "")),
            None,
        )
        assert gen_task is not None
        include = gen_task.get("ansible.builtin.include_tasks", "")
        assert "generate_join_config.yml" in include

    def test_step12_distributes_to_other_cps(self, role_tasks):
        dist_task = next(
            (t for t in role_tasks if "Distribute join files to other healthy CPs" in t.get("name", "")),
            None,
        )
        assert dist_task is not None
        include = dist_task.get("ansible.builtin.include_tasks", "")
        assert "distribute_join_files.yml" in include

    def test_step13_summary_output(self, role_tasks):
        names = self._task_names(role_tasks)
        assert any("summary" in n.lower() or "Summary" in n for n in names)


# =========================================================================
# AC4: Join Config Generation Contracts
# =========================================================================

class TestJoinConfigGeneration:
    """Verify generate_join_config.yml task structure."""

    @staticmethod
    def _task_names(tasks):
        return [t.get("name", "") for t in tasks]

    def test_creates_fresh_token_per_node(self, generate_join_tasks):
        token_task = next(
            (t for t in generate_join_tasks if "fresh bootstrap token" in t.get("name", "")),
            None,
        )
        assert token_task is not None
        cmd = str(token_task.get("ansible.builtin.command", {}).get("cmd", ""))
        assert "kubeadm token create" in cmd
        assert "--ttl" in cmd

    def test_writes_worker_config(self, generate_join_tasks):
        worker_task = next(
            (t for t in generate_join_tasks if "Write worker JoinConfiguration" in t.get("name", "")),
            None,
        )
        assert worker_task is not None
        content = str(worker_task.get("ansible.builtin.copy", {}).get("content", ""))
        assert "JoinConfiguration" in content
        assert "apiServerEndpoint" in content
        assert "caCertHashes" in content
        assert "criSocket" in content
        # Must NOT have controlPlane block
        assert "controlPlane" not in content

    def test_writes_cp_config_with_certificate_key(self, generate_join_tasks):
        cp_task = next(
            (t for t in generate_join_tasks if "Write control-plane JoinConfiguration" in t.get("name", "")),
            None,
        )
        assert cp_task is not None
        content = str(cp_task.get("ansible.builtin.copy", {}).get("content", ""))
        assert "JoinConfiguration" in content
        assert "controlPlane" in content
        assert "certificateKey" in content
        assert "localAPIEndpoint" in content
        assert "advertiseAddress" in content

    def test_join_files_have_correct_permissions(self, generate_join_tasks):
        """Join files must be 0600 root:root (VRT-68125)."""
        write_tasks = [
            t for t in generate_join_tasks
            if "JoinConfiguration" in t.get("name", "")
        ]
        for task in write_tasks:
            copy_def = task.get("ansible.builtin.copy", {})
            assert copy_def.get("mode") == "0600"
            assert copy_def.get("owner") == "root"
            assert copy_def.get("group") == "root"

    def test_haproxy_mode_includes_port_10250_conditionally(self, generate_join_tasks):
        """Port-10250 must appear inside a Jinja conditional on _tr_haproxy_mode."""
        for task in generate_join_tasks:
            content = str(task.get("ansible.builtin.copy", {}).get("content", ""))
            if "JoinConfiguration" in content and "Port-10250" in content:
                # Port-10250 must be gated by haproxy_mode conditional
                assert "_tr_haproxy_mode" in content, (
                    "Port-10250 must be conditional on _tr_haproxy_mode, "
                    "not unconditionally present"
                )
                # Verify the conditional is a Jinja if block
                assert "{% if _tr_haproxy_mode %}" in content, (
                    "Port-10250 must be inside '{% if _tr_haproxy_mode %}' block"
                )

    def test_cp_config_includes_patches_directory(self, generate_join_tasks):
        """CP join configs must include patches directory."""
        cp_task = next(
            (t for t in generate_join_tasks if "Write control-plane JoinConfiguration" in t.get("name", "")),
            None,
        )
        content = str(cp_task.get("ansible.builtin.copy", {}).get("content", ""))
        assert "patches" in content
        assert "kubeadm_patch_dir" in content


# =========================================================================
# AC5: Distribution Contracts
# =========================================================================

class TestDistribution:
    """Verify distribute_join_files.yml task structure."""

    def test_checks_ssh_reachability(self, distribute_tasks):
        probe_task = next(
            (t for t in distribute_tasks if "SSH reachability" in t.get("name", "")),
            None,
        )
        assert probe_task is not None
        assert probe_task.get("ignore_errors") is True

    def test_warns_on_unreachable_cp(self, distribute_tasks):
        warn_task = next(
            (t for t in distribute_tasks if "Warn" in t.get("name", "")),
            None,
        )
        assert warn_task is not None

    def test_uses_native_ansible_for_distribution(self, distribute_tasks):
        """Distribution must use native Ansible modules (slurp + copy), not raw scp."""
        # Look for slurp (read from active CP) and copy (write to target CP) in block
        slurp_found = False
        copy_found = False
        raw_scp_found = False
        for task in distribute_tasks:
            # Check inside block
            for child in task.get("block", []):
                if "ansible.builtin.slurp" in child:
                    slurp_found = True
                if "ansible.builtin.copy" in child:
                    copy_found = True
                cmd = str(child.get("ansible.builtin.command", {}).get("cmd", ""))
                if "scp" in cmd:
                    raw_scp_found = True
        assert slurp_found, "Distribution must use ansible.builtin.slurp to read join files"
        assert copy_found, "Distribution must use ansible.builtin.copy to write join files"
        assert not raw_scp_found, "Distribution must NOT use raw scp command"

    def test_no_raw_ssh_in_distribution(self, distribute_tasks):
        """Distribution must NOT use raw ssh commands."""
        for task in distribute_tasks:
            for child in task.get("block", []):
                cmd = str(child.get("ansible.builtin.command", {}).get("cmd", ""))
                assert "ssh -i" not in cmd, "Must use delegate_to with ansible.builtin.file, not raw ssh"


# =========================================================================
# AC6: Behavioral Verification (testing real task/template artifacts)
# =========================================================================

class TestBehavioralVerification:
    """Verify role behavior by inspecting real task files and templates."""

    def test_cp_detection_uses_selectattr_search(self, role_tasks):
        """CP detection task must use selectattr with 'service_kube_control_plane'."""
        cp_task = next(
            (t for t in role_tasks if "Extract all control-plane IPs" in t.get("name", "")),
            None,
        )
        assert cp_task is not None
        fact = str(cp_task.get("ansible.builtin.set_fact", {}).get("_tr_all_cp_ips", ""))
        assert "service_kube_control_plane" in fact
        assert "ADMIN_IP" in fact

    def test_candidate_list_excludes_first_cp(self, role_tasks):
        """Candidate list is workers + additional CPs (first CP excluded)."""
        build_task = next(
            (t for t in role_tasks if "Build candidate node list" in t.get("name", "")),
            None,
        )
        assert build_task is not None
        fact = str(build_task.get("ansible.builtin.set_fact", {}).get("_tr_candidate_nodes", ""))
        assert "_tr_worker_ips" in fact
        assert "_tr_additional_cp_ips" in fact
        # Verify first CP is separated from additional CPs
        id_task = next(
            (t for t in role_tasks if "Identify first CP and additional CPs" in t.get("name", "")),
            None,
        )
        assert id_task is not None
        facts = id_task.get("ansible.builtin.set_fact", {})
        assert "_tr_all_cp_ips | first" in str(facts.get("_tr_first_cp_ip", ""))
        assert "_tr_all_cp_ips[1:]" in str(facts.get("_tr_additional_cp_ips", ""))

    def test_ip_role_mapping_uses_functional_group(self, role_tasks):
        """IP-to-role mapping must classify based on FUNCTIONAL_GROUP_NAME."""
        map_task = next(
            (t for t in role_tasks if "Build IP-to-role mapping" in t.get("name", "")),
            None,
        )
        assert map_task is not None
        fact = str(map_task.get("ansible.builtin.set_fact", {}).get("_tr_ip_role_map", ""))
        assert "service_kube_control_plane" in fact
        assert "control_plane" in fact
        assert "worker" in fact

    def test_target_filtering_uses_intersect(self, role_tasks):
        """Operator-specified target filtering uses Jinja intersect filter."""
        filter_task = next(
            (t for t in role_tasks if "Filter to operator-specified target nodes" in t.get("name", "")),
            None,
        )
        assert filter_task is not None
        fact = str(filter_task.get("ansible.builtin.set_fact", {}).get("_tr_target_list", ""))
        assert "intersect" in fact or "split" in fact
        # Must be conditional on target_nodes being set
        when = str(filter_task.get("when", ""))
        assert "target_nodes" in when

    def test_marker_filtering_uses_stat(self, role_tasks):
        """Marker-based filtering must use stat to check cluster_initialized files."""
        marker_task = next(
            (t for t in role_tasks if "cluster_initialized markers" in t.get("name", "")),
            None,
        )
        assert marker_task is not None
        stat_path = str(marker_task.get("ansible.builtin.stat", {}).get("path", ""))
        assert "cluster_initialized" in stat_path
        # Runs only when target_nodes is not specified
        when = str(marker_task.get("when", ""))
        assert "target_nodes" in when

    def test_cp_failover_two_stage_probe(self, role_tasks):
        """CP failover must have two stages: SSH reachability then apiserver health."""
        # Stage 1: SSH probe
        ssh_task = next(
            (t for t in role_tasks if "Probe all CPs for SSH reachability" in t.get("name", "")),
            None,
        )
        assert ssh_task is not None
        assert ssh_task.get("ansible.builtin.wait_for") is not None
        wf = ssh_task["ansible.builtin.wait_for"]
        assert wf.get("port") == 22

        # Stage 2: apiserver health
        api_task = next(
            (t for t in role_tasks if "kube-apiserver health" in t.get("name", "")),
            None,
        )
        assert api_task is not None
        cmd = str(api_task.get("ansible.builtin.command", {}).get("cmd", ""))
        assert "kubectl" in cmd
        assert "/readyz" in cmd
        assert api_task.get("delegate_to") is not None

    def test_cp_failover_selection_uses_rc_zero(self, role_tasks):
        """Active CP selection picks the first result with rc == 0."""
        select_task = next(
            (t for t in role_tasks if "Select first CP with healthy apiserver" in t.get("name", "")),
            None,
        )
        assert select_task is not None
        fact = str(select_task.get("ansible.builtin.set_fact", {}).get("_tr_active_cp_ip", ""))
        assert "equalto" in fact and "0" in fact
        assert "first" in fact

    def test_no_raw_ssh_for_health_check(self, role_tasks):
        """API health check must NOT use raw ssh command."""
        health_task = next(
            (t for t in role_tasks if "kube-apiserver health" in t.get("name", "")),
            None,
        )
        assert health_task is not None
        cmd = str(health_task.get("ansible.builtin.command", {}).get("cmd", ""))
        assert "ssh -i" not in cmd, "Must use delegate_to, not raw ssh"

    def test_distribution_excludes_active_cp(self, role_tasks):
        """Distribution targets use difference filter to exclude active CP."""
        dist_task = next(
            (t for t in role_tasks if "Identify other CPs for distribution" in t.get("name", "")),
            None,
        )
        assert dist_task is not None
        fact = str(dist_task.get("ansible.builtin.set_fact", {}).get("_tr_distribution_cps", ""))
        assert "difference" in fact
        assert "_tr_active_cp_ip" in fact

    def test_ttl_zero_is_rejected(self, role_tasks):
        """TTL=0 must be rejected, including decimals, signs, and sub-second units."""
        ttl_task = next(
            (t for t in role_tasks if "VRT-68125" in t.get("name", "")),
            None,
        )
        assert ttl_task is not None, "TTL validation task not found"
        assert_block = ttl_task.get("ansible.builtin.assert", {})
        that_list = assert_block.get("that", [])
        assert len(that_list) >= 2, "TTL guard must have two conditions (format + non-zero)"
        # Extract both regex patterns from the task conditions
        patterns = []
        for cond in that_list:
            match = re.search(r"regex_search\(['\"](.+?)['\"]\)", str(cond))
            assert match is not None, f"Cannot extract regex from: {cond}"
            patterns.append(match.group(1))
        fmt_pattern = patterns[0]  # format validation
        nz_pattern = patterns[1]   # non-zero check

        def _is_allowed(ttl):
            """Simulate the two-condition Ansible assert."""
            fmt_ok = re.search(fmt_pattern, ttl.strip()) is not None
            has_nonzero = re.search(nz_pattern, ttl.strip()) is not None
            return fmt_ok and has_nonzero

        # Zero durations — must be REJECTED
        zero_ttls = [
            "0s", "0m", "0h", "0h0m", "0m0s", "0h0m0s",
            "0ms", "0us", "0ns",
            "0.0s", "0.0h", "0.00ms",
        ]
        for ttl in zero_ttls:
            assert not _is_allowed(ttl), (
                f"Guard must reject zero TTL: '{ttl}'"
            )
        # Invalid format — must be REJECTED
        invalid_ttls = ["0", "+0s", "-0s", "+2h", "-1h", "abc", "2", "2d", ""]
        for ttl in invalid_ttls:
            assert not _is_allowed(ttl), (
                f"Guard must reject invalid TTL: '{ttl}'"
            )
        # Valid non-zero durations — must be ALLOWED
        valid_ttls = [
            "2h", "1h30m", "30m", "24h", "10s",
            "500ms", "100us", "50ns", "0.5h", "0.1s",
        ]
        for ttl in valid_ttls:
            assert _is_allowed(ttl), (
                f"Guard must allow valid TTL: '{ttl}'"
            )

    def test_storage_config_resolution_task_exists(self, role_tasks):
        """Role must resolve k8s_client_mount_path from storage_config.yml."""
        names = [t.get("name", "") for t in role_tasks]
        assert any("storage_config.yml exists" in n for n in names)
        assert any("Read storage_config" in n for n in names)
        assert any("k8s_client_mount_path from storage_config" in n for n in names)
        # Verify fallback path is used
        fallback_task = next(
            (t for t in role_tasks if "k8s_client_mount_path from storage_config" in t.get("name", "")),
            None,
        )
        assert fallback_task is not None
        fact_val = str(fallback_task.get("ansible.builtin.set_fact", {}))
        assert "k8s_client_mount_path" in fact_val

    def test_haproxy_detection_uses_stat(self, role_tasks):
        """HAProxy mode detection must check haproxy.cfg via stat."""
        haproxy_task = next(
            (t for t in role_tasks if "HAProxy configuration" in t.get("name", "")),
            None,
        )
        assert haproxy_task is not None
        stat_path = str(haproxy_task.get("ansible.builtin.stat", {}).get("path", ""))
        assert "haproxy" in stat_path and "haproxy.cfg" in stat_path

    def test_endpoint_resolution_conditional_on_haproxy(self, role_tasks):
        """API endpoint must be conditional on HAProxy check result."""
        endpoint_task = next(
            (t for t in role_tasks if "Set API endpoint based on mode" in t.get("name", "")),
            None,
        )
        assert endpoint_task is not None
        facts = endpoint_task.get("ansible.builtin.set_fact", {})
        endpoint = str(facts.get("_tr_api_endpoint", ""))
        assert "_tr_haproxy_check.stat.exists" in endpoint
        assert "127.0.0.1" in endpoint
        assert "k8s_apiserver_lb_port" in endpoint
        assert "6443" in endpoint


# =========================================================================
# AC6b: Security Hardening Contracts
# =========================================================================

class TestSecurityHardening:
    """Verify no_log on sensitive tasks and TTL regex guard."""

    def test_token_creation_has_no_log(self, generate_join_tasks):
        """Token creation task must have no_log: true."""
        token_task = next(
            (t for t in generate_join_tasks if "fresh bootstrap token" in t.get("name", "")),
            None,
        )
        assert token_task is not None
        assert token_task.get("no_log") is True, (
            "Token creation must have no_log: true to prevent token leaking in logs"
        )

    def test_token_validation_has_no_log(self, generate_join_tasks):
        """Token validation task must have no_log: true."""
        validate_task = next(
            (t for t in generate_join_tasks if "Validate token" in t.get("name", "")),
            None,
        )
        assert validate_task is not None
        assert validate_task.get("no_log") is True

    def test_worker_join_config_write_has_no_log(self, generate_join_tasks):
        """Worker JoinConfiguration write must have no_log: true."""
        worker_task = next(
            (t for t in generate_join_tasks
             if "Write worker JoinConfiguration" in t.get("name", "")),
            None,
        )
        assert worker_task is not None
        assert worker_task.get("no_log") is True, (
            "Worker join config contains the token and must not appear in logs"
        )

    def test_cp_join_config_write_has_no_log(self, generate_join_tasks):
        """CP JoinConfiguration write must have no_log: true."""
        cp_task = next(
            (t for t in generate_join_tasks
             if "Write control-plane JoinConfiguration" in t.get("name", "")),
            None,
        )
        assert cp_task is not None
        assert cp_task.get("no_log") is True, (
            "CP join config contains the token and cert key and must not appear in logs"
        )

    def test_upload_certs_has_no_log(self, role_tasks):
        """Upload certificates task must have no_log: true."""
        upload_task = next(
            (t for t in role_tasks if "Upload certificates" in t.get("name", "")),
            None,
        )
        assert upload_task is not None
        assert upload_task.get("no_log") is True

    def test_extract_cert_key_has_no_log(self, role_tasks):
        """Extract certificate key task must have no_log: true."""
        extract_task = next(
            (t for t in role_tasks if "Extract certificate key" in t.get("name", "")),
            None,
        )
        assert extract_task is not None
        assert extract_task.get("no_log") is True

    def test_slurp_join_files_has_no_log(self, distribute_tasks):
        """Slurp (read) of join files must have no_log: true."""
        slurp_found = False
        for task in distribute_tasks:
            for child in task.get("block", []):
                if "ansible.builtin.slurp" in child:
                    assert child.get("no_log") is True, (
                        "Slurp of join files must have no_log: true"
                    )
                    slurp_found = True
        assert slurp_found, "Expected slurp task in distribute_join_files.yml"

    def test_copy_join_files_has_no_log(self, distribute_tasks):
        """Copy (write) of join files to other CPs must have no_log: true."""
        copy_found = False
        for task in distribute_tasks:
            for child in task.get("block", []):
                if "ansible.builtin.copy" in child:
                    assert child.get("no_log") is True, (
                        "Copy of join files must have no_log: true"
                    )
                    copy_found = True
        assert copy_found, "Expected copy task in distribute_join_files.yml"


# =========================================================================
# AC7: L2 Cloud-Init Template Contracts (Multi-CP SCP Failover)
# =========================================================================

ORCHESTRATOR_DIR = REPO_ROOT / "src" / "orchestrator"
TEMPLATE_DIR = (
    ORCHESTRATOR_DIR / "roles" / "provision_common" / "templates" / "metadata_svc"
)


class TestL2WorkerTemplate:
    """Verify L2 multi-CP SCP failover in worker cloud-init template."""

    @pytest.fixture
    def worker_template(self):
        path = TEMPLATE_DIR / "ms-group-service_kube_node_x86_64.yaml.j2"
        assert path.is_file(), f"Missing template: {path}"
        return path.read_text(encoding="utf-8")

    def test_uses_all_cps_array(self, worker_template):
        """Worker template must build ALL_CPS from cp_first_ip_list + cp_ip_list."""
        assert "ALL_CPS=(" in worker_template
        assert "cp_first_ip_list" in worker_template
        assert "cp_ip_list" in worker_template
        assert "unique" in worker_template

    def test_no_hardcoded_first_cp(self, worker_template):
        """Worker template must NOT hardcode FIRST_CP_IP for the SCP loop."""
        # FIRST_CP_IP should not appear (replaced by ALL_CPS / CP_SERVERS)
        assert "FIRST_CP_IP=" not in worker_template

    def test_self_exclusion_filter(self, worker_template):
        """Worker template must filter NODE_IP out of CP_SERVERS."""
        assert "CP_SERVERS=()" in worker_template
        assert '"$_cp" != "$NODE_IP"' in worker_template

    def test_round_robin_scp_loop(self, worker_template):
        """SCP loop must iterate CP_SERVERS with break 2 on success."""
        assert 'for cp in "${CP_SERVERS[@]}"' in worker_template
        assert "break 2" in worker_template

    def test_scp_connect_timeout(self, worker_template):
        """SCP must use ConnectTimeout=5 for fast failover."""
        assert "ConnectTimeout=5" in worker_template

    def test_loop_condition_checks_file_size(self, worker_template):
        """Outer loop must use [ ! -s ] to check file is non-empty."""
        assert '[ ! -s "$LOCAL_PATH" ]' in worker_template


class TestL2AdditionalCPTemplate:
    """Verify L2 multi-CP SCP failover in additional CP cloud-init template."""

    @pytest.fixture
    def cp_template(self):
        path = TEMPLATE_DIR / "ms-group-service_kube_control_plane_x86_64.yaml.j2"
        assert path.is_file(), f"Missing template: {path}"
        return path.read_text(encoding="utf-8")

    def test_uses_all_cps_array(self, cp_template):
        """CP template must build ALL_CPS from cp_first_ip_list + cp_ip_list."""
        assert "ALL_CPS=(" in cp_template
        assert "cp_first_ip_list" in cp_template
        assert "cp_ip_list" in cp_template
        assert "unique" in cp_template

    def test_no_hardcoded_first_cp(self, cp_template):
        """CP template must NOT hardcode FIRST_CP_IP for the SCP loop."""
        assert "FIRST_CP_IP=" not in cp_template

    def test_self_exclusion_filter(self, cp_template):
        """CP template must filter NODE_IP out of CP_SERVERS."""
        assert "CP_SERVERS=()" in cp_template
        assert '"$_cp" != "$NODE_IP"' in cp_template

    def test_round_robin_scp_loop(self, cp_template):
        """SCP loop must iterate CP_SERVERS with break 2 on success."""
        assert 'for cp in "${CP_SERVERS[@]}"' in cp_template
        assert "break 2" in cp_template

    def test_scp_connect_timeout(self, cp_template):
        """SCP must use ConnectTimeout=5 for fast failover."""
        assert "ConnectTimeout=5" in cp_template

    def test_loop_condition_checks_file_size(self, cp_template):
        """Outer loop must use [ ! -s ] to check file is non-empty."""
        assert '[ ! -s "$LOCAL_PATH" ]' in cp_template


class TestL2SelfExclusionContract:
    """Verify self-exclusion logic in real cloud-init templates."""

    @pytest.fixture
    def worker_template(self):
        path = TEMPLATE_DIR / "ms-group-service_kube_node_x86_64.yaml.j2"
        assert path.is_file(), f"Missing template: {path}"
        return path.read_text(encoding="utf-8")

    @pytest.fixture
    def cp_template(self):
        path = TEMPLATE_DIR / "ms-group-service_kube_control_plane_x86_64.yaml.j2"
        assert path.is_file(), f"Missing template: {path}"
        return path.read_text(encoding="utf-8")

    def test_self_exclusion_uses_inequality_check(self, worker_template, cp_template):
        """Both templates must filter self via NODE_IP != _cp comparison."""
        for tmpl_name, tmpl in [("worker", worker_template), ("cp", cp_template)]:
            assert '"$_cp" != "$NODE_IP"' in tmpl, (
                f"{tmpl_name} template must exclude self from CP_SERVERS"
            )

    def test_worker_builds_cp_servers_from_all_cps(self, worker_template):
        """Worker template builds CP_SERVERS by filtering NODE_IP from ALL_CPS."""
        assert "CP_SERVERS=()" in worker_template
        assert "ALL_CPS=(" in worker_template
        # The loop filters self
        assert '"$_cp" != "$NODE_IP"' in worker_template

    def test_cp_builds_cp_servers_from_all_cps(self, cp_template):
        """CP template builds CP_SERVERS by filtering NODE_IP from ALL_CPS."""
        assert "CP_SERVERS=()" in cp_template
        assert "ALL_CPS=(" in cp_template
        assert '"$_cp" != "$NODE_IP"' in cp_template

    def test_round_robin_break_on_success(self, worker_template, cp_template):
        """Both templates use 'break 2' on successful SCP to exit the retry loop."""
        for tmpl_name, tmpl in [("worker", worker_template), ("cp", cp_template)]:
            assert "break 2" in tmpl, (
                f"{tmpl_name} template must break on successful SCP"
            )
