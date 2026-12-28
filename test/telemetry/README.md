# Telemetry Test Automation

Functional Verification Testing (FVT) and Non-Functional Testing (NFT) for the `telemetry` Ansible domain.

## Quick Start

```bash
# 1. One-time setup (installs deps)
bash setup_env.sh

# 2. Configure target server
#    Edit test_config.yml: set oim_server_ip
#    Set SSH credentials:
bash setup_env.sh --set-creds

#    Set playbook/runtime telemetry credentials separately
bash setup_env.sh --set-domain-creds

# 3. Run tests
./run_validation.sh fvt_telemetry precheck verify
```

Interactive secret prompts require two matching entries. For pipeline use,
pipe the OIM SSH password to `--creds-stdin` or a validated domain-credential
JSON object to `--domain-creds-stdin`; secret values are not accepted as CLI
arguments. Domain credentials are written below `TELEMETRY_DATA_PATH` when it
is non-empty, otherwise below `$OMNIA_DATA_PATH/telemetry`. Both flows require
`OMNIA_PROJECT_NAME`.

### Environment and credential setup options

| Option | Purpose |
|--------|---------|
| *(no option)* | Install into the active virtual environment, or use the default bare-metal installation mode |
| `--venv` | Create `test/telemetry/.venv` and install there |
| `--force` | Reinstall dependencies; with `--venv`, recreate the virtual environment |
| `--set-creds` / `--update-creds` | Interactively create or update OIM SSH and enabled OME/SFM test credentials |
| `--creds-stdin` | Read only the OIM SSH password from standard input |
| `--set-domain-creds` / `--update-domain-creds` | Interactively create or update playbook/runtime Telemetry credentials |
| `--domain-creds-stdin` | Read a validated Telemetry credential JSON object from standard input |
|| `--set-external-creds` | Prompt only for the OME/SFM appliance credentials that the enabled sources need (`test_creds.yml`); needs a terminal |
|| `--debug` | Verbose pip output |
|| `--help` | Show the complete command reference |

`test_creds.yml` is the local Vault-encrypted test-access store. It may contain
`oim_password` and the enabled OME/SFM fields. The separate runtime store is
`telemetry_credentials.yml` with fields for enabled iDRAC, MySQL, PowerScale,
LDMS, UFM, and VAST components. Never commit either Vault key, plaintext
credentials, or locally populated credential files. Run
`bash setup_env.sh --help` for the complete command reference.

## Running Tests

Run from inside the `test/telemetry/` directory:

```
./run_validation.sh fvt_telemetry <command>             # All tags except cleanup
./run_validation.sh fvt_telemetry <tag> <command>        # Specific tag
./run_validation.sh fvt_telemetry list                   # List available tags
./run_validation.sh --config                             # Batch from test_run_config.yml
./run_validation.sh --help                               # Full help

# Unit Tests (UT)
./run_validation.sh ut_telemetry verify                   # Run all UT tests
./run_validation.sh ut_telemetry test                     # Run UT with exec (if applicable)
```

### Commands

| Command | Description |
|---------|-------------|
| `exec` | Run the Ansible playbook only (no verification tests) |
| `verify` | Run verification tests only (no playbook) |
| `test` | Full flow: exec + verify |

### FVT Tags

| Tag | Playbook Tag | What It Tests |
|-----|-------------|---------------|
| `precheck` | `--tags precheck` | Env vars, K8s cluster health, connectivity |
| `validate` | `--tags validate` | Input config and credentials validation |
| `deploy` | `--tags deploy` | Deploy sinks + sources (Kafka, VM, VL, iDRAC, etc.) |
| `deploy_sinks` | `--tags deploy_sinks` | Deploy sinks only (Kafka, VictoriaMetrics, VictoriaLogs) |
| (no tag) | no `--tags` | Complete playbook: `fvt/test_playbook.py`, run with `./run_validation.sh fvt_telemetry exec` |
| `cleanup` | `--tags cleanup` | Cleanup all resources (pods, services, topics, PVCs) |
| `cleanup_sinks` | `--tags cleanup_sinks` | Cleanup sinks only (with dependency blocking) |
| `cleanup_idrac` | `--tags cleanup_idrac` | Cleanup iDRAC source only |
| `cleanup_ldms` | `--tags cleanup_ldms` | Cleanup LDMS source only |
| `cleanup_ome` | `--tags cleanup_ome` | Cleanup OME source only |
| `cleanup_powerscale` | `--tags cleanup_powerscale` | Cleanup PowerScale source only |
| `cleanup_ufm` | `--tags cleanup_ufm` | Cleanup UFM source only |
| `cleanup_vast` | `--tags cleanup_vast` | Cleanup VAST source only |

