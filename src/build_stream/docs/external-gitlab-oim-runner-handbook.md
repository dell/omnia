# ****
# Secure code generated utilizing Code Guardian.
# Applicable rules used: CG-SECRETS-001.5, CG-SECRETS-001.4, CG-CERT-001.1,
# CG-CERT-001.5, CG-CICD-001.2, CG-CICD-001.6, CG-PATH-001.1,
# CG-PATH-001.2, CG-PATH-001.4
# ****

# External GitLab with OIM-Managed Runner Handbook

## 1. Purpose

This handbook prepares a bare-metal remote GitLab CE or EE host for the BuildStream topology. EE is used in the primary POC example.

```text
External administrator domain                Omnia/OIM domain
┌──────────────────────────────┐             ┌──────────────────────────────┐
│ Remote GitLab CE/EE          │ HTTPS poll  │ Persistent Runner container  │
│ - Server and TLS endpoint    │<────────────│ - Podman Quadlet             │
│ - Group/namespace            │             │ - Docker executor            │
│ - BuildStream project        │             │ - Ephemeral job containers   │
│ - CI variables and files     │             │ - BSM API                    │
└──────────────────────────────┘             └──────────────────────────────┘
```

The remote administrator owns the GitLab installation, operating system, TLS private key, backup, monitoring and upgrades. Omnia owns the BuildStream project resources and, when configured, the OIM Runner.

## 2. Inputs and ownership

### Remote administrator supplies

- Dedicated RHEL 10 bare-metal or virtual host.
- Stable DNS name or static IP.
- GitLab CE or EE package repository connectivity or an approved internal mirror.
- Explicit GitLab package edition and version supported by Omnia; EE is recommended for this POC.
- Server certificate, full chain, private key and public CA bundle.
- Restricted network CIDR permitted to access GitLab HTTPS.
- GitLab namespace/group for the BuildStream project.
- Dedicated automation user and expiring personal access token.
- Backup, restore, monitoring, upgrade and incident-response ownership.

### Omnia supplies

- BuildStream project creation/adoption.
- CI/CD variables.
- Pipeline, child-pipeline and input files.
- Project access token and trigger.
- Project-scoped Runner API record.
- Runner container, configuration, network and systemd Quadlet on OIM.
- Ownership journal and narrowly scoped cleanup.

### Never transfer

- GitLab TLS private key to OIM.
- BSM TLS private key to GitLab.
- GitLab PAT through email, chat, command arguments or ordinary YAML.
- Runner authentication token manually; Omnia obtains it once through the API.

## 3. Remote GitLab host prerequisites

### 3.1 Supported platform

POC baseline:

| Requirement | Minimum |
|---|---|
| Operating system | RHEL 10, x86_64 or aarch64 supported by the selected package |
| CPU | 4 cores |
| Memory | 8 GiB |
| Free space under `/var` | 20 GiB; size for repositories/artifacts in production |
| SELinux | Enforcing |
| Time | NTP synchronized |
| Service manager | systemd |
| Firewall | firewalld with source-restricted HTTPS |

Production sizing must account for repository growth, artifacts, package registry use, backups, Sidekiq, PostgreSQL and concurrent users.

### 3.2 Network prerequisites

Required outbound from the GitLab host:

- Approved RHEL repositories.
- Selected GitLab CE/EE RPM repository or approved internal mirror.
- DNS and NTP.
- SMTP only when notifications are required.

Required inbound:

| Port | Source | Purpose |
|---:|---|---|
| 443/TCP | OIM, administrators and approved users | GitLab HTTPS/API, Runner polling and clone |
| 22/TCP | Management network only | Host administration and optional Git-over-SSH |

No inbound connection from GitLab to the Runner or BSM is required. The Runner polls GitLab. Do not expose BSM, PostgreSQL, the Podman socket or Runner management ports on the GitLab host.

### 3.3 Naming and TLS prerequisites

Choose the final URL before installation, for example:

```text
https://gitlab.example.com
```

The server certificate must:

- Match the exact URL hostname in Subject Alternative Name.
- Chain to the supplied public CA bundle.
- Be valid for server authentication.
- Have at least 30 days remaining for the POC script; production renewal must start earlier.
- Use a private key readable only by root.
- Support TLS 1.2 and TLS 1.3.

