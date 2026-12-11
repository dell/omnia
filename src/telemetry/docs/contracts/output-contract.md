# Telemetry — Output Contract

**Domain**: `telemetry` | **Collection**: `omnia.telemetry`

---

## 1. telemetry_status.yml

**Purpose**: Reports telemetry deployment results with per-component status and
LDMS reachability warnings.

**Location**: `<OMNIA_DATA_PATH>/telemetry/output/<project>/telemetry_status.yml`

**Producer**: `common` role — `write_telemetry_status` task (Phase 5 of deploy)

**Consumer**: `omnia-cli check`, operators

### Structure

```yaml
domain: "telemetry"
type: "deploy"
project_name: "project_default"
overall_status: "success"
generated_at: "2026-08-04T12:00:00Z"
namespace: "telemetry"
kube_vip: "192.168.13.150"

packages:
  install_mode: "offline"
  repo_url: "https://192.168.13.111:2225/pulp/content/.../rhel/<os_version>"

sinks:
  kafka: "deployed"
  victoria_metrics: "deployed"
  victoria_logs: "deployed"

sources:
  idrac:
    metrics: "deployed"
  ldms:
    metrics: "deployed"
  powerscale:
    metrics: "deployed"
    logs: "deployed"
  ufm:
    metrics: "deployed"
    logs: "skipped"
  vast:
    metrics: "skipped"
    logs: "skipped"
  ome:
    metrics: "deployed"
    logs: "deployed"

bridges:
  vector_ldms: "deployed"
  vector_ome: "deployed"

deploy_skipped_nodes:
  ldms: []

deploy_warnings: []
```

### Fields

| Field | Type | Description |
|-------|------|-------------|
| `domain` | string | Always `"telemetry"` |
| `type` | string | `"deploy"` for a deployment report |
| `project_name` | string | Active project name |
| `overall_status` | string | `"success"`, `"failed"`, or `"partial"` |
| `generated_at` | string | ISO 8601 timestamp |
| `namespace` | string | K8s namespace (always `"telemetry"`) |
| `kube_vip` | string | K8s control plane VIP used for deployment |
| `packages.install_mode` | string | `"offline"` or `"online"` |
| `packages.repo_url` | string | Pulp base URL (offline mode); OS version is auto-derived from orchestrator inventory group names at runtime |
| `sinks.<name>` | string | `"deployed"`, `"failed"`, or `"skipped"` |
| `sources.<name>.metrics` | string | Metrics outcome: `"deployed"`, `"failed"`, or `"skipped"`; iDRAC also reports `"disabled"` when successfully reconciled off |
| `sources.<name>.logs` | string | Logs outcome when supported: `"deployed"`, `"failed"`, or `"skipped"` |
| `bridges.<name>` | string | `"deployed"`, `"failed"`, or `"skipped"` |
| `deploy_skipped_nodes.ldms` | list | One entry per skipped Slurm node and reason: `node`, `ip`, `reason`, `detail`. The authoritative list of skipped LDMS nodes, with one entry per node |
| `deploy_warnings` | list | Human-readable non-fatal deployment warnings (empty when there are none) |
| `ldms_node_addresses` | list | Present only when a Slurm node has an admin IPv6 address. One entry per such node: `node`, `ipv4`, `ipv6`, `selected`, `family` (`ipv6`, `ipv4` or empty when skipped) and `reason` (`cluster_not_ipv6`, `ipv6_unreachable_from_pods`, `ipv6_invalid`, `bindv6only_ipv4_rejected`; empty when IPv6 is used) |

### Deployment reachability warnings

Deployment status reports the Slurm nodes on which the LDMS sampler was
skipped, and why:

```yaml
deploy_skipped_nodes:
  ldms:
    - node: "compute-01"
      ip: "172.10.0.21"
      reason: "slurmd_inactive"
      detail: "slurmd state: inactive"
    - node: "login-02"
      ip: "172.10.0.31"
      reason: "ssh_unreachable"
      detail: "SSH port 22 is not reachable from the Ansible controller"

deploy_warnings:
  - "LDMS sampler skipped on 2 Slurm node(s); fix them and re-run telemetry.yml to add them to LDMS"
```

