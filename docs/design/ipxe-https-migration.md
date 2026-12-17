# iPXE / Boot Chain: HTTP to HTTPS Migration (Orchestrator)

Scope: `src/orchestrator` (OpenCHAMI deployment and provisioning on the OIM).
Image build / MinIO / registry live in `image_build_manager` / `build_stream` and are
referenced only where the boot chain depends on them.

Legend used throughout: **[repo]** = verified in this repository, **[upstream]** = verified in
OpenCHAMI upstream sources (release v0.2.1, coresmd v0.7.0, ipxe-binaries), **[verify]** = must be
confirmed on a test node before relying on it.

---

## 0. TL;DR

- A node's boot touches four HTTP hops that nobody verifies: **iPXE -> bootscript**, **iPXE -> kernel/initrd (S3)**,
  **dracut -> rootfs (S3)**, **cloud-init -> metadata**.
- The iPXE binary already supports HTTPS (OpenCHAMI builds iPXE v2.0.0 with `DOWNLOAD_PROTO_HTTPS`),
  but it was **built without our CA**, so it can only verify public CAs. Our certs come from a private step-ca.
- The cheapest correct fix: **rebuild the iPXE binaries with our CA compiled in (`TRUST=`)**, serve them from the
  coresmd TFTP directory, add **one TLS 1.2 listener** to HAProxy (iPXE has no TLS 1.3), and flip the URLs to `https://`.
- Doing only that secures the **bootscript**. To remove `rd.noverifyssl` and secure cloud-init, the **same CA must also be in the OS image/initrd**,
  and MinIO must serve HTTPS. That has an **ordering problem** (section 6) and needs a decision.

---

## 1. Facts found in the code

| # | Fact | Evidence |
|---|---|---|
| 1 | Host port **8081 -> HAProxy :80**, host **8443 -> HAProxy :443**. Both boot-service and metadata-service are reached through HAProxy path routing, not directly. | [upstream] `haproxy.container`: `PublishPort=8081:80`, `PublishPort=8443:443`; [repo] `haproxy.cfg.j2:23-25,34-40` |
| 2 | DHCP hands iPXE the URL `http://<OIM>:8081/boot-service/bootscript` | [repo] `coredhcp/coredhcp.yaml.j2:11` |
| 3 | The iPXE binaries are **not built by Omnia**. They come from the `coresmd` container image (`/tftpboot`), downloaded from `OpenCHAMI/ipxe-binaries` (iPXE **v2.0.0**, HTTPS enabled, **no `TRUST=`**). | [upstream] coresmd `Dockerfile`, ipxe-binaries `Hydrunfile`; [repo] `openchami_coresmd_tag: v0.7.0` in `deploy_openchami/vars/main.yml` |
| 4 | Embedded iPXE script: `dhcp`, then `chain tftp://${root-path}:69/config.ipxe`. `config.ipxe` is `chain ${filename}` (the URL from DHCP). | [upstream] ipxe-binaries `config/init.ipxe`, `config/config.ipxe` |
| 5 | Kernel and initrd URLs and `root=live:` come from `s3_configurations.endpoint_url`. `rd.noverifyssl` is added only if that URL is already https. | [repo] `provision_common/templates/boot_svc/boot-svc.yaml.j2:2-9` |
| 6 | Sample S3 endpoint is `http://<ip>:9000` | [repo] `samples/*/build_status.yml` |
| 7 | cloud-init datasource is `ds=nocloud;s=http://<OIM>:8081/metadata-service/` | [repo] `provision_common/vars/main.yml:98`, `ms-defaults.yaml.j2:2` |
| 8 | HAProxy enforces **TLS 1.3 minimum** globally. It binds `:80` (plain) and `:443` (TLS, `strict-sni`) in one frontend, so every route is served on both. | [repo] `haproxy.cfg.j2:6,23-25` |
| 9 | The HAProxy cert is issued by step-ca (ACME) for `<cluster_name>.<cluster_domain>` and auto-renewed. | [repo] `ochami.yml` (`openchami-certificate-update`), `vars/main.yml` (`openchami_cert_renewal_*`) |
| 10 | coredhcp container uses `Network=host` and mounts only its config. The firewall opens `8443/tcp`, `8081/tcp`, UDP 67/68/69/123. | [upstream] `coresmd-coredhcp.container`; [repo] `vars/main.yml` |
| 11 | The orchestrator's own API clients (ochami CLI, `openchami_reconcile`) use **HTTPS :8443 with the CA**. This part is already fine. | [repo] `openchami_ca_cert_path` usage in `provision_common/tasks/*` |
| 12 | The image's initrd is built with `dracut --add 'dmsquash-live livenet network-manager'` and has no CA. | [repo] `vars/openchami_image_cmd.yml:21` |

