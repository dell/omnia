# Orchestrator -- Input Contract

**Domain**: `orchestrator` | **Collection**: `omnia.orchestrator` | **Last updated**: October 5, 2026

This document defines all input files consumed by the `orchestrator` domain.

---

## 1. orchestrator_config.yml

**Purpose**: Per-domain input configuration for orchestrator.

**Location**: `$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/orchestrator_config.yml`

When `ORCHESTRATOR_DATA_PATH` is unset, it resolves to
`$OMNIA_DATA_PATH/orchestrator`.

**Owner**: User (manually configured)

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `pxe_mapping_file_path` | string | Yes (may be empty) | Current Orchestrator project input directory | Optional override for the PXE mapping CSV path |
| `image_build_manager_output_path` | string | No | `$IMAGE_BUILD_MANAGER_DATA_PATH/output/$OMNIA_PROJECT_NAME/build_status.yml` | Path to `build_status.yml` |
| `language` | string | Yes | `"en_US.UTF-8"` | Supported locale for provisioned nodes |
| `default_lease_time` | string or int | Yes | `86400` | Positive DHCP lease time in seconds |
| `dns_enabled` | bool | No | `true` | Enable CoreDNS configuration |
| `additional_cloud_init_config_file` | string | No | `""` | Extra cloud-init config path |
| `boot_kernel_params` | string | No | `""` | Additional kernel command-line parameters applied to every functional group. Appended after the security defaults (RHEL family: `selinux=1 enforcing=0`, SELinux Permissive; Ubuntu: `apparmor=1 security=apparmor`). The kernel uses the last occurrence, so `enforcing=1` or `selinux=0` here overrides them. Enforcing mode is not yet supported for the Kubernetes and Slurm roles |
| `catalog_file_path` | string | No | `$CATALOG_FILE_PATH`, then `$OMNIA_DATA_PATH/catalog/catalog_rhel.json` | Catalog JSON path override |
| `enable_pxe_boot` | bool | No | `true` | Enable iDRAC-based PXE boot for physical servers |
| `repo_manager_output_path` | string | No | `$REPO_MANAGER_DATA_PATH/output/$OMNIA_PROJECT_NAME/repo_status.yml` | Path to `repo_status.yml` from Repository Manager |
| `dcgm_enabled` | bool | No | `true` | Enable NVIDIA DCGM installation on supported GPU nodes |

### Catalog availability

The `catalog_file_path` field is optional, but its resolved file is required
for flows that derive OS metadata or catalog-backed feature enablement: full
execution, `precheck`, `credentials`, `prepare`, `deploy`, `provision`,
`execute`, and `validate-deployment`.

PowerScale CSI enablement is not derived from the catalog. It is controlled by
`service_k8s_cluster[].enable_powerscale_csi` in `omnia_config.yml`.

Input-only `validate`, PXE-only, and cleanup flows do not
consume the catalog contract and can run without the file. Standalone
credential collection requires it because Slurm and OpenLDAP feature flags
determine which credentials are mandatory.

Catalog-independent flows do not refresh `orchestrator_state.yml`; they retain
the feature flags derived by the latest catalog-backed lifecycle phase.

---

## 2. pxe_mapping_file.csv (External Contract from Discovery)

**Purpose**: Primary data contract between Discovery and Orchestrator domains.

**Location**: `$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/pxe_mapping_file.csv`

**Producer**: `discovery` domain (output: `bmc_pxe_mapping_file.csv`)

**Consumer**: `orchestrator_functional_groups` role, `orchestrator_validations` role

