# omnia.sh — Setup Script Documentation

The `omnia.sh` script handles initial setup and environment configuration for Omnia.

## Commands

| Command | Description |
|---------|-------------|
| `--setup-venv, -s` | Install env system-wide, create/update Python venv, install deps, run domain-init.sh, install a missing default catalog, and install omnia-cli |
| `--init, -i [domain,...]` | Run domain-init.sh scripts (all or comma-separated subset) |
| `--run, -r <domain> [--tags <tags>]` | Activate venv and run a domain's playbook |
| `--prepare-base` | Prepare Repo Manager, Image Build Manager, and Orchestrator in dependency order |
| `--check-deps` | Audit all domains for pip/Galaxy version mismatches |
| `--list-catalogs` | List bundled catalogs with selectors, descriptions, content-derived summaries, and source paths |
| `--select-catalog [selection]` | Prompt for or select a described bundled catalog and atomically activate it at `CATALOG_FILE_PATH` |
| `--cleanup` | Remove the venv, system env, omnia-cli, shared Bash completion, activation script, and dependency cache. Runtime data is preserved. |
| `--cleanup --all` | Guarded full reset. Refuses to start while a domain contains uncleared state. `log`/`output` trees containing only empty directories and known Build Stream initializer files are allowed, then initializer input/log paths and all remaining Omnia data are removed. |
| `--help, -h` | Show help message |

## Options

| Option | Description |
|--------|-------------|
| `--deps-only` | Install deps only, skip input file staging. Use with `-s` or `-i`. |
| `--force-deps` | Bypass dependency cache and force reinstall. Use with `-s` or `-i`. |
| `--force-env` | With `-s`, explicitly replace `/etc/omnia/omnia.env` from the repository copy. |
| `--skip <domain,...>` | Skip domains with `-s`, `-i`, or `--prepare-base`; only the three base domains are valid with `--prepare-base`. |
| `--dry-run` | Preview domain initialization with `-s`/`-i`, or base-domain phases with `--prepare-base`; no domains are initialized or prepared. Other `-s` setup steps still run. |
| `--skip-catalog` | With `-s`: skip installation of a missing default catalog. Existing active catalogs are always preserved by setup. |
| `--skip-omnia-cli` | With `-s`: skip installing omnia-cli and shared `omnia-cli`/`omnia.sh` Bash completion. |
| `--skip-approval` | With `--cleanup`: skip confirmation for trusted, unattended automation. |

## What `--setup-venv` Does

