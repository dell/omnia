# Changelog

All notable changes to the `omnia.telemetry` collection will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- LDMS IPv6 support for the external aggregator-to-sampler connection on the
  admin network. A Slurm node in the cluster
  inventory may carry an optional `admin_ipv6` attribute (or an IPv6 literal as
  `ansible_host`). The new `select_ldms_node_addresses` module uses IPv6 for a
  node only when a service cluster node has an IPv6 pod CIDR and a probe pod
  (`images.support.curl`, no credentials) opens a TCP connection to
  `[admin_ipv6]:22` from the pod network; otherwise the admin IPv4 address is
  used. The selected literal address is written to
  `host_map.slurm-cluster.json` (never a host name, and never the InfiniBand
  address). The chosen family and the fallback reason per node are recorded in
  `telemetry_status.yml` under `ldms_node_addresses`. Inventories without
  `admin_ipv6` behave as before.
- New skip reasons for Slurm nodes in `deploy_skipped_nodes.ldms`:
  `ipv6_unreachable_from_pods`, `bindv6only_ipv4_rejected` and
  `invalid_address`.
- LDMS precheck reads `net.ipv6.bindv6only` on Slurm nodes that have an admin
  IPv6 address and warns when it is 1, because the `[::]` ldmsd listener then
  rejects IPv4.
- LDMS internal communication stays on IPv4: the aggregator and store Services,
  the store-to-aggregator and store-to-Kafka connections and the Vector-LDMS
  API listener are unchanged in every cluster. LDMS (Slurm telemetry) stays
  qualified on IPv4 per ER-TELE-001; the IPv6 selection above is used only when
  a node carries an admin IPv6 address and is not qualified yet.
- iDRAC telemetry IPv6 support. `bmc_group_data.csv` may carry an optional
  `BMC_IPV6` column (and `BMC_IPV4` as an alias of `BMC_IP`). For each BMC the
  IPv6 address is used first when a service cluster node has an IPv6 pod CIDR
  and a short-lived probe pod (`images.support.curl`, no credentials) reaches
  `https://[ipv6]/redfish/v1/`; otherwise the IPv4 address is used. The chosen
  family and the fallback reason are recorded in `idrac_telemetry_report.yml`.
  Files without `BMC_IPV6` behave as before.
- Each BMC keeps exactly one record in the iDRAC telemetry database: its IPv6
  address when IPv6 is selected, otherwise its IPv4 address. When the IPv6
  address answers the pod probe but fails authenticated validation from the
  worker node, the IPv4 address is validated and used instead (reason
  `ipv6_validation_failed`), so the BMC is still collected over one address.
- When a BMC's record moves to the other address family, the run output and
  `idrac_telemetry_report.yml` state that the record of the previous address
  was replaced and that the earlier record is not carried over
  (ER-TELE-001 FR-4.1).

### Changed
- `rpm_build/build_rpm.sh` now defaults to OVIS LDMS `4.5.4` (commit
  `02d03be1509a913f596abc0270d423ef4a8c46b5`, verified per version; `4.5.3`
  remains supported) and clones `https://github.com/ovis-hpc/ldms.git`. The
  `containers/ldms` Containerfile builds `v4.5.4` from the same repository.
  4.5.4 fixes ldmsd failing to listen (`ZAP_ERR_RESOURCE`) on hosts and pods
  booted with IPv6 disabled. The published `ubuntu-ldms` image tag in
  `telemetry_packages.yml` and `values.yaml.j2` is unchanged until an image
  built from this Containerfile is published; bump both together then.
- `bmc_group_data.csv` is parsed by header (new `parse_bmc_group_data` module)
  instead of by column position; unknown extra columns are ignored and an
  invalid address fails the run before any change, naming the line, column,
  value and check. `update_bmc_group_entry` accepts and
  preserves extra columns instead of failing on them, and no longer reads the
  CSV in verify mode.