If an IP URL is used, the certificate needs an IP SAN. DNS is preferred for production because it decouples service identity from host replacement.

Prepare root-owned files on the GitLab host, for example:

```text
/root/gitlab-certs/gitlab.example.com.fullchain.pem  0644 or stricter
/root/gitlab-certs/gitlab.example.com.key            0600
/root/gitlab-certs/omnia-root-ca.pem                  0644 or stricter
```

The script accepts certificate files only below `/root/gitlab-certs`, `/etc/pki`, or `/etc/gitlab`, resolves canonical paths, rejects symlinks and rejects CA/certificate files containing private keys.

### 3.4 Package prerequisites

Select `GITLAB_EDITION=ee` or `ce` and pin an edition-matching explicit version. EE is the primary POC choice, but external mode supports administrator-managed CE or EE. Do not install an unbounded latest package. The script declares the selected RPM repository directly with:

- Repository TLS verification.
- RPM GPG verification.
- Repository metadata GPG verification.
- Official GitLab signing keys.

For disconnected sites, mirror and sign the repository under the organization's software-supply-chain process, then adapt the repository URL without disabling verification.

### 3.5 Administrative prerequisites

The remote administrator must be able to:

- Run the prerequisite script as root.
- Retrieve the one-time initial root password locally.
- Immediately replace that password.
- Create a dedicated namespace and automation user.
- Create an expiring PAT with `api` and `write_repository` scopes.
- Grant the automation user Maintainer or Owner access required for project, token, trigger, variables and Runner APIs.
- Approve project visibility and protected-branch policy.

## 4. Automated prerequisite script

Script location:

```text
src/build_stream/scripts/prepare_external_gitlab_rhel.sh
```

The script has two modes:

- `check`: non-mutating host and installation audit.
- `install`: install prerequisites, configure the verified RPM repository, install the pinned GitLab CE/EE package, install or generate certificates, configure HTTPS/HSTS, restrict the firewall, reconfigure GitLab and run checks.

TLS modes:

- `provided`: required for production; validates administrator-supplied server certificate, key and CA bundle.
- `generate-poc`: explicitly creates a private POC CA and SAN-correct server certificate under `/etc/gitlab/poc-ca`. The generated CA is for this isolated POC only and must not be promoted to production.

It deliberately does not:

- Silently generate certificates in the default `provided` mode.
- Accept passwords or tokens.
- Create the namespace or PAT.
- Disable TLS verification.
- Open HTTPS to `0.0.0.0/0`.
- Configure backups or organization-specific monitoring automatically.

### 4.1 Copy and inspect

Copy the repository script to the remote GitLab host through the approved administration channel. Review it before execution and compare it with the version-controlled source.

```bash
chmod 0755 prepare_external_gitlab_rhel.sh
./prepare_external_gitlab_rhel.sh --help
```

### 4.2 Select edition, version and TLS mode

For the quickest isolated POC with GitLab EE and a generated private POC CA:

```bash
export GITLAB_PREREQ_ACTION=install
export GITLAB_EDITION=ee
export GITLAB_EXTERNAL_URL=https://gitlab.example.com
export GITLAB_PACKAGE_VERSION=18.6.2-ee.0
export GITLAB_TLS_MODE=generate-poc
export GITLAB_HTTPS_ALLOWED_CIDR=100.10.0.0/23
# POC exception only when SELinux/firewall hardening is intentionally deferred:
export GITLAB_POC_RELAX_HOST_CONTROLS=true
```

For GitLab CE, use an approved CE package and matching suffix:

```bash
export GITLAB_EDITION=ce
export GITLAB_PACKAGE_VERSION=18.6.2-ce.0
```

For production PKI, replace `generate-poc` with:

```bash
export GITLAB_TLS_MODE=provided
export GITLAB_TLS_CERT_FILE=/root/gitlab-certs/gitlab.example.com.fullchain.pem
export GITLAB_TLS_KEY_FILE=/root/gitlab-certs/gitlab.example.com.key
export GITLAB_TLS_CA_FILE=/root/gitlab-certs/omnia-root-ca.pem
```

Confirm the selected package exists and is approved before running the script. The sample versions are illustrative, not instructions to install an unavailable or unapproved release.

