# Orchestrator Functional Verification Tests

The FVT tree follows the supported Orchestrator lifecycle. Each lifecycle owns
one execution case and one or more independent verification suites. Test files
contain case selection and ordering; reusable behavior belongs in
`library/functions`, messages in `library/messages`, and immutable commands
and IDs in `library/vars`.

## Test-case identification

IDs use this format:

```text
ORCH_FVT_<LIFECYCLE>_<TYPE><NUMBER>
```

- `E` identifies a product execution case.
- `V` identifies a verification case.
- IDs and titles are registered centrally in
  `library/vars/test_case_vars.py`.
- File names and pytest function names may change without changing a public
  test-case ID.

## Lifecycle registry

| Lifecycle | Execution ID | Verification IDs | Suites |
|---|---|---|---|
| `precheck` | `ORCH_FVT_PRECHECK_E001` | `V001`–`V012`, `V100`–`V105`, `V107`–`V117` | `environment`, `oim_readiness`, `storage`, `dependencies`, `inputs` |
| `prepare` | `ORCH_FVT_PREPARE_E001` | `V001`–`V007`, `V009`–`V011`, `V013` | `openchami`, `network`, `openldap` |
| `provision` | `ORCH_FVT_PROVISION_E001` | `V001`–`V010` | `openchami` |
| `pxeboot` | `ORCH_FVT_PXEBOOT_E001` | `V001`–`V115`, `V117`–`V128`, `V200`–`V206`, `V208`–`V227`, `V300`–`V311`, `V400`–`V429`, `V500`–`V525`, `V600`–`V621`, `V700`–`V716` | see `SUITES` in `library/vars/domain_vars.py` |
| `cleanup` | `ORCH_FVT_CLEANUP_E001` | `V001`–`V010` | `openchami`, `openldap`, `slurm`, `kubernetes`, `artifacts`, `credentials`, `nfs_shares` |

The detailed tables below are the authoritative inventory. Each test's
`Order` defines execution sequence independently of its stable public ID, so
files and functions can be reorganized without renumbering IDs.

### Retired and reassigned IDs

Retired IDs are never reused.

| Test | Previous ID | Current ID | Reason |
|---|---|---|---|
| `test_external_ldap_proxy` | `ORCH_FVT_PREPARE_V008` (retired) | `ORCH_FVT_PXEBOOT_V524` | Moved from prepare to the pxeboot `slurm_ldap` suite. |
| `test_external_ldap_backend` | `ORCH_FVT_PREPARE_V012` (retired) | `ORCH_FVT_PXEBOOT_V525` | Moved from prepare to the pxeboot `slurm_ldap` suite. |
| `test_kubernetes_configured_versions` | `ORCH_FVT_PXEBOOT_V101` (duplicate) | `ORCH_FVT_PXEBOOT_V519` | V101 remains with `test_mount_config_mount_point`, which registered it first. |
| `test_kubernetes_local_etcd_provisioning` | `ORCH_FVT_PXEBOOT_V102` (duplicate) | `ORCH_FVT_PXEBOOT_V520` | V102 remains with `test_mount_config_volume_mounted`. |
| `test_kubernetes_nfs_provisioner_contract` | `ORCH_FVT_PXEBOOT_V103` (duplicate) | `ORCH_FVT_PXEBOOT_V521` | V103 remains with `test_mount_config_mount_options`. |
| `test_dcgm_cuda_validation` | `ORCH_FVT_PXEBOOT_V501` (duplicate) | `ORCH_FVT_PXEBOOT_V522` | V501 remains with `test_slurm_node_add`, which registered it first. |
| `test_hpc_benchmarks_prerequisites` | `ORCH_FVT_PXEBOOT_V095` (duplicate) | `ORCH_FVT_PXEBOOT_V225` | V095 remains with `test_additional_cloud_init_smd_groups`, which registered it first. |
| `test_hpc_benchmarks_staging_fingerprint_idempotency` | `ORCH_FVT_PXEBOOT_V096` (duplicate) | `ORCH_FVT_PXEBOOT_V226` | V096 remains with `test_additional_cloud_init_metadata_groups`. |
| `test_hpc_benchmarks_concurrent_staging` | `ORCH_FVT_PXEBOOT_V097` (duplicate) | `ORCH_FVT_PXEBOOT_V227` | V097 remains with `test_node_architecture`. |
| `test_hpc_benchmarks_per_tool_staging_report` | `ORCH_FVT_PXEBOOT_V207` (retired) | None | Removed upstream in #5491; staging is exercised by `test_hpc_benchmarks_run_staging` and the fingerprint idempotency case. |

### Omnia 2.2 Kubernetes etcd and reboot traceability

The 2.2 `molecule/kubernetes` cases below are covered by these 2.3 cases.
2.3 performs one reboot per recovery case and reports every 2.2 step as a
named field of that case instead of sharing state between tests.

| 2.2 test | 2.3 test | 2.3 ID | Covered by |
|---|---|---|---|
| `test_tc_f03_disk_partitioning` | `test_kubernetes_local_etcd_provisioning` | `ORCH_FVT_PXEBOOT_V520` | GPT partition table on the selected disk, which is not the root disk |
| `test_tc_f04_filesystem_creation` | `test_kubernetes_local_etcd_integrity` | `ORCH_FVT_PXEBOOT_V015` | ext4 filesystem labelled `etcd_data` |
| `test_tc_f05_fstab_update_and_mount` | `test_kubernetes_local_etcd_integrity` | `ORCH_FVT_PXEBOOT_V015` | One UUID-based fstab entry and an active mount |
| `test_tc_f06_etcd_configuration_to_local_disk` | `test_kubernetes_local_etcd`, `test_kubernetes_local_etcd_integrity` | `ORCH_FVT_PXEBOOT_V014`, `V015` | Non-NFS ext4 mount, `etcd:etcd 700`, and the etcd manifest data directory |
| `test_tc_f01_boss_card_detection`, `test_tc_f07_fallback_disk_detection` | `test_kubernetes_local_etcd_provisioning` | `ORCH_FVT_PXEBOOT_V520` | BOSS disk selected when present, otherwise a fallback non-root disk, and the selection is logged |
| `test_tc_f08_first_boot_disk_setup` | `test_kubernetes_local_etcd_provisioning` | `ORCH_FVT_PXEBOOT_V520` | Both scripts executable and this boot's script finished with `DONE` |
| `test_tc_f10_ssd_disk_support`, `test_tc_f11_hdd_disk_support`, `test_tc_f12_nvme_disk_support` | `test_kubernetes_local_etcd_media` | `ORCH_FVT_PXEBOOT_V523` | Every control plane uses the `expected_etcd_disk_media` media |
| `test_etcd_reboot_control_plane`, `test_etcd_wait_node_online`, `test_etcd_wait_cloud_init` | `test_kubernetes_local_etcd_recovery` | `ORCH_FVT_PXEBOOT_V021` | Reboot, new boot ID, and cloud-init completion |
| `test_tc_f09_subsequent_boot_post_reboot` | `test_kubernetes_local_etcd_recovery` | `ORCH_FVT_PXEBOOT_V021` | `etcd-fstab-update.sh` finished with `DONE` on the new boot and `etcd-disk-setup.sh` did not run again |
| `test_tc_f05_fstab_mount_post_reboot`, `test_tc_f06_etcd_local_disk_post_reboot` | `test_kubernetes_local_etcd_recovery` | `ORCH_FVT_PXEBOOT_V021` | Local-etcd integrity after reboot and unchanged mount source and UUID |
| `test_etcd_cluster_health_post_reboot` | `test_kubernetes_local_etcd_recovery`, `test_kubernetes_control_plane_recovery` | `ORCH_FVT_PXEBOOT_V021`, `V022` | Every etcd endpoint healthy within `ETCD_HEALTH_WAIT_TIMEOUT_SECONDS` |
| `test_reboot_vip_control_plane`, `test_verify_vip_failover` | `test_kubernetes_control_plane_recovery` | `ORCH_FVT_PXEBOOT_V022` | VIP owner rebooted and the VIP moves to exactly one other control plane |
| `test_verify_cloud_init_after_reboot` | `test_kubernetes_control_plane_recovery` | `ORCH_FVT_PXEBOOT_V022` | Cloud-init completes on the rebooted node |
| `test_verify_node_ready_after_reboot` | `test_kubernetes_control_plane_recovery` | `ORCH_FVT_PXEBOOT_V022` | Rebooted node returns to Ready, observed from another control plane |

## Execution order blocks

The default non-cleanup lifecycle is:

```text
precheck -> prepare -> provision -> pxeboot
```

Every `@pytest.mark.order` value lies in its suite's block, defined by
`TEST_ORDER_BLOCKS` in `library/vars/test_case_vars.py`:

```text
order = lifecycle base + suite slot * 100 + position in suite
```

| Lifecycle | Base | Block of the execution case |
|---|---:|---:|
| `precheck` | 10000 | 10000 |
| `prepare` | 20000 | 20000 |
| `provision` | 30000 | 30000 |
| `pxeboot` | 40000 | 40000 |
| `cleanup` | 50000 | 50000 |
| `validate` | 70000 | 70000 |
| NFT | 60000 | — |

Each suite owns 100 numbers, so a new test takes the next free number in its
own suite and never renumbers another suite. A new suite appends a block.
Suites run in dependency order: reachability and node state first, then
cluster health, temporary workloads, storage contracts such as
`vast_storage`, and finally the reboot, drain, and node-removal suites
(`kubernetes_recovery`, `slurm_recovery`, `slurm_lifecycle`). Within a suite,
reboot and destructive cases come last. Never reuse an order value.

Cleanup is never part of an implicit lifecycle run.

## Precheck test cases

These cases execute and verify OIM identity and readiness, selected storage, dependency outputs, required inputs, boot artifacts, and published repositories.

### Lifecycle execution

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 10000 | `ORCH_FVT_PRECHECK_E001` | `test_deploy_precheck` | `root` | `deploy`, `sanity` | Run ``orchestrator.yml --tags precheck`` exactly once. | The selected Orchestrator lifecycle exits successfully. |

### Environment (`environment`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 10101 | `ORCH_FVT_PRECHECK_V001` | `test_precheck_hostname_domain` | `environment` | `sanity` | Require the host identity to match omnia.env exactly. | Every required item satisfies the stated condition. |
| 10102 | `ORCH_FVT_PRECHECK_V002` | `test_precheck_admin_ipv4` | `environment` | `sanity` | Require the configured administrative IPv4 on a global interface. | Every required item satisfies the stated condition. |

### OIM readiness (`oim_readiness`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 10201 | `ORCH_FVT_PRECHECK_V100` | `test_oim_cpu_threshold` | `oim_readiness` | `sanity` | Require OIM CPU core count to meet the configured minimum. | Every required item satisfies the stated condition. |
| 10202 | `ORCH_FVT_PRECHECK_V101` | `test_oim_memory_threshold` | `oim_readiness` | `sanity` | Require OIM memory to meet the configured minimum. | Every required item satisfies the stated condition. |
| 10203 | `ORCH_FVT_PRECHECK_V102` | `test_oim_disk_threshold` | `oim_readiness` | `sanity` | Require OIM root filesystem to meet the configured minimum. | Every required item satisfies the stated condition. |
| 10204 | `ORCH_FVT_PRECHECK_V103` | `test_oim_pxe_nic_present` | `oim_readiness` | `sanity` | Require the configured admin NIC to exist and be UP. | Every required item satisfies the stated condition. |
| 10205 | `ORCH_FVT_PRECHECK_V104` | `test_oim_public_nic_present` | `oim_readiness` | `sanity` | Require the public/default-route NIC to exist and be UP. | Every required item satisfies the stated condition. |
| 10206 | `ORCH_FVT_PRECHECK_V105` | `test_oim_pxe_nic_ipv4` | `oim_readiness` | `sanity` | Require the admin NIC to carry the configured IPv4 address. | Every required item satisfies the stated condition. |
| 10207 | `ORCH_FVT_PRECHECK_V107` | `test_oim_ssh_preflight` | `oim_readiness` | `sanity` | Require passwordless SSH from OIM to a mapped target node. | Every required item satisfies the stated condition. |
| 10208 | `ORCH_FVT_PRECHECK_V108` | `test_oim_internet_reachability` | `oim_readiness` | `sanity` | Require internet reachability when not in air-gapped mode. | Every required item satisfies the stated condition. |
| 10209 | `ORCH_FVT_PRECHECK_V109` | `test_oim_os_version` | `oim_readiness` | `sanity` | Require the OIM OS to match the expected distribution and version. | Every required item satisfies the stated condition. |
| 10210 | `ORCH_FVT_PRECHECK_V110` | `test_neg_cpu_below_threshold` | `oim_readiness` | `negative` | Detect failure when CPU threshold exceeds actual cores. | The expected rejection occurs and no prohibited state is accepted. |
| 10211 | `ORCH_FVT_PRECHECK_V111` | `test_neg_memory_below_threshold` | `oim_readiness` | `negative` | Detect failure when memory threshold exceeds actual RAM. | The expected rejection occurs and no prohibited state is accepted. |
| 10212 | `ORCH_FVT_PRECHECK_V112` | `test_neg_disk_below_threshold` | `oim_readiness` | `negative` | Detect failure when disk threshold exceeds actual capacity. | The expected rejection occurs and no prohibited state is accepted. |
| 10213 | `ORCH_FVT_PRECHECK_V113` | `test_neg_pxe_nic_missing` | `oim_readiness` | `negative` | Detect failure when a nonexistent NIC name is checked. | The expected rejection occurs and no prohibited state is accepted. |
| 10214 | `ORCH_FVT_PRECHECK_V114` | `test_neg_pxe_public_overlap` | `oim_readiness` | `negative` | Detect overlap when PXE NIC is forced to match the public NIC. | The expected rejection occurs and no prohibited state is accepted. |
| 10215 | `ORCH_FVT_PRECHECK_V115` | `test_neg_internet_airgapped` | `oim_readiness` | `negative` | Verify air-gapped mode passes even without internet. | The expected rejection occurs and no prohibited state is accepted. |
| 10216 | `ORCH_FVT_PRECHECK_V116` | `test_neg_ssh_unreachable_target` | `oim_readiness` | `negative` | Detect SSH failure to a bogus target address. | The expected rejection occurs and no prohibited state is accepted. |
| 10217 | `ORCH_FVT_PRECHECK_V117` | `test_neg_os_version_mismatch` | `oim_readiness` | `negative` | Detect failure when expected OS version does not match actual. | The expected rejection occurs and no prohibited state is accepted. |

Every check is read-only. `ORCH_FVT_PRECHECK_V107` is skipped while the mapped
node does not answer on port 22 (typically before PXE boot; the skip reason
also names a down sshd); a node that answers on SSH but refuses the key still
fails. Thresholds default to CPU >= 4,
RAM >= 16 GB, and root disk >= 100 GB. Negative cases use the unattainable inputs in
`OIM_NEGATIVE_INPUTS` (`library/vars/precheck_vars.py`) and pass only when
the checker rejects them with an actionable error.

### Storage (`storage`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 10301 | `ORCH_FVT_PRECHECK_V003` | `test_precheck_nfs_servers` | `storage` | `sanity` | Require every mapping-selected NFS server to answer ICMP from the OIM. | Every required item satisfies the stated condition. |
| 10302 | `ORCH_FVT_PRECHECK_V008` | `test_mount_missing_mount_point` | `storage` | `mount_config`, `negative` | TC-CI-NEG-001: Every mount entry must have a valid absolute mount_point. | The expected rejection occurs and no prohibited state is accepted. |
| 10303 | `ORCH_FVT_PRECHECK_V009` | `test_mount_missing_targeting` | `storage` | `mount_config`, `negative` | TC-CI-NEG-002: Every mount entry must have targeting (prefix or groups). | The expected rejection occurs and no prohibited state is accepted. |
| 10304 | `ORCH_FVT_PRECHECK_V010` | `test_mount_invalid_mount_params` | `storage` | `mount_config`, `negative` | TC-CI-NEG-003: mount_params must reference an existing profile. | The expected rejection occurs and no prohibited state is accepted. |
| 10305 | `ORCH_FVT_PRECHECK_V011` | `test_mount_missing_source` | `storage` | `mount_config`, `negative` | TC-CI-NEG-004: Every mount entry must have a non-empty source. | The expected rejection occurs and no prohibited state is accepted. |
| 10306 | `ORCH_FVT_PRECHECK_V012` | `test_mount_node_key_without_mount_point` | `storage` | `mount_config`, `negative` | TC-CI-NEG-005: node_mount_point is mandatory when node_key is set. | The expected rejection occurs and no prohibited state is accepted. |

The NFS case mirrors the production mount-selection contract. It evaluates
`functional_group_prefix` against mapped functional groups, evaluates
`groups` against mapped PXE `GROUP_NAME` values, and excludes the stock
`vast_storage` entry unless `omnia_config.yml` selects it.

### Dependencies (`dependencies`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 10401 | `ORCH_FVT_PRECHECK_V004` | `test_precheck_dependencies` | `dependencies` | `sanity` | Require both configured/default dependency outputs to be usable. | Every required item satisfies the stated condition. |
| 10402 | `ORCH_FVT_PRECHECK_V006` | `test_precheck_s3_artifacts` | `dependencies` | `sanity` | Require every kernel, initrd, and rootfs artifact to be reachable. | Every required item satisfies the stated condition. |
| 10403 | `ORCH_FVT_PRECHECK_V007` | `test_precheck_repositories` | `dependencies` | `sanity` | Require every published RPM and file repository to be reachable. | Every required item satisfies the stated condition. |

