# Discovery Functional Verification Tests

This document is the authoritative test-case registry for
`test/discovery/fvt/`. It describes what each test validates and the
condition required for the test to pass.

All test-case metadata is defined in
`library/vars/test_case_vars.py`. Test files must obtain the ID and title from
that registry; IDs and titles must not be hardcoded in test implementations.

## Test-case ID standard

IDs use `DISCOVERY_FVT_<PHASE>_<TYPE><SEQ>` for FVT and `DISCOVERY_NFT_<SEQ>` for NFT:

| Segment | Meaning | Values or example |
|---------|---------|-------------------|
| `DISCOVERY` | Discovery domain | Fixed domain code |
| `FVT` | Functional Verification Test level | Fixed test-level code |
| `PHASE` | Lifecycle phase | `PRECHECK`, `VALIDATE`, `CREDENTIALS`, `EXECUTE`, `DISCOVERY`, or `CLEANUP` |
| `TYPE` | Whether the case changes or inspects state | `E` runs a playbook; `V` verifies postconditions |
| `SEQ` | Stable sequence appended to the type | Three digits, starting at `001` |

For example, `DISCOVERY_FVT_PRECHECK_E001` runs the precheck playbook and
`DISCOVERY_FVT_VALIDATE_V001` verifies its first postcondition. The sequence is a
stable identifier, not a global execution position. Execution is controlled by
the `@pytest.mark.order(n)` value, which lies in the suite's block (see
"Execution order blocks"). File names and function names may change without
changing a public test-case ID.

## Execution order blocks

Every `@pytest.mark.order` value lies in its suite's block, defined by
`TEST_ORDER_BLOCKS` in `library/vars/test_case_vars.py`:

```text
order = lifecycle base + suite slot * 100 + position in suite
```

| Lifecycle | Base | Suites (block start) |
|---|---:|---|
| `precheck` | 10000 | root (10000) |
| `validate` | 20000 | root (20000), `status` (20100) |
| `credentials` | 30000 | root (30000) |
| `execute` | 40000 | root (40000), `output` (40100), `ome_omrs` (40200), `magellan` (40300) |
| `cleanup` | 60000 | root (60000), interleaved with its checks |
| NFT | 70000 | `lifecycle` (70000), `mechanism` (70100) |

Each suite owns 100 numbers, so a new test takes the next free number in its
own suite and never renumbers another suite. A new suite appends a block. The
"root" block holds the lifecycle execution case at its block start. Never reuse
an order value. The full playbook (`fvt/test_playbook.py`) keeps order `0`.

The cleanup lifecycle interleaves each cleanup variant with the checks that
follow it (full cleanup, preserve credentials, preserve logs, idempotent), so
its tests share the root block in that sequence.

An untagged `verify` run excludes deploy and cleanup tests and executes the
verification suites in this order. Cleanup verification must be run explicitly
using the cleanup tag:

| Phase | Suite order |
|-------|-------------|
| precheck | (root) |
| validate | `status` |
| credentials | (root) |
| execute | `output`, `ome_omrs`, `magellan` |
| cleanup | `status` |

## Precheck test cases

These cases confirm that the execution OIM is reachable and that the environment
is ready for discovery operations.

| Order | TC ID | Test | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|
| 10000 | `DISCOVERY_FVT_PRECHECK_E001` | `test_deploy_precheck` | deploy, sanity | Runs `discovery.yml --tags precheck`. | Playbook exits successfully. |

## Validate test cases

