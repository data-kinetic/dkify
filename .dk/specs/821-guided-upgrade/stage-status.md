# Feature 821-guided-upgrade — Stage Status (as of 2026-10-21)

**Branch**: 821-guided-upgrade
**Feature dir**: .dk/specs/821-guided-upgrade/
**Pipeline state**: closing
**Current stage pointer**: Stage 1
**Last updated by**: dk-stage init, 2026-10-21

## Dashboard

Stage 1 🔄  Stage 2 ⛔  Stage 3 ⏳  Stage 4 ⏳  Stage 5 ⏳  Stage 6 ⏳

## Stage 1 — Setup and feasibility 🔄

**Entry gate**: spec, plan and tasks analyzed; graph clean
**Exit gate type**: code-only-safe
**Exit gate**: isolated experiment and contract tests green, full configured gates and dkify check green; local closure only if explicitly authorized, otherwise owner confirmation
**Task range**: T001-T003
**Delegated via**: dk-build, two-task swarm followed by a serial foundation task
**PR**: not opened
**Merge sha**: —

- ✅ T001 — Measure core allocation/reclaim options
- ✅ T002 — Prove isolated uv recovery and interruption behavior
- ✅ T003 — Define data contracts and diagnostic taxonomy

**Verification**: all three task verifies passed first attempt; independent reviews approved T001/T002/T003. Combined-head gates: 3,466 passed in run 20261021T073151-17c4bb; serial timing: 46 passed; dkify check passed. No runtime state changed. Stage is not closed or merged; configured owner confirmation is pending.

## Stage 2 — Owner allocation ⛔

**Entry gate**: Stage 1 complete with measured evidence
**Exit gate type**: code-only-safe
**Exit gate**: verification/T004.md signed with exact allocation/reclaim scope and recovery support boundary
**Task range**: T004
**Delegated via**: owner sign-off, then dk-implement
**PR**: not opened
**Merge sha**: —

- ⛔ T004 — operator-sign-off: measured core allocation and supported install boundary — natural reschedule: after Stage 1 evidence is available

## Stage 3 — Read-only preview ⏳

**Entry gate**: Stage 2 allocation signed; any required task-file replan committed
**Exit gate type**: runtime-green
**Exit gate**: check/plan source, config and preservation fixtures plus budgets and full gates green
**Task range**: T005-T008
**Delegated via**: dk-build
**PR**: not opened
**Merge sha**: —

- ⏳ T005 — Stable doctor collection
- ⏳ T006 — Trusted immutable source discovery
- ⏳ T007 — Pure fleet/settings/ownership assessment
- ⏳ T008 — Check/plan CLI

## Stage 4 — Recoverable shared activation ⏳

**Entry gate**: Stage 3 complete; recovery support is proven
**Exit gate type**: runtime-green
**Exit gate**: receipts, private journal, fresh-process installation and offline recovery pass isolated failure injection and full gates
**Task range**: T009-T012
**Delegated via**: dk-build
**PR**: not opened
**Merge sha**: —

- ⏳ T009 — Source/share receipts
- ⏳ T010 — Durable journal and safe restoration
- ⏳ T011 — Stable installation/recovery helper
- ⏳ T012 — Consent-aware apply/resume/rollback

## Stage 5 — Selected repository alignment ⏳

**Entry gate**: Stage 4 complete
**Exit gate type**: runtime-green
**Exit gate**: migration/config/agent/fleet preservation, complete outcome accounting and full gates green
**Task range**: T013-T015
**Delegated via**: dk-build
**PR**: not opened
**Merge sha**: —

- ⏳ T013 — Ownership-proven modern migrations
- ⏳ T014 — Layered settings and agent alignment
- ⏳ T015 — Validation and fleet outcomes

## Stage 6 — Terminal, skills and integration ⏳

**Entry gate**: Stage 5 complete
**Exit gate type**: runtime-green
**Exit gate**: terminal and JSON workflows, both skills, complete isolated fleet integration, budgets and full gates green
**Task range**: T016-T020
**Delegated via**: dk-build
**PR**: not opened
**Merge sha**: —

- ⏳ T016 — Terminal review/fallbacks
- ⏳ T017 — Alignment skill
- ⏳ T018 — Memory audit skill
- ⏳ T019 — Upgrade/recovery documentation
- ⏳ T020 — Complete isolated workflow verification

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|

## New decisions by stage

- D-20261021-upgrade-build-authorized records design/build authorization under existing limits.

## Replan history

- 2026-10-21: Split the original milestone outline into six stages so setup/foundation precedes the explicit owner-allocation stage; no approved budget change was inferred.
- 2026-10-21: T001-T003 landed and independently approved; Stage 1 is ready for closure. T010 now explicitly declares later packaged schema copies; no production files were added.

**Next action**: Owner: authorize local Stage 1 closure and choose T004's measured core allocation/reclaim scope; then resume dk-build 821-guided-upgrade.
