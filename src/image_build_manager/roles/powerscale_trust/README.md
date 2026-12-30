# powerscale_trust

Verifies the PowerScale S3 HTTPS endpoint before any S3 credential is used and
makes the OIM, the image build and the orchestrator trust the PowerScale CA.
PowerScale has its own PKI: Omnia trusts the CA the operator supplies and never
signs a PowerScale certificate.

## Structure

- `tasks/main.yml` verifies and installs the CA for provider `powerscale`, and
  removes it for any other provider.
- `vars/main.yml` holds the paths, the verification timeout and the removal message.

## Requirements

- `s3_configurations` loaded on `localhost` (by `validate_build_runtime`).
- For provider `powerscale`: an `https://` endpoint and a CA file on the OIM that
  is owned by root and not writable by group or others.
- Network access from the OIM to the PowerScale endpoint.

## Inputs

| Variable | Description |
|---|---|
| `s3_configurations.provider` | `powerscale` runs the verification; any other value removes the PowerScale trust. |
| `s3_configurations.endpoint_url` | PowerScale S3 endpoint, `https://<host>[:<port>]`. |
| `s3_configurations.ca_cert_path` | Absolute path on the OIM of the PEM file with the issuing CA certificates (CA only; iPXE trusts CAs only). |
| `powerscale_verify_timeout` | Connection timeout in seconds (default 15). |

## Behavior

With provider `powerscale`, the role:

1. Runs the `powerscale_trust` module: CA-only bundle, chain, dates and host or IP
   SAN over TLS 1.2 or newer, then again restricted to TLS 1.2 and the cipher suites,
   key types and signatures iPXE supports. It fails closed and never sends credentials.
2. Writes the verified bundle to `<pki>/external/powerscale/ca.crt` (the Omnia-managed
   copy that is baked into images and embedded in iPXE) and the state to
   `<pki>/external/powerscale/trust.json` (endpoint, bundle SHA-256, fingerprints).
3. Installs the bundle as the OS trust anchor
   `/etc/pki/ca-trust/source/anchors/omnia-powerscale-ca.crt` and runs
   `update-ca-trust extract` only when the anchor changed.
4. Publishes the facts `powerscale_boot_ca_file`, `powerscale_boot_ca_sha256` and
   `powerscale_boot_ca_fingerprints`.

With any other provider, the role removes the anchor, the managed copy and the state
file, rebuilds the OS trust bundle if an anchor existed, and clears the three facts,
so a CA that is no longer the boot store CA is not kept in the OIM, the images or iPXE.

## Dependencies

No dependency is declared in `meta/main.yml`.

## Example Playbook

```yaml
- name: Verify PowerScale and trust its CA
  hosts: localhost
  connection: local
  gather_facts: false
  roles:
    - role: powerscale_trust
```