These cases validate the input configuration and credentials before executing discovery.

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 20000 | `DISCOVERY_FVT_VALIDATE_E001` | `test_deploy_validate` | — | deploy, sanity | Runs `discovery.yml --tags validate`. | Playbook exits successfully. |
| 20101 | `DISCOVERY_FVT_VALIDATE_V001` | `test_input_config_exists` | `status` | sanity | Resolves the active project input directory on the target. | `discovery_config.yml` exists at the runtime input path. |
| 20102 | `DISCOVERY_FVT_VALIDATE_V002` | `test_network_spec_exists` | `status` | sanity | Resolves the network specification file on the target. | `network_spec.yml` exists at the runtime input path. |
| 20103 | `DISCOVERY_FVT_VALIDATE_V003` | `test_credentials_present` | `status` | sanity | Resolves the domain credential path on the execution OIM. | Credentials file exists; credential values are not printed. |
| 20201 | `DISCOVERY_FVT_VALIDATE_V004` | `test_console_ipv4_accepted` | `dual_stack` | functional | L2 validator accepts IPv4 as console address. | IPv4 address passes validation. |
| 20202 | `DISCOVERY_FVT_VALIDATE_V004` | `test_console_hostname_accepted` | `dual_stack` | functional | L2 validator accepts RFC 1123 hostname as console address. | Hostname passes validation. |
| 20203 | `DISCOVERY_FVT_VALIDATE_V004` | `test_console_ipv6_ula_accepted` | `dual_stack` | functional | L2 validator accepts ULA IPv6 as console address. | ULA IPv6 passes validation. |
| 20204 | `DISCOVERY_FVT_VALIDATE_V004` | `test_console_ipv6_global_accepted` | `dual_stack` | functional | L2 validator accepts global unicast IPv6 as console address. | Global IPv6 passes validation. |
| 20205 | `DISCOVERY_FVT_VALIDATE_V005` | `test_console_link_local_rejected` | `dual_stack` | functional | L2 validator rejects link-local IPv6 before connection. | Error names link-local. |
| 20206 | `DISCOVERY_FVT_VALIDATE_V005` | `test_console_loopback_ipv4_rejected` | `dual_stack` | functional | L2 validator rejects loopback IPv4 before connection. | Error names loopback. |
| 20207 | `DISCOVERY_FVT_VALIDATE_V005` | `test_console_loopback_ipv6_rejected` | `dual_stack` | functional | L2 validator rejects loopback IPv6 before connection. | Error names loopback. |
| 20208 | `DISCOVERY_FVT_VALIDATE_V005` | `test_console_multicast_rejected` | `dual_stack` | functional | L2 validator rejects multicast IPv6 before connection. | Error names multicast. |
| 20209 | `DISCOVERY_FVT_VALIDATE_V005` | `test_console_invalid_string_rejected` | `dual_stack` | functional | L2 validator rejects invalid string before connection. | Error names accepted forms. |
| 20210 | `DISCOVERY_FVT_VALIDATE_V006` | `test_ipv4_only_network_spec_passes` | `dual_stack` | functional | IPv4-only admin_network passes L2. | No errors. |
| 20211 | `DISCOVERY_FVT_VALIDATE_V006` | `test_dual_stack_network_spec_passes` | `dual_stack` | functional | Dual-stack admin_network passes L2. | No errors. |
| 20212 | `DISCOVERY_FVT_VALIDATE_V006` | `test_ipv6_fields_without_dual_stack_rejected` | `dual_stack` | functional | IPv6 fields without dual-stack rejected. | Error requires dual-stack. |
| 20213 | `DISCOVERY_FVT_VALIDATE_V007` | `test_prefix_length_48_rejected` | `dual_stack` | functional | Missing netmask_bits in dual-stack rejected. | Error names ipv6_netmask_bits. |
| 20214 | `DISCOVERY_FVT_VALIDATE_V007` | `test_oim_ipv6_outside_prefix_rejected` | `dual_stack` | functional | OIM IPv6 outside prefix rejected. | Error says not within. |
| 20215 | `DISCOVERY_FVT_VALIDATE_V008` | `test_omrs_console_ipv4_accepted` | `dual_stack` | functional | L2 validator accepts IPv4 as OMRS console address. | IPv4 address passes validation. |
| 20216 | `DISCOVERY_FVT_VALIDATE_V008` | `test_omrs_console_hostname_accepted` | `dual_stack` | functional | L2 validator accepts hostname as OMRS console address. | Hostname passes validation. |
| 20217 | `DISCOVERY_FVT_VALIDATE_V008` | `test_omrs_console_ipv6_ula_accepted` | `dual_stack` | functional | L2 validator accepts ULA IPv6 as OMRS console address. | ULA IPv6 passes validation. |
| 20218 | `DISCOVERY_FVT_VALIDATE_V008` | `test_omrs_console_ipv6_global_accepted` | `dual_stack` | functional | L2 validator accepts global unicast IPv6 as OMRS console address. | Global IPv6 passes validation. |
| 20219 | `DISCOVERY_FVT_VALIDATE_V009` | `test_omrs_console_link_local_rejected` | `dual_stack` | functional | L2 validator rejects link-local IPv6 for OMRS before connection. | Error names link-local. |
| 20220 | `DISCOVERY_FVT_VALIDATE_V009` | `test_omrs_console_loopback_ipv4_rejected` | `dual_stack` | functional | L2 validator rejects loopback IPv4 for OMRS before connection. | Error names loopback. |
| 20221 | `DISCOVERY_FVT_VALIDATE_V009` | `test_omrs_console_loopback_ipv6_rejected` | `dual_stack` | functional | L2 validator rejects loopback IPv6 for OMRS before connection. | Error names loopback. |
| 20222 | `DISCOVERY_FVT_VALIDATE_V009` | `test_omrs_console_multicast_rejected` | `dual_stack` | functional | L2 validator rejects multicast IPv6 for OMRS before connection. | Error names multicast. |
| 20223 | `DISCOVERY_FVT_VALIDATE_V009` | `test_omrs_console_invalid_string_rejected` | `dual_stack` | functional | L2 validator rejects invalid string for OMRS before connection. | Error names accepted forms. |
| 20224 | `DISCOVERY_FVT_VALIDATE_V010` | `test_omrs_ipv6_url_brackets` | `dual_stack` | functional | OMRS IPv6 URL uses brackets with /api/v1 prefix. | api_url is `https://[fd00::101]/api/v1`. |
| 20225 | `DISCOVERY_FVT_VALIDATE_V010` | `test_omrs_ipv4_url_no_brackets` | `dual_stack` | functional | OMRS IPv4 URL has no brackets with /api/v1 prefix. | api_url is `https://192.168.1.101/api/v1`. |
| 20226 | `DISCOVERY_FVT_VALIDATE_V010` | `test_omrs_hostname_url_no_brackets` | `dual_stack` | functional | OMRS hostname URL has no brackets with /api/v1 prefix. | api_url is `https://omrs.omnia.test/api/v1`. |
| 20227 | `DISCOVERY_FVT_VALIDATE_V011` | `test_idrac_bmc_ipv6` | `dual_stack` | functional | iDRAC BMC_IPV6, ADMIN_IPV6 and IB_IPV6 follow admin_addr_mode (empty in ipv4-only; global/ULA and BMC_IPV6-derived in dual-stack). | BMC_IPV4 populated; IPv6 columns consistent. |
| 20230 | `DISCOVERY_FVT_VALIDATE_V012` | `test_canonical_header_has_ipv6_columns` | `dual_stack` | functional | PXE mapping header includes ADMIN_IPV6 and BMC_IPV6. | Canonical header check. |
| 20231 | `DISCOVERY_FVT_VALIDATE_V012` | `test_canonical_header_column_order` | `dual_stack` | functional | Columns in order: IB_IPV6, ADMIN_IPV6, BMC_IPV6, XNAME. | Column index ordering. |
| 20232 | `DISCOVERY_FVT_VALIDATE_V012` | `test_canonical_header_total_count` | `dual_stack` | functional | Header has exactly 15 columns (canonical + XNAME). | Column count = 15. |
| 20233 | `DISCOVERY_FVT_VALIDATE_V019` | `test_canonical_header_column_names` | `dual_stack` | functional | Discovery's canonical PXE header uses ADMIN_IPV4/BMC_IPV4; legacy ADMIN_IP/BMC_IP absent. | Canonical names present, legacy absent. |
| 20234 | `DISCOVERY_FVT_VALIDATE_V020` | `test_deprecated_alias_accepted` | `dual_stack` | functional | Deprecated ome_ip accepted with a deprecation warning. | Validation passes; warning emitted. |
| 20235 | `DISCOVERY_FVT_VALIDATE_V021` | `test_alias_conflict_detection` | `dual_stack` | functional | ome_host and ome_ip with different values are rejected. | Conflict error reported. |

