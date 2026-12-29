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

# pylint: disable=too-many-lines
"""
Utils Domain - Test Case Registry.

Central registry mapping every test to its TC ID and title.
Test files reference ``TEST_CASES["key"]`` to get a consistent
test-case identifier and display name.

ID Format: UTILS_FVT_<PHASE>_<TYPE><SEQ>
- UTILS: Domain code
- FVT: Functional Verification Test
- PHASE: PRECHECK, SETUP, COLLECT, INSTALL_OS, BACKUP_OIM_LOGS, CLEANUP_LOGS,
  CLEANUP_INSTALL_OS, CLEANUP_BACKUP_OIM_LOGS, CLEANUP
- TYPE: E (execution/deploy), V (verification)
- SEQ: Three-digit sequence number

Usage in test files::

    from library.vars.test_case_vars import TEST_CASES as TC

    tc = TC["deploy_collect"]
    tl = TestLogger(tc["title"], tc["id"])
"""

TEST_CASES = {
    # ══════════════════════════════════════════════════════════════════════════
    # PRECHECK SCENARIO
    # ══════════════════════════════════════════════════════════════════════════
    "deploy_precheck": {
        "id": "UTILS_FVT_PRECHECK_E001",
        "title": "Deploy utils.yml (precheck)",
    },
    "target_connectivity": {
        "id": "UTILS_FVT_PRECHECK_V001",
        "title": "Verify target host connectivity and SSH",
    },
    "env_vars_present": {
        "id": "UTILS_FVT_PRECHECK_V002",
        "title": "Verify OMNIA env vars present on target",
    },
    "hostname_domain": {
        "id": "UTILS_FVT_PRECHECK_V003",
        "title": "Verify hostname and domain match omnia.env",
    },
    "admin_ip_assigned": {
        "id": "UTILS_FVT_PRECHECK_V004",
        "title": "Verify admin IP assigned to local interface",
    },
    "omnia_setup": {
        "id": "UTILS_FVT_PRECHECK_V005",
        "title": "Verify omnia.sh setup completed on target",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # SETUP SCENARIO
    # ══════════════════════════════════════════════════════════════════════════
    "deploy_setup": {
        "id": "UTILS_FVT_SETUP_E001",
        "title": "Deploy utils.yml (setup)",
    },
    "setup_omnia_data_path_set": {
        "id": "UTILS_FVT_SETUP_V001",
        "title": "Verify OMNIA_DATA_PATH fact is set",
    },
    "setup_project_paths_set": {
        "id": "UTILS_FVT_SETUP_V002",
        "title": "Verify project input/output paths are set",
    },
    "setup_output_dir_created": {
        "id": "UTILS_FVT_SETUP_V003",
        "title": "Verify output directory is created",
    },
    "setup_domain_ready_fact": {
        "id": "UTILS_FVT_SETUP_V004",
        "title": "Verify utils domain ready fact is true",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # COLLECT SCENARIO - Deploy Tests
    # ══════════════════════════════════════════════════════════════════════════
    "deploy_collect": {
        "id": "UTILS_FVT_COLLECT_E000",
        "title": "Deploy collect.yml (full stack based on OMNIA_DEPLOY_TAG)",
    },
    "deploy_collect_setup": {
        "id": "UTILS_FVT_COLLECT_E001",
        "title": "Deploy collect.yml (setup stage)",
    },
    "deploy_collect_prepare": {
        "id": "UTILS_FVT_COLLECT_E002",
        "title": "Deploy collect.yml (prepare stage)",
    },
    "deploy_collect_bundle": {
        "id": "UTILS_FVT_COLLECT_E003",
        "title": "Deploy collect.yml (bundle stage)",
    },
    "deploy_collect_full": {
        "id": "UTILS_FVT_COLLECT_E004",
        "title": "Deploy collect.yml (full execution)",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # COLLECT SCENARIO - Verification Tests
    # ══════════════════════════════════════════════════════════════════════════
    "collect_input_file_exists": {
        "id": "UTILS_FVT_COLLECT_V001",
        "title": "Verify collect_pxe.yml input file exists on target",
    },
    "collect_input_file_valid": {
        "id": "UTILS_FVT_COLLECT_V002",
        "title": "Verify collect_pxe.yml has valid YAML structure",
    },
    "collect_functional_groups_valid": {
        "id": "UTILS_FVT_COLLECT_V003",
        "title": "Verify collect_pxe.yml contains valid functional groups",
    },
    "collect_output_dir_exists": {
        "id": "UTILS_FVT_COLLECT_V004",
        "title": "Verify log collection output directory exists",
    },
    "collect_bundle_created": {
        "id": "UTILS_FVT_COLLECT_V005",
        "title": "Verify log bundle tar.gz file created",
    },
    "collect_metadata_exists": {
        "id": "UTILS_FVT_COLLECT_V006",
        "title": "Verify metadata.json file exists",
    },
    "collect_metadata_valid": {
        "id": "UTILS_FVT_COLLECT_V007",
        "title": "Verify metadata.json has valid structure",
    },
    "collect_metadata_sha256": {
        "id": "UTILS_FVT_COLLECT_V008",
        "title": "Verify metadata.json contains SHA256 checksum",
    },
    "collect_bundle_contents": {
        "id": "UTILS_FVT_COLLECT_V009",
        "title": "Verify log bundle contains expected directories",
    },
    "collect_env_vars_loaded": {
        "id": "UTILS_FVT_COLLECT_V010",
        "title": "Verify OMNIA_DATA_PATH loaded from environment",
    },
    "collect_project_name_loaded": {
        "id": "UTILS_FVT_COLLECT_V011",
        "title": "Verify OMNIA_PROJECT_NAME loaded from environment",
    },
    "collect_bundle_log_files_content": {
        "id": "UTILS_FVT_COLLECT_V012",
        "title": "Verify log bundle contains log files with content",
    },
    "collect_bundle_worker_pod_logs": {
        "id": "UTILS_FVT_COLLECT_V013",
        "title": "Verify log bundle contains worker pod log directories",
    },
    "collect_bundle_local_storage_status": {
        "id": "UTILS_FVT_COLLECT_V014",
        "title": "Verify log bundle contains per-node local storage status files",
    },
    "utils_flexible_group_log_collection": {
        "id": "TC_FVT_utils_013",
        "title": "Verify Utils flexible group log collection with role-prefix routing and evidence",
    },
    "collect_node_addresses_valid": {
        "id": "UTILS_FVT_COLLECT_V015",
        "title": "Verify collect_pxe.yml node addresses are valid IPv4, IPv6 or hostname",
    },
    "collect_no_duplicate_addresses": {
        "id": "UTILS_FVT_COLLECT_V016",
        "title": "Verify no duplicate node addresses across functional groups",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # NEGATIVE TEST CASES - COLLECT
    # ══════════════════════════════════════════════════════════════════════════
    "collect_output_not_writable_fails": {
        "id": "UTILS_FVT_COLLECT_NEG001",
        "title": "Verify collection fails when output directory is not writable",
    },
    "collect_no_nodes_configured_fails": {
        "id": "UTILS_FVT_COLLECT_NEG002",
        "title": "Verify collection fails when no nodes are configured in collect_pxe.yml",
    },
    "collect_missing_sources_warns": {
        "id": "UTILS_FVT_COLLECT_NEG003",
        "title": "Verify collection emits warning when some source log files are missing",
    },
    "collect_archive_failure_fails": {
        "id": "UTILS_FVT_COLLECT_NEG004",
        "title": "Verify collection fails when archive generation fails",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # INSTALL_OS SCENARIO - Deploy Tests
    # ══════════════════════════════════════════════════════════════════════════
    "deploy_install_os": {
        "id": "UTILS_FVT_INSTALL_OS_E000",
        "title": "Deploy install_os.yml (full stack based on OMNIA_DEPLOY_TAG)",
    },
    "deploy_install_os_credentials": {
        "id": "UTILS_FVT_INSTALL_OS_E001",
        "title": "Deploy install_os.yml (credentials tag)",
    },
    "deploy_install_os_build_iso": {
        "id": "UTILS_FVT_INSTALL_OS_E002",
        "title": "Deploy install_os.yml (build_iso tag)",
    },
    "deploy_install_os_deploy": {
        "id": "UTILS_FVT_INSTALL_OS_E003",
        "title": "Deploy install_os.yml (deploy tag)",
    },
    "deploy_install_os_generate_ks": {
        "id": "UTILS_FVT_INSTALL_OS_E004",
        "title": "Deploy install_os.yml (generate_ks tag)",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # INSTALL_OS SCENARIO - Verification Tests
    # ══════════════════════════════════════════════════════════════════════════
    "install_os_config_file_exists": {
        "id": "UTILS_FVT_INSTALL_OS_V001",
        "title": "Verify install_os_config.yml exists on target",
    },
    "install_os_config_valid": {
        "id": "UTILS_FVT_INSTALL_OS_V002",
        "title": "Verify install_os_config.yml has valid structure",
    },
    "install_os_credentials_file_exists": {
        "id": "UTILS_FVT_INSTALL_OS_V003",
        "title": "Verify install_os_credentials.yml exists",
    },
    "install_os_output_dir_exists": {
        "id": "UTILS_FVT_INSTALL_OS_V004",
        "title": "Verify install_os output directory exists",
    },
    "install_os_status_file_exists": {
        "id": "UTILS_FVT_INSTALL_OS_V005",
        "title": "Verify install_os_status.yml output file created",
    },
    "install_os_status_valid": {
        "id": "UTILS_FVT_INSTALL_OS_V006",
        "title": "Verify install_os_status.yml has valid structure",
    },
    "install_os_custom_iso_created": {
        "id": "UTILS_FVT_INSTALL_OS_V007",
        "title": "Verify custom ISO with Kickstart created",
    },
    "install_os_kickstart_generated": {
        "id": "UTILS_FVT_INSTALL_OS_V008",
        "title": "Verify kickstart.ks file generated",
    },
    "install_os_grub_config_in_iso": {
        "id": "UTILS_FVT_INSTALL_OS_V009",
        "title": "Verify GRUB config in ISO references correct kickstart path",
    },
    "install_os_kickstart_in_iso": {
        "id": "UTILS_FVT_INSTALL_OS_V010",
        "title": "Verify kickstart configuration is embedded in ISO",
    },
    "install_os_manifest_exists": {
        "id": "UTILS_FVT_INSTALL_OS_V011",
        "title": "Verify install_os_manifest.yml exists with correct structure",
    },
    "install_os_iso_checksum": {
        "id": "UTILS_FVT_INSTALL_OS_V012",
        "title": "Verify custom ISO checksum matches expected value",
    },
    "install_os_post_install_ssh_reachable": {
        "id": "UTILS_FVT_INSTALL_OS_V013",
        "title": "Verify SSH connectivity to installed target node",
    },
    "install_os_post_install_os_version": {
        "id": "UTILS_FVT_INSTALL_OS_V014",
        "title": "Verify installed OS version matches expected RHEL 10",
    },
    "install_os_post_install_gui_packages": {
        "id": "UTILS_FVT_INSTALL_OS_V015",
        "title": "Verify GUI packages are installed on target node",
    },
    "install_os_post_install_architecture": {
        "id": "UTILS_FVT_INSTALL_OS_V016",
        "title": "Verify installed OS architecture matches target_architecture",
    },
    "install_os_post_install_build_identifier": {
        "id": "UTILS_FVT_INSTALL_OS_V017",
        "title": "Verify build identifier file exists and matches manifest",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # CLEANUP_LOGS SCENARIO
    # ══════════════════════════════════════════════════════════════════════════
    "deploy_cleanup_logs": {
        "id": "UTILS_FVT_CLEANUP_LOGS_E001",
        "title": "Deploy utils.yml (cleanup_logs)",
    },
    "cleanup_logs_old_bundles_removed": {
        "id": "UTILS_FVT_CLEANUP_LOGS_V001",
        "title": "Verify old log bundles removed (retention-based)",
    },
    "cleanup_logs_empty_dirs_removed": {
        "id": "UTILS_FVT_CLEANUP_LOGS_V002",
        "title": "Verify empty log directories removed",
    },
    "cleanup_logs_temp_dirs_cleaned": {
        "id": "UTILS_FVT_CLEANUP_LOGS_V003",
        "title": "Verify temp directories (k8s, slurm) cleaned",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # CLEANUP_INSTALL_OS SCENARIO
    # ══════════════════════════════════════════════════════════════════════════
    "deploy_cleanup_install_os": {
        "id": "UTILS_FVT_CLEANUP_INSTALL_OS_E001",
        "title": "Deploy utils.yml (cleanup_install_os)",
    },
    "cleanup_install_os_temp_iso_removed": {
        "id": "UTILS_FVT_CLEANUP_INSTALL_OS_V001",
        "title": "Verify legacy /tmp/install_os directory removed (if present)",
    },
    "cleanup_install_os_nfs_unmounted": {
        "id": "UTILS_FVT_CLEANUP_INSTALL_OS_V002",
        "title": "Verify /run/omnia/mnt/install_os_nfs unmounted and removed",
    },
    "cleanup_install_os_credentials_removed": {
        "id": "UTILS_FVT_CLEANUP_INSTALL_OS_V003",
        "title": "Verify credential files removed (when cleanup_credentials=true)",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # CLEANUP (COMBINED) SCENARIO
    # ══════════════════════════════════════════════════════════════════════════
    "deploy_cleanup": {
        "id": "UTILS_FVT_CLEANUP_E001",
        "title": "Deploy utils.yml (cleanup - combined)",
    },
    "cleanup_all_logs_cleaned": {
        "id": "UTILS_FVT_CLEANUP_V001",
        "title": "Verify all log collection artifacts cleaned",
    },
    "cleanup_all_install_os_cleaned": {
        "id": "UTILS_FVT_CLEANUP_V002",
        "title": "Verify all install_os artifacts cleaned",
    },
    "cleanup_status_file_removed": {
        "id": "UTILS_FVT_CLEANUP_V003",
        "title": "Verify utils_status.yml file is removed after cleanup",
    },
    "cleanup_install_os_status_file_removed": {
        "id": "UTILS_FVT_CLEANUP_INSTALL_OS_V004",
        "title": "Verify install_os_status.yml file is removed after cleanup_install_os",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # BACKUP_OIM_LOGS SCENARIO - Deploy Tests
    # ══════════════════════════════════════════════════════════════════════════
    "deploy_backup_oim_logs": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_E000",
        "title": "Deploy backup_oim_logs.yml (full stack based on OMNIA_DEPLOY_TAG)",
    },
    "deploy_backup_oim_logs_setup": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_E001",
        "title": "Deploy backup_oim_logs.yml (setup stage)",
    },
    "deploy_backup_oim_logs_bundle": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_E002",
        "title": "Deploy backup_oim_logs.yml (bundle stage)",
    },
    "deploy_backup_oim_logs_full": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_E003",
        "title": "Deploy backup_oim_logs.yml (full execution)",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # BACKUP_OIM_LOGS SCENARIO - Verification Tests
    # ══════════════════════════════════════════════════════════════════════════
    "backup_oim_logs_config_file_valid": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V001",
        "title": "Verify backup_oim_logs_config.yml has valid YAML structure (when present)",
    },
    "backup_oim_logs_config_domains_valid": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V002",
        "title": "Verify backup_oim_logs_config.yml domains are valid",
    },
    "backup_oim_logs_env_vars_loaded": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V003",
        "title": "Verify OMNIA_DATA_PATH loaded from environment",
    },
    "backup_oim_logs_project_name_loaded": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V004",
        "title": "Verify OMNIA_PROJECT_NAME loaded from environment",
    },
    "backup_oim_logs_output_dir_exists": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V005",
        "title": "Verify OIM log backup output directory exists",
    },
    "backup_oim_logs_archive_created": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V006",
        "title": "Verify OIM log backup archive (tar.gz) was created",
    },
    "backup_oim_logs_metadata_exists": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V007",
        "title": "Verify metadata.json file exists",
    },
    "backup_oim_logs_metadata_valid": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V008",
        "title": "Verify metadata.json has valid structure",
    },
    "backup_oim_logs_metadata_sha256": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V009",
        "title": "Verify metadata.json contains archive SHA256 checksum",
    },
    "backup_oim_logs_archive_contents": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V010",
        "title": "Verify archive contains expected domain log directories",
    },
    "backup_oim_logs_config_file_domains": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V011",
        "title": "Verify domain selection from backup_oim_logs_config.yml is honored",
    },
    "backup_oim_logs_env_var_backup_path": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V012",
        "title": "Verify OMNIA_BACKUP_PATH override is honored",
    },
    "backup_oim_logs_cli_backup_path": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V013",
        "title": "Verify -e backup_path CLI override is honored",
    },
    "backup_oim_logs_nfs_export_mounted": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V014",
        "title": "Verify a raw NFS export backup_path is detected and mounted",
    },
    "backup_oim_logs_missing_domain_dir_warns": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V015",
        "title": "Verify a missing domain log directory is skipped with a warning",
    },
    "backup_oim_logs_custom_project_name": {
        "id": "UTILS_FVT_BACKUP_OIM_LOGS_V016",
        "title": "Verify a custom OMNIA_PROJECT_NAME is honored",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # CLEANUP_BACKUP_OIM_LOGS SCENARIO
    # ══════════════════════════════════════════════════════════════════════════
    "deploy_cleanup_backup_oim_logs": {
        "id": "UTILS_FVT_CLEANUP_BACKUP_OIM_LOGS_E001",
        "title": "Deploy utils.yml (cleanup_backup_oim_logs)",
    },
    "cleanup_backup_oim_logs_workspace_removed": {
        "id": "UTILS_FVT_CLEANUP_BACKUP_OIM_LOGS_V001",
        "title": "Verify OIM log backup workspace run directories are removed",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # SLURM_CONFIG_UTIL SCENARIO - Deploy Tests
    # ══════════════════════════════════════════════════════════════════════════
    "deploy_slurm_config_backup": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_E001",
        "title": "Deploy slurm_config_util.yml (slurm_config_backup tag)",
    },
    "deploy_slurm_cleanup": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_E002",
        "title": "Deploy slurm_config_util.yml (slurm_cleanup tag)",
    },
    "deploy_slurm_config_rollback": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_E003",
        "title": "Deploy slurm_config_util.yml (slurm_config_rollback tag)",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # SLURM_CONFIG_UTIL SCENARIO - Verification Tests
    # ══════════════════════════════════════════════════════════════════════════
    "slurm_config_util_config_file_valid": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_V001",
        "title": "Verify slurm_config_util_config.yml has valid YAML structure (when present)",
    },
    "slurm_config_util_env_vars_loaded": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_V002",
        "title": "Verify OMNIA_DATA_PATH loaded from environment",
    },
    "slurm_config_backup_output_dir_exists": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_V003",
        "title": "Verify Slurm config backup output directory exists",
    },
    "slurm_config_backup_run_dir_created": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_V004",
        "title": "Verify a timestamped backup run directory was created",
    },
    "slurm_config_backup_metadata_exists": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_V005",
        "title": "Verify metadata.json exists in the backup run directory",
    },
    "slurm_config_backup_metadata_valid": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_V006",
        "title": "Verify metadata.json has valid structure with checksums",
    },
    "slurm_config_backup_directories_present": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_V007",
        "title": "Verify backup contains etc/slurm, etc/munge, etc/my.cnf.d",
    },
    "slurm_cleanup_removes_config": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_V008",
        "title": "Verify slurm_cleanup removes the active Slurm config directory",
    },
    "slurm_config_rollback_restores_config": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_V009",
        "title": "Verify config_rollback restores files from the selected backup",
    },
    "slurm_config_rollback_fixes_permissions": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_V010",
        "title": "Verify config_rollback fixes slurmdbd.conf/munge.key permissions",
    },
    "slurm_config_util_cli_backup_path": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_V011",
        "title": "Verify -e slurm_backup_path CLI override is honored",
    },
    "slurm_config_util_csv_pxe_mapping": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_V012",
        "title": "Verify CSV-format pxe_mapping_path is parsed correctly",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # CLEANUP_SLURM_CONFIG_BACKUPS SCENARIO
    # ══════════════════════════════════════════════════════════════════════════
    "deploy_cleanup_slurm_config_backups": {
        "id": "UTILS_FVT_CLEANUP_SLURM_CONFIG_BACKUPS_E001",
        "title": "Deploy utils.yml (cleanup_slurm_config_backups)",
    },
    "cleanup_slurm_config_backups_workspace_removed": {
        "id": "UTILS_FVT_CLEANUP_SLURM_CONFIG_BACKUPS_V001",
        "title": "Verify Slurm config backup workspace run directories are removed",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # NEGATIVE TEST CASES - SLURM_CONFIG_UTIL
    # ══════════════════════════════════════════════════════════════════════════
    "slurm_config_backup_missing_omnia_config_fails": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_NEG001",
        "title": "Verify slurm_config_backup fails when omnia_config.yml is missing",
    },
    "slurm_config_backup_empty_slurm_cluster_fails": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_NEG002",
        "title": "Verify slurm_config_backup fails when slurm_cluster is empty",
    },
    "slurm_cleanup_wrong_token_aborts": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_NEG003",
        "title": "Verify slurm_cleanup aborts when confirmation token does not match",
    },
    "slurm_config_rollback_no_backups_fails": {
        "id": "UTILS_FVT_SLURM_CONFIG_UTIL_NEG004",
        "title": "Verify config_rollback fails when no backups are available",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # NEGATIVE TEST CASES - COLLECT
    # ══════════════════════════════════════════════════════════════════════════
    "collect_missing_input_fails": {
        "id": "UTILS_FVT_COLLECT_NEG001",
        "title": "Verify collect.yml fails when input file missing",
    },
    "collect_invalid_yaml_fails": {
        "id": "UTILS_FVT_COLLECT_NEG002",
        "title": "Verify collect.yml fails with invalid YAML input",
    },
    "collect_empty_groups_succeeds": {
        "id": "UTILS_FVT_COLLECT_NEG003",
        "title": "Verify collect.yml succeeds with empty functional groups",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # NEGATIVE TEST CASES - INSTALL_OS
    # ══════════════════════════════════════════════════════════════════════════
    "install_os_missing_config_fails": {
        "id": "UTILS_FVT_INSTALL_OS_NEG001",
        "title": "Verify install_os.yml fails when config file missing",
    },
    "install_os_invalid_config_params_fails": {
        "id": "UTILS_FVT_INSTALL_OS_NEG002",
        "title": "Verify install_os.yml fails with invalid configuration parameters",
    },
    "install_os_missing_iso_path_fails": {
        "id": "UTILS_FVT_INSTALL_OS_NEG003",
        "title": "Verify install_os.yml fails when source ISO path missing",
    },
    "install_os_missing_bmc_ip_fails": {
        "id": "UTILS_FVT_INSTALL_OS_NEG004",
        "title": "Verify install_os.yml fails when BMC IP missing for deploy",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # OCI_IMAGE_INGEST SCENARIO - Deploy Tests
    # ══════════════════════════════════════════════════════════════════════════
    "deploy_oci_image_ingest": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_E001",
        "title": "Deploy utils.yml (oci_image_ingest)",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # OCI_IMAGE_INGEST SCENARIO - Input Validation Tests
    # ══════════════════════════════════════════════════════════════════════════
    "oci_valid_harbor_config": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V001",
        "title": "Verify valid Harbor + repo_to_bucket config accepted",
    },
    "oci_unsupported_registry_type": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V002",
        "title": "Verify unsupported registry type rejected with guidance",
    },
    "oci_unsupported_operation": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V003",
        "title": "Verify unsupported operation rejected with guidance",
    },
    "oci_credentials_in_config_rejected": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V004",
        "title": "Verify credentials in input file rejected",
    },
    "oci_missing_required_fields": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V005",
        "title": "Verify missing required config fields rejected",
    },
    "oci_unresolved_registry_reference": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V006",
        "title": "Verify unresolved registry reference rejected",
    },
    "oci_config_without_credentials": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V007",
        "title": "Verify config without credentials accepted",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # OCI_IMAGE_INGEST SCENARIO - Registry Connection Tests
    # ══════════════════════════════════════════════════════════════════════════
    "oci_harbor_auth_success": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V008",
        "title": "Verify successful Harbor authentication via V2 API",
    },
    "oci_invalid_credentials": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V009",
        "title": "Verify invalid credentials rejected without leakage",
    },
    "oci_unreachable_endpoint": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V010",
        "title": "Verify unreachable endpoint handled within timeout",
    },
    "oci_inaccessible_namespace": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V011",
        "title": "Verify inaccessible namespace rejected",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # OCI_IMAGE_INGEST SCENARIO - Credential Management Tests
    # ══════════════════════════════════════════════════════════════════════════
    "oci_credentials_in_vault": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V012",
        "title": "Verify credentials stored in Vault with 0600 permissions",
    },
    "oci_credentials_no_leakage": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V013",
        "title": "Verify credentials never appear in any output",
    },
    "oci_credentials_tag_conditional": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V014",
        "title": "Verify credentials prompted only for oci_image_ingest tag",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # OCI_IMAGE_INGEST SCENARIO - Image Pull Tests
    # ══════════════════════════════════════════════════════════════════════════
    "oci_image_pull_by_tag": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V015",
        "title": "Verify successful OCI image pull by tag with digest recording",
    },
    "oci_image_pull_by_digest": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V016",
        "title": "Verify successful OCI image pull by exact digest",
    },
    "oci_image_not_found": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V017",
        "title": "Verify missing image reference reported cleanly",
    },
    "oci_architecture_mismatch": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V018",
        "title": "Verify architecture mismatch rejected before extraction",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # OCI_IMAGE_INGEST SCENARIO - Boot Extraction Tests
    # ══════════════════════════════════════════════════════════════════════════
    "oci_boot_set_extracted": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V019",
        "title": "Verify complete boot set extracted from OCI image",
    },
    "oci_missing_kernel": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V020",
        "title": "Verify missing kernel rejected",
    },
    "oci_missing_initramfs": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V021",
        "title": "Verify missing initramfs rejected",
    },
    "oci_multiple_boot_sets": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V022",
        "title": "Verify multiple boot sets require explicit kernel_version",
    },
    "oci_squashfs_created": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V023",
        "title": "Verify SquashFS creation with gzip and metadata preservation",
    },
    "oci_insufficient_storage": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V024",
        "title": "Verify insufficient storage detected before pull",
    },
    "oci_mksquashfs_failure": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V025",
        "title": "Verify mksquashfs failure handled with cleanup",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # OCI_IMAGE_INGEST SCENARIO - S3 Upload Tests
    # ══════════════════════════════════════════════════════════════════════════
    "oci_s3_upload_success": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V026",
        "title": "Verify successful S3 upload with correct paths and ACL",
    },
    "oci_s3_unreachable": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V027",
        "title": "Verify S3 unreachable handled safely",
    },
    "oci_s3_partial_upload": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V028",
        "title": "Verify partial upload failure leaves no inconsistent state",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # OCI_IMAGE_INGEST SCENARIO - Build Status Tests
    # ══════════════════════════════════════════════════════════════════════════
    "oci_build_status_valid": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V029",
        "title": "Verify valid build_status.yml generated",
    },
    "oci_source_traceability": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V030",
        "title": "Verify OCI source traceability and artifact integrity in status",
    },
    "oci_failed_preserves_status": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V031",
        "title": "Verify failed operation preserves prior build_status.yml",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # OCI_IMAGE_INGEST SCENARIO - Tag Routing Tests
    # ══════════════════════════════════════════════════════════════════════════
    "oci_tag_routes_correctly": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V032",
        "title": "Verify oci_image_ingest tag routes full pipeline",
    },
    "oci_config_template_delivered": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V033",
        "title": "Verify config template delivered by domain init",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # OCI_IMAGE_INGEST SCENARIO - Boot Validation Tests
    # ══════════════════════════════════════════════════════════════════════════
    "oci_node_boot_success": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V034",
        "title": "Verify node boots via OpenCHAMI with ingest artifacts",
    },
    "oci_boot_failure_attribution": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V035",
        "title": "Verify boot failure attributed to source image",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # OCI_IMAGE_INGEST SCENARIO - Cleanup Tests
    # ══════════════════════════════════════════════════════════════════════════
    "oci_cleanup_after_success": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V036",
        "title": "Verify cleanup removes working directory after success",
    },
    "oci_cleanup_after_failure": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V037",
        "title": "Verify cleanup removes partial data after failure",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # OCI_IMAGE_INGEST SCENARIO - Advanced Extraction Tests
    # ══════════════════════════════════════════════════════════════════════════
    "oci_whiteout_semantics": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V038",
        "title": "Verify OCI whiteout semantics and filesystem metadata preservation",
    },
    "oci_multiplatform_select": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V039",
        "title": "Verify multi-platform tag selects the matching platform",
    },
    "oci_tag_pinned_digest": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V040",
        "title": "Verify tag moved during run keeps the pinned digest",
    },
    "oci_rescue_kernel_excluded": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V041",
        "title": "Verify rescue kernel excluded and kernel_version override honoured",
    },
    "oci_missing_module_tree": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V042",
        "title": "Verify boot set without module tree rejected",
    },
    "oci_layer_escape_rejected": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V043",
        "title": "Verify layer entry escaping extraction root rejected",
    },
    "oci_missing_prerequisite": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V044",
        "title": "Verify missing prerequisite fails the precheck",
    },

    # ══════════════════════════════════════════════════════════════════════════
    # OCI_IMAGE_INGEST SCENARIO - Advanced S3 and Status Tests
    # ══════════════════════════════════════════════════════════════════════════
    "oci_release_prefix_idempotent": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V045",
        "title": "Verify content-addressed release prefix and idempotent re-run",
    },
    "oci_acl_rejected": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V046",
        "title": "Verify ACL operation rejected by endpoint blocks publication",
    },
    "oci_status_merge_by_group": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V047",
        "title": "Verify build_status.yml merge by functional group",
    },
    "oci_boot_endpoint_url_empty_ipv4": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V053",
        "title": "Verify boot_endpoint_url is empty for an IPv4 S3 host",
    },
    "oci_concurrent_run_rejected": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V048",
        "title": "Verify concurrent run for same project rejected",
    },
    "oci_orchestrator_accepts_types": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V049",
        "title": "Verify Orchestrator accepts both image build types",
    },
    "oci_release_prefix_sanitized": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V050",
        "title": "Verify nested repository name and tag sanitized in release prefix",
    },
    "oci_ibm_output_not_written": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V051",
        "title": "Verify Image Build Manager output is never written",
    },
    "oci_reingest_restores_release": {
        "id": "UTILS_FVT_OCI_IMAGE_INGEST_V052",
        "title": "Verify re-ingest after cleanup restores the release",
    },
    # --- NFT test cases (TC-NFT-001 through TC-NFT-005) ---
    "nft_registry_connection_timeout": {
        "id": "UTILS_NFT_OCI_IMAGE_INGEST_N001",
        "title": "Registry connection validation timeout",
    },
    "nft_transfer_elapsed_time": {
        "id": "UTILS_NFT_OCI_IMAGE_INGEST_N002",
        "title": "Image transfer elapsed time recorded",
    },
    "nft_error_phase_identification": {
        "id": "UTILS_NFT_OCI_IMAGE_INGEST_N003",
        "title": "Error phase identification",
    },
    "nft_credential_security": {
        "id": "UTILS_NFT_OCI_IMAGE_INGEST_N004",
        "title": "Credential security compliance",
    },
    "nft_logging_completeness": {
        "id": "UTILS_NFT_OCI_IMAGE_INGEST_N005",
        "title": "Logging completeness",
    },
    # --- UT test cases (TC-UT-001 through TC-UT-008) ---
    "ut_input_schema_validation": {
        "id": "UTILS_UT_OCI_IMAGE_INGEST_U001",
        "title": "Input schema validation module",
    },
    "ut_credential_key_rejection": {
        "id": "UTILS_UT_OCI_IMAGE_INGEST_U002",
        "title": "Credential-key rejection",
    },
    "ut_registry_connection_validator": {
        "id": "UTILS_UT_OCI_IMAGE_INGEST_U003",
        "title": "Registry connection validator",
    },
    "ut_boot_artifact_extractor": {
        "id": "UTILS_UT_OCI_IMAGE_INGEST_U004",
        "title": "Boot artifact extractor",
    },
    "ut_build_status_generator": {
        "id": "UTILS_UT_OCI_IMAGE_INGEST_U005",
        "title": "Build status generator",
    },
    "ut_s3_path_constructor": {
        "id": "UTILS_UT_OCI_IMAGE_INGEST_U006",
        "title": "S3 path constructor",
    },
    "ut_cleanup_handler": {
        "id": "UTILS_UT_OCI_IMAGE_INGEST_U007",
        "title": "Cleanup handler",
    },
    "ut_registry_host_alias": {
        "id": "UTILS_UT_OCI_IMAGE_INGEST_U009",
        "title": "registry_host alias, deprecation warning and conflict",
    },
    "ut_registry_host_endpoints_and_s3": {
        "id": "UTILS_UT_OCI_IMAGE_INGEST_U010",
        "title": "OCI ingest registry host endpoints, S3 host_base and boot endpoint",
    },
    "ut_orchestrator_build_type_allow_list": {
        "id": "UTILS_UT_OCI_IMAGE_INGEST_U008",
        "title": "Orchestrator image build type allow-list",
    },
    # --- UT test cases for log collector local storage (ER-ORCH-011) ---
    "ut_collect_worker_log_dirs": {
        "id": "UTILS_UT_COLLECT_U001",
        "title": "Verify worker pod log directories configured in vars",
    },
    "ut_collect_local_disk_prep_log": {
        "id": "UTILS_UT_COLLECT_U002",
        "title": "Verify local-disk-prep.log configured in vars",
    },
    "ut_collect_storage_config_file": {
        "id": "UTILS_UT_COLLECT_U003",
        "title": "Verify storage_config_file configured in vars",
    },
    "ut_collect_worker_tasks": {
        "id": "UTILS_UT_COLLECT_U004",
        "title": "Verify k8s_logs tasks collect worker log directories",
    },
    "ut_collect_nfs_status_tasks": {
        "id": "UTILS_UT_COLLECT_U005",
        "title": "Verify bundle tasks collect NFS status files",
    },
    "ut_validate_worker_pod_logs": {
        "id": "UTILS_UT_COLLECT_U006",
        "title": "Verify worker pod logs validator helper function",
    },
    "ut_validate_local_storage_status": {
        "id": "UTILS_UT_COLLECT_U007",
        "title": "Verify local storage status validator helper function",
    },
}

