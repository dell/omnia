# cleanup

Runs the canonical Orchestrator cleanup engine for the components selected by
the calling cleanup playbook. Every selected component is attempted before the
role reports aggregate success or failure.

## What It Does

1. Loads and validates the resolved cleanup configuration.
2. Executes selected components in priority order.
3. Runs component pre-cleanup, cleanup, and post-cleanup task sets.
4. Records component results without hiding partial failures.
5. Reports a final summary and fails when any selected cleanup is incomplete.

Supported component definitions include Orchestrator artifacts, credentials,
Kubernetes, OpenCHAMI, OpenLDAP, Slurm, and storage mounts. Selection and
confirmation are owned by the calling cleanup playbook.

## Requirements

- Root privileges on the hosts owning the selected resources.
- Orchestrator paths and project context resolved by the cleanup preamble.
- Explicit confirmation for destructive component cleanup unless approval was
  intentionally skipped by supported automation.

## Role Variables

| Variable | Required | Purpose |
|----------|----------|---------|
| `cleanup_components` | Yes | Resolved component configuration selected for cleanup |
| `cleanup_execution_order` | Yes | Component names ordered by cleanup priority |
| `cleanup_credentials` | No | Include credential and vault-key removal; defaults to true in the full flow |

Internal paths and component constants are defined in `vars/main.yml` and
`config/default_cleanup.yml`.

## Kubernetes API host

The Kafka and etcd local-storage teardown runs `kubectl` and `helm` on a control-plane node,
not on the floating address alone. `resolve_cleanup_api_hosts` returns the candidates in order
and `probe_api_host.yml` keeps the first whose API answers.

- **Mode.** The cluster markers on the shared storage decide when they are conclusive (the
  cluster as built). Otherwise the PXE mapping and `network_spec.yml` decide, with the rule
  used at provisioning: only the control-plane subnets count. One subnet is `vip`; several
  is `haproxy`. A disagreement between markers and inputs is reported as a warning.
- **Order.** The control-plane nodes are always candidates, the primary control-plane group
  first. The `virtual_ip_address` from `omnia_config.yml` is first in `vip` mode, last when
  the mode is unknown, and not used in `haproxy` mode.
- **Probe.** `kubectl get --raw=/readyz` through the node's admin kubeconfig. For a
  control-plane node that fails, the node's own API server (`--server https://<node>:6443`)
  is tried, and the later `kubectl` and `helm` calls then carry the same server override.
- **Nothing answers.** The `kubectl` and `helm` steps are skipped and the SSH disk wipe still
  runs. With cluster markers present this is a warning that lists the hosts tried and says the
  Kubernetes resources were not cleaned; without markers it is the expected re-run after a
  teardown.
- **Etcd is different.** The Kafka teardown carries on without an API answer, but the etcd
  teardown fails closed: wiping etcd disks without being able to ask the API about the
  control-plane nodes could destroy a live control plane, so the run stops with
  `k8s_cleanup_etcd_no_api_host_fail_msg` until an API host answers.
- **Kubeconfig.** The probe uses `k8s_cleanup_admin_kubeconfig` (default
  `/etc/kubernetes/admin.conf`) in `vars/main.yml`.

## Dependencies

No role dependency is declared in `meta/main.yml`. Use the cleanup playbooks so
selection, validation, and confirmation occur before this role runs.

## Example

```bash
cd src/orchestrator/playbooks
ansible-playbook orchestrator.yml --tags cleanup \
  -e cleanup_credentials=false
```

For component-specific cleanup, use `cleanup/cleanup_orchestrator.yml` as
documented in `playbooks/cleanup/README.md`.

## License

Apache-2.0
