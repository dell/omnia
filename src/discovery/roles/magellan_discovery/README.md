# magellan_discovery

Runs the Magellan discovery pipeline using direct iDRAC Redfish and writes the Discovery output artifacts.

## What it does

In order:

1. Loads iDRAC credentials (`get_idrac_credentials.yml`).
2. Validates and expands the sparse admin inventory CSV (`validate_admin_inventory.yml`).
3. Loads BMC Redfish endpoint configuration (`load_bmc_redfish_config.yml`).
4. Collects server inventory from iDRACs via Redfish (`collect_inventory.yml`).
5. Generates the PXE mapping (`generate_pxe_mapping.yml`).
6. Generates the BMC discovery report (`generate_discovery_report.yml`).
7. Writes `discovery_status.yml` with `overall_status`, the mapping file path, and the number of servers discovered.

## Outputs

Written to `$DISCOVERY_DATA_PATH/output/<project>/`: `bmc_pxe_mapping_file_<timestamp>.csv` (with a `bmc_pxe_mapping_file.csv` symlink to the latest), `bmc_discovery_report_<timestamp>.csv`, `admin_complete_inventory.csv`, and `discovery_status.yml`.

## Variables

`defaults/main.yml` sets the hostname generation defaults (`hostname_prefix`, `hostname_start_number`, `hostname_padding`), the default group name, and paths to the admin inventory and BMC Redfish config CSVs.

## License

Apache-2.0
