# hosted_gitlab

## Description

Deploys GitLab CE Omnibus with TLS, CI/CD pipelines, runner, and project configuration

## Requirements

- Ansible >= 2.14
- Python >= 3.9

## Role Variables

See `vars/main.yml` for available variables.

## TLS

The role generates a CA (`CA:TRUE, pathlen:0`) and a server certificate
(`CA:FALSE`, `serverAuth`, SAN for `gitlab_host`) under `gitlab_cert_dir`.
Every GitLab API call verifies the server against `gitlab_ca_cert_file`
(`validate_certs: true` with `ca_path`). The CA is also published to the OIM at
`gitlab_oim_ca_cert_path` for the playbook watcher and `pxe_buildstream_manager`.

On a re-run:

- A CA without `pathlen:0` and signing key usages (created by an earlier
  release), or one that expires within `gitlab_cert_renew_before_seconds`, is
  re-created with the same key. The runner, system-store and OIM copies are
  refreshed and the GitLab Runner is restarted. Re-import the CA anywhere you
  installed it by hand, such as a browser.
- A server certificate without `CA:FALSE`, `serverAuth`, or a SAN for
  `gitlab_host`, that does not chain to the CA, or that expires within the
  renewal window is re-issued, and GitLab NGINX is reloaded.

## Dependencies

None.

## GitLab runner root exception

The hosted runner uses the Docker executor through the rootful Podman socket at
`/run/podman/podman.sock`. The upstream runner image defaults to UID 0, and the
socket is owned by root. The socket cannot be mounted read-only because runner
jobs must create, start, and remove containers. Running this container as a
non-root UID would therefore prevent the executor from accessing the socket.

On SELinux-enforcing hosts, a confined `container_t` process is denied
`connectto` on the Podman API socket (`container_runtime_t`), and relabeling
the socket file cannot grant it. The runner container therefore sets
`SecurityLabelDisable=true`, and the socket is mounted without a relabel
suffix so the host runtime socket keeps its own label. Socket access already
makes the runner root-equivalent on the host, so SELinux confinement adds
little protection here. Job and helper containers created through the API
remain confined.

The runner daemon and the executor's job and helper containers (`network_mode`
in `config.toml`) are isolated on `gitlab_runner_net`. Managed executor settings
(`image`, `helper_image`, `pull_policy`, `network_mode`) are reconciled in an
existing `config.toml` on every run and the runner restarts when they change.
The helper image is pinned per architecture (`x86_64-<version>`, `arm64-<version>`).

The runner is isolated on `gitlab_runner_net`, runs with no additional Linux
capabilities, and has `NoNewPrivileges` enabled. Its image, helper image, and
default job image are digest-pinned. SELinux relabeling is applied to mounts
when SELinux is enabled. Security approval of this root exception is required
before release.

## Example Playbook

```yaml
- hosts: gitlab_host
  roles:
    - role: hosted_gitlab
```

## License

Apache-2.0

## Author Information

Dell Technologies
