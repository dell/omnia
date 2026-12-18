# Discovery Unit Tests

The unit-test suite validates schemas, input configuration, credential
rules, L2 semantic validators, and standalone role contracts without
deploying Discovery.

## Test identification

Each unit-test method has a stable ID in the range `DISC_UT_001` through
`DISC_UT_395`. The centralized mapping is maintained in
`library/vars/ut_test_case_vars.py`; pytest method names remain descriptive
and unchanged.

| ID range | Test file | Coverage |
|----------|-----------|----------|
| `DISC_UT_001`--`006` | `test_input_validation_schema.py` | Schema file existence and structure |
| `DISC_UT_007`--`014` | `test_input_validation_schema.py` | discovery_config.json schema validation |
| `DISC_UT_015`--`020` | `test_input_validation_schema.py` | Credential rules schema validation |
| `DISC_UT_021`--`030` | `test_discovery_config_validator.py` | L2 semantic validation (OME IP) |
| `DISC_UT_031`--`040` | `test_standalone_independence.py` | Standalone independence and repo structure |
| `DISC_UT_050`--`053` | `test_input_validation_fail_closed.py` | Empty schema fails closed, anchored patterns, vault inputs validated or reported unvalidated |
| `DISC_UT_054`--`062` | `test_flexible_group_mapping.py` | Flexible group mapping compatibility (unversioned/versioned fg groups, credential-free evidence) |
| `DISC_UT_063`--`070` | `test_input_validation_schema.py` | `discovery_mechanism` schema: default, enum, per-mechanism required IP |
| `DISC_UT_071`--`072` | `test_input_validation_schema.py` | OMRS credential rules |
| `DISC_UT_073`--`080` | `test_discovery_config_validator.py` | L2 validation of `discovery_mechanism` and `omrs_ip` |
| `DISC_UT_081`--`085` | `test_discovery_mechanism.py` | Live validation flow (the validator the Ansible module calls) |
| `DISC_UT_086`--`092` | `test_discovery_mechanism.py` | Inventory client: REST API prefix, authentication, logout per mechanism |
| `DISC_UT_093`--`098` | `test_discovery_mechanism.py` | Cross-component contract: profiles, defaults, schema, templates |
| `DISC_UT_099`--`102` | `test_input_validation_schema.py` | Inactive console address ignored by the schema; selected address still validated |
| `DISC_UT_103`--`104` | `test_input_validation_fail_closed.py` | Inactive console address ignored, selected address validated, through the real module |
| `DISC_UT_105`--`108` | `test_discovery_mechanism.py` | Selected-address guard in the connectivity check shared by the full run, precheck and standalone execute |
| `DISC_UT_109`--`114` | `test_discovery_hardening.py` | A failed inventory page fails the whole run; log lines name the console (TC-FVT-013, TC-NFT-008) |
| `DISC_UT_115`--`118` | `test_discovery_hardening.py` | Mapping, report, canonical link, then success status (TC-FVT-013, TC-UT-008) |
| `DISC_UT_119`--`129` | `test_discovery_hardening.py` | Credential file never decrypted in place, password rule, safe serialization, failure leaves the file unchanged (TC-NFT-005) |
| `DISC_UT_132`--`139` | `test_discovery_hardening.py` | Group inventory prefix per console, atomic canonical-link replacement and the status written after it (TC-FVT-013, TC-NFT-008, FR-4.1) |
| `DISC_UT_130`--`131` | `test_discovery_hardening.py` | The connectivity guard runs for real and rejects an unusable address before the probe (TC-FVT-014) |
| `DISC_UT_140`--`141` | `test_mechanism_setup_resolution.py` | Setup resolution: default ome, override to omrs, unsupported value lists the supported values and the input file (TC-UT-004, TC-FVT-003) |
| `DISC_UT_142`--`148` | `test_cmd_quoting.py` | Shell quoting of command templates and extra-vars JSON |
| `DISC_UT_149`--`151` | `test_discovery_mechanism.py` | Mechanism tests not numbered before (mechanism label, status and client edge cases) |
| `DISC_UT_152`--`156` | `test_flexible_group_mapping.py` | Flexible group mapping resolver edge cases |
| `DISC_UT_157`--`189` | `test_generate_pxe_mapping.py` | PXE mapping generation: group source, group name, columns |
| `DISC_UT_271`--`293` | `test_generate_pxe_mapping_module.py` | PXE mapping module: group resolution, address and XNAME helpers, entry point (TC-UT-007) |
| `DISC_UT_294`--`325` | `test_magellan_inventory_collection.py` | Magellan iDRAC Redfish collection with a stub BMC and the entry point (TC-UT-005) |
| `DISC_UT_190`--`192` | `test_ib_nic_name_validation.py` | IB NIC name validation |
| `DISC_UT_193`--`201` | `test_magellan_inventory_expander.py` | Magellan admin inventory expansion |
| `DISC_UT_202`--`228` | `test_magellan_inventory_module.py` | Magellan iDRAC inventory module |
| `DISC_UT_229`--`232` | `test_magellan_xname.py` | Magellan XNAME derivation |
| `DISC_UT_233`--`246` | `test_validate_admin_inventory.py` | Magellan admin inventory validation |
| `DISC_UT_247`--`266` | `test_validate_bmc_redfish_config.py` | BMC Redfish configuration validation |
| `DISC_UT_326`--`344` | `test_module_entry_points.py` | Validation engine helpers, credential rules and module, BMC configuration module (TC-UT-002, 003, 005) |
| `DISC_UT_267`--`270` | `test_console_helpers.py` | Mechanism-aware console helpers: profile per mechanism (REST root, credential keys), unsupported mechanism, device lookup without a match (TC-FVT-011) |
| `DISC_UT_345`--`395` | `test_ome_server_inventory.py` | OME/OMRS inventory client, group and location maps, server extraction, entry point (TC-UT-005, 006, 007) |
| `DISC_UT_396`--`411` | `test_ome_https_verification.py` | Verified HTTPS to OME: CA or pinned leaf as trust anchor, no bypass option for OME, OMRS unchanged, TLS failures not retried or swallowed, role wiring, real TLS handshake (GH-5753) |
| (unnumbered) | `test_tls_trust.py` | Common TLS trust design with real handshakes: CA or pinned leaf detection, wrong CA, wrong or replaced leaf, expired, not yet valid, IP/hostname mismatch, bad or mixed certificate files, handshake failure, no authentication before verification |