| Column | Type | Required | Description |
|--------|------|----------|-------------|
| `FUNCTIONAL_GROUP_NAME` | string | Yes | Node role (for example, `slurm_node_rhel_10_0_aarch64`) |
| `GROUP_NAME` | string | Yes | Scalable Unit / logical group |
| `SERVICE_TAG` | string | Yes | Unique physical-server identity persisted against its permanent XNAME in SMD Hardware Inventory |
| `PARENT_SERVICE_TAG` | string | No | Parent service tag used by associated-node workflows; Discovery populates it for Slurm compute nodes when a service worker is available |
| `HOSTNAME` | string | Yes | Assigned hostname; when `dns_enabled` is `true` (default), must match either nid format (nid followed by digits, e.g., nid1, nid001, nid1000) or be a valid custom hostname (lowercase letters, numbers, hyphens; must start/end with letter or number). See `docs/custom-hostnames.md` for details on custom hostname support. |
| `ADMIN_MAC` | string | Yes | Unique admin NIC MAC address |
| `ADMIN_IP` | string | Yes | Admin network IP |
| `BMC_MAC` | string | Yes | Unique BMC/iDRAC MAC address used for existing-node identity evidence and discovery |
| `BMC_IP` | string | Yes | Unique BMC/iDRAC IP address |
| `IB_NIC_NAME` | string | No | InfiniBand NIC FQDD |
| `IB_IP` | string | No | InfiniBand IP |

The header must contain these exact 11 uppercase column names in the order
shown, including `IB_NIC_NAME` and `IB_IP`. Optional values remain present as
empty CSV cells. `PARENT_SERVICE_TAG`, `IB_NIC_NAME`, and `IB_IP` values are
optional. `SERVICE_TAG`, `ADMIN_MAC`, `ADMIN_IP`, `BMC_MAC`, and `BMC_IP` must
be populated and unique. Users do not supply XNAME; Omnia resolves the
permanent Service Tag-to-XNAME mapping from SMD Hardware Inventory. User-owned
and Discovery-generated mappings are accepted; Discovery may place a
`service_kube_node` and its Slurm nodes in the same `GROUP_NAME`.

---

## 3. network_spec.yml

**Purpose**: Full network specification for DHCP/PXE/DNS configuration.

**Location**: `$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/network_spec.yml`

**Owner**: User (manually configured)

**Key Fields**:

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `Networks.admin_network.primary_oim_admin_ip` | string | Yes | OIM admin IP |
| `Networks.admin_network.primary_oim_bmc_ip` | string | Yes | OIM BMC/iDRAC IP added to generated BMC group data for iDRAC telemetry; use an empty value to exclude the OIM |
| `Networks.admin_network.oim_nic_name` | string | Yes | OIM NIC name |
| `Networks.admin_network.subnet` | string | Yes | Admin network address |
| `Networks.admin_network.netmask_bits` | string | Yes | Netmask bits |
| `Networks.admin_network.dynamic_range` | string | Yes | DHCP dynamic range (e.g., `10.5.0.100-10.5.0.200`) |
| `Networks.admin_network.router` | string | Yes | Default gateway |
| `Networks.admin_network.dns` | list | No | DNS forwarders |
| `Networks.admin_network.ntp_servers` | list | No | NTP server or pool entries |
| `Networks.admin_network.additional_subnets` | list | No | Subnets served through DHCP relay for multi-RAC or multi-subnet PXE |
| `Networks.admin_network.additional_subnets[].subnet` | string | Yes, per entry | Additional network address |
| `Networks.admin_network.additional_subnets[].netmask_bits` | string | Yes, per entry | Additional network CIDR prefix length |
| `Networks.admin_network.additional_subnets[].router` | string | Yes, per entry | Gateway supplied as DHCP option 3 |
| `Networks.admin_network.additional_subnets[].dynamic_range` | string | Yes, per entry | DHCP pool contained by the additional subnet |
| `Networks.ib_network.subnet` | string | Yes, when configured | InfiniBand network address |
| `Networks.ib_network.netmask_bits` | string | Yes, when configured | InfiniBand CIDR prefix length |
| `Networks.ib_network.dns` | list | No | InfiniBand DNS server addresses |
| `Networks.<name>.subnet` | string | No | Optional address-space network for the MetalLB external pools, under any name that starts with a lowercase letter, holds lowercase letters, digits and `_` and does not end with `_` (for example `pod_external`); `admin_network` and `ib_network` are reserved. Ignored and not validated unless a pool names it |
| `Networks.<name>.netmask_bits` | string | No | CIDR prefix length of that network |

