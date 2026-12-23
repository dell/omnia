# Discovery — FVT Test Case Registry

> Every FVT test case of the discovery domain, generated from `library/vars/test_case_vars.py`.
> [README.md](README.md) holds the validation and pass criteria of each case.

## Test Case ID Convention

IDs use `DISCOVERY_FVT_<PHASE>_<TYPE><SEQ>`:

| Segment | Meaning | Values or example |
|---|---|---|
| `DISCOVERY` | Discovery domain | Fixed domain code |
| `FVT` | Functional Verification Test level | Fixed test-level code |
| `PHASE` | Lifecycle phase | `PRECHECK`, `VALIDATE`, `CREDENTIALS`, `EXECUTE`, `CLEANUP`, `FULL_PLAYBOOK` |
| `TYPE` | Whether the case changes or inspects state | `E` runs a playbook; `V` verifies postconditions |
| `SEQ` | Stable sequence appended to the type | Three digits, starting at `001` |

NFT IDs use `DISCOVERY_NFT_<NUMBER>` (see [../nft/README.md](../nft/README.md)) and unit-test IDs use `DISC_UT_<NUMBER>` (see [../ut/README.md](../ut/README.md)). A number is never reused, and the order of a test (`@pytest.mark.order`) lies in its lifecycle and suite block, as described in [README.md](README.md).

The earlier `TC_PC_`, `TC_VL_`, `TC_CR_`, `TC_EX_`, `TC_DS_` and `TC_CL_` IDs no longer exist.

---

## Precheck (`fvt/precheck/`)

| Order | TC ID | Test Function | Suite | Marker | Description |
|---:|---|---|---|---|---|
| 10000 | `DISCOVERY_FVT_PRECHECK_E001` | `test_deploy_precheck` | — | deploy, sanity | Deploy discovery.yml --tags precheck |

---

## Validate (`fvt/validate/`)

