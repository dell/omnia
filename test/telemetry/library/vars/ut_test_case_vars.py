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

from .test_case_vars import TEST_CASES


def _module_cases(file_name, cases):
    """Build explicit pytest-node-to-test-case-ID mappings for one module."""
    return {
        f"{file_name}::{function_name}": f"TEL_UT_{sequence:03d}"
        for sequence, function_name in cases.items()
    }


# Every sequence is explicit so formatting or reordering cannot renumber a
# published case. TEL_UT_093-TEL_UT_139 are the cleanup sink UTs registered in
# test_case_vars.TEST_CASES, so add new cases from TEL_UT_140 onward.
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
        "test_victoria_tls_verification.py",
        {
            82: "test_vmagent_remote_write_never_skips_tls_verification",
            83: "test_vlcluster_storage_node_tls_is_verified_against_internal_ca",
            84: "test_cert_covers_every_statefulset_pod_for_configured_replicas",
            85: "test_cert_is_regenerated_when_replicas_increase_and_ca_is_preserved",
        },
    ),
    **_module_cases(
        "test_ldms_partial_deployment.py",
        {
            140: "test_precheck_reports_unhealthy_slurm_nodes_without_failing",
            141: "test_precheck_passes_cleanly_and_flags_unusable_control_nodes",
            142: "test_precheck_fails_only_on_structural_inventory_errors",
            143: "test_deploy_skips_precheck_flagged_node_even_if_sinfo_reports_it_healthy",
            144: "test_deploy_keeps_aggregator_when_all_compute_nodes_are_down",
            145: "test_deploy_skips_ldms_with_warning_when_no_control_node_has_munge_key",
            146: "test_deploy_uses_next_control_node_and_reports_unavailable_sinfo",
            147: "test_deploy_reports_unresponsive_nodes_from_sinfo",
            148: "test_deploy_inventory_has_no_fatal_per_node_checks",
            149: "test_aggregator_deployment_is_guarded_by_munge_availability",
            150: "test_host_map_renders_fallback_with_all_nodes",
            151: "test_sampler_failures_are_rescued_and_reported",
            152: "test_ldms_status_is_skipped_when_munge_key_is_unavailable",
            153: "test_status_reports_skipped_ldms_nodes_and_warnings",
            154: "test_ldms_only_run_does_not_apply_empty_vmscrape_manifest",
        },
    ),
    **_module_cases(
        "test_image_digest_pinning.py",
        {
            203: "test_shipped_manifest_images_are_digest_pinned",
            204: "test_unpinned_or_malformed_images_are_rejected",
            205: "test_pinned_images_are_accepted",
            206: "test_validate_telemetry_packages_reports_unpinned_image",
            207: "test_image_repository_drops_tag_and_digest",
            208: "test_powerscale_offline_check_ignores_missing_digest",
            209: "test_sec23_flags_only_unpinned_literal_images",
        },
    ),
    **_module_cases(
        "test_kafka_local_storage.py",
        {
            155: "test_capacity_equal_to_requirement_passes",
            156: "test_capacity_one_byte_below_requirement_fails_naming_node_and_sizes",
            157: "test_capacity_short_node_reports_required_and_free_sizes",
            158: "test_two_node_opt_in_requires_four_pvcs_per_node",
            159: "test_missing_capacity_annotation_reports_missing_volume_group",
            160: "test_parse_size_accepts_binary_quantities",
            161: "test_parse_size_rejects_other_values",
            162: "test_invalid_persistence_size_fails_the_gate",
            163: "test_format_size_is_exact_for_whole_gib",
            164: "test_three_or_more_nodes_use_required_anti_affinity",
            165: "test_two_nodes_with_opt_in_use_preferred_anti_affinity_and_warn",
            166: "test_two_nodes_without_opt_in_are_refused",
            167: "test_fewer_than_two_nodes_are_refused",
            168: "test_three_nodes_warn_that_there_is_no_spare",
            169: "test_four_nodes_pass_without_warning",
            170: "test_opt_in_with_three_nodes_is_ignored_with_a_warning",
            171: "test_missing_storage_class_fails_without_fallback",
            172: "test_no_kafka_disk_declared_fails",
            173: "test_unreadable_map_fails_before_node_checks",
            174: "test_labelled_node_without_map_row_is_named",
            175: "test_disabled_map_row_is_not_a_kafka_node",
            176: "test_status_other_than_ok_is_named",
            177: "test_missing_status_file_is_named",
            178: "test_every_failing_node_is_listed",
            179: "test_node_registered_by_hostname_matches_map_row_by_internal_ip",
            180: "test_orchestrator_written_map_is_accepted",
            181: "test_edited_map_is_accepted_for_disk_replacement",
            182: "test_bad_map_files_are_rejected",
            183: "test_status_files_are_read_per_enabled_kafka_row",
        },
    ),
    **_module_cases(
        "test_kafka_local_storage_manifest.py",
        {
            184: "test_switch_off_renders_the_golden_manifest",
            185: "test_switch_off_keeps_the_conditional_pause_annotation",
            186: "test_switch_off_has_no_class_affinity_or_run_as",
            187: "test_switch_on_puts_every_kafka_volume_on_the_kafka_storage_class",
            188: "test_switch_on_places_pods_only_on_kafka_labelled_nodes",
            189: "test_production_uses_required_anti_affinity_per_role",
            190: "test_two_node_opt_in_uses_preferred_anti_affinity",
            191: "test_switch_on_runs_as_1001_without_root_group_or_host_path",
            192: "test_switch_on_manifest_contains_no_node_names",
            193: "test_replication_values_are_unchanged_on_both_paths",
            194: "test_switch_keys_are_optional_booleans_defaulting_to_false",
            195: "test_shipped_input_keeps_kafka_on_the_default_storage_class",
            196: "test_input_without_the_new_keys_is_still_valid",
            197: "test_non_boolean_switch_is_rejected_naming_key_and_type",
            198: "test_gate_is_the_first_task_and_only_runs_when_switched_on",
            199: "test_gate_tasks_only_read_the_cluster",
            200: "test_role_defaults_keep_the_switch_off",
            201: "test_module_passes_and_returns_the_topology",
            202: "test_module_fails_listing_every_failing_node",
        },
    ),
    **_module_cases(
        "test_ome_feed_prerequisites.py",
        {
            210: "test_ome_get_classifies_the_outcome",
            211: "test_ome_power_monitoring_state",
            212: "test_ome_power_monitoring_reports_missing_power_service",
            213: "test_add_ome_monitored_devices_posts_every_device_id",
            214: "test_add_ome_monitored_devices_reports_failures",
            215: "test_ome_transfer_history_counts_per_category_and_status",
            216: "test_ome_category_attempted_counts_done_and_failed_transfers",
            217: "test_ome_newest_alert",
            218: "test_feed_is_expected_when_ome_logged_a_transfer",
            219: "test_feed_is_expected_when_kafka_holds_records_anyway",
            220: "test_telemetry_is_not_expected_without_a_power_service",
            221: "test_telemetry_is_not_expected_without_monitored_devices",
            222: "test_telemetry_waits_for_the_next_transfer_when_monitored",
            223: "test_auto_add_adds_the_devices_and_says_so",
            224: "test_auto_add_failure_keeps_the_reason_and_the_error",
            225: "test_alerts_are_not_expected_when_ome_sent_none",
            226: "test_feed_is_expected_when_ome_or_kafka_cannot_be_read",
            227: "test_other_topics_are_always_expected",
            265: "test_topic_listing_is_repeated_for_a_feed_topic_created_late",
            266: "test_kafka_topics_test_passes_when_the_feed_topic_appears_after_the_first_listing",
            267: "test_kafka_topics_test_still_fails_when_the_feed_topic_never_appears",
        },
    ),
    **_module_cases(
        "test_sfm_feed_prerequisites.py",
        {
            228: "test_parse_prometheus_series_count",
            229: "test_housekeeping_metrics_need_only_the_feed_labels",
            230: "test_transceiver_metrics_skip_when_sfm_produces_none",
            231: "test_transceiver_metrics_fail_when_sfm_has_them_but_victoria_does_not",
            232: "test_transceiver_metrics_fail_not_skip_when_the_probe_cannot_run",
            233: "test_transceiver_metrics_pass_when_sfm_and_victoria_have_them",
        },
    ),
    **_module_cases(
        "test_telemetry_cleaner_rbac.py",
        {
            234: "test_telemetry_cleaner_rbac_is_namespaced_role",
            235: "test_telemetry_cleaner_rbac_no_cluster_roles",
            236: "test_telemetry_cleaner_rbac_permissions",
        },
    ),
    **_module_cases(
        "test_activemq_loopback_hardening.py",
        {
            239: "test_activemq_config_binds_to_loopback",
            240: "test_activemq_config_has_no_openwire_connector",
            241: "test_activemq_config_has_no_wildcard_binds",
            242: "test_statefulset_clients_use_loopback_stomp",
            243: "test_statefulset_activemq_container_has_no_external_ports",
        },
    ),
    **_module_cases(
        "test_validate_bmc_ip_octet_range.py",
        {
            244: "test_valid_ipv4_accepted",
            245: "test_out_of_range_octets_rejected",
            246: "test_malformed_input_rejected",
            247: "test_none_input_rejected",
            248: "test_integer_input_rejected",
            249: "test_valid_entries_accepted",
            250: "test_out_of_range_ip_raises_valueerror",
            251: "test_256_octet_raises_valueerror",
            252: "test_mixed_valid_and_invalid_reports_all_invalid",
            253: "test_empty_bmc_data_raises_valueerror",
            254: "test_no_entries_after_header_raises_valueerror",
        },
    ),
    # A key must equal the pytest node id below "ut/" with any parametrize
    # bracket stripped, because that is what conftest._ut_test_node_key builds.
    # Class-based tests therefore carry their class name, and one parametrized
    # test resolves to one ID however many cases it expands to.
    # TEL_UT_259-261 are retired: they were written as separate bracketed keys
    # for the parametrized credential case, matched no node, and never reached
    # a report. That case is TEL_UT_258. Do not reuse 259-261.
    **_module_cases(
        "test_kafka_export_dir_and_nolog.py",
        {
            255: "TestKafkaExportDirectoryMode::test_export_directory_mode_is_0700",
            256: "TestKafkaExportDirectoryMode::test_tls_cert_files_mode_is_0600",
            257: "TestKafkaExportDirectoryMode::test_connection_details_file_mode_is_0600",
            258: "TestCredentialTasksHaveNoLog::test_credential_tasks_have_no_log",
            262: "TestNoLogFailureReasons::test_failure_reason_is_surfaced",
            263: "TestNoLogFailureReasons::test_every_suppressed_task_reports_its_reason",
            264: "TestNoLogFailureReasons::test_bmc_validation_failure_stops_the_play",
        },
    ),
    **_module_cases(
        "test_kube_vip_control_plane_fallback.py",
        {
            265: "test_vip_address_wins_without_probing",
            266: "test_primary_control_plane_used",
            267: "test_chain_skips_unreachable_primary",
            268: "test_primary_group_ordered_first",
            269: "test_none_reachable_returns_first_candidate",
            270: "test_no_control_planes_stays_blank",
            271: "test_probe_errors_are_tolerated",
            272: "test_invalid_addresses_not_probed",
        },
    ),
    **_module_cases(
        "test_kube_vip_fvt_resolution.py",
        {
            273: "test_floating_vip_used_without_probing",
            274: "test_missing_vip_uses_primary_control_plane",
            275: "test_yaml_null_vip_uses_control_plane",
            276: "test_chain_skips_unreachable_primary",
            277: "test_prefers_control_plane_with_working_kubectl",
            278: "test_ssh_only_control_plane_used_when_no_kubectl_works",
            279: "test_all_down_reports_first_candidate",
            280: "test_candidate_order_and_safety",
            281: "test_unusable_inventory_resolves_empty",
            282: "test_no_control_planes_resolves_empty",
            283: "test_empty_cluster_inventory_uses_default_path",
            284: "test_resolution_is_cached",
            285: "test_run_fails_over_when_chosen_control_plane_dies",
            286: "test_floating_vip_outage_is_not_masked",
            287: "test_failover_returns_failure_when_no_other_node",
            288: "test_non_connection_failures_do_not_fail_over",
        },
    ),
}

if len(set(UT_TEST_CASE_IDS.values())) != len(UT_TEST_CASE_IDS):
    raise ValueError("Telemetry UT test-case IDs must be unique")

_SHARED_UT_IDS = set(UT_TEST_CASE_IDS.values()) & {
    case["id"] for case in TEST_CASES.values() if case["id"].startswith("TEL_UT_")
}
if _SHARED_UT_IDS:
    raise ValueError(
        "Telemetry UT test-case IDs used in both registries: "
        + ", ".join(sorted(_SHARED_UT_IDS))
    )
