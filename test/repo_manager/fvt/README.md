# Repo Manager Functional Verification Tests

This document is the authoritative test-case registry for
`test/repo_manager/fvt/`. It describes what each test validates and the
condition required for the test to pass.

All test-case IDs and titles are defined centrally in
`library/vars/test_case_vars.py` as `TEST_CASES`. Test files reference
`TC["key"]` to get consistent IDs and display names.

## Test-case ID standard

IDs use `RM_FVT_<PHASE>_<TYPE><SEQ>`:

| Segment | Meaning | Values or example |
|---------|---------|-------------------|
| `RM` | Repo Manager domain | Fixed domain code |
| `FVT` | Functional Verification Test level | Fixed test-level code |
| `PHASE` | Lifecycle phase | `PRECHECK`, `PREPARE`, `EXECUTE`, `REPO_SYNC`, `STATUS`, `CLEANUP`, `CLEANUP_REPOS`, `POLICY`, `USER_REGISTRY`, `CATALOG_GENERATE`, `CATALOG_ADD`, `CATALOG_DELETE`, or `CATALOG_VALIDATE` |
| `TYPE` | Whether the case changes or inspects state | `E` runs a playbook; `V` verifies postconditions |
| `SEQ` | Stable sequence appended to the type | Three digits, starting at `001` |

For example, `RM_FVT_PREPARE_E001` runs the prepare playbook and
`RM_FVT_PREPARE_V001` verifies its first postcondition. The sequence is a
stable identifier, not a global execution position. Execution is controlled
first by lifecycle phase, then by suite, and finally by
`@pytest.mark.order(n)` inside that suite.

## Effective execution order

An untagged `test` runs `precheck`, `prepare`, `execute`, and `status` in
order, then verifies the non-destructive scenarios. Cleanup and catalog
operations require explicit selection. User registry is verification-only.

Policy tests live inside `execute/policy/`.

| Phase | Playbook | Suite directories |
|-------|----------|-------------------|
| precheck | `test_playbook.py` | `config/` |
| prepare | `test_playbook.py` | `pulp/` |
| execute | `test_playbook.py` | `repos/`, `artifacts/`, `policy/` |
| status | `test_playbook.py` | `status/` |
| cleanup | `test_playbook.py` | `cleanup/` |
| cleanup_repos | `test_playbook.py` | `selective/` |
| catalog_generate | `test_playbook.py` | `generate/` |
| catalog_add | `test_playbook.py` | `add/` |
| catalog_delete | `test_playbook.py` | `delete/` |
| catalog_validate | `test_playbook.py` | `validate/` |
| user_registry | `test_playbook.py` | `validation/` |
| endpoint | *(none: the tests run the playbooks themselves)* | `contract/` |
| local_registry | *(none: the tests run the playbooks themselves)* | `lifecycle/` |

## Endpoint contract test cases (ER-REPO-001)

