# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Catalog image entries carry an optional `digest` (`sha256:<64 hex>`) next to
  `tag` (multi-arch manifest list / OCI index digest, or the x86_64 manifest
  for single-arch images).
- Documented the image digest update procedure in the Catalog Operations Guide.
- Catalog input lines accept a `digest=` override on image entries.

### Changed
- Catalog validation warns on images without a digest and rejects malformed
  digests; the schema allows `digest` on image packages only.
- `catalog_add` drops an image's old digest when its tag changes without a new
  digest.
- A pinned image is synced into Pulp by its catalog `digest` instead of its
  `tag`, so the catalog keeps working after the upstream registry moves the
  tag, for as long as the registry still serves the digest. The image remote
  lists the digest; a remote that still lists the pinned tag is changed to the
  digest the next time the image is processed. Images without a digest are
  still synced by tag.
- After the sync, Repo Manager checks that the digest serves the target
  architecture, sets the catalog tag on it in Pulp
  (`pulp container repository tag`) and then publishes the distribution, so
  pulls by tag receive the pinned image. An image is reused only when its tag
  in Pulp points to the pinned digest for the target architecture. The
  distribution is not published if the digest check or the tag step fails.
- Pinned images skip the upstream tag check. A digest the registry no longer
  serves fails the image, and the worker log names the digest and the
  registry.
- `pulp_mirror_index.json` records the digest of pinned images; a changed
  digest for the same tag re-mirrors that image.
- One image `name:tag` listed twice in the catalog with different digests
  mirrors both digests; both are pullable by digest. The tag in Pulp can point
  to only one of them, so each run re-tags it and a pull by plain tag gets the
  digest tagged last (known limitation). A `name:tag` pinned in one entry and
  unpinned in another is still rejected.
- A pinned image whose synced digest does not serve the target architecture
  is removed from Pulp in the same run: the repository version of that sync is
  destroyed (earlier tags of the image are kept), the failed digest is removed
  from the image remote, and an image whose first sync failed is deleted. The
  image is reported `Failed`, orphan cleanup runs after the group finishes,
  and the failed images are listed at the end of the run.
- A malformed image digest fails the image before any download.
- A pinned image is synced by digest only, so an upstream tag that has moved
  cannot enter Pulp when another tag of the same image is synced.

### Upgrade notes
- Syncing pinned images by digest requires pulp_container 2.28.0 or later
  (digest entries in a remote's `includes`). The default Pulp image provides
  pulpcore 3.123.1 and pulp_container 2.30.1; a custom Pulp image must meet
  this minimum.
- Image entries mirrored before digests were recorded have no digest in
  `pulp_mirror_index.json`, so each pinned image is mirrored once more on the
  first run after upgrading.

### Removed
- Image entries without a `tag` are reported as failed before any Pulp object
  is created; a pinned image is published in Pulp under its catalog tag.

## [2.3.0] - 2026-09-05

### Added
- Precheck environment role with validate_system_environment integration
- Environment variable path portability (OMNIA_DATA_PATH support)
- Security hardening with no_log for credential operations
- Comprehensive role metadata for collect_repo_credentials role

### Changed
- Galaxy version set to 2.3.0.
- Replaced hardcoded `/opt/omnia` paths with environment variable references
- Updated ansible-lint configuration to enable security rules
- Enhanced Jinja2 template syntax with proper operator precedence
- Improved credential handling to expose only file paths in debug output

### Fixed
- Jinja2 template syntax errors in process_registry_credential.yml
- ansible-lint configuration (removed unskippable load-failure rule)
- YAML lint configuration with reasonable line-length limits
- Security vulnerabilities in credential debug output
- Galaxy collection documentation URL now points to Read the Docs latest (https://omnia.readthedocs.io/en/latest/index.html) instead of GitHub source tree
- README restructured to the common domain layout (same sections in the same order across all domains); Architecture lists every role, module, and plugin; commands and links validated.

### Security
- Masked passwords in deployment configuration debug output
- Added no_log: true to credential handling tasks
- Enabled ansible-lint security rules (no-log-password, risky-file-permissions, etc.)

## [1.0.0] - 2026-08-19

### Added
- Initial release of repo_manager domain
- Pulp repository server deployment and management
- RPM repository synchronization and management
- Credential management with encryption support
- Input validation framework with four-directory pattern
- Galaxy collection structure compliance
- Domain-init.sh for runtime environment setup
- Integration with omnia.sh and omnia-cli

### Features
- Support for HTTP and HTTPS Pulp protocols
- Container-based Pulp deployment
- TLS certificate management
- Registry credential handling
- Repository status generation
- Cleanup operations for Pulp and repositories
- RHEL subscription management
- Parallel download execution

### Documentation
- Domain-level README.md
- Input/output contract documentation
- Role documentation for all roles
- Module documentation with DOCUMENTATION/EXAMPLES/RETURN blocks

## [0.1.0] - 2026-08-01

### Added
- Initial repository structure
- Basic playbook framework
- Core role templates