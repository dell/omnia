# Repo Manager Deterministic Unit Tests

This document is the authoritative test-case registry for
`test/repo_manager/ut/`. These tests exercise Repo Manager source and
orchestration contracts without a live Pulp service, registry, subscription
or destructive cleanup.

All test-case IDs are defined in `library/vars/ut_test_case_vars.py`. IDs
use the format `RM_UT_<SEQ>` where `SEQ` is a stable three-digit sequence.

## Running

Run with the Python standard library:

```bash
python3 -m unittest discover -s test/repo_manager/ut -p 'test_*.py' -v
```

After installing `test/repo_manager/requirements.txt`, the shared runner can
also execute them:

```bash
test/repo_manager/run_validation.sh ut_repo_manager test
```

Expected-failure tests record confirmed production gaps. They must be removed
from `expectedFailure` when the corresponding source behavior is corrected;
they are not permission to weaken the required invariant.

The `cleanup` and `cleanup_repos` FVT suites are separate, destructive and
explicitly excluded from aggregate FVT execution.

## Test cases

### Cleanup contract (`test_cleanup_contract.py`) -- 27 tests

#### CleanupContextTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_001 | `test_bare_file_request_expands_to_exact_context_matches` | A bare file identity excludes prefix/suffix near matches. |
| RM_UT_002 | `test_cases_one_to_four_use_target_version_log` | Single-context RPM cleanup logs under its exact minor version. |
| RM_UT_003 | `test_content_directory_cleanup_preserves_other_contexts` | Local cleanup removes only the selected OS/version/architecture path. |
| RM_UT_004 | `test_cross_version_cleanup_uses_aggregate_log` | Shared or multi-version cleanup cannot be attributed to one version. |
| RM_UT_005 | `test_dual_architecture_shared_artifact_uses_version_log` | A shared artifact within one version stays version-scoped. |
| RM_UT_006 | `test_group_status_update_is_version_scoped` | Marking one context partial does not contaminate another version. |
| RM_UT_007 | `test_malformed_python_cleanup_identity_is_rejected` | Malformed version syntax cannot become a cleanup target. |
| RM_UT_008 | `test_pinned_python_request_expands_to_exact_versions` | Pinned Python cleanup retains package-version identity. |
| RM_UT_009 | `test_repository_removal_is_version_and_architecture_scoped` | An exact RPM cleanup cannot erase a near context match. |
| RM_UT_010 | `test_shared_container_is_invalidated_in_every_owning_context` | An exact shared tag is removed from every matching context only. |

#### CleanupStateTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_011 | `test_already_absent_object_is_unchanged` | Repeated cleanup reports success without a false change. |
| RM_UT_012 | `test_configuration_cleanup_invalidates_before_stopping_pulp` | Configuration-only cleanup follows the same dependency order. |
| RM_UT_013 | `test_credential_cleanup_default_and_preserve_values_are_documented` | Default deletion and explicit preservation spellings remain stable. |
| RM_UT_014 | `test_full_cleanup_invalidates_consumers_before_stopping_pulp` | Public and DNF consumer state is removed before endpoint teardown. |
| RM_UT_015 | `test_full_cleanup_preserves_managed_cli_chain` | Cleanup removes CLI configuration but retains launcher and backend. |
| RM_UT_016 | `test_not_found_query_is_confirmed_absence` | Only an explicit Pulp not-found response proves absence. |
| RM_UT_017 | `test_operational_query_error_is_unknown` | Authentication or transport failures never become absence. |
| RM_UT_018 | `test_orphan_timeout_exceeds_general_command_timeout` | Storage reclamation has a dedicated long-running timeout. |
| RM_UT_019 | `test_pulp_cli_uses_fixed_system_path` | Selective cleanup cannot select an alternate executable implicitly. |
| RM_UT_020 | `test_pulp_repo_stanza_removal_is_idempotent` | A DNF stanza is changed once and remains absent on rerun. |
| RM_UT_021 | `test_repo_status_invalidation_is_idempotent` | The first cleanup removes stale consumer state; the second is a no-op. |
| RM_UT_022 | `test_repo_status_outside_runtime_root_is_rejected` | A cleanup path cannot escape the configured runtime root. |
| RM_UT_023 | `test_unknown_object_state_does_not_trigger_deletion` | Cleanup fails closed when object presence cannot be established. |
| RM_UT_024 | `test_verified_object_deletion_is_changed` | A confirmed present-to-absent transition reports changed. |

### Common vars (`test_common_vars.py`) -- 3 tests

#### CommonVarsTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_025 | `test_blank_catalog_path_uses_default` | A blank override is never treated as a usable file path. |
| RM_UT_026 | `test_catalog_path_falls_back_below_omnia_data_path` | Legacy environments retain their data-root-derived default. |
| RM_UT_027 | `test_catalog_path_uses_explicit_catalog_file` | The selected versioned catalog takes precedence over defaults. |

### Container reconciliation (`test_container_reconciliation.py`) -- 20 tests

#### ContainerReconciliationTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_030 | `test_distribution_must_reference_current_repository_state` | Existence alone does not prove the distribution is current. (expectedFailure) |
| RM_UT_031 | `test_distribution_query_error_does_not_trigger_mutation` | Unknown distribution state must fail without create/update. (expectedFailure) |
| RM_UT_032 | `test_missing_distribution_is_incomplete` | Content without a pullable distribution is not ready. |
| RM_UT_033 | `test_missing_tag_is_incomplete` | An existing repository without the requested tag needs repair. |
| RM_UT_034 | `test_new_tag_is_union_with_existing_tags` | Adding one tag preserves all tags already configured on the remote. |
| RM_UT_035 | `test_ready_tag_and_distribution_are_reused` | A tag with a serving distribution performs no repair. |
| RM_UT_036 | `test_remote_tag_query_error_does_not_become_empty_tag_set` | Unknown tags must not overwrite the existing tag union. (expectedFailure) |
| RM_UT_037 | `test_repository_query_error_is_not_treated_as_absent` | Unknown repository state must not trigger create. (expectedFailure) |

### Dataset generator (`test_dataset_generator.py`) -- 6 tests

#### DatasetGeneratorTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_038 | `test_dataset_name_accepts_portable_identifier` | Normal dataset identifiers resolve directly below datasets/. |
| RM_UT_039 | `test_dataset_name_rejects_path_traversal` | Dataset names cannot escape the datasets directory. |
| RM_UT_040 | `test_declared_non_secret_override_is_allowed` | Known operational variables remain configurable. |
| RM_UT_041 | `test_from_src_copies_only_public_input_allowlist` | Source-copy mode never sweeps credentials or unrelated YAML files. |
| RM_UT_042 | `test_secret_like_override_is_rejected` | Credentials cannot be written into a generated dataset via --var. |
| RM_UT_043 | `test_unknown_override_is_rejected` | Typos cannot silently create unused profile variables. |

