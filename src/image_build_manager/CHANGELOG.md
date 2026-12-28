# Changelog

All notable changes to the `image_build_manager` domain will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).


## [Unreleased]

### Added
- PowerScale S3 over verified HTTPS: `s3_configurations.ca_cert_path` (CA certificates only)
  is required for `provider: powerscale` and `endpoint_url` must be `https://`. The new
  `powerscale_trust` role verifies the endpoint (chain, dates, SAN, and the TLS 1.2 / cipher /
  key / signature profile iPXE supports) before credentials are used, installs the CA in the
  OIM trust store and `pki/external/powerscale/ca.crt`, and removes it when the provider is
  MinIO or on cleanup. `s3cmd` now verifies PowerScale; the reachability check no longer uses
  `validate_certs: false`.
- The PowerScale CA is baked into every image trust store and initramfs next to the cluster
  root (the build fails when it is missing from an initramfs), and `build_status.yml` records
  `provider`, `ca_cert_file`, `ca_sha256` and `ca_fingerprints` for the orchestrator.
- Base and compute image cache keys include the cluster root, the PowerScale CA and the
  builder identity, so a CA rotation or builder change rebuilds the images (one rebuild after
  upgrading).
- Image Thrillhouse is built from the pinned upstream commit `66724afbcddf` (includes
  OpenCHAMI/image-thrillhouse#194, S3 multipart uploader honours
  `AWS_REQUEST_CHECKSUM_CALCULATION`) until a release contains it.
- Optional `external_oci_registry` (Harbor) in `image_build_config.yml`: after the build, the OCI image of every functional group is annotated with provenance, tagged (OS version, release, catalog digest) and pushed with `regctl`, with remote digest verification
- Registry precheck before any build work (credentials, Registry V2 authentication, Harbor project access)
- `oci_registry_username` / `oci_registry_password` in the Vault-encrypted `image_build_credentials.yml`, collected only when `external_oci_registry` is set
- Optional `oci` section per functional group in `build_status.yml`
- Compute images get a final SELinux relabel step (`setfiles`), so diskless
  nodes booted with `selinux=1` have correct file labels. A failure logs a
  WARNING and does not fail the build. The step is part of the compute image
  cache key, so the first build after upgrading rebuilds all compute images
  (#1707).
- Compute images are built on kernel overlayfs (host volume) so the relabel
  can write labels. A probe checks this first (`compute_image_label_storage`:
  auto, enabled, disabled); if unsupported the old storage is used with a
  warning. Compute images rebuild once more (#1707).
- The relabel result is written into each compute image as
  `/etc/omnia-selinux-relabel` (`ok`, `failed` or `skipped`). Check it on a
  node before moving to SELinux Enforcing. The probe now uses the same podman
  options as the build, runs only in `auto` mode, and its error is shown in
  the fallback warning (#1707).
- Native build storage needs about one uncompressed image of extra space per
  running compute build under the build host's `/var/lib/containers`; use
  `build_image_max_parallel` to limit it (#1707).

### Changed
- MinIO, the local registry and Image Thrillhouse are pulled by tag and digest
  (`name:tag@sha256:...`), then the local tag is pointed at the pinned image.
  Quadlet `Image=` lines carry the tag and digest, and a locally found builder
  image is reused only when it has the pinned digest. The registry keeps its
  rule of restarting when its quadlet or image changes. An image without a
  digest keeps the previous tag pull.
- MinIO now follows the registry rule: its quadlet is rendered and its image
  pulled on every run, also when MinIO is already running, and the service
  restarts only when the quadlet or image changed. An existing OIM therefore
  moves to the pinned image with one restart on the first run after upgrade.
  A changed `s3_secret_key` is now applied to MinIO the same way instead of
  being ignored while MinIO is running.

### Fixed
- Restored the compute label-storage variables lost in the TLS change, which made every
  compute image build fail with undefined variables.
- aarch64 builds mount the cluster root from the node trust anchor; the node never receives
  `pki/ca/`, so the previous mount path did not exist there.
- SEC-05: the compute image S3 backup (`build_compute_image_aarch64.yml`, `build_compute_image_x86_64.yml`) passes its arguments as an `argv` list instead of a templated command string

## [2.3.0] - 2026-09-01

### Added
- Initial Galaxy collection structure (`omnia.image_build`)
- Image Thrillhouse as the sole image build engine
- Dual-mode functional groups: `config` (package_groups.yml) and `catalog` (JSON catalog)
- x86_64 and aarch64 image build support
- MinIO S3 and OCI Registry deployment
- Input validation framework (4-directory pattern: core/messages/schema/validators)
- `validate_system_environment` module for setup and precheck roles
- Standard tag support: precheck, validate, credentials, prepare, execute/build, cleanup
- `domain-init.sh` with idempotent input staging and dependency caching
- `docs/contracts/` with input and output contracts

### Fixed
- Galaxy collection documentation URL now points to Read the Docs latest (https://omnia.readthedocs.io/en/latest/index.html) instead of GitHub source tree
- README restructured to the common domain layout (same sections in the same order across all domains); Architecture lists every role, module, and plugin; commands and links validated.
