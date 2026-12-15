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

"""
Discovery — Test Messages

All test names, log messages, and assertion messages
for the discovery FVT automation.
"""

from typing import Dict

# =============================================================================
TEST_NAMES: Dict[str, str] = {
    # Deploy (per-tag)
    "deploy_precheck": (
        "Deploy: discovery.yml --tags precheck"
    ),
    "deploy_validate": (
        "Deploy: discovery.yml --tags validate"
    ),
    "deploy_credentials": (
        "Deploy: discovery.yml --tags credentials"
    ),
    "deploy_execute": (
        "Deploy: discovery.yml --tags execute"
    ),
    "deploy_cleanup": (
        "Deploy: discovery.yml --tags cleanup (full cleanup)"
    ),
    "deploy_cleanup_preserve_credentials": (
        "Deploy: discovery.yml --tags cleanup -e cleanup_credentials=false"
    ),
    "deploy_cleanup_preserve_logs": (
        "Deploy: discovery.yml --tags cleanup -e cleanup_logs=false"
    ),
    "deploy_cleanup_idempotent": (
        "Deploy: discovery.yml --tags cleanup (idempotency test)"
    ),

    # Validate
    "input_config_exists": (
        "Verify discovery_config.yml exists on target"
    ),
    "network_spec_exists": (
        "Verify network_spec.yml exists on target"
    ),
    "credentials_present": (
        "Verify credentials file is present on target"
    ),

    # Discovery output
    "pxe_mapping_created": (
        "Verify bmc_pxe_mapping_file.csv created"
    ),
    "pxe_mapping_columns": (
        "Verify PXE mapping CSV has required columns"
    ),
    "pxe_mapping_has_rows": (
        "Verify PXE mapping CSV contains data rows"
    ),
    "discovery_report_created": (
        "Verify bmc_discovery_report.csv created"
    ),
    "pxe_mapping_symlink": (
        "Verify bmc_pxe_mapping_file.csv symlink points to latest"
    ),
    "output_dir_exists": (
        "Verify discovery output directory exists"
    ),

    # PXE Mapping Validation (V007-V009, V014)
    "functional_groups_supported": (
        "Verify all functional groups follow Omnia 2.3 pattern"
    ),
    "ip_correlation": (
        "Verify ADMIN_IP/IB_IPV4 correlation with BMC_IP"
    ),
    "parent_service_tag": (
        "Verify PARENT_SERVICE_TAG references (optional - validate if present)"
    ),
    "pxe_mapping_orchestrator_contract": (
        "Verify PXE mapping CSV format for Orchestrator compatibility"
    ),
    "discovery_flexible_group_mapping": (
        "Verify Discovery flexible group mapping compatibility"
    ),
    "discovery_flexible_group_identity_emission": (
        "Verify Discovery flexible group exact identity emission and preservation"
    ),
    "discovery_flexible_group_rejection_evidence": (
        "Verify Discovery rejects invalid flexible groups with truthful evidence"
    ),
    "discovery_flexible_mapping_file_permissions": (
        "Verify Discovery flexible group mapping headers and 0640 permissions"
    ),

    # IB Validation (V016-V021)
    "ib_conditional_population": (
        "Verify IB columns populated consistently with IB_NIC_NAME"
    ),
    "ib_ipv4_format": (
        "Verify IB_IPV4 values are valid IPv4 addresses"
    ),
    "ib_ipv6_format": (
        "Verify IB_IPV6 values are valid IPv6 addresses"
    ),
    "ib_ip_uniqueness": (
        "Verify IB IP addresses are unique across PXE mapping"
    ),
    "pxe_mapping_all_columns": (
        "Verify all 12 output contract columns present in PXE mapping"
    ),
    "bmc_mac_populated": (
        "Verify BMC_MAC populated for every row"
    ),

    # XNAME and Status (V022-V024)
    "xname_column_present": (
        "Verify XNAME column present in PXE mapping header"
    ),
    "xname_values_unique": (
        "Verify populated XNAME values are unique"
    ),
    "discovery_status_mechanism": (
        "Verify discovery_status.yml records discovery_mechanism"
    ),

    # Magellan Validation (V025-V036)
    "magellan_admin_inventory_validated": (
        "Verify expanded admin inventory written with valid rows"
    ),
    "magellan_admin_inventory_carryforward": (
        "Verify blank cells carry forward from previous row"
    ),
    "magellan_inventory_expansion_ips": (
        "Verify each entry receives a distinct IP from range"
    ),
    "magellan_inventory_expansion_slots": (
        "Verify slots assigned per (ROW, RACK)"
    ),
    "magellan_redfish_config_loaded": (
        "Verify bmc_redfish_config.csv parsed with all required keys"
    ),
    "magellan_idrac_collection_service_tags": (
        "Verify each server appears with correct service tag"
    ),
    "magellan_idrac_collection_mac_addresses": (
        "Verify MAC addresses populated for discovered servers"
    ),
    "magellan_credential_no_leak": (
        "Verify no credentials in logs, status or output files"
    ),
    "magellan_credential_re_encrypted": (
        "Verify credential file encrypted after discovery run"
    ),
    "magellan_group_from_inventory": (
        "Verify GROUP_NAME and FUNCTIONAL_GROUP_NAME from admin inventory"
    ),
    "magellan_xname_location_based": (
        "Verify XNAMEs derived from ROW/RACK/USLOT location data"
    ),
    "magellan_status_mechanism": (
        "Verify discovery_status.yml records discovery_mechanism magellan"
    ),

    # OME/OMRS Integration (V010-V013)
    "ome_static_groups_match": (
        "Verify OME/OMRS static groups match PXE mapping functional groups"
    ),
    "ome_unassigned_devices": (
        "Verify OME/OMRS devices without static group assignment"
    ),
    "admin_mac_validation": (
        "Verify ADMIN_MAC matches OME/OMRS first active non-iDRAC NIC"
    ),
    "ib_nic_name_validation": (
        "Verify IB_NIC_NAME matches OME/OMRS first active InfiniBand NIC"
    ),

    # Dual-Stack Input Validation (V004-V007)
    "console_address_accepted": (
        "Verify console address accepts hostname, IPv4 and IPv6"
    ),
    "console_address_invalid_rejected": (
        "Verify invalid console address rejected before connection"
    ),
    "dual_stack_network_spec_valid": (
        "Verify dual-stack network_spec.yml passes validation"
    ),
    "invalid_prefix_length_rejected": (
        "Verify invalid IPv6 prefix length rejected by validation"
    ),

    # OMRS Console Address Forms TC-FVT-013 (V008-V010)
    "omrs_console_address_accepted": (
        "Verify OMRS console address accepts hostname, IPv4 and IPv6"
    ),
    "omrs_console_address_invalid_rejected": (
        "Verify invalid OMRS console address rejected before connection"
    ),
    "omrs_ipv6_url_bracketed": (
        "Verify OMRS IPv6 URL uses brackets with /api/v1 prefix"
    ),

    # Magellan BMC_IPV6 TC-FVT-014 (V011-V012)
    "magellan_bmc_ipv6_empty": (
        "Verify Magellan leaves BMC_IPV6 empty for every row"
    ),
    "magellan_canonical_header_layout": (
        "Verify PXE mapping header includes ADMIN_IPV6 and BMC_IPV6"
    ),

    # ADMIN_IPV6 derivation TC-FVT-005 (V013-V014)
    "admin_ipv6_derivation_dual_stack": (
        "Verify ADMIN_IPV6 derived correctly in dual-stack mode"
    ),
    "admin_ipv6_collision_detection": (
        "Verify ADMIN_IPV6 collision detection clears duplicates"
    ),

    # BMC_IPV6 from OME TC-FVT-007 (V015-V016)
    "ome_bmc_ipv6_extraction": (
        "Verify BMC_IPV6 extracted from OME management entries"
    ),
    "bmc_ipv6_validation_rules": (
        "Verify BMC_IPV6 rejects link-local/loopback/multicast"
    ),

    # Discovery report TC-FVT-006 (V017-V018)
    "discovery_report_ipv6_columns": (
        "Verify discovery report includes ADMIN_IPV6 and BMC_IPV6 columns"
    ),
    "discovery_report_derivation_status": (
        "Verify discovery report shows correct ADMIN_IPV6_STATUS per node"
    ),

    # Clone / sync
    "clone_status": (
        "Verify repository is cloned and synced on target"
    ),

    # Cleanup
    "output_dir_removed": (
        "Verify output directory is empty after cleanup"
    ),
    "credentials_removed": (
        "Verify credentials file is removed after cleanup"
    ),
    "credentials_preserved": (
        "Verify credentials file is preserved when cleanup_credentials=false"
    ),
    "pxe_mapping_files_removed": (
        "Verify PXE mapping files are removed after cleanup"
    ),
    "discovery_report_files_removed": (
        "Verify discovery report files are removed after cleanup"
    ),
    "status_files_removed": (
        "Verify discovery status files are removed after cleanup"
    ),
    "log_files_removed": (
        "Verify log files are removed after cleanup"
    ),
    "log_files_preserved": (
        "Verify log files are preserved when cleanup_logs=false"
    ),
}

