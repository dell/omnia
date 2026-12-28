# pxe_buildstream_manager

Manages PXE boot operations with BuildStream integration for compute node provisioning.

## Description

This role orchestrates PXE boot processes integrated with BuildStream Manager (BSM) for large-scale compute node provisioning. It handles effective inventory computation, node-registration verification, GitLab integration, and restart state management.

### PXE mapping file (ER-BSM-006 FR-8.1)

`generate_effective_csv.yml` reads `pxe_mapping_file.csv` with the `bsm_pxe_mapping_reader`
module, which locates columns by name. The canonical header (`ADMIN_IPV4`, `BMC_IPV4`, plus
`ADMIN_IPV6` and `BMC_IPV6`) and the deprecated `ADMIN_IP`/`BMC_IP` give the same results. The
effective CSV, the node results and the restart state are keyed on `BMC_IPV4`. The run stops
before any node is registered when the header mixes an old and a new name, or when a row has no
usable `BMC_IPV4` address (it is named by service tag). The effective CSV keeps the input header.

## Requirements

- PXE-enabled network infrastructure
- BuildStream Manager deployment
- GitLab server for result upload (optional)
- SSH access to cluster nodes

## Role Variables

Available variables are listed below, along with default values (see `vars/main.yml`):

```yaml
# BuildStream Manager configuration
enable_build_stream: false
buildstream_timeout: 3600
node_registration_timeout: 1800

# GitLab integration
gitlab_upload_enabled: false
gitlab_server: ""
gitlab_token: ""

# Inventory and restart management
effective_inventory_path: ""
restart_state_file: ""
```

## Dependencies

None.

## Example Playbook

```yaml
- hosts: localhost
  connection: local
  gather_facts: true
  roles:
    - role: pxe_buildstream_manager
      vars:
        enable_build_stream: true
        buildstream_timeout: 7200
        node_registration_timeout: 2400
```

## Tasks

- `main.yml` - Main orchestration
- `generate_effective_csv.yml` - Calculate nodes needing restart and generate the retry inventory
- `upload_to_gitlab.yml` - Upload results to GitLab server
- `update_restart_state.yml` - Update restart state tracking
- `write_node_results.yml` - Write node provisioning results

## License

Apache 2.0

## Author Information

Dell Technologies Omnia Team
