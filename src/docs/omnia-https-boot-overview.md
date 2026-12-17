# Omnia HTTPS Boot - Architecture Overview

Scope: Image Build Manager (IBM), Orchestrator, and the OpenCHAMI
`ipxe-binaries` contribution.

---

## 1. Summary

- One CA per cluster: "Omnia Cluster Root CA".
- Each HTTPS server presents its own **leaf** certificate.
- Every client trusts only the **CA** certificate.
- No HTTP. No "skip verification". `rd.noverifyssl` is removed.

**Rule:** servers present leaf certificates; clients trust the CA certificate.

---

## 2. Certificates (CA or leaf?)

Everything lives under `$OMNIA_DATA_PATH/pki/` (default `/opt/omnia/pki/`).

- The **root CA** is generated only by the **main domain**
  (`src/main/pki`, `./omnia.sh --setup-pki`, also run by `./omnia.sh -s`).
  See `src/main/docs/omnia-pki.md`.
- Image Build Manager and Orchestrator issue **only leaf** certificates from
  that root (`cluster_leaf_certs` role in each domain). They never create a root.

| File | Type | Key / validity | Used by |
|---|---|---|---|
| `ca/cluster-root-ca.crt` | **CA** (`CA:TRUE`) | RSA 4096, 10 years | iPXE, node image, initramfs, OIM trust store |
| `ca/cluster-root-ca.key` | CA private key | `0600`, in a `0700` dir | Stays on the OIM only |
| `minio/minio.crt` | **Leaf** (`serverAuth`) | RSA 3072, 5 years | MinIO `:9000` (issued by IBM) |
| `registry/registry.crt` | **Leaf** (`serverAuth`) | RSA 3072, 5 years | OCI registry `:5000` (issued by IBM) |
| `boot/boot.crt` | **Leaf** (`serverAuth`) | RSA 3072, 5 years | HAProxy boot listener `:8082` (issued by Orchestrator) |

Key facts:

1. Leaves are signed by the root CA.
2. Each leaf is valid for: OIM FQDN, short hostname, admin IP, `localhost`, `127.0.0.1`.
3. "Valid from" is set 24 hours in the past, so a node with a wrong hardware clock still accepts the certificates.
4. Each server sends **leaf + root** (full chain).
5. A full chain means iPXE never downloads extra certificates from the internet.
6. Only **public** certificates are distributed.
7. Private keys never leave the OIM.

---

## 3. Image Build Manager (build time)

### Step 0 - Root CA (main domain, `./omnia.sh -s` / `--setup-pki`)
1. Generate the root CA (idempotent; never regenerated while it exists).
2. Copy the root to `/etc/pki/ca-trust/source/anchors/omnia-cluster-ca.crt`.
3. Run `update-ca-trust extract`.
4. Result: OIM tools (curl, s3cmd, regctl) verify Omnia services by default.

### Step 1 - Issue the IBM leaves (`cluster_leaf_certs`)
1. Fail with an action message if the main-domain root is missing.
2. Issue the `minio` and `registry` leaves from the root.
3. A leaf is reissued when it is missing, no longer verifies against the
   current root (for example after a new root), its SANs change, or it expires
   within 30 days.

### Step 2 - MinIO over HTTPS (`deploy_minio`)
1. `public.crt` = MinIO leaf + root.
2. `private.key` = MinIO leaf key.
3. MinIO serves HTTPS on `:9000`.
4. s3cmd config uses HTTPS with certificate checks on.

### Step 3 - Registry over HTTPS (`deploy_registry`)
1. The registry presents `registry-fullchain.crt` (leaf + root).
2. It serves HTTPS on `:5000`.

### Step 4 - Builder container trusts the CA (`build_os_images`)
The image builder runs in its own container, so it needs the CA too.

1. Registry push/pull: the root is placed at
   `/etc/containers/certs.d/<registry>:5000/ca.crt`.
2. MinIO upload: `SSL_CERT_FILE` and `AWS_CA_BUNDLE` point at the OIM CA bundle.
3. Registry publish uses `tls-verify: true`.