# =============================================================================
TEST_LOG_MSGS: Dict[str, str] = {
    # Input validation
    "input_config_ok": "discovery_config.yml present",
    "input_config_missing": "discovery_config.yml not found",
    "network_spec_ok": "network_spec.yml present",
    "network_spec_missing": "network_spec.yml not found",
    "credentials_present_ok": "Credentials file present",
    "credentials_missing": "Credentials file missing",

    # Output validation
    "pxe_mapping_ok": "PXE mapping file created successfully",
    "pxe_mapping_missing": "PXE mapping file not found",
    "pxe_mapping_columns_ok": (
        "All required columns present: {columns}"
    ),
    "pxe_mapping_columns_missing": (
        "Missing required columns: {missing}"
    ),
    "pxe_mapping_rows_ok": "{count} data rows found",
    "pxe_mapping_rows_empty": "PXE mapping file has no data rows",
    "discovery_report_ok": "Discovery report created",
    "discovery_report_missing": "Discovery report not found",
    "pxe_symlink_ok": "Symlink points to latest mapping file",
    "pxe_symlink_missing": "Symlink not found or broken",
    "output_dir_ok": "Output directory exists",
    "output_dir_missing": "Output directory not found",

    # PXE Mapping Validation (V007-V009, V014)
    "functional_groups_ok": "All functional groups are Omnia-supported",
    "functional_groups_unsupported": (
        "Unsupported functional groups found: {groups}"
    ),
    "ip_correlation_ok": "All rows have valid IP correlation",
    "ip_correlation_failed": "{count} rows have IP correlation issues",
    "parent_service_tag_ok": "PARENT_SERVICE_TAG validation passed",
    "parent_service_tag_skipped": "PARENT_SERVICE_TAG column not present - skipped",
    "parent_service_tag_failed": (
        "{count} rows have invalid PARENT_SERVICE_TAG references"
    ),
    "orchestrator_contract_ok": (
        "Orchestrator contract satisfied: {required} required, "
        "{optional} optional columns"
    ),
    "orchestrator_contract_failed": (
        "Missing required columns for Orchestrator: {missing}"
    ),
    "flexible_group_mapping_ok": (
        "Discovery flexible group mapping verified: exact fg_ identities preserved "
        "and invalid groups rejected with truthful evidence"
    ),
    "flexible_group_mapping_failed": (
        "Discovery flexible group mapping verification failed: {reason}"
    ),

    # IB Validation (V016-V021)
    "ib_conditional_ok": "All rows have consistent IB column population",
    "ib_conditional_failed": "{count} rows have IB conditional population issues",
    "ib_ipv4_format_ok": "All rows have valid IB_IPV4 format",
    "ib_ipv4_format_failed": "{count} rows have invalid IB_IPV4 format",
    "ib_ipv6_format_ok": "All rows have valid IB_IPV6 format",
    "ib_ipv6_format_failed": "{count} rows have invalid IB_IPV6 format",
    "ib_uniqueness_ok": "All IB IPs are unique",
    "ib_uniqueness_failed": (
        "{dup_count} duplicates, {col_count} collisions found"
    ),
    "all_columns_ok": "All {count} output contract columns present",
    "all_columns_failed": "Missing columns: {missing}",
    "bmc_mac_ok": "All {count} rows have non-empty BMC_MAC",
    "bmc_mac_failed": "{count} rows have empty BMC_MAC",
    "ib_skipped": "No IB subnet configured — skipping IB validation",

    # XNAME and Status (V022-V024)
    "xname_column_ok": "XNAME column present in PXE mapping header",
    "xname_column_missing": "XNAME column not found in PXE mapping header",
    "xname_unique_ok": "All {count} populated XNAME values are unique",
    "xname_duplicate_found": "{count} duplicate XNAME values found",
    "status_mechanism_ok": (
        "discovery_status.yml records discovery_mechanism: {mechanism}"
    ),
    "status_mechanism_missing": (
        "discovery_status.yml missing or does not contain discovery_mechanism"
    ),
    "status_mechanism_mismatch": (
        "discovery_status.yml has discovery_mechanism={actual}, "
        "expected {expected}"
    ),

    # Magellan Validation (V025-V036)
    "magellan_skipped": (
        "Magellan-only test — current mechanism: {mechanism}"
    ),
    "magellan_admin_inventory_ok": (
        "Expanded admin inventory has {count} valid rows"
    ),
    "magellan_admin_inventory_missing": (
        "Expanded admin inventory not found in output directory"
    ),
    "magellan_admin_inventory_empty": (
        "Expanded admin inventory has no data rows"
    ),
    "magellan_carryforward_ok": (
        "Carry-forward verified: {count} rows with inherited values"
    ),
    "magellan_carryforward_failed": (
        "Carry-forward broken: {count} rows have empty required fields"
    ),
    "magellan_expansion_ips_ok": (
        "All {count} entries have distinct IPs from their group range"
    ),
    "magellan_expansion_ips_failed": (
        "{count} entries have duplicate or out-of-range IPs"
    ),
    "magellan_expansion_slots_ok": (
        "All entries have valid slots per (ROW, RACK)"
    ),
    "magellan_expansion_slots_failed": (
        "{count} entries have invalid or duplicate slots"
    ),
    "magellan_expansion_slots_skipped": (
        "No location columns in dataset — slot validation skipped"
    ),
    "magellan_redfish_config_ok": (
        "bmc_redfish_config.csv parsed: {count} keys loaded"
    ),
    "magellan_redfish_config_missing": (
        "bmc_redfish_config.csv not found on target"
    ),
    "magellan_redfish_config_failed": (
        "bmc_redfish_config.csv missing required keys: {missing}"
    ),
    "magellan_service_tags_ok": (
        "All {count} servers have matching service tags"
    ),
    "magellan_service_tags_failed": (
        "{count} servers have mismatched or missing service tags"
    ),
    "magellan_mac_ok": (
        "All {count} servers have populated MAC addresses"
    ),
    "magellan_mac_failed": (
        "{count} servers have missing MAC addresses"
    ),
    "magellan_cred_no_leak_ok": (
        "No credentials found in {count} scanned files"
    ),
    "magellan_cred_no_leak_failed": (
        "Credentials found in output files: {files}"
    ),
    "magellan_cred_encrypted_ok": (
        "Credential file is encrypted after discovery run"
    ),
    "magellan_cred_encrypted_failed": (
        "Credential file is NOT encrypted after discovery run"
    ),
    "magellan_groups_ok": (
        "GROUP_NAME and FUNCTIONAL_GROUP_NAME match admin inventory for all {count} rows"
    ),
    "magellan_groups_failed": (
        "{count} rows have GROUP_NAME or FUNCTIONAL_GROUP_NAME not from admin inventory"
    ),
    "magellan_xname_location_ok": (
        "All {count} rows have XNAMEs derived from location data"
    ),
    "magellan_xname_location_failed": (
        "{count} rows have XNAMEs not matching location formula"
    ),
    "magellan_xname_location_skipped": (
        "No location columns in dataset — location XNAME verification skipped"
    ),

    # OME/OMRS Integration (V010-V013)
    "ome_groups_match_ok": (
        "All {count} PXE functional groups match the console static groups (OME/OMRS)"
    ),
    "ome_groups_mismatch": "PXE groups not in the console (OME/OMRS): {groups}",
    "ome_unassigned_ok": "{count} devices without static group assignment",
    "admin_mac_ok": "All {count} sampled rows have valid ADMIN_MAC",
    "admin_mac_failed": "{count} rows have ADMIN_MAC validation issues",
    "ib_nic_ok": "All {count} sampled rows have valid IB_NIC_NAME",
    "ib_nic_failed": "{count} rows have IB_NIC_NAME validation issues",
    "ome_skipped": "OME/OMRS console not configured - skipping console validation",

    # Dual-Stack Input Validation (V004-V007)
    "console_address_accepted_ok": (
        "Console address '{value}' accepted by L2 validator"
    ),
    "console_address_accepted_failed": (
        "Console address '{value}' was rejected by L2 validator: {errors}"
    ),
    "console_address_accepted_skipped": (
        "Console address acceptance — skipped (dual-stack lab not available)"
    ),
    "console_address_invalid_ok": (
        "Invalid address '{value}' correctly rejected: {errors}"
    ),
    "console_address_invalid_failed": (
        "Invalid address '{value}' was NOT rejected by validator"
    ),
    "dual_stack_ns_valid_ok": (
        "Dual-stack network_spec passes L1 schema and L2 semantic validation"
    ),
    "dual_stack_ns_valid_failed": (
        "Dual-stack network_spec validation failed: {errors}"
    ),
    "dual_stack_ns_ipv4_only_ok": (
        "IPv4-only network_spec passes validation (no IPv6 fields)"
    ),
    "prefix_length_invalid_ok": (
        "Invalid prefix length '{value}' correctly rejected: {errors}"
    ),
    "prefix_length_invalid_failed": (
        "Invalid prefix length '{value}' was NOT rejected by validator"
    ),
    "ipv6_fields_without_dual_stack_ok": (
        "IPv6 fields without dual-stack correctly rejected: {errors}"
    ),
    "ipv6_fields_without_dual_stack_failed": (
        "IPv6 fields without dual-stack were NOT rejected"
    ),

    # OMRS Console Address Forms TC-FVT-013 (V008-V010)
    "omrs_address_accepted_ok": (
        "OMRS console address '{value}' accepted by L2 validator"
    ),
    "omrs_address_accepted_failed": (
        "OMRS console address '{value}' was rejected by L2 validator: {errors}"
    ),
    "omrs_address_invalid_ok": (
        "Invalid OMRS address '{value}' correctly rejected: {errors}"
    ),
    "omrs_address_invalid_failed": (
        "Invalid OMRS address '{value}' was NOT rejected by validator"
    ),
    "omrs_ipv6_url_ok": (
        "OMRS IPv6 URL correctly bracketed: {url}"
    ),
    "omrs_ipv6_url_failed": (
        "OMRS IPv6 URL not bracketed correctly: {url}"
    ),

    # Magellan BMC_IPV6 TC-FVT-014 (V011-V012)
    "magellan_bmc_ipv6_empty_ok": (
        "Magellan row BMC_IPV6 is correctly empty for server '{service_tag}'"
    ),
    "magellan_bmc_ipv6_empty_failed": (
        "Magellan row BMC_IPV6 is NOT empty for server '{service_tag}': '{value}'"
    ),
    "magellan_header_layout_ok": (
        "PXE mapping header includes ADMIN_IPV6 and BMC_IPV6 in canonical order"
    ),
    "magellan_header_layout_failed": (
        "PXE mapping header missing ADMIN_IPV6 or BMC_IPV6: {headers}"
    ),

    # ADMIN_IPV6 derivation TC-FVT-005 (V013-V014)
    "admin_ipv6_derived_ok": (
        "ADMIN_IPV6 '{value}' derived correctly for server '{service_tag}'"
    ),
    "admin_ipv6_derived_failed": (
        "ADMIN_IPV6 derivation failed for server '{service_tag}': expected '{expected}', got '{value}'"
    ),
    "admin_ipv6_collision_cleared_ok": (
        "ADMIN_IPV6 collision correctly cleared for server '{service_tag}'"
    ),
    "admin_ipv6_collision_not_cleared": (
        "ADMIN_IPV6 collision NOT cleared for server '{service_tag}': '{value}'"
    ),
    "admin_ipv6_ipv4_only_empty_ok": (
        "ADMIN_IPV6 correctly empty in ipv4-only mode for server '{service_tag}'"
    ),

    # BMC_IPV6 from OME TC-FVT-007 (V015-V016)
    "bmc_ipv6_extracted_ok": (
        "BMC_IPV6 '{value}' extracted for server '{service_tag}'"
    ),
    "bmc_ipv6_invalid_rejected_ok": (
        "Invalid BMC_IPV6 '{value}' correctly rejected"
    ),
    "bmc_ipv6_invalid_not_rejected": (
        "Invalid BMC_IPV6 '{value}' was NOT rejected"
    ),

    # Discovery report TC-FVT-006 (V017-V018)
    "report_ipv6_columns_ok": (
        "Discovery report includes ADMIN_IPV6, BMC_IPV6 and ADMIN_IPV6_STATUS columns"
    ),
    "report_ipv6_columns_missing": (
        "Discovery report missing IPv6 columns: {headers}"
    ),
    "report_status_ok": (
        "ADMIN_IPV6_STATUS '{status}' correct for server '{service_tag}'"
    ),
    "report_status_failed": (
        "ADMIN_IPV6_STATUS wrong for server '{service_tag}': expected '{expected}', got '{status}'"
    ),

    # IPv4-only output & field names TC-FVT-008 (V019-V022)
    "csv_column_admin_ipv4_ok": (
        "PXE mapping header uses canonical ADMIN_IPV4 column name"
    ),
    "csv_column_bmc_ipv4_ok": (
        "PXE mapping header uses canonical BMC_IPV4 column name"
    ),
    "csv_column_legacy_absent": (
        "PXE mapping header does not contain legacy column '{column}'"
    ),
    "deprecated_alias_warning_ok": (
        "Deprecated alias '{alias}' accepted with deprecation warning"
    ),
    "alias_conflict_detected_ok": (
        "Conflict between '{canonical}' and '{alias}' correctly detected"
    ),
    "network_alias_resolved_ok": (
        "Network spec alias '{alias}' resolved to canonical '{canonical}'"
    ),

    # Deploy
    "playbook_success": (
        "Playbook completed (rc=0, duration={duration:.1f}s)"
    ),
    "playbook_failed": (
        "Playbook failed (rc={rc}, duration={duration:.1f}s)"
    ),

    # Clone
    "clone_ok": "Repository cloned and synced",
    "clone_failed": "Repository clone check failed",

    # Cleanup
    "output_dir_removed_ok": "Output directory cleaned successfully",
    "output_dir_not_empty": "Output directory not empty after cleanup",
    "credentials_removed_ok": "Credentials file removed successfully",
    "credentials_not_removed": "Credentials file still exists after cleanup",
    "credentials_preserved_ok": "Credentials file preserved as expected",
    "credentials_not_preserved": "Credentials file was removed when it should have been preserved",
    "pxe_mapping_files_removed_ok": "PXE mapping files removed successfully",
    "pxe_mapping_files_not_removed": "PXE mapping files still exist after cleanup",
    "discovery_report_files_removed_ok": "Discovery report files removed successfully",
    "discovery_report_files_not_removed": "Discovery report files still exist after cleanup",
    "status_files_removed_ok": "Discovery status files removed successfully",
    "status_files_not_removed": "Discovery status files still exist after cleanup",
    "log_files_removed_ok": "Log files removed successfully",
    "log_files_not_removed": "Log files still exist after cleanup",
    "log_files_preserved_ok": "Log files preserved as expected",
    "log_files_not_preserved": "Log files were removed when they should have been preserved",
}

