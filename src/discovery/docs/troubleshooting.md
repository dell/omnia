# Discovery -- Troubleshooting

Run `./omnia.sh --run discovery --tags precheck` first to check the data path and OME/OMRS reachability without loading credentials, and `--tags validate` to validate `discovery_config.yml` and `network_spec.yml`.

## Common issues

| Symptom (message) | Cause | Action |
|-------------------|-------|--------|
| `Invalid tag usage detected` / `Invalid tag combination detected` | Unsupported tag, or a combination other than `cleanup` + `cleanup_credentials` | Use one supported tag; see the README Tags table |
| `Discovery input directory does not exist` | Inputs were not staged for the active project | Create the directory (`sudo ./omnia.sh --init discovery` stages the templates) and populate `discovery_config.yml` and `network_spec.yml` |
| `Discovery configuration file is missing or is not a regular file` | `discovery_config.yml` absent or not a regular file | Restore the file and verify its YAML syntax |
| `Unsupported discovery_mechanism '<value>'` | `discovery_mechanism` is neither `ome` nor `omrs` | Set it to `ome` or `omrs`, or remove it to use `ome` |
| `<console> endpoint configuration is incomplete. Required value: ome_ip` (or `omrs_ip`) | The IP of the selected `discovery_mechanism` is not set | Set `ome_ip` (mechanism `ome`) or `omrs_ip` (mechanism `omrs`) to the reachable console IPv4 address |
| `<console> endpoint connectivity check failed` | The selected console (OME or OMRS) is not reachable on HTTPS port 443 from the OIM within the timeout | Check routing, firewall, and the appliance, then re-run `--tags precheck` |
| `Failed to authenticate with <console> at <ip> (HTTP 401 ...)` | Wrong credentials, or `discovery_mechanism` does not match the console at the IP (`omrs` pointed at an OME IP fails with `HTTP 401`; `ome` pointed at an OMRS IP fails with `HTTP 404`) | Verify `discovery_mechanism`, the console IP, and the credentials of that mechanism |
| `Failed to connect to <console>` | A network problem | Verify network connectivity to the console |
| `ome_ca_cert_path is required` / `ome_ca_cert_path ... does not exist` / `certificate file not found at <path>` / `invalid certificate format` | `ome_ca_cert_path` in `discovery_config.yml` is empty, relative, missing, unreadable or not a PEM certificate | Set it to the absolute path of a CA certificate that issued the OME certificate, or of the OME server certificate to pin, then re-run |
| `OME: the certificate file <path> is writable by group or others` | The trust file in `ome_ca_cert_path` can be modified by unprivileged users | `chmod go-w <path>` (keep it owned by root), then re-run |
| `OME: incorrect Root CA certificate` / `incorrect pinned leaf certificate` / `IP SAN mismatch` / `has expired` / `not yet valid` / `ambiguous or unsupported certificate bundle` / `TLS certificate verification failed for OME at https://<ip>` | The certificate in `ome_ca_cert_path` does not match what OME presents (wrong CA, replaced or different leaf), OME's certificate lacks `ome_ip` in its subjectAltName or is outside its validity dates, or the file mixes CA and server certificates | Check the CA with `openssl verify -CAfile <ome_ca_cert_path> <OME certificate>`, or compare the pinned leaf with `echo \| openssl s_client -connect <ip>:443 \| openssl x509 -noout -fingerprint -sha256`. Provide the right CA or the current OME server certificate, then re-run. Verification cannot be disabled |
| `Failed. Please provide valid credential for mandatory input.` | The username or password of the selected mechanism (`ome_*` or `omrs_*`) left empty | Provide both values |
| `No servers found in <console> inventory` | The console has no discovered or managed servers | Verify the servers are discovered and managed by OME or OMRS |
| `Discovery configuration validation failed` | `discovery_config.yml` or `network_spec.yml` failed L1 schema or L2 checks | Read the errors in the validation log and fix the file |
| `Refusing Discovery cleanup because the resolved ... path exists but is not a regular directory` | The project output or log path is a file or link | Remove or fix the path manually, then re-run cleanup |
| `Invalid Discovery cleanup configuration` | `DISCOVERY_DATA_PATH` is not a safe absolute path, `OMNIA_PROJECT_NAME` is not a single path segment, or a cleanup flag is not boolean | Correct the variable or flag |

If servers fall into the default functional group, check the OME or OMRS static group name against `<prefix>_rhel_<major>_<minor>_(x86_64|aarch64)`; the module warns for every invalid group.

## Log locations

| Log | Location |
|-----|----------|
| Top-level playbook | `/var/log/omnia/discovery/discovery.log` |
| Validation and runtime logs | `<DISCOVERY_DATA_PATH>/log/<project>/` (`discovery_validation_<project>.log`) |
| Status of the last run | `<DISCOVERY_DATA_PATH>/output/<project>/discovery_status.yml` |
