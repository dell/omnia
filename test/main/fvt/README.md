# Test Cases — Omnia Main FVT

All test case IDs follow `MAIN_FVT_<PHASE>_<TYPE><SEQ>`, where `E` identifies
an execution test and `V` identifies a verification test. IDs are maintained
centrally in `library/vars/test_case_vars.py`.

Each result uses a concise summary plus structured key/value details. The
terminal, JSON report, and HTML report therefore expose the same test-case ID,
command or resolved path, expected result, and observed result without printing
credentials or unnecessarily dumping complete command output.

## Deploy / Verify / Cleanup Architecture

Every scenario follows a three-phase pattern:

| Phase | What it does | Marker | When it runs |
|-------|-------------|--------|--------------|
| `deploy` | **Executes** the actual omnia.sh command (setup, init, run). Changes state. | `@pytest.mark.deploy` | Step 1 |
| `verify` | **Checks results** after deploy. Read-only — inspects files, dirs, env vars. | *(no marker)* | Step 2 |
| `cleanup` | **Tears down** state (e.g. `--cleanup`). Must be explicitly requested. | `@pytest.mark.cleanup` | Explicit only |

`sanity` is reserved for positive, repeat-safe baseline checks. Negative input
and error-handling cases use `regression`; force/reinstall and extended rerun
cases use `functional` and, when they change state, `deploy`.

Aggregate execution follows the production dependency order:
`setup → init → precheck → validate → cli → omnia_cli`. Within each scenario,
`@pytest.mark.order(n)` determines the test order. Cleanup is excluded from
aggregate runs and executes only when explicitly selected.

Usage:

```bash
# Full flow: execute positive lifecycle cases once, then verify all FVTs
./run_validation.sh fvt_main test

# Verify every FVT scenario in one pytest session
./run_validation.sh fvt_main verify

# Execute and verify one scenario
./run_validation.sh fvt_main setup test

# Run cleanup explicitly (never automatic), then verify it
./run_validation.sh fvt_main cleanup test
```

### Intelligent Skip Logic

Setup (`--setup-venv`) and cleanup (`--cleanup`) are destructive — they
modify or destroy the omnia production venv at `OMNIA_VENV_PATH`.

If the test runner is activated **from that same venv** (e.g. the user ran
`source /opt/omnia/venv/bin/activate`), these operations would destroy the
interpreter running the tests, causing a hang.

The `is_running_from_omnia_venv()` helper detects this and **automatically
skips** setup and cleanup with a clear message. When tests run with the
baremetal test installation, another active venv, or the optional test harness
venv (`test/main/.venv`), all operations execute normally.

`./setup_env.sh` installs test dependencies with `pip --user` by default. Use
`./setup_env.sh --venv` only when an isolated `test/main/.venv` is preferred.
The Omnia production venv remains owned by `omnia.sh --setup-venv`.

---

## setup/podman_ipv6 (ER-MAIN-002 FR-2.3, FR-3.1, FR-3.2)

