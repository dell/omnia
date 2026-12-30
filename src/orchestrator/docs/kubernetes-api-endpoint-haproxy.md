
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
| `k8s_bgp.speakers` | `network_spec.yml` | Speaker nodes (required). Each entry is a `{node, bgp_id}` map with both keys required. `node` is the admin IP or hostname; `bgp_id` is the BGP router ID (IPv4 dotted-decimal) or `""` to use the speaker's admin IP, and is all or none: an ID on every speaker, or `""` on every speaker (a mix is an input error, and so is leaving the key out). At least one and at most two per subnet that holds Kubernetes worker nodes (more than two is rejected to stay within ToR switch BGP session limits). |
| `k8s_bgp.bfd` | `network_spec.yml` | Optional BFD block. When `bfd.enabled` is `true`, a `BFDProfile` is rendered and every `BGPPeer` references it. When `false` or omitted (default), no `BFDProfile` is rendered and peers use standard BGP hold timers (90 s). |
| `pod_external_ip_ranges` | `omnia_config.yml` | One pool per network of `network_spec.yml`; the pool name is that network (`admin_network`, `pod_external` or a name of your own). Prefer a network outside every node subnet, for example `10.50.10.0/25` declared as `pod_external`; each address is advertised as its own `/32`. |

The peer address of each subnet is its `router`. One `BGPPeer` exists per speaker (not per subnet), named
`tor-<subnet>-<speaker-ip>`, with `routerID` set to the speaker's `bgp_id`. Input validation checks the block
before any node changes:

| Condition | Result |
|---|---|
| `enable_k8s_ha` is absent or `false` on a multi-subnet cluster | Error — multi-subnet requires HAProxy, so `enable_k8s_ha: true` is mandatory. Set it before retrying. |
| Control-plane nodes span several subnets and `k8s_bgp` is missing, or `my_asn` is missing | Error |
| `peer_asn` is missing | Error |
| `peers[]` is given (per-rack switch ASNs are not supported in this release) | Error |
| `speakers` is empty, names a node that is not a Kubernetes node, or a subnet with worker nodes has no speaker | Error |
| A speaker has no `bgp_id` key | Error (schema) — the key is required; use `""` to default to the admin IP |
| `bgp_id` is an ID on some speakers and `""` on others | Error — an ID on every speaker or `""` on every speaker |
| A subnet with only control-plane nodes has no speaker | Accepted; its `BGPPeer` opens no session |
| A Kubernetes subnet has one speaker | Warning (supported but degraded); the run continues |
| `peer_asn` equals `my_asn` (iBGP) | Warning |
| A `pod_external_ip_ranges` entry overlaps a node subnet | Warning |

What the `k8s_config` role publishes to `<k8s_mount>/metallb/` in this mode:

| File | Content |
|---|---|
| `metallb-frr-k8s-<version>.yml` | The upstream FRR-K8s manifest with the `speaker` and `frr-k8s-daemon` DaemonSets restricted to speaker nodes and every FRR volume memory-backed (the FRR reload lock fails on NFS-backed storage otherwise). |
| `bgp-resources.yaml` | `BFDProfile` (only when `k8s_bgp.bfd.enabled` is true), `IPAddressPool` (`avoidBuggyIPs: true`), `BGPAdvertisement` (`aggregationLength: 32`), one `BGPPeer` per speaker (named `tor-<subnet>-<speaker-ip>`, with `routerID` from the speaker's `bgp_id`), and the admission policy that stops nodes changing the routing labels (including `omnia.dell.com/bgp-speaker-ip`). |
| `node-labels.txt` | `node subnet-label speaker speaker-ip` for every Kubernetes node. The fourth field is the speaker's admin IP (dashed format) or empty for non-speaker nodes. |

### BGP peer and pool defaults

| Setting | Value | Reason |
|---|---|---|
| `avoidBuggyIPs` | `true` | Excludes `.0` and `.255` addresses from the pool to avoid silent failures with network equipment that treats these as broadcast or reserved. On upgrade, any service holding one of those addresses is reassigned by MetalLB. |
| `holdTime` | `9s` (BFD off) / `90s` (BFD on) | With BFD off, the hold timer is the only failover path, so it is tightened to ~9 s. With BFD on, BFD handles sub-second detection and the hold timer is relaxed to the MetalLB default. |
| `keepaliveTime` | `3s` (BFD off) / `30s` (BFD on) | Interval between BGP keepalive messages (must be less than `holdTime`). |
| `managed-by` label | `app.kubernetes.io/managed-by: omnia` | Applied to every `BGPPeer`; identifies Omnia-managed peers so stale peers from removed speakers can be identified and manually deleted. |

BFD intervals are configurable via `k8s_bgp.bfd` in `network_spec.yml`. Hold/keepalive timers are not configurable — they are set automatically based on BFD state.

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
(`kubeadm reset --force`, etcd/kubelet/kubernetes state wiped, then retry). Install logs are written to `<k8s_mount>/metallb/logs/install.log` on the
NFS share so they survive a reboot.

### Node labelling

The first control plane applies the manifest and resources, then labels the nodes with `k8s-label-nodes.sh` as they join
(it waits up to 30 minutes for the others to register). There is no periodic re-sync: nodes added after that window must
be labelled by running `LABEL_WAIT_SECONDS=0 /usr/local/bin/k8s-label-nodes.sh` on the first control plane (without
`LABEL_WAIT_SECONDS=0` the script waits up to 30 minutes for nodes that are not registered), and `bgp-resources.yaml`
re-applied with `kubectl apply`. `kubectl apply` does not prune: a `BGPPeer` from a removed speaker or a subnet that no longer holds
Kubernetes nodes must be deleted manually (`kubectl delete bgppeer <name>`). The FRR-K8s manifest must be in the catalog
and the local repository; the run stops before any node change when it is missing. The switches need an explicit neighbor
for every speaker IP; when BFD is enabled, BFD timers must match the configured intervals, and `allowas-in 2` is needed
when all ToRs share an ASN.

### External address pools

Both modes render one `IPAddressPool` per pool of `pod_external_ip_ranges` and list every pool in the advertisement of
the mode: the `BGPAdvertisement` in multi-subnet mode and the `L2Advertisement` in flat mode. A pool has a `name`, a
list of `addresses` and an optional `auto_assign` (true for the first pool and false for the others when omitted). The
inputs and their rules are in the input contract.

### Flat mode with workers in other subnets

When the control planes share one subnet and at least one worker is in another subnet, the `L2Advertisement` is limited
to control-plane nodes (`node-role.kubernetes.io/control-plane`). A worker in a different subnet cannot answer ARP for an
address in the control-plane subnet, so only the masters, which are on that subnet, may announce. Calico carries the
traffic from the announcing master to pods in any subnet. When all nodes share one subnet the advertisement has no
selector and every node can announce, as before.

Limits of this layout: services must use `externalTrafficPolicy: Cluster` (the default). With `Local`, no master has a
local endpoint, so nothing is announced. With `Cluster` the backend pod sees the master's address instead of the client's,
and all LoadBalancer traffic enters through the control-plane nodes. The advertisement is created at first boot; on a
running cluster apply the same `L2Advertisement` with the `nodeSelectors` by hand.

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
