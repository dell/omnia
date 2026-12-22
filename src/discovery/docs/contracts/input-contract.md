# Discovery — Input Contract

> **Last Updated**: Sep 16, 2026 | **Domain**: `discovery`

This document defines all input files consumed by the `discovery` domain.

`DISCOVERY_DATA_PATH` defaults to `$OMNIA_DATA_PATH/discovery` when the
component override is unset or empty.

---

## 1. discovery_config.yml

**Purpose**: Selects the console (Dell OME or Dell OpenManage Rack Scale (OMRS)) and configures the
connection used for server discovery.

**Location**: `$DISCOVERY_DATA_PATH/input/<project_name>/discovery_config.yml`

**Owner**: User (manually created)

### Key Fields

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `discovery_mechanism` | string | No | `ome` | Console to query: `ome` (Dell OpenManage Enterprise) or `omrs` (Dell OpenManage Rack Scale (OMRS)) |
| `ome_ip` | string | When `discovery_mechanism` is `ome` | — | IP address of the Dell OME appliance |
| `ome_ca_cert_path` | string (absolute path) | When `discovery_mechanism` is `ome` | — | PEM file with either a trusted CA certificate or the pinned OME server (leaf) certificate; the kind is detected automatically; see section 5 |
| `omrs_ip` | string | When `discovery_mechanism` is `omrs` | — | IP address of the Dell OpenManage Rack Scale (OMRS) appliance |

Each mechanism selects the IP key, the credential keys, and the REST API prefix
the console serves:

| `discovery_mechanism` | IP key | Credential keys | REST API prefix |
|-----------------------|--------|-----------------|-----------------|
| `ome` | `ome_ip` | `ome_username`, `ome_password` | `/api` |
| `omrs` | `omrs_ip` | `omrs_username`, `omrs_password` | `/api/v1` |

### Validation Rules

- File must exist and be valid YAML
- `discovery_mechanism` is optional and defaults to `ome`; any other value than
  `ome` or `omrs` is rejected
- The IP key of the selected mechanism must be a valid, non-loopback IPv4
  address. The IP of the other mechanism may be empty and is ignored.
- `-e discovery_mechanism=<value>` overrides the file for one run and is
  validated the same way
- `precheck` verifies TCP connectivity from the OIM host to the selected
  console IP on port 443. It does not authenticate, validate the TLS
  certificate, or call the OME or OMRS API.
- The execute flow repeats the same connectivity check before calling the
  console API and collecting inventory.
- The mechanism must match the console at the IP; a mismatch fails
  authentication with an error naming the mechanism, REST API URL, and HTTP
  status.

---

## 2. network_spec.yml

**Purpose**: Defines network topology for IP derivation in PXE mapping.

**Location**: `$DISCOVERY_DATA_PATH/input/<project_name>/network_spec.yml`

**Owner**: User (manually created)

### Key Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `Networks[].admin_network.subnet` | string | Yes | Admin network prefix used for ADMIN_IP derivation (e.g., `172.16.107.0`) |
| `Networks[].ib_network.ipv4_subnet` | string | No | InfiniBand IPv4 subnet for IB_IPV4 derivation (new format) |
| `Networks[].ib_network.ipv6_subnet` | string | No | InfiniBand IPv6 subnet for IB_IPV6 derivation (e.g., `fd00:1b::`) |
| `Networks[].ib_network.subnet` | string | No | InfiniBand subnet for IB IP derivation (legacy format, fallback) |

### Validation Rules

- The validate flow performs L1 JSON schema validation using the same
  `network_spec.json` schema as Orchestrator.
- File must exist and be valid YAML with a `Networks` array.
- At least one `admin_network` entry is required with `subnet` and `netmask_bits`.
- Discovery consumes `admin_network.subnet`, `ib_network.ipv4_subnet`
  (or legacy `ib_network.subnet`), and `ib_network.ipv6_subnet` for IP
  derivation; the mapping generator derives output addresses from the
  subnet prefix and the last two BMC-IP octets.

---

## 3. discovery_credentials.yml

**Purpose**: Stores the OME and OMRS credentials (vault-encrypted). Only the
credentials of the selected `discovery_mechanism` are required, requested, and
used.

**Location**: `$DISCOVERY_DATA_PATH/input/<project_name>/discovery_credentials.yml`

**Owner**: `discovery_credentials` role (auto-created, user-prompted)

### Key Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `ome_username` | string | When `discovery_mechanism` is `ome` | OME login username |
| `ome_password` | string | When `discovery_mechanism` is `ome` | OME login password |
| `omrs_username` | string | When `discovery_mechanism` is `omrs` | OMRS login username |
| `omrs_password` | string | When `discovery_mechanism` is `omrs` | OMRS login password |