| Order | TC ID | Test Function | Suite | Marker | Description |
|---:|---|---|---|---|---|
| 20000 | `DISCOVERY_FVT_VALIDATE_E001` | `test_deploy_validate` | — | deploy, sanity | Deploy discovery.yml --tags validate |
| 20101 | `DISCOVERY_FVT_VALIDATE_V001` | `test_input_config_exists` | `status` | sanity | Verify discovery_config.yml exists on target |
| 20102 | `DISCOVERY_FVT_VALIDATE_V002` | `test_network_spec_exists` | `status` | sanity | Verify network_spec.yml exists on target |
| 20103 | `DISCOVERY_FVT_VALIDATE_V003` | `test_credentials_present` | `status` | sanity | Verify credentials file present on target |
| 20201 | `DISCOVERY_FVT_VALIDATE_V004` | `test_console_ipv4_accepted` | `dual_stack` | functional | Verify IPv4 address accepted as console address |
| 20202 | `DISCOVERY_FVT_VALIDATE_V004` | `test_console_hostname_accepted` | `dual_stack` | functional | Verify hostname accepted as console address |
| 20203 | `DISCOVERY_FVT_VALIDATE_V004` | `test_console_ipv6_ula_accepted` | `dual_stack` | functional | Verify ULA IPv6 accepted as console address |
| 20204 | `DISCOVERY_FVT_VALIDATE_V004` | `test_console_ipv6_global_accepted` | `dual_stack` | functional | Verify global unicast IPv6 accepted as console address |
| 20205 | `DISCOVERY_FVT_VALIDATE_V005` | `test_console_link_local_rejected` | `dual_stack` | functional | Verify link-local IPv6 rejected before connection |
| 20206 | `DISCOVERY_FVT_VALIDATE_V005` | `test_console_loopback_ipv4_rejected` | `dual_stack` | functional | Verify loopback IPv4 rejected before connection |
| 20207 | `DISCOVERY_FVT_VALIDATE_V005` | `test_console_loopback_ipv6_rejected` | `dual_stack` | functional | Verify loopback IPv6 rejected before connection |
| 20208 | `DISCOVERY_FVT_VALIDATE_V005` | `test_console_multicast_rejected` | `dual_stack` | functional | Verify multicast IPv6 rejected before connection |
| 20209 | `DISCOVERY_FVT_VALIDATE_V005` | `test_console_invalid_string_rejected` | `dual_stack` | functional | Verify invalid string rejected before connection |
| 20210 | `DISCOVERY_FVT_VALIDATE_V006` | `test_ipv4_only_network_spec_passes` | `dual_stack` | functional | Verify IPv4-only network_spec passes validation |
| 20211 | `DISCOVERY_FVT_VALIDATE_V006` | `test_dual_stack_network_spec_passes` | `dual_stack` | functional | Verify dual-stack network_spec passes validation |
| 20212 | `DISCOVERY_FVT_VALIDATE_V006` | `test_ipv6_fields_without_dual_stack_rejected` | `dual_stack` | functional | Verify IPv6 fields without dual-stack rejected |
| 20213 | `DISCOVERY_FVT_VALIDATE_V007` | `test_prefix_length_48_rejected` | `dual_stack` | functional | Verify invalid IPv6 prefix length rejected |
| 20214 | `DISCOVERY_FVT_VALIDATE_V007` | `test_oim_ipv6_outside_prefix_rejected` | `dual_stack` | functional | Verify OIM IPv6 outside prefix rejected |
| 20215 | `DISCOVERY_FVT_VALIDATE_V008` | `test_omrs_console_ipv4_accepted` | `dual_stack` | functional | Verify l2 validator accepts IPv4 as OMRS console address |
| 20216 | `DISCOVERY_FVT_VALIDATE_V008` | `test_omrs_console_hostname_accepted` | `dual_stack` | functional | Verify l2 validator accepts hostname as OMRS console address |
| 20217 | `DISCOVERY_FVT_VALIDATE_V008` | `test_omrs_console_ipv6_ula_accepted` | `dual_stack` | functional | Verify l2 validator accepts ULA IPv6 as OMRS console address |
| 20218 | `DISCOVERY_FVT_VALIDATE_V008` | `test_omrs_console_ipv6_global_accepted` | `dual_stack` | functional | Verify l2 validator accepts global unicast IPv6 as OMRS console address |
| 20219 | `DISCOVERY_FVT_VALIDATE_V009` | `test_omrs_console_link_local_rejected` | `dual_stack` | functional | Verify l2 validator rejects link-local IPv6 for OMRS before connection |
| 20220 | `DISCOVERY_FVT_VALIDATE_V009` | `test_omrs_console_loopback_ipv4_rejected` | `dual_stack` | functional | Verify l2 validator rejects loopback IPv4 for OMRS before connection |
| 20221 | `DISCOVERY_FVT_VALIDATE_V009` | `test_omrs_console_loopback_ipv6_rejected` | `dual_stack` | functional | Verify l2 validator rejects loopback IPv6 for OMRS before connection |
| 20222 | `DISCOVERY_FVT_VALIDATE_V009` | `test_omrs_console_multicast_rejected` | `dual_stack` | functional | Verify l2 validator rejects multicast IPv6 for OMRS before connection |
| 20223 | `DISCOVERY_FVT_VALIDATE_V009` | `test_omrs_console_invalid_string_rejected` | `dual_stack` | functional | Verify l2 validator rejects invalid string for OMRS before connection |
| 20224 | `DISCOVERY_FVT_VALIDATE_V010` | `test_omrs_ipv6_url_brackets` | `dual_stack` | functional | Verify oMRS IPv6 URL uses brackets with /api/v1 prefix |
| 20225 | `DISCOVERY_FVT_VALIDATE_V010` | `test_omrs_ipv4_url_no_brackets` | `dual_stack` | functional | Verify oMRS IPv4 URL has no brackets with /api/v1 prefix |
| 20226 | `DISCOVERY_FVT_VALIDATE_V010` | `test_omrs_hostname_url_no_brackets` | `dual_stack` | functional | Verify oMRS hostname URL has no brackets with /api/v1 prefix |
| 20227 | `DISCOVERY_FVT_VALIDATE_V011` | `test_idrac_bmc_ipv6` | `dual_stack` | functional | Verify iDRAC BMC_IPV6, ADMIN_IPV6 and IB_IPV6 follow admin_addr_mode (empty in ipv4-only; global/ULA and BMC_IPV6-derived in dual-stack) |
| 20230 | `DISCOVERY_FVT_VALIDATE_V012` | `test_canonical_header_has_ipv6_columns` | `dual_stack` | functional | Verify pXE mapping header includes ADMIN_IPV6 and BMC_IPV6 |
| 20231 | `DISCOVERY_FVT_VALIDATE_V012` | `test_canonical_header_column_order` | `dual_stack` | functional | Verify columns in order: IB_IPV6, ADMIN_IPV6, BMC_IPV6, XNAME |
| 20232 | `DISCOVERY_FVT_VALIDATE_V012` | `test_canonical_header_total_count` | `dual_stack` | functional | Verify header has exactly 15 columns (canonical + XNAME) |
| 20233 | `DISCOVERY_FVT_VALIDATE_V019` | `test_canonical_header_column_names` | `dual_stack` | functional | Verify Discovery canonical PXE header uses ADMIN_IPV4/BMC_IPV4 and legacy ADMIN_IP/BMC_IP are absent |
| 20234 | `DISCOVERY_FVT_VALIDATE_V020` | `test_deprecated_alias_accepted` | `dual_stack` | functional | Verify deprecated ome_ip accepted with deprecation warning |
| 20235 | `DISCOVERY_FVT_VALIDATE_V021` | `test_alias_conflict_detection` | `dual_stack` | functional | Verify ome_host/ome_ip conflict detected when values differ |

