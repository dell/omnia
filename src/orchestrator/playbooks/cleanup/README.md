# Orchestrator Cleanup Framework

## Overview

Tag-based cleanup for Omnia orchestrator components. Every entry point delegates
selection, confirmation, execution, and reporting to the same cleanup role.

| Entry point | Purpose | Tags available |
|-------------|---------|----------------|
| `playbooks/orchestrator.yml` | Full cleanup of every component | `cleanup`, `cleanup_credentials` |
| `playbooks/cleanup/cleanup_orchestrator.yml` | Cleanup of individual components | `cleanup`, `cleanup_credentials`, plus one tag per component |
| `playbooks/cleanup/cleanup_openchami.yml` | Component wrapper selecting OpenCHAMI | No tag required |
| `playbooks/cleanup/cleanup_openldap.yml` | Component wrapper selecting OpenLDAP | No tag required |

Component-level tags are deliberately **not** accepted by `orchestrator.yml` — run
`cleanup_orchestrator.yml` directly when you need to clean a single component.

Cleanup never runs implicitly. `orchestrator.yml` invoked with no tags, or with any
non-cleanup tag such as `--tags execute`, performs no cleanup at all.

## Full cleanup (via orchestrator.yml)

Run from the `src/orchestrator` directory:

```bash
# All enabled components, including Orchestrator credential files.
ansible-playbook playbooks/orchestrator.yml --tags cleanup

# Preserve the credential file and vault key while cleaning other components.
ansible-playbook playbooks/orchestrator.yml --tags cleanup \
  -e cleanup_credentials=false

# Non-interactive selection: clean Kubernetes and preserve Slurm storage.
ansible-playbook playbooks/orchestrator.yml --tags cleanup \
  -e cleanup_k8s=true -e cleanup_slurm=false

# Credential files only.
ansible-playbook playbooks/orchestrator.yml --tags cleanup_credentials

# Explicit full cleanup with credentials (equivalent to the default).
ansible-playbook playbooks/orchestrator.yml --tags cleanup,cleanup_credentials
```

`cleanup` cannot be combined with deployment tags (`prepare`, `deploy`, `provision`,
`execute`, `pxeboot`, `precheck`, `validate`); doing so fails
with a tag-validation error.

## Component cleanup (via cleanup_orchestrator.yml)

```bash
# No tags: all enabled components, including credentials.
ansible-playbook playbooks/cleanup/cleanup_orchestrator.yml

# No tags: preserve credentials while cleaning the other enabled components.
ansible-playbook playbooks/cleanup/cleanup_orchestrator.yml \
  -e cleanup_credentials=false

# A single component.
ansible-playbook playbooks/cleanup/cleanup_orchestrator.yml --tags slurm

# Several components at once.
ansible-playbook playbooks/cleanup/cleanup_orchestrator.yml --tags slurm,k8s
```

## Available tags

| Tag | Scope | Description |
|-----|-------|-------------|
| `cleanup` | both | All enabled components, including Orchestrator credentials by default |
| `cleanup_credentials` | both | Orchestrator credential files only |
| `slurm` | component playbook | Slurm configuration, storage unmount, and fstab cleanup. NFS server data is kept. |
| `k8s` | component playbook | Kubernetes configuration, storage unmount, and fstab cleanup. NFS server data is kept. |
| `storage_mounts` | component playbook | Unmount orchestrator-deployed NFS mounts, clean fstab |
| `openchami` | component playbook | OpenCHAMI services, containers, and configuration |
| `openldap` | component playbook | OpenLDAP service, container, and data |
| `artifacts` | component playbook | Orchestrator deployment outputs and state files |

Slurm and Kubernetes cleanup each invoke scoped `storage_mounts` cleanup to unmount their configured storage and remove its `/etc/fstab` entries. NFS server data is preserved. A full `--tags cleanup` run does not execute an additional global storage-mount pass. Each domain performs its own scoped unmount and fstab cleanup after either deleting or preserving its data.
Selecting `storage_mounts` directly through the component playbook still
cleans all Orchestrator-managed mounts.

Component storage is resolved through the same contract used during
provisioning: `slurm_cluster[].nfs_storage_name`, optional
`slurm_cluster[].vast_storage_name`, and
`service_k8s_cluster[].nfs_storage_name` in `omnia_config.yml` must match
`mounts[].name` entries in `storage_config.yml`. Cleanup never invents a mount
name or fallback path. A missing, duplicate, or incomplete reference fails
before shared data is removed.

