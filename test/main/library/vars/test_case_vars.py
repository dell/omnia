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

"""Omnia Main test-case registry.

Central registry mapping every FVT and NFT test function to its stable test
case ID and user-facing title.
"""

TEST_CASES = {
    # -- CLI --
    "no_args_shows_help": {
        "id": "MAIN_FVT_CLI_V001",
        "title": 'Verify omnia.sh with no args shows help',
    },
    "run_invalid_domain": {
        "id": "MAIN_FVT_CLI_V002",
        "title": 'Verify --run with invalid domain exits with error',
    },
    "run_no_domain": {
        "id": "MAIN_FVT_CLI_V003",
        "title": 'Verify --run without domain exits with error',
    },
    "deps_only_in_help": {
        "id": "MAIN_FVT_CLI_V004",
        "title": 'Verify --deps-only skips input staging',
    },
    "unknown_option": {
        "id": "MAIN_FVT_CLI_V005",
        "title": 'Verify unknown option exits with error',
    },
    "cleanup_in_help": {
        "id": "MAIN_FVT_CLI_V006",
        "title": 'Verify --cleanup flag appears in help output',
    },
    "check_deps_in_help": {
        "id": "MAIN_FVT_CLI_V007",
        "title": 'Verify --check-deps flag appears in help output',
    },
    "force_deps_in_help": {
        "id": "MAIN_FVT_CLI_V008",
        "title": 'Verify --force-deps flag appears in help output',
    },
    "skip_catalog_in_help": {
        "id": "MAIN_FVT_CLI_V009",
        "title": 'Verify --skip-catalog flag appears in help output',
    },
    "force_deps_invalid": {
        "id": "MAIN_FVT_CLI_V010",
        "title": 'Verify --force-deps without -s/-i exits with error',
    },
    "check_deps_runs": {
        "id": "MAIN_FVT_CLI_V011",
        "title": 'Verify --check-deps reports aligned dependencies',
    },
    "skip_catalog_accepted": {
        "id": "MAIN_FVT_CLI_V012",
        "title": 'Verify --setup-venv --skip-catalog accepted',
    },
    "skip_omnia_cli_in_help": {
        "id": "MAIN_FVT_CLI_V013",
        "title": 'Verify --skip-omnia-cli flag appears in help output',
    },
    "skip_omnia_cli_accepted": {
        "id": "MAIN_FVT_CLI_V014",
        "title": 'Verify --setup-venv --skip-omnia-cli accepted',
    },
    "skip_in_help": {
        "id": "MAIN_FVT_CLI_V015",
        "title": 'Verify --skip flag appears in help output',
    },
    "dry_run_in_help": {
        "id": "MAIN_FVT_CLI_V016",
        "title": 'Verify --dry-run flag appears in help output',
    },
    "skip_invalid_domain": {
        "id": "MAIN_FVT_CLI_V017",
        "title": 'Verify --skip with invalid domain exits with error',
    },
    "skip_with_include_error": {
        "id": "MAIN_FVT_CLI_V018",
        "title": 'Verify --skip + explicit domain list is rejected',
    },
    "skip_without_init_error": {
        "id": "MAIN_FVT_CLI_V019",
        "title": 'Verify --skip without -s/-i exits with error',
    },
    "skip_no_args_error": {
        "id": "MAIN_FVT_CLI_V020",
        "title": 'Verify --skip without domain list exits with error',
    },
    "dry_run_output": {
        "id": "MAIN_FVT_CLI_V021",
        "title": 'Verify --dry-run shows domain list without executing',
    },
    "dry_run_with_skip": {
        "id": "MAIN_FVT_CLI_V022",
        "title": 'Verify --dry-run --skip shows filtered domain list',
    },
    "dry_run_without_init_error": {
        "id": "MAIN_FVT_CLI_V023",
        "title": 'Verify --dry-run without -s/-i exits with error',
    },
    "prepare_base_in_help": {
        "id": "MAIN_FVT_CLI_V024",
        "title": 'Verify --prepare-base flag appears in help output',
    },
    "prepare_base_dry_run": {
        "id": "MAIN_FVT_CLI_V025",
        "title": 'Verify --prepare-base --dry-run shows domains and phases',
    },
    "prepare_base_dry_run_skip": {
        "id": "MAIN_FVT_CLI_V026",
        "title": 'Verify --prepare-base --dry-run --skip filters domains',
    },
    "prepare_base_skip_invalid": {
        "id": "MAIN_FVT_CLI_V027",
        "title": 'Verify --prepare-base --skip with invalid domain exits with error',
    },
    "prepare_base_skip_all": {
        "id": "MAIN_FVT_CLI_V028",
        "title": 'Verify --prepare-base --skip all domains shows no-op message',
    },
    "prepare_base_dry_run_phases": {
        "id": "MAIN_FVT_CLI_V029",
        "title": 'Verify --prepare-base --dry-run shows all lifecycle phases',
    },
    "prepare_base_dry_run_fail_fast_note": {
        "id": "MAIN_FVT_CLI_V030",
        "title": 'Verify --prepare-base --dry-run shows fail-fast note',
    },
    "prepare_base_dry_run_domain_order": {
        "id": "MAIN_FVT_CLI_V031",
        "title": 'Verify --prepare-base --dry-run shows correct domain order',
    },
    "prepare_base_dry_run_skip_multiple": {
        "id": "MAIN_FVT_CLI_V032",
        "title": 'Verify --prepare-base --dry-run --skip with 2 domains',
    },
    "generic_tags_in_help": {
        "id": "MAIN_FVT_CLI_V033",
        "title": (
            'Verify omnia.sh help shows generic tags '
            '(precheck, validate, prepare, execute, cleanup)'
        ),
    },
    "execution_order_in_help": {
        "id": "MAIN_FVT_CLI_V034",
        "title": 'Verify execution order in help',
    },
    "list_catalogs_versioned_tree": {
        "id": "MAIN_FVT_CLI_V035",
        "title": 'Verify catalog listing discovers RHEL and hybrid trees',
    },
    "help_output": {
        "id": "MAIN_FVT_CLI_E001",
        "title": 'Verify omnia.sh --help returns usage text',
    },
    # -- EXECUTION --
    "verify_venv_exists": {
        "id": "MAIN_FVT_EXECUTION_V001",
        "title": 'Verify venv and Ansible after setup',
    },
    "verify_env_installed": {
        "id": "MAIN_FVT_EXECUTION_V002",
        "title": 'Verify environment files after setup',
    },
    "verify_domain_log_dirs": {
        "id": "MAIN_FVT_EXECUTION_V003",
        "title": 'Verify domain log directories after init',
    },
    "verify_domain_input_staged": {
        "id": "MAIN_FVT_EXECUTION_V004",
        "title": 'Verify domain inputs after init',
    },
    "deploy_setup_deps_only": {
        "id": "MAIN_FVT_EXECUTION_E001",
        "title": 'Execute omnia.sh --setup-venv (full setup)',
    },
    "deploy_init_domain": {
        "id": "MAIN_FVT_EXECUTION_E002",
        "title": 'Execute omnia.sh --init for single domain',
    },
    "deploy_run_precheck": {
        "id": "MAIN_FVT_EXECUTION_E003",
        "title": 'Execute omnia.sh --run with --tags precheck',
    },
    "deploy_run_validate": {
        "id": "MAIN_FVT_EXECUTION_E004",
        "title": 'Execute omnia.sh --run with --tags validate',
    },
    # -- CLEANUP --
    "deploy_cleanup": {
        "id": "MAIN_FVT_CLEANUP_E001",
        "title": 'Execute omnia.sh --cleanup (--all when cleanup_all is true)',
    },
    "cleanup_system_env_removed": {
        "id": "MAIN_FVT_CLEANUP_V001",
        "title": 'Verify cleanup removed /etc/omnia/omnia.env and the profile drop-in',
    },
    "cleanup_venv_removed": {
        "id": "MAIN_FVT_CLEANUP_V002",
        "title": 'Verify cleanup removed the Omnia venv',
    },
    "cleanup_cli_removed": {
        "id": "MAIN_FVT_CLEANUP_V003",
        "title": 'Verify cleanup removed omnia-cli and its Bash completion',
    },
    "cleanup_data_helpers_removed": {
        "id": "MAIN_FVT_CLEANUP_V004",
        "title": 'Verify cleanup removed activate-omnia.sh and the dependency cache',
    },
    "cleanup_data_path": {
        "id": "MAIN_FVT_CLEANUP_V005",
        "title": 'Verify OMNIA_DATA_PATH removed with --all, kept without it',
    },
    # -- INIT --
    "domain_log_dirs": {
        "id": "MAIN_FVT_INIT_V001",
        "title": 'Verify domain log directories created',
    },
    "domain_output_dirs": {
        "id": "MAIN_FVT_INIT_V002",
        "title": 'Verify domain output directories created',
    },
    "domain_input_staged_image_build_manager": {
        "id": "MAIN_FVT_INIT_V003",
        "title": 'Verify domain input files staged to data path',
    },
    "domain_input_staged_repo_manager": {
        "id": "MAIN_FVT_INIT_V004",
        "title": 'Verify domain input files staged to data path',
    },
    "domain_input_staged_orchestrator": {
        "id": "MAIN_FVT_INIT_V005",
        "title": 'Verify domain input files staged for orchestrator',
    },
    "domain_input_staged_discovery": {
        "id": "MAIN_FVT_INIT_V006",
        "title": 'Verify domain input files staged for discovery',
    },
    "init_domain_filter": {
        "id": "MAIN_FVT_INIT_V007",
        "title": 'Verify --init <domain> filters to specific domains',
    },
    "init_force_deps": {
        "id": "MAIN_FVT_INIT_V008",
        "title": 'Verify --init --force-deps forces dep reinstall',
    },
    "deploy_init": {
        "id": "MAIN_FVT_INIT_E001",
        "title": 'Deploy: omnia.sh --init',
    },
    # -- OMNIA_CLI --
    "cli_status_runs": {
        "id": "MAIN_FVT_OMNIA_CLI_V001",
        "title": 'Verify omnia-cli status runs successfully',
    },
    "cli_check_runs": {
        "id": "MAIN_FVT_OMNIA_CLI_V002",
        "title": 'Verify omnia-cli check runs successfully',
    },
    "cli_status_project_flag": {
        "id": "MAIN_FVT_OMNIA_CLI_V003",
        "title": 'Verify omnia-cli status --project flag works',
    },
    "cli_repo_manager": {
        "id": "MAIN_FVT_OMNIA_CLI_V004",
        "title": 'Verify omnia-cli repo-manager runs',
    },
    "cli_image_build": {
        "id": "MAIN_FVT_OMNIA_CLI_V005",
        "title": 'Verify omnia-cli image-build runs',
    },
    "cli_discovery_status": {
        "id": "MAIN_FVT_OMNIA_CLI_V006",
        "title": 'Verify omnia-cli <domain> runs',
    },
    "cli_help_repo_manager": {
        "id": "MAIN_FVT_OMNIA_CLI_V007",
        "title": 'Verify omnia-cli help <domain> runs',
    },
    "cli_help_discovery": {
        "id": "MAIN_FVT_OMNIA_CLI_V008",
        "title": 'Verify omnia-cli help <domain> runs',
    },
    "cli_orchestrator": {
        "id": "MAIN_FVT_OMNIA_CLI_V009",
        "title": 'Verify omnia-cli orchestrator runs',
    },
    "cli_telemetry": {
        "id": "MAIN_FVT_OMNIA_CLI_V010",
        "title": 'Verify omnia-cli telemetry runs',
    },
    "cli_build_stream": {
        "id": "MAIN_FVT_OMNIA_CLI_V011",
        "title": 'Verify omnia-cli build-stream runs',
    },
    "cli_unknown_command": {
        "id": "MAIN_FVT_OMNIA_CLI_V012",
        "title": 'Verify omnia-cli unknown command exits with error',
    },
    "cli_logs_help": {
        "id": "MAIN_FVT_OMNIA_CLI_V013",
        "title": 'Verify omnia-cli logs --help runs',
    },
    "cli_logs_no_opt_omnia_log": {
        "id": "MAIN_FVT_OMNIA_CLI_V014",
        "title": 'Verify omnia-cli does not search /opt/omnia/log',
    },
    "cli_logs_limit": {
        "id": "MAIN_FVT_OMNIA_CLI_V015",
        "title": 'Verify omnia-cli logs --limit flag works',
    },
    "cli_logs_limit_invalid": {
        "id": "MAIN_FVT_OMNIA_CLI_V016",
        "title": 'Verify omnia-cli logs --limit rejects invalid values',
    },
    "cli_logs_limit_short": {
        "id": "MAIN_FVT_OMNIA_CLI_V017",
        "title": 'Verify omnia-cli logs -l short form works',
    },
    "cli_help_output": {
        "id": "MAIN_FVT_OMNIA_CLI_E001",
        "title": 'Verify omnia-cli help returns usage text',
    },
    "cli_version_output": {
        "id": "MAIN_FVT_OMNIA_CLI_E002",
        "title": 'Verify omnia-cli version shows release info',
    },
    # -- SETUP --
    "base_dirs_created": {
        "id": "MAIN_FVT_SETUP_V005",
        "title": 'Verify base directories created',
    },
    "activate_helper": {
        "id": "MAIN_FVT_SETUP_V006",
        "title": 'Verify activate-omnia.sh helper script created',
    },
    "env_file_installed": {
        "id": "MAIN_FVT_SETUP_V001",
        "title": 'Verify omnia.env installed at /etc/omnia/omnia.env',
    },
    "profile_drop_in": {
        "id": "MAIN_FVT_SETUP_V002",
        "title": 'Verify /etc/profile.d/omnia-env.sh exists',
    },
    "env_vars_loaded": {
        "id": "MAIN_FVT_SETUP_V003",
        "title": 'Verify environment variables are set after install',
    },
    "env_source_validation": {
        "id": "MAIN_FVT_SETUP_V004",
        "title": 'Verify env validation rejects missing SYSTEM_ADMIN_NIC_IPV4',
    },
    "deploy_setup_venv": {
        "id": "MAIN_FVT_SETUP_E001",
        "title": 'Deploy: omnia.sh --setup-venv --deps-only',
    },
    "venv_created": {
        "id": "MAIN_FVT_SETUP_V007",
        "title": 'Verify Python venv created at OMNIA_VENV_PATH',
    },
    "ansible_available": {
        "id": "MAIN_FVT_SETUP_V008",
        "title": 'Verify ansible is available in venv',
    },
    "pip_packages_installed": {
        "id": "MAIN_FVT_SETUP_V009",
        "title": 'Verify all Python requirements installed in venv',
    },
    "galaxy_collections_installed": {
        "id": "MAIN_FVT_SETUP_V010",
        "title": 'Verify installed Galaxy collections and versions',
    },
    # -- NFT --
    "cli_status_performance": {
        "id": "MAIN_NFT_007",
        "title": 'NFT: omnia-cli status performance',
    },
    "cli_help_performance": {
        "id": "MAIN_NFT_011",
        "title": 'NFT: omnia-cli help performance',
    },
    "setup_venv_idempotent": {
        "id": "MAIN_NFT_003",
        "title": 'NFT: setup-venv idempotency',
    },
    "init_idempotent": {
        "id": "MAIN_NFT_004",
        "title": 'NFT: init idempotency',
    },
    "setup_venv_performance": {
        "id": "MAIN_NFT_001",
        "title": 'NFT: setup-venv --deps-only performance',
    },
    "init_performance": {
        "id": "MAIN_NFT_002",
        "title": 'NFT: init performance',
    },
    "check_deps_performance": {
        "id": "MAIN_NFT_005",
        "title": 'NFT: check-deps performance',
    },
    "env_file_permissions": {
        "id": "MAIN_NFT_006",
        "title": 'NFT: env file permissions',
    },
    "omnia_sh_executable": {
        "id": "MAIN_NFT_008",
        "title": 'NFT: omnia.sh executable',
    },
    "omnia_cli_executable": {
        "id": "MAIN_NFT_009",
        "title": 'NFT: omnia-cli executable',
    },
    "domain_init_scripts_executable": {
        "id": "MAIN_NFT_010",
        "title": 'NFT: domain-init.sh permissions',
    },
    # -- Podman IPv6 (ER-MAIN-002 FR-2.3, FR-3.1, FR-3.2) --
    "podman_subnet_added": {
        "id": "MAIN_FVT_PODMAN_V001",
        "title": 'Verify IPv6 subnet is added after operator confirmation',
    },
    "podman_declined": {
        "id": "MAIN_FVT_PODMAN_V002",
        "title": 'Verify a declined prompt leaves the Podman network unchanged',
    },
    "podman_non_interactive": {
        "id": "MAIN_FVT_PODMAN_V003",
        "title": 'Verify closed or piped stdin skips the Podman IPv6 prompt',
    },
    "podman_prompt_warnings": {
        "id": "MAIN_FVT_PODMAN_V004",
        "title": 'Verify the prompt warns about forwarding, RA and redeploy',
    },
    "podman_already_enabled": {
        "id": "MAIN_FVT_PODMAN_V005",
        "title": 'Verify an existing IPv6 subnet needs no prompt',
    },
    "podman_fixed_subnet": {
        "id": "MAIN_FVT_PODMAN_V006",
        "title": 'Verify the fixed subnet has no omnia.env override',
    },
    "podman_overlap": {
        "id": "MAIN_FVT_PODMAN_V007",
        "title": 'Verify an overlapping admin prefix fails naming both prefixes',
    },
    "podman_subnet_retained": {
        "id": "MAIN_FVT_PODMAN_V008",
        "title": 'Verify removing the IPv6 value retains the Podman subnet',
    },
    "podman_no_ra": {
        "id": "MAIN_FVT_PODMAN_V009",
        "title": 'Verify setup starts no Router Advertisement service',
    },
    "podman_port_over_ipv6": {
        "id": "MAIN_FVT_PODMAN_V010",
        "title": 'Verify a published port answers over IPv6 from forwarding 0',
    },
    "podman_ipv4_only": {
        "id": "MAIN_FVT_PODMAN_V011",
        "title": 'Verify IPv4-only setup is unchanged',
    },
    "podman_empty_value": {
        "id": "MAIN_FVT_PODMAN_V012",
        "title": 'Verify an empty IPv6 value is treated as absent',
    },
    "podman_enable_dual_stack": {
        "id": "MAIN_FVT_PODMAN_V013",
        "title": 'Verify enabling dual-stack on an existing installation',
    },
    "podman_disable_dual_stack": {
        "id": "MAIN_FVT_PODMAN_V014",
        "title": 'Verify disabling dual-stack keeps the Podman subnet',
    },
    "podman_file_absent": {
        "id": "MAIN_FVT_PODMAN_V015",
        "title": 'Verify setup creates podman.json when it is absent',
    },
    "podman_foreign_subnet": {
        "id": "MAIN_FVT_PODMAN_V016",
        "title": 'Verify an existing foreign IPv6 subnet is accepted as is',
    },
    "podman_sanity_ipv4_subnet": {
        "id": "MAIN_FVT_PODMAN_V017",
        "title": 'Verify the default Podman network keeps its IPv4 subnet',
    },
    "podman_sanity_flag": {
        "id": "MAIN_FVT_PODMAN_V018",
        "title": 'Verify the Podman ipv6_enabled flag matches the IPv6 subnets',
    },
    "podman_sanity_no_ra": {
        "id": "MAIN_FVT_PODMAN_V019",
        "title": 'Verify no Router Advertisement daemon is running',
    },
    "podman_sanity_env_key": {
        "id": "MAIN_FVT_PODMAN_V020",
        "title": 'Verify omnia.env carries no Podman subnet override key',
    },
    "podman_sanity_declared_ipv6": {
        "id": "MAIN_FVT_PODMAN_V021",
        "title": 'Verify a declared admin IPv6 is valid and outside the Podman subnet',
    },
    # -- Dual-stack non-functional (ER-MAIN-002 TC-NFT-004, 006, 007) --
    "dual_stack_errors_stop_setup": {
        "id": "MAIN_NFT_012",
        "title": 'NFT: a validation error stops setup before any change (TC-NFT-004)',
    },
    "dual_stack_errors_counted": {
        "id": "MAIN_NFT_013",
        "title": 'NFT: several validation errors are counted and reported together (TC-NFT-004)',
    },
    "dual_stack_rerun_idempotent": {
        "id": "MAIN_NFT_014",
        "title": 'NFT: rerunning setup with unchanged values changes nothing (TC-NFT-004)',
    },
    "dual_stack_failed_run_rerunnable": {
        "id": "MAIN_NFT_015",
        "title": 'NFT: a failed run is rerun after the fix without manual cleanup (TC-NFT-004)',
    },
    "dual_stack_interrupted_run": {
        "id": "MAIN_NFT_016",
        "title": 'NFT: an interrupted setup is rerun without manual cleanup (TC-NFT-004)',
    },
    "dual_stack_no_secrets": {
        "id": "MAIN_NFT_017",
        "title": 'NFT: no credential or secret in the setup output or the environment (TC-NFT-004)',
    },
    "dual_stack_summary": {
        "id": "MAIN_NFT_018",
        "title": 'NFT: the setup summary reports the identity and the Podman state (TC-NFT-006)',
    },
    "dual_stack_upgrade": {
        "id": "MAIN_NFT_019",
        "title": 'NFT: setup on an IPv4-only installation adds only the IPv4 entry (TC-NFT-007)',
    },
    "dual_stack_rollback": {
        "id": "MAIN_NFT_020",
        "title": 'NFT: removing the IPv6 value and rerunning setup rolls back (TC-NFT-007)',
    },
    "dual_stack_forward_recovery": {
        "id": "MAIN_NFT_021",
        "title": 'NFT: re-adding the IPv6 value after a rollback restores dual-stack (TC-NFT-007)',
    },
    # -- OIM identity (ER-MAIN-002 FR-1.1, FR-1.2, FR-2.1, FR-2.2, FR-4.1) --
    "identity_valid_address": {
        "id": "MAIN_FVT_IDENTITY_V001",
        "title": 'Verify a valid admin IPv6 passes in canonical and non-canonical spelling',
    },
    "identity_foreign_interface": {
        "id": "MAIN_FVT_IDENTITY_V002",
        "title": 'Verify an address on another interface is rejected naming the admin interface',
    },
    "identity_rejected_class": {
        "id": "MAIN_FVT_IDENTITY_V003",
        "title": 'Verify link-local, IPv4-mapped, site-local and reserved addresses are rejected',
    },
    "identity_malformed": {
        "id": "MAIN_FVT_IDENTITY_V004",
        "title": 'Verify a malformed IPv6 value is rejected naming the variable and value',
    },
    "identity_name_derived": {
        "id": "MAIN_FVT_IDENTITY_V005",
        "title": 'Verify the canonical OIM name is derived and shown in the setup summary',
    },
    "identity_invalid_domain": {
        "id": "MAIN_FVT_IDENTITY_V006",
        "title": 'Verify an invalid domain label is rejected as not a DNS name',
    },
    "identity_hostname_mismatch": {
        "id": "MAIN_FVT_IDENTITY_V007",
        "title": 'Verify a hostname that differs from the actual host blocks setup',
    },
    "identity_received": {
        "id": "MAIN_FVT_IDENTITY_V008",
        "title": 'Verify omnia.sh and omnia-cli runs receive the same identity',
    },
    "identity_no_credentials": {
        "id": "MAIN_FVT_IDENTITY_V009",
        "title": 'Verify the identity contract carries no credentials',
    },
    "identity_edited_env": {
        "id": "MAIN_FVT_IDENTITY_V010",
        "title": 'Verify omnia-cli stops on an environment edited after setup',
    },
    "identity_managed_entries": {
        "id": "MAIN_FVT_IDENTITY_V011",
        "title": 'Verify managed hosts entries resolve the OIM name and are idempotent',
    },
    "identity_matching_kept": {
        "id": "MAIN_FVT_IDENTITY_V012",
        "title": 'Verify matching operator hosts lines are kept',
    },
    "identity_conflict": {
        "id": "MAIN_FVT_IDENTITY_V013",
        "title": 'Verify a conflicting operator hosts line stops setup',
    },
    "identity_ipv6_removed": {
        "id": "MAIN_FVT_IDENTITY_V014",
        "title": 'Verify removing the IPv6 value leaves only the IPv4 managed entry',
    },
    "identity_disagreeing": {
        "id": "MAIN_FVT_IDENTITY_V015",
        "title": 'Verify two disagreeing operator hosts lines are both named',
    },
    "identity_errors_together": {
        "id": "MAIN_FVT_IDENTITY_V016",
        "title": 'Verify several validation errors are reported together with a count',
    },
    "identity_pages": {
        "id": "MAIN_FVT_IDENTITY_V017",
        "title": 'Verify the customer pages document the contract and every setup error',
    },
    "podman_flag_only": {
        "id": "MAIN_FVT_PODMAN_V022",
        "title": 'Verify a flag-only network is prompted, named and repaired',
    },
}
