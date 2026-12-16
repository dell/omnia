# Non-Functional Tests (NFT) — Image Build Manager

Non-Functional Tests validate **performance** and repeated prepare execution
for the image_build_manager playbook. Unlike FVT (which verifies correctness),
NFT checks operation duration and confirms that required services are
available after prepare is run twice.

The default performance lifecycle follows the Image Build Manager runtime
contract through prepare and build. Cleanup performance remains available as
an explicit destructive case, but the default NFT command skips it so NFT does
not delete deployed state or credentials.

---

## Test Cases

NFT IDs use `IMGBM_NFT_<SEQ>`: `IMGBM` identifies Image Build Manager, `NFT`
identifies the test level, and `SEQ` is a stable three-digit sequence.

| TC ID | Test Name | Category | What It Validates |
|-------|-----------|----------|-------------------|
| IMGBM_NFT_001 | `test_prepare_performance` | Performance | Prepare completes within threshold |
| IMGBM_NFT_002 | `test_build_performance` | Performance | Build completes within threshold |
| IMGBM_NFT_003 | `test_cleanup_performance` | Opt-in destructive performance | Cleanup completes within threshold when `--marker destructive` is requested |
| IMGBM_NFT_004 | `test_prepare_idempotent` | Idempotency | Prepare succeeds twice and required services remain available |
| IMGBM_NFT_005 | `test_minio_quadlet_permissions` | Security | `/etc/containers/systemd/minio.container` is `0600 root:root` |
| IMGBM_NFT_006 | `test_s3cfg_permissions` | Security | `/root/.s3cfg` is `0600 root:root` |
| IMGBM_NFT_007 | `test_credential_canary_absent` | Security | The external registry password appears in no probe output, on failure or success (NFR-3, TC-NFT-001) | Canary absent; a planted control value is detected |
| IMGBM_NFT_008 | `test_session_configuration_protected` | Security | The session regctl configuration is `0600`, root-owned, and removed after the run (TC-NFT-002) | Protected and removed; a `0644` control is rejected |
| IMGBM_NFT_009 | `test_unsafe_registry_input_rejected` (4 cases) | Security | Host and namespace values with `;`, `..`, or `$(` are rejected before any command runs (TC-NFT-003) | Validation fails naming the field; no `regctl` run |
| IMGBM_NFT_015 | `test_ipv6_transfer_within_ten_percent_of_ipv4` | Performance | TC-NFT-001: median upload and download of a disposable object over IPv6 are within 10% of IPv4 (3 repetitions, `IBM_NFT_TRANSFER_MIB`, default 128) |
| IMGBM_NFT_016 | `test_a_budget_breach_is_reported_with_the_measured_value_and_baseline` | Performance | TC-NFT-001 scenario 2: a breach is reported with the measured value and the baseline |
| IMGBM_NFT_017 | `test_dual_stack_build_duration_within_five_percent_of_ipv4_only` | Performance | TC-NFT-002: median dual-stack build within 5% of the IPv4-only build; reads `IBM_NFT_BUILD_TIMINGS` (JSON `{"ipv4_only": [..], "dual_stack": [..]}`) and skips without it |
| IMGBM_NFT_018 | `test_a_build_duration_breach_is_reported_with_the_measured_value` | Performance | TC-NFT-002 scenario 2: a build 6% slower fails naming both durations |
| IMGBM_NFT_019 | `test_boot_image_fetch_at_scale_over_ipv4_and_ipv6` (500 and 2,000 nodes) | Scale | TC-NFT-003: simulated nodes fetch a public object concurrently; none fails over either family and IPv6 p95 is within 10% (0.25 s minimum slack) of IPv4 |
| IMGBM_NFT_020 | `test_ipv6_exposure_and_authentication_mirror_ipv4` | Security | Req-SEC-I-1: the same ports answer over both families, anonymous and authenticated results match |
| IMGBM_NFT_021 | `test_s3_endpoint_inputs_never_reach_a_shell` | Security | Req-SEC-I-2: no role passes an S3 endpoint through a shell and injected values run nothing |
| IMGBM_NFT_022 | `test_minio_credentials_appear_in_no_output_or_artifact` | Security | Req-SEC-I-3: the MinIO secret is in no output or log file and not in error text |
| IMGBM_NFT_023 | `test_no_host_level_proxy_serves_the_minio_and_registry_ports` | Security | Req-SEC-I-4: only the container runtime listens on 9000, 9001 and 5000 |
| IMGBM_NFT_024 | `test_ipv6_firewall_rules_mirror_ipv4_for_ports_9000_and_5000` | Security | Req-SEC-C-1: equal IPv4 and IPv6 DNAT rule counts and no family-specific rich rule |
| IMGBM_NFT_025 | `test_failures_stop_the_run_naming_the_component_and_leak_no_secret` | Resilience | TC-NFT-004 (NFR-2.3): Podman network, IPv6 exposure, OIM name and tooling failures stop the run, name a component, give a next step and carry no secret |
| IMGBM_NFT_026 | `test_no_success_status_is_written_when_the_endpoint_verification_fails` | Resilience | TC-NFT-004 (NFR-2.4): a failed endpoint check writes no `build_status.yml`; validation runs before the build |
| IMGBM_NFT_027 | `test_an_unchanged_rerun_keeps_containers_and_images_and_a_fix_needs_no_cleanup` | Idempotency | TC-NFT-004 (NFR-2.5): the reconcile tasks with unchanged inputs keep the MinIO and registry containers and every image; a fixed input then passes |
| IMGBM_NFT_028 | `test_the_run_output_lists_the_served_families_and_the_endpoints_in_every_mode` | Supportability | TC-NFT-006 (NFR-4.1): dual-stack, IPv4-only, an IPv6-literal external S3 and a rerun print the families and endpoints |
| IMGBM_NFT_029 | `test_rollback_by_removing_the_ipv6_value_and_the_upgrade_certificate_transition` | Rollback | TC-NFT-007 (NFR-5.2, 5.1): removing the IPv6 value gives the IPv4-only result with the same endpoint; a node trusting the old Pulp certificate fails TLS and is told to rebuild |