### DNF retry (`test_dnf_retry.py`) -- 7 tests

#### DnfRetryTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_044 | `test_checksum_failure_is_not_retried` | Integrity failures are never hidden by availability retries. |
| RM_UT_045 | `test_non_retryable_marker_wins_over_transient_marker` | A mixed integrity/transport error remains non-retryable. |
| RM_UT_046 | `test_package_not_found_is_not_retried` | A catalog/package error fails immediately. |
| RM_UT_047 | `test_success_runs_once_without_sleep` | A successful command returns immediately. |
| RM_UT_048 | `test_transient_failure_retries_then_succeeds` | Temporary repository availability failures are retried. |
| RM_UT_049 | `test_transient_failure_stops_after_configured_attempts` | A persistent transient error cannot retry indefinitely. |
| RM_UT_050 | `test_warning_reports_next_attempt_numbers` | Retry logs expose bounded progress without raw command data. |

### Docker Hub login retry (`test_docker_hub_login_retry.py`) -- 11 tests

#### DockerHubLoginRetryTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_432 | `test_anonymous_access_does_not_contact_docker_hub` | No username means no login and no retry. |
| RM_UT_433 | `test_invalid_credentials_are_not_retried` | A wrong password or a malformed request fails at once. |
| RM_UT_434 | `test_persistent_failure_stops_after_configured_attempts` | A persistent transient error cannot retry indefinitely. |
| RM_UT_435 | `test_rate_limit_and_server_error_are_retried` | HTTP 429 and 5xx logins are retried with the configured delays. |
| RM_UT_436 | `test_success_logs_in_once_without_sleep` | A successful login returns immediately. |
| RM_UT_437 | `test_timeout_is_retried_then_succeeds` | A slow Docker Hub login is retried instead of failing the image task. |
| RM_UT_438 | `test_persistent_rate_limit_and_server_error_keep_their_messages` | After the last attempt a 429 and a 5xx fail with their original messages. |
| RM_UT_439 | `test_tls_and_url_errors_are_not_retried` | An SSL or invalid-URL error fails at once, with no wait. |
| RM_UT_440 | `test_jitter_is_added_to_every_delay` | Each wait is the delay plus a random share of up to half of it, so throttled tasks do not retry together. |
| RM_UT_441 | `test_retry_after_longer_than_the_delay_is_honored_up_to_the_cap` | A 429 asking for a longer wait is obeyed, capped at 30 s. |
| RM_UT_442 | `test_unusable_retry_after_falls_back_to_the_delay` | A missing, date-form, negative or shorter Retry-After keeps the fixed delay. |

### Framework contract (`test_framework_contract.py`) -- 31 tests

#### FrameworkContractTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_051 | `test_batch_commands_use_the_shared_runner_vocabulary` | Batch entries use only exec, verify, or test. |
| RM_UT_052 | `test_batch_fvt_scenarios_match_registered_tags` | Every configured scenario is accepted by the domain runner. |
| RM_UT_053 | `test_batch_test_targets_have_a_deploy_trigger` | Every configured full-flow target can execute before verifying. |
| RM_UT_054 | `test_catalog_lifecycle_requires_one_real_suite` | Catalog lifecycle execution cannot fan out across operations. |
| RM_UT_055 | `test_catalog_lifecycle_suites_call_their_public_tags` | Every executable catalog suite owns its matching playbook tag. |
| RM_UT_056 | `test_catalog_lifecycle_without_exact_suite_fails_closed` | Ambiguous or verify-only catalog execution is rejected. |
| RM_UT_057 | `test_catalog_suite_dispatches_one_full_flow` | An exact catalog suite reaches the shared test flow unchanged. |
| RM_UT_058 | `test_declared_suites_are_real_immediate_directories` | Every advertised suite resolves directly beneath its FVT tag. |
| RM_UT_059 | `test_declared_tc_id_wins_over_nested_logger_state` | A test's registered ID cannot be replaced by nested logger state. |
| RM_UT_060 | `test_destructive_cleanup_scenarios_are_excluded_from_all` | Cleanup can run only through an explicitly selected scenario. |
| RM_UT_061 | `test_entrypoint_forwards_the_lifecycle_contract` | Repo Manager passes every domain lifecycle rule to the runner. |
| RM_UT_062 | `test_full_cleanup_fvt_matches_preserved_cli_contract` | Full cleanup no longer depends on obsolete input or CLI deletion. |
| RM_UT_063 | `test_lifecycle_scenarios_call_the_intended_public_tags` | Scenario names resolve to the intended Repo Manager playbook tags. |
| RM_UT_064 | `test_nonfunctional_category_is_registered_and_present` | The advertised NFT category owns real tests and marker metadata. |
| RM_UT_065 | `test_playbook_callers_use_supported_verbosity_keyword` | FVT callers cannot pass the removed `verbose` keyword. |
| RM_UT_066 | `test_playbook_wrapper_uses_supported_verbosity_keyword` | The domain wrapper matches the shared runner API. |
| RM_UT_067 | `test_pytest_entrypoint_can_import_shared_ut_loader` | ValidationRunner's absolute UT path can resolve source_loader.py. |
| RM_UT_068 | `test_pytest_reporting_hooks_are_defined_once` | Later definitions cannot silently override result reporting. |
| RM_UT_339 | `test_repo_sync_is_explicit_only` | repo_sync needs its own playbook run, so no default run selects it. |
| RM_UT_069 | `test_runner_entrypoint_dependencies_are_importable` | The CLI dependency graph has no missing domain constants. |
| RM_UT_070 | `test_selected_suite_is_forwarded_to_execution` | A full flow executes only the selected operation suite. |
| RM_UT_071 | `test_shell_entrypoint_prefers_the_local_virtual_environment` | The public wrapper uses installed local dependencies when available. |
| RM_UT_072 | `test_suite_execution_keeps_deploy_scope_exact` | Suite execution includes only its suite and any root trigger. |
| RM_UT_073 | `test_suite_execution_preserves_image_build_manager_root_trigger` | Shared suite filtering keeps Image Build Manager's deploy-test layout. |
| RM_UT_074 | `test_unit_category_is_registered_in_batch_config` | The runner registers every deterministic test with a stable ID. |
| RM_UT_075 | `test_unit_startup_does_not_connect_or_sync` | Deterministic unit execution bypasses FVT host setup and reporting. |
| RM_UT_076 | `test_untagged_execution_uses_ordered_lifecycle_paths` | The real runner receives each safe lifecycle directory in order. |
| RM_UT_077 | `test_untagged_lifecycle_is_ordered_and_non_destructive` | An untagged exec/test has an explicit safe lifecycle. |
| RM_UT_078 | `test_untagged_verification_excludes_destructive_markers` | Aggregate verification cannot collect co-located destructive cases. |
| RM_UT_079 | `test_verify_only_targets_are_not_configured_for_execution` | Targets without deploy triggers fail closed at configuration time. |
| RM_UT_126 | `test_report_names_are_isolated_by_category` | FVT, NFT, and UT runs cannot overwrite one another's reports. |

