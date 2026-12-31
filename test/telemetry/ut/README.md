# Telemetry — UT Test Cases

Unit Tests (UT) for telemetry validate individual functions and components in isolation, without requiring a running Kubernetes cluster.

UT IDs use `TEL_UT_<SEQ>`: `TEL` is the stable Telemetry domain code, `UT` identifies the test level, and `SEQ` is a stable three-digit sequence.

The cleanup sink tests were previously numbered `TEL_UT_CLEANUP_V019`–`TEL_UT_CLEANUP_V062`. They now use `TEL_UT_093`–`TEL_UT_136` (old sequence + 74, so `V041` and `V044`, which were never used, leave `TEL_UT_115` and `TEL_UT_118` unused). `LEGACY_ID_MAP` in `library/vars/test_case_vars.py` maps each old ID to its new one.

Every registered unit-test function has a stable ID in the range `TEL_UT_001`
through `TEL_UT_309`. `TEL_UT_001`–`TEL_UT_092`, `TEL_UT_140`–`TEL_UT_233`, `TEL_UT_250`–`TEL_UT_258` and `TEL_UT_268`–`TEL_UT_309` are mapped in
`library/vars/ut_test_case_vars.py`, and the cleanup sink IDs `TEL_UT_093`–`TEL_UT_139`
in `library/vars/test_case_vars.py`. `TEL_UT_137` is the multi-source VictoriaLogs
dependency test, which previously reused the `TEL_UT_102` entry, and `TEL_UT_138`–`TEL_UT_139`
are the two normalization tests that previously had no ID. Importing the registries fails if
an ID is used in both. Descriptive pytest function names remain unchanged.