### Vault Key

- **Key file**: `$DISCOVERY_DATA_PATH/input/<project_name>/.discovery_credentials_key`
- Auto-generated if missing from 32 random bytes, Base64-encoded by OpenSSL

### Validation Rules

- File is created by `discovery_credentials` role if missing
- Must be vault-encrypted after credential prompting
- The username and password of the selected mechanism must be non-empty
- The `credentials` tag prompts only for the missing pair of the selected
  mechanism and keeps any stored pair of the other one

---

## 4. Runtime Controls

| Variable | Source | Type | Required | Description |
|----------|--------|------|----------|-------------|
| `OMNIA_PROJECT_NAME` | Environment | string | No | Project name (default: `project_default`) |
| `cleanup_credentials` | CLI extra variable | bool | No | Remove credentials during `cleanup` (default: `true`) |
| `cleanup_logs` | CLI extra variable | bool | No | Remove current-project runtime logs and Discovery Ansible execution logs during `cleanup` (default: `true`) |

### Usage

```bash
cd src/discovery/playbooks
ansible-playbook discovery.yml
OMNIA_PROJECT_NAME=my_project ansible-playbook discovery.yml
ansible-playbook discovery.yml --tags cleanup -e cleanup_credentials=false
ansible-playbook discovery.yml --tags cleanup -e cleanup_logs=false
ansible-playbook discovery.yml --tags cleanup_credentials
```

`cleanup_credentials=false` preserves only `discovery_credentials.yml` and
`.discovery_credentials_key`. Cleanup does not remove or create the current
project's Discovery output directory. When it exists, cleanup empties it and
leaves the directory in place. Cleanup resets the current project's runtime log
directory and removes `/var/log/omnia/discovery` by default;
`cleanup_logs=false` preserves both log locations. All other input files are
preserved.
The `cleanup_credentials` tag removes only the credential file and vault key.

---

## 5. OME certificate for TLS verification (`ome_ca_cert_path`)

**Purpose**: Trust input used to verify the HTTPS certificate of OME. Discovery always uses HTTPS and always verifies the
certificate; there is no option to disable it.

**Input**: `ome_ca_cert_path` in `discovery_config.yml`. Mandatory when
`discovery_mechanism` is `ome`; ignored for `omrs` and `magellan`.

**Value**: absolute path, on the OIM, of one PEM file holding either:

- a trusted CA certificate (`CA:TRUE`), for example `/root/pscerts/lab-ca.crt`.
  The console chain, validity dates and IP SAN are verified against it; or
- the OME server (leaf) certificate, for example `/root/pscerts/ome2-signed.crt`.
  The console must present exactly this certificate (pinning), and its validity,
  IP SAN and serverAuth usage are verified. The issuing CA is not needed.

The kind is detected automatically. A file that mixes CA and server
certificates, or holds several server certificates, is rejected. The console is
verified in a handshake before any credential is sent, and failures name the
reason (expired, not yet valid, IP SAN mismatch, wrong CA, wrong pinned leaf,
replaced certificate, handshake failure). Implementation:
`plugins/module_utils/tls_trust.py`.

### Validation Rules

- In a CA bundle, expired or not-yet-valid CA members are skipped (the run fails
  only when no valid CA remains). Limits: provide a root CA (an intermediate-only
  file is not accepted; pin the OME certificate instead), and a certificate
  without basicConstraints is treated as a server certificate.
- The file must be owned by root and must not be writable by group or others;
  a group- or world-writable trust file is rejected at run time. It is read once,
  so changing it during a run has no effect on that run.

- Required (non-empty string) for `ome`; ignored for `omrs` and `magellan`.
- Must be an absolute path to an existing, readable regular file containing a
  PEM `BEGIN CERTIFICATE` block. Input validation fails otherwise.
- The `ome_discovery` role re-checks the file before the inventory call.
- With a CA certificate, OME must present a chain that verifies against it, with
  `ome_ip` in its subjectAltName. With a pinned leaf, OME must present exactly that
  certificate. Otherwise the run fails with a TLS verification error naming OME
  and the reason, before any credential is sent.

---

## 6. Dependency Summary

| Input | Source | Provided By |
|-------|--------|-------------|
| `discovery_config.yml` | User-created | User |
| `network_spec.yml` | User-created | User |
| `discovery_credentials.yml` | Auto-created | `discovery_credentials` role |
| Certificate at `ome_ca_cert_path` | PEM file on the OIM (CA certificate or pinned OME leaf) | User |
