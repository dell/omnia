# Image Build Manager Unit Tests

The unit-test suite validates schemas, catalogs, package mappings, driver-group
exclusion, and standalone role contracts without deploying Image Build
Manager.

## Test identification

Each unit-test method has a stable ID in the range `IMGBM_UT_001` through
`IMGBM_UT_180`. The centralized mapping is maintained in
`library/vars/ut_test_case_vars.py`; pytest method names remain descriptive
and unchanged.

| ID range | Test file | Coverage |
|----------|-----------|----------|
| `IMGBM_UT_001`–`014` | `test_catalog_validation.py` | Catalog schema and sample catalog structure |
| `IMGBM_UT_015`–`032` | `test_driver_group_skip.py` | Driver-group detection and package exclusion |
| `IMGBM_UT_033`–`044` | `test_functional_group_packages.py` | Functional-group package structure and content |
| `IMGBM_UT_045`–`057` | `test_standalone_independence.py` | Standalone role dependencies and repository structure |
| `IMGBM_UT_058`–`073` | `test_validate_image_build_config.py` | Image-build configuration, repository status, and input files |
| `IMGBM_UT_074`–`110` | `test_input_validation_schema.py` | Strict types and required values, S3 provider rules, optional AArch64 IPv4, package-group schema, and build-only repo-status contract |
| `IMGBM_UT_111`–`113` | `test_parse_repo_status.py` | Version-aware parsing and optional Repo Manager metadata |
| `IMGBM_UT_114` | `test_driver_group_skip.py` | RHEL 10.2 catalog resolution for supported architectures |
| `IMGBM_UT_115`–`126` | `test_image_group_dictionary.py` | Persistent image dictionary behavior and validation |
| `IMGBM_UT_127`–`136` | `test_catalog_rebuild_contract.py` | Catalog rebuild, cache, hash, and status contracts |
| `IMGBM_UT_137`–`139` | `test_s3_artifact_layout.py` | Thrillhouse legacy/versioned boot artifact layout validation |
| `IMGBM_UT_140`–`144` | `test_catalog_reuse_state.py` | Catalog-reuse state restoration and interrupted-run recovery |
| `IMGBM_UT_145`–`148` | `test_runner_lifecycle_safety.py` | Non-destructive defaults, cleanup opt-in, and E2E suite ownership |
| `IMGBM_UT_149` | `test_catalog_validation.py` | Image Thrillhouse v0.0.26 alignment across x86_64/AArch64 runtime pins and every bundled catalog |
| `IMGBM_UT_150`–`151` | `test_registry_version_contract.py` | Registry 3.1.2 pin alignment across deploy/cleanup and active-service reconciliation |
| `IMGBM_UT_152` | `test_catalog_reuse_state.py` | Selective catalog mutation skips layers without a uniquely mutable package group |
| `IMGBM_UT_153` | `test_catalog_validation.py` | Schema and referential-integrity validation for every bundled catalog |
| `IMGBM_UT_154` | `test_driver_group_skip.py` | Non-empty build-input resolution for every bundled catalog/architecture pair |
| `IMGBM_UT_155` | `test_catalog_reuse_state.py` | Catalog-reuse recovery metadata stays project-scoped below the domain data root |
| `IMGBM_UT_156` | `test_catalog_reuse_state.py` | Successful restoration prunes empty catalog-reuse recovery directories |
| `IMGBM_UT_157`–`158` | `test_input_validation_fail_closed.py` | Vault-encrypted credentials are decrypted and validated with masked errors, or reported unvalidated when no key exists |
| `IMGBM_UT_159`–`160` | `test_input_validation_fail_closed.py` | Standalone `build_image_x86_64.yml` and `build_image_aarch64.yml` accept every tag their plays and roles define |
| `IMGBM_UT_161` | `test_input_validation_fail_closed.py` | Empty values written by the credential template are placeholders, not validation errors |
| `IMGBM_UT_162`–`164` | `test_runner_lifecycle_safety.py` | catalog_reuse E2E suite is skipped unless selected explicitly with `--suite catalog_reuse` |
| `IMGBM_UT_183`–`192`, `201` | `test_oci_boot_ready.py` | OCI boot-ready layer-listing merge: whiteout and opaque directories, excluded absolute, parent, rescue and debug names, and multiple complete boot sets (ER-BSM-004 TC-UT-010, FR-1.5) |
| `IMGBM_UT_193`–`200` | `test_oci_boot_ready_check.py` | `oci_boot_ready_check` module with fake regctl: manifest-order layer listing, regctl and timeout failures, blob-reader kill on timeout, and complete or missing boot-set reporting |
| `IMGBM_UT_202`–`219` | `test_external_oci_registry.py` | Optional `external_oci_registry` (Harbor) schema and semantic rules, field-level limits for `ca_cert_path`, `tag_policy`, `retry_count`, and `timeout_seconds`, the boolean cleanup flag and its not-retained warning, Vault credential keys, `build_status.yml` `oci` section, and the credential-safe wiring of the precheck and push tasks |
| `IMGBM_UT_165`–`169` | `test_external_contract_live_source.py` | V022 is decided by the live file: it skips when every repository host is this OIM and runs for another server, a pinned host, `REQUIRE_EXTERNAL_REPO=1` or a file without hosts |
| `IMGBM_UT_170`–`173` | `test_external_hosts.py` | A repository host is this OIM by name, address or an alias that resolves to it; other and unresolvable names are external; slow DNS is cut off |
| `IMGBM_UT_174`–`180` | `test_oim_image_pinning.py` | MinIO, registry and Image Thrillhouse pulled by tag+digest: quadlet `Image=` lines, check/pull/re-tag order (run with a fake podman), registry and MinIO restart rule, an already running MinIO with a tag-only quadlet pinned and restarted once, Thrillhouse digest equal to every catalog, local-image digest gate |