`./run_validation.sh fvt_telemetry exec` (no tag) runs the complete playbook once, from `fvt/test_playbook.py`.
`./run_validation.sh fvt_telemetry <tag> exec` runs only that tag (`--tags <tag>`, from `fvt/<tag>/test_playbook.py`).
`./run_validation.sh fvt_telemetry test` (no tag) runs the complete playbook, then verifies every suite of every tag (cleanup and the other explicit-only tags are left out); `./run_validation.sh fvt_telemetry verify` (no tag) runs that verification alone. `./run_validation.sh fvt_telemetry <tag> test` runs that tag's playbook, then the tests of that tag.

### NFT Tags

| Tag | What It Tests |
|-----|---------------|
| `performance` | Validate, deploy, and cleanup performance thresholds |
| `idempotency` | Deploy and cleanup idempotency (second run exits 0) |
| `resilience` | Pod recovery, PVC persistence, service availability, node reboot, lifecycle |

### Options

| Option | Description |
|--------|-------------|
| `--suite <name>` | Filter by subfolder (`sinks`, `sources`, `cluster`, `input`) |
| `--marker <expr>` | Filter by marker expression (see [Markers](#markers)) |
| `-v, --verbose` | Increase pytest verbosity |
| `--debug` | Full debug output (pytest `-vvs`) |

### Markers

Markers decide which tests run. A test can carry several markers, and `--marker`
selects the tests whose markers match the expression.

| Syntax | Example | Selects |
|--------|---------|---------|
| Single | `--marker sanity` | Tests with `sanity` |
| AND (`+`) | `--marker source+sanity` | Tests with both `source` and `sanity` |
| OR (`,`) | `--marker sink,source` | Tests with either `sink` or `source` |

Use one operator per expression. Mixing `+` and `,` in one expression is not supported.

**Quality levels (FVT)**

| Marker | Selects | Typical checks |
|--------|---------|----------------|
| `sanity` | Must-pass readiness | Pods and services running, CRs and secrets present, config valid, disabled state correct |
| `functional` | Data and feature behavior | Data reaches Kafka, VictoriaMetrics, or VictoriaLogs; certificates verified end to end; feature flags work |

A test can carry both markers. Such a test runs in either a `sanity` or a
`functional` run. Use this for a readiness gate that also proves a data path is
connected, for example `test_ldms_vector_bridge`.

**Scope markers**

| Marker | Selects |
|--------|---------|
| `source` | Every appliance source test (iDRAC, LDMS, OME, PowerScale, UFM, VAST, SFM) and their cleanup tests |
| `sink` | Sink tests (Kafka, VictoriaMetrics, VictoriaLogs) |
| `idrac`, `ldms`, `ome`, `powerscale`, `ufm`, `vast`, `sfm` | Tests for one appliance |

**Execution markers**

| Marker | Meaning |
|--------|---------|
| `precheck` | Environment precheck tests |
| `deploy` | Runs a playbook. Skipped in `verify`-only runs |
| `order(n)` | Execution order within a suite. Lower numbers run first |

**NFT markers**

| Marker | Selects |
|--------|---------|
| `nft` | All non-functional tests |
| `performance`, `idempotency`, `resilience` | One NFT category (see [NFT Tags](#nft-tags)) |

Test-level marker assignments for every FVT test case are listed in `fvt/README.md`.

### Cleanup Configuration (FVT Only)

The `cleanup` tag supports configuration variables in `test_config.yml` that control cleanup behavior:

| Variable | Default | Behavior |
|----------|---------|----------|
| `delete_sinks_volume` | `false` | When `true`, deletes Kafka/VictoriaMetrics/VictoriaLogs PVCs; when `false`, preserves them |
| `cleanup_credentials` | `false` | When `true`, deletes credential artifacts; when `false`, preserves them |
| `cleanup_logs` | `false` | When `true`, deletes log directory; when `false`, preserves it |

**Override Behavior**: When `delete_sinks_volume=true`, it overrides `cleanup_credentials` and `cleanup_logs`, forcing deletion of all artifacts.

```bash
# FVT: Default cleanup preserves PVCs, credentials, and logs
./run_validation.sh fvt_telemetry cleanup test

# FVT: Cleanup + delete all PVCs and artifacts
delete_sinks_volume=true ./run_validation.sh fvt_telemetry cleanup test
```

**Test Case Triggering** (based on `test_config.yml`):

| Config | TC ID | Test Case |
|--------|-------|-----------|
| `delete_sinks_volume=false` | V014 | Verify PVCs preserved after cleanup |
| `delete_sinks_volume=true` | V013 | Verify no PVCs remain after full cleanup |
| `cleanup_credentials=false` | V015 | Verify credentials preserved |
| `cleanup_credentials=true` | V016 | Verify credentials deleted |
| `cleanup_logs=false` | V017 | Verify logs preserved |
| `cleanup_logs=true` | V018 | Verify logs deleted |

When `delete_sinks_volume=true`, credentials and logs are deleted regardless of their preservation flags (override behavior).

See `fvt/README.md` for the full cleanup test case registry.

### Selective Sink Configuration (FVT Only)

The `deploy_sinks` and `cleanup_sinks` tags support selective sink operations via `test_config.yml`:

| Variable | Default | Behavior |
|----------|---------|----------|
| `deploy_sinks_enabled` | `[]` | Which sinks to deploy. Empty list or `"all"` deploys all sinks |
| `cleanup_sinks_enabled` | `[]` | Which sinks to cleanup. Empty list or `"all"` cleans all sinks |

**Valid sink values:** `kafka`, `victoria_metrics`, `victoria_logs`

**Invalid sink names will raise an error** with a clear message showing the invalid names and valid options:
```
ValueError: Invalid sink name(s) in 'deploy_sinks_enabled': ['kafsa']. 
Valid sinks are: ['kafka', 'victoria_logs', 'victoria_metrics']
```

```yaml
# Deploy only Kafka
deploy_sinks_enabled: ["kafka"]

# Deploy Kafka + VictoriaMetrics (skip VictoriaLogs)
deploy_sinks_enabled: ["kafka", "victoria_metrics"]

# Cleanup only VictoriaMetrics
cleanup_sinks_enabled: ["victoria_metrics"]

# Default: operate on all sinks
deploy_sinks_enabled: []
cleanup_sinks_enabled: []
```

When selective sinks are configured:
- The playbook receives extra-vars to operate only on selected sinks
- Verify tests for non-selected sinks are automatically skipped
- Default behavior (empty list) is unchanged — all sinks are included

### NFT: Consolidated Test Execution

**Recommended approach**: Run the full NFT suite with a single command:

```bash
# Comprehensive NFT execution (both DELETE_SINKS_VOLUME=false and DELETE_SINKS_VOLUME=true scenarios)
./run_validation.sh nft_telemetry test
```

This consolidated execution automatically runs:
1. **Phase 1**: All performance, idempotency, and resilience tests with `DELETE_SINKS_VOLUME=false` (PVCs preserved)
2. **Phase 2**: Cleanup-with-volume deletion tests with `DELETE_SINKS_VOLUME=true` (all PVCs deleted)

This eliminates the need to run the NFT suite twice with different flags.

**⚠️ IMPORTANT - Data Loss Warning:**
After NFT completion, the cluster is left in a **fully cleaned-up state** with:
- All PVCs deleted (Kafka, VictoriaMetrics, VictoriaLogs)
- Input files deleted (`telemetry_config.yml`, etc.)
- Log files deleted
- Credential files deleted

**Before running NFT, back up any data you need to preserve:**
```bash
# Backup input files
cp -r <OMNIA_DATA_PATH>/telemetry/input/<OMNIA_PROJECT_NAME> /path/to/backup/

# Backup logs
cp -r <OMNIA_DATA_PATH>/telemetry/log/<OMNIA_PROJECT_NAME> /path/to/backup/
```

See `nft/README.md` for detailed test case descriptions and recovery instructions.

### Examples

```bash
# FVT - Deploy
./run_validation.sh fvt_telemetry deploy test --marker sanity
./run_validation.sh fvt_telemetry deploy verify --suite sources
./run_validation.sh fvt_telemetry deploy verify --suite sinks

# FVT - Deploy Sinks Only
./run_validation.sh fvt_telemetry deploy_sinks test

# FVT - Cleanup
./run_validation.sh fvt_telemetry cleanup test                              # delete_sinks_volume=false (default): PVCs preserved
./run_validation.sh fvt_telemetry cleanup test                              # cleanup_credentials=false, cleanup_logs=false (default)

# FVT - Cleanup Sinks Only
./run_validation.sh fvt_telemetry cleanup_sinks test

# FVT - Cleanup Per-Source
./run_validation.sh fvt_telemetry cleanup_idrac test
./run_validation.sh fvt_telemetry cleanup_ldms test
./run_validation.sh fvt_telemetry cleanup_ome test
./run_validation.sh fvt_telemetry cleanup_powerscale test
./run_validation.sh fvt_telemetry cleanup_ufm test
./run_validation.sh fvt_telemetry cleanup_vast test

# FVT - Cleanup with Override (delete all PVCs and artifacts)
# Edit test_config.yml: delete_sinks_volume: true
./run_validation.sh fvt_telemetry cleanup test

# FVT - Run by marker
./run_validation.sh fvt_telemetry deploy verify --marker sanity                     # All sanity checks
./run_validation.sh fvt_telemetry deploy verify --marker functional                 # All functional checks
./run_validation.sh fvt_telemetry deploy verify --marker "source+sanity"            # Sanity checks for all sources
./run_validation.sh fvt_telemetry deploy verify --marker "sink,source"              # Sinks and sources
./run_validation.sh fvt_telemetry deploy verify --suite sources --marker powerscale # PowerScale source only
./run_validation.sh fvt_telemetry deploy verify --suite sources --marker "functional+idrac"  # iDRAC functional checks

# FVT - Optional Source Integration
# SFM integration only (requires configure_sfm: true and SFM credentials)
./run_validation.sh fvt_telemetry deploy verify --suite sources --marker sfm

# UFM source only (requires UFM metrics enabled in telemetry_config.yml)
./run_validation.sh fvt_telemetry deploy verify --suite sources --marker ufm

# VAST source on an existing Telemetry deployment
# (verify configures syslog, triggers an event, then verifies it)
./run_validation.sh fvt_telemetry deploy verify --suite sources --marker vast

# List available tags
./run_validation.sh fvt_telemetry list

# NFT
./run_validation.sh nft_telemetry test                          # All NFT tests
./run_validation.sh nft_telemetry test --marker performance     # Performance only
./run_validation.sh nft_telemetry test --marker idempotency     # Idempotency only
./run_validation.sh nft_telemetry test --marker resilience      # Resilience only

# Config-driven batch
./run_validation.sh --config
```

### Typical Workflow

```bash
./run_validation.sh fvt_telemetry precheck test                     # 1. Precheck environment
./run_validation.sh fvt_telemetry validate test                     # 2. Validate inputs
./run_validation.sh fvt_telemetry deploy test --marker sanity        # 3. Deploy + verify sanity
./run_validation.sh fvt_telemetry verify --marker sanity              # 4. Full sanity verification
./run_validation.sh fvt_telemetry cleanup test                       # 5. Cleanup + verify (PVCs preserved)
DELETE_SINKS_VOLUME=true ./run_validation.sh fvt_telemetry cleanup test    # 5b. Full cleanup incl. PVCs (optional)
```

### SFM Prometheus Remote Write

SFM integration is opt-in because it changes an external SFM appliance. Set
`configure_sfm: true`, `sfm_api_ip`, and `sfm_ssh_ip` in `test_config.yml`,
then collect the required SFM API and SSH credentials in the encrypted
credentials file:

```bash
bash setup_env.sh --set-creds
./run_validation.sh fvt_telemetry deploy verify --suite sources --marker sfm
```

The SFM SSH host key (and the OIM host key in remote-runner mode) must already
be verified in the test runner's `known_hosts`; unknown keys are rejected.
The SFM API address must be directly reachable from the test runner. The SFM
instance is fixed to instance 1. This lab integration does not expose an API CA
bundle or API TLS-verification setting, so run it only on an authorized network.

The SFM cases run in this order:

1. Generate or validate the Victoria export, then verify the Omnia `vminsert`,
   `vmstorage`, and `vmselect` workloads and pods.
2. Verify the corresponding Omnia services, ports, external addresses, and
   ready endpoints.
3. Verify the SFM Prometheus pod, configure its `vminsert` hosts mapping, and
   prove network reachability.
4. Import the CA, configure and read back Remote Write, and prove target-scoped
   forwarding health before accepting the change.
5. Verify the SFM housekeeping metrics (`up`, `scrape_samples_scraped` and
   `go_goroutines` of the SFM telegraf feed, job `telegraf_feed`) on one series
   and show their earliest and latest original timestamps in the query window.
   They arrive whenever SFM is connected to VictoriaMetrics, with or without a
   reachable switch, so this case shows the SFM to VictoriaMetrics path is
   live. The switch metrics are checked by the transceiver case below.
6. Verify three SFM transceiver (DOM) metrics on one switch/interface series
   and show their earliest and latest original timestamps. SFM is asked first:
   the test opens the SFM SSH shell and queries SFM's own Prometheus for recent
   `transceiver_dom_*` series. If it holds none, SFM is not producing them and
   the test skips with that evidence (and the SFM telegraf image). If it has
   them, they must reach VictoriaMetrics or the test fails. A probe that
   cannot run (no SSH values, shell or query error) never skips: the test then
   checks VictoriaMetrics and fails on missing metrics.

Warning: this flow may import a certificate, create or update the `victoria`
Remote Write target, and modify `/etc/hosts` inside the SFM Prometheus pod.
The pod-local hosts entry is ephemeral and may need to be restored after a pod
restart. A replaced certificate import is retained as rollback material. Set
`force_external_victoria_playbook: true` to regenerate the export and force a
certificate rotation. Run the suite only against an appliance authorized for
configuration.

### OME telemetry and alerts prerequisites

OME only has `ome.telemetry` data for devices in its power monitoring (the
`PowerService` of Power Manager), and it forwards an alert (`ome.alerts`) only
when it raises one. The OME topic and data tests ask the source, OME, before
they judge Kafka or Victoria. Data is expected when the transfer history of the
OME Kafka forwarder (`DataSyncHistory`) shows a transfer of that category, done
or failed, since OME began delivering to the current Kafka (its first completed transfer
after the Kafka was created), or when the topic holds records anyway. A pipeline
run rebuilds the cluster and Kafka and OME does not resend alerts or telemetry
it already sent; a transfer that failed before OME reached the new Kafka proves
nothing. The history also keeps only the last 1000 entries. A category with neither is
skipped with the reason instead of failing:

- **Telemetry, OME without `PowerService` (older OME or no Power Manager):**
  the skip names the OME version.
- **Telemetry, `PowerService/MonitoredDevices` empty:** the skip shows the
  `PowerService.AddDevices` call. Set `ome_auto_add_monitored_devices: true` in
  `test_config.yml` to let the suite add the OME devices to power monitoring
  first (it changes the OME configuration, so it is off by default). Only
  devices whose proper license was read from OME are added: a device that has
  only an evaluation license, or whose license cannot be read, is never
  attempted (Power Manager rejects evaluation licenses, and an unreadable one is
  not assumed to be licensed). A device that is already monitored is skipped, so the
  setting can stay `true`: a second run sends no request when everything is
  added, and the output shows how many devices were added, already monitored,
  not attempted and rejected.
- **Telemetry, devices monitored but nothing sent yet:** OME forwards
  telemetry about every 15 minutes, so a test that runs right after a
  deployment may have to wait for the next slot. The suite first asks OME for
  its telemetry right away (`DataForwardingService.OnDemandTransfer`, a delta
  transfer: OME sends what it collected since its last successful transfer),
  then checks Kafka every 30 seconds for up to 20 minutes (one 15-minute slot
  plus one 5-minute collection cycle). It is not a silent wait: it announces the
  wait, and every check prints what it found and what OME itself reports, for
  example `Waiting for OME telemetry in 'ome.telemetry': not there yet (check 3,
  2 of 20 min). OME's last Telemetry transfer was at 23:57:40 UTC (COMPLETED).
  Next check in 14s`. The waiting happens
  once for all OME telemetry tests. If nothing arrives, the skip says OME sent
  no telemetry in 20 minutes.
- **Alerts:** the skip shows the newest OME alert, because OME forwards an alert
  only when it raises one.
- **Topic check (`TEL_FVT_DEPLOY_V077`):** `ome.telemetry` and `ome.alerts` are
  not required to exist while OME sent nothing of that category.
- **Once OME sent the data:** a missing record in Kafka or Victoria fails, and
  so do failed transfers (OME tried and could not send).

If OME or the Kafka bridge cannot be read, nothing is skipped and a missing
topic or data fails.

---

## Architecture

```
SOURCES (collectors) -> BRIDGES (Vector) -> SINKS (backends)

Sources: iDRAC, LDMS, PowerScale, UFM, VAST, OME, SFM
Sinks:   VictoriaMetrics, VictoriaLogs, Kafka (Strimzi)
```

## Module Structure

```
test/telemetry/
├── setup_env.sh              # Environment setup (--venv, --set-creds, etc.)
├── run_validation.sh         # Shell entry point (delegates to _run.py)
├── _run.py                   # Python entry point (loads domain vars, creates runner)
├── conftest.py               # Pytest hooks, fixtures, report generation
├── test_config.yml           # Non-sensitive settings (IPs, paths)
├── test_creds.yml            # OIM/OME/SFM creds (--set-creds, auto-encrypted)
├── .test_creds.key           # Vault key for test_creds.yml (auto-created)
├── test_run_config.yml       # Batch execution: scenario order, markers, suites
│
├── library/                  # Reusable automation library
│   ├── functions/            # telemetry_func, k8s_func, cleanup_func, resilience_func, etc.
│   ├── vars/                 # Constants, component names (common_vars, test_case_vars)
│   └── messages/             # Test names, log/assert messages
│
├── fvt/                      # Functional Verification Tests
│   ├── precheck/             # Precheck tag tests
│   │   ├── test_playbook.py  # Playbook --tags precheck
│   │   └── cluster/          # Env vars, K8s nodes, kube_vip
│   ├── validate/             # Validate tag tests
│   │   ├── test_playbook.py  # Playbook --tags validate
│   │   └── input/            # Config validation
│   ├── deploy/               # Deploy tag tests
│   │   ├── test_playbook.py  # Playbook --tags deploy
│   │   ├── test_namespace.py # All-pods-running check
│   │   ├── sinks/
│   │   │   ├── test_kafka.py
│   │   │   ├── test_victoriametrics.py
│   │   │   └── test_victorialogs.py
│   │   └── sources/
│   │       ├── test_idrac.py
│   │       ├── test_install_mode.py
│   │       ├── test_ldms.py
│   │       ├── test_ome.py
│   │       ├── test_powerscale.py
│   │       ├── test_sfm.py
│   │       ├── test_ufm.py
│   │       └── test_vast.py
│   ├── deploy_sinks/         # Deploy Sinks tag tests
│   │   ├── test_playbook.py  # Playbook --tags deploy_sinks
│   │   └── test_verify.py    # Verify sinks running
│   ├── cleanup/              # Cleanup tag tests
│   │   ├── test_playbook.py  # Playbook --tags cleanup
│   │   └── status/           # Verify sources/sinks/pods/PVCs removed
│   │       ├── test_cleanup_sources.py
│   │       ├── test_cleanup_sinks.py
│   │       └── test_cleanup_final.py
│   ├── cleanup_sinks/        # Cleanup Sinks tag tests
│   │   ├── test_playbook.py  # Playbook --tags cleanup_sinks
│   │   └── test_verify.py    # Verify sinks removed
│   ├── cleanup_idrac/        # Cleanup iDRAC tag tests
│   │   ├── test_playbook.py  # Playbook --tags cleanup_idrac
│   │   └── test_verify.py    # Verify iDRAC removed
│   ├── cleanup_ldms/         # Cleanup LDMS tag tests
│   │   ├── test_playbook.py  # Playbook --tags cleanup_ldms
│   │   └── test_verify.py    # Verify LDMS removed
│   ├── cleanup_ome/          # Cleanup OME tag tests
│   │   ├── test_playbook.py  # Playbook --tags cleanup_ome
│   │   └── test_verify.py    # Verify OME removed
│   ├── cleanup_powerscale/   # Cleanup PowerScale tag tests
│   │   ├── test_playbook.py  # Playbook --tags cleanup_powerscale
│   │   └── test_verify.py    # Verify PowerScale removed
│   ├── cleanup_ufm/          # Cleanup UFM tag tests
│   │   ├── test_playbook.py  # Playbook --tags cleanup_ufm
│   │   └── test_verify.py    # Verify UFM removed
│   └── cleanup_vast/         # Cleanup VAST tag tests
│       ├── test_playbook.py  # Playbook --tags cleanup_vast
│       └── test_verify.py    # Verify VAST removed
│
├── ut/                       # Unit Tests
│   ├── test_ome_func.py      # OME pipeline selection, Kafka configuration, etc.
│   ├── test_ome_victoria_func.py  # Victoria metric timestamps, identifiers, etc.
│   ├── test_idrac_lifecycle.py  # iDRAC enable/disable routing, retained-state restore, etc.
│   ├── test_sink_enablement.py  # Direct source targets and derived sink enablement
│   ├── test_ome_lifecycle.py  # OME independent metrics/logs reconciliation, etc.
│   ├── test_kafka_topic_lifecycle.py  # Topic-manifest cleanup, readiness gating
│   ├── test_disabled_state_fvt.py  # Disabled workload detection, shared-sink health
│   ├── test_input_validation_fail_closed.py  # validate_input fails closed on unknown or empty tags
│   ├── test_log_permissions.py  # Restricted Ansible log directory/file permissions
│   ├── test_idrac_bmc_inventory.py  # iDRAC MySQL <-> bmc_group_data.csv parity
│   ├── test_project_name_validation.py  # project_name and vault/log path containment
│   ├── test_ufm_lifecycle.py  # UFM reconciliation contracts (no TEL_UT ID yet)
│   ├── test_vault_in_memory_read.py  # vault handling in input validation (no TEL_UT ID yet)
│   ├── cleanup_sinks/         # Cleanup sink dependency checking and short-form syntax
│   │   ├── test_cleanup_sinks_deps.py  # Dependency checking tests (V019-V035)
│   │   ├── test_cleanup_sinks_shortform.py  # Short-form parameter tests (V036-V045)
│   │   └── __init__.py
│   └── test_cleanup_sinks_parameter_normalization.py  # Parameter normalization (V046-V062)
│
└── nft/                      # Non-Functional Tests
    ├── test_performance.py   # Performance thresholds (validate, deploy, cleanup)
    ├── test_idempotency.py   # Idempotency tests (deploy, cleanup)
    ├── test_resilience.py    # Resilience tests (pod recovery, reboot, lifecycle)
    ├── test_powerscale_channels.py  # PowerScale metrics/logs channel transitions (TEL_NFT_025)
    ├── test_idrac_bmc_inventory.py  # iDRAC BMC delete/re-add in bmc_group_data.csv (TEL_NFT_026)
    └── test_ldms_config_transitions.py  # LDMS configuration transitions (TEL_NFT_027)
```

## Test Case Summary

### FVT (Functional Verification Tests)

| Area | TCs | Marker |
|------|-----|--------|
| Precheck | 5 | sanity |
| Validate | 2 | sanity |
| Deploy | 91 | sanity + functional + source + sink |
| Deploy Sinks | 8 | sanity + sink |
| Cleanup | 18* | sanity + functional |
| Cleanup Sinks | 4 | functional + sink |
| Cleanup Per-Source | 12 | sanity + source |
| Full-stack alternate ID | 1 | deploy |
| **FVT Total** | **141 tests / 131 reportable IDs** | |

\* Cleanup test case IDs are dynamically selected based on `test_config.yml`:
- `delete_sinks_volume=false` (default): Reports V014 (PVCs preserved), V015/V017 (credentials/logs preserved)
- `delete_sinks_volume=true`: Reports V013 (all PVCs deleted), V016/V018 (credentials/logs deleted)
- Override behavior: `delete_sinks_volume=true` forces deletion of credentials and logs

### UT (Unit Tests)

| Area | TCs | Marker |
|------|-----|--------|
| OME Functions | 22 | ut |
| OME Victoria | 6 | ut |
| iDRAC Lifecycle | 8 | ut |
| Sink Enablement | 3 | ut |
| OME Lifecycle | 7 | ut |
| Kafka Topic Lifecycle | 3 | ut |
| Disabled-State FVT Helpers | 7 | ut |
| Project Name and Path Validation | 5 | ut |
| Input Validation Fail-Closed | 5 | ut |
| Ansible Log Permissions | 1 | ut |
| iDRAC BMC Inventory | 10 | ut |
| Cleanup Sinks (dependency, short-form, normalization; IDs in test docstrings) | 42 | ut |
| **UT Total** | **119 IDs (77 registered + 42 documented)** | |

**Note**: Detailed cleanup_sinks dependency checking and short-form parameter tests have been moved from FVT to UT to provide faster, more granular testing. FVT cleanup now focuses on simple single-execution patterns with basic verification.

### NFT (Non-Functional Tests)

| Area | TCs | Marker |
|------|-----|--------|
| Performance | 4 | nft + performance |
| Idempotency | 7 | nft + idempotency |
| Resilience | 11 | nft + resilience |
| Source channels, inventory and LDMS transitions | 3 | nft + source / ldms |
| Resilience setup | 1 | nft + resilience |
| **NFT Total** | **26 tests / 27 IDs** | TEL_NFT_019 is registered, but no test function uses it |

NFT cleanup tests run in two phases: Phase 1 (without volume deletion,
PVCs preserved) and Phase 2 (with volume deletion, all PVCs deleted).
All 26 NFT tests execute in a single `./run_validation.sh nft_telemetry test` run.

### Totals

| Suite | Tests | Reportable IDs |
|-------|-------|----------------|
| FVT | 141 | 131 |
| UT | 119 IDs (77 registered + 42 documented) | 119 |
| NFT | 26 | 27 |

The FVT and UT figures were not re-counted by a test run; confirm them with `pytest --collect-only` before quoting them.

Optional-source configuration determines which source-related cases
run or skip in a particular environment.

## Output Format

```
  ▶ [TEL_FVT_DEPLOY_V008] Verify all telemetry pods running
  → Checking all pods in telemetry namespace
  ✔ PASS: All 43 pods running

  ▶ [TEL_FVT_DEPLOY_V063] Verify UFM InfiniBand metrics in VictoriaMetrics
  → Querying VictoriaMetrics for UFM InfiniBand metrics
  ✔ PASS: 6 UFM metric(s) found
    │   ✓ infiniband_CBW: 0 (2026-08-24 12:59:50)
    │   ✓ PortXmitDataExtended: 94017600 (2026-08-24 12:59:50)
```

See `fvt/README.md` for the FVT test case registry and `nft/README.md`
for the NFT test case registry (performance, idempotency, resilience).
