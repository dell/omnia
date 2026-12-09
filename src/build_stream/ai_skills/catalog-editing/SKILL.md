---
name: catalog-editing
description: Applies single-catalog edits (add/remove packages, pin versions, correct metadata) with correct section placement and impact gating. Use when modifying existing Omnia catalogs with validation and compatibility checks.
---

Before starting, read `../shared/skill_scope.md` and use only this bundle's
companion skills and shared instructions.

## Purpose

Apply an operator-requested single-catalog change — "add curl to the
base-os catalog," "remove nvidia-driver from gpu-compute," "pin RHEL to
10.2" — with the change landing in the correct group/package section,
consistent metadata, and the rest of the catalog untouched
(FR-1.2, AC-005). Every
edit this skill applies is gated by
`src/build_stream/ai_skills/catalog-editing/references/pre_edit_gate.md` —
there is no "apply an edit" path here that skips it (FR-6.1).

## Write-Path Boundary (NFR-2, Req-SEC-I-1/I-4)

**Only ever write to a catalog file under the known catalog repository
root** (`src/main/samples/catalogs/**/*.json` — recursively, at whatever
depth the shipped catalog topology actually uses today: the
`rhel/<os_version>/*.json` and `hybrid/*.json` trees — or the exact path the
operator explicitly names within that tree). Never assume a fixed directory
depth; the boundary is the repository root itself, not any one level
beneath it. This is now a
**code-level control, not just an instruction**: always pass
`--catalog-root src/main/samples/catalogs` to every `catalog_manager.py
add`/`delete` invocation (see the Procedure and Worked Example below).
`catalog_io.resolve_and_validate_catalog_path()` resolves the write
target to an absolute, symlink-free path — following symlinks in the
destination's parent directories *and* the leaf itself — and rejects the
write (nothing is written, `add`/`delete` return exit code 1) if that
resolved path falls outside the given root, whether the escape is an
absolute path elsewhere on the filesystem, a relative path containing
`..`, or a symlink that redirects into it. The write itself is then an
atomic temporary-file replacement (`os.replace()`) within the validated
directory, so an interrupted write never leaves a truncated catalog file
on disk. Never omit `--catalog-root` for a write this skill performs —
without it, `catalog_manager.py` still writes wherever it's told (the
flag is opt-in so the same general-purpose CLI stays usable for
production catalog paths outside this git-tracked sample tree).

**Out of scope:** the BuildStream runtime catalogs
`src/main/samples/catalog_rhel.json` (the default BuildStream catalog)
and `src/main/samples/cadence_catalog_rhel.json` (version-bumped by
`src/build_stream/app/playbook-watcher/cadence_manager.py` and pushed to
GitLab) are outside the catalog root, so this skill does not write them.
If the operator asks to change one, say so and offer to apply the change
to the matching catalog under `src/main/samples/catalogs/` instead.

## Inputs You Must Read First

1. `src/build_stream/ai_skills/catalog-editing/references/pre_edit_gate.md`
   — run this BEFORE applying any edit. It is not optional for a "trivial"
   edit; a non-applicable analysis is still disclosed, not skipped
   silently. It also owns taking the pre-edit snapshot this skill's edit
   overwrites in place — see its Step 4.
2. `src/repo_manager/schemas/catalog_schema.json` — the schema gate.
3. `src/build_stream/ai_skills/catalog-selection-gate/references/master_reference_file.md`
   — for resolving a package's correct group/section, version, and
   metadata tags when the operator's request doesn't fully specify them.
4. `src/build_stream/ai_skills/shared/working_directory.md` — the
   scratch-file convention `pre_edit_gate.md` uses for the pre-edit
   snapshot and any input files this skill builds (e.g. the
   `catalog_manager.py add`/`delete` input file in the Worked Example
   below).

## Procedure

### Step 1 — Resolve the request to a concrete edit

Identify: the target catalog file, the catalog's target OS version (inspect `catalog.groups` for the `baseos` group's `os_version` field, e.g., `10.2`; in hybrid catalogs spanning multiple OS versions such as `baseos_group_10.2` and `baseos_group_10.0`, trace the consuming functional layers to determine which OS version applies to the target group, or include multiple OS versions in the package sources if the package is intended for both OS tracks), the operation (add / remove / change a package; pin/change a version; correct a metadata field), and the specific package/group/field affected. For flexible functional groups, preserve the mandatory `fg_<label>_<os>_<version>_<arch>` naming pattern, enforce at most 10 flexible groups per catalog, restrict flexible roles to Slurm, and validate edits against both catalog schema and Repo Manager validators (FR-11.1, AC-018). If the operator's request is
ambiguous about which catalog or which package key, ask rather than
guess — per the no-fabrication rule, do not silently pick one candidate
among several plausible package keys.

