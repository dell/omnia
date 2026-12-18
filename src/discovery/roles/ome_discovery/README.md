# ome_discovery

Runs the OME or OMRS discovery pipeline and writes the Discovery output artifacts. The console is selected by `discovery_mechanism` (`ome`, the default, or `omrs`); both share one resource model under different REST API prefixes (`/api` and `/api/v1`). The role keeps its original name for compatibility.

## What it does

In order:

1. Verifies HTTPS connectivity to the selected console (`discovery_common` / `check_ome_connectivity.yml`).
2. Loads the credentials of the selected mechanism (`get_ome_credentials.yml`): `ome_username`/`ome_password` or `omrs_username`/`omrs_password`.
3. Collects server inventory from the console (`collect_inventory.yml`) through the `ome_server_inventory` module, passing `discovery_mechanism` so it uses the right REST API prefix. The call is HTTPS with TLS verification always on: for `ome` the role first requires the file set in `ome_ca_cert_path` (`discovery_config.yml`, mandatory, exposed as `discovery_cluster_ca_cert`; a trusted CA certificate or the pinned OME leaf certificate) and passes it as `ca_path`; the module verifies OME before sending credentials. OMRS is unchanged.
4. Generates the PXE mapping (`generate_pxe_mapping.yml`).
5. Generates the BMC discovery report (`generate_discovery_report.yml`).
6. Advances the canonical `bmc_pxe_mapping_file.csv` link to this run's mapping (`publish_pxe_mapping.yml`), only after the mapping and the report exist.
7. Writes `discovery_status.yml` with `overall_status`, the `discovery_mechanism` used, the mapping file path, and the number of servers discovered. On any failure it writes a failed status and stops with the failure message.

## Outputs

Written to `$DISCOVERY_DATA_PATH/output/<project>/`: `bmc_pxe_mapping_file_<timestamp>.csv` (with a `bmc_pxe_mapping_file.csv` symlink to the latest), `bmc_discovery_report_<timestamp>.csv`, and `discovery_status.yml`. See the [output contract](../../docs/contracts/output-contract.md).

## Variables

`defaults/main.yml` sets the hostname generation defaults (`hostname_prefix`, `hostname_start_number`, `hostname_padding`) and the default group name. The default functional group applied to servers without a valid static group is defined in the `generate_pxe_mapping` module (`slurm_node_rhel_10_0_aarch64`); a valid static group (OME or OMRS) follows `<prefix>_rhel_<major>_<minor>_(x86_64|aarch64)`.

## License

Apache-2.0