# =============================================================================
_BORDER = "\u2550" * 74

TEST_ASSERT_MSGS: Dict[str, str] = {
    "playbook_failed": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 PLAYBOOK EXECUTION FAILED\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 Playbook: {playbook}\n"
        "\u2551 Exit code: {rc}\n"
        "\u2551 Duration: {duration:.1f}s\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Check the playbook output above\n"
        "\u2551   2. Verify discovery_config.yml settings\n"
        "\u2551   3. Run with increased verbosity: -vvv\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "input_config_missing": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 INPUT CONFIGURATION MISSING\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 File: discovery_config.yml\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Copy template: src/discovery/input/discovery_config.yml\n"
        "\u2551   2. Edit with your OME or OMRS IP and settings\n"
        "\u2551   3. Place in /opt/omnia/discovery/input/<project>/\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "network_spec_missing": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 NETWORK SPECIFICATION MISSING\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 File: network_spec.yml\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Copy template: src/discovery/input/network_spec.yml\n"
        "\u2551   2. Edit with your network topology\n"
        "\u2551   3. Place in /opt/omnia/discovery/input/<project>/\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "pxe_mapping_missing": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 PXE MAPPING FILE NOT CREATED\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 Expected: bmc_pxe_mapping_file_<timestamp>.csv\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Check discovery playbook ran successfully\n"
        "\u2551   2. Verify OME/OMRS connectivity and credentials\n"
        "\u2551   3. Re-run: ansible-playbook discovery.yml\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),
}
