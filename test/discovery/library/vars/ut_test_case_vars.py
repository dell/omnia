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

"""Stable test-case IDs for existing Discovery unit tests."""


def _class_cases(file_name, class_name, cases):
    """Build explicit pytest-node-to-test-case-ID mappings for one class."""
    return {
        f"{file_name}::{class_name}::{method_name}": f"DISC_UT_{sequence:03d}"
        for sequence, method_name in cases.items()
    }


def _module_cases(file_name, cases):
    """Build explicit pytest-node-to-test-case-ID mappings for module tests."""
    return {
        f"{file_name}::{function_name}": f"DISC_UT_{sequence:03d}"
        for sequence, function_name in cases.items()
    }


# Every sequence is explicit so formatting or reordering cannot renumber a
# published case. Add new cases with the next available sequence.
UT_TEST_CASE_IDS = {
    **_class_cases(
        "test_generate_pxe_mapping_module.py",
        "TestResolveFunctionalGroup",
        {
            271: "test_valid_groups_are_resolved_with_the_os_identity",
            272: "test_invalid_groups_are_rejected_with_a_reason",
            273: "test_supported_group_check_requires_the_group_to_be_unchanged",
        },
    ),
    **_class_cases(
        "test_generate_pxe_mapping_module.py",
        "TestHelpers",
        {
            274: "test_formula_prefixes_are_neutralized",
            275: "test_plain_and_empty_values_are_unchanged",
            276: "test_scalable_unit_comes_from_the_hostname",
            277: "test_admin_and_infiniband_addresses_are_derived_and_validated",
            278: "test_infiniband_ipv6_is_derived_and_validated",
            279: "test_xname_is_built_only_from_values_in_range",
            280: "test_numbers_are_taken_from_location_labels",
            281: "test_hostnames_are_zero_padded",
        },
    ),
    **_class_cases(
        "test_generate_pxe_mapping_module.py",
        "TestMain",
        {
            282: "test_check_mode_reports_the_count_and_writes_nothing",
            283: "test_ome_servers_get_hostnames_addresses_su_and_xname",
            284: "test_the_file_is_not_readable_by_others",
            285: "test_an_existing_file_gets_the_secure_mode_again",
            286: "test_children_get_the_parent_service_tag_of_their_scalable_unit",
            287: "test_an_invalid_group_falls_back_to_the_default_with_a_warning",
            288: "test_an_invalid_group_can_be_omitted",
            289: "test_magellan_reads_the_group_and_unit_from_the_inventory_columns",
            290: "test_magellan_without_a_group_uses_the_module_default",
            291: "test_duplicate_xnames_fail_naming_both_rows",
            292: "test_formula_like_values_are_written_as_text",
            293: "test_a_failure_to_write_is_reported_without_a_traceback",
        },
    ),
    **_class_cases(
        "test_magellan_inventory_collection.py",
        "TestHelpers",
        {
            294: "test_values_are_found_case_insensitively",
            295: "test_numbers_are_taken_from_labels",
            296: "test_infiniband_names_are_converted",
            297: "test_infiniband_functions_are_recognized_by_explicit_signals_only",
        },
    ),
    **_class_cases(
        "test_magellan_inventory_collection.py",
        "TestRedfishGet",
        {
            298: "test_the_last_server_error_is_returned_after_the_retries",
            299: "test_a_transient_error_is_retried_and_then_raised",
        },
    ),
    **_class_cases(
        "test_magellan_inventory_collection.py",
        "TestCollection",
        {
            300: "test_a_complete_bmc_gives_the_full_inventory",
            301: "test_the_infiniband_name_is_left_empty_without_an_infiniband_subnet",
            302: "test_the_admin_inventory_group_wins_over_the_defaults",
            303: "test_a_bmc_without_an_address_is_rejected",
            304: "test_a_fixed_system_endpoint_is_used_directly",
            305: "test_a_failing_system_endpoint_names_the_status",
            306: "test_a_failing_systems_collection_names_the_status",
            307: "test_a_systems_collection_without_members_is_rejected",
            308: "test_a_service_tag_mismatch_is_rejected_naming_both_values",
            309: "test_the_service_tag_field_and_the_serial_number_are_used",
            310: "test_the_manager_is_derived_from_the_attributes_endpoint",
            311: "test_a_fixed_manager_endpoint_and_ethernet_collection_are_used",
            312: "test_the_idrac_manager_is_preferred_among_several",
            313: "test_missing_managers_leave_the_idrac_mac_empty",
            314: "test_interfaces_without_a_mac_or_path_are_skipped",
            315: "test_a_link_up_ethernet_function_beats_the_first_one_with_a_mac",
            316: "test_the_first_ethernet_function_with_a_mac_is_the_fallback",
            317: "test_an_infiniband_function_that_is_down_is_kept_when_none_is_up",
            318: "test_unreadable_adapters_and_functions_are_skipped",
            319: "test_the_system_ethernet_interfaces_are_the_last_fallback",
            320: "test_the_ethernet_fallback_gives_up_when_the_bmc_has_none",
        },
    ),
    **_class_cases(
        "test_magellan_inventory_collection.py",
        "TestMain",
        {
            321: "test_check_mode_collects_nothing",
            322: "test_servers_are_returned_sorted_by_address",
            323: "test_unreachable_servers_are_reported_when_others_succeed",
            324: "test_no_reachable_server_fails_with_every_reason",
            325: "test_missing_requests_library_fails_before_any_connection",
        },
    ),
    # ── Schema file existence (test_input_validation_schema.py) ──────────
    **_class_cases(
        "test_input_validation_schema.py",
        "TestDiscoveryConfigSchemaFile",
        {
            1: "test_schema_file_exists",
            2: "test_schema_is_valid_json",
            3: "test_schema_has_draft_declaration",
            4: "test_schema_requires_ome_ip",
            5: "test_credential_rules_file_exists",
            6: "test_credential_rules_is_valid_json",
        },
    ),
    # ── discovery_config.json validation ─────────────────────────────────
    **_module_cases(
        "test_input_validation_schema.py",
        {
            7: "test_valid_config_passes",
            8: "test_ome_ip_required",
            9: "test_ome_ip_rejects_invalid_addresses",
            10: "test_ome_ip_accepts_valid_addresses",
            11: "test_ome_ip_rejects_non_string_type",
            12: "test_config_allows_additional_properties",
        },
    ),
    # ── Credential rules validation ──────────────────────────────────────
    **_class_cases(
        "test_input_validation_schema.py",
        "TestCredentialRulesSchema",
        {
            13: "test_ome_username_rule_exists",
            14: "test_ome_password_rule_exists",
            15: "test_bmc_username_rule_exists",
            16: "test_bmc_password_rule_exists",
            17: "test_provision_password_rule_exists",
            18: "test_each_rule_has_min_length",
            19: "test_each_rule_has_description",
        },
    ),
    # ── L2 semantic validator (test_discovery_config_validator.py) ───────
    **_module_cases(
        "test_discovery_config_validator.py",
        {
            20: "test_valid_config_passes_l2",
            21: "test_missing_ome_ip_fails",
            22: "test_empty_ome_ip_fails",
            23: "test_loopback_ip_fails",
            24: "test_non_ipv4_string_fails",
            25: "test_valid_private_ips_pass",
            26: "test_non_string_ome_ip_fails",
            27: "test_ipv6_address_fails",
            28: "test_engine_run_validation_collects_errors",
            29: "test_engine_run_validation_passes_valid",
            30: "test_is_valid_ipv4_accepts_valid",
            31: "test_is_valid_ipv4_rejects_invalid",
            32: "test_is_valid_ipv4_rejects_ipv6",
        },
    ),
    # ── Standalone independence (test_standalone_independence.py) ─────────
    **_class_cases(
        "test_standalone_independence.py",
        "TestNoExternalDependencies",
        {
            33: "test_no_hardcoded_omnia_paths_in_ansible_cfg",
            34: "test_no_image_build_references_in_discovery",
        },
    ),
    **_class_cases(
        "test_standalone_independence.py",
        "TestRepoStructure",
        {
            35: "test_input_dir_exists",
            36: "test_discovery_config_exists",
            37: "test_network_spec_exists",
            38: "test_playbooks_dir_exists",
            39: "test_main_playbook_exists",
            40: "test_ansible_cfg_exists",
            41: "test_roles_dir_exists",
            42: "test_all_roles_have_tasks",
            43: "test_plugins_dir_exists",
            44: "test_validation_schema_dir_exists",
            45: "test_discovery_config_schema_exists",
        },
    ),
    **_class_cases(
        "test_standalone_independence.py",
        "TestInputTemplateContent",
        {
            46: "test_discovery_config_has_ome_ip",
            47: "test_network_spec_has_networks",
            48: "test_network_spec_has_admin_network",
        },
    ),
    # ── CSV formula injection sanitizer (test_input_validation_schema.py) ─
    **_class_cases(
        "test_input_validation_schema.py",
        "TestCSVSanitizer",
        {
            49: "test_csv_formula_injection_characters_are_sanitized",
        },
    ),
    # ── Fail-closed validation (test_input_validation_fail_closed.py) ────
    **_module_cases(
        "test_input_validation_fail_closed.py",
        {
            50: "test_empty_schema_fails_closed",
            51: "test_unanchored_pattern_must_match_whole_value",
            52: "test_encrypted_input_is_decrypted_and_validated",
            53: "test_encrypted_input_without_key_is_unvalidated",
        },
    ),
    # ── Flexible group mapping compatibility (test_flexible_group_mapping.py) ─
    **_class_cases(
        "test_flexible_group_mapping.py",
        "TestFlexibleGroupMappingCompatibility",
        {
            54: "test_valid_unversioned_fg_group_injects_os_and_version",
            55: "test_valid_already_versioned_fg_group_preserves_exact_identity",
            56: "test_invalid_prefix_missing_fg_is_rejected_with_evidence",
            57: "test_invalid_architecture_suffix_is_rejected_with_evidence",
            58: "test_missing_architecture_suffix_is_rejected_with_evidence",
            59: "test_predefined_groups_remain_backwards_compatible",
            60: "test_predefined_unversioned_group_injects_os_and_version",
            61: "test_omit_invalid_groups_omits_rows_and_provides_evidence",
            62: "test_no_credentials_appear_in_mapping_output_or_evidence",
        },
    ),
    # ── discovery_mechanism schema (test_input_validation_schema.py) ─────
    **_module_cases(
        "test_input_validation_schema.py",
        {
            63: "test_discovery_mechanism_defaults_to_ome",
            64: "test_discovery_mechanism_accepts_supported_values",
            65: "test_discovery_mechanism_rejects_unsupported_values",
            66: "test_omrs_requires_omrs_ip",
            67: "test_omrs_does_not_require_ome_ip",
            68: "test_ome_does_not_require_omrs_ip",
            69: "test_omrs_ip_rejects_invalid_addresses",
            70: "test_omrs_ip_accepts_valid_addresses",
        },
    ),
    **_class_cases(
        "test_input_validation_schema.py",
        "TestCredentialRulesSchema",
        {
            71: "test_omrs_username_rule_exists",
            72: "test_omrs_password_rule_exists",
        },
    ),
    # ── discovery_mechanism L2 library validator ─────────────────────────
    **_module_cases(
        "test_discovery_config_validator.py",
        {
            73: "test_missing_discovery_mechanism_defaults_to_ome",
            74: "test_omrs_config_passes_l2",
            75: "test_omrs_missing_omrs_ip_fails",
            76: "test_omrs_does_not_require_ome_ip_l2",
            77: "test_ome_does_not_require_omrs_ip_l2",
            78: "test_unsupported_discovery_mechanism_fails",
            79: "test_omrs_loopback_ip_fails",
            80: "test_omrs_ipv6_address_fails",
        },
    ),
    # ── discovery_mechanism flow, client and contract ────────────────────
    **_class_cases(
        "test_discovery_mechanism.py",
        "TestLiveValidationFlow",
        {
            81: "test_default_mechanism_requires_ome_ip",
            82: "test_omrs_mechanism_requires_omrs_ip",
            83: "test_omrs_mechanism_ignores_ome_ip",
            84: "test_unsupported_mechanism_is_reported",
            85: "test_unusable_addresses_are_rejected",
        },
    ),
    **_class_cases(
        "test_discovery_mechanism.py",
        "TestInventoryClientMechanism",
        {
            86: "test_api_prefix_per_mechanism",
            87: "test_default_mechanism_is_ome",
            88: "test_unsupported_mechanism_raises",
            89: "test_authenticate_uses_mechanism_prefix",
            90: "test_authenticate_records_status_on_rejection",
            91: "test_resource_urls_use_mechanism_prefix",
            92: "test_logout_uses_mechanism_prefix",
        },
    ),
    **_class_cases(
        "test_discovery_mechanism.py",
        "TestMechanismContract",
        {
            93: "test_profiles_match_across_components",
            94: "test_default_mechanism_is_ome_everywhere",
            95: "test_credential_rules_exist_for_every_mechanism",
            96: "test_schema_declares_every_mechanism",
            97: "test_input_template_defaults_to_ome",
            98: "test_credential_template_has_every_mechanism",
        },
    ),
    # ── inactive console address is ignored (schema and module) ──────────
    **_module_cases(
        "test_input_validation_schema.py",
        {
            99: "test_omrs_ignores_malformed_inactive_ome_ip",
            100: "test_ome_ignores_malformed_inactive_omrs_ip",
            101: "test_default_mechanism_ignores_malformed_omrs_ip",
            102: "test_selected_malformed_address_is_still_rejected_when_inactive_is_valid",
        },
    ),
    **_module_cases(
        "test_input_validation_fail_closed.py",
        {
            103: "test_inactive_console_address_is_ignored_by_the_module",
            104: "test_selected_console_address_is_still_validated_by_the_module",
        },
    ),
    # ── selected address guard in the connectivity check ─────────────────
    **_class_cases(
        "test_discovery_mechanism.py",
        "TestSelectedAddressGuard",
        {
            105: "test_usable_address_passes",
            106: "test_unusable_address_is_rejected",
            107: "test_address_check_runs_before_the_probe",
            108: "test_every_entry_point_reaches_the_guard",
        },
    ),
    # ── failure handling, publication and credential hardening (test_discovery_hardening.py) ────
    **_class_cases(
        "test_discovery_hardening.py",
        "TestInventoryPageFailure",
        {
            109: "test_complete_inventory_is_returned",
            110: "test_later_page_failure_fails_the_collection",
            111: "test_first_page_failure_fails_the_collection",
            112: "test_failure_is_reported_for_group_inventory_too",
            113: "test_log_lines_name_the_selected_console",
            114: "test_retry_warning_names_the_selected_console",
        },
    ),
    **_class_cases(
        "test_discovery_hardening.py",
        "TestPublicationOrder",
        {
            115: "test_link_is_advanced_after_the_report_and_before_success",
            116: "test_mapping_task_does_not_advance_the_link",
            117: "test_publish_task_replaces_the_link_with_a_rename",
            118: "test_a_failure_in_the_pipeline_writes_a_failed_status",
        },
    ),
    **_class_cases(
        "test_discovery_hardening.py",
        "TestCredentialFileHandling",
        {
            119: "test_no_in_place_decrypt_in_credential_tasks",
            120: "test_load_uses_the_shared_tmpfs_decrypt_task",
            121: "test_update_validates_the_password_with_the_console_rule",
            122: "test_update_stores_values_only_after_every_validation",
            123: "test_password_length_rule_per_console",
        },
    ),
    **_class_cases(
        "test_discovery_hardening.py",
        "TestCredentialStoreExecution",
        {
            124: "test_special_characters_round_trip_and_other_keys_are_kept",
            125: "test_file_stays_encrypted_with_mode_0600_and_no_plaintext_remains",
            126: "test_failed_encryption_leaves_the_previous_file_unchanged",
            127: "test_wrong_vault_key_leaves_the_file_unchanged",
        },
    ),
    **_class_cases(
        "test_discovery_hardening.py",
        "TestCredentialLoadExecution",
        {
            128: "test_load_keeps_the_file_encrypted_and_removes_the_temporary_file",
            129: "test_failed_load_leaves_the_file_encrypted_and_no_plaintext",
        },
    ),
    **_class_cases(
        "test_discovery_hardening.py",
        "TestConnectivityGuardExecution",
        {
            130: "test_unusable_address_fails_before_the_probe",
            131: "test_empty_address_fails_before_the_probe",
        },
    ),
    **_class_cases(
        "test_discovery_hardening.py",
        "TestGroupInventoryPrefix",
        {
            132: "test_group_inventory_details_use_the_console_prefix",
        },
    ),
    **_class_cases(
        "test_discovery_hardening.py",
        "TestAtomicLinkPublication",
        {
            133: "test_success_advances_the_link_and_leaves_no_temporary_link",
            134: "test_failed_replacement_keeps_the_previous_link",
            135: "test_failed_temporary_link_creation_keeps_the_previous_link",
            136: "test_missing_mapping_keeps_the_previous_link",
        },
    ),
    **_class_cases(
        "test_discovery_hardening.py",
        "TestPipelinePublicationStatus",
        {
            137: "test_success_status_is_written_after_the_link_advances",
            138: "test_failed_replacement_writes_a_failed_status_and_never_success",
            139: "test_report_failure_keeps_the_previous_link_and_writes_a_failed_status",
        },
    ),
    **_class_cases(
        "test_mechanism_setup_resolution.py",
        "TestSetupResolution",
        {
            140: "test_default_and_override_resolve_the_console",
            141: "test_unsupported_value_fails_listing_supported_values",
        },
    ),
    **_module_cases(
        "test_cmd_quoting.py",
        {
            142: "test_plain_values_are_unchanged",
            143: "test_glob_pattern_is_quoted_for_find",
            144: "test_shell_metacharacters_do_not_execute",
            145: "test_yaml_parse_quotes_path",
            146: "test_unknown_template_name_raises_value_error",
            147: "test_ansible_playbook_extra_vars_json_round_trips",
            148: "test_ansible_playbook_extra_vars_survive_a_real_shell",
        },
    ),
    **_class_cases(
        "test_discovery_mechanism.py",
        "TestLiveValidationFlow",
        {
            149: "test_magellan_mechanism_needs_no_console_ip",
            150: "test_magellan_mechanism_ignores_console_ips",
        },
    ),
    **_class_cases(
        "test_module_entry_points.py",
        "TestEngineHelpers",
        {
            326: "test_only_ipv4_addresses_are_valid",
            327: "test_yaml_is_loaded_or_nothing",
            328: "test_json_schema_is_loaded_or_nothing",
            329: "test_validators_collect_their_errors",
            330: "test_a_crashing_validator_becomes_an_error_and_is_logged",
            331: "test_a_crashing_validator_without_a_logger_still_reports",
        },
    ),
    **_class_cases(
        "test_module_entry_points.py",
        "TestCredentialRules",
        {
            332: "test_rules_load_from_a_file",
            333: "test_invalid_rules_raise_a_value_error",
            334: "test_an_unknown_field_has_no_rule",
            335: "test_a_password_outside_the_length_range_names_the_range",
            336: "test_a_username_with_an_invalid_format_is_rejected",
            337: "test_valid_values_pass",
        },
    ),
    **_class_cases(
        "test_module_entry_points.py",
        "TestCredentialModule",
        {
            338: "test_a_valid_credential_passes_without_changes",
            339: "test_an_invalid_credential_fails_without_echoing_the_value",
            340: "test_an_unknown_field_fails_naming_it",
            341: "test_missing_rules_are_reported",
        },
    ),
    **_class_cases(
        "test_module_entry_points.py",
        "TestBmcConfigModule",
        {
            342: "test_a_missing_file_fails_naming_the_path",
            343: "test_an_invalid_file_fails_with_every_problem",
            344: "test_a_malformed_row_fails_naming_the_row",
        },
    ),
    **_class_cases(
        "test_discovery_mechanism.py",
        "TestInventoryClientMechanism",
        {
            151: "test_magellan_is_not_a_console_mechanism",
        },
    ),
    **_class_cases(
        "test_flexible_group_mapping.py",
        "TestDuplicateXnameRejection",
        {
            152: "test_same_location_produces_same_xname",
            153: "test_different_locations_produce_unique_xnames",
            154: "test_duplicate_detection_logic",
            155: "test_no_duplicates_when_locations_differ",
            156: "test_empty_xnames_skipped_in_duplicate_check",
        },
    ),
    **_class_cases(
        "test_generate_pxe_mapping.py",
        "TestCalculateAdminIp",
        {
            157: "test_valid_derivation",
            158: "test_same_subnet",
            159: "test_empty_subnet_returns_empty",
            160: "test_empty_bmc_returns_empty",
            161: "test_malformed_subnet_returns_empty",
            162: "test_malformed_bmc_returns_empty",
        },
    ),
    **_class_cases(
        "test_generate_pxe_mapping.py",
        "TestCalculateIbIp",
        {
            163: "test_valid_derivation",
            164: "test_empty_subnet_returns_empty",
            165: "test_empty_bmc_returns_empty",
        },
    ),
    **_class_cases(
        "test_generate_pxe_mapping.py",
        "TestCalculateIbIpv6",
        {
            166: "test_valid_derivation",
            167: "test_empty_subnet_returns_empty",
            168: "test_empty_bmc_returns_empty",
            169: "test_invalid_subnet_returns_empty",
        },
    ),
    **_class_cases(
        "test_generate_pxe_mapping.py",
        "TestGenerateHostname",
        {
            170: "test_default_padding",
            171: "test_custom_prefix",
            172: "test_number_exceeds_padding",
        },
    ),
    **_class_cases(
        "test_generate_pxe_mapping.py",
        "TestExtractSuFromHostname",
        {
            173: "test_extraction",
        },
    ),
    **_class_cases(
        "test_generate_pxe_mapping.py",
        "TestConstructXname",
        {
            174: "test_simple_case",
            175: "test_string_inputs",
            176: "test_invalid_returns_empty",
        },
    ),
    **_class_cases(
        "test_generate_pxe_mapping.py",
        "TestExtractNumber",
        {
            177: "test_extraction",
        },
    ),
    **_class_cases(
        "test_generate_pxe_mapping.py",
        "TestMagellanVsOmeGroupSource",
        {
            178: "test_magellan_reads_functional_group_ignores_group_name",
            179: "test_ome_reads_group_name_ignores_functional_group",
            180: "test_magellan_empty_functional_group_yields_empty",
            181: "test_ome_empty_group_name_yields_empty",
            182: "test_omrs_uses_same_path_as_ome",
        },
    ),
    **_class_cases(
        "test_generate_pxe_mapping.py",
        "TestXnameInHeaders",
        {
            183: "test_xname_is_last_header",
        },
    ),
    **_class_cases(
        "test_generate_pxe_mapping.py",
        "TestMagellanGroupNameDerivation",
        {
            184: "test_magellan_uses_server_group_name_directly",
            185: "test_magellan_falls_back_to_default",
            186: "test_magellan_skips_su_extraction",
            187: "test_ome_derives_su_from_hostname",
            188: "test_ome_falls_back_to_default_when_no_su",
            189: "test_omrs_uses_same_derivation_as_ome",
        },
    ),
    **_module_cases(
        "test_ib_nic_name_validation.py",
        {
            190: "test_valid_ib_nic_names_pass",
            191: "test_injection_payloads_are_blocked",
            192: "test_malformed_ib_nic_names_are_rejected",
        },
    ),
    **_class_cases(
        "test_magellan_inventory_expander.py",
        "TestValidExpansion",
        {
            193: "test_blank_cells_carry_forward",
            194: "test_addresses_assigned_distinct_from_range",
            195: "test_slots_assigned_per_row_rack",
        },
    ),
    **_class_cases(
        "test_magellan_inventory_expander.py",
        "TestInvalidExpansion",
        {
            196: "test_range_too_small_names_group_and_shortfall",
            197: "test_duplicate_slot_is_rejected",
            198: "test_missing_required_range_is_rejected",
            199: "test_trailing_empty_comma_is_tolerated",
            200: "test_extra_nonempty_column_is_rejected",
            201: "test_out_of_range_rack_is_rejected",
        },
    ),
    **_class_cases(
        "test_magellan_inventory_module.py",
        "TestNormalizeMac",
        {
            202: "test_normalize",
        },
    ),
    **_class_cases(
        "test_magellan_inventory_module.py",
        "TestGetValue",
        {
            203: "test_exact_key",
            204: "test_lowercase_key",
            205: "test_uppercase_key",
            206: "test_missing_key_returns_none",
            207: "test_multiple_keys_returns_first_match",
        },
    ),
    **_class_cases(
        "test_magellan_inventory_module.py",
        "TestRedfishGet",
        {
            208: "test_success_on_first_attempt",
            209: "test_4xx_returned_without_retry",
            210: "test_5xx_retries_with_backoff",
            211: "test_connection_error_retries_with_backoff",
            212: "test_timeout_raises_after_all_retries",
        },
    ),
    **_class_cases(
        "test_magellan_inventory_module.py",
        "TestIsInfiniBandFunction",
        {
            213: "test_explicit_infiniband_type",
            214: "test_explicit_ethernet_type",
            215: "test_infiniband_in_function_id",
            216: "test_infiniband_in_adapter_name",
            217: "test_infiniband_in_adapter_model",
            218: "test_mellanox_manufacturer_alone_is_not_ib",
            219: "test_mellanox_ethernet_with_no_func_type_is_not_ib",
            220: "test_empty_data_is_not_ib",
        },
    ),
    **_class_cases(
        "test_magellan_inventory_module.py",
        "TestFormatIbNicName",
        {
            221: "test_canonical_names_pass_through",
            222: "test_nic_slot_converts_to_ib_slot",
            223: "test_empty_returns_empty",
        },
    ),
    **_class_cases(
        "test_magellan_inventory_module.py",
        "TestCollectServerInventory",
        {
            224: "test_basic_collection",
            225: "test_missing_bmc_ip_raises",
            226: "test_service_tag_mismatch_raises",
            227: "test_default_group_fallback",
            228: "test_location_data_comes_from_csv_not_bmc",
        },
    ),
    **_class_cases(
        "test_magellan_xname.py",
        "TestLocationBasedXname",
        {
            229: "test_valid_location_yields_expected_xname",
            230: "test_output_matches_the_shared_format",
        },
    ),
    **_class_cases(
        "test_magellan_xname.py",
        "TestInvalidLocationYieldsNoXname",
        {
            231: "test_out_of_range_location_yields_empty",
            232: "test_non_numeric_location_yields_empty",
        },
    ),
    **_class_cases(
        "test_validate_admin_inventory.py",
        "TestModulePipelineValid",
        {
            233: "test_single_entry_produces_one_complete_row",
            234: "test_multiple_entries_get_distinct_ips",
            235: "test_no_location_columns_omits_row_rack_uslot",
            236: "test_output_has_expected_columns_with_location",
            237: "test_output_has_expected_columns_without_location",
        },
    ),
    **_class_cases(
        "test_validate_admin_inventory.py",
        "TestModulePipelineErrors",
        {
            238: "test_missing_csv_raises",
            239: "test_empty_csv_raises",
            240: "test_missing_required_column_raises",
            241: "test_invalid_functional_group_raises",
            242: "test_invalid_group_name_raises",
            243: "test_invalid_service_tag_raises",
            244: "test_duplicate_service_tag_raises",
            245: "test_overlapping_ranges_across_groups_raises",
        },
    ),
    **_class_cases(
        "test_validate_admin_inventory.py",
        "TestSaveComplete",
        {
            246: "test_save_and_reload",
        },
    ),
    **_class_cases(
        "test_validate_bmc_redfish_config.py",
        "TestReadCSV",
        {
            247: "test_valid_csv_returns_dict",
            248: "test_csv_without_header_row",
            249: "test_csv_with_header_row_skips_it",
            250: "test_empty_csv_raises",
            251: "test_single_column_row_raises",
            252: "test_blank_rows_are_skipped",
            253: "test_blank_key_rows_are_skipped",
            254: "test_whitespace_is_stripped",
            255: "test_full_csv_parses_all_keys",
        },
    ),
    **_class_cases(
        "test_validate_bmc_redfish_config.py",
        "TestValidate",
        {
            256: "test_valid_data_passes",
            257: "test_full_data_passes",
            258: "test_missing_required_key_raises",
            259: "test_empty_required_key_raises",
            260: "test_endpoint_without_leading_slash_raises",
            261: "test_endpoint_with_leading_slash_passes",
            262: "test_empty_optional_endpoint_passes",
            263: "test_multiple_errors_joined",
        },
    ),
    **_class_cases(
        "test_validate_bmc_redfish_config.py",
        "TestConstants",
        {
            264: "test_required_keys_defined",
            265: "test_endpoint_keys_defined",
            266: "test_required_keys_subset_of_endpoint_or_other",
        },
    ),
    **_class_cases(
        "test_console_helpers.py",
        "TestMechanismProfile",
        {
            267: "test_profile_follows_the_selected_mechanism",
            268: "test_unsupported_mechanism_is_rejected_naming_the_allowed_values",
        },
    ),
    **_class_cases(
        "test_console_helpers.py",
        "TestDeviceLookupWithoutMatch",
        {
            269: "test_device_not_found_is_a_clear_failure",
            270: "test_admin_mac_check_reports_the_missing_device_instead_of_raising",
        },
    ),
    **_class_cases(
        "test_ome_server_inventory.py",
        "TestAuthentication",
        {
            345: "test_unsupported_mechanism_is_rejected",
            346: "test_page_size_is_clamped",
            347: "test_tls_verification_is_on_by_default",
            348: "test_successful_login_keeps_the_token_and_clears_the_password",
            349: "test_failed_login_records_the_status_and_still_clears_the_password",
            350: "test_logout_deletes_the_session_and_ignores_errors",
            351: "test_logout_without_a_token_does_nothing",
        },
    ),
    **_class_cases(
        "test_ome_server_inventory.py",
        "TestRequestRetry",
        {
            352: "test_server_errors_are_retried_and_the_last_response_is_returned",
            353: "test_a_transient_error_followed_by_success_returns_the_success",
            354: "test_exhausted_connection_errors_are_raised",
            355: "test_client_errors_are_not_retried",
        },
    ),
    **_class_cases(
        "test_ome_server_inventory.py",
        "TestPagination",
        {
            356: "test_all_pages_are_collected",
            357: "test_an_empty_inventory_is_one_empty_page",
            358: "test_collection_stops_when_the_total_is_reached",
            359: "test_a_failing_later_page_fails_the_whole_collection",
            360: "test_missing_count_is_an_error_naming_the_console",
            361: "test_devices_are_filtered_by_type",
            362: "test_devices_without_a_filter_are_all_returned",
        },
    ),
    **_class_cases(
        "test_ome_server_inventory.py",
        "TestInventoryLookups",
        {
            363: "test_device_inventory_returns_the_object",
            364: "test_device_inventory_wraps_a_list",
            365: "test_device_inventory_failure_returns_nothing",
            366: "test_management_info",
            367: "test_group_inventory_details",
        },
    ),
    **_class_cases(
        "test_ome_server_inventory.py",
        "TestLocationMap",
        {
            368: "test_bulk_group_data_is_used_and_missing_devices_fall_back",
            369: "test_entries_that_are_not_locations_are_skipped",
            370: "test_a_group_response_that_is_not_a_list_is_ignored",
        },
    ),
    **_class_cases(
        "test_ome_server_inventory.py",
        "TestGroupMap",
        {
            371: "test_groups_under_the_static_container_are_mapped",
            372: "test_a_device_in_two_groups_is_a_conflict",
            373: "test_without_the_container_system_groups_are_skipped",
            374: "test_a_navigation_link_of_the_same_console_is_followed",
            375: "test_a_foreign_navigation_link_is_replaced_by_the_console_url",
        },
    ),
    **_class_cases(
        "test_ome_server_inventory.py",
        "TestExtractServerInfo",
        {
            376: "test_management_address_of_the_device_is_used",
            377: "test_management_endpoint_is_the_fallback",
            378: "test_the_first_nic_with_link_up_is_preferred",
            379: "test_an_idrac_nic_is_never_the_first_nic",
            380: "test_the_first_nic_is_the_fallback_when_no_link_is_up",
            381: "test_the_device_nic_inventory_is_the_last_fallback",
            382: "test_infiniband_port_with_link_up_wins",
            383: "test_infiniband_unknown_is_preferred_over_down",
            384: "test_infiniband_name_falls_back_to_the_nic_id_without_a_port_id",
            385: "test_a_malformed_infiniband_name_is_rejected",
            386: "test_group_and_location_are_added_from_the_prebuilt_maps",
            387: "test_the_service_tag_falls_back_to_the_device_service_tag",
        },
    ),
    **_class_cases(
        "test_ome_server_inventory.py",
        "TestMain",
        {
            388: "test_success_lists_only_devices_with_a_service_tag",
            389: "test_failed_login_names_the_console_and_the_credential_keys",
            390: "test_conflicting_static_groups_fail_with_the_device_tags",
            391: "test_group_problems_are_warnings_naming_the_console",
            392: "test_collection_errors_name_the_console_without_leaking_details",
            393: "test_a_certificate_failure_is_reported_as_one",
            394: "test_an_http_error_names_the_status",
            395: "test_missing_requests_library_fails_before_any_connection",
        },
    ),
    **_class_cases(
        "test_ome_https_verification.py",
        "TestClientVerification",
        {
            396: "test_the_console_is_always_reached_over_https",
            397: "test_the_cluster_root_ca_is_the_session_trust_anchor",
            398: "test_without_a_ca_path_verification_stays_on",
            399: "test_a_certificate_failure_is_not_retried",
            400: "test_device_inventory_does_not_swallow_a_certificate_failure",
            401: "test_group_inventory_does_not_swallow_a_certificate_failure",
        },
    ),
    **_class_cases(
        "test_ome_https_verification.py",
        "TestModuleEntryPoint",
        {
            402: "test_there_is_no_option_to_disable_verification",
            403: "test_the_module_source_has_no_verification_bypass",
            404: "test_a_missing_cluster_root_ca_fails_before_any_connection",
            405: "test_a_certificate_failure_names_the_cluster_root_ca",
        },
    ),
    **_class_cases(
        "test_ome_https_verification.py",
        "TestRoleWiring",
        {
            406: "test_the_role_points_at_the_cluster_root_ca",
            407: "test_the_ca_is_required_before_the_inventory_call",
            408: "test_console_urls_are_https",
        },
    ),
    **_class_cases(
        "test_ome_https_verification.py",
        "TestRealHandshake",
        {
            409: "test_a_leaf_issued_by_the_cluster_root_ca_is_accepted",
            410: "test_an_unrelated_ca_is_rejected",
            411: "test_the_private_leaf_is_rejected_without_the_cluster_root_ca",
        },
    ),
}

if len(set(UT_TEST_CASE_IDS.values())) != len(UT_TEST_CASE_IDS):
    raise ValueError("Discovery UT test-case IDs must be unique")
