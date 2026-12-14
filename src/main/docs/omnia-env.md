# omnia.env — Environment Configuration Documentation

`src/main/omnia.env` bootstraps a new deployment. Once installed,
`/etc/omnia/omnia.env` is the **single source of configuration** and all domains
read its exported values.

## Required Variables

| Variable | Description | Example |
|----------|-------------|---------|
| `SYSTEM_ADMIN_NIC_IPV4` | Admin NIC IPv4 address of the OIM host. Used for Pulp, S3, container registry, and provisioning. | `172.16.107.254` |

## Optional Variables (with Defaults)

| Variable | Description | Default |
|----------|-------------|---------|
| `OMNIA_DATA_PATH` | Root data directory for all Omnia persistent data | `/opt/omnia` |
| `OMNIA_PROJECT_NAME` | Project name — maps to input/output subdirectories | `project_default` |
| `SYSTEM_HOSTNAME` | Short hostname of the OIM host (NOT FQDN) | `oim` |
| `SYSTEM_DOMAIN_NAME` | Domain name of the OIM host | `omnia.cluster` |
| `SYSTEM_ADMIN_NIC_IPV6` | Admin NIC IPv6 address of the OIM host. Optional; empty or absent means IPv4-only. See [Dual-Stack (IPv6) Identity](#dual-stack-ipv6-identity). | empty |
| `OMNIA_VENV_PATH` | Path to the shared Python virtual environment | `/opt/omnia/venv` |
| `CATALOG_FILE_PATH` | Active catalog JSON used by Repo Manager and catalog-mode image builds | `${OMNIA_DATA_PATH}/catalog/catalog_rhel.json` |

## Derived Variable

| Variable | Description |
|----------|-------------|
| `SYSTEM_OIM_HOSTNAME` | Canonical OIM name, `<SYSTEM_HOSTNAME>.<SYSTEM_DOMAIN_NAME>` (for example `oim.omnia.cluster`). Derived by `omnia.sh` and `omnia-cli`; do not set it in `omnia.env`. |

## Dual-Stack (IPv6) Identity

Omnia identifies the OIM by one hostname, one IPv4 address and, optionally, one
IPv6 address. These values are declared once in `omnia.env`, validated by setup
and exported to every domain run through `omnia.sh` and `omnia-cli`:

| Exported variable | Source |
|-------------------|--------|
| `SYSTEM_OIM_HOSTNAME` | Derived from `SYSTEM_HOSTNAME` and `SYSTEM_DOMAIN_NAME` |
| `SYSTEM_ADMIN_NIC_IPV4` | `omnia.env` |
| `SYSTEM_ADMIN_NIC_IPV6` | `omnia.env`; empty when not declared |

The contract carries no credentials.

### The IPv6 value

`SYSTEM_ADMIN_NIC_IPV6` is optional. Leave it empty or remove it to stay
IPv4-only; with no IPv6 value, setup and every domain behave as in the IPv4-only
release, apart from the OIM name now being used in service URLs.

When it is set, setup validates it before any domain runs:

- **Syntax**: it must be a valid IPv6 address.
- **Class**: only global unicast (`2000::/3`) and unique-local (`fc00::/7`)
  addresses are accepted. Every other range is rejected, including link-local,
  loopback, multicast, unspecified, IPv4-mapped, site-local (`fec0::/10`) and
  reserved addresses such as `4000::/3`.
- **Canonical form**: the value is compared in its compressed, lowercase form,
  so `fd00:0:0:0:0:0:0:0150` and `fd00::150` are the same address.
- **Same interface**: the address must be assigned to the same interface as
  `SYSTEM_ADMIN_NIC_IPV4`. An address on another interface is rejected.
- **No overlap with the container network**: the /64 subnet of the address must
  not overlap `fd00:88::/64`, the IPv6 subnet that setup adds to the default
  Podman network. Choose a different admin prefix if it does.

Omnia does not assign the address to the interface. Add it to the admin NIC
before running setup.

### The OIM name

`SYSTEM_OIM_HOSTNAME` must be a valid DNS name: labels of letters, digits and
hyphens (RFC 1123), at most 253 characters in total. An underscore in
`SYSTEM_DOMAIN_NAME`, for example `omnia_test`, is rejected. Service URLs,
certificates and DNS records use this name instead of the IPv4 address.

### Precedence

A domain's own explicit endpoint setting overrides the value from `omnia.env`.
For example, `pulp_server_hostname` or `pulp_server_ipv6` in
`repo_manager_endpoint_config.yml` take precedence for Repo Manager only; other
domains still receive the OIM name and addresses from `omnia.env`.

### Enable dual-stack on an existing installation

1. Assign the IPv6 address to the admin interface.
2. Add it to the installed file and rerun setup:

   ```bash
   vi /etc/omnia/omnia.env      # set SYSTEM_ADMIN_NIC_IPV6=fd00::150
   ./omnia.sh -s
   ```

3. Answer `y` to the Podman IPv6 prompt (see [omnia-setup.md](omnia-setup.md#dual-stack-ipv6-setup)).
4. Rerun the domains that publish container ports so they are recreated with
   IPv6, for example `./omnia.sh --run repo_manager` and
   `./omnia.sh --run image_build_manager`.

### Disable dual-stack

Remove the value (or leave it empty) in `/etc/omnia/omnia.env` and rerun
`./omnia.sh -s`. Subsequent domain runs receive an empty IPv6 value.

Setup does **not** remove the IPv6 subnet from the Podman network, because it
cannot tell whether Omnia or you added it. Until you remove the subnet, the
containers that publish on all host addresses stay reachable over IPv6. See
[Remove the IPv6 value](omnia-setup.md#remove-the-ipv6-value).

## Component Override Variables

Each component stores data under `$OMNIA_DATA_PATH/<component>/`. Override these only for non-standard layouts:

| Variable | Default |
|----------|---------|
| `IMAGE_BUILD_MANAGER_DATA_PATH` | `${OMNIA_DATA_PATH}/image_build_manager` |
| `REPO_MANAGER_DATA_PATH` | `${OMNIA_DATA_PATH}/repo_manager` |
| `DISCOVERY_DATA_PATH` | `${OMNIA_DATA_PATH}/discovery` |
| `ORCHESTRATOR_DATA_PATH` | `${OMNIA_DATA_PATH}/orchestrator` |
| `TELEMETRY_DATA_PATH` | `${OMNIA_DATA_PATH}/telemetry` |
| `BUILD_STREAM_DATA_PATH` | `${OMNIA_DATA_PATH}/build_stream` |

## Example omnia.env

```bash
# =============================================================================
# omnia.env — Omnia Environment Configuration
# =============================================================================
#
# FILL THIS FILE BEFORE RUNNING omnia.sh OR ANY ANSIBLE PLAYBOOK.
#
# This file is the SINGLE source of configuration for the Omnia deployment.
# Uncomment and set the required variables below. Optional variables have
# sensible defaults — change them only if your setup differs.
#
# Usage:
#   1. Edit this file:    vi src/main/omnia.env
#   2. Setup venv:        ./omnia.sh --setup-venv
#   -- OR --
#   Source manually:      set -a; source src/main/omnia.env; set +a
#   Run playbooks:        cd src/<domain> && ansible-playbook playbooks/<playbook>.yml
#
# =============================================================================

# ┌───────────────────────────────────────────────────────────────────────────┐
# │ REQUIRED — You MUST set these before running anything                    │
# └───────────────────────────────────────────────────────────────────────────┘

# Admin NIC IP address of the OIM host.
# This is the IP used for Pulp, S3, container registry, and provisioning.
SYSTEM_ADMIN_NIC_IPV4=172.16.107.254

# ┌───────────────────────────────────────────────────────────────────────────┐
# │ OPTIONAL — Defaults work for most deployments                            │
# └───────────────────────────────────────────────────────────────────────────┘

# Root data directory for all Omnia persistent data (NFS-mounted or local).
# All component data paths are derived from this root.
OMNIA_DATA_PATH=/opt/omnia

# Project name — maps to input/output subdirectories.
# Override for multi-project deployments.
OMNIA_PROJECT_NAME=project_default

# Short hostname of the OIM host (NOT FQDN).
SYSTEM_HOSTNAME=oim

# Domain name of the OIM host.
SYSTEM_DOMAIN_NAME=omnia.cluster

# Admin NIC IPv6 address of the OIM host (optional — leave empty for IPv4-only).
# When set, enables dual-stack: IPv6 validation, /etc/hosts AAAA entry, and
# Podman IPv6 subnet (fd00:88::/64). Only global unicast (2000::/3) and
# unique-local (fc00::/7) addresses are accepted; every other range is rejected,
# including link-local, loopback, multicast, IPv4-mapped and reserved addresses.
# SYSTEM_ADMIN_NIC_IPV6=

# Path to the shared Omnia Python virtual environment.
# Created by: ./omnia.sh --setup-venv
OMNIA_VENV_PATH=/opt/omnia/venv

# Omnia release version.
OMNIA_VERSION=2.3.0.0

# ┌───────────────────────────────────────────────────────────────────────────┐
# │ CATALOG — Repo Manager catalog for image build package resolution        │
# └───────────────────────────────────────────────────────────────────────────┘

# Catalog JSON used by Repo Manager and catalog-mode image builds.
CATALOG_FILE_PATH=${OMNIA_DATA_PATH}/catalog/catalog_rhel.json

# ┌───────────────────────────────────────────────────────────────────────────┐
# │ COMPONENT OVERRIDES — Change only for non-standard layouts               │
# └───────────────────────────────────────────────────────────────────────────┘
# Each component stores data under OMNIA_DATA_PATH/<component>/.
# Uncomment to override:

# IMAGE_BUILD_MANAGER_DATA_PATH=${OMNIA_DATA_PATH}/image_build_manager
# REPO_MANAGER_DATA_PATH=${OMNIA_DATA_PATH}/repo_manager
# DISCOVERY_DATA_PATH=${OMNIA_DATA_PATH}/discovery
# ORCHESTRATOR_DATA_PATH=${OMNIA_DATA_PATH}/orchestrator
# TELEMETRY_DATA_PATH=${OMNIA_DATA_PATH}/telemetry
# BUILD_STREAM_DATA_PATH=${OMNIA_DATA_PATH}/build_stream
```

## Environment Loading

When you run `omnia.sh --setup-venv`, the script:

1. **Copies** `src/main/omnia.env` → `/etc/omnia/omnia.env` only when the installed file does not exist
2. **Creates** `/etc/profile.d/omnia-env.sh` — a drop-in that auto-sources the env on every login
3. **Sources** the selected file into the setup process immediately

After setup, all new login shells (and Ansible playbooks run from them) automatically
have the Omnia environment variables available. No manual sourcing needed.

### System-Wide Paths

| File | Purpose |
|------|---------|
| `/etc/omnia/omnia.env` | System-wide copy of the environment config |
| `/etc/profile.d/omnia-env.sh` | Auto-sources `/etc/omnia/omnia.env` on login |

### Manual Override

To override a variable for a single command without editing the file:

```bash
SYSTEM_ADMIN_NIC_IPV4=10.0.0.1 omnia-cli status
```

### Change an Existing Installation

Edit the authoritative installed file, then re-run setup:

```bash
vi /etc/omnia/omnia.env
./omnia.sh -s
```

Setup preserves this file even when the repository copy differs. To
intentionally discard the installed values and replace them from
`src/main/omnia.env`, use `./omnia.sh -s --force-env`.

## Choose a Different Catalog

Setup installs the default `samples/catalog_rhel.json`, a hybrid catalog with
RHEL 10.2 x86_64 Slurm/Kubernetes control and login roles,
and RHEL 10.0 aarch64 Slurm node and login-compiler roles (without VAST), only
when `CATALOG_FILE_PATH` does not already exist. Existing active catalogs are
preserved.
Additional catalogs are available under `samples/catalogs/rhel/10.0/`,
`samples/catalogs/rhel/10.2/`, and `samples/catalogs/hybrid/`, with Slurm-only,
service_k8s-only, combined, x86_64/aarch64, `_no_vast`, and mixed-RHEL-version
variants. See `samples/README.md` for the full selection guide. The default,
cadence, RHEL, and hybrid sample catalogs all pin
`ghcr.io/openchami/image-thrillhouse:v0.0.26`, matching Image Build Manager's
x86_64 and AArch64 runtime variables.

For a small x86_64 Slurm-only test without VAST, use the catalog matching the
RHEL version being built while keeping the configured path:

```bash
./omnia.sh --list-catalogs
./omnia.sh --select-catalog rhel/10.0/slurm_x86_64_no_vast.json
# Or select the matching 10.2 catalog when building RHEL 10.2.
```

The update command validates the selected JSON and requests confirmation before
replacing an existing active catalog. It keeps a timestamped backup and does
not require an environment-file update.

To retain a separate filename, copy the catalog and update the authoritative
environment file:

```bash
cp samples/catalogs/rhel/10.0/slurm_x86_64_no_vast.json \
  "${OMNIA_DATA_PATH}/catalog/slurm_x86_64_no_vast.json"
vi /etc/omnia/omnia.env
# Set CATALOG_FILE_PATH=${OMNIA_DATA_PATH}/catalog/slurm_x86_64_no_vast.json
source /etc/profile.d/omnia-env.sh
```

If you update `src/main/omnia.env` instead, apply the repository file with
`./omnia.sh -s --force-env`. This replaces the complete installed environment
file, not only `CATALOG_FILE_PATH`.

## Validation

`omnia.sh --setup-venv` validates that required variables (e.g., `SYSTEM_ADMIN_NIC_IPV4`) are set in the environment after sourcing. If validation fails, the script exits with an error indicating which variables are missing.

When `SYSTEM_ADMIN_NIC_IPV6` is set, setup also validates its class, canonical form and interface, the derived OIM name and the managed `/etc/hosts` entry (see [Dual-Stack (IPv6) Identity](#dual-stack-ipv6-identity)). All errors are reported together with an error count, and setup stops before any domain runs.

## Multi-Project Deployments

To manage multiple projects, you can either:

1. **Set `OMNIA_PROJECT_NAME` in omnia.env** for the default project
2. **Override it on the command line**:
   ```bash
   OMNIA_PROJECT_NAME=prod ./omnia-cli status
   ```
3. **Use the --project flag with omnia-cli**:
   ```bash
   ./omnia-cli status --project prod
   ```

Each project will have its own input/output directories under each domain's data path.
