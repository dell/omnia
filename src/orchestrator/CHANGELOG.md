# Changelog

All notable changes to the `omnia.orchestrator` collection will be documented in this file.

## [Unreleased]

### Changed
- Provisioned RHEL-family nodes boot with SELinux enabled in Permissive mode
  (`selinux=1 enforcing=0`) instead of `selinux=0 apparmor=0`. The defaults
  live in `boot_svc_params_security`; Ubuntu gets `apparmor=1 security=apparmor`
  instead. `boot_kernel_params` still overrides them (for example
  `enforcing=1` or `selinux=0`) (#1707).
- Slurm, login, login-compiler and Kubernetes cloud-init no longer run
  `setenforce 0` or rewrite `/etc/selinux/config` to permissive (#1707).
  This is safe only while nodes boot Permissive.
- Kubernetes core images run pinned by tag and digest from the catalog
  (`name:tag@sha256:...`). `orchestrator_setup` builds `catalog_image_refs`
  from the catalog and fails on a malformed image digest. kube-vip uses it
  directly. kube-apiserver, kube-controller-manager, kube-scheduler, etcd and
  CoreDNS are pinned with kubeadm `--patches` from `/etc/omnia/kubeadm-patches`
  on control plane init and join, and kube-proxy with `kubectl set image` on
  the first control plane. The tags still come from kubeadm, so versions do
  not change, and an image without a catalog digest keeps its tag.
- Kubernetes add-on images are pinned by tag and digest from the catalog: the
  new `pin_manifest_images` module rewrites the Calico and MetalLB manifests
  and the NFS copy of the PowerScale CSI values (the user's file is not
  changed), the nfs-subdir-external-provisioner chart gets
  `image.tag=<tag>@<digest>` for its own default image, and snapshot-controller
  is set to its pinned reference. Images without a catalog digest keep their tag.
  `pin_manifest_images` can add `imagePullPolicy: IfNotPresent` after a pinned
  image whose container has none (never overwriting an existing value); it is
  used for MetalLB, and the pinned nfs-subdir chart image sets
  `image.pullPolicy=IfNotPresent` explicitly.
- `additional_images_collector` adds `pinned_ref` (`package:tag@digest`); the
  node pre-pull still pulls by tag, then pulls the pinned reference to verify
  the digest. Failures stay non-fatal.
- `container_image.list` carries the HPL image as `name:tag@sha256:...` from the
  catalog. `download_container_image.sh` checks that Pulp serves that digest
  for the tag and then pulls by tag; on a mismatch the image is counted as
  failed and is not pulled. The SIF file name still uses the tag.
- omnia_auth and the OpenCHAMI images are pulled by tag and digest, then the
  local tag is pointed at the pinned image (the OpenCHAMI RPM quadlets are not
  changed). The omnia_auth quadlet `Image=` carries the tag and digest, and the
  redeploy check accepts both the tag and the digest image name, so existing
  deployments are not redeployed. haproxy is not pinned: upstream only
  publishes `latest`.

### Known limitations
- SELinux **Enforcing mode is not yet supported** for the Kubernetes and Slurm
  roles. Setting `boot_kernel_params: "enforcing=1"` is expected to cause
  denials for CRI-O/kubelet, munge/slurmd/MariaDB and sssd/oddjob. Stay in
  Permissive mode and review `ausearch -m avc` output before enabling it (#1707).
- `additional_images_collector` keeps pre-pulling catalog images by tag when
  an entry has both `tag` and `digest`, and carries the digest in the result;
  digest-only entries still pull by digest.

## [2.3.0] - 2026-09-05

### Fixed
- Removed the invalid generic cloud-init phone-home fragment; Metadata Service
  reserves that route for optional WireGuard bootstrap peer removal.
- Boot Service now uses the NoCloud datasource name `nocloud`.
- Disabled root filesystem resize for the live overlay image and made Slurm
  tracking mounts and controller-marker waits explicit and bounded.
- Inventory generation fails with `Recursive loop detected in template` — renamed template var from `kube_vip` to `inventory_kube_vip` to avoid self-reference when fact is not set.
- validate_preamble OIM tasks fail with undefined `pxe_mapping_file_path` — resolve from localhost hostvars and add defensive `when` guards.
- validate_preamble playbook uses `roles:` which doesn't resolve OIM hostvars — changed to `tasks:` with `include_role:` for proper variable resolution.
- Metadata-service configuration fails with `File not found: nodes_slurm.yaml` during K8s provisioning — `nodes_yaml` from `slurm_config/vars/main.yml` defaulted to slurm category; force-set for current category (#473).
- `generate_xname_in_mapping_file` module fails with `No module named 'pandas'` on OIM — replaced pandas with Python stdlib `csv` module (#473).
- Orchestrator fails with `symmetric_difference` NoneType error on `--tags provision` — `provision_preamble.yml` was missing the first-control-plane rename step that `validate_mapping_file.yml` performs during precheck (#472).
- K8s nodes receive random DHCP IPs instead of ADMIN_IPs from PXE mapping file when both K8s and Slurm catalogs are provisioned — `delete_smd_endpoints.yml` used `--all` which wiped previously-registered categories (#463).
- Stale phone-home detection: verify node boot time is after PXE start epoch to reject nodes that have been up for days (#461).
- `failed_nodes.json` wrong count due to `set_fact` + `delegate_to` race condition when multiple BMC hosts fail PXE boot simultaneously (#460).
- Orchestrator inventory includes `kube_vip_group` even for slurm-only clusters (#459).
- Provision report shows wrong `missing_nodes` by comparing GROUP_NAMEs against xnames (#458).
- Missing `configs_vars.yaml` pre-check causes unclear error during provision (#450).
- OS-versioned FG names (e.g. `slurm_control_node_rhel_10_0_x86_64`) fail metadata-service template lookup — normalize template path.
- Galaxy collection documentation URL now points to Read the Docs latest (https://omnia.readthedocs.io/en/latest/index.html) instead of GitHub source tree
- README restructured to the common domain layout (same sections in the same order across all domains); Architecture lists every role, module, and plugin; commands and links validated.
- Removed unreleased 3.0.0 changelog entry to avoid version history confusion (DOC-RC1-018)

### Added
- **IPoIB IPv6 dual-stack support** (ER-ORCH-005): InfiniBand interfaces can
  now be configured with both IPv4 and IPv6 addresses. Three modes are
  supported: dual-stack, IPv4-only (legacy), and IPv6-only.
  - PXE mapping CSV extended to 12 columns: `IB_IPV4` (renamed from `IB_IP`)
    and `IB_IPV6` (new). Legacy 11-column CSVs with `IB_IP` are accepted
    without migration.
  - `network_spec.yml` gains `ipv6_subnet` and `ipv6_netmask_bits` under
    `ib_network`. Legacy `subnet` / `netmask_bits` field names are accepted.
  - Cloud-init `configure-ib-network.sh` configures dual-stack via
    NetworkManager (`nmcli`) or `iproute2` fallback. IPv6 privacy extensions
    are disabled for deterministic IPoIB addressing.
  - Validation: IPv6 address format, uniqueness, and subnet consistency checks.
  - New documentation: [IPoIB IPv6 Configuration Guide](docs/ipv6-infiniband-configuration.md),
    [IPv6 Upgrade Guide](docs/ipv6-upgrade-guide.md), and troubleshooting
    entries for DEGRADED_IPV6, DAD failures, and device selection errors.
- Supported hardware: Mellanox ConnectX-6 (HDR) and ConnectX-7 (NDR)
  InfiniBand adapters. Ethernet-only adapters (ConnectX-6 Dx) are automatically
  filtered.
- Added ownership-aware Metadata Service reconciliation and persistent
  per-node metadata application status in `orchestrator_status.yml`.
- Added persistent Service Tag-to-XNAME identity resolution through native SMD
  Hardware Inventory and a CA-verified `openchami_reconcile` Ansible module.
- Custom inventory (`-i`) support for `pxeboot.yml` playbook for build_stream retry/resume (#432).
- Boot freshness check via `/proc/uptime` in phone-home verification.
- Race-free PXE failure collection using localhost loop over BMC hostvars.

### Changed
- Metadata Service InstanceInfo, Group, and ClusterDefaults resources are now
  updated in place with CA verification; stale Omnia-owned groups are removed
  only when they have no SMD members.
- Provisioning-password hashes now use a stable project-and-cluster salt so
  unchanged cloud-init stays idempotent; plaintext is supplied to OpenSSL over
  standard input rather than a process argument.
- Provision, validation, and PXE workflows consume only SMD-resolved
  identities; the PXE mapping does not contain XNAME values.
- Added focused lowercase architecture, hardware-identity, troubleshooting,
  contract, and container documentation aligned with the other Omnia domains.
- Galaxy version set to 2.3.0.
- Node-registration timing and verification use the
  `enable_node_registration`, `node_registration_pause_minutes`,
  `node_registration_retries`, and `node_registration_delay` controls.
- Node completion is verified directly through SSH, boot freshness, and
  cloud-init status.