## Execution order

Components run in descending priority: OpenCHAMI 100, OpenLDAP 90, Slurm 80,
Kubernetes 70, storage mounts 60, artifacts 50, and credentials 10. Slurm and
Kubernetes perform their scoped unmount internally after deleting shared data.
The independent storage-mount component is available only when explicitly
selected through the component cleanup playbook.

## Credential cleanup selection

Full cleanup removes only the two Orchestrator-owned credential artifacts:

- `orchestrator_credentials.yml`
- `.orchestrator_credentials_key`

Both are under
`$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/`. When
`ORCHESTRATOR_DATA_PATH` is unset, it resolves to
`$OMNIA_DATA_PATH/orchestrator`. User-provided
PowerScale CSI secret and values files and credentials owned by other domains
are not removed.

| `cleanup_credentials` value | Full-cleanup behaviour |
|-----------------------------|------------------------|
| `true` | Remove the encrypted credential file and vault key without an additional prompt |
| `false` | Preserve both files while cleaning the other selected components |
| omitted | Remove both files (default) |

The extra variable accepts only `true` or `false`. The explicit
`--tags cleanup_credentials` command remains a credential-only operation and
takes precedence over the full-cleanup opt-out variable. A later `credentials`
or `prepare` run recreates the files and prompts for required values.

## Shared (NFS) data cleanup

Slurm and Kubernetes cleanup **does not delete data on the NFS server**. The cleanup unmounts the component's storage and removes its `/etc/fstab` entries, and the shared data remains on the share. To remove that data, delete it manually.

Files on the NFS share are locked by active processes, pods, or containers while the Slurm daemons or
Kubernetes cluster are running, so stop them first:

**For Slurm:**
1. Stop the Slurm daemons (slurmctld, slurmd) and ensure all jobs are terminated
2. Manually delete the data from the NFS share path configured in `storage_config.yml`
3. Run the orchestrator cleanup playbook with `cleanup_slurm=true` to unmount the share
   and remove fstab entries

**For Kubernetes:**
1. Stop the Kubernetes cluster (or ensure all pods are terminated)
2. Manually delete the data from the NFS share path configured in `storage_config.yml`
3. Run the orchestrator cleanup playbook with `cleanup_k8s=true` to unmount the share
   and remove fstab entries

**Warning:** this is destructive and irreversible. On shared storage these paths
(`projects`, `scratch`, `apps`, …) may hold data Omnia did not create. Verify backups
before running, and do a `DRY_RUN=true` pass first.

## Shared-data selection and confirmation

For a full `orchestrator.yml --tags cleanup` run, Slurm and Kubernetes are
selected independently with the `cleanup_slurm` and `cleanup_k8s` extra
variables:

| Value | Behaviour |
|-------|-----------|
| `true` | No prompt. Unmount that component's storage and remove its fstab entries. NFS server data is not deleted. |
| `false` | No prompt. Preserve that component's data, then unmount its storage and remove its fstab entries. |
| omitted | Shared-data confirmation prompts are currently disabled in the cleanup code. Data is preserved, and storage cleanup still runs. |

Examples:

```bash
# Clean both data domains without prompting.
ansible-playbook playbooks/orchestrator.yml --tags cleanup \
  -e cleanup_k8s=true -e cleanup_slurm=true

# Preserve both data domains without prompting. Other enabled cleanup
# components, such as OpenCHAMI, OpenLDAP, and artifacts, still run.
ansible-playbook playbooks/orchestrator.yml --tags cleanup \
  -e cleanup_k8s=false -e cleanup_slurm=false

# Clean Slurm without prompting and ask independently about Kubernetes.
ansible-playbook playbooks/orchestrator.yml --tags cleanup \
  -e cleanup_slurm=true
```

An omitted value is intentionally interactive. Non-interactive automation must
set both extra variables or use `SKIP_APPROVAL=true`. `SKIP_APPROVAL=true`
selects any omitted Slurm or Kubernetes cleanup for non-interactive execution:

```bash
SKIP_APPROVAL=true ansible-playbook playbooks/orchestrator.yml --tags cleanup
```

Confirmation is skipped automatically when `DRY_RUN=true`, since nothing is modified.

