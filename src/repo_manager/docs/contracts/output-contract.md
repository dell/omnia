# Repo Manager -- Output Contract

**Domain**: `repo_manager` | **Collection**: `omnia.repo_manager`

---

## 1. repo_status.yml

**Purpose**: Publishes synchronized Pulp repository URLs and certificate paths
to downstream Omnia components.

**Location**: `<REPO_MANAGER_DATA_PATH>/output/<project>/repo_status.yml`

**Producer**: `generate_local_repo_access` module (`status` tag).

**Consumers**: Image Build Manager and cluster provisioning workflows.

See the complete illustrative
[Repo Manager status sample](../../samples/repo_status.yml).

### Structure

```yaml
overall_status: "success"
cluster_os_type: "rhel"
repo_config: "partial"

execution_contexts:
  - context_id: "rhel_10.0"
    os_type: "rhel"
    os_version: "10.0"
    architectures: ["x86_64", "aarch64"]
  - context_id: "rhel_10.2"
    os_type: "rhel"
    os_version: "10.2"
    architectures: ["x86_64"]

overall_status_by_version:
  "10.0": "success"
  "10.2": "success"

repo_manager:
  port: 2225
  hostname: "omniacp.omnia.test"
  ipv6: "fd00::150"
  certificates:
    server_crt: "<REPO_MANAGER_DATA_PATH>/pulp_config/settings/certs/pulp_webserver.crt"
    certs_dir: "<REPO_MANAGER_DATA_PATH>/pulp_config/settings/certs"

repositories:
  "10.0":
    x86_64:
      baseos:
        url: "https://192.0.2.10:2225/pulp/content/.../baseos/"
      slurm_custom:
        url: "https://192.0.2.10:2225/pulp/content/.../slurm_custom/"
        priority: 100
    aarch64: {}
  "10.2":
    x86_64:
      baseos:
        url: "https://192.0.2.10:2225/pulp/content/.../baseos/"

registries:
  private_registry:
    base_url: "https://harbor.example.com"
    port: 443
    host: "harbor.example.com:443"
    tls:
      insecure: false

file_repos:
  "10.0":
    x86_64:
      tarball:
        helm-v3_20_1-amd64: "https://192.0.2.10:2225/pulp/content/.../rhel/10.0/tarball/helm-v3.20.1-amd64/"
      pip_module:
        cffi_1_17_1: "https://192.0.2.10:2225/pypi/.../rhel/10.0/pip_module/cffi==1.17.1/"
    aarch64: {}
  "10.2":
    x86_64:
      tarball:
        helm-v3_20_1-amd64: "https://192.0.2.10:2225/pulp/content/.../rhel/10.2/tarball/helm-v3.20.1-amd64/"
      pip_module:
        cffi_1_17_1: "https://192.0.2.10:2225/pypi/.../rhel/10.2/pip_module/cffi==1.17.1/"

base_urls:
  "10.0":
    x86_64:
      tarball: "https://192.0.2.10:2225/pulp/content/.../rhel/10.0/tarball/"
      pip_module: "https://192.0.2.10:2225/pypi/.../rhel/10.0/pip_module/"
    aarch64: {}
  "10.2":
    x86_64:
      tarball: "https://192.0.2.10:2225/pulp/content/.../rhel/10.2/tarball/"
      pip_module: "https://192.0.2.10:2225/pypi/.../rhel/10.2/pip_module/"
```

### Fields

| Field | Type | Description |
|-------|------|-------------|
| `overall_status` | string | Aggregate repository readiness across the selected catalog contexts |
| `cluster_os_type` | string | Catalog OS type, normally `rhel` |
| `execution_contexts` | list | Ordered catalog OS-version and architecture contexts |
| `overall_status_by_version` | object | Per-version state: `pending`, `success`, or `failed` |
| `repo_config` | string | Repository policy reported by the generator |
| `repo_manager.port` | integer | Pulp HTTPS host port |
| `repo_manager.hostname` | string | OIM hostname used as endpoint authority (empty when unavailable) |
| `repo_manager.ipv6` | string | OIM IPv6 address for dual-stack binding (empty when unavailable) |
| `repo_manager.certificates.server_crt` | string | Public Pulp server certificate path |
| `repo_manager.certificates.certs_dir` | string | Pulp public certificate directory |
| `repositories.<version>.<arch>.<repo>.url` | string | RPM distribution URL |
| `repositories.<version>.<arch>.<repo>.priority` | integer | Optional DNF priority copied from the repository input (1-100; lower values have higher precedence) |
| `registries.<name>.base_url` | string | Configured private-registry URL without credentials |
| `registries.<name>.port` | integer | Configured private-registry port |
| `registries.<name>.host` | string | Canonical OCI `host[:port]` authority |
| `registries.<name>.tls` | object | Non-secret TLS settings used by downstream consumers |
| `file_repos.<version>.<arch>.<type>.<artifact>` | string | Version-qualified File or Python distribution URL |
| `base_urls.<version>.<arch>.<type>` | string | Version-qualified type-level URL derived from a ready File or Python distribution |

