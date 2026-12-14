# Non-Functional Tests (NFT) — Omnia Main

Non-Functional Tests validate **performance**, **idempotency**, and
**file permissions** of the `omnia.sh` and `omnia-cli` operations.
Unlike FVT (which verifies correctness), NFT ensures that operations
complete within acceptable timeframes, produce consistent results
across repeated executions, and maintain correct file permissions.

All test case IDs follow `MAIN_NFT_<SEQ>` and are maintained centrally in
`library/vars/test_case_vars.py`.

---

## Test Cases

| TC ID | Test Name | Category | What It Validates |
|-------|-----------|----------|-------------------|
| MAIN_NFT_001 | `test_setup_venv_performance` | Performance | `omnia.sh --setup-venv --deps-only` completes within threshold |
| MAIN_NFT_002 | `test_init_performance` | Performance | `omnia.sh --init` completes within threshold |
| MAIN_NFT_003 | `test_setup_venv_idempotent` | Idempotency | Running `--setup-venv` twice produces no errors or state change |
| MAIN_NFT_004 | `test_init_idempotent` | Idempotency | Running `--init` twice leaves domain dirs unchanged |
| MAIN_NFT_005 | `test_check_deps_performance` | Performance | `omnia.sh --check-deps` completes within threshold |
| MAIN_NFT_006 | `test_env_file_permissions` | Permissions | `/etc/omnia/omnia.env` has 0644 permissions |
| MAIN_NFT_007 | `test_cli_status_performance` | Performance | `omnia-cli status` completes within 30s threshold |
| MAIN_NFT_008 | `test_omnia_sh_executable` | Permissions | `omnia.sh` source is executable |
| MAIN_NFT_009 | `test_omnia_cli_executable` | Permissions | `omnia-cli` source is executable |
| MAIN_NFT_010 | `test_domain_init_scripts_executable` | Permissions | All `domain-init.sh` scripts are executable |
| MAIN_NFT_011 | `test_cli_help_performance` | Performance | `omnia-cli help` completes within 5s threshold |
| MAIN_NFT_012 | `test_validation_error_stops_before_any_change` | Resilience | TC-NFT-004 / NFR-2.3: an invalid IPv6 stops setup before any change and names the variable, value and fix |
| MAIN_NFT_013 | `test_errors_are_counted_and_reported_together` | Resilience | TC-NFT-004 / NFR-2.4: two errors reported in one run with the count |
| MAIN_NFT_014 | `test_rerun_with_unchanged_values_changes_nothing` | Idempotency | TC-NFT-004 / NFR-2.5: a second run leaves `/etc/hosts`, the Podman network and `omnia.env` unchanged |
| MAIN_NFT_015 | `test_failed_run_is_rerun_after_the_fix` | Resilience | TC-NFT-004 / NFR-2.5: a failed run leaves nothing behind and the fixed rerun succeeds |
| MAIN_NFT_016 | `test_interrupted_run_is_rerun_without_cleanup` | Resilience | TC-NFT-004 / NFR-2.5: SIGINT sent once setup prints a milestone (environment installed, hosts written, pip upgrade, domain init); the test asserts setup was still running, exited non-zero and did not complete, then a clean rerun with no duplicate entries |
| MAIN_NFT_017 | `test_no_secrets_in_output_or_environment` | Security | TC-NFT-004: no credential or secret in the setup output or the installed environment |
| MAIN_NFT_018 | `test_summary_reports_identity_and_podman_state` | Supportability | TC-NFT-006 / NFR-4.1: the summary for the enabled, declined, skipped and retained states |
| MAIN_NFT_019 | `test_setup_on_an_existing_ipv4_only_installation` | Compatibility | TC-NFT-007 / NFR-5.1: an IPv4-only installation gains only its IPv4 entry, no new message |
| MAIN_NFT_020 | `test_rollback_removes_the_ipv6_value_and_reruns_setup` | Compatibility | TC-NFT-007 / NFR-5.2: remove the IPv6 value and rerun: IPv4 intact, subnet retained, advisory shown |
| MAIN_NFT_021 | `test_readding_the_ipv6_value_restores_dual_stack` | Compatibility | TC-NFT-007 / NFR-5.2: forward recovery after a rollback |

---

## Dual-stack cases (`test_dual_stack.py`)

