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
Image Build Manager — Test Case Registry.

Central registry mapping every test to its TC ID and title.
Test files reference ``TEST_CASES["key"]`` to get a consistent
test-case identifier and display name.

Usage in test files::

    from library.vars.test_case_vars import TEST_CASES as TC

    tc = TC["deploy_prepare"]
    tl = TestLogger(tc["title"], tc["id"])
"""

# ── External contract remote constants ───────────────────────────────────
# Timeout for orchestrator provision + pxeboot on external OIM
ORCHESTRATOR_REMOTE_TIMEOUT = 10800  # 3 hours
# File names for orchestrator outputs fetched from external OIM
ORCHESTRATOR_INVENTORY_FILENAME = "orchestrator_inventory.yml"
ORCHESTRATOR_BMC_GROUP_FILENAME = "bmc_group_data.csv"

TEST_CASES = {
    # ── Deploy (one per scenario) ─────────────────────────────────────────
    "deploy_validate": {
        "id": "IMGBM_FVT_VALIDATE_E001",
        "title": "Deploy image_build_manager (validate)",
    },
    "deploy_prepare": {
        "id": "IMGBM_FVT_PREPARE_E001",
        "title": "Deploy image_build_manager (prepare)",
    },
    "deploy_build": {
        "id": "IMGBM_FVT_BUILD_E001",
        "title": "Deploy image_build_manager (build)",
    },
    "deploy_cleanup": {
        "id": "IMGBM_FVT_CLEANUP_E001",
        "title": "Deploy image_build_manager (cleanup)",
    },
    "deploy_full": {
        "id": "IMGBM_FVT_FULL_E001",
        "title": "Deploy image_build_manager (default: prepare + build)",
    },
    # ── Validate ──────────────────────────────────────────────────────────
    "input_config_exists": {
        "id": "IMGBM_FVT_VALIDATE_V001",
        "title": "Verify image_build_config.yml exists on target",
    },
    "credentials_present_vl": {
        "id": "IMGBM_FVT_VALIDATE_V002",
        "title": "Verify credentials file present on target",
    },
    # ── Prepare ───────────────────────────────────────────────────────────
    "storage_backend": {
        "id": "IMGBM_FVT_PREPARE_V001",
        "title": "Verify S3 storage backend after prepare",
    },
    "registry_container_running": {
        "id": "IMGBM_FVT_PREPARE_V002",
        "title": "Verify registry container is running",
    },
    "services_active": {
        "id": "IMGBM_FVT_PREPARE_V003",
        "title": "Verify MinIO and registry systemd services are active",
    },
    "firewall_ports_open": {
        "id": "IMGBM_FVT_PREPARE_V004",
        "title": "Verify service ports (9000, 9001, 5000) are listening",
    },
    "s3cmd_configured": {
        "id": "IMGBM_FVT_PREPARE_V005",
        "title": "Verify s3cmd is installed and configured",
    },
    "registry_reachable": {
        "id": "IMGBM_FVT_PREPARE_V006",
        "title": "Verify container registry is reachable",
    },
    "s3_buckets_created": {
        "id": "IMGBM_FVT_PREPARE_V007",
        "title": "Verify required S3 buckets exist after prepare",
    },
    "registry_image_version": {
        "id": "IMGBM_FVT_PREPARE_V008",
        "title": "Verify registry container uses version 3.1.2",
    },
    # ── Build ─────────────────────────────────────────────────────────────
    "s3_images_x86_64": {
        "id": "IMGBM_FVT_BUILD_V006",
        "title": "Verify x86_64 images pushed to S3",
    },
    "s3_images_aarch64": {
        "id": "IMGBM_FVT_BUILD_V007",
        "title": "Verify aarch64 images pushed to S3",
    },
    "registry_images_x86_64": {
        "id": "IMGBM_FVT_BUILD_V008",
        "title": "Verify x86_64 images in registry",
    },
    "build_status_file": {
        "id": "IMGBM_FVT_BUILD_V010",
        "title": "Verify build_status.yml exists and reports success",
    },
    "functional_groups_x86_64": {
        "id": "IMGBM_FVT_BUILD_V011",
        "title": "Verify all configured x86_64 functional groups built",
    },
    "registry_images_aarch64": {
        "id": "IMGBM_FVT_BUILD_V009",
        "title": "Verify aarch64 images in registry",
    },
    "functional_groups_aarch64": {
        "id": "IMGBM_FVT_BUILD_V012",
        "title": "Verify all configured aarch64 functional groups built",
    },
    "packages_x86_64": {
        "id": "IMGBM_FVT_BUILD_V018",
        "title": "Verify packages installed in x86_64 S3 images",
    },
    "packages_aarch64": {
        "id": "IMGBM_FVT_BUILD_V019",
        "title": "Verify packages installed in aarch64 S3 images",
    },
    # ── Build — aarch64 infrastructure (IMGBM_FVT_BUILD_V001-005) ─────────────────────
    "aarch64_ssh_connectivity": {
        "id": "IMGBM_FVT_BUILD_V001",
        "title": "Verify passwordless SSH to aarch64 node",
    },
    "aarch64_work_dirs": {
        "id": "IMGBM_FVT_BUILD_V003",
        "title": "Verify aarch64 work directories exist",
    },
    "aarch64_builder_image": {
        "id": "IMGBM_FVT_BUILD_V004",
        "title": "Verify builder image on aarch64 node",
    },
    "aarch64_regctl_installed": {
        "id": "IMGBM_FVT_BUILD_V005",
        "title": "Verify regctl installed on aarch64 node",
    },
    "aarch64_architecture": {
        "id": "IMGBM_FVT_BUILD_V002",
        "title": "Verify aarch64 node is ARM architecture",
    },
    # ── Build — naming convention (IMGBM_FVT_BUILD_V013-017) ─────────────────────────
    "registry_naming_th_x86_64": {
        "id": "IMGBM_FVT_BUILD_V015",
        "title": "Verify image-thrillhouse registry naming (-imgth suffix, x86_64)",
    },
    "s3_naming_th_x86_64": {
        "id": "IMGBM_FVT_BUILD_V016",
        "title": "Verify image-thrillhouse S3 naming (-imgth suffix, x86_64)",
    },
    # -- Build: catalog reuse and rebuild policy ---------------------------
    "catalog_first_build": {
        "id": "IMGBM_FVT_CATALOG_REUSE_V001",
        "title": "Build images on a global dictionary miss",
    },
    "catalog_dictionary_reuse": {
        "id": "IMGBM_FVT_CATALOG_REUSE_V002",
        "title": "Reuse images on a valid global dictionary hit",
    },
    "catalog_selective_package_rebuild": {
        "id": "IMGBM_FVT_CATALOG_REUSE_V003",
        "title": "Rebuild only the functional group whose packages changed",
    },
    "catalog_repository_change_rebuild": {
        "id": "IMGBM_FVT_CATALOG_REUSE_V004",
        "title": "Rebuild images when repository configuration changes",
    },
    "catalog_force_rebuild": {
        "id": "IMGBM_FVT_CATALOG_REUSE_V005",
        "title": "Bypass dictionary reuse when force_rebuild is enabled",
    },
    "catalog_missing_artifact_rebuild": {
        "id": "IMGBM_FVT_CATALOG_REUSE_V006",
        "title": "Rebuild a dictionary hit with a missing S3 artifact",
    },
    "catalog_versioned_output": {
        "id": "IMGBM_FVT_CATALOG_REUSE_V007",
        "title": "Write catalog-versioned image status and identity",
    },
    "config_mode_cache_isolation": {
        "id": "IMGBM_FVT_CATALOG_REUSE_V008",
        "title": "Keep config-mode cache and backup behavior independent",
    },
    "catalog_suite_restores_target_state": {
        "id": "IMGBM_FVT_CATALOG_REUSE_V009",
        "title": "Restore target state after catalog-reuse E2E scenarios",
    },
    # ── Precheck ──────────────────────────────────────────────────────────
    "deploy_precheck": {
        "id": "IMGBM_FVT_PRECHECK_E001",
        "title": "Deploy image_build_manager (precheck)",
    },
    "env_vars_present": {
        "id": "IMGBM_FVT_PRECHECK_V002",
        "title": "Verify OMNIA env vars present on target",
    },
    "target_connectivity": {
        "id": "IMGBM_FVT_PRECHECK_V001",
        "title": "Verify target host connectivity and SSH",
    },
    "hostname_domain": {
        "id": "IMGBM_FVT_PRECHECK_V003",
        "title": "Verify hostname and domain match omnia.env",
    },
    "admin_ip_assigned": {
        "id": "IMGBM_FVT_PRECHECK_V004",
        "title": "Verify admin IP assigned to local interface",
    },
    "omnia_setup": {
        "id": "IMGBM_FVT_PRECHECK_V005",
        "title": "Verify omnia.sh setup completed on target",
    },
    # ── Validate — repo_ssl_verify ──────────────────────────────────────
    "repo_ssl_verify_config": {
        "id": "IMGBM_FVT_VALIDATE_V003",
        "title": "Verify effective repo_ssl_verify configuration",
    },
    "repo_ssl_verify_applied": {
        "id": "IMGBM_FVT_VALIDATE_V004",
        "title": "Verify repo_ssl_verify is wired into build templates",
    },
    # ── Validate — external registry (TC-FVT-007) ─────────────────────
    "oci_target_config": {
        "id": "IMGBM_FVT_VALIDATE_V025",
        "title": "Validate target external_oci_registry configuration",
    },
    "oci_registry_variants": {
        "id": "IMGBM_FVT_VALIDATE_V026",
        "title": "Validate external_oci_registry and cleanup-flag variants",
    },
    # ── Validate — external repo_manager contract (Phase 1: remote OIM) ────
    "deploy_external_repo_manager_e2e": {
        "id": "IMGBM_FVT_VALIDATE_E005",
        "title": "Phase 1: run repo_manager on external OIM, fetch contract",
    },
    "deploy_phase1_build": {
        "id": "IMGBM_FVT_VALIDATE_E006",
        "title": "Phase 1: build images using fetched external contract",
    },
    # ── Validate — external repo_manager contract (deploy) ─────────────────
    "deploy_external_contract": {
        "id": "IMGBM_FVT_VALIDATE_E002",
        "title": "Deploy validate with external repo_status.yml",
    },
    "deploy_external_contract_sentinel_url": {
        "id": "IMGBM_FVT_VALIDATE_E003",
        "title": "External repo_status sentinel URL is consumed from staged file",
    },
    "deploy_external_contract_invalid_status": {
        "id": "IMGBM_FVT_VALIDATE_E004",
        "title": "External repo_status invalid status is rejected by build playbook",
    },
    # ── Validate — external repo_manager contract (verify) ───────────────
    "external_contract_minimal": {
        "id": "IMGBM_FVT_VALIDATE_V005",
        "title": "External contract: minimal status passes full pipeline",
    },
    "external_contract_multi_version": {
        "id": "IMGBM_FVT_VALIDATE_V006",
        "title": "External contract: multi-version status parses correctly",
    },
    "external_contract_aarch64_only": {
        "id": "IMGBM_FVT_VALIDATE_V007",
        "title": "External contract: aarch64-only repos accepted",
    },
    "external_contract_custom_port": {
        "id": "IMGBM_FVT_VALIDATE_V008",
        "title": "External contract: explicit port propagates to consumer",
    },
    "external_contract_url_port": {
        "id": "IMGBM_FVT_VALIDATE_V009",
        "title": "External contract: port derived from URL",
    },
    "external_contract_cert_path": {
        "id": "IMGBM_FVT_VALIDATE_V010",
        "title": "External contract: certificate metadata propagates",
    },
    "external_contract_empty_cert": {
        "id": "IMGBM_FVT_VALIDATE_V011",
        "title": "External contract: empty cert for internet source",
    },
    "external_contract_producer_ignored": {
        "id": "IMGBM_FVT_VALIDATE_V012",
        "title": "External contract: producer metadata ignored by consumer",
    },
    "external_contract_priority": {
        "id": "IMGBM_FVT_VALIDATE_V013",
        "title": "External contract: priority values propagate",
    },
    "external_contract_failed_rejected": {
        "id": "IMGBM_FVT_VALIDATE_V014",
        "title": "External contract: failed status rejected",
    },
    "external_contract_missing_repos": {
        "id": "IMGBM_FVT_VALIDATE_V015",
        "title": "External contract: missing repositories rejected",
    },
    "external_contract_empty_repos": {
        "id": "IMGBM_FVT_VALIDATE_V016",
        "title": "External contract: empty repositories rejected",
    },
    "external_contract_mixed_arch": {
        "id": "IMGBM_FVT_VALIDATE_V017",
        "title": "External contract: mixed architecture separates repo lists",
    },
    "external_contract_internet_sample": {
        "id": "IMGBM_FVT_VALIDATE_V018",
        "title": "External contract: bundled internet sample passes pipeline",
    },
    "external_contract_pulp_sample": {
        "id": "IMGBM_FVT_VALIDATE_V019",
        "title": "External contract: bundled Pulp sample passes pipeline",
    },
    "external_contract_additional_props": {
        "id": "IMGBM_FVT_VALIDATE_V020",
        "title": "External contract: additional top-level properties allowed",
    },
    "external_contract_repo_extra_fields": {
        "id": "IMGBM_FVT_VALIDATE_V021",
        "title": "External contract: repo entries may carry extra fields",
    },
    "external_contract_source_is_external": {
        "id": "IMGBM_FVT_VALIDATE_V022",
        "title": "External contract: live repo_status repositories are on an external host",
    },
    "external_contract_local_source_rejected": {
        "id": "IMGBM_FVT_VALIDATE_V023",
        "title": "External contract: a repo_status pointing at this OIM is rejected",
    },
    "external_contract_host_pin_mismatch": {
        "id": "IMGBM_FVT_VALIDATE_V024",
        "title": "External contract: repo host differing from external_repo_host is rejected",
    },
    # ── Validate — Phase 2: cleanup ──────────────────────────────────────
    "cleanup_remote_repo_manager": {
        "id": "IMGBM_FVT_VALIDATE_E007",
        "title": "Phase 2: clean repo_manager on external OIM and verify removal",
    },
    "cleanup_local_staging": {
        "id": "IMGBM_FVT_VALIDATE_E008",
        "title": "Phase 2: remove local contract staging directory",
    },
    # ── Cleanup ───────────────────────────────────────────────────────────
    "deploy_cleanup_images": {
        "id": "IMGBM_FVT_CLEANUP_IMAGES_E001",
        "title": "Deploy image_build_manager (cleanup_images)",
    },
    "s3_images_cleaned": {
        "id": "IMGBM_FVT_CLEANUP_IMAGES_V001",
        "title": "Verify S3 images deleted after cleanup_images",
    },
    "registry_images_cleaned": {
        "id": "IMGBM_FVT_CLEANUP_IMAGES_V002",
        "title": "Verify registry images deleted after cleanup_images",
    },
    "containers_removed": {
        "id": "IMGBM_FVT_CLEANUP_V001",
        "title": "Verify containers removed after cleanup",
    },
    "services_removed": {
        "id": "IMGBM_FVT_CLEANUP_V002",
        "title": "Verify systemd services stopped after cleanup",
    },
    "firewall_ports_closed": {
        "id": "IMGBM_FVT_CLEANUP_V003",
        "title": "Verify firewall ports closed after cleanup",
    },
    "s3_artifacts_removed": {
        "id": "IMGBM_FVT_CLEANUP_V004",
        "title": "Verify managed S3 storage removed after cleanup",
    },
    "s3cfg_removed": {
        "id": "IMGBM_FVT_CLEANUP_V005",
        "title": "Verify s3cmd configuration removed",
    },
    "build_output_removed": {
        "id": "IMGBM_FVT_CLEANUP_V006",
        "title": "Verify build_status.yml removed",
    },
    "registry_cleaned": {
        "id": "IMGBM_FVT_CLEANUP_V007",
        "title": "Verify registry has no images",
    },
    "credentials_removed": {
        "id": "IMGBM_FVT_CLEANUP_V008",
        "title": "Verify credential artifacts removed (cleanup_credentials: true) "
                 "or preserved (false) after cleanup",
    },
    # ── Non-functional tests ────────────────────────────────────────────
    "prepare_performance": {
        "id": "IMGBM_NFT_001",
        "title": "NFT: Prepare performance",
    },
    "build_performance": {
        "id": "IMGBM_NFT_002",
        "title": "NFT: Build performance",
    },
    "cleanup_performance": {
        "id": "IMGBM_NFT_003",
        "title": "NFT: Cleanup performance",
    },
    "prepare_idempotent": {
        "id": "IMGBM_NFT_004",
        "title": "NFT: Prepare idempotency",
    },
    # ── Non-functional security (file permissions / ownership) ──────────
    "minio_quadlet_permissions": {
        "id": "IMGBM_NFT_005",
        "title": "NFT: MinIO quadlet is 0600 root:root",
    },
    "s3cfg_permissions": {
        "id": "IMGBM_NFT_006",
        "title": "NFT: /root/.s3cfg is 0600 root:root",
    },
    "oci_credential_canary": {
        "id": "IMGBM_NFT_007",
        "title": "NFT: external registry credential absent from all probe output",
    },
    "oci_temp_config_lifecycle": {
        "id": "IMGBM_NFT_008",
        "title": "NFT: session regctl configuration is 0600 root-owned and removed",
    },
    "oci_input_safety": {
        "id": "IMGBM_NFT_009",
        "title": "NFT: unsafe registry host or namespace rejected before any command",
    },
    # ── Build — OCI boot-ready contract (IMGBM_FVT_BUILD_V020-022) ──────────
    "oci_boot_ready_complete": {
        "id": "IMGBM_FVT_BUILD_V020",
        "title": "Verify a Thrillhouse OCI image is accepted by the boot-ready check",
    },
    "oci_boot_ready_incomplete": {
        "id": "IMGBM_FVT_BUILD_V021",
        "title": "Verify incomplete OCI images are rejected naming the missing path",
    },
    "oci_layers_preserved": {
        "id": "IMGBM_FVT_BUILD_V022",
        "title": "Verify OCI layers are preserved and stored once in the registry",
    },
    # ── Build — external registry TLS and credentials (IMGBM_FVT_BUILD_V023-028) ──
    "oci_tls_default_verify": {
        "id": "IMGBM_FVT_BUILD_V023",
        "title": "Verify an untrusted external registry certificate is rejected by default",
    },
    "oci_tls_custom_ca": {
        "id": "IMGBM_FVT_BUILD_V024",
        "title": "Verify a custom CA is used by the precheck and the session push configuration",
    },
    "oci_tls_disabled_warns": {
        "id": "IMGBM_FVT_BUILD_V025",
        "title": "Verify tls_verify false is an explicit opt-out with a logged warning",
    },
    "oci_robot_account_exact": {
        "id": "IMGBM_FVT_BUILD_V026",
        "title": "Verify a robot account name with $ and + is used exactly",
    },
    "oci_wrong_secret_auth_error": {
        "id": "IMGBM_FVT_BUILD_V027",
        "title": "Verify a rejected secret fails with the auth error class and no leak",
    },
    "oci_session_config_removed": {
        "id": "IMGBM_FVT_BUILD_V028",
        "title": "Verify the session regctl configuration is removed after the run",
    },
    "oci_harbor_project_ca": {
        "id": "IMGBM_FVT_BUILD_V029",
        "title": "Verify the Harbor project API accepts the configured CA",
    },
    "oci_provenance_annotations": {
        "id": "IMGBM_FVT_BUILD_V030",
        "title": "Verify the nine provenance annotations, with created from the image config time",
    },
    "oci_provenance_repeat": {
        "id": "IMGBM_FVT_BUILD_V031",
        "title": "Verify repeated publication keeps the digest and created value",
    },
    "oci_provenance_tags": {
        "id": "IMGBM_FVT_BUILD_V032",
        "title": "Verify the OS-version, catalog-digest, and release tags share one digest",
    },
    "oci_provenance_harbor_push": {
        "id": "IMGBM_FVT_BUILD_V033",
        "title": "Verify an external push keeps tag digests and created, and repeats stably",
    },
    "deploy_full_playbook": {
        "id": "IMGBM_FVT_FULL_PLAYBOOK_E001",
        "title": "Deploy image_build_manager (complete playbook, no tags)",
    },
    "nft_budget_timings": {
        "id": "IMGBM_NFT_010",
        "title": "NFT-004: Packaging, precheck and deletion within their time budgets",
    },
    "nft_error_classification": {
        "id": "IMGBM_NFT_011",
        "title": "NFT-008: Each registry fault yields one error class with its remediation",
    },
    "nft_registry_recovery": {
        "id": "IMGBM_NFT_012",
        "title": "NFT-007: A registry outage is recovered by a retry that reproduces the digest",
    },
    "nft_outage_retry_defect": {
        "id": "IMGBM_NFT_013",
        "title": "NFT-007: A connection refused during an outage is retried as transient",
    },
    "nft_large_push": {
        "id": "IMGBM_NFT_014",
        "title": "NFT-005: A 10 GiB image pushes within timeout_seconds; a short timeout is "
                 "retried then reported",
    },
    # ── ER-IMG-001 dual-stack MinIO and S3 endpoint (Story 1925): prepare ──
    "ds_minio_lists_bucket_by_every_address": {
        "id": "IMGBM_FVT_PREPARE_V009",
        "title": "TC-FVT-001: MinIO lists boot-images by hostname, IPv4 and bracketed IPv6",
    },
    "ds_ipv6_ports_mirror_ipv4": {
        "id": "IMGBM_FVT_PREPARE_V010",
        "title": "TC-FVT-001: the ports reachable over IPv6 equal those over IPv4",
    },
    "ds_s3cmd_bracketed_ipv6_listing": {
        "id": "IMGBM_FVT_PREPARE_V011",
        "title": "TC-FVT-017: s3cmd keeps the brackets and lists a bucket over IPv6",
    },
    "ds_health_checks_pass_on_both_families": {
        "id": "IMGBM_FVT_PREPARE_V012",
        "title": "TC-FVT-016: the per-family health tasks pass against the running MinIO",
    },
    # ── ER-IMG-001 dual-stack MinIO and S3 endpoint (Story 1925): validate ──
    "ds_podman_network_without_ipv6": {
        "id": "IMGBM_FVT_VALIDATE_V027",
        "title": "TC-FVT-002: a Podman network without an IPv6 subnet stops the run with the fix",
    },
    "ds_ipv6_exposure_failure_named": {
        "id": "IMGBM_FVT_VALIDATE_V028",
        "title": "TC-FVT-002/016: a failing IPv6 exposure names the address and port 9000",
    },
    "ds_environment_check_not_wider": {
        "id": "IMGBM_FVT_VALIDATE_V029",
        "title": "TC-FVT-016: the environment check rejects link-local and off-interface IPv6",
    },
    "ds_bracketed_endpoint_accepted": {
        "id": "IMGBM_FVT_VALIDATE_V030",
        "title": "TC-FVT-003: a bracketed IPv6 endpoint is accepted and recorded unchanged",
    },
    "ds_unbracketed_endpoint_rejected": {
        "id": "IMGBM_FVT_VALIDATE_V031",
        "title": "TC-FVT-003: an unbracketed IPv6 endpoint is rejected with the fix",
    },
    "ds_hostname_recorded": {
        "id": "IMGBM_FVT_VALIDATE_V032",
        "title": "TC-FVT-008: endpoint_url is the hostname in dual-stack and IPv4-only mode",
    },
    "ds_no_hostname_stops_before_build": {
        "id": "IMGBM_FVT_VALIDATE_V033",
        "title": "TC-FVT-008: no hostname stops the run before any status is written",
    },
    "ds_minio_boot_endpoint_empty": {
        "id": "IMGBM_FVT_VALIDATE_V034",
        "title": "TC-FVT-009: the local MinIO records an empty boot_endpoint_url",
    },
    "ds_external_ipv6_without_boot_endpoint": {
        "id": "IMGBM_FVT_VALIDATE_V035",
        "title": "TC-FVT-018: an IPv6 S3 without a boot endpoint records it empty",
    },
    "ds_external_ipv6_with_ipv4_boot_endpoint": {
        "id": "IMGBM_FVT_VALIDATE_V036",
        "title": "TC-FVT-018: an IPv6 S3 with an IPv4 boot endpoint records both",
    },
    "ds_unused_boot_endpoint_ignored": {
        "id": "IMGBM_FVT_VALIDATE_V037",
        "title": "TC-FVT-018: an unused boot_endpoint_url is ignored with a warning and a pause",
    },
    "ds_ipv6_boot_endpoint_rejected": {
        "id": "IMGBM_FVT_VALIDATE_V038",
        "title": "TC-FVT-018: an IPv6 boot_endpoint_url is rejected as IPv4-only",
    },
    "ds_orchestrator_and_node_scenarios": {
        "id": "IMGBM_FVT_VALIDATE_V039",
        "title": "TC-FVT-009/018: Orchestrator and node PXE scenarios need the lab",
    },
    # ── ER-IMG-001 dual-stack MinIO and S3 endpoint (Story 1925): nft ──
    "ds_ipv6_transfer_within_budget": {
        "id": "IMGBM_NFT_015",
        "title": "TC-NFT-001: image upload and download over IPv6 within 10% of IPv4",
    },
    "ds_transfer_budget_breach_reported": {
        "id": "IMGBM_NFT_016",
        "title": "TC-NFT-001: a budget breach is reported with the measured value and baseline",
    },
    "ds_build_duration_within_budget": {
        "id": "IMGBM_NFT_017",
        "title": "TC-NFT-002: dual-stack build duration within 5% of the IPv4-only build",
    },
    "ds_build_duration_breach_reported": {
        "id": "IMGBM_NFT_018",
        "title": "TC-NFT-002: a build-duration breach is reported with the measured value",
    },
    "ds_boot_fetch_at_scale": {
        "id": "IMGBM_NFT_019",
        "title": "TC-NFT-003: boot image fetch for 500 and 2,000 simulated nodes, both families",
    },
    "ds_security_exposure_and_auth_parity": {
        "id": "IMGBM_NFT_020",
        "title": "TC-NFT-005: IPv6 exposure and authentication mirror IPv4 (Req-SEC-I-1)",
    },
    "ds_security_inputs_never_reach_a_shell": {
        "id": "IMGBM_NFT_021",
        "title": "TC-NFT-005: S3 endpoint inputs never reach a shell (Req-SEC-I-2)",
    },
    "ds_security_credentials_not_exposed": {
        "id": "IMGBM_NFT_022",
        "title": "TC-NFT-005: MinIO credentials appear in no output or artifact (Req-SEC-I-3)",
    },
    "ds_security_no_host_level_proxy": {
        "id": "IMGBM_NFT_023",
        "title": "TC-NFT-005: no host-level proxy serves ports 9000, 9001 or 5000 (Req-SEC-I-4)",
    },
    "ds_security_firewall_rules_mirror": {
        "id": "IMGBM_NFT_024",
        "title": "TC-NFT-005: IPv6 rules mirror IPv4 for ports 9000 and 5000 (Req-SEC-C-1)",
    },
    # ── ER-IMG-001 Story 1924: IPv6 images, IPv4-only behaviour and cleanup ──
    "ds_package_groups_provide_tooling": {
        "id": "IMGBM_FVT_VALIDATE_V040",
        "title": "TC-FVT-010: the configured package groups provide the IPv6 tooling",
    },
    "ds_missing_component_named": {
        "id": "IMGBM_FVT_VALIDATE_V041",
        "title": "TC-FVT-010: a missing component fails naming it and every image",
    },
    "ds_cleanup_removes_both_families": {
        "id": "IMGBM_FVT_VALIDATE_V042",
        "title": "TC-FVT-011: cleanup removes the published ports of both families",
    },
    "ds_retained_subnet_keeps_exposure": {
        "id": "IMGBM_FVT_VALIDATE_V043",
        "title": "TC-FVT-011: a retained Podman IPv6 subnet keeps the exposure",
    },
    "ds_exposure_ends_without_subnet": {
        "id": "IMGBM_FVT_VALIDATE_V044",
        "title": "TC-FVT-011: the exposure ends on a network without an IPv6 subnet",
    },
    "ds_ipv4_only_hostnames_no_ipv6": {
        "id": "IMGBM_FVT_VALIDATE_V045",
        "title": "TC-FVT-012: IPv4-only mode uses hostnames and serves no IPv6",
    },
    "ds_previous_certificate_fails_tls": {
        "id": "IMGBM_FVT_VALIDATE_V046",
        "title": "TC-FVT-012: an image trusting the previous Pulp certificate fails TLS",
    },
    # ── Hostname mode (ER-IMG-001 FR-2.1, FR-3.1): IPv4-only and dual-stack ──
    "oim_name_resolves": {
        "id": "IMGBM_FVT_PRECHECK_V006",
        "title": "Verify the OIM name resolves to the declared IPv4 and IPv6 addresses",
    },
    "admin_ipv6_assigned": {
        "id": "IMGBM_FVT_PRECHECK_V007",
        "title": "Verify SYSTEM_ADMIN_NIC_IPV6, when declared, is assigned to an interface",
    },
    "services_by_name": {
        "id": "IMGBM_FVT_PREPARE_V013",
        "title": "Verify the registry and MinIO answer by the OIM name over each declared family",
    },
    "status_hostname_endpoints": {
        "id": "IMGBM_FVT_BUILD_V034",
        "title": "Verify build_status.yml records hostname endpoints and the boot endpoint rule",
    },
    "ds_failures_stop_naming_component": {
        "id": "IMGBM_NFT_025",
        "title": "TC-NFT-004: failures stop the run naming the component and leak no secret",
    },
    "ds_no_success_status_after_failed_endpoint": {
        "id": "IMGBM_NFT_026",
        "title": "TC-NFT-004: no success status after a failed endpoint verification",
    },
    "ds_rerun_is_idempotent": {
        "id": "IMGBM_NFT_027",
        "title": "TC-NFT-004: an unchanged rerun keeps containers and images, no cleanup after a fix",
    },
    "ds_run_output_lists_families_and_endpoints": {
        "id": "IMGBM_NFT_028",
        "title": "TC-NFT-006: the run output lists the served families and the endpoints",
    },
    "ds_rollback_and_upgrade": {
        "id": "IMGBM_NFT_029",
        "title": "TC-NFT-007: rollback by removing the IPv6 value and the certificate upgrade",
    },
}
