# Image Build Manager Functional Verification Tests

This document is the authoritative test-case registry for
`test/image_build_manager/fvt/`. It describes what each test validates and the
condition required for the test to pass.

All test-case metadata is defined in
`library/vars/test_case_vars.py`. Test files must obtain the ID and title from
that registry; IDs and titles must not be hardcoded in test implementations.

## Test-case ID standard

IDs use `IMGBM_FVT_<PHASE>_<TYPE><SEQ>`:

| Segment | Meaning | Values or example |
|---------|---------|-------------------|
| `IMGBM` | Image Build Manager domain | Fixed domain code |
| `FVT` | Functional Verification Test level | Fixed test-level code |
| `PHASE` | Lifecycle phase | `PRECHECK`, `VALIDATE`, `PREPARE`, `BUILD`, `CLEANUP_IMAGES`, `CLEANUP`, or `FULL` |
| `TYPE` | Whether the case changes or inspects state | `E` runs a playbook; `V` verifies postconditions |
| `SEQ` | Stable sequence appended to the type | Three digits, starting at `001` |

For example, `IMGBM_FVT_PREPARE_E001` runs the prepare playbook and
`IMGBM_FVT_PREPARE_V001` verifies its first postcondition. The sequence is a
stable identifier, not a global execution position. Execution is controlled
first by lifecycle phase, then by suite, and finally by
`@pytest.mark.order(n)` inside that suite.

## Effective execution order

An untagged `verify` run excludes deploy and cleanup tests and executes the
verification suites in this order:

| Phase | Suite order |
|-------|-------------|
| precheck | `connectivity` |
| validate | `status` → `dual_stack` (deploy-marked; run with `validate exec --suite dual_stack`) |
| prepare | `container` → `s3` → `dual_stack` |
| build | `aarch64` → `s3` → `registry` → `naming` → `image_verification` |

Within the AArch64 suite, checks run in dependency order: passwordless SSH,
architecture, work directories, builder image, and `regctl`.

## Precheck test cases

These cases confirm that the execution OIM is reachable and that its installed
Omnia environment matches the host. Deploy cases run only with the `test`
command; `verify` runs only the verification cases.

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 0 | IMGBM_FVT_PRECHECK_E001 | `test_deploy_precheck` | deploy, sanity | Runs `image_build_manager.yml --tags precheck`. | Playbook exits successfully. |
| 1 | IMGBM_FVT_PRECHECK_V001 | `test_target_connectivity` | sanity | Connects to the configured test target; remote mode verifies SSH. | Target command/SSH connection succeeds. |
| 2 | IMGBM_FVT_PRECHECK_V002 | `test_env_vars_present` | sanity | Reads required values from the target Omnia environment. | `OMNIA_DATA_PATH`, `OMNIA_PROJECT_NAME`, `SYSTEM_ADMIN_NIC_IPV4`, `SYSTEM_HOSTNAME`, and `SYSTEM_DOMAIN_NAME` are present. |
| 3 | IMGBM_FVT_PRECHECK_V003 | `test_hostname_domain` | sanity | Compares the target hostname and domain with `omnia.env`. | Short hostname and domain match the configured values. |
| 4 | IMGBM_FVT_PRECHECK_V004 | `test_admin_ip_assigned` | sanity | Compares `SYSTEM_ADMIN_NIC_IPV4` with local interface addresses. | Configured admin IP is assigned to an interface on the execution OIM. |
| 5 | IMGBM_FVT_PRECHECK_V005 | `test_omnia_setup` | sanity | Checks the system-wide environment files created by `omnia.sh`. | `/etc/omnia/omnia.env` and `/etc/profile.d/omnia-env.sh` exist. |
| 6 | IMGBM_FVT_PRECHECK_V006 | `test_oim_name_resolves` | sanity | Resolves the OIM name (`SYSTEM_OIM_HOSTNAME`, else hostname and domain) with `getent ahosts`. | The name resolves to the declared IPv4 and, when declared, the IPv6 address (hostname mode, both stack modes). |
| 7 | IMGBM_FVT_PRECHECK_V007 | `test_admin_ipv6_assigned` | sanity | Reads `SYSTEM_ADMIN_NIC_IPV6` and the interface addresses. | The declared IPv6 is assigned; skipped in IPv4-only mode. |

## Validate test cases

