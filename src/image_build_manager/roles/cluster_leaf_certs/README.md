# cluster_leaf_certs

Issues the `minio` and `registry` server leaf certificates of this domain from
the Omnia cluster root CA. The role never creates a root CA: the root is created
by the main domain (`./omnia.sh -s` or `./omnia.sh --setup-pki`).

## What It Does

1. Fails with an action message when the root CA or its OIM trust anchor is missing
2. For each service, keeps or creates the leaf key and writes the certificate extensions
   (SAN: FQDN, short host, admin IP, `localhost`, `127.0.0.1`)
3. Reissues the leaf when it is missing, does not verify against the current root,
   does not match its key, its SANs changed, or it expires within 30 days
4. Writes `<name>.crt`, `<name>-fullchain.crt` (leaf + root) and `<name>.pem` under
   `$OMNIA_DATA_PATH/pki/<name>/`

## Requirements

- `openssl` and the root CA under `$OMNIA_DATA_PATH/pki/ca/`

## Role Variables

See `vars/main.yml`: `cluster_leaf_services` (leaves to issue),
`cluster_leaf_valid_days`, `cluster_leaf_renew_before_seconds`.

## Example Playbook

```yaml
- name: Issue MinIO and registry leaf certificates
  hosts: localhost
  connection: local
  gather_facts: true
  roles:
    - role: cluster_leaf_certs
```