Correction to earlier discussion: the shipped iPXE is v2.0.0, not v1.21.1, and v2.0.0 supports ECDHE, AES-GCM, X25519, P-256/P-384 and **ECDSA**. So the certificate does not have to be RSA. TLS 1.3 is still not supported by iPXE **[verify]**.

---

## 2. Current behaviour

### 2.1 Components and ports

```mermaid
flowchart LR
    subgraph NODE["Booting compute node"]
        FW["PXE firmware"]
        IPXE["iPXE v2.0.0<br/>HTTPS compiled in<br/>NO private CA"]
        DRACUT["dracut / initrd<br/>no CA"]
        CI["cloud-init in OS<br/>no step-ca root"]
    end

    subgraph OIM["OIM host (Podman, firewalld)"]
        subgraph HOSTNET["host network"]
            DHCP["coresmd-coredhcp<br/>DHCP 67 + TFTP 69<br/>serves /tftpboot iPXE binaries"]
            DNS["CoreDNS 53"]
        end
        HAP["HAProxy<br/>host 8081 -> :80 plain<br/>host 8443 -> :443 TLS1.3 only"]
        subgraph INT["private Podman networks"]
            BSS["boot-service :8081"]
            MS["metadata-service :8080"]
            SMD["SMD :27779"]
            TS["tokensmith :8080"]
            PG[("Postgres :5432")]
            STEP["step-ca / acme"]
        end
    end

    S3[("MinIO / S3 :9000<br/>from image_build_manager")]
    ADM["Admin: ochami CLI +<br/>Ansible openchami_reconcile"]

    FW -->|"DHCP + TFTP"| DHCP
    IPXE -->|"TFTP config.ipxe"| DHCP
    IPXE -.->|"HTTP 8081 bootscript"| HAP
    IPXE -.->|"HTTP kernel + initrd"| S3
    DRACUT -.->|"HTTP rootfs (noverifyssl if https)"| S3
    CI -.->|"HTTP 8081 /metadata-service/"| HAP
    HAP -.->|"HTTP"| BSS
    HAP -.->|"HTTP"| MS
    HAP -.->|"HTTP"| SMD
    HAP -.->|"HTTP"| TS
    BSS -.->|"HTTP"| SMD
    BSS -.->|"HTTP"| TS
    MS -.->|"HTTP"| TS
    SMD -.->|"sslmode=disable"| PG
    DHCP -->|"HTTPS 8443 + CA"| HAP
    DNS -->|"HTTPS 8443 + CA"| HAP
    ADM -->|"HTTPS 8443 + CA"| HAP
    STEP -.-> HAP

    linkStyle 2,3,4,5 stroke:#d00,stroke-width:3px
```

Red thick = node-facing plain HTTP (the problem). Thin dashed = container-private HTTP (low risk, see 2.3).
Solid = already TLS or non-HTTP.

### 2.2 Boot sequence today

```mermaid
sequenceDiagram
    autonumber
    participant N as Node firmware
    participant D as coresmd-coredhcp (DHCP+TFTP)
    participant I as iPXE v2.0.0 (stock)
    participant H as HAProxy :80 (host 8081)
    participant B as boot-service
    participant S as MinIO/S3
    participant M as metadata-service

    N->>D: DHCP discover/request (UDP 67)
    D-->>N: IP, DNS, TFTP server, ipxe-*.efi filename, root-path
    N->>D: TFTP get ipxe binary (UDP 69) - unauthenticated
    Note over I: embedded init.ipxe: DHCP again
    I->>D: TFTP get config.ipxe from root-path - unauthenticated
    D-->>I: DHCP filename = http://OIM:8081/boot-service/bootscript
    I->>H: HTTP GET /boot-service/bootscript (PLAIN)
    H->>B: HTTP (private network)
    B-->>I: iPXE script: kernel, initrd, root=live:http://S3/..., ds=nocloud;s=http://OIM:8081/...
    I->>S: HTTP GET kernel + initrd (PLAIN)
    Note over I: Linux + dracut start. rd.noverifyssl if S3 URL is https
    I->>S: dracut HTTP GET squashfs rootfs (PLAIN)
    Note over N: OS booted, cloud-init runs
    N->>H: HTTP GET /metadata-service/meta-data, vendor-data, user-data (PLAIN)
    H->>M: HTTP (private network)
    M-->>N: cloud-config (SSH keys, scripts, hostnames)
```

