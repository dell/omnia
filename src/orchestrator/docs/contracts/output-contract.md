# Orchestrator -- Output Contract

**Domain**: `orchestrator` | **Collection**: `omnia.orchestrator` | **Last updated**: October 1, 2026

This document defines all output artifacts produced by the `orchestrator` domain.

---

## 1. functional_groups_config.yml

**Purpose**: Maps PXE mapping file entries into functional groups used by
OpenCHAMI Boot Service, Metadata Service, and node service configuration roles.

**Location**:
`$ORCHESTRATOR_DATA_PATH/output/$OMNIA_PROJECT_NAME/.data/functional_groups_config.yml`

When `ORCHESTRATOR_DATA_PATH` is unset, it resolves to
`$OMNIA_DATA_PATH/orchestrator`.

**Producer**: `orchestrator_functional_groups` role during `precheck`, `prepare`,
`provision`, and `execute`.

**Consumers**:
- `provision_common` and category provisioning plays — Boot Service and Metadata Service data per functional group
- `orchestrator_validations` — image validation per functional group
- Orchestrator provisioning plays — category and cluster deployment scoping
- `generate_inventories` — group-to-node metadata for published inventories

### Structure

```yaml
groups:
  rack01:
    parent: ""
  rack02:
    parent: "ABCD12"

functional_groups:
  - name: "slurm_control_node_rhel_10_0_x86_64"
    cluster_name: "slurm_cluster"
    group:
      - rack01
  - name: "slurm_node_rhel_10_0_x86_64"
    cluster_name: "slurm_cluster"
    group:
      - rack02
```

`groups` maps each PXE mapping `GROUP_NAME` to its optional
`PARENT_SERVICE_TAG` value.
Each `functional_groups[].group` list contains group names, not individual node
records. Node addresses and service tags remain in the PXE mapping and the
generated inventory artifacts.

---

## 2. OpenCHAMI Configuration Artifacts

Produced by `provision_common` and the category provisioning plays on the OIM
host. `provision_common` owns the Boot Service, Metadata Service, and
cloud-init templates used by these flows.

### 2.1 Boot Service Parameters

**Location**: Configured through the OpenCHAMI Boot Service API (not file-based).
The `ochami` client exposes some of these operations under the `ochami bss`
command group; this does not represent a separately
deployed BSS service.

| Parameter | Source | Description |
|-----------|--------|-------------|
| `kernel` | `s3_configurations.endpoint_url` + `build_status.kernel` | S3 URL to vmlinuz |
| `initrd` | `s3_configurations.endpoint_url` + `build_status.initrd` | S3 URL to initramfs |
| Root image in `params` | `s3_configurations.endpoint_url` + `build_status.image` | S3 URL to rootfs |
| `params` | Boot Service template (`boot-svc.yaml.j2`) | Boot parameters including root image, cloud-init, network |

### 2.2 Metadata Service Configurations

The generated payloads below are published to Metadata Service, which renders
the cloud-init data requested by provisioned nodes.

| File | Scope | Description |
|------|-------|-------------|
| `ms-defaults.yaml` | Cluster | Cluster identity, SSH keys, and default metadata |
| `ms-group-common.yaml` | Shared groups | Metadata shared by all applicable nodes |
| `ms-group-<functional-group>.yaml` | Per functional group | Group-specific packages, mounts, and services |

These working files are generated under
`$OMNIA_DATA_PATH/openchami/workdir/metadata-service/`. Per-node hostnames are
published through the Metadata Service `instanceinfos` API from the generated
`hostname_<category>.yaml` artifacts.

---

## 3. Node Orchestration Files

**Location**: `$OMNIA_DATA_PATH/openchami/workdir/nodes/`

These are internal OpenCHAMI working artifacts rather than public
cross-domain contracts.

| Pattern | Purpose |
|---|---|
| `nodes_<category>.yaml` | Per-category node payload used for SMD registration and service configuration. |
| `hostname_<category>.yaml` | Per-category xname-to-hostname mapping. |
| `groups-<functional-group>.yml` | SMD membership payload for a functional group. |
| `groups-common-<group>.yml` | SMD payload for shared/common groups. |

---

## 4. Lifecycle Status Reports

Provisioning and PXE boot publish versioned, phase-specific reports under:

`$ORCHESTRATOR_DATA_PATH/output/$OMNIA_PROJECT_NAME/`

| File | Producer | Contract |
|------|----------|----------|
| `provisioning_report.yml` | Provision validation | SMD, Boot Service, Metadata Service, interface, and hostname registration results |
| `failed_nodes.json` | PXE boot | Failure-only view of the latest attempted subset; written even when no node fails |
| `orchestrator_status.yml` | Provision and PXE boot | Stable aggregate view containing the latest provisioning and PXE phase states |

