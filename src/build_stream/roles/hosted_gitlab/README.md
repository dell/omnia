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