The flat `*_base_url` and `offline_*_path` aliases are not published.
Consumers must select the required OS minor version, architecture and content
type from `base_urls`.

During a multi-version download, `overall_status` is `in_progress` while later
contexts remain pending. It becomes `success` only after every selected context
completes, or `failed` as soon as a context fails.

Repository URLs are generated from actual Pulp distributions. Empty architecture
maps are valid only when the catalog did not reference an RPM repository for
that architecture. If required repositories are missing, the affected version
and aggregate status are `failed`; verified URLs for other successful versions
remain available, while failed or pending version maps are empty. The generating
Ansible module returns the missing names to the calling playbook for its failure
report. If live Pulp inspection itself fails, all repository maps remain empty.
`file_repos` and `base_urls` use the same version-first organization
as `repositories`. A multi-version catalog therefore publishes every ready
File and Python artifact URL and type-level base URL under its exact OS minor
version and architecture. A content type without a ready distribution is
omitted; failed or pending version/architecture maps remain empty.
Registry authentication references, usernames, passwords and tokens are never
written to `repo_status.yml`.

### Generation Rules

| Rule | Behavior |
|------|----------|
| Pulp unavailable | Status generation fails |
| Distribution exists | URL is included |
| Catalog-required distribution is missing | Aggregate and affected-version status are `failed`; successful-version URLs remain available, failed-version maps are empty, and standalone status generation reports an error after writing diagnostic output |
| Repository has explicit `priority` | Priority is included; otherwise consumers retain their default of 99 |
| `additional_repos` | One aggregate priority is emitted; conflicting effective priorities fail validation |
| No distribution for an architecture/type | Corresponding map is empty |
| No ready distribution for a content type | Its `base_urls` entry is omitted rather than fabricated |
| Catalog selection changes | Sections for versions outside the active catalog are removed |
| Custom `OMNIA_DATA_PATH` | Certificate and output paths use the custom root |
| Selective cleanup completed | The stale file is removed; run `--tags status` to regenerate it |

`repo_status.yml` is not automatically regenerated during selective cleanup.
It is invalidated so downstream consumers cannot use URLs for deleted content.

---

## 2. Pulp Services and Content

Services created by the `prepare` tag:

| Output | Location or name | Description |
|--------|------------------|-------------|
| Systemd service | `pulp.service` | Enabled Pulp Podman Quadlet service |
| Quadlet | `/etc/containers/systemd/pulp.container` | Container definition |
| HTTPS endpoint | `https://<pulp_server_ip>:<pulp_server_port>` | API, content and OCI registry endpoint |
| CA certificate | `<REPO_MANAGER_DATA_PATH>/pulp_config/settings/certs/pulp_webserver.crt` | Client trust certificate |
| Pulp CLI launcher | `/usr/local/bin/pulp` | CLI configured for HTTPS access |
| Pulp CLI backend | `/usr/local/libexec/omnia-pulp-cli` | Entry point regenerated for the system runtime, or the venv selected by `OMNIA_VENV_PATH` |
| Host trust anchor | `/etc/pki/ca-trust/source/anchors/omnia-pulp.crt` | System CA trust |

Content stored in Pulp is the authoritative downloadable output. Local files
under `offline_repo` are staging content, not the downstream contract.

---

## 3. Download and Mirror State

**Location**: `<REPO_MANAGER_DATA_PATH>/log/<os>/<version>/`