`provisioning_report.yml` and `orchestrator_status.yml` use
`schema_version: "1.0"`. The failure-only report also uses schema 1.0 for
BuildStream compatibility. A later phase updates the stable aggregate report,
retains the provisioning result when available, and adds the latest PXE result.

### 4.1 Provisioning report

`provisioning_report.yml` reports whether the expected nodes, administrative
interfaces, Boot Service configurations, and Metadata Service configurations were
registered. Provisioning success does not mean that a node has booted or that
cloud-init completed; those conditions belong to the PXE phase.

Important fields include `overall_status`, `total_expected_nodes`,
`total_registered_nodes`, `success_count`, `failure_count`, `missing_nodes`,
`missing_admin_interfaces`, `identity_changed_nodes`,
`metadata_changed_nodes`, `reprovision_required_nodes`,
`stale_metadata_groups_deleted`, `inventory_source`, and `timestamp`.

### 4.2 PXE failed-node report

When at least one node is selected, `failed_nodes.json` is written for the
attempted subset. It contains an empty `failed_nodes` array when the attempted
nodes succeed. When standard pending-node selection finds no work, PXE exits
successfully without replacing the existing failure report.

`failed_nodes.json` preserves its BuildStream-compatible failure envelope.
Its `error` field contains only a compact state or generic verification
failure, and its cloud-init object contains only status. Raw diagnostics are
excluded from playbook output and persistent reports; operators retrieve them
from the affected node's logs.

When verification is disabled, successful iDRAC requests are recorded with
`pxeboot.status: unverified`; they are not reported as verified
operating-system boots.

### 4.3 Aggregate Orchestrator status

`orchestrator_status.yml` has one stable schema across phases. The `phases` map
records status, counts, and timestamps. Per-node records keep only identity,
overall lifecycle state, the reprovision gate, provisioning status, and the
latest PXE machine state.

After provisioning, the PXE phase is `not_run`. After PXE boot, the aggregate
status is failed when either the retained provisioning phase or the current
PXE phase failed. A provisioning report is retained only when its
`inventory_source` matches the active PXE inventory. If PXE boot is run without
a matching provisioning report, the provisioning phase is `not_run` and
per-node provisioning state is `unknown` rather than being inferred.

Each aggregate per-node record also exposes:

| Field | Meaning |
|---|---|
| `xname` | Permanent correlation key resolved from SMD Hardware Inventory. |
| `hostname`, `admin_ip`, `bmc_ip` | Minimal operator context for locating the server. |
| `status` | Aggregate node state: `success`, `pending`, or `failed`. |
| `reprovision_required` | The sole standard-PXE selection gate. |
| `provisioning_status` | Latest desired-state provisioning result. |
| `pxeboot.status` | Latest PXE attempt result: `not_run`, `success`, `failed`, or `unverified`. |
| `pxeboot.state` | Short machine state such as `success`, `idrac_unreachable`, `ssh_unreachable`, or `cloud_init_error`. |
| `pxeboot.trigger_method` | Boot origin: `orchestrator`, `external`, or `not_run`. This field distinguishes an Orchestrator-triggered boot from a manual or hypervisor-triggered boot without changing the state vocabulary. |
| `pxeboot.verification_method` | Verification path: `ssh_cloud_init`, `not_started`, or `not_run`. `not_started` means verification was blocked before an SSH attempt, while `not_run` means no verification workflow was selected. |

Provisioning preserves a previously pending `reprovision_required` value even
when a later reconciliation is idempotent. Only successful provisioning
followed by a successful PXE run with node-registration/cloud-init verification
clears it. A PXE request without verification does not claim that the running
operating system was updated.

The standard PXE workflow internally defaults to pending-node selection. It
selects a node only when `reprovision_required` is true and
`provisioning_status` is `success`. Failed, unknown, or missing provisioning
state for any mapped node stops selection before Redfish. Every failed or
unverified attempt retains the pending value, while verified success after
successful provisioning clears it. A retry therefore does not reboot nodes
that already completed verified PXE and cloud-init. `failed_nodes.json`
describes failures in the attempted subset,
while `orchestrator_status.yml` merges the latest results with retained records
for unselected nodes. The extra variable
`-e pxeboot_scope=all` explicitly requests all mapped nodes; no additional
project input is required. Explicit custom inventories and BuildStream retain
their existing inventory-selection behavior.

Pending selection fails closed before any Redfish operation when aggregate
status is missing, malformed, or lacks an XNAME from the current mapping. This
prevents an uncertain retry from silently becoming a full-cluster reboot.