### Inputs (`inputs`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 10501 | `ORCH_FVT_PRECHECK_V005` | `test_precheck_inputs` | `inputs` | `sanity` | Require every source-selected Orchestrator input to be non-empty. | Every required item satisfies the stated condition. |

### IPoIB inputs (`ipoib_inputs`)

Each case clones the active project input (credentials excluded) into a
scratch `omnia_fvt_ipoib_<random>` project, writes one changed input, runs
`orchestrator.yml --tags validate` against the clone, and removes it. Errors
from a baseline run of the unmodified clone are subtracted; a rejection case
passes only when a new error contains every cataloged product message
fragment. The active project input is never modified.

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 10601 | `ORCH_FVT_PRECHECK_V801` | `test_ipoib_input_ipv4_only_ignores_ipv6_subnet` | `ipoib_inputs` | `ipoib` | Accept ipv4-only IPoIB mode with ipv6_subnet configured. | TC-FVT-028: ipv4-only with ipv6_subnet set raises no IB error. |
| 10602 | `ORCH_FVT_PRECHECK_V802` | `test_ipoib_input_mode_defaults_to_ipv4_only` | `ipoib_inputs` | `ipoib` | Accept omitted ib_addr_mode as ipv4-only. | TC-FVT-028/TC-FVT-003: omitted ib_addr_mode is accepted as ipv4-only. |
| 10603 | `ORCH_FVT_PRECHECK_V803` | `test_ipoib_input_dual_stack_accepted` | `ipoib_inputs` | `ipoib` | Accept dual-stack with IPv4 and IPv6 allocations. | TC-FVT-001/028: dual-stack with IPv4 and IPv6 allocations is accepted. |
| 10604 | `ORCH_FVT_PRECHECK_V804` | `test_ipoib_input_empty_ib_columns_skipped` | `ipoib_inputs` | `ipoib` | Accept a mapping row with empty IB columns. | TC-FVT-006: a node with all IB columns empty is skipped without error. |
| 10605 | `ORCH_FVT_PRECHECK_V805` | `test_ipoib_input_ipv6_only_without_ipv4` | `ipoib_inputs` | `ipoib` | Accept ipv6-only mapping rows without IB_IPV4. | TC-FVT-022/TC-FVT-002: ipv6-only rows need no IPv4 allocation. |
| 10606 | `ORCH_FVT_PRECHECK_V806` | `test_neg_ipoib_ipv6_subnet_malformed` | `ipoib_inputs` | `ipoib`, `negative` | Reject a malformed ib_network ipv6_subnet. | TC-FVT-004/028: malformed ipv6_subnet is rejected. |
| 10607 | `ORCH_FVT_PRECHECK_V807` | `test_neg_ipoib_ipv6_prefix_length_invalid` | `ipoib_inputs` | `ipoib`, `negative` | Reject an out-of-range ipv6_netmask_bits. | TC-FVT-004/028: out-of-range ipv6_netmask_bits is rejected. |
| 10608 | `ORCH_FVT_PRECHECK_V808` | `test_neg_ipoib_dual_stack_missing_ipv6_subnet` | `ipoib_inputs` | `ipoib`, `negative` | Reject dual-stack without an IPv6 prefix. | TC-FVT-001: dual-stack without an IPv6 prefix is rejected. |
| 10609 | `ORCH_FVT_PRECHECK_V809` | `test_neg_ipoib_addr_mode_unsupported` | `ipoib_inputs` | `ipoib`, `negative` | Reject an unsupported ib_addr_mode. | FR-1: an unsupported ib_addr_mode is rejected. |
| 10610 | `ORCH_FVT_PRECHECK_V810` | `test_neg_ipoib_gateway_input` | `ipoib_inputs` | `ipoib`, `negative` | Reject an IPoIB gateway input. | TC-FVT-010: an IPoIB gateway input is rejected. |
| 10611 | `ORCH_FVT_PRECHECK_V811` | `test_neg_ipoib_static_route_input` | `ipoib_inputs` | `ipoib`, `negative` | Reject a static IPoIB route input. | TC-FVT-010: a static IPoIB route input is rejected. |
| 10612 | `ORCH_FVT_PRECHECK_V812` | `test_neg_ipoib_default_route_input` | `ipoib_inputs` | `ipoib`, `negative` | Reject an IB default route input. | TC-FVT-010: an IB default route input is rejected. |
| 10613 | `ORCH_FVT_PRECHECK_V813` | `test_neg_ipoib_pxe_ipv6_unparseable` | `ipoib_inputs` | `ipoib`, `negative` | Reject an unparseable IB_IPV6. | TC-FVT-029: an unparseable IB_IPV6 is rejected. |
| 10614 | `ORCH_FVT_PRECHECK_V814` | `test_neg_ipoib_pxe_ipv4_unparseable` | `ipoib_inputs` | `ipoib`, `negative` | Reject an unparseable IB_IPV4. | TC-FVT-029: an unparseable IB_IPV4 is rejected. |
| 10615 | `ORCH_FVT_PRECHECK_V815` | `test_neg_ipoib_pxe_ipv4_in_ipv6_column` | `ipoib_inputs` | `ipoib`, `negative` | Reject an IPv4 address in IB_IPV6. | TC-FVT-029: an IPv4 address in IB_IPV6 is rejected. |
| 10616 | `ORCH_FVT_PRECHECK_V816` | `test_neg_ipoib_pxe_ipv6_duplicate` | `ipoib_inputs` | `ipoib`, `negative` | Reject a duplicate IB_IPV6. | TC-FVT-006: a duplicate IB_IPV6 is rejected. |
| 10617 | `ORCH_FVT_PRECHECK_V817` | `test_neg_ipoib_pxe_ipv6_duplicate_expanded` | `ipoib_inputs` | `ipoib`, `negative` | Reject compressed and expanded IB_IPV6 duplicates. | TC-FVT-007/029: compressed and expanded duplicates are rejected. |
| 10618 | `ORCH_FVT_PRECHECK_V818` | `test_neg_ipoib_pxe_ipv6_without_nic_name` | `ipoib_inputs` | `ipoib`, `negative` | Reject IB_IPV6 without IB_NIC_NAME. | TC-FVT-006: IB_IPV6 without IB_NIC_NAME is rejected. |
| 10619 | `ORCH_FVT_PRECHECK_V819` | `test_neg_ipoib_pxe_ipv6_outside_prefix` | `ipoib_inputs` | `ipoib`, `negative` | Reject IB_IPV6 outside the approved prefix. | TC-FVT-006: IB_IPV6 outside the approved prefix is rejected. |
| 10620 | `ORCH_FVT_PRECHECK_V820` | `test_neg_ipoib_pxe_dual_stack_missing_ipv6` | `ipoib_inputs` | `ipoib`, `negative` | Reject a dual-stack row without IB_IPV6. | TC-FVT-022: dual-stack row without IB_IPV6 is rejected. |
| 10621 | `ORCH_FVT_PRECHECK_V821` | `test_neg_ipoib_pxe_dual_stack_missing_ipv4` | `ipoib_inputs` | `ipoib`, `negative` | Reject a dual-stack row without IB_IPV4. | TC-FVT-022: dual-stack row without IB_IPV4 is rejected. |

## Prepare test cases

These cases verify the infrastructure created by the `prepare` lifecycle.

### Lifecycle execution

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 20000 | `ORCH_FVT_PREPARE_E001` | `test_deploy_prepare` | `root` | `deploy`, `sanity` | Run ``orchestrator.yml --tags prepare``. | The selected Orchestrator lifecycle exits successfully. |

### OpenCHAMI (`openchami`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 20101 | `ORCH_FVT_PREPARE_V001` | `test_openchami_containers_running` | `openchami` | `sanity` | Verify all long-running OpenCHAMI containers. | All stated checks pass for every applicable target. |
| 20102 | `ORCH_FVT_PREPARE_V002` | `test_openchami_services_ready` | `openchami` | `sanity` | Verify OpenCHAMI units and successful SMD initialization. | All stated checks pass for every applicable target. |
| 20103 | `ORCH_FVT_PREPARE_V003` | `test_openchami_apis_ready` | `openchami` | `functional`, `sanity` | Verify the authenticated SMD, Boot and Metadata APIs. | All stated checks pass for every applicable target. |
| 20104 | `ORCH_FVT_PREPARE_V004` | `test_openchami_persistent_storage_and_tls` | `openchami` | `sanity` | Verify persistent data volumes and HAProxy certificates. | All stated checks pass for every applicable target. |
| 20105 | `ORCH_FVT_PREPARE_V005` | `test_openchami_packages_and_artifacts` | `openchami` | `sanity` | Verify installed packages and generated configuration files. | All stated checks pass for every applicable target. |
| 20106 | `ORCH_FVT_PREPARE_V013` | `test_postgresql_readiness` | `openchami` | `functional`, `sanity` | Verify PostgreSQL and its required SMD database contract. | All stated checks pass for every applicable target. |

### Network (`network`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 20201 | `ORCH_FVT_PREPARE_V006` | `test_firewall_and_podman_network_policy` | `network` | `sanity` | Verify OpenCHAMI ports and trusted Podman interfaces. | All stated checks pass for every applicable target. |
| 20202 | `ORCH_FVT_PREPARE_V007` | `test_coredhcp_and_coredns_configuration` | `network` | `functional`, `sanity` | Verify rendered DHCP/DNS configuration and additional routes. | All stated checks pass for every applicable target. |

### OpenLDAP (`openldap`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 20301 | `ORCH_FVT_PREPARE_V009` | `test_openldap_runtime` | `openldap` | `openldap`, `sanity` | Verify the enabled service and container are healthy. | All stated checks pass for every applicable target. |
| 20302 | `ORCH_FVT_PREPARE_V010` | `test_openldap_artifacts` | `openldap` | `openldap`, `sanity` | Verify configuration modes, syntax and TLS lifetime. | All stated checks pass for every applicable target. |
| 20303 | `ORCH_FVT_PREPARE_V011` | `test_openldap_endpoint` | `openldap` | `functional`, `openldap`, `sanity` | Verify the local LDAP endpoint and published listeners. | All stated checks pass for every applicable target. |

OpenLDAP runtime, artifacts, and local endpoint checks follow authoritative
generated `openldap_support` state. The prepare lifecycle only starts the
local `omnia_auth` container; the external LDAP proxy cases run in the
pxeboot `slurm_ldap` suite.

## Provision test cases

These controller-side cases compare generated reports and live OpenCHAMI state with the active PXE mapping.

### Lifecycle execution

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 30000 | `ORCH_FVT_PROVISION_E001` | `test_deploy_provision` | `root` | `deploy`, `sanity` | Run ``orchestrator.yml --tags provision``. | The selected Orchestrator lifecycle exits successfully. |

### OpenCHAMI (`openchami`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 30101 | `ORCH_FVT_PROVISION_V001` | `test_provision_reports` | `openchami` | `sanity` | Verify the provision report and generated inventory contracts. | All stated checks pass for every applicable target. |
| 30102 | `ORCH_FVT_PROVISION_V002` | `test_smd_identity` | `openchami` | `sanity` | Verify XNAME, administrative MAC, and IP identity in SMD. | All stated checks pass for every applicable target. |
| 30103 | `ORCH_FVT_PROVISION_V003` | `test_smd_group_membership` | `openchami` | `sanity` | Verify expected groups and reject competing cloud-init groups. | All stated checks pass for every applicable target. |
| 30104 | `ORCH_FVT_PROVISION_V004` | `test_boot_service_configurations` | `openchami` | `sanity` | Verify BootConfigurations and their mapped administrative MACs. | All stated checks pass for every applicable target. |
| 30105 | `ORCH_FVT_PROVISION_V005` | `test_boot_service_node_identity` | `openchami` | `sanity` | Verify synchronized XNAME-to-bootMac records. | All stated checks pass for every applicable target. |
| 30106 | `ORCH_FVT_PROVISION_V006` | `test_metadata_service_groups` | `openchami` | `sanity` | Verify one usable cloud-init template per functional group. | All stated checks pass for every applicable target. |
| 30107 | `ORCH_FVT_PROVISION_V007` | `test_metadata_service_instances` | `openchami` | `sanity` | Verify unique per-node hostname metadata. | All stated checks pass for every applicable target. |
| 30108 | `ORCH_FVT_PROVISION_V008` | `test_coredhcp_and_coredns_inventory` | `openchami` | `sanity` | Verify the SMD identity records consumed by CoreDHCP/CoreDNS. | All stated checks pass for every applicable target. |
| 30109 | `ORCH_FVT_PROVISION_V009` | `test_boot_image_identity` | `openchami` | `boot_image` | Verify Boot Service kernel/initrd paths match build_status.yml. | All stated checks pass for every applicable target. |
| 30110 | `ORCH_FVT_PROVISION_V010` | `test_boot_image_architecture` | `openchami` | `boot_image` | Verify build_status.yml architecture keys match functional group names. | All stated checks pass for every applicable target. |

Provision verification is read-only. It resolves XNAMEs from live SMD
interfaces and groups and obtains fresh OpenCHAMI credentials for API reads.

## PXE post-boot test cases

Optional role and feature cases skip only when the active mapping, catalog, or `test_config.yml` proves that the target is not applicable. Negative cases pass only when the invalid operation is rejected. Reboot, drain, and node-removal suites run last; reboot and node-removal cases require their explicit opt-in markers, while `scheduler_state` only narrows selection.

### Lifecycle execution

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 40000 | `ORCH_FVT_PXEBOOT_E001` | `test_deploy_pxeboot` | `root` | `buildstream`, `deploy`, `sanity` | Run ``orchestrator.yml --tags pxeboot``. | The selected Orchestrator lifecycle exits successfully. |

### Connectivity (`connectivity`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 40101 | `ORCH_FVT_PXEBOOT_V001` | `test_node_ping` | `connectivity` | `buildstream`, `connectivity`, `sanity` | Verify ping from the OIM to every mapped administrative IP. | All stated checks pass for every applicable target. |
| 40102 | `ORCH_FVT_PXEBOOT_V002` | `test_node_ssh` | `connectivity` | `buildstream`, `connectivity`, `sanity` | Verify passwordless root SSH from the OIM to every mapped node. | All stated checks pass for every applicable target. |
| 40103 | `ORCH_FVT_PXEBOOT_V003` | `test_node_hostname_ssh` | `connectivity` | `buildstream`, `connectivity`, `sanity` | Verify mapped hostnames resolve and support passwordless root SSH. | All stated checks pass for every applicable target. |
| 40104 | `ORCH_FVT_PXEBOOT_V097` | `test_node_architecture` | `connectivity` | `buildstream`, `connectivity`, `sanity` | Verify each node's live architecture matches its functional group. | All stated checks pass for every applicable target. |
| 40105 | `ORCH_FVT_PXEBOOT_V098` | `test_node_os_version` | `connectivity` | `buildstream`, `connectivity`, `sanity` | Verify each node's live OS version matches its functional group. | All stated checks pass for every applicable target. |

### Cloud-init (`cloudinit`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 40201 | `ORCH_FVT_PXEBOOT_V004` | `test_node_cloud_init` | `cloudinit` | `buildstream`, `cloudinit`, `sanity` | Verify PXE report freshness and direct cloud-init JSON state. | All stated checks pass for every applicable target. |

Cloud-init is accepted only when its structured status satisfies the
product contract. A generated script success message is not treated as
authoritative cloud-init state.

### Additional cloud-init (`additional_cloud_init`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 40301 | `ORCH_FVT_PXEBOOT_V600` | `test_additional_cloud_init_smd_groups` | `additional_cloud_init` | `additional_cloud_init`, `buildstream`, `non_disruptive`, `sanity` | Verify SMD groups exist for additional cloud-init configuration. | All stated checks pass for every applicable target. |
| 40302 | `ORCH_FVT_PXEBOOT_V601` | `test_additional_cloud_init_metadata_groups` | `additional_cloud_init` | `additional_cloud_init`, `buildstream`, `non_disruptive`, `sanity` | Verify metadata-service groups and templates for additional cloud-init. | All stated checks pass for every applicable target. |
| 40303 | `ORCH_FVT_PXEBOOT_V099` | `test_additional_cloud_init_write_files` | `additional_cloud_init` | `additional_cloud_init`, `buildstream`, `non_disruptive`, `sanity` | Verify write_files entries were applied on provisioned nodes. | All stated checks pass for every applicable target. |
| 40304 | `ORCH_FVT_PXEBOOT_V100` | `test_additional_cloud_init_runcmd` | `additional_cloud_init` | `additional_cloud_init`, `buildstream`, `non_disruptive`, `sanity` | Verify runcmd entries executed during cloud-init on provisioned nodes. | All stated checks pass for every applicable target. |

These cases skip when `validate_additional_cloud_init` is false in
`test_config.yml`, or when `additional_cloud_init_config_file` is empty or
not configured in `orchestrator_config.yml`.