## Credentials test cases

These cases verify credential setup for the selected mechanism (per `discovery_mechanism` in `test_config.yml`).

| Order | TC ID | Test | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|
| 30000 | `DISCOVERY_FVT_CREDENTIALS_E001` | `test_deploy_credentials` | deploy, sanity | Runs `discovery.yml --tags credentials`. | Playbook exits successfully. |

## Execute test cases

These cases verify the discovery execution and output artifacts of the selected mechanism (OME, OMRS or Magellan).

The suites of this lifecycle: `output` verifies the files every mechanism produces; `ome_omrs` reads the live OME or OMRS console (REST root `/api` for OME, `/api/v1` for OMRS, chosen by `discovery_mechanism` in `test_config.yml`) and skips when the console is not configured; `magellan` runs only for the `magellan` mechanism and skips for OME and OMRS.

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 40000 | `DISCOVERY_FVT_EXECUTE_E001` | `test_deploy_execute` | — | deploy, sanity | Runs `discovery.yml --tags execute`. | Playbook exits successfully. |
| 40101 | `DISCOVERY_FVT_EXECUTE_V001` | `test_output_dir_exists` | `output` | sanity | Checks the discovery output directory on the target. | Output directory exists at the runtime path. |
| 40102 | `DISCOVERY_FVT_EXECUTE_V002` | `test_pxe_mapping_created` | `output` | sanity | Verifies PXE mapping CSV file creation. | `bmc_pxe_mapping_file*.csv` exists in the output directory. |
| 40103 | `DISCOVERY_FVT_EXECUTE_V003` | `test_pxe_mapping_columns` | `output` | functional | Validates required columns in the PXE mapping CSV. | CSV contains all required columns: FUNCTIONAL_GROUP_NAME, SERVICE_TAG, HOSTNAME, ADMIN_MAC, ADMIN_IPV4, BMC_IPV4. |
| 40104 | `DISCOVERY_FVT_EXECUTE_V004` | `test_pxe_mapping_has_rows` | `output` | functional | Verifies the PXE mapping CSV contains data rows. | CSV has at least one data row (excluding header). |
| 40105 | `DISCOVERY_FVT_EXECUTE_V005` | `test_pxe_mapping_symlink` | `output` | sanity | Checks the symlink to the latest PXE mapping file. | Symlink `bmc_pxe_mapping_file.csv` points to the latest mapping file. |
| 40106 | `DISCOVERY_FVT_EXECUTE_V006` | `test_discovery_report_created` | `output` | functional | Verifies discovery report CSV creation. | `bmc_discovery_report*.csv` exists in the output directory. |
| 40107 | `DISCOVERY_FVT_EXECUTE_V022` | `test_xname_column_present` | `output` | functional | Verify XNAME column present in PXE mapping header. | Verify XNAME column present in PXE mapping header. |
| 40108 | `DISCOVERY_FVT_EXECUTE_V007` | `test_functional_groups_supported` | `output` | functional | Verify all functional groups follow Omnia 2.3 pattern. | Verify all functional groups follow Omnia 2.3 pattern. |
| 40109 | `DISCOVERY_FVT_EXECUTE_V023` | `test_xname_values_unique` | `output` | functional | Verify populated XNAME values are unique. | Verify populated XNAME values are unique. |
| 40110 | `DISCOVERY_FVT_EXECUTE_V008` | `test_ip_correlation` | `output` | functional | Verify ADMIN_IPV4/IB_IPV4 correlation with BMC_IPV4. | Verify ADMIN_IPV4/IB_IPV4 correlation with BMC_IPV4. |
| 40111 | `DISCOVERY_FVT_EXECUTE_V024` | `test_discovery_status_mechanism` | `output` | functional | Verify discovery_status.yml records discovery_mechanism. | Verify discovery_status.yml records discovery_mechanism. |
| 40112 | `DISCOVERY_FVT_EXECUTE_V009` | `test_parent_service_tag` | `output` | functional | Verify PARENT_SERVICE_TAG references (optional - validate if present). | Verify PARENT_SERVICE_TAG (optional validation). |
| 40113 | `DISCOVERY_FVT_EXECUTE_V037` | `test_discovery_flexible_group_mapping` | `output` | functional, fvt | Verify flexible functional group mapping compatibility. | Verify Discovery flexible group mapping compatibility. |
| 40114 | `DISCOVERY_FVT_EXECUTE_V038` | `test_discovery_flexible_group_identity_emission` | `output` | functional, fvt | Verify exact fg_ identity emission and preservation. | Verify exact identity emission and preservation for operator review. |
| 40115 | `DISCOVERY_FVT_EXECUTE_V039` | `test_discovery_flexible_group_rejection_evidence` | `output` | functional, fvt | Verify invalid flexible groups are rejected with truthful evidence. | Verify invalid flexible groups rejected with truthful evidence. |
| 40116 | `DISCOVERY_FVT_EXECUTE_V014` | `test_pxe_mapping_orchestrator_contract` | `output` | functional, contract | Verify PXE mapping CSV format for Orchestrator compatibility. | Verify PXE mapping CSV format for Orchestrator. |
| 40117 | `DISCOVERY_FVT_EXECUTE_V040` | `test_discovery_flexible_mapping_file_permissions_and_headers` | `output` | functional, fvt, contract | Verify flexible group mapping headers and 0640 file permissions. | Verify mapping CSV headers and 0640 secure permissions. |
| 40118 | `DISCOVERY_FVT_EXECUTE_V016` | `test_ib_conditional_population` | `output` | functional | Verify IB columns populated consistently with IB_NIC_NAME. | Verify IB columns populated consistently. |
| 40119 | `DISCOVERY_FVT_EXECUTE_V017` | `test_ib_ipv4_format` | `output` | functional | Verify IB_IPV4 values are valid IPv4 addresses. | Verify IB_IPV4 values are valid IPv4. |
| 40120 | `DISCOVERY_FVT_EXECUTE_V018` | `test_ib_ipv6_format` | `output` | functional | Verify IB_IPV6 values are valid IPv6 addresses. | Verify IB_IPV6 values are valid IPv6. |
| 40121 | `DISCOVERY_FVT_EXECUTE_V019` | `test_ib_ip_uniqueness` | `output` | functional | Verify IB IP addresses are unique across PXE mapping. | Verify IB IPs are unique, no collisions. |
| 40122 | `DISCOVERY_FVT_EXECUTE_V020` | `test_pxe_mapping_all_columns` | `output` | functional | Verify all 13 output contract columns present in PXE mapping. | Verify all 12 output contract columns. |
| 40123 | `DISCOVERY_FVT_EXECUTE_V021` | `test_bmc_mac_populated` | `output` | functional | Verify BMC_MAC populated for every row. | Verify BMC_MAC populated for every row. |
| 40141 | `DISCOVERY_FVT_EXECUTE_V041` | `test_ipv6_columns_in_mapping` | `output` | functional | PXE mapping header has ADMIN_IPV4, BMC_IPV4, ADMIN_IPV6, BMC_IPV6; legacy ADMIN_IP/BMC_IP absent. | Canonical columns present. |
| 40142 | `DISCOVERY_FVT_EXECUTE_V042` | `test_admin_ipv6_derivation` | `output` | functional | ADMIN_IPV6 derived from BMC_IPV6 per admin_addr_mode. | Empty in ipv4-only; derived in dual-stack. |
| 40143 | `DISCOVERY_FVT_EXECUTE_V043` | `test_discovery_report_ipv6_status` | `output` | functional | Discovery report ADMIN_IPV6_STATUS recorded per node. | Status matches the mapping. |
| 40144 | `DISCOVERY_FVT_EXECUTE_V044` | `test_bmc_ipv6_column` | `output` | functional | BMC_IPV6 populated or empty per mechanism and mode. | Populated only in dual-stack iDRAC. |
| 40201 | `DISCOVERY_FVT_EXECUTE_V010` | `test_ome_static_groups_match` | `ome_omrs` | functional, ome, omrs | Verify OME/OMRS static groups match PXE mapping functional groups. | Verify OME/OMRS static groups match PXE mapping. |
| 40202 | `DISCOVERY_FVT_EXECUTE_V011` | `test_ome_unassigned_devices` | `ome_omrs` | functional, ome, omrs | Verify OME/OMRS devices without static group assignment. | Verify OME/OMRS devices without static group. |
| 40203 | `DISCOVERY_FVT_EXECUTE_V012` | `test_admin_mac_validation` | `ome_omrs` | functional, ome, omrs | Verify ADMIN_MAC matches OME/OMRS first active non-iDRAC NIC. | Verify ADMIN_MAC matches OME NIC. |
| 40204 | `DISCOVERY_FVT_EXECUTE_V013` | `test_ib_nic_name_validation` | `ome_omrs` | functional, ome, omrs | Verify IB_NIC_NAME matches OME/OMRS first active InfiniBand NIC. | Verify IB_NIC_NAME matches OME IB NIC. |
| 40301 | `DISCOVERY_FVT_EXECUTE_V025` | `test_admin_inventory_validated` | `magellan` | functional, magellan | Verify expanded admin inventory written with valid rows. | Verify expanded admin inventory written. |
| 40302 | `DISCOVERY_FVT_EXECUTE_V026` | `test_admin_inventory_carryforward` | `magellan` | functional, magellan | Verify blank cells carry forward from previous row. | Verify blank cells carry forward. |
| 40303 | `DISCOVERY_FVT_EXECUTE_V027` | `test_inventory_expansion_ips` | `magellan` | functional, magellan | Verify each entry receives a distinct IP from range. | Verify each entry receives distinct IP. |
| 40304 | `DISCOVERY_FVT_EXECUTE_V028` | `test_inventory_expansion_slots` | `magellan` | functional, magellan | Verify slots assigned per (ROW, RACK). | Verify slots assigned per (ROW, RACK). |
| 40305 | `DISCOVERY_FVT_EXECUTE_V029` | `test_redfish_config_loaded` | `magellan` | functional, magellan | Verify bmc_redfish_config.csv parsed with all required keys. | Verify bmc_redfish_config.csv parsed. |
| 40306 | `DISCOVERY_FVT_EXECUTE_V030` | `test_idrac_collection_service_tags` | `magellan` | functional, magellan | Verify each server appears with correct service tag. | Verify each server has correct service tag. |
| 40307 | `DISCOVERY_FVT_EXECUTE_V031` | `test_idrac_collection_mac_addresses` | `magellan` | functional, magellan | Verify MAC addresses populated for discovered servers. | Verify MAC addresses populated. |
| 40308 | `DISCOVERY_FVT_EXECUTE_V032` | `test_credential_no_leak` | `magellan` | functional, magellan | Verify no credentials in logs, status or output files. | Verify no credentials in output files. |
| 40309 | `DISCOVERY_FVT_EXECUTE_V033` | `test_credential_re_encrypted` | `magellan` | functional, magellan | Verify credential file encrypted after discovery run. | Verify credential file encrypted after run. |
| 40310 | `DISCOVERY_FVT_EXECUTE_V034` | `test_magellan_group_from_inventory` | `magellan` | functional, magellan | Verify GROUP_NAME and FUNCTIONAL_GROUP_NAME from admin inventory. | Verify GROUP_NAME from admin inventory. |
| 40311 | `DISCOVERY_FVT_EXECUTE_V035` | `test_magellan_xname_location_based` | `magellan` | functional, magellan | Verify XNAMEs derived from ROW/RACK/USLOT location data. | Verify XNAMEs derived from location data. |
| 40312 | `DISCOVERY_FVT_EXECUTE_V036` | `test_magellan_status_mechanism` | `magellan` | functional, magellan | Verify discovery_status.yml records discovery_mechanism magellan. | Verify status records magellan mechanism. |