Step 5 shows why this matters: the bootscript tells the node which kernel to run and the kernel
command line. Anyone who can alter it gets code execution on every node. The cloud-init response contains
SSH keys and run-once scripts.

### 2.3 Inventory of HTTP and disabled verification in `src/orchestrator`

**A. Node-facing (the reason for this work)**

| Hop | From -> To | Today | Where |
|---|---|---|---|
| A1 | iPXE -> bootscript | HTTP :8081 | `coredhcp.yaml.j2:11` |
| A2 | iPXE -> kernel, initrd | HTTP :9000 | `boot-svc.yaml.j2:7-8` (value from build_status) |
| A3 | dracut -> rootfs | HTTP :9000 (or HTTPS + `rd.noverifyssl`) | `boot-svc.yaml.j2:9` |
| A4 | cloud-init -> metadata | HTTP :8081 | `vars/main.yml:98`, `ms-defaults.yaml.j2:2` |
| A5 | PXE firmware -> iPXE binary, `config.ipxe` | TFTP (no TLS possible on legacy) | coresmd |
| A6 | HAProxy plain listener | `bind :80` | `haproxy.cfg.j2:24` |

**B. Container-internal (private Podman networks, not published)**

| Link | Where |
|---|---|
| haproxy -> smd:27779, boot-service:8081, metadata-service:8080, tokensmith:8080 | `haproxy.cfg.j2:41-57` |
| boot-service / metadata-service -> tokensmith:8080, smd:27779 | `boot-service.yaml.j2:12,16`, `metadata-service.yaml.j2:8,15` |
| smd/tokensmith env (`SMD_URL`, `TOKENSMITH_ISSUER`, `JWKS`, `OIDC_PROVIDER=http://hydra:4444`) | `openchami.env.j2` |
| smd -> postgres `sslmode=disable` | `deploy_openchami/vars/main.yml:77` |
| HAProxy stats `*:8404` | `haproxy.cfg.j2:17` (not published by the quadlet) |

Recommendation: leave B alone. Converting it needs per-service certs and OpenCHAMI 0.2.1 support, and it is not reachable from nodes.
Document it as an accepted risk (private network, not published).

**C. Client-side verification turned off**

| Item | Where |
|---|---|
| `rd.noverifyssl` on kernel cmdline | `boot-svc.yaml.j2:9` |
| `validate_certs: false` (HEAD check of boot artifacts) | `orchestrator_validations/tasks/validate_image.yml:182` |
| `validate_certs: false` (iDRAC) | `idrac_pxe_boot/tasks/main.yml:28,54,62` |
| `validate_certs: false` (SMD publish) | `ib_ipv6_config/tasks/publish_smd.yml:37` (use the OpenCHAMI CA like other tasks) |
| `ssl.CERT_NONE` | `plugins/modules/bulk_discover_node_specs.py:281` |
| `--no-check-certificate`, `curl -k` | `hpc_tools/install_ucx.sh.j2:44`, `install_openmpi.sh.j2:48`, `slurm_config/templates/pull_benchmarks.sh.j2:85,90,105` |
| `--setopt=sslverify=0` | `vast/configure_vast_installation.sh.j2:44` |
| `regctl registry set --tls disabled` | `deploy_openchami/tasks/configs/regctl.yml:29` |
| `dnf install --nogpgcheck` for OpenCHAMI RPM; `haproxy_tag: latest`; `regctl .../latest/...` | `ochami.yml`, `vars/main.yml` |

---

## 3. Why we can't just change `http://` to `https://`

