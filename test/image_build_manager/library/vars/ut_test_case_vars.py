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
            312: "test_domain_cleanup_removes_the_run_guard_directory",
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
            313: "test_external_registry_host_valid_forms_accepted",
            314: "test_bracketed_ipv6_host_rejected",
            315: "test_unsupported_ipv6_class_rejected",
            316: "test_malformed_host_rejected",
            317: "test_endpoint_and_reference_construction_brackets_ipv6",
            318: "test_tls_failure_message_names_host_and_suggests_hostname",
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
        "test_ipv6_dual_stack_contract.py",
        {
            181: "test_minio_probes_run_even_when_minio_is_already_active",
            182: "test_minio_ipv6_failure_names_address_and_port",
            220: "test_podman_ipv6_precheck_skips_external_s3",
            221: "test_registry_checks_each_family_and_the_container_network",
            222: "test_boot_endpoint_schema_rejects_ipv6_literals",
            223: "test_boot_endpoint_validation_covers_bracketed_and_unbracketed_ipv6",
            224: "test_readme_does_not_describe_a_proxy",
            225: "test_regex_search_conditions_are_explicit_booleans",
            226: "test_schema_does_not_add_a_bucket_property",
            227: "test_minio_console_is_probed_separately_for_each_family",
            228: "test_boot_endpoint_is_derived_per_provider",
            229: "test_boot_endpoint_is_empty_for_local_minio",
            230: "test_build_status_template_uses_the_derived_value_without_an_ipv4_default",
            231: "test_ignored_boot_endpoint_warns_and_pauses_ten_seconds",
            232: "test_precheck_also_validates_the_oim_hostname",
            233: "test_failure_and_warning_messages_live_in_role_vars",
            234: "test_podman_ipv6_precheck_distinguishes_a_flag_only_network",
            235: "test_ipv6_boot_endpoint_is_rejected_saying_it_must_be_reachable_over_ipv4",
            236: "test_other_malformed_boot_endpoint_gets_the_accepted_form",
            237: "test_valid_boot_endpoints_pass_the_schema",
            238: "test_rejected_ipv6_classes_are_named",
            239: "test_unique_local_and_global_unicast_are_accepted",
            240: "test_ipv6_check_reports_class_before_interface",
            241: "test_ipv6_must_be_on_the_admin_interface",
            242: "test_missing_oim_hostname_fails_naming_the_inputs",
            243: "test_hostname_must_resolve_to_declared_addresses",
            244: "test_hostname_resolving_to_both_families_passes",
        },
    ),
    **_module_cases(
        "test_ipv6_er_unit_cases.py",
        {
            254: "test_load_config_reads_the_oim_identity_from_the_environment",
            255: "test_load_config_derives_the_name_when_the_export_is_absent",
            256: "test_load_config_falls_back_to_the_documented_defaults",
            257: "test_minio_and_registry_publish_only_their_own_ports_on_all_addresses",
            258: "test_ipv6_probes_are_skipped_in_ipv4_only_mode_and_ipv4_still_runs",
            259: "test_registry_host_is_the_oim_hostname_never_an_address",
            260: "test_registry_host_falls_back_to_the_fqdn_of_the_short_name_and_domain",
            261: "test_s3_endpoint_is_the_hostname_for_minio_and_passed_through_for_external",
            262: "test_endpoint_url_forms_are_accepted_or_rejected",
            263: "test_no_any_interface_fallback_when_the_admin_ipv4_is_on_no_interface",
            264: "test_an_ipv6_on_no_interface_fails_naming_the_available_addresses",
            265: "test_every_documented_message_of_the_story_exists_in_the_role_variables",
            266: "test_a_missing_input_changes_no_state_before_the_check_fails",
        },
    ),
    **_module_cases(
        "test_er_img_001_case_map.py",
        {
            267: "test_every_mapped_test_exists_in_its_file",
            268: "test_every_er_case_has_at_least_one_test_in_each_listed_file",
            269: "test_the_readme_table_lists_every_mapped_test",
        },
    ),
    **_module_cases(
        "test_image_tooling_validation.py",
        {
            270: "test_the_requirements_name_the_three_components_for_rhel",
            271: "test_a_complete_base_satisfies_every_image",
            272: "test_a_group_can_supply_what_the_base_lacks_but_the_base_image_still_fails",
            273: "test_architecture_suffixes_and_blank_entries_are_normalised",
            274: "test_a_similarly_named_package_does_not_satisfy_a_component",
            275: "test_each_catalog_base_version_is_checked_on_its_own",
            276: "test_os_family_maps_the_rhel_family_and_leaves_others_unvalidated",
            277: "test_the_message_names_each_image_with_the_components_it_lacks",
            278: "test_the_role_task_passes_a_complete_configuration",
            279: "test_the_role_task_fails_naming_the_functional_group_and_the_component",
            280: "test_the_role_task_points_at_the_catalog_in_catalog_mode",
            281: "test_an_unknown_os_is_reported_as_not_validated_never_as_passed",
            282: "test_the_validation_runs_between_resolution_and_the_repository_fetch",
            283: "test_the_run_lists_the_address_families_each_service_serves",
            284: "test_the_run_lists_the_endpoints_written_to_build_status",
        },
    ),
    **_module_cases(
        "test_image_ipv6_helpers.py",
        {
            302: "test_the_groups_of_one_architecture_are_the_ones_the_role_builds",
            303: "test_a_project_without_package_groups_returns_none",
            304: "test_removing_a_package_removes_it_from_the_base_and_every_group",
            305: "test_the_default_network_ipv6_state_is_read_from_its_subnets",
            306: "test_container_ids_are_empty_for_a_container_that_does_not_exist",
        },
    ),
    **_module_cases(
        "test_dual_stack_helpers.py",
        {
            285: "test_the_configured_provider_is_read_and_defaults_to_minio",
            286: "test_a_missing_config_defaults_to_minio",
            287: "test_the_gate_skips_the_local_minio_checks_for_an_external_provider",
            288: "test_the_gate_is_off_unless_the_caller_asks_for_it",
            289: "test_the_gate_passes_for_minio_with_a_running_service",
        },
    ),
    **_module_cases(
        "test_hostname_mode_checks.py",
        {
            290: "test_the_name_is_the_oim_hostname_or_hostname_dot_domain",
            291: "test_canonical_form_ignores_case_zero_runs_and_brackets",
            292: "test_the_name_must_resolve_to_every_declared_address",
            293: "test_no_name_fails_naming_the_inputs",
            294: "test_a_declared_admin_ipv6_must_be_assigned",
            295: "test_ipv4_only_probes_one_family_and_dual_stack_probes_both",
            296: "test_an_external_s3_leaves_minio_out_and_a_failing_probe_is_named",
            297: "test_a_local_minio_status_uses_the_hostname_and_an_empty_boot_endpoint",
            298: "test_a_status_that_breaks_the_hostname_contract_fails",
            299: "test_an_external_s3_is_passed_through_and_boot_only_for_an_ipv6_literal",
            300: "test_a_missing_status_is_reported_as_not_found",
            301: "test_the_external_oim_repo_url_uses_the_name_before_any_address",
        },
    ),
    **_module_cases(
        "test_oci_lab_prerequisites.py",
        {
            307: "test_lab_skip_reason_is_empty_when_the_source_image_is_available",
            308: "test_lab_skip_reason_names_the_registry_and_image_when_regctl_cannot_read_it",
            309: "test_lab_fixture_skips_before_it_creates_anything",
            310: "test_lab_fixture_runs_normally_when_the_prerequisite_is_there",
            311: "test_test_case_id_is_resolved_for_run_playbook_tests",
        },
    ),
}

if len(set(UT_TEST_CASE_IDS.values())) != len(UT_TEST_CASE_IDS):
    raise ValueError("Image Build Manager UT test-case IDs must be unique")