### Step 5 - Bake the CA into the node image
1. Copy the root to `/etc/pki/ca-trust/source/anchors/omnia-cluster-ca.crt`.
2. Run `update-ca-trust extract`.
3. Add the CA bundle to the initramfs (dracut config file).
4. Regenerate the initramfs.
5. The compute image is built on top of the base image, so it inherits the CA.

---

## 4. Why the certificate goes into the node image

1. iPXE checks only what iPXE downloads: boot script, kernel, initrd.
2. Once the kernel starts, iPXE is gone.
3. Two more HTTPS downloads then happen inside the node OS:

| Who | Downloads | From |
|---|---|---|
| dracut (initramfs) | root filesystem (`root=live:https://<minio>:9000/...`) | MinIO |
| cloud-init (booted OS) | node metadata (`https://<oim>:8082/metadata-service/`) | Boot listener |

4. Both use the **OS trust store**, not iPXE.
5. dracut runs before the real root filesystem exists, so the CA must be **inside the initramfs**.
6. Without the CA in the image, the only option is `rd.noverifyssl` (no verification).

Which certificate: **the CA certificate, not a leaf.**

- One CA covers all Omnia services.
- Replacing a leaf does not require rebuilding images.
- It is public data. No private key goes into the image.

---

## 5. Orchestrator (deploy time)

### Step 1 - TLS 1.2 boot listener (HAProxy `:8082`)
0. The orchestrator `cluster_leaf_certs` role issues the `boot` leaf from the
   main-domain root (deploy phase, before OpenCHAMI starts).
1. iPXE supports only TLS 1.2.
2. The main OpenCHAMI endpoint (`:443`) requires TLS 1.3.
3. So a separate listener runs on `:8082`.
4. It presents the **boot leaf** (`boot.pem`).
5. It allows TLS 1.2 only, with AES-GCM ciphers.
6. It serves only `/boot-service/` (iPXE scripts) and `/metadata-service/` (cloud-init).

### Step 2 - HTTPS addresses everywhere
1. DHCP gives `ipxe_uri=https://<oim>:8082/boot-service/bootscript`.
2. Boot entries point to `https://<minio>:9000/...` for kernel, initrd, rootfs.
3. cloud-init uses `https://<oim>:8082/metadata-service/`.
4. `regctl` runs with TLS enabled.

