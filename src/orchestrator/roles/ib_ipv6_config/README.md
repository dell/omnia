# ib_ipv6_config

## Overview
Configures IPoIB addressing for IPv6 (ER-ORCH-005). The role reads the IB columns of the PXE mapping file, renders the NetworkManager, SMD and cloud-init artifacts for each node, publishes them to OpenCHAMI, and can verify the result on the nodes.

## Purpose
- Takes the IPoIB allocations from `pxe_mapping_file.csv`, the only input for them (`IB_NIC_NAME`, `IB_IPV4`, `IB_IPV6`; the old `IB_IP` column is still read)
- Renders per-node `nmcli` profiles, SMD interface payloads and a cloud-init script
- Publishes the payloads to SMD and the cloud-init group to BSS
- Reruns safely: a node whose rendered configuration did not change is skipped

## Key Tasks
The pipeline is validate, render, publish, verify (`tasks/main.yml`).

- **Normalize allocations** (`validate_ib_ipv6_allocation`): reads the PXE mapping file and returns the normalized nodes and the IB mode. The rows are validated earlier by the orchestrator input validation.
- **Render** (`render_ib_ipv6_config`): writes the artifacts under `ib_ipv6_output_dir` and compares them with `config_hashes.json` of the previous run, to find the nodes that need an update.
- **Publish to SMD** (`tasks/publish_smd.yml`): registers the IPoIB interfaces in OpenCHAMI SMD. A failure sets `RECOVERY_REQUIRED` and BSS is not published.
- **Publish to BSS** (`tasks/publish_bss.yml`): rebuilds the cloud-init group from the full allocation snapshot, so nodes that did not change keep their IPoIB cloud-init data.
- **Verify** (`tasks/verify.yml`, only when `ib_ipv6_verify` is true): runs `verify_ib_ipv6_state` on each updated node and reports unreachable, degraded and failed nodes. It can also compare an OpenSM snapshot taken before and after (`ib_ipv6_opensm_check`).

`files/discover_ib_interfaces.sh` lists the InfiniBand interfaces of a node and is used by the release validation playbook.

## Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `ib_ipv6_pxe_mapping_file` | the PXE mapping file of the input project | Mapping file the allocations are read from |
| `ib_ipv6_approved_prefixes` | `ib_ipv6_approved_prefixes` of `network_spec` data, else `[]` | Approved IPv6 prefixes |
| `ib_addr_mode` | `""` | Declared in `defaults/main.yml` but not read by the tasks. The mode comes from `ib_network.ib_addr_mode` of `network_spec.yml`, else from the mode found in the mapping file |
| `ib_ipv6_output_dir` | `<orchestrator_output_dir>/ib_ipv6` | Folder for the rendered artifacts |
| `ib_ipv6_hashes_file` | `<ib_ipv6_output_dir>/config_hashes.json` | Hashes of the previous run, used to skip unchanged nodes |
| `ib_ipv6_peer_addresses` | `{}` | Interface to peer address map for the reachability check |
| `ib_ipv6_log_dir` | `<omnia_data_path>/log/core/playbooks` | Log folder of the modules |
| `ib_ipv6_opensm_check` | `false` | Capture OpenSM state before and after verification |
| `ib_ipv6_verify` | `false` | Run the post-configuration verification. Keep it off until the nodes have booted and received their addresses |

The messages in `vars/main.yml` are internal and not meant to be overridden.

## Dependencies
- `orchestrator_common` (see `meta/main.yml`)
- The playbook must first run `orchestrator_setup` and authenticate with OpenCHAMI, as `playbooks/provision/configure_ib_ipv6.yml` does

## Usage
The role is used by `playbooks/provision/configure_ib_ipv6.yml`. The playbook runs it only when `ib_network.ib_addr_mode` in `network_spec.yml` is set to `ipv4-only`, `ipv6-only` or `dual-stack`:

```bash
ansible-playbook playbooks/provision/configure_ib_ipv6.yml
```

## Notes
- The IPoIB publication does not run in `upgrade_mode`; the SMD and BSS tasks are skipped there.
- If SMD or BSS publication fails, the role sets the publication state to `RECOVERY_REQUIRED` and prints the recommended action; rerunning the playbook completes the remaining publication.
