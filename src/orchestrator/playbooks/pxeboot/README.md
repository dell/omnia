# Set PXE Boot Utility

## Overview

The PXE boot utility configures Dell iDRAC nodes to boot from PXE and can
verify that every node performed a fresh boot and completed cloud-init.

## Features

- **CSV-based input**: Parses the named fields in `pxe_mapping_file.csv` and validates unique BMC and admin addresses
- **Orchestrator credential integration**: Reuses BMC credentials from orchestrator credential store
- **Parallel node verification**: Checks SSH, boot freshness, and cloud-init independently across nodes
- **Safe retry selection**: Standard runs reboot only nodes marked `reprovision_required`
- **Structured failures**: Records unreachable, stale-boot, pending, terminal cloud-init, and timeout states
- **Conditional execution**: Can be enabled/disabled via configuration flag
- **Tag-based execution**: Run standalone or as part of orchestrator workflow

## Prerequisites

1. **Orchestrator credentials**: BMC credentials must be provisioned first
   ```bash
   ansible-playbook orchestrator.yml --tags prepare
   ```

2. **PXE mapping file**: `pxe_mapping_file.csv` must exist in orchestrator input directory
   - Location: `$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/pxe_mapping_file.csv`
   - Use the canonical 14-column header (see [pxe_mapping_file.csv Format](#pxe_mapping_filecsv-format)).
     Columns are read by name, so their order is not significant, and the
     optional columns may be left out of the header

3. **Configuration file**: `set_pxe_boot_config.yml` (optional, uses defaults if missing)
   - Location: `$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/set_pxe_boot_config.yml`

When `ORCHESTRATOR_DATA_PATH` is unset, it resolves to
`$OMNIA_DATA_PATH/orchestrator`.

## Usage

### Standalone Execution

```bash
cd src/orchestrator/playbooks

# Basic PXE boot with node-registration verification (default)
ansible-playbook pxeboot/pxeboot.yml

# Disable node-registration verification (PXE initiation is reported as unverified)
ansible-playbook pxeboot/pxeboot.yml -e enable_node_registration=false

# Override node-registration timing
ansible-playbook pxeboot/pxeboot.yml \
  -e node_registration_pause_minutes=5 \
  -e node_registration_retries=180 \
  -e node_registration_delay=10
```

### Via Orchestrator Workflow

```bash
cd src/orchestrator/playbooks

# Run orchestrator with pxeboot tag
ansible-playbook orchestrator.yml --tags pxeboot

# Explicitly PXE boot every mapped node instead of only pending/failed nodes
ansible-playbook orchestrator.yml --tags pxeboot -e pxeboot_scope=all

# Verify pending nodes after a manual or hypervisor-triggered boot
ansible-playbook orchestrator.yml --tags verify_node_registration
```

By default, the standard Orchestrator flow reads `orchestrator_status.yml` and
selects only nodes where `reprovision_required` is true. Failed and unverified
attempts retain that value; verified success clears it. Nodes that already
completed a verified PXE boot are not rebooted. If nothing is pending, the
workflow exits successfully without changing the existing lifecycle reports.

Pending selection fails before Redfish operations when the aggregate status
file is absent, malformed, or does not cover every XNAME in the active mapping.
Run provisioning to regenerate lifecycle state, or pass the extra variable
`-e pxeboot_scope=all` when a deliberate full-cluster PXE boot is required.

An explicit `pxeboot_inventory` remains an operator-selected subset and is not
filtered again. The BuildStream job flow continues using its existing generated
effective inventory and restart-state behavior.

The `verify_node_registration` tag is intended for VMs without iDRAC and for
physical nodes booted manually after an iDRAC operation fails. It selects only
nodes still marked `reprovision_required`, performs no Redfish operation, and
uses the existing SSH/cloud-init verifier. On success, both boot paths record
`pxeboot.state: success`; `pxeboot.trigger_method` is `orchestrator` for the normal
PXE path and `external` for this verification-only path.
This verification flow is opt-in and is skipped when `orchestrator.yml` is run
without tags.

When recovering from a failed Orchestrator PXE attempt, wait for the `pxeboot`
workflow to finish and persist `orchestrator_status.yml` before manually
booting the affected node. The external verifier uses the persisted lifecycle
status timestamp as its freshness boundary. A node booted before that report
is finalized remains `reprovision_required` and is reported as a stale boot.

## Configuration

### set_pxe_boot_config.yml

```yaml
# Node-registration verification
enable_node_registration: true
node_registration_pause_minutes: 3   # Initial wait before polling
node_registration_retries: 120       # Retry count per node
node_registration_delay: 15          # Delay between retries (seconds)

# PXE boot options
restart_host: true
force_restart: true
boot_source_override_enabled: continuous  # or: once, disabled
boot_source_override_target: pxe         # or: uefi_http, hdd, etc.
```

`continuous` preserves the established Omnia behavior, but it also makes later
restarts select PXE until the iDRAC override is changed. Use `once` when only
the current provisioning boot should use PXE.

## Input Files

### pxe_mapping_file.csv Format

```csv
FUNCTIONAL_GROUP_NAME,GROUP_NAME,SERVICE_TAG,PARENT_SERVICE_TAG,HOSTNAME,ADMIN_MAC,ADMIN_IPV4,BMC_MAC,BMC_IPV4,IB_NIC_NAME,IB_IPV4,IB_IPV6,ADMIN_IPV6,BMC_IPV6
slurm_control_node_x86_64,grp0,ABCD12,,node1,aa:bb:cc:dd:ee:ff,172.16.1.10,xx:yy:zz:aa:bb:cc,172.17.1.10,,,,,
slurm_node_x86_64,grp1,ABCD34,,node2,aa:bb:cc:dd:ee:gg,172.16.1.11,xx:yy:zz:aa:bb:dd,172.17.1.11,InfiniBand.Slot.7-1,192.168.0.11,fd00:1b::11,fd00:40:7::11,fd00:10:43:1::14
```

**Canonical header (files that Omnia writes, and the shipped examples):**

`FUNCTIONAL_GROUP_NAME`, `GROUP_NAME`, `SERVICE_TAG`, `PARENT_SERVICE_TAG`,
`HOSTNAME`, `ADMIN_MAC`, `ADMIN_IPV4`, `BMC_MAC`, `BMC_IPV4`, `IB_NIC_NAME`,
`IB_IPV4`, `IB_IPV6`, `ADMIN_IPV6`, `BMC_IPV6`.

**How the file is read:**

- Columns are located by name, so the order of the columns in a file you write
  is not significant. A trailing `XNAME` column (written by Discovery) is
  accepted.
- The first nine columns (`FUNCTIONAL_GROUP_NAME` to `BMC_IPV4`) are required.
  `IB_NIC_NAME`, `IB_IPV4`, `IB_IPV6`, `ADMIN_IPV6` and `BMC_IPV6` may be left
  out of the header; they are then read as empty.
- `PARENT_SERVICE_TAG` and the optional columns may be empty. `SERVICE_TAG`,
  `ADMIN_MAC`, `ADMIN_IPV4` and `BMC_MAC` must be populated and unique.
- The old column names `ADMIN_IP`, `BMC_IP` and `IB_IP` are still accepted for
  this release with a deprecation warning. A header that has an old and a new
  name for the same column fails validation.

**iDRAC address (`BMC_IPV4` and `BMC_IPV6`):**

- Each node needs at least one of `BMC_IPV4` and `BMC_IPV6`, and each address
  must be unique in its column.
- The PXE boot utility reaches the iDRAC over `BMC_IPV6` when it is set and
  over `BMC_IPV4` otherwise. When both are set, a credential-free TCP connect
  to `[BMC_IPV6]:443` picks the family, and the read-only Lifecycle Controller
  probe falls back once to `BMC_IPV4` when the IPv6 address gives no HTTP
  answer. The boot and power commands use the family that was chosen and are
  not retried on the other family.
- A node with only `BMC_IPV6` (an empty `BMC_IPV4`) is reached over IPv6 with no
  fallback. Its limits in this release: it is not registered as a
  RedfishEndpoint in SMD, it is left out of `bmc_group_data.csv` (Telemetry),
  and it is not supported by the Build Stream restart path. Validation passes
  with a notice naming such a node.

The parser follows CSV quoting rules. Invalid or duplicate BMC/admin addresses
fail before any Redfish operation is attempted.

The mapping does not contain an XNAME column. Before any Redfish operation,
the play resolves each Service Tag to its permanent XNAME in SMD Hardware
Inventory using the TokenSmith JWT and configured OpenCHAMI CA certificate.
Missing identities fail closed with an instruction to run provision first.

## Output

The play writes all lifecycle reports under
`$ORCHESTRATOR_DATA_PATH/output/$OMNIA_PROJECT_NAME/`, including on a
successful run:

- `failed_nodes.json`: failure-only report; `failed_nodes` is an
  empty array when all nodes succeed.
- `orchestrator_status.yml`: stable aggregate of provisioning and PXE phase
  status. An existing `provisioning_report.yml` is retained and correlated by
  XNAME only when its `inventory_source` matches the active PXE inventory.

During a standard pending-node retry, `failed_nodes.json` describes failures
only in the attempted subset, while `orchestrator_status.yml` retains the latest
records for nodes that were not selected and replaces the records for nodes that
were retried. This prevents a one-node retry from erasing successful lifecycle
state for the rest of the cluster.

The aggregate schema is not replaced by a phase-specific schema. Its
`last_completed_phase` changes to `pxeboot`, and its `phases` map retains the
provisioning status and adds the PXE status.

### Success

- Exit code: `0`
- `orchestrator_status.yml` records a successful PXE phase.
- `failed_nodes.json` contains an empty `failed_nodes` array.

### Failure

- Exit code: `2`
- Output file: `failed_nodes.json` with details:

```json
{
  "schema_version": "1.0",
  "phase": "pxeboot",
  "run_id": "1788863400",
  "timestamp": "2026-08-25T10:30:00Z",
  "total_nodes": 10,
  "failure_count": 2,
  "success_count": 8,
  "verification_enabled": true,
  "unverified_count": 0,
  "failed_nodes": [
    {
      "bmc_ip": "172.17.1.10",
      "admin_ip": "172.16.1.10",
      "xname": "x1000c0s1b0n0",
      "hostname": "node1",
      "service_tag": "ABCD12",
      "failure_stage": "pxe_boot",
      "status": "failed",
      "verification_method": "not_started",
      "verification_state": "idrac_unreachable",
      "cloud_init": {},
      "error": "idrac_unreachable"
    },
    {
      "bmc_ip": "172.17.1.11",
      "admin_ip": "172.16.1.11",
      "xname": "x1000c0s2b0n0",
      "hostname": "node2",
      "service_tag": "EFGH34",
      "failure_stage": "node_registration",
      "status": "failed",
      "verification_method": "ssh_cloud_init",
      "verification_state": "cloud_init_error",
      "cloud_init": {
        "status": "error"
      },
      "error": "Node verification failed"
    }
  ]
}
```

The lifecycle reports use `status: success`, `pending`, or `failed` and retain
only `xname`, hostname, admin/BMC addresses, `reprovision_required`,
`provisioning_status`, and the nested `pxeboot.status` and `pxeboot.state`.
Detailed node errors are not copied into these reports. `failed_nodes.json`
retains its established BuildStream-compatible envelope, but its `error` field
contains only a compact state or generic verification failure.

## Node-Registration Verification

When `enable_node_registration: true`:

1. **Initial wait**: Waits `node_registration_pause_minutes` for nodes to boot
2. **Parallel polling**: Uses one SSH session per node attempt to read uptime and `cloud-init status --long`
3. **Freshness**: Rejects nodes whose calculated boot time predates the current PXE request
4. **Completion**: Passes only when cloud-init reports `done`
5. **Terminal failure**: Stops retrying a node when cloud-init reports `error`, `degraded`, or `disabled`
6. **Timeout**: Records the final state after the configured attempts are exhausted
7. **Concurrency**: Checks nodes concurrently, bounded by Ansible's `forks` setting
8. **Exclusions**: Does not verify nodes whose iDRAC PXE operation failed

**Boot freshness check**: The playbook verifies that nodes actually rebooted after PXE boot was triggered by checking `/proc/uptime` via SSH. This prevents false positives from nodes that have been up for days.

The OIM verifies each node directly. OpenCHAMI Metadata Service's
`/phone-home` route belongs to optional WireGuard bootstrap teardown and is
not used as a generic cloud-init completion callback.

## Troubleshooting

### BMC credentials not found

```
FAILED! => BMC credentials not found. Run orchestrator credentials first
```

**Solution**: Run `ansible-playbook orchestrator.yml --tags prepare` to provision credentials.

### pxe_mapping_file.csv not found

```
FAILED! => pxe_mapping_file.csv not found at $ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/pxe_mapping_file.csv
```

**Solution**: Copy `pxe_mapping_file.csv` to the orchestrator input directory.

### No BMC hosts found in CSV

```
FAILED! => No BMC hosts found in pxe_mapping_file.csv
```

**Solution**: Ensure all required named columns are present and every row has
unique, valid `ADMIN_IPV4` values and at least one valid `BMC_IPV4` or
`BMC_IPV6` value.

### Node-registration timeout

```
FAILED! => Node-registration failures: 172.16.1.10, 172.16.1.11
```

**Solution**:

- Verify passwordless root SSH from the OIM to the node admin address.
- Run `cloud-init status --long` and inspect the recorded detail in `failed_nodes.json`.
- Confirm that the node boot time is newer than the PXE request.
- Increase retries only when cloud-init is legitimately still running.

## Examples

### Example 1: Quick PXE boot without verification

```bash
ansible-playbook pxeboot/pxeboot.yml -e enable_node_registration=false
```

### Example 2: Extended node-registration timeout (1 hour)

```bash
ansible-playbook pxeboot/pxeboot.yml \
  -e node_registration_pause_minutes=10 \
  -e node_registration_retries=240 \
  -e node_registration_delay=15
```

### Example 3: Run as part of orchestrator

```bash
ansible-playbook orchestrator.yml --tags pxeboot
```

## Architecture

### Workflow

1. **Setup**: Load orchestrator environment and configuration
2. **Credentials**: Load BMC credentials from orchestrator credential store
3. **Inventory**: Parse `pxe_mapping_file.csv` and build dynamic BMC inventory
4. **PXE Boot**: Set PXE boot on each iDRAC and restart nodes
5. **Report**: Collect PXE boot failures
6. **Node Registration**: Verify fresh boot and cloud-init concurrently (if enabled)
7. **Final Report**: Generate `failed_nodes.json` and the aggregate
   `orchestrator_status.yml`, then exit

### Roles Used

- `orchestrator_setup`: Environment and path resolution
- `orchestrator_common`: Credential decryption and loading
- `idrac_pxe_boot`: iDRAC PXE boot configuration and restart
- `verify_node_registration`: Cloud-init node-registration verification

## Node completion signal

Omnia does not publish a generic cloud-init `phone_home` fragment. The
Metadata Service `/phone-home` route removes a temporary WireGuard peer when
WireGuard bootstrap is configured; the deployed Omnia service does not enable
that controller. Per-node completion is determined directly through SSH,
fresh-boot validation, and cloud-init state.

## Verification-disabled status

With `enable_node_registration: false`, a successful iDRAC operation is stored
as `pxeboot.status: unverified`. The overall play can complete successfully, but
the report does not claim that the operating system booted or cloud-init
completed.

## Related Documentation

- Orchestrator README: `src/orchestrator/README.md`
- PXE mapping file example: `examples/pxe_mapping_file.csv`
- PXE mapping file example (dns_enabled: false): `examples/pxe_mapping_file_dns_disabled.csv`
- Orchestrator configuration: `src/orchestrator/input/orchestrator_config.yml`
