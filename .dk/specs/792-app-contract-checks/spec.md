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

## Dependencies and open questions (for dkav3; nothing is invented on dkify's side)

1. **`dkav3.app.v1` schema** — not published yet (checked 2026-10-20: neither dk-alchemy-v3 `main` nor
   `006-fast-validated-delivery` has it). Format (JSON Schema over the TOML?), location, and the exact owned/registry-owned
   field split. dkify offers a draft from W1's field list for dkav3 to ratify.
2. **`dkav3.platform.v1` manifest** — release-asset URL pattern, sha256 file, and the `current`/`next` shape per
   environment.
3. **Compat runtime** — does `platform-compat` run the platform image as a service container (Postgres via CNPG image
   digest) on GitHub-hosted runners, or on the `trinity` pool?
4. **Updater auth** — the app repo's own `GITHUB_TOKEN` is enough for a same-repo PR; confirm no cross-repo token.

## Out of scope

dkav3's updater (W2), the compatibility matrix (W4), and the catalog itself (C1, #759).
