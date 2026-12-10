# hosted_gitlab

## Description

Deploys GitLab CE Omnibus with TLS, CI/CD pipelines, runner, and project configuration

## Requirements

- Ansible >= 2.14
- Python >= 3.9

## Role Variables

See `vars/main.yml` for available variables.

## Dependencies

None.

## GitLab runner root exception

The hosted runner uses the Docker executor through the rootful Podman socket at
`/run/podman/podman.sock`. The upstream runner image defaults to UID 0, and the
socket is owned by root. The socket cannot be mounted read-only because runner
jobs must create, start, and remove containers. Running this container as a
non-root UID would therefore prevent the executor from accessing the socket.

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
