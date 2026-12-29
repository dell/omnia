# Utils Domain -- Input Contract

**Domain**: `utils` | **Collection**: `omnia.utils`

Runtime inputs are staged under
`<OMNIA_DATA_PATH>/utils/input/<project>/`. `domain-init.sh` copies the flat
source templates from `src/utils/input/` into the active project directory.

PXE boot inputs are not part of this contract. PXE management is owned by the
orchestrator domain.

---

## 1. collect_pxe.yml

**Purpose**: Node inventory for cluster log collection.

**Source template**: `src/utils/input/collect_pxe.yml`

**Required by**: `collect` flow (`prepare` direct stage)

Each field is a list of admin-network IPv4 addresses. Empty lists are accepted;
the corresponding group is skipped.

Field keys follow `<role>_<arch>`. They may optionally embed an OS name and
version between the role and the architecture, matching the
`FUNCTIONAL_GROUP_NAME` convention produced by orchestrator's
`pxe_mapping_file.csv` (e.g. `slurm_node_rhel_10_0_aarch64` instead of
`slurm_node_aarch64`). Both forms are accepted, and OS/version variants of the
same role+arch are aggregated together — this is pattern-matched, not a fixed
string list, so new OS names/versions do not require a Utils code change.

| Role | Type | Consumed as |
|------|------|-------------|
| `service_kube_control_plane_first` | list[string] | Primary Kubernetes control-plane host (merged with `service_kube_control_plane`) |
| `service_kube_control_plane` | list[string] | Kubernetes control-plane hosts |
| `service_kube_node` | list[string] | Kubernetes worker hosts |
| `slurm_control_node` | list[string] | Slurm controller hosts |
| `slurm_node` | list[string] | Slurm compute hosts (x86_64 and aarch64) |
| `login_node` | list[string] | Login hosts |
| `login_compiler_node` | list[string] | Login compiler hosts (x86_64 and aarch64) |

Each role above is suffixed with `_x86_64` or `_aarch64` (optionally with an
OS/version segment in between). The Slurm node, login compiler node, and
primary/non-primary Kubernetes control-plane lists are each merged into one
dynamic inventory group (`slurm_nodes`, `login_compiler_nodes`, and
`k8s_masters` respectively). The collector connects over SSH using the
current Ansible/SSH context.

---

## 2. install_os_config.yml

**Purpose**: Mode-dependent configuration for custom ISO generation and OS
deployment through iDRAC.

**Source template**: `src/utils/input/install_os_config.yml`

**Required by**: `install_os` except direct `credentials`-only mode

### ISO and Kickstart Fields

| Field | Type | Shipped value | Requirement / behavior |
|-------|------|---------------|------------------------|
| `source_iso_path` | string | `""` | Required for build, generate_ks, and untagged direct flow |
| `source_iso_checksum` | string | `""` | Optional SHA256 verification |
| `custom_iso_path` | string | `""` | Required for build/deploy; must use `server:/path/file.iso` syntax |
| `kickstart_delivery_method` | string | `embedded` | `embedded` or `nfs` |
| `kickstart_file` | string | `""` | Optional user-provided Kickstart; built-in template is used when empty |
| `kickstart_template` | string | `rhel10` | Template name under `iso_creation/templates/` |

### Target and Network Fields

| Field | Type | Shipped value | Requirement / behavior |
|-------|------|---------------|------------------------|
| `target_bmc_ipv4` | string | `""` | Required for deploy. Deprecated alias: `target_bmc_ip` (accepted for one release) |
| `target_hostname` | string | `""` | Used by generated Kickstart |
| `target_admin_ipv4` | string | `""` | Required for deploy and used for SSH verification. Deprecated alias: `target_admin_ip` (accepted for one release) |
| `target_architecture` | string | `""` | `x86_64` or `aarch64`; inferred from ISO name, then defaults to x86_64 |
| `network_device` | string | `""` | Empty lets Kickstart select the active link |
| `netmask` | string | `255.255.255.0` | Static network mask |
| `gateway` | string | `""` | Optional gateway |
| `dns_server` | string | `""` | Optional DNS server |
| `ssh_public_key_path` | string | `""` | Defaults to `/root/.ssh/id_rsa.pub`; required for build/generate/deploy flows; used for post-install SSH verification |
| `install_disk` | string | `sda` | Target installation disk |
| `timezone` | string | `UTC` | Installed-system timezone |

### Execution Controls

| Field | Type | Shipped value | Description |
|-------|------|---------------|-------------|
| `rebuild_iso` | bool | `false` | Rebuild an existing custom ISO |
| `force_reinstall` | bool | `false` | Continue even if the target admin IP is already reachable |
| `ssh_verify_enabled` | bool | `true` | Verify the installed system over SSH |
| `ssh_verify_retries` | int | `60` | SSH verification attempts |
| `ssh_verify_delay` | int | `30` | Delay in seconds between attempts |

The config validator applies requirements from the active direct tag. The
public `install_os` tag imports the complete playbook.

---

## 3. install_os_credentials.yml

**Purpose**: BMC authentication and OS-root password used for iDRAC deployment
and Kickstart generation.

**Location**: Runtime `input/<project>/install_os_credentials.yml`