Story `ER-REPO-001-pulp-dual-stack-endpoint-hostname-contract-and-field-names` (Omnia_Spec #1938).
The `endpoint` tag has no deploy step of its own: each test runs the real `repo_manager.yml --tags
precheck` or `--tags status` playbook on the OIM after changing the installed `omnia.env`, the
endpoint or Repo Manager input, `/etc/hosts` or `repo_status.yml`. The module fixture saves those
files first and restores them afterwards, so run it on a lab OIM with Pulp deployed and content
published. The tag is excluded from an untagged run and is selected explicitly:

```bash
./run_validation.sh fvt_repo_manager endpoint test
```

Each run first removes the identity variables the login shell exported, as the profile drop-in
does, so only the values of `omnia.env` apply. When the package index is unreachable from the OIM,
the runner is unaffected (the playbooks do not install packages).

| TC ID | Test | Markers | ER test case and description |
|-------|------|---------|------------------------------|
| RM_FVT_ENDPOINT_V001 | `contract/test_contract.py::test_urls_use_the_oim_hostname` | deploy, functional | TC-FVT-004: every repository URL starts with `https://<hostname>:2225/` and none uses an address |
| RM_FVT_ENDPOINT_V002 | `contract/test_contract.py::test_alias_missing_from_the_certificate_stops_the_run` | deploy, functional | TC-FVT-004, 020: an alias the Pulp certificate lacks stops the run and `repo_status.yml` is unchanged |
| RM_FVT_ENDPOINT_V003 | `contract/test_contract.py::test_endpoint_fields_are_published` | deploy, functional | TC-FVT-006: `hostname` and `ipv6` added; `port` and `certificates` unchanged |
| RM_FVT_ENDPOINT_V004 | `contract/test_contract.py::test_ipv4_only_uses_hostname_urls` | deploy, functional | TC-FVT-021: no OIM IPv6: hostname URLs and an empty `ipv6` |
| RM_FVT_ENDPOINT_V005 | `contract/test_contract.py::test_no_hostname_fails_before_any_change` | deploy, functional | TC-FVT-005, 017, 021: no hostname (dual-stack and IPv4-only) fails naming the input, `repo_status.yml` unchanged |
| RM_FVT_ENDPOINT_V006 | `contract/test_contract.py::test_hostname_resolving_elsewhere_fails` | deploy, functional | TC-FVT-005: a name resolving to `10.0.0.9` fails naming the hostname and both address sets |
| RM_FVT_ENDPOINT_V007 | `contract/test_contract.py::test_invalid_explicit_ipv6_names_field_and_classes` | deploy, functional | TC-FVT-007: `fe80::1`, `::ffff:10.0.0.5`, `fec0::1` and `4000::1` name `pulp_server_ipv6` and the accepted classes |
| RM_FVT_ENDPOINT_V008 | `contract/test_contract.py::test_explicit_ipv6_on_the_admin_interface_replaces_the_oim_ipv6` | deploy, functional | TC-FVT-007: an explicit `fd00::151` passes validation and is the address probed, not the OIM IPv6 |
| RM_FVT_ENDPOINT_V009 | `contract/test_contract.py::test_unbracketed_ipv6_url_is_rejected` | deploy, functional | TC-FVT-008: `https://fd00::95/repo/` fails saying IPv6 literals in URLs must be bracketed |
| RM_FVT_ENDPOINT_V010 | `contract/test_contract.py::test_ipv6_registry_keeps_its_brackets_in_host` | deploy, functional | TC-FVT-008: `base_url: https://[fd00::95]` with port 443 gives `host: [fd00::95]:443` |
| RM_FVT_ENDPOINT_V011 | `contract/test_contract.py::test_new_name_is_accepted_without_a_warning` | deploy, functional | TC-FVT-014: `pulp_server_ipv4` passes without a deprecation warning |
| RM_FVT_ENDPOINT_V012 | `contract/test_contract.py::test_old_name_is_accepted_with_a_deprecation_warning` | deploy, functional | TC-FVT-014: `pulp_server_ip` passes and the warning names `pulp_server_ipv4` |
| RM_FVT_ENDPOINT_V013 | `contract/test_contract.py::test_both_names_with_different_values_fail` | deploy, functional | TC-FVT-015: both names with different values fail naming both |
| RM_FVT_ENDPOINT_V014 | `contract/test_contract.py::test_url_form_changes_on_rerun_and_every_url_answers` | deploy, functional | TC-FVT-017: IP-based URLs are replaced by hostname URLs and every distinct URL answers HTTP 200 over TLS |

Not covered by this suite: TC-FVT-016 (node provisioning with the alias and cluster DNS off, an
Orchestrator and lab case), Pulp bound to an explicit IPv6 (needs a redeploy of the Pulp container),
an alias that the certificate does cover (needs the certificate cleanup and regeneration) and the
image sync from an IPv6 registry (needs a real registry).

## Local user-registry test cases (ER-REPO-001 FR-2.4)

The `user_registry` tag only verifies a registry that someone configured. The `local_registry` tag
creates one: a TLS container of the registry image that is already in the local store, on port 5444,
with a generated CA and a server certificate for the OIM hostname, the admin IPv4 and, when declared,
the admin IPv6, and an image copied from the local alpine image. Nothing is pulled from the network.
The module saves `repo_manager_config.yml` and `repo_status.yml` first and restores them afterwards,
and removes the container and its directory; the cleanup runs even when the creation fails part way.
If an earlier run was interrupted, the suite stops instead of reusing or deleting what it left
(`/var/lib/rm_fvt_registry_state`, `/var/lib/rm_fvt_registry` or the `rm-fvt-registry` container) and
says what to check and remove by hand. The tag is explicit-only:

```bash
./run_validation.sh fvt_repo_manager local_registry test
```

| TC ID | Test | Markers | Description |
|-------|------|---------|-------------|
| RM_FVT_LOCAL_REGISTRY_V001 | `lifecycle/test_local_registry.py::test_registry_is_created_and_answers_over_verified_tls` | deploy, functional | `/v2/` answers 200 by hostname, IPv4 and IPv6 (and over each family), and an untrusted client is refused |
| RM_FVT_LOCAL_REGISTRY_V002 | `lifecycle/test_local_registry.py::test_image_is_pushed_and_listed_by_name_and_address` | deploy, functional | Two tags are pushed and listed by every authority; the manifest digest is readable |
| RM_FVT_LOCAL_REGISTRY_V003 | `lifecycle/test_local_registry.py::test_repo_manager_accepts_the_registry_by_hostname_and_ipv6` | deploy, functional | The precheck passes and `repo_status.yml` shows `host` as `<hostname>:5444` and `[<ipv6>]:5444` |
| RM_FVT_LOCAL_REGISTRY_V004 | `lifecycle/test_local_registry.py::test_existing_user_registry_checks_pass_against_the_registry` | deploy, functional | The section, base_url, reachability, TLS path, duplicate-host and certificate checks of the `user_registry` suite pass |
| RM_FVT_LOCAL_REGISTRY_V005 | `lifecycle/test_local_registry.py::test_pulp_syncs_the_image_from_the_registry` | deploy, functional | Pulp syncs both tags from the hostname URL and from the bracketed IPv6 URL (TC-FVT-008); the remote and repository are removed |
| RM_FVT_LOCAL_REGISTRY_V006 | `lifecycle/test_local_registry.py::test_removing_the_registry_leaves_nothing_behind` | deploy, functional | The container, its directory and its listener are gone |

An IPv6 image reference is not usable with `skopeo`/`podman` (an IPv6 literal is not a valid image
name), so images are pushed by hostname and the IPv6 address is checked through the registry API
and the Pulp sync. Basic authentication is not covered: it needs the Repo Manager credential flow.

## Precheck test cases

These cases confirm that the execution OIM has the required input files and
credentials. Deploy cases run only with the `test` command; `verify` runs
only the verification cases.

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 0 | RM_FVT_PRECHECK_E001 | `test_playbook.py::test_deploy_precheck` | deploy, sanity | Runs `repo_manager.yml --tags precheck`. | Playbook exits successfully. |
| 1 | RM_FVT_PRECHECK_V001 | `config/test_config.py::test_input_config_exists` | sanity, positive | Resolves the input directory on the target. | `repo_manager_config.yml` exists at the runtime input path. |
| 2 | RM_FVT_PRECHECK_V002 | `config/test_config.py::test_endpoint_config_exists` | sanity, positive | Checks the endpoint configuration file. | `repo_manager_endpoint_config.yml` exists at the runtime input path. |
| 3 | RM_FVT_PRECHECK_V003 | `config/test_config.py::test_credentials_present` | sanity, positive | Resolves the domain-credential path on the execution OIM. | Credentials file is present. |
| 4 | RM_FVT_PRECHECK_V004 | `config/test_config.py::test_precheck_no_credentials` | sanity, positive | Validates input without prompting for credentials. | Precheck completes without credential prompting. |

## Prepare test cases

These cases verify the Pulp infrastructure deployed by the `prepare` flow.

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 0 | RM_FVT_PREPARE_E001 | `test_playbook.py::test_deploy_prepare` | deploy, sanity | Runs `repo_manager.yml --tags prepare`. | Playbook exits successfully. |
| 1 | RM_FVT_PREPARE_V001 | `pulp/test_pulp.py::test_pulp_container_running` | sanity, positive | Inspects the Pulp container with Podman. | Pulp container is running. |
| 2 | RM_FVT_PREPARE_V002 | `pulp/test_pulp.py::test_pulp_status_healthy` | sanity, positive | Checks the Pulp health status. | Pulp status reports healthy. |
| 3 | RM_FVT_PREPARE_V003 | `pulp/test_pulp.py::test_pulp_endpoint_reachable` | sanity, positive | Calls the Pulp API status endpoint. | Pulp API endpoint is reachable. |
| 4 | RM_FVT_PREPARE_V004 | `pulp/test_pulp.py::test_pulp_cli_configured` | sanity, positive | Checks the Pulp CLI configuration. | Pulp CLI is configured and functional. |
| 5 | RM_FVT_PREPARE_V005 | `pulp/test_pulp.py::test_pulp_certificates_exist` | functional, positive | Checks Pulp SSL certificate files. | Pulp SSL certificates exist on disk. |
| 6 | RM_FVT_PREPARE_V006 | `pulp/test_pulp.py::test_pulp_cli_repository_list` | sanity, positive | Lists RPM repositories through the Pulp CLI. | Pulp CLI can list RPM repositories. |
| 7 | RM_FVT_PREPARE_V007 | `pulp/test_pulp.py::test_pulp_api_detailed_status` | sanity, positive | Checks Pulp API detailed health (DB, workers, content apps, storage). | All Pulp health components report healthy. |
| 8 | RM_FVT_PREPARE_E002 | `pulp/test_pulp.py::test_collect_credentials` | functional, positive | Verifies the `collect_repo_credentials` role functionality. | Credential collection completes successfully. |
| 9 | RM_FVT_PREPARE_E003 | `pulp/test_pulp.py::test_credential_encryption` | functional, positive | Verifies credential encryption and vault handling. | Credentials are encrypted and vault-managed. |

## Execute test cases

These cases verify the repository download and synchronization performed by
the `execute` flow.

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 0 | RM_FVT_EXECUTE_E001 | `test_playbook.py::test_deploy_execute` | deploy, sanity | Runs `repo_manager.yml --tags execute`. | Playbook exits successfully. |
| 1 | RM_FVT_EXECUTE_V001 | `repos/test_repos.py::test_repo_status_exists` | sanity, positive | Checks for `repo_status.yml` on the target. | `repo_status.yml` is generated. |
| 2 | RM_FVT_EXECUTE_V002 | `repos/test_repos.py::test_repo_status_success` | sanity, positive | Parses the overall status field. | `overall_status` is `success`. |
| 3 | RM_FVT_EXECUTE_V003 | `repos/test_repos.py::test_slurm_custom_repo_present` | sanity, positive | Checks for the SLURM custom repository. | `slurm_custom` repo is present if configured. |
| 4 | RM_FVT_EXECUTE_V004 | `repos/test_repos.py::test_epel_repo_present` | sanity, positive | Checks for the EPEL repository. | `epel` repo is present if configured. |
| 5 | RM_FVT_EXECUTE_V005 | `repos/test_repos.py::test_x86_64_repos_present` | sanity, positive | Checks for x86_64 `baseos` and `appstream` repositories. | x86_64 repos are present if configured. |
| 6 | RM_FVT_EXECUTE_V006 | `repos/test_repos.py::test_file_repos_present` | functional, positive | Checks for file repositories (tarball type). | File repos are present if configured. |
| 7 | RM_FVT_EXECUTE_V007 | `artifacts/test_artifacts.py::test_software_download_status` | sanity, positive | Checks `software.csv` download status per architecture. | Software download status CSV exists and reports results. |
| 8 | RM_FVT_EXECUTE_V008 | `artifacts/test_artifacts.py::test_per_software_package_status` | sanity, positive | Checks per-software `status.csv` for individual package download results. | Per-package status is recorded. |
| 9 | RM_FVT_EXECUTE_V009 | `artifacts/test_artifacts.py::test_pulp_repositories_synced` | sanity, positive | Verifies all RPM repositories have `latest_version_href`. | All RPM repositories show sync indicator. |
| 10 | RM_FVT_EXECUTE_V010 | `artifacts/test_artifacts.py::test_pulp_distributions_published` | sanity, positive | Verifies all RPM distributions are published with repository attachment. | All RPM distributions are published. |
| 11 | RM_FVT_EXECUTE_V011 | `artifacts/test_artifacts.py::test_container_repos_synced` | functional, positive | Verifies all container image repositories are synced. | Container repositories are synced. |
| 12 | RM_FVT_EXECUTE_V012 | `artifacts/test_artifacts.py::test_file_repos_synced` | functional, positive | Verifies all file repositories (tarball, git, etc.) are synced. | File repositories are synced. |
| 13 | RM_FVT_EXECUTE_V013 | `artifacts/test_artifacts.py::test_pulp_content_accessible` | sanity, positive | Verifies RPM content is reachable via HTTPS (`repomd.xml` check). | Pulp-served RPM content is accessible. |
| 14 | RM_FVT_EXECUTE_V014 | `artifacts/test_artifacts.py::test_software_packages_in_pulp` | sanity, positive | Verifies all RPM packages from `software_config.json` are present in Pulp. | All expected software packages are in Pulp. |

## Status test cases

These cases verify the `repo_status.yml` generation performed by the
`status` flow.

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 0 | RM_FVT_STATUS_E001 | `test_playbook.py::test_deploy_status` | deploy, sanity | Runs `repo_manager.yml --tags status`. | Playbook exits successfully. |
| 1 | RM_FVT_STATUS_V001 | `status/test_status.py::test_repo_status_regenerated` | sanity, positive | Checks that `repo_status.yml` is regenerated. | `repo_status.yml` exists after status run. |
| 2 | RM_FVT_STATUS_V002 | `status/test_status.py::test_repo_status_success_after_status` | sanity, positive | Parses the overall status field after regeneration. | `overall_status` is `success`. |

## Cleanup test cases

These cases verify the state after the opt-in `cleanup` flow. Cleanup
requires explicit selection and is excluded from aggregate FVT execution.

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 100 | RM_FVT_CLEANUP_E001 | `test_playbook.py::test_deploy_cleanup` | deploy, sanity | Runs `repo_manager.yml --tags cleanup_pulp`. | Cleanup playbook exits successfully. |
| 101 | RM_FVT_CLEANUP_V001 | `cleanup/test_verify_cleanup.py::test_pulp_container_removed` | sanity, positive | Searches Podman for the Pulp container. | Pulp container is removed. |
| 102 | RM_FVT_CLEANUP_V002 | `cleanup/test_verify_cleanup.py::test_pulp_cli_preserved` | sanity, positive | Checks the managed Pulp CLI executable. | Managed Pulp CLI remains executable. |
| 103 | RM_FVT_CLEANUP_V003 | `cleanup/test_verify_cleanup.py::test_pulp_directories_removed` | functional, positive | Checks the Pulp data directories. | Pulp directories are removed. |

## Selective cleanup test cases

These cases verify explicit, exact repository cleanup and state invalidation.
They require explicit selection with the `destructive` marker.

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 0 | RM_FVT_CLEANUP_REPOS_E001 | `test_playbook.py::test_deploy_cleanup_repos` | deploy, destructive | Removes an explicitly authorized exact RPM repository. | Cleanup playbook exits successfully for the named repository. |
| 1 | RM_FVT_CLEANUP_REPOS_V001 | `selective/test_selective_cleanup.py::test_exact_repository_is_absent` | destructive | Distinguishes verified absence from endpoint failure. | Target repository is absent and Pulp endpoint remains healthy. |
| 2 | RM_FVT_CLEANUP_REPOS_V002 | `selective/test_selective_cleanup.py::test_selective_cleanup_invalidates_repo_status` | destructive | Verifies stale consumer output is invalidated. | Stale consumer URLs are removed after verified cleanup. |
| 3 | RM_FVT_CLEANUP_REPOS_V003 | `selective/test_selective_cleanup.py::test_cleanup_status_records_success` | destructive | Verifies one exact successful cleanup result. | Cleanup CSV records the requested identity successfully. |

## Policy test cases (`execute/policy/`)

These cases verify repository policy configurations. Policy tests are a
verification-only suite within the `execute/` tag directory.

### Priority order (`execute/policy/test_priority_order.py`)

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 1 | RM_FVT_POLICY_V001 | `test_per_repo_policy_overrides_global` | sanity, positive | Per-repo policy should override global `repo_config`. | Per-repo policy wins over global setting. |
| 2 | RM_FVT_POLICY_V002 | `test_per_repo_caching_overrides_global` | sanity, positive | Per-repo caching should override global `CACHING_POLICY`. | Per-repo caching wins over global setting. |
| 3 | RM_FVT_POLICY_V003 | `test_per_repo_complete_override` | sanity, positive | Per-repo should completely override global settings. | Complete per-repo override applies. |

### Partial override (`execute/policy/test_partial_override.py`)

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 4 | RM_FVT_POLICY_V004 | `test_per_repo_policy_only` | sanity, positive | Per-repo policy only; caching from global. | Mixed policy/global resolution works. |
| 5 | RM_FVT_POLICY_V005 | `test_per_repo_caching_only` | sanity, positive | Per-repo caching only; policy from global. | Mixed caching/global resolution works. |
| 6 | RM_FVT_POLICY_V006 | `test_empty_per_repo_config` | sanity, positive | Empty per-repo config should use global settings. | Global settings apply when per-repo is empty. |

### Policy combinations (`execute/policy/test_policy_combinations.py`)

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 7 | RM_FVT_POLICY_V007 | `test_policy_always_caching_false` | sanity, positive | `policy: always + caching: false = immediate`. | Pulp policy resolves to `immediate`. |
| 8 | RM_FVT_POLICY_V008 | `test_policy_always_caching_true` | sanity, positive | `policy: always + caching: true = on_demand`. | Pulp policy resolves to `on_demand`. |
| 9 | RM_FVT_POLICY_V009 | `test_policy_partial_caching_false` | sanity, positive | `policy: partial + caching: false = streamed`. | Pulp policy resolves to `streamed`. |
| 10 | RM_FVT_POLICY_V010 | `test_policy_partial_caching_true` | sanity, positive | `policy: partial + caching: true = on_demand`. | Pulp policy resolves to `on_demand`. |

### Repo types (`execute/policy/test_repo_types.py`)

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 11 | RM_FVT_POLICY_V011 | `test_subscription_repo_per_repo_override` | sanity, positive | Subscription repos should support per-repo overrides. | Per-repo overrides apply to subscription repos. |
| 12 | RM_FVT_POLICY_V012 | `test_url_repo_per_repo_override` | sanity, positive | URL repos should support per-repo overrides. | Per-repo overrides apply to URL repos. |
| 13 | RM_FVT_POLICY_V013 | `test_subscription_and_url_identical_behavior` | sanity, positive | Subscription and URL repos should behave identically. | Identical policy resolution for both repo types. |

### Pulp mode (`execute/policy/test_pulp_mode.py`)

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 14 | RM_FVT_POLICY_V014 | `test_pulp_mode_in_repo_status` | sanity, positive | `repo_status.yml` should reflect correct Pulp mode. | Effective Pulp mode is correctly resolved. |
| 15 | RM_FVT_POLICY_V015 | `test_actual_pulp_repository_policy` | sanity, positive | Actual Pulp repository should have correct policy. | Valid Pulp policy combinations are enforced. |
| 16 | RM_FVT_POLICY_V016 | `test_disk_space_savings` | sanity, positive | On-demand repos should save disk space. | On-demand policy selection applies. |

### Integration Pulp policies (`execute/policy/test_integration_pulp_policies.py`)

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 17 | RM_FVT_POLICY_V017 | `test_pulp_remote_policy_matches_config` | sanity, positive | Actual Pulp remote policy should match resolved configuration. | Pulp remote policy matches configuration. |
| 18 | RM_FVT_POLICY_V018 | `test_pulp_remote_policy_immediate_mode` | sanity, positive | Repos with `always+false` should have `immediate` policy. | Immediate policy applies in Pulp. |
| 19 | RM_FVT_POLICY_V019 | `test_pulp_remote_policy_on_demand_mode` | sanity, positive | Repos with `partial+true` should have `on_demand` policy. | On-demand policy applies in Pulp. |
| 20 | RM_FVT_POLICY_V020 | `test_multiple_repos_policy_resolution` | sanity, positive | Multiple repos should have correct Pulp policies. | Every deployed repo has the correct Pulp policy. |
| 21 | RM_FVT_POLICY_V021 | `test_pulp_repository_exists` | sanity, positive | Pulp repositories should exist for configured repos. | Every deployed Pulp repository exists. |

## User registry test cases

### Validation tests (`validation/test_validation.py`)

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 0 | RM_FVT_USER_REGISTRY_E001 | `test_playbook.py::test_deploy_user_registry` | deploy, sanity | Deploy validation playbook (includes registry checks). | Playbook exits successfully. |
| 1 | RM_FVT_USER_REGISTRY_V001 | `validation/test_validation.py::test_user_registry_section_exists` | sanity, positive | Verify registries section exists in config. | `registries` section exists in `repo_manager_config.yml`. |
| 2 | RM_FVT_USER_REGISTRY_V002 | `validation/test_validation.py::test_user_registry_structure_valid` | sanity, positive | Verify registry entries have valid structure. | Registry entries have required fields. |
| 3 | RM_FVT_USER_REGISTRY_V003 | `validation/test_validation.py::test_user_registry_base_url_valid` | sanity, positive | Verify `base_url` is valid HTTP(S) origin. | All registry `base_url` values are valid origins. |
| 4 | RM_FVT_USER_REGISTRY_V004 | `validation/test_validation.py::test_user_registry_reachable` | functional, positive | Verify configured registries are reachable. | All configured registries respond. |
| 5 | RM_FVT_USER_REGISTRY_V005 | `validation/test_validation.py::test_user_registry_tls_cert_paths_valid` | functional, positive | Verify TLS certificate paths exist on disk. | TLS cert paths exist on target. |
| 6 | RM_FVT_USER_REGISTRY_V006 | `validation/test_validation.py::test_user_registry_tls_pair_consistent` | sanity, positive | Verify client cert and key configured together. | Client cert and key are paired correctly. |
| 7 | RM_FVT_USER_REGISTRY_V007 | `validation/test_validation.py::test_user_registry_auth_type_valid` | sanity, positive | Verify auth type is `none` or `basic`. | Auth type is a valid value. |
| 8 | RM_FVT_USER_REGISTRY_V008 | `validation/test_validation.py::test_user_registry_credentials_present` | functional, positive | Verify credentials for basic auth registries. | Credentials exist for basic-auth registries. |
| 9 | RM_FVT_USER_REGISTRY_V009 | `validation/test_validation.py::test_user_registry_distributions` | functional, positive | Verify Pulp container distributions exist for user registries. | Pulp distributions exist for configured registries. |
| 10 | RM_FVT_USER_REGISTRY_V010 | `validation/test_validation.py::test_user_registry_remotes_in_pulp` | functional, positive | Verify Pulp container remotes are created for user registries. | Pulp remotes exist for configured registries. |
| 11 | RM_FVT_USER_REGISTRY_V011 | `validation/test_validation.py::test_user_registry_auth_credentials_valid` | functional, positive | Verify registry authenticates with vault credentials. | Registry authentication succeeds. |
| 12 | RM_FVT_USER_REGISTRY_V012 | `validation/test_validation.py::test_user_registry_no_duplicate_hosts` | sanity, positive | Verify no duplicate registry host entries. | No duplicate hosts in configuration. |
| 13 | RM_FVT_USER_REGISTRY_V013 | `validation/test_validation.py::test_user_registry_https_cert_cn_valid` | functional, positive | Verify HTTPS certificates have valid CN/SAN. | Certificate CN/SAN matches registry host. |

## Catalog test cases

Each catalog operation is its own tag directory with `test_playbook.py`.

### Catalog generate (`catalog_generate/`)

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 0 | RM_FVT_CATALOG_GENERATE_E001 | `test_playbook.py::test_deploy_catalog_generate` | deploy, sanity | Deploy the `catalog_generate` operation. | Playbook exits successfully. |
| 0 | RM_FVT_CATALOG_GENERATE_V001 | `generate/test_generate.py::test_catalog_input_dir_exists` | sanity, positive | Verify catalog input directory exists. | Input directory exists on target. |
| 1 | RM_FVT_CATALOG_GENERATE_V002 | `generate/test_generate.py::test_catalog_file_exists` | sanity, positive | Verify catalog file exists after generate. | Catalog JSON file is created. |
| 2 | RM_FVT_CATALOG_GENERATE_V003 | `generate/test_generate.py::test_catalog_structure_valid` | sanity, positive | Verify catalog structure is valid. | Catalog has valid JSON structure. |
| 3 | RM_FVT_CATALOG_GENERATE_V004 | `generate/test_generate.py::test_catalog_functional_layers` | sanity, positive | Verify catalog has functional layers. | Functional layers are present. |
| 4 | RM_FVT_CATALOG_GENERATE_V005 | `generate/test_generate.py::test_catalog_groups` | sanity, positive | Verify catalog has groups. | Groups are present. |
| 5 | RM_FVT_CATALOG_GENERATE_V006 | `generate/test_generate.py::test_catalog_packages` | sanity, positive | Verify catalog has packages. | Packages are present. |
| 6 | RM_FVT_CATALOG_GENERATE_V007 | `generate/test_generate.py::test_catalog_log_file_exists` | deploy, functional, positive | Verify catalog log file exists. | Log file is created. |

### Catalog add (`catalog_add/`)

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 0 | RM_FVT_CATALOG_ADD_E001 | `test_playbook.py::test_deploy_catalog_add` | deploy, sanity | Deploy `catalog_add` playbook. | Playbook exits successfully. |
| 1 | RM_FVT_CATALOG_ADD_V001 | `add/test_add.py::test_catalog_add_operation_completed` | sanity, positive | Verify catalog add operation completed successfully. | Add operation succeeds. |
| 2 | RM_FVT_CATALOG_ADD_V002 | `add/test_add.py::test_catalog_structure_valid_after_add` | functional, positive | Verify catalog structure still valid after add. | Catalog structure remains valid. |
| 3 | RM_FVT_CATALOG_ADD_V003 | `add/test_add.py::test_catalog_has_functional_layers_after_add` | functional, positive | Verify catalog has functional layers after add. | Functional layers are present. |
| 4 | RM_FVT_CATALOG_ADD_V004 | `add/test_add.py::test_catalog_has_groups_after_add` | functional, positive | Verify catalog has groups after add. | Groups are present. |
| 5 | RM_FVT_CATALOG_ADD_V005 | `add/test_add.py::test_catalog_has_packages_after_add` | functional, positive | Verify catalog has packages after add. | Packages are present. |

### Catalog delete (`catalog_delete/`)

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 0 | RM_FVT_CATALOG_DELETE_E001 | `test_playbook.py::test_deploy_catalog_delete` | deploy, sanity | Deploy `catalog_delete` playbook. | Playbook exits successfully. |
| 1 | RM_FVT_CATALOG_DELETE_V001 | `delete/test_delete.py::test_catalog_delete_operation_completed` | sanity, positive | Verify catalog delete operation completed successfully. | Delete operation succeeds. |
| 2 | RM_FVT_CATALOG_DELETE_V002 | `delete/test_delete.py::test_catalog_structure_valid_after_delete` | functional, positive | Verify catalog structure still valid after delete. | Catalog structure remains valid. |
| 3 | RM_FVT_CATALOG_DELETE_V003 | `delete/test_delete.py::test_catalog_has_functional_layers_after_delete` | functional, positive | Verify catalog still has functional layers after delete. | Functional layers are present. |
| 4 | RM_FVT_CATALOG_DELETE_V004 | `delete/test_delete.py::test_catalog_has_groups_after_delete` | functional, positive | Verify catalog still has groups after delete. | Groups are present. |

### Catalog validate (`catalog_validate/`)

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 0 | RM_FVT_CATALOG_VALIDATE_E001 | `test_playbook.py::test_deploy_catalog_validate` | deploy, sanity | Deploy `catalog_validate` playbook. | Playbook exits successfully. |
| 1 | RM_FVT_CATALOG_VALIDATE_V001 | `validate/test_validate.py::test_catalog_validation_completed` | sanity, positive | Verify catalog validation completed successfully. | Validation completes. |
| 2 | RM_FVT_CATALOG_VALIDATE_V002 | `validate/test_validate.py::test_catalog_validation_log_exists` | deploy, functional, positive | Verify catalog validation log file exists. | Log file exists. |
| 3 | RM_FVT_CATALOG_VALIDATE_V003 | `validate/test_validate.py::test_catalog_still_valid_after_validation` | functional, positive | Verify catalog file still valid after validation. | Catalog remains valid. |

## Registry summary

| Phase | Execution IDs | Verification IDs | Total | Notes |
|-------|---------------|------------------|-------|-------|
| Precheck | `RM_FVT_PRECHECK_E001` | `RM_FVT_PRECHECK_V001`--`V004` | 5 | Input/credential validation. |
| Prepare | `RM_FVT_PREPARE_E001`--`E003` | `RM_FVT_PREPARE_V001`--`V007` | 10 | Pulp infrastructure. |
| Execute | `RM_FVT_EXECUTE_E001` | `RM_FVT_EXECUTE_V001`--`V014` + `POLICY_V001`--`V021` | 36 | Repos, artifacts, policy. |
| Repo sync | `RM_FVT_REPO_SYNC_E001` | `RM_FVT_REPO_SYNC_V001`--`V007` | 8 | Catalog exact-mirror reconciliation. |
| Status | `RM_FVT_STATUS_E001` | `RM_FVT_STATUS_V001`--`V002` | 3 | Status generation. |
| Cleanup | `RM_FVT_CLEANUP_E001` | `RM_FVT_CLEANUP_V001`--`V003` | 4 | Full Pulp cleanup. |
| Selective cleanup | `RM_FVT_CLEANUP_REPOS_E001` | `RM_FVT_CLEANUP_REPOS_V001`--`V003` | 4 | Exact repository cleanup. |
| Catalog generate | `RM_FVT_CATALOG_GENERATE_E001` | `RM_FVT_CATALOG_GENERATE_V001`--`V007` | 8 | Catalog generation. |
| Catalog add | `RM_FVT_CATALOG_ADD_E001` | `RM_FVT_CATALOG_ADD_V001`--`V005` | 6 | Catalog add. |
| Catalog delete | `RM_FVT_CATALOG_DELETE_E001` | `RM_FVT_CATALOG_DELETE_V001`--`V004` | 5 | Catalog delete. |
| Catalog validate | `RM_FVT_CATALOG_VALIDATE_E001` | `RM_FVT_CATALOG_VALIDATE_V001`--`V003` | 4 | Catalog validate operation. |
| User registry | `RM_FVT_USER_REGISTRY_E001` | `RM_FVT_USER_REGISTRY_V001`--`V013` | 14 | User registry validation. |
| **Total FVT** | | | **107** | |

## Execution commands

Run from `test/repo_manager/`:

```bash
# Deploy and verify one lifecycle phase
./run_validation.sh fvt_repo_manager precheck test
./run_validation.sh fvt_repo_manager prepare test
./run_validation.sh fvt_repo_manager execute test
./run_validation.sh fvt_repo_manager status test

# Run the complete non-destructive lifecycle
./run_validation.sh fvt_repo_manager test

# Verify without running playbooks
./run_validation.sh fvt_repo_manager verify

# Focused verification
./run_validation.sh fvt_repo_manager user_registry test

# Catalog operations (each is its own tag)
./run_validation.sh fvt_repo_manager catalog_generate test
./run_validation.sh fvt_repo_manager catalog_add test
./run_validation.sh fvt_repo_manager catalog_delete test
./run_validation.sh fvt_repo_manager catalog_validate test

# Destructive flows; run only when explicit
./run_validation.sh fvt_repo_manager cleanup test --marker destructive
REPO_MANAGER_TEST_CLEANUP_REPO=x86_64_rhel_10.0_test_repo \
  ./run_validation.sh fvt_repo_manager cleanup_repos test --marker destructive
```

`verify` never executes a playbook. The untagged form excludes cleanup and
deploy cases. Cleanup scenarios run only when explicitly selected.