- BMC addresses are validated before any Redfish call: IPv6 must be global
  (`2000::/3`) or unique-local (`fc00::/7`) with no zone ID, and IPv4 must not
  be loopback, unspecified, link-local, multicast or reserved. A hostname in the
  IPv4 column is still accepted. `validate_bmc_group_data` applies the same IPv4
  rule.
- `update_bmc_group_entry` finds a dual-stack row by either its IPv4 or its IPv6
  address, so adding or deleting a BMC by its IPv6 address never creates a
  second row or misses the existing one.
- IPv6 literals are bracketed in all Redfish URLs built by
  `update_bmc_group_entry`, `idrac_telemetry_filter` and
  `enable_telemetry_service`.
- iDRAC entries that are no longer in `bmc_group_data.csv` are now removed from
  the database after BMC validation and insertion instead of before. When a BMC
  switches address family, its previous address stays in the database until the
  new address has been inserted successfully, and is then removed in the same
  run. The iDRAC telemetry StatefulSet is now also restarted when records were
  only deleted, because the receiver reads the database only at start-up.
- `validate_bmc_group_data` accepts `BMC_IPV4`/`BMC_IPV6` and validates IPv4
  with `ipaddress` instead of a digits-only pattern.

### Security
- Removed hardcoded TLS verification bypasses from internal Victoria traffic:
  vlselect -> vlstorage (`storageNode.tlsInsecureSkipVerify`) now verifies
  against the internal Victoria CA, and the VMAgent single-node remote write
  no longer sets `insecureSkipVerify: true`.
- The Victoria server certificate now includes a SAN for every vmstorage,
  vlstorage and vlagent pod based on the replica counts in
  `telemetry_storage_config.yml` (previously fixed to pods 0-2 / pod 0). An
  existing certificate missing any required SAN (e.g. after scaling up) is
  regenerated; the CA is preserved.
- LDMS aggregator and store containers now run as non-root UID/GID 10001 with
  the full pod security baseline (runAsNonRoot, allowPrivilegeEscalation: false,
  capabilities.drop: [ALL], seccompProfile: RuntimeDefault). The ubuntu-ldms
  image (tag 1.3) runs as USER 10001:10001 with pre-owned munge state/log/run
  directories. A non-root init container copies auth secrets into an in-memory
  emptyDir with mode 0400 owned by UID 10001 (required by munged and OVIS auth).
- Pinned the OVIS source used by `rpm_build/build_rpm.sh` to the commit of
  tag `v4.5.3` (`196d2ceff628ccd122da99875a4448dfa9fb74dc`) instead of
  trusting the movable tag.
- Rebuilt the `dellhpcomniaaisolution/ubuntu-ldms` container image as tag `1.3`
  to run as non-root UID/GID 10001 (CWE-250). The image no longer runs as root;
  munge state/log/run directories are pre-owned by the ldms user.
- LDMS sampler metric sets now use `perm=0444` (world-readable) to allow the
  non-root aggregator to connect to samplers on compute nodes.
- Pinned every telemetry container image by digest
  (`<registry>/<repository>:<tag>@sha256:<digest>`) in `telemetry_packages.yml`
  and in all in-role fallback defaults, so a moved tag or a compromised registry
  cannot change the deployed image. Digests are the multi-arch manifest list /
  OCI index digests of the existing tags (no version changes).
- Image references are now parsed digest-safely everywhere `container_registry`
  is applied: VMCluster, VMAgent (and config-reloader), VLCluster, VLAgent,
  VictoriaMetrics operator Helm values, busybox init containers, Kafka broker,
  iDRAC, LDMS and Vector. The registry is rewritten and the digest preserved.
- Strimzi Helm install now always passes the operator and Kafka bridge
  tags and digests (`image.digest`, `topicOperator.image.digest`,
  `userOperator.image.digest`, `kafkaInit.image.digest`,
  `kafkaBridge.image.digest`). Previously, without `container_registry`, the
  chart default bridge tag (`1.1.0`) was used instead of the manifest's `1.2.0`.
