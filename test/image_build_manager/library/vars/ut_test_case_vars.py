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

"""Stable test-case IDs for existing Image Build Manager unit tests."""


def _class_cases(file_name, class_name, cases):
    """Build explicit pytest-node-to-test-case-ID mappings for one class."""
    return {
        f"{file_name}::{class_name}::{method_name}": f"IMGBM_UT_{sequence:03d}"
        for sequence, method_name in cases.items()
    }


def _module_cases(file_name, cases):
    """Build explicit pytest-node-to-test-case-ID mappings for module tests."""
    return {
        f"{file_name}::{function_name}": f"IMGBM_UT_{sequence:03d}"
        for sequence, function_name in cases.items()
    }


# Every sequence is explicit so formatting or reordering cannot renumber a
# published case. Add new cases with the next available sequence.
UT_TEST_CASE_IDS = {
    **_class_cases(
        "test_catalog_validation.py",
        "TestCatalogSchemaFile",
        {
            1: "test_schema_file_exists",
            2: "test_schema_is_valid_json",
            3: "test_schema_requires_catalog_root",
            4: "test_schema_requires_functionallayer",
            5: "test_schema_requires_groups",
            6: "test_schema_requires_packages",
        },
    ),
    **_class_cases(
        "test_catalog_validation.py",
        "TestSampleCatalogStructure",
        {
            7: "test_sample_catalog_exists",
            8: "test_sample_catalog_is_valid_json",
            9: "test_sample_has_required_keys",
            10: "test_sample_functionallayer_not_empty",
            11: "test_sample_groups_reference_valid_packages",
            12: "test_sample_layers_reference_valid_groups",
            13: "test_sample_has_baseos_group",
            14: "test_sample_packages_have_sources",
        },
    ),
    **_class_cases(
        "test_driver_group_skip.py",
        "TestIsDriverGroup",
        {
            15: "test_nvidia_driver_group",
            16: "test_infiniband_driver_group",
            17: "test_vast_driver_group",
            18: "test_regular_group_not_driver",
            19: "test_baseos_not_driver",
            20: "test_empty_string",
            21: "test_driver_group_substring_anywhere",
            22: "test_partial_match_no_false_positive",
        },
    ),
    **_class_cases(
        "test_driver_group_skip.py",
        "TestCollectDriverGroups",
        {
            23: "test_finds_driver_groups_at_top_level",
            24: "test_no_driver_groups",
            25: "test_does_not_include_standard_keys",
        },
    ),
    **_class_cases(
        "test_driver_group_skip.py",
        "TestResolveCatalogDriverSkip",
        {
            26: "test_driver_components_excluded_from_compute_packages",
            27: "test_non_driver_packages_still_present",
            28: "test_skipped_driver_groups_reported",
            29: "test_base_packages_unaffected_by_driver_skip",
        },
    ),
    **_class_cases(
        "test_driver_group_skip.py",
        "TestSampleCatalogDriverGroups",
        {
            30: "test_sample_catalog_has_driver_groups",
            31: "test_sample_driver_groups_defined_in_groups",
            32: "test_sample_driver_groups_excluded_from_resolution",
        },
    ),
    **_class_cases(
        "test_functional_group_packages.py",
        "TestFunctionalGroupPackagesStructure",
        {
            33: "test_base_packages_exists",
            34: "test_functional_groups_exists",
            35: "test_each_group_has_packages_key",
            36: "test_group_names_have_arch_suffix",
            37: "test_base_packages_are_strings",
            38: "test_group_packages_are_strings",
            39: "test_no_duplicate_base_packages",
            40: "test_no_duplicate_group_packages",
        },
    ),
    **_class_cases(
        "test_functional_group_packages.py",
        "TestFunctionalGroupPackagesContent",
        {
            41: "test_base_has_essential_packages",
            42: "test_os_x86_64_exists",
            43: "test_slurm_groups_have_munge",
        },
    ),
    **_class_cases(
        "test_functional_group_packages.py",
        "TestConfigConsistency",
        {
            44: "test_functional_groups_have_arch_suffix_in_mapping",
        },
    ),
    **_class_cases(
        "test_standalone_independence.py",
        "TestNoExternalDependencies",
        {
            45: "test_no_software_config_json_reference_in_active_code",
            46: "test_no_metadata_file_path_in_active_code",
            47: "test_no_provision_config_reference",
            48: "test_ansible_cfg_no_omnia_paths",
        },
    ),
    **_class_cases(
        "test_standalone_independence.py",
        "TestRepoStructure",
        {
            49: "test_input_dir_exists",
            50: "test_image_build_config_exists",
            51: "test_package_groups_exists",
            52: "test_samples_dir_exists",
            53: "test_sample_repo_status_exists",
            54: "test_package_groups_in_input",
            55: "test_ansible_cfg_exists",
            56: "test_main_playbook_exists",
            57: "test_all_roles_have_tasks",
        },
    ),
    **_class_cases(
        "test_validate_image_build_config.py",
        "TestImageBuildConfigSchema",
        {
            58: "test_schema_file_exists",
            59: "test_schema_is_valid_json",
            60: "test_schema_has_functional_groups_source",
            61: "test_config_has_required_fields",
            62: "test_s3_provider_valid",
            63: "test_functional_groups_source_valid",
        },
    ),
    **_class_cases(
        "test_validate_image_build_config.py",
        "TestRepoStatus",
        {
            64: "test_has_overall_status",
            65: "test_has_cluster_os_type",
            66: "test_has_repositories_or_rpm_repos",
            67: "test_repositories_have_x86_64",
            68: "test_x86_64_has_baseos",
        },
    ),
    **_class_cases(
        "test_validate_image_build_config.py",
        "TestInputFilesExist",
        {
            69: "test_image_build_config_exists",
            70: "test_repo_status_exists",
            71: "test_package_groups_exists",
            72: "test_certs_dir_exists",
        },
    ),
    **_class_cases(
        "test_validate_image_build_config.py",
        "TestNoHardcodedOmniaPaths",
        {
            73: "test_role_vars_no_omnia_defaults",
        },
    ),
    **_module_cases(
        "test_input_validation_schema.py",
        {
            74: "test_valid_boolean_values_pass",
            75: "test_top_level_required_values_must_exist",
            76: "test_quoted_boolean_values_fail",
            77: "test_empty_scalar_values_fail",
            78: "test_optional_arm_host_may_be_empty",
            79: "test_optional_arm_host_must_be_ipv4_when_set",
            80: "test_minio_requires_empty_endpoint",
            81: "test_minio_endpoint_key_is_required",
            82: "test_powerscale_requires_nonempty_endpoint",
            83: "test_powerscale_accepts_valid_endpoint",
            84: "test_arm_host_requires_nonempty_ssh_user",
            85: "test_all_build_controls_are_required",
            86: "test_package_groups_schema_rejects_blank_package",
            87: "test_valid_repo_status_passes_schema_and_logic",
            88: "test_repo_status_requires_success",
            89: "test_repo_status_requires_only_consumer_fields",
            90: "test_repo_status_allows_empty_internet_repo_manager_values",
            91: "test_repo_status_allows_additional_repo_manager_metadata",
            92: "test_repo_status_allows_optional_repo_manager_values",
            93: "test_repo_status_rejects_invalid_port_type_or_range",
            94: "test_repo_status_validates_certificate_value_when_present",
            95: "test_repo_status_rejects_blank_url",
            96: "test_repo_status_requires_at_least_one_usable_repository",
            97: "test_repo_status_boolean_priority_fails",
            98: "test_internet_repo_status_sample_passes_contract",
            99: "test_repo_contract_runs_in_build_setup_not_general_validation",
            100: "test_supported_rhel_catalog_samples_pass_schema",
            101: "test_repo_status_ignores_unneeded_producer_fields",
            102: "test_repo_status_ignores_registry_metadata",
            103: "test_repo_status_rejects_repository_entry_without_url",
            104: "test_repo_status_allows_aarch64_only_repository_output",
            105: "test_repo_status_ignores_context_version_mismatch",
            106: "test_repo_status_ignores_context_architecture_mismatch",
            107: "test_repo_status_ignores_per_version_status",
            108: "test_repo_status_allows_unknown_architecture",
            109: "test_repo_status_does_not_count_unknown_architecture_url",
            110: "test_repo_manager_status_sample_matches_new_contract",
        },
    ),
    **_module_cases(
        "test_parse_repo_status.py",
        {
            111: "test_parse_multi_version_repo_manager_sample",
            112: "test_parse_internet_sample_uses_https_default_port",
            113: "test_parse_consumer_minimum_without_producer_metadata",
        },
    ),
    **_module_cases(
        "test_driver_group_skip.py",
        {
            114: "test_rhel_10_2_catalog_resolves_for_supported_architectures",
        },
    ),
    **_module_cases(
        "test_image_group_dictionary.py",
        {
            115: "test_dictionary_missing_file_returns_empty_document",
            116: "test_dictionary_upsert_persists_complete_entry",
            117: "test_dictionary_lookup_returns_hit_and_touches_last_used",
            118: "test_dictionary_key_isolates_group_and_architecture",
            119: "test_dictionary_rejects_incomplete_entries",
            120: "test_dictionary_rejects_incomplete_s3_paths",
            121: "test_dictionary_update_retains_valid_backup",
            122: "test_dictionary_recovers_from_valid_backup",
            123: "test_dictionary_invalid_primary_and_backup_return_empty",
            124: "test_dictionary_migrates_legacy_hash_key_on_lookup",
            125: "test_dictionary_prune_removes_only_requested_image_group",
            126: "test_dictionary_empty_upsert_is_noop",
        },
    ),
    **_module_cases(
        "test_catalog_rebuild_contract.py",
        {
            127: "test_compute_hash_includes_repository_and_engine",
            128: "test_dictionary_lookup_is_catalog_only_and_force_aware",
            129: "test_previous_hash_cache_is_config_mode_only",
            130: "test_s3_previous_backup_is_config_mode_only",
            131: "test_catalog_status_uses_composite_identity_directory",
            132: "test_successful_catalog_build_upserts_dictionary",
            133: "test_dictionary_hits_require_complete_s3_artifacts",
            134: "test_force_rebuild_is_the_only_rebuild_control",
            135: "test_latest_project_status_is_written_for_every_mode",
            136: "test_catalog_status_copy_is_catalog_mode_only",
        },
    ),
    **_module_cases(
        "test_s3_artifact_layout.py",
        {
            137: "test_thrillhouse_accepts_legacy_and_versioned_boot_pairs",
            138: "test_thrillhouse_rejects_unmatched_boot_pairs",
            139: "test_thrillhouse_rejects_malformed_boot_filenames",
        },
    ),
    **_module_cases(
        "test_catalog_reuse_state.py",
        {
            140: "test_restore_reinstates_original_build_status",
            141: "test_restore_removes_build_status_created_by_scenarios",
            142: "test_restore_failure_preserves_recovery_artifacts",
            143: "test_stale_absence_marker_recovers_absent_baseline",
            144: "test_stale_backup_recovers_baseline_before_snapshot",
            152: "test_selective_mutation_skips_layers_without_unique_groups",
            155: "test_recovery_directory_is_private_to_domain_data_root",
            156: "test_restore_prunes_empty_recovery_directories",
        },
    ),
    **_module_cases(
        "test_runner_lifecycle_safety.py",
        {
            145: "test_default_nft_skips_destructive_cleanup",
            146: "test_destructive_nft_marker_explicitly_enables_cleanup",
            147: "test_default_fvt_verification_excludes_cleanup_flows",
            148: "test_catalog_reuse_e2e_owns_execution_and_restores_state",
            162: "test_default_build_exec_skips_catalog_reuse_suite",
            163: "test_explicit_catalog_reuse_suite_runs",
            164: "test_explicit_catalog_reuse_test_selector_runs",
        },
    ),
    **_module_cases(
        "test_catalog_validation.py",
        {
            149: "test_all_catalogs_match_thrillhouse_runtime_version",
            153: "test_all_bundled_catalogs_pass_schema_and_reference_checks",
        },
    ),
    **_module_cases(
        "test_driver_group_skip.py",
        {
            154: "test_all_bundled_catalogs_resolve_nonempty_build_inputs",
        },
    ),
    **_module_cases(
        "test_registry_version_contract.py",
        {
            150: "test_registry_image_pin_is_aligned_across_lifecycle",
            151: "test_registry_deploy_reconciles_pin_changes_for_active_service",
            220: "test_domain_cleanup_removes_the_run_guard_directory",
        },
    ),
    **_module_cases(
        "test_input_validation_fail_closed.py",
        {
            157: "test_encrypted_credentials_are_validated_with_masked_errors",
            158: "test_encrypted_credentials_without_key_are_unvalidated",
            159: "test_standalone_x86_64_build_accepts_its_play_tags",
            160: "test_standalone_aarch64_build_accepts_its_play_tags",
            161: "test_uncollected_template_values_are_not_errors",
        },
    ),
    **_module_cases(
        "test_external_oci_registry.py",
        {
            202: "test_external_registry_section_is_optional_and_valid",
            203: "test_external_registry_rejects_invalid_values",
            204: "test_external_registry_required_fields_and_unknown_keys",
            205: "test_http_registry_requires_tls_verify_false",
            206: "test_https_with_tls_verify_false_is_a_warning",
            207: "test_hostname_rejects_empty_labels",
            208: "test_registry_credentials_are_optional_vault_keys",
            209: "test_input_template_keeps_external_registry_off_by_default",
            210: "test_build_status_oci_section_is_written_only_for_published_groups",
            211: "test_build_status_is_unchanged_without_external_registry",
            212: "test_build_status_records_a_sanitized_push_error_only",
            213: "test_push_tasks_are_wired_and_never_expose_credentials",
            214: "test_external_registry_field_level_limits_reject_invalid_values",
            215: "test_external_registry_field_level_limits_accept_documented_values",
            216: "test_ca_cert_path_must_be_an_existing_readable_file",
            217: "test_cleanup_flag_rejects_non_boolean_values",
            218: "test_cleanup_flag_is_optional_and_accepts_a_boolean",
            219: "test_cleanup_flag_without_harbor_warns_that_images_are_not_retained",
        },
    ),
    **_module_cases(
        "test_oci_boot_ready.py",
        {
            183: "test_complete_boot_set_merged_across_layers",
            184: "test_missing_initramfs_names_the_path",
            185: "test_missing_kernel_modules_names_the_path",
            186: "test_whiteout_removes_kernel_from_lower_layer",
            187: "test_opaque_directory_hides_lower_layer_modules",
            188: "test_opaque_directory_keeps_entries_from_its_own_layer",
            189: "test_rescue_and_debug_kernels_do_not_count",
            190: "test_absolute_and_parent_names_are_ignored",
            191: "test_dot_slash_names_are_normalized",
            192: "test_several_complete_sets_are_all_listed",
            201: "test_usr_merged_modules_directory_counts",
        },
    ),
    **_module_cases(
        "test_oci_boot_ready_check.py",
        {
            193: "test_layer_entries_are_listed_in_manifest_order",
            194: "test_manifest_without_layers_fails",
            195: "test_regctl_manifest_failure_reports_return_code",
            196: "test_manifest_timeout_is_reported",
            197: "test_layer_read_failure_reports_return_code",
            198: "test_layer_timeout_kills_the_blob_reader",
            199: "test_main_reports_complete_boot_set",
            200: "test_main_names_the_missing_path",
        },
    ),
    **_module_cases(
        "test_external_contract_live_source.py",
        {
            165: "test_external_check_skips_when_every_host_is_this_oim",
            166: "test_external_check_runs_when_a_host_is_another_server",
            167: "test_external_check_runs_with_a_pinned_host_even_when_local",
            168: "test_external_check_runs_when_required",
            169: "test_external_check_runs_when_the_file_names_no_host",
        },
    ),
    **_module_cases(
        "test_external_hosts.py",
        {
            170: "test_own_names_and_addresses_are_this_oim_without_dns",
            171: "test_alias_that_resolves_to_this_oim_is_local",
            172: "test_other_and_unresolvable_hosts_are_external",
            173: "test_slow_dns_is_cut_off",
        },
    ),
    **_module_cases(
        "test_oim_image_pinning.py",
        {
            174: "test_quadlet_image_is_tag_and_digest",
            175: "test_registry_pinned_pull_check_pull_retag",
            176: "test_registry_restart_rule_counts_pinned_pull",
            177: "test_thrillhouse_digest_matches_every_catalog",
            178: "test_thrillhouse_local_image_needs_pinned_digest_and_tags_from_digest",
            179: "test_active_minio_with_tag_only_quadlet_is_pinned_and_restarted_once",
            180: "test_minio_restart_rule_matches_registry",
        },
    ),
    **_module_cases(
        "test_cluster_leaf_certs.py",
        {
            258: "test_leaf_role_requires_the_main_domain_root_ca",
            259: "test_leaf_role_issues_verified_leaves_and_never_creates_a_root",
            260: "test_leaf_role_is_idempotent",
            261: "test_leaf_role_reissues_after_root_replacement",
            262: "test_leaf_role_reissues_when_sans_change",
            263: "test_leaf_role_reissues_when_key_does_not_match",
            264: "test_leaf_role_reissues_an_expiring_leaf",
            265: "test_leaf_role_issues_only_this_domains_services_and_no_root",
            266: "test_cleanup_removes_domain_leaves_but_never_the_root_ca",
            267: "test_services_restart_after_certificate_rotation",
            268: "test_health_checks_use_verified_https",
            269: "test_build_trust_failures_are_not_suppressed",
            270: "test_existing_regctl_with_tls_disabled_is_upgraded_to_tls_enabled",
            271: "test_both_architectures_trust_the_cluster_root",
            272: "test_regctl_configuration_uses_argv_and_is_separate_from_installation",
            273: "test_powerscale_and_local_minio_are_both_verified",
            274: "test_build_registry_entry_is_reconciled_idempotently",
            275: "test_no_regctl_registry_set_uses_a_templated_cmd_string",
        },
    ),
    **_module_cases(
        "test_oim_image_pinning.py",
        {
            276: "test_thrillhouse_source_pin_is_a_full_commit_and_equal_on_both_architectures",
            277: "test_released_pull_and_source_build_are_mutually_exclusive",
            278: "test_source_build_verifies_commit_and_revision_label",
        },
    ),
    **_module_cases(
        "test_powerscale_tls.py",
        {
            279: "test_tls_trust_copies_are_identical_to_discovery",
            280: "test_powerscale_tls_copies_are_identical",
            281: "test_parse_endpoint_accepts_https_host_and_port",
            282: "test_parse_endpoint_accepts_an_address_literal",
            283: "test_parse_endpoint_rejects_http_paths_and_credentials",
            284: "test_verified_endpoint_returns_the_inspected_bundle_and_ipxe_profile",
            285: "test_ca_bundle_is_split_one_certificate_per_file",
            286: "test_pinned_leaf_is_rejected_because_ipxe_trusts_cas_only",
            287: "test_wrong_ca_and_wrong_san_fail_closed",
            288: "test_tls13_only_server_is_rejected_for_ipxe",
            289: "test_tls12_server_without_an_ipxe_cipher_is_rejected",
            290: "test_rsa_pss_signed_server_certificate_is_rejected_for_ipxe",
            291: "test_ecdsa_p256_chain_is_accepted",
            292: "test_hostname_endpoint_warns_about_dns_for_booting_nodes",
            293: "test_group_writable_ca_file_is_rejected",
            294: "test_schema_requires_https_and_ca_for_powerscale",
            295: "test_validator_checks_the_ca_file_without_network",
            296: "test_shipped_input_template_declares_an_empty_ca_for_minio",
            297: "test_ca_close_to_expiry_is_reported",
        },
    ),
    **_module_cases(
        "test_powerscale_build_integration.py",
        {
            298: "test_trust_role_installs_verified_bundle_then_removes_it_for_minio",
            299: "test_trust_role_fails_closed_before_any_file_is_written",
            300: "test_build_container_mounts_the_boot_store_ca_per_architecture",
            301: "test_base_image_bakes_and_asserts_every_boot_anchor",
            302: "test_image_cache_key_changes_with_every_trust_input",
            303: "test_s3cfg_verifies_powerscale_with_the_verified_bundle",
            304: "test_runtime_reachability_check_no_longer_disables_verification",
            305: "test_prepare_verifies_powerscale_before_s3cfg_holds_credentials",
            306: "test_build_status_records_the_boot_store_ca",
            307: "test_cleanup_removes_the_powerscale_trust",
        },
    ),
    **_module_cases(
        "test_input_validation_schema.py",
        {
            308: "test_powerscale_requires_ca_cert_path",
            309: "test_powerscale_rejects_plain_http",
        },
    ),
}

if len(set(UT_TEST_CASE_IDS.values())) != len(UT_TEST_CASE_IDS):
    raise ValueError("Image Build Manager UT test-case IDs must be unique")