---

## Performance Thresholds

| Operation | Threshold | Timeout | Rationale |
|-----------|-----------|---------|-----------|
| Prepare | 300s (5 min) | 360s | Container pull + systemd unit creation |
| Build | 3600s (60 min) | 3660s | Full image build for all configured architectures |
| Cleanup | 120s (2 min) | 180s | Container stop + artifact removal |

Thresholds are defined in `nft/test_performance.py` and can be adjusted
based on target hardware capabilities.

---

## Idempotency Checks

The idempotency test (`IMGBM_NFT_004`) verifies:

1. **First run** — Prepare completes successfully
2. **Second run** — Prepare completes successfully without errors
3. **Post-check** — MinIO and Registry are running and the expected S3 buckets
   are present after the second run

A failure indicates that repeated prepare execution returned an error or left
MinIO, Registry, or the expected S3 buckets unavailable. The test verifies
service availability; it does not compare container IDs or prove that the
containers were never recreated.

---

## Prerequisites

Run these commands from `test/image_build_manager/`. NFT requires a valid
target environment, input configuration, credentials, and build-time
`repo_status.yml`; the default NFT suite runs prepare and build operations but
does not run cleanup. Internet-backed repo status may keep repo-manager port
and certificate paths empty as long as their required structure is present.
Running FVT precheck and validate first is recommended:

```bash
# Validate prerequisites
./run_validation.sh fvt_image_build_manager precheck verify
./run_validation.sh fvt_image_build_manager validate verify

# Run non-destructive NFT (cleanup is skipped)
./run_validation.sh nft_image_build_manager test
```

To measure cleanup intentionally, select only the destructive case:

```bash
./run_validation.sh nft_image_build_manager test --marker destructive
```

That opt-in command removes local MinIO/registry data and services, build
output/logs, and `image_build_credentials.yml` with its vault key. The default
MinIO flow also removes s3cmd configuration. External PowerScale S3 storage
and `/root/.s3cfg` are retained.

---

## Running NFT

```bash
# Run all NFT tests
./run_validation.sh nft_image_build_manager test

# Run NFT with verbose output
./run_validation.sh nft_image_build_manager test -v

# Run NFT with debug output
./run_validation.sh nft_image_build_manager test --debug

# Run only the destructive cleanup performance case
./run_validation.sh nft_image_build_manager test --marker destructive
```

---

## Test Execution Flow

```
nft/
├── test_performance.py    ← IMGBM_NFT_001, IMGBM_NFT_002, IMGBM_NFT_003
│   ├── test_prepare_performance    (order=1)
│   ├── test_build_performance      (order=2)
│   └── test_cleanup_performance    (order=3)
│
├── test_idempotency.py    ← IMGBM_NFT_004
│   └── test_prepare_idempotent     (order=1)
│
└── test_security.py       ← IMGBM_NFT_005-009
    ├── test_minio_quadlet_permissions              (order=10)
    └── test_s3cfg_permissions                      (order=11)
```

Tests use `@pytest.mark.nft` and `@pytest.mark.order(n)` markers. The cleanup
performance case also uses `@pytest.mark.destructive`; collection skips it
unless the runner receives `--marker destructive`. IMGBM_NFT_004 is also
marked `order=1`; its position relative to IMGBM_NFT_001 follows pytest's
collection order, and it independently executes prepare twice.

---

## Interpreting Results

| Result | Meaning |
|--------|---------|
| **PASSED** | Operation completed within threshold / repeated prepare and post-checks succeeded |
| **FAILED (threshold)** | Operation succeeded but exceeded time threshold |
| **FAILED (rc)** | Playbook execution failed (non-zero return code) |
| **FAILED (idempotency)** | Second prepare failed, or a required container or bucket was unavailable afterward |

---

## Adjusting Thresholds

Edit the constants in `nft/test_performance.py`:

```python
PREPARE_THRESHOLD = 300   # 5 minutes
BUILD_THRESHOLD = 3600    # 60 minutes
CLEANUP_THRESHOLD = 120   # 2 minutes
```

For faster hardware, reduce thresholds. For CI/CD pipelines with shared
resources, consider increasing them.
