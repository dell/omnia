# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.

"""Stable test-case IDs for Repo Manager unit tests."""

_REDACTION = "test_error_message_redaction.py"


def _class_cases(file_name, class_name, cases):
    """Build explicit pytest-node-to-test-case-ID mappings for one class."""
    return {
        f"{file_name}::{class_name}::{method_name}": f"RM_UT_{sequence:03d}"
        for sequence, method_name in cases.items()
    }


# Every sequence is explicit so formatting or test collection order cannot
# renumber a published case. Add new cases with the next available sequence.
UT_TEST_CASE_IDS = {
    **_class_cases(
        "test_cleanup_contract.py",
        "CleanupContextTests",
        {
            1: "test_bare_file_request_expands_to_exact_context_matches",
            2: "test_cases_one_to_four_use_target_version_log",
            3: "test_content_directory_cleanup_preserves_other_contexts",
            4: "test_cross_version_cleanup_uses_aggregate_log",
            5: "test_dual_architecture_shared_artifact_uses_version_log",
            6: "test_group_status_update_is_version_scoped",
            7: "test_malformed_python_cleanup_identity_is_rejected",
            8: "test_pinned_python_request_expands_to_exact_versions",
            9: "test_repository_removal_is_version_and_architecture_scoped",
            10: "test_shared_container_is_invalidated_in_every_owning_context",
        },
    ),
    **_class_cases(
        "test_cleanup_contract.py",
        "CleanupStateTests",
        {
            11: "test_already_absent_object_is_unchanged",
            12: "test_configuration_cleanup_invalidates_before_stopping_pulp",
            13: "test_credential_cleanup_default_and_preserve_values_are_documented",
            14: "test_full_cleanup_invalidates_consumers_before_stopping_pulp",
            15: "test_full_cleanup_preserves_managed_cli_chain",
            16: "test_not_found_query_is_confirmed_absence",
            17: "test_operational_query_error_is_unknown",
            18: "test_orphan_timeout_exceeds_general_command_timeout",
            19: "test_pulp_cli_uses_fixed_system_path",
            20: "test_pulp_repo_stanza_removal_is_idempotent",
            21: "test_repo_status_invalidation_is_idempotent",
            22: "test_repo_status_outside_runtime_root_is_rejected",
            23: "test_unknown_object_state_does_not_trigger_deletion",
            24: "test_verified_object_deletion_is_changed",
        },
    ),
    **_class_cases(
        "test_common_vars.py",
        "CommonVarsTests",
        {
            25: "test_blank_catalog_path_uses_default",
            26: "test_catalog_path_falls_back_below_omnia_data_path",
            27: "test_catalog_path_uses_explicit_catalog_file",
        },
    ),
    **_class_cases(
        "test_container_reconciliation.py",
        "ContainerReconciliationTests",
        {
            30: "test_distribution_must_reference_current_repository_state",
            31: "test_distribution_query_error_does_not_trigger_mutation",
            32: "test_missing_distribution_is_incomplete",
            33: "test_missing_tag_is_incomplete",
            34: "test_new_tag_is_union_with_existing_tags",
            35: "test_ready_tag_and_distribution_are_reused",
            36: "test_remote_tag_query_error_does_not_become_empty_tag_set",
            37: "test_repository_query_error_is_not_treated_as_absent",
        },
    ),
    **_class_cases(
        "test_dataset_generator.py",
        "DatasetGeneratorTests",
        {
            38: "test_dataset_name_accepts_portable_identifier",
            39: "test_dataset_name_rejects_path_traversal",
            40: "test_declared_non_secret_override_is_allowed",
            41: "test_from_src_copies_only_public_input_allowlist",
            42: "test_secret_like_override_is_rejected",
            43: "test_unknown_override_is_rejected",
        },
    ),
    **_class_cases(
        "test_dataset_contract.py",
        "DatasetContractTests",
        {
            127: "test_atomic_publication_restores_previous_dataset",
            128: "test_batch_scenarios_expose_dataset_controls",
            129: "test_check_mode_detects_dataset_drift",
            130: "test_checked_in_dataset_is_current",
            131: "test_credential_like_dataset_file_fails_closed",
            132: "test_dataset_symlink_fails_closed",
            133: "test_dry_run_generates_without_publishing",
            134: "test_empty_dataset_validates_canonical_source_fallback",
            135: "test_host_resolution_rejects_unsafe_or_missing_datasets",
            136: "test_incomplete_named_dataset_fails_closed",
            137: "test_invalid_dataset_yaml_fails_closed",
            138: "test_invalid_sync_override_fails_closed",
            139: "test_manifest_records_provenance_and_artifact_hashes",
            140: "test_missing_named_dataset_fails_closed",
            141: "test_repeated_generation_is_reproducible",
            142: "test_sync_staging_copies_only_public_input_allowlist",
            143: "test_named_dataset_reaches_remote_sync_staging",
        },
    ),
    **_class_cases(
        "test_dnf_retry.py",
        "DnfRetryTests",
        {
            44: "test_checksum_failure_is_not_retried",
            45: "test_non_retryable_marker_wins_over_transient_marker",
            46: "test_package_not_found_is_not_retried",
            47: "test_success_runs_once_without_sleep",
            48: "test_transient_failure_retries_then_succeeds",
            49: "test_transient_failure_stops_after_configured_attempts",
            50: "test_warning_reports_next_attempt_numbers",
        },
    ),
    **_class_cases(
        "test_framework_contract.py",
        "FrameworkContractTests",
        {
            51: "test_batch_commands_use_the_shared_runner_vocabulary",
            52: "test_batch_fvt_scenarios_match_registered_tags",
            53: "test_batch_test_targets_have_a_deploy_trigger",
            54: "test_catalog_lifecycle_requires_one_real_suite",
            55: "test_catalog_lifecycle_suites_call_their_public_tags",
            56: "test_catalog_lifecycle_without_exact_suite_fails_closed",
            57: "test_catalog_suite_dispatches_one_full_flow",
            58: "test_declared_suites_are_real_immediate_directories",
            59: "test_declared_tc_id_wins_over_nested_logger_state",
            60: "test_destructive_cleanup_scenarios_are_excluded_from_all",
            61: "test_entrypoint_forwards_the_lifecycle_contract",
            62: "test_full_cleanup_fvt_matches_preserved_cli_contract",
            63: "test_lifecycle_scenarios_call_the_intended_public_tags",
            64: "test_nonfunctional_category_is_registered_and_present",
            65: "test_playbook_callers_use_supported_verbosity_keyword",
            66: "test_playbook_wrapper_uses_supported_verbosity_keyword",
            67: "test_pytest_entrypoint_can_import_shared_ut_loader",
            68: "test_pytest_reporting_hooks_are_defined_once",
            339: "test_repo_sync_is_explicit_only",
            69: "test_runner_entrypoint_dependencies_are_importable",
            70: "test_selected_suite_is_forwarded_to_execution",
            71: "test_shell_entrypoint_prefers_the_local_virtual_environment",
            72: "test_suite_execution_keeps_deploy_scope_exact",
            73: "test_suite_execution_preserves_image_build_manager_root_trigger",
            74: "test_unit_category_is_registered_in_batch_config",
            75: "test_unit_startup_does_not_connect_or_sync",
            76: "test_untagged_execution_uses_ordered_lifecycle_paths",
            77: "test_untagged_lifecycle_is_ordered_and_non_destructive",
            78: "test_untagged_verification_excludes_destructive_markers",
            79: "test_verify_only_targets_are_not_configured_for_execution",
            126: "test_report_names_follow_standard_convention",
        },
    ),
    **_class_cases(
        "test_fvt_policy_helpers.py",
        "FvtPolicyHelperTests",
        {
            80: "test_deployed_repos_come_from_catalog_status",
            81: "test_global_caching_uses_lowercase_key",
            82: "test_pulp_repository_list_counts_json_entries",
            83: "test_pulp_repository_list_rejects_non_list_json",
            84: "test_repo_caching_uses_lowercase_global_key",
            85: "test_repository_source_type_uses_configured_url",
            205: "test_configured_repository_contexts_cover_every_selected_context",
            206: "test_deployed_repository_contexts_fail_closed",
            207: "test_content_access_uses_literal_curl_status_token",
        },
    ),
    **_class_cases(
        "test_mirror_state.py",
        "MirrorStateTests",
        {
            86: "test_ambiguous_name_match_does_not_select_an_identity",
            87: "test_corrupt_index_is_not_treated_as_confirmed_absence",
            88: "test_failed_mirror_replacement_removes_temporary_file",
            89: "test_filter_processes_only_actionable_states",
            90: "test_global_index_replacement_failure_cleans_temporary_file",
            91: "test_mirror_replacement_failure_preserves_previous_file",
            92: "test_missing_index_starts_with_current_empty_schema",
            93: "test_rerun_classifies_absent_failed_pending_and_mirrored",
            94: "test_save_updates_summary_and_schema",
        },
    ),
    **_class_cases(
        "test_pulp_command_contract.py",
        "PulpCommandBuilderTests",
        {
            95: "test_cleanup_tokens_are_allowlisted",
            96: "test_compatibility_exports_remain_valid",
            97: "test_container_remote_command_does_not_accept_credentials",
            98: "test_every_static_template_is_structured",
            99: "test_executable_override_changes_only_argv_zero",
            100: "test_file_path_with_spaces_remains_one_argument",
            101: "test_name_and_href_are_mutually_exclusive",
            102: "test_task_filters_are_built_centrally",
            103: "test_task_state_is_allowlisted",
            104: "test_template_returns_fresh_structured_argv",
        },
    ),
    **_class_cases(
        "test_pulp_command_contract.py",
        "PulpCommandSourceBoundaryTests",
        {
            105: "test_pulp_command_module_does_not_own_dnf",
            106: "test_pulp_commands_are_not_defined_at_python_call_sites",
            107: "test_yaml_common_commands_have_one_definition",
        },
    ),
    **_class_cases(
        "test_repo_file_state.py",
        "RepoFileUtilityTests",
        {
            108: "test_atomic_write_is_idempotent",
            109: "test_read_only_destination_is_rejected_before_write",
            110: "test_symbolic_link_target_is_rejected",
        },
    ),
    **_class_cases(
        "test_repo_settings.py",
        "RepoSettingsTests",
        {
            111: "test_default_is_used_for_missing_key",
            112: "test_false_boolean_environment_override_is_typed",
            113: "test_invalid_boolean_environment_override_is_rejected",
            114: "test_invalid_integer_environment_override_is_rejected",
            115: "test_true_boolean_environment_override_is_typed",
            116: "test_valid_integer_environment_override",
            117: "test_yaml_value_is_used_when_environment_is_absent",
        },
    ),
    **_class_cases(
        "test_status_contract.py",
        "StatusBuilderTests",
        {
            118: "test_context_summary_contains_only_public_stable_fields",
            119: "test_failure_keeps_later_context_pending",
            120: "test_first_context_resets_stale_selected_version_status",
            121: "test_success_requires_every_selected_context",
            122: "test_version_mapping_removes_unselected_versions",
        },
    ),
    **_class_cases(
        "test_status_contract.py",
        "StatusPublicationTests",
        {
            123: "test_atomic_write_preserves_previous_status_on_replace_failure",
            124: "test_failed_status_contains_no_consumable_repository_urls",
            125: "test_separate_file_repos_by_version_field_is_not_introduced",
        },
    ),
    **_class_cases(
        "test_artifact_reuse.py",
        "ArtifactCompatibilityTests",
        {
            144: "test_content_architecture_is_read_from_managed_path",
            145: "test_shell_reuses_verified_bytes_without_network_download",
            146: "test_galaxy_reuses_exact_collection_version",
            147: "test_iso_cache_identity_is_architecture_scoped",
        },
    ),
    **_class_cases(
        "test_artifact_reuse.py",
        "DirectRpmProcessorTests",
        {
            148: "test_distribution_reconciliation_uses_exact_repository",
            149: "test_failed_download_leaves_no_partial_rpm",
        },
    ),
    **_class_cases(
        "test_cleanup_contract.py",
        "CleanupContextTests",
        {150: "test_repository_removal_also_clears_its_retry_checkpoint"},
    ),
    **_class_cases(
        "test_cleanup_contract.py",
        "CleanupStateTests",
        {
            151: "test_file_cleanup_stops_when_owner_state_cannot_be_saved",
            152: "test_configured_registry_repo_matches_endpoint_mirror_rows",
        },
    ),
    **_class_cases(
        "test_container_reconciliation.py",
        "ContainerReconciliationTests",
        {
            153: "test_direct_manifest_requires_target_architecture",
            154: "test_wrong_container_architecture_is_incomplete",
            155: "test_multiarch_index_supports_arm64_context",
            157: "test_ready_public_image_skips_upstream_tag_validation",
            158: "test_ready_configured_image_reconciles_without_tag_validation",
            159: "test_incomplete_public_image_validates_and_synchronizes",
            160: "test_invalid_public_tag_is_rejected_before_persistent_mutation",
            161: "test_second_os_context_reuses_first_image_sync",
            162: "test_process_image_preserves_positional_logger_compatibility",
            163: "test_remote_query_error_does_not_trigger_create",
            164: "test_confirmed_missing_remote_is_created",
        },
    ),
    **_class_cases(
        "test_context_resolution.py",
        "ContextResolutionTests",
        {
            165: "test_cases_one_to_six_resolve_exact_contexts",
            166: "test_single_version_preserves_legacy_os_version",
            167: "test_multiple_versions_require_execution_contexts",
            168: "test_numeric_version_sort_does_not_use_lexical_order",
            169: "test_invalid_functional_layer_fails_closed",
        },
    ),
    **_class_cases(
        "test_mirror_state.py",
        "MirrorStateTests",
        {
            170: "test_repository_checkpoint_preserves_last_good_version_on_failure",
            171: "test_resync_checkpoint_marks_only_selected_packages_pending",
        },
    ),
    **_class_cases(
        "test_mirror_state.py",
        "RpmTaskSelectionTests",
        {
            172: "test_normal_rerun_does_not_requeue_successful_rpms",
            173: "test_targeted_resync_selects_only_packages_from_exact_repository",
            174: "test_resync_all_selects_every_successful_rpm",
            175: "test_failed_repository_checkpoint_selects_its_packages",
            176: "test_policy_transition_selects_affected_repository_only",
        },
    ),
    **_class_cases(
        "test_pulp_object_state.py",
        "PulpObjectStateTests",
        {
            177: "test_successful_json_query_is_present",
            178: "test_explicit_not_found_query_is_absent",
            179: "test_operational_query_failure_is_unknown",
            180: "test_unknown_file_repository_state_causes_no_mutation",
            181: "test_file_content_reuses_digest_without_upload",
            182: "test_python_content_reuses_digest_without_upload",
            183: "test_unknown_content_query_causes_no_mutation",
            184: "test_distribution_accepts_expected_repository_binding",
            185: "test_distribution_rejects_wrong_repository_binding",
        },
    ),
    **_class_cases(
        "test_shared_artifact_state.py",
        "SharedArtifactStateTests",
        {
            186: "test_record_and_restore_verify_bytes_and_track_owner",
            187: "test_digest_tamper_disables_reuse",
            188: "test_source_validator_mismatch_disables_reuse",
            189: "test_symlink_state_directory_is_rejected",
            190: "test_corrupt_state_fails_closed_without_overwrite",
            191: "test_failed_atomic_replace_preserves_previous_state",
            192: "test_path_outside_data_root_is_rejected",
            193: "test_malformed_entry_fails_closed",
            194: "test_removing_one_owner_retains_another_verified_path",
            195: "test_removing_final_owner_drops_private_cache_record",
            196: "test_absent_owner_is_a_successful_noop",
            197: "test_owner_removal_reports_atomic_write_failure",
            198: "test_type_cleanup_removes_only_selected_cache_hints",
            199: "test_weak_etag_without_other_validators_disables_reuse",
        },
    ),
    **_class_cases(
        "test_shared_artifact_state.py",
        "GitArtifactProcessorTests",
        {
            200: "test_annotated_tag_prefers_peeled_commit",
            201: "test_ambiguous_branch_and_tag_fail_closed",
        },
    ),
    **_class_cases(
        "test_status_contract.py",
        "StatusPublicationTests",
        {
            202: "test_file_repositories_are_published_by_version",
            203: "test_missing_repository_fails_only_the_affected_version",
            204: "test_status_failure_message_receives_missing_contexts",
            208: "test_subscription_additional_repo_priority_is_published",
        },
    ),
    **_class_cases(
        "test_pulp_container_remote_api.py",
        "AuthenticatedContainerRemoteTests",
        {
            209: "test_async_update_waits_for_completed_task",
            210: "test_synchronous_update_response_remains_supported",
            211: "test_failed_async_update_is_reported",
            212: "test_invalid_async_task_href_is_rejected",
        },
    ),
    **_class_cases(
        "test_exact_mirror_reconciliation.py",
        "ExactMirrorCommandTests",
        {
            213: "test_exact_and_normal_sync_commands_remain_separate",
            214: "test_exact_sync_uses_mirror_content_only",
            215: "test_nested_content_summary_reports_package_delta",
            216: "test_normal_sync_does_not_change_policy",
        },
    ),
    **_class_cases(
        "test_exact_mirror_reconciliation.py",
        "ExactMirrorSafetyTests",
        {
            217: "test_duplicate_catalog_repository_identity_fails_closed",
            218: "test_empty_catalog_repository_list_fails_closed",
            219: "test_failed_metadata_validation_restores_old_publication",
            220: "test_orphan_cleanup_runs_only_after_every_repo_succeeds",
            221: "test_pruning_occurs_after_replacement_validation",
            222: "test_pruning_preserves_empty_and_current_versions",
            223: "test_repository_failure_blocks_orphan_cleanup_and_later_repos",
        },
    ),

    **_class_cases(
        "test_exact_mirror_reconciliation.py",
        "ExactMirrorCommandTests",
        {
            224: "test_repomd_validation_rejects_non_https_origin",
            225: "test_repomd_validation_rejects_xml_entities",
        },
    ),
    **_class_cases(
        "test_catalog_compatibility_warnings.py",
        "Con004ImageTagTests",
        {
            226: "test_agreeing_image_tags_and_rpm_versions_produce_no_warning",
            227: "test_image_tag_downgrade_relative_to_sibling_rpm_is_flagged",
            228: "test_untouched_disagreement_is_not_reported",
        },
    ),
    **_class_cases(
        "test_catalog_compatibility_warnings.py",
        "Con004RepositoryIdentifierTests",
        {
            229: "test_reponame_and_rpm_name_in_agreement_produce_no_warning",
            230: "test_reponame_downgrade_independent_of_rpm_name_is_flagged",
        },
    ),
    **_class_cases(
        "test_catalog_component_diff.py",
        "ComponentDiffTests",
        {
            231: "test_exhaustive_small_sequences",
            232: "test_htop_append_contains_only_added_component",
            233: "test_invalid_component_operations_fail_without_mutation",
            234: "test_large_list_small_edit_stays_compact",
            235: "test_late_failure_leaves_source_unchanged",
            236: "test_legacy_set_and_whole_owner_add_remove",
            237: "test_metadata_changes_use_legacy_replacement",
            238: "test_multiple_edits_count_as_one_changed_owner",
            239: "test_no_change_is_empty",
            240: "test_ordered_edits_and_duplicates_round_trip",
        },
    ),
    **_class_cases(
        "test_catalog_diff_cli.py",
        "DiffOutputCollisionTests",
        {
            241: "test_distinct_output_paths_succeed",
            242: "test_forward_and_reverse_outputs_cannot_collide",
            243: "test_output_cannot_equal_an_input",
            244: "test_symlinked_output_alias_of_an_input_is_rejected",
        },
    ),
    **_class_cases(
        "test_catalog_diff_cli.py",
        "DiffSchemaRequiredTests",
        {
            245: "test_allow_schemaless_succeeds_with_disclosed_degraded_warning",
            246: "test_component_append_emits_compact_patch_and_changed_group_report",
            247: "test_missing_schema_and_no_override_is_rejected",
            248: "test_schema_supplied_succeeds_without_degraded_warning",
        },
    ),
    **_class_cases(
        "test_catalog_schema_prerequisites.py",
        "SchemaPrerequisiteTests",
        {
            249: "test_commands_fail_without_touching_catalogs_or_outputs",
            250: "test_invalid_catalog_is_rejected_when_schema_runs",
            251: "test_missing_library_rejects_valid_and_invalid_catalogs",
            252: "test_missing_schema_is_an_error",
            253: "test_no_schema_keeps_explicit_business_rule_only_behavior",
            254: "test_unreadable_schema_is_an_error",
            255: "test_valid_catalog_passes_with_schema_library_available",
        },
    ),
    **_class_cases(
        "test_catalog_write_boundary.py",
        "FindPathCollisionsTests",
        {
            256: "test_differently_spelled_same_path_collides",
            257: "test_falsy_paths_are_ignored",
            258: "test_identical_path_strings_collide",
            259: "test_no_collision_among_distinct_paths",
            260: "test_symlink_alias_collides_with_its_target",
        },
    ),
    **_class_cases(
        "test_catalog_write_boundary.py",
        "ResolveAndValidateCatalogPathTests",
        {
            261: "test_absolute_path_elsewhere_is_rejected",
            262: "test_dotdot_escape_is_rejected",
            263: "test_path_inside_root_is_accepted",
            264: "test_root_itself_is_accepted",
            265: "test_symlinked_leaf_escape_is_rejected",
            266: "test_symlinked_parent_directory_escape_is_rejected",
        },
    ),
    **_class_cases(
        "test_catalog_write_boundary.py",
        "WriteCatalogBoundaryTests",
        {
            267: "test_no_temp_file_left_behind_on_success",
            268: "test_without_allowed_root_behavior_is_unchanged",
            269: "test_write_inside_root_succeeds",
            270: "test_write_outside_root_raises_and_writes_nothing",
        },
    ),
    # ── Error message redaction (top-level functions) ─────────────────────
    f"{_REDACTION}::test_schema_yaml_error_does_not_return_file_content": "RM_UT_271",
    f"{_REDACTION}::test_vault_write_read_failure_reports_type_only": "RM_UT_272",
    f"{_REDACTION}::test_vault_write_unexpected_failure_still_fails_cleanly": "RM_UT_273",
    f"{_REDACTION}::test_csv_own_messages_are_unchanged": "RM_UT_274",
    f"{_REDACTION}::test_csv_decode_error_reports_type_only": "RM_UT_275",
    f"{_REDACTION}::test_csv_read_failures_do_not_echo_exception_text": "RM_UT_276",
    f"{_REDACTION}::test_input_data_unexpected_error_logs_type_only": "RM_UT_277",
    f"{_REDACTION}::test_vault_write_yaml_error_includes_line_column": "RM_UT_288",
    f"{_REDACTION}::test_vault_view_requires_no_log": "RM_UT_537",
    f"{_REDACTION}::test_vault_view_returns_data_when_no_log_set": "RM_UT_538",
    f"{_REDACTION}::test_createlogger_rejects_unsafe_names": "RM_UT_539",
    f"{_REDACTION}::test_createlogger_rejects_symlink_escape": "RM_UT_542",
    f"{_REDACTION}::test_createlogger_uses_log_dir_for_valid_name": "RM_UT_543",
    f"{_REDACTION}::test_is_valid_project_name": "RM_UT_544",
    f"{_REDACTION}::"
    "test_write_status_to_file_keeps_running_when_mirror_index_update_fails": "RM_UT_278",
    "test_vault_in_memory_read.py::"
    "test_process_encrypted_file_yaml_error_does_not_echo_content": "RM_UT_279",
    **_class_cases(
        "test_pulp_container_remote_api.py",
        "RestClientCompatibilityTests",
        {
            280: "test_request_json_returns_none_for_explicit_and_fallback_errors",
            281: "test_raw_get_returns_none_for_explicit_and_fallback_errors",
        },
    ),
    **_class_cases(
        "test_container_reconciliation.py",
        "ContainerReconciliationTests",
        {
            282: "test_remote_tag_attribute_error_is_normalized",
            283: "test_remote_tag_type_error_is_normalized",
        },
    ),
    **_class_cases(
        "test_pulp_repo_name_migration_contract.py",
        "PulpRepoNameMigrationContractTests",
        {
            284: "test_load_config_invalid_cli_section_keeps_session_invalid",
            285: "test_read_toml_config_returns_none_on_parser_type_error",
            286: "test_http_methods_return_standard_failure_dict_on_type_error",
        },
    ),
    "test_vault_in_memory_read.py::"
    "test_process_encrypted_file_vault_error_does_not_echo_stderr": "RM_UT_287",
    **_class_cases(
        "test_input_validation_fail_closed.py",
        "ValidateInputTagFailClosedTests",
        {
            289: "test_unknown_tag_alone_is_rejected",
            290: "test_known_tag_with_unknown_tag_is_rejected",
            291: "test_empty_tag_list_is_rejected",
            292: "test_operation_only_tag_is_rejected",
            293: "test_operation_tag_with_validation_tag_validates_files",
            294: "test_valid_tag_with_missing_required_file_fails",
            295: "test_missing_schema_for_mapped_file_fails",
        },
    ),
    **_class_cases(
        "test_input_validation_fail_closed.py",
        "ValidationTagScopeTests",
        {
            296: "test_deploy_pulp_endpoint_contract_is_scoped_to_its_include",
        },
    ),
    **_class_cases(
        "test_input_validation_fail_closed.py",
        "CredentialFileValidationContractTests",
        {
            297: "test_credential_file_is_mapped_for_every_repo_config_tag",
            298: "test_schema_accepts_document_written_by_credential_collection",
            299: "test_schema_rejects_missing_pulp_password",
            300: "test_schema_rejects_unknown_top_level_key",
            301: "test_schema_rejects_incomplete_registry_credential",
        },
    ),
    **_class_cases(
        "test_input_validation_fail_closed.py",
        "SupportedTagsContractTests",
        {
            302: "test_supported_tags_cover_public_and_play_tags",
            303: "test_internal_pulp_tag_is_rejected",
            304: "test_run_tag_modifiers_are_supported",
            305: "test_guard_tags_are_accepted_by_validate_input",
        },
    ),
    # ── Vault in-memory read (top-level functions) ────────────────────────
    (
        "test_vault_in_memory_read.py"
        "::test_process_encrypted_file_reads_without_touching_file"
    ): "RM_UT_306",
    (
        "test_vault_in_memory_read.py"
        "::test_process_encrypted_file_wrong_key_fails_and_file_untouched"
    ): "RM_UT_307",
    (
        "test_vault_in_memory_read.py"
        "::test_process_encrypted_file_malformed_yaml_fails_and_file_untouched"
    ): "RM_UT_308",
    (
        "test_vault_in_memory_read.py"
        "::test_yml_line_number_on_vaulted_file"
    ): "RM_UT_309",
    (
        "test_vault_in_memory_read.py"
        "::test_yml_line_number_vault_failure_raises_and_file_untouched"
    ): "RM_UT_310",
    (
        "test_vault_in_memory_read.py"
        "::test_no_in_place_decrypt_helpers_remain"
    ): "RM_UT_311",
    (
        "test_vault_in_memory_read.py"
        "::test_schema_reports_all_errors_when_line_lookup_fails"
    ): "RM_UT_312",
    (
        "test_vault_in_memory_read.py"
        "::test_logic_handles_error_dicts_missing_fields"
    ): "RM_UT_313",
    (
        "test_vault_in_memory_read.py"
        "::test_schema_oserror_is_reported_and_logged_with_traceback"
    ): "RM_UT_314",
    (
        "test_vault_in_memory_read.py"
        "::test_schema_unexpected_error_names_file_and_logs_traceback"
    ): "RM_UT_315",
    (
        "test_vault_in_memory_read.py"
        "::test_logic_logs_traceback_for_unexpected_error"
    ): "RM_UT_316",
    (
        "test_vault_in_memory_read.py"
        "::test_schema_missing_config_key_does_not_crash_without_logger"
    ): "RM_UT_317",
    "test_vault_in_memory_read.py::test_run_subprocess_timeout_returns_distinct_code": "RM_UT_318",
    "test_vault_in_memory_read.py::test_run_subprocess_missing_command_returns_127": "RM_UT_319",
    # ── Catalog add/merge ─────────────────────────────────────────────────
    **_class_cases(
        "test_catalog_add_merge.py",
        "MergePackageEntryTests",
        {
            320: "test_other_architecture_is_kept",
            321: "test_other_os_version_is_kept_when_source_changes",
            322: "test_new_os_version_is_added_to_matching_source",
            323: "test_image_update_keeps_other_architecture_and_os_fields",
            324: "test_package_type_change_replaces_entry",
            325: "test_inputs_are_not_modified",
        },
    ),
    **_class_cases(
        "test_catalog_add_merge.py",
        "DeleteSideEffectTests",
        {
            326: "test_empty_group_removed_from_layers_with_warning",
        },
    ),
    **_class_cases(
        "test_catalog_add_merge.py",
        "AddCliMergeTests",
        {
            327: "test_update_keeps_aarch64_and_10_0_sources",
            328: "test_new_package_for_both_arches_and_os_versions",
        },
    ),
    **_class_cases(
        "test_catalog_add_merge.py",
        "LegacyCatalogMessageTests",
        {
            329: "test_validate_points_to_transform",
        },
    ),
    # ── no_log must not mask the package counters of a sync result ────────
    **_class_cases(
        "test_no_log_counters.py",
        "NoLogCounterTests",
        {
            330: "test_counter_containing_a_numeric_no_log_string_is_masked_by_ansible",
            331: "test_short_numeric_values_are_dropped",
            332: "test_counters_survive_after_the_filter",
            333: "test_secrets_are_still_masked",
        },
    ),
    # ── Pulp Quadlet least privilege ──────────────────────────────────────
    "test_pulp_quadlet_contract.py::test_pulp_quadlet_is_not_privileged": "RM_UT_334",
    (
        "test_pulp_quadlet_contract.py"
        "::test_pulp_quadlet_keeps_selinux_confinement"
    ): "RM_UT_335",
    (
        "test_pulp_quadlet_contract.py"
        "::test_selinux_storage_check_runs_before_pulp_changes"
    ): "RM_UT_336",
    (
        "test_pulp_quadlet_contract.py"
        "::test_network_filesystems_map_to_selinux_booleans"
    ): "RM_UT_337",
    (
        "test_pulp_quadlet_contract.py"
        "::test_selinux_relabel_paths_follow_detected_filesystems"
    ): "RM_UT_338",
    (
        "test_pulp_quadlet_contract.py"
        "::test_pulp_volumes_apply_relabel_per_storage_path"
    ): "RM_UT_361",
    (
        "test_pulp_quadlet_contract.py"
        "::test_pulp_volumes_do_not_use_global_selinux_option"
    ): "RM_UT_340",
    (
        "test_pulp_quadlet_contract.py"
        "::test_pulp_quadlet_drops_capabilities_to_documented_minimum"
    ): "RM_UT_534",
    (
        "test_pulp_quadlet_contract.py"
        "::test_pulp_quadlet_blocks_privilege_escalation"
    ): "RM_UT_535",
    (
        "test_pulp_quadlet_contract.py"
        "::test_pulp_image_is_pinned_by_digest"
    ): "RM_UT_536",
    # ── wget end-of-options hardening (CWE-88) ────────────────────────────
    **_class_cases(
        "test_wget_argument_contract.py",
        "WgetArgumentContractTests",
        {
            341: "test_every_wget_argv_ends_options_before_url",
            342: "test_artifact_url_rejects_option_like_values",
            343: "test_direct_rpm_wget_calls_end_options_before_url",
            344: "test_tarball_spider_keeps_user_agent_before_end_of_options",
            345: "test_iso_spider_ends_options_before_url",
        },
    ),
    # ── Pulp href validation ────────────────────────────────────────────────
    **_class_cases(
        "test_pulp_href_validation.py",
        "ValidatePulpHrefTests",
        {
            362: "test_valid_href_is_returned_unchanged",
            363: "test_none_returns_none",
            364: "test_malformed_or_unsafe_href_is_rejected",
        },
    ),
    # ── Catalog image digest pinning ──────────────────────────────────────
    **_class_cases(
        "test_catalog_digest_pinning.py",
        "DigestSchemaTests",
        {
            365: "test_shipped_catalogs_pin_every_image_consistently",
            366: "test_schema_accepts_pinned_and_unpinned_images",
            367: "test_schema_rejects_malformed_digest",
            368: "test_schema_rejects_digest_on_non_image",
        },
    ),
    **_class_cases(
        "test_catalog_digest_pinning.py",
        "DigestValidatorTests",
        {
            369: "test_missing_digest_is_only_a_warning",
            370: "test_malformed_digest_is_an_error",
        },
    ),
    **_class_cases(
        "test_catalog_digest_pinning.py",
        "DigestMergeTests",
        {
            371: "test_tag_change_without_digest_drops_stale_digest",
            372: "test_same_tag_keeps_digest",
            373: "test_incoming_digest_wins",
        },
    ),
    **_class_cases(
        "test_catalog_digest_pinning.py",
        "DigestParserTests",
        {
            374: "test_digest_override_is_parsed",
            375: "test_line_without_digest_is_unchanged",
        },
    ),
    **_class_cases(
        "test_catalog_digest_pinning.py",
        "ResolverDigestBoundaryTests",
        {
            376: "test_resolver_forwards_digest_to_pulp_tasks",
            377: "test_global_index_records_image_digest",
            378: "test_conflicting_digests_for_one_tag_are_rejected",
            379: "test_image_dedup_keeps_tag_and_digest_identity",
        },
    ),
    **_class_cases(
        "test_mirror_state.py",
        "ImageDigestMirrorTests",
        {
            380: "test_repinned_image_digest_is_re_mirrored",
            381: "test_unchanged_image_digest_is_skipped",
            382: "test_status_update_keeps_recorded_digest",
            383: "test_digest_field_is_ignored_for_non_images",
        },
    ),
    **_class_cases(
        "test_container_reconciliation.py",
        "ContainerReconciliationTests",
        {
            384: "test_pinned_public_image_ready_check_requires_tag_and_digest",
            385: "test_pinned_public_image_sync_verifies_digest",
            386: "test_pinned_configured_image_sync_verifies_digest",
            387: "test_sync_fails_when_pinned_digest_is_absent",
            388: "test_sync_distributes_when_pinned_digest_is_present",
            389: "test_sync_reports_mismatch_when_rollback_fails",
            390: "test_sync_unknown_digest_state_changes_nothing",
            391: "test_rollback_keeps_earlier_tags_of_existing_image",
            392: "test_rollback_removes_new_failed_tag_from_remote",
            393: "test_rollback_never_leaves_remote_without_tags",
            394: "test_rollback_deletes_new_image_entirely",
            395: "test_rollback_requires_known_previous_version",
            396: "test_rollback_stops_when_restore_is_not_confirmed",
            397: "test_public_digest_mismatch_is_recorded_as_failed",
            398: "test_configured_digest_mismatch_is_recorded_as_failed",
            399: "test_malformed_digest_is_rejected_before_pulp_work",
            400: "test_rollback_moves_serving_distribution_off_failed_version",
            401: "test_rollback_with_unknown_distribution_changes_nothing",
            402: "test_rollback_without_new_version_removes_failed_tag",
            403: "test_digest_mismatch_task_is_shown_as_failed",
            404: "test_tag_pointing_to_other_manifest_fails_pinned_digest",
            405: "test_tag_pointing_to_pinned_manifest_passes_with_architecture",
            406: "test_unreadable_tagged_manifest_is_unknown",
            407: "test_pinned_tag_without_manifest_reference_is_unknown",
            408: "test_moved_tag_is_not_reported_ready",
            409: "test_resync_of_moved_tag_is_rolled_back_not_distributed",
            410: "test_rollback_reports_failure_when_remote_update_fails",
            411: "test_rollback_removes_failed_tag_even_with_earlier_copy",
            412: "test_malformed_digest_status_carries_error_message",
            413: "test_missing_tag_status_carries_error_message",
            414: "test_rollback_without_new_version_keeps_only_tag",
            415: "test_rollback_without_new_version_reports_update_failure",
            416: "test_rollback_without_new_version_with_absent_tag_is_clean",
        },
    ),
    # ── Flexible Group Catalog Fixtures ─────────────────────────────────────
    **_class_cases(
        "test_flexible_group_catalog_fixtures.py",
        "FlexibleGroupCatalogFixturesTests",
        {
            350: "test_baseos_group_missing",
            351: "test_count_boundary_exceeded_rejected",
            352: "test_manual_valid_catalog_passes",
            353: "test_missing_fg_prefix_rejected",
            354: "test_missing_suffix_rejected",
            355: "test_referential_integrity_broken_group",
            356: "test_referential_integrity_broken_package",
            357: "test_reviewed_generated_catalog_passes",
            358: "test_unreviewed_generated_catalog_rejected",
            359: "test_unsupported_architecture_rejected",
            360: "test_warning_os_version_produces_warning_not_error",
        },
    ),
    # ── Hostname-only endpoint contract (ER-REPO-001) ───────────────────────
    **_class_cases(
        "test_endpoint_hostname_contract.py",
        "TestValidateEndpoint",
        {
            419: "test_hostname_resolving_to_declared_ipv4_passes",
            533: "test_hostname_not_resolving_to_declared_address_fails_naming_all_values",
            417: "test_ipv6_not_resolved_by_hostname_fails",
            418: "test_rejected_ipv6_classes_name_field_and_accepted_classes",
            494: "test_invalid_ipv6_is_rejected",
            495: "test_ipv6_not_assigned_to_host_is_rejected",
            496: "test_local_ipv6_check_skipped_when_facts_unavailable",
        },
    ),
    **_class_cases(
        "test_endpoint_hostname_contract.py",
        "TestStatusModule",
        {
            497: "test_urls_use_hostname_not_ipv4_or_ipv6",
            498: "test_endpoint_fields_published",
            499: "test_ipv6_empty_when_absent",
            500: "test_authority_param_removed",
            514: "test_empty_hostname_fails_instead_of_using_ipv4",
        },
    ),
    **_class_cases(
        "test_endpoint_hostname_contract.py",
        "TestPlaybookContracts",
        {
            501: "test_ipv4_ownership_check_is_unconditional",
            502: "test_hostname_is_mandatory_and_authority",
            503: "test_no_ipv4_authority_fallback_in_tls_or_resolution",
            504: "test_incomplete_certificate_is_not_regenerated",
        },
    ),
    **_class_cases(
        "test_endpoint_hostname_contract.py",
        "TestEndpointSchema",
        {
            505: "test_rejected_ipv6_classes",
            506: "test_accepted_ipv6_classes",
            507: "test_hostname_syntax_is_enforced_without_optional_format_plugins",
            508: "test_unknown_keys_rejected_and_ipv4_names_accepted",
            509: "test_ipv4_alias_conflict_and_deprecation_are_wired",
        },
    ),
    **_class_cases(
        "test_endpoint_hostname_contract.py",
        "TestUrlAndFirewallContracts",
        {
            510: "test_unbracketed_ipv6_url_is_rejected_with_actionable_message",
            511: "test_bracketed_ipv6_url_and_hostnames_are_accepted",
            512: "test_registry_authority_keeps_brackets",
            513: "test_firewall_check_uses_service_and_fails_closed",
        },
    ),
    **_class_cases(
        "test_precheck_certificate.py",
        "TestPrecheckStageContract",
        {
            420: "test_precheck_play_runs_before_credentials_and_deploy",
            421: "test_check_resolves_the_endpoint_then_reads_the_certificate",
            422: "test_check_is_included_from_the_role_with_the_tag_condition",
            423: "test_check_runs_before_the_rest_of_the_precheck_tasks",
            424: "test_tag_condition_selects_only_deploying_runs",
        },
    ),
    **_class_cases(
        "test_precheck_certificate.py",
        "TestPrecheckStageBehaviour",
        {
            425: "test_prepare_stops_in_the_precheck_stage_before_anything_changes",
            426: "test_precheck_without_a_certificate_does_not_stop",
            427: "test_a_complete_certificate_does_not_stop",
        },
    ),
    **_class_cases(
        "test_url_form_verification.py",
        "TestUrlFormDetection",
        {
            428: "test_only_repository_and_file_repository_urls_are_published_urls",
            429: "test_ip_to_hostname_is_a_form_change",
            430: "test_same_authority_is_not_a_form_change",
            431: "test_port_change_is_a_form_change",
            432: "test_no_previous_file_is_not_a_form_change",
            433: "test_unreadable_or_url_less_previous_file_is_not_a_form_change",
        },
    ),
    **_class_cases(
        "test_url_form_verification.py",
        "TestUrlVerification",
        {
            434: "test_all_urls_answering_200_pass",
            435: "test_a_url_that_does_not_answer_200_is_reported_with_its_reason",
            436: "test_the_failure_message_limits_the_listed_urls",
        },
    ),
    **_class_cases(
        "test_url_form_verification.py",
        "TestUrlFetchOverTls",
        {
            437: "test_a_published_url_answers_200",
            438: "test_a_missing_url_answers_404",
            439: "test_a_name_the_certificate_lacks_fails_verification",
            440: "test_an_unreachable_port_is_reported_without_a_status",
        },
    ),
    **_class_cases(
        "test_url_form_verification.py",
        "TestModuleFlow",
        {
            441: "test_form_change_with_every_url_answering_writes_the_file",
            442: "test_a_failed_verification_fails_the_module_and_writes_nothing",
            443: "test_check_mode_does_not_request_any_url",
            444: "test_a_fail_closed_status_is_not_verified",
        },
    ),
    **_class_cases(
        "test_endpoint_hostname_contract.py",
        "TestCertificateStopRule",
        {
            518: "test_identity_check_runs_in_preflight_before_the_common_role",
            519: "test_check_is_read_only_and_stops_only_for_a_missing_identity",
            520: "test_identity_list_covers_hostname_ipv4_and_ipv6",
            521: "test_no_backup_restore_or_retention_is_left",
            522: "test_stop_message_names_what_the_operator_needs",
            523: "test_replacement_report_states_the_holder_rule_without_a_backup",
        },
    ),
    **_class_cases(
        "test_endpoint_hostname_contract.py",
        "TestCertificateStopBehaviour",
        {
            524: "test_certificate_without_the_hostname_stops_before_any_change",
            525: "test_certificate_without_the_ipv6_identity_stops",
            526: "test_changed_endpoint_input_stops_and_names_the_input",
            527: "test_changed_ipv4_address_stops",
            528: "test_the_read_only_check_stops_on_its_own",
            529: "test_rerun_after_cleanup_generates_the_full_identity_set",
            530: "test_a_complete_certificate_is_kept",
            531: "test_an_expiring_certificate_is_replaced_without_a_backup",
            532: "test_unreadable_certificate_prints_unknown_fingerprint",
        },
    ),
    **_class_cases(
        "test_endpoint_hostname_contract.py",
        "TestHostnameFallbackFromEnvironment",
        {
            445: "test_the_exported_oim_name_wins",
            446: "test_name_is_built_from_hostname_and_domain_without_the_export",
            447: "test_a_hostname_without_a_domain_is_not_a_name",
            448: "test_nothing_set_leaves_the_name_empty",
            449: "test_the_admin_ipv6_is_read_from_the_environment",
        },
    ),
    **_class_cases(
        "test_er_repo_001_case_map.py",
        "ErCaseMapTest",
        {
            450: "test_each_class_names_its_cases_in_its_docstring",
            451: "test_no_other_class_claims_a_case",
            452: "test_readme_table_lists_every_pair",
        },
    ),
    **_class_cases(
        "test_endpoint_hostname_contract.py",
        "TestPodmanIpv6Precheck",
        {
            515: "test_no_subnet_and_no_flag_directs_the_operator_to_setup",
            516: "test_flag_only_network_names_the_missing_subnet_and_the_repair",
            517: "test_an_ipv6_subnet_passes_with_or_without_the_flag",
        },
    ),
    **_class_cases(
        "test_endpoint_state_helpers.py",
        "SavedStateTest",
        {
            490: "test_a_fresh_save_creates_a_private_directory_and_restore_removes_it",
            491: "test_a_stale_directory_stops_the_run_and_is_never_used_or_deleted",
            492: "test_a_failed_copy_removes_only_the_directory_it_just_created",
            493: "test_restore_does_nothing_when_this_run_saved_nothing",
        },
    ),
    **_class_cases(
        "test_fvt_endpoint_helpers.py",
        "PulpEndpointReachableTest",
        {
            460: "test_dual_stack_probes_the_hostname_once_per_family_with_verified_tls",
            461: "test_ipv4_only_probes_one_family",
            462: "test_an_ipv6_failure_is_named_although_ipv4_answers",
            463: "test_explicit_hostname_and_ipv6_win_over_the_environment",
            464: "test_no_hostname_fails_instead_of_using_an_address",
        },
    ),
    **_class_cases(
        "test_fvt_endpoint_helpers.py",
        "IPv6RegistryTest",
        {
            465: "test_an_ipv6_registry_is_reachable_over_ipv6",
            466: "test_an_ipv4_registry_is_still_reachable",
            467: "test_a_closed_port_is_reported_unreachable",
            468: "test_the_certificate_check_brackets_an_ipv6_address_and_sends_no_server_name",
            469: "test_the_certificate_check_sends_the_server_name_for_a_hostname",
            470: "test_an_ipv4_address_sends_no_server_name",
        },
    ),
    **_class_cases(
        "test_local_registry_helpers.py",
        "RegistriesBlockTest",
        {
            471: "test_dual_stack_block_has_a_hostname_and_a_bracketed_ipv6_registry",
            472: "test_ipv4_only_block_has_no_ipv6_registry",
        },
    ),
    **_class_cases(
        "test_local_registry_helpers.py",
        "PulpUrlGuardTest",
        {
            473: "test_a_bracketed_ipv6_url_is_accepted",
            474: "test_a_url_with_shell_metacharacters_never_reaches_the_shell",
        },
    ),
    **_class_cases(
        "test_local_registry_helpers.py",
        "CreateRegistryTest",
        {
            475: "test_the_certificate_names_the_hostname_ipv4_and_ipv6",
            476: "test_an_ipv4_only_certificate_has_no_ipv6_name",
            477: "test_the_registry_listens_on_its_own_port_with_tls",
        },
    ),
    **_class_cases(
        "test_local_registry_helpers.py",
        "LabLifecycleTest",
        {
            478: "test_a_failed_creation_still_removes_the_registry_and_restores_the_state",
            479: "test_a_successful_run_removes_everything_after_the_body",
            480: "test_a_stale_state_directory_stops_the_run_and_is_left_alone",
            481: "test_a_stale_registry_stops_the_run_without_removing_it",
            482: "test_a_failed_copy_removes_only_the_directory_it_just_created",
        },
    ),
    **_class_cases(
        "test_local_registry_helpers.py",
        "ReadinessDeadlineTest",
        {
            549: "test_a_listener_that_never_answers_cannot_stretch_the_wait",
            550: "test_a_refused_port_fails_at_the_deadline_with_the_real_elapsed_time",
        },
    ),
    # ── Catalog manager logging hardening ───────────────────────────────────
    **_class_cases(
        "test_catalog_manager_logging.py",
        "SetupLoggingHardeningTests",
        {
            545: "test_log_file_is_not_world_readable",
            546: "test_normal_debug_messages_are_kept",
            547: "test_url_credentials_are_redacted",
        },
    ),
    # ── Container reconciliation: digest-only image ─────────────────────────
    **_class_cases(
        "test_container_reconciliation.py",
        "ContainerReconciliationTests",
        {548: "test_digest_only_image_is_rejected_before_pulp_mutation"},
    ),
    # ── HTML report escaping ────────────────────────────────────────────────
    **_class_cases(
        "test_catalog_html_report_escaping.py",
        "HtmlReportEscapingTests",
        {
            540: "test_script_payload_is_escaped",
            541: "test_template_markup_is_still_rendered",
        },
    ),
}


if len(set(UT_TEST_CASE_IDS.values())) != len(UT_TEST_CASE_IDS):
    raise ValueError("Duplicate Repo Manager unit-test case ID")