1. **Trust anchor.** The binary served by coresmd has no `TRUST=`, so iPXE only trusts its default public roots. iPXE has no writable cert store at runtime. Our HAProxy cert is from a private step-ca, so every HTTPS fetch would fail verification. The CA must be compiled into the iPXE binary.
2. **TLS version.** HAProxy requires TLS 1.3 (`haproxy.cfg.j2:6`). iPXE tops out at TLS 1.2 **[verify]**. The handshake would fail.
3. **Name and clock.** HAProxy uses `strict-sni`, so iPXE must connect by the FQDN that is in the cert (iPXE sends SNI). iPXE also checks cert dates against the node's RTC, so a bad BIOS clock breaks it.
4. **Later stages.** dracut and cloud-init also verify against the **OS** trust store, which does not contain the step-ca root. That is why `rd.noverifyssl` exists.
5. **Chain ownership.** The binary lives in the upstream coresmd image. Replacing it means mounting our own `/tftpboot` into the container.

---

## 4. Target behaviour

### 4.1 Components and ports

```mermaid
flowchart LR
    subgraph NODE["Booting compute node"]
        FW["PXE firmware"]
        IPXE["CUSTOM iPXE v2.0.0<br/>TRUST = Omnia/step-ca root<br/>HTTPS verified"]
        DRACUT["dracut / initrd<br/>CA baked in<br/>no rd.noverifyssl"]
        CI["cloud-init<br/>CA in image trust store"]
    end

    subgraph OIM["OIM host"]
        subgraph HOSTNET["host network"]
            DHCP["coresmd-coredhcp<br/>serves CUSTOM /tftpboot<br/>from host dir via drop-in"]
        end
        HAP["HAProxy<br/>8443 -> :443 TLS1.3 (API, unchanged)<br/>8444 -> :4433 TLS1.2 (NEW, nodes)<br/>8081 -> :80 plain REMOVED or redirect"]
        subgraph INT["private Podman networks (unchanged)"]
            BSS["boot-service"]
            MS["metadata-service"]
        end
    end

    S3[("MinIO / S3<br/>HTTPS (NEW)")]

    FW -->|"DHCP + TFTP (unchanged)"| DHCP
    IPXE ==>|"HTTPS 8444 bootscript"| HAP
    IPXE ==>|"HTTPS kernel + initrd"| S3
    DRACUT ==>|"HTTPS rootfs"| S3
    CI ==>|"HTTPS 8444 metadata"| HAP
    HAP -.-> BSS
    HAP -.-> MS
```

Thick = hops that become HTTPS with certificate verification.

### 4.2 Boot sequence after

```mermaid
sequenceDiagram
    autonumber
    participant N as Node firmware
    participant D as coresmd-coredhcp
    participant I as Custom iPXE
    participant H as HAProxy :4433 (host 8444, TLS1.2)
    participant B as boot-service
    participant S as MinIO (HTTPS)
    participant M as metadata-service

    N->>D: DHCP
    D-->>N: IP, DNS, TFTP, iPXE filename, filename=https://FQDN:8444/boot-service/bootscript
    N->>D: TFTP get custom iPXE (first hop, still TFTP)
    I->>D: TFTP get config.ipxe
    I->>H: TLS 1.2 handshake, SNI=FQDN, verify cert chain against embedded root
    I->>H: HTTPS GET /boot-service/bootscript
    H->>B: HTTP (private)
    B-->>I: script with https:// kernel, initrd, root=live:https://, ds=nocloud;s=https://FQDN:8444/...
    I->>S: HTTPS GET kernel + initrd (verified, embedded CA)
    Note over I: initrd contains CA, no rd.noverifyssl
    I->>S: dracut HTTPS GET rootfs (verified)
    N->>H: cloud-init HTTPS GET /metadata-service/... (verified with CA in image)
    H->>M: HTTP (private)
    M-->>N: cloud-config
```

### 4.3 Before / after per hop