### Step 2 — Run the Pre-Edit Gate

For every package addition (including a new group/role attachment), first follow
this bundle's `../compatibility-analysis/SKILL.md` Best-effort dependency
discovery procedure. Include the requested package and proposed dependencies
in one concrete edit plan before approval. This overrides `pre_edit_gate.md`'s
same-repo/unpinned-addition exemption: dependency investigation still applies.
Assess the impact of the full addition set, including shared-group consumers,
version/provider conflicts and hardware-selection changes; do not dismiss
impact solely because nothing is being removed. Present satisfied dependencies,
proposed additions, optional items and unresolved checks with the gate findings.

Follow `pre_edit_gate.md` in full before touching the file, disclosing the result
or reason for non-applicability of each check. Regardless of individual check
applicability, wait for explicit approval of the complete proposed edit before
Step 3. A request to add one package does not authorize unpresented dependency
additions.

For kernel-dependent drivers, refine the gate's applicability rule: run this
bundle's `../compatibility-analysis/SKILL.md` Driver/kernel compatibility
procedure whenever the edit adds a driver or changes a consuming layer's kernel,
OS, architecture, driver version, module/build prerequisites or resolving source.
This also applies to bulk edits using these mechanics, and overrides the gate's
same-repo/unpinned-addition exemption for these changes. Check the proposed target
combination, not the agent host, and recheck all affected layers. Report unresolved
or unsupported combinations before applying the edit; do not silently alter pins
or sources to resolve them. Preserve the pre-edit approval requirement.

### Step 3 — Apply the edit (only after gate approval)

**If you have shell access, reuse the existing tool — do not hand-edit
the JSON or write a new mutation script:**

- **Add/update a package:** build a small input file in the existing
  `catalog_manager.py` input format (see Worked Example, specifying `os_version=<version>`
  per package line when possible), including only the
  confirmed requested packages and explicit dependency additions in their
  approved groups, and run:
  ```bash
  python3 src/repo_manager/plugins/module_utils/catalog/catalog_manager.py add \
    --input <input-file> --catalog <path-to-catalog.json> \
    --default-os-version <the catalog's actual OS version, e.g. 10.2> \
    --schema src/repo_manager/schemas/catalog_schema.json \
    --catalog-root src/main/samples/catalogs
  ```
  **Always pass `--default-os-version` matching the target catalog's own OS version resolved in Step 1** (e.g. `10.2`) — the tool's CLI default is `10.0`, which will silently pin a new package to the wrong OS version if the target catalog is a different version (such as RHEL 10.2) and this flag is omitted. Never omit `--default-os-version` when running `add`.
- **One input line describes one architecture and one OS version.** For
  a package that needs several, repeat the line with `arch=` and
  `os_version=` overrides (see the hybrid example below). Lines with the
  same package key are merged into one entry.
- **Updating an existing package merges its sources.** `add` changes
  only the (architecture, OS version) pairs named in the input and keeps
  every other source, so updating a package on a mixed-arch or hybrid
  catalog does not drop its other platforms. Re-adding an identical
  source changes nothing. Two cases replace instead of merge: an
  `image` line replaces the existing source for the same architecture,
  and a different `packagetype` replaces the whole entry. Report either
  case in the gate findings before applying.
- **Adding a package to every functional layer** means adding it to a
  group that every layer includes. In a single-version catalog that is
  the `baseos` group. A hybrid catalog has one `baseos` group per OS
  version (e.g. `baseos_group_10.2` and `baseos_group_10.0`), so add the
  package to each, with a source for every architecture and version
  those layers use. After the edit, confirm that every layer reaches
  the package through one of its groups and that each layer's
  (architecture, OS version) has a matching source.
