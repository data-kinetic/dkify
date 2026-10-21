# Feature specification: `792-app-contract-checks`

**Feature**: `792-app-contract-checks`   **Issue**: [data-kinetic/dkify#792](https://github.com/data-kinetic/dkify/issues/792) (C8; split from #759)   **Hub**: data-kinetic/dk-alchemy-v3#24
**Source of intent**: dk-alchemy-v3 `.dk/intents/2026-10-20-pull-based-app-contract.md` (W1, W3), owner decisions 2026-10-20.

## Why

Every app on the platform declares itself in its own repo (`.dk/app.toml`, schema `dkav3.app.v1`) and proves it runs on
the current and next platform (`dkav3.platform.v1`) in its own CI. dkav3 then pulls the declaration and the verdicts;
no app writes into dk-alchemy-v3. dkify is what runs in every app's CI, so the app-side checks are dkify's to ship.
dk-alchemy-v3's cluster staging waits on a dkify release that closes #792 (owner, 2026-10-20).

## User stories

- **US1 — an app's declaration is checked where it lives.** `dkify app check` in the app's CI validates `.dk/app.toml`
  against `dkav3.app.v1` and fails on any field the app does not own.
- **US2 — the platform pin is honest.** The app's pin parses, its sha256 matches the published platform manifest, and it
  is inside `{current, next}`.
- **US3 — the app proves it runs on the platform.** A `platform-compat` CI job runs the app's migrations plus a boot and
  readiness smoke on the manifest's `current` image (required once green) and `next` (warning), and the verdict records
  `platform: {tag, sha256}`.
- **US4 — the pin moves forward by PR.** When dkav3 publishes a new `current`, the app's own repo gets a PR bumping its
  pin; nothing is written to dkav3.

## Requirements

- **FR-001** `dkify app check [--json]` validates `.dk/app.toml` against the vendored `dkav3.app.v1` schema; exit 0
  valid, 1 a finding (each named with its key path), 2 usage/precondition (no app.toml, unreadable), 3 nothing to check
  is not used (an app that has no app.toml is not an app). Registry-owned fields (placement, tier, hosts, buckets, keys,
  network, quotas) are findings, never accepted.
- **FR-002** The schema is vendored byte-for-byte from dkav3's published contract at a pinned sha, with its sha256 held
  by a test (the dk-os contracts pattern, `schemas/contracts/`); dkify never edits it. A newer schema is a new vendored
  pin, not a local change.
- **FR-003** A packaged tag `PLATFORM-PIN` checks the pin: parses, sha256 equal to the pinned `dkav3.platform.v1`
  release asset (fetched by the CI template, cached, verified), inside `{current, next}`. It ships with a planted
  out-of-window fixture in `tag check --self-test`. When C1 (#759) lands it is addressable as `dk/PLATFORM-PIN@1` with
  no behaviour change.
- **FR-004** A `platform-compat` job in the consumer CI template, parametrised only by app.toml (migrate, boot,
  readiness commands; database needs): `current` is required once it has been green, `next` is warning-only; the job
  writes `platform: {tag, sha256}` into the verdict (C3's `verdict.json` when it exists, a job output until then).
- **FR-005** A platform-pin updater job in the consumer CI template opens a PR in the app's own repo bumping the pin
  when `current` moves; it never writes outside the app repo.
- **FR-006** Defaults do not change for existing consumers: every new job and tag is opt-in, and every error runs more
  checks, never fewer. Every new check ships a planted failure.
- **FR-007** Core line budget: `CORE_LINES` ≤ 15,100 (D-20261019-core-budget-15100); template and schema files are
  not core.

## Success criteria

- **SC-001** A planted invalid app.toml (a registry-owned field, a missing required key) fails `dkify app check` with the
  key path; dk-os's app.toml validates.
- **SC-002** A planted out-of-window pin fails `PLATFORM-PIN` in `tag check --self-test`.
- **SC-003** dk-os runs `platform-compat` on the CNPG 18.6 `current` image and the result is in its verdict.

## Dependencies (answered by dkav3, 2026-10-20; ratified by its pull-based feature)

1. **`dkav3.app.v1`** — JSON Schema 2020-12 over the TOML-parsed document, `additionalProperties: false` at every
   level, in the keyword subset dkify's stdlib validator implements (type, required, properties, additionalProperties,
   items, enum, const, pattern, minLength, minItems, minProperties, `$defs`/`$ref`). App-owned: schema, name, images,
   kustomize (path, overlays), environments, verdict.required_workflows, secrets (names), commands (migrate, boot,
   readiness URL), checks, database.needs, platform (tag + per-asset sha256), requests. dkify drafted it (sha256
   `ea4d39cf…`, sent 2026-10-20); dkav3 ratifies and publishes it. **Blocking until published.**
2. **`dkav3.platform.v1`** — a dk-alchemy-v3 GitHub release tagged `platform-v<semver>` with assets `platform.json`,
   `dkav3.app.v1.schema.json` and `SHA256SUMS`; the app pins the tag plus each asset's sha256. Shape
   `{"schema":"dkav3.platform.v1","channels":{"current":{"<env>":{…}},"next":{…}}}`, env ∈ local|stage|prd; each env:
   `cnpg.image` (digest) and major, `eso.stores`, `allowed_kinds`, namespace and network conventions; `next` is one
   candidate for every env. **Blocking until published.**
3. **Compat runtime** — GitHub-hosted runners with the CNPG image as a service container (trinity has no Docker socket).
4. **Updater auth** — `GITHUB_TOKEN` cannot trigger the app's required checks on its own PR: a GitHub App installation
   token scoped per app repo (contents + pull-requests write) or a fine-grained PAT. **Owner decision** (default
   proposal: one dkify updater App installed on app repos).

## Decisions (owner, 2026-10-20, relayed by dkav3; dkav3 feature 007 ratification)

- **Updater credential:** a dedicated `dkify-updater` GitHub App installed on app repos (contents + pull-requests
  write), short-lived installation tokens scoped per repo; never a PAT or `GITHUB_TOKEN`.
- **Asset delivery:** dk-alchemy-v3 is private, so an app's token cannot download the release. The pin updater (FR-005)
  commits the pinned `platform.json` and `dkav3.app.v1.schema.json` into the app repo, verified against the release's
  `SHA256SUMS`; `dkify app check` (FR-001), `PLATFORM-PIN` (FR-003) and `platform-compat` (FR-004) read those committed
  files offline — no network fetch in app CI.
- **`commands.readiness`** = `{path, port}`; compat probes `http://localhost:<port><path>`.
- **`kustomize.overlays`**: `minProperties: 1` plus a named cross-field rule — every listed environment has an overlay —
  implemented by both validators, kept in step by a shared test corpus (location from dkav3 007).
- **First publication:** `platform-v1.0.0`, held for the owner's sign-off. C8 builds start when it is published.

## Out of scope

dkav3's updater (W2), the compatibility matrix (W4), and the catalog itself (C1, #759).
