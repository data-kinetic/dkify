# Feature memory: 821-guided-upgrade

## Key constraints

- Nick approved dk-auto, staging and building on 2026-10-21. Real installation/fleet changes and memory repairs remain separately reviewed operations.
- Core is exactly 15,350 nonblank Python lines against a 15,350 limit; no new allocation is approved. Existing dependency/startup rules apply.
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

## Open questions

- [ ] Owner: after Stage 1 evidence, approve an exact core allocation/reclaim scope at T004. No cap increase is implied by build approval.
- [ ] Owner: optionally allow local stage closure (asynchronously asked); default build.autoclose remains ask until answered.
- [ ] Owner: allocation choices offered asynchronously: retain 15,350 and explicitly reclaim capacity first, or authorize a hard 17,350 cap (+2,000 maximum). Neither choice has been answered/recorded.
- [ ] Milestone 1: which exact installation/uv/platform combinations pass interrupted/offline recovery? Others remain preview/manual.

## Pointers

- [Spec](../spec.md), [research](../research.md), [plan](../plan.md), [model](../data-model.md), [CLI](../contracts/cli.md), [skills/migrations](../contracts/migrations-and-skills.md), [walkthrough](../quickstart.md).
- Ground: `.dk/ground/upgrade.md`.
- [Stage status](../stage-status.md), [tasks](../tasks.md), [allocation evidence](../verification/core-allocation.md), [recovery evidence](../verification/recovery.md). Tasks and stages now exist; resume from the saved owner checkpoint.