These cases validate the effective runtime inputs without building images.
`IMGBM_FVT_VALIDATE_V004` belongs to this phase because it checks build-template
wiring before a build begins and executes in the `validate/status` suite.
The validate tag does not require or validate `repo_status.yml`; that external
contract is consumed only by build, execute, architecture-specific, and
default build flows.

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 0 | IMGBM_FVT_VALIDATE_E001 | `test_deploy_validate` | deploy, sanity | Runs `image_build_manager.yml --tags validate`. | Playbook exits successfully. |
| 1 | IMGBM_FVT_VALIDATE_V001 | `test_input_config_exists` | sanity | Resolves the active project input directory on the target. | `image_build_config.yml` exists at the runtime input path. |
| 2 | IMGBM_FVT_VALIDATE_V002 | `test_credentials_present` | sanity | Resolves the separate domain-credential path on the execution OIM. | `image_build_credentials.yml` exists; credential values are not printed. |
| 3 | IMGBM_FVT_VALIDATE_V003 | `test_repo_ssl_verify_config` | sanity | Reads the explicit or default effective `repo_ssl_verify` value. | Configuration resolves to a valid Boolean value and its source is reported. |
| 4 | IMGBM_FVT_VALIDATE_V004 | `test_repo_ssl_verify_applied` | x86_64, functional | Inspects the Image Thrillhouse base and compute source templates. | Both templates reference `repo_ssl_verify`, `sslverify`, and `gpgcheck`; the case skips when the effective configuration cannot be read or validated. |
| 5 | IMGBM_FVT_VALIDATE_V005 | `test_target_config_validates_on_oim` | sanity | Runs the validate tag against the active target configuration. | Playbook exits successfully with the target `external_oci_registry` section, if any. |
| 6 | IMGBM_FVT_VALIDATE_V006 | `test_external_registry_variant` (12 parametrized cases) | sanity | Runs the validate tag against temporary input and log directories (`input_project_dir`, `log_dir`) for valid, absent, and invalid `external_oci_registry` values and the cleanup flag. The target files are not modified. Local OIM only. | Valid cases exit successfully (the cleanup-flag warning appears in the validation log); invalid cases fail and name the field. Requirements: FR-2.1 and AC-002, AC-008, AC-012 (TC-FVT-007). |

## Build test cases — OCI packaging and external registry

Run with `./run_validation.sh fvt_image_build_manager build verify --suite oci`. The registry cases (V023-V029) skip unless the target is configured: set `OMNIA_OCI_LAB_HOST`, `OMNIA_OCI_LAB_PORT`, and `OMNIA_OCI_LAB_CA_FILE`. Use `OMNIA_OCI_LAB_NAMESPACE` for the Harbor project (default `omnia-lab`). The account comes from `OMNIA_OCI_TEST_USERNAME` and `OMNIA_OCI_TEST_PASSWORD` when set, otherwise from `oci_lab_registry_username` and `oci_lab_registry_password` in `test_creds.yml`. Set the environment variables inline for the run so the password is never stored in a file.

Run the registry cases against a live Harbor endpoint by setting those variables to that endpoint's host, port, namespace, and CA certificate path. The probes are read-only: nothing is pushed.

| ID | Test | Marker | What it verifies | Expected |
|----|------|--------|------------------|----------|
| IMGBM_FVT_BUILD_V020 | `test_oci_boot_ready_complete` | x86_64, sanity | A Thrillhouse OCI image is accepted by the boot-ready check (FR-1.5). | Accepted; kernel version reported. |
| IMGBM_FVT_BUILD_V021 | `test_oci_boot_ready_incomplete` (3 cases) | x86_64, sanity | Images missing the kernel, initramfs, or modules are rejected. | Rejected, naming the missing path. |
| IMGBM_FVT_BUILD_V022 | `test_oci_layers_preserved` | sanity | Layers are preserved and each base layer is stored once. | Shared layers stored once. |
| IMGBM_FVT_BUILD_V023 | `test_tls_default_rejects_untrusted_certificate` | sanity | TLS verification is enforced by default (FR-3.2, TC-FVT-013). | Untrusted certificate rejected with a TLS error naming the host. |
| IMGBM_FVT_BUILD_V024 | `test_custom_ca_used_by_precheck_and_push` | sanity | `ca_cert_path` is trusted by the precheck and the session push configuration (AC-012). | Precheck passes; `regctl` reads the registry with the CA. |
| IMGBM_FVT_BUILD_V025 | `test_tls_disabled_is_explicit_opt_out` | sanity | `tls_verify: false` skips verification and logs a warning (AC-012). | Untrusted certificate accepted; the validation log warns. |
| IMGBM_FVT_BUILD_V026 | `test_robot_account_name_used_exactly` | sanity | A robot account with `$` and `+` is used exactly (FR-3.1, TC-FVT-012). | Stored name matches; registry read succeeds. |
| IMGBM_FVT_BUILD_V027 | `test_rejected_secret_fails_without_leak` | sanity | A rejected secret fails with the auth error class and never appears in output (NFR-3). | Auth error for the host; secret absent. |
| IMGBM_FVT_BUILD_V028 | `test_session_configuration_removed_after_run` | sanity | The temporary regctl configuration is removed after the run (TC-FVT-012). | `PROBE_REMOVED exists=False`. |
| IMGBM_FVT_BUILD_V029 | `test_harbor_project_check_accepts_configured_ca` | sanity | The Harbor project API accepts the configured CA, not only the Registry V2 endpoint. | `PROBE_PROJECT accessible=True`. |

### Dual-stack validate suite (ER-IMG-001, Story 1925)

The `validate/dual_stack` suite owns its execution (it is in `SUITE_EXEC_OWNERS`, so the validate
playbook does not run). Every test runs the real task files of the roles, copied by name from their
YAML, and the real modules of the collection through `ansible-playbook` on this host. Nothing is
deployed: inputs are variables, output goes to a temporary directory, and for the Podman cases a
stand-in `podman` presents the chosen network. The tests are `deploy`-marked, so an untagged `verify`
skips them:

```bash
./run_validation.sh fvt_image_build_manager validate exec --suite dual_stack
```