| Hop | Before | After | Verified by |
|---|---|---|---|
| A1 bootscript | HTTP 8081 | HTTPS 8444 (TLS 1.2) | CA compiled into iPXE |
| A2 kernel, initrd | HTTP 9000 | HTTPS 9000 | CA compiled into iPXE (MinIO cert must chain to a trusted root) |
| A3 rootfs | HTTP / noverifyssl | HTTPS | CA inside initrd |
| A4 metadata | HTTP 8081 | HTTPS 8444 | CA in OS image |
| A5 TFTP | TFTP | TFTP (unchanged) | file perms plus checksum, see risk R1 |
| A6 `:80` | plain | removed (or redirect) | n/a |
| B internal | HTTP | HTTP (accepted) | private network |
| C verification off | off | on, with CA | per item |

---

## 5. How to implement

### 5.1 Build the iPXE binaries with our CA

Do this with the same recipe as upstream (`ipxe-binaries/Hydrunfile`), plus `TRUST=`. Pin the same iPXE tag (v2.0.0) and keep `init.ipxe`/`config.ipxe` unchanged, so the DHCP-driven chain keeps working.

```bash
git clone https://github.com/ipxe/ipxe.git && cd ipxe/src
git checkout v2.0.0
sed -i 's/#undef\tDOWNLOAD_PROTO_HTTPS/#define\tDOWNLOAD_PROTO_HTTPS/' config/general.h
cp /work/init.ipxe .          # same file as ipxe-binaries/config/init.ipxe
make EMBED=init.ipxe TRUST=/work/root_ca.crt -j"$(nproc)" \
     bin-x86_64-efi/ipxe.efi bin-x86_64-efi/snponly.efi bin-x86_64-pcbios/undionly.kpxe
make EMBED=init.ipxe TRUST=/work/root_ca.crt ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- \
     bin-arm64-efi/snp.efi bin-arm64-efi/snponly.efi
```

Notes:
- `TRUST=` accepts a comma-separated list. Use it to embed the step-ca root **and** the MinIO CA if they differ, and to embed a "next" root during rotation.
- Output file names must match what coresmd expects (`ipxe-x86_64.efi`, `snponly-x86_64.efi`, `undionly.kpxe`, `ipxe-arm64.efi`, `snponly-arm64.efi`, `ipxe-i386.kpxe`, `ipxe-i386.efi`, `ipxe-arm32.efi`) **[verify the list against the `/tftpboot` content of the coresmd v0.7.0 image]**. Only build the architectures the cluster uses (x86_64, aarch64 per the `*_aarch64` groups).
- Where to build: the root CA is created **per deployment** (step-ca on the OIM), so the binary is deployment-specific. Build it on the OIM during `deploy_openchami` in a podman build container (new task file, e.g. `tasks/configs/ipxe_build.yml`). Source must come from a pinned tag plus checksum, or from an internal mirror in air-gapped sites.
- Record `sha256sum` of every binary and the iPXE commit in the deployment log (SBOM / Black Duck triage).

### 5.2 Serve the custom binaries from coresmd

The coresmd image has the stock binaries in `/tftpboot`. The existing code already uses quadlet drop-ins (`ochami.yml:89-102`). Add a drop-in for the coredhcp container:

```ini
# /etc/containers/systemd/coresmd-coredhcp.container.d/99-ipxe.conf
[Container]
Volume=/etc/openchami/tftpboot:/tftpboot:ro,Z
```

The host directory must contain **all** files the stock directory has (binaries plus `config.ipxe`), because the mount shadows the whole directory. Copy `config.ipxe` from the image, or write the one-line file `#!ipxe` / `chain ${filename}`.

### 5.3 HAProxy: new TLS 1.2 listener for nodes

`haproxy.cfg.j2`, add (the global `ssl-min-ver TLSv1.3` is overridden per bind):

```haproxy
frontend openchami_nodes
  bind :4433 ssl crt /etc/haproxy/certs/ strict-sni ssl-min-ver TLSv1.2 ssl-max-ver TLSv1.2 \
       ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384
  option forwardfor
  acl PATH_boot-service     path_beg -i /boot-service/
  acl PATH_metadata-service path_beg -i /metadata-service/
  use_backend boot-service     if PATH_boot-service
  use_backend metadata-service if PATH_metadata-service
```

Why a separate listener (and not lowering the global minimum): the API on 8443 stays TLS 1.3 only, so the scanner exception is limited to one port that only exposes the two node-facing paths. It does not expose SMD or tokensmith.

Publish it. The RPM quadlet publishes only `8081:80` and `8443:443`, so add a drop-in:

