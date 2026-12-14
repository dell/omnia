
## Existing-cluster mode guard

The API endpoint mode is derived from the PXE mapping on every run, but a cluster keeps the mode it was
created with. Each Kubernetes node records `layout` and `advertisement_mode` in
`<mount>/cluster_state/cluster_initialized_<node-ip>` at first boot (`ipv4` and `l2` for one subnet, `ipv4` and `bgp` for
several). An empty marker from an older deployment is read as a flat cluster.

Before anything is published, the `k8s_config` role runs `existing_cluster_mode_guard`, which reads the
marker of every mapped node from the shared Kubernetes mount (`<mount>/cluster_state/cluster_initialized_<node-ip>`)
and stops the run when an initialized node differs from the mode derived for this run.

| Situation | Result |
|---|---|
| No node has a marker (new deployment) | Proceeds |
| New nodes added to a cluster in the same mode | Proceeds |
| Flat cluster, inventory now spans several subnets | Stops: converting between flat and multi-subnet is unsupported |
| Multi-subnet cluster, inventory now in one subnet | Stops |
| A node already holds cluster state (a persisted `kubelet.conf`) but has no marker | Stops as inconclusive: its mode cannot be determined |
| A node has neither a marker nor cluster state | Treated as a new node; never blocks |

To grow a flat cluster into another subnet, deploy a new cluster with all subnets in the PXE mapping.

## MetalLB in multi-subnet mode (BGP)

When the Kubernetes nodes span more than one subnet, service addresses are advertised with BGP instead of layer 2.
Flat clusters keep the native manifest, the `IPAddressPool` and the `L2Advertisement` exactly as before.

| Input | Where | Meaning |
|---|---|---|
| `k8s_bgp.my_asn` | `network_spec.yml` | ASN of the cluster, the same on every speaker (required). |
| `k8s_bgp.peer_asn` | `network_spec.yml` | ASN shared by all ToR switches (required). Per-rack switch ASNs (`peers[]`) are not supported in this release. |
| `k8s_bgp.speakers` | `network_spec.yml` | Speaker nodes by admin IP or hostname (required). At least one per subnet that holds Kubernetes worker nodes; two or more recommended. |
| `pod_external_ip_range` | `omnia_config.yml` | Pool outside every node subnet, for example `10.50.10.0/25`; each address is advertised as its own `/32`. |

The peer address of each subnet is its `router`, so one `BGPPeer` exists per Kubernetes subnet. Input validation
checks the block before any node changes:

| Condition | Result |
|---|---|
| Nodes span several subnets and `k8s_bgp` is missing, or `my_asn` is missing | Error |
| `peer_asn` is missing | Error |
| `peers[]` is given (per-rack switch ASNs are not supported in this release) | Error |
| `speakers` is empty, names a node that is not a Kubernetes node, or a subnet with worker nodes has no speaker | Error |
| A subnet with only control-plane nodes has no speaker | Accepted; its `BGPPeer` opens no session |
| A Kubernetes subnet has one speaker | Warning (no redundancy); the run continues |
| `peer_asn` equals `my_asn` (iBGP) | Warning |
| `pod_external_ip_range` overlaps a node subnet | Warning |

What the `k8s_config` role publishes to `<k8s_mount>/metallb/` in this mode:

| File | Content |
|---|---|
| `metallb-frr-k8s-<version>.yml` | The upstream FRR-K8s manifest with the `speaker` and `frr-k8s-daemon` DaemonSets restricted to speaker nodes and every FRR volume memory-backed (the FRR reload lock fails on NFS-backed storage otherwise). |
| `bgp-resources.yaml` | `BFDProfile` (300 ms, multiplier 3), `IPAddressPool`, `BGPAdvertisement` (`aggregationLength: 32`), one `BGPPeer` per subnet, and the admission policy that stops nodes changing the routing labels. |
| `node-labels.txt` | `node subnet-label speaker` for every Kubernetes node. |

The first control plane applies the manifest and resources, then labels the nodes with `k8s-label-nodes.sh` after a worker
is Ready. `omnia-metallb-bgp-sync.timer` then re-applies `bgp-resources.yaml` and the labels every five minutes (and after
every reboot), so nodes and racks added by a later orchestrator run get their labels and `BGPPeer` without a reboot.
A `BGPPeer` whose subnet no longer holds Kubernetes nodes is not removed automatically. The FRR-K8s manifest must be in the catalog and the local repository; the run stops
before any node change when it is missing. The switches need an explicit neighbor for every speaker IP, BFD timers of
300 ms with multiplier 3, and `allowas-in 2` when all ToRs share an ASN.
