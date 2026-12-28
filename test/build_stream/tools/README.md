# Build Stream internal tools

## prepare_external_gitlab_rhel.sh (ER-BSM-005 FR-6)

**Internal lab tooling.** Prepares (`install`) or audits (`check`) a dedicated
RHEL 10 lab GitLab 19.x host for Build Stream engineering and test, including
the GitLab group, the automation account and its access token. No Omnia
playbook, role or CI job calls it, it is not shipped with the product and it is
not a supported customer installation path. Run it as root on the lab GitLab
host; configure it only through the `GITLAB_PREP_*` environment variables
documented in the script header. It never takes passwords or tokens as input.

The group, the non-admin automation account (Owner of the group) and its
personal access token `omnia-build-stream` (exactly `api` and
`write_repository`, with an expiry) are created through `gitlab-rails runner`
on the host, so no administrator password or token is needed. A new token
value is written only to `GITLAB_PREP_TOKEN_FILE` (default
`/root/omnia-gitlab-api-token`, root:0600) and never printed. Enter it at the
hidden `gitlab_api_token` prompt of the Build Stream credential step on the
OIM, then delete the file. Reruns keep the existing active token, because
GitLab cannot show its value again; `GITLAB_PREP_ROTATE_TOKEN=1` issues a new
one and revokes the previous one.

```bash
sudo GITLAB_PREP_ACTION=install GITLAB_PREP_VERSION=19.6.1 \
     GITLAB_PREP_URL=https://gitlab.lab.example GITLAB_PREP_SOURCE_CIDR=10.20.0.0/16 \
     GITLAB_PREP_TLS_MODE=lab ./prepare_external_gitlab_rhel.sh
sudo GITLAB_PREP_ACTION=check ... ./prepare_external_gitlab_rhel.sh   # changes nothing
```

### Prerequisite matrix

Each check or setting of the script and the customer GitLab host prerequisite
it represents. "As is" means the customer must meet it exactly; "Equivalent"
means the customer may meet it differently.

| Script check / setting | Customer prerequisite | Customer may differ |
|---|---|---|
| RHEL 10.x only | GitLab on a supported operating system | Equivalent (any OS GitLab supports) |
| 4 CPU, 8 GiB, 20 GiB under `/var` | GitLab sizing for the expected load | Equivalent |
| SELinux enforcing | Host hardening per site policy | Equivalent |
| Clock synchronized | Synchronized clocks on GitLab and OIM (token expiry, TLS validity) | As is |
| Pinned `gitlab-ce`/`gitlab-ee` 19.x from the GPG-verified repository | GitLab CE/EE 19.x for `gitlab_runner_mode: oim`; 17.x-19.x for `external` | As is (version range) |
| HTTPS only, TLS 1.2+, approved ciphers, HSTS; TLS 1.0 refused | HTTPS endpoint with TLS 1.2 or later | As is |
| Provided certificate, or lab CA (RSA 4096) + server certificate (RSA 3072, SHA-256, SAN) | A server certificate whose CA is given to Omnia as `gitlab_ca_cert_path` | As is (trusted CA) |
| Root-owned, non-symlink certificate inputs; keys root-only | Keys protected by the customer | Equivalent |
| HTTPS allowed from one source network only | OIM can reach GitLab over HTTPS | Equivalent (any firewall) |
| Health check over verified TLS | `gitlab_external_url` reachable from the OIM with verified TLS | As is |
| Private top-level group; non-admin automation account with the Owner role on it | Automation account and namespace with Maintainer or Owner role and project creation | Equivalent (Maintainer with project creation is enough) |
| PAT `omnia-build-stream` with exactly `api` and `write_repository`, 1-365 day expiry, written root:0600 and never printed | `gitlab_api_token` in the Build Stream credential vault | As is (scopes and expiry) |
| Handoff: `external` Runner mode | An online project Runner with the configured tags that reaches BSM | As is |
| Handoff: `oim` Runner mode | Egress from the OIM to the Alpine package repository of the job image | As is |

Update this matrix in the same change whenever a check is added, removed or
altered.