### Mount configuration (`mount_config`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 40401 | `ORCH_FVT_PXEBOOT_V101` | `test_mount_config_mount_point` | `mount_config` | `buildstream`, `mount_config`, `sanity` | Verify NFS mount point directories exist on all target nodes. | All stated checks pass for every applicable target. |
| 40402 | `ORCH_FVT_PXEBOOT_V102` | `test_mount_config_volume_mounted` | `mount_config` | `buildstream`, `mount_config`, `sanity` | Verify NFS volumes are actively mounted on all target nodes. | All stated checks pass for every applicable target. |
| 40403 | `ORCH_FVT_PXEBOOT_V103` | `test_mount_config_mount_options` | `mount_config` | `buildstream`, `mount_config`, `sanity` | Verify NFS mount options match storage_config.yml on target nodes. | All stated checks pass for every applicable target. |
| 40404 | `ORCH_FVT_PXEBOOT_V104` | `test_mount_config_fstab` | `mount_config` | `buildstream`, `mount_config`, `sanity` | Verify NFS fstab entries are persistent on all target nodes. | All stated checks pass for every applicable target. |
| 40405 | `ORCH_FVT_PXEBOOT_V105` | `test_mount_config_bind_mounts` | `mount_config` | `buildstream`, `mount_config`, `sanity` | Verify NFS bind mount targets are active on all target nodes. | All stated checks pass for every applicable target. |
| 40406 | `ORCH_FVT_PXEBOOT_V106` | `test_mount_config_bind_fstab` | `mount_config` | `buildstream`, `mount_config`, `sanity` | Verify NFS bind mount fstab entries are persistent on target nodes. | All stated checks pass for every applicable target. |
| 40407 | `ORCH_FVT_PXEBOOT_V107` | `test_mount_config_node_subdirectory` | `mount_config` | `buildstream`, `mount_config`, `sanity` | Verify per-node subdirectory exists under NFS mount point. | All stated checks pass for every applicable target. |
| 40408 | `ORCH_FVT_PXEBOOT_V108` | `test_mount_config_permissions` | `mount_config` | `buildstream`, `mount_config`, `sanity` | Verify NFS mount permissions match storage_config.yml on nodes. | All stated checks pass for every applicable target. |
| 40409 | `ORCH_FVT_PXEBOOT_V109` | `test_mount_config_fg_targeting` | `mount_config` | `buildstream`, `mount_config`, `sanity` | Verify NFS mounts are present on target FGs and absent on others. | All stated checks pass for every applicable target. |
| 40410 | `ORCH_FVT_PXEBOOT_V110` | `test_mount_config_no_duplicate_fstab` | `mount_config` | `buildstream`, `mount_config`, `sanity` | Verify no duplicate NFS fstab entries on target nodes. | All stated checks pass for every applicable target. |
| 40411 | `ORCH_FVT_PXEBOOT_V111` | `test_mount_config_writable` | `mount_config` | `buildstream`, `mount_config`, `sanity` | Verify all configured NFS mounts are writable on target nodes. | All stated checks pass for every applicable target. |
| 40412 | `ORCH_FVT_PXEBOOT_V112` | `test_mount_config_oim_mount` | `mount_config` | `buildstream`, `mount_config`, `sanity` | Verify NFS storage is mounted on the OIM when mount_on_oim is true. | All stated checks pass for every applicable target. |

### Minimal OS (`minimal_os`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 40501 | `ORCH_FVT_PXEBOOT_V113` | `test_minimal_os_base_packages` | `minimal_os` | `buildstream`, `minimal_os`, `sanity` | Verify base OS packages are installed on all OS-only nodes. | All stated checks pass for every applicable target. |
| 40502 | `ORCH_FVT_PXEBOOT_V114` | `test_minimal_os_ldms_packages` | `minimal_os` | `buildstream`, `minimal_os`, `sanity` | Verify LDMS monitoring packages and binary on OS-only nodes. | All stated checks pass for every applicable target. |
| 40503 | `ORCH_FVT_PXEBOOT_V115` | `test_minimal_os_required_services` | `minimal_os` | `buildstream`, `minimal_os`, `sanity` | Verify required services are active on all OS-only nodes. | All stated checks pass for every applicable target. |
| 40504 | `ORCH_FVT_PXEBOOT_V117` | `test_minimal_os_excluded_packages` | `minimal_os` | `buildstream`, `minimal_os`, `sanity` | Verify workload-specific packages are NOT installed on OS-only nodes. | All stated checks pass for every applicable target. |
| 40505 | `ORCH_FVT_PXEBOOT_V118` | `test_minimal_os_excluded_services` | `minimal_os` | `buildstream`, `minimal_os`, `sanity` | Verify workload-specific services are NOT active on OS-only nodes. | All stated checks pass for every applicable target. |
| 40506 | `ORCH_FVT_PXEBOOT_V119` | `test_minimal_os_package_manager` | `minimal_os` | `buildstream`, `minimal_os`, `sanity` | Verify package manager is functional on OS-only nodes. | All stated checks pass for every applicable target. |
| 40507 | `ORCH_FVT_PXEBOOT_V120` | `test_minimal_os_kernel_version` | `minimal_os` | `buildstream`, `minimal_os`, `sanity` | Verify kernel version is consistent across OS-only nodes per FG. | All stated checks pass for every applicable target. |
| 40508 | `ORCH_FVT_PXEBOOT_V121` | `test_minimal_os_network_identity` | `minimal_os` | `buildstream`, `minimal_os`, `sanity` | Verify admin IP is configured on all OS-only nodes. | All stated checks pass for every applicable target. |
| 40509 | `ORCH_FVT_PXEBOOT_V122` | `test_minimal_os_functional_group_schema` | `minimal_os` | `buildstream`, `minimal_os`, `sanity` | Verify functional-group definitions are valid on OS-only nodes. | All stated checks pass for every applicable target. |
| 40510 | `ORCH_FVT_PXEBOOT_V123` | `test_minimal_os_additional_packages` | `minimal_os` | `buildstream`, `minimal_os`, `sanity` | Verify configured extra packages are installed on OS-only nodes. | All stated checks pass for every applicable target. |
| 40511 | `ORCH_FVT_PXEBOOT_V124` | `test_minimal_os_additional_packages_fallback` | `minimal_os` | `buildstream`, `minimal_os`, `sanity` | Verify absent additional_packages config is handled on OS-only nodes. | All stated checks pass for every applicable target. |
| 40512 | `ORCH_FVT_PXEBOOT_V125` | `test_minimal_os_ldms_service_state` | `minimal_os` | `buildstream`, `minimal_os`, `sanity` | Verify LDMS service is installed but inactive at handoff. | All stated checks pass for every applicable target. |
| 40513 | `ORCH_FVT_PXEBOOT_V126` | `test_minimal_os_ssh_key_access` | `minimal_os` | `buildstream`, `minimal_os`, `sanity` | Verify SSH key authentication is proven on OS-only nodes. | All stated checks pass for every applicable target. |
| 40514 | `ORCH_FVT_PXEBOOT_V127` | `test_minimal_os_network_isolation` | `minimal_os` | `buildstream`, `minimal_os`, `sanity` | Verify default route is on management network on OS-only nodes. | All stated checks pass for every applicable target. |
| 40515 | `ORCH_FVT_PXEBOOT_V128` | `test_minimal_os_no_embedded_credentials` | `minimal_os` | `buildstream`, `minimal_os`, `sanity` | Verify no plaintext secrets are present in the OS image. | All stated checks pass for every applicable target. |

### PowerVault iSCSI storage (`powervault`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 40601 | `ORCH_FVT_PXEBOOT_V400` | `test_powervault_iscsi_service` | `powervault` | `buildstream`, `powervault_infrastructure`, `sanity` | Verify iscsid is active and enabled on all PowerVault target nodes. | All stated checks pass for every applicable target. |
| 40602 | `ORCH_FVT_PXEBOOT_V401` | `test_powervault_iscsi_initiator_name` | `powervault` | `buildstream`, `powervault_infrastructure`, `sanity` | Verify iSCSI initiator name matches config on all target nodes. | All stated checks pass for every applicable target. |
| 40603 | `ORCH_FVT_PXEBOOT_V402` | `test_powervault_iscsi_discovery` | `powervault` | `buildstream`, `powervault_infrastructure`, `sanity` | Verify iSCSI target discovery succeeds from all portal IPs. | All stated checks pass for every applicable target. |
| 40604 | `ORCH_FVT_PXEBOOT_V403` | `test_powervault_iscsi_sessions` | `powervault` | `buildstream`, `powervault_infrastructure`, `sanity` | Verify iSCSI sessions are active on all target nodes. | All stated checks pass for every applicable target. |
| 40605 | `ORCH_FVT_PXEBOOT_V404` | `test_powervault_iscsi_startup_automatic` | `powervault` | `buildstream`, `powervault_infrastructure`, `sanity` | Verify iSCSI node startup is automatic on all target nodes. | All stated checks pass for every applicable target. |
| 40606 | `ORCH_FVT_PXEBOOT_V405` | `test_powervault_portal_reachability` | `powervault` | `buildstream`, `powervault_infrastructure`, `sanity` | Verify iSCSI portal ports are reachable and sessions healthy. | All stated checks pass for every applicable target. |
| 40607 | `ORCH_FVT_PXEBOOT_V406` | `test_powervault_multipath_service` | `powervault` | `buildstream`, `powervault_infrastructure`, `sanity` | Verify multipathd is active and enabled on all target nodes. | All stated checks pass for every applicable target. |
| 40608 | `ORCH_FVT_PXEBOOT_V407` | `test_powervault_multipath_device` | `powervault` | `buildstream`, `powervault_infrastructure`, `sanity` | Verify multipath device exists and matches volume_id. | All stated checks pass for every applicable target. |
| 40609 | `ORCH_FVT_PXEBOOT_V408` | `test_powervault_multipath_redundancy` | `powervault` | `buildstream`, `powervault_infrastructure`, `sanity` | Verify multipath device has multiple paths for redundancy. | All stated checks pass for every applicable target. |
| 40610 | `ORCH_FVT_PXEBOOT_V409` | `test_powervault_gpt_partition` | `powervault` | `buildstream`, `powervault_mounts`, `sanity` | Verify GPT partition exists on multipath device. | All stated checks pass for every applicable target. |
| 40611 | `ORCH_FVT_PXEBOOT_V410` | `test_powervault_filesystem_type` | `powervault` | `buildstream`, `powervault_mounts`, `sanity` | Verify filesystem formatted with correct type. | All stated checks pass for every applicable target. |
| 40612 | `ORCH_FVT_PXEBOOT_V411` | `test_powervault_mount_point_directory` | `powervault` | `buildstream`, `powervault_mounts`, `sanity` | Verify mount point directory exists on all target nodes. | All stated checks pass for every applicable target. |
| 40613 | `ORCH_FVT_PXEBOOT_V412` | `test_powervault_volume_mounted` | `powervault` | `buildstream`, `powervault_mounts`, `sanity` | Verify PowerVault volume is actively mounted on all target nodes. | All stated checks pass for every applicable target. |
| 40614 | `ORCH_FVT_PXEBOOT_V413` | `test_powervault_mount_options` | `powervault` | `buildstream`, `powervault_mounts`, `sanity` | Verify mount options applied correctly on all target nodes. | All stated checks pass for every applicable target. |
| 40615 | `ORCH_FVT_PXEBOOT_V414` | `test_powervault_fstab_entry` | `powervault` | `buildstream`, `powervault_mounts`, `sanity` | Verify persistent fstab entry created on all target nodes. | All stated checks pass for every applicable target. |
| 40616 | `ORCH_FVT_PXEBOOT_V415` | `test_powervault_node_subdirectory` | `powervault` | `buildstream`, `powervault_binds`, `sanity` | Verify per-node subdirectory exists under mount point. | All stated checks pass for every applicable target. |
| 40617 | `ORCH_FVT_PXEBOOT_V416` | `test_powervault_bind_mounts` | `powervault` | `buildstream`, `powervault_binds`, `sanity` | Verify bind mount targets are active on all target nodes. | All stated checks pass for every applicable target. |
| 40618 | `ORCH_FVT_PXEBOOT_V417` | `test_powervault_bind_fstab_entries` | `powervault` | `buildstream`, `powervault_binds`, `sanity` | Verify bind mount fstab entries are persistent on all target nodes. | All stated checks pass for every applicable target. |
| 40619 | `ORCH_FVT_PXEBOOT_V418` | `test_powervault_bind_isolation` | `powervault` | `buildstream`, `powervault_binds`, `sanity` | Verify per-node data separation via bind mounts. | All stated checks pass for every applicable target. |
| 40620 | `ORCH_FVT_PXEBOOT_V419` | `test_powervault_functional_group_targeting` | `powervault` | `buildstream`, `powervault_binds`, `sanity` | Verify PV mount only on correct functional groups. | All stated checks pass for every applicable target. |
| 40621 | `ORCH_FVT_PXEBOOT_V420` | `test_powervault_multiple_prefix_targeting` | `powervault` | `buildstream`, `powervault_binds`, `sanity` | Verify multiple prefixes target all groups correctly. | All stated checks pass for every applicable target. |
| 40622 | `ORCH_FVT_PXEBOOT_V421` | `test_powervault_setup_log` | `powervault` | `buildstream`, `powervault_cloudinit`, `sanity` | Verify cloud-init runcmd log exists and shows completion. | All stated checks pass for every applicable target. |
| 40623 | `ORCH_FVT_PXEBOOT_V422` | `test_powervault_cloud_init_groups_dict` | `powervault` | `buildstream`, `powervault_cloudinit`, `sanity` | Verify rendered iSCSI setup scripts deployed on target nodes. | All stated checks pass for every applicable target. |
| 40624 | `ORCH_FVT_PXEBOOT_V423` | `test_powervault_no_duplicate_fstab` | `powervault` | `buildstream`, `powervault_cloudinit`, `sanity` | Verify no duplicate fstab entries on all target nodes. | All stated checks pass for every applicable target. |
| 40625 | `ORCH_FVT_PXEBOOT_V424` | `test_powervault_all_mounts_writable` | `powervault` | `buildstream`, `powervault_cloudinit`, `sanity` | Verify all PV mounts (main + bind) are writable. | All stated checks pass for every applicable target. |
| 40626 | `ORCH_FVT_PXEBOOT_V425` | `test_powervault_permissions` | `powervault` | `buildstream`, `powervault_cloudinit`, `sanity` | Verify permissions on mount point match config. | All stated checks pass for every applicable target. |
| 40627 | `ORCH_FVT_PXEBOOT_V426` | `test_powervault_io_write_read` | `powervault` | `buildstream`, `powervault_mounts`, `sanity` | Verify write-read I/O succeeds on every PV mount point. | All stated checks pass for every applicable target. |
| 40628 | `ORCH_FVT_PXEBOOT_V427` | `test_powervault_bind_io` | `powervault` | `buildstream`, `powervault_binds`, `sanity` | Verify bind-mount I/O reaches the PV backing store. | All stated checks pass for every applicable target. |
| 40629 | `ORCH_FVT_PXEBOOT_V428` | `test_powervault_slurm_mandatory_bind_mounts` | `powervault` | `buildstream`, `powervault_binds`, `sanity` | Verify /var/lib/mysql and /var/spool/slurm configured as bind targets. | All stated checks pass for every applicable target. |
| 40630 | `ORCH_FVT_PXEBOOT_V429` | `test_powervault_mysql_data_on_mount` | `powervault` | `buildstream`, `powervault_binds`, `sanity` | Verify MySQL/MariaDB datadir is on a PowerVault mount. | All stated checks pass for every applicable target. |

PowerVault cases skip when `powervault_config` is absent or empty in
`storage_config.yml`.

### CoreDNS/CoreDHCP (`coredns_coredhcp`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 40701 | `ORCH_FVT_PXEBOOT_V300` | `test_coredns_container_state` | `coredns_coredhcp` | `buildstream`, `non_disruptive`, `sanity` | TC-01: coresmd containers match the dns_enabled dataset (enabled+disabled). | All stated checks pass for every applicable target. |
| 40702 | `ORCH_FVT_PXEBOOT_V301` | `test_coredns_forward_resolution` | `coredns_coredhcp` | `buildstream`, `functional`, `non_disruptive`, `sanity` | TC-02: dig FQDN from OIM for every mapped node; compare to ADMIN_IP. | All stated checks pass for every applicable target. |
| 40703 | `ORCH_FVT_PXEBOOT_V302` | `test_coredns_reverse_resolution` | `coredns_coredhcp` | `buildstream`, `functional`, `non_disruptive`, `sanity` | TC-03: dig -x from OIM for every mapped ADMIN_IP; compare to FQDN. | All stated checks pass for every applicable target. |
| 40704 | `ORCH_FVT_PXEBOOT_V303` | `test_coredns_dns_forwarders` | `coredns_coredhcp` | `buildstream`, `functional`, `non_disruptive`, `sanity` | TC-04: verify DNS forwarders are configured and can resolve external domains. | The operation completes successfully and returns the expected result. |
| 40705 | `ORCH_FVT_PXEBOOT_V304` | `test_coredns_corefile_config` | `coredns_coredhcp` | `buildstream`, `functional`, `non_disruptive`, `sanity` | TC-05: verify Corefile configuration is correctly rendered. | The operation completes successfully and returns the expected result. |
| 40706 | `ORCH_FVT_PXEBOOT_V305` | `test_coredhcp_config_file` | `coredns_coredhcp` | `buildstream`, `functional`, `non_disruptive`, `sanity` | TC-06: verify coredhcp.yaml configuration file is correctly rendered. | The operation completes successfully and returns the expected result. |
| 40707 | `ORCH_FVT_PXEBOOT_V306` | `test_coredhcp_multisubnet_running_image` | `coredns_coredhcp` | `buildstream`, `non_disruptive`, `sanity` | TC-07: multi-subnet dataset -> coresmd containers use expected image. | All stated checks pass for every applicable target. |
| 40708 | `ORCH_FVT_PXEBOOT_V309` | `test_coredns_idempotency` | `coredns_coredhcp` | `buildstream`, `non_disruptive`, `sanity` | TC-08: coresmd state stability (no-drift) across a settle window. | State is identical across the settle window with no spontaneous changes. |
| 40709 | `ORCH_FVT_PXEBOOT_V307` | `test_dns_compute_resolv_conf` | `coredns_coredhcp` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | TC-09: /etc/resolv.conf on every compute has CoreDNS as primary. | All stated checks pass for every applicable target. |
| 40710 | `ORCH_FVT_PXEBOOT_V308` | `test_dns_compute_forward_getent` | `coredns_coredhcp` | `buildstream`, `functional`, `non_disruptive`, `sanity`, `slurm` | TC-10: getent hosts on every compute resolves every mapped peer. | All stated checks pass for every applicable target. |
| 40711 | `ORCH_FVT_PXEBOOT_V310` | `test_dns_node_addition_pipeline` | `coredns_coredhcp` | `destructive`, `functional` | TC-11: prove SMD-to-CoreDNS pipeline resolves every mapped node. | The operation completes successfully and returns the expected result. |
| 40712 | `ORCH_FVT_PXEBOOT_V311` | `test_dns_smd_unreachable_cached_resolution` | `coredns_coredhcp` | `destructive`, `functional` | TC-12: pause SMD briefly; CoreDNS must keep serving cached records. | The node returns within the bounded wait and every stated postcondition check passes. |

