
## Existing-cluster mode guard

The API endpoint mode is derived from the PXE mapping on every run, but a cluster keeps the mode it was
created with. Each Kubernetes node records `layout` and `advertisement_mode` in
`<mount>/cluster_state/cluster_initialized_<node-ip>` at first boot (`ipv4` and `l2` for control planes in one subnet, `ipv4` and `bgp` for
control planes in several). An empty marker from an older deployment is read as a flat cluster.

Before anything is published, the `k8s_config` role runs `existing_cluster_mode_guard`, which reads the
marker of every mapped node from the shared Kubernetes mount (`<mount>/cluster_state/cluster_initialized_<node-ip>`)
and stops the run when an initialized node differs from the mode derived for this run.

| Situation | Result |
|---|---|
| No node has a marker (new deployment) | Proceeds |
| New nodes added to a cluster in the same mode | Proceeds |
| Flat cluster, control-plane nodes now span several subnets | Stops: converting between flat and multi-subnet is unsupported |
| Multi-subnet cluster, control-plane nodes now in one subnet | Stops |
| A node already holds cluster state (a persisted `kubelet.conf`) but has no marker | Stops as inconclusive: its mode cannot be determined |
| A node has neither a marker nor cluster state | Treated as a new node; never blocks |

To grow a flat cluster into another subnet, deploy a new cluster with all subnets in the PXE mapping.

## MetalLB in multi-subnet mode (BGP)

The mode follows the control-plane subnets only. When the control-plane nodes span more than one subnet, service addresses are advertised with BGP instead of layer 2 and the API endpoint is the node-local HAProxy.
Control planes in one subnet keep kube-vip and layer 2 even when worker nodes sit in other subnets. Flat clusters keep the native manifest, the `IPAddressPool` and the `L2Advertisement` exactly as before.

| Input | Where | Meaning |
|---|---|---|
| `k8s_bgp.my_asn` | `network_spec.yml` | ASN of the cluster, the same on every speaker (required). |
| `k8s_bgp.peer_asn` | `network_spec.yml` | ASN shared by all ToR switches (required). Per-rack switch ASNs (`peers[]`) are not supported in this release. |
| `k8s_bgp.speakers` | `network_spec.yml` | Speaker nodes by admin IP or hostname (required). At least one and at most two per subnet that holds Kubernetes worker nodes (more than two is rejected to stay within ToR switch BGP session limits). |
| `pod_external_ip_range` | `omnia_config.yml` | Pool outside every node subnet, for example `10.50.10.0/25`; each address is advertised as its own `/32`. |

The peer address of each subnet is its `router`, so one `BGPPeer` exists per Kubernetes subnet. Input validation
checks the block before any node changes:

| Condition | Result |
|---|---|
| `enable_k8s_ha` is absent or `false` on a multi-subnet cluster | Error — multi-subnet requires HAProxy, so `enable_k8s_ha: true` is mandatory. Set it before retrying. |
| Control-plane nodes span several subnets and `k8s_bgp` is missing, or `my_asn` is missing | Error |
| `peer_asn` is missing | Error |
| `peers[]` is given (per-rack switch ASNs are not supported in this release) | Error |
| `speakers` is empty, names a node that is not a Kubernetes node, or a subnet with worker nodes has no speaker | Error |
| A subnet with only control-plane nodes has no speaker | Accepted; its `BGPPeer` opens no session |
| A Kubernetes subnet has one speaker | Warning (supported but degraded); the run continues |
| `peer_asn` equals `my_asn` (iBGP) | Warning |
| `pod_external_ip_range` overlaps a node subnet | Warning |

What the `k8s_config` role publishes to `<k8s_mount>/metallb/` in this mode:

| File | Content |
|---|---|
| `metallb-frr-k8s-<version>.yml` | The upstream FRR-K8s manifest with the `speaker` and `frr-k8s-daemon` DaemonSets restricted to speaker nodes and every FRR volume memory-backed (the FRR reload lock fails on NFS-backed storage otherwise). |
| `bgp-resources.yaml` | `BFDProfile` (300 ms, multiplier 3), `IPAddressPool` (`avoidBuggyIPs: true`), `BGPAdvertisement` (`aggregationLength: 32`), one `BGPPeer` per subnet, and the admission policy that stops nodes changing the routing labels. |
| `node-labels.txt` | `node subnet-label speaker` for every Kubernetes node. |

### BGP peer and pool defaults

| Setting | Value | Reason |
|---|---|---|
| `avoidBuggyIPs` | `true` | Excludes `.0` and `.255` addresses from the pool to avoid silent failures with network equipment that treats these as broadcast or reserved. On upgrade, any service holding one of those addresses is reassigned by MetalLB. |
| `holdTime` | `90s` | MetalLB default. Time a peer waits before declaring the session down. |
| `keepaliveTime` | `30s` | MetalLB default. Interval between BGP keepalive messages (must be less than `holdTime`). |
| `managed-by` label | `app.kubernetes.io/managed-by: omnia` | Applied to every `BGPPeer`; used by the sync timer to identify Omnia-managed resources. |