---

## 4. build_status.yml (Upstream Dependency)

**Purpose**: Output from `image_build_manager` domain consumed as input by orchestrator.

**Location**: `<IMAGE_BUILD_MANAGER_DATA_PATH>/output/<project>/build_status.yml`.
`IMAGE_BUILD_MANAGER_DATA_PATH` defaults to
`<OMNIA_DATA_PATH>/image_build_manager` (or use the custom path configured by
`image_build_manager_output_path` in `orchestrator_config.yml`).

**Producer**: `image_build_manager` domain

**Consumer**: `configure_s3_access.yml` (Step 4a)

**Reference sample**:
`src/orchestrator/samples/image_build_manager_output/build_status.yml`.
Image Build Manager's generated file remains authoritative.

For every functional group, Orchestrator uses the `kernel`, `initrd`, and
`image` paths in this file as one atomic boot-artifact set. There is no
separate kernel-version override in `orchestrator_config.yml`. To upgrade a
kernel, rebuild the affected functional-group image with Image Build Manager
so that it publishes the new paths to `build_status.yml`, then rerun the
Orchestrator provision flow.

### Structure

```yaml
overall_status: "success"
image_build_type: "image-thrillhouse"

s3_configurations:
  endpoint_url: "http://10.20.0.1:9000"
  bucket: "boot-images"

functional_group_images:
  - x86_64:
    - functional_group: "slurm_control_node_rhel_10_0_x86_64"
      kernel: "boot-images/slurm_control_node_rhel_10_0_x86_64/example-imgth/vmlinuz-<kernel-version>"
      initrd: "boot-images/slurm_control_node_rhel_10_0_x86_64/example-imgth/initramfs-<kernel-version>.img"
      image: "boot-images/slurm_control_node_rhel_10_0_x86_64/example-imgth/<rootfs-filename>"
```

### Validation Rules

| Rule | Error Behavior |
|------|---------------|
| File must exist | Fail with "image_build_manager output not found" |
| `overall_status` must be `"success"` | Fail with "Fix image builds before running orchestrator" |
| `image_build_type` identifies the producing engine; accepted values are `image-thrillhouse`, `oci-image-ingest` (defined in `orchestrator_validations/vars/main.yml`) | Fail listing the accepted values |
| `s3_configurations.endpoint_url` must be defined | Fail with assertion error |
| Every functional group must define kernel, initrd, and image paths | Fail before provisioning |
| Every rendered artifact URL must answer HTTP `HEAD` with status 200 | Report URL, status, and request error |

### Facts Set from build_status.yml

| Fact | Source | Description |
|------|--------|-------------|
| `s3_configurations.endpoint_url` | `s3_configurations.endpoint_url` | S3 endpoint URL for Boot Service configuration |
| `s3_configurations.bucket` | `s3_configurations.bucket` | S3 bucket name (default: `boot-images`) |
| `build_status` | Full `_build_status` dict | Complete build status for image validation |

During OpenCHAMI precheck and provisioning, Orchestrator validates every
functional group's `kernel`, `initrd`, and `image` entry. It sends an HTTP
`HEAD` request from the OIM to the same endpoint-relative URL rendered into
Boot Service configuration. This behavior is identical for manifests produced
by `image-thrillhouse` and `oci-image-ingest`; inaccessible or missing artifacts
fail before provisioning begins.

---

## 5. repo_status.yml (Upstream Dependency from repo_manager)

**Purpose**: Repository URLs and Pulp certificate paths generated by `repo_manager`.

**Location**: `$REPO_MANAGER_DATA_PATH/output/$OMNIA_PROJECT_NAME/repo_status.yml`;
`REPO_MANAGER_DATA_PATH` defaults to `$OMNIA_DATA_PATH/repo_manager`
(or custom path via `repo_manager_output_path` in `orchestrator_config.yml`)

**Producer**: `repo_manager` domain (`generate_local_repo_access` module)

