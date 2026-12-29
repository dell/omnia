# deploy_openchami

Installs or refreshes the OpenCHAMI 0.2.1 Fabrica deployment and starts the
`openchami.target` services on the OIM.

## What It Does

1. Detects an existing OpenCHAMI installation and validates its state.
2. Checks deployment prerequisites and required input files.
3. Installs OpenCHAMI when it is absent.
4. Renders site-specific network and service configuration.
5. Configures firewall, hosts, packages, HAProxy, TokenSmith, and certificates.
6. Starts and verifies the aggregate OpenCHAMI target.
7. Refreshes network configuration when an installation already exists.
8. Renews missing, mismatched, expired, or near-expiry HAProxy certificates
   and enables the packaged daily certificate-renewal timer.
9. Restarts Metadata Service, Boot Service, and HAProxy to renew the services'
   TokenSmith credentials during deployment and before provisioning.

Before the gateway starts it also stages the boot leaf, adds the HAProxy TLS 1.2 boot listener
(`:8082`) through a Quadlet drop-in, and trusts the cluster root CA on the OIM. The boot leaf is
issued by `cluster_leaf_certs` from the root created by `./omnia.sh --setup-pki`.

The deployment includes SMD and PostgreSQL, Boot Service, Metadata Service,
TokenSmith, local CA/ACME units, CoreSMD DHCP/DNS, and HAProxy.

Certificate renewal is internal and requires no project input. Omnia uses the
OpenCHAMI RPM's `openchami-cert-renewal.service`, verifies the deployed
certificate has more than 13 hours remaining, and enables
`openchami-cert-renewal.timer`. The timer uses the schedule supplied by the
OpenCHAMI package, so the packaged daily interval remains authoritative. The
24-hour server certificate is renewed by the packaged lifecycle.

## Requirements

- Supported EL-based OIM with root privileges, Podman, and systemd.
- Valid `network_spec.yml` and `orchestrator_config.yml`.
- Repository access to the OpenCHAMI package and required container images.
- OIM, project, data-path, hostname, domain, and network facts established by
  `orchestrator_setup`.

## Role Variables

`defaults/main.yml` holds the overridable switch `openchami_internal_tls_enabled`
(default `true`); see `vars/main.yml` for the rest. Key internal values
cover the OpenCHAMI shared/configuration paths, package version, service ports,
container images, certificate paths, and readiness retry settings.

### Internal service-to-service TLS

With `openchami_internal_tls_enabled: true` (set it to `false` in inventory,
group_vars, play vars or `-e` to roll back) the role:

- renders `SMD_JWKS_URL`, `SMD_AUTH_ISSUER`, `SMD_URL`, `HSM_URL`,
  `TOKENSMITH_ISSUER`, `TOKENSMITH_URL` and the boot/metadata-service URLs from
  `smd_url` / `tokensmith_url` / `tokensmith_issuer` (the HAProxy gateway,
  `https://<cluster fqdn>`); `tokensmith_oidc_provider` stays overridable;
- aliases HAProxy as the cluster FQDN on the `Internal=True` openchami-internal
  network and gives smd, tokensmith, boot-service and metadata-service
  `--hosts-file=image` plus a read-only `:z` mount of a private copy of the host CA
  bundle (`/etc/openchami/internal-ca/ca-bundle.pem`, never the system bundle);
- installs `/etc/profile.d/zz-omnia-openchami-issuer.sh`, a copy of the RPM
  `gen_access_token` that adds `--issuer`; the deploy fails if
  `/etc/profile.d/openchami.sh` no longer matches RPM 0.2.1
  (`openchami_helper_sha256`).

Changing the issuer invalidates tokens issued earlier; token consumers are
restarted in the same run.

## Dependencies

No role dependency is declared in `meta/main.yml`. The deployment playbook
configures S3 access and setup context before invoking the role.

## Example

```yaml
- hosts: oim
  become: true
  roles:
    - deploy_openchami
```

The normal invocation is `orchestrator.yml --tags prepare` or `--tags deploy`.

## License

Apache-2.0