Story `ER-MAIN-002-oim-dual-stack-identity-contract-container-network-and-enablement`
(dell/omnia#5958, Omnia_Spec#1927). Each test runs the real
`omnia.sh --setup-venv --deps-only` with standard input closed, piped or on a
terminal (`script`), and changes only state that the module fixture saved first
and restores afterwards: the Podman network file, `/etc/omnia/omnia.env`,
`/etc/hosts` and the IPv6 forwarding sysctl. Run it on a lab OIM (ENV-01) that
declares `SYSTEM_ADMIN_NIC_IPV6`; the tests skip when none is declared.

| TC ID | Test | Suite | Markers | ER test case and description |
|-------|------|-------|---------|------------------------------|
| MAIN_FVT_PODMAN_V001 | `test_subnet_added_after_confirmation` | podman_ipv6/ | deploy, functional | TC-FVT-010: IPv6 subnet fd00:88::/64 added after a terminal `y`, IPv4 kept |
| MAIN_FVT_PODMAN_V002 | `test_prompt_declined` | podman_ipv6/ | deploy, functional | TC-FVT-010: Declined prompt leaves the network unchanged and says so |
| MAIN_FVT_PODMAN_V003 | `test_non_interactive_skips_prompt` | podman_ipv6/ | deploy, functional | TC-FVT-010: Closed or piped stdin never enables IPv6; summary line printed |
| MAIN_FVT_PODMAN_V004 | `test_prompt_warns_about_side_effects` | podman_ipv6/ | deploy, functional | TC-FVT-010: Prompt warns about forwarding, Router Advertisement and redeploy |
| MAIN_FVT_PODMAN_V005 | `test_existing_subnet_needs_no_prompt` | podman_ipv6/ | deploy, functional | TC-FVT-010: Enabled network: no prompt, file unchanged |
| MAIN_FVT_PODMAN_V006 | `test_fixed_subnet_without_env_key` | podman_ipv6/ | deploy, functional | TC-FVT-010: Fixed subnet, no omnia.env override key |
| MAIN_FVT_PODMAN_V007 | `test_overlapping_prefix_fails` | podman_ipv6/ | deploy, functional | TC-FVT-011: Overlapping admin /64 fails naming both prefixes, network unchanged |
| MAIN_FVT_PODMAN_V008 | `test_subnet_retained_when_ipv6_removed` | podman_ipv6/ | deploy, functional | TC-FVT-011: IPv6 removed: subnet retained, residual-exposure advisory |
| MAIN_FVT_PODMAN_V009 | `test_no_router_advertisement_service` | podman_ipv6/ | deploy, functional | TC-FVT-012: No Router Advertisement daemon running after setup |
| MAIN_FVT_PODMAN_V010 | `test_published_port_answers_over_ipv6` | podman_ipv6/ | deploy, functional | TC-FVT-012: Throwaway published port answers over IPv6 from forwarding 0 |
| MAIN_FVT_PODMAN_V011 | `test_ipv4_only_setup_unchanged` | podman_ipv6/ | deploy, functional | TC-FVT-013: No IPv6 value: no new message, network unchanged |
| MAIN_FVT_PODMAN_V012 | `test_empty_value_treated_as_absent` | podman_ipv6/ | deploy, functional | TC-FVT-013: Empty value treated as absent and exported empty |
| MAIN_FVT_PODMAN_V013 | `test_enable_dual_stack` | podman_ipv6/ | deploy, functional | TC-FVT-014: Add the value and confirm: dual-stack, domains receive IPv6 |
| MAIN_FVT_PODMAN_V014 | `test_disable_dual_stack` | podman_ipv6/ | deploy, functional | TC-FVT-014: Remove the value: empty export, subnet kept, advisory |
| MAIN_FVT_PODMAN_V015 | `test_network_file_absent` | podman_ipv6/ | deploy, functional | TC-FVT-017: podman.json absent: created with both subnets |
| MAIN_FVT_PODMAN_V016 | `test_existing_foreign_subnet_accepted` | podman_ipv6/ | deploy, functional | TC-FVT-017: Foreign IPv6 subnet accepted as is, no prompt |
| MAIN_FVT_PODMAN_V017 | `test_podman_keeps_ipv4_subnet` | podman_ipv6/ | sanity | Read-only: default Podman network keeps its IPv4 subnet |
| MAIN_FVT_PODMAN_V018 | `test_ipv6_flag_matches_subnets` | podman_ipv6/ | sanity | Read-only: `ipv6_enabled` matches the presence of an IPv6 subnet |
| MAIN_FVT_PODMAN_V019 | `test_no_router_advertisement_daemon` | podman_ipv6/ | sanity | Read-only: no radvd, dnsmasq-ra or rtadvd running |
| MAIN_FVT_PODMAN_V020 | `test_env_has_no_subnet_override_key` | podman_ipv6/ | sanity | Read-only: omnia.env has no Podman subnet override key |
| MAIN_FVT_PODMAN_V021 | `test_declared_ipv6_is_valid` | podman_ipv6/ | sanity | Read-only: declared admin IPv6 is global/unique-local and outside fd00:88::/64 (skipped when none declared) |
| MAIN_FVT_PODMAN_V022 | `test_flag_only_network_is_prompted_and_repaired` | podman_ipv6/ | deploy, functional | TC-FVT-010: Flag-only network (`ipv6_enabled`, no IPv6 subnet): the note names it, a `n` leaves it, a `y` adds the subnet |

The "domain precheck fails" scenario of TC-FVT-010 and the "domain outputs match
the IPv4-only release" scenario of TC-FVT-013 belong to the repo_manager,
image_build_manager and orchestrator suites.

```bash
./run_validation.sh fvt_main setup test --suite podman_ipv6 --marker functional
```

---

## setup/identity (ER-MAIN-002 FR-1.1, FR-1.2, FR-2.1, FR-2.2, FR-4.1)

Stories `ER-MAIN-002-oim-dual-stack-identity-contract-oim-identity-and-self-resolution`
and the documentation Story (dell/omnia#5958). Each test runs the real
`omnia.sh --setup-venv --deps-only` (or `omnia-cli`) after changing the installed
`omnia.env`, `/etc/hosts` or the Podman network file; the module fixture saves
those first and restores them afterwards. Setup failures are checked before any
change (the Podman network and `/etc/hosts` stay byte-identical). Run it on a lab
OIM (ENV-01) that declares `SYSTEM_ADMIN_NIC_IPV6`; the IPv6 cases skip when none
is declared. Two cases move an address to a dummy interface (`omniafvt0`), which
the test removes again.

| TC ID | Test | Suite | Markers | ER test case and description |
|-------|------|-------|---------|------------------------------|
| MAIN_FVT_IDENTITY_V001 | `test_valid_address_passes` | identity/ | deploy, functional | TC-FVT-001: Valid admin IPv6 passes, also written in a non-canonical form; shown as verified |
| MAIN_FVT_IDENTITY_V002 | `test_address_on_another_interface_rejected` | identity/ | deploy, regression | TC-FVT-002: Address on another interface fails naming the admin interface |
| MAIN_FVT_IDENTITY_V003 | `test_rejected_classes` | identity/ | deploy, regression | TC-FVT-002: Link-local, loopback, IPv4-mapped, site-local and reserved addresses fail with the accepted classes |
| MAIN_FVT_IDENTITY_V004 | `test_malformed_address_rejected` | identity/ | deploy, regression | TC-FVT-003: Malformed value fails naming the variable and the value |
| MAIN_FVT_IDENTITY_V005 | `test_canonical_name_derived` | identity/ | deploy, functional | TC-FVT-004: `<hostname>.<domain>` derived and shown as FQDN |
| MAIN_FVT_IDENTITY_V006 | `test_invalid_domain_label_rejected` | identity/ | deploy, regression | TC-FVT-004: Domain `omnia_test` fails as an invalid DNS label |
| MAIN_FVT_IDENTITY_V007 | `test_hostname_mismatch_blocks_setup` | identity/ | deploy, regression | TC-FVT-005: A hostname that differs from the host fails with the existing error |
| MAIN_FVT_IDENTITY_V008 | `test_every_run_receives_the_identity` | identity/ | functional | TC-FVT-006: `omnia.sh` and `omnia-cli` export the same name, IPv4 and IPv6 |
| MAIN_FVT_IDENTITY_V009 | `test_contract_carries_no_credentials` | identity/ | functional | TC-FVT-006: No credential-like variable in the contract |
| MAIN_FVT_IDENTITY_V010 | `test_edited_environment_stops_omnia_cli` | identity/ | deploy, regression | TC-FVT-007: IPv6 moved off the admin interface stops `omnia-cli` with the setup error |
| MAIN_FVT_IDENTITY_V011 | `test_managed_entries_resolve_and_are_idempotent` | identity/ | deploy, functional | TC-FVT-008: One marked line per family, resolved by the OIM; a rerun adds none |
| MAIN_FVT_IDENTITY_V012 | `test_matching_operator_line_kept` | identity/ | deploy, functional | TC-FVT-008: Matching operator lines (IPv4, other IPv6 spelling, zero-padded with alias) kept; only the other family added |
| MAIN_FVT_IDENTITY_V013 | `test_conflicting_operator_line_stops_setup` | identity/ | deploy, regression | TC-FVT-009: Wrong address and canonical name only as a later alias stop setup, `/etc/hosts` unchanged |
| MAIN_FVT_IDENTITY_V014 | `test_ipv6_removed_leaves_the_ipv4_entry` | identity/ | deploy, functional | TC-FVT-009: IPv6 removed: only the IPv4 managed entry remains |
| MAIN_FVT_IDENTITY_V015 | `test_two_disagreeing_lines_are_both_named` | identity/ | deploy, regression | TC-FVT-019: Both disagreeing lines named, `/etc/hosts` unchanged |
| MAIN_FVT_IDENTITY_V016 | `test_several_errors_are_reported_together` | identity/ | deploy, regression | TC-FVT-018: Invalid IPv6 and invalid domain reported in one run with the error count |
| MAIN_FVT_IDENTITY_V017 | `test_customer_pages_document_the_contract` | identity/ | functional | TC-FVT-015: `omnia-env.md`, `omnia-setup.md` and `omnia-cli.md` document the contract and every setup error |

The "domain endpoint override takes precedence" scenario of TC-FVT-006 belongs to
the repo_manager suite (`pulp_server_hostname` precedence).

Notes for running it:

- `omnia.sh --setup-venv` upgrades pip in the Omnia venv. When the package index is
  not reachable from the OIM, run the suite with `PIP_NO_INDEX=1` so that step finds the
  installed versions instead of waiting for the network.
- `omnia-cli` lets an exported identity variable win over the installed file, and a
  login shell exports them from `/etc/profile.d/omnia-env.sh`; the test that edits the
  installed file therefore removes them from the `omnia-cli` environment.
- Use `--order-scope=module` so the two suites do not interleave their lab-state
  fixtures.

```bash
./run_validation.sh fvt_main setup test --suite identity --marker functional
```

---

## setup (omnia.sh --setup-venv)

| TC ID | Test | Suite | Markers | Description |
|-------|------|-------|---------|-------------|
| MAIN_FVT_SETUP_E001 | `test_deploy_setup_venv` | *(root)* | deploy, sanity | Deploy omnia.sh --setup-venv --deps-only |
| MAIN_FVT_SETUP_V001 | `test_env_file_installed` | environment/ | sanity | Verify omnia.env installed at /etc/omnia/omnia.env |
| MAIN_FVT_SETUP_V002 | `test_profile_drop_in` | environment/ | sanity | Verify /etc/profile.d/omnia-env.sh exists |
| MAIN_FVT_SETUP_V003 | `test_env_vars_loaded` | environment/ | sanity | Verify environment variables are set after install |
| MAIN_FVT_SETUP_V004 | `test_env_source_validation` | environment/ | regression | Verify env source validation rejects empty SYSTEM_ADMIN_NIC_IPV4 |
| MAIN_FVT_SETUP_V005 | `test_base_dirs_created` | directories/ | sanity | Verify base directories created (.data) |
| MAIN_FVT_SETUP_V006 | `test_activate_helper` | directories/ | sanity | Verify activate-omnia.sh helper script created |
| MAIN_FVT_SETUP_V007 | `test_venv_created` | virtual_environment/ | sanity | Verify Python venv created at OMNIA_VENV_PATH |
| MAIN_FVT_SETUP_V008 | `test_ansible_available` | virtual_environment/ | sanity | Verify ansible is available in venv |
| MAIN_FVT_SETUP_V009 | `test_pip_packages_installed` | virtual_environment/ | sanity | Verify core tooling and the merged requirements from all seven domains, including version constraints |
| MAIN_FVT_SETUP_V010 | `test_galaxy_collections_installed` | virtual_environment/ | sanity | List every installed Galaxy collection with its version |
| MAIN_FVT_EXECUTION_E001 | `test_deploy_setup_deps_only` | lifecycle/ | deploy, functional | Extended dependency-only setup execution |
| MAIN_FVT_EXECUTION_V001 | `test_verify_venv_exists` | lifecycle/ | functional | Verify venv created with Ansible after extended setup |
| MAIN_FVT_EXECUTION_V002 | `test_verify_env_installed` | lifecycle/ | functional | Verify system environment files after extended setup |

---

## init (omnia.sh --init)

| TC ID | Test | Suite | Markers | Description |
|-------|------|-------|---------|-------------|
| MAIN_FVT_INIT_E001 | `test_deploy_init` | *(root)* | deploy, sanity | Deploy omnia.sh --init |
| MAIN_FVT_INIT_V001 | `test_domain_log_dirs` | domain_init/ | sanity | Verify domain log directories created (/var/log/omnia/<domain>/) |
| MAIN_FVT_INIT_V002 | `test_domain_output_dirs` | domain_init/ | sanity | Verify domain output directories created under OMNIA_DATA_PATH |
| MAIN_FVT_INIT_V003 | `test_domain_input_staged_image_build_manager` | domain_init/ | sanity | Verify input files staged for image_build_manager |
| MAIN_FVT_INIT_V004 | `test_domain_input_staged_repo_manager` | domain_init/ | sanity | Verify input files staged for repo_manager |
| MAIN_FVT_INIT_V005 | `test_domain_input_staged_orchestrator` | domain_init/ | sanity | Verify input files staged for orchestrator |
| MAIN_FVT_INIT_V006 | `test_domain_input_staged_discovery` | domain_init/ | sanity | Verify input files staged for discovery |
| MAIN_FVT_INIT_V007 | `test_init_domain_filter` | domain_init/ | deploy, functional | Verify --init with domain filter runs for single domain |
| MAIN_FVT_INIT_V008 | `test_init_force_deps` | domain_init/ | deploy, functional | Verify --init --force-deps forces reinstall |
| MAIN_FVT_EXECUTION_E002 | `test_deploy_init_domain` | lifecycle/ | deploy, functional | Extended Image Build Manager domain initialization |
| MAIN_FVT_EXECUTION_V003 | `test_verify_domain_log_dirs` | lifecycle/ | functional | Verify Image Build Manager log directory after extended init |
| MAIN_FVT_EXECUTION_V004 | `test_verify_domain_input_staged` | lifecycle/ | functional | Verify Image Build Manager inputs after extended init |

---

## cli (argument parsing and error handling)

| TC ID | Test | Suite | Markers | Description |
|-------|------|-------|---------|-------------|
| MAIN_FVT_CLI_E001 | `test_help_output` | *(root)* | deploy, sanity | Verify omnia.sh --help returns usage text |
| MAIN_FVT_CLI_V001 | `test_no_args_shows_help` | commands/ | sanity | Verify omnia.sh with no args shows help |
| MAIN_FVT_CLI_V002 | `test_run_invalid_domain` | commands/ | regression | Verify --run with invalid domain exits with error |
| MAIN_FVT_CLI_V003 | `test_run_no_domain` | commands/ | regression | Verify --run without domain exits with error |
| MAIN_FVT_CLI_V004 | `test_deps_only_in_help` | commands/ | sanity | Verify --deps-only flag appears in help output |
| MAIN_FVT_CLI_V005 | `test_unknown_option` | commands/ | regression | Verify unknown option exits with error |
| MAIN_FVT_CLI_V006 | `test_cleanup_in_help` | commands/ | sanity | Verify --cleanup flag appears in help output |
| MAIN_FVT_CLI_V007 | `test_check_deps_in_help` | commands/ | sanity | Verify --check-deps flag appears in help output |
| MAIN_FVT_CLI_V008 | `test_force_deps_in_help` | commands/ | sanity | Verify --force-deps flag appears in help output |
| MAIN_FVT_CLI_V009 | `test_skip_catalog_in_help` | commands/ | sanity | Verify --skip-catalog flag appears in help output |
| MAIN_FVT_CLI_V010 | `test_force_deps_invalid` | commands/ | regression | Verify --force-deps without -s/-i exits with error |
| MAIN_FVT_CLI_V011 | `test_check_deps_runs` | commands/ | sanity | Verify --check-deps reports aligned dependency versions |
| MAIN_FVT_CLI_V012 | `test_skip_catalog_accepted` | commands/ | deploy, functional | Verify --setup-venv --skip-catalog --deps-only is accepted |
| MAIN_FVT_CLI_V013 | `test_skip_omnia_cli_in_help` | commands/ | sanity | Verify --skip-omnia-cli flag appears in help output |
| MAIN_FVT_CLI_V014 | `test_skip_omnia_cli_accepted` | commands/ | deploy, functional | Verify --setup-venv --skip-omnia-cli --deps-only is accepted |
| MAIN_FVT_CLI_V015 | `test_skip_in_help` | commands/ | sanity | Verify --skip flag appears in help output |
| MAIN_FVT_CLI_V016 | `test_dry_run_in_help` | commands/ | sanity | Verify --dry-run flag appears in help output |
| MAIN_FVT_CLI_V017 | `test_skip_invalid_domain` | commands/ | regression | Verify --skip with invalid domain exits with error |
| MAIN_FVT_CLI_V018 | `test_skip_with_include_error` | commands/ | regression | Verify --skip + explicit domain list is mutually exclusive |
| MAIN_FVT_CLI_V019 | `test_skip_without_init_error` | commands/ | regression | Verify --skip without -s/-i exits with error |
| MAIN_FVT_CLI_V020 | `test_skip_no_args_error` | commands/ | regression | Verify --skip without domain list exits with error |
| MAIN_FVT_CLI_V021 | `test_dry_run_output` | commands/ | sanity | Verify --dry-run shows domain list without executing |
| MAIN_FVT_CLI_V022 | `test_dry_run_with_skip` | commands/ | sanity | Verify --dry-run --skip shows filtered domain list |
| MAIN_FVT_CLI_V023 | `test_dry_run_without_init_error` | commands/ | regression | Verify --dry-run without -s/-i exits with error |

### --prepare-base tests (prepare_base/)

| TC ID | Test | Suite | Markers | Description |
|-------|------|-------|---------|-------------|
| MAIN_FVT_CLI_V024 | `test_prepare_base_in_help` | prepare_base/ | sanity | Verify --prepare-base flag appears in help output |
| MAIN_FVT_CLI_V025 | `test_prepare_base_dry_run` | prepare_base/ | sanity | Verify --prepare-base --dry-run shows domains and phases |
| MAIN_FVT_CLI_V026 | `test_prepare_base_dry_run_skip` | prepare_base/ | sanity | Verify --prepare-base --dry-run --skip filters domains |
| MAIN_FVT_CLI_V027 | `test_prepare_base_skip_invalid` | prepare_base/ | regression | Verify --prepare-base --skip with invalid domain exits with error |
| MAIN_FVT_CLI_V028 | `test_prepare_base_skip_all` | prepare_base/ | sanity | Verify --prepare-base --skip all domains shows no-op message |
| MAIN_FVT_CLI_V029 | `test_prepare_base_dry_run_phases` | prepare_base/ | sanity | Verify --prepare-base --dry-run shows all lifecycle phases (validate, credentials, prepare) |
| MAIN_FVT_CLI_V030 | `test_prepare_base_dry_run_fail_fast_note` | prepare_base/ | sanity | Verify --prepare-base --dry-run shows fail-fast note |
| MAIN_FVT_CLI_V031 | `test_prepare_base_dry_run_domain_order` | prepare_base/ | sanity | Verify --prepare-base --dry-run shows correct domain order (repo_manager -> image_build_manager -> orchestrator) |
| MAIN_FVT_CLI_V032 | `test_prepare_base_dry_run_skip_multiple` | prepare_base/ | sanity | Verify --prepare-base --dry-run --skip with 2 domains leaves only one |
| MAIN_FVT_CLI_V033 | `test_generic_tags_in_help` | tags/ | sanity | Verify omnia.sh help shows generic tags (precheck, validate, prepare, execute, cleanup) |
| MAIN_FVT_CLI_V034 | `test_execution_order_in_help` | tags/ | sanity | Verify execution order in help text |
| MAIN_FVT_CLI_V035 | `test_list_catalogs_versioned_tree` | commands/ | sanity | Execute `--list-catalogs` and verify default, RHEL 10.0, RHEL 10.2, and hybrid selectors are discovered from the nested catalog tree |

---

## omnia_cli (omnia-cli diagnostics tool)

| TC ID | Test | Suite | Markers | Description |
|-------|------|-------|---------|-------------|
| MAIN_FVT_OMNIA_CLI_E001 | `test_cli_help_output` | *(root)* | deploy, sanity | Verify omnia-cli help returns usage text |
| MAIN_FVT_OMNIA_CLI_E002 | `test_cli_version_output` | *(root)* | deploy, sanity | Verify omnia-cli version shows release info |
| MAIN_FVT_OMNIA_CLI_V001 | `test_cli_status_runs` | diagnostics/ | sanity | Verify omnia-cli status runs successfully |
| MAIN_FVT_OMNIA_CLI_V002 | `test_cli_check_runs` | diagnostics/ | sanity | Verify omnia-cli check runs successfully |
| MAIN_FVT_OMNIA_CLI_V003 | `test_cli_status_project_flag` | diagnostics/ | sanity | Verify omnia-cli status --project flag works |
| MAIN_FVT_OMNIA_CLI_V004 | `test_cli_repo_manager` | diagnostics/ | sanity | Verify omnia-cli repo-manager runs |
| MAIN_FVT_OMNIA_CLI_V005 | `test_cli_image_build` | diagnostics/ | sanity | Verify omnia-cli image-build runs |
| MAIN_FVT_OMNIA_CLI_V006 | `test_cli_discovery_status` | diagnostics/ | sanity | Verify omnia-cli discovery runs |
| MAIN_FVT_OMNIA_CLI_V007 | `test_cli_help_repo_manager` | diagnostics/ | sanity | Verify omnia-cli help repo-manager shows domain help |
| MAIN_FVT_OMNIA_CLI_V008 | `test_cli_help_discovery` | diagnostics/ | sanity | Verify omnia-cli help discovery shows domain help |
| MAIN_FVT_OMNIA_CLI_V009 | `test_cli_orchestrator` | diagnostics/ | sanity | Verify omnia-cli orchestrator runs |
| MAIN_FVT_OMNIA_CLI_V010 | `test_cli_telemetry` | diagnostics/ | sanity | Verify omnia-cli telemetry runs |
| MAIN_FVT_OMNIA_CLI_V011 | `test_cli_build_stream` | diagnostics/ | sanity | Verify omnia-cli build-stream runs |
| MAIN_FVT_OMNIA_CLI_V012 | `test_cli_unknown_command` | errors/ | regression | Verify omnia-cli unknown command exits with error |
| MAIN_FVT_OMNIA_CLI_V013 | `test_cli_logs_help` | logs/ | sanity | Verify omnia-cli logs --help runs |
| MAIN_FVT_OMNIA_CLI_V014 | `test_cli_logs_no_opt_omnia_log` | logs/ | sanity | Verify omnia-cli logs searches /var/log/omnia only |
| MAIN_FVT_OMNIA_CLI_V015 | `test_cli_logs_limit` | logs/ | functional | Verify omnia-cli logs --limit flag works |
| MAIN_FVT_OMNIA_CLI_V016 | `test_cli_logs_limit_invalid` | logs/ | regression | Verify omnia-cli logs --limit rejects invalid values |
| MAIN_FVT_OMNIA_CLI_V017 | `test_cli_logs_limit_short` | logs/ | functional | Verify omnia-cli logs -l short form works |

---

## precheck and validate

These scenarios exercise the corresponding generic Image Build Manager tags
through the Main `omnia.sh` entry point.

| TC ID | Test | Suite | Markers | Description |
|-------|------|-------|---------|-------------|
| MAIN_FVT_EXECUTION_E003 | `test_deploy_run_precheck` | precheck/ | deploy, sanity, functional | Execute --run image_build_manager --tags precheck |
| MAIN_FVT_EXECUTION_E004 | `test_deploy_run_validate` | validate/ | deploy, sanity, functional | Execute --run image_build_manager --tags validate |

## cleanup

| TC ID | Test | Suite | Markers | Description |
|-------|------|-------|---------|-------------|
| MAIN_FVT_CLEANUP_E001 | `test_deploy_cleanup` | cleanup/ | deploy, cleanup | Explicit omnia.sh --cleanup (excluded from aggregate runs) |
| MAIN_FVT_CLEANUP_V001 | `test_cleanup_system_env_removed` | cleanup/ | cleanup, sanity | Verify /etc/omnia/omnia.env and /etc/profile.d/omnia-env.sh removed |
| MAIN_FVT_CLEANUP_V002 | `test_cleanup_venv_removed` | cleanup/ | cleanup, sanity | Verify the Omnia venv (OMNIA_VENV_PATH) removed |
| MAIN_FVT_CLEANUP_V003 | `test_cleanup_cli_removed` | cleanup/ | cleanup, sanity | Verify /usr/local/bin/omnia-cli and its Bash completion removed |
| MAIN_FVT_CLEANUP_V004 | `test_cleanup_data_helpers_removed` | cleanup/ | cleanup, sanity | Verify activate-omnia.sh and .data/deps-cache removed |
| MAIN_FVT_CLEANUP_V005 | `test_cleanup_data_path` | cleanup/ | cleanup, sanity | Verify OMNIA_DATA_PATH removed with cleanup_all, kept without it |

`./run_validation.sh fvt_main cleanup test` runs the cleanup and then these
checks; `cleanup verify` runs only the checks.

---

> **NFT tests** are documented separately in [`nft/README.md`](../nft/README.md) (11 tests: performance, idempotency, permissions).
