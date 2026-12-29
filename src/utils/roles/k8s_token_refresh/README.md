# k8s_token_refresh

Playbook-driven Kubernetes bootstrap token refresh and join remediation role for Omnia clusters.

## Description

This role generates fresh Kubernetes bootstrap tokens, uploads certificates, renders per-node `JoinConfiguration` files into tmpfs RAM (`/run/omnia/join/<node_ip>/join.yaml`), and distributes them securely to control planes across all configured subnets.

It addresses node join failures caused by bootstrap token expiration during lengthy PXE boot cycles, firmware updates, or reboots.

### Key Features
- **Control Plane Failover**: Probes all control planes across subnets for SSH reachability and `/readyz` API health, automatically electing an active healthy control plane to generate tokens.
- **Node Discovery**: Auto-discovers unjoined nodes by checking for missing `cluster_initialized` NFS markers, or targets specific nodes via `-e target_nodes`.
- **RAM-Only Secret Isolation**: All join configurations and tokens are written exclusively to tmpfs RAM (`/run/omnia/join`) with strict mode `0600` permissions. Zero secrets are exposed on shared NFS (VRT-68125 compliant).
- **Native Ansible Distribution**: Pushes join configs to target control planes via native Ansible task delegation without raw shell or unencrypted transfers.

## Role Variables

Available variables with default values (see `defaults/main.yml` and `vars/main.yml`):

```yaml
# Operator overrides (defaults/main.yml)
target_nodes: ""                  # Comma-separated IPs or hostnames (empty = auto-detect)
k8s_control_plane: ""             # Force specific CP IP (empty = auto-detect with failover)
k8s_bootstrap_token_ttl: ""       # Bootstrap token TTL (empty = read from omnia_config.yml)
input_project_dir: ""             # Project input directory (empty = auto-detect)
k8s_client_mount_path: ""         # NFS client mount path (empty = resolve from storage_config)

# Internal constants (vars/main.yml)
k8s_join_base: "/run/omnia/join"
k8s_apiserver_lb_port: "16443"
kubeadm_patch_dir: "/etc/omnia/kubeadm-patches"
k8s_cp_ssh_key: "/root/.ssh/oim_rsa"
k8s_cp_ssh_timeout: 5
```

## Dependencies

- Requires an existing provisioned Kubernetes cluster with at least one healthy control plane.
- Depends on `utils_setup` for guard facts and path resolution.

## Example Playbook

```yaml
- name: Refresh Kubernetes bootstrap join tokens
  hosts: localhost
  connection: local
  gather_facts: true
  roles:
    - role: k8s_token_refresh
```

Or run via the unified CLI:

```bash
ansible-playbook playbooks/utils.yml --tags refresh_k8s_tokens
ansible-playbook playbooks/utils.yml --tags refresh_k8s_tokens -e "target_nodes=10.40.2.113"
```