- Removed hardcoded images: the LDMS aggregator/store image now comes from
  `images.ldms.sampler` (and honours `container_registry`), and the pod-cleanup
  CronJob template uses `images.support.kubectl` / `images.support.busybox`.
- The OME Vector, vmagent-vector and vlagent-vector deployments and the
  PowerScale csi-volume-exporter now honour `container_registry`.
- PowerScale: karavi-observability is installed with an extra values file
  generated from `images.powerscale.*` (csm-metrics-powerscale,
  authorization sidecar, otel-collector, nginx proxy and cert-manager
  controller/webhook/cainjector by digest). These override images set in the
  user-provided `csm_observability_values.yaml`.
- Input validation (L2) rejects any `images.<group>.<key>` in
  `telemetry_packages.yml` that is not digest-pinned or uses `:latest`.
- Rebuilt the `dellhpcomniaaisolution/ubuntu-ldms` container image as tag `1.2`
  with updated Python dependencies:
  - pip 26.1.1 -> 26.2.0 (CVE-2026-13346, CVE-2026-8643)
  - setuptools 80.10.2 -> 83.0.0 (CVE-2026-59890)
  - pip is uninstalled from the final runtime image after installing runtime
    dependencies. pip >= 26.2 ships `pip/_vendor/bom.cdx.json`, which made its
    vendored certifi 2026.6.17, urllib3 2.7.0, msgpack 1.1.2 and setuptools
    (pkg_resources) 70.3.0 visible to Docker Scout (GHSA-6q48-6c7w-9gw2,
    CVE-2026-97687, CVE-2026-97688, CVE-2026-97689, GHSA-6v7p-g79w-8964,
    CVE-2026-57585, CVE-2025-47273, CVE-2026-59890). The rebuilt image scans
    with 0 vulnerabilities.
- Rebuilt the OVIS-ldms RPM on Rocky Linux 10.2 with pip 26.2.0 and
  setuptools 83.0.0 in the build environment.
- Rebuilt the iDRAC telemetry images `dellhpcomniaaisolution/kafkapump`,
  `victoriapump` and `idrac_telemetry_receiver` as tag `1.4` from
  iDRAC-Telemetry-Reference-Tools built with Go 1.26.10 and upgraded
  `golang.org/x/crypto` (v0.58.0), `golang.org/x/net` (v0.61.0),
  `golang.org/x/text` (v0.43.0), `golang.org/x/sys` (v0.49.0) and
  `github.com/klauspost/compress` (v1.20.3), resolving all HIGH/MEDIUM/LOW
  CVEs reported for tag `1.3` (e.g. CVE-2026-111943, CVE-2026-56854,
  CVE-2026-78669, CVE-2026-56851, CVE-2026-63209).
- Upgraded the `docker.io/library/busybox` support image from `1.36` to `1.38`.
- Hardened `rpm_build/ldms/build_ldms.rockylinux10.bash` (OMN-SEC #1161,
  finding 1389918491, CWE-78/CWE-73):
  - The generated-file cleanup loop is now NUL-delimited (`find -print0`,
    `read -r -d ''`, `rm -rf --`), so filenames with spaces, backslashes,
    glob characters or a leading `-` are handled safely.
  - `/usr/include/dcgm_api_export.h` is only patched if it exists and does not
    already define `DCGM_PUBLIC_API`; the build no longer creates or keeps
    appending to a system header.
  - Removed the unverified `epel-release-latest-10` download by URL;
    `epel-release` comes from the GPG-verified Rocky Linux repository.
  - `fpm` 1.15.1 and `dotenv` 2.8.1 are fetched from an explicit
    `https://rubygems.org` source and verified against pinned SHA-256 hashes
    before installation.
  - Fixed the `*.rpm` cleanup, which never matched, and quoted `$pkg_file`.

### Changed
- iDRAC telemetry deployment (`deploy_idrac_telemetry` defaults,
  `telemetry_packages.yml`, sample catalogs) now uses tag `1.4` for
  `kafkapump`, `victoriapump` and `idrac_telemetry_receiver`.