### 4.3 Run installation

For generated POC TLS:

```bash
sudo --preserve-env=GITLAB_PREREQ_ACTION,GITLAB_EDITION,GITLAB_EXTERNAL_URL,\
GITLAB_PACKAGE_VERSION,GITLAB_TLS_MODE,GITLAB_HTTPS_ALLOWED_CIDR,\
GITLAB_POC_RELAX_HOST_CONTROLS \
  ./prepare_external_gitlab_rhel.sh
```

For provided PKI, also preserve the three `GITLAB_TLS_*_FILE` variables.

Expected final output includes:

```text
Remote GitLab EE prerequisite validation passed.
TLS mode: generate-poc
CA bundle to copy to OIM: /etc/gitlab/poc-ca/omnia-poc-ca.crt
```

### 4.4 Copy the generated POC CA to OIM

From an approved administration workstation, copy only the public CA certificate:

```bash
scp root@gitlab.example.com:/etc/gitlab/poc-ca/omnia-poc-ca.crt \
  root@100.10.0.28:/opt/omnia/build_stream/ssl/external_gitlab_ca.pem
```

Verify on OIM:

```bash
chown root:root /opt/omnia/build_stream/ssl/external_gitlab_ca.pem
chmod 0644 /opt/omnia/build_stream/ssl/external_gitlab_ca.pem
openssl x509 -in /opt/omnia/build_stream/ssl/external_gitlab_ca.pem -noout -subject -issuer -dates
```

Never copy `/etc/gitlab/poc-ca/omnia-poc-ca.key` or the GitLab server key.

### 4.5 Run non-mutating audit

Keep the same environment and run:

```bash
export GITLAB_PREREQ_ACTION=check
sudo --preserve-env=GITLAB_PREREQ_ACTION,GITLAB_EDITION,GITLAB_EXTERNAL_URL,\
GITLAB_PACKAGE_VERSION,GITLAB_TLS_MODE,GITLAB_HTTPS_ALLOWED_CIDR,\
GITLAB_POC_RELAX_HOST_CONTROLS \
  ./prepare_external_gitlab_rhel.sh
```

For provided PKI, preserve the certificate-file variables as well. The audit validates OS/resources, SELinux, NTP, certificate chain, SAN, expiry, key match, service status, pinned package version, verified health endpoint, HSTS and rejection of TLS 1.0.

## 5. Manual GitLab administrator handoff

### 5.1 Initial login

On the GitLab host, retrieve the temporary root password locally:

```bash
sudo cat /etc/gitlab/initial_root_password
```

Sign in over the verified HTTPS URL, immediately replace the temporary password and follow organizational MFA policy. Do not copy the password into the Omnia repository.

### 5.2 Create the namespace

Create or select a group such as:

```text
omnia
```

Record:

- Full namespace path.
- Group owner.
- Visibility.
- Retention and protected-branch policy.

Do not manually create the `omnia-catalog` project unless policy requires adoption. Omnia can create it and record ownership. If manually created, it must meet the external-mode adoption contract.

### 5.3 Create automation identity

Create a dedicated non-human user, for example:

```text
omnia-buildstream-automation
```

Grant only the namespace role required by the external GitLab APIs. Avoid continued root-token use.

### 5.4 Create the PAT

Create a personal access token with:

- Explicit owner.
- Explicit expiry and rotation date.
- `api` scope.
- `write_repository` scope.
- No unrelated scopes.

Transfer it through the approved secret channel and enter it only through the encrypted BuildStream credential utility as `gitlab_api_token`.

### 5.5 Transfer the CA bundle

Copy only the public CA bundle to OIM, for example:

```text
/opt/omnia/build_stream/ssl/external_gitlab_ca.pem
```

Required OIM ownership and mode:

```text
root:root 0644 or stricter
```

Do not transfer the GitLab private key.

## 6. OIM configuration

Set:

```yaml
enable_build_stream: true
build_stream_host_ip: "100.10.0.28"
build_stream_port: 8010

gitlab_mode: "external"
gitlab_runner_mode: "oim"
gitlab_external_url: "https://gitlab.example.com"
gitlab_project_namespace: "omnia"
gitlab_ca_cert_path: "/opt/omnia/build_stream/ssl/external_gitlab_ca.pem"
gitlab_project_name: "omnia-catalog"
gitlab_project_visibility: "private"
gitlab_default_branch: "main"
```

