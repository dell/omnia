# Discovery — `test_creds.yml` Reference

## Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `oim_password` | string | No | SSH password for remote target. Leave empty for key-based auth. |

## Domain credentials (`discovery_credentials.yml`)

The console or iDRAC credentials are not stored in `test_creds.yml`. They live
in the encrypted `discovery_credentials.yml` of the project on the OIM, and
`setup_env.sh` asks only for the fields of the selected mechanism
(`DISCOVERY_MECHANISM`, or `discovery_mechanism` in `test_config.yml`):

| Mechanism | Fields asked |
|-----------|--------------|
| `ome` (default) | `ome_username`, `ome_password` |
| `omrs` | `omrs_username`, `omrs_password` |
| `magellan` | `bmc_username`, `bmc_password` |

```bash
./setup_env.sh --set-domain-creds                         # OME
DISCOVERY_MECHANISM=omrs ./setup_env.sh --set-domain-creds  # OMRS
credential-json-provider | ./setup_env.sh --domain-creds-stdin
```

Secret values are never accepted as command-line flags. The other mechanism's
fields are left as they are.

## Auto-Encryption

On first test run, `test_creds.yml` is automatically encrypted with Ansible Vault.
The vault key is stored in `.test_creds.key` (gitignored).

## Setup

1. Fill in `oim_password` in `test_creds.yml` (if using password-based SSH)
2. Run any test — file will be encrypted automatically
3. To re-edit: `ansible-vault decrypt test_creds.yml --vault-password-file .test_creds.key`