- busybox init/cleanup containers (Victoria templates, telemetry pod cleanup,
  `telemetry_packages.yml`, sample catalogs) now use `busybox:1.38`.
- `containers/build_images.sh` default tags for the iDRAC images are now
  `1.4` and the iDRAC-Telemetry-Reference-Tools commit is pinned to
  `d9890c54a333cdb5dae05ed45a7f1a0f2bac781f`; added an optional
  `idrac_telemetry_commit=` parameter to override it, and an existing
  `.idrac-telemetry-tools/` clone is now moved to the pinned commit instead of
  being reused at a stale commit.
- LDMS deployment (`deploy_ldms` values template, `telemetry_packages.yml`,
  sample catalogs) now uses `docker.io/dellhpcomniaaisolution/ubuntu-ldms:1.3`
  with non-root UID/GID 10001 and the full pod security baseline.
- `rpm_build/build_rpm.sh` clones each OVIS version into
  `~/ovis-code/ovis-<version>` (previously a shared `~/ovis-code/ovis`, so
  `-v` with a new version silently rebuilt the old checkout), refuses a
  checkout at the wrong tag, and validates `-v`.
- `rpm_build/build_rpm.sh` default OVIS LDMS version is now `4.5.3`
  (previously `4.5.2`).
- `containers/build_images.sh` now builds and pushes the LDMS image as
  `ubuntu-ldms` (previously `ldms`) with default tag `1.2`, matching the image
  consumed by the LDMS deployment.
- **Output contract change (`telemetry_status.yml`)**: the
  `deploy_unreachable_nodes` field (a list of node names) is removed. It was
  shipped in v2.3.0.0-rc1 to rc3. Read `deploy_skipped_nodes.ldms` instead,
  which lists one object per skipped LDMS node with `node`, `ip`, `reason`
  and `detail`. The new `deploy_warnings` field lists non-fatal warnings as
  strings.

### Fixed
- LDMS no longer aborts the whole telemetry run when individual Slurm nodes
  are unhealthy (Omnia_Spec #1786). Precheck and the LDMS deployment now skip
  nodes that are SSH-unreachable, have `slurmd`/`slurmctld` inactive, are not
  responsive in `sinfo`, or fail sampler configuration, show a warning with
  the same 30 second pause as the iDRAC invalid-BMC warning, and report the
  nodes with a reason in `telemetry_status.yml` (`deploy_skipped_nodes`,
  `deploy_warnings`). All other telemetry sources and sinks deploy normally,
  and re-running `telemetry.yml` adds fixed nodes to LDMS.
- When no Slurm control node is reachable with a readable munge key, LDMS is
  skipped for the run with a warning (`sources.ldms.metrics: skipped`)
  instead of failing. When a control node is usable but no sampler node is
  healthy, the LDMS aggregator and store are still deployed.
- LDMS sampler configuration and `sinfo` now use the selected reachable Slurm
  control node instead of always the first one in the inventory.
- LDMS `sinfo` is retried before compute nodes are reported as
  `sinfo_unavailable`, and the precheck SSH port probe is retried once per
  node. A missing `nc` on the Ansible controller now fails the precheck with a
  clear message instead of reporting every Slurm node as unreachable.
- VictoriaMetrics: `victoria-operator-vmscrape.yaml` is applied only when it
  defines at least one scrape object. With no scrape source enabled (for
  example an LDMS-only deployment) the rendered manifest contains only `---`
  separators and `kubectl apply` failed with "no objects passed to apply".
- `telemetry_registry.host` is now empty instead of the string `"None"` when
  `container_registry` is unset (online mode), so Helm no longer receives
  `defaultImageRegistry=None`.


## [2.3.0] - 2026-09-05

### Changed
- Galaxy version set to 2.3.0.

### Fixed
- Galaxy collection documentation URL now points to Read the Docs latest (https://omnia.readthedocs.io/en/latest/index.html) instead of GitHub source tree
- Renamed `docs/design.md` to `docs/architecture.md`.
- README restructured around the module's purpose and workflow; documentation links validated.