- **Delete a package:** build a delete-input file (see
  `parse_delete_file`'s format) and run:
  ```bash
  python3 src/repo_manager/plugins/module_utils/catalog/catalog_manager.py delete \
    --input <delete-file> --catalog <path-to-catalog.json> \
    --schema src/repo_manager/schemas/catalog_schema.json \
    --catalog-root src/main/samples/catalogs
  ```
  **Side effect:** if the delete removes a group's last package, the
  empty group is also removed from every functional layer that lists
  it, and the tool logs `Removed empty group [<group>] from functional
  layer(s): …`. A package that no group references any more is deleted
  from `catalog.packages`. Check for both before the gate and list the
  affected layers in the findings.
- **Old (1.0) catalogs** with a `Catalog` root key are rejected by every
  command with a message to run `catalog_manager.py transform` first.
  Ask the operator before transforming; do not do it as part of an
  edit.
- **Both commands validate the in-memory result before writing** (fixed
  2026-09-27) — a schema-violating edit is rejected with the specific
  `[ERROR]` line(s) printed and the file left byte-for-byte unchanged; it
  is never written and then reported as broken. Verify this yourself if
  in doubt: hash the file before and after a rejected edit and confirm
  they match.
- Missing `jsonschema` or a missing/unreadable schema is a blocking
  validation error. Restore the prerequisite and retry; do not omit
  `--schema` or disable validation to complete the edit.

**If you do not have shell access** (browser-based assistant): apply the
same logical change directly to the pasted catalog JSON (add the package
entry with version/architecture/metadata consistent with sibling entries
in the same group; append its key to the group's `components` array),
then return the fully edited catalog content (or a diff) as text. State
that you could not run the schema-validation command in this channel and
that the operator (or a channel with shell access) should validate before
persisting it.

### Step 4 — Confirm scope

Report exactly what changed (the package/group/field) and confirm nothing
else did. "Byte-for-byte unchanged outside the edited section" means: no
other package, group, functional layer, or catalog-metadata field's
*content* differs — not that the raw file bytes outside some byte range
are untouched (the tool always rewrites the whole file via
`json.dump(..., indent=2)`, so the surrounding JSON's literal formatting
is not preserved verbatim; its logical content is what must match).

## Worked Example (real, verified 2026-09-27)

> Operator: "Add curl to the base-os catalog"
> (target: `src/main/samples/catalogs/rhel/10.2/service_k8s_x86_64.json`)

First investigate dependencies for the target platform and assess the affected
group's consumers. The following input illustrates the requested `curl` entry
only; it is not evidence that curl has no dependencies or that BaseOS supplies
the requested artifact. Verify its source and present any missing prerequisites
before approval. If that review confirms this is the only required explicit
addition and the operator approves the Pre-Edit Gate findings:

Input file (`add_curl.txt`):
```
[baseos_group]
curl, rpm, curl, baseos, os_version=10.2
```

```bash
python3 src/repo_manager/plugins/module_utils/catalog/catalog_manager.py add \
  --input add_curl.txt --catalog service_k8s_x86_64.json \
  --default-os-version 10.2 \
  --schema src/repo_manager/schemas/catalog_schema.json \
  --catalog-root src/main/samples/catalogs
```

Verified result: `curl` is added to `catalog.packages` with
`{"name": "curl", "packagetype": "rpm", "sources": [{"architecture":
"x86_64", "reponame": "baseos", "name": "rhel", "version": ["10.2"]}]}`
and appended to `baseos_group`'s `components`. Every other package,
every other group, and `catalog.functionallayer` compared dict-equal to
the pre-edit catalog (verified via a real before/after diff, not
assumed).

## Worked Example: every layer of a hybrid catalog (real, verified 2026-10-16)

> Operator: "Add tmux to every functional layer"
> (target: `src/main/samples/catalogs/hybrid/slurm_service_k8s_hybrid_10_2_10_0_combined.json`)

This catalog has 9 layers. Five RHEL 10.2 x86_64 layers include
`baseos_group_10.2`. The RHEL 10.0 layers (`os_rhel_10_0_x86_64`,
`os_rhel_10_0_aarch64`, `slurm_node_rhel_10_0_aarch64`,
`login_compiler_node_rhel_10_0_aarch64`) include `baseos_group_10.0`.
After the dependency and gate review, the input file covers every
group and platform:

```
[baseos_group_10.2]
tmux, rpm, tmux, baseos, arch=x86_64, os_version=10.2

[baseos_group_10.0]
tmux, rpm, tmux, baseos, arch=x86_64, os_version=10.0
tmux, rpm, tmux, baseos, arch=aarch64, os_version=10.0
```

Verified result: one `tmux` entry with sources `x86_64 ["10.2", "10.0"]`
and `aarch64 ["10.0"]`, reachable from all 9 layers. Every other
package and every layer was unchanged. Running the same input again
left the file unchanged, and a later 10.2-only update of
`openssh_clients` kept its aarch64 source and its 10.0 version.

## What This Skill Does Not Do

- Cross-catalog bulk edits (the `bulk-edit-catalog` skill).
- Anything the Pre-Edit Gate declines or that lacks operator approval.