| ID range | Test file | Coverage |
|----------|-----------|----------|
| `TEL_UT_001`–`TEL_UT_022` | `test_ome_func.py` | OME pipeline selection, Kafka configuration, safe API/PFX arguments, exported endpoints, and retry behavior |
| `TEL_UT_023`–`TEL_UT_028` | `test_ome_victoria_func.py` | Victoria metric timestamps, identifiers, disabled pipelines, and log parsing |
| `TEL_UT_029`–`TEL_UT_036` | `test_idrac_lifecycle.py` | iDRAC enable/disable routing, retained-state restore, status, and fresh Kafka-flow contracts |
| `TEL_UT_037`–`TEL_UT_039` | `test_sink_enablement.py` | Direct source targets and Vector-OME/Vector-LDMS derived sink enablement |
| `TEL_UT_040`–`TEL_UT_046` | `test_ome_lifecycle.py` | OME independent metrics/logs reconciliation, dependency validation, retained-state restore, isolation, and status contracts |
| `TEL_UT_047`–`TEL_UT_049` | `test_kafka_topic_lifecycle.py` | Non-destructive topic-manifest cleanup, enabled-source application, and readiness gating |
| `TEL_UT_050`–`TEL_UT_056` | `test_disabled_state_fvt.py` | Disabled workload detection, required shared-sink health, and PowerScale quiet-window probes |
| `TEL_UT_057`–`TEL_UT_061` | `test_project_name_validation.py` | `project_name` path-traversal rejection, vault path and log path containment |
| `TEL_UT_062`–`TEL_UT_066` | `test_input_validation_fail_closed.py` | Telemetry `validate_input` fails closed on unknown or empty tags |
| `TEL_UT_067` | `test_log_permissions.py` | Restricted Ansible log directory/file permissions (CWE-532) |
| `TEL_UT_068`–`TEL_UT_077`, `TEL_UT_300`–`TEL_UT_301`, `TEL_UT_307`–`TEL_UT_308` | `test_idrac_bmc_inventory.py` | iDRAC MySQL ↔ `bmc_group_data.csv` parity (missing, stale, wrong-pod, duplicate rows), CSV parsing by header (including `BMC_IPV6`), the expected address per BMC, the pod layout (a parent without a stored BMC keeps its pod), safe lifecycle BMC selection, and MySQL-only node deletion |
| `TEL_UT_078`–`TEL_UT_092` | `test_ldms_partial_deployment.py` | LDMS skips unhealthy Slurm nodes with warnings instead of failing the run, skips LDMS only without a usable munge key, reports skipped nodes in the status, and an LDMS-only run does not apply an empty VMPodScrape manifest |
| `TEL_UT_093`–`TEL_UT_109`, `TEL_UT_137` | `cleanup_sinks/test_cleanup_sinks_deps.py` | Cleanup sink dependency checking for Kafka, VictoriaMetrics, and VictoriaLogs |
| `TEL_UT_110`–`TEL_UT_119` | `cleanup_sinks/test_cleanup_sinks_shortform.py` | Cleanup sink short-form parameter syntax and normalization |
| `TEL_UT_120`–`TEL_UT_136`, `TEL_UT_138`–`TEL_UT_139` | `test_cleanup_sinks_parameter_normalization.py` | Parameter normalization logic for short-form sink arguments |
| `TEL_UT_155`–`TEL_UT_183` | `test_kafka_local_storage.py` | Kafka local-storage gate: capacity boundary (TC-UT-006), topology and anti-affinity rules (TC-UT-007), missing-disk errors, approved-map checksum and status files (ER-ORCH-011) |
| `TEL_UT_184`–`TEL_UT_202` | `test_kafka_local_storage_manifest.py` | Kafka manifest golden file on the switch-off path, local-path class/placement/security context, Boolean switch inputs, gate wiring, and the gate module end to end (ER-ORCH-011) |
| `TEL_UT_203`–`TEL_UT_209` | `test_image_digest_pinning.py` | `telemetry_packages.yml` images are digest-pinned; L2 validation rejects tag-only, `:latest` and malformed digests |
| `TEL_UT_210`–`TEL_UT_227` | `test_ome_feed_prerequisites.py` | OME source check for the telemetry and alert tests: the transfer history decides, with no PowerService, no monitored devices, opt-in AddDevices, and unreadable OME or Kafka never skipping |
| `TEL_UT_302`–`TEL_UT_306`, `TEL_UT_309` | `test_idrac_ipv6_dual_stack_files.py` | Real dual-stack `bmc_group_data.csv` (ER-TELE-001 TC-UT-003): unique-local IPv6 accepted, per-BMC IPv4 fallback, IPv4-only cluster, the orchestrator-generated file read by the telemetry parser with one address per BMC, and the real parser result rendered through the role's facts |
| `TEL_UT_228`–`TEL_UT_233` | `test_sfm_feed_prerequisites.py` | SFM source check for the transceiver metrics (skip when SFM's Prometheus holds none, fail when SFM has them but VictoriaMetrics does not or the probe cannot run) and the default metrics identity |
| `TEL_UT_290`–`TEL_UT_296` | `test_idrac_ipv6_role_flow.py` | `deploy_idrac_telemetry` dual-stack flow (ER-TELE-001 FR-4.1): one MySQL record per BMC across a family switch, delete-after-insert order, a failed switch keeping the previous record, the family change still reported on a rerun after a partial delete, restart after any delete, the report statement that the earlier record is not carried over, and the role reading only keys the parser returns on success |
| `TEL_UT_250`–`TEL_UT_258` | `test_ldms_ipv6_addresses.py` | LDMS dual-stack addresses (ER-TELE-001 TC-UT-002, FR-6.1): IPv4-only inventories untouched, IPv6 first for the aggregator-to-sampler connection only when proved from the pods (unbracketed literal), IPv6-only and `bindv6only=1` nodes skipped with a reason, invalid admin IPv6 reported, host map literals, LDMS internal communication kept on IPv4, and the `bindv6only` precheck limited to nodes with an admin IPv6 address. `TEL_UT_234`–`TEL_UT_249` are reserved for the iDRAC dual-stack tests |
| `TEL_UT_268`–`TEL_UT_289` | `test_idrac_ipv6_addresses.py` | iDRAC BMC addresses (ER-TELE-001 TC-UT-002, TC-UT-003, NFR-2): IPv6 allow-list (2000::/3 and fc00::/7) and canonical form, unusable IPv4 rejected, URL brackets, header-based parsing equal to the previous release for IPv4-only files, IPv6-first selection with IPv4 fallback and reasons, IPv4 fallback after IPv6 validation fails, `parse_bmc_group_data` failing on any invalid address with the line, column, value and check, and one CSV row per BMC when a dual-stack row is added or deleted by either address |
`test_ufm_lifecycle.py` (UFM reconciliation contracts) and `test_vault_in_memory_read.py` (vault handling in the input-validation module) have no `TEL_UT` ID yet, so they are not in the registry. Run them directly (see Execution).

## Test Categories

| Category | Description | Marker |
|----------|-------------|--------|
| OME Functions | OME pipeline selection, Kafka configuration, safe API/PFX arguments, exported endpoints, and retry behavior | ut |
| OME Victoria | Victoria metric timestamps, identifiers, disabled pipelines, and log parsing | ut |
| iDRAC Lifecycle | iDRAC enable/disable routing, retained-state restore, status, and fresh Kafka-flow contracts | ut |
| Sink Enablement | Direct source targets and Vector-OME/Vector-LDMS derived sink enablement | ut |
| Cleanup Sinks | Cleanup sink dependency checking, short-form parameter syntax, and parameter normalization | ut |
| Disabled-State FVT Helpers | Stopped workloads and required shared-sink health | ut |
| Input Validation Fail-Closed | Unknown, mixed, and empty tag rejection | ut |
| Project Name and Path Validation | `project_name` traversal rejection, vault path and log path containment | ut |
| Log Permissions | Restricted Ansible log directory and file permissions | ut |
| iDRAC BMC Inventory | MySQL ↔ CSV parity, CSV parsing, lifecycle BMC selection, MySQL-only deletion | ut |
| LDMS Partial Deployment | Unhealthy Slurm nodes are skipped and reported without failing the run | ut |

## Test Case Registry

### OME Functions (TEL_UT_001–TEL_UT_022)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_001 | OME polling timeouts | ut |
| TEL_UT_002 | OME pipeline context selects metrics channel | ut |
| TEL_UT_002 | OME pipeline context selects logs channel | ut |
| TEL_UT_002 | OME pipeline context selects metrics channel (redundant) | ut |
| TEL_UT_002 | OME pipeline context selects logs channel (redundant) | ut |
| TEL_UT_003 | Configure OME reconciles connection errors | ut |
| TEL_UT_004 | Configure OME retries transient errors | ut |
| TEL_UT_005 | Configure OME accepts spontaneous reconnections | ut |
| TEL_UT_006 | Configure OME stops on authentication failure | ut |
| TEL_UT_007 | Configure OME stops on action handler failure | ut |
| TEL_UT_008 | Configure OME stops at polling timeout | ut |
| TEL_UT_009 | Configure OME retries transient errors (redundant) | ut |
| TEL_UT_010 | OME forwarder actions require destination | ut |
| TEL_UT_011 | OME API values use testinfra queries | ut |
| TEL_UT_012 | OME PFX secret uses testinfra queries | ut |
| TEL_UT_013 | OME connectivity stops on empty endpoints | ut |
| TEL_UT_014 | OME connectivity recognizes both endpoints | ut |
| TEL_UT_015 | Get OME forwarder config reads from OME | ut |
| TEL_UT_016 | External Kafka details reject host without port | ut |
| TEL_UT_017 | External Kafka details accept host:port | ut |
| TEL_UT_018 | External Kafka playbook suppresses TLS when no cert | ut |
| TEL_UT_019 | External Kafka playbook reports TLS when cert present | ut |
| TEL_UT_020 | OME topics retry until all topics present | ut |
| TEL_UT_021 | OME topics accepts expected subset | ut |
| TEL_UT_022 | OME data retries for delayed reconnections | ut |

### OME Victoria Functions (TEL_UT_023–TEL_UT_028)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_023 | Collect metric results uses original metric names | ut |
| TEL_UT_024 | Collect metric results keeps metric names | ut |
| TEL_UT_025 | Verify metrics normalizes custom OME identifier | ut |
| TEL_UT_026 | Verify logs skips when bridge is disabled | ut |
| TEL_UT_027 | Parse log timestamp accepts ISO and nanoseconds | ut |
| TEL_UT_028 | Extract log fields returns readable names | ut |

### iDRAC Lifecycle (TEL_UT_029–TEL_UT_036)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_029 | iDRAC enable/disable routing (enable) | ut |
| TEL_UT_030 | iDRAC enable/disable routing (disable) | ut |
| TEL_UT_031 | iDRAC enable/disable routing (re-enable) | ut |
| TEL_UT_032 | iDRAC retained-state restore | ut |
| TEL_UT_033 | iDRAC status verification | ut |
| TEL_UT_034 | iDRAC fresh Kafka-flow contracts (enable) | ut |
| TEL_UT_035 | iDRAC fresh Kafka-flow contracts (disable) | ut |
| TEL_UT_036 | iDRAC fresh Kafka-flow contracts (re-enable) | ut |

### Sink Enablement (TEL_UT_037–TEL_UT_039)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_037 | Direct source targets enablement | ut |
| TEL_UT_038 | Vector-OME derived sink enablement | ut |
| TEL_UT_039 | Vector-LDMS derived sink enablement | ut |

### OME Lifecycle (TEL_UT_040–TEL_UT_046)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_040 | Full deploy always invokes OME playbook | ut |
| TEL_UT_041 | OME dependency validation precedes deployment | ut |
| TEL_UT_042 | All OME channel combinations respected | ut |
| TEL_UT_043 | OME disable is idempotent and non-destructive | ut |
| TEL_UT_044 | OME restore reconciles configuration changes | ut |
| TEL_UT_045 | OME disabled forwarders protect against accidental cleanup | ut |
| TEL_UT_046 | OME status reports each channel as deployed or disabled | ut |

### Kafka Topic Lifecycle (TEL_UT_047–TEL_UT_049)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_047 | Disabled sources remove only their topics | ut |
| TEL_UT_048 | Topic deployment never discovers external topics | ut |
| TEL_UT_049 | Topic readiness wait is limited and fails fast | ut |

### Disabled-State FVT Helpers (TEL_UT_050–TEL_UT_056)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_050 | Retained zero-replica workload is stopped | ut |
| TEL_UT_051 | Remaining disabled-source pod fails verification | ut |
| TEL_UT_052 | Only configured shared sinks are required | ut |
| TEL_UT_053 | Vector agent cannot satisfy the shared-agent check | ut |
| TEL_UT_054 | PowerScale quiet-window metrics count fresh samples | ut |
| TEL_UT_055 | PowerScale test event carries a unique marker | ut |
| TEL_UT_056 | PowerScale VL query matches only its marker | ut |

### Project Name and Path Validation (TEL_UT_057–TEL_UT_061)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_057 | Valid project names are accepted | ut |
| TEL_UT_058 | Invalid project names are rejected (traversal, absolute paths, embedded `/`, empty) | ut |
| TEL_UT_059 | Vault path rejects traversal | ut |
| TEL_UT_060 | Vault path accepts a valid project | ut |
| TEL_UT_061 | Log path symlink containment | ut |

### Input Validation Fail-Closed (TEL_UT_062–TEL_UT_066)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_062 | Unknown tag alone is rejected | ut |
| TEL_UT_063 | Known tag with unknown tag is rejected | ut |
| TEL_UT_064 | Empty tag list is rejected | ut |
| TEL_UT_065 | Valid tag reaches file validation | ut |
| TEL_UT_066 | Supported tags cover public and play tags | ut |

### Ansible Log Permissions (TEL_UT_067)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_067 | Ansible log dir/files are restricted | ut |

Credential `no_log` checks are CI tooling outside this suite, so they are not
registered here.

### iDRAC BMC Inventory (TEL_UT_068–TEL_UT_077)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_068 | Empty pod whose BMC is only "reported unsupported" passes with warning | ut |
| TEL_UT_069 | CSV BMC missing from MySQL and not reported unsupported fails | ut |
| TEL_UT_070 | BMC deleted from CSV but left in MySQL fails | ut |
| TEL_UT_071 | BMC registered in the wrong pod fails | ut |
| TEL_UT_072 | Zero registered BMCs fails even when all are reported unsupported | ut |
| TEL_UT_073 | Duplicate rows, failed MySQL queries and non-running pods fail | ut |
| TEL_UT_074 | CSV parser matches the deploy-time parser | ut |
| TEL_UT_075 | idrac_nft_bmc_ip validation (in CSV, registered, keeps pod layout) | ut |
| TEL_UT_076 | Node deletion only removes MySQL rows (no Redfish change) | ut |
| TEL_UT_077 | idrac_nft_bmc_ip config parsing and IPv4 validation | ut |
| TEL_UT_300 | CSV parser reads `BMC_IPV4`/`BMC_IPV6` by name and keeps IPv6-only rows | ut |
| TEL_UT_301 | Expected MySQL address follows the family listed in the iDRAC report | ut |
| TEL_UT_307 | A parent whose only BMC is an unselected IPv6-only BMC keeps its pod ordinal | ut |
| TEL_UT_308 | The pod layout of an IPv4-only file is unchanged | ut |

### iDRAC Dual-Stack Role Flow (TEL_UT_290–TEL_UT_296)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_290 | A family switch replaces the MySQL record only after the new address is inserted | ut |
| TEL_UT_291 | A failed switch keeps the previous MySQL record | ut |
| TEL_UT_292 | IPv4 fallback before insert, delete after insert, restart after any delete | ut |
| TEL_UT_293 | The report lists the family per BMC and states that the earlier record is not carried over | ut |
| TEL_UT_294 | A rerun after a partial delete still reports the family change | ut |
| TEL_UT_295 | The role's parser-result facts render with only the keys a successful parse returns | ut |
| TEL_UT_296 | No role file uses the removed `invalid_entries` result | ut |

### LDMS Partial Deployment (TEL_UT_078–TEL_UT_092)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_078 | Precheck records SSH/slurmd failures as warnings (with pause) instead of failing | ut |
| TEL_UT_079 | Precheck passes cleanly when healthy and flags an unusable control node | ut |
| TEL_UT_080 | Precheck fails only on structural inventory errors | ut |
| TEL_UT_081 | Precheck-flagged node is skipped even when sinfo still reports it healthy | ut |
| TEL_UT_082 | Aggregator still deploys (full host map) when all compute nodes are down | ut |
| TEL_UT_083 | LDMS skipped with warning when no control node has a munge key | ut |
| TEL_UT_084 | Unreachable first control node is bypassed; sinfo failure is non-fatal | ut |
| TEL_UT_085 | Nodes not responsive in sinfo are reported, not fatal | ut |
| TEL_UT_086 | Deploy inventory has no fatal per-node checks | ut |
| TEL_UT_087 | Aggregator block is guarded by munge availability | ut |
| TEL_UT_088 | Host map renders the all-node fallback | ut |
| TEL_UT_089 | Sampler failures are rescued and reported | ut |
| TEL_UT_090 | LDMS status is skipped (not failed) without a munge key | ut |
| TEL_UT_091 | telemetry_status.yml lists skipped nodes, reasons and warnings | ut |
| TEL_UT_092 | LDMS-only run renders no VMPodScrape object, so the apply is skipped | ut |

### iDRAC BMC Addresses (TEL_UT_268–TEL_UT_289)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_268 | Only global (2000::/3) and unique-local (fc00::/7) IPv6 are accepted; other ranges, zone IDs and junk are rejected | ut |
| TEL_UT_269 | IPv6 is stored in canonical form and bracketed in URLs | ut |
| TEL_UT_270 | An IPv4-only file selects exactly what the previous positional parser produced | ut |
| TEL_UT_271 | Column order and the `BMC_IPV4` alias do not change the result | ut |
| TEL_UT_272 | A missing required column fails and names the column | ut |
| TEL_UT_273 | `parse_bmc_group_data` fails on an invalid address before any selection | ut |
| TEL_UT_274 | A dual-stack BMC uses exactly one address, IPv6 first, with the fallback reason | ut |
| TEL_UT_275 | IPv6-only and IPv4-only BMCs are selected or reported unselected | ut |
| TEL_UT_276 | Validation falls back to IPv4 when the IPv6 address fails | ut |
| TEL_UT_277 | When both families fail, the selected address keeps its failure category | ut |
| TEL_UT_278 | The parser reports each invalid address with its line, column and value | ut |
| TEL_UT_279 | Every invalid address (IPv4 and IPv6 column) is listed in one failure | ut |
| TEL_UT_280 | A valid dual-stack file is parsed without warnings | ut |
| TEL_UT_281 | An IPv4-only file keeps the previous result; a missing file or column fails | ut |
| TEL_UT_282 | An unreachable IPv6-only BMC is unselected with `ipv6_unreachable_from_pods` | ut |
| TEL_UT_283 | Global and unique-local IPv6 addresses are accepted | ut |
| TEL_UT_284 | Loopback, unspecified, link-local, multicast, reserved and broadcast IPv4 and `localhost` are rejected | ut |
| TEL_UT_285 | Private and documentation IPv4 addresses and hostnames keep being accepted | ut |
| TEL_UT_286 | A dual-stack row is deleted by its IPv4 or its IPv6 address | ut |
| TEL_UT_287 | An address that is in no column deletes nothing | ut |
| TEL_UT_288 | Adding an address that is already in either column creates no second row | ut |
| TEL_UT_289 | IPv4-only rows are added and deleted as before | ut |

### Cleanup Sinks Dependency Checking (TEL_UT_093–TEL_UT_109, TEL_UT_137)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_093 | Kafka cleanup allowed when no dependent sources | ut |
| TEL_UT_094 | Kafka cleanup blocked by dependent source | ut |
| TEL_UT_095 | Kafka cleanup blocked by multiple sources | ut |
| TEL_UT_096 | Kafka volumes preserved by default | ut |
| TEL_UT_097 | Kafka volumes deleted with delete_sinks_volume=true | ut |
| TEL_UT_098 | VictoriaMetrics cleanup allowed | ut |
| TEL_UT_099 | VictoriaMetrics cleanup blocked | ut |
| TEL_UT_100 | VictoriaMetrics cleanup blocked by multiple sources | ut |
| TEL_UT_101 | VictoriaLogs cleanup allowed | ut |
| TEL_UT_102 | VictoriaLogs cleanup blocked | ut |
| TEL_UT_137 | VictoriaLogs cleanup blocked by multiple sources | ut |
| TEL_UT_103 | Sinks preserved on dependency check failure | ut |
| TEL_UT_104 | Unrelated sources do not block cleanup | ut |
| TEL_UT_105 | Repeated sink cleanup is idempotent | ut |
| TEL_UT_106 | Selective cleanup does not affect other sinks | ut |
| TEL_UT_107 | Volumes protected during blocked cleanup | ut |
| TEL_UT_108 | All-or-nothing — blocked sink prevents cleanup of others | ut |
| TEL_UT_109 | Playbook fails when sinks are blocked | ut |

### Cleanup Sinks Short-Form Parameters (TEL_UT_110–TEL_UT_119)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_110 | Short-form parameter -e kafka | ut |
| TEL_UT_111 | Comma-separated -e kafka,victoria_metrics | ut |
| TEL_UT_112 | All three sinks -e kafka,victoria_metrics,victoria_logs | ut |
| TEL_UT_113 | Separate flags -e kafka -e victoria_metrics | ut |
| TEL_UT_114 | Short-form and explicit form equivalence | ut |
| TEL_UT_116 | Actual resource cleanup for all sinks | ut |
| TEL_UT_117 | Dependency checking with short-form | ut |
| TEL_UT_119 | Volume preservation with short-form | ut |

### Cleanup Sinks Parameter Normalization (TEL_UT_120–TEL_UT_136, TEL_UT_138–TEL_UT_139)

| TC ID | Test | Marker |
|-------|------|--------|
| TEL_UT_120 | Single sink Kafka normalization | ut |
| TEL_UT_121 | Single sink VictoriaMetrics normalization | ut |
| TEL_UT_122 | Comma-separated normalization | ut |
| TEL_UT_123 | Comma-separated all three sinks | ut |
| TEL_UT_124 | Explicit form no change | ut |
| TEL_UT_125 | Separate flags normalization | ut |
| TEL_UT_126 | Case insensitive Kafka | ut |
| TEL_UT_127 | Case insensitive VictoriaMetrics | ut |
| TEL_UT_128 | Whitespace in comma-separated | ut |
| TEL_UT_138 | Invalid sink name is not normalized | ut |
| TEL_UT_139 | Mixed valid and invalid sink names are not normalized | ut |
| TEL_UT_129 | Other flags unchanged | ut |
| TEL_UT_130 | Multiple -e flags normalization | ut |
| TEL_UT_131 | Empty value after -e | ut |
| TEL_UT_132 | Normalization preserves order | ut |
| TEL_UT_133 | Valid sink names | ut |
| TEL_UT_134 | Invalid sink names | ut |
| TEL_UT_135 | Marker variable null default | ut |
| TEL_UT_136 | Short-form detection logic | ut |

## Execution

```bash
# Run all UT tests
cd /root/automation_testing/omnia/test/telemetry
./run_validation.sh ut_telemetry verify

# Run specific test file
pytest ut/test_ome_func.py -v
pytest ut/test_ome_victoria_func.py -v
pytest ut/test_idrac_lifecycle.py -v
pytest ut/test_sink_enablement.py -v
pytest ut/cleanup_sinks/test_cleanup_sinks_deps.py -v
pytest ut/cleanup_sinks/test_cleanup_sinks_shortform.py -v
pytest ut/test_cleanup_sinks_parameter_normalization.py -v
pytest ut/test_input_validation_fail_closed.py -v
pytest ut/test_log_permissions.py -v
pytest ut/test_idrac_bmc_inventory.py -v
pytest ut/test_project_name_validation.py -v
pytest ut/test_ldms_partial_deployment.py -v
pytest ut/test_ufm_lifecycle.py -v
pytest ut/test_vault_in_memory_read.py -v   # run in its own process: it shares a module name with repo_manager

# Run with coverage
pytest ut/ --cov=src/telemetry --cov-report=html

# Run with verbose output
pytest ut/ -vv -s
```

## Expected Results

The registered UT tests should **PASS**. Cleanup-sink tests skip when their
dependencies are not running, which is expected. Pass and skip totals depend on the
environment, so take them from the run's summary.

```
OME Functions (TEL_UT_001–TEL_UT_022): 22/22 PASS
OME Victoria (TEL_UT_023–TEL_UT_028): 6/6 PASS
iDRAC Lifecycle (TEL_UT_029–TEL_UT_036): 8/8 PASS
Sink Enablement (TEL_UT_037–TEL_UT_039): 3/3 PASS
OME Lifecycle (TEL_UT_040–TEL_UT_046): 7/7 PASS
Kafka Topic Lifecycle (TEL_UT_047–TEL_UT_049): 3/3 PASS
Disabled-State FVT Helpers (TEL_UT_050–TEL_UT_056): 7/7 PASS
Project Name and Path Validation (TEL_UT_057–TEL_UT_061): 5/5 PASS
Input Validation Fail-Closed (TEL_UT_062–TEL_UT_066): 5/5 PASS
Ansible Log Permissions (TEL_UT_067): 1/1 PASS
iDRAC BMC Inventory (TEL_UT_068–TEL_UT_077): 10/10 PASS
Cleanup Sinks Dependency Checking (TEL_UT_093–TEL_UT_109): skipped when no dependencies are running (expected)
Cleanup Sinks Short-Form Parameters (TEL_UT_110–TEL_UT_119): skipped when no dependencies are running (expected)
Cleanup Sinks Parameter Normalization (TEL_UT_120–TEL_UT_136): 17/17 PASS
```

## Related Documentation

- See `../fvt/README.md` for FVT test case registry
- See `../nft/README.md` for NFT test case registry
- See `../README.md` for overall test automation documentation