The runner resolves each ID from the test file, class, and method portion of
the pytest node ID and displays it in the summary and generated reports.
Parameterized variants of one method intentionally share that method's ID.
Every mapping stores its ID explicitly, so source reordering cannot renumber
published cases. Append new mappings with the next available ID.

The input-contract cases model the runtime flow explicitly:

- `--tags validate` validates image-build configuration, credentials,
  package groups, and catalog input without requiring `repo_status.yml`.
- Build, execute, architecture-specific, and default build flows validate
  `repo_status.yml` before parsing it.
- Only `overall_status`, `cluster_os_type`, and `repositories` are required
  from `repo_status.yml`; Repo Manager metadata is validated only when a
  consumed optional value is present.

## Execution

Run the complete suite from `test/image_build_manager/`:

```bash
./run_validation.sh ut_image_build_manager test
```

Run only the catalog/runtime version contract with:

```bash
python3 -m pytest ut/test_catalog_validation.py -q \
  -k all_catalogs_match_thrillhouse_runtime_version
```

## ER-IMG-001 unit test case map

The unit cases of the Story `ER-IMG-001-image-build-dual-stack-services-minio-and-build-status-endpoint`
(Omnia_Spec #1925) and the tests that implement them. The contract tests of
`test_ipv6_dual_stack_contract.py` cover the validation branches; `test_ipv6_er_unit_cases.py` closes
the rest by running the real role task files with the environment as a variable. `test_er_img_001_case_map.py`
fails when a named test disappears or this table drifts from the map.

| ER case | Component | Tests |
|---|---|---|
| TC-UT-001 | Component contract | `test_every_documented_message_of_the_story_exists_in_the_role_variables`, `test_a_missing_input_changes_no_state_before_the_check_fails`, `test_failure_and_warning_messages_live_in_role_vars`, `test_regex_search_conditions_are_explicit_booleans`, `test_schema_does_not_add_a_bucket_property`, `test_readme_does_not_describe_a_proxy` |
| TC-UT-002 | load_config | `test_load_config_reads_the_oim_identity_from_the_environment`, `test_load_config_derives_the_name_when_the_export_is_absent`, `test_load_config_falls_back_to_the_documented_defaults`, `test_missing_oim_hostname_fails_naming_the_inputs`, `test_hostname_must_resolve_to_declared_addresses`, `test_hostname_resolving_to_both_families_passes`, `test_precheck_also_validates_the_oim_hostname` |
| TC-UT-003 | deploy_minio / deploy_registry | `test_minio_and_registry_publish_only_their_own_ports_on_all_addresses`, `test_ipv6_probes_are_skipped_in_ipv4_only_mode_and_ipv4_still_runs`, `test_minio_probes_run_even_when_minio_is_already_active`, `test_minio_ipv6_failure_names_address_and_port`, `test_minio_console_is_probed_separately_for_each_family`, `test_podman_ipv6_precheck_skips_external_s3`, `test_podman_ipv6_precheck_distinguishes_a_flag_only_network`, `test_registry_checks_each_family_and_the_container_network` |
| TC-UT-004 | build_os_images | `test_registry_host_is_the_oim_hostname_never_an_address`, `test_registry_host_falls_back_to_the_fqdn_of_the_short_name_and_domain`, `test_s3_endpoint_is_the_hostname_for_minio_and_passed_through_for_external`, `test_boot_endpoint_is_derived_per_provider`, `test_boot_endpoint_is_empty_for_local_minio`, `test_build_status_template_uses_the_derived_value_without_an_ipv4_default`, `test_ignored_boot_endpoint_warns_and_pauses_ten_seconds` |
| TC-UT-006 | Input validation | `test_endpoint_url_forms_are_accepted_or_rejected`, `test_boot_endpoint_schema_rejects_ipv6_literals`, `test_boot_endpoint_validation_covers_bracketed_and_unbracketed_ipv6`, `test_ipv6_boot_endpoint_is_rejected_saying_it_must_be_reachable_over_ipv4`, `test_other_malformed_boot_endpoint_gets_the_accepted_form`, `test_valid_boot_endpoints_pass_the_schema` |
| TC-UT-007 | Tooling validation | `test_the_requirements_name_the_three_components_for_rhel`, `test_a_complete_base_satisfies_every_image`, `test_a_group_can_supply_what_the_base_lacks_but_the_base_image_still_fails`, `test_architecture_suffixes_and_blank_entries_are_normalised`, `test_a_similarly_named_package_does_not_satisfy_a_component`, `test_each_catalog_base_version_is_checked_on_its_own`, `test_os_family_maps_the_rhel_family_and_leaves_others_unvalidated`, `test_the_message_names_each_image_with_the_components_it_lacks`, `test_the_role_task_passes_a_complete_configuration`, `test_the_role_task_fails_naming_the_functional_group_and_the_component`, `test_the_role_task_points_at_the_catalog_in_catalog_mode`, `test_an_unknown_os_is_reported_as_not_validated_never_as_passed`, `test_the_validation_runs_between_resolution_and_the_repository_fetch` |
| TC-UT-008 | Per-family health checks and environment check | `test_no_any_interface_fallback_when_the_admin_ipv4_is_on_no_interface`, `test_an_ipv6_on_no_interface_fails_naming_the_available_addresses`, `test_rejected_ipv6_classes_are_named`, `test_unique_local_and_global_unicast_are_accepted`, `test_ipv6_check_reports_class_before_interface`, `test_ipv6_must_be_on_the_admin_interface`, `test_minio_console_is_probed_separately_for_each_family` |