### Kubernetes cluster (`kubernetes_cluster`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 40801 | `ORCH_FVT_PXEBOOT_V005` | `test_kubernetes_nodes` | `kubernetes_cluster` | `buildstream`, `kubernetes`, `sanity` | Verify mapped Kubernetes membership and Ready state. | All stated checks pass for every applicable target. |
| 40802 | `ORCH_FVT_PXEBOOT_V006` | `test_kubernetes_node_services` | `kubernetes_cluster` | `buildstream`, `kubernetes`, `sanity` | Verify required services on every Kubernetes role. | All stated checks pass for every applicable target. |
| 40803 | `ORCH_FVT_PXEBOOT_V007` | `test_kubernetes_version_compatibility` | `kubernetes_cluster` | `buildstream`, `kubernetes`, `sanity` | Verify Kubernetes, kubeadm, and CRI-O version alignment. | All stated checks pass for every applicable target. |
| 40804 | `ORCH_FVT_PXEBOOT_V519` | `test_kubernetes_configured_versions` | `kubernetes_cluster` | `buildstream`, `kubernetes`, `sanity` | Verify deployed component versions against the selected catalog. | Kubernetes components match the configured version and CRI-O matches its major/minor release. |
| 40805 | `ORCH_FVT_PXEBOOT_V008` | `test_kubernetes_control_plane` | `kubernetes_cluster` | `buildstream`, `kubernetes`, `sanity` | Verify API readiness and the configured control plane. | All stated checks pass for every applicable target. |
| 40806 | `ORCH_FVT_PXEBOOT_V009` | `test_kubernetes_system_pods` | `kubernetes_cluster` | `buildstream`, `kubernetes`, `sanity` | Verify required system, CNI, storage, and HA workloads. | All stated checks pass for every applicable target. |
| 40807 | `ORCH_FVT_PXEBOOT_V010` | `test_kubernetes_virtual_ip` | `kubernetes_cluster` | `buildstream`, `kubernetes`, `sanity` | Verify exactly one owner for the configured Kubernetes VIP. | All stated checks pass for every applicable target. Skipped in multi-subnet mode, which has no VIP. |
| 40808 | `ORCH_FVT_PXEBOOT_V011` | `test_kubernetes_workload_scheduling` | `kubernetes_cluster` | `buildstream`, `functional`, `kubernetes`, `sanity` | Create, verify, and remove an isolated scheduling probe. | The isolated probe becomes ready, satisfies the stated contract, and is removed. |
| 40814 | `ORCH_FVT_PXEBOOT_V902` | `test_kubernetes_api_endpoint` | `kubernetes_cluster` | `buildstream`, `kubernetes`, `sanity` | On every Kubernetes node, check the HAProxy static pod manifest, the absence of kube-vip, the API certificate verified by the cluster CA through `127.0.0.1:16443` (verification not disabled), `127.0.0.1` in the certificate SANs, and `/readyz` through the local proxy. | Every node passes all checks. Skipped when the Kubernetes nodes share one admin subnet. |
| 40815 | `ORCH_FVT_PXEBOOT_V903` | `test_kubernetes_endpoint_clients` | `kubernetes_cluster` | `buildstream`, `kubernetes`, `sanity` | Read `controlPlaneEndpoint` and the kube-proxy kubeconfig server from the cluster, and the kubelet kubeconfig server on each worker (control planes keep their own API server address and are reported, not asserted). | Both cluster values and every worker kubelet use `127.0.0.1:16443`. Skipped when the Kubernetes nodes share one admin subnet. |
| 40816 | `ORCH_FVT_PXEBOOT_V904` | `test_kubernetes_haproxy_central_config` | `kubernetes_cluster` | `buildstream`, `kubernetes`, `sanity` | On the primary control plane, read the central `haproxy.cfg` from the static pod's hostPath directory: its listener, its `server` backends and its checksum, and run `haproxy -c` on it inside the running container. | The only listener is `127.0.0.1:16443`, the backends are exactly the mapped control-plane admin IPs on port 6443 with no duplicates, and `haproxy -c` accepts the file. Skipped when the Kubernetes nodes share one admin subnet. |
| 40817 | `ORCH_FVT_PXEBOOT_V905` | `test_kubernetes_haproxy_config_sync` | `kubernetes_cluster` | `buildstream`, `kubernetes`, `sanity` | On every Kubernetes node, read the checksum of the `haproxy.cfg` the node mounts, whether the `haproxy` and `config-reloader` containers run, and the last status line of the config-reloader. | Every node reads the central checksum, runs both containers, and its config-reloader reports that checksum as watched or reloaded, never invalid. Skipped when the Kubernetes nodes share one admin subnet. |
| 40818 | `ORCH_FVT_PXEBOOT_V906` | `test_kubernetes_cross_rack_pod_networking` | `kubernetes_cluster` | `functional`, `kubernetes` | In an isolated namespace, place busybox HTTP probe pods on two nodes of one rack and one node of another, read the IPv4 IPPool `ipipMode`, request HTTP between the pods, and run `ip route get` on the source node for each path (TC-FVT-018). | The pool is `CrossSubnet`, both paths answer HTTP, and only the cross-rack path uses `tunl0`. The namespace is always removed. Skipped when the Kubernetes nodes share one admin subnet. |
| 40931 | `ORCH_FVT_PXEBOOT_V930` | `test_metallb_pools` | `kubernetes_cluster` | `functional`, `kubernetes` | Read the live `IPAddressPool` objects and the `BGPAdvertisement` or `L2Advertisement` of the mode, and compare them with `pod_external_ip_ranges` in `omnia_config.yml` (TC-FVT-037). | One pool per declared entry with its addresses and, for the list form, its `autoAssign`; no other pool; every pool is listed in the advertisement. |
| 40932 | `ORCH_FVT_PXEBOOT_V931` | `test_metallb_bgp_session_plan` | `kubernetes_cluster` | `functional`, `kubernetes` | Read the published `bgp-sessions.txt`, the speaker-labelled nodes, and the FRR BGP summary of each speaker's `frr-k8s-daemon` pod (TC-FVT-033). | The plan lists exactly the speaker nodes and every planned session is `Established`. Skipped on flat clusters. |
| 40933 | `ORCH_FVT_PXEBOOT_V932` | `test_metallb_l2_announcers` | `kubernetes_cluster` | `functional`, `kubernetes` | When the control planes share a subnet and a worker is in another subnet, read the `L2Advertisement` node selectors, the control-plane role label of each node and the `nodeAssigned` event of every LoadBalancer service (TC-FVT-024). | Every `L2Advertisement` selects only `node-role.kubernetes.io/control-plane` and every service is announced from a control-plane node. Skipped on multi-subnet clusters and when all nodes share the subnet. |
| 40934 | `ORCH_FVT_PXEBOOT_V933` | `test_kube_vip_group_inventory` | `kubernetes_cluster` | `functional`, `kubernetes` | Read the generated `orchestrator_inventory.yml`. In multi-subnet mode check that `kube_vip_group` is written with a blank address while `omnia_config.yml` may hold a `virtual_ip_address`, and that the control-plane groups list every control plane; in flat mode check that it holds the VIP (TC-FVT-036). | Blank `kube_vip_group` and every control plane listed in multi-subnet mode; the floating VIP in flat mode. |
| 40935 | `ORCH_FVT_PXEBOOT_V934` | `test_existing_cluster_mode_guard` | `kubernetes_cluster` | `functional`, `kubernetes` | Read the cluster marker of every Kubernetes node from the Kubernetes NFS share and apply the existing-cluster guard decision to them: the derived mode matches every marker, the opposite mode flags every initialized node, and a marker without a mode proceeds as a legacy flat cluster (TC-FVT-016). | No conflict in the derived mode, every initialized node flagged in the opposite mode. Skipped when no node has a marker yet. |
| 40936 | `ORCH_FVT_PXEBOOT_V935` | `test_flat_mode_resources` | `kubernetes_cluster` | `functional`, `kubernetes` | In a flat cluster read the MetalLB `IPAddressPool`, `L2Advertisement`, `BGPPeer` and `BGPAdvertisement` objects (TC-FVT-007). | At least one pool and one `L2Advertisement` exist and no BGP resource exists. Skipped on multi-subnet clusters. |
| 40937 | `ORCH_FVT_PXEBOOT_V936` | `test_flat_vip_certificate` | `kubernetes_cluster` | `functional`, `kubernetes` | From the primary control plane connect to the kube-vip VIP on port 6443 with `openssl s_client` and verify the certificate against the cluster CA for the VIP address (TC-FVT-011). | `Verify return code: 0 (ok)`. Skipped on multi-subnet clusters. |

### Kubernetes etcd (`kubernetes_etcd`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 40901 | `ORCH_FVT_PXEBOOT_V012` | `test_kubernetes_etcd_health` | `kubernetes_etcd` | `buildstream`, `kubernetes`, `sanity` | Verify health for all etcd endpoints. | All stated checks pass for every applicable target. |
| 40902 | `ORCH_FVT_PXEBOOT_V013` | `test_kubernetes_etcd_topology` | `kubernetes_etcd` | `buildstream`, `kubernetes`, `sanity` | Verify etcd membership, leader election, and raft consistency. | All stated checks pass for every applicable target. |
| 40903 | `ORCH_FVT_PXEBOOT_V014` | `test_kubernetes_local_etcd` | `kubernetes_etcd` | `buildstream`, `kubernetes`, `sanity` | Verify each control plane has the configured etcd mount. | All stated checks pass for every applicable target. |
| 40904 | `ORCH_FVT_PXEBOOT_V015` | `test_kubernetes_local_etcd_integrity` | `kubernetes_etcd` | `buildstream`, `kubernetes`, `sanity` | Verify disk selection, ext4 label, UUID fstab, and boot persistence. | All stated checks pass for every applicable target. |
| 40905 | `ORCH_FVT_PXEBOOT_V520` | `test_kubernetes_local_etcd_provisioning` | `kubernetes_etcd` | `kubernetes` | Verify GPT selection and local-etcd scripts, logs, and selected disk. | Every enabled control plane satisfies the provisioning contract. |
| 40906 | `ORCH_FVT_PXEBOOT_V523` | `test_kubernetes_local_etcd_media` | `kubernetes_etcd` | `kubernetes` | Verify every control plane places etcd on the configured disk media. | All stated checks pass for every applicable target. |

Local-etcd cases skip when `etcd_on_local_disk` is disabled. Integrity and
provisioning require the boot script for the current boot to finish with
`===== DONE =====`: `etcd-disk-setup.sh` on first boot, or
`etcd-fstab-update.sh` on later boots. The media case skips unless
`expected_etcd_disk_media` is set to `ssd`, `hdd`, or `nvme`.

### Kubernetes storage (`kubernetes_storage`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 41001 | `ORCH_FVT_PXEBOOT_V016` | `test_kubernetes_storage` | `kubernetes_storage` | `buildstream`, `kubernetes`, `sanity` | Verify configured NFS and PowerScale storage objects. | All stated checks pass for every applicable target. |
| 41002 | `ORCH_FVT_PXEBOOT_V017` | `test_kubernetes_default_storage_class` | `kubernetes_storage` | `buildstream`, `kubernetes`, `sanity` | Verify exactly one expected default StorageClass. | All stated checks pass for every applicable target. |
| 41003 | `ORCH_FVT_PXEBOOT_V018` | `test_kubernetes_snapshot_controller` | `kubernetes_storage` | `buildstream`, `kubernetes`, `sanity` | Verify PowerScale snapshot components when configured. | All stated checks pass for every applicable target. |
| 41004 | `ORCH_FVT_PXEBOOT_V019` | `test_kubernetes_nfs_dynamic_provisioning` | `kubernetes_storage` | `buildstream`, `functional`, `kubernetes`, `sanity` | Create and remove an isolated NFS-backed workload. | All stated checks pass for every applicable target. |
| 41005 | `ORCH_FVT_PXEBOOT_V020` | `test_kubernetes_csi_dynamic_provisioning` | `kubernetes_storage` | `buildstream`, `functional`, `kubernetes`, `sanity` | Create and remove an isolated PowerScale-backed workload. | All stated checks pass for every applicable target. |

Temporary Kubernetes resources use unique namespaces and are removed by
the creating test. CSI and snapshot checks are selected from the active
configuration.

### Slurm cluster (`slurm_cluster`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 41101 | `ORCH_FVT_PXEBOOT_V023` | `test_slurm_membership` | `slurm_cluster` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify mapped membership, healthy state, and basic hardware fields. | All stated checks pass for every applicable target. |
| 41102 | `ORCH_FVT_PXEBOOT_V024` | `test_slurm_scheduler` | `slurm_cluster` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify mapped compute nodes have healthy, available partitions. | All stated checks pass for every applicable target. |
| 41103 | `ORCH_FVT_PXEBOOT_V025` | `test_slurm_services` | `slurm_cluster` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify role and feature-specific Slurm services. | All stated checks pass for every applicable target. |
| 41104 | `ORCH_FVT_PXEBOOT_V026` | `test_slurm_cross_node_ssh` | `slurm_cluster` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify every mapped Slurm role can reach every peer over root SSH. | All stated checks pass for every applicable target. |
| 41105 | `ORCH_FVT_PXEBOOT_V027` | `test_slurm_configless_mode` | `slurm_cluster` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify configless controller access and expected cluster identity. | All stated checks pass for every applicable target. |
| 41106 | `ORCH_FVT_PXEBOOT_V028` | `test_slurm_configuration_consistency` | `slurm_cluster` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Compare authoritative Slurm files with every configless client cache. | Every compared value matches its authoritative source. |
| 41107 | `ORCH_FVT_PXEBOOT_V029` | `test_slurm_reconfigure` | `slurm_cluster` | `buildstream`, `functional`, `non_disruptive`, `sanity`, `slurm` | Reconfigure Slurm and verify membership remains healthy. | All stated checks pass for every applicable target. |
| 41108 | `ORCH_FVT_PXEBOOT_V030` | `test_slurm_hardware_discovery` | `slurm_cluster` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify runtime hardware matches the configured discovery strategy. | All stated checks pass for every applicable target. |
| 41109 | `ORCH_FVT_PXEBOOT_V031` | `test_slurm_custom_configuration` | `slurm_cluster` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify custom values, NFS delivery, and effective visibility. | All stated checks pass for every applicable target. |

### Slurm jobs (`slurm_jobs`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 41201 | `ORCH_FVT_PXEBOOT_V032` | `test_slurm_control_node_jobs` | `slurm_jobs` | `buildstream`, `functional`, `non_disruptive`, `sanity`, `slurm` | Run one targeted job per compute from every Slurm control node. | The operation completes successfully and returns the expected result. |
| 41202 | `ORCH_FVT_PXEBOOT_V033` | `test_slurm_login_node_jobs` | `slurm_jobs` | `buildstream`, `functional`, `non_disruptive`, `sanity`, `slurm` | Run one targeted job per compute from every mapped login node. | The operation completes successfully and returns the expected result. |
| 41203 | `ORCH_FVT_PXEBOOT_V034` | `test_slurm_compiler_node_jobs` | `slurm_jobs` | `buildstream`, `functional`, `non_disruptive`, `sanity`, `slurm` | Run one targeted job per compute from every login compiler node. | The operation completes successfully and returns the expected result. |
| 41204 | `ORCH_FVT_PXEBOOT_V035` | `test_slurm_concurrent_jobs` | `slurm_jobs` | `buildstream`, `functional`, `non_disruptive`, `sanity`, `slurm` | Submit concurrent jobs and verify final accounting state. | The submission completes with the expected final state and output. |
| 41205 | `ORCH_FVT_PXEBOOT_V036` | `test_slurm_insufficient_resources` | `slurm_jobs` | `buildstream`, `functional`, `negative`, `non_disruptive`, `slurm` | Verify an impossible immediate allocation is rejected. | The expected rejection occurs and no prohibited state is accepted. |
| 41206 | `ORCH_FVT_PXEBOOT_V037` | `test_slurm_job_queueing` | `slurm_jobs` | `buildstream`, `functional`, `non_disruptive`, `sanity`, `slurm` | Saturate idle computes and verify one follower queues then completes. | The follower is pending under saturation and completes after resources are released. |
| 41207 | `ORCH_FVT_PXEBOOT_V038` | `test_slurm_drain_queue_recovery` | `slurm_jobs` | `buildstream`, `sanity`, `scheduler_state`, `slurm` | Drain one compute node, verify queuing, and restore it. | The job queues while the node is drained, then the node is resumed and the job completes. |

