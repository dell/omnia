# Changelog

All notable changes to the `omnia.discovery` collection will be documented in this file.

## [Unreleased]

### Added
- Added the `discovery_mechanism` parameter (`ome` or `omrs`, default `ome`)
  to `discovery_config.yml`, so Discovery can query Dell OpenManage Rack Scale (OMRS) as well as
  Dell OpenManage Enterprise. The mechanism selects the console IP key
  (`ome_ip` or `omrs_ip`), the credential keys (`ome_*` or `omrs_*`), and
  the REST API prefix (`/api` for OME, `/api/v1` for OMRS).
- Added the `omrs_ip` input and the `omrs_username` / `omrs_password`
  credentials. Only the credentials of the selected mechanism are requested.
- `-e discovery_mechanism=<value>` overrides the file for one run and is
  validated the same way it is executed.

### Changed
- Renamed the `discovery_mechanism` value `magellan` to `idrac`. `magellan` is no longer
  accepted and fails validation naming `idrac`.
- Renamed the console address inputs `ome_ip` and `omrs_ip` to `ome_host` and `omrs_host`; they
  accept a hostname, an IPv4 address, or a global or unique-local IPv6 address. The old names
  are accepted for one release with a deprecation warning.
- `ome_server_inventory` takes `discovery_mechanism`, `console_ip`,
  `console_username`, and `console_password`. The previous `ome_ip`,
  `ome_username`, and `ome_password` names remain accepted as aliases.
- `ome_ip` is required only when `discovery_mechanism` is `ome`.
- Authentication failures now name the console, REST API URL, and HTTP status,
  and point at a mismatched `discovery_mechanism`.
- `discovery_status.yml` records the mechanism actually used.
- Existing configurations that contain only `ome_ip` behave as before; no
  migration is required.

### Fixed
- A page of the console inventory that still fails after the retries now fails
  the whole collection, naming the console and the HTTP status, instead of
  producing a mapping from the pages read so far.
- The canonical `bmc_pxe_mapping_file.csv` link is advanced only after the
  mapping and the report are written, and before the success status.
- The credential file is never decrypted in place: loading decrypts to a
  private tmpfs file that is always removed, and updating merges the values in
  memory, writes them with a YAML serializer, encrypts to a sibling file and
  replaces the credential file only on success.
- The console password is validated with the credential rule of the selected
  console.
- Retry, pagination and error log lines name the selected console (OME or
  OMRS).

## [2.3.0] - 2026-09-05

### Added
- Implemented Discovery project-output cleanup with default credential cleanup
  and a `cleanup_credentials=false` preservation option.
- Added the `discovery_cleanup` role.

### Changed
- Galaxy version set to 2.3.0.
- Discovery cleanup now removes current-project runtime logs and
  `/var/log/omnia/discovery` by default, and supports `cleanup_logs=false`
  when log retention is required.

### Fixed
- Galaxy collection documentation URL now points to Read the Docs latest (https://omnia.readthedocs.io/en/latest/index.html) instead of GitHub source tree
- Moved `docs/design/discovery-architecture.md` to `docs/architecture.md` and renamed `docs/DISCOVERY_DESIGN.md` to `docs/design/discovery-design.md`.
- README restructured to the common domain layout (same sections in the same order across all domains); Architecture lists every role, module, and plugin; commands and links validated.
- Removed unreleased 3.0.0 changelog entry to avoid version history confusion (DOC-RC1-018)
