# BuildStream Domain — Input Contract

> **Version:** Omnia 3.0 (Plan 1 v12)
> **Owner:** Rajesh
> **Last updated:** Jul 2025

This document defines every input the BuildStream domain requires.
Other domains and operators reference this contract to understand what
must be supplied before running `build_stream.yml`.

---

## 1  Configuration File

| File | Location (domain-local) | NFS runtime path |
|------|------------------------|------------------|
| `build_stream_config.yml` | `src/build_stream/input/build_stream_config.yml` | `/opt/omnia/input/project_default/build_stream/build_stream_config.yml` |

### 1.1  BuildStream Manager (BSM) Settings

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `enable_build_stream` | bool | **Mandatory** | `false` | Master switch — when `false` the entire domain is skipped. |
| `build_stream_host` | string (hostname, IPv4 or IPv6) | **Mandatory** | `""` | Host of the BSM API: a hostname, IPv4 address or unbracketed IPv6 address assigned on the OIM (admin or public). A hostname must resolve on the OIM to OIM addresses. The API listens on every address it names plus the OIM IPv6 (`SYSTEM_ADMIN_NIC_IPV6`) when declared. Replaces `build_stream_host_ip`, which is removed: a file that still sets it fails validation (ER-BSM-006 FR-7.1, FR-7.2). |
| `build_stream_port` | int (1-65535) | **Mandatory** | `8010` | TCP port the BSM FastAPI server listens on. |

### 1.2  GitLab Settings

| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| `gitlab_mode` | enum | **Mandatory** | `""` (must be set) | `hosted` (Omnia deploys GitLab CE and a runner on `gitlab_host`) \| `external` (Omnia configures a customer-managed GitLab CE/EE 17.x-19.x; no install, no runner deployment). Existing deployments must add `gitlab_mode: "hosted"`. |
| `gitlab_host` | string (hostname or IPv4) | **Mandatory** when `hosted` | `""` | Hostname or IPv4 address of the target host where GitLab CE will be deployed. Must be reachable from OIM. **An IPv6 literal is rejected**: GitLab Omnibus requires `external_url` to bracket it and then writes that bracketed value into `gitlab.yml` unquoted, where YAML reads it as a list and `gitlab-ctl reconfigure` aborts. Use a hostname whose AAAA record points at the host; GitLab still serves IPv6 (nginx listens on `[::]`) and the certificate still carries the host's IPv6 address. Ignored (warning) when `external`. |
| `gitlab_external_url` | string (HTTPS URL) | **Mandatory** when `external` | `""` | Base URL of the customer-managed GitLab, e.g. `https://gitlab.example.com`. |
| `gitlab_project_namespace` | string | **Mandatory** when `external` | `""` | Group path for the project, e.g. `infra/omnia-builds`. The token user needs Owner or Maintainer on it. |
| `gitlab_ca_cert_path` | string (path) | Optional | `""` | PEM CA bundle for Omnia's own HTTPS calls to the external GitLab (root-owned, mode 0644 or stricter). Empty uses the system trust store. Configure the same CA on your runner yourself. |
| `gitlab_project_name` | string | Optional | `"omnia-catalog"` | GitLab project name Omnia creates/manages. |
| `gitlab_project_visibility` | enum | Optional | `"private"` | `private` \| `internal` \| `public`. |
| `gitlab_default_branch` | string | Optional | `"main"` | Default branch for repo and API ops. |
| `gitlab_https_port` | int (1-65535) | Optional | `443` | HTTPS port exposed via GitLab NGINX. Must not conflict with other services. |
| `gitlab_host_key_fingerprint` | string (`SHA256:` + 43 base64 characters) | Optional | `""` | Hosted mode. Pins the GitLab host SSH key; a host whose key does not match is refused. When empty, the key is trusted on first contact and its fingerprint is printed as a warning. |
| `gitlab_min_storage_gb` | int | Optional | `20` | Minimum free disk (GB) validated before install. |
| `gitlab_min_memory_gb` | int | Optional | `4` | Minimum RAM (GB). Increase for production. |
| `gitlab_min_cpu_cores` | int | Optional | `2` | Minimum CPU cores. |
| `gitlab_puma_workers` | int | Optional | `2` | Puma web worker count (1-2 per core). |
| `gitlab_sidekiq_concurrency` | int | Optional | `10` | Sidekiq background job concurrency. |
| `gitlab_project_ci_timeout` | int (>= 600) | Optional | `9000` | Maximum runtime (seconds) for a GitLab CI/CD pipeline job before timeout. Default is 2.5 hours; increase for long-running image builds. |

### 1.3  Pipeline Log Observability (ER-BSM-003)

Pipeline execution logs are served by the BSM API endpoint
`GET /api/v1/jobs/{job_id}/logs` and previewed in the GitLab CI job console.
Logs exist **only for stages that run an Ansible playbook**; other stages
(e.g. create-job, parse-catalog, upload) have no execution log.

The operator-tunable parameters live in **Section 5** of
`build_stream_config.yml` (`$OMNIA_DATA_PATH/build_stream/input/<project>/`).
All are optional and are read when the `omnia_build_stream` container starts
(re-run the build_stream playbook after a change; it also refreshes the GitLab CI/CD variable).
They are validated by `validate_build_stream_config` (JSON schema + L2) and
again at load time; an invalid value is rejected as a whole and the
`build_stream.ini` / built-in defaults stay in effect.

