# Changelog

All notable changes to the `build_stream` domain will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).


## [Unreleased]

### Changed
- Hosted `gitlab_host` no longer accepts an IPv6 literal (ER-BSM-006 FR-3.1). GitLab
  Omnibus requires `external_url` to bracket an IPv6 literal and then renders that
  bracketed value into `gitlab.yml` unquoted, where YAML reads `host` as a list and
  `gitlab-ctl reconfigure` aborts with "undefined method `start_with?' for an instance of
  Array"; GitLab cannot be deployed that way, and no supported `gitlab.rb` setting
  overrides it (`parse_external_url` assigns `gitlab_host` from the URL on every run).
  The L2 validator and the hosted GitLab plan now reject the value before any change, and
  point to a hostname (an AAAA record keeps GitLab reachable over IPv6) or the IPv4
  address. Dual-stack serving is unchanged: a GitLab host with an IPv6 address still
  listens on `[::]` and still carries its IPv6 address in the certificate.
  `gitlab_mode: external` still accepts a bracketed IPv6 URL.
- Hosted GitLab dual-stack (ER-BSM-006 FR-3.1, FR-3.2): the GitLab server certificate
  names a literal `gitlab_host` (IPv4) as an IP entry only and a hostname as a DNS
  entry; the OIM canonical name and OIM IPv6 are added only when GitLab runs on the OIM.
  The reissue check verifies each identity with `openssl x509 -checkhost/-checkip`, so a
  certificate that already names an IPv6 literal is not reissued on every run (an IPv4
  certificate that already names its address is kept). When the GitLab host has IPv6,
  `gitlab.rb` sets `nginx['listen_addresses'] = ['*', '[::]']` and the runner network gets
  an IPv6 subnet (the network is recreated once). A literal `gitlab_host` that is not
  assigned on the GitLab host fails before any change. GitLab answers are probed on each
  address of `gitlab_host`. The playbook and upload-role GitLab URLs now name the port
  (`https://[fd00::60]:443`), like the status file and the scheduler. A pinned
  `gitlab_host_key_fingerprint` is also checked against a host key already in
  `known_hosts`.
- `gitlab_external_url` (external mode) accepts a hostname, an IPv4 address or a bracketed
  IPv6 address and rejects an unbracketed IPv6 literal with "gitlab_external_url: IPv6
  literals must be bracketed" in the schema validation, the playbook check and the
  scheduler (ER-BSM-006 FR-5.1).
- `build_stream_status.yml` now writes the API hostname in `build_stream_host`: the
  `build_stream_host` input when it is a hostname, else `SYSTEM_OIM_HOSTNAME`. It no longer
  repeats an address given in the input (ER-BSM-006 FR-4.1). `bsm_api_url` is empty after
  `prepare` and is written by `execute` once the GitLab runner holds the API certificate.
  `omnia-cli` shows `bsm_api_url` only when it is set. An address-valued `build_stream_host`
  now needs `SYSTEM_OIM_HOSTNAME`; the run stops before any change without it. Operators who
  read `build_stream_host` from the status file expect a hostname there after upgrading.
- The API container reaches MinIO by the OIM canonical name (`MINIO_HOST=<SYSTEM_OIM_HOSTNAME>:9000`,
  else `SYSTEM_HOSTNAME.SYSTEM_DOMAIN_NAME`; the admin IPv4 only when omnia.env declares no name).
  Inside the container the name is pinned to the OIM admin IPv4 (ER-BSM-006 FR-4.1). After the
  per-address health checks, the deployment also calls the API by its hostname with certificate
  verification.
- The playbook watcher unit and the API container carry `SYSTEM_OIM_HOSTNAME` and
  `SYSTEM_ADMIN_NIC_IPV6`; the watcher passes them to the Repo Manager, Image Build Manager and
  Orchestrator runs it starts. The precheck reports "playbook-watcher environment is stale;
  redeploy Build Stream" when the deployed unit differs from omnia.env (ER-BSM-006 FR-4.2).
- The node-registration roles of the restart stage read `pxe_mapping_file.csv` by column name:
  `ADMIN_IPV4`/`BMC_IPV4` (canonical) or `ADMIN_IP`/`BMC_IP` (deprecated, with a warning). A header
  that mixes an old and a new name, or a row without a usable `BMC_IPV4` (for example an iDRAC
  with only `BMC_IPV6`), stops the restart before any node is registered, naming the row by
  service tag. The effective CSV keeps the input header (ER-BSM-006 FR-8.1).
