# external_gitlab

## Description

Configures BuildStream CI/CD against a customer-managed (external) GitLab
instance (`gitlab_mode: external`, ER-BSM-003). The role runs on the OIM
(`localhost`) and talks to the GitLab REST API. It does not install GitLab.
With `gitlab_runner_mode: external` (default) the operator provides an online
runner for the project; with `oim` the `oim_gitlab_runner` role deploys one
rootless, protected project runner on the OIM (ER-BSM-005).

## What it does

1. Validates the custom CA bundle (if any), connectivity (3 attempts, 5s/15s/45s),
   GitLab version (17.x-19.x), PAT scopes (`api`, `write_repository`) and the
   token user's Owner/Maintainer role on the namespace.
2. Creates the project with the `managed-by:omnia-buildstream` marker, or adopts a
   marked project. A same-named project without the marker fails closed.
3. Resolves the runner mode and the strict tag policy (`gitlab_runner_tags`),
   renders the tags into the `default` block of every managed CI document and
   validates coverage before any change (ER-BSM-005).
4. Protects the default branch, refuses an `oim` to `external` switch while an
   owned OIM runner exists, deploys the OIM runner in `oim` mode, and verifies
   that an online project runner carries every configured tag (bounded, fail
   closed). It then creates the `omnia-ci` project access token and the
   pipeline trigger and sets the CI/CD variables.
   `oim_gitlab_runner/tasks/remove.yml` removes the OIM runtime local first (service,
   units, storage, account, egress rule); compensation and `cleanup_gitlab` then
   delete the owned runner record.
5. Pushes the rendered CI templates, `omnia.env`, input files and sample catalogs.
6. Records every resource ID (never secret values) in
   `<OMNIA_DATA_PATH>/build_stream/output/<project>/external_gitlab_journal.json`
   (root:0600, atomic writes). On failure, resources created in the run are rolled
   back in reverse order; adopted projects are never deleted.

## Inputs

`build_stream_config.yml`: `gitlab_mode`, `gitlab_external_url`,
`gitlab_project_namespace`, `gitlab_ca_cert_path`, `gitlab_project_name`,
`gitlab_project_visibility`, `gitlab_default_branch`, `gitlab_project_ci_timeout`,
`gitlab_runner_mode`, `gitlab_runner_tags`.
`build_stream_credentials.yml` (Vault): `gitlab_api_token`.

## Requirements

- Ansible >= 2.14, Python >= 3.9
- GitLab CE/EE 17.x-19.x reachable over HTTPS from the OIM (19.x for `gitlab_runner_mode: oim`)

## Dependencies

`oim_gitlab_runner` (only in `oim` mode). Shared CI templates are read from the
`hosted_gitlab` role files and rendered into a private temporary directory.

## License

Apache-2.0