**Consumer**: `orchestrator_setup` (loads as Step 7), then consumed by
`k8s_config`, `slurm_config`, and `provision_common` Boot/Metadata Service
templates

**Reference sample**:
`src/orchestrator/samples/repo_manager_output/repo_status.yml`.
Repo Manager's generated file remains authoritative.

### Structure

```yaml
overall_status: "success"
cluster_os_type: "rhel"
repo_config: "partial"

repo_manager:
  port: 2225
  certificates:
    server_crt: "<OMNIA_DATA_PATH>/repo_manager/pulp_config/settings/certs/pulp_webserver.crt"
    server_key: "<OMNIA_DATA_PATH>/repo_manager/pulp_config/settings/certs/pulp_webserver.key"
    certs_dir: "<OMNIA_DATA_PATH>/repo_manager/pulp_config/settings/certs"

repositories:
  "10.0":
    x86_64:
      baseos:
        url: "https://<admin_ip>:2225/pulp/content/.../rpms/baseos/"
      appstream:
        url: "https://<admin_ip>:2225/pulp/content/.../rpms/appstream/"
    aarch64:
      baseos: {}

registries:
  user_registry1:
    port: 443
    tls:
      capath: "/etc/omnia/certs/.../ca.crt"
      insecure: false

file_repos:
  "10.0":
    x86_64:
      git:
        helm_charts: "https://<admin_ip>:2225/pulp/content/.../rhel/10.0/git/helm-charts/"
      tarball:
        helm_v3_20_1_amd64: "https://<admin_ip>:2225/pulp/content/.../rhel/10.0/tarball/helm-v3.20.1-amd64/"
      manifest:
        calico_v3_31_4: "https://<admin_ip>:2225/pulp/content/.../rhel/10.0/manifest/calico-v3.31.4/"
      pip_module:
        kubernetes_33_1_0: "https://<admin_ip>:2225/pypi/.../rhel/10.0/pip_module/kubernetes==33.1.0/"
    aarch64: {}

base_urls:
  "10.0":
    x86_64:
      git: "https://<admin_ip>:2225/pulp/content/.../rhel/10.0/git/"
      tarball: "https://<admin_ip>:2225/pulp/content/.../rhel/10.0/tarball/"
      manifest: "https://<admin_ip>:2225/pulp/content/.../rhel/10.0/manifest/"
      pip_module: "https://<admin_ip>:2225/pypi/.../rhel/10.0/pip_module/"
    aarch64: {}
```

### Validation Rules

For flows that consume repository content (the default/full lifecycle,
`precheck`, `provision`, `execute`, and `pxeboot`), Orchestrator
requires the file to exist, requires `overall_status: success`, validates its
core mapping and certificate fields, and verifies that the public certificate
exists. `prepare` and `deploy` can reconcile the OIM services without this
file. Cleanup, credential-only, input-validation, and deployment-health flows also remain runnable without `repo_status.yml`.

### Facts Set from repo_status.yml

| Fact | Source | Consumer |
|------|--------|----------|
| `cluster_os_type` | `cluster_os_type` | `k8s_config`, `slurm_config`, cloud-init templates |
| `pulp_port` | `repo_manager.port` | All Pulp URL references (replaces hardcoded `2225`) |
| `pulp_cert_path` | `repo_manager.certificates.server_crt` | `k8s_config`, `slurm_config` (cert copy to nodes) |
| `repositories` | `repositories.<version>.<arch>.<repo>.url` | RPM repo URLs keyed by OS version and arch |
| `registries` | `registries` | Container registry mirror configuration |
| `file_repos` | `file_repos.<version>.<arch>.<type>.<name>` | Version-qualified Git, tarball, manifest, and pip artifact URLs |
| `base_urls` | `base_urls.<version>.<arch>.<type>` | Version-qualified type-level URL selected using the catalog OS version |

Repo Manager does not publish the removed flat `offline_*_path` or
`*_base_url` aliases. For Kubernetes, Orchestrator derives the OS type, exact
minor version, and architecture from the `baseos` group referenced by the
catalog's `service_kube_*` functional layers. It selects that exact
version/architecture from `base_urls` and does not fall back to another
version.