## Full playbook test case

`fvt/test_playbook.py` runs the complete `discovery.yml` without `--tags`, for
the `discovery_mechanism` of `test_config.yml`. It has no suite of its own: run
`./run_validation.sh fvt_discovery test` (no tag) to run it and then verify every
suite of every tag, including the execute output checks.

| Order | TC ID | Test | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|
| 0 | `DISCOVERY_FVT_FULL_PLAYBOOK_E001` | `test_deploy_full_playbook` | deploy | Runs `discovery.yml -e discovery_mechanism=<mechanism>` without `--tags`. | Complete playbook exits successfully. |

## Cleanup test cases

These cases verify the cleanup of discovery artifacts and resources.

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 60000 | `DISCOVERY_FVT_CLEANUP_E001` | `test_deploy_cleanup` | — | deploy, sanity | Runs `discovery.yml --tags cleanup`. | Cleanup playbook exits successfully. |
| 60001 | `DISCOVERY_FVT_CLEANUP_V001` | `test_output_dir_removed` | `status` | sanity | Checks the discovery output directory after cleanup. | Output directory is removed or empty. |
| 60002 | `DISCOVERY_FVT_CLEANUP_E002` | `test_deploy_cleanup_preserve_credentials` | — | deploy, functional | Deploy discovery.yml --tags cleanup -e cleanup_credentials=false. | Deploy discovery.yml --tags cleanup         -e cleanup_credentials=false (preserve credentials). |
| 60003 | `DISCOVERY_FVT_CLEANUP_V002` | `test_credentials_removed` | `status` | sanity | Verifies credentials file removal after cleanup. | Credentials file is removed from input directory. |
| 60004 | `DISCOVERY_FVT_CLEANUP_E003` | `test_deploy_cleanup_preserve_logs` | — | deploy, functional | Deploy discovery.yml --tags cleanup -e cleanup_logs=false (preserve logs). | Deploy discovery.yml --tags cleanup         -e cleanup_logs=false (preserve logs). |
| 60005 | `DISCOVERY_FVT_CLEANUP_V003` | `test_credentials_preserved` | `status` | functional | Verify credentials file is preserved when cleanup_credentials=false. | Verify credentials file is preserved when cleanup_credentials=false. |
| 60006 | `DISCOVERY_FVT_CLEANUP_E004` | `test_deploy_cleanup_idempotent` | — | deploy, functional | Deploy discovery.yml --tags cleanup (idempotency test). | Deploy discovery.yml --tags cleanup         (idempotency test - run cleanup twice). |
| 60007 | `DISCOVERY_FVT_CLEANUP_V004` | `test_pxe_mapping_files_removed` | `status` | functional | Verify PXE mapping files are removed after cleanup. | Verify PXE mapping files are removed after cleanup. |
| 60008 | `DISCOVERY_FVT_CLEANUP_V005` | `test_discovery_report_files_removed` | `status` | functional | Verify discovery report files are removed after cleanup. | Verify discovery report files are removed after cleanup. |
| 60009 | `DISCOVERY_FVT_CLEANUP_V006` | `test_status_files_removed` | `status` | functional | Verify discovery status files are removed after cleanup. | Verify discovery status files are removed after cleanup. |
| 60010 | `DISCOVERY_FVT_CLEANUP_V007` | `test_log_files_removed` | `status` | functional | Verify log files are removed after cleanup. | Verify log files are removed after cleanup. |
| 60011 | `DISCOVERY_FVT_CLEANUP_V008` | `test_log_files_preserved` | `status` | functional | Verify log files are preserved when cleanup_logs=false. | Verify log files are preserved when cleanup_logs=false. |

