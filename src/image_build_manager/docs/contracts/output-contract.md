# Image Build Manager -- Output Contract

**Domain**: `image_build_manager` | **Collection**: `omnia.image_build`

---

## 1. build_status.yml

**Purpose**: Reports image build results with S3 artifact paths per functional group.

**Location**:

- Catalog mode: `<IMAGE_BUILD_MANAGER_DATA_PATH>/output/<project>/<catalog-id>-v<version>/build_status.yml`
- Config mode: `<IMAGE_BUILD_MANAGER_DATA_PATH>/output/<project>/build_status.yml`

During the catalog contract migration, catalog mode also refreshes the
project-level `build_status.yml` as a latest compatibility copy for consumers
that have not yet moved to composite catalog identity lookup.
When `IMAGE_BUILD_MANAGER_DATA_PATH` is unset, the root defaults to
`<OMNIA_DATA_PATH>/image_build_manager`; with standard defaults the file is
`/opt/omnia/image_build_manager/output/project_default/build_status.yml`.

**Producer**: `build_os_images` role (write_build_status task)

**Consumer**: Provisioning workflow (image validation and BSS template rendering)

The producer overwrites the latest file and also writes a timestamped snapshot
named `build_status_<OMNIA_VERSION>_<YYYYMMDD_HHMM>.yml` in the same directory.

### Structure

The manifest stores exact endpoint-relative S3 object paths. Each path includes
the bucket name, omits the endpoint and `s3://` scheme, and ends with the object
filename rather than a directory.

```yaml
overall_status: "success"
image_build_type: "image-thrillhouse"

s3_configurations:
  provider: "minio"
  endpoint_url: "https://<oim-admin-ip>:9000"
  bucket: "boot-images"

functional_group_images:
  - x86_64:
    - functional_group: "slurm_node_x86_64"
      kernel: "boot-images/slurm_node_x86_64/rhel-slurm_node_x86_64_omnia_2.3-imgth/10.0/vmlinuz-6.12.0-55.103.1.el10_0.x86_64"
      initrd: "boot-images/slurm_node_x86_64/rhel-slurm_node_x86_64_omnia_2.3-imgth/10.0/initramfs-6.12.0-55.103.1.el10_0.x86_64.img"
      image: "boot-images/slurm_node_x86_64/rhel-slurm_node_x86_64_omnia_2.3-imgth/10.0/rootfs.squashfs"
```

`image_build_type` is fixed build provenance and always records
`image-thrillhouse`. Image Thrillhouse publishes a matched, versioned
kernel/initrd pair with the fixed rootfs filename beneath the release directory:

  ```text
  boot-images/<functional_group>/<image_name>-imgth/<release>/vmlinuz-<kernel-version>
  boot-images/<functional_group>/<image_name>-imgth/<release>/initramfs-<kernel-version>.img
  boot-images/<functional_group>/<image_name>-imgth/<release>/rootfs.squashfs
  ```

  Cached artifacts from older Thrillhouse releases can still use `vmlinuz`
  and `initramfs.img`; discovery retains support for those legacy names.

Consumers construct download URLs as
`<s3_configurations.endpoint_url>/<artifact-path>` and must not prepend another
bucket or S3 scheme.

### Fields

