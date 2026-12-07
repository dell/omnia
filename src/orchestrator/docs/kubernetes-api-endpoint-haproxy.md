
## Existing-cluster mode guard

The API endpoint mode is derived from the PXE mapping on every run, but a cluster keeps the mode it was
created with. Each Kubernetes node records `layout` and `advertisement_mode` in
`/etc/kubernetes/.cluster_initialized` at first boot (`ipv4` and `l2` for one subnet, `ipv4` and `bgp` for
several). An empty marker from an older deployment is read as a flat cluster.

Before anything is published, the `k8s_config` role runs `existing_cluster_mode_guard`, which reads the
marker of every mapped node from the shared Kubernetes mount (`<mount>/<node-ip>/kubernetes/.cluster_initialized`)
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