---

## Credentials (`fvt/credentials/`)

| Order | TC ID | Test Function | Suite | Marker | Description |
|---:|---|---|---|---|---|
| 30000 | `DISCOVERY_FVT_CREDENTIALS_E001` | `test_deploy_credentials` | — | deploy, sanity | Deploy discovery.yml --tags credentials |

---

## Execute (`fvt/execute/`)

| Order | TC ID | Test Function | Suite | Marker | Description |
|---:|---|---|---|---|---|
| 40000 | `DISCOVERY_FVT_EXECUTE_E001` | `test_deploy_execute` | — | deploy, sanity | Deploy discovery.yml --tags execute (OME discovery) |
| 40101 | `DISCOVERY_FVT_EXECUTE_V001` | `test_output_dir_exists` | `output` | sanity | Verify output directory exists |
| 40102 | `DISCOVERY_FVT_EXECUTE_V002` | `test_pxe_mapping_created` | `output` | sanity | Verify PXE mapping CSV created |
| 40103 | `DISCOVERY_FVT_EXECUTE_V003` | `test_pxe_mapping_columns` | `output` | functional | Verify PXE mapping CSV has required columns |
| 40104 | `DISCOVERY_FVT_EXECUTE_V004` | `test_pxe_mapping_has_rows` | `output` | functional | Verify PXE mapping CSV has data rows |
| 40105 | `DISCOVERY_FVT_EXECUTE_V005` | `test_pxe_mapping_symlink` | `output` | sanity | Verify PXE mapping symlink points to latest |
| 40106 | `DISCOVERY_FVT_EXECUTE_V006` | `test_discovery_report_created` | `output` | functional | Verify discovery report CSV created |
| 40107 | `DISCOVERY_FVT_EXECUTE_V022` | `test_xname_column_present` | `output` | functional | Verify XNAME column present in PXE mapping header |
| 40108 | `DISCOVERY_FVT_EXECUTE_V007` | `test_functional_groups_supported` | `output` | functional | Verify all functional groups follow Omnia 2.3 pattern |
| 40109 | `DISCOVERY_FVT_EXECUTE_V023` | `test_xname_values_unique` | `output` | functional | Verify populated XNAME values are unique |
| 40110 | `DISCOVERY_FVT_EXECUTE_V008` | `test_ip_correlation` | `output` | functional | Verify ADMIN_IPV4/IB_IPV4 correlation with BMC_IPV4 |
| 40111 | `DISCOVERY_FVT_EXECUTE_V024` | `test_discovery_status_mechanism` | `output` | functional | Verify discovery_status.yml records discovery_mechanism |
| 40112 | `DISCOVERY_FVT_EXECUTE_V009` | `test_parent_service_tag` | `output` | functional | Verify PARENT_SERVICE_TAG references (optional - validate if present) |
| 40113 | `DISCOVERY_FVT_EXECUTE_V037` | `test_discovery_flexible_group_mapping` | `output` | functional, fvt | Verify flexible functional group mapping compatibility |
| 40114 | `DISCOVERY_FVT_EXECUTE_V038` | `test_discovery_flexible_group_identity_emission` | `output` | functional, fvt | Verify exact fg_ identity emission and preservation |
| 40115 | `DISCOVERY_FVT_EXECUTE_V039` | `test_discovery_flexible_group_rejection_evidence` | `output` | functional, fvt | Verify invalid flexible groups are rejected with truthful evidence |
| 40116 | `DISCOVERY_FVT_EXECUTE_V014` | `test_pxe_mapping_orchestrator_contract` | `output` | functional, contract | Verify PXE mapping CSV format for Orchestrator compatibility |
| 40117 | `DISCOVERY_FVT_EXECUTE_V040` | `test_discovery_flexible_mapping_file_permissions_and_headers` | `output` | functional, fvt, contract | Verify flexible group mapping headers and 0640 file permissions |
| 40118 | `DISCOVERY_FVT_EXECUTE_V016` | `test_ib_conditional_population` | `output` | functional | Verify IB columns populated consistently with IB_NIC_NAME |
| 40119 | `DISCOVERY_FVT_EXECUTE_V017` | `test_ib_ipv4_format` | `output` | functional | Verify IB_IPV4 values are valid IPv4 addresses |
| 40120 | `DISCOVERY_FVT_EXECUTE_V018` | `test_ib_ipv6_format` | `output` | functional | Verify IB_IPV6 values are valid IPv6 addresses |
| 40121 | `DISCOVERY_FVT_EXECUTE_V019` | `test_ib_ip_uniqueness` | `output` | functional | Verify IB IP addresses are unique across PXE mapping |
| 40122 | `DISCOVERY_FVT_EXECUTE_V020` | `test_pxe_mapping_all_columns` | `output` | functional | Verify all 13 output contract columns present in PXE mapping |
| 40123 | `DISCOVERY_FVT_EXECUTE_V021` | `test_bmc_mac_populated` | `output` | functional | Verify BMC_MAC populated for every row |
| 40141 | `DISCOVERY_FVT_EXECUTE_V041` | `test_ipv6_columns_in_mapping` | `output` | functional | Verify ADMIN_IPV6/BMC_IPV6 columns in PXE mapping header |
| 40142 | `DISCOVERY_FVT_EXECUTE_V042` | `test_admin_ipv6_derivation` | `output` | functional | Verify ADMIN_IPV6 derived from BMC_IPV6 per addr_mode |
| 40143 | `DISCOVERY_FVT_EXECUTE_V043` | `test_discovery_report_ipv6_status` | `output` | functional | Verify discovery report ADMIN_IPV6_STATUS per node |
| 40144 | `DISCOVERY_FVT_EXECUTE_V044` | `test_bmc_ipv6_column` | `output` | functional | Verify BMC_IPV6 column populated or empty per mechanism |
| 40201 | `DISCOVERY_FVT_EXECUTE_V010` | `test_ome_static_groups_match` | `ome_omrs` | functional, ome, omrs | Verify OME/OMRS static groups match PXE mapping functional groups |
| 40202 | `DISCOVERY_FVT_EXECUTE_V011` | `test_ome_unassigned_devices` | `ome_omrs` | functional, ome, omrs | Verify OME/OMRS devices without static group assignment |
| 40203 | `DISCOVERY_FVT_EXECUTE_V012` | `test_admin_mac_validation` | `ome_omrs` | functional, ome, omrs | Verify ADMIN_MAC matches OME/OMRS first active non-iDRAC NIC |
| 40204 | `DISCOVERY_FVT_EXECUTE_V013` | `test_ib_nic_name_validation` | `ome_omrs` | functional, ome, omrs | Verify IB_NIC_NAME matches OME/OMRS first active InfiniBand NIC |
| 40301 | `DISCOVERY_FVT_EXECUTE_V025` | `test_admin_inventory_validated` | `magellan` | functional, magellan | Verify expanded admin inventory written with valid rows |
| 40302 | `DISCOVERY_FVT_EXECUTE_V026` | `test_admin_inventory_carryforward` | `magellan` | functional, magellan | Verify blank cells carry forward from previous row |
| 40303 | `DISCOVERY_FVT_EXECUTE_V027` | `test_inventory_expansion_ips` | `magellan` | functional, magellan | Verify each entry receives a distinct IP from range |
| 40304 | `DISCOVERY_FVT_EXECUTE_V028` | `test_inventory_expansion_slots` | `magellan` | functional, magellan | Verify slots assigned per (ROW, RACK) |
| 40305 | `DISCOVERY_FVT_EXECUTE_V029` | `test_redfish_config_loaded` | `magellan` | functional, magellan | Verify bmc_redfish_config.csv parsed with all required keys |
| 40306 | `DISCOVERY_FVT_EXECUTE_V030` | `test_idrac_collection_service_tags` | `magellan` | functional, magellan | Verify each server appears with correct service tag |
| 40307 | `DISCOVERY_FVT_EXECUTE_V031` | `test_idrac_collection_mac_addresses` | `magellan` | functional, magellan | Verify MAC addresses populated for discovered servers |
| 40308 | `DISCOVERY_FVT_EXECUTE_V032` | `test_credential_no_leak` | `magellan` | functional, magellan | Verify no credentials in logs, status or output files |
| 40309 | `DISCOVERY_FVT_EXECUTE_V033` | `test_credential_re_encrypted` | `magellan` | functional, magellan | Verify credential file encrypted after discovery run |
| 40310 | `DISCOVERY_FVT_EXECUTE_V034` | `test_magellan_group_from_inventory` | `magellan` | functional, magellan | Verify GROUP_NAME and FUNCTIONAL_GROUP_NAME from admin inventory |
| 40311 | `DISCOVERY_FVT_EXECUTE_V035` | `test_magellan_xname_location_based` | `magellan` | functional, magellan | Verify XNAMEs derived from ROW/RACK/USLOT location data |
| 40312 | `DISCOVERY_FVT_EXECUTE_V036` | `test_magellan_status_mechanism` | `magellan` | functional, magellan | Verify discovery_status.yml records discovery_mechanism magellan |