| File | Purpose |
|------|---------|
| `<arch>/<group>/status.csv` | Exact package/artifact status for one catalog group |
| `<arch>/groups_status.csv` | Overall state for every resolved group |
| `<arch>/<group>_task_results.log` | Final worker results for a group |
| `mirror_status/global_package_index.json` | Catalog package identities and ownership |
| `mirror_status/pulp_mirror_index.json` | Mirrored, failed and pending package identities plus internal RPM repository recovery checkpoints |
| `standard.log` | Download execution and progress heartbeat |

The OS-level file `<REPO_MANAGER_DATA_PATH>/log/<os>/catalog_execution_summary.yml`
records the ordered contexts, completed results, remaining contexts and
aggregate run status. A failure stops later versions and is persisted before
the playbook returns the failure.

### status.csv Fields

| Field | Description |
|-------|-------------|
| `name` | Exact package, artifact or tagged image identity |
| `type` | Catalog package type |
| `repo_name` | RPM source repository when applicable |
| `status` | `Success` or failure state |
| `catalog_name` | Catalog identity when recorded |

Status and mirror files use atomic replacement. They are operational state used
for idempotent reruns; downstream components should consume `repo_status.yml`.
The internal mirror index records exact RPM repository states (`pending`,
`ready` or `failed`), the last confirmed repository-version HREF and effective
Pulp policy. These additive recovery fields do not change `status.csv`,
`groups_status.csv` or `repo_status.yml`.

### Standalone exact-reconciliation result

`playbooks/repo_operations/repo_sync.yml` writes
`<REPO_MANAGER_DATA_PATH>/output/<project>/repo_resync_status.yml` for its own
administrative result:

```yaml
repositories:
  x86_64_rhel_10.0_baseos:
    sync_status: success
    old_version: 42
    new_version: 43
    packages_added: 2
    packages_removed: 1
    stale_packages_remaining: 0
    publication_updated: true
    cleanup_status: success
overall_status: success
orphan_cleanup: success
```

The file is reset to `in_progress` at invocation start and atomically replaced
with the final result. It is not consumed by Image Build Manager and does not
replace `repo_status.yml`. Repository `version_href` and package `pending`
state are kept in the context-specific
`mirror_status/pulp_mirror_index.json`, not in this summary file.

---

## 4. Cleanup Results

Selective cleanup writes:

| File | Path |
|------|------|
| Detailed cleanup log | `<REPO_MANAGER_DATA_PATH>/log/<os>/<version>/cleanup/standard.log` |
| Result table | `<REPO_MANAGER_DATA_PATH>/log/<os>/<version>/cleanup/cleanup_status.csv` |

A target confined to one OS version uses that version directory. Cleanup that
spans versions, including shared containers or `all`, writes the aggregate log
and result table under `<REPO_MANAGER_DATA_PATH>/log/<os>/cleanup/`.

`cleanup_status.csv` contains one result per requested Pulp object with its type,
status and message. Successful cleanup also removes matching package rows from
download state, marks affected groups partial, and invalidates
`output/<project>/repo_status.yml`.

Full Pulp cleanup removes `<REPO_MANAGER_DATA_PATH>/log` by default. Set
`cleanup_logs=false` to preserve existing runtime logs.

---

## 5. Ansible Logs

| Invocation | Log path |
|------------|----------|
| Top-level `repo_manager.yml` | `/var/log/omnia/repo_manager/repo_manager.log` |
| Direct cleanup playbook from `playbooks/cleanup` | `/var/log/omnia/repo_manager/cleanup.log` |
| Direct deploy playbook from `playbooks/deploy` | `/var/log/omnia/repo_manager/deploy.log` |
| Direct repository operation | `/var/log/omnia/repo_manager/repo_operations.log` |

---

## 6. Consumption by Image Build Manager

Image Build Manager reads:

- `overall_status`
- `cluster_os_type`
- `repositories.<version>.<architecture>`
- Pulp certificate paths
- backward-compatible repository keys when required by older consumers

The consumer must trust the Pulp CA certificate and must reject a non-successful
`overall_status`.

## Security and Permissions

| Output | Expected protection |
|--------|---------------------|
| `repo_status.yml` | Contains URLs and paths, not credential values |
| Pulp private key | Root-only file under Pulp settings |
| Operational logs | Must not contain passwords or tokens |
| Credential Vault | Root-owned mode `0600`; separate from outputs |
