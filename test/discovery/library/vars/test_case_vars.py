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
Discovery — Test Case Registry

Central registry mapping every test to its TC ID and title.
Test files reference ``TEST_CASES["key"]`` to get a consistent
test-case identifier and display name.

Usage in test files::

    from library.vars.test_case_vars import TEST_CASES as TC

    tc = TC["deploy_precheck"]
    tl = TestLogger(tc["title"], tc["id"])
"""

from typing import Dict

TEST_CASES: Dict[str, Dict[str, str]] = {
    # ── Precheck ───────────────────────────────────────────────────────────
    "deploy_precheck": {
        "id": "DISCOVERY_FVT_PRECHECK_E001",
        "title": "Deploy discovery.yml --tags precheck",
    },

    # ── Validate ───────────────────────────────────────────────────────────
    "deploy_validate": {
        "id": "DISCOVERY_FVT_VALIDATE_E001",
        "title": "Deploy discovery.yml --tags validate",
    },
    "input_config_exists": {
        "id": "DISCOVERY_FVT_VALIDATE_V001",
        "title": "Verify discovery_config.yml exists on target",
    },
    "network_spec_exists": {
        "id": "DISCOVERY_FVT_VALIDATE_V002",
        "title": "Verify network_spec.yml exists on target",
    },
    "credentials_present": {
        "id": "DISCOVERY_FVT_VALIDATE_V003",
        "title": "Verify credentials file present on target",
    },

    # ── Validate — Dual-Stack Input Validation (V004-V007) ────────────────
    "console_address_accepted": {
        "id": "DISCOVERY_FVT_VALIDATE_V004",
        "title": "Verify console address accepts hostname, IPv4 and IPv6",
    },
    "console_address_invalid_rejected": {
        "id": "DISCOVERY_FVT_VALIDATE_V005",
        "title": "Verify invalid console address rejected before connection",
    },
    "dual_stack_network_spec_valid": {
        "id": "DISCOVERY_FVT_VALIDATE_V006",
        "title": "Verify dual-stack network_spec.yml passes validation",
    },
    "invalid_prefix_length_rejected": {
        "id": "DISCOVERY_FVT_VALIDATE_V007",
        "title": "Verify invalid IPv6 prefix length rejected by validation",
    },

    # ── Validate — OMRS Console Address Forms TC-FVT-013 (V008) ───────────
    "omrs_console_address_accepted": {
        "id": "DISCOVERY_FVT_VALIDATE_V008",
        "title": "Verify OMRS console address accepts hostname, IPv4 and IPv6",
    },
    "omrs_console_address_invalid_rejected": {
        "id": "DISCOVERY_FVT_VALIDATE_V009",
        "title": "Verify invalid OMRS console address rejected before connection",
    },
    "omrs_ipv6_url_bracketed": {
        "id": "DISCOVERY_FVT_VALIDATE_V010",
        "title": "Verify OMRS IPv6 URL uses brackets with /api/v1 prefix",
    },

    # ── Validate — Magellan BMC_IPV6 TC-FVT-014 (V011-V012) ──────────────
    "magellan_bmc_ipv6_empty": {
        "id": "DISCOVERY_FVT_VALIDATE_V011",
        "title": "Verify Magellan leaves BMC_IPV6 empty for every row",
    },
    "magellan_canonical_header_layout": {
        "id": "DISCOVERY_FVT_VALIDATE_V012",
        "title": "Verify PXE mapping header includes ADMIN_IPV6 and BMC_IPV6",
    },

    # ── Validate — ADMIN_IPV6 derivation TC-FVT-005 (V013-V014) ───────────
    "admin_ipv6_derivation_dual_stack": {
        "id": "DISCOVERY_FVT_VALIDATE_V013",
        "title": "Verify ADMIN_IPV6 derived correctly in dual-stack mode",
    },
    "admin_ipv6_collision_detection": {
        "id": "DISCOVERY_FVT_VALIDATE_V014",
        "title": "Verify ADMIN_IPV6 collision detection clears duplicates",
    },

    # ── Validate — BMC_IPV6 from OME TC-FVT-007 (V015-V016) ────────────
    "ome_bmc_ipv6_extraction": {
        "id": "DISCOVERY_FVT_VALIDATE_V015",
        "title": "Verify BMC_IPV6 extracted from OME management entries",
    },
    "bmc_ipv6_validation_rules": {
        "id": "DISCOVERY_FVT_VALIDATE_V016",
        "title": "Verify BMC_IPV6 rejects link-local/loopback/multicast",
    },

    # ── Validate — Discovery report TC-FVT-006 (V017-V018) ─────────────
    "discovery_report_ipv6_columns": {
        "id": "DISCOVERY_FVT_VALIDATE_V017",
        "title": "Verify discovery report includes ADMIN_IPV6 and BMC_IPV6 columns",
    },
    "discovery_report_derivation_status": {
        "id": "DISCOVERY_FVT_VALIDATE_V018",
        "title": "Verify discovery report shows correct ADMIN_IPV6_STATUS per node",
    },

    # ── Validate — IPv4-only output & field names TC-FVT-008 (V019-V022) ──
    "csv_column_rename_ipv4": {
        "id": "DISCOVERY_FVT_VALIDATE_V019",
        "title": "Verify PXE mapping uses ADMIN_IPV4/BMC_IPV4 column names",
    },
    "deprecated_ome_ip_alias_accepted": {
        "id": "DISCOVERY_FVT_VALIDATE_V020",
        "title": "Verify deprecated ome_ip accepted with deprecation warning",
    },
    "alias_conflict_detection": {
        "id": "DISCOVERY_FVT_VALIDATE_V021",
        "title": "Verify ome_host/ome_ip conflict detected when values differ",
    },
    "network_spec_ipv4_alias": {
        "id": "DISCOVERY_FVT_VALIDATE_V022",
        "title": "Verify primary_oim_admin_ipv4 alias resolves from primary_oim_admin_ip",
    },

    # ── Credentials ────────────────────────────────────────────────────────
    "deploy_credentials": {
        "id": "DISCOVERY_FVT_CREDENTIALS_E001",
        "title": "Deploy discovery.yml --tags credentials",
    },

    # ── Execute ─────────────────────────────────────────────────────────────
    "deploy_execute": {
        "id": "DISCOVERY_FVT_EXECUTE_E001",
        "title": "Deploy discovery.yml --tags execute (OME discovery)",
    },
    "output_dir_exists": {
        "id": "DISCOVERY_FVT_EXECUTE_V001",
        "title": "Verify output directory exists",
    },
    "pxe_mapping_created": {
        "id": "DISCOVERY_FVT_EXECUTE_V002",
        "title": "Verify PXE mapping CSV created",
    },
    "pxe_mapping_columns": {
        "id": "DISCOVERY_FVT_EXECUTE_V003",
        "title": "Verify PXE mapping CSV has required columns",
    },
    "pxe_mapping_has_rows": {
        "id": "DISCOVERY_FVT_EXECUTE_V004",
        "title": "Verify PXE mapping CSV has data rows",
    },
    "pxe_mapping_symlink": {
        "id": "DISCOVERY_FVT_EXECUTE_V005",
        "title": "Verify PXE mapping symlink points to latest",
    },
    "discovery_report_created": {
        "id": "DISCOVERY_FVT_EXECUTE_V006",
        "title": "Verify discovery report CSV created",
    },

    # ── Execute — PXE Mapping Validation (V007-V009, V014) ──────────────────
    "functional_groups_supported": {
        "id": "DISCOVERY_FVT_EXECUTE_V007",
        "title": "Verify all functional groups follow Omnia 2.3 pattern",
    },
    "ip_correlation": {
        "id": "DISCOVERY_FVT_EXECUTE_V008",
        "title": "Verify ADMIN_IP/IB_IPV4 correlation with BMC_IP",
    },
    "parent_service_tag": {
        "id": "DISCOVERY_FVT_EXECUTE_V009",
        "title": "Verify PARENT_SERVICE_TAG references (optional - validate if present)",
    },

    # ── Execute — OME Integration Validation (V010-V013) ────────────────────
    "ome_static_groups_match": {
        "id": "DISCOVERY_FVT_EXECUTE_V010",
        "title": "Verify OME/OMRS static groups match PXE mapping functional groups",
    },
    "ome_unassigned_devices": {
        "id": "DISCOVERY_FVT_EXECUTE_V011",
        "title": "Verify OME/OMRS devices without static group assignment",
    },
    "admin_mac_validation": {
        "id": "DISCOVERY_FVT_EXECUTE_V012",
        "title": "Verify ADMIN_MAC matches OME/OMRS first active non-iDRAC NIC",
    },
    "ib_nic_name_validation": {
        "id": "DISCOVERY_FVT_EXECUTE_V013",
        "title": "Verify IB_NIC_NAME matches OME/OMRS first active InfiniBand NIC",
    },

    # ── Execute — Contract Tests (V014) ─────────────────────────────────────
    "pxe_mapping_orchestrator_contract": {
        "id": "DISCOVERY_FVT_EXECUTE_V014",
        "title": "Verify PXE mapping CSV format for Orchestrator compatibility",
    },

    # ── Execute — IB Validation (V016-V021) ─────────────────────────────────
    "ib_conditional_population": {
        "id": "DISCOVERY_FVT_EXECUTE_V016",
        "title": "Verify IB columns populated consistently with IB_NIC_NAME",
    },
    "ib_ipv4_format": {
        "id": "DISCOVERY_FVT_EXECUTE_V017",
        "title": "Verify IB_IPV4 values are valid IPv4 addresses",
    },
    "ib_ipv6_format": {
        "id": "DISCOVERY_FVT_EXECUTE_V018",
        "title": "Verify IB_IPV6 values are valid IPv6 addresses",
    },
    "ib_ip_uniqueness": {
        "id": "DISCOVERY_FVT_EXECUTE_V019",
        "title": "Verify IB IP addresses are unique across PXE mapping",
    },
    "pxe_mapping_all_columns": {
        "id": "DISCOVERY_FVT_EXECUTE_V020",
        "title": "Verify all 13 output contract columns present in PXE mapping",
    },
    "bmc_mac_populated": {
        "id": "DISCOVERY_FVT_EXECUTE_V021",
        "title": "Verify BMC_MAC populated for every row",
    },

    # ── Execute — XNAME and Status Validation (V022-V024) ───────────────────
    "xname_column_present": {
        "id": "DISCOVERY_FVT_EXECUTE_V022",
        "title": "Verify XNAME column present in PXE mapping header",
    },
    "xname_values_unique": {
        "id": "DISCOVERY_FVT_EXECUTE_V023",
        "title": "Verify populated XNAME values are unique",
    },
    "discovery_status_mechanism": {
        "id": "DISCOVERY_FVT_EXECUTE_V024",
        "title": "Verify discovery_status.yml records discovery_mechanism",
    },

    # ── Execute — Magellan Validation (V025-V036) ───────────────────────────
    "magellan_admin_inventory_validated": {
        "id": "DISCOVERY_FVT_EXECUTE_V025",
        "title": "Verify expanded admin inventory written with valid rows",
    },
    "magellan_admin_inventory_carryforward": {
        "id": "DISCOVERY_FVT_EXECUTE_V026",
        "title": "Verify blank cells carry forward from previous row",
    },
    "magellan_inventory_expansion_ips": {
        "id": "DISCOVERY_FVT_EXECUTE_V027",
        "title": "Verify each entry receives a distinct IP from range",
    },
    "magellan_inventory_expansion_slots": {
        "id": "DISCOVERY_FVT_EXECUTE_V028",
        "title": "Verify slots assigned per (ROW, RACK)",
    },
    "magellan_redfish_config_loaded": {
        "id": "DISCOVERY_FVT_EXECUTE_V029",
        "title": "Verify bmc_redfish_config.csv parsed with all required keys",
    },
    "magellan_idrac_collection_service_tags": {
        "id": "DISCOVERY_FVT_EXECUTE_V030",
        "title": "Verify each server appears with correct service tag",
    },
    "magellan_idrac_collection_mac_addresses": {
        "id": "DISCOVERY_FVT_EXECUTE_V031",
        "title": "Verify MAC addresses populated for discovered servers",
    },
    "magellan_credential_no_leak": {
        "id": "DISCOVERY_FVT_EXECUTE_V032",
        "title": "Verify no credentials in logs, status or output files",
    },
    "magellan_credential_re_encrypted": {
        "id": "DISCOVERY_FVT_EXECUTE_V033",
        "title": "Verify credential file encrypted after discovery run",
    },
    "magellan_group_from_inventory": {
        "id": "DISCOVERY_FVT_EXECUTE_V034",
        "title": "Verify GROUP_NAME and FUNCTIONAL_GROUP_NAME from admin inventory",
    },
    "magellan_xname_location_based": {
        "id": "DISCOVERY_FVT_EXECUTE_V035",
        "title": "Verify XNAMEs derived from ROW/RACK/USLOT location data",
    },
    "magellan_status_mechanism": {
        "id": "DISCOVERY_FVT_EXECUTE_V036",
        "title": "Verify discovery_status.yml records discovery_mechanism magellan",
    },

    # ── Cleanup ────────────────────────────────────────────────────────────
    "deploy_cleanup": {
        "id": "DISCOVERY_FVT_CLEANUP_E001",
        "title": "Deploy discovery.yml --tags cleanup (full cleanup)",
    },
    "deploy_cleanup_preserve_credentials": {
        "id": "DISCOVERY_FVT_CLEANUP_E002",
        "title": "Deploy discovery.yml --tags cleanup -e cleanup_credentials=false",
    },
    "deploy_cleanup_preserve_logs": {
        "id": "DISCOVERY_FVT_CLEANUP_E003",
        "title": "Deploy discovery.yml --tags cleanup -e cleanup_logs=false (preserve logs)",
    },
    "deploy_cleanup_idempotent": {
        "id": "DISCOVERY_FVT_CLEANUP_E004",
        "title": "Deploy discovery.yml --tags cleanup (idempotency test)",
    },
    "output_dir_removed": {
        "id": "DISCOVERY_FVT_CLEANUP_V001",
        "title": "Verify output directory is empty after cleanup",
    },
    "credentials_removed": {
        "id": "DISCOVERY_FVT_CLEANUP_V002",
        "title": "Verify credentials file is removed after cleanup",
    },
    "credentials_preserved": {
        "id": "DISCOVERY_FVT_CLEANUP_V003",
        "title": "Verify credentials file is preserved when cleanup_credentials=false",
    },
    "pxe_mapping_files_removed": {
        "id": "DISCOVERY_FVT_CLEANUP_V004",
        "title": "Verify PXE mapping files are removed after cleanup",
    },
    "discovery_report_files_removed": {
        "id": "DISCOVERY_FVT_CLEANUP_V005",
        "title": "Verify discovery report files are removed after cleanup",
    },
    "status_files_removed": {
        "id": "DISCOVERY_FVT_CLEANUP_V006",
        "title": "Verify discovery status files are removed after cleanup",
    },
    "log_files_removed": {
        "id": "DISCOVERY_FVT_CLEANUP_V007",
        "title": "Verify log files are removed after cleanup",
    },
    "log_files_preserved": {
        "id": "DISCOVERY_FVT_CLEANUP_V008",
        "title": "Verify log files are preserved when cleanup_logs=false",
    },

    # ── NFT (see TEST_ORDER_BLOCKS for the execution order) ────────────────
    "precheck_performance": {
        "id": "DISCOVERY_NFT_001",
        "title": "Measure Discovery precheck duration",
    },
    "execute_performance": {
        "id": "DISCOVERY_NFT_002",
        "title": "Measure Discovery execute duration",
    },
    "cleanup_performance": {
        "id": "DISCOVERY_NFT_003",
        "title": "Measure Discovery cleanup duration",
    },
    "precheck_idempotent": {
        "id": "DISCOVERY_NFT_004",
        "title": "Verify Discovery precheck idempotency",
    },
    "cleanup_idempotent": {
        "id": "DISCOVERY_NFT_005",
        "title": "Verify Discovery cleanup idempotency",
    },
    "execute_idempotent": {
        "id": "DISCOVERY_NFT_006",
        "title": "Verify Discovery execute idempotency",
    },
    "invalid_input_before_connection": {
        "id": "DISCOVERY_NFT_007",
        "title": "Verify invalid console address fails before any connection",
    },
    "unreachable_console_publishes_nothing": {
        "id": "DISCOVERY_NFT_008",
        "title": "Verify unreachable console fails and publishes nothing",
    },
    "failed_page_no_partial_inventory": {
        "id": "DISCOVERY_NFT_009",
        "title": "Verify failed inventory page returns no partial inventory",
    },
    "inventory_failure_keeps_link": {
        "id": "DISCOVERY_NFT_010",
        "title": "Verify inventory failure keeps the canonical mapping link",
    },
    "report_failure_keeps_link": {
        "id": "DISCOVERY_NFT_011",
        "title": "Verify report write failure keeps the canonical mapping link",
    },
    "link_update_failure_status": {
        "id": "DISCOVERY_NFT_012",
        "title": "Verify link update failure writes a failed status",
    },
    "no_credentials_exposed": {
        "id": "DISCOVERY_NFT_013",
        "title": "Verify no credential appears in messages, logs, status or outputs",
    },
    "failed_credential_flow_protects_file": {
        "id": "DISCOVERY_NFT_014",
        "title": "Verify failed credential flow keeps the credential file protected",
    },
    "successful_credential_flow_protects_file": {
        "id": "DISCOVERY_NFT_015",
        "title": "Verify successful credential flow keeps the credential file protected",
    },
    "pipeline_names_console": {
        "id": "DISCOVERY_NFT_016",
        "title": "Verify pipeline task names use the selected console label",
    },
    "failure_names_console": {
        "id": "DISCOVERY_NFT_017",
        "title": "Verify failures name only the selected console",
    },
    "status_records_console": {
        "id": "DISCOVERY_NFT_018",
        "title": "Verify status records the selected console",
    },
    "inventory_logs_name_console": {
        "id": "DISCOVERY_NFT_019",
        "title": "Verify inventory log lines name the selected console",
    },
    "compat_surface_unchanged": {
        "id": "DISCOVERY_NFT_020",
        "title": "Verify previous-release surface is unchanged",
    },
    "deploy_full_playbook": {
        "id": "DISCOVERY_FVT_FULL_PLAYBOOK_E001",
        "title": "Deploy discovery (complete playbook, no tags)",
    },

    # ── Flexible Group Mapping Compatibility (ER-ORCH-009 / AC-009) ────────
    "discovery_flexible_group_mapping": {
        "id": "DISCOVERY_FVT_EXECUTE_V037",
        "title": "Verify flexible functional group mapping compatibility",
    },
    "discovery_flexible_group_identity_emission": {
        "id": "DISCOVERY_FVT_EXECUTE_V038",
        "title": "Verify exact fg_ identity emission and preservation",
    },
    "discovery_flexible_group_rejection_evidence": {
        "id": "DISCOVERY_FVT_EXECUTE_V039",
        "title": "Verify invalid flexible groups are rejected with truthful evidence",
    },
    "discovery_flexible_mapping_file_permissions": {
        "id": "DISCOVERY_FVT_EXECUTE_V040",
        "title": "Verify flexible group mapping headers and 0640 file permissions",
    },
}


# =====================================================================
# Pytest execution order blocks
# =====================================================================
# Every test's @pytest.mark.order value lies inside its suite's block:
#
#   block start = lifecycle base + suite slot * ORDER_BLOCK_SIZE
#   order       = block start + position in suite (1..99)
#
# Lifecycle bases are 10000 apart, so values are unique across lifecycles.
# "root" holds the lifecycle execution case at the block start itself. Add a
# test by taking the next free number in its suite block; add a suite by
# appending a new block. Never reuse an order value.
#
# Exceptions: the cleanup lifecycle interleaves each cleanup variant with the
# checks that follow it, so its tests share the root block in that sequence.
# The NFT "lifecycle" block follows the lifecycle phase each contract
# exercises (precheck, execute, cleanup); the "mechanism" block holds the
# fault-injection contracts of the console mechanisms, which run on localhost.
ORDER_BLOCK_SIZE = 100

TEST_ORDER_BLOCKS: Dict[str, Dict[str, int]] = {
    "precheck": {
        "root": 10000,
    },
    "validate": {
        "root": 20000,
        "status": 20100,
        "dual_stack": 20200,
    },
    "credentials": {
        "root": 30000,
    },
    "execute": {
        "root": 40000,
        "output": 40100,
        "ome_omrs": 40200,
        "magellan": 40300,
    },
    "cleanup": {
        "root": 60000,
    },
    "nft": {
        "lifecycle": 70000,
        "mechanism": 70100,
    },
}
