# Discovery — Test Automation

Functional Verification Tests (FVT), Non-Functional Tests (NFT), and
Unit Tests (UT) for the `discovery` domain.

## Prerequisites

- Python 3.12+
- `omnia-auto` wheel (from `test/plugins/dist/`)
- Access to an OIM server with OME or OMRS configured, or with reachable iDRACs for Magellan (for FVT and the live NFT test)
- `discovery_mechanism` in `test_config.yml` (`ome`, the default, `omrs` or `magellan`) selects which mechanism the FVT deploys against and verifies. Set the matching `ome_ip` / `omrs_ip` and credentials on the OIM. `setup_env.sh --set-domain-creds` asks only for the selected mechanism's username and password (`ome_*`, `omrs_*` or `bmc_*`), for example `DISCOVERY_MECHANISM=omrs ./setup_env.sh --set-domain-creds`

## Setup

```bash
source setup_env.sh            # One-time: create .venv, install deps
vi test_config.yml             # Set oim_server_ip, dataset, etc.
```

## Running Tests

```bash
# Show help
./run_validation.sh --help

# ── FVT (Functional Verification Tests) ──────────────────────────────

# Validate inputs exist on target
./run_validation.sh fvt_discovery validate verify --marker sanity

# Run the Discovery prerequisite precheck
./run_validation.sh fvt_discovery precheck test --marker sanity

# Complete discovery.yml (no tag) + verify every suite
./run_validation.sh fvt_discovery test

# Complete discovery.yml (no tag) only
./run_validation.sh fvt_discovery exec

# Verify only the execute output files (no playbook)
./run_validation.sh fvt_discovery execute verify --suite output

# List available scenarios
./run_validation.sh fvt_discovery list

# Batch run from config
./run_validation.sh --config

# ── NFT (Non-Functional Tests) ───────────────────────────────────────

# Run all NFT tests (performance, idempotency, resilience, security,
# supportability, compatibility)
./run_validation.sh nft_discovery test

# ── UT (Unit Tests) ──────────────────────────────────────────────────

# Run all unit tests (offline, no target server needed)
./run_validation.sh ut_discovery test
```

## Test Categories

### FVT — Functional Verification Tests

| Scenario | Description |
|----------|-------------|
| `precheck` | Validate the data path and the console TCP/443 reachability (OME or OMRS) |
| `validate` | Verify input files (discovery_config.yml, network_spec.yml) |
| `credentials` | Create or update the encrypted credentials of the selected mechanism |
| `execute` | Run the tagged discovery flow (OME, OMRS or Magellan) and verify outputs |
| (no tag) | Complete `discovery.yml` without `--tags`: `fvt/test_playbook.py`, run with `./run_validation.sh fvt_discovery exec` |
| `cleanup` | Run cleanup and verify output/credential behavior |

`./run_validation.sh fvt_discovery exec` (no tag) runs the complete playbook once, from `fvt/test_playbook.py`.
`./run_validation.sh fvt_discovery <tag> exec` runs only that tag (`--tags <tag>`, from `fvt/<tag>/test_playbook.py`).
`./run_validation.sh fvt_discovery test` (no tag) runs the complete playbook, then verifies every suite of every tag (cleanup and the other explicit-only tags are left out); `./run_validation.sh fvt_discovery verify` (no tag) runs that verification alone. `./run_validation.sh fvt_discovery <tag> test` runs that tag's playbook, then the tests of that tag.

See [fvt/README.md](fvt/README.md) for the FVT test-case registry, IDs and execution order blocks.

### NFT — Non-Functional Tests

| Test | Description |
|------|-------------|
| `test_precheck_performance` | Precheck completes within threshold (60s) |
| `test_execute_performance` | Execute completes within threshold (600s) |
| `test_cleanup_performance` | Cleanup completes within threshold (120s) |
| `test_precheck_idempotent` | Precheck succeeds on repeated execution |
| `test_cleanup_idempotent` | Cleanup succeeds on repeated execution |
| `test_execute_idempotent` | A second execute run gives equivalent outputs and changes nothing else (needs a console) |
| `test_resilience.py` | Invalid input fails before any connection; a failed page, report or link update never publishes a partial mapping or moves the link |
| `test_security.py` | No credential in output, logs, status or files; the credential file stays encrypted, 0600 and unchanged after a failure |
| `test_supportability.py` | Task names, failures, logs and status name the selected console |
| `test_compatibility.py` | Role names, tags and OME-named files of the previous release are unchanged |

See [nft/README.md](nft/README.md) for the NFT registry, order blocks and thresholds.

### UT — Unit Tests

| Test File | Description |
|-----------|-------------|
| `test_input_validation_schema.py` | Schema and credential rules validation |
| `test_discovery_config_validator.py` | L2 semantic validator (OME / OMRS IP, mechanism) |
| `test_discovery_mechanism.py` | `discovery_mechanism` (ome / omrs): live validation flow, inventory client REST API prefix, and cross-component contract |
| `test_mechanism_setup_resolution.py` | Setup resolution of the mechanism: default, override and unsupported value |
| `test_discovery_hardening.py` | Failed inventory page, canonical link publication, credential file handling and the selected-address guard |
| `test_standalone_independence.py` | Standalone independence and repo structure |

See [ut/README.md](ut/README.md) for UT details and test-case IDs.

## Directory Structure

```
test/discovery/
├── _run.py                     # ValidationRunner entry point
├── setup_env.sh                # Environment setup
├── run_validation.sh           # CLI runner (delegates to _run.py)
├── conftest.py                 # Pytest hooks, fixtures, report generation
├── test_config.yml             # Target server and sync settings
├── test_creds.yml              # SSH credentials (Ansible Vault)
├── test_run_config.yml         # Batch execution config
├── requirements.txt            # Python dependencies
│
├── docs/                       # Configuration documentation
│   ├── test_config.md
│   ├── test_creds.md
│   └── test_run_config.md
│
├── datasets/                   # Test input datasets
│   └── data_set_01/
│       └── input/              # discovery_config, network_spec
│
├── library/                    # Reusable automation library
│   ├── functions/              # discovery_func, host_func, validation_func, nft_func
│   ├── vars/                   # Constants, paths, commands
│   │   ├── common_vars.py
│   │   ├── domain_vars.py
│   │   ├── test_case_vars.py
│   │   └── ut_test_case_vars.py
│   └── messages/               # Test names, log/assert messages
│
├── fvt/                        # Functional Verification Tests
│   ├── TEST_CASES.md
│   ├── cleanup/                # Cleanup behavior and status checks
│   ├── credentials/            # Credential flow checks
│   ├── execute/                # Tagged execute flow and outputs
│   ├── precheck/               # Discovery prerequisite checks
│   └── validate/               # Validate scenario
│
├── nft/                        # Non-Functional Tests
│   ├── README.md
│   ├── conftest.py             # Fixtures for the fault-injection tests
│   ├── baselines/              # Compatibility baseline of the previous release
│   ├── test_performance.py
│   ├── test_idempotency.py
│   ├── test_resilience.py
│   ├── test_security.py
│   ├── test_supportability.py
│   └── test_compatibility.py
│
└── ut/                         # Unit Tests
    ├── README.md
    ├── conftest.py
    ├── test_input_validation_schema.py
    ├── test_discovery_config_validator.py
    ├── test_discovery_mechanism.py
    ├── test_mechanism_setup_resolution.py
    ├── test_discovery_hardening.py
    └── test_standalone_independence.py
```

## Using the omnia-auto Pip Package

This module uses the [omnia-auto](../plugins) package for all common test utilities
(TestLogger, run_playbook, sync_files, ValidationRunner, etc.).
