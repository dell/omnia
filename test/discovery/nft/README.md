# Discovery Non-Functional Tests

The NFT suite measures lifecycle duration, repeat-execution behavior, failure
handling, protection of credentials, supportability and compatibility with the
previous release. Two kinds of test live here:

- **Lifecycle tests** (`test_performance.py`, `test_idempotency.py`) execute
  real Discovery playbooks against the configured OIM and console.
- **Mechanism tests** (`test_resilience.py`, `test_security.py`,
  `test_supportability.py`, `test_compatibility.py`) run the real task files on
  localhost with a fault injected. They need no console and no `host` fixture.

## Test registry

IDs use `DISCOVERY_NFT_<NUMBER>` and are registered centrally in
`library/vars/test_case_vars.py`. A number is never reused. The ER test-plan
case each test verifies is named in its contract.

| Order | TC ID | Test | Marker | Contract |
|---:|---|---|---|---|
| 70001 | `DISCOVERY_NFT_001` | `test_precheck_performance` | `performance` | Precheck completes within its threshold (60 s). |
| 70002 | `DISCOVERY_NFT_004` | `test_precheck_idempotent` | `idempotency` | The second precheck succeeds without errors. |
| 70003 | `DISCOVERY_NFT_002` | `test_execute_performance` | `performance` | Execute completes within its threshold (600 s). |
| 70004 | `DISCOVERY_NFT_006` | `test_execute_idempotent` | `idempotency` | A second execute run gives equivalent mapping rows and status and leaves the credential file unchanged (TC-NFT-003). Needs a console. |
| 70005 | `DISCOVERY_NFT_003` | `test_cleanup_performance` | `performance` | Cleanup completes within its threshold (120 s). |
| 70006 | `DISCOVERY_NFT_005` | `test_cleanup_idempotent` | `idempotency` | Two cleanup runs succeed and output and credentials stay removed. |
| 70101 | `DISCOVERY_NFT_007` | `test_invalid_input_fails_before_any_connection` | `resilience` | An empty, malformed or loopback console address fails before the probe, naming the key and console, for `ome` and `omrs` (TC-NFT-002). |
| 70102 | `DISCOVERY_NFT_008` | `test_unreachable_console_fails_and_publishes_nothing` | `resilience` | An unreachable console fails naming it, writes a failed status and changes no mapping (TC-NFT-002). |
| 70103 | `DISCOVERY_NFT_009` | `test_failed_later_page_publishes_no_partial_inventory` | `resilience` | HTTP 401 or 503 on page 2 fails collection naming the console and status and returns no partial inventory (TC-NFT-008). |
| 70104 | `DISCOVERY_NFT_010` | `test_inventory_failure_keeps_the_link_and_writes_a_failed_status` | `resilience` | An inventory failure writes a failed status and leaves the canonical link and mappings unchanged (TC-NFT-008). |
| 70105 | `DISCOVERY_NFT_011` | `test_report_write_failure_keeps_the_link_and_writes_a_failed_status` | `resilience` | A report write failure after a prior successful run keeps the link on the prior mapping (TC-NFT-008). |
| 70106 | `DISCOVERY_NFT_012` | `test_link_update_failure_writes_a_failed_status_never_success` | `resilience` | A link that cannot be replaced gives a failed status, never success, and leaves no temporary link (TC-NFT-008). |
| 70107 | `DISCOVERY_NFT_013` | `test_no_credential_in_any_message_log_or_output` | `security` | No credential appears in task output, status, outputs or the credential directory, on success and failure and with `-vvv` (TC-NFT-004). |
| 70108 | `DISCOVERY_NFT_014` | `test_failed_credential_flow_leaves_the_file_protected` | `security` | After a failed encryption or a wrong Vault key on store or load, the file is still Vault-encrypted, mode 0600, unchanged, with no plaintext left (TC-NFT-005). |
| 70109 | `DISCOVERY_NFT_015` | `test_successful_credential_flows_keep_the_file_encrypted_and_private` | `security` | A successful load and update leave an encrypted 0600 file and no plaintext (TC-NFT-005). |
| 70110 | `DISCOVERY_NFT_016` | `test_pipeline_task_names_use_the_selected_console_label` | `supportability` | The pipeline play name is resolved from the selected console (TC-NFT-006). |
| 70111 | `DISCOVERY_NFT_017` | `test_failure_names_the_selected_console_and_only_that_console` | `supportability` | A failure names the selected console and never the other one (TC-NFT-006). |
| 70112 | `DISCOVERY_NFT_018` | `test_status_records_the_selected_console_on_success_and_failure` | `supportability` | `discovery_status.yml` records `discovery_mechanism` on a successful and on a failed run (TC-NFT-006). |
| 70113 | `DISCOVERY_NFT_019` | `test_inventory_log_lines_name_the_selected_console` | `supportability` | Inventory log lines and retry warnings name the selected console only (TC-NFT-006). |
| 70114 | `DISCOVERY_NFT_020` | `test_previous_release_surface_is_unchanged` | `compatibility` | No role, playbook, tag, OME-named file or input file recorded for `v2.3.0.0-rc3` is renamed or removed (TC-NFT-007). |

