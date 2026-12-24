# Catalog Operations Guide

## Overview

Repo Manager provides four catalog operations:

| Operation | Purpose |
|-----------|---------|
| `catalog_generate` | Create a catalog from a text input file |
| `catalog_add` | Add new packages or update existing packages |
| `catalog_delete` | Remove package references and unreferenced packages |
| `catalog_validate` | Validate structure, references and business rules |

The configured catalog is the exact `.json` file from `CATALOG_FILE_PATH`.
Repo Manager's top-level environment validation requires this variable for
catalog operations.

---

## Quick Start

Run from `src/repo_manager/playbooks`:

```bash
# Create a catalog
ansible-playbook repo_manager.yml --tags catalog_generate \
  -e "input_file=/path/to/packages.txt"

# Add or update packages
ansible-playbook repo_manager.yml --tags catalog_add \
  -e "input_file=/path/to/additions.txt"

# Delete packages
ansible-playbook repo_manager.yml --tags catalog_delete \
  -e "input_file=/path/to/removals.txt"

# Validate the configured catalog
ansible-playbook repo_manager.yml --tags catalog_validate
```

Catalog writes are separate from Pulp synchronization. Run `precheck` and
`download` after changing a catalog.

---

## Generate and Add Input Format

The text input uses an INI-like structure:

```ini
[defaults]
arch=x86_64, os=rhel, os_version=10.0

[baseos_group_10.0 | type=baseos, description=base OS packages, os=rhel, os_version=10.0]
systemd, rpm, systemd, baseos
wget, rpm, wget, appstream

[slurm_custom_group | description=Slurm packages]
clustershell, rpm, clustershell, epel
papi, tarball, papi, https://example.com/papi-7.2.0.tar.gz
curl, image, docker.io/curlimages/curl, docker.io, 8.22.0

# Override one package source
doca_ofed, rpm_repo, doca-ofed, doca, arch=aarch64
```

### Group Header

```text
[group_key | key=value, key=value]
```

| Metadata | Description |
|----------|-------------|
| `type` | Group type; defaults to `group` |
| `description` | Human-readable description |
| `os` | OS name, normally `rhel` |
| `os_version` | OS version, for example `10.0` |

### Package Lines

| Type | Format | Example |
|------|--------|---------|
| `rpm` | `key, rpm, name, reponame` | `wget, rpm, wget, appstream` |
| `rpm_repo` | `key, rpm_repo, name, reponame` | `doca_ofed, rpm_repo, doca-ofed, doca` |
| `tarball` | `key, tarball, name, url` | `papi, tarball, papi, https://...` |
| `image` | `key, image, image_path, registry, tag[, digest=sha256:<hex>]` | `curl, image, docker.io/curlimages/curl, docker.io, 8.22.0` |
| `git` | `key, git, name, url, version` | `csi_powerscale, git, csi-powerscale, https://github.com/dell/csi-powerscale.git, v2.18.0` |
| `manifest` | `key, manifest, name, url` | `calico, manifest, calico-v3.32.1, https://raw.githubusercontent.com/.../calico.yaml` |
| `pip_module` | `key, pip_module, name` | `cffi, pip_module, cffi==1.17.1` |

Trailing overrides supported on package lines:

- `arch=x86_64` or `arch=aarch64`
- `os=rhel`
- `os_version=10.0`
- `digest=sha256:<64 hex>` (image lines only; pins the tag to that digest)

`rpm_repo` downloads the named package and its dependencies through DNF when
its effective Pulp policy is retained. Explicit `policy: never` is rejected;
other combinations that map to `streamed` use validation-only handling.

---

## Delete Input Format

List package keys under their group:

```ini
[baseos_group_10.0]
wget

[slurm_custom_group]
papi
```

Deletion behavior:

- Remove the package key from the specified group.
- Remove a package object when no group references it.
- Remove an empty group when appropriate.
- Warn and continue for a missing group or package key.

---

## Operation Reference

### Generate

```bash
ansible-playbook repo_manager.yml --tags catalog_generate \
  -e "input_file=/path/to/packages.txt" \
  -e "output_file=/path/to/catalog.json" \
  -e "catalog_name=my_catalog"
```

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `input_file` | Yes | -- | Text definition file |
| `output_file` | No | Configured catalog | Output JSON file |
| `catalog_name` | No | `default` | Catalog name and initial identifier |
| `force` | No | `false` | Allow replacement of an existing output |
| `validate_after` | No | `true` | Validate generated JSON |
| `default_arch` | No | `x86_64` | Default source architecture |
| `default_os` | No | `rhel` | Default source OS |
| `default_os_version` | No | `10.0` | Default source OS version |

Generate fails when the output exists unless `force=true`.

### Add