For a VM or a physical node booted manually, the
`verify_node_registration` tag selects the same pending, successfully
provisioned nodes but performs no Redfish operation. Failed, unknown, or
missing provisioning state for any mapped node stops the workflow before SSH.
For eligible nodes, it verifies that each observed boot is newer than the
persisted lifecycle state and that cloud-init completed through the existing
SSH verifier. A successful result continues to use `pxeboot.state: success`;
`pxeboot.trigger_method: external` is the only field that distinguishes the
external boot from the normal `orchestrator` path.

After a failed Orchestrator PXE attempt, the operator must wait for that
workflow to finish writing `orchestrator_status.yml` before starting the manual
or hypervisor boot. A boot older than the persisted status timestamp is stale,
keeps `reprovision_required: true`, and cannot be recorded as externally
verified.

PXE inventories do not supply XNAME values. Before rebooting any server, the
PXE workflow resolves each Service Tag through SMD Hardware Inventory and uses
the resulting permanent XNAME for report correlation. If an identity is
missing, PXE fails before Redfish operations and directs the operator to run
the provision phase first.

---

## 5. Published Inventories

**Location**:
`$ORCHESTRATOR_DATA_PATH/output/$OMNIA_PROJECT_NAME/`

**Producer**: `generate_inventories` role after successful provisioning

| File | Purpose |
|---|---|
| `orchestrator_inventory.yml` | Ansible inventory grouped by functional group, including administrative addresses and Kubernetes VIP data. `kube_vip_group` holds the floating VIP of a single-subnet (kube-vip) cluster. Multi-subnet clusters have no VIP: the group is still written, with a blank `ansible_host` (`""`), so the inventory structure is the same in both modes. |
| `bmc_group_data.csv` | BMC inventory exported with BMC address, group name, and parent-group data. |

Telemetry may consume `orchestrator_inventory.yml` through its
`cluster_inventory` input. It does not consume the internal
`functional_groups_config.yml` file.

---

## 6. Deployed Services

The orchestrator deploys the following on OIM and compute nodes:

### 6.1 OpenCHAMI (on OIM)

OpenCHAMI 0.2.1 uses the Fabrica-managed units below. It does not deploy
standalone BSS, cloud-init-server, Hydra, or OPAAL services; Boot Service and
Metadata Service provide the corresponding boot and node-metadata functions.

| Service | Description |
|---------|-------------|
| `openchami.target` | Systemd target for all OpenCHAMI services |
| `openchami-internal-network.service`, `openchami-external-network.service`, `openchami-cert-internal-network.service`, and `openchami-jwt-internal-network.service` | Podman network units used by the Fabrica services |
| `smd.service` and `smd-init.service` | State Management Database API and initialization |
| `boot-service.service` | PXE boot configurations |
| `metadata-service.service` | Node metadata and cloud-init rendering |
| `tokensmith.service` | OpenCHAMI access-token service |
| `step-ca.service`, `acme-register.service`, `acme-deploy.service`, `openchami-cert-trust.service`, and `openchami-cert-renewal.timer` | Local CA and certificate lifecycle installed by the OpenCHAMI 0.2.1 package; Omnia enables the packaged daily renewal timer and immediately replaces missing, mismatched, expired, or near-expiry HAProxy certificates |
| `coresmd-coredhcp.service` | DHCP service backed by SMD data |
| `coresmd-coredns.service` | DNS service backed by SMD data |
| `haproxy.service` | TLS termination and API routing |
| `postgres.service` | Database backend for SMD |

### 6.2 Node Services (on compute nodes via cloud-init)

| Service | Condition | Description |
|---------|-----------|-------------|
| Kubernetes | `k8s_config` role | K8s cluster setup |
| Slurm | `slurm_config` role | Slurm scheduler |
| OpenLDAP client | OpenLDAP is enabled | Directory-service client configuration |
| Storage mounts | `mount_config` role | NFS/CIFS/local mounts |

---

## 7. Cleanup

Running full Orchestrator cleanup removes:

- OpenCHAMI containers and systemd units
- Boot Service and Metadata Service configurations
- Generated functional groups
- Ansible inventory
- Orchestrator credentials and their vault key by default

Pass `-e cleanup_credentials=false` to preserve credentials during full
cleanup. Use `--tags cleanup_credentials` for credential-only cleanup.

---

## 8. Consumers Summary

| Consumer Domain | What It Reads | Purpose |
|----------------|---------------|---------|
| Compute nodes (PXE) | Boot Service parameters and Metadata Service data | Boot and configure nodes |
| Orchestrator provisioning and validation roles | `functional_groups_config.yml`, category node files | Scope provisioning and validate registered nodes and images. |
| `generate_inventories` | `functional_groups_config.yml`, PXE mapping data, SMD data | Publish `orchestrator_inventory.yml` and `bmc_group_data.csv`. |
| Telemetry | `orchestrator_inventory.yml` when configured | Resolve the service Kubernetes VIP (or, when there is none, the first reachable control plane) and source-node groups. |