Explicit component runs through `cleanup_orchestrator.yml` retain one
all-or-nothing confirmation when a selected component requires it.
Credential-only cleanup does not require an additional confirmation because
the explicit `cleanup_credentials` tag is the user's request to remove it.

## Dry run mode

```bash
DRY_RUN=true ansible-playbook playbooks/cleanup/cleanup_orchestrator.yml --tags slurm
```

Runs every component in Ansible check mode, so nothing is modified: services are not
stopped, containers are not removed, files are not deleted, and shares are not unmounted.
Tasks are still reported as `changed` to show what *would* happen — that report is the
point of the dry run. Post-cleanup state assertions are deferred until real execution,
because check mode intentionally leaves the current services and containers in place.

Applies to all components, including those reached indirectly (for example
`storage_mounts` when triggered by `slurm`).

## Failure handling

Already-absent services, containers, mounts, and files are treated as a
successful idempotent cleanup. Permission errors, malformed configuration,
failed removals, and unreachable shared data requested for deletion are real
failures.

The runner attempts every selected component and records a result for each.
Afterward it prints passed and failed component counts with actionable errors.
If any component failed, the playbook exits non-zero only after the summary has
been displayed.

OpenCHAMI cleanup explicitly stops the aggregate target and every generated
service unit, removes each deployed OpenCHAMI container, and verifies both
conditions before reporting success. It also removes the configured work and
log directories using the canonical `workdir` and `log_dir` component fields.

## Local disk cleanup (Kafka and etcd)

When `storage_config.yml` declares `local_storage` entries with `purpose: kafka`
or `purpose: etcd`, the K8s cleanup includes local disk teardown gated by the
`delete_sinks_volume` extra variable.

| `delete_sinks_volume` | Kafka worker disks | Etcd control-plane disks |
|---|---|---|
| `false` (default) | Preserved. A notice lists the options. | Preserved. A notice lists the options. |
| `true` | Wiped: StorageClass, TopoLVM, node labels removed via kubectl; LVM volume groups, logical volumes, and PVs destroyed on every Kafka worker. | Wiped: LVM volume groups, logical volumes, and PVs destroyed on every control-plane node. **This kills the Kubernetes control plane.** |

Ordering within a single cleanup run:

1. Kafka K8s resources (StorageClass, labels, TopoLVM) — needs the API server.
2. Kafka disk wipe on workers — SSH only.
3. **Etcd disk wipe on control-plane nodes** — SSH only; the cluster goes down.
4. NFS shared data removal, unmount, fstab cleanup — OIM-local, no API needed.

Etcd teardown runs last in the local storage sequence because every earlier step
(Kafka PVC query, StorageClass deletion, Helm uninstall) depends on the API
server, which depends on etcd.

```bash
# Full wipe including Kafka and etcd local disks:
ansible-playbook playbooks/orchestrator.yml --tags cleanup \
  -e delete_sinks_volume=true

# Dry run to preview what would be wiped:
DRY_RUN=true ansible-playbook playbooks/orchestrator.yml --tags cleanup \
  -e delete_sinks_volume=true
```

**Warning:** `delete_sinks_volume=true` is destructive and irreversible. Etcd
data, Kafka topic data, and all LVM structures on the dedicated disks are
permanently destroyed. The Kubernetes cluster will not be functional after this
operation. Nodes must be reprovisioned to restore service.

## Configuration

Component behaviour is defined in two places:

- `roles/cleanup/config/default_cleanup.yml` — which components exist, their priority,
  whether they are enabled, and the paths they remove.
- `roles/cleanup/components/<component>/vars/component_spec.yml` — per-component
  behaviour such as directories to preserve.

## Troubleshooting

**"storage_config.yml not found"** — ensure `storage_config.yml` exists under
`$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/`.

**"cannot safely resolve ... storage_name"** — ensure the storage name in
`omnia_config.yml` matches exactly one complete `mounts` entry in
`storage_config.yml`.

**"No components selected for cleanup"** — the supplied tag does not match any component.
Check the tag against the table above; component tags only work with
`cleanup_orchestrator.yml`.

**Tags appear to run but nothing happens** — confirm you are using the right entry point.
Component tags passed to `orchestrator.yml` are rejected by tag validation.

**Permission errors** — cleanup removes system paths and manages systemd units; run as
root or with sudo.