### Slurm LDAP (`slurm_ldap`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 41301 | `ORCH_FVT_PXEBOOT_V524` | `test_external_ldap_proxy` | `slurm_ldap` | `non_disruptive`, `openldap`, `sanity`, `slurm` | Reconcile and verify the explicitly enabled LDAP meta-proxy. | Reconciliation is idempotent and every postcondition passes. |
| 41302 | `ORCH_FVT_PXEBOOT_V525` | `test_external_ldap_backend` | `slurm_ldap` | `functional`, `non_disruptive`, `openldap`, `sanity`, `slurm` | Verify external LDAP reachability from the omnia_auth container. | All stated checks pass for every applicable target. |
| 41303 | `ORCH_FVT_PXEBOOT_V039` | `test_slurm_pam_policy` | `slurm_ldap` | `buildstream`, `non_disruptive`, `openldap`, `sanity`, `slurm` | Verify SSHD, the PAM module, and pam_slurm_adopt account policy. | All stated checks pass for every applicable target. |
| 41304 | `ORCH_FVT_PXEBOOT_V040` | `test_slurm_control_ldap_authentication` | `slurm_ldap` | `non_disruptive`, `openldap`, `sanity`, `slurm` | Verify a valid LDAP password on the Slurm control node. | All stated checks pass for every applicable target. |
| 41305 | `ORCH_FVT_PXEBOOT_V041` | `test_slurm_control_ldap_invalid_password` | `slurm_ldap` | `negative`, `non_disruptive`, `openldap`, `slurm` | Verify an invalid LDAP password is rejected on the control node. | The expected rejection occurs and no prohibited state is accepted. |
| 41306 | `ORCH_FVT_PXEBOOT_V042` | `test_slurm_login_ldap_authentication` | `slurm_ldap` | `buildstream`, `non_disruptive`, `openldap`, `sanity`, `slurm` | Verify a valid LDAP password on every mapped login node. | All stated checks pass for every applicable target. |
| 41307 | `ORCH_FVT_PXEBOOT_V043` | `test_slurm_login_ldap_invalid_password` | `slurm_ldap` | `buildstream`, `negative`, `non_disruptive`, `openldap`, `slurm` | Verify an invalid LDAP password is rejected on every login node. | The expected rejection occurs and no prohibited state is accepted. |
| 41308 | `ORCH_FVT_PXEBOOT_V044` | `test_slurm_compiler_ldap_authentication` | `slurm_ldap` | `buildstream`, `non_disruptive`, `openldap`, `sanity`, `slurm` | Verify a valid LDAP password on every login-compiler node. | All stated checks pass for every applicable target. |
| 41309 | `ORCH_FVT_PXEBOOT_V045` | `test_slurm_compiler_ldap_invalid_password` | `slurm_ldap` | `buildstream`, `negative`, `non_disruptive`, `openldap`, `slurm` | Verify invalid LDAP passwords are rejected on login-compiler nodes. | The expected rejection occurs and no prohibited state is accepted. |
| 41310 | `ORCH_FVT_PXEBOOT_V046` | `test_slurm_pam_no_job_access` | `slurm_ldap` | `negative`, `non_disruptive`, `openldap`, `slurm` | Verify LDAP compute login is denied without an active job. | The expected rejection occurs and no prohibited state is accepted. |
| 41311 | `ORCH_FVT_PXEBOOT_V047` | `test_slurm_invalid_ldap_identity` | `slurm_ldap` | `buildstream`, `negative`, `non_disruptive`, `openldap`, `slurm` | Verify a generated missing directory identity is rejected. | The expected rejection occurs and no prohibited state is accepted. |
| 41312 | `ORCH_FVT_PXEBOOT_V048` | `test_slurm_control_ldap_jobs` | `slurm_ldap` | `functional`, `non_disruptive`, `openldap`, `sanity`, `slurm` | Submit and complete an LDAP-owned job from the control node. | The submission completes with the expected final state and output. |
| 41313 | `ORCH_FVT_PXEBOOT_V049` | `test_slurm_control_pam_job_access` | `slurm_ldap` | `functional`, `non_disruptive`, `openldap`, `sanity`, `slurm` | Verify control-submitted PAM access during and after a job. | All stated checks pass for every applicable target. |
| 41314 | `ORCH_FVT_PXEBOOT_V050` | `test_slurm_login_ldap_jobs` | `slurm_ldap` | `buildstream`, `functional`, `non_disruptive`, `openldap`, `sanity`, `slurm` | Submit and complete an LDAP-owned job from every login node. | The submission completes with the expected final state and output. |
| 41315 | `ORCH_FVT_PXEBOOT_V051` | `test_slurm_login_pam_job_access` | `slurm_ldap` | `buildstream`, `functional`, `non_disruptive`, `openldap`, `sanity`, `slurm` | Verify login-node PAM access during and after a job. | All stated checks pass for every applicable target. |
| 41316 | `ORCH_FVT_PXEBOOT_V052` | `test_slurm_compiler_ldap_jobs` | `slurm_ldap` | `buildstream`, `functional`, `non_disruptive`, `openldap`, `sanity`, `slurm` | Submit an LDAP-owned job from every login-compiler node. | The submission completes with the expected final state and output. |
| 41317 | `ORCH_FVT_PXEBOOT_V053` | `test_slurm_compiler_pam_job_access` | `slurm_ldap` | `buildstream`, `functional`, `non_disruptive`, `openldap`, `sanity`, `slurm` | Verify login-compiler PAM access during and after a job. | All stated checks pass for every applicable target. |

The two external LDAP cases run first because the LDAP authentication and
job cases depend on the proxied directory. Every case that logs in or runs
jobs as the LDAP test identity skips unless OpenLDAP is enabled and
`validate_external_ldap: true`. `configure_external_ldap` controls only
whether the proxy case may reconcile `slapd.conf`; with it false, the case
checks the existing deployed proxy and reports mismatches as failures.
`test_slurm_pam_policy` verifies only the PAM/SSHD configuration and runs
whenever OpenLDAP is enabled.

### Slurm GPU (`slurm_gpu`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 41401 | `ORCH_FVT_PXEBOOT_V054` | `test_slurm_gpu_inventory` | `slurm_gpu` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify NVIDIA runtime state on scheduler-declared GPU nodes. | All stated checks pass for every applicable target. |
| 41402 | `ORCH_FVT_PXEBOOT_V055` | `test_slurm_gpu_job` | `slurm_gpu` | `buildstream`, `functional`, `non_disruptive`, `sanity`, `slurm` | Allocate a GPU through Slurm and query the device. | The allocation succeeds and the requested device is visible. |
| 41403 | `ORCH_FVT_PXEBOOT_V056` | `test_slurm_gpu_memory_stress` | `slurm_gpu` | `buildstream`, `functional`, `non_disruptive`, `sanity`, `slurm` | Compile and run a bounded GPU memory workload through Slurm. | Compilation and bounded workload execution complete successfully. |

### DCGM / CUDA (`slurm_dcgm`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 41501 | `ORCH_FVT_PXEBOOT_V522` | `test_dcgm_cuda_validation` | `slurm_dcgm` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify NVIDIA driver and CUDA toolkit are installed on GPU nodes. | All stated checks pass for every applicable target. |
| 41502 | `ORCH_FVT_PXEBOOT_V502` | `test_dcgm_cuda_atomic_lock` | `slurm_dcgm` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify CUDA toolkit is installed to /hpc_tools/cuda via atomic lock. | All stated checks pass for every applicable target. |
| 41503 | `ORCH_FVT_PXEBOOT_V508` | `test_dcgm_cuda_compute_node` | `slurm_dcgm` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify both CUDA toolkit and CUDA driver on compute nodes. | All stated checks pass for every applicable target. |
| 41504 | `ORCH_FVT_PXEBOOT_V507` | `test_dcgm_cuda_login_compiler` | `slurm_dcgm` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify CUDA toolkit accessible on login_compiler nodes. | All stated checks pass for every applicable target. |
| 41505 | `ORCH_FVT_PXEBOOT_V503` | `test_dcgm_package_installed` | `slurm_dcgm` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify datacenter-gpu-manager RPM and dcgmi binary on GPU nodes. | All stated checks pass for every applicable target. |
| 41506 | `ORCH_FVT_PXEBOOT_V504` | `test_dcgm_daemon_running` | `slurm_dcgm` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify nvidia-dcgm service is active and enabled on GPU nodes. | All stated checks pass for every applicable target. |
| 41507 | `ORCH_FVT_PXEBOOT_V505` | `test_dcgm_gpu_discovery` | `slurm_dcgm` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify dcgmi discovery enumerates GPUs with unique UUIDs. | All stated checks pass for every applicable target. |
| 41508 | `ORCH_FVT_PXEBOOT_V506` | `test_dcgm_gpu_metrics` | `slurm_dcgm` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify dcgmi dmon returns metric samples for each GPU node. | All stated checks pass for every applicable target. |
| 41509 | `ORCH_FVT_PXEBOOT_V509` | `test_dcgm_multi_gpu_discovery` | `slurm_dcgm` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify dcgmi discovery on multi-GPU nodes. | All stated checks pass for every applicable target. |
| 41510 | `ORCH_FVT_PXEBOOT_V510` | `test_dcgm_multi_gpu_no_login_compiler` | `slurm_dcgm` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify GPU nodes work without login_compiler present. | All stated checks pass for every applicable target. |
| 41511 | `ORCH_FVT_PXEBOOT_V511` | `test_dcgm_multi_login_compiler_lock` | `slurm_dcgm` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify CUDA toolkit install uses atomic lock with multiple login_compilers. | All stated checks pass for every applicable target. |
| 41512 | `ORCH_FVT_PXEBOOT_V512` | `test_dcgm_toolkit_nfs_storage` | `slurm_dcgm` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify /hpc_tools is NFS-mounted and CUDA toolkit accessible. | All stated checks pass for every applicable target. |
| 41513 | `ORCH_FVT_PXEBOOT_V513` | `test_dcgm_rhel_compatibility` | `slurm_dcgm` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify GPU node OS is a supported RHEL version. | All stated checks pass for every applicable target. |
| 41514 | `ORCH_FVT_PXEBOOT_V514` | `test_dcgm_cuda_version_compatibility` | `slurm_dcgm` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify CUDA toolkit and DCGM daemon version compatibility. | All stated checks pass for every applicable target. |
| 41515 | `ORCH_FVT_PXEBOOT_V515` | `test_dcgm_neg_cuda_prerequisite` | `slurm_dcgm` | `buildstream`, `functional`, `slurm` | Verify DCGM deployment requires CUDA driver as a prerequisite. | All stated checks pass for every applicable target. |
| 41516 | `ORCH_FVT_PXEBOOT_V516` | `test_dcgm_neg_daemon_recovery` | `slurm_dcgm` | `buildstream`, `functional`, `slurm` | Simulate DCGM daemon crash via SIGKILL and verify systemd restarts it. | The node returns within the bounded wait and every stated postcondition check passes. |
| 41517 | `ORCH_FVT_PXEBOOT_V517` | `test_dcgm_neg_socket_inaccessible` | `slurm_dcgm` | `buildstream`, `functional`, `slurm` | Remove DCGM Unix socket and verify dcgmi returns a clear error. | The expected rejection occurs and no prohibited state is accepted. |
| 41518 | `ORCH_FVT_PXEBOOT_V518` | `test_dcgm_neg_package_install_failure` | `slurm_dcgm` | `buildstream`, `functional`, `slurm` | Verify error handling when datacenter-gpu-manager package is unavailable. | The expected rejection occurs and no prohibited state is accepted. |

DCGM cases skip when no GPU GRES nodes are found in the Slurm inventory.

### Slurm OpenMPI (`slurm_openmpi`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 41601 | `ORCH_FVT_PXEBOOT_V057` | `test_slurm_openmpi_installation` | `slurm_openmpi` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify OpenMPI discovery and version on every compute node. | All stated checks pass for every applicable target. |
| 41602 | `ORCH_FVT_PXEBOOT_V058` | `test_slurm_openmpi_job` | `slurm_openmpi` | `buildstream`, `functional`, `non_disruptive`, `sanity`, `slurm` | Run an OpenMPI-backed job when OpenMPI is configured. | The operation completes successfully and returns the expected result. |

### Slurm UCX (`slurm_ucx`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 41701 | `ORCH_FVT_PXEBOOT_V059` | `test_slurm_ucx_transport` | `slurm_ucx` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify UCX exposes an InfiniBand-capable transport. | All stated checks pass for every applicable target. |

### Slurm InfiniBand (`slurm_infiniband`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 41801 | `ORCH_FVT_PXEBOOT_V060` | `test_slurm_infiniband_configuration` | `slurm_infiniband` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify mapped IB interface, address, prefix, link, MTU, and OFED. | All stated checks pass for every applicable target. |
| 41802 | `ORCH_FVT_PXEBOOT_V061` | `test_slurm_infiniband_connectivity` | `slurm_infiniband` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | Verify every mapped IB endpoint can reach every mapped peer. | All stated checks pass for every applicable target. |