Orders use the NFT blocks in `TEST_ORDER_BLOCKS` (`library/vars/test_case_vars.py`):
`70000` for the lifecycle tests, in lifecycle sequence (precheck, execute,
cleanup), and `70100` for the mechanism tests. A new test takes the next free
number in its block; a number is never reused. Parameterized cases share their test's ID and order, and run
for both `ome` and `omrs` where the contract applies.

## Not covered here

- **TC-NFT-001** (duration at 500 and 2,000 servers) needs a scale inventory or
  a simulator and recorded OMRS baselines per scale. `test_execute_performance`
  measures the configured console only.

## Performance thresholds

`nft/test_performance.py` defines the accepted wall-clock limits in seconds:

```python
PRECHECK_THRESHOLD = 60    # 1 minute
EXECUTE_THRESHOLD = 600    # 10 minutes
CLEANUP_THRESHOLD = 120    # 2 minutes
```

Change a limit only when the supported reference environment or the
acceptance requirement changes, and document the rationale in the same change.
For CI pipelines with shared resources, consider increasing them.

## Idempotency

- **Precheck:** two runs succeed.
- **Execute:** the second run reproduces the sorted mapping rows and the status
  (ignoring the timestamp) and leaves the credential file's hash unchanged. The
  test first runs the `credentials` tag so it does not depend on earlier cleanup
  runs.
- **Cleanup:** two runs succeed, and the output directory and credentials are
  removed.

## Compatibility baseline

`nft/baselines/compat_surface_v2.3.0.0-rc3.yml` records the role names,
playbook files, tags, OME-named files and input files of `v2.3.0.0-rc3`, the
last release candidate before ER-DISC-002. Later releases may add entries; none
may be removed or renamed. It is produced by `collect_surface()` in
`library/functions/nft_func.py`.

## Helpers

`library/functions/nft_func.py` holds the localhost fault-injection harness
(`run_tasks`), the snapshot and secret-scan helpers, the real pipeline tasks
(`pipeline_tail`, `guarded`) and the compatibility collector. The fixtures for
the credential and output directories are in `nft/conftest.py`.

## Execution

```bash
cd test/discovery

# Complete suite. Lifecycle tests need the configured OIM and console.
./run_validation.sh nft_discovery test

# One quality contract only
./run_validation.sh nft_discovery test --marker security

# Mechanism tests only (no console needed)
python -m pytest nft/test_resilience.py nft/test_security.py \
    nft/test_supportability.py nft/test_compatibility.py
```

The mechanism tests need `ansible-playbook` and `ansible-vault`; a test is
skipped when either is missing. Available markers: `performance`,
`idempotency`, `resilience`, `security`, `supportability`, `compatibility`.

Prerequisites for the lifecycle tests: run the FVT precheck and validate first.

```bash
./run_validation.sh fvt_discovery precheck verify
./run_validation.sh fvt_discovery validate verify
```

## Interpreting results

| Result | Meaning |
|--------|---------|
| **PASSED** | The contract holds. |
| **FAILED (threshold)** | The operation succeeded but exceeded its time threshold. |
| **FAILED (rc)** | A playbook returned a non-zero code. |
| **FAILED (idempotency)** | The second run failed or its outputs changed. |
| **FAILED (fault)** | After the injected fault a mapping, link, credential file or status was not as the contract requires. |