These values are not configurable in this release. Making them configurable via `network_spec.yml` is planned as a follow-up enhancement.

### Calico CrossSubnet IPIP mode

In multi-subnet mode, Calico IPIP is set to `CrossSubnet` instead of `Always`. Pods on the same rack route
directly; only cross-rack traffic uses IPIP encapsulation. The env var `CALICO_IPV4POOL_IPIP` is set before
the first `kubectl apply` of the Calico manifest, so Calico reads it at IPPool creation time on first boot.

The existing-cluster-mode guard blocks converting a flat cluster to multi-subnet, so multi-subnet clusters are
always fresh deployments where the env var takes effect. Switching an already-deployed flat cluster to
`CrossSubnet` requires a new deployment with all subnets in the PXE mapping.

### Firewall rules (multi-subnet mode only)

Multi-subnet nodes open the following ports in the `trusted` firewall zone. These are not opened on flat clusters.

| Port / Protocol | Purpose |
|---|---|
| `3784/udp` | BFD (Bidirectional Forwarding Detection) control |
| `3785/udp` | BFD echo |
| IP protocol `4` | IPIP encapsulation for Calico cross-subnet pod traffic |
| `179/tcp` | BGP session (first control plane only) |

### Install failure handling

A failed MetalLB or FRR-K8s manifest install (`kubectl create`) stops the first-boot init and sets exit 1.
The init-complete marker is written only at the end, so any failure causes a full reset on the next boot
(`kubeadm reset --force`, etcd/kubelet/kubernetes state wiped, then retry). The sync timer is enabled after
a successful install, not before. Install logs are written to `<k8s_mount>/metallb/logs/install.log` on the
NFS share so they survive a reboot.

### Sync timer

The first control plane applies the manifest and resources, then labels the nodes with `k8s-label-nodes.sh` after a worker
is Ready. `omnia-metallb-bgp-sync.timer` then re-applies `bgp-resources.yaml` and the labels every five minutes (and after
every reboot), so nodes and racks added by a later orchestrator run get their labels and `BGPPeer` without a reboot.
A `BGPPeer` whose subnet no longer holds Kubernetes nodes is not removed automatically. The FRR-K8s manifest must be in the catalog and the local repository; the run stops
before any node change when it is missing. The switches need an explicit neighbor for every speaker IP, BFD timers of
300 ms with multiplier 3, and `allowas-in 2` when all ToRs share an ASN.

### External address pools

Both modes render one `IPAddressPool` per pool and list every pool in the advertisement of the mode: the
`BGPAdvertisement` in multi-subnet mode and the `L2Advertisement` in flat mode. A pool entry has a `name`, a list of
`addresses` and an optional `auto_assign` (true for the first pool and false for the others when omitted).

| Input | Rendered as |
|---|---|
| `pod_external_ip_ranges` (list of pools) | One `IPAddressPool` per entry with its `name`, `autoAssign` and `addresses` |
| `pod_external_ip_range` (legacy string) | The single pool `first-pool` with no `autoAssign` field, byte for byte as before |

The list wins when both are set. The legacy string keeps the pool name that existing flat clusters already hold, so an
upgrade rerun creates no second overlapping pool and every service keeps its address. Input rules for the pool list
(placement, overlaps, names) belong to the external IP range validation.

### BGP session check

After the node joins, the cloud-init of each Kubernetes node runs `k8s-bgp-session-check.sh` in multi-subnet mode.
`bgp-sessions.txt` on the NFS share lists, per speaker, the speaker IP, the rack subnet and the ToR address. A node that
is not in the file exits at once. A speaker polls the FRR daemon on the node every `k8s_bgp_session_poll_seconds` (10)
for up to `k8s_bgp_session_wait_seconds` (300) until the session to its ToR address is `Established`. When it is not,
cloud-init fails with one line per session, for example
`BGP session to the ToR switch 10.40.3.1 (subnet 10.40.3.0/24, speaker 10.40.3.122) is not established; check the ToR BGP neighbor settings and reachability. Details: <log>`.
The FRR details go to the log only. Flat clusters do not run the check.

### Log locations

| Log | Path | Notes |
|---|---|---|
| MetalLB install | `<k8s_mount>/metallb/logs/install.log` | Written during first-boot MetalLB/FRR-K8s install; survives reboot (NFS-backed). |
| Node labelling | `<k8s_mount>/metallb/logs/label-nodes.log` | Written by `k8s-label-nodes.sh`; survives reboot (NFS-backed). |
| BGP session check | `<k8s_mount>/metallb/logs/bgp-session-<node IP>.log` | Written on each node by `k8s-bgp-session-check.sh`; survives reboot (NFS-backed). |