### Slurm Apptainer (`slurm_apptainer`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 41901 | `ORCH_FVT_PXEBOOT_V063` | `test_apptainer_runtime` | `slurm_apptainer` | `apptainer`, `buildstream`, `non_disruptive`, `sanity` | Verify the Apptainer executable and version on every compute node. | All stated checks pass for every applicable target. |
| 41902 | `ORCH_FVT_PXEBOOT_V064` | `test_apptainer_shared_artifacts` | `slurm_apptainer` | `apptainer`, `buildstream`, `non_disruptive`, `sanity` | Verify shared image directories and downloader artifacts. | All stated checks pass for every applicable target. |
| 41903 | `ORCH_FVT_PXEBOOT_V065` | `test_apptainer_pulp_policy` | `slurm_apptainer` | `apptainer`, `buildstream`, `non_disruptive`, `sanity` | Verify the generated downloader uses only the configured Pulp source. | All stated checks pass for every applicable target. |
| 41904 | `ORCH_FVT_PXEBOOT_V066` | `test_apptainer_shared_storage` | `slurm_apptainer` | `apptainer`, `buildstream`, `non_disruptive`, `sanity` | Verify /hpc_tools is a shared mounted filesystem on every compute. | All stated checks pass for every applicable target. |
| 41905 | `ORCH_FVT_PXEBOOT_V067` | `test_apptainer_download` | `slurm_apptainer` | `apptainer`, `buildstream`, `functional`, `image_download`, `non_disruptive`, `sanity` | Run the deployed downloader and require at least one usable SIF. | The operation completes successfully and returns the expected result. |
| 41906 | `ORCH_FVT_PXEBOOT_V068` | `test_apptainer_download_idempotency` | `slurm_apptainer` | `apptainer`, `buildstream`, `functional`, `image_download`, `non_disruptive`, `sanity` | Rerun the downloader and verify existing image metadata is unchanged. | The repeated operation succeeds without changing protected state. |
| 41907 | `ORCH_FVT_PXEBOOT_V069` | `test_apptainer_download_memory` | `slurm_apptainer` | `apptainer`, `buildstream`, `functional`, `image_download`, `non_disruptive`, `sanity` | Run the downloader and enforce a bounded peak resident-memory use. | The operation completes successfully and returns the expected result. |
| 41908 | `ORCH_FVT_PXEBOOT_V070` | `test_apptainer_image_inventory` | `slurm_apptainer` | `apptainer`, `buildstream`, `non_disruptive`, `sanity` | Verify every compute sees one consistent non-empty SIF inventory. | All stated checks pass for every applicable target. |
| 41909 | `ORCH_FVT_PXEBOOT_V071` | `test_apptainer_sif_format` | `slurm_apptainer` | `apptainer`, `buildstream`, `non_disruptive`, `sanity` | Verify each discovered image is a valid inspectable SIF. | All stated checks pass for every applicable target. |
| 41910 | `ORCH_FVT_PXEBOOT_V072` | `test_apptainer_sif_permissions` | `slurm_apptainer` | `apptainer`, `buildstream`, `non_disruptive`, `sanity` | Verify shared SIF files are non-empty and world-readable. | All stated checks pass for every applicable target. |
| 41911 | `ORCH_FVT_PXEBOOT_V073` | `test_apptainer_sif_integrity` | `slurm_apptainer` | `apptainer`, `buildstream`, `non_disruptive`, `sanity` | Verify the selected SIF has the same checksum on every compute. | All stated checks pass for every applicable target. |
| 41912 | `ORCH_FVT_PXEBOOT_V074` | `test_apptainer_ldap_readability` | `slurm_apptainer` | `apptainer`, `non_disruptive`, `sanity` | Verify the LDAP test identity can read a shared SIF when enabled. | All stated checks pass for every applicable target. |
| 41913 | `ORCH_FVT_PXEBOOT_V075` | `test_apptainer_non_root_execution` | `slurm_apptainer` | `apptainer`, `functional`, `non_disruptive`, `sanity` | Verify an unprivileged local identity can execute a shared SIF. | All stated checks pass for every applicable target. |
| 41914 | `ORCH_FVT_PXEBOOT_V076` | `test_apptainer_missing_image_contract` | `slurm_apptainer` | `apptainer`, `functional`, `negative`, `non_disruptive` | Verify the downloader records pull failures and exits non-zero. | The expected rejection occurs and no prohibited state is accepted. |
| 41915 | `ORCH_FVT_PXEBOOT_V077` | `test_apptainer_single_node_job` | `slurm_apptainer` | `apptainer`, `buildstream`, `functional`, `non_disruptive`, `sanity` | Run one exact-node container job on every mapped compute. | The operation completes successfully and returns the expected result. |
| 41916 | `ORCH_FVT_PXEBOOT_V078` | `test_apptainer_multi_node_job` | `slurm_apptainer` | `apptainer`, `buildstream`, `functional`, `non_disruptive`, `sanity` | Run one container allocation spanning all mapped computes. | The operation completes successfully and returns the expected result. |
| 41917 | `ORCH_FVT_PXEBOOT_V079` | `test_apptainer_ldap_job` | `slurm_apptainer` | `apptainer`, `functional`, `non_disruptive`, `sanity` | Run targeted container jobs as the configured LDAP test identity. | The operation completes successfully and returns the expected result. |
| 41918 | `ORCH_FVT_PXEBOOT_V080` | `test_apptainer_concurrent_jobs` | `slurm_apptainer` | `apptainer`, `buildstream`, `functional`, `non_disruptive`, `sanity` | Run bounded concurrent container jobs on distinct computes. | The operation completes successfully and returns the expected result. |
| 41919 | `ORCH_FVT_PXEBOOT_V081` | `test_apptainer_invalid_sif` | `slurm_apptainer` | `apptainer`, `functional`, `negative`, `non_disruptive` | Verify a nonexistent SIF fails through the Slurm execution path. | The expected rejection occurs and no prohibited state is accepted. |
| 41920 | `ORCH_FVT_PXEBOOT_V082` | `test_apptainer_restricted_sif` | `slurm_apptainer` | `apptainer`, `functional`, `negative`, `non_disruptive` | Verify an unprivileged identity cannot execute a mode-0600 SIF. | The expected rejection occurs and no prohibited state is accepted. |
| 41921 | `ORCH_FVT_PXEBOOT_V083` | `test_apptainer_nfs_visibility` | `slurm_apptainer` | `apptainer`, `buildstream`, `functional`, `non_disruptive`, `sanity` | Verify containers can read the shared image path on every compute. | All stated checks pass for every applicable target. |
| 41922 | `ORCH_FVT_PXEBOOT_V084` | `test_apptainer_slurm_environment` | `slurm_apptainer` | `apptainer`, `buildstream`, `functional`, `non_disruptive`, `sanity` | Verify Slurm allocation variables propagate into containers. | All stated checks pass for every applicable target. |
| 41923 | `ORCH_FVT_PXEBOOT_V085` | `test_apptainer_job_array` | `slurm_apptainer` | `apptainer`, `buildstream`, `functional`, `non_disruptive`, `sanity` | Submit and wait for a bounded Apptainer Slurm job array. | The submission completes with the expected final state and output. |
| 41924 | `ORCH_FVT_PXEBOOT_V086` | `test_apptainer_failure_cleanup` | `slurm_apptainer` | `apptainer`, `functional`, `negative`, `non_disruptive` | Verify a failed image launch leaves no matching runtime process. | The expected rejection occurs and no prohibited state is accepted. |
| 41925 | `ORCH_FVT_PXEBOOT_V087` | `test_apptainer_gpu_access` | `slurm_apptainer` | `apptainer`, `buildstream`, `functional`, `non_disruptive`, `sanity` | Verify scheduler-declared GPU nodes expose GPUs in the container. | All stated checks pass for every applicable target. |
| 41926 | `ORCH_FVT_PXEBOOT_V088` | `test_apptainer_gpu_count` | `slurm_apptainer` | `apptainer`, `buildstream`, `functional`, `non_disruptive`, `sanity` | Verify each container sees the same GPU count as its host. | All stated checks pass for every applicable target. |
| 41927 | `ORCH_FVT_PXEBOOT_V089` | `test_apptainer_cuda_workload` | `slurm_apptainer` | `apptainer`, `buildstream`, `functional`, `non_disruptive`, `sanity` | Execute a bounded NVIDIA device query in each GPU container. | The operation completes successfully and returns the expected result. |
| 41928 | `ORCH_FVT_PXEBOOT_V090` | `test_apptainer_gpu_memory` | `slurm_apptainer` | `apptainer`, `buildstream`, `functional`, `non_disruptive`, `sanity` | Verify the GPU query leaves no material device-memory allocation. | All stated checks pass for every applicable target. |
| 41929 | `ORCH_FVT_PXEBOOT_V091` | `test_apptainer_infiniband` | `slurm_apptainer` | `apptainer`, `buildstream`, `functional`, `non_disruptive`, `sanity` | Verify mapped compute nodes expose InfiniBand devices in containers. | All stated checks pass for every applicable target. |
| 41930 | `ORCH_FVT_PXEBOOT_V092` | `test_apptainer_reboot_storage` | `slurm_apptainer` | `apptainer`, `reboot` | Reboot one compute and verify the shared mount and SIF checksum. | The node returns within the bounded wait and every stated post-reboot check passes. |
| 41931 | `ORCH_FVT_PXEBOOT_V093` | `test_apptainer_reboot_job` | `slurm_apptainer` | `apptainer`, `reboot` | Run an exact-node container job after the authorized reboot. | The node returns within the bounded wait and every stated post-reboot check passes. |
| 41932 | `ORCH_FVT_PXEBOOT_V094` | `test_apptainer_reboot_artifacts` | `slurm_apptainer` | `apptainer`, `reboot` | Verify downloader artifacts and policy after the authorized reboot. | The node returns within the bounded wait and every stated post-reboot check passes. |

Image download has a 20-minute ceiling with polling progress every 20
seconds. The reboot cases share one reboot state and run last in the suite.

### Slurm HPC benchmarks (`slurm_hpc_benchmarks`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 42001 | `ORCH_FVT_PXEBOOT_V225` | `test_hpc_benchmarks_prerequisites` | `slurm_hpc_benchmarks` | `benchmark`, `functional`, `non_disruptive`, `sanity`, `slurm` | V225: Verify script presence, platform helper, tool list, and /hpc_tools mount (NFS export check is informational). | Every mapped compute passes before downloads begin. |
| 42002 | `ORCH_FVT_PXEBOOT_V226` | `test_hpc_benchmarks_staging_fingerprint_idempotency` | `slurm_hpc_benchmarks` | `benchmark`, `functional`, `non_disruptive`, `slurm` | V226: Pull all applicable tools per live platform; validate tarballs and repeat. | Initial downloads succeed; the rerun performs zero downloads and preserves SHA-256, size, and mtime. |
| 42003 | `ORCH_FVT_PXEBOOT_V227` | `test_hpc_benchmarks_concurrent_staging` | `slurm_hpc_benchmarks` | `benchmark`, `functional`, `non_disruptive`, `slurm` | V227: Start two same-platform compute pulls together on shared storage. | One process downloads each tool once; both see the same archives. |
| 42004 | `ORCH_FVT_PXEBOOT_V223` | `test_hpc_benchmarks_run_staging` | `slurm_hpc_benchmarks` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | TC-00: Execute pull_benchmarks.sh to populate staged artifacts before the verification cases. | All stated checks pass for every applicable target. |
| 42005 | `ORCH_FVT_PXEBOOT_V200` | `test_hpc_benchmarks_json_declaration` | `slurm_hpc_benchmarks` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | TC-01: Verify benchmark_tools.list is deployed and non-empty per arch. | All stated checks pass for every applicable target. |
| 42006 | `ORCH_FVT_PXEBOOT_V201` | `test_hpc_benchmarks_local_repo_sync` | `slurm_hpc_benchmarks` | `non_disruptive`, `sanity`, `slurm` | TC-02: Verify each declared tool has files under the Pulp offline URL. | All stated checks pass for every applicable target. |
| 42007 | `ORCH_FVT_PXEBOOT_V202` | `test_hpc_benchmarks_tools_dir_creation` | `slurm_hpc_benchmarks` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | TC-03: Verify /hpc_tools directory layout and 0755 permissions. | All stated checks pass for every applicable target. |
| 42008 | `ORCH_FVT_PXEBOOT_V203` | `test_hpc_benchmarks_artifact_copy` | `slurm_hpc_benchmarks` | `non_disruptive`, `sanity`, `slurm` | TC-04: Verify declared benchmark artifacts are staged per tool. | The operation completes successfully and returns the expected result. |
| 42009 | `ORCH_FVT_PXEBOOT_V204` | `test_hpc_benchmarks_msr_safe_arch_boundary` | `slurm_hpc_benchmarks` | `non_disruptive`, `sanity`, `slurm` | TC-05: Verify msr-safe is staged only for x86_64 nodes. | All stated checks pass for every applicable target. |
| 42010 | `ORCH_FVT_PXEBOOT_V211` | `test_hpc_benchmarks_post_staging_validation` | `slurm_hpc_benchmarks` | `non_disruptive`, `sanity`, `slurm` | TC-12: Verify post-staging validation of benchmark tool directories. | All stated checks pass for every applicable target. |
| 42011 | `ORCH_FVT_PXEBOOT_V212` | `test_hpc_benchmarks_rhel_compatibility` | `slurm_hpc_benchmarks` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | TC-13: Verify every compute node runs the targeted RHEL major. | All stated checks pass for every applicable target. |
| 42012 | `ORCH_FVT_PXEBOOT_V219` | `test_hpc_benchmarks_platform_script` | `slurm_hpc_benchmarks` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | TC-06a: Verify omnia_platform.sh deployment and platform detection. | All stated checks pass for every applicable target. |
| 42013 | `ORCH_FVT_PXEBOOT_V220` | `test_hpc_benchmarks_container_image_list` | `slurm_hpc_benchmarks` | `non_disruptive`, `sanity`, `slurm` | TC-06b: Verify container_image.list deployment and content validation. | All stated checks pass for every applicable target. |
| 42014 | `ORCH_FVT_PXEBOOT_V221` | `test_hpc_benchmarks_platform_directory_structure` | `slurm_hpc_benchmarks` | `non_disruptive`, `sanity`, `slurm` | TC-06c: Verify platform-specific directory structure exists per architecture. | All stated checks pass for every applicable target. |
| 42015 | `ORCH_FVT_PXEBOOT_V222` | `test_hpc_benchmarks_offline_package_copy` | `slurm_hpc_benchmarks` | `non_disruptive`, `sanity`, `slurm` | TC-06d: Verify offline packages are copied to slurm_config_path/packages/{arch}/. | All stated checks pass for every applicable target. |
| 42016 | `ORCH_FVT_PXEBOOT_V205` | `test_hpc_benchmarks_container_first_guidance` | `slurm_hpc_benchmarks` | `non_disruptive`, `sanity`, `slurm` | TC-06: Verify pull_benchmarks.sh and benchmark_tools.list are deployed. | All stated checks pass for every applicable target. |
| 42017 | `ORCH_FVT_PXEBOOT_V206` | `test_hpc_benchmarks_source_only_delivery` | `slurm_hpc_benchmarks` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | TC-07: Verify no compile/build commands are staged with the artifacts. | All stated checks pass for every applicable target. |
| 42018 | `ORCH_FVT_PXEBOOT_V209` | `test_hpc_benchmarks_nfs_accessibility` | `slurm_hpc_benchmarks` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | TC-10: Verify /hpc_tools NFS is mounted and readable on compute nodes. | All stated checks pass for every applicable target. |
| 42019 | `ORCH_FVT_PXEBOOT_V208` | `test_hpc_benchmarks_e2e_provisioning` | `slurm_hpc_benchmarks` | `non_disruptive`, `sanity`, `slurm` | TC-09: Verify the end-to-end benchmark provisioning pipeline. | All stated checks pass for every applicable target. |
| 42020 | `ORCH_FVT_PXEBOOT_V224` | `test_hpc_benchmarks_cleanup_staging` | `slurm_hpc_benchmarks` | `buildstream`, `non_disruptive`, `sanity`, `slurm` | TC-00b: Remove staged benchmark tool directories after verification (controlled by `cleanup_benchmark_tools` in `test_config.yml`). | All stated checks pass for every applicable target. |
| 42021 | `ORCH_FVT_PXEBOOT_V213` | `test_hpc_benchmarks_cuda_flow_unaffected` | `slurm_hpc_benchmarks` | `destructive`, `functional`, `slurm` | TC-14: Verify /hpc_tools/cuda is unchanged after benchmark staging. | All stated checks pass for every applicable target. |
| 42022 | `ORCH_FVT_PXEBOOT_V214` | `test_hpc_benchmarks_nvhpc_flow_unaffected` | `slurm_hpc_benchmarks` | `destructive`, `functional`, `slurm` | TC-15: Verify /hpc_tools/nvidia_sdk is unchanged after staging. | All stated checks pass for every applicable target. |
| 42023 | `ORCH_FVT_PXEBOOT_V215` | `test_hpc_benchmarks_container_image_unaffected` | `slurm_hpc_benchmarks` | `destructive`, `functional`, `slurm` | TC-16: Verify /hpc_tools/container_images is unchanged after staging. | All stated checks pass for every applicable target. |
| 42024 | `ORCH_FVT_PXEBOOT_V216` | `test_hpc_benchmarks_openmpi_unaffected` | `slurm_hpc_benchmarks` | `destructive`, `functional`, `slurm` | TC-17: Verify OpenMPI/UCX discovery is stable across a staging run. | All stated checks pass for every applicable target. |
| 42025 | `ORCH_FVT_PXEBOOT_V210` | `test_hpc_benchmarks_airgapped_staging` | `slurm_hpc_benchmarks` | `destructive`, `slurm` | TC-11: Verify staging succeeds while external egress is unavailable. | All stated checks pass for every applicable target. |
| 42026 | `ORCH_FVT_PXEBOOT_V217` | `test_hpc_benchmarks_existing_dirs_preserved` | `slurm_hpc_benchmarks` | `destructive`, `slurm` | TC-18: Verify pre-existing /hpc_tools subdirs survive a staging run. | The operation completes successfully and returns the expected result. |
| 42027 | `ORCH_FVT_PXEBOOT_V218` | `test_hpc_benchmarks_staging_idempotency` | `slurm_hpc_benchmarks` | `destructive`, `slurm` | TC-19: Verify a second staging run keeps the /hpc_tools snapshot stable. | The repeated operation succeeds without changing protected state. |