| Field | Type | Description |
|-------|------|-------------|
| `overall_status` | string | Currently always `"success"`; a failed build does not produce a failed-status manifest |
| `image_build_type` | string | Fixed producing engine: `"image-thrillhouse"` |
| `s3_configurations.endpoint_url` | string | S3 HTTP(S) endpoint URL, without the artifact path |
| `s3_configurations.bucket` | string | Artifact bucket; currently `"boot-images"` |
| `s3_configurations.provider` | string | `minio` or `powerscale` |
| `s3_configurations.ca_cert_file` | string | PowerScale only: verified CA bundle on the OIM (`$OMNIA_DATA_PATH/pki/external/powerscale/ca.crt`) |
| `s3_configurations.ca_sha256` | string | PowerScale only: SHA-256 of that bundle; the CA baked into the images. The orchestrator refuses to publish boot configurations when the bundle on the OIM differs |
| `s3_configurations.ca_fingerprints` | list | PowerScale only: SHA-256 DER fingerprint of each CA certificate (embedded into iPXE) |
| `functional_group_images[].<architecture>[].functional_group` | string | Group name with architecture suffix |
| `functional_group_images[].<architecture>[].kernel` | string | Exact endpoint-relative kernel object path (`vmlinuz*`) |
| `functional_group_images[].<architecture>[].initrd` | string | Exact endpoint-relative initrd object path (`initramfs*`) |
| `functional_group_images[].<architecture>[].image` | string | Exact endpoint-relative rootfs object path (`rhel*` or `rootfs.squashfs`) |
| `functional_group_images[].<architecture>[].oci` | object | Optional; written only for functional groups processed by the external registry push (`external_oci_registry` set). Existing consumers that read only the three fields above are unaffected |
| `...oci.registry_mode` | string | `external` when the image was pushed, `local` when the push failed |
| `...oci.reference` | string | Local registry reference with the catalog-digest (or release) tag |
| `...oci.external_reference` | string | External registry reference; present only when `registry_mode` is `external` |
| `...oci.digest` | string | Manifest digest (`sha256:...`) shared by all tags; remote digests were verified equal |
| `...oci.architecture` | string | OCI platform architecture (`amd64` or `arm64`) |
| `...oci.tags` | list | OS-version, release and catalog-digest tags pushed |
| `...oci.annotations` | map | Provenance annotations applied to the manifest |
| `...oci.error` | string | Sanitized failure reason when the push failed; never contains a credential |

### Compatibility

Current manifests always include `image_build_type: image-thrillhouse`.
Validation of a legacy Thrillhouse manifest without the field may infer the
engine from the `-imgth` artifact suffix. Other manifests must be regenerated.

### S3 Endpoint

| Provider | Behavior |
|----------|----------|
| MinIO | Auto-detected: `http://<admin_nic_ip>:9000` |
| PowerScale | Uses `endpoint_url` from config |

---

## 2. Deployed Services

Services deployed on OIM host by the `prepare` tag:

### MinIO (when provider != powerscale)

| Item | Value |
|------|-------|
| Service | `minio.service` (Podman Quadlet) |
| Ports | `9000` (API), `9001` (Console) |
| Buckets | `boot-images`, `efi` |

### Container Registry (always)

| Item | Value |
|------|-------|
| Service | `registry.service` (Podman Quadlet) |
| Port | `5000` (HTTP) |

Both Quadlets declare `WantedBy=multi-user.target` and are enabled as systemd
services. The deployment roles do not add them to `omnia.target`.

---

## 3. S3 Artifacts

### Image Thrillhouse

```text
boot-images/
+-- <functional_group>/
    +-- <image_name>-imgth/
        +-- <release>/
            +-- vmlinuz-<kernel-version>
            +-- initramfs-<kernel-version>.img
            +-- rootfs.squashfs
```

Local MinIO preparation also creates a bucket named `efi`, but the current
artifact layouts store all boot artifacts (kernel, initrd, rootfs) together
under `boot-images/<functional_group>/`.

---

## 4. Cleanup

`cleanup_image_build_manager.yml` removes:

- the local MinIO and Registry services, Quadlets, and storage data;
- the project output directory, including latest and versioned status files;
- local work/data directories and logs;
- image-build credentials and the generated `s3cmd` configuration.

The domain data cleanup empties the shared `output/` and `log/` roots, not only
the selected project's subdirectories, and preserves both roots as empty
directories. Treat full cleanup as domain-wide in a multi-project installation.
It does not edit `omnia.target`.

For a PowerScale provider, full cleanup skips MinIO cleanup and does not erase
objects from external S3. `cleanup_images` can remove matching objects from the
`boot-images` bucket when `s3cmd` and `/root/.s3cfg` are already available; it
also removes matching registry tags while retaining the infrastructure.

Catalog-mode builds also maintain
`output/<project>/image_group_dictionary.json`. Each entry records the package
hash, functional group, architecture, owning image-group identifier, exact S3
artifact paths, and timestamps. Updates use an atomic replacement and retain a
validated `.json.bak` recovery copy. Exact image-group cleanup removes matching
dictionary entries; dictionary cleanup warnings do not make successful artifact
cleanup fail.
