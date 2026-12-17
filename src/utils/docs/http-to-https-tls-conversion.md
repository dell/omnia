# Utils Domain — HTTP/TLS Communications Report & HTTPS + TLS-Verify Conversion Plan

> Scope: `src/utils` domain of Omnia (the OIM-side utilities collection).
> Goal of this document:
> 1. Enumerate **every network communication between components that uses HTTP(S)** in the utils domain.
> 2. Give the **detailed sequence flow** of each HTTP interaction.
> 3. **Verify the current TLS state** (where `validate_certs: false` / `tls: insecure` / unverified TLS is used today).
> 4. Provide a **detailed, staged plan to convert HTTP → HTTPS and move all TLS verification to `true`/`enabled`**, with sequence diagrams.

---

## 1. Executive Summary

The utils domain runs from the OIM (`localhost`, `connection: local`). Most of its work is local file I/O, SSH, and NFS. There are **four distinct HTTP(S)-based communication channels**, all belonging to **two flows**:

| # | Channel | Component (role) | Flow / tag | Transport | TLS verified **today**? |
|---|---------|------------------|------------|-----------|-------------------------|
| 1 | **iDRAC / Redfish API** | `iso_delivery` | `install_os` | HTTPS (443) | **NO** — `validate_certs: false` (hard-coded) |
| 2 | **Harbor Registry — Docker Registry V2 + Harbor REST API** | `validate_registry_connection` | `oci_image_ingest` | HTTPS (443) | **NO by default** — `validate_certs: {{ _oci_tls == 'enabled' }}`, default `oci_ingest_registry_tls: insecure` |
| 3 | **Harbor Registry — image pull (manifests/layers)** | `pull_oci_image` (`regctl`) | `oci_image_ingest` | HTTPS (443) | **NO by default** — session `regctl` config written with `tls: insecure` |
| 4 | **S3 / object store** | `precheck_oci_image_ingest`, `publish_s3_artifacts` (`s3cmd`) | `oci_image_ingest` | HTTP **or** HTTPS (from `~/.s3cfg`) | **Depends on `~/.s3cfg`** — may be `http` and/or `check_ssl_certificate = False` (not controlled in-repo) |

Key findings:

