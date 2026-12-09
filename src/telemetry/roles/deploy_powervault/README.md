# deploy_powervault

Deploys the `powervault-exporter` for Dell PowerVault ME storage telemetry.

## What it does

The PowerVault ME management API returns JSON, which `vmagent` cannot scrape.
The role deploys a small exporter (`files/powervault_exporter.py`, Python
standard library only) as a Deployment in the `telemetry` namespace. On every
scrape the exporter:

1. Logs in with HTTP basic authentication (`GET <login_path>`) and reads the
   session key from `.status[0].response`.
2. Sends each entry of `powervault_configuration.api_requests` as a `GET` with
   the `datatype: json` and `sessionKey` headers. An expired session is
   renewed automatically.
3. Converts the JSON to Prometheus text format on `:9103/metrics`.

The shared `vmagent` scrapes the exporter through a `VMServiceScrape`
(`powervault-storage-metrics`, rendered by `deploy_victoria`).

This is the same flow as the `curl` login and `show` calls, with TLS verified:

```bash
SESSIONKEY=$(curl -s --cacert ca.pem -H "datatype: json" -u <user>:<password> https://<ip>/api/login | jq -r '.status.[0].response')
curl -s --cacert ca.pem -H "datatype: json" -H "sessionKey: $SESSIONKEY" https://<ip>/api/show/system
```

## Security

- **TLS is always verified.** The exporter connects over HTTPS only and checks
  the array certificate chain and host name against
  `powervault_ca_cert_path`. There is no HTTP mode and no insecure mode. For a
  self-signed array certificate, use that certificate as the CA file; it must
  list `powervault_endpoint` in its subject alternative names. Credentials are
  sent only after the handshake succeeds.
- **CA path checks.** The path must be absolute, contain no `..`, be a regular
  file (not a symlink, and not reached through one), and be inside the
  telemetry input directory. The L2 validator and the role both enforce this.
- **Input validation.** `powervault_endpoint` accepts only an IP address or
  host name (no scheme, port, or path). Request names, paths and `label_keys`
  are pattern-checked. Values are written into the manifests with `to_json`.
- **Secrets.** The username, password and CA certificate live in the
  `powervault-telemetry-credentials` Secret. The rendered manifest on the
  control plane is mode `0600` and its task uses `no_log`.
- **Pod hardening.** The pod runs as non-root with `RuntimeDefault` seccomp, no
  privilege escalation, all capabilities dropped, a read-only root filesystem,
  no service-account token, and resource limits. The image is pinned by digest
  (`images.powervault.exporter` in `telemetry_packages.yml`); when updating
  `python:3.12-slim`, change the digest there and in `vars/main.yml`.
- **Metrics endpoint.** The exporter listens on `0.0.0.0:9103` inside the pod
  so `vmagent` can reach it through the ClusterIP Service. It serves plain HTTP
  inside the cluster without authentication; do not expose it outside the
  cluster.

## Metric conversion

The conversion follows the Prometheus convention of separating values from
descriptions, so a changing text such as a health reason never creates new
series for the value metrics.

- Numeric JSON values and numeric strings (for example `"iops": "150"` or
  `health-numeric`) become gauges named `powervault_<request name>_<key>`.
  Nested lists and objects add their key to the name
  (`powervault_system_unhealthy_component_health_numeric`).
- Objects that have a primary key (`durable-id`, `primary-key` or
  `component-id`), such as controllers and disks, are identified by it alone:
  their value metrics carry just `durable_id` (or the primary key) and
  `object`. Other identifier-like keys of these objects (slot, serial number,
  WWN, enclosure ID, ...) go to the info metric. Objects without a primary key,
  such as the system itself, use their identifier-like keys (names containing
  `id`, `name`, `serial`, `wwn`, `slot`, `index`, or `key`) as labels. Nested
  objects inherit the identity labels of their parent. Use `label_keys` on a
  request to force more keys to be identity labels. The defaults use it for
  `sensor-type` on sensors and `port` on ports.
- Percentages such as `"current-job-completion": "54%"` become gauges (`54`).
- A reading that has a unit and no `*-numeric` twin, such as a sensor
  `"value": "64 C"`, becomes a gauge (`64`) and its unit is added to the info
  metric (`value_unit="C"`).
- Strings that look like numbers but are identifiers or flags (part numbers,
  serial numbers, versions, and values with leading zeros such as
  `"extended-status": "00000010"`) stay text.
- Display names (`name`, `volume-name`, `sensor-name`, `nickname`) are used as
  labels next to the primary key, so volume and fan metrics carry `volume_name`
  or `name`. Sizes of volumes and disks (`size-numeric`,
  `allocated-size-numeric`, `blocks`) are in blocks; multiply by the
  `blocksize` metric for bytes.
- All other text (health, state, vendor, model, owner, disk group, ...) goes to
  one `powervault_<request name>[_<nested key>]_info` metric per object, with
  value `1`.
- Not exported: formatted quantities such as `"3821.1MB"`, `"26 C"` or
  `"2400.4GB"` (use the `*-numeric` value next to them), text longer than 128
  characters, empty values, and time stamps. This keeps the info metric from
  changing every scrape.
- `powervault_up`, `powervault_request_success{request}` and
  `powervault_request_duration_seconds{request}` report exporter health.

Example for `/api/show/system` on a degraded array:

```text
powervault_system_health_numeric{system_name="me4_fall_iscsi",midplane_serial_number="00C0FFAAAAAA",...} 1
powervault_system_info{health="Degraded",health_reason="A subcomponent of this component is unhealthy.",...} 1
powervault_system_unhealthy_component_health_numeric{component_id="Enclosure 0, Power Supply 0",primary_key="psu_0.0",...} 2
```

## Files

| Path | Purpose |
|------|---------|
| `files/powervault_exporter.py` | Exporter, mounted from a ConfigMap |
| `templates/powervault-exporter.yaml.j2` | Deployment and Service |
| `templates/powervault-telemetry-secret.yaml.j2` | Credentials and optional CA certificate |
| `tasks/enable.yml`, `tasks/disable.yml` | Enabled and disabled reconciliation |

## Related

- Configuration: `powervault_configuration` in `telemetry_config.yml`
- Credentials: `powervault_username` and `powervault_password`
- Cleanup: `--tags cleanup_powervault`
- Tests: `test/telemetry/ut/test_powervault_exporter.py`
