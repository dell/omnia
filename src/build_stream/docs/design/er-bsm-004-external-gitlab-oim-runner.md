# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-AUTH-001.4, CG-AUTH-001.1, CG-AUTH-001.7, CG-AUTH-001.10, CG-SECRETS-001.5, CG-SECRETS-001.6, CG-CERT-001.1, CG-CERT-001.2, CG-INPUT-001.2, CG-CONFIG-001.5, CG-CONFIG-001.2, CG-DOCKER-001.4, CG-DOCKER-001.2, CG-DOCKER-001.3, CG-INFRA-001.1
# ****

# ER-BSM-004: External GitLab with OIM-Managed Runner

## 1. Decision

This topology is **not a third GitLab deployment mode**. GitLab server ownership and Runner ownership are independent concerns.

- `gitlab_mode` continues to describe the GitLab server lifecycle: `hosted` or `external`.
- `gitlab_runner_mode` describes Runner placement and lifecycle: `gitlab_host`, `external`, or `oim`.
- The new topology is named **External GitLab with OIM-managed Runner**.
- The short topology identifier is `external/oim`.

A third value such as `hybrid` is rejected because it does not say which component is hybrid, produces ambiguous cleanup ownership, and creates an expanding mode matrix when additional Runner placements are introduced.

## 2. Existing topologies

| GitLab mode | Runner mode | GitLab owner | Runner owner | Supported before this ER |
|---|---|---|---|---|
| `hosted` | `gitlab_host` | Omnia | Omnia | Yes |
| `external` | `external` | External administrator | External administrator | Yes |
| `external` | `oim` | External administrator | Omnia | New POC |

`hosted/oim` is reserved for future evaluation. The POC rejects it rather than silently moving the existing hosted Runner.

## 3. Problem statement

Customers may require their central GitLab service to remain under a separate GitLab administration team while preventing shared or externally operated Runners from reaching the BSM management plane. BuildStream therefore needs a Runner that:

1. Runs on the OIM under Omnia lifecycle control.
2. Polls the externally managed GitLab over HTTPS.
3. Executes the existing BuildStream CI templates without changing pipeline semantics.
4. Reaches the BSM API locally or through the OIM network.
5. Can be cleaned up without modifying the external GitLab installation or any administrator-provided Runner.

## 4. Goals

- Preserve the existing `hosted` and `external` meanings.
- Add an orthogonal, backwards-compatible Runner configuration.
- Create a project-scoped Runner through the GitLab API.
- Deploy the Runner as a rootful Podman Quadlet container on OIM.
- Use the Podman Unix socket; never expose a Docker-compatible daemon over TCP.
- Validate GitLab TLS and copy only the configured CA certificate into Runner trust.
- Keep the one-time Runner authentication token in Ansible no-log data and a root-only transient file under `/run` during registration.
- Journal Runner ownership before deployment so compensation and cleanup are deterministic.
- Reconcile an existing OIM-managed Runner without creating duplicates.
- Preserve all external-administrator resources.

## 5. Non-goals for the initial POC

- Autoscaling or multiple OIM Runners.
- Kubernetes executor support.
- Running untrusted third-party projects on the OIM Runner.
- Deploying or upgrading the external GitLab server.
- Supporting `hosted/oim`.
- Migrating an existing external administrator Runner to OIM automatically.
- High availability for the Runner.

## 6. Configuration contract

```yaml
gitlab_mode: "external"
gitlab_runner_mode: "oim"
gitlab_external_url: "https://gitlab.example.com"
gitlab_project_namespace: "infra"
gitlab_ca_cert_path: "/etc/pki/ca-trust/source/anchors/gitlab-ca.pem"
```

Compatibility defaults:

| `gitlab_mode` | Missing `gitlab_runner_mode` resolves to |
|---|---|
| `hosted` | `gitlab_host` |
| `external` | `external` |

Validation rules:

- `hosted` permits only `gitlab_host` during the POC.
- `external` permits `external` and `oim`.
- Unknown values fail before infrastructure changes.
- External GitLab always requires HTTPS.
- A configured CA path must identify a root-owned, non-writable PEM certificate bundle with no private key.

## 7. Functional requirements

### FR-1: topology resolution

BuildStream shall resolve GitLab server mode and Runner mode independently and expose both in validation and status output.

### FR-2: external project setup

External project creation, adoption, access token creation, trigger creation, variable reconciliation, and repository synchronization shall remain unchanged.

### FR-3: Runner creation

For `external/oim`, Omnia shall create a project Runner using the authenticated GitLab API. The Runner shall be project scoped, locked to the project, accept untagged jobs, and have a unique Omnia description.

### FR-4: token handling

The Runner authentication token returned once by GitLab shall:

- Never be written to the setup journal.
- Never be logged.
- Never be placed in a command-line argument.
- Be staged only in a root-owned `0600` file on `/run` and mounted read-only for registration.
- Be removed in an unconditional cleanup step after registration.
- Not appear in the Podman container environment configuration.
- Persist only in the Runner-owned `config.toml` after registration.

### FR-5: OIM deployment

Omnia shall deploy the Runner on OIM using pinned Runner, helper, and default job images. The service shall be managed by systemd through Quadlet and restart across reboots.

### FR-6: executor isolation

The Runner shall use a dedicated Podman network and the local Unix socket. It shall not run privileged, add dangerous capabilities, disable TLS validation, or use an insecure registry.

### FR-7: TLS trust