```ini
# /etc/containers/systemd/haproxy.container.d/99-nodes.conf
[Container]
PublishPort=8444:4433
```

Firewall: add `8444` to `tcp_ports` in `deploy_openchami/vars/main.yml` (host-facing). It is not needed in `podman_zone_tcp_ports`.

Certificate: reuse the existing ACME cert in `haproxy-certs` (already auto-renewed). Confirm its key type **[verify]**: iPXE v2.0.0 handles RSA and ECDSA (P-256/P-384). Make sure the SAN has the FQDN nodes will use.

### 5.4 Change the URLs (single variable)

Introduce one variable (for example `boot_https_base_url: "https://{{ cluster_name }}.{{ cluster_domain }}:8444"`) in `deploy_openchami/vars/main.yml` and `provision_common/vars/main.yml`, then:

| File | Change |
|---|---|
| `deploy_openchami/templates/coredhcp/coredhcp.yaml.j2:11` | `ipxe_uri={{ boot_https_base_url }}/boot-service/bootscript` |
| `provision_common/templates/metadata_svc/ms-defaults.yaml.j2:2` | `base_url: "{{ boot_https_base_url }}/metadata-service"` |
| `provision_common/vars/main.yml:98` | `ds=nocloud;s={{ boot_https_base_url }}/metadata-service/` |
| `provision_common/templates/boot_svc/boot-svc.yaml.j2:9` | remove the `rd.noverifyssl` branch (after 5.6) |
| `haproxy.cfg.j2:24` | drop `bind :80`, or `http-request redirect scheme https` |

DNS: nodes reach the FQDN, so CoreDHCP must hand out a DNS server that resolves the OIM FQDN. The DHCP `dns` plugin already points to the OIM (CoreDNS). Confirm CoreDNS answers for `<cluster_name>.<cluster_domain>` **[verify]**. If not, add a record in `Corefile.j2`.

### 5.5 MinIO over HTTPS (needed for hops A2 and A3)

Owned by `image_build_manager`. Needed there:
- MinIO cert (SAN: FQDN, and `admin_nic_ip` if used) mounted at `/root/.minio/certs/{public.crt,private.key}`.
- `s3_configurations.endpoint_url` becomes `https://...:9000`. The orchestrator already follows whatever this value is (`boot-svc.yaml.j2:2-3`), so no orchestrator code change is needed except removing `rd.noverifyssl`.
- The MinIO cert must chain to a root embedded in iPXE (`TRUST=`) and present in the initrd.

### 5.6 Put the CA into the image and initrd

In `vars/openchami_image_cmd.yml`, before the `dracut` command in `base_image_commands`, install the CA and make dracut include it:

```yaml
base_image_commands:
  - "cp /tmp/boot_ca.crt /etc/pki/ca-trust/source/anchors/ && update-ca-trust extract"
  - "dracut --add 'dmsquash-live livenet network-manager' --install '/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem /etc/pki/tls/certs/ca-bundle.crt' --kver ... -N -f ..."
```

[verify] that the initrd's curl (livenet/url-lib) reads `/etc/pki/tls/certs/ca-bundle.crt`. Test by booting with `rd.noverifyssl` removed and confirming the rootfs download succeeds, and fails with a wrong CA.
The same anchors step also makes cloud-init trust `https://<FQDN>:8444`. The image already copies `pulp_webserver.crt` into anchors in many `ms-group-*` templates, so the pattern exists.

### 5.7 Clean-up of disabled verification (same release)

See table 2.3-C. Use `validate_certs: true` plus `ca_path` where the target is our CA (`validate_image.yml:182`, `publish_smd.yml:37`), a configurable BMC CA for iDRAC (`idrac_pxe_boot`, `bulk_discover_node_specs.py:281`), and `--cacert` with the Pulp cert already copied to nodes for `install_ucx`, `install_openmpi`, `pull_benchmarks`.

---

## 6. Key design decision: where does the CA come from, and when?

Problem: the step-ca root is created **inside `deploy_openchami`**, but the OS image (which needs the CA in its initrd) is built by `image_build_manager`, which **runs before** the orchestrator (see comment in `configs/main.yml`). The same applies to the MinIO cert. So the image is built before the CA exists.