### FVT policy helpers (`test_fvt_policy_helpers.py`) -- 9 tests

#### FvtPolicyHelperTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_080 | `test_deployed_repos_come_from_catalog_status` | Policy integration checks only catalog-selected repositories. |
| RM_UT_081 | `test_global_caching_uses_lowercase_key` | Global helper follows the production caching_policy spelling. |
| RM_UT_082 | `test_pulp_repository_list_counts_json_entries` | Pulp's JSON list output is counted without relying on table labels. |
| RM_UT_083 | `test_pulp_repository_list_rejects_non_list_json` | A valid but incompatible Pulp response fails closed. |
| RM_UT_084 | `test_repo_caching_uses_lowercase_global_key` | Per-repo fallback reads caching_policy and defaults to true. |
| RM_UT_085 | `test_repository_source_type_uses_configured_url` | Source-type checks distinguish URL and subscription repositories. |

### Mirror state (`test_mirror_state.py`) -- 16 tests

#### MirrorStateTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_086 | `test_ambiguous_name_match_does_not_select_an_identity` | A name-only collision cannot update the wrong mirror entry. |
| RM_UT_087 | `test_corrupt_index_is_not_treated_as_confirmed_absence` | Corrupt state must fail rather than schedule everything as new. (expectedFailure) |
| RM_UT_088 | `test_failed_mirror_replacement_removes_temporary_file` | Interrupted mirror writes must not leave PID temp files. (expectedFailure) |
| RM_UT_089 | `test_filter_processes_only_actionable_states` | Skipped artifacts are excluded from the worker task list. |
| RM_UT_090 | `test_global_index_replacement_failure_cleans_temporary_file` | The hardened global-index writer preserves and cleans on failure. |
| RM_UT_091 | `test_mirror_replacement_failure_preserves_previous_file` | An interrupted replacement leaves the last complete index intact. |
| RM_UT_092 | `test_missing_index_starts_with_current_empty_schema` | Confirmed absence of local state creates a valid empty index. |
| RM_UT_093 | `test_rerun_classifies_absent_failed_pending_and_mirrored` | The persisted-state matrix selects new, retry and skip work exactly. |
| RM_UT_094 | `test_save_updates_summary_and_schema` | A complete write publishes deterministic status counts. |

### Pulp command contract (`test_pulp_command_contract.py`) -- 13 tests

#### PulpCommandBuilderTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_095 | `test_cleanup_tokens_are_allowlisted` | Cleanup accepts only known Pulp plugins, resources and actions. |
| RM_UT_096 | `test_compatibility_exports_remain_valid` | Established config imports remain available to callers. |
| RM_UT_097 | `test_container_password_cannot_add_arguments` | Shell punctuation in a password remains one opaque argument. |
| RM_UT_098 | `test_every_static_template_is_structured` | Every static template is immutable and begins with one executable. |
| RM_UT_099 | `test_executable_override_changes_only_argv_zero` | A configured executable override preserves command grammar. |
| RM_UT_100 | `test_file_path_with_spaces_remains_one_argument` | File paths containing spaces cannot alter command structure. |
| RM_UT_101 | `test_name_and_href_are_mutually_exclusive` | An entity command cannot contain two conflicting identities. |
| RM_UT_102 | `test_task_filters_are_built_centrally` | Exact task correlation retains the established CLI ordering. |
| RM_UT_103 | `test_task_state_is_allowlisted` | An unknown task state cannot become dynamic Pulp grammar. |
| RM_UT_104 | `test_template_returns_fresh_structured_argv` | Templates use the configured executable and never share argv. |

#### PulpCommandSourceBoundaryTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_105 | `test_pulp_command_module_does_not_own_dnf` | DNF command construction remains outside the Pulp boundary. |
| RM_UT_106 | `test_pulp_commands_are_not_defined_at_python_call_sites` | Production Python callers cannot reintroduce Pulp grammar. |
| RM_UT_107 | `test_yaml_common_commands_have_one_definition` | YAML owns only the status and version command suffixes. |

### Repo file state (`test_repo_file_state.py`) -- 3 tests

#### RepoFileUtilityTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_108 | `test_atomic_write_is_idempotent` | An identical complete file is reported unchanged. |
| RM_UT_109 | `test_read_only_destination_is_rejected_before_write` | A read-only filesystem is reported without creating a file. |
| RM_UT_110 | `test_symbolic_link_target_is_rejected` | A symlink cannot redirect repository-file replacement. |

### Repo settings (`test_repo_settings.py`) -- 7 tests

#### RepoSettingsTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_111 | `test_default_is_used_for_missing_key` | A missing environment and YAML key uses the defensive default. |
| RM_UT_112 | `test_false_boolean_environment_override_is_typed` | Bool/int subclass ordering currently returns a string. (expectedFailure) |
| RM_UT_113 | `test_invalid_boolean_environment_override_is_rejected` | Arbitrary boolean spellings must fail closed. (expectedFailure) |
| RM_UT_114 | `test_invalid_integer_environment_override_is_rejected` | Malformed numeric inputs must not become strings. (expectedFailure) |
| RM_UT_115 | `test_true_boolean_environment_override_is_typed` | Valid true values must return bool rather than text. (expectedFailure) |
| RM_UT_116 | `test_valid_integer_environment_override` | A valid numeric override is returned as an integer. |
| RM_UT_117 | `test_yaml_value_is_used_when_environment_is_absent` | Declarative configuration takes precedence over the fallback. |

### Status contract (`test_status_contract.py`) -- 11 tests

#### StatusBuilderTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_118 | `test_context_summary_contains_only_public_stable_fields` | Internal catalog data cannot leak through execution contexts. |
| RM_UT_119 | `test_failure_keeps_later_context_pending` | A failed active version cannot make an unexecuted version successful. |
| RM_UT_120 | `test_first_context_resets_stale_selected_version_status` | A new pass cannot retain success from an earlier selected version. |
| RM_UT_121 | `test_success_requires_every_selected_context` | A partially completed multi-version run remains in progress. |
| RM_UT_122 | `test_version_mapping_removes_unselected_versions` | Changing catalog selection removes obsolete version output. |

#### StatusPublicationTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_123 | `test_atomic_write_preserves_previous_status_on_replace_failure` | An interrupted publication retains the last complete public status. |
| RM_UT_124 | `test_failed_status_contains_no_consumable_repository_urls` | A failed run publishes empty repository and content-base maps. |
| RM_UT_125 | `test_separate_file_repos_by_version_field_is_not_introduced` | The version-first `file_repos` contract remains the single public mapping. |

### Dataset contract (`test_dataset_contract.py`) -- 17 tests

#### DatasetContractTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_127 | `test_atomic_publication_restores_previous_dataset` | A failed staged rename restores the previous published dataset. |
| RM_UT_128 | `test_batch_scenarios_expose_dataset_controls` | Every FVT batch scenario can select and synchronize a dataset. |
| RM_UT_129 | `test_check_mode_detects_dataset_drift` | Check mode succeeds for current output and fails after modification. |
| RM_UT_130 | `test_checked_in_dataset_is_current` | The committed default dataset remains reproducible from its profile. |
| RM_UT_131 | `test_credential_like_dataset_file_fails_closed` | Datasets cannot become a plaintext credential transport. |
| RM_UT_132 | `test_dataset_symlink_fails_closed` | A named dataset cannot redirect consumers outside the dataset root. |
| RM_UT_133 | `test_dry_run_generates_without_publishing` | Dry-run validates all artifacts and leaves no dataset behind. |
| RM_UT_134 | `test_empty_dataset_validates_canonical_source_fallback` | Empty dataset mode validates the same public source contract. |
| RM_UT_135 | `test_host_resolution_rejects_unsafe_or_missing_datasets` | Runtime consumers enforce the same contained dataset selection. |
| RM_UT_136 | `test_incomplete_named_dataset_fails_closed` | Both public Repo Manager input files are mandatory. |
| RM_UT_137 | `test_invalid_dataset_yaml_fails_closed` | Malformed YAML cannot reach target synchronization. |
| RM_UT_138 | `test_invalid_sync_override_fails_closed` | Boolean environment overrides are parsed strictly. |
| RM_UT_139 | `test_manifest_records_provenance_and_artifact_hashes` | Published datasets contain deterministic source and artifact hashes. |
| RM_UT_140 | `test_missing_named_dataset_fails_closed` | A selected dataset must exist before test startup can continue. |
| RM_UT_141 | `test_repeated_generation_is_reproducible` | Force regeneration produces byte-identical checked artifacts. |
| RM_UT_142 | `test_sync_staging_copies_only_public_input_allowlist` | Defense in depth prevents extra files from entering sync staging. |
| RM_UT_143 | `test_named_dataset_reaches_remote_sync_staging` | The selected dataset supplies the exact files sent to the target. |

### Multi-version and artifact reconciliation extensions -- 64 tests

#### Artifact reuse and direct RPM processing (`test_artifact_reuse.py`)

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_144 | `test_content_architecture_is_read_from_managed_path` | Reuse derives architecture from the managed artifact path. |
| RM_UT_145 | `test_shell_reuses_verified_bytes_without_network_download` | Verified shell content is reused without another transfer. |
| RM_UT_146 | `test_galaxy_reuses_exact_collection_version` | Galaxy reuse requires the exact collection and version. |
| RM_UT_147 | `test_iso_cache_identity_is_architecture_scoped` | ISO reuse cannot cross incompatible architecture identities. |
| RM_UT_148 | `test_distribution_reconciliation_uses_exact_repository` | Standalone RPM publication binds to the exact repository. |
| RM_UT_149 | `test_failed_download_leaves_no_partial_rpm` | Failed RPM transfers cannot leave reusable partial content. |

#### Cleanup recovery extensions (`test_cleanup_contract.py`)

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_150 | `test_repository_removal_also_clears_its_retry_checkpoint` | Exact cleanup removes only the selected repository checkpoint. |
| RM_UT_151 | `test_file_cleanup_stops_when_owner_state_cannot_be_saved` | Shared-content cleanup fails closed when ownership state cannot persist. |
| RM_UT_152 | `test_configured_registry_repo_matches_endpoint_mirror_rows` | Registry cleanup matches the normalized endpoint identity. |

#### Container reconciliation extensions (`test_container_reconciliation.py`)

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_153 | `test_direct_manifest_requires_target_architecture` | A single-platform manifest must match the requested architecture. |
| RM_UT_154 | `test_wrong_container_architecture_is_incomplete` | A mismatched image cannot be reported ready. |
| RM_UT_155 | `test_multiarch_index_supports_arm64_context` | A multi-architecture index satisfies an ARM64 context when present. |
| RM_UT_157 | `test_ready_public_image_skips_upstream_tag_validation` | A verified ready tag does not require another upstream query. |
| RM_UT_158 | `test_ready_configured_image_reconciles_without_tag_validation` | Configured ready images reconcile through local Pulp state. |
| RM_UT_159 | `test_incomplete_public_image_validates_and_synchronizes` | Missing local content is validated before synchronization. |
| RM_UT_160 | `test_invalid_public_tag_is_rejected_before_persistent_mutation` | Invalid tags fail before Pulp objects are changed. |
| RM_UT_161 | `test_second_os_context_reuses_first_image_sync` | Identical image content is synchronized once across OS minor contexts. |
| RM_UT_162 | `test_process_image_preserves_positional_logger_compatibility` | Existing image-worker call compatibility remains stable. |
| RM_UT_163 | `test_remote_query_error_does_not_trigger_create` | Unknown remote state fails closed. |
| RM_UT_164 | `test_confirmed_missing_remote_is_created` | Only confirmed absence creates a remote. |

#### Context resolution (`test_context_resolution.py`)

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_165 | `test_cases_one_to_six_resolve_exact_contexts` | Cases 1-6 resolve the intended version/architecture combinations. |
| RM_UT_166 | `test_single_version_preserves_legacy_os_version` | Single-version catalogs retain the compatibility field. |
| RM_UT_167 | `test_multiple_versions_require_execution_contexts` | Multi-version catalogs avoid an ambiguous scalar version. |
| RM_UT_168 | `test_numeric_version_sort_does_not_use_lexical_order` | Minor versions use numeric ordering. |
| RM_UT_169 | `test_invalid_functional_layer_fails_closed` | Invalid catalog context data is rejected. |

#### RPM mirror and rerun selection (`test_mirror_state.py`)

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_170 | `test_repository_checkpoint_preserves_last_good_version_on_failure` | A failed sync retains the last usable HREF. |
| RM_UT_171 | `test_resync_checkpoint_marks_only_selected_packages_pending` | Targeted resync invalidates only the selected repository packages. |
| RM_UT_172 | `test_normal_rerun_does_not_requeue_successful_rpms` | Successful RPMs remain skipped on an unchanged rerun. |
| RM_UT_173 | `test_targeted_resync_selects_only_packages_from_exact_repository` | Targeted resync selects one exact context and repository. |
| RM_UT_174 | `test_resync_all_selects_every_successful_rpm` | Resync-all requeues all applicable RPM work. |
| RM_UT_175 | `test_failed_repository_checkpoint_selects_its_packages` | Failed repository work remains retryable. |
| RM_UT_176 | `test_policy_transition_selects_affected_repository_only` | Policy changes invalidate only affected repository work. |