Use the encrypted credential utility to populate:

```text
gitlab_api_token
build_stream_auth_username
build_stream_auth_password
```

The Runner token, project access token, trigger token and BSM OAuth client credentials are generated during controlled workflows; they are not ordinary config inputs.

### 6.1 Locate and edit the active project input

From the Omnia repository on OIM:

```bash
cd /root/Documents/omnia/src/build_stream
```

The source-tree default is:

```text
input/build_stream_config.yml
```

A deployed project normally uses the project-specific input path reported by the BuildStream setup play. Confirm that path before editing; do not edit a stale source copy while running against a different project directory.

Validate the CA before invoking Omnia:

```bash
openssl verify -CAfile /opt/omnia/build_stream/ssl/external_gitlab_ca.pem \
  /opt/omnia/build_stream/ssl/external_gitlab_ca.pem
curl --fail --show-error --cacert /opt/omnia/build_stream/ssl/external_gitlab_ca.pem \
  https://gitlab.example.com/-/health
```

### 6.2 Collect encrypted credentials

Run:

```bash
cd /root/Documents/omnia/src/build_stream
ansible-playbook playbooks/build_stream.yml --tags credentials
```

At the prompts, provide the BSM authentication username/password and `gitlab_api_token`. The PAT must never be placed directly in a command, handbook, ordinary YAML or terminal transcript.

Confirm only that the encrypted files exist and have restrictive permissions; do not decrypt or print them for evidence:

```bash
stat -c '%U:%G %a %n' input/build_stream_credentials.yml input/.build_stream_credentials_key
```

If the setup play reports a different project input directory, run `stat` against that directory instead.

### 6.3 Validate without deployment

```bash
ansible-playbook playbooks/build_stream.yml --tags validate
```

Stop on any certificate, PAT scope, namespace-role, URL, mode-combination or schema error. Validation must not create a project or Runner.

### 6.4 Prepare BSM services

```bash
ansible-playbook playbooks/build_stream.yml --tags prepare
```

Verify:

```bash
systemctl is-active playbook-watcher.service
podman ps --format '{{.Names}} {{.Status}}' | grep -E 'omnia_build_stream|omnia_postgres'
curl --fail --show-error --cacert /opt/omnia/build_stream/ssl/bs_cert.pem \
  https://100.10.0.28:8010/health
```

Use the actual health path reported by the deployed BSM version if it differs. Never replace `--cacert` with `--insecure`.

### 6.5 Configure the external project and OIM Runner

```bash
ansible-playbook playbooks/build_stream.yml --tags execute
```

The execute phase must finish with the external GitLab summary showing the project path, project ID, `Omnia OIM Runner` ID, CA path and journal path.

## 7. What Omnia configures after prerequisites pass

The external GitLab role:

1. Validates HTTPS, CA, GitLab version, PAT scopes/expiry and namespace role.
2. Creates or safely adopts the BuildStream project.
3. Invokes the dedicated OIM Runner role.
4. Creates a project-scoped, locked Runner through the GitLab API.
5. Registers and starts the persistent Runner container on OIM.
6. Creates the project access token and pipeline trigger.
7. Reconciles BSM URL, public BSM certificate and protected credentials as CI variables.
8. Pushes CI templates, child pipelines, catalogs and domain input files.
9. Protects the default branch and verifies the Runner is online.
10. Persists a secret-free ownership journal for cleanup and compensation.

It does not install, upgrade, reconfigure or clean up the external GitLab server.

## 8. Certificate placement

```text
Remote GitLab host
├── /etc/gitlab/ssl/<host>.crt       server certificate/full chain
├── /etc/gitlab/ssl/<host>.key       GitLab private key, never leaves host
└── /etc/gitlab/trusted-certs/omnia-external-gitlab-ca.crt

OIM
├── external_gitlab_ca.pem           verifies GitLab
├── /srv/gitlab-runner/config/certs/<host>.crt
├── bs_cert.pem                      public BSM certificate
└── bs_key.pem                       BSM private key, never leaves OIM

GitLab project variable
└── BSM_API_CERT                     public bs_cert.pem content

Ephemeral CI job container
└── /tmp/bsm_api_ca.crt              verifies BSM API
```