- **Nothing in utils speaks plaintext HTTP by design for the registry** — the config schema for the OCI registry already **enforces `registry_protocol: https`** (`oci_image_ingest_config.json` `enum: ["https"]`). So for channels #2 and #3 the "http→https" step is effectively already done at the protocol level; the real gap is **TLS certificate verification is disabled**.
- **iDRAC (channel #1) is already HTTPS** but verification is **unconditionally disabled** (`validate_certs: false`) in every task.
- **S3 (channel #4) is the only channel that can genuinely be plaintext HTTP**, because the scheme and cert-checking come from the operator-supplied `~/.s3cfg` (`use_https`, `check_ssl_certificate`, `check_ssl_hostname`).
- Non-HTTP channels (SSH to cluster nodes, SSH post-install verification, NFS mounts of ISO/backup shares) are **out of scope** for this report but noted in §3.6.

---

## 2. Component / Communication Map

```text
                         Utils Domain (runs on OIM, localhost)
                         ────────────────────────────────────

  install_os flow
  ───────────────
   iso_delivery ──(1) HTTPS GET /redfish/v1/Systems ─────────────► iDRAC / BMC
   iso_delivery ──(1) HTTPS virtual-media / boot / powerstate ───► iDRAC / BMC
                  (ansible.builtin.uri + dellemc.openmanage.*)        [validate_certs: false]

  oci_image_ingest flow
  ─────────────────────
   validate_registry_connection ─(2) HTTPS GET /v2/ ─────────────► Harbor Registry
   validate_registry_connection ─(2) HTTPS GET /api/v2.0/projects► Harbor Registry
                  (ansible.builtin.uri)        [validate_certs: oci_ingest_registry_tls == 'enabled']

   pull_oci_image ──(3) HTTPS manifest/digest/export ───────────► Harbor Registry
                  (regctl, REGCTL_CONFIG session file)   [regctl hosts[].tls = insecure]

   precheck_oci_image_ingest ─(4) derives endpoint from ~/.s3cfg
   publish_s3_artifacts ──────(4) s3cmd put/get/info/ls/del ────► S3 / object store
                  (s3cmd)                 [scheme + cert checks come from ~/.s3cfg]
```

---

## 3. Detailed HTTP(S) Communications

### 3.1 Channel #1 — iDRAC / Redfish (role `iso_delivery`, flow `install_os`)

**Purpose:** Deploy an OS to a bare-metal target by mounting the custom ISO as iDRAC virtual media over the BMC Redfish API, overriding boot to CD, and power-cycling the node.

**Endpoints & calls:**

| Step | File / line | Module | URL / target | TLS today |
|------|-------------|--------|--------------|-----------|
| Pre-flight reachability | <ref_snippet file="/root/late/omnia/src/utils/roles/iso_delivery/tasks/preflight_checks.yml" lines="58-70" /> | `ansible.builtin.uri` | `https://{{ target_bmc_ip }}/redfish/v1/Systems` | `validate_certs: false` |
| Eject existing media | <ref_snippet file="/root/late/omnia/src/utils/roles/iso_delivery/tasks/deploy_os.yml" lines="26-36" /> | `dellemc.openmanage.idrac_virtual_media` | `target_bmc_ip` | `validate_certs: false` |
| Insert ISO as media | <ref_snippet file="/root/late/omnia/src/utils/roles/iso_delivery/tasks/deploy_os.yml" lines="39-50" /> | `dellemc.openmanage.idrac_virtual_media` | `target_bmc_ip` | `validate_certs: false` |
| Boot override to CD | <ref_snippet file="/root/late/omnia/src/utils/roles/iso_delivery/tasks/deploy_os.yml" lines="52-64" /> | `dellemc.openmanage.idrac_boot` | `target_bmc_ip` | `validate_certs: false` |
| Power reset | <ref_snippet file="/root/late/omnia/src/utils/roles/iso_delivery/tasks/deploy_os.yml" lines="66-75" /> | `dellemc.openmanage.redfish_powerstate` | `baseuri: target_bmc_ip` | `validate_certs: false` |
| Eject media (cleanup) | <ref_snippet file="/root/late/omnia/src/utils/roles/iso_delivery/tasks/deploy_os.yml" lines="180-190" /> | `dellemc.openmanage.idrac_virtual_media` | `target_bmc_ip` | `validate_certs: false` |

**Authentication:** HTTP Basic (`force_basic_auth: true`) with `bmc_username` / `bmc_password` (collected credentials, `no_log: true`).

**Sequence flow (current state):**

```mermaid
sequenceDiagram
    autonumber
    participant OIM as OIM (iso_delivery)
    participant BMC as iDRAC / BMC (HTTPS 443)
    participant Node as Target node

    Note over OIM,BMC: TLS: validate_certs = false (cert NOT verified)
    OIM->>BMC: GET https://{bmc_ip}/redfish/v1/Systems (Basic auth)
    BMC-->>OIM: 200 OK (reachability confirmed)
    OIM->>BMC: idrac_virtual_media insert=false (eject)
    OIM->>BMC: idrac_virtual_media insert=true, image=NFS ISO
    OIM->>BMC: idrac_boot once -> cd (uefi)
    OIM->>BMC: redfish_powerstate ForceRestart
    BMC->>Node: Boot from virtual CD, run kickstart
    OIM->>Node: wait_for ssh :22 (down then up)
    OIM->>Node: ssh key verify (hostname / release)
    OIM->>BMC: idrac_virtual_media insert=false (cleanup)
```

**TLS verification status: DISABLED (hard-coded `validate_certs: false` on all six calls).**

---

### 3.2 Channel #2 — Harbor registry connection check (role `validate_registry_connection`, flow `oci_image_ingest`)

**Purpose:** Before pulling, validate that each configured registry is reachable, credentials work (Docker Registry V2 `/v2/` endpoint), and each required Harbor project/namespace is accessible (Harbor REST `/api/v2.0/projects/<ns>`).

**Endpoints & calls:**

| Step | File / line | Module | URL | TLS today |
|------|-------------|--------|-----|-----------|
| Build base URL | <ref_snippet file="/root/late/omnia/src/utils/roles/validate_registry_connection/tasks/registry.yml" lines="20-28" /> | `set_fact` | `{{ registry_protocol }}://{{ hostname }}:{{ port }}` (protocol enforced `https`) | — |
| V2 auth check | <ref_snippet file="/root/late/omnia/src/utils/roles/validate_registry_connection/tasks/registry.yml" lines="30-41" /> | `ansible.builtin.uri` | `{base}/v2/` | `validate_certs: "{{ _oci_tls == 'enabled' }}"` |
| Namespace/project check | <ref_snippet file="/root/late/omnia/src/utils/roles/validate_registry_connection/tasks/registry.yml" lines="63-78" /> | `ansible.builtin.uri` | `{base}/api/v2.0/projects/{ns}` | `validate_certs: "{{ _oci_tls == 'enabled' }}"` |
| Build regctl host entry | <ref_snippet file="/root/late/omnia/src/utils/roles/validate_registry_connection/tasks/registry.yml" lines="89-99" /> | `set_fact` | records `tls: _oci_tls` for channel #3 | — |

**Controlling variable:** `oci_ingest_registry_tls` — default **`insecure`** <ref_snippet file="/root/late/omnia/src/utils/roles/validate_registry_connection/defaults/main.yml" lines="19-25" />. Because `validate_certs` is `true` only when the value is exactly `enabled`, the **default behavior is TLS NOT verified**. The in-repo comment explicitly states the default is `insecure` "because the Harbor CA is not trusted on the OIM".

**Authentication:** HTTP Basic (`force_basic_auth: true`) with Vault-decrypted `registry_username` / `registry_password`.

**Sequence flow (current state):**

```mermaid
sequenceDiagram
    autonumber
    participant OIM as OIM (validate_registry_connection)
    participant Reg as Harbor Registry (HTTPS 443)

    Note over OIM,Reg: _oci_tls = oci_ingest_registry_tls (default "insecure")
    Note over OIM,Reg: validate_certs = (_oci_tls == "enabled") -> false by default
    loop each registry
        OIM->>Reg: GET {base}/v2/  (Basic auth)
        Reg-->>OIM: 200 / 401 / 403
        alt status == -1 and TLS error
            OIM->>OIM: fail (tls_fail_msg)
        end
        loop each namespace
            OIM->>Reg: GET {base}/api/v2.0/projects/{ns}
            Reg-->>OIM: 200 / 404 / 401 / 403
        end
    end
    OIM->>OIM: write session regctl.json (hosts[].tls = _oci_tls)
```

**TLS verification status: DISABLED by default (`insecure`).** Can be enabled today only by setting `oci_ingest_registry_tls: enabled` **and** trusting the Harbor CA on the OIM.

---

### 3.3 Channel #3 — Harbor image pull via `regctl` (role `pull_oci_image`, flow `oci_image_ingest`)

**Purpose:** Pin an image digest for the target platform, verify architecture, read the manifest for layer sizes, and export the pinned image to a local tar. Every `regctl` call talks to the Harbor registry over HTTPS using a **session-scoped config file** whose per-host `tls` field was populated by channel #2.

**Endpoints & calls (all `regctl`, `REGCTL_CONFIG={{ oci_ingest_regctl_config }}`):**

| Step | File / line | Command |
|------|-------------|---------|
| Pin digest | <ref_snippet file="/root/late/omnia/src/utils/roles/pull_oci_image/tasks/pin.yml" lines="39-52" /> | `regctl image digest <ref> --platform ...` |
| Inspect architecture | <ref_snippet file="/root/late/omnia/src/utils/roles/pull_oci_image/tasks/pin.yml" lines="64-79" /> | `regctl image inspect <pinned> ...` |
| Read manifest | <ref_snippet file="/root/late/omnia/src/utils/roles/pull_oci_image/tasks/export.yml" lines="22-35" /> | `regctl manifest get <pinned> ...` |
| Export layers | <ref_snippet file="/root/late/omnia/src/utils/roles/pull_oci_image/tasks/export.yml" lines="84-96" /> | `regctl image export <pinned> ...` |

**Session config source:** written by <ref_snippet file="/root/late/omnia/src/utils/roles/validate_registry_connection/tasks/main.yml" lines="31-36" /> as `{'hosts': oci_ingest_regctl_hosts}` where each host carries `tls: _oci_tls` (= `insecure` by default). `regctl`'s `tls` field accepts `enabled` / `insecure` / `disabled`; `insecure` performs TLS **without certificate verification**.

**Sequence flow (current state):**

```mermaid
sequenceDiagram
    autonumber
    participant OIM as OIM (pull_oci_image, regctl)
    participant Cfg as regctl.json (session, 0600)
    participant Reg as Harbor Registry (HTTPS 443)

    Note over Cfg: hosts[].tls = "insecure" (default) -> TLS, no cert verify
    OIM->>Cfg: REGCTL_CONFIG points here
    OIM->>Reg: regctl image digest (pin)
    Reg-->>OIM: digest
    OIM->>Reg: regctl image inspect (arch)
    Reg-->>OIM: architecture
    OIM->>Reg: regctl manifest get (layer sizes)
    Reg-->>OIM: manifest JSON
    OIM->>Reg: regctl image export -> image.tar
    Reg-->>OIM: image layers
```

**TLS verification status: DISABLED by default (`insecure`), inherited from channel #2.**

---

### 3.4 Channel #4 — S3 / object store via `s3cmd` (roles `precheck_oci_image_ingest`, `publish_s3_artifacts`, flow `oci_image_ingest`)

**Purpose:** Publish extracted boot artifacts (kernel, initramfs, rootfs.squashfs) plus an `ingest.json` marker to an S3 release prefix, verify sizes/SHA-256/ETags, set a public-read ACL on that prefix, and record the result.

**Endpoints & calls (all `s3cmd`, using `~/.s3cfg`):**

| Step | File / line | Command |
|------|-------------|---------|
| Derive S3 endpoint | <ref_snippet file="/root/late/omnia/src/utils/roles/precheck_oci_image_ingest/tasks/main.yml" lines="82-94" /> | derives `http`/`https` from `.s3cfg` `use_https` + `host_base` |
| Check `.s3cfg` present | <ref_snippet file="/root/late/omnia/src/utils/roles/precheck_oci_image_ingest/tasks/main.yml" lines="72-80" /> | `stat` |
| List existing objects | <ref_snippet file="/root/late/omnia/src/utils/roles/publish_s3_artifacts/tasks/check_existing.yml" lines="28-41" /> | `s3cmd ls s3://...` |
| Read marker / info | <ref_snippet file="/root/late/omnia/src/utils/roles/publish_s3_artifacts/tasks/check_existing.yml" lines="51-82" /> | `s3cmd get`, `s3cmd info` |
| Upload artifacts | <ref_snippet file="/root/late/omnia/src/utils/roles/publish_s3_artifacts/tasks/main.yml" lines="42-53" /> | `s3cmd put` |
| Verify / SHA check | <ref_snippet file="/root/late/omnia/src/utils/roles/publish_s3_artifacts/tasks/main.yml" lines="55-89" /> | `s3cmd info`, `s3cmd get | sha256sum` |
| Upload marker | <ref_snippet file="/root/late/omnia/src/utils/roles/publish_s3_artifacts/tasks/main.yml" lines="117-125" /> | `s3cmd put` |
| Public-read ACL | <ref_snippet file="/root/late/omnia/src/utils/roles/publish_s3_artifacts/tasks/main.yml" lines="146-156" /> | `s3cmd setacl --acl-public` |

**Controlling config:** `~/.s3cfg` (`oci_ingest_s3cfg_path`, default `$HOME/.s3cfg`). The scheme (`use_https = True/False`) **and** TLS verification (`check_ssl_certificate`, `check_ssl_hostname`) live entirely in this operator-provided file. The repo only **reads** `use_https` to compute a display endpoint; it does not enforce HTTPS or certificate checking.

**Sequence flow (current state):**

```mermaid
sequenceDiagram
    autonumber
    participant OIM as OIM (s3cmd)
    participant Cfg as ~/.s3cfg
    participant S3 as S3 / object store

    OIM->>Cfg: read use_https, host_base, check_ssl_*
    Note over Cfg,S3: scheme + cert verification entirely from .s3cfg (may be http / unverified)
    OIM->>S3: s3cmd ls (check existing)
    OIM->>S3: s3cmd put kernel / initramfs / rootfs
    OIM->>S3: s3cmd info / get (verify size + sha256 + etag)
    OIM->>S3: s3cmd put ingest.json (marker)
    OIM->>S3: s3cmd setacl --acl-public (release prefix)
```

**TLS verification status: UNCONTROLLED in-repo — depends on `~/.s3cfg`; may be plaintext HTTP and/or unverified TLS.**

---

### 3.5 End-to-end `oci_image_ingest` flow (channels #2 → #3 → #4)

```mermaid
sequenceDiagram
    autonumber
    participant OIM as OIM (ingest_oci_image.yml)
    participant Reg as Harbor Registry
    participant S3 as S3 / object store

    OIM->>OIM: precheck + project lock (reads .s3cfg endpoint)
    OIM->>OIM: collect_oci_image_ingest_credentials (Vault)
    rect rgb(240,240,240)
    Note over OIM,Reg: validate_registry_connection (channel #2)
    OIM->>Reg: GET /v2/ , GET /api/v2.0/projects/{ns}
    OIM->>OIM: write regctl.json (tls per registry)
    end
    loop each image mapping
        rect rgb(240,240,240)
        Note over OIM,Reg: pull_oci_image (channel #3)
        OIM->>Reg: regctl digest / inspect / manifest / export
        end
        OIM->>OIM: extract boot artifacts + build squashfs
        rect rgb(240,240,240)
        Note over OIM,S3: publish_s3_artifacts (channel #4)
        OIM->>S3: s3cmd put / verify / setacl
        end
    end
    OIM->>OIM: generate_build_status.yml
    OIM->>OIM: cleanup (remove regctl.json, release lock)
```

### 3.6 Non-HTTP channels (out of scope, listed for completeness)

- **SSH** — `log_collector` (cluster node log collection) and `iso_delivery` (post-install verification) use SSH (port 22). `log_collector` uses `ignore_unreachable`; `iso_delivery` uses `StrictHostKeyChecking=no` for the post-install check.
- **NFS** — `install_os` (custom ISO share) and `backup_oim_logs` (backup export) mount raw NFS. iDRAC virtual media also reads the ISO over NFS (`server:/path/file.iso`).
- These are **not HTTP** and are therefore not part of the HTTP→HTTPS conversion, but SSH host-key handling and NFS security are tracked separately.

---

## 4. Current TLS-Verify State — Verification Table

| Channel | Protocol enforced | Verify knob | Default value | Verified today? | Where to change |
|---------|-------------------|-------------|---------------|-----------------|-----------------|
| #1 iDRAC/Redfish | HTTPS (hard-coded `https://`) | `validate_certs` | `false` (literal) | **No** | `iso_delivery/tasks/{preflight_checks,deploy_os}.yml` |
| #2 Harbor V2/API | HTTPS (schema `enum: ["https"]`) | `validate_certs: _oci_tls == 'enabled'` | `oci_ingest_registry_tls: insecure` | **No** | `validate_registry_connection/defaults/main.yml` |
| #3 regctl pull | HTTPS | `regctl hosts[].tls` | `insecure` (from #2) | **No** | same variable as #2 |
| #4 S3 `s3cmd` | HTTP **or** HTTPS | `.s3cfg use_https` + `check_ssl_certificate`/`check_ssl_hostname` | operator-defined | **Unknown / uncontrolled** | `~/.s3cfg` (+ optional precheck) |

**Conclusion of verification:** three of four channels run with TLS certificate verification **disabled by default**; the fourth is **operator-dependent and may be plaintext**. The transport is already TLS for channels #1–#3; the conversion work is primarily **flipping verification on and establishing CA trust**, plus **enforcing HTTPS + verification for S3**.

---

## 5. Conversion Plan — HTTP → HTTPS and TLS Verify = true

### 5.1 Objectives

1. All four channels use **HTTPS**.
2. All four channels **verify the server certificate** (no `validate_certs: false`, no `tls: insecure`, no `check_ssl_certificate = False`).
3. Verification is **configurable** (so a lab can opt into insecure explicitly) but **defaults to secure**.
4. Clear, actionable **failure messages** telling the operator to trust the CA rather than silently proceeding.

### 5.2 Design principles

- **Introduce a single trust/verify posture per channel** driven by a variable, defaulting to secure:
  - `idrac_validate_certs: true`
  - `oci_ingest_registry_tls: enabled`
  - S3: require `use_https = True` and `check_ssl_certificate = True` in `.s3cfg` (validated by precheck).
- **Establish CA trust on the OIM first** (Harbor CA + iDRAC CA), because flipping verification on without trust will break every run. This is the gating prerequisite.
- **Ship CA bundle hooks** so modules/`regctl`/`s3cmd` can find the trust store (`ca_path` / system trust / `REQUESTS_CA_BUNDLE`).
- **Phase the rollout** behind variables so the change is reversible and testable per channel.

### 5.3 Staged plan

#### Stage 0 — Prerequisite: CA trust on the OIM (gating)

- Obtain and install the **Harbor registry CA** and **iDRAC CA** into the OIM system trust store (`/etc/pki/ca-trust/source/anchors/` + `update-ca-trust`, on RHEL-family).
- Confirm trust works out-of-band:
  - `curl https://<harbor-host>/v2/` (no `-k`) returns 401/200.
  - `curl https://<bmc-ip>/redfish/v1/Systems` (no `-k`) negotiates TLS.
- **Exit criteria:** both endpoints validate against the OIM trust store without `-k`.

#### Stage 1 — Channel #2 & #3: Harbor registry verification

- Change default in `validate_registry_connection/defaults/main.yml`:
  `oci_ingest_registry_tls: enabled` (keep `insecure` as an explicit opt-out for labs).
- Because `validate_certs` and the `regctl` host `tls` field both derive from `_oci_tls`, **this single change flips both #2 and #3** to verified.
- Optionally add `ca_path:` to the two `ansible.builtin.uri` tasks and a `regctl` host `regcert`/`ca` entry when a **custom (non-system) CA bundle** is used.
- Keep the existing `tls_fail_msg` guidance; update it so the primary remedy is "trust the CA" and `insecure` is clearly the fallback.
- **Test:** run `--tags oci_image_ingest` against a Harbor whose CA is trusted (expect success) and one that is not (expect clean `tls_fail_msg`).

#### Stage 2 — Channel #1: iDRAC/Redfish verification

- Introduce `idrac_validate_certs` (default `true`) and `idrac_ca_path` (optional) in `iso_delivery` defaults.
- Replace every literal `validate_certs: false` with `validate_certs: "{{ idrac_validate_certs }}"` and pass `ca_path`/`ca_path` where the module supports it:
  - `preflight_checks.yml` (the `ansible.builtin.uri` call)
  - `deploy_os.yml` (`idrac_virtual_media` ×3, `idrac_boot`, `redfish_powerstate`)
- Add a pre-flight failure message guiding the operator to trust the iDRAC CA or explicitly set `idrac_validate_certs: false` for a lab BMC with a self-signed cert.
- **Test:** `--tags install_os` against a BMC whose cert is trusted; verify all six calls succeed with verification on.

#### Stage 3 — Channel #4: enforce HTTPS + verification for S3

- Extend `precheck_oci_image_ingest` to **assert** on `.s3cfg`:
  - `use_https = True`
  - `check_ssl_certificate = True`
  - (recommended) `check_ssl_hostname = True`
- Fail the precheck with a clear message if any is missing/false (gate behind `oci_ingest_s3_require_tls: true`, default true, with an explicit lab opt-out).
- Document the required `.s3cfg` block in the role README / input docs.
- **Test:** run with a compliant `.s3cfg` (success) and a plaintext/unverified one (clean precheck failure).

#### Stage 4 — Cleanup, docs, CI

- Remove/replace every remaining `validate_certs: false` literal (grep gate in CI to prevent regressions).
- Update `docs/architecture.md`, role READMEs, and input sample comments to state the secure defaults and the CA-trust prerequisite.
- Add an ansible-lint/CI check: fail if `validate_certs: false`, `tls: insecure` default, or `check_ssl_certificate` is unasserted.

### 5.4 Target-state sequence diagrams

**Channel #1 (iDRAC) — after conversion:**

```mermaid
sequenceDiagram
    autonumber
    participant OIM as OIM (iso_delivery)
    participant Trust as OIM CA trust store
    participant BMC as iDRAC / BMC (HTTPS 443)

    Note over OIM,BMC: validate_certs = idrac_validate_certs (default true)
    OIM->>Trust: load iDRAC CA (+ optional idrac_ca_path)
    OIM->>BMC: GET /redfish/v1/Systems (TLS verified)
    alt certificate not trusted
        BMC--xOIM: TLS handshake fails
        OIM->>OIM: fail with "trust the iDRAC CA or set idrac_validate_certs=false"
    else trusted
        BMC-->>OIM: 200 OK
        OIM->>BMC: virtual-media / boot / powerstate (all TLS verified)
    end
```

**Channels #2 & #3 (Harbor) — after conversion:**

```mermaid
sequenceDiagram
    autonumber
    participant OIM as OIM (registry validate + regctl)
    participant Trust as OIM CA trust store
    participant Reg as Harbor Registry (HTTPS 443)

    Note over OIM,Reg: oci_ingest_registry_tls = enabled (default)
    OIM->>Trust: load Harbor CA (+ optional ca_path)
    OIM->>Reg: GET /v2/  (validate_certs = true)
    alt CA not trusted
        Reg--xOIM: TLS error
        OIM->>OIM: fail tls_fail_msg ("trust the CA ...")
    else trusted
        Reg-->>OIM: 200
        OIM->>Reg: GET /api/v2.0/projects/{ns} (verified)
        OIM->>OIM: write regctl.json (tls = enabled)
        OIM->>Reg: regctl digest/inspect/manifest/export (verified)
    end
```

**Channel #4 (S3) — after conversion:**

```mermaid
sequenceDiagram
    autonumber
    participant OIM as OIM (precheck + s3cmd)
    participant Cfg as ~/.s3cfg
    participant S3 as S3 / object store (HTTPS)

    OIM->>Cfg: assert use_https=True, check_ssl_certificate=True
    alt non-compliant .s3cfg
        OIM->>OIM: precheck fails (require HTTPS + cert verify)
    else compliant
        OIM->>S3: s3cmd put/get/info/ls (HTTPS, cert verified)
        S3-->>OIM: object data / metadata
    end
```

### 5.5 Risks & rollback

| Risk | Mitigation |
|------|------------|
| Flipping verify on before CA trust exists breaks every run | Stage 0 is a hard gate; Stages 1–3 ship behind variables defaulting secure but overridable |
| iDRAC/Harbor using self-signed certs in labs | Explicit per-channel opt-out (`idrac_validate_certs: false`, `oci_ingest_registry_tls: insecure`, `oci_ingest_s3_require_tls: false`) — opt-out, not default |
| Custom (non-system) CA bundles | Add `ca_path` / `REQUESTS_CA_BUNDLE` / `regctl` CA hooks in Stages 1–2 |
| Regression reintroducing `validate_certs: false` | CI grep gate in Stage 4 |

### 5.6 Per-file change checklist

- [ ] `roles/validate_registry_connection/defaults/main.yml` → `oci_ingest_registry_tls: enabled` (Stage 1)
- [ ] `roles/validate_registry_connection/tasks/registry.yml` → optional `ca_path` on both `uri` tasks (Stage 1)
- [ ] `roles/validate_registry_connection/tasks/main.yml` → optional CA field in regctl host entry (Stage 1)
- [ ] `roles/iso_delivery/defaults/main.yml` → add `idrac_validate_certs: true`, `idrac_ca_path` (Stage 2)
- [ ] `roles/iso_delivery/tasks/preflight_checks.yml` → `validate_certs: "{{ idrac_validate_certs }}"` (Stage 2)
- [ ] `roles/iso_delivery/tasks/deploy_os.yml` → replace 5× `validate_certs: false` (Stage 2)
- [ ] `roles/precheck_oci_image_ingest/tasks/main.yml` → assert `use_https`/`check_ssl_certificate` (Stage 3)
- [ ] `docs/architecture.md`, role READMEs, input samples → document secure defaults + CA prerequisite (Stage 4)
- [ ] CI lint gate against `validate_certs: false` / insecure defaults (Stage 4)

---

## 6. Appendix — Source references

- iDRAC pre-flight: <ref_file file="/root/late/omnia/src/utils/roles/iso_delivery/tasks/preflight_checks.yml" />
- iDRAC deploy: <ref_file file="/root/late/omnia/src/utils/roles/iso_delivery/tasks/deploy_os.yml" />
- Registry checks: <ref_file file="/root/late/omnia/src/utils/roles/validate_registry_connection/tasks/registry.yml" />
- Registry TLS default: <ref_file file="/root/late/omnia/src/utils/roles/validate_registry_connection/defaults/main.yml" />
- regctl session config: <ref_file file="/root/late/omnia/src/utils/roles/validate_registry_connection/tasks/main.yml" />
- regctl pull: <ref_file file="/root/late/omnia/src/utils/roles/pull_oci_image/tasks/pin.yml" />, <ref_file file="/root/late/omnia/src/utils/roles/pull_oci_image/tasks/export.yml" />
- S3 endpoint derivation: <ref_file file="/root/late/omnia/src/utils/roles/precheck_oci_image_ingest/tasks/main.yml" />
- S3 publish: <ref_file file="/root/late/omnia/src/utils/roles/publish_s3_artifacts/tasks/main.yml" />, <ref_file file="/root/late/omnia/src/utils/roles/publish_s3_artifacts/tasks/check_existing.yml" />
- Registry schema (https-only): <ref_file file="/root/late/omnia/src/utils/plugins/module_utils/input_validation/schema/oci_image_ingest_config.json" />
- OCI ingest playbook: <ref_file file="/root/late/omnia/src/utils/playbooks/ingest_oci_image.yml" />
