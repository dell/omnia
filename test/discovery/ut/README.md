# Discovery Unit Tests

The unit-test suite validates schemas, input configuration, credential
rules, L2 semantic validators, and standalone role contracts without
deploying Discovery.

## Test identification

Each unit-test method has a stable ID in the range `DISC_UT_001` through
`DISC_UT_108`. The centralized mapping is maintained in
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
| `DISC_UT_109`--`114` | `test_er_disc_002_review_gaps.py` | A failed inventory page fails the whole run; log lines name the console (TC-FVT-013, TC-NFT-008) |
| `DISC_UT_115`--`118` | `test_er_disc_002_review_gaps.py` | Mapping, report, canonical link, then success status (TC-FVT-013, TC-UT-008) |
| `DISC_UT_119`--`129` | `test_er_disc_002_review_gaps.py` | Credential file never decrypted in place, password rule, safe serialization, failure leaves the file unchanged (TC-NFT-005) |
| `DISC_UT_132`--`139` | `test_er_disc_002_review_gaps.py` | Group inventory prefix per console, atomic canonical-link replacement and the status written after it (TC-FVT-013, TC-NFT-008, FR-4.1) |
| `DISC_UT_130`--`131` | `test_er_disc_002_review_gaps.py` | The connectivity guard runs for real and rejects an unusable address before the probe (TC-FVT-014) |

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
