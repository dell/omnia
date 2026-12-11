# precheck

Validates telemetry prerequisites — checks kube_vip connectivity, SSH access, and cluster readiness

When the inventory has no floating VIP (blank `kube_vip_group` address), `kube_vip` is the first SSH-reachable control plane, so the connectivity checks run against that node. The cluster health checks are unchanged: every control plane and node must still be reachable and Ready.

## Requirements

- Ansible >= 2.20
- RHEL/Rocky Linux 10.x

## Role Variables

See `vars/main.yml` and `defaults/main.yml` for configurable variables.

## Dependencies

None.

## Example Playbook

```yaml
- hosts: localhost
  connection: local
  roles:
    - role: omnia.telemetry.precheck
```

## License

Apache-2.0

## Author Information

Dell Technologies (<omnia-support@dell.com>)
