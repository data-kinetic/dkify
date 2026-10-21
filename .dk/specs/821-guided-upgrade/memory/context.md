# Feature memory: 821-guided-upgrade

## Key constraints

- Nick approved dk-auto, staging and building on 2026-10-21. Real installation/fleet changes and memory repairs remain separately reviewed operations.
- Baseline is 15,350 lines; Nick explicitly approved a 17,350 cap (+2,000 maximum) and local stage closure. Startup/dependency rules are unchanged.
- No nested agent loop, new dependency, version bump or change to main-based/no-release policy.
- Preserve user files/config layers; DK-OS ops is read-only and main-checkout-owned.

## Important context

- Installer already installs upstream and calls setup/sync-all. New value: preview, selection, migrations, durable recovery and guided review.
- Setup purges legacy machine paths unconditionally; do not use it blindly in a recoverable updater.
- Sync ownership is useful, but in-memory rollback and exit zero do not prove alignment. Render checks may hydrate caches.
- Central share freshness currently uses VERSION only. Shared runtime/hooks affect excluded projects too.
- Recommend milestone 1 first: measured size/recovery evidence, then preview within approved allocation.
- Proposed `$dk-upgrade` assists alignment; `$dk-memory-audit` recommends repairs without editing by default. Neither exists yet.
- T001-T003 landed and independently approved. Combined-head gate: 3,466 passed; serial timing: 46 passed; dkify check green. No production updater or real installation/fleet changes.
- Core-allocation evidence confirms zero headroom and 1,369 gross extraction-candidate lines (not proven net savings). Actual uv synthetic recovery passed 14 scenarios; real dkify recovery and uv-internal interruption remain unproven production gates.

## Open proof gates

- Actual installed dkify/PyYAML offline reconstruction and interrupted replacement must pass T011 before automatic activation is supported. Unknown/editable/pip installs remain preview/manual.
- Source inspection found legacy uv/PEP610 provenance without _build.json in Nick's installed 3.10.0/Python3.12 environment; T006 must support consistent trusted receipts and preserve that interpreter for recovery.
- Preview must run the pinned candidate's versioned pure API; old scaffolding against new templates is not equivalent. Missing target protocol blocks apply.

## Pointers

- [Spec](../spec.md), [research](../research.md), [plan](../plan.md), [model](../data-model.md), [CLI](../contracts/cli.md), [skills/migrations](../contracts/migrations-and-skills.md), [walkthrough](../quickstart.md).
- Ground: `.dk/ground/upgrade.md`.
- [Stage status](../stage-status.md), [tasks](../tasks.md), [allocation evidence](../verification/core-allocation.md), [recovery evidence](../verification/recovery.md). Tasks and stages now exist; resume from the saved owner checkpoint.
