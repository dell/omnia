# Orchestrator Unit Tests

These tests exercise deterministic automation contracts without connecting to
an OIM, calling OpenCHAMI, or executing an Orchestrator playbook.

## Covered contracts

| Module | Coverage |
|---|---|
| `test_prepare_contracts.py` | Required container/service/API failure behavior, SMD initialization, PostgreSQL initialization and readiness, and optional OpenLDAP enablement |
| `test_pxeboot_contracts.py` | Kubernetes version parsing/skew, Slurm parsers and shared-storage selection, catalog feature resolution, mutation authorization, cloud-init interpretation, and Apptainer image-path validation |
| `test_cleanup_contracts.py` | Cleanup after Kubernetes apply failure and Slurm drain-test restoration |
| `test_nft_contracts.py` | NFT threshold validation and Ansible idempotency-recap interpretation |
| `test_k8s_ha_config_contract.py` | Kubernetes HA field typing in the `omnia_config.yml` schema, workload-aware required fields, and VIP collision/subnet checks on the deployed cluster |
| `test_additional_cloud_init_contracts.py` | Additional cloud-init input validation: disabled paths, allowed sections, prohibited keys, list types, and functional-group names |
| `test_hpc_platform_scripts.py` | Per-node RHEL HPC storage and Pulp paths, OS-dependent Slurm scripts, and offline benchmark downloads |
| `test_orchestrator_status_reconcile.py` | Lifecycle status reconciliation for external and platform-managed PXE boot results |
| `test_input_validation_fail_closed.py` | Vault-encrypted inputs are decrypted and validated with masked values, or reported unvalidated when no key exists (`ORCH_UT_102`–`104`) |
| `test_powerscale_mount_options_contract.py` | `csi_powerscale_mount_options` rsize/wsize L2 range checks, schema rsize/wsize pairing, shipped defaults, and `ps_nfsmount_conf.j2` rendering (`ORCH_UT_180`–`186`) |
| `test_kubernetes_etcd_contracts.py` | Local-etcd boot-script DONE detection, disk-media classification, root-disk exclusion, post-reboot setup-rerun detection, media expectation, and the external-LDAP identity gate |
| `test_additional_images_collector.py` | Catalog image pre-pull references: tag+digest still pulls by tag and adds a `pinned_ref`, tag-only and digest-only entries are unchanged, untagged images default to `latest` (`ORCH_UT_385`–`388`) |
| `test_k8s_image_digest_pinning.py` | Kubernetes core images pinned by tag+digest from the catalog: `catalog_image_refs` for every shipped catalog, tag-only fallback, malformed-digest rejection, conflicting digests for one `name:tag`, kube-vip reference, the kubeadm `--patches` script (patch files, kube-proxy reference, missing digest, failed pull), cloud-init Jinja safety, init/join wiring with the join-file contract unchanged, and the patch directory outside `/etc/kubernetes` (`ORCH_UT_390`–`399`, `420`) |
| `test_k8s_addon_hpc_digest_pinning.py` | Add-on and HPC images pinned by tag+digest: `pin_manifest_images` (only catalog image lines change, a different existing digest is kept and reported, cross-registry match only when enabled and unambiguous, src+dest copy, idempotency), Calico/MetalLB/PowerScale CSI wiring, nfs-subdir chart tag, snapshot-controller, crictl tag pull plus pinned pull, `container_image.list`, the explicit `IfNotPresent` pull policy for MetalLB and the nfs chart (checked within the current list item), and the Apptainer digest check before the tag pull (match, mismatch fails the image, tag-only unchanged) (`ORCH_UT_400`–`410`, `417`–`419`) |
| `test_oim_image_pinning.py` | OIM images pulled by tag+digest: omnia_auth digest and quadlet `Image=`, redeploy check for the tag, digest and tag+digest image-name forms, check/pull/re-tag order run with a fake podman, OpenCHAMI list pinned except haproxy, OpenCHAMI pre-pull and re-tag (`ORCH_UT_411`–`416`) |
| `test_topolvm_kafka_storageclass.py` | ER-ORCH-011 Story 4: TopoLVM install script (no pod wait on the first node, idempotent reinstall of a partial release, default-class guard, missing chart), Kafka StorageClass and Helm values rendering, pinned artefacts and no inline secrets, declared VG and mount options, download-failure messages, chart URL layout, and Kafka-only staging and install (`ORCH_UT_458`–`474`) |
| `test_local_storage_cleanup.py` | ER-ORCH-011 Story 6: Kafka local storage cleanup and teardown (TC-UT-009, FR-5.1, FR-5.2): ordering safety guard queries and PVC refusal, volume preservation condition, StorageClass/label/TopoLVM teardown tasks, worker discovery precedence over label removal, truthful teardown failure handling with VG wipe verification, behavioral simulation with stubbed cluster state (refusal, preserve mode, map fallback to labels, fail-closed on missing workers, and NFS mapping preservation on partial wipe failure), and Telemetry Isilon REST export bypass |
| `test_slurm_timing_contracts.py` | Slurm reconfigure re-checks the nodes until they settle, and the Apptainer concurrent-jobs check re-reads the queue until it drains; both report what they saw when the wait ends (`ORCH_UT_486`–`490`) |

Parameterized cases count as separate pytest results. Function names and
docstrings carry `ORCH_UT_*` identifiers where a stable unit contract has been
assigned.

## Run through the supported runner

```bash
cd test/orchestrator
./run_validation.sh ut_orchestrator test
```

The UT category accepts `exec`, `verify`, and `test` for runner consistency;
all three execute the offline unit suite. Use `test` as the normal command.

## Run pytest directly

```bash
cd test/orchestrator
python3 -m pytest --confcutdir=ut ut -q
```

The `--confcutdir=ut` boundary is required. It prevents the parent FVT
`conftest.py` from validating target configuration, opening an OIM connection,
synchronizing datasets, or creating an FVT report during an offline unit run.

Useful development commands:

```bash
python3 -m pytest --confcutdir=ut ut/test_prepare_contracts.py -q
python3 -m pytest --confcutdir=ut ut/test_pxeboot_contracts.py -q
python3 -m pytest --confcutdir=ut ut/test_cleanup_contracts.py -q
python3 -m pytest --confcutdir=ut ut/test_nft_contracts.py -q
python3 -m pytest --confcutdir=ut ut/test_k8s_ha_config_contract.py -q
python3 -m pytest --confcutdir=ut ut/test_additional_cloud_init_contracts.py -q
python3 -m pytest --confcutdir=ut ut/test_hpc_platform_scripts.py -q
python3 -m pytest --confcutdir=ut ut/test_orchestrator_status_reconcile.py -q
python3 -m pytest --confcutdir=ut ut/test_kubernetes_etcd_contracts.py -q
python3 -m pytest --confcutdir=ut ut/test_powerscale_mount_options_contract.py -q
python3 -m pytest --confcutdir=ut ut/test_topolvm_kafka_storageclass.py -q
```

Unit tests must remain isolated: mock external commands at the helper boundary
and do not add requirements for cluster credentials, target files, or network
access.