| TC ID | Test | ER case | Validation | Pass criteria |
|-------|------|---------|------------|---------------|
| IMGBM_FVT_VALIDATE_V027 | `test_podman_network_without_ipv6_stops_the_run_with_the_fix` (4 cases) | TC-FVT-002 | The Podman precheck against a network with no subnet, the flag only, a subnet, and IPv4-only. | No subnet and flag-only stop with the fix; a subnet and IPv4-only pass. |
| IMGBM_FVT_VALIDATE_V028 | `test_failing_ipv6_exposure_names_the_address_and_port` (2 cases) | TC-FVT-002, 016 | The per-family health tasks where IPv4 answers 200 and IPv6 does not (a stand-in listener, and the lab MinIO with an unassigned IPv6). | The run fails naming `[address]:port` and the IPv4 endpoint that answers. |
| IMGBM_FVT_VALIDATE_V029 | `test_environment_check_is_not_wider_than_er_main_002` | TC-FVT-016 | Compares the module with `omnia.sh` on eight addresses, then runs link-local and off-interface values. | Both reject the same classes; link-local and off-interface fail with the accepted classes and the same-NIC message. Creates and removes a dummy interface. |
| IMGBM_FVT_VALIDATE_V030 | `test_bracketed_ipv6_endpoint_is_accepted_and_recorded` | TC-FVT-003 | Runs the S3 endpoint checks and renders `build_status.yml`. | `https://[fd00::200]:9021` is recorded unchanged and a reachable bracketed endpoint passes. |
| IMGBM_FVT_VALIDATE_V031 | `test_unbracketed_ipv6_endpoint_is_rejected_with_the_fix` (2 cases) | TC-FVT-003 | Runs the S3 endpoint checks with an unbracketed literal. | Fails naming the value and saying IPv6 literals must be enclosed in brackets. |
| IMGBM_FVT_VALIDATE_V032 | `test_endpoint_url_is_the_hostname_in_every_stack_mode` (2 cases) | TC-FVT-008 | Renders `build_status.yml` for local MinIO. | `endpoint_url` is `http://<hostname>:9000` and never the IPv4 address. |
| IMGBM_FVT_VALIDATE_V033 | `test_no_hostname_stops_before_any_status_is_written` | TC-FVT-008 | Runs the environment check and the render with no OIM name. | Fails naming `SYSTEM_HOSTNAME` and `SYSTEM_DOMAIN_NAME`; no status file is written. |
| IMGBM_FVT_VALIDATE_V034 | `test_local_minio_records_an_empty_boot_endpoint` | TC-FVT-009 | Renders the status and the Orchestrator boot service from it. | `boot_endpoint_url` is empty and the PXE `root=live:` URL uses the endpoint hostname. |
| IMGBM_FVT_VALIDATE_V035 | `test_ipv6_s3_without_a_boot_endpoint_records_it_empty` | TC-FVT-018 | Renders the status for an IPv6-literal S3. | `boot_endpoint_url` is empty. |
| IMGBM_FVT_VALIDATE_V036 | `test_ipv6_s3_with_an_ipv4_boot_endpoint_records_both_unchanged` | TC-FVT-018 | Renders the status with both values. | Both are recorded unchanged. |
| IMGBM_FVT_VALIDATE_V037 | `test_an_unused_boot_endpoint_is_ignored_with_a_warning_and_a_pause` | TC-FVT-018 | MinIO with a configured boot endpoint. | The warning names the value, the run pauses about 10 s, and the record is empty. |
| IMGBM_FVT_VALIDATE_V038 | `test_an_ipv6_boot_endpoint_is_rejected_as_ipv4_only` (2 cases) | TC-FVT-018 | An IPv6 `boot_endpoint_url`, bracketed or not. | Fails saying it must be reachable over IPv4. |
| IMGBM_FVT_VALIDATE_V039 | `test_orchestrator_and_node_scenarios_need_the_lab` (2 cases) | TC-FVT-009, 018 | Documents the cases that need Orchestrator (ER-ORCH-013) or a PXE-booting node. | Reported as skipped with the reason. |

### Dual-stack images and cleanup (ER-IMG-001, Story 1924)