## Traceability to the ER-DISC-002 test plan

The ER test plan names unit-level cases `TC-UT-001` to `TC-UT-009` and, for
some functional cases, points at this folder as the automation. The IDs above
stay the stable IDs; this table shows which of them cover each plan case.

| Test plan case | Covered by | Notes |
|----------------|------------|-------|
| TC-UT-001 JSON schema contract | `DISC_UT_063`--`072`, `099`--`102` | Mechanism enum, per-console required address, OMRS credential rules, inactive address ignored |
| TC-UT-002 Live validation flow contract | `DISC_UT_081`--`085`, `103`--`104` | Live validator and the real module |
| TC-UT-003 Configuration validator contract | `DISC_UT_073`--`080` | L2 validation of `discovery_mechanism` and `omrs_ip` |
| TC-UT-004 Setup resolution and console definitions contract | `DISC_UT_140`--`141`, `093`--`094` | Default ome, override, unsupported value; console profiles and default agree |
| TC-UT-005 Credentials role logic contract | `DISC_UT_119`--`129` | Password rule per console, no in-place decrypt, failed load or encrypt leaves the file unchanged |
| TC-UT-006 Inventory client prefix and authentication contract | `DISC_UT_086`--`092`, `110`--`114`, `132` | Prefix per console for sign-in, resources, group inventory and sign-out; rejected sign-in; failed page |
| TC-UT-007 Connectivity and precheck contract | `DISC_UT_105`--`108`, `130`--`131` | Selected address checked before the probe on every entry point |
| TC-UT-008 Status writer contract | `DISC_UT_115`--`118`, `133`--`139` | Success status only after the link advances; failed status on any failure |
| TC-UT-009 Cross-component contract contract | `DISC_UT_093`--`098` | Profiles, rules, schema and templates agree |
| TC-FVT-001, 002 | `DISC_UT_063`--`085`, `099`--`104` | Plan lists `ut/` as the automation |
| TC-FVT-005, 006 | `DISC_UT_086`--`092`, `132` | Plan lists `ut/` as the automation |
| TC-FVT-010 | `DISC_UT_093`--`098` | Plan lists `ut/` as the automation |

The runner resolves each ID from the test file, class, and method portion of
the pytest node ID and displays it in the summary and generated reports.
Parameterized variants of one method intentionally share that method's ID.
Every mapping stores its ID explicitly, so source reordering cannot renumber
published cases. Append new mappings with the next available ID.

## Execution

Run the complete suite from `test/discovery/`:

```bash
./run_validation.sh ut_discovery test
```

## Coverage of the Discovery plugins

The unit tests cover `src/discovery/plugins` at 80 percent or more (the target of the Story plans). Measure it with:

```bash
export PATH=/opt/omnia/venv/bin:$PATH   # ansible-vault and ansible-playbook are needed by the credential tests
python -m pytest ut -q --cov=../../src/discovery/plugins --cov-report=term-missing
```

`ansible_stub.py` is the shared stub of `AnsibleModule` used by the module entry point tests. One test is marked `xfail(strict=True)` because it documents a defect of the source; it fails the run once the source is fixed, which is the signal to remove the marker:

- `test_an_idrac_nic_is_never_the_first_nic`: the iDRAC exclusion of `ome_server_inventory.py` compares `"iDRAC"` with an upper-cased `NicId`, so an iDRAC NIC is never skipped.
