# External GitLab and Runner routing

Build Stream can use a customer-managed GitLab instance while jobs run either on a customer-provided Runner or on a rootless Runner managed by Omnia on the OIM. The customer installs and operates GitLab; Omnia does not install or validate the customer GitLab host.

## Choose the Runner placement

| `gitlab_runner_mode` | Placement | Ownership |
|---|---|---|
| omitted or `external` | Customer-provided Runner | The customer creates, secures and removes the Runner. Omnia only verifies it. |
| `oim` | OIM | Omnia creates one protected project Runner and its rootless runtime. Omnia removes only resources recorded in its ownership journal. |

Hosted GitLab continues to use `gitlab_host`; the external Runner modes do not alter its Runner.

Use `external` when an existing Runner can reach BSM over verified HTTPS. Use `oim` when jobs need OIM network adjacency. To move away from `oim`, run the OIM Runner cleanup first; setup refuses a direct mode switch while owned resources remain.

## Customer GitLab prerequisites

Provide all of the following before setup:

- GitLab CE or EE reachable from the OIM over HTTPS. `oim` mode requires GitLab 19.x; `external` supports GitLab 17.x through 19.x.
- TLS 1.2 or later and a server certificate whose subject alternative name matches `gitlab_external_url`.
- The issuing CA certificate when the server is not trusted by the OIM system trust store. Certificate verification cannot be disabled.
- A namespace and non-administrator automation account with Maintainer or Owner access and permission to create the project.
- A personal access token with `api` and `write_repository`, plus an expiry date. Missing scopes fail setup; additional scopes produce a warning.
- HTTPS restricted according to site policy so the OIM can reach GitLab.
- For `external`, an online project-available Runner carrying every configured tag and able to reach BSM.
- For `oim`, OIM egress to GitLab and the public registries for the pinned Runner, helper and default job images. Air-gapped acquisition of those images is not supported in this release.
- For jobs that install packages, egress from the OIM Runner network to the package repository used by the pinned job image.

Setup creates default-branch protection with Maintainer push and merge when protection is absent. It fails rather than weakening or silently changing an existing protection that permits a lower role.

## Configuration

Store the GitLab API token only through the Build Stream credential workflow. Do not place it in the configuration file.

An existing customer Runner remains the compatibility default:

```yaml
gitlab_mode: external
gitlab_external_url: https://gitlab.example.com
gitlab_project_namespace: omnia
gitlab_runner_mode: external
gitlab_runner_tags:
  - site-private
  - bsm-access
```

To deploy the Runner on OIM:

```yaml
gitlab_mode: external
gitlab_external_url: https://gitlab.example.com
gitlab_project_namespace: omnia
gitlab_runner_mode: oim
gitlab_runner_tags:
  - site-private
  - bsm-access
```

Use site-unique tags that customer cloud Runners do not carry. A Runner is eligible only when it contains every configured tag. Extra tags are allowed. Omitting `gitlab_runner_tags` preserves untagged compatibility, which does not provide strict hybrid-pool isolation.

## OIM Runner security model

The OIM Runner:

- is locked to the Build Stream project and accepts protected refs only;
- runs under a dedicated non-login service account with rootless Podman;
- does not mount the rootful Podman socket;
- uses digest-pinned Runner, helper and job images;
- launches unprivileged jobs with capabilities dropped, no-new-privileges, resource limits, no host mounts, no cache and no service containers;
- uses a dedicated network and a UID firewall rule that permits OIM-local access only to BSM HTTPS and DNS;
- keeps its authentication token in a local mode-0600 configuration, not under a potentially shared `OMNIA_DATA_PATH`.

Pipeline authors cannot request privileged execution, arbitrary images, services, host mounts or access to other OIM services through this Runner.

## Validation and evidence

After setup, verify only non-secret evidence:

1. The setup summary reports the resolved Runner mode and policy fingerprint.
2. The project has one online, locked and protected Runner carrying every configured tag.
3. Managed CI documents carry the same tags in their `default` block.
4. Parent and generated child-pipeline jobs report the expected non-secret Runner ID.
5. The job reaches `BSM_API_URL` over verified HTTPS.

Do not print the PAT, Runner authentication token, CI variables, Runner configuration or complete API responses when collecting evidence.

## Operations

### Change tags

Update the canonical list and rerun setup. Omnia validates every managed CI document and proves an eligible Runner before activating the replacement policy. If validation or readiness fails, new routing is not pushed.

### Rotate credentials

Create a replacement PAT with the required scopes, update it through the credential workflow, rerun setup, and revoke the old PAT after validation. If a Runner token may have been exposed, clean up the owned OIM Runner and rerun setup to create new authentication material.

### Upgrade

An ER-BSM-003 deployment with omitted tags and Runner mode remains in `external` mode and continues untagged operation. Configure strict tags explicitly before relying on hybrid-pool isolation. Confirm the GitLab version requirement before selecting `oim`.

### Cleanup and recovery

Run the dedicated OIM Runner cleanup when removing or switching from `oim`. Cleanup removes the local service, network, firewall and account state before deleting the journal-owned GitLab Runner. It preserves the project and unrelated customer Runners. If cleanup is interrupted, rerun it; do not manually delete the ownership journal first.

## Troubleshooting

| Symptom | Check |
|---|---|
| TLS or redirect failure | Verify the URL, certificate SAN, CA file and HTTPS path. Redirects are rejected. |
| PAT scope failure | Issue a token containing both `api` and `write_repository`. |
| Unsupported server | Use GitLab 19.x for `oim`, or select `external` on a supported 17.x-19.x server. |
| No eligible Runner | Confirm one online project Runner contains every configured tag. |
| OIM Runner offline | Check image egress, the rootless user service and GitLab HTTPS reachability without displaying its token. |
| BSM readiness failure | Verify the configured BSM address, certificate and HTTPS port from the dedicated Runner network. |
| Protected-branch failure | Remove weaker Developer permissions according to site policy; setup will not weaken existing protection. |
| Mode-switch refusal | Run OIM Runner cleanup, verify owned resources are absent, and rerun with `external`. |
| Interrupted setup | Rerun setup. Current-run compensation and journal ownership prevent deletion of unrelated resources. |
