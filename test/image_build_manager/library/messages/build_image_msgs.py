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
Image Build Manager — Test Messages

All test names, log messages, assertion messages, and function messages
for the build_image FVT automation.
"""

# =============================================================================
# TEST NAMES (displayed in test output header)
# =============================================================================

TEST_NAMES = {
    # Deploy
    "deploy_playbook": (
        "Deploy: image_build_manager ({tag})"
    ),
    "deploy_playbook_full": (
        "Deploy: image_build_manager (default: prepare + build)"
    ),

    # Storage backend
    "storage_backend": (
        "Verify S3 storage backend is configured and operational"
    ),
    "minio_container_running": (
        "Verify MinIO container is running"
    ),

    # S3
    "s3cmd_working": "Verify s3cmd is installed and configured",
    "s3_buckets_created": "Verify required S3 buckets exist",
    "s3_bucket_images": (
        "Verify {arch} images are pushed to S3 bucket"
    ),

    # Registry
    "registry_container_running": (
        "Verify registry container is running"
    ),
    "registry_images": (
        "Verify {arch} base and compute images in registry"
    ),

    # Build status
    "build_status_file": (
        "Verify build_status.yml exists and reports success"
    ),

    # Functional groups
    "functional_groups_built": (
        "Verify all configured {arch} functional groups were built"
    ),

    # Image package verification
    "image_packages": (
        "Verify packages installed in {arch} S3 images"
    ),

    # Cleanup verification
    "containers_removed": (
        "Verify MinIO and registry containers removed after cleanup"
    ),
    "services_removed": (
        "Verify MinIO and registry systemd services stopped after cleanup"
    ),
    "firewall_ports_closed": (
        "Verify firewall ports (9000, 9001, 5000) closed after cleanup"
    ),
    "s3_artifacts_removed": (
        "Verify managed S3 storage removed after cleanup"
    ),
    "s3cfg_removed": (
        "Verify s3cmd configuration removed after cleanup"
    ),
    "credentials_removed": (
        "Verify credentials files removed after cleanup"
    ),
    "build_output_removed": (
        "Verify build_status.yml removed after cleanup"
    ),
    "registry_cleaned": (
        "Verify registry has no images after cleanup"
    ),

    # Prepare verification
    "clone_status": (
        "Verify repository is cloned and synced on target"
    ),
    "s3cmd_configured": (
        "Verify s3cmd is installed and configured"
    ),
    "firewall_ports_open": (
        "Verify service ports (9000, 9001, 5000) are listening"
    ),
    "services_active": (
        "Verify MinIO and registry systemd services are active"
    ),
    "credentials_present": (
        "Verify credentials file is configured on the execution OIM"
    ),
    "registry_reachable": (
        "Verify container registry is reachable"
    ),

    # Validate verification
    "input_config_exists": (
        "Verify image_build_config.yml exists on target"
    ),
}

# =============================================================================
# TEST LOG MESSAGES
# =============================================================================

TEST_LOG_MSGS = {
    # Container messages
    "container_running": "Container {container} is running",
    "container_not_running": (
        "Container {container} is NOT running"
    ),

    # Storage backend
    "storage_backend_minio": (
        "S3 backend: MinIO (local container)"
    ),
    "storage_backend_powerscale": (
        "S3 backend: PowerScale (external)"
    ),
    "storage_backend_skip_minio_check": (
        "S3 backend is PowerScale — skipping MinIO container check"
    ),

    # S3
    "s3cmd_ok": "s3cmd is installed and working",
    "s3cmd_failed": "s3cmd check failed",
    "s3_buckets_ok": (
        "All {count} required S3 buckets present"
    ),
    "s3_buckets_missing": (
        "{count} S3 bucket(s) missing"
    ),
    "s3_images_ok": (
        "All images pushed to S3 for {count} functional groups"
    ),
    "s3_images_missing": (
        "{count} functional group(s) have missing S3 images"
    ),

    # AArch64 build node
    "aarch64_not_configured": (
        "aarch64_inventory_host_ip is not configured — skipping"
    ),
    "aarch64_ssh_ok": "Passwordless SSH to {host} works",
    "aarch64_ssh_failed": "Passwordless SSH to {host} failed",
    "aarch64_architecture_ok": "Node {host} is running aarch64",
    "aarch64_architecture_failed": (
        "Node {host} does not report aarch64 architecture"
    ),
    "aarch64_work_dirs_ok": (
        "All {count} work directories exist on {host}"
    ),
    "aarch64_work_dirs_failed": (
        "{count} work directories are missing on {host}"
    ),
    "aarch64_builder_image_ok": (
        "Podman and AArch64 builder image verified on {host}"
    ),
    "aarch64_builder_image_failed": (
        "Podman or AArch64 builder image verification failed on {host}"
    ),
    "aarch64_regctl_ok": "regctl is functional on {host}",
    "aarch64_regctl_failed": "regctl is not functional on {host}",

    # Registry
    "registry_images_ok": (
        "All {arch} images found in registry"
    ),
    "registry_images_missing": (
        "{count} image(s) missing from registry"
    ),

    # Build status
    "build_status_ok": (
        "build_status.yml exists and overall_status is success"
    ),
    "build_status_failed": (
        "build_status.yml check failed"
    ),

    # Functional groups
    "functional_groups_ok": (
        "All {count} configured {arch} functional groups built"
    ),
    "functional_groups_missing": (
        "{count} functional group(s) not found in build output"
    ),

    # Image packages
    "image_packages_ok": (
        "All packages verified in all {arch} images"
    ),
    "image_packages_failed": (
        "{count} image(s) have missing packages"
    ),

    # Prerequisite
    "squashfs_tools_not_installed": (
        "squashfs-tools package is NOT installed. "
        "Required to mount and verify S3 images."
    ),

    # Clone / sync
    "clone_start": (
        "Cloning repo to {host}:{path}"
    ),
    "clone_exists": (
        "Repo already exists at {host}:{path}"
    ),
    "clone_force": (
        "Force clone: removing {path} on {host}"
    ),
    "sync_dataset_start": (
        "Syncing dataset '{dataset}' to {host}:{path}"
    ),
    "sync_dataset_ok": (
        "Dataset synced successfully"
    ),

    # Cleanup extended
    "services_removed_ok": (
        "All systemd services stopped and removed"
    ),
    "cleanup_verify_prerequisite": (
        "Postcondition check: the cleanup playbook must have completed first"
    ),
    "containers_removed_ok": "All managed containers removed",
    "containers_still_exist": "Managed containers remain after cleanup",
    "services_still_active": (
        "{count} service(s) still active"
    ),
    "firewall_ports_closed_ok": (
        "All firewall ports closed"
    ),
    "firewall_ports_still_open": (
        "{count} port(s) still open"
    ),
    "s3_artifacts_removed_ok": "Managed MinIO storage removed",
    "s3_artifacts_still_exist": "Managed MinIO storage still exists",
    "cleanup_powerscale_s3_skip": (
        "PowerScale buckets are external and retained by full cleanup"
    ),
    "cleanup_powerscale_s3cfg_skip": (
        "PowerScale s3cmd configuration is retained by full cleanup"
    ),
    "s3cfg_removed_ok": "s3cmd configuration removed",
    "s3cfg_still_exists": "s3cmd configuration still exists",
    "credentials_removed_ok": "All credentials files removed",
    "credentials_still_exist": "{count} credential file(s) still exist",
    "credentials_preserved_ok": (
        "Credential file and vault key preserved (cleanup_credentials: false)"
    ),
    "credentials_not_preserved": (
        "{count} credential file(s) removed although cleanup_credentials is false"
    ),
    "build_output_removed_ok": "build_status.yml removed",
    "build_output_still_exists": "build_status.yml still exists",
    "registry_cleaned_ok": "Registry cleaned (no images)",
    "registry_still_has_images": (
        "Tagged repositories remaining: {count}"
    ),

    # Prepare extended
    "clone_ok": "Repository cloned and synced",
    "clone_failed": "Repository clone check failed",
    "s3cmd_configured_ok": "s3cmd installed and configured",
    "s3cmd_not_configured": "s3cmd not fully configured",
    "firewall_ports_open_ok": "All service ports listening",
    "firewall_ports_missing": "{count} port(s) not listening",
    "services_active_ok": "All systemd services active",
    "services_inactive": "{count} service(s) not active",
    "credentials_present_ok": "Credentials file present",
    "credentials_missing": "Credentials file missing",
    "registry_reachable_ok": "Registry is reachable",
    "registry_not_reachable": "Registry is NOT reachable",

    # Validate extended
    "input_config_ok": "image_build_config.yml present",
    "input_config_missing": "image_build_config.yml not found",
    "oci_target_config_ok": "Target image_build_config.yml passes validate tag",
    "oci_target_config_failed": "Target image_build_config.yml fails validate tag",
    "oci_variant_ok": "External registry variant '{case}' matched its expected result",
    "oci_variant_unexpected": "External registry variant '{case}' did not match its expected result",
    "oci_registry_not_configured": "external registry is not configured on this OIM",

    # repo_ssl_verify
    "repo_ssl_verify_ok": (
        "repo_ssl_verify effective value: {value} ({source})"
    ),
    "repo_ssl_verify_missing": (
        "repo_ssl_verify configuration is invalid"
    ),
    "repo_ssl_verify_applied_ok": (
        "repo_ssl_verify is wired into all build templates"
    ),
    "repo_ssl_verify_not_applied": (
        "repo_ssl_verify wiring missing in {count} template(s)"
    ),
    "repo_ssl_verify_applied_blocked": (
        "Template check blocked by invalid repo_ssl_verify configuration"
    ),

    # External repo_manager contract
    "contract_validation_ok": "External repo_status contract validation passed",
    "contract_validation_failed": "External repo_status contract validation failed",
    "contract_parse_failed": "External repo_status parsing failed",
    "contract_port_ok": "External contract: port {port} propagated correctly",
    "contract_cert_ok": "External contract: certificate metadata propagated",
    "contract_producer_ignored_ok": "External contract: producer metadata accepted and ignored",
    "contract_rejected_ok": "External contract: invalid status correctly rejected",
    "contract_rejection_expected": "External contract: expected rejection but validation passed",
    "contract_sample_ok": "External contract: bundled {sample} sample passes full pipeline",
    "contract_deploy_ok": (
        "Playbook passed with external repo_status (duration={duration:.1f}s, path={path})"
    ),
    "contract_deploy_failed": (
        "Playbook failed with external repo_status (rc={rc}, duration={duration:.1f}s)"
    ),
    # Phase 1: remote repo_manager
    "contract_remote_oim_ready": "External OIM ready: {details}",
    "contract_remote_oim_failed": "External OIM not ready: {error}",
    "contract_remote_repo_manager_started": (
        "Running repo_manager on external OIM {ip} (tags={tags})"
    ),
    "contract_remote_repo_manager_ok": (
        "repo_manager completed on external OIM (duration={duration:.1f}s)"
    ),
    "contract_remote_repo_manager_failed": (
        "repo_manager failed on external OIM (rc={rc}, duration={duration:.1f}s)"
    ),
    "contract_remote_fetch_ok": "Fetched repo_status.yml from {ip}:{remote_path} -> {local_path}",
    "contract_remote_fetch_failed": "Failed to fetch repo_status.yml from external OIM: {error}",
    "contract_external_source_ok": "repo_status source is external: {details}",
    "contract_external_source_failed": "repo_status source is NOT external: {details}",
    "contract_negative_ok": "Playbook rejected the staged repo_status at '{task}' naming '{text}'",
    "contract_negative_failed": (
        "Playbook did not reject the staged repo_status as expected (rc={rc})"
    ),

    # Phase 2: cleanup
    "contract_cleanup_remote_ok": "repo_manager cleanup completed on external OIM {ip}",
    "contract_cleanup_remote_failed": "repo_manager cleanup failed on external OIM: {error}",
    "contract_cleanup_verify_ok": "External OIM cleanup verified: {details}",
    "contract_cleanup_verify_failed": "External OIM cleanup verification failed: {details}",
    "contract_cleanup_staging_ok": "Local staging directory removed: {path}",
    "contract_cleanup_staging_failed": "Failed to remove local staging directory: {path}",
    "contract_cleanup_staging_absent": "Local staging directory already absent: {path}",
    # cleanup_images
    "cleanup_images_s3_ok": (
        "All S3 images deleted after cleanup_images"
    ),
    "cleanup_images_s3_still_exist": (
        "S3 images still present after cleanup_images"
    ),
    "cleanup_images_s3_not_initialized": (
        "S3 image cleanup is not applicable in the current lifecycle state"
    ),
    "cleanup_images_registry_ok": (
        "All registry images deleted after cleanup_images"
    ),
    "cleanup_images_registry_still_exist": (
        "Registry images still present after cleanup_images"
    ),
    "cleanup_images_registry_not_initialized": (
        "Registry image cleanup is not applicable in the current lifecycle state"
    ),

    # Build status
    "build_status_not_found": (
        "build_status.yml not found (build tag not run yet)"
    ),

    # Deploy
    "playbook_start": (
        "Running: {playbook} ({tag})"
    ),
    "playbook_success": (
        "Playbook completed (rc=0, duration={duration:.1f}s)"
    ),
    "playbook_failed": (
        "Playbook failed (rc={rc}, duration={duration:.1f}s)"
    ),

    # Precheck
    "connectivity_ok": "Target host is reachable",
    "connectivity_failed": "Target host connectivity check failed",
    "env_vars_ok": "All required OMNIA env vars present",
    "env_vars_missing": "{count} required env var(s) missing",
    "hostname_domain_ok": "Hostname and domain match omnia.env",
    "hostname_domain_mismatch": "Hostname or domain mismatch",
    "admin_ip_ok": "Admin IP assigned to local interface",
    "admin_ip_not_assigned": "Admin IP not assigned to any interface",
    "omnia_setup_ok": "omnia.sh setup completed",
    "omnia_setup_incomplete": "omnia.sh setup incomplete",

    # OCI boot-ready contract
    "oci_boot_ready_ok": "Boot set accepted: {versions}",
    "oci_probe_ok": "{detail}",
    "oci_probe_failed": "Expected {expected}; observed {observed}",
    "oci_probe_skipped": (
        "External registry lab not configured: set OMNIA_OCI_LAB_HOST, "
        "OMNIA_OCI_LAB_CA_FILE and the lab credentials in test_creds.yml"
    ),
    "oci_canary_ok": "Credential canary absent from every probe output",
    "oci_canary_failed": "Credential canary found in: {artifacts}",
    "oci_temp_config_ok": "Session configuration is 0600 root-owned and removed",
    "oci_temp_config_failed": "Session configuration check failed: state={state} removed={removed}",
    "oci_input_ok": "Unsafe {field} rejected before any command",
    "oci_input_failed": "Unsafe {field} was not rejected before commands ran",
    "oci_provenance_ok": "{detail}",
    "oci_provenance_failed": "Expected {expected}; observed {observed}",
    "oci_provenance_skipped": (
        "local registry {registry} is not reachable through regctl, or source image "
        "{source}:10.2 is not in it"
    ),
    "oci_boot_ready_rejected": "Image {kind} rejected, missing {path}",
    "oci_layers_ok": "{shared} base layer(s) preserved and stored once",
    "oci_layers_bad": "Layer preservation or sharing check failed",
}

# =============================================================================
# TEST ASSERT MESSAGES (user-friendly with instructions)
# =============================================================================

_BORDER = "\u2550" * 74

TEST_ASSERT_MSGS = {
    "cleanup_postcondition_failed": (
        "{check} cleanup postcondition failed: {error}\n"
        "HOW TO FIX:\n"
        "  1. Confirm the cleanup playbook completed successfully\n"
        "  2. Inspect the cleanup playbook output and rerun verification"
    ),
    "container_not_running": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 CONTAINER CHECK FAILED: {container}\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 Status: {status}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Check container: podman ps -a | grep {container}\n"
        "\u2551   2. Check logs: podman logs {container}\n"
        "\u2551   3. Restart: podman restart {container}\n"
        "\u2551   4. Re-run playbook:\n"
        "\u2551      ansible-playbook image_build_manager.yml\n"
        "\u2551      or: run_validation image_build_manager deploy\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "s3_buckets_missing": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 S3 BUCKET CHECK FAILED\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 Missing buckets:\n"
        "{missing_list}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Check s3cmd: s3cmd ls\n"
        "\u2551   2. Check MinIO: podman logs minio-server\n"
        "\u2551   3. Re-run playbook:\n"
        "\u2551      ansible-playbook image_build_manager.yml\n"
        "\u2551      or: run_validation image_build_manager deploy\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "aarch64_ssh_failed": (
        "Passwordless SSH to aarch64 node {host} failed: {error}\n"
        "HOW TO FIX:\n"
        "  1. Verify the configured AArch64 host is reachable\n"
        "  2. Re-run the build preparation to install the SSH key"
    ),
    "aarch64_architecture_failed": (
        "AArch64 node {host} architecture verification failed: {error}\n"
        "HOW TO FIX:\n"
        "  1. Confirm aarch64_inventory_host_ip points to an ARM node\n"
        "  2. Run uname -m and uname -r on that node"
    ),
    "aarch64_work_dirs_failed": (
        "AArch64 work-directory verification failed on {host}: {error}\n"
        "HOW TO FIX:\n"
        "  1. Check the execution OIM OMNIA_DATA_PATH\n"
        "  2. Re-run the Image Build Manager build preparation"
    ),
    "aarch64_builder_image_failed": (
        "AArch64 builder-image verification failed on {host}: {error}\n"
        "HOW TO FIX:\n"
        "  1. Verify Podman is installed on the AArch64 node\n"
        "  2. Check podman images for an aarch64-image builder image"
    ),
    "aarch64_regctl_failed": (
        "regctl verification failed on {host}: {error}\n"
        "HOW TO FIX:\n"
        "  1. Check /usr/local/bin/regctl on the AArch64 node\n"
        "  2. Re-run the Image Build Manager build preparation"
    ),

    "s3_images_missing": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 S3 IMAGES MISSING\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 Missing images for functional group(s):\n"
        "{missing_list}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Check S3: s3cmd ls -Hr s3://boot-images\n"
        "\u2551   2. Check build logs: ls {log_path}\n"
        "\u2551   3. Re-run playbook:\n"
        "\u2551      ansible-playbook image_build_manager.yml\n"
        "\u2551      or: run_validation image_build_manager deploy\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "registry_images_missing": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 REGISTRY IMAGES MISSING\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 Registry: {registry_url}\n"
        "\u2551 Missing:\n"
        "{missing_list}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Check registry: regctl repo ls {registry_url}\n"
        "\u2551   2. Check build logs: ls {log_path}\n"
        "\u2551   3. Re-run playbook:\n"
        "\u2551      ansible-playbook image_build_manager.yml\n"
        "\u2551      or: run_validation image_build_manager deploy\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "build_status_failed": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 BUILD STATUS CHECK FAILED\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 {error}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Check output: cat {status_path}\n"
        "\u2551   2. Check build logs: ls {log_path}\n"
        "\u2551   3. Re-run playbook:\n"
        "\u2551      ansible-playbook image_build_manager.yml\n"
        "\u2551      or: run_validation image_build_manager deploy\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "playbook_failed": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 PLAYBOOK EXECUTION FAILED\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 Playbook: {playbook}\n"
        "\u2551 Tag: {tag}\n"
        "\u2551 Exit code: {rc}\n"
        "\u2551 Duration: {duration:.1f}s\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Check the playbook output above\n"
        "\u2551   2. Check logs: ls {log_path}\n"
        "\u2551   3. Re-run playbook:\n"
        "\u2551      ansible-playbook image_build_manager.yml\n"
        "\u2551      or: run_validation image_build_manager deploy\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "connectivity_failed": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 TARGET CONNECTIVITY FAILED\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 {error}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Verify oim_server_ip in test_config.yml\n"
        # gitleaks:allow — user-facing instruction, not a leaked secret
        "\u2551   2. Verify SSH user/password: "
        "./setup_env.sh --set-creds\n"
        "\u2551   3. Test manually: ssh root@<oim_server_ip>\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "env_vars_missing": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 OMNIA ENV VARS MISSING ON TARGET\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 {error}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Run: omnia.sh --setup-venv on the target server\n"
        "\u2551   2. Verify: cat /etc/profile.d/omnia-env.sh\n"
        "\u2551   3. Check all required env vars in omnia.env\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "hostname_domain_mismatch": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 HOSTNAME / DOMAIN MISMATCH\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 {error}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Check actual: hostname -s (short), hostname -d (domain)\n"
        "\u2551   2. Update SYSTEM_HOSTNAME / SYSTEM_DOMAIN_NAME in omnia.env\n"
        "\u2551   3. Or: hostnamectl set-hostname <hostname>.<domain>\n"
        "\u2551   4. Re-run: omnia.sh --setup-venv\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "admin_ip_not_assigned": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 ADMIN IP NOT ASSIGNED\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 {error}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Check assigned IPs: hostname -I\n"
        "\u2551   2. Verify SYSTEM_ADMIN_NIC_IPV4 in omnia.env matches one of them\n"
        "\u2551   3. Re-run: omnia.sh --setup-venv\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "omnia_setup_incomplete": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 OMNIA SETUP INCOMPLETE\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 {error}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Run: ./omnia.sh --setup-venv\n"
        "\u2551   2. Verify: /etc/omnia/omnia.env exists\n"
        "\u2551   3. Verify: /etc/profile.d/omnia-env.sh exists\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),
    "oci_probe_assert": "External registry probe check failed: {detail}",
    "oci_canary_assert": "Credential canary leaked into: {artifacts}",
    "oci_temp_config_assert": "Session configuration check failed: state={state} removed={removed}",
    "oci_input_assert": "Unsafe {field} was not rejected before commands ran",
    "oci_provenance_assert": "Provenance check failed: {detail}",
    "oci_boot_ready_failed": (
        "OCI boot-ready check did not behave as required: {error}"
    ),
    "oci_layers_failed": (
        "OCI layer preservation or sharing check failed: {error}"
    ),

    "contract_failed": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 EXTERNAL REPO CONTRACT VALIDATION FAILED\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 Errors: {errors}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Verify the external repo_status.yml has overall_status: success\n"
        "\u2551   2. Verify it contains a non-empty repositories section\n"
        "\u2551   3. Verify repo URLs follow https://<host>/<path>/ format\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "contract_parse_failed": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 EXTERNAL REPO STATUS PARSE FAILED\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 Error: {error}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Verify the file exists and is valid YAML\n"
        "\u2551   2. Verify it contains overall_status and repositories keys\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "contract_rejection_expected": (
        "External contract: expected rejection but validation passed.\n"
        "HOW TO FIX:\n"
        "  1. Verify the validator rejects status != success\n"
        "  2. Verify the validator rejects empty/missing repositories"
    ),

    "contract_not_external": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 repo_status.yml IS NOT FROM AN EXTERNAL SOURCE\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 Problem: {details}\n"
        "\u2551 Repository hosts: {hosts}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Place the repo_status.yml produced by the external Repo Manager\n"
        "\u2551      at repo_manager_output_path (or the project output path)\n"
        "\u2551   2. Optionally pin it with external_repo_host in test_config.yml\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "contract_path_not_consumed": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 STAGED repo_status.yml WAS NOT CONSUMED\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 Expected 'Repo manager output: {path}' in the playbook output\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Verify -e repo_manager_output_path is honoured by image_build_setup\n"
        "\u2551   2. Check the playbook output above for the path it used\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "contract_negative_failed": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 EXTERNAL CONTRACT NEGATIVE CONTROL FAILED\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 Expected the playbook to fail at: {task}\n"
        "\u2551 Expected the output to name: {text}\n"
        "\u2551 Exit code: {rc}\n"
        "\u2551 Staged repo_status: {path}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. If the playbook passed, it ignored the staged file\n"
        "\u2551   2. Otherwise read the failing task in the output above\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    "contract_deploy_failed": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 EXTERNAL CONTRACT DEPLOY FAILED\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 Playbook: {playbook}\n"
        "\u2551 Exit code: {rc}\n"
        "\u2551 Duration: {duration:.1f}s\n"
        "\u2551 External repo_status: {path}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Check the playbook output above\n"
        "\u2551   2. Verify the external repo_status.yml has reachable URLs\n"
        "\u2551   3. Verify the certificate path exists on the OIM\n"
        "\u2551   4. Check logs: ls {log_path}\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),

    # Phase 2: cleanup assertions
    "contract_cleanup_remote_failed": (
        "repo_manager cleanup failed on external OIM: {error}\n"
        "HOW TO FIX:\n"
        "  1. SSH to the external OIM and run repo_manager --tags cleanup manually\n"
        "  2. Check repo_manager logs on the external OIM"
    ),
    "contract_cleanup_verify_failed": (
        "External OIM cleanup verification failed: {details}\n"
        "HOW TO FIX:\n"
        "  1. SSH to the external OIM and check if repo_status.yml still exists\n"
        "  2. Run repo_manager --tags cleanup again"
    ),
    "contract_cleanup_staging_failed": (
        "Failed to remove local staging directory: {path}\n"
        "HOW TO FIX:\n"
        "  1. Remove it manually: rm -rf {path}\n"
        "  2. Check file permissions"
    ),
    # Phase 1: remote repo_manager assertions
    "contract_remote_oim_not_ready": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 EXTERNAL OIM IS NOT READY\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 {error}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. Verify the external OIM IP in test_config.yml (external_oim.ip)\n"
        "\u2551   2. Verify SSH credentials in test_creds.yml (external_oim_password)\n"
        "\u2551   3. Verify Omnia source and venv exist on the external OIM\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),
    "contract_remote_repo_manager_failed": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 REPO MANAGER FAILED ON EXTERNAL OIM\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 External OIM: {ip}\n"
        "\u2551 Tags: {tags}\n"
        "\u2551 Exit code: {rc}\n"
        "\u2551 Duration: {duration:.1f}s\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. SSH to {ip} and check repo_manager logs\n"
        "\u2551   2. Verify Pulp is running on the external OIM\n"
        "\u2551   3. Try running repo_manager manually on {ip}\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),
    "contract_remote_fetch_failed": (
        "\n\u2554" + _BORDER + "\u2557\n"
        "\u2551 FAILED TO FETCH repo_status.yml FROM EXTERNAL OIM\n"
        "\u2560" + _BORDER + "\u2563\n"
        "\u2551 External OIM: {ip}\n"
        "\u2551 Remote path: {remote_path}\n"
        "\u2551 Error: {error}\n"
        "\u2551\n"
        "\u2551 HOW TO FIX:\n"
        "\u2551   1. SSH to {ip} and check if {remote_path} exists\n"
        "\u2551   2. Verify repo_manager completed successfully\n"
        "\u255a" + _BORDER + "\u255d\n"
    ),
}

# =============================================================================
# FUNCTION MESSAGES (for library functions)
# =============================================================================

BUILD_IMAGE_MSGS = {
    "validation_summary": (
        "\nValidation Summary:\n"
        "- Total: {total}\n"
        "- Passed: {passed}\n"
        "- Failed: {failed}\n"
        "- Skipped: {skipped}\n"
    ),
}