### Step 3 - Build custom iPXE (`custom_ipxe`)
1. Clone the `ipxe-binaries` repo.
2. Copy the cluster root CA into the clone.
3. Run the repo's own `Hydrunfile` in a `debian:bookworm` container.
4. Pass `IPXE_TRUST_CA=<cluster root CA>`.
5. Pin iPXE `v2.0.0`, the same version coresmd ships.
6. Repo `https://github.com/OpenCHAMI/ipxe-binaries.git`, tag `v0.3.0` (contains PR #5).
7. Rebuild only when the CA, iPXE version, or repo/ref changes.

### Step 4 - Serve the custom iPXE
1. Extract the binaries to `/opt/omnia/pki/ipxe/tftpboot/`.
2. Mount that folder over coresmd's `/tftpboot` (systemd drop-in file).
3. coresmd itself is not modified.

---

## 6. Boot sequence (who checks which certificate)

| # | Client | Server | Server sends | Checked with | Gets |
|---|---|---|---|---|---|
| 1 | Firmware | coresmd (DHCP/TFTP) | none (TFTP) | n/a | custom iPXE + `ipxe_uri` |
| 2 | iPXE | HAProxy `:8082` | boot leaf + root | root CA embedded in iPXE | boot script |
| 3 | iPXE | MinIO `:9000` | MinIO leaf + root | root CA embedded in iPXE | kernel + initrd |
| 4 | dracut | MinIO `:9000` | MinIO leaf + root | CA bundle in initramfs | root filesystem |
| 5 | cloud-init | HAProxy `:8082` | boot leaf + root | OS trust store | metadata |

- Steps 2-3: checked by **iPXE**.
- Steps 4-5: checked by the **node OS**.
- Every HTTPS step is verified.

---

## 7. OpenCHAMI contribution (ipxe-binaries PR #5)

PR: https://github.com/OpenCHAMI/ipxe-binaries/pull/5

### The problem
1. iPXE has no OS trust store.
2. It can trust a private CA only if the CA is compiled in.
3. OpenCHAMI's official binaries trust only iPXE's public root.
4. So they reject Omnia's certificates.
5. Before this PR, Omnia had its own iPXE build script.

### The contribution
1. New optional setting: `IPXE_TRUST_CA` (comma-separated PEM files).
2. The listed CAs are compiled in as trusted roots.
3. The built-in `ca.ipxe.org` fallback is emptied.
4. An admin can still set iPXE's `crosscert` option (e.g. an internal mirror).
5. Input checks - each file must:
   - exist;
   - contain exactly one certificate;
   - be a **CA** certificate (`CA:TRUE`). Leaf certificates are rejected.
6. Output checks - after the build:
   - the requested CA is embedded;
   - iPXE's public root is gone;
   - `ca.ipxe.org` is gone.
7. New CI job `build-trust-ca` tests this mode.
8. Releases are published only after that job passes.
9. Not set = build is exactly as before.

### Documented tradeoff
1. The listed CAs **replace** iPXE's public root.
2. Such a binary trusts only our CA(s).
3. This is correct for a closed provisioning network.

### Review status
1. Two rounds of changes requested by an OpenCHAMI maintainer (synackd).
2. All addressed.
3. **Approved.**
4. Commits signed off by Sowjanya; DCO check passes.
5. **Merged** on 2026-12-14 (`0f3702f`) and released in **`v0.3.0`**.

---

## 8. How Omnia uses the contribution

| | Before | Now |
|---|---|---|
| Build script | Omnia's own `build_ipxe.sh` (deleted) | OpenCHAMI `Hydrunfile` + `IPXE_TRUST_CA` |
| Repo | n/a | `OpenCHAMI/ipxe-binaries` |
| Ref | n/a | release tag `v0.3.0` |

Set in `src/orchestrator/roles/custom_ipxe/vars/main.yml`
(`ipxe_binaries_repo`, `ipxe_binaries_ref`).

### Why `custom_ipxe` is still needed after the merge
1. The cluster CA is created when each cluster is deployed.
2. OpenCHAMI cannot ship binaries that trust a CA that does not exist yet.
3. So Omnia must still build iPXE with its own CA and serve it via coresmd.
4. The PR removes Omnia's build **script**, not the build **step**.

### Which certificate goes into iPXE
**The CA certificate. Never a leaf.**

1. iPXE trusts a server if its chain leads to an embedded root.
2. One CA covers the boot listener and MinIO.
3. Leaves can be replaced without rebuilding iPXE.
4. The upstream build rejects leaf certificates anyway.

---

## 9. Prebuilt-image mode (customer-hosted images)

1. Set `image_source: prebuilt`.
2. Set `prebuilt_image_ca: [<customer CA file>]`.
3. Put the customer's S3/MinIO URLs in `build_status.yml`.
4. iPXE embeds **two** CAs:
   - Omnia root (boot listener);
   - customer CA (customer kernel/initrd).
5. The customer CA is added to the OIM trust store (for URL validation).
6. The customer image must trust its own S3 endpoint (rootfs download).
7. Open requirement: the customer image must also trust the Omnia root, so cloud-init can verify Omnia's metadata service.

---

## 10. Open items for approval

1. Done: Omnia builds from the OpenCHAMI repo, pinned to tag `v0.3.0`.
2. CA private key: back it up and restrict access. Whoever holds it can issue certificates the nodes will trust.
3. Lifetime: root 10 years, leaves 5 years, no revocation (CRL/OCSP). Acceptable for a closed network. Document rotation later.
4. Prebuilt mode: resolve the metadata trust requirement (section 9, item 7).