#### Pulp object state (`test_pulp_object_state.py`)

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_177 | `test_successful_json_query_is_present` | Valid object output establishes presence. |
| RM_UT_178 | `test_explicit_not_found_query_is_absent` | Only explicit not-found establishes absence. |
| RM_UT_179 | `test_operational_query_failure_is_unknown` | Transport and authentication failures remain unknown. |
| RM_UT_180 | `test_unknown_file_repository_state_causes_no_mutation` | Unknown File repository state is non-mutating. |
| RM_UT_181 | `test_file_content_reuses_digest_without_upload` | Matching File content is reused by digest. |
| RM_UT_182 | `test_python_content_reuses_digest_without_upload` | Matching Python content is reused by digest. |
| RM_UT_183 | `test_unknown_content_query_causes_no_mutation` | Unknown content state cannot trigger upload. |
| RM_UT_184 | `test_distribution_accepts_expected_repository_binding` | Correct distribution bindings are retained. |
| RM_UT_185 | `test_distribution_rejects_wrong_repository_binding` | Incorrect distribution bindings are reconciled. |

#### Shared artifact and Git state (`test_shared_artifact_state.py`)

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_186 | `test_record_and_restore_verify_bytes_and_track_owner` | Reuse validates bytes and records every owning context. |
| RM_UT_187 | `test_digest_tamper_disables_reuse` | Digest mismatch forces recovery. |
| RM_UT_188 | `test_source_validator_mismatch_disables_reuse` | Changed source identity disables reuse. |
| RM_UT_189 | `test_symlink_state_directory_is_rejected` | Shared state cannot escape through a symlink. |
| RM_UT_190 | `test_corrupt_state_fails_closed_without_overwrite` | Corrupt state is preserved for diagnosis and rejected. |
| RM_UT_191 | `test_failed_atomic_replace_preserves_previous_state` | Atomic-write failure retains the last good state. |
| RM_UT_192 | `test_path_outside_data_root_is_rejected` | Shared artifact paths remain inside the managed root. |
| RM_UT_193 | `test_malformed_entry_fails_closed` | Malformed shared state cannot authorize reuse. |
| RM_UT_194 | `test_removing_one_owner_retains_another_verified_path` | Removing one owner preserves content used elsewhere. |
| RM_UT_195 | `test_removing_final_owner_drops_private_cache_record` | Final-owner cleanup removes the private reuse record. |
| RM_UT_196 | `test_absent_owner_is_a_successful_noop` | Repeated owner cleanup is idempotent. |
| RM_UT_197 | `test_owner_removal_reports_atomic_write_failure` | Ownership persistence failures remain visible. |
| RM_UT_198 | `test_type_cleanup_removes_only_selected_cache_hints` | Type cleanup preserves unrelated reuse metadata. |
| RM_UT_199 | `test_weak_etag_without_other_validators_disables_reuse` | Weak validators alone cannot establish immutable identity. |
| RM_UT_200 | `test_annotated_tag_prefers_peeled_commit` | Annotated Git tags resolve to their immutable commit. |
| RM_UT_201 | `test_ambiguous_branch_and_tag_fail_closed` | Ambiguous Git refs are rejected. |

#### Status publication extensions (`test_status_contract.py`)

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_202 | `test_file_repositories_are_published_by_version` | File/Python artifact and content-base endpoints are version-first. |
| RM_UT_203 | `test_missing_repository_fails_only_the_affected_version` | Missing RPM repositories fail only their context. |
| RM_UT_204 | `test_status_failure_message_receives_missing_contexts` | Standalone status preserves exact failure context, module paths, and output permissions. |

#### Policy context helpers (`test_fvt_policy_helpers.py`)

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_205 | `test_configured_repository_contexts_cover_every_selected_context` | Policy checks enumerate every selected version and architecture. |
| RM_UT_206 | `test_deployed_repository_contexts_fail_closed` | A malformed selected context cannot be hidden by a valid one. |
| RM_UT_207 | `test_content_access_uses_literal_curl_status_token` | HTTPS metadata validation preserves curl's literal HTTP-status token. |

### Input validation fail-closed (`test_input_validation_fail_closed.py`) -- 17 tests

#### ValidateInputTagFailClosedTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_289 | `test_unknown_tag_alone_is_rejected` | A typo tag fails instead of validating zero files. |
| RM_UT_290 | `test_known_tag_with_unknown_tag_is_rejected` | A typo mixed with a valid tag still fails. |
| RM_UT_291 | `test_empty_tag_list_is_rejected` | An empty tag list cannot report success. |
| RM_UT_292 | `test_operation_only_tag_is_rejected` | An operation tag alone validates nothing and fails. |
| RM_UT_293 | `test_operation_tag_with_validation_tag_validates_files` | Operation tags are tolerated alongside a validation tag. |
| RM_UT_294 | `test_valid_tag_with_missing_required_file_fails` | A mapped required file that is absent fails validation. |
| RM_UT_295 | `test_missing_schema_for_mapped_file_fails` | A mapped file without a schema can never be reported valid. |

#### ValidationTagScopeTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_296 | `test_deploy_pulp_endpoint_contract_is_scoped_to_its_include` | The endpoint-only contract cannot leak into later validation plays. |

#### CredentialFileValidationContractTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_297 | `test_credential_file_is_mapped_for_every_repo_config_tag` | The credential file is validated wherever repo_manager_config is. |
| RM_UT_298 | `test_schema_accepts_document_written_by_credential_collection` | The persisted credential shape is valid. |
| RM_UT_299 | `test_schema_rejects_missing_pulp_password` | The mandatory Pulp password cannot be absent. |
| RM_UT_300 | `test_schema_rejects_unknown_top_level_key` | Unexpected plaintext keys are rejected. |
| RM_UT_301 | `test_schema_rejects_incomplete_registry_credential` | Registry credential records require username and password. |

#### SupportedTagsContractTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_302 | `test_supported_tags_cover_public_and_play_tags` | Every omnia.sh public tag and repo_manager.yml play tag passes the tag guard. |
| RM_UT_303 | `test_internal_pulp_tag_is_rejected` | The internal `pulp` tag, which also selects the Pulp cleanup play, stays rejected. |
| RM_UT_304 | `test_run_tag_modifiers_are_supported` | Modifier tags read from `ansible_run_tags` (e.g. `catalog_optimize`) pass the tag guard. |
| RM_UT_305 | `test_guard_tags_are_accepted_by_validate_input` | Every tag the guard accepts is also accepted by `validate_input`. |

