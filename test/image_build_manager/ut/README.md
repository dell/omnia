# Image Build Manager Unit Tests

The unit-test suite validates schemas, catalogs, package mappings, driver-group
exclusion, and standalone role contracts without deploying Image Build
Manager.

## Test identification

Each unit-test method has a stable ID in the range `IMGBM_UT_001` through
`IMGBM_UT_180`. The centralized mapping is maintained in
`library/vars/ut_test_case_vars.py`; pytest method names remain descriptive
and unchanged.

| ID range | Test file | Coverage |
|----------|-----------|----------|
| `IMGBM_UT_001`–`014` | `test_catalog_validation.py` | Catalog schema and sample catalog structure |
| `IMGBM_UT_015`–`032` | `test_driver_group_skip.py` | Driver-group detection and package exclusion |
| `IMGBM_UT_033`–`044` | `test_functional_group_packages.py` | Functional-group package structure and content |
| `IMGBM_UT_045`–`057` | `test_standalone_independence.py` | Standalone role dependencies and repository structure |
| `IMGBM_UT_058`–`073` | `test_validate_image_build_config.py` | Image-build configuration, repository status, and input files |
| `IMGBM_UT_074`–`110` | `test_input_validation_schema.py` | Strict types and required values, S3 provider rules, optional AArch64 IPv4, package-group schema, and build-only repo-status contract |
| `IMGBM_UT_111`–`113` | `test_parse_repo_status.py` | Version-aware parsing and optional Repo Manager metadata |
| `IMGBM_UT_114` | `test_driver_group_skip.py` | RHEL 10.2 catalog resolution for supported architectures |
| `IMGBM_UT_115`–`126` | `test_image_group_dictionary.py` | Persistent image dictionary behavior and validation |
| `IMGBM_UT_127`–`136` | `test_catalog_rebuild_contract.py` | Catalog rebuild, cache, hash, and status contracts |
| `IMGBM_UT_137`–`139` | `test_s3_artifact_layout.py` | Thrillhouse legacy/versioned boot artifact layout validation |
| `IMGBM_UT_140`–`144` | `test_catalog_reuse_state.py` | Catalog-reuse state restoration and interrupted-run recovery |
| `IMGBM_UT_145`–`148` | `test_runner_lifecycle_safety.py` | Non-destructive defaults, cleanup opt-in, and E2E suite ownership |
| `IMGBM_UT_149` | `test_catalog_validation.py` | Image Thrillhouse v0.0.26 alignment across x86_64/AArch64 runtime pins and every bundled catalog |
| `IMGBM_UT_150`–`151` | `test_registry_version_contract.py` | Registry 3.1.2 pin alignment across deploy/cleanup and active-service reconciliation |
| `IMGBM_UT_152` | `test_catalog_reuse_state.py` | Selective catalog mutation skips layers without a uniquely mutable package group |
| `IMGBM_UT_153` | `test_catalog_validation.py` | Schema and referential-integrity validation for every bundled catalog |
| `IMGBM_UT_154` | `test_driver_group_skip.py` | Non-empty build-input resolution for every bundled catalog/architecture pair |
| `IMGBM_UT_155` | `test_catalog_reuse_state.py` | Catalog-reuse recovery metadata stays project-scoped below the domain data root |
| `IMGBM_UT_156` | `test_catalog_reuse_state.py` | Successful restoration prunes empty catalog-reuse recovery directories |
| `IMGBM_UT_157`–`158` | `test_input_validation_fail_closed.py` | Vault-encrypted credentials are decrypted and validated with masked errors, or reported unvalidated when no key exists |
| `IMGBM_UT_159`–`160` | `test_input_validation_fail_closed.py` | Standalone `build_image_x86_64.yml` and `build_image_aarch64.yml` accept every tag their plays and roles define |
| `IMGBM_UT_161` | `test_input_validation_fail_closed.py` | Empty values written by the credential template are placeholders, not validation errors |
| `IMGBM_UT_162`–`164` | `test_runner_lifecycle_safety.py` | catalog_reuse E2E suite is skipped unless selected explicitly with `--suite catalog_reuse` |
| `IMGBM_UT_183`–`192`, `201` | `test_oci_boot_ready.py` | OCI boot-ready layer-listing merge: whiteout and opaque directories, excluded absolute, parent, rescue and debug names, and multiple complete boot sets (ER-BSM-004 TC-UT-010, FR-1.5) |
| `IMGBM_UT_193`–`200` | `test_oci_boot_ready_check.py` | `oci_boot_ready_check` module with fake regctl: manifest-order layer listing, regctl and timeout failures, blob-reader kill on timeout, and complete or missing boot-set reporting |
| `IMGBM_UT_202`–`219` | `test_external_oci_registry.py` | Optional `external_oci_registry` (Harbor) schema and semantic rules, field-level limits for `ca_cert_path`, `tag_policy`, `retry_count`, and `timeout_seconds`, the boolean cleanup flag and its not-retained warning, Vault credential keys, `build_status.yml` `oci` section, and the credential-safe wiring of the precheck and push tasks |
| `IMGBM_UT_165`–`169` | `test_external_contract_live_source.py` | V022 is decided by the live file: it skips when every repository host is this OIM and runs for another server, a pinned host, `REQUIRE_EXTERNAL_REPO=1` or a file without hosts |
| `IMGBM_UT_170`–`173` | `test_external_hosts.py` | A repository host is this OIM by name, address or an alias that resolves to it; other and unresolvable names are external; slow DNS is cut off |
| `IMGBM_UT_174`–`180` | `test_oim_image_pinning.py` | MinIO, registry and Image Thrillhouse pulled by tag+digest: quadlet `Image=` lines, check/pull/re-tag order (run with a fake podman), registry and MinIO restart rule, an already running MinIO with a tag-only quadlet pinned and restarted once, Thrillhouse digest equal to every catalog, local-image digest gate |
| `IMGBM_UT_276`–`278` | `test_oim_image_pinning.py` | Image Thrillhouse built from the pinned upstream commit (#194): full commit id equal on both architectures, released pull and source build mutually exclusive, clone `HEAD` and image revision label verified |
| `IMGBM_UT_279`–`297` | `test_powerscale_tls.py` | PowerScale TLS: shared helper copies identical, https-only endpoint parsing, verification against real local TLS servers (CA-only bundle, wrong CA/SAN, TLS 1.3-only, no iPXE cipher, RSA-PSS, ECDSA, DNS warning, CA expiry), schema and L2 validator |
| `IMGBM_UT_298`–`307` | `test_powerscale_build_integration.py` | `powerscale_trust` role install/removal and fail-closed run, per-architecture CA mounts, CA baked and asserted in the initramfs, image cache key, verified `s3cfg`, reachability check, prepare order, `build_status.yml` CA identity, cleanup |
| `IMGBM_UT_308`–`309` | `test_input_validation_schema.py` | PowerScale requires `ca_cert_path` and rejects plain HTTP |

The runner resolves each ID from the test file, class, and method portion of
the pytest node ID and displays it in the summary and generated reports.
Parameterized variants of one method intentionally share that method's ID.
Every mapping stores its ID explicitly, so source reordering cannot renumber
published cases. Append new mappings with the next available ID.

The input-contract cases model the runtime flow explicitly:

- `--tags validate` validates image-build configuration, credentials,
  package groups, and catalog input without requiring `repo_status.yml`.
- Build, execute, architecture-specific, and default build flows validate
  `repo_status.yml` before parsing it.
- Only `overall_status`, `cluster_os_type`, and `repositories` are required
  from `repo_status.yml`; Repo Manager metadata is validated only when a
  consumed optional value is present.

## Execution

Run the complete suite from `test/image_build_manager/`:

```bash
./run_validation.sh ut_image_build_manager test
```

Run only the catalog/runtime version contract with:

```bash
python3 -m pytest ut/test_catalog_validation.py -q \
  -k all_catalogs_match_thrillhouse_runtime_version
```
