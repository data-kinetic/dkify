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
- Focused baseline: 147 passed, 6 deselected; no real install or fleet upgrade.

## Open questions

- [ ] Owner: after Stage 1 evidence, approve an exact core allocation/reclaim scope at T004. No cap increase is implied by build approval.
- [ ] Owner: optionally allow local stage closure (asynchronously asked); default build.autoclose remains ask until answered.
- [ ] Milestone 1: which exact installation/uv/platform combinations pass interrupted/offline recovery? Others remain preview/manual.

## Pointers

- [Spec](../spec.md), [research](../research.md), [plan](../plan.md), [model](../data-model.md), [CLI](../contracts/cli.md), [skills/migrations](../contracts/migrations-and-skills.md), [walkthrough](../quickstart.md).
- Ground: `.dk/ground/upgrade.md`. Tasks/stages are not created pending owner scope approval.