### Vault in-memory read (`test_vault_in_memory_read.py`) -- 16 tests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_306 | `test_process_encrypted_file_reads_without_touching_file` | Encrypted file is decrypted in memory without touching the file on disk. |
| RM_UT_307 | `test_process_encrypted_file_wrong_key_fails_and_file_untouched` | Wrong vault key fails cleanly without touching the file. |
| RM_UT_308 | `test_process_encrypted_file_malformed_yaml_fails_and_file_untouched` | Malformed YAML fails without touching the file. |
| RM_UT_309 | `test_yml_line_number_on_vaulted_file` | Line number is reported correctly for vaulted files. |
| RM_UT_310 | `test_yml_line_number_vault_failure_raises_and_file_untouched` | Vault failure raises and leaves file untouched. |
| RM_UT_311 | `test_no_in_place_decrypt_helpers_remain` | No in-place decrypt helpers remain in the codebase. |
| RM_UT_312 | `test_schema_reports_all_errors_when_line_lookup_fails` | Schema reports all errors when line lookup fails. |
| RM_UT_313 | `test_logic_handles_error_dicts_missing_fields` | Logic handles error dicts with missing fields. |
| RM_UT_314 | `test_schema_oserror_is_reported_and_logged_with_traceback` | OSError is reported and logged with traceback. |
| RM_UT_315 | `test_schema_unexpected_error_names_file_and_logs_traceback` | Unexpected error names the file and logs traceback. |
| RM_UT_316 | `test_logic_logs_traceback_for_unexpected_error` | Logic logs traceback for unexpected error. |
| RM_UT_317 | `test_schema_missing_config_key_does_not_crash_without_logger` | Missing config key does not crash when no logger is present. |
| RM_UT_318 | `test_run_subprocess_timeout_returns_distinct_code` | Subprocess timeout returns a distinct exit code. |
| RM_UT_319 | `test_run_subprocess_missing_command_returns_127` | Missing command returns exit code 127. |
| RM_UT_279 | `test_process_encrypted_file_yaml_error_does_not_echo_content` | YAML error does not echo file content to logs. |
| RM_UT_287 | `test_process_encrypted_file_vault_error_does_not_echo_stderr` | Vault error does not echo stderr to logs. |

### Catalog add/merge (`test_catalog_add_merge.py`) -- 10 tests

#### MergePackageEntryTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_320 | `test_other_architecture_is_kept` | Other architectures are preserved when merging. |
| RM_UT_321 | `test_other_os_version_is_kept_when_source_changes` | Other OS versions are preserved when source changes. |
| RM_UT_322 | `test_new_os_version_is_added_to_matching_source` | New OS version is added to matching source. |
| RM_UT_323 | `test_image_update_keeps_other_architecture_and_os_fields` | Image update preserves other architecture and OS fields. |
| RM_UT_324 | `test_package_type_change_replaces_entry` | Package type change replaces the entry. |
| RM_UT_325 | `test_inputs_are_not_modified` | Input catalogs are not modified during merge. |

#### DeleteSideEffectTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_326 | `test_empty_group_removed_from_layers_with_warning` | Empty group is removed from layers with a warning. |

#### AddCliMergeTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_327 | `test_update_keeps_aarch64_and_10_0_sources` | Update preserves aarch64 and 10.0 sources. |
| RM_UT_328 | `test_new_package_for_both_arches_and_os_versions` | New package is added for both architectures and OS versions. |

#### LegacyCatalogMessageTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_329 | `test_validate_points_to_transform` | Validate command points to transform for legacy catalogs. |

#### NoLogCounterTests (`test_no_log_counters.py`)

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_330 | `test_counter_containing_a_numeric_no_log_string_is_masked_by_ansible` | Documents the Ansible behavior that masked a counter whose digits contain a no_log string. |
| RM_UT_331 | `test_short_numeric_values_are_dropped` | Numeric strings of up to 6 digits are removed from the masked set. |
| RM_UT_332 | `test_counters_survive_after_the_filter` | Package counters stay integers after the filter. |
| RM_UT_333 | `test_secrets_are_still_masked` | Tokens, URLs and longer numeric values stay masked. |

### wget argument contract (`test_wget_argument_contract.py`) -- 5 tests

#### WgetArgumentContractTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_334 | `test_every_wget_argv_ends_options_before_url` | Every wget argv in Repo Manager places a single `--` immediately before the URL. |
| RM_UT_335 | `test_artifact_url_rejects_option_like_values` | Values wget would parse as options fail artifact URL validation. |
| RM_UT_336 | `test_direct_rpm_wget_calls_end_options_before_url` | The direct RPM probe and transfer both terminate wget options. |
| RM_UT_337 | `test_tarball_spider_keeps_user_agent_before_end_of_options` | The tarball probe keeps `--user-agent` as an option and the URL positional. |
| RM_UT_338 | `test_iso_spider_ends_options_before_url` | The remote ISO probe terminates wget options before the URL. |

### Pulp href validation (`test_pulp_href_validation.py`) -- 3 tests

#### ValidatePulpHrefTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_362 | `test_valid_href_is_returned_unchanged` | A well-formed Pulp href is returned unchanged. |
| RM_UT_363 | `test_none_returns_none` | `None` is passed through as `None`. |
| RM_UT_364 | `test_malformed_or_unsafe_href_is_rejected` | Bad prefix, id, slash, whitespace, shell metacharacters and trailing newline raise `ValueError`. |

### Catalog image digest pinning (`test_catalog_digest_pinning.py`) -- 15 tests

#### DigestSchemaTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_365 | `test_shipped_catalogs_pin_every_image_consistently` | Every image in a pinned catalog has a valid digest, and one name:tag has one digest across catalogs. |
| RM_UT_366 | `test_schema_accepts_pinned_and_unpinned_images` | The schema accepts images with and without a digest. |
| RM_UT_367 | `test_schema_rejects_malformed_digest` | Wrong algorithm, upper case or short digests fail the schema. |
| RM_UT_368 | `test_schema_rejects_digest_on_non_image` | A digest on a non-image package fails the schema. |

#### DigestValidatorTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_369 | `test_missing_digest_is_only_a_warning` | An image without a digest is a warning, not an error. |
| RM_UT_370 | `test_malformed_digest_is_an_error` | A malformed image digest is a validation error. |

#### DigestMergeTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_371 | `test_tag_change_without_digest_drops_stale_digest` | Changing an image tag without a digest drops the old digest. |
| RM_UT_372 | `test_same_tag_keeps_digest` | Re-adding the same tag keeps the digest. |
| RM_UT_373 | `test_incoming_digest_wins` | A digest supplied with the update replaces the old one. |

#### DigestParserTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_374 | `test_digest_override_is_parsed` | The `digest=` override sets the image digest alongside other overrides. |
| RM_UT_375 | `test_line_without_digest_is_unchanged` | Five-field image lines parse exactly as before. |

#### ResolverDigestBoundaryTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_376 | `test_resolver_forwards_digest_to_pulp_tasks` | The catalog resolver keeps `digest` next to the image `tag`. |
| RM_UT_377 | `test_global_index_records_image_digest` | Package index entries record the digest and keep the tag as the version. |
| RM_UT_378 | `test_two_digests_for_one_tag_are_both_mirrored` | One `name:tag` pinned to two digests keeps both entries; the first keeps its existing key. |
| RM_UT_379 | `test_image_dedup_keeps_tag_and_digest_identity` | Task dedup collapses exact `name:tag@digest` duplicates only. |

### Image digest mirror state (`test_mirror_state.py`) -- 4 tests

#### ImageDigestMirrorTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_380 | `test_repinned_image_digest_is_re_mirrored` | A new or first digest for a mirrored tag is re-mirrored. |
| RM_UT_381 | `test_unchanged_image_digest_is_skipped` | A mirrored image with the same digest is not scheduled again. |
| RM_UT_382 | `test_status_update_keeps_recorded_digest` | Status updates keep the recorded digest; an empty digest clears it. |
| RM_UT_383 | `test_digest_field_is_ignored_for_non_images` | Only image entries compare digests. |

### Pinned image download (`test_container_reconciliation.py`) -- 20 tests

#### ContainerReconciliationTests

| TC ID | Test | Description |
|-------|------|-------------|
| RM_UT_384 | `test_pinned_public_image_ready_check_requires_tag_and_digest` | A pinned image is ready only when its tag points to the pinned digest for the target architecture. |
| RM_UT_385 | `test_pinned_public_image_syncs_by_digest` | A pinned public image syncs its digest (not its tag), skips upstream tag validation and drops the tag from the remote. |
| RM_UT_386 | `test_pinned_configured_image_syncs_by_digest` | A pinned configured-registry image syncs its digest and drops the tag from the remote. |
| RM_UT_387 | `test_sync_rolls_back_digest_without_target_architecture` | A synced digest without the target architecture is rolled back, fails the image and is not distributed. |
| RM_UT_388 | `test_sync_tags_pinned_digest_before_distribution` | The catalog tag is set on the synced digest and verified before publication. |
| RM_UT_389 | `test_sync_reports_mismatch_when_rollback_fails` | A failed automatic removal still fails the image as a digest mismatch. |
| RM_UT_390 | `test_sync_unknown_digest_state_changes_nothing` | Unreadable digest state fails the image without changing Pulp. |
| RM_UT_391 | `test_rollback_keeps_earlier_tags_of_existing_image` | Only the failed repository version is destroyed; earlier tags stay. |
| RM_UT_392 | `test_rollback_removes_new_failed_tag_from_remote` | A failed tag with no earlier copy is removed from the remote include list. |
| RM_UT_393 | `test_rollback_never_leaves_remote_without_tags` | The remote is never left with an empty include list. |
| RM_UT_394 | `test_rollback_deletes_new_image_entirely` | An image whose first sync failed is deleted from Pulp. |
| RM_UT_395 | `test_rollback_requires_known_previous_version` | Without the pre-sync version Pulp is not changed. |
| RM_UT_396 | `test_rollback_stops_when_restore_is_not_confirmed` | An unconfirmed restore does not change the remote. |
| RM_UT_397 | `test_public_digest_mismatch_is_recorded_as_failed` | A public image digest mismatch is recorded as Failed with a digest reason in the mirror index. |
| RM_UT_398 | `test_configured_digest_mismatch_is_recorded_as_failed` | A configured-registry digest mismatch is recorded as Failed. |
| RM_UT_399 | `test_malformed_digest_is_rejected_before_pulp_work` | A malformed digest fails before any download or Pulp change. |
| RM_UT_400 | `test_rollback_moves_serving_distribution_off_failed_version` | A serving distribution is pinned to the previous version, the failed version destroyed, then the distribution follows the repository again. |
| RM_UT_401 | `test_rollback_with_unknown_distribution_changes_nothing` | Unreadable distribution state leaves Pulp unchanged. |
| RM_UT_402 | `test_rollback_without_new_version_removes_failed_tag` | A sync that added no new version destroys no version but removes the failed tag from the remote. |
| RM_UT_403 | `test_digest_mismatch_task_is_shown_as_failed` | The task table shows FAILED for a digest mismatch; the specific outcome stays in the task output. |
| RM_UT_404 | `test_tag_pointing_to_other_manifest_fails_pinned_digest` | A tag pointing to another manifest fails the pin even when the pinned manifest is still stored. |
| RM_UT_405 | `test_tag_pointing_to_pinned_manifest_passes_with_architecture` | The tag's own manifest must carry the pinned digest and the target platform. |
| RM_UT_406 | `test_unreadable_tagged_manifest_is_unknown` | An unreadable tagged manifest is unknown state and never proves the pin. |
| RM_UT_407 | `test_pinned_tag_without_manifest_reference_is_unknown` | A pinned tag without a manifest reference is unknown state, even without an architecture. |
| RM_UT_408 | `test_moved_tag_is_not_reported_ready` | A rerun does not skip a pinned image whose tag points to another manifest. |
| RM_UT_409 | `test_moved_upstream_tag_does_not_block_pinned_digest` | After an upstream tag move, the pinned digest is synced, tagged and published. |
| RM_UT_410 | `test_rollback_reports_failure_when_remote_update_fails` | A failed removal of the failed tag from the remote makes the rollback report failure. |
| RM_UT_411 | `test_rollback_removes_failed_tag_even_with_earlier_copy` | A failed tag is removed from the remote even when Pulp holds an earlier copy of it. |
| RM_UT_412 | `test_malformed_digest_status_carries_error_message` | A malformed digest is recorded as Failed with a specific error message. |
| RM_UT_413 | `test_missing_tag_status_carries_error_message` | An image entry without a tag is recorded as Failed with a specific error message. |
| RM_UT_414 | `test_rollback_without_new_version_keeps_only_tag` | With no new version, the only remote tag is kept and the cleanup is reported incomplete. |
| RM_UT_415 | `test_rollback_without_new_version_reports_update_failure` | With no new version, a failed remote update is reported as incomplete cleanup. |
| RM_UT_416 | `test_rollback_without_new_version_with_absent_tag_is_clean` | With no new version, a failed tag already absent from the remote needs no change. |
| RM_UT_583 | `test_pinned_and_unpinned_entries_for_one_tag_are_rejected` | A tag pinned in one catalog and unpinned in another fails before any Pulp work. |
| RM_UT_572 | `test_pinned_remote_replaces_tag_with_digest` | An existing public remote syncs the pinned digest instead of the tag. |
| RM_UT_573 | `test_pinned_remote_with_digest_present_is_not_updated` | A remote that already syncs the digest and not the tag is unchanged. |
| RM_UT_574 | `test_configured_remote_replaces_pinned_tag_with_digest` | A configured-registry remote swaps the pinned tag for its digest. |
| RM_UT_575 | `test_remote_includes_accept_tag_or_digest_only` | Remote includes are a tag or a digest; a combined `tag@digest` is rejected. |
| RM_UT_576 | `test_failed_local_tag_blocks_distribution` | A pinned digest is not published when its catalog tag cannot be set. |
| RM_UT_577 | `test_pinned_sync_failure_names_digest_and_registry` | A pinned image that is not published fails with digest and registry named, without blaming the registry. |
| RM_UT_584 | `test_authenticated_remote_accepts_pinned_digest_include` | An authenticated remote sends a pinned digest as a remote include. |
| RM_UT_578 | `test_unpinned_sync_verifies_tag_without_tagging` | An image without a digest checks its tag after sync and is never retagged in Pulp. |
| RM_UT_579 | `test_unpinned_public_image_syncs_by_tag` | A public image without a digest validates its upstream tag and adds the tag, not a digest, to the remote. |
| RM_UT_580 | `test_unpinned_configured_image_syncs_by_tag` | A configured-registry image without a digest validates its tag and adds the tag to the remote. |
| RM_UT_581 | `test_unpinned_include_keeps_existing_remote_includes` | Adding a tag without a digest keeps every existing remote include. |
| RM_UT_582 | `test_failed_sync_command_hints_missing_pinned_digest` | Only a failed Pulp sync of a pinned image suggests the registry no longer serves the digest. |
| RM_UT_585 | `test_empty_pinned_sync_names_pulp_container_minimum` | An empty sync of a pinned digest names the pulp_container 2.28.0 minimum; an unpinned image does not. |
| RM_UT_586 | `test_later_context_does_not_run_after_a_failed_context` | A failed catalog context leaves the next OS version unexecuted and logs that it was skipped. |
| RM_UT_587 | `test_every_context_after_the_failed_one_is_skipped` | With three contexts, a failing middle one skips only the last; the first and the failed one ran. |
| RM_UT_588 | `test_summary_is_failed_and_lists_the_skipped_context_as_remaining` | The persisted catalog execution summary is failed and keeps the skipped context as remaining. |
| RM_UT_589 | `test_all_contexts_run_when_none_fails` | Without a failure every context runs, none is skipped and the summary is success. |
## Registry summary

