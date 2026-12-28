# BuildStream Domain — Output Contract

> **Version:** Omnia 3.0 (Plan 1 v12)
> **Owner:** Rajesh
> **Last updated:** Jul 2025

This document defines every output artifact the BuildStream domain
produces. Downstream domains and operators reference this contract to
understand what is available after a successful `build_stream.yml` run.

---

## 1  Status File

| File | Location (domain-local) | NFS runtime path |
|------|------------------------|------------------|
| `build_stream_status.yml` | `src/build_stream/output/build_stream_status.yml` | `/opt/omnia/output/build_stream/build_stream_status.yml` |

### 1.1  Schema

```yaml
---
# /opt/omnia/output/build_stream/build_stream_status.yml
overall_status: "prepared"          # prepared | running | failed

# --- GitLab Endpoints ---
gitlab_host: "10.0.0.50"           # IP where GitLab CE is deployed
gitlab_https_port: 443             # HTTPS port
gitlab_url: "https://10.0.0.50:443"  # Full GitLab HTTPS URL

# --- BuildStream Manager (BSM) API ---
build_stream_host: "omniacp.omnia.test"   # API hostname: build_stream_host hostname, else OIM canonical name
build_stream_port: 8010           # BSM API listen port
bsm_api_url: "https://omniacp.omnia.test:8010"  # Full BSM API base URL
```

### 1.2  Field Reference

| Field | Type | Description | Consumer |
|-------|------|-------------|----------|
| `overall_status` | enum | `prepared` — infra is up; `running` — pipeline active; `failed` — setup error. | Any domain checking BuildStream readiness. |
| `gitlab_host` | string (hostname or IPv4) | `gitlab_host` of the deployed GitLab CE instance (hosted mode refuses an IPv6 literal). | Operators, CI/CD runners, build_manager (if catalog push is via GitLab). |
| `gitlab_https_port` | int | HTTPS port GitLab listens on. | Operators, GitLab API consumers. |
| `gitlab_url` | string (URL) | Fully qualified HTTPS URL for GitLab. Ready to use in browser or API calls. | Operators, downstream automation. |
| `build_stream_host` | string (hostname, IPv4 or IPv6) | The API hostname: the `build_stream_host` input when it is a hostname, else the OIM canonical name (ER-BSM-006 FR-4.1). An address given in the input is bound and certified but never written here. Consumers bracket an IPv6 literal in a URL. | Operators, playbook-watcher, CI/CD pipelines. |
| `build_stream_port` | int | TCP port BSM listens on. | Operators, playbook-watcher, CI/CD pipelines. |
| `bsm_api_url` | string (URL) | Full base URL for the BSM REST API: `https://<build_stream_host>:<port>` with the API hostname, never an address (ER-BSM-006 FR-4.1). Empty after `prepare`; written by `execute` only after the GitLab runner's `BSM_API_CERT` read-back matches the certificate the OIM serves. Show it only when it is set. | CI/CD pipelines (`.gitlab-ci-build.yml`, `.gitlab-ci-deploy.yml`), monitoring. |

---

## 2  BSM REST API Endpoints

Once `build_stream_status.yml` reports `overall_status: prepared`, the
following REST APIs are available at `bsm_api_url`:

| Method | Endpoint | Purpose | Typical Consumer |
|--------|----------|---------|------------------|
| `GET` | `/health` | Health check / readiness probe | Monitoring, pre-checks |
| `POST` | `/api/v1/build` | Trigger an OS image build | GitLab CI build pipeline |
| `POST` | `/api/v1/deploy` | Deploy built images to nodes | GitLab CI deploy pipeline |
| `POST` | `/api/v1/boot` | Boot nodes from deployed images | GitLab CI deploy pipeline |
| `POST` | `/api/v1/validate` | Validate booted nodes | GitLab CI deploy pipeline |
| `GET` | `/api/v1/jobs` | List / query job status | Operators, dashboards |
| `GET` | `/api/v1/jobs/{id}` | Get specific job details | CI/CD, operators |
| `POST` | `/api/v1/catalog/parse` | Parse and validate catalog JSON | Catalog management |
| `PUT` | `/api/v1/artifacts` | Upload deployment artifacts (PXE mapping) | GitLab CI deploy pipeline |
| `GET` | `/api/v1/images` | List built images and their status | Operators, dashboards |
| `POST` | `/api/v1/cleanup` | Clean up stale jobs and artifacts | Scheduled cron, operators |

---

## 3  GitLab CI/CD Artifacts

After `setup_gitlab.yml` completes, the following GitLab resources are
available at `gitlab_url`:

| Resource | Path | Description |
|----------|------|-------------|
| Omnia Catalog Project | `/{gitlab_project_name}` (default: `/omnia-catalog`) | Git repository holding the catalog JSON and CI/CD pipelines. |
| Build Pipeline | `.gitlab-ci-build.yml` | Triggered on catalog changes → builds OS images → creates ImageGroup records via BSM API. |
| Deploy Pipeline | `.gitlab-ci-deploy.yml` | Triggered on `pxe_mapping_file.csv` changes → uploads artifacts → calls `/deploy`, `/boot`, `/validate` APIs. |
| Container Registry | `gitlab_url:5050` | GitLab's built-in container registry (if enabled). |

---

## 4  Container Artifacts