### Retired IDs

Retired IDs are never reused.

| Test | Retired ID | Reason |
|---|---|---|
| `test_discovery_flexible_group_mapping`, `test_discovery_flexible_group_identity_emission`, `test_discovery_flexible_group_rejection_evidence`, `test_discovery_flexible_mapping_file_permissions_and_headers` | `TC_FVT_discovery_012` | The four flexible functional group tests shared one ID that did not follow the `DISCOVERY_FVT_<PHASE>_<TYPE><SEQ>` standard. Each now has its own ID: `DISCOVERY_FVT_EXECUTE_V037`–`V040`. |
| `test_deploy_discovery` | `DISCOVERY_FVT_DISCOVERY_E001` | The `discovery` lifecycle ran the same untagged `discovery.yml` as `test_deploy_full_playbook` and repeated the execute output checks. It was removed; the full playbook test now passes `discovery_mechanism` and the 3600 s timeout it used. |

## Registry summary

| Lifecycle | Execution IDs | Verification IDs | Tests | Suites |
|---|---|---|---:|---|
| `precheck` | `DISCOVERY_FVT_PRECHECK_E001` | — | 1 | root |
| `validate` | `DISCOVERY_FVT_VALIDATE_E001` | `DISCOVERY_FVT_VALIDATE_V001`–`V003` | 4 | `status` |
| `credentials` | `DISCOVERY_FVT_CREDENTIALS_E001` | — | 1 | root |
| `execute` | `DISCOVERY_FVT_EXECUTE_E001` | `DISCOVERY_FVT_EXECUTE_V001`–`V040` | 40 | `output`, `ome_omrs`, `magellan` |
| full playbook | `DISCOVERY_FVT_FULL_PLAYBOOK_E001` | — | 1 | root |
| `cleanup` | `DISCOVERY_FVT_CLEANUP_E001`, `DISCOVERY_FVT_CLEANUP_E002`, `DISCOVERY_FVT_CLEANUP_E003`, `DISCOVERY_FVT_CLEANUP_E004` | `DISCOVERY_FVT_CLEANUP_V001`–`V008` | 12 | `status` |
| **Total** | | | **59** | |