| Option | How | Pros | Cons |
|---|---|---|---|
| **1. One Omnia-owned boot CA (recommended)** | Generate a CA once at the prepare stage (same pattern as the OpenLDAP and Pulp CAs). Use it to issue the MinIO cert and the node-facing HAProxy cert, embed it in iPXE and in the image. | Stable root, image build and orchestrator agree, easy rotation story | Node-facing HAProxy listener uses a cert from this CA, not step-ca ACME (own renewal task) |
| 2. Reuse step-ca root | Run the image build after OpenCHAMI deploy, or copy the root out of step-ca and rebuild images if it changes | No second CA | Reorders domains; a re-deployed OIM changes the root, so iPXE and all images need rebuilding |
| 3. Phase it | Phase 1: HTTPS only for bootscript (iPXE only needs the CA). Phase 2: images, MinIO, cloud-init | Quick scanner win for the first hop | Kernel, rootfs, metadata stay HTTP until phase 2 |

Recommendation: option 1 for production. If that is too large for this release, ship phase 1 of option 3 and be explicit that A2, A3, A4 are still open.

---

## 7. Rollout and tests

Phases:
1. Build pipeline for iPXE (5.1) and custom `/tftpboot` mount (5.2), still serving HTTP. Proves the binary boots.
2. HAProxy TLS 1.2 listener (5.3) and bootscript over HTTPS (A1).
3. CA in image/initrd and MinIO HTTPS (5.5, 5.6): A2, A3, A4. Remove `rd.noverifyssl`.
4. Remove HAProxy `:80`, clean up section 2.3-C items.

Test matrix (each on UEFI x86_64, legacy BIOS if used, aarch64 if used):
- Boots end to end over HTTPS.
- **Negative tests (prove verification is on):** wrong FQDN in URL, cert from an unknown CA, expired cert, wrong RTC. Each must fail the boot.
- `tcpdump` on the admin NIC during a boot: no plain HTTP to 8081 or 9000, only TFTP and DHCP at the start.
- Cert renewal: renew the HAProxy cert and re-boot a node without rebuilding iPXE (root unchanged).
- Large initrd download time over iPXE TLS (iPXE crypto is slower than Linux), compare with HTTP baseline.
- Rollback: keep the stock `/tftpboot` and a flag to re-enable `:80` during the pilot.

---

## 8. Risks and what we accept

| # | Risk | Mitigation |
|---|---|---|
| R1 | The first hop (DHCP + TFTP) cannot be TLS on legacy PXE. DHCP and TFTP are unauthenticated, so someone on the provisioning L2 could supply a different iPXE binary or DHCP `filename`. | Isolate the provisioning VLAN, restrict DHCP/TFTP at the switch (DHCP snooping), protect `/etc/openchami/tftpboot` (0755 root), record binary checksums. For UEFI sites, UEFI HTTPS Boot with the CA enrolled in firmware closes this later (BMC-specific). |
| R2 | TLS 1.2 listener may be flagged by scanners. | One port, AEAD ciphers only, no admin paths. Document as required because iPXE has no TLS 1.3 [verify]. |
| R3 | The iPXE binary is deployment-specific and now owned by Omnia. | Automated, pinned build with recorded checksums; rebuild on CA rotation or iPXE CVE. |
| R4 | The cert is by FQDN and DNS must work in the pre-OS environment. | Test DNS from iPXE; fallback record in CoreDNS. |
| R5 | Clock skew on nodes. | Backdated, long-validity leaf (or short renewals with a wide grace window); NTP is already served from the OIM. |
| R6 | Internal HTTP between containers (2.3-B) stays. | Accepted: unpublished, private networks. Record as a documented exception. |

---

## 9. Items still to verify before coding

1. Exact DHCP reply for iPXE clients from coresmd (that `filename` is built from `ipxe_uri`). Capture one boot with `tcpdump`.
2. List of file names in `/tftpboot` of `ghcr.io/openchami/coresmd:v0.7.0` (`podman run --rm ... ls /tftpboot`).
3. HAProxy cert key type and SAN for the ACME cert.
4. iPXE v2.0.0 TLS version limit (expected TLS 1.2).
5. Whether the initrd's curl uses `/etc/pki/tls/certs/ca-bundle.crt` (section 5.6).
6. Which CA option from section 6 the team picks.