Run with `./run_validation.sh fvt_image_build_manager validate exec --suite dual_stack` (deploy-marked,
real role tasks and modules; the cleanup and exposure cases use throw-away stand-ins and never touch
the lab's MinIO, registry or Podman network).

| TC ID | Test | ER case | Validation | Pass criteria |
|-------|------|---------|------------|---------------|
| IMGBM_FVT_VALIDATE_V040 | `test_the_configured_package_groups_provide_the_tooling_for_every_architecture` (2 cases) | TC-FVT-010 | Runs the real tooling task on the project's `package_groups.yml` per architecture. | Every image provides NetworkManager, nmcli and the cloud-init integration. |
| IMGBM_FVT_VALIDATE_V041 | `test_a_missing_component_fails_naming_the_component_and_every_group` (2 cases) | TC-FVT-010 | Removes cloud-init, then NetworkManager, from the base and every group. | The build fails naming the component for the base image and each group; restoring it passes. |
| IMGBM_FVT_VALIDATE_V042 | `test_cleanup_removes_the_published_ports_for_both_families` | TC-FVT-011 | Runs the real cleanup tasks against a stand-in Quadlet service. | The port answers on IPv4 and IPv6 before and on neither after; unit file and container are gone. |
| IMGBM_FVT_VALIDATE_V043 | `test_a_retained_podman_ipv6_subnet_keeps_the_exposure_and_setup_says_so` | TC-FVT-011 | A published port on the default network, and the setup advisory in `omnia.sh`. | The port answers on IPv6 while the subnet exists; the advisory names the residual exposure and the steps. |
| IMGBM_FVT_VALIDATE_V044 | `test_the_exposure_ends_when_the_network_has_no_ipv6_subnet` | TC-FVT-011 | The same port on a network without and with an IPv6 subnet. | IPv6 is refused without a subnet and accepted with one. |
| IMGBM_FVT_VALIDATE_V045 | `test_ipv4_only_mode_uses_the_hostname_endpoints_and_serves_no_ipv6` | TC-FVT-012 | Real run-output and registry-host tasks with no IPv6 declared. | "serves no IPv6" for MinIO and the registry; the registry host is the OIM name. |
| IMGBM_FVT_VALIDATE_V046 | `test_an_image_trusting_the_previous_pulp_certificate_fails_tls_and_the_operator_is_told` | TC-FVT-012 | A local HTTPS endpoint with a new certificate; the real transition-plan task of Repo Manager. | The old trust anchor fails (curl 60), the new passes, and the plan says to rebuild images. |

TC-FVT-012 "IPv4-only without hostname" is `IMGBM_FVT_VALIDATE_V033` and "IPv4-only uses hostname
endpoint" is `V032`.

## Prepare test cases

These cases verify the infrastructure created by the `prepare` flow.

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 0 | IMGBM_FVT_PREPARE_E001 | `test_deploy_prepare` | deploy, sanity | Runs `image_build_manager.yml --tags prepare`. | Playbook exits successfully. |
| 1 | IMGBM_FVT_PREPARE_V001 | `test_storage_backend_after_prepare` | sanity | Resolves the configured S3 provider and checks its local runtime when applicable. | MinIO container is running, or an external PowerScale backend is recognized and the local-container check is skipped. |
| 2 | IMGBM_FVT_PREPARE_V002 | `test_registry_after_prepare` | sanity | Inspects the registry container with Podman. | Registry container exists and is running. |
| 3 | IMGBM_FVT_PREPARE_V003 | `test_services_active` | sanity | Reads the MinIO and registry systemd service states. | Every applicable service reports `active`. |
| 4 | IMGBM_FVT_PREPARE_V004 | `test_firewall_ports_open` | sanity | Checks listeners used by the configured S3 backend and registry. | Registry port 5000 is listening; MinIO ports 9000 and 9001 are also required when MinIO is configured. |
| 5 | IMGBM_FVT_PREPARE_V005 | `test_s3cmd_configured` | sanity | Checks the `s3cmd` executable and client configuration. | `s3cmd` is installed and `/root/.s3cfg` exists. |
| 6 | IMGBM_FVT_PREPARE_V006 | `test_registry_reachable` | sanity | Calls the configured registry HTTP catalog endpoint. | Endpoint responds successfully and its repositories can be listed. |
| 7 | IMGBM_FVT_PREPARE_V008 | `test_registry_image_version` | sanity | Inspects the running registry container image. | The active container uses `docker.io/library/registry:3.1.2@sha256:82f6ff4a…` (tag and digest from the deploy_registry role vars). |
| 8 | IMGBM_FVT_PREPARE_V007 | `test_s3_buckets_after_prepare` | sanity | Lists required S3 buckets through `s3cmd` and reports each bucket name. | Both `s3://boot-images` and `s3://efi` are present. |
| 9 | IMGBM_FVT_PREPARE_V013 | `test_services_reachable_by_name` | sanity | Calls the registry (and MinIO, for the minio provider) by the OIM name with `curl -4`, and `curl -6` when IPv6 is declared. | Every probe answers HTTP 200. |

### Dual-stack prepare suite (ER-IMG-001, Story 1925)

Read-only checks of the MinIO and registry that prepare deployed. They use the MinIO root credentials
from its quadlet (never printed) and skip when MinIO is not running or the OIM has no IPv6.

| TC ID | Test | ER case | Validation | Pass criteria |
|-------|------|---------|------------|---------------|
| IMGBM_FVT_PREPARE_V009 | `test_minio_lists_boot_images_by_hostname_ipv4_and_bracketed_ipv6` | TC-FVT-001 | `s3cmd ls` through the hostname, the IPv4 and `[ipv6]:9000`. | `s3://boot-images` is listed by every form. |
| IMGBM_FVT_PREPARE_V010 | `test_ipv6_ports_mirror_the_ipv4_ports` | TC-FVT-001 | Probes the published ports and their neighbours over both families. | The reachable sets are equal and include 9000, 9001 and 5000. |
| IMGBM_FVT_PREPARE_V011 | `test_s3cmd_keeps_the_brackets_and_lists_a_bucket_over_ipv6` | TC-FVT-017 | Renders the real `s3cfg.j2` for an external endpoint `http://[ipv6]:9000` and lists a bucket. | `host_base` is `[ipv6]:9000` and the listing succeeds. |
| IMGBM_FVT_PREPARE_V012 | `test_per_family_health_tasks_pass_against_the_running_minio` | TC-FVT-016 | Runs the real health and console tasks for both families. | All four probes answer 200. |

## Build test cases

The following table is in effective execution order. The suite rank takes
precedence over the local decorator order, so AArch64 readiness is reported
before artifact verification.

| Sequence | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|----------|-------|------|-------|---------|------------|---------------|
| 0 | IMGBM_FVT_BUILD_E001 | `test_deploy_image_build_manager` | root | deploy, sanity | Runs `image_build_manager.yml --tags build`; setup validates the repo-manager output contract before parsing repository URLs. | Build playbook exits successfully with a structurally valid, successful `repo_status.yml`. Internet mode may use empty repo-manager port and certificate path values. |
| 1 | IMGBM_FVT_BUILD_V001 | `test_aarch64_ssh_connectivity` | aarch64 | aarch64, sanity | Runs a non-interactive SSH command and reports the source OIM, destination, and authentication mode. | Passwordless SSH exits zero and returns `OK`; skips when no AArch64 host is configured. |
| 2 | IMGBM_FVT_BUILD_V002 | `test_aarch64_architecture` | aarch64 | aarch64, functional | Collects the architecture, kernel name, and kernel release from the configured ARM host. | Host reports `aarch64`; skips when no AArch64 host is configured. |
| 3 | IMGBM_FVT_BUILD_V003 | `test_aarch64_work_dirs` | aarch64 | aarch64, sanity | Checks and lists the Image Build Manager root, OpenCHAMI, work, and log directories on the ARM host. | All four directories exist below the execution OIM's `OMNIA_DATA_PATH`; skips when no AArch64 host is configured. |
| 4 | IMGBM_FVT_BUILD_V004 | `test_aarch64_builder_image` | aarch64 | aarch64, functional | Verifies Podman, reports its version, and lists matching builder images on the ARM host. | Podman works and an `aarch64-image-thrillhouse` or `aarch64-image-thrillhouse` image exists; skips when no AArch64 host is configured. |
| 5 | IMGBM_FVT_BUILD_V005 | `test_aarch64_regctl_installed` | aarch64 | aarch64, functional | Executes `regctl version` and reports the version tag and source revision. | `regctl` exits successfully; skips when no AArch64 host is configured. |
| 6 | IMGBM_FVT_BUILD_V006 | `test_s3_images_x86_64` | s3 | x86_64, sanity | Resolves the producing engine and exact x86_64 artifact paths from `build_status.yml`, checks S3, and reports each verified filename and object size. | Kernel, initramfs, and rootfs artifacts match the recorded engine layout and exist for every configured x86_64 functional group. |
| 7 | IMGBM_FVT_BUILD_V007 | `test_s3_images_aarch64` | s3 | aarch64, sanity | Resolves the producing engine and exact AArch64 artifact paths from `build_status.yml`, checks S3, and reports each verified filename and object size. | Kernel, initramfs, and rootfs artifacts match the recorded engine layout and exist for every configured AArch64 functional group; skips when none are configured. |
| 8 | IMGBM_FVT_BUILD_V008 | `test_registry_images_x86_64` | registry | x86_64, sanity | Compares expected x86_64 base/compute repositories with the registry catalog. | All expected x86_64 repositories are present; skips when none are configured. |
| 9 | IMGBM_FVT_BUILD_V009 | `test_registry_images_aarch64` | registry | aarch64, sanity | Compares expected AArch64 base/compute repositories with the registry catalog. | All expected AArch64 repositories are present; skips when none are configured. |
| 10 | IMGBM_FVT_BUILD_V010 | `test_build_status` | registry | sanity | Parses the active project's `build_status.yml` and resolves its producing image engine. | File exists, is valid YAML, reports `overall_status: success`, and declares a supported `image_build_type` (or is an unambiguous suffix-based legacy manifest). |
| 11 | IMGBM_FVT_BUILD_V034 | `test_build_status_hostname_endpoints` | registry | sanity | Compares `build_status.yml` with the configured S3 provider. | minio: `endpoint_url` is `http://<OIM name>:9000` and `boot_endpoint_url` is empty; an external S3 is passed through unchanged (boot endpoint only for an IPv6 literal); local OCI references start with `<OIM name>:5000/`. Skipped before the first build. |
| 11 | IMGBM_FVT_BUILD_V011 | `test_functional_groups_x86_64` | registry | x86_64, sanity | Compares configured x86_64 functional groups with the build manifest. | Every configured x86_64 group appears in `build_status.yml`. |
| 12 | IMGBM_FVT_BUILD_V012 | `test_functional_groups_aarch64` | registry | aarch64, sanity | Compares configured AArch64 functional groups with the build manifest. | Every configured AArch64 group appears in `build_status.yml`; skips when none are configured. |
| 13 | IMGBM_FVT_BUILD_V015 | `test_registry_naming_image_thrillhouse_x86_64` | naming | x86_64, sanity | Inspects x86_64 registry repositories for Image Thrillhouse naming. | At least one current artifact ends in `-imgth`; skips when no current artifact exists. |
| 14 | IMGBM_FVT_BUILD_V016 | `test_s3_naming_image_thrillhouse_x86_64` | naming | x86_64, sanity | Inspects x86_64 S3 object paths for Image Thrillhouse naming. | At least one current artifact path contains `-imgth`; skips when no current artifact exists. |
| 18 | IMGBM_FVT_BUILD_V018 | `test_image_packages_x86_64` | image_verification | x86_64, sanity | Resolves expected RPMs and, when expectations exist, downloads and mounts each exact rootfs from `build_status.yml`. | Every expected non-driver-group, architecture-matching RPM is installed; skips when no x86_64 groups are configured. |
| 19 | IMGBM_FVT_BUILD_V019 | `test_image_packages_aarch64` | image_verification | aarch64, sanity | Resolves expected RPMs and, when expectations exist, downloads and mounts each exact rootfs from `build_status.yml`. | Every expected non-driver-group, architecture-matching RPM is installed; skips when no AArch64 groups are configured. |

### AArch64 path and tool contracts

- The ARM work root uses a non-empty `IMAGE_BUILD_MANAGER_DATA_PATH` from the
  execution OIM. When that override is unset or empty, it falls back to
  `$OMNIA_DATA_PATH/image_build_manager`. The ARM host does not need to define
  either variable locally.
- `regctl` is staged on the OIM and copied to the ARM host by
  `prepare_aarch64_node`; direct download is a fallback.
- The AArch64 cases verify the postconditions of `build_image_aarch64.yml`.
  Initial password-based access is a playbook prerequisite; `IMGBM_FVT_BUILD_V001`
  verifies that passwordless access was established successfully.

### Repo-status contract boundary

The build setup validates `repo_status.yml` only when repository data is
needed. Required structural keys include status, OS metadata, and repository
mappings. Repo-manager port and certificate metadata are optional;
when present, consumed values are validated. At least one usable repository
URL for x86_64 or AArch64 is required for a build.

## Catalog-reuse end-to-end test cases

The `build/catalog_reuse` suite owns its build lifecycle. These deploy-marked
cases execute real builds and immediately assert the reuse/rebuild result. The
final case restores and verifies the pre-suite input, manifest, and dictionary
state so later verification reads the same baseline that existed before the
suite.

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 1 | IMGBM_FVT_CATALOG_REUSE_V001 | `test_catalog_first_build` | deploy, sanity, x86_64 | Clears the test dictionary and builds the configured catalog groups. | Every expected group has a complete dictionary entry and existing S3 artifacts. |
| 2 | IMGBM_FVT_CATALOG_REUSE_V002 | `test_catalog_dictionary_reuse` | deploy, sanity, x86_64 | Repeats an unchanged Image Thrillhouse catalog build. | Every group reports a dictionary hit and retains its build timestamp. |
| 3 | IMGBM_FVT_CATALOG_REUSE_V003 | `test_catalog_selective_package_rebuild` | deploy, functional, x86_64 | Adds one valid package alias to one uniquely referenced group. | Only the affected functional group receives a new dictionary entry. |
| 4 | IMGBM_FVT_CATALOG_REUSE_V004 | `test_catalog_repository_change_rebuild` | deploy, functional, x86_64 | Changes one repository URL. | Every dependent Image Thrillhouse group receives a new entry. |
| 5 | IMGBM_FVT_CATALOG_REUSE_V005 | `test_catalog_force_rebuild` | deploy, functional, x86_64 | Enables `force_rebuild`. | Every current group receives a refreshed build timestamp. |
| 6 | IMGBM_FVT_CATALOG_REUSE_V006 | `test_catalog_missing_artifact_rebuild` | deploy, regression, x86_64 | Temporarily removes one rootfs object before rebuilding. | The affected group is rebuilt and again has complete artifacts. |
| 7 | IMGBM_FVT_CATALOG_REUSE_V007 | `test_catalog_versioned_output` | deploy, functional, x86_64 | Builds a unique temporary catalog version. | Latest and catalog-versioned status contracts match and report success. |
| 8 | IMGBM_FVT_CATALOG_REUSE_V008 | `test_config_mode_cache_isolation` | deploy, regression, x86_64 | Runs config mode after catalog scenarios. | Config mode neither reads nor changes the global catalog dictionary or catalog-versioned status. |
| 9 | IMGBM_FVT_CATALOG_REUSE_V009 | `test_catalog_suite_restores_target_state` | deploy, regression, x86_64 | Restores the target snapshots created before the suite. | Inputs, latest manifest, dictionary files, and temporary version output match the pre-suite state. |

### Naming test commands

The engine-specific naming cases use the producing engine recorded in
`build_status.yml`, not a potentially newer value in the input configuration.

```bash
./run_validation.sh fvt_image_build_manager build verify --suite naming
./run_validation.sh fvt_image_build_manager build verify \
  --suite naming --marker x86_64+sanity
```

Naming results print each artifact property on a separate line. On terminals
that support color, field names are cyan and values are bright white. The HTML
report applies theme-aware colors to the same structured fields. Set
`NO_COLOR=1` when plain terminal output is required.

## Full-stack deployment test case

The build deploy function selects its ID from the requested runner flow.

| TC ID | Test | Markers | Validation | Pass criteria |
|-------|------|---------|------------|---------------|
| IMGBM_FVT_FULL_E001 | `test_deploy_image_build_manager` | deploy, sanity | Runs the untagged Image Build Manager playbook, whose default flow prepares infrastructure and builds images. | Complete default playbook exits successfully. |

The same physical function reports `IMGBM_FVT_BUILD_E001` for a tagged `build` deployment
and `IMGBM_FVT_FULL_E001` for the untagged full-stack deployment.

## Cleanup-images test cases

Run this scenario before full cleanup because it requires the S3 and registry
services to remain available.

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 0 | IMGBM_FVT_CLEANUP_IMAGES_E001 | `test_deploy_cleanup_images` | deploy, sanity | Runs `image_build_manager.yml --tags cleanup_images` with the runner's approved automation settings. | Playbook exits successfully. |
| 1 | IMGBM_FVT_CLEANUP_IMAGES_V001 | `test_s3_images_cleaned` | sanity | Lists objects remaining in `s3://boot-images`. | No built image objects remain; the bucket itself may remain. |
| 2 | IMGBM_FVT_CLEANUP_IMAGES_V002 | `test_registry_images_cleaned` | sanity | Queries every repository's tags in the local registry. | Registry infrastructure remains available, every tag query succeeds, and no tagged build images remain. |

## Full-cleanup test cases

These cases verify the state after the opt-in `cleanup` flow. A verify-only run
checks postconditions and does not execute cleanup first. The MinIO storage and
`s3cmd` cases skip automatically for PowerScale because cleanup intentionally
retains those external resources.

| Sequence | TC ID | Test | Markers | Validation | Pass criteria |
|----------|-------|------|---------|------------|---------------|
| 0 | IMGBM_FVT_CLEANUP_E001 | `test_deploy_cleanup` | deploy, sanity | Runs `image_build_manager.yml --tags cleanup`. | Cleanup playbook exits successfully. |
| 1 | IMGBM_FVT_CLEANUP_V001 | `test_containers_removed` | sanity | Searches Podman for the MinIO and registry containers. | Neither container remains. |
| 2 | IMGBM_FVT_CLEANUP_V002 | `test_services_removed` | sanity | Reads MinIO and registry systemd states. | No applicable service is active. |
| 3 | IMGBM_FVT_CLEANUP_V003 | `test_firewall_ports_closed` | sanity | Checks the MinIO, console, and registry listeners. | TCP ports 9000, 9001, and 5000 are not listening. |
| 4 | IMGBM_FVT_CLEANUP_V004 | `test_s3_artifacts_removed` | sanity | Checks the managed MinIO storage directory and reports any reachable remaining buckets. | Managed MinIO storage is absent; skips for PowerScale. |
| 5 | IMGBM_FVT_CLEANUP_V005 | `test_s3cfg_removed` | sanity | Checks the local S3 client configuration. | `/root/.s3cfg` is absent; skips for PowerScale. |
| 6 | IMGBM_FVT_CLEANUP_V006 | `test_build_output_removed` | sanity | Checks the active project's build-status path. | `build_status.yml` is absent. |
| 7 | IMGBM_FVT_CLEANUP_V007 | `test_registry_cleaned` | sanity | Inspects remaining registry tags when the registry is reachable. | The registry is unavailable after cleanup, or every repository tag query succeeds and no tagged build images remain. |
| 8 | IMGBM_FVT_CLEANUP_V008 | `test_credentials_removed` | sanity | Checks the domain credential file and vault-key paths without reading their contents, against `cleanup_credentials` in `test_config.yml` (`false` runs the cleanup with `-e cleanup_credentials=false`). | `true` (default): both artifacts are absent. `false`: both are still present. |

## Registry summary

| Phase | Execution IDs | Verification IDs | Total | Notes |
|-------|---------------|------------------|-------|-------|
| Precheck | `IMGBM_FVT_PRECHECK_E001` | `IMGBM_FVT_PRECHECK_V001`–`005` | 6 | Execution-host prerequisites. |
| Validate | `IMGBM_FVT_VALIDATE_E001` | `IMGBM_FVT_VALIDATE_V001`–`004` | 5 | Input and template validation. |
| Prepare | `IMGBM_FVT_PREPARE_E001` | `IMGBM_FVT_PREPARE_V001`–`008` | 9 | Infrastructure preparation. |
| Build | `IMGBM_FVT_BUILD_E001` | `IMGBM_FVT_BUILD_V001`–`019` | 20 | AArch64, artifacts, naming, and package contracts. |
| Catalog reuse E2E | — | `IMGBM_FVT_CATALOG_REUSE_V001`–`009` | 9 | Real-build reuse, rebuild, isolation, and state restoration scenarios. |
| Cleanup images | `IMGBM_FVT_CLEANUP_IMAGES_E001` | `IMGBM_FVT_CLEANUP_IMAGES_V001`–`002` | 3 | Selective image deletion. |
| Cleanup | `IMGBM_FVT_CLEANUP_E001` | `IMGBM_FVT_CLEANUP_V001`–`008` | 9 | Full local infrastructure cleanup. |
| Tagged FVT IDs | | | 61 | IDs emitted by tagged flows. |
| Full-stack alternate | `IMGBM_FVT_FULL_E001` | — | 1 | Alternate ID for the build deploy function. |

There are 63 physical FVT functions. The registry contains 64 reportable IDs
because the build deploy function can emit either `IMGBM_FVT_BUILD_E001` or `IMGBM_FVT_FULL_E001`.

## Legacy ID migration

Historical reports may contain the former phase-abbreviation IDs. Use this
complete mapping when comparing those reports with current output.

Reports created during the earlier long-form design convert directly:

| Earlier long-form ID | Current ID |
|----------------------|------------|
| `TC_IB_<PHASE>_EXEC_<SEQ>` | `IMGBM_FVT_<PHASE>_E<SEQ>` |
| `TC_IB_<PHASE>_VERIFY_<SEQ>` | `IMGBM_FVT_<PHASE>_V<SEQ>` |

For example, `TC_IB_CLEANUP_VERIFY_002` is now
`IMGBM_FVT_CLEANUP_V002`.

| Legacy IDs | Current IDs |
|------------|-------------|
| `TC_PC_001` | `IMGBM_FVT_PRECHECK_E001` |
| `TC_PC_003`, `TC_PC_002`, `TC_PC_004`–`006` | `IMGBM_FVT_PRECHECK_V001`–`005`, respectively |
| `TC_VL_001` | `IMGBM_FVT_VALIDATE_E001` |
| `TC_VL_002`–`004` | `IMGBM_FVT_VALIDATE_V001`–`003`, respectively |
| `TC_BD_016` | `IMGBM_FVT_VALIDATE_V004` |
| `TC_PR_001` | `IMGBM_FVT_PREPARE_E001` |
| `TC_PR_002`–`008` | `IMGBM_FVT_PREPARE_V001`–`007`, respectively |
| `TC_BD_001` | `IMGBM_FVT_BUILD_E001` |
| `TC_BD_017`, `TC_BD_021`, `TC_BD_018`–`020` | `IMGBM_FVT_BUILD_V001`–`005`, respectively |
| `TC_BD_002`–`004` | `IMGBM_FVT_BUILD_V006`–`008`, respectively |
| `TC_BD_012` | `IMGBM_FVT_BUILD_V009` |
| `TC_BD_005`–`011` | `IMGBM_FVT_BUILD_V010`–`016`, respectively |
| `TC_BD_013` | `IMGBM_FVT_BUILD_V017` |
| `TC_BD_014`, `TC_BD_015` | `IMGBM_FVT_BUILD_V018`, `IMGBM_FVT_BUILD_V019`, respectively |
| `TC_CI_001` | `IMGBM_FVT_CLEANUP_IMAGES_E001` |
| `TC_CI_002`–`003` | `IMGBM_FVT_CLEANUP_IMAGES_V001`–`002`, respectively |
| `TC_CL_001` | `IMGBM_FVT_CLEANUP_E001` |
| `TC_CL_002`–`008` | `IMGBM_FVT_CLEANUP_V001`–`007`, respectively |
| No legacy ID | `IMGBM_FVT_CLEANUP_V008` |
| `TC_IB_001` | `IMGBM_FVT_FULL_E001` |

## Execution commands

Run from `test/image_build_manager/`:

```bash
# Deploy and verify one lifecycle phase
./run_validation.sh fvt_image_build_manager precheck test
./run_validation.sh fvt_image_build_manager validate test
./run_validation.sh fvt_image_build_manager prepare test
./run_validation.sh fvt_image_build_manager build test

# Dual-stack cases of ER-IMG-001 (no deployment; one case creates a dummy interface briefly)
./run_validation.sh fvt_image_build_manager validate exec --suite dual_stack

# Dual-stack MinIO checks of ER-IMG-001 against the running MinIO (read-only)
./run_validation.sh fvt_image_build_manager prepare verify --suite dual_stack

# Verify the existing non-cleanup deployment without running a playbook
./run_validation.sh fvt_image_build_manager verify

# Focused build verification
./run_validation.sh fvt_image_build_manager build verify --suite aarch64
./run_validation.sh fvt_image_build_manager build verify --suite registry
./run_validation.sh fvt_image_build_manager build verify --marker x86_64+sanity

# Destructive flows; run in this order
./run_validation.sh fvt_image_build_manager cleanup_images test
./run_validation.sh fvt_image_build_manager cleanup test
```

`verify` never executes a playbook. The untagged form excludes cleanup and
deploy cases. Cleanup scenarios run only when explicitly selected.

## Hostname mode

Every client addresses MinIO and the registry by the OIM name in IPv4-only and in dual-stack mode;
only the IPv6 parts depend on the mode. `IMGBM_FVT_PRECHECK_V006`, `V007`, `IMGBM_FVT_PREPARE_V013`
and `IMGBM_FVT_BUILD_V034` check that rule in both modes. The OCI lab tests (`fvt/build/oci`) copy
from the base image the last build pushed and address the registry by the OIM name; they skip with
a reason when there is no registry or no such image. Override with `OMNIA_LOCAL_REGISTRY`
(`host:port`) and `OMNIA_PROVENANCE_SOURCE` (`repository`, tag `10.2`).