# Legacy ID mapping for backward compatibility with existing reports
LEGACY_ID_MAP = {
    "TC_PC_001": "UTILS_FVT_PRECHECK_V001",
    "TC_PC_002": "UTILS_FVT_PRECHECK_V002",
    "TC_PC_003": "UTILS_FVT_PRECHECK_V003",
    "TC_PC_004": "UTILS_FVT_PRECHECK_V004",
    "TC_PC_005": "UTILS_FVT_PRECHECK_V005",
    "TC_CL_001": "UTILS_FVT_COLLECT_E001",
    "TC_CL_002": "UTILS_FVT_COLLECT_E002",
    "TC_CL_003": "UTILS_FVT_COLLECT_E003",
    "TC_CL_004": "UTILS_FVT_COLLECT_E004",
    "TC_CL_010": "UTILS_FVT_COLLECT_V001",
    "TC_CL_011": "UTILS_FVT_COLLECT_V002",
    "TC_CL_012": "UTILS_FVT_COLLECT_V003",
    "TC_CL_020": "UTILS_FVT_COLLECT_V004",
    "TC_CL_021": "UTILS_FVT_COLLECT_V005",
    "TC_CL_022": "UTILS_FVT_COLLECT_V006",
    "TC_CL_023": "UTILS_FVT_COLLECT_V007",
    "TC_CL_024": "UTILS_FVT_COLLECT_V008",
    "TC_CL_025": "UTILS_FVT_COLLECT_V009",
    "TC_CL_030": "UTILS_FVT_COLLECT_V010",
    "TC_CL_031": "UTILS_FVT_COLLECT_V011",
    "TC_CL_032": "UTILS_FVT_COLLECT_V012",
    "TC_IO_001": "UTILS_FVT_INSTALL_OS_E001",
    "TC_IO_002": "UTILS_FVT_INSTALL_OS_E002",
    "TC_IO_003": "UTILS_FVT_INSTALL_OS_E003",
    "TC_IO_004": "UTILS_FVT_INSTALL_OS_E004",
    "TC_IO_005": "UTILS_FVT_INSTALL_OS_E005",
    "TC_IO_010": "UTILS_FVT_INSTALL_OS_V001",
    "TC_IO_011": "UTILS_FVT_INSTALL_OS_V002",
    "TC_IO_012": "UTILS_FVT_INSTALL_OS_V003",
    "TC_IO_020": "UTILS_FVT_INSTALL_OS_V004",
    "TC_IO_021": "UTILS_FVT_INSTALL_OS_V005",
    "TC_IO_022": "UTILS_FVT_INSTALL_OS_V006",
    "TC_IO_030": "UTILS_FVT_INSTALL_OS_V007",
    "TC_IO_031": "UTILS_FVT_INSTALL_OS_V008",
    "TC_NEG_001": "UTILS_FVT_COLLECT_NEG001",
    "TC_NEG_002": "UTILS_FVT_COLLECT_NEG002",
    "TC_NEG_003": "UTILS_FVT_COLLECT_NEG003",
    "TC_NEG_020": "UTILS_FVT_INSTALL_OS_NEG001",
    "TC_NEG_021": "UTILS_FVT_INSTALL_OS_NEG002",
    "TC_NEG_022": "UTILS_FVT_INSTALL_OS_NEG003",
    "TC_NEG_023": "UTILS_FVT_INSTALL_OS_NEG004",
}