ER-MAIN-002 TC-NFT-004, TC-NFT-006 and TC-NFT-007 (Story
`container-network-and-enablement`). Each test runs the real
`omnia.sh --setup-venv --deps-only` and changes the installed `omnia.env`,
`/etc/hosts` or the Podman network file. The module fixture saves those first and
restores them afterwards, so run it on a lab OIM that declares
`SYSTEM_ADMIN_NIC_IPV6`; the tests that need it skip otherwise. Use
`--order-scope=module`, and `PIP_NO_INDEX=1` when the package index is unreachable
(setup upgrades pip in the Omnia venv).

```bash
python3 -m pytest nft/test_dual_stack.py --order-scope=module
```

---

## Performance Thresholds

| Operation | Threshold | Timeout | Rationale |
|-----------|-----------|---------|-----------|
| `--setup-venv --deps-only` | 300s (5 min) | 360s | pip + Galaxy install on first run |
| `--init` | 120s (2 min) | 180s | Domain log dir creation + input file copy |
| `--check-deps` | 10s | 30s | File scan only, no installs |
| `omnia-cli status` | 30s | 60s | File-system scan of all domains |
| `omnia-cli help` | 5s | 10s | Static text output |

Thresholds are defined in `nft/test_performance.py` and
`nft/test_cli_performance.py` and can be adjusted based on target
hardware or network speed.

---

## Idempotency Checks

`test_setup_venv_idempotent` (MAIN_NFT_003) verifies:
1. First `--setup-venv --deps-only` run exits 0
2. Second run exits 0 (no error about existing dirs/files)
3. Venv and env file are still present after second run

`test_init_idempotent` (MAIN_NFT_004) verifies:
1. First `--init` run exits 0
2. Second run exits 0 (no error overwriting domain files)
3. Domain log directories and input directories are still present

---

## Prerequisites

NFT tests require a **fully deployed** environment. Run FVT first:

```bash
# Deploy and verify environment
./run_validation.sh fvt_main setup test
./run_validation.sh fvt_main init test

# Then run NFT
./run_validation.sh nft_main test
```

---

## Running NFT

```bash
# Run all NFT tests
./run_validation.sh nft_main test

# Run performance NFT only
./run_validation.sh nft_main test --marker nft

# Run with verbose output
./run_validation.sh nft_main test -v
```

---

## Test Execution Flow

```
nft/
├── test_performance.py       ← MAIN_NFT_001, MAIN_NFT_002, MAIN_NFT_005
│   ├── test_setup_venv_performance    (order=1)
│   ├── test_init_performance          (order=2)
│   └── test_check_deps_performance    (order=3)
│
├── test_idempotency.py       ← MAIN_NFT_003, MAIN_NFT_004
│   ├── test_setup_venv_idempotent     (order=1)
│   └── test_init_idempotent           (order=2)
│
├── test_permissions.py       ← MAIN_NFT_006, MAIN_NFT_008, MAIN_NFT_009, MAIN_NFT_010
│   ├── test_env_file_permissions              (order=1)
│   ├── test_omnia_sh_executable               (order=2)
│   ├── test_omnia_cli_executable              (order=3)
│   └── test_domain_init_scripts_executable    (order=4)
│
└── test_cli_performance.py   ← MAIN_NFT_007, MAIN_NFT_011
    ├── test_cli_status_performance    (order=1)
    └── test_cli_help_performance      (order=2)
```

Tests use `@pytest.mark.nft` and `@pytest.mark.order(n)` markers.

---

## Interpreting Results

| Result | Meaning |
|--------|---------|
| **PASSED** | Operation completed within threshold / idempotency verified |
| **FAILED (threshold)** | Operation succeeded but exceeded time threshold |
| **FAILED (rc)** | `omnia.sh` command failed (non-zero return code) |
| **FAILED (idempotency)** | Files or dirs missing / errors on second run |

---

## Adjusting Thresholds

Edit the constants in `nft/test_performance.py`:

```python
SETUP_VENV_THRESHOLD = 300   # 5 minutes
INIT_THRESHOLD = 120          # 2 minutes
CHECK_DEPS_THRESHOLD = 10    # 10 seconds
```

For air-gapped environments with Pulp, pip and Galaxy installs are fast
(local mirror). Adjust thresholds to reflect observed run times.
