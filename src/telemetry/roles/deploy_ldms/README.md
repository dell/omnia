# deploy_ldms

Deploys LDMS (Lightweight Distributed Metric Service) for HPC telemetry collection

## Requirements

- Ansible >= 2.20
- RHEL/Rocky Linux 10.x

## Role Variables

See `vars/main.yml` and `defaults/main.yml` for configurable variables.

## IPv6 (dual-stack) support

LDMS runs on the admin network. The aggregator pods reach each Slurm node at its
inventory `ansible_host` (admin IPv4 address) and the sampler listens on the
ANY address (`[::]` when IPv6 is enabled).

**LDMS (Slurm telemetry) is retained on IPv4** (ER-TELE-001 Non-Goal 2). Only
the external connection from the aggregator pods to the sampler on each Slurm
node can use IPv6, and only when a node carries an admin IPv6 address as below;
that path is not qualified yet. LDMS internal communication stays on IPv4 in
every cluster: the aggregator and store Services, store to aggregator, store to
Kafka and the Vector-LDMS bridge and its API listener are unchanged.

- **IPv4-only inventories and IPv4-only service clusters** behave exactly as
  before.
- **InfiniBand-only IPv6** (`ib_addr_mode`, `IB_IPV6`) does not make LDMS IPv6:
  the aggregator runs on service cluster nodes that have no InfiniBand
  interface, so LDMS stays on the admin IPv4 network. A Slurm node keeps
  reporting when its admin IPv4 address is reachable from the pod network on the
  sampler port, `net.ipv6.bindv6only=0`, and LDMS is at least 4.5.4 on hosts or
  pods with IPv6 disabled.
- **Admin-network IPv6**: the orchestrator writes an optional `admin_ipv6`
  attribute for each node whose PXE mapping row has `ADMIN_IPV6` (you can also add
  it by hand to the cluster inventory, or use an IPv6 literal as `ansible_host`). IPv6 is used for
  that node only when a service cluster node has an IPv6 pod CIDR and a probe
  pod reaches `[admin_ipv6]:22` from the pod network; otherwise the admin IPv4
  address is used. The literal address, not a host name, is written to
  `host_map.slurm-cluster.json`, because ldmsd resolves `host=` to a single
  address with no fallback. A node with no reachable IPv6 address and no IPv4
  address is skipped with reason `ipv6_unreachable_from_pods`, and a node whose
  `net.ipv6.bindv6only` is 1 is skipped with reason `bindv6only_ipv4_rejected`
  unless its IPv6 address is selected. The chosen family per node is recorded in
  `telemetry_status.yml` under `ldms_node_addresses`.
- **Dual-stack Slurm node retained on IPv4**: a node keeps reporting over IPv4
  when its admin IPv4 address is reachable from the pod network on the sampler
  port (default 10001), `ldmsd` listens on the ANY address,
  `net.ipv6.bindv6only=0` (the precheck warns otherwise), and LDMS is at least
  4.5.4 on hosts or pods with IPv6 kernel-disabled.

## Dependencies

None.

## Example Playbook

```yaml
- hosts: localhost
  connection: local
  roles:
    - role: omnia.telemetry.deploy_ldms
```

## License

Apache-2.0

## Author Information

Dell Technologies (<omnia-support@dell.com>)