| Parameter (`build_stream_config.yml`) | Type | Required | Default | Description |
|---|---|---|---|---|
| `log_tail_lines_default` | int (1..`log_tail_lines_max`) | Optional | `50` | Lines returned per stage when `tail_lines` is omitted. |
| `log_tail_lines_max` | int (1..10000) | Optional | `10000` | Upper bound accepted for the `tail_lines` query parameter. |
| `max_log_response_bytes` | int (1024..52428800) | Optional | `10485760` | Maximum log bytes returned per stage (`full=true` or tail); 10 MiB. |
| `log_ci_preview_lines` | int (1..`log_tail_lines_max`) | Optional | `50` | Execution-log lines previewed in the GitLab CI job console. Pushed to the GitLab project as CI/CD variable `BSM_LOG_TAIL_LINES` on each build_stream run. |
| `log_query_rate_limit` | int (>=1) | Optional | `60` | Per-OAuth-client log-query requests allowed per minute (429 when exceeded). |
| `log_query_max_concurrent` | int (>=1) | Optional | `5` | Log-query requests served concurrently across all clients (503 + `Retry-After`). |

Precedence: `build_stream_config.yml` > `[log_query]` in
`build_stream.ini` (advanced; also holds `log_root`, the container path of the
published per-job logs, default `${OMNIA_DATA_PATH}/build_stream/log`) >
built-in defaults.

The rate and concurrency limits are kept in the memory of the API container's single
uvicorn process: they are per process and reset when the container restarts. If more
worker processes were ever started, each worker would apply them separately.

**CI/CD variable** — managed by Omnia, not hand-edited. The GitLab CI pipelines
(`build`, `cadence`, `deploy`) preview the last N execution-log lines in the job
console on completion (playbook stages only):

| CI/CD variable | Source | Default | Description |
|---|---|---|---|
| `BSM_LOG_TAIL_LINES` | `log_ci_preview_lines` in `build_stream_config.yml` | `50` | Lines previewed in the job console (`after_script`). Set on the GitLab project by `set_pipeline_variables`; a per-pipeline-run variable of the same name still overrides it. |

---

## 2  Credentials

Credentials are retrieved via the shared `credential_utility` with the
following tags:

| Tag | Type | Credentials | Notes |
|-----|------|-------------|-------|
| `gitlab` | mandatory + optional | `gitlab_root_password`; `docker_username`, `docker_password` | Root password is mandatory. Docker creds are optional (for pulling images from private registries). |
| `build_stream` | mandatory + conditional | `gitlab_root_password`, `gitlab_ssh_password` (`hosted`); `gitlab_api_token` (`external`); `build_stream_auth_*`, `postgres_user`, `postgres_password` | The GitLab credentials depend on `gitlab_mode`. `gitlab_api_token` is a personal access token with the `api` and `write_repository` scopes. BSM auth and Postgres creds are conditional on `enable_build_stream`. |

Credential source files:

| File | Scope | Format |
|------|-------|--------|
| `build_stream/build_stream_credentials.yml` | BuildStream domain | Ansible Vault encrypted — postgres creds + GitLab root password + BSM OAuth auth |

---

## 3  Upstream Domain Dependencies

| Upstream domain | Artifact consumed | Required? | Notes |
|----------------|-------------------|-----------|-------|
| *(none)* | — | — | BuildStream has **no upstream domain pre-checks**. It can run independently. |

---

## 4  Infrastructure Prerequisites

| Prerequisite | Validated by |
|-------------|-------------|
| `external` mode: GitLab URL reachable over HTTPS, version 17.x-19.x, token scopes and namespace role | `external_gitlab/validate_external.yml` (`validate_external_gitlab` module) |
| `external` mode: at least one online runner available for the project (operator-provided) | `external_gitlab/verify_runner.yml` |
| Target `gitlab_host` is reachable from OIM (`hosted`) | `hosted_gitlab/prereq_checks.yml` |
| `gitlab_host` meets min CPU / RAM / disk | `hosted_gitlab/check_oim_prerequisites.yml` |
| SSH access to `gitlab_host` via `provision_password` | credential_utility + `add_host` |
| PostgreSQL available for BSM state | `prepare_build_stream.yml` |

---

## 5  File Origins (Migration Map)

| New (domain-local) | Old (pre-3.0 location) | Action |
|--------------------|----------------------|--------|
| `input/build_stream_config.yml` | `input/build_stream_config.yml` + `input/gitlab_config.yml` | **Merged** — both files consolidated into one. |
| `roles/hosted_gitlab/` | `playbooks/gitlab/roles/hosted_gitlab/` | **Copied** |
| `roles/cleanup_gitlab/` | `playbooks/gitlab/roles/cleanup_gitlab/` | **Copied** |
| `roles/gitlab_passwordless_ssh/` | `playbooks/gitlab/roles/gitlab_passwordless_ssh/` | **Copied** |
| `containers/omnia_build_stream/` | `containers/omnia_build_stream/` | **Copied** |
