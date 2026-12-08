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
    # ── ER-DISC-002 review requirements (test_er_disc_002_review_gaps.py) ────
    **_class_cases(
        "test_er_disc_002_review_gaps.py",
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
        "test_er_disc_002_review_gaps.py",
        "TestPublicationOrder",
        {
            115: "test_link_is_advanced_after_the_report_and_before_success",
            116: "test_mapping_task_does_not_advance_the_link",
            117: "test_publish_task_replaces_the_link_with_a_rename",
            118: "test_a_failure_in_the_pipeline_writes_a_failed_status",
        },
    ),
    **_class_cases(
        "test_er_disc_002_review_gaps.py",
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
        "test_er_disc_002_review_gaps.py",
        "TestCredentialStoreExecution",
        {
            124: "test_special_characters_round_trip_and_other_keys_are_kept",
            125: "test_file_stays_encrypted_with_mode_0600_and_no_plaintext_remains",
            126: "test_failed_encryption_leaves_the_previous_file_unchanged",
            127: "test_wrong_vault_key_leaves_the_file_unchanged",
        },
    ),
    **_class_cases(
        "test_er_disc_002_review_gaps.py",
        "TestCredentialLoadExecution",
        {
            128: "test_load_keeps_the_file_encrypted_and_removes_the_temporary_file",
            129: "test_failed_load_leaves_the_file_encrypted_and_no_plaintext",
        },
    ),
    **_class_cases(
        "test_er_disc_002_review_gaps.py",
        "TestConnectivityGuardExecution",
        {
            130: "test_unusable_address_fails_before_the_probe",
            131: "test_empty_address_fails_before_the_probe",
        },
    ),
    **_class_cases(
        "test_er_disc_002_review_gaps.py",
        "TestGroupInventoryPrefix",
        {
            132: "test_group_inventory_details_use_the_console_prefix",
        },
    ),
    **_class_cases(
        "test_er_disc_002_review_gaps.py",
        "TestAtomicLinkPublication",
        {
            133: "test_success_advances_the_link_and_leaves_no_temporary_link",
            134: "test_failed_replacement_keeps_the_previous_link",
            135: "test_failed_temporary_link_creation_keeps_the_previous_link",
            136: "test_missing_mapping_keeps_the_previous_link",
        },
    ),
    **_class_cases(
        "test_er_disc_002_review_gaps.py",
        "TestPipelinePublicationStatus",
        {
            137: "test_success_status_is_written_after_the_link_advances",
            138: "test_failed_replacement_writes_a_failed_status_and_never_success",
            139: "test_report_failure_keeps_the_previous_link_and_writes_a_failed_status",
        },
    ),
}

if len(set(UT_TEST_CASE_IDS.values())) != len(UT_TEST_CASE_IDS):
    raise ValueError("Discovery UT test-case IDs must be unique")