- The NFS input repository reads the aarch64 build host from `image_build_config.yml`:
  `aarch64_inventory_host` first, `aarch64_inventory_host_ip` as a deprecated alias with a warning;
  different values in both fail naming both fields. Hostnames, IPv4 and unbracketed IPv6 values are
  accepted (ER-BSM-006 FR-8.1). It previously read `build_stream_config.yml`, whose schema does not
  allow the field.
- Build Stream FVT library: the GitLab root token is now `gitlab_root_token` (the personal access
  token the product playbooks send as `PRIVATE-TOKEN`) instead of `gitlab_root_password`, which
  GitLab rejects with HTTP 401 as a token; this applies to every FVT caller, including the project
  checks. The runner network probe reads the token from the vault on the OIM and pipes it into the
  ssh call there, so it also works in a remote FVT run and never reaches the tester's machine.
- omnia_build_stream and postgres, whose quadlet `Image=` already uses the
  pinned reference, are now also pulled by tag and digest
  (`name:tag@sha256:...`), so the pinned image is present before the service
  starts. The local tag is then pointed at the pinned image, so tag-based
  references keep working. An image without a digest keeps the previous tag
  pull.
- Playbook timeout now kills the whole process group and bounds the log reader join, so orphaned ansible/ssh children cannot stall the watcher queue.
- Stage logs are written at write time with Tier 1 redaction and published with mode 0644 (and the parent directory SELinux label) so the BSM container can read them. They are redacted of secrets but still contain operational data such as IPs and hostnames.
- Playbook output is captured through a pipe (stdout+stderr merged), not `ANSIBLE_LOG_PATH`. Redacted lines are echoed to the unit stdout so `journalctl -u playbook-watcher` continues to show playbook output.
- Ansible playbook stage logs keep a timestamp and pid prefix (`<time> p=<pid> | `), added by the watcher after redaction; the validate stage log stays unprefixed because its report parser is line-anchored. Stage logs are flushed per line, so live tails and a watcher crash lose nothing.
- NFR-4 audit logging: write-time redaction logs one event per log file with the number of redacted patterns (never the content), and a response-time redaction catch is logged as a security event (patterns missed at write time).

## [2.3.0] - 2026-09-03

### Added
- Galaxy collection structure alignment with Omnia domain standards
- `vars/` directory with shared variables (`build_stream_vars.yml`)
- `docs/architecture.md` with comprehensive domain architecture documentation
- `docs/contracts/` directory with input and output contracts
- `samples/` directory with contract file templates (`build_stream_status.yml`)
- Input validation framework (4-directory pattern: core/messages/schema/validators)
- Standard tag support: precheck, validate, credentials, prepare, execute/build, cleanup
- `domain-init.sh` with idempotent input staging and dependency caching
- `validate_system_environment` Ansible module for environment validation

### Changed
- Moved `INPUT_CONTRACT.md` and `OUTPUT_CONTRACT.md` to `docs/contracts/` directory
- Updated galaxy version to 2.3.0 to align with Omnia domain versioning
- Replaced hardcoded `/opt/omnia` paths with `OMNIA_DATA_PATH` environment variable
- Removed cross-domain reference to `repo_manager` in playbook_registry.py
- Updated playbook_paths.conf to remove repo_manager references
- Updated upload_files.py to use image_build_manager instead of repo_manager
- Updated nfs_input_repository.py to use image_build_manager instead of repo_manager
- Updated create_local_repo.py to use image_build_manager instead of repo_manager

### Fixed
- Contract file template availability for downstream consumers
- Documentation organization to match reference domain pattern
- Shared variables structure for cross-role configuration
- Hardcoded path violations (49 instances replaced with OMNIA_DATA_PATH)
- Cross-domain coupling to repo_manager domain
- Galaxy collection documentation URL now points to Read the Docs latest (https://omnia.readthedocs.io/en/latest/index.html) instead of GitHub source tree
- Renamed `docs/contracts/INPUT_CONTRACT.md` and `OUTPUT_CONTRACT.md` to lowercase `input-contract.md` and `output-contract.md`; updated references.
- Moved `BUILD_STREAM_DESIGN.md` to `docs/design/build-stream-design.md`.
- Fixed the broken `developer-guide.md` links in `README.md` and `docs/README.md`; they now point to `docs/architecture.md`.
- README restructured to the common domain layout; Architecture lists every role, module, and plugin; documented how the `credentials` tag works.
- Corrected README quick start, entry playbook path (`playbooks/build_stream.yml`), and initializer references (`domain-init.sh`).