## 9. Step-by-step POC validation

### Gate 1: remote host

Run the script in `check` mode. Verify:

```bash
sudo gitlab-ctl status
sudo firewall-cmd --list-all
sudo openssl x509 -in /etc/gitlab/ssl/gitlab.example.com.crt -noout -subject -issuer -dates -ext subjectAltName
```

Expected:

- All GitLab services healthy.
- HTTPS limited to the approved CIDR.
- SAN matches the configured URL.
- Certificate chain and expiry pass.

### Gate 2: OIM trust

```bash
curl --fail --show-error --cacert /opt/omnia/build_stream/ssl/external_gitlab_ca.pem \
  https://gitlab.example.com/-/health
```

Expected:

```text
GitLab OK
```

Do not use `-k` or `--insecure`.

### Gate 3: Omnia input validation and deployment

Run these commands one at a time from `src/build_stream`:

```bash
ansible-playbook playbooks/build_stream.yml --tags credentials
ansible-playbook playbooks/build_stream.yml --tags validate
ansible-playbook playbooks/build_stream.yml --tags prepare
ansible-playbook playbooks/build_stream.yml --tags execute
```

Expected:

- `gitlab_mode=external` accepted.
- `gitlab_runner_mode=oim` accepted.
- PAT, CA and namespace checks pass.
- BSM and PostgreSQL become healthy during `prepare`.
- Project and OIM Runner are configured during `execute`.

### Gate 4: project contents and CI variables

In GitLab, open `omnia/omnia-catalog` and verify these repository entries:

```text
.gitlab-ci.yml
.gitlab-ci-build.yml
.gitlab-ci-cadence.yml
.gitlab-ci-deploy.yml
.gitlab-ci-deploy-child-template.yml
.gitlab-ci-cleanup.yml
.gitlab-ci-cleanup-child-template.yml
catalog_rhel.json
cadence_catalog_rhel.json
omnia.env
input/repo_manager/
input/image_build_manager/
input/orchestrator/
```

Under **Settings > CI/CD > Variables**, verify the keys without revealing values:

```text
GITLAB_API_TOKEN
BSM_API_URL
BSM_API_USERNAME
BSM_API_PASSWORD
BSM_API_CERT
BSM_LOG_TAIL_LINES
```

After the first successful BSM client registration, also expect:

```text
BSM_CLIENT_ID
BSM_CLIENT_SECRET
```

Verify the default branch is protected and the project description contains the Omnia ownership marker.

### Gate 5: prove that the Runner is on OIM

On the remote GitLab host, demonstrate that no local Runner was installed by this topology:

```bash
rpm -q gitlab-runner || true
systemctl status gitlab-runner.service || true
podman ps --filter name=gitlab-runner
```

On OIM, capture:

```bash
hostnamectl --static
systemctl is-enabled gitlab-runner.service
systemctl is-active gitlab-runner.service
systemctl show gitlab-runner.service -p FragmentPath -p MainPID -p ActiveEnterTimestamp
podman ps --filter name=gitlab-runner --format '{{.ID}} {{.Names}} {{.Image}} {{.Status}}'
podman inspect gitlab-runner --format '{{.Name}} {{.State.Status}} {{.ImageName}}'
podman exec gitlab-runner gitlab-runner verify
stat -c '%U:%G %a %n' /srv/gitlab-runner/config /srv/gitlab-runner/config/config.toml
```

Expected:

```text
gitlab-runner.service: enabled and active on OIM
persistent container: gitlab-runner, running on OIM
root:root 700 /srv/gitlab-runner/config
root:root 600 /srv/gitlab-runner/config/config.toml
```

In GitLab, open **Settings > CI/CD > Runners** and record:

- Description: `Omnia OIM Runner`.
- Scope: project.
- Status: online.
- Runner ID and system ID.

The combination of GitLab's online Runner identity, OIM service/container evidence, and the absence of a Runner service on the GitLab host establishes placement.

### Gate 6: run a working Build pipeline

Before starting, validate `catalog_rhel.json` and the referenced input files for the intended small POC build. A successful pipeline can perform real image/repository work; use only a catalog approved for the POC environment.