Tests are counted once per function; parameterized cases share their function's ID and order.

## Running the tests

### Run all tests for a specific phase

```bash
# Run precheck tests
./run_validation.sh fvt_discovery precheck test

# Run validate tests
./run_validation.sh fvt_discovery validate test

# Run execute tests
./run_validation.sh fvt_discovery execute test

# Run the complete playbook (no tag)
./run_validation.sh fvt_discovery exec

# Run cleanup tests
./run_validation.sh fvt_discovery cleanup test

# Run cleanup verification only
./run_validation.sh fvt_discovery cleanup verify

# Run cleanup verification with specific suite
./run_validation.sh fvt_discovery cleanup verify --suite status
```

### Run verification only (no deploy)

```bash
# Verify execute outputs only
./run_validation.sh fvt_discovery execute verify

# Verify specific suite
./run_validation.sh fvt_discovery execute verify --suite output

# Verify cleanup outputs only
./run_validation.sh fvt_discovery cleanup verify

# Verify cleanup specific suite
./run_validation.sh fvt_discovery cleanup verify --suite status
```

### Run with specific markers

```bash
# Run sanity tests only
./run_validation.sh fvt_discovery execute verify --marker sanity

# Run functional tests only
./run_validation.sh fvt_discovery execute verify --marker functional
```

## Test data and configuration

Test datasets are located in `test/discovery/datasets/`. Each dataset contains
input files (`discovery_config.yml`, `network_spec.yml`) used for testing.

The test configuration is defined in `test/discovery/test_config.yml` and
credentials in `test/discovery/test_creds.yml` (encrypted with Ansible Vault).