| `reason` | Detected by | Meaning |
|----------|-------------|---------|
| `ssh_unreachable` | precheck / deploy | Node not reachable over SSH |
| `slurmd_inactive` | precheck | `slurmd` is not `active` on a `slurm_node` host |
| `slurmctld_inactive` | precheck | `slurmctld` is not `active` on a `slurm_control_node` host |
| `slurm_not_responsive` | deploy | Compute node not responsive (idle/alloc/mixed) in `sinfo` |
| `sinfo_unavailable` | deploy | `sinfo` failed, so compute nodes could not be verified |
| `sampler_config_failed` | deploy | Sampler configuration failed on the node |
| `munge_key_unavailable` | deploy | Control node reachable but its munge key is not readable |
| `ipv6_unreachable_from_pods` | deploy | The node has an admin IPv6 address but no usable IPv4 address, and IPv6 is not reachable from the pod network (or the cluster has no IPv6 pod CIDR) |
| `bindv6only_ipv4_rejected` | deploy | `net.ipv6.bindv6only=1` on the node rejects IPv4 and its IPv6 address is not reachable from the pods |
| `invalid_address` | deploy | The node has no usable global IPv6 address and no IPv4 address |
| `ldms_skipped` | deploy | LDMS skipped as a whole (see below) |

A skipped LDMS node is a non-fatal deployment warning. LDMS is deployed on the
remaining healthy nodes, all other components deploy normally, and the warning
does not by itself change `overall_status` from `success`. Each warning is
shown during the run with a 30 second pause, matching the iDRAC invalid-BMC
warning. Re-running `telemetry.yml` after fixing a node adds it to LDMS.

When no Slurm control node is reachable with a readable munge key, the LDMS
aggregator cannot authenticate, so LDMS (aggregator, store, Vector-LDMS bridge
and samplers) is skipped for the run: `sources.ldms.metrics` and
`bridges.vector_ldms` report `"skipped"` and `deploy_warnings` contains the
reason. When a control node is usable but no sampler node is healthy, the
aggregator and store are still deployed with every LDMS inventory node
configured as a producer.

The aggregator host map is built before samplers are configured, so it can
list nodes that `deploy_skipped_nodes` reports as skipped: a node whose
sampler configuration fails stays in the map, and the fallback above lists
every inventory node, including precheck-flagged ones. The aggregator keeps
retrying those producers, so this is harmless; `deploy_skipped_nodes` is the
authoritative list of nodes without a working sampler.

An unreachable Kubernetes VIP and errors unrelated to Slurm node health
(Helm, Kubernetes API, image pulls, invalid inventory) remain fatal.

---

## 2. Cleanup

`cleanup.yml` removes:

- Telemetry workloads, services, and component custom resources, except the
  Kafka identity resources retained in preservation mode
- Helm releases (Strimzi, VictoriaMetrics operator, cert-manager)
- Source component PVCs (currently iDRAC and PowerScale) are always deleted
- Sink component PVCs (Kafka, VictoriaMetrics, VictoriaLogs) only when `Delete_sinks_volume=true` or `delete_sinks_volume=true`; otherwise PVCs are preserved
- `telemetry_status.yml` is NOT removed (preserves last-known state)

When volume deletion is not requested, Kafka cleanup retains `Kafka/kafka` in
paused state, its managed `KafkaTopic` resources, the `controller` and `broker`
`KafkaNodePool` resources, and the `kafka-cluster-id` Secret. These objects hold
the cluster ID, node IDs, and topic metadata required to mount the preserved
Kafka PVCs safely on the next deployment. In this mode, `sinks.kafka: cleaned`
and `cleanup_components.kafka: cleaned` mean the Kafka runtime was removed;
`volumes.components.kafka: preserved` records that its data and identity were
retained.

Cleanup status adds a `volumes` block:

```yaml
volumes:
  delete_requested: false
  status: "preserved"
  components:
    idrac: "preserved"
    ldms: "skipped"
    ome: "skipped"
    powerscale: "preserved"
    ufm: "skipped"
    vast: "skipped"
    kafka: "preserved"
    victoria_metrics: "preserved"
    victoria_logs: "preserved"
```

Component volume values are `cleaned`, `preserved`, `failed`, or `skipped`.
PVC deletion does not directly delete a PV; backend data disposition follows the
PV and StorageClass reclaim policy.

Cleanup status also reports delegated nodes that were skipped because they were
unreachable:

```yaml
cleanup_unreachable_nodes:
  ldms:
    - "compute-01"
    - "login-02"
```

An unreachable LDMS sampler node is a non-fatal cleanup warning. Cleanup
continues on reachable sampler nodes and `overall_status` remains `success` when
there are no other failures. Errors returned by a reachable sampler node and an
unreachable Kubernetes VIP remain fatal.

LDMS sampler cleanup always closes the configured sampler firewall port and
removes the generated `{{ slurm_cluster_mount }}/telemetry/ldms/samplers`
configuration subtree from reachable Slurm nodes. These operations are not
controlled by `Delete_volume`; persistent Kafka and VictoriaMetrics data continues to follow the volume
setting.

Reusing the preserved iDRAC database claim requires the same MySQL credentials.
The existing claim also keeps its current requested size unless it is resized separately.

---

## 3. Downstream Consumers

| Consumer | Usage |
|----------|-------|
| `omnia-cli check` | Validates `overall_status == "success"` |
| Operators | Manual verification of deployment state |