---

## Cleanup (`fvt/cleanup/`)

| Order | TC ID | Test Function | Suite | Marker | Description |
|---:|---|---|---|---|---|
| 60000 | `DISCOVERY_FVT_CLEANUP_E001` | `test_deploy_cleanup` | — | deploy, sanity | Deploy discovery.yml --tags cleanup (full cleanup) |
| 60001 | `DISCOVERY_FVT_CLEANUP_V001` | `test_output_dir_removed` | `status` | sanity | Verify output directory is empty after cleanup |
| 60002 | `DISCOVERY_FVT_CLEANUP_E002` | `test_deploy_cleanup_preserve_credentials` | — | deploy, functional | Deploy discovery.yml --tags cleanup -e cleanup_credentials=false |
| 60003 | `DISCOVERY_FVT_CLEANUP_V002` | `test_credentials_removed` | `status` | sanity | Verify credentials file is removed after cleanup |
| 60004 | `DISCOVERY_FVT_CLEANUP_E003` | `test_deploy_cleanup_preserve_logs` | — | deploy, functional | Deploy discovery.yml --tags cleanup -e cleanup_logs=false (preserve logs) |
| 60005 | `DISCOVERY_FVT_CLEANUP_V003` | `test_credentials_preserved` | `status` | functional | Verify credentials file is preserved when cleanup_credentials=false |
| 60006 | `DISCOVERY_FVT_CLEANUP_E004` | `test_deploy_cleanup_idempotent` | — | deploy, functional | Deploy discovery.yml --tags cleanup (idempotency test) |
| 60007 | `DISCOVERY_FVT_CLEANUP_V004` | `test_pxe_mapping_files_removed` | `status` | functional | Verify PXE mapping files are removed after cleanup |
| 60008 | `DISCOVERY_FVT_CLEANUP_V005` | `test_discovery_report_files_removed` | `status` | functional | Verify discovery report files are removed after cleanup |
| 60009 | `DISCOVERY_FVT_CLEANUP_V006` | `test_status_files_removed` | `status` | functional | Verify discovery status files are removed after cleanup |
| 60010 | `DISCOVERY_FVT_CLEANUP_V007` | `test_log_files_removed` | `status` | functional | Verify log files are removed after cleanup |
| 60011 | `DISCOVERY_FVT_CLEANUP_V008` | `test_log_files_preserved` | `status` | functional | Verify log files are preserved when cleanup_logs=false |

---

## Full playbook (`fvt/test_playbook.py`)

| Order | TC ID | Test Function | Marker | Description |
|---:|---|---|---|---|
| 0 | `DISCOVERY_FVT_FULL_PLAYBOOK_E001` | `test_deploy_full_playbook` | deploy | Deploy discovery (complete playbook, no tags) |