1. **Configures env system-wide** — Copies `omnia.env` on the first run; later runs preserve the authoritative `/etc/omnia/omnia.env` unless `--force-env` is supplied
2. **Validates environment** — Checks required env vars are set (e.g., `SYSTEM_ADMIN_NIC_IPV4`), derives and validates the OIM name, and, when `SYSTEM_ADMIN_NIC_IPV6` is set, validates it and the `/etc/hosts` entry. All errors are counted and reported together; nothing is changed until validation passes (see [Dual-Stack (IPv6) Setup](#dual-stack-ipv6-setup))
3. **Creates base directories** — Creates `$OMNIA_DATA_PATH` and its `.data` directory
4. **Finds Python 3.11+** — Searches for python3.12, python3.11, or python3
5. **Creates or updates venv** — Sets up virtual environment at `$OMNIA_VENV_PATH`
6. **Upgrades pip** — Ensures latest pip, setuptools, wheel
7. **Initializes domains** — Runs each domain's `domain-init.sh` which:
   - Installs pip packages from that domain's `requirements.txt` (cached — skipped if unchanged)
   - Installs Galaxy collections from that domain's `requirements.yml` (cached — skipped if unchanged)
   - Creates Ansible log directories
   - Stages input files from flat `src/<domain>/input/` to `<OMNIA_DATA_PATH>/<domain>/input/<project>/`
8. **Ensures an active catalog** — Installs the bundled default at `CATALOG_FILE_PATH` only when that path does not exist (use `--skip-catalog` to suppress)
9. **Installs omnia-cli** — Copies `omnia-cli` to `/usr/local/bin/omnia-cli` and shared completion for `omnia-cli` and `omnia.sh` to `/etc/bash_completion.d/omnia-bash-completion` (use `--skip-omnia-cli` to suppress)
10. **Displays summary** — Shows venv path, Python version, installed Ansible and collections

Setup does not overwrite an active catalog. Use `--list-catalogs` and
`--select-catalog` to choose a bundled catalog based on the target RHEL
version, workload, architecture, and VAST requirement. Both flows display the
catalog's embedded name and description and derive those key characteristics
and the functional-layer count from its JSON content. The selection command
validates JSON, confirms replacement, preserves a timestamped backup, and
atomically replaces `CATALOG_FILE_PATH`. For a small x86_64 Slurm-only test
without VAST, select `rhel/10.0/slurm_x86_64_no_vast.json` or the matching
`rhel/10.2` variant. Mixed-version selectors are under `hybrid/`.

Use `--deps-only` to skip input file staging in step 7 (e.g., in CI or if you manage input files externally). Dependencies are still installed.

Use `--force-deps` to bypass the dependency cache and force a fresh `pip install` + `ansible-galaxy collection install`.

Bash completion loaders normally pick up the installed file in a fresh shell.
To use it immediately, source `/etc/bash_completion.d/omnia-bash-completion` or source the
generated `${OMNIA_DATA_PATH:-/opt/omnia}/activate-omnia.sh` helper.

```bash
./omnia.sh -s                      # Full setup: venv + deps + input copy + catalog + omnia-cli
./omnia.sh -s --deps-only          # Venv + deps only, skip input staging
./omnia.sh -s --skip-catalog       # Do not install a missing default catalog
./omnia.sh -s --skip-omnia-cli     # Setup without omnia-cli install
./omnia.sh -s --force-deps         # Force reinstall all deps (bypass cache)
./omnia.sh -s --force-env          # Explicitly replace the installed env from the repo
./omnia.sh --init                  # Install deps and stage inputs for all domains
./omnia.sh -i telemetry            # Init single domain
./omnia.sh -i repo_manager,telemetry  # Init specific domains
./omnia.sh --check-deps            # Audit dependency version mismatches
./omnia.sh --list-catalogs         # List bundled catalog selectors
./omnia.sh --select-catalog        # Select and activate a bundled catalog
./omnia.sh --cleanup               # Remove environment + CLI integration; preserve runtime data
./omnia.sh --cleanup --all         # Guarded full reset
```

## Dual-Stack (IPv6) Setup

Setup applies the OIM identity declared in [omnia.env](omnia-env.md#dual-stack-ipv6-identity).
It validates everything first, then changes the host, so a validation error
leaves `/etc/hosts` and the Podman network untouched.

### What setup validates

| Check | Applies to | Failure |
|-------|------------|---------|
| Hostname matches the actual host | `SYSTEM_HOSTNAME` | Blocks setup |
| Domain matches the actual domain | `SYSTEM_DOMAIN_NAME` | Warning |
| OIM name is a valid DNS name (RFC 1123, up to 253 characters) | `SYSTEM_OIM_HOSTNAME` | Blocks setup |
| IPv6 syntax, class and canonical form | `SYSTEM_ADMIN_NIC_IPV6`, when set | Blocks setup |
| IPv6 on the same interface as the admin IPv4 | `SYSTEM_ADMIN_NIC_IPV6`, when set | Blocks setup |
| Admin IPv6 /64 does not overlap `fd00:88::/64` | `SYSTEM_ADMIN_NIC_IPV6`, when set | Blocks setup |
| No conflicting operator line for the OIM name in `/etc/hosts` | `/etc/hosts` | Blocks setup |

`omnia-cli` repeats the IPv6 class and interface checks on every run, so an
installed file edited after setup stops with the same error.

### The managed `/etc/hosts` entry

Setup maintains one Omnia-managed line per declared address so the OIM resolves
its own name over IPv4 and, when declared, IPv6:

```
172.16.107.254  oim.omnia.cluster oim  # Omnia OIM dual-stack hostname
fd00::150       oim.omnia.cluster oim  # Omnia OIM dual-stack hostname
```

- The comment marks Omnia's lines. Setup adds and removes only marked lines and
  never rewrites a line you wrote.
- Rerunning setup does not duplicate the lines. Removing the IPv6 value removes
  the IPv6 line.
- An existing unmarked line is kept when its address is one of the declared
  addresses (IPv6 is compared in canonical form, so `FD00::150` equals `fd00::150`)
  and the OIM name is the first name on the line. A missing or extra short-hostname
  alias is fine. Setup adds a managed line only for a declared address that no such
  line covers.
- An unmarked line that maps the OIM name to an address that is not declared, a
  declared address that lists the OIM name only as a later alias of another name
  (for example `172.16.107.254 gateway oim.omnia.cluster`), or two unmarked lines
  that disagree, stop setup. Setup names each line and does not modify `/etc/hosts`.
- The managed entry serves clients on the OIM only. Nodes resolve the name
  through the cluster DNS.

### The Podman IPv6 network

Containers that publish ports (Pulp, MinIO and its console, the registry,
OpenLDAP, Build Stream) receive IPv6 through the default Podman network. When
`SYSTEM_ADMIN_NIC_IPV6` is set and the network has no IPv6 subnet, setup asks:

```
Enable IPv6 on the default Podman network? [y/N]:
```

The prompt first warns that:

- enabling IPv6 on the container network enables global IPv6 forwarding
  (`net.ipv6.conf.all.forwarding=1`) on the OIM host;
- Router Advertisement acceptance on the OIM interfaces changes, which can drop
  an IPv6 default route learned from a Router Advertisement;
- Omnia does not verify routes or firewall rules, so check them yourself
  (`ip -6 route show default`, and your site rules for IPv6 between interfaces);
- existing containers must be redeployed before they receive IPv6.

| Situation | What setup does |
|-----------|-----------------|
| You answer `y` on a terminal | Adds the fixed subnet `fd00:88::/64` next to the IPv4 subnet and keeps the existing IPv4 networking. If `/etc/containers/networks/podman.json` does not exist, setup creates it with both subnets. |
| You answer `n` | Leaves the network unchanged and continues. The summary says IPv6 is declared but the Podman network was not changed, and that containers will not be reachable over IPv6 until you confirm. |
| Standard input is closed or not a terminal | Counts as a skip, never as consent. The network is unchanged and setup continues with the same summary line. |
| The network already has an IPv6 subnet | Accepted as it is, whoever added it. No prompt, and the subnet is not modified, replaced or removed. |

The subnet is fixed. It has no `omnia.env` key and no override: it is internal to
the OIM host, never appears in DNS, certificates or node configuration, and is
the same on every OIM. Setup never starts a Router Advertisement service and
never claims that forwarding is unchanged.

After you confirm, redeploy the containers so they receive IPv6. Setup does not
recreate them:

```bash
./omnia.sh --run repo_manager
./omnia.sh --run image_build_manager
```

If you skipped or declined the prompt but still export the IPv6 value, the Pulp,
MinIO and registry deployments fail with a message telling you to rerun setup
and confirm the prompt.

### Remove the IPv6 value

Remove `SYSTEM_ADMIN_NIC_IPV6` from `/etc/omnia/omnia.env` and rerun
`./omnia.sh -s`. Domain runs then receive an empty IPv6 value and the IPv6 line
leaves the managed `/etc/hosts` entry.

Setup **does not remove** the IPv6 subnet from the Podman network, because it
cannot tell whether Omnia or you added it. It reports the subnet and describes the
state as *IPv4 identity with residual IPv6 exposure*, not IPv4-only: MinIO
(9000, 9001), the registry (5000), OpenLDAP (389, 636), Pulp and Build Stream
stay reachable over IPv6 on the OIM addresses until the subnet is gone. Repo
Manager drops the IPv6 port of Pulp on its next deploy; the other services keep
publishing on all host addresses.

To remove the exposure:

1. Stop the affected containers.
2. Re-create the default Podman network with the IPv4 subnet only, or edit
   `/etc/containers/networks/podman.json` and restart the containers.
   `podman network update` changes DNS settings only and does not remove a subnet.
3. Redeploy the domains.
4. Verify that no published port answers over IPv6.

The state is IPv4-only only after that check.

### Setup summary

A successful run prints the canonical name, both addresses and the Podman state:

```
Environment validated:
  Hostname:    oim (actual: oim)
  Domain:      omnia.cluster
  FQDN:        oim.omnia.cluster
  Admin IPv4:  172.16.107.254 (verified on interface)
  Admin IPv6:  fd00::150 (verified on interface)
  Podman IPv6: enabled (fd00:88::/64)
```

When the network was not changed, the `Podman IPv6:` line states that IPv6 is
declared but the Podman network was not changed (declined, or a non-interactive
run).

## What `--check-deps` Does

Scans all domain `requirements.txt` and `requirements.yml` files for the same
package/collection pinned at different versions across domains. Exits non-zero
if any mismatch is found.

```bash
./omnia.sh --check-deps
```

## Dependency Caching

On first run, each domain's `requirements.txt` and `requirements.yml` are
hashed (SHA-256). On subsequent runs, if the file hasn't changed, the install
step is skipped entirely — saving 10-30 seconds per domain. Cache files
live at `$OMNIA_DATA_PATH/.data/deps-cache/`.

Use `--force-deps` to bypass the cache and force a fresh install.

## What `--cleanup` Does

Removes the Omnia environment without touching runtime data:

1. **Removes the Python venv** at `$OMNIA_VENV_PATH`
2. **Removes system env files** — `/etc/omnia/omnia.env`, `/etc/profile.d/omnia-env.sh`
3. **Removes CLI integration** — `/usr/local/bin/omnia-cli` and `/etc/bash_completion.d/omnia-bash-completion`
4. **Removes activation script and dependency cache** — `activate-omnia.sh` and `$OMNIA_DATA_PATH/.data/deps-cache/`
5. **Preserves runtime data** — input, output, and logs under `$OMNIA_DATA_PATH/` are not removed

With `--all`, cleanup first checks every domain directory. Files or symbolic
links under `output` or `log`, service storage, and unrecognized paths stop
cleanup before anything is deleted. `output` and `log` trees containing only
empty project directories are allowed. Build Stream's initializer-staged
application files are also allowed because they are installation content rather
than deployed lifecycle state. Once only safe initializer content remains, each
`domain-init.sh --cleanup` removes the domain input/runtime-log paths and
`/var/log/omnia/<domain>`, and the full reset continues.

```bash
./omnia.sh --cleanup               # Remove environment + CLI integration; preserve runtime data
./omnia.sh --cleanup --all         # Guarded full reset
./omnia.sh --cleanup --skip-approval       # Trusted automation; preserve runtime data
./omnia.sh --cleanup --all --skip-approval # Trusted automation; full reset
```

Both cleanup modes show the exact removal scope and require the operator to type
`yes`. `--skip-approval` is the only supported way to suppress that prompt and
should be used only by automation that has already validated the target host and
`OMNIA_DATA_PATH`. A full cleanup still performs all safety preflight checks when
approval is skipped.

Each domain also exposes `domain-init.sh --cleanup`. This internal helper is
non-interactive and removes only initializer-owned staged `input/`, runtime
`log/`, and `/var/log/omnia/<domain>/` paths. It does not replace the domain's
Ansible `cleanup` tag. `omnia.sh --cleanup --all` calls the helper only after its
preflight confirms that no deployed or generated domain state remains.

## Example Output

```
================================================================================
               Omnia Virtual Environment Setup
================================================================================

  Venv path:   /opt/omnia/venv
  Source dir:  /path/to/omnia/src

Using Python: python3.12 (3.12.1)
Creating venv at /opt/omnia/venv ...
Upgrading pip...
================================================================================
                Omnia Venv Created
================================================================================

  Venv:    /opt/omnia/venv
  Python:  Python 3.12.1

Initializing domains (deps + log dirs + input files) ...
  [build_stream] Installing pip packages ...
  [build_stream] Installing Galaxy collections ...
  [image_build_manager] Installing pip packages ...
  [image_build_manager] Installing Galaxy collections ...
  [repo_manager] Installing pip packages ...
  [telemetry] Installing pip packages ...

Domain init completed for 4 domain(s)

Ansible: ansible [core 2.20.0]
Installed collections:
ansible.posix
community.general
containers.podman
...

Activate in your shell:
  source /opt/omnia/activate-omnia.sh
```

## Domain Discovery

Each domain is self-contained. Its `domain-init.sh` script handles:
- Installing pip packages from `requirements.txt`
- Installing Galaxy collections from `requirements.yml`
- Creating log directories and staging input files

Known domains: `build_stream`, `discovery`, `image_build_manager`, `orchestrator`, `repo_manager`, `telemetry`, `utils`.

**Direct domain-init.sh usage:**
```bash
# Run a single domain's init (full)
bash src/image_build_manager/domain-init.sh

# Run with --deps-only (deps only, no input staging)
bash src/image_build_manager/domain-init.sh --deps-only

# Run with --force-deps (force reinstall even if cached)
bash src/image_build_manager/domain-init.sh --force-deps

# Run with --force (overwrite without prompting)
bash src/image_build_manager/domain-init.sh --force
```

## Troubleshooting

### Python Version Error

```
ERROR: Python >= 3.11 required. Found: 3.10
```

**Solution**: Install Python 3.11 or later:
```bash
dnf install -y python3.12
```

### Required Variable Not Set

```
ERROR: SYSTEM_ADMIN_NIC_IPV4 is not set
```

**Solution**: Source `omnia.env` or export the variable:
```bash
vi /etc/omnia/omnia.env
# or
export SYSTEM_ADMIN_NIC_IPV4=172.16.107.254
```

### Invalid IPv6 Address

```
ERROR: SYSTEM_ADMIN_NIC_IPV6 (fe80::1) is a link-local address — only global unicast and unique-local addresses are accepted
```

The value is malformed, or outside the accepted ranges (only global unicast
`2000::/3` and unique-local `fc00::/7` are accepted; link-local, loopback,
multicast, unspecified, IPv4-mapped, site-local and reserved addresses are rejected).

**Solution**: Use a global unicast or unique-local address, or remove the value
to stay IPv4-only:
```bash
vi /etc/omnia/omnia.env
./omnia.sh -s
```

### IPv6 Not on the Admin Interface

```
ERROR: SYSTEM_ADMIN_NIC_IPV6 (fd00::150) is not assigned to interface 'eno1'
  The IPv6 address must be on the same NIC as SYSTEM_ADMIN_NIC_IPV4 (172.16.107.254)
```

Other messages in this family: `is set but no global IPv6 addresses found on any
interface` and `is not assigned to any local interface`.

**Solution**: Assign the address to the interface that carries
`SYSTEM_ADMIN_NIC_IPV4` (the message lists the IPv6 addresses found there), or
correct the value. `omnia-cli` reports the same condition as `is not assigned to
interface eno1 (the interface of SYSTEM_ADMIN_NIC_IPV4)`.

### Subnet Collision With the Podman Network

```
ERROR: Subnet collision — SYSTEM_ADMIN_NIC_IPV6 (fd00:88::150) is in subnet fd00:88::/64 which overlaps Podman reserved subnet fd00:88::/64
```

**Solution**: Choose an admin IPv6 address whose /64 does not overlap
`fd00:88::/64`. Setup changed nothing.

### Invalid OIM Name

```
ERROR: canonical hostname 'oim.omnia_test' contains invalid DNS label 'omnia_test' — labels must contain only letters, digits and hyphens (RFC 1123)
```

**Solution**: Fix `SYSTEM_HOSTNAME` or `SYSTEM_DOMAIN_NAME` in
`/etc/omnia/omnia.env`. The OIM name is derived from them.

### Conflicting `/etc/hosts` Entry

```
ERROR: /etc/hosts contains operator-managed entries for oim.omnia.cluster that conflict with the declared addresses
```

**Solution**: Correct or remove the lines that setup names, so the OIM name maps
only to the declared IPv4 and IPv6 addresses, then rerun setup. Setup does not
modify `/etc/hosts` when it reports a conflict.

### Pulp, MinIO or the Registry Reports No IPv6 Subnet

```
The default Podman network does not have an IPv6 subnet.
```

**Solution**: Rerun `./omnia.sh -s` and answer `y` to the Podman IPv6 prompt
(a non-interactive run never enables IPv6), then redeploy the domain. If the
message instead says the network has `ipv6_enabled` set but no IPv6 subnet, add
an IPv6 subnet (for example `fd00:88::/64`) to
`/etc/containers/networks/podman.json`, or remove the flag-only configuration,
restart the containers and rerun setup.

### Ansible Not Found After Setup

```
ERROR: ansible not found after pip install
```

**Solution**: Check that the venv was created correctly and activate it:
```bash
source /opt/omnia/venv/bin/activate
ansible --version
```

### Domain Init Failed

```
WARNING: domain-init.sh failed for image_build_manager — continuing
```

**Solution**: Check that the domain's `domain-init.sh` exists and is executable. Run it manually to see the error:
```bash
bash src/image_build_manager/domain-init.sh
```

### No domain-init.sh Scripts Found

```
No domain-init.sh scripts found in any domain
```

**Solution**: This means no domain has a `domain-init.sh` script yet. Ansible log directories will not be created automatically, and input files will not be staged to the runtime data path. Run manually:
```bash
sudo mkdir -p /var/log/omnia/<domain>
mkdir -p <OMNIA_DATA_PATH>/<domain>/input/project_default
cp -a src/<domain>/input/*.yml <OMNIA_DATA_PATH>/<domain>/input/project_default/
```