```bash
ansible-playbook repo_manager.yml --tags catalog_add \
  -e "input_file=/path/to/additions.txt" \
  -e "catalog_input=/path/to/source.json" \
  -e "output_file=/path/to/updated.json"
```

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `input_file` | Yes | -- | Add/update definitions |
| `catalog_input` | No | Configured catalog | Source catalog |
| `output_file` | No | Configured catalog | Output catalog |
| `validate_after` | No | `true` | Validate updated JSON |

Add uses upsert semantics, creates missing groups and avoids duplicate component
references.

### Delete

```bash
ansible-playbook repo_manager.yml --tags catalog_delete \
  -e "input_file=/path/to/removals.txt" \
  -e "catalog_input=/path/to/source.json" \
  -e "output_file=/path/to/updated.json"
```

The variables have the same source/output meaning as `catalog_add`.

### Validate

```bash
ansible-playbook repo_manager.yml --tags catalog_validate \
  -e "catalog_input=/path/to/catalog.json"
```

| Validation layer | Checks |
|------------------|--------|
| JSON schema | Required fields, types and patterns |
| Referential integrity | Functional layers -> groups -> packages |
| Business rules | Supported types and type-specific fields |
| Duplicate checks | Repeated component references |
| Warnings | Unreferenced groups or packages |

Validation does not modify the catalog.

When a schema is supplied, validation requires a readable schema file and
the `jsonschema` library in the Python environment running the catalog tool.
A missing library or missing/unreadable schema is an error; restore that
prerequisite and retry. Schema-requested add/delete operations reject the
change before writing, and schema-requested diffs reject it before producing
artifacts. Omitting the schema provides only the non-schema checks and must
not be described as schema validation.

An image without a `digest` is reported as a warning; a malformed `digest`
is an error.

### Image Digests

Every `packagetype: image` entry carries its readable `tag` and the immutable
`digest` that tag resolves to. Use the digest of the manifest list / OCI index
(the top-level manifest), so one value serves x86_64 and aarch64; single-arch
images use their only manifest.

Update procedure for an image:

1. Resolve the new tag to its digest (either command prints `sha256:<hex>`):

   ```bash
   regctl image digest registry.k8s.io/kube-apiserver:v1.35.2
   echo "sha256:$(skopeo inspect --raw docker://registry.k8s.io/kube-apiserver:v1.35.2 | sha256sum | cut -d' ' -f1)"
   ```

   Do not use `skopeo inspect --format '{{.Digest}}'`; depending on the skopeo
   version it can return a single-architecture digest.

2. Find every catalog that lists the image and update `tag` and `digest` in
   each one (a `catalog_add` tag change without a `digest=` override drops the
   old digest):

   ```bash
   grep -rl '"name": "registry.k8s.io/kube-apiserver"' src/main/samples
   ```

3. Run `catalog_validate` on each changed catalog (it rejects a malformed
   digest) and the Repo Manager unit tests (`RM_UT_349` fails if an image in a
   pinned catalog has no digest or one `name:tag` has different digests in
   different catalogs).

#### How Repo Manager uses the digest

Repo Manager mirrors a pinned image into Pulp by its `digest`, not by its
`tag`. The catalog digest decides what is downloaded, so a catalog keeps
working after the upstream registry moves the tag to another image, for as
long as the registry still serves the pinned digest. Images without a `digest`
are still mirrored by `tag`.

Syncing by digest needs pulp_container 2.28.0 or later, the first release that
accepts `sha256:` digests in a remote's `includes`. The default Pulp image
(pulpcore 3.123.1, pulp_container 2.30.1) meets this. A custom Pulp image used
with pinned catalogs must provide at least that version.

- The image's Pulp remote lists the pinned digest instead of the tag (Pulp
  syncs a `sha256:` include as that exact manifest). A remote created by an
  earlier release that still lists the pinned tag is changed to the digest on
  the next run, so a moved upstream tag can no longer be synced.
- The upstream tag is not checked before the sync. A digest the registry no
  longer serves fails the sync; the worker log names the digest and the
  registry, the image is reported `Failed`, and the other packages continue.
- After the sync, the pinned digest must be present for the target
  architecture. Repo Manager then sets the catalog `tag` on that digest in
  Pulp (`pulp container repository tag`) and publishes the distribution, so
  nodes that pull by tag receive the pinned image.
- An image is reused from Pulp only when its tag in Pulp points to the pinned
  digest and that digest serves the target architecture. A tag that points
  elsewhere (for example after an earlier tag sync) is set to the digest again.
- A malformed `digest` (not `sha256:` and 64 lowercase hex characters) fails
  the image before anything is downloaded.