---

## 6. orchestrator_credentials.yml

**Purpose**: Vault-encrypted credentials for provisioning and services.

**Location**: `$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/orchestrator_credentials.yml`

**Owner**: `orchestrator_credentials` role (auto-generated on first run via interactive prompts)

**Vault Key**: `$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/.orchestrator_credentials_key`

A full Orchestrator cleanup removes both the encrypted credential file and its
vault key by default. Pass `-e cleanup_credentials=false` with the `cleanup`
tag to preserve them. The `cleanup_credentials` tag remains available for
credential-only cleanup.

| Field | Type | When Required | Description |
|-------|------|---------------|-------------|
| `provision_password` | string | Always | Root password for provisioned nodes |
| `bmc_username` | string | Always | BMC/iDRAC username |
| `bmc_password` | string | Always | BMC/iDRAC password |
| `slurm_db_password` | string | Slurm enabled | Slurm database password |
| `openldap_db_username` | string | OpenLDAP enabled | OpenLDAP admin username |
| `openldap_db_password` | string | OpenLDAP enabled | OpenLDAP admin password |
| `csi_username` | string | `enable_powerscale_csi: true` | PowerScale API username used by the CSI driver |
| `csi_password` | string | `enable_powerscale_csi: true` | PowerScale API password used by the CSI driver |

---

## 7. Other project inputs

These files are read from the same Orchestrator project input directory:
`$ORCHESTRATOR_DATA_PATH/input/$OMNIA_PROJECT_NAME/`.

| File | Description |
|------|-------------|
| `omnia_config.yml` | K8s/Slurm cluster definitions |
| `storage_config.yml` | Storage mount configuration |
| `security_config.yml` | Security settings |
| `network_spec.yml` | Administrative and InfiniBand network definitions |
| `set_pxe_boot_config.yml` | PXE boot retry and post-boot verification settings |

`storage_config.yml` is conditionally required. When `omnia_config.yml`
contains a non-empty `nfs_storage_name` or `vast_storage_name` in a Slurm or
service Kubernetes cluster definition, the file must exist and define a mount
with every referenced name. When no storage name is referenced, the file may
be absent. If present, it is always schema validated. Network reachability of
referenced NFS servers is checked later during precheck.

The standard optional Slurm VAST mount uses the existing `vast_storage` name.
It is included only when the active `slurm_cluster` entry has a non-empty
`vast_storage_name` referencing it; no additional storage role field is
required.

### PowerScale CSI selection

PowerScale CSI is an explicit option on the Kubernetes cluster selected for
deployment:

```yaml
service_k8s_cluster:
  - cluster_name: service_cluster
    deployment: true
    enable_powerscale_csi: true
    csi_powerscale_driver_secret_file_path: "/path/to/secret.yaml"
    csi_powerscale_driver_values_file_path: "/path/to/values.yaml"
```

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `enable_powerscale_csi` | bool | No | `false` | Enable dependency staging and PowerScale CSI deployment for the active Kubernetes cluster |
| `csi_powerscale_driver_secret_file_path` | string | When CSI is enabled | — | Absolute path to the PowerScale CSI `secret.yaml` |
| `csi_powerscale_driver_values_file_path` | string | When CSI is enabled | — | Absolute path to the PowerScale CSI `values.yaml` |

When the flag is omitted or `false`, Orchestrator does not request PowerScale
CSI credentials, stage CSI dependencies, add the CSI deployment script to
cloud-init, or execute that script. When it is `true`, both input files and the
CSI credentials are mandatory. Orchestrator resolves the versioned
`csi-powerscale`, `helm-charts`, and `external-snapshotter` artifacts from
`repo_status.yml` rather than using a catalog group as the runtime feature
switch.

### Kubernetes external address pools

The MetalLB external pools are a list of named pools on the deployed `service_k8s_cluster` entry:

```yaml
service_k8s_cluster:
  - cluster_name: service_cluster
    deployment: true
    pod_external_ip_ranges:
      - name: "pod_external"
        auto_assign: true
        addresses:
          - "10.50.10.1-10.50.10.34"
```

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `pod_external_ip_ranges[].name` | string | Yes | — | The network of `network_spec.yml` the addresses come from: `admin_network`, `pod_external` or a network of your own name. A name that is not declared there, or `ib_network`, fails input validation; one pool per network. The `IPAddressPool` is created with each `_` written as `-` (`admin-network`), which is the name a service uses in `metallb.io/address-pool` |
| `pod_external_ip_ranges[].auto_assign` | bool | No | `true` for the first pool, `false` for the others | Rendered as `autoAssign` of the `IPAddressPool` |
| `pod_external_ip_ranges[].addresses` | list | Yes | — | Non-empty list of IPv4 ranges (`a-b`) or CIDRs |

One `IPAddressPool` is rendered per pool and every pool is listed in the `L2Advertisement` (flat) or the
`BGPAdvertisement` (multi-subnet). Every address of a pool must lie inside the network the pool is named after: the
primary admin subnet or an additional subnet for `admin_network`, or the address space declared under that name in
`network_spec.yml`. A pool whose name is not a declared network fails input validation, and so does an address
outside that network. Addresses must not overlap each other, a mapped node, a DHCP range, the virtual IP, the pod
network or the service network, and in flat mode must lie inside the control-plane subnet. `pod_external_ip_ranges`
is mandatory. A declared address-space network that no pool is named after is ignored.

### Kubernetes HA selection

Kubernetes HA fields live on the one `service_k8s_cluster` entry whose
`deployment` value is `true`:

```yaml
service_k8s_cluster:
  - cluster_name: service_cluster
    deployment: true
    enable_k8s_ha: true
    virtual_ip_address: "172.16.107.1"
```

When the PXE mapping selects a Kubernetes functional group, the deployed entry
must set a boolean `enable_k8s_ha` and a valid IPv4 `virtual_ip_address`. The
VIP is validated (control-plane subnet, no collision with mapped nodes, DHCP
ranges, OIM addresses, or the external pool addresses) even when HA is disabled,
because kube-vip and the node metadata always use it. Projects that select no
Kubernetes group do not need these keys. Runtime consumers select by
`deployment: true`, not list position.

The API endpoint mode is derived from node placement in the PXE mapping; it is
not a setting. The rules above apply when all Kubernetes nodes sit in one admin
subnet, where kube-vip serves the endpoint. When the Kubernetes nodes span more
than one admin subnet no floating VIP exists: `enable_k8s_ha` and
`virtual_ip_address` are not required and are ignored, and every Kubernetes
node reaches the API server through a node-local HAProxy at `127.0.0.1:16443`.
Validation still requires a control-plane node and that every Kubernetes node
address belongs to a declared admin subnet.

---

## 8. Dependency Summary

```
                    ┌─────────────────────────┐
                    │  orchestrator_credentials│
                    │  (vault prompt/encrypt)  │
                    └────────┬────────────────┘
                             │ produces
                             ▼
                    ┌─────────────────────────┐
                    │ orchestrator_credentials │
                    │        .yml              │
                    └────────┬────────────────┘
                             │
  ┌──────────────┐           │           ┌──────────────────┐
  │ orchestrator │           │           │ build_status.yml │
  │  _config.yml │───────────┼──────────▶│ (from img_bld)   │
  └──────────────┘           │           └──────────────────┘
                             │
  ┌──────────────┐           │           ┌──────────────────┐
  │pxe_mapping   │           │           │ network_spec.yml │
  │  _file.csv   │───────────┼──────────▶│                  │
  └──────────────┘           │           └──────────────────┘
                             │
  ┌──────────────┐           │           ┌──────────────────┐
  │ repo_status  │           │           │ repo_manager     │
  │  .yml        │◀──────────┼───────────│ (Pulp URLs/certs)│
  └──────────────┘           │           └──────────────────┘
                             │
                    ┌────────▼────────────────┐
                    │    orchestrator.yml      │
                    └─────────────────────────┘
```
