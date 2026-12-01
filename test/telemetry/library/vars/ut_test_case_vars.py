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

"""Stable test-case IDs for existing Telemetry unit tests."""


def _module_cases(file_name, cases):
    """Build explicit pytest-node-to-test-case-ID mappings for one module."""
    return {
        f"{file_name}::{function_name}": f"TEL_UT_{sequence:03d}"
        for sequence, function_name in cases.items()
    }


# Every sequence is explicit so formatting or reordering cannot renumber a
# published case. Add new cases with the next available sequence.
UT_TEST_CASE_IDS = {
    **_module_cases(
        "test_ome_func.py",
        {
            1: "test_ome_polling_timeouts",
            2: "test_ome_pipeline_context_selects_source_topics",
            3: "test_configure_ome_reconciles_connected_stale_broker",
            4: "test_configure_ome_retries_transient_test_connection",
            5: "test_configure_ome_accepts_spontaneous_reconnection",
            6: "test_configure_ome_stops_on_authentication_error",
            7: "test_configure_ome_stops_on_action_http_403",
            8: "test_configure_ome_stops_at_polling_timeout",
            9: "test_configure_ome_retries_transient_save_failure",
            10: "test_ome_forwarder_actions_require_documented_http_200",
            11: "test_ome_api_values_use_testinfra_quoted_arguments",
            12: "test_ome_pfx_secret_uses_testinfra_quoted_argument",
            13: "test_ome_connectivity_stops_on_empty_http_401",
            14: "test_ome_connectivity_recognizes_body_permission_error",
            15: "test_get_ome_forwarder_config_reads_saved_broker",
            16: "test_external_kafka_details_reject_http_bridge_as_bootstrap",
            17: "test_external_kafka_details_accept_distinct_native_and_rest_endpoints",
            18: "test_external_kafka_playbook_suppresses_live_output",
            19: "test_external_kafka_playbook_reports_only_failure_tail",
            20: "test_ome_topics_retry_until_all_topics_exist",
            21: "test_ome_topics_accepts_expected_subset",
            22: "test_ome_data_retries_for_delayed_records",
        },
    ),
    **_module_cases(
        "test_ome_victoria_func.py",
        {
            23: "test_collect_metric_results_uses_original_sample_timestamps",
            24: "test_collect_metric_results_keeps_metrics_with_identical_labels",
            25: "test_verify_metrics_normalizes_custom_ome_identifier",
            26: "test_verify_logs_skips_when_bridge_is_disabled",
            27: "test_parse_log_timestamp_accepts_iso_and_nanoseconds",
            28: "test_extract_log_fields_returns_readable_key_values",
        },
    ),
    **_module_cases(
        "test_idrac_lifecycle.py",
        {
            29: "test_idrac_role_selects_enable_and_disable_paths",
            30: "test_full_deploy_always_invokes_idrac_reconciliation",
            31: "test_idrac_disable_is_noop_safe_and_idempotent",
            32: "test_idrac_disable_is_non_destructive_and_isolated",
            33: "test_idrac_reenable_restores_retained_state",
            34: "test_idrac_status_supports_deployed_disabled_and_failed",
            35: "test_idrac_kafka_fvt_requires_a_fresh_record",
            36: "test_idrac_kafka_probe_sends_valid_consumer_json",
        },
    ),
    **_module_cases(
        "test_sink_enablement.py",
        {
            37: "test_sink_enablement_keeps_direct_source_targets",
            38: "test_vector_ome_bridge_derives_required_sinks",
            39: "test_vector_ldms_bridge_requires_enabled_ldms_source",
        },
    ),
    **_module_cases(
        "test_ome_lifecycle.py",
        {
            40: "test_full_deploy_always_invokes_ome_reconciliation",
            41: "test_ome_dependency_validation_precedes_cluster_changes",
            42: "test_all_ome_channel_combinations_render_expected_vector_routes",
            43: "test_ome_disable_is_idempotent_and_non_destructive",
            44: "test_ome_restore_reconciles_configured_replicas_without_creation",
            45: "test_ome_disabled_forwarders_protect_shared_ldms_vmagent",
            46: "test_ome_status_reports_each_channel_as_deployed_or_disabled",
        },
    ),
    **_module_cases(
        "test_kafka_topic_lifecycle.py",
        {
            47: "test_disabled_sources_remove_only_stale_topic_manifests",
            48: "test_topic_deployment_never_discovers_stale_manifests_by_wildcard",
            49: "test_topic_readiness_wait_is_limited_to_enabled_sources",
        },
    ),
    **_module_cases(
        "test_disabled_state_fvt.py",
        {
            50: "test_retained_zero_replica_workload_is_stopped",
            51: "test_disabled_workload_fails_when_a_pod_remains",
            52: "test_shared_sink_check_only_requires_configured_sinks",
            53: "test_shared_sink_check_rejects_vector_agent_as_shared_agent",
            54: "test_powerscale_quiet_window_counts_only_returned_samples",
            55: "test_powerscale_test_event_uses_unique_marker",
            56: "test_powerscale_log_query_matches_only_marker",
        },
    ),
    **_module_cases(
        "test_project_name_validation.py",
        {
            57: "test_validate_project_name_accepts_valid_names",
            58: "test_validate_project_name_rejects_invalid_names",
            59: "test_vault_path_rejects_traversal",
            60: "test_vault_path_accepts_valid_project",
            61: "test_log_path_symlink_containment",
        },
    ),
    **_module_cases(
        "test_input_validation_fail_closed.py",
        {
            62: "test_unknown_tag_alone_is_rejected",
            63: "test_known_tag_with_unknown_tag_is_rejected",
            64: "test_empty_tag_list_is_rejected",
            65: "test_valid_tag_reaches_file_validation",
            66: "test_supported_tags_cover_public_and_play_tags",
        },
    ),
    **_module_cases(
        "test_log_permissions.py",
        {
            67: "test_telemetry_log_dir_and_files_are_restricted",
        },
    ),
    **_module_cases(
        "test_idrac_bmc_inventory.py",
        {
            68: "test_empty_pod_with_reported_unsupported_bmc_warns",
            69: "test_missing_bmc_not_in_report_fails",
            70: "test_deleted_bmc_left_in_mysql_fails",
            71: "test_bmc_registered_in_wrong_pod_fails",
            72: "test_nothing_registered_fails_even_when_all_reported_unsupported",
            73: "test_duplicates_query_failures_and_missing_pods_fail",
            74: "test_csv_parser_matches_deploy_parser",
            75: "test_lifecycle_candidate_never_changes_pod_layout",
            76: "test_node_deletion_only_removes_mysql_rows",
            77: "test_nft_bmc_ip_config",
        },
    ),
    **_module_cases(
        "test_kafka_local_storage.py",
        {
            78: "test_capacity_equal_to_requirement_passes",
            79: "test_capacity_one_byte_below_requirement_fails_naming_node_and_sizes",
            80: "test_capacity_short_node_reports_required_and_free_sizes",
            81: "test_two_node_opt_in_requires_four_pvcs_per_node",
            82: "test_missing_capacity_annotation_reports_missing_volume_group",
            83: "test_parse_size_accepts_binary_quantities",
            84: "test_parse_size_rejects_other_values",
            85: "test_invalid_persistence_size_fails_the_gate",
            86: "test_format_size_is_exact_for_whole_gib",
            87: "test_three_or_more_nodes_use_required_anti_affinity",
            88: "test_two_nodes_with_opt_in_use_preferred_anti_affinity_and_warn",
            89: "test_two_nodes_without_opt_in_are_refused",
            90: "test_fewer_than_two_nodes_are_refused",
            91: "test_three_nodes_warn_that_there_is_no_spare",
            92: "test_four_nodes_pass_without_warning",
            93: "test_opt_in_with_three_nodes_is_ignored_with_a_warning",
            94: "test_missing_storage_class_fails_without_fallback",
            95: "test_no_kafka_disk_declared_fails",
            96: "test_unreadable_map_fails_before_node_checks",
            97: "test_labelled_node_without_map_row_is_named",
            98: "test_disabled_map_row_is_not_a_kafka_node",
            99: "test_status_other_than_ok_is_named",
            100: "test_missing_status_file_is_named",
            101: "test_every_failing_node_is_listed",
            102: "test_node_registered_by_hostname_matches_map_row_by_internal_ip",
            103: "test_orchestrator_written_map_checksum_is_accepted",
            104: "test_tampered_map_is_rejected",
            105: "test_bad_map_files_are_rejected",
            106: "test_status_files_are_read_per_enabled_kafka_row",
        },
    ),
    **_module_cases(
        "test_kafka_local_storage_manifest.py",
        {
            107: "test_switch_off_renders_the_golden_manifest",
            108: "test_switch_off_keeps_the_conditional_pause_annotation",
            109: "test_switch_off_has_no_class_affinity_or_run_as",
            110: "test_switch_on_puts_every_kafka_volume_on_the_kafka_storage_class",
            111: "test_switch_on_places_pods_only_on_kafka_labelled_nodes",
            112: "test_production_uses_required_anti_affinity_per_role",
            113: "test_two_node_opt_in_uses_preferred_anti_affinity",
            114: "test_switch_on_runs_as_1001_without_root_group_or_host_path",
            115: "test_switch_on_manifest_contains_no_node_names",
            116: "test_replication_values_are_unchanged_on_both_paths",
            117: "test_switch_keys_are_optional_booleans_defaulting_to_false",
            118: "test_shipped_input_keeps_kafka_on_the_default_storage_class",
            119: "test_input_without_the_new_keys_is_still_valid",
            120: "test_non_boolean_switch_is_rejected_naming_key_and_type",
            121: "test_gate_is_the_first_task_and_only_runs_when_switched_on",
            122: "test_gate_tasks_only_read_the_cluster",
            123: "test_role_defaults_keep_the_switch_off",
            124: "test_module_passes_and_returns_the_topology",
            125: "test_module_fails_listing_every_failing_node",
        },
    ),
}

if len(set(UT_TEST_CASE_IDS.values())) != len(UT_TEST_CASE_IDS):
    raise ValueError("Telemetry UT test-case IDs must be unique")
