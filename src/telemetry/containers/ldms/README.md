# ldms

OVIS LDMS aggregator container (Ubuntu 26.04). Multi-stage build: compiles
libserdes and OVIS LDMS from source, then copies into a slim runner image.

Runs as the LDMS aggregator pod on the service K8s cluster. Compute-node
samplers (embedded RPM) push metrics to this aggregator, which then writes to
VictoriaMetrics.

## Files

| File | Purpose |
|------|---------|
| `Containerfile.bld_n_run.ubuntu26.04` | Multi-stage Containerfile: builds LDMS from source, creates slim runner |
| `configure.aggregator.sh` | Configure script for OVIS LDMS compilation with all required features |
| `README.md` | This file |

## File Details

### Containerfile.bld_n_run.ubuntu26.04
- Multi-stage build:
  - **Builder stage**: Compiles libserdes and OVIS LDMS from source (v4.5.3)
  - **Runner stage**: Slim Ubuntu 26.04 image with compiled binaries copied over
- Uses configure.aggregator.sh during build to enable all LDMS features
- Final image contains only runtime dependencies
- Pinned Python tooling: pip 26.2.0, setuptools 83.0.0, wheel 0.46.2, Cython 3.0.12
  (resolves CVE-2026-13346, CVE-2026-8643, CVE-2026-59890, CVE-2026-24049)
- pip is uninstalled from the final runtime image once runtime dependencies are
  installed. pip >= 26.2 ships `pip/_vendor/bom.cdx.json`, which exposes its
  vendored certifi/urllib3/msgpack/setuptools to CVE scanners; pip is not needed
  at runtime
- Runs as the unprivileged `ldms` user (fixed UID/GID `10001`) instead of root
  (CWE-250). munged state/log/socket dirs (`/var/lib/munge`, `/var/log/munge`,
  `/run/nersc-munge-key`) are pre-owned by this user. The `nersc-ldms-aggr`
  Helm chart runs the pods with a matching `runAsUser`/`fsGroup` and a
  non-root init container (also UID `10001`) that copies the munge/ovis auth
  secrets into an in-memory volume with mode `0400`, as munged and OVIS auth
  require.
- UID/GID `10001` is a contract between this image and `ldmsUid`/`ldmsGid` in
  `roles/deploy_ldms/templates/ldms/values.yaml.j2`. It is not a build arg;
  if it ever changes, change both together.

### configure.aggregator.sh
- Configure script for OVIS LDMS compilation
- Enables all required features:
  - Slurm integration (--with-slurm, --enable-slurm, --enable-spank-plugin)
  - InfluxDB output (--enable-influx)
  - Kafka storage (--enable-store-avro-kafka)
  - Job info sampler (--enable-jobinfo-sampler)
  - Various HPC fabric support (lustre, infiniband, etc.)
  - Documentation generation (--enable-doc, --enable-doc-html, --enable-doc-man)
- Installs to `/opt/ovis-ldms`

## Build

The LDMS container is built via the main orchestrator script in the parent directory:

```bash
# From src/telemetry/containers/
./build_images.sh ldms

# Or with docker + push to registry
./build_images.sh ldms build_tool=docker build_action=push

# Or with custom tag
./build_images.sh ldms ldms_tag=1.3
```

**Image**: `dellhpcomniaaisolution/ubuntu-ldms`
**Default tag**: `1.2`
