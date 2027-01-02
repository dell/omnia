# oim_gitlab_runner

## Description

Deploys and reconciles the Omnia-managed GitLab Runner on the OIM for an
external GitLab when `gitlab_runner_mode: oim` (ER-BSM-005). It is included by
the `external_gitlab` role inside its block/rescue and is never run directly.

The Runner is one locked, protected (`ref_protected`), project-scoped Runner
registered with exactly the canonical `gitlab_runner_tags` and
`run_untagged: false` for a non-empty policy. It runs as a rootless Podman
Quadlet service of the dedicated non-login account `omnia-gl-runner`; the
rootful Podman socket is never mounted.

## Runtime isolation (ER-BSM-005 NFR-3, RTI-1 to RTI-11)

| Control | Implementation |
|---|---|
| RTI-1 | Account `omnia-gl-runner` (shell `/sbin/nologin`, locked password, no sudo, subordinate IDs, lingering). The manager mounts only `/run/user/<uid>/podman/podman.sock`. |
| RTI-2 | Own units in `/etc/containers/systemd/users/<uid>/` (root-owned); the hosted Runner template is unchanged. |
| RTI-3 | Jobs: `privileged = false`, `cap_drop = ["ALL"]`, `no-new-privileges`, default seccomp. `oim_runner_job_cap_add` is empty; any entry needs a security-review record. |
| RTI-4 | Jobs: `volumes = []`, `devices = []`, cache disabled. Manager: `ReadOnly=true`, tmpfs only, configuration directory writable. |
| RTI-5 | `allowed_images` = the pinned job image, `pull_policy` and `allowed_pull_policies` = `never`, `services_limit = 0`; images pinned by version and digest. |
| RTI-6 | Jobs join only `omnia_oim_runner_net`. |
| RTI-7 | SELinux stays enforcing. Exception: `SecurityLabelDisable=true` on the manager container only (`oim_runner_manager_label_disable`), needed to reach its own rootless socket. |
| RTI-8 | Protected Runner; setup fails when the default-branch protection allows less than Maintainer. |
| RTI-9 | Manager `--cpus/--memory/--pids-limit`; jobs `cpus`, `memory`, account `pids_limit`, `concurrent = 1`; `Restart=on-failure` with a start limit; cgroup delegation drop-in. |
| RTI-10 | nftables table `inet omnia_oim_runner`: new traffic of the account UID to OIM-local addresses is rejected except the BSM HTTPS port and DNS; replies of established connections are always accepted. Loaded by `omnia-oim-runner-egress.service`, which the account's user manager requires. |
| RTI-11 | Setup never changes the CI/CD job token scope; it warns when inbound access is not limited. |

The Runner configuration (holding the authentication token) lives in
`/var/lib/omnia-gitlab-runner/config/config.toml` (account-owned, 0700/0600),
never under `OMNIA_DATA_PATH`.

## Lifecycle

0. Namespace address plan: `oim_runner_netns_address`, `oim_runner_netns_prefix` and
   `oim_runner_netns_gateway` must be a private range that overlaps no OIM interface
   network and holds neither the GitLab nor the BSM address; setup stops before any
   change otherwise (override the three variables with extra vars to move the range).
1. Account, egress rule, pinned images (account storage, connected OIM only).
2. Runner record: created, or reused/reconciled when the setup journal proves
   ownership; a same-named Runner without journal proof stops setup.
3. Runtime: configuration, containers.conf, Quadlet units, start or restart.
4. Readiness: online within 60 seconds, attributes verified, protected branch
   checked, BSM reached over verified HTTPS from the Runner network.

## Requirements

- RHEL 10.x OIM with Podman 5, systemd user managers and nftables.
- GitLab CE/EE 19.x; PAT with `api` and `write_repository`.
- Ansible >= 2.14.

## License

Apache-2.0
