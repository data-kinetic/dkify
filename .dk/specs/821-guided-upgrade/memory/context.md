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
- T009 added build-aware central-share receipts and legacy equality proof. Shared runtime/hooks affect excluded projects too.
- Stages 1–3 are closed locally; Stage 4 is incomplete. Twelve of 22 tasks have landed; none is runnable while T022 is held.
- Proposed `$dk-upgrade` assists alignment; `$dk-memory-audit` recommends repairs without editing by default. Neither exists yet.
- T001-T003 established the baseline and contracts. Stage 3 combined gate: 3,584 passed; serial timing: 46 passed; check green. T011's configured full gate passed 3,674 tests; integrated check/graph are green.
- Core is now 17,219 / 17,350, leaving 131. The proposed additional 1,000-line allocation (18,350 total) is unapplied and awaits Nick's decision; see verification/allocation-extension.md and blocker T022-B001.
- T011 proved actual offline dkify/native-PyYAML recovery, controlled live uv interruption, candidate activation and preservation of later tool-environment edits. Its exact measured support matrix is in verification/T011.md. No real installation/fleet state changed.

## Open proof gates

- T012 must wire exact-plan consent, fresh all-worktree activity/input checks, dependency/interpreter binding, shared publication and safe post-replacement continuation. The minimal T011 helper supplies runtime operations, not project orchestration. Unknown/editable/pip and unmeasured installations remain preview/manual.
- Discovery supports agreeing trusted legacy uv/PEP610 Git receipts without _build.json. T011 preserves unstamped package bytes and the exact retained interpreter; T012 must integrate retained private-wheel provenance through retained_source.
- Preview must run the pinned candidate's versioned pure API; old scaffolding against new templates is not equivalent. Missing target protocol blocks apply.

## Pointers

- [Spec](../spec.md), [research](../research.md), [plan](../plan.md), [model](../data-model.md), [CLI](../contracts/cli.md), [skills/migrations](../contracts/migrations-and-skills.md), [walkthrough](../quickstart.md).
- Ground: `.dk/ground/upgrade.md`.
- [Stage status](../stage-status.md), [tasks](../tasks.md), [allocation evidence](../verification/core-allocation.md), [recovery evidence](../verification/recovery.md). Tasks and stages now exist; resume from the saved owner checkpoint.
- [Actual recovery verification](../verification/T011.md). After the allocation ruling, resume `$dk-build --resume 821-guided-upgrade`; record/apply T022 only if explicitly approved, then dispatch T012.