**Generated by**: `collect_install_os_credentials` through interactive prompts

**Vault key**: Runtime `input/<project>/.install_os_credentials_key`

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `bmc_username` | string | Yes | iDRAC user |
| `bmc_password` | string | Yes | iDRAC password |
| `os_root_password` | string | Yes | Root password for the installed OS (converted to a Kickstart-compatible hash). Used for manual access only; automated post-install verification uses SSH key-based authentication. |

The credential document is encrypted with Ansible Vault and both it and the key
use restrictive permissions. Plaintext credential content is not an input
contract.

---

## 4. backup_oim_logs_config.yml

**Purpose**: Optional domain selection and destination override for OIM log
backup.

**Source template**: `src/utils/input/backup_oim_logs_config.yml`

**Required by**: Never; absence uses all domains and the default destination

| Field | Type | Shipped value | Description |
|-------|------|---------------|-------------|
| `domains` | list[string] | All seven Omnia domains | Domain names whose `<OMNIA_DATA_PATH>/<domain>/log` directory is archived; an empty list falls back to all domains |
| `backup_path` | string | `""` | Local directory or raw NFS export; empty defers to environment/default resolution |

Supported shipped domain names are `repo_manager`, `image_build_manager`,
`orchestrator`, `discovery`, `telemetry`, `build_stream`, and `utils`.

Backup destination precedence:

1. CLI extra variable `backup_path`
2. Config-file `backup_path`
3. `OMNIA_BACKUP_PATH`
4. `<OMNIA_DATA_PATH>/utils/output/<project>/backup_oim_logs`

A raw NFS value uses `<server>:/<export>` syntax and is mounted locally before
backup or cleanup.

---

## 5. slurm_config_util_config.yml

**Purpose**: Optional path, storage, backup, and interaction overrides for the
Slurm configuration backup, cleanup, and rollback utilities.

**Source template**: `src/utils/input/slurm_config_util_config.yml`

**Required by**: The file itself is optional. Slurm utility flows still require
the referenced producer-owned artifacts; their paths may come from this file,
direct extra variables, or the current legacy runtime fallbacks.

| Field | Type | Default / behavior |
|-------|------|--------------------|
| `omnia_config_path` | string | Set to the producer-owned Orchestrator `omnia_config.yml`; empty retains the legacy Utils runtime fallback |
| `storage_config_path` | string | Set to the producer-owned Orchestrator `storage_config.yml`; empty retains the legacy Utils runtime fallback |
| `pxe_mapping_path` | string | Set to producer-generated `nodes_slurm.yaml` or `pxe_mapping_file.csv`; empty retains the legacy Utils runtime fallback, and `.csv` selects CSV parsing. CSV: `ADMIN_IPV4` is read by name (`ADMIN_IP` accepted for one release; both together fail); YAML: the `management` address, else the first IPv4 address; IPv6 values are ignored |
| `slurm_share_dir_name` | string | `slurm` |
| `slurm_backups_dir_name` | string | `slurm_backups` |
| `nfs_storage_name` | string | Empty uses the storage name selected by the Slurm cluster input |
| `slurm_backup_path` | string | Empty uses `OMNIA_BACKUP_PATH`, then the project output path |
| `backup_base_name` | string | `slurm_config` |
| `slurm_cleanup_confirm_token` | string | `YES` |
| `rollback_backup_list_limit` | integer | `20` |

The referenced `omnia_config.yml`, `storage_config.yml`, `nodes_slurm.yaml`,
and `pxe_mapping_file.csv` files are not Utils-owned input templates. Point the
fields above to the artifacts produced and maintained by Orchestrator or
OpenCHAMI; `omnia-cli edit utils` intentionally does not list them as Utils
inputs.

---

## 6. Environment Variables

Environment is normally installed by `src/main/omnia.sh` and sourced from
`/etc/profile.d/omnia-env.sh` before direct playbook execution.

| Variable | Required | Default / use |
|----------|----------|---------------|
| `OMNIA_DATA_PATH` | Recommended | Defaults to `/opt/omnia`; root of domain input/output/log paths |
| `OMNIA_PROJECT_NAME` | No | Defaults to `project_default` |
| `SYSTEM_ADMIN_NIC_IPV4` | Precheck | Must be assigned to a local OIM interface |
| `SYSTEM_HOSTNAME` | Precheck | Must match the OIM short hostname |
| `SYSTEM_DOMAIN_NAME` | Precheck | Compared with the OIM domain; mismatch is reported by validation |
| `OMNIA_VENV_PATH` | Direct execution | Shared Python environment created by main setup |
| `OMNIA_BACKUP_PATH` | No | OIM log-backup destination when no CLI/config override is set |

---

## 7. Direct Extra Variables

| Variable | Flow | Default | Description |
|----------|------|---------|-------------|
| `identifier` | collect | Inventory hostname | Identifier written into collection metadata |
| `log_retention_days` | cleanup_logs | `7` | Minimum age of collected archives selected for deletion |
| `cleanup_credentials` | cleanup_install_os | `true` | Set `false` only to preserve generated credentials |
| `backup_path` | backup/cleanup backup | See precedence above | Highest-precedence destination override |