| Container | Image Name | Port | Purpose |
|-----------|-----------|------|---------|
| `omnia_build_stream` | `omnia_build_stream:1.4` | `8010` (configurable) | BSM FastAPI server — orchestrates builds, deploys, validations. |

Built from: `src/build_stream/containers/omnia_build_stream/Containerfile`

### 4.1  TLS Artifacts

Every Build Stream HTTPS client verifies the server certificate. No call runs
with verification disabled.

| Artifact | Path | Description | Consumer |
|----------|------|-------------|----------|
| BSM service certificate | `${OMNIA_DATA_PATH}/build_stream/ssl/bs_cert.pem` | Self-signed TLS server certificate (`CA:FALSE`, `serverAuth`; SANs: the OIM canonical name, `localhost`, `127.0.0.1`, the OIM admin IPv4 and declared IPv6, the `build_stream_host` hostname and every bound address). It is generated only when neither the certificate nor the key is installed; an installed certificate that lacks an identity, expires within 30 days, is `CA:TRUE` or lacks `serverAuth`, or does not match its key stops the run with a cleanup message and is never regenerated (ER-BSM-006 FR-1.2). Its key `bs_key.pem` is mode 0600, owned by the API container user. | CI/CD jobs (`BSM_API_CERT`), container health check, deployment health check. |
| Hosted GitLab CA (OIM copy) | `${OMNIA_DATA_PATH}/build_stream/ssl/gitlab_ca.crt` | CA that signs the hosted GitLab server certificate (hosted mode only). Published by `setup_gitlab.yml` on every run. | Playbook watcher (cadence catalog fetch and push), `pxe_buildstream_manager` result upload. |
| Hosted GitLab CA (GitLab host) | `/root/gitlab-certs/ca.crt` | `CA:TRUE, pathlen:0`, signing key usages only. Its private key stays on the GitLab host (mode 0600, directory 0700). A CA from an earlier release without these flags is re-created with the same key on the next run. | Hosted GitLab API calls made by `hosted_gitlab` and `sync_gitlab_files.yml`, GitLab Runner. |

---

## 5  Log Artifacts

BuildStream job logs live under `${OMNIA_DATA_PATH}/build_stream/log/`.
Nothing is written to `${OMNIA_DATA_PATH}/log/build_stream/`. Playbooks run by
the playbook watcher log to `/var/log/omnia/<domain>/`, the same location as a
manual run, and the log is copied to the job directory when the stage ends.

| Log | Path | Description |
|-----|------|-------------|
| Operator playbook log | `/var/log/omnia/build_stream/<playbook>.log` | Ansible output from operator-run `build_stream.yml` and sub-playbooks (per-domain Omnia convention). |
| BSM API event log | `${OMNIA_DATA_PATH}/build_stream/log/events.log` | Authentication and registration events (via `log_auth_info`). |
| Per-job API log | `${OMNIA_DATA_PATH}/build_stream/log/{job_id}/{job_id}.log` | Job-scoped API messages (via `log_secure_info`). |
| Stage playbook log | `/var/log/omnia/{domain}/{stage}_{playbook}_{YYYYmmdd_HHMMSS}_attempt{N}.log`, copied to `${OMNIA_DATA_PATH}/build_stream/log/{job_id}/` | Ansible output of each pipeline stage attempt run by the playbook watcher. The job-directory copy is reported as the stage `log_file_path` on success, failure, and timeout. Validate-stage test output uses domain `orchestrator`. Each line of a playbook stage log starts with `<YYYY-mm-dd HH:MM:SS,mmm> p=<pid> \|` followed by a space; the validate-stage log is not prefixed. The log is flushed per line. |
| Cadence sync log | `/var/log/omnia/repo_manager/cadence-repo-sync_repo_sync.yml_{YYYYmmdd_HHMMSS}_attempt1.log`, copied to `${OMNIA_DATA_PATH}/build_stream/log/cadence-{timestamp}/` | Ansible output of each cadence exact-mirror reconciliation run. |
| Validation log | `${OMNIA_DATA_PATH}/build_stream/log/{project}/build_stream_validation_{project}.log` | L1/L2 input validation results. |
| Playbook-watcher log | `journalctl -u playbook-watcher` | Watcher service log (systemd journal). |

---

## 6  Downstream Consumers

| Consumer | What they read | How |
|----------|---------------|-----|
| **Operators** | `gitlab_url`, `bsm_api_url` | Manual access — browser / curl. |
| **build_manager** | `bsm_api_url` (optional) | If build_manager triggers BSM for image lifecycle. |
| **CI/CD runners** | `bsm_api_url` | GitLab runners call BSM REST API during pipeline stages. |
| **playbook-watcher** | `build_stream_host`, `build_stream_port` | Watches for playbook execution requests and routes to BSM. |
| **Monitoring / alerting** | `/health` endpoint | Liveness / readiness probes. |

---

## 7  Lifecycle States

The `overall_status` field in `build_stream_status.yml` transitions as:

```
 ┌──────────┐     prepare_build_stream.yml     ┌──────────┐
 │ (absent) │ ──────────────────────────────► │ prepared │
 └──────────┘                                 └────┬─────┘
                                                   │
                                          setup_gitlab.yml
                                                   │
                                              ┌────▼─────┐
                                              │ running  │
                                              └────┬─────┘
                                                   │
                                           (on error)
                                                   │
                                              ┌────▼─────┐
                                              │  failed  │
                                              └──────────┘
```