- If the synced digest does not serve the target architecture, in the same
  run:
  - The Pulp repository version created by that sync is destroyed, so Pulp
    returns to its state before the sync. Other images, and tags of the same
    image that were already in Pulp, are not changed.
  - A digest that had no earlier copy in Pulp is removed from the image
    remote, and an image whose first sync failed is deleted from Pulp.
  - The image is reported `Failed` in `status.csv` and the group table, with
    the reason in the worker log and in `pulp_mirror_index.json`; the other
    packages of the context continue.
  - After every worker of the group has finished, Pulp orphan cleanup frees the
    disk space of the removed download.
  - At the end of the run, the images that failed digest verification are
    listed and `repo_manager.yml` fails.

  Correct the catalog digest (or the image's `architecture` sources) and
  rerun; only those images are processed again. If the automatic removal
  fails, the worker log says so; remove the image with
  `--tags cleanup_repos -e "cleanup_containers=<image>"` before rerunning.
- `pulp_mirror_index.json` records the digest of each pinned image, so changing
  only the digest of an existing tag re-mirrors that image on the next run.
- Pin each `name:tag` to one digest in the whole catalog, including entries
  for different OS versions. If the catalog lists one `name:tag` twice with
  different digests, both digests are mirrored and pullable by digest, but the
  tag in Pulp can point to only one of them. Each run then re-syncs and
  re-tags both entries, so a pull by plain tag gets whichever digest was
  tagged last (known limitation). A `name:tag` that is pinned in one entry and
  unpinned in another fails before any Pulp work, so pin every entry of an
  image or none.
- Image entries without a `tag` are rejected; a pinned image is published
  under its tag.

Pulp stores manifests unchanged, so `<image>@<digest>` pulled through the Pulp
mirror resolves to the same digest, and `<image>:<tag>` resolves to the pinned
digest.

---

## Catalog JSON Shape

```json
{
  "catalog": {
    "name": "example",
    "version": "1.0",
    "identifier": "example",
    "description": "Example RHEL catalog",
    "functionallayer": [
      {
        "name": "baseos_rhel_10_0_x86_64",
        "components": ["baseos_group_10.0"]
      }
    ],
    "groups": {
      "baseos_group_10.0": {
        "name": "baseos_group_10.0",
        "type": "baseos",
        "description": "Base OS packages",
        "components": ["systemd"],
        "os": "rhel",
        "os_version": "10.0"
      }
    },
    "packages": {
      "systemd": {
        "name": "systemd",
        "packagetype": "rpm",
        "sources": [
          {
            "architecture": "x86_64",
            "reponame": "baseos",
            "name": "rhel",
            "version": ["10.0"]
          }
        ]
      }
    }
  }
}
```

## Machine-readable catalog diffs

The `catalog_manager.py diff` command emits forward and reverse operation lists.
These are Omnia's custom patch format, not RFC 6902 JSON Patch. Apply them with
`catalog.differ.apply_patch`; generation verifies exact reconstruction in both
directions, including component ordering.

For an existing group or functional layer whose only change is its `components`
list, the engine emits `insert_component` and `remove_component` operations.
For example, appending `htop` to a three-member group produces this operation
(in addition to the separate package-definition `add`, if needed):

```json
{
  "op": "insert_component",
  "path": ["catalog", "groups", "admin_debug_group", "components"],
  "index": 3,
  "value": "htop"
}
```

Indices are zero-based and refer to the list **after all preceding operations**.
Insertion permits indices from zero through the current length. Removal requires
an existing index whose component equals `value`; otherwise application fails.
Operations must be applied in emitted order, not sorted or deduplicated. Reorders
use removal/insertion pairs; repeated values retain their positions and counts.
Functional-layer paths use `functionallayer_by_name` and the layer's name.

Whole-object `add`, `remove`, and `set` operations remain supported. New/deleted
groups or layers, package-definition changes, and changes to other group/layer
fields still use that format. Thus changing metadata together with components
can still produce a whole-object `set`. Reports count component edits as one
changed owner, not as added/deleted groups or layers.

Compatibility is reader-backward, not reader-forward: the updated reader accepts
old patches, but older readers must not consume the new component operations.
Upgrade patch consumers together with the generator. Apply a patch to its
matching source catalog; this is not a merge or an idempotent update protocol.
The source object is copied, so a failed application does not mutate it.

## Logging

Catalog operations write:

```text
<REPO_MANAGER_DATA_PATH>/log/catalog/catalog_manager.log
```

## Safe Workflow

1. Write the text input.
2. Generate or update a new output path when reviewing a major change.
3. Run `catalog_validate`.
4. Set `CATALOG_FILE_PATH` to the approved `.json` file.
5. Run Repo Manager `precheck`.
6. Run `download` and then `status`.

See [Content Configuration Guide](content-configuration-guide.md) for how catalog
sources map to repositories and registries.