### Additional cloud-init (`additional_cloud_init`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 40301 | `ORCH_FVT_PXEBOOT_V600` | `test_additional_cloud_init_smd_groups` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify SMD groups exist for additional cloud-init configuration. | All stated checks pass for every applicable target. |
| 40302 | `ORCH_FVT_PXEBOOT_V601` | `test_additional_cloud_init_metadata_groups` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify metadata-service groups and templates for additional cloud-init. | All stated checks pass for every applicable target. |
| 40303 | `ORCH_FVT_PXEBOOT_V602` | `test_additional_cloud_init_write_files` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify write_files entries were applied on provisioned nodes. | All stated checks pass for every applicable target. |
| 40304 | `ORCH_FVT_PXEBOOT_V603` | `test_additional_cloud_init_runcmd` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify runcmd entries executed during cloud-init on provisioned nodes. | All stated checks pass for every applicable target. |
| 40305 | `ORCH_FVT_PXEBOOT_V604` | `test_additional_cloud_init_common_template` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify common cloud-init template rendered with merge_how directive. | All stated checks pass for every applicable target. |
| 40306 | `ORCH_FVT_PXEBOOT_V605` | `test_additional_cloud_init_per_fg_template` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify per-FG cloud-init templates rendered correctly. | All stated checks pass for every applicable target. |
| 40307 | `ORCH_FVT_PXEBOOT_V606` | `test_additional_cloud_init_conditional_rendering` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify empty sections are omitted from rendered cloud-init templates. | All stated checks pass for every applicable target. |
| 40308 | `ORCH_FVT_PXEBOOT_V607` | `test_additional_cloud_init_bss_common` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify BSS registration for the common cloud-init group. | All stated checks pass for every applicable target. |
| 40309 | `ORCH_FVT_PXEBOOT_V608` | `test_additional_cloud_init_bss_per_fg` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify BSS registration for per-functional-group cloud-init groups. | All stated checks pass for every applicable target. |
| 40310 | `ORCH_FVT_PXEBOOT_V609` | `test_additional_cloud_init_merge_behavior` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify merge_how=no_replace preserves platform defaults. | All stated checks pass for every applicable target. |
| 40311 | `ORCH_FVT_PXEBOOT_V610` | `test_additional_cloud_init_rhel_compat` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify additional cloud-init works on RHEL 10.x nodes. | All stated checks pass for every applicable target. |
| 40312 | `ORCH_FVT_PXEBOOT_V611` | `test_additional_cloud_init_multi_fg_compat` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify additional cloud-init with multiple functional groups. | All stated checks pass for every applicable target. |
| 40313 | `ORCH_FVT_PXEBOOT_V613` | `test_additional_cloud_init_smd_stability` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity`, `state_stability` | Verify SMD group state is stable across consecutive reads. | All stated checks pass for every applicable target. |
| 40314 | `ORCH_FVT_PXEBOOT_V614` | `test_additional_cloud_init_bss_stability` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity`, `state_stability` | Verify BSS registration state is stable across consecutive reads. | All stated checks pass for every applicable target. |
| 40315 | `ORCH_FVT_PXEBOOT_V615` | `test_additional_cloud_init_pipeline_stability` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity`, `state_stability` | Verify full additional cloud-init pipeline state is stable. | All stated checks pass for every applicable target. |
| 40316 | `ORCH_FVT_PXEBOOT_V616` | `test_additional_cloud_init_e2e_common_only` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify common-section directives applied on all nodes. | All stated checks pass for every applicable target. |
| 40317 | `ORCH_FVT_PXEBOOT_V617` | `test_additional_cloud_init_e2e_per_fg_only` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify per-FG directives applied on matching nodes. | All stated checks pass for every applicable target. |
| 40318 | `ORCH_FVT_PXEBOOT_V618` | `test_additional_cloud_init_e2e_combined` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify end-to-end cloud-init with common + per-FG combined. | All stated checks pass for every applicable target. |
| 40319 | `ORCH_FVT_PXEBOOT_V619` | `test_additional_cloud_init_e2e_multiple_fgs` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify end-to-end cloud-init with multiple functional groups. | All stated checks pass for every applicable target. |
| 40320 | `ORCH_FVT_PXEBOOT_V620` | `test_additional_cloud_init_e2e_mixed_directives` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify end-to-end cloud-init with mixed write_files and runcmd. | All stated checks pass for every applicable target. |
| 40321 | `ORCH_FVT_PXEBOOT_V621` | `test_additional_cloud_init_e2e_packages` | `additional_cloud_init` | `additional_cloud_init`, `non_disruptive`, `sanity` | Verify additional cloud-init integration with additional packages. | All stated checks pass for every applicable target. |

Additional cloud-init tests skip automatically when
`validate_additional_cloud_init` is false in `test_config.yml`, or when
`additional_cloud_init_config_file` is empty or not configured in
`orchestrator_config.yml`. When enabled, V600-V601 verify controller-side
state (SMD groups and metadata-service templates); V602-V603 verify
node-side artifacts (files created by `write_files` and cloud-init completion
confirming `runcmd` execution); V604-V609 verify template rendering and BSS
registration; V610-V611 verify compatibility (RHEL, multi-FG);
V613-V615 verify state stability (SMD, BSS, full pipeline); V616-V621 verify
end-to-end node provisioning scenarios and package integration.

### VAST storage (`vast_storage`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 42101 | `ORCH_FVT_PXEBOOT_V700` | `test_vast_vastnfs_installation` | `vast_storage` | `sanity`, `vast_installation` | Verify vastnfs-ctl status on compute nodes. | All stated checks pass for every applicable target. |
| 42102 | `ORCH_FVT_PXEBOOT_V701` | `test_vast_mount_points` | `vast_storage` | `sanity`, `vast_mounts` | Verify /scratch, /home, /apps, /projects directories. | All stated checks pass for every applicable target. |
| 42103 | `ORCH_FVT_PXEBOOT_V702` | `test_vast_scratch_hostname_isolation` | `vast_storage` | `sanity`, `vast_scratch` | Verify /scratch/<hostname>/ per node; file isolation. | All stated checks pass for every applicable target. |
| 42104 | `ORCH_FVT_PXEBOOT_V703` | `test_vast_mount_options` | `vast_storage` | `sanity`, `vast_mounts` | Verify proto=rdma and port=20049 in /proc/mounts. | All stated checks pass for every applicable target. |
| 42105 | `ORCH_FVT_PXEBOOT_V704` | `test_vast_ldapuser_scratch_directory` | `vast_storage` | `sanity`, `vast_scratch` | Verify /scratch/<ldapuser>/ on login_compiler nodes. | All stated checks pass for every applicable target. |
| 42106 | `ORCH_FVT_PXEBOOT_V705` | `test_vast_ldapuser_subdirectories` | `vast_storage` | `sanity`, `vast_scratch` | Verify data/, jobs/, results/, tmp/ subdirectories. | All stated checks pass for every applicable target. |
| 42107 | `ORCH_FVT_PXEBOOT_V706` | `test_vast_ldapuser_permissions` | `vast_storage` | `sanity`, `vast_scratch` | Verify cross-user permission isolation. | All stated checks pass for every applicable target. |
| 42108 | `ORCH_FVT_PXEBOOT_V707` | `test_vast_scratch_isolation` | `vast_storage` | `sanity`, `vast_scratch` | Verify file isolation between scratch subdirectories. | All stated checks pass for every applicable target. |
| 42109 | `ORCH_FVT_PXEBOOT_V708` | `test_vast_control_node_no_vast` | `vast_storage` | `sanity`, `vast_targeting` | Verify Slurm control node has no VAST storage. | All stated checks pass for every applicable target. |
| 42110 | `ORCH_FVT_PXEBOOT_V709` | `test_vast_vastnfs_rpm_and_module` | `vast_storage` | `sanity`, `vast_installation` | Verify vastnfs RPM, kernel module, and service. | All stated checks pass for every applicable target. |
| 42111 | `ORCH_FVT_PXEBOOT_V710` | `test_vast_fstab_entries` | `vast_storage` | `sanity`, `vast_mounts` | Verify /etc/fstab entries with proto=rdma. | All stated checks pass for every applicable target. |
| 42112 | `ORCH_FVT_PXEBOOT_V711` | `test_vast_rdma_mount` | `vast_storage` | `sanity`, `vast_mounts` | Verify RDMA transport and 1 GB I/O checksum. | All stated checks pass for every applicable target. |
| 42113 | `ORCH_FVT_PXEBOOT_V712` | `test_vast_qss_mounts` | `vast_storage` | `sanity`, `vast_targeting` | Verify VAST on compute/login only; controller has none. | All stated checks pass for every applicable target. |
| 42114 | `ORCH_FVT_PXEBOOT_V713` | `test_vast_slurm_logs_persistence` | `vast_storage` | `sanity`, `vast_persistence` | Verify Slurm logs on persistent storage; sacct accessible. | All stated checks pass for every applicable target. |
| 42115 | `ORCH_FVT_PXEBOOT_V714` | `test_vast_control_node_mounts` | `vast_storage` | `sanity`, `vast_targeting` | Verify controller mount table (NFS/PV only, no VAST). | All stated checks pass for every applicable target. |
| 42116 | `ORCH_FVT_PXEBOOT_V715` | `test_vast_compute_node_mounts` | `vast_storage` | `sanity`, `vast_targeting` | Verify compute node mount table (NFS + VAST). | All stated checks pass for every applicable target. |
| 42117 | `ORCH_FVT_PXEBOOT_V716` | `test_vast_login_node_mounts` | `vast_storage` | `sanity`, `vast_targeting` | Verify login/compiler node mount table. | All stated checks pass for every applicable target. |

VAST checks apply only when `slurm_cluster[0].vast_storage_name` selects a VAST
storage entry. LDAP scratch checks use the `ldap_username` test credential.

### Kubernetes recovery (`kubernetes_recovery`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 42201 | `ORCH_FVT_PXEBOOT_V021` | `test_kubernetes_local_etcd_recovery` | `kubernetes_recovery` | `kubernetes`, `reboot` | Reboot a control plane and prove its local-etcd UUID is preserved. | The node returns within the bounded wait and every stated post-reboot check passes. |
| 42202 | `ORCH_FVT_PXEBOOT_V022` | `test_kubernetes_control_plane_recovery` | `kubernetes_recovery` | `kubernetes`, `reboot` | Reboot the VIP owner and verify control-plane recovery. | The node returns within the bounded wait and every stated post-reboot check passes. |
| 42203 | `ORCH_FVT_PXEBOOT_V918` | `test_kubernetes_haproxy_api_server_failover` | `kubernetes_recovery` | `fault_injection`, `kubernetes` | TC-FVT-017: in a multi-subnet cluster, stop one non-primary API server and, from every other node, run `kubectl get nodes` through `127.0.0.1:16443` and read the HAProxy log for the backend going DOWN. | Every other node reaches the API and logs the backend DOWN within the window; the API server is restored and HAProxy marks it UP. |
| 42204 | `ORCH_FVT_PXEBOOT_V919` | `test_kubernetes_haproxy_config_reload` | `kubernetes_recovery` | `fault_injection`, `kubernetes` | TC-FVT-030: append a valid line, then an invalid directive, to the shared `haproxy.cfg` and read each node's config-reloader. | The valid change is reloaded on every node without restarting the HAProxy container; the invalid change is rejected and the running configuration is kept; the original file is restored and every node reports its checksum. |
| 42205 | `ORCH_FVT_PXEBOOT_V920` | `test_kubernetes_haproxy_reboot_recovery` | `kubernetes_recovery` | `kubernetes`, `reboot` | AC-022: reboot one worker and one non-primary control plane of a multi-subnet cluster. | Each node returns with a new boot ID, finished cloud-init, Kubernetes Ready, a verified local endpoint, the central `haproxy.cfg` checksum and, for the control plane, healthy etcd. |
| 42206 | `ORCH_FVT_PXEBOOT_V922` | `test_kubernetes_haproxy_reboot_invalid_config` | `kubernetes_recovery` | `fault_injection`, `kubernetes`, `reboot` | Open question of the HAProxy reboot story: reboot one worker while the shared `haproxy.cfg` is invalid, record whether its local endpoint answers and the HAProxy container state, then restore the file. | The other nodes keep their endpoint; the original file is restored; the worker returns Ready with a verified endpoint and the central checksum. The observed behavior is reported, not asserted. Needs both markers: `--marker reboot,fault_injection`. |

The first two cases require two control planes and observe readiness from a node
that is not rebooted. After the reboot they wait, within bounded limits,
for a new boot ID, cloud-init, Kubernetes Ready, and healthy etcd
endpoints. The local-etcd case also requires `etcd-fstab-update.sh` to
finish on the new boot, `etcd-disk-setup.sh` not to run again, and the
mount source and UUID to be unchanged.

The HAProxy cases skip in a cluster whose control planes share one
admin subnet (kube-vip), whatever the worker placement. The fault cases
restore the API server or the shared `haproxy.cfg` before they finish and
print the manual restore step when that fails. Keep other reboots and
configuration changes away from the cluster while they run: during the
invalid-configuration window a node that restarts would read the invalid
file.

### Ordered Kubernetes reboot (`k8s_ordered_reboot`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 42361 | `ORCH_FVT_PXEBOOT_V901` | `test_k8s_ordered_reboot` | `k8s_ordered_reboot` | `functional`, `kubernetes`, `reboot` | Shut down all Kubernetes nodes in order and power them on with per-group verification. | Every group returns and the cluster is healthy. |
| 42362 | `ORCH_FVT_PXEBOOT_V921` | `test_kubernetes_haproxy_after_ordered_reboot` | `k8s_ordered_reboot` | `kubernetes`, `reboot` | In a multi-subnet cluster, repeat the local endpoint, central `haproxy.cfg` and per-node configuration checks after the all-node reboot. | The three checks pass; it skips in a kube-vip cluster. |

### Slurm recovery (`slurm_recovery`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 42301 | `ORCH_FVT_PXEBOOT_V062` | `test_slurm_cluster_recovery` | `slurm_recovery` | `functional`, `reboot`, `slurm` | Reboot mapped Slurm nodes and verify scheduler and workload recovery. | The node returns within the bounded wait and every stated post-reboot check passes. |

### Slurm node lifecycle (`slurm_lifecycle`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 42401 | `ORCH_FVT_PXEBOOT_V500` | `test_slurm_node_remove` | `slurm_lifecycle` | `functional`, `node_lifecycle`, `slurm` | Remove Slurm compute node(s) from PXE mapping, provision, verify. | The operation completes successfully and returns the expected result. |
| 42402 | `ORCH_FVT_PXEBOOT_V501` | `test_slurm_node_add` | `slurm_lifecycle` | `functional`, `node_lifecycle`, `slurm` | Restore removed node(s) to PXE mapping, provision, verify re-addition. | The operation completes successfully and returns the expected result. |

Node removal and re-addition use `slurm_lifecycle_remove_add_nodes` from
`test_config.yml`; they run only when `--marker` selects `node_lifecycle`.
Removal skips when the PXE mapping has fewer than two `slurm_node_*` entries,
and re-addition then skips because no backup is left.

### IPoIB network (`ipoib_network`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 42501 | `ORCH_FVT_PXEBOOT_V819` | `test_ipoib_mode_address_assignment` | `ipoib_network` | `buildstream`, `ipoib`, `non_disruptive` | Verify IB addresses assigned on each node match ib_addr_mode. | Each node carries exactly the IB addresses ib_addr_mode selects. |
| 42502 | `ORCH_FVT_PXEBOOT_V800` | `test_ipoib_address_state` | `ipoib_network` | `buildstream`, `ipoib`, `non_disruptive` | Verify each approved IPoIB address is static and healthy. | TC-FVT-015/017: every mode family's approved address has its prefix, is static, is the only global address of its family, and (IPv6) is DAD-clean. |
| 42503 | `ORCH_FVT_PXEBOOT_V801` | `test_ipoib_nm_profile` | `ipoib_network` | `buildstream`, `ipoib`, `non_disruptive` | Verify the IPoIB NetworkManager profile matches ib_addr_mode. | TC-FVT-002/009: methods follow the mode, assigned families carry the approved address, excluded families carry none, IPv6 privacy is off when IPv6 is assigned, no gateway. |
| 42504 | `ORCH_FVT_PXEBOOT_V802` | `test_ipoib_routes` | `ipoib_network` | `buildstream`, `ipoib`, `non_disruptive` | Verify IPoIB routing is on-link with no gateway or default route. | TC-FVT-009/015: per mode family, no gateway/default route on IB; peers route directly via IB from the approved source. |
| 42505 | `ORCH_FVT_PXEBOOT_V803` | `test_ipoib_peer_mesh` | `ipoib_network` | `buildstream`, `ipoib`, `non_disruptive` | Verify every IPoIB node reaches every peer in each ib_addr_mode family. | TC-FVT-023: every IB node reaches every IB peer over each mode family. |
| 42507 | `ORCH_FVT_PXEBOOT_V805` | `test_ipoib_slurm_nodeaddr` | `ipoib_network` | `buildstream`, `ipoib`, `non_disruptive`, `slurm` | Verify Slurm NodeAddr follows the IPoIB allocation. | TC-FVT-019/031: Slurm NodeAddr follows the IB allocation. |
| 42508 | `ORCH_FVT_PXEBOOT_V806` | `test_ipoib_custom_slurm_conf` | `ipoib_network` | `buildstream`, `ipoib`, `non_disruptive`, `slurm` | Verify custom slurm.conf nodes respond over IPoIB. | TC-FVT-027: custom slurm.conf nodes respond over IB. |
| 42509 | `ORCH_FVT_PXEBOOT_V807` | `test_ipoib_powervault_coexistence` | `ipoib_network` | `ipoib`, `non_disruptive`, `slurm` | Verify IPoIB and PowerVault iSCSI are both operational on the controller. | TC-FVT-024 S1: IB UP with approved address and PowerVault mounted together. |
| 42510 | `ORCH_FVT_PXEBOOT_V808` | `test_ipoib_powervault_iscsi_path` | `ipoib_network` | `ipoib`, `non_disruptive`, `slurm` | Verify PowerVault iSCSI traffic routes via Ethernet, not IPoIB. | TC-FVT-024 S2: iSCSI routes via Ethernet; no IB route captures the portals. |
| 42511 | `ORCH_FVT_PXEBOOT_V809` | `test_ipoib_powervault_dns_resilience` | `ipoib_network` | `ipoib`, `non_disruptive`, `slurm` | Verify IPoIB DNS injection does not break iSCSI target resolution. | TC-FVT-024 S4: IB DNS injection does not break iSCSI target discovery. |
| 42512 | `ORCH_FVT_PXEBOOT_V810` | `test_ipoib_powervault_nfs_coexistence` | `ipoib_network` | `ipoib`, `non_disruptive`, `slurm` | Verify controller NFS, PowerVault, and IPoIB coexist. | TC-FVT-024 S5: NFS (TCP, Ethernet), PowerVault, and IB coexist without conflict. |
| 42513 | `ORCH_FVT_PXEBOOT_V811` | `test_ipoib_powervault_ib_reprovision` | `ipoib_network` | `fault_injection`, `ipoib`, `slurm` | Verify PowerVault binds and Slurm state survive IPoIB re-provisioning. | TC-FVT-024 S3: PowerVault binds and Slurm state survive IB re-provisioning. |
| 42514 | `ORCH_FVT_PXEBOOT_V818` | `test_ipoib_slurm_comm_path` | `ipoib_network` | `buildstream`, `ipoib`, `non_disruptive`, `slurm` | Verify Slurm job traffic crosses IPoIB in the ib_addr_mode family, not Ethernet. | TC-FVT-023 ext: every captured slurmd, srun I/O, and slurmctld packet uses the IB interface in the NodeAddr family (IPv4 for ipv4-only, IPv6 otherwise). |

`ipoib_network` (42500) intentionally follows `slurm_lifecycle`, so its NodeAddr
check also covers nodes re-added by that suite (TC-FVT-031).

Every `ipoib_network` check verifies the active `ib_addr_mode` instead of
skipping other modes: ipv4-only validates IB IPv4, ipv6-only validates IB IPv6,
and dual-stack validates both. Slurm checks use the NodeAddr family (IPv4 for
ipv4-only, IPv6 otherwise). In ipv4-only the product leaves the profile's
`ipv6.method` unmanaged, so V801 does not assert it; V819 still fails on any
global IPv6 address on the IB interface.

### IPoIB resilience (`ipoib_resilience`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 42601 | `ORCH_FVT_PXEBOOT_V812` | `test_ipoib_failure_dual_stack` | `ipoib_resilience` | `fault_injection`, `ipoib` | Verify dual-stack IPv6 failure reports DEGRADED_IPV6 with IPv4 preserved. | TC-FVT-016 S1: dual-stack IPv6 failure is DEGRADED_IPV6; IPv4 is preserved. |
| 42611 | `ORCH_FVT_PXEBOOT_V814` | `test_ipoib_nodeaddr_reapply` | `ipoib_resilience` | `ipoib`, `reprovision`, `slurm` | Verify Slurm NodeAddr is unchanged after provision reapplication. | TC-FVT-020: NodeAddr values are unchanged and unique after provision reruns. |
| 42621 | `ORCH_FVT_PXEBOOT_V815` | `test_ipoib_controller_reboot_recovery` | `ipoib_resilience` | `ipoib`, `reboot`, `slurm` | Verify Slurm controller reboot with IPoIB recovery. | TC-FVT-025: IB, services, PowerVault, IB mesh, and accounting recover. |
| 42631 | `ORCH_FVT_PXEBOOT_V816` | `test_ipoib_compute_reboot_recovery` | `ipoib_resilience` | `ipoib`, `reboot`, `slurm` | Verify Slurm compute node reboot with IPoIB recovery. | TC-FVT-026 S1-S4,S6: one compute recovers IB; peers and jobs are undisturbed. |
| 42632 | `ORCH_FVT_PXEBOOT_V817` | `test_ipoib_compute_multi_reboot_recovery` | `ipoib_resilience` | `ipoib`, `reboot`, `slurm` | Verify simultaneous compute reboot restores the IPoIB mesh and MPI. | TC-FVT-026 S5: simultaneous compute reboot restores the full mesh and MPI over IB. |

Every mutation is opt-in and restores the node before the check returns:
`fault_injection` cases remove and restore the approved IPv6 address on one
compute node or re-run the node IB configuration script, the `reprovision`
case re-runs `orchestrator.yml --tags provision`, and `reboot` cases reboot
the controller or compute nodes.

## Validate test cases

The `validate` tests run on their own (`validate` is excluded from `verify` of all tags, like `cleanup`) and need no cluster: they exercise the IPoIB IPv6 validation, rendering and publication code of the Orchestrator in process. Their order numbers start at 70000, in the `validate` block of `TEST_ORDER_BLOCKS`.

### IPoIB IPv6 (`ipv6_ib`)

`test_ipv6_nm_publication.py` covers the NetworkManager profile, SMD registration and idempotent reapplication; `test_ipv6_validation_allocation.py` covers allocation validation (ER-ORCH-005).

| Order | TC ID | Test | Suite | Markers | Validation |
|---:|---|---|---|---|---|
| 70101 | `ORCH_FVT_IPV6_E030` | `test_dual_stack_nmcli_profile` | `ipv6_ib` | `ipoib`, `functional` | Dual-stack NM profile correctly rendered. |
| 70102 | `ORCH_FVT_IPV6_E031` | `test_no_ipoib_gateway` | `ipv6_ib` | `ipoib`, `functional` | No IPoIB gateway or default route created. |
| 70103 | `ORCH_FVT_IPV6_E032` | `test_privacy_extensions_disabled` | `ipv6_ib` | `ipoib`, `functional` | Privacy extensions disabled on IPoIB interface. |
| 70104 | `ORCH_FVT_IPV6_E033` | `test_gateway_in_allocation_rejected` | `ipv6_ib` | `ipoib`, `functional` | Routed input rejected with specific error. |
| 70105 | `ORCH_FVT_IPV6_E034` | `test_smd_receives_both_families` | `ipv6_ib` | `ipoib`, `functional` | SMD includes all applicable approved addresses. |
| 70106 | `ORCH_FVT_IPV6_E035` | `test_smd_multi_rail` | `ipv6_ib` | `ipoib`, `functional` | Multi-rail node has two SMD interface entries. |
| 70107 | `ORCH_FVT_IPV6_E040` | `test_reapplication_same_output` | `ipv6_ib` | `ipoib`, `functional` | Reapplying unchanged snapshot is idempotent. |
| 70108 | `ORCH_FVT_IPV6_E041` | `test_changed_snapshot_triggers_reapplication` | `ipv6_ib` | `ipoib`, `functional` | Changed snapshot triggers reapplication. |
| 70109 | `ORCH_FVT_IPV6_E001` | `test_dual_stack_accepted` | `ipv6_ib` | `ipoib`, `functional` | Dual-stack mode accepts both IPv4 and IPv6. |
| 70110 | `ORCH_FVT_IPV6_E002` | `test_dual_stack_missing_ipv6_prefix_rejected` | `ipv6_ib` | `ipoib`, `functional` | Missing IPv6 prefix in dual-stack is rejected. |
| 70111 | `ORCH_FVT_IPV6_E003` | `test_ipv6_only_mode_accepted` | `ipv6_ib` | `ipoib`, `functional` | IPv6-only mode works without IPv4 addresses. |
| 70112 | `ORCH_FVT_IPV6_E004` | `test_ipv6_only_no_ipv4_required` | `ipv6_ib` | `ipoib`, `functional` | IPv6-only interface has no IPv4 requirement. |
| 70113 | `ORCH_FVT_IPV6_E005` | `test_ipv4_only_passes_validation` | `ipv6_ib` | `ipoib`, `functional` | Existing IPv4-only configurations not disrupted. |
| 70114 | `ORCH_FVT_IPV6_E006` | `test_ipv4_only_legacy_adapter_works` | `ipv6_ib` | `ipoib`, `functional` | IPv4-only interface projects to flat IB_IPV4. |
| 70115 | `ORCH_FVT_IPV6_E007` | `test_malformed_prefix_rejected` | `ipv6_ib` | `ipoib`, `functional` | Malformed prefix rejected before provisioning. |
| 70116 | `ORCH_FVT_IPV6_E008` | `test_overlapping_prefix_addresses_detected` | `ipv6_ib` | `ipoib`, `functional` | Overlapping prefix addresses are detected. |
| 70117 | `ORCH_FVT_IPV6_E009` | `test_ipv4_prefix_for_ipv6_family_rejected` | `ipv6_ib` | `ipoib`, `functional` | Wrong address family prefix is rejected. |
| 70118 | `ORCH_FVT_IPV6_E010` | `test_single_interface_produces_one_item` | `ipv6_ib` | `ipoib`, `functional` | Single-interface host produces one-item collection. |
| 70119 | `ORCH_FVT_IPV6_E011` | `test_multi_interface_produces_multi_item` | `ipv6_ib` | `ipoib`, `functional` | Multi-interface host produces multi-item collection. |
| 70120 | `ORCH_FVT_IPV6_E012` | `test_multi_interface_same_workflow` | `ipv6_ib` | `ipoib`, `functional` | Both interfaces use the same normalization path. |
| 70121 | `ORCH_FVT_IPV6_E013` | `test_reserved_allocation_rejected` | `ipv6_ib` | `ipoib`, `functional` | Reserved allocation not rendered. |
| 70122 | `ORCH_FVT_IPV6_E014` | `test_retired_allocation_rejected` | `ipv6_ib` | `ipoib`, `functional` | Retired allocation not rendered. |
| 70123 | `ORCH_FVT_IPV6_E015` | `test_invalid_address_rejected_with_identity` | `ipv6_ib` | `ipoib`, `functional` | Invalid address rejected with full identity. |
| 70124 | `ORCH_FVT_IPV6_E016` | `test_address_outside_prefix_rejected` | `ipv6_ib` | `ipoib`, `functional` | Address outside approved_prefix rejected. |
| 70125 | `ORCH_FVT_IPV6_E017` | `test_prohibited_loopback_address_rejected` | `ipv6_ib` | `ipoib`, `functional` | Loopback address rejected in semantic check. |
| 70126 | `ORCH_FVT_IPV6_E018` | `test_compressed_expanded_duplicates` | `ipv6_ib` | `ipoib`, `functional` | Compressed and expanded IPv6 are duplicates. |
| 70127 | `ORCH_FVT_IPV6_E019` | `test_different_addresses_not_duplicate` | `ipv6_ib` | `ipoib`, `functional` | Different addresses are not flagged as duplicates. |
| 70128 | `ORCH_FVT_IPV6_E020` | `test_same_snapshot_produces_same_output` | `ipv6_ib` | `ipoib`, `functional` | Reapplying unchanged snapshot is idempotent. |
| 70129 | `ORCH_FVT_IPV6_E021` | `test_same_snapshot_revalidation` | `ipv6_ib` | `ipoib`, `functional` | Same snapshot re-validates without errors. |
| 70130 | `ORCH_FVT_IPV6_E022` | `test_failed_node_no_artifacts_valid_node_proceeds` | `ipv6_ib` | `ipoib`, `functional` | Failed node produces no artifacts. |
| 70131 | `ORCH_FVT_IPV6_E023` | `test_multiple_errors_on_one_node_all_collected` | `ipv6_ib` | `ipoib`, `functional` | Multiple errors on one node are all reported. |
| 70132 | `ORCH_FVT_IPV6_E024` | `test_file_load_and_full_pipeline` | `ipv6_ib` | `ipoib`, `functional` | End-to-end pipeline from file to validated nodes. |
| 70133 | `ORCH_FVT_IPV6_E025` | `test_engine_schema_validation` | `ipv6_ib` | `ipoib`, `functional` | Validation engine dispatches L1 correctly. |
| 70134 | `ORCH_FVT_IPV6_E026` | `test_engine_semantic_validation` | `ipv6_ib` | `ipoib`, `functional` | Validation engine dispatches L2 correctly. |
| 70135 | `ORCH_FVT_IPV6_E027` | `test_engine_schema_rejects_invalid` | `ipv6_ib` | `ipoib`, `functional` | Validation engine L1 rejects invalid input. |

## Cleanup test cases

These cases execute the explicitly selected full cleanup and verify each component against the configured deletion or preservation policy.

### Lifecycle execution

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 50000 | `ORCH_FVT_CLEANUP_E001` | `test_deploy_cleanup` | `root` | `deploy`, `destructive`, `sanity` | Run ``orchestrator.yml --tags cleanup`` exactly once. | The selected Orchestrator lifecycle exits successfully. |

### OpenCHAMI (`openchami`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 50101 | `ORCH_FVT_CLEANUP_V001` | `test_openchami_removed` | `openchami` | `destructive`, `sanity` | Verify OpenCHAMI runtime, volumes, packages and state are removed. | All stated checks pass for every applicable target. |

### OpenLDAP (`openldap`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 50201 | `ORCH_FVT_CLEANUP_V002` | `test_openldap_removed` | `openldap` | `destructive`, `sanity` | Verify the OpenLDAP proxy service, container and state are removed. | All stated checks pass for every applicable target. |

### Slurm (`slurm`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 50301 | `ORCH_FVT_CLEANUP_V003` | `test_slurm_cleanup` | `slurm` | `destructive`, `sanity` | Verify Slurm's selected data policy and configured storage detachment. | All stated checks pass for every applicable target. |

### Kubernetes (`kubernetes`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 50401 | `ORCH_FVT_CLEANUP_V004` | `test_kubernetes_cleanup` | `kubernetes` | `destructive`, `sanity` | Verify Kubernetes's selected data policy and storage detachment. | All stated checks pass for every applicable target. |

### Artifacts (`artifacts`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 50501 | `ORCH_FVT_CLEANUP_V005` | `test_artifacts_removed_and_inputs_preserved` | `artifacts` | `destructive`, `sanity` | Verify generated state is removed without deleting required inputs. | All stated checks pass for every applicable target. |

### Credentials (`credentials`)

| Order | TC ID | Test | Suite | Markers | Validation | Pass criteria |
|---:|---|---|---|---|---|---|
| 50601 | `ORCH_FVT_CLEANUP_V006` | `test_credentials_follow_selected_policy` | `credentials` | `destructive`, `sanity` | Verify credentials are removed or preserved as selected. | All stated checks pass for every applicable target. |
| 50701 | `ORCH_FVT_CLEANUP_V009` | `test_nfs_slurm_share_detached` | `nfs_shares` | `destructive`, `sanity` | Check that the `nfs_slurm` mount point of `storage_config.yml` is not mounted and `/etc/fstab` has no entry for it, whatever `cleanup_slurm` says. | Unmounted and no fstab entry. |
| 50702 | `ORCH_FVT_CLEANUP_V010` | `test_nfs_k8s_share_detached` | `nfs_shares` | `destructive`, `sanity` | Check that the `nfs_k8s` mount point is not mounted and `/etc/fstab` has no entry for it, whatever `cleanup_k8s` says. | Unmounted and no fstab entry. |
| 50703 | `ORCH_FVT_CLEANUP_V007` | `test_nfs_slurm_share_emptied` | `nfs_shares` | `destructive`, `sanity` | When `cleanup_slurm` is true: check the share is detached, mount it read-only (preflight), then read-write on a private temporary folder that is never added to fstab, empty it completely (the export stays), unmount it, mount it read-only again and count the entries; repeat up to 3 attempts while entries remain; finally check it is still unmounted and not in fstab. Skipped when `cleanup_slurm` is false. | No entry is left, the share is unmounted and has no fstab entry, or the test is skipped. |
| 50704 | `ORCH_FVT_CLEANUP_V008` | `test_nfs_k8s_share_emptied` | `nfs_shares` | `destructive`, `sanity` | When `cleanup_k8s` is true: the same steps for the `nfs_k8s` share. Skipped when `cleanup_k8s` is false. | No entry is left, the share is unmounted and has no fstab entry, or the test is skipped. |

The `*_detached` cases also run over SSH. The `*_emptied` cases mount the shares on the execution OIM, so they need a local run as root there. A missing or invalid `storage_config.yml` fails the cases with the path and how to fix it; a mount that is not NFS skips them with the reason. A share the OIM cannot mount (server unreachable or not exported to it) fails the emptying case before anything is deleted; an unreachable server can take about two minutes to time out.

Cleanup verification follows the configured policy; it does not assume every
input file, credential, or externally managed data path must always be deleted.

## Markers and authorization

| Marker | Purpose |
|---|---|
| `sanity` | Baseline positive PXE and lifecycle coverage |
| `buildstream` | BuildStream validation subset |
| `functional` | Temporary workload or job behavior |
| `openldap`, `connectivity`, `cloudinit`, `kubernetes`, `slurm`, `apptainer`, `benchmark`, `additional_cloud_init`, `mount_config`, `minimal_os`, `boot_image` | Capability selectors |
| `powervault_infrastructure`, `powervault_mounts`, `powervault_binds`, `powervault_cloudinit` | PowerVault subset selectors |
| `vast_installation`, `vast_mounts`, `vast_scratch`, `vast_targeting`, `vast_persistence` | VAST storage subset selectors |
| `image_download` | Explicit authorization to modify shared Apptainer image storage |
| `negative` | Expected rejection and error-path behavior |
| `non_disruptive` | Work that does not reboot or drain cluster nodes |
| `reboot` | Node reboot cases; they run only when `--marker` selects `reboot` |
| `node_lifecycle` | Node remove/add cases; they run only when `--marker` selects `node_lifecycle` |
| `ipoib` | ER-ORCH-005 IPoIB IPv4/IPv6 input, post-boot, and NFT selector |
| `fault_injection` | IPoIB fault-injection and IB re-provision cases; they run only when `--marker` selects `fault_injection` |
| `reprovision` | Provision-rerun idempotency cases; they run only when `--marker` selects `reprovision` |
| `scheduler_state` | Scheduler drain/resume case |
| `destructive` | Destructive cleanup selector |

With no marker every test runs except reboot, node_lifecycle, fault_injection, and reprovision cases, which are deselected. A comma is OR; a plus is AND. For example, `sanity,functional` selects either
class, while `slurm+non_disruptive` selects tests carrying both markers.

## Commands

```bash
# Discover current lifecycle and suite names.
./run_validation.sh fvt_orchestrator list

