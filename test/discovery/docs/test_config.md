# Discovery — `test_config.yml` Reference

## Fields

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `oim_server_ip` | string | No | `""` | Target server IP. Empty = local execution |
| `oim_ssh_user` | string | No | `root` | SSH username for remote mode |
| `oim_ssh_port` | int | No | `22` | SSH port for remote mode |
| `clone_path` | string | Yes | `/root/omnia` | Repo path on target |
| `discovery_mechanism` | string | No | `ome` | Mechanism under test: `ome` (OpenManage Enterprise), `omrs` (Dell OpenManage Rack Scale (OMRS)) or `magellan` (direct iDRAC Redfish). Passed to `discovery.yml` as `-e discovery_mechanism` and used by the live checks (REST API `/api` for `ome`, `/api/v1` for `omrs`; `magellan` has no console). It also selects the credential fields `setup_env.sh` asks for |
| `dataset` | string | No | `""` | Dataset folder under `datasets/`. Empty uses `src/discovery/input/` directly |
| `sync_discovery_input` | bool | No | `false` | Sync discovery input files (`discovery_config.yml`, `network_spec.yml`) to the target |
| `shared_path` | string | No | (not in the shipped file) | Optional domain data path used for log collection; the project name comes from `OMNIA_PROJECT_NAME` on the target |
| `report_path` | string | No | `/automation` | Report output directory (no spaces; falls back to `OMNIA_DATA_PATH/reports`) |
| `report_name` | string | No | `discovery_test_report` | Report file name (letters, numbers, underscores and hyphens only) |
| `run_id` | string | No | `""` | Run ID; auto-generated from the timestamp if empty |

## Execution Modes

- **Local mode**: Leave `oim_server_ip` empty. Tests run on the local machine.
- **Remote mode**: Set `oim_server_ip` to the target OIM server. Tests connect via SSH/Testinfra.