The GitLab certificate chain and hostname shall be verified. If `gitlab_ca_cert_path` is configured, Omnia shall copy only that CA bundle into the Runner certificate directory. System trust shall be used when no custom CA is configured.

### FR-8: idempotency

A rerun shall not create a second Runner when the matching project Runner and local Runner configuration both exist. A mismatch between local and remote state shall fail closed with recovery guidance.

### FR-9: verification

Setup shall wait until the exact OIM-managed Runner is online. The existing external mode shall continue to accept any online project-available Runner.

### FR-10: compensation

If the setup run creates a Runner and later fails, compensation shall delete only that GitLab Runner and stop/remove only the local OIM Runner resources created by Omnia.

### FR-11: cleanup

External cleanup shall distinguish:

- `user_provided`: never delete the Runner or local resources.
- `created` with placement `oim`: delete the exact Runner API record and OIM Runner service/configuration.

External cleanup shall never uninstall or reconfigure the external GitLab server.

### FR-12: compatibility

An existing external configuration without `gitlab_runner_mode` shall retain the current operator-provided Runner behavior.

## 8. Network flows

| Source | Destination | Purpose |
|---|---|---|
| OIM Ansible | External GitLab HTTPS | Project and Runner API management |
| OIM Runner container | External GitLab HTTPS | Job polling and trace upload |
| Runner helper/job containers | External GitLab HTTPS | Clone and artifact transfer |
| Runner job containers | OIM BSM HTTPS | BuildStream API calls |
| External GitLab | OIM Runner | No inbound connection required; Runner polls GitLab |

The external administrator must allow OIM-originated HTTPS. OIM firewalls must allow job-container traffic to BSM without opening administrative ports broadly.

## 9. Ownership model

| Resource | Owner in `external/oim` |
|---|---|
| GitLab installation, database, backups, upgrades | External administrator |
| GitLab group | External administrator |
| Omnia project and project CI resources | Journal-defined Omnia ownership |
| Project Runner API record | Omnia |
| OIM Runner container, Quadlet, config and network | Omnia |
| Podman service and OIM operating system | OIM administrator |
| BSM API and logs | Omnia |

## 10. Bottlenecks and risks

### 10.1 OIM trust boundary

A container executor with access to the Podman socket has daemon-equivalent control over the OIM container runtime. Even without privileged jobs, the Runner service is highly trusted. The POC must be restricted to the Omnia project; production should evaluate a dedicated Runner host as the stronger isolation model.

### 10.2 CPU, memory and disk contention

Image builds and helper operations can compete with BSM, PostgreSQL, and playbook watcher workloads. The POC uses one Runner and conservative concurrency. Production requires capacity measurements and resource controls.

### 10.3 One-time token recovery

GitLab returns the Runner authentication token once. If the API record exists but local `config.toml` is lost, Omnia cannot recover the token. The POC fails closed and requires controlled deletion/recreation of that Runner.

### 10.4 CA distribution

Three clients need trust: OIM Ansible, Runner, and job/helper containers. Host-level curl success does not prove job-container trust. Acceptance tests must run from the Runner network.

### 10.5 API compatibility

Runner creation uses GitLab's `/user/runners` API and must be tested across the supported GitLab 17–19 range. Version checks exist, but request/response compatibility remains an integration-test requirement.

### 10.6 Protected variables and branches

Protected BSM credentials are not available to unprotected refs. Pipeline policy must align Runner protection, default-branch protection, and variable protection.

### 10.7 Cleanup ordering

The Runner API token and project may disappear before local cleanup. Local cleanup must rely on the ownership journal and tolerate a 404 from GitLab while still removing owned OIM resources.

### 10.8 Single Runner availability

The POC has a single point of failure. GitLab remains available while pipelines stay pending if OIM or the Runner is unavailable.

## 11. Acceptance criteria

- AC-1: Existing `hosted` configuration deploys as before when the new key is absent.
- AC-2: Existing `external` configuration verifies an administrator-provided Runner as before when the new key is absent.
- AC-3: Invalid GitLab/Runner mode combinations fail schema or prerequisite validation.
- AC-4: `external/oim` creates exactly one project Runner and journals its numeric ID without its token.
- AC-5: Runner registration does not include a token in command arguments or logs.
- AC-6: The OIM Quadlet service becomes active and the exact Runner becomes online.
- AC-7: Rerunning setup creates no duplicate Runner.
- AC-8: A job container validates GitLab TLS and reaches BSM over verified HTTPS.
- AC-9: Build, deploy, cleanup and log-preview pipelines execute without template changes.
- AC-10: External cleanup removes only the journal-owned OIM Runner and Omnia project resources.
- AC-11: Administrator-provided Runners remain untouched.
- AC-12: Changed unit tests, all unit tests, and pylint pass without regressions.

## 12. POC sequence

1. Add and validate `gitlab_runner_mode`.
2. Branch external setup after project creation.
3. Create or reconcile the project Runner through GitLab API.
4. Deploy the existing hardened Runner pattern locally on OIM.
5. Verify exact Runner identity and online state.
6. Extend journal compensation and cleanup ownership.
7. Add static/unit coverage for mode compatibility, secrets, TLS, orchestration and cleanup.
8. Validate manually against GitLab EE on the POC host.

## 13. Production follow-ups

- Evaluate a dedicated Omnia Runner node instead of OIM placement.
- Add resource limits and configurable Runner concurrency.
- Add automated Runner token rotation/recreation.
- Add supported-version GitLab integration tests.
- Add metrics and alerts for Runner offline duration and pending jobs.
- Add backup/restore tests for local Runner configuration.