| Suite | Count | Coverage |
|-------|------:|----------|
| `test_artifact_reuse.py` | 6 | Verified immutable reuse and standalone RPM processing |
| `test_catalog_add_merge.py` | 10 | Catalog merge, delete side effects, add CLI and legacy message contracts |
| `test_catalog_compatibility_warnings.py` | 5 | Image tag and repository identifier compatibility warnings |
| `test_catalog_context_halt.py` | 4 | A failed catalog context stops the later OS versions and the summary says so |
| `test_catalog_component_diff.py` | 10 | Component diff sequences, edits, duplicates and legacy replacement |
| `test_catalog_diff_cli.py` | 8 | Diff schema requirements and output collision detection |
| `test_catalog_digest_pinning.py` | 16 | Image digest schema, validation, merge, parser and resolver |
| `test_catalog_schema_prerequisites.py` | 7 | Schema prerequisites, missing library and unreadable schema handling |
| `test_catalog_write_boundary.py` | 12 | Path collision detection, write boundary enforcement and atomic writes |
| `test_cleanup_contract.py` | 27 | Cases 1-6 scope, exact identities, fail-closed state, idempotency and ordering |
| `test_common_vars.py` | 3 | Environment-derived path resolution and fallback |
| `test_container_reconciliation.py` | 52 | Ready/incomplete/unknown state, platform validation, reuse, tag union, digest sync, local tag and mismatch rollback |
| `test_context_resolution.py` | 5 | Cases 1-6 context discovery, ordering and compatibility |
| `test_dataset_generator.py` | 6 | Contained output, explicit inputs, and secret-free overrides |
| `test_dataset_contract.py` | 17 | Consumer, generator, publication, and sync contracts |
| `test_dnf_retry.py` | 7 | Transient-only bounded retries and integrity failures |
| `test_docker_hub_login_retry.py` | 11 | Transient-only bounded Docker Hub login retries |
| `test_error_message_redaction.py` | 9 | Schema/vault/CSV error messages do not echo sensitive content |
| `test_exact_mirror_reconciliation.py` | 13 | Exact mirror sync, safety checks, repomd validation |
| `test_framework_contract.py` | 31 | Commands, public tags, suites, entrypoint imports, filtering and dispatch |
| `test_fvt_policy_helpers.py` | 9 | Policy config keys, Pulp JSON parsing, selected contexts and HTTPS verification |
| `test_input_validation_fail_closed.py` | 17 | Unknown/empty tags fail closed; credential file mapped to a schema; tag guard covers public tags |
| `test_mirror_state.py` | 20 | Rerun/resync selection, checkpoints, ambiguity, corruption, atomic replacement and image digests |
| `test_no_log_counters.py` | 4 | no_log does not mask the package counters of a sync result; secrets stay masked |
| `test_pulp_command_contract.py` | 13 | Central structured argv and allowlisted grammar |
| `test_pulp_container_remote_api.py` | 7 | Authenticated container remote API compatibility |
| `test_pulp_href_validation.py` | 3 | Pulp href allowlist validation: unchanged output and rejection of unsafe values |
| `test_pulp_object_state.py` | 9 | Tri-state Pulp queries, digest reuse and distribution bindings |
| `test_pulp_repo_name_migration_contract.py` | 3 | Pulp repo name migration config and HTTP method contracts |
| `test_repo_file_state.py` | 3 | Atomic, read-only and symlink-safe DNF repo files |
| `test_repo_settings.py` | 7 | Configuration precedence and typed environment values |
| `test_shared_artifact_state.py` | 16 | Integrity-verified reuse, ownership, atomic persistence and Git resolution |
| `test_status_contract.py` | 11 | Multi-version aggregation, version-first endpoints and fail-closed publication |
| `test_vault_in_memory_read.py` | 16 | In-memory vault decryption, error redaction and subprocess safety |
| `test_wget_argument_contract.py` | 5 | wget end-of-options marker and option-like URL rejection (CWE-88) |
| **Total** | **398** | |
