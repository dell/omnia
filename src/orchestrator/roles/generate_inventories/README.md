# generate_inventories

Generates the Ansible and BMC inventory artifacts consumed after OpenCHAMI
node registration.

## What It Does

- Loads the generated functional-group configuration and classification rules.
- Reads mapping rows after their permanent SMD XNAMEs have been resolved.
- Writes the `kube_vip_group` entry with the floating VIP when the mapped
  Kubernetes cluster has one (all Kubernetes nodes in one admin subnet).
  Multi-subnet clusters use a node-local HAProxy API endpoint and have no VIP:
  the group is still written, with a blank `ansible_host`, so consumers pick a
  `service_kube_control_plane_*` host. A flat cluster without a VIP writes no group.
- Derives the API endpoint mode itself when `k8s_api_endpoint_mode` is not set
  (`validate_provisioning.yml` can run alone): more than one admin subnet
  holding Kubernetes nodes means `haproxy`. A `kube_vip` value set earlier in the
  same run (`provision_common` and `k8s_config` copy `virtual_ip_address` from
  `omnia_config.yml`) is ignored in that mode and a blank address is published.
- Renders `orchestrator_inventory.yml` and `bmc_group_data.csv`.
- Copies the generated artifacts to the project output directory on localhost.

## Requirements

- Nodes registered in SMD and the in-memory mapping populated with XNAMEs.
- `functional_groups_config.yml` generated for the active project.
- Orchestrator output paths and permission facts established by setup.
- Inventory templates owned by this role.

## Role Variables

The role consumes `read_mapping_file`, `functional_groups_config_path`,
`input_project_dir`, `orchestrator_output_dir`, and permission facts from
`localhost`. It has no role-local defaults or variable file.

## Dependencies

No automatic dependency is declared in `meta/main.yml`. Provision validation
invokes this role after registration and identity resolution.

## Example

```yaml
- hosts: oim
  roles:
    - generate_inventories
```

## Outputs

| File | Purpose |
|------|---------|
| `orchestrator_inventory.yml` | Cluster inventory for downstream configuration and validation |
| `bmc_group_data.csv` | BMC-oriented node mapping for supported consumers |

## License

Apache-2.0