# Execute one lifecycle and verify it.
./run_validation.sh fvt_orchestrator precheck test
./run_validation.sh fvt_orchestrator prepare test
./run_validation.sh fvt_orchestrator provision test
./run_validation.sh fvt_orchestrator pxeboot test

# Read-only focused reruns.
./run_validation.sh fvt_orchestrator precheck verify --suite storage
./run_validation.sh fvt_orchestrator precheck verify --suite oim_readiness
./run_validation.sh fvt_orchestrator prepare verify --suite openchami
./run_validation.sh fvt_orchestrator provision verify --suite openchami
./run_validation.sh fvt_orchestrator pxeboot verify --suite kubernetes_cluster
./run_validation.sh fvt_orchestrator pxeboot verify --suite kubernetes_etcd
./run_validation.sh fvt_orchestrator pxeboot verify --suite kubernetes_storage
./run_validation.sh fvt_orchestrator pxeboot verify --suite slurm_cluster
./run_validation.sh fvt_orchestrator precheck verify --suite ipoib_inputs
./run_validation.sh fvt_orchestrator pxeboot verify --suite ipoib_network
./run_validation.sh fvt_orchestrator pxeboot verify --suite ipoib_resilience --marker fault_injection,reprovision,reboot
./run_validation.sh fvt_orchestrator pxeboot verify --suite slurm_ldap
./run_validation.sh fvt_orchestrator pxeboot verify --suite slurm_apptainer
./run_validation.sh fvt_orchestrator pxeboot verify --suite slurm_dcgm
./run_validation.sh fvt_orchestrator pxeboot verify --suite additional_cloud_init

# Marker examples.
./run_validation.sh fvt_orchestrator pxeboot verify --marker sanity,functional
./run_validation.sh fvt_orchestrator pxeboot verify \
  --marker slurm+non_disruptive
./run_validation.sh fvt_orchestrator pxeboot verify \
  --suite slurm_apptainer --marker functional+image_download
./run_validation.sh fvt_orchestrator pxeboot verify \
  --marker reboot,node_lifecycle

# Explicit full cleanup.
./run_validation.sh fvt_orchestrator cleanup test --marker sanity
```

Run `provision test`, `pxeboot test`, or cleanup only against the intended
active project and with the corresponding operational authorization. A failed
execution case prevents the verification phase from being reported as a
successful lifecycle run.
