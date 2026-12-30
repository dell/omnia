# custom_ipxe

Builds iPXE with the Omnia cluster root CA embedded as its TLS trust anchor and
serves the binaries from the CoreSMD TFTP root, so PXE clients verify the HTTPS
boot listener and MinIO.

## What It Does

1. Requires the cluster root CA (`./omnia.sh --setup-pki`)
2. Clones upstream `OpenCHAMI/ipxe-binaries` (tag `v0.3.0`), rejects the clone unless `HEAD` is
   the pinned commit, and runs its `Hydrunfile` in a `debian` container pinned by digest with
   `IPXE_TRUST_CA` set to the root CA and, when PowerScale is the boot store, every CA of the
   verified PowerScale bundle (`$OMNIA_DATA_PATH/pki/external/powerscale/ca.crt`, written by
   image_build_manager), one certificate per file as upstream requires. No other anchor is embedded.
3. Stages the archive as a **new release directory** (`$OMNIA_DATA_PATH/pki/ipxe/releases/<build fingerprint>`):
   it is extracted into a fresh staging directory, every expected binary must be present and
   non-empty, and the archive may not contain absolute or `..` paths. Files of an earlier build are
   never reused, and the directory is renamed into place only after validation.
4. Verifies the cluster root CA (and every PowerScale CA, `--extra-fp`) in **every** served binary
   and on every run. The fingerprint must be
   embedded in each EFI image, and the LZMA-compressed BIOS `.kpxe` images are decompressed and
   checked too. The BIOS policy is strict: every `.kpxe` must embed the current root. The only
   exception is the explicitly named `undionly.kpxe`, which the upstream build links without a TLS
   stack; it is accepted without the root only when it is positively identified as that image (its
   payload carries the `undionly` driver name) and shows no TLS indicator at all (several independent
   strings, not just one), so a stale or stock TLS-capable image can never pass.
5. Points CoreSMD at the new release with a Quadlet drop-in and restarts it when it is not already
   serving that release; the deployment fails if CoreSMD is not active or the release is not
   mounted in the running container. Older releases are removed only after that check.

The build is skipped when the release for the current inputs (root CA, PowerScale CA bundle, iPXE
version, repo, commit, build image, offline tarball) already exists and is complete. The role also
runs during provisioning (`orchestrator_common/verify_powerscale_boot_store.yml`), so a PowerScale CA
configured after the OpenCHAMI deployment is embedded before any node boots from PowerScale.
Orchestrator cleanup removes the build directory, all releases and the drop-ins.

## Mirrors and air-gapped installs

- Mirrors: override the source and image on the command line, for example
  `-e ipxe_binaries_repo=<mirror url> -e ipxe_build_image=<mirror>/library/debian@sha256:<digest>`.
  The commit and image digest checks still apply. The build itself still downloads packages and
  the iPXE sources from the internet or from mirrors reachable from the container.
- Air-gapped: build `ipxe.tar.gz` on a connected host with the same `Hydrunfile` and
  `IPXE_TRUST_CA` set to this cluster's `cluster-root-ca.crt` (plus one file per certificate of
  `pki/external/powerscale/ca.crt`, comma-separated, when PowerScale is the boot store), copy it to the OIM and run the
  deployment with `-e ipxe_offline_tarball=/path/to/ipxe.tar.gz -e ipxe_offline_tarball_sha256=<sha256sum of the tarball>`.
  Record the checksum on the build host when you create the tarball; the deployment refuses a tarball
  whose SHA-256 differs, so the whole archive (not only its trust anchor) is the one you built. Nothing is downloaded or built on
  the OIM, and the tarball is rejected unless it embeds the current root CA. Rebuild and copy the
  tarball whenever the root CA is recreated.

## Requirements

- Podman, and network access to GitHub and Docker Hub for the first online build (not needed with `ipxe_offline_tarball`)
- OpenCHAMI deployed (the CoreSMD Quadlet must exist)

## Role Variables

See `vars/main.yml`: `ipxe_binaries_repo`, `ipxe_binaries_ref`, `ipxe_binaries_commit`, `ipxe_version`, `ipxe_build_image`, `ipxe_offline_tarball`.

## Example Playbook

```yaml
- name: Build and stage custom iPXE
  hosts: oim
  roles:
    - role: custom_ipxe
```
