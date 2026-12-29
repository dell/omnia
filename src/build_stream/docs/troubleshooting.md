# Build Stream -- Troubleshooting

Run `./omnia.sh --run build_stream --tags precheck` to check that the Repository Manager and Image Build Manager containers are running, credentials are present, and output files exist. Run `--tags validate` to validate `build_stream_config.yml`.

## Common issues

| Symptom (message) | Cause | Action |
|-------------------|-------|--------|
| `Invalid tag usage detected` / `Invalid tag combination detected` | Unsupported tag, or a disallowed combination such as `prepare` + `cleanup` | Use one supported tag; see the README Tags section |
| `The project directory at ... does not exist` | Inputs were not staged | Run `sudo ./omnia.sh --init build_stream` |
| `gitlab_host ... contains invalid characters or template syntax` | `gitlab_host` is not a plain hostname | Use a valid hostname |
| `Failed to decrypt or load ... build_stream_credentials.yml` | Vault key does not match the credential file | Verify `.build_stream_credentials_key`, or remove both files and re-run `--tags credentials` |
| `Directory <path>/build_stream is missing; ensure oim_shared_path is mounted and populated correctly` | Runtime data path is not mounted or not initialized | Mount the shared path and run `sudo ./omnia.sh --init build_stream` |
| `The deployment of the <build stream> container has failed` | Container start failed | Run the `utility/oim_cleanup.yml` playbook to clean up existing OIM resources, then re-run the original playbook |
| `The deployment of the <postgres> container has failed` | Typically database initialization issues when data from a previous deployment exists | Option 1: re-run with the same PostgreSQL credentials used before to reuse the existing database. Option 2 (permanently deletes the preserved database): run `playbooks/cleanup/cleanup_build_stream.yml -e postgres_backup=false --skip-tags credentials` from `src/build_stream`, then `sudo ./omnia.sh --init build_stream`, then re-run `--tags prepare` |
| `OMNIA_SRC_PATH ... is inside the Omnia data path` | The data path is mounted read-write into the Build Stream API container and the root playbook watcher runs from `OMNIA_SRC_PATH` | Keep the Omnia source tree outside the data path |
| NFS data path warning during precheck | The data path is on NFS, and the playbook queue under it drives root playbook execution | Export it with `root_squash` and only to trusted clients (`exportfs -ra`) |
| `playbook-watcher environment is stale; redeploy Build Stream` (precheck warning) | The watcher unit was deployed before `SYSTEM_OIM_HOSTNAME` or `SYSTEM_ADMIN_NIC_IPV6` changed in `/etc/omnia/omnia.env` (for example, IPv6 was added after Build Stream was deployed); runs started by pipelines would use the old OIM endpoints | Run `build_stream.yml` (its prepare step redeploys and restarts `playbook-watcher.service`) |
| `The Build Stream API does not answer at https://<name>:8010/health with a certificate that names '<name>'` | The API hostname that pipelines call (the `build_stream_host` hostname, else `SYSTEM_OIM_HOSTNAME`) does not reach a bound address from the OIM, or the certificate does not carry it | Make the name resolve on the OIM to a bound address; for a certificate without the name, remove the API certificate and key as the prepare step says and rerun |
| `pxe_mapping_file.csv has both the BMC_IP and the BMC_IPV4 column` (restart stage) | The mapping file mixes the old and the canonical column name | Keep only the canonical name (`BMC_IPV4`, `ADMIN_IPV4`); the old names `BMC_IP` and `ADMIN_IP` alone are still accepted in this release |
| `The Build Stream restart path keys nodes on BMC_IPV4, and these rows have no usable BMC_IPV4 address: SERVICE_TAG ...` | A node row has only a `BMC_IPV6` (or a non-IPv4 value in `BMC_IPV4`); the restart path is keyed on the BMC IPv4 address in this release | Give the row a `BMC_IPV4` address or remove it from the restart run; no node was registered |
| `image_build_config.yml sets both aarch64_inventory_host ... and aarch64_inventory_host_ip ...` | Both names of the aarch64 build host are set with different values | Keep only `aarch64_inventory_host` (hostname, IPv4 or IPv6); `aarch64_inventory_host_ip` alone still works with a deprecation warning |
| `GET /api/v1/jobs/{job_id}/logs` returns 404 | The job or stage does not exist, or the stage ran no playbook (initialization, parse-catalog, summary have no execution log), or its log is not written yet | Query a playbook stage (`create-local-repository`, `build-image`, `deploy`, `restart`, `validate`) and retry after it started |
| Log API returns 403 | The token has neither `job:read` nor `job:write` scope | Request a token with one of these scopes |
| Log API returns 429 or 503 | More than `log_query_rate_limit` requests per minute per client, or `log_query_max_concurrent` requests already running | Wait (503 sends `Retry-After`), or raise the setting in `build_stream_config.yml` and re-run Build Stream |
| Log API returns 422 | The stage log is not readable text | Read the file in `<data_path>/build_stream/log/<job_id>/` |
| GitLab job console shows no execution-log preview | Only playbook stages preview logs; the API was unreachable or the token expired (`Log preview unavailable (HTTP ...)`); job result is unaffected | Use the curl templates printed under the preview, or `GET /api/v1/jobs/{job_id}/logs` |

Credentials: `--tags credentials` runs setup, validation, and the credential prompt only.

## Log locations

| Log | Location |
|-----|----------|
| Top-level playbook | `/var/log/omnia/build_stream/build_stream.log` |
| Job, stage, cadence, and validation logs | `<data_path>/build_stream/log/` |
| Playbook queue | `<data_path>/build_stream/playbook_queue/` |
| Stage log through the API | `GET /api/v1/jobs/{job_id}/logs` (see the README, Pipeline log observability) |