In GitLab:

1. Open **Build > Pipelines**.
2. Select **New pipeline**.
3. Select branch `main`.
4. Add variable `PIPELINE_TYPE` with value `build`.
5. Select **Run pipeline**.

At the same time on OIM, observe ephemeral job/helper containers:

```bash
watch -n 1 "podman ps --format '{{.ID}} {{.Names}} {{.Image}} {{.Status}}'"
```

In another OIM terminal, correlate Runner activity:

```bash
journalctl -u gitlab-runner.service --since '10 minutes ago' -f
```

The job trace in GitLab must identify the Runner used. Match its Runner ID/system ID to the project Runner recorded in Gate 5. During execution, Podman container names created by the Runner should appear on OIM; after the job, ephemeral containers should disappear while the persistent `gitlab-runner` container remains.

A working Build pipeline demonstrates:

1. GitLab schedules the job to `Omnia OIM Runner`.
2. Runner helper clones the repository over certificate-verified GitLab HTTPS.
3. The job validates `BSM_API_CERT` and reaches BSM over HTTPS.
4. BSM OAuth client registration or token exchange succeeds.
5. BSM job creation succeeds.
6. Input upload and parse-catalog succeed.
7. Repository configuration and requested image-build stages run.
8. Status polling reaches a terminal success state.
9. Redacted BSM log preview appears without credentials.

Capture as evidence:

- GitLab pipeline URL and pipeline ID.
- GitLab job page showing Runner ID/system ID.
- OIM hostname and persistent Runner container inspection.
- OIM observation of ephemeral job containers.
- BSM job ID shown in the pipeline.
- Final pipeline and BSM status.
- TLS validation success with no `x509`, unknown-authority or insecure workaround.

Do not capture CI variable values, PATs, Runner tokens, BSM credentials or `config.toml` content.

### Gate 7: idempotency

Rerun setup from OIM:

```bash
cd /root/Documents/omnia/src/build_stream
ansible-playbook playbooks/build_stream.yml --tags execute
```

Expected:

- No second project.
- No second Runner.
- Existing Runner configuration retained and reconciled.
- CI files and variables reconciled according to ownership rules.

### Gate 8: cleanup ownership

Cleanup is destructive. Only after preserving evidence and confirming the POC may be removed, run:

```bash
cd /root/Documents/omnia/src/build_stream
ansible-playbook playbooks/build_stream.yml --tags cleanup_external_gitlab
```

Then verify:

- Journal-owned OIM Runner is removed.
- Omnia-owned project resources are removed according to the journal.
- Administrator-provided group and unrelated projects remain.
- GitLab CE/EE package, configuration, users and backups remain untouched.

## 10. Production conversion checklist

Before production approval, complete:

- Dedicated Runner-host risk decision; OIM placement grants the Runner access to the local Podman socket.
- Capacity and cgroup/resource limits.
- GitLab backups and tested restore.
- Off-host backup protection and retention.
- Monitoring for GitLab health, certificate expiry, Runner offline state, disk and pending jobs.
- PAT and Runner-token rotation procedures.
- Upgrade compatibility matrix and rollback plan.
- HA requirements for GitLab and Runner.
- Protected branch, protected Runner and protected variable alignment.
- Firewall review with exact source networks.
- Organization-approved CA renewal automation.
- Audit evidence for project ownership and cleanup boundaries.

## 11. Troubleshooting boundaries

| Symptom | Owner | First check |
|---|---|---|
| GitLab service unhealthy | GitLab administrator | `gitlab-ctl status` |
| Certificate hostname/chain failure | GitLab/PKI administrator | SAN, chain and OIM CA file |
| API 401/403 | GitLab administrator | PAT expiry, scopes and namespace role |
| Runner offline | Omnia/OIM administrator | `gitlab-runner.service`, route and CA |
| Job pending | Both | Runner scope, protection and untagged-job setting |
| BSM TLS failure | Omnia/OIM administrator | `BSM_API_CERT`, BSM SAN and URL |
| Project collision | Both | Ownership marker and namespace policy |

Never solve TLS failures by disabling verification. Never delete a remote project, Runner or local configuration without confirming journal ownership.
