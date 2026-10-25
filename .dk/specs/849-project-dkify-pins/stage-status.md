# Feature 849-project-dkify-pins — Stage Status (as of 2026-10-25)

**Branch**: 849-project-dkify-pins
**Feature dir**: .dk/specs/849-project-dkify-pins/
**Pipeline state**: init
**Current stage pointer**: Stage 1
**Last updated by**: /dk-stage init at 2026-10-25T16:20Z

<!--
Read by `dkify stage status|next|close`. The parser reads these exact lines:
  **Pipeline state**: init | in-progress | closing | done
  **Current stage pointer**: Stage N
  ## Stage N — Title <glyph>          glyph: ⏳ open, 🔄 in progress, ✅ closed, ⏸ deferred, ⛔ blocked
  **Task range**: T001-T009,T040      spans and single ids, comma separated
  **Closed by**: <sha> · CI <url> · <conclusion> · recorded <ts> · source: gh|actions|manual
Invariants: stage numbers never change; a ✅ stage is immutable; the production-state
table is append-only; the **Next action** line is ALWAYS the last line and never empty.
-->

## Dashboard

Stage 1 ⏳  Stage 2 ⏳  Stage 3 ⏳  Stage 4 ⏳

---

## Stage 1 — Pin resolver, doctor and the build refactor ⏳

**Entry gate**: spec, plan and tasks analysed (analysis.json: no critical or high)
**Exit gate type**: runtime-green
**Exit gate**: all tests pass (full and timing) + `dkify check` + PR merged. No behaviour change for unpinned repos.
**Task range**: T001-T004
**Delegated via**: /dk-implement
**PR**: not opened
**Merge sha**: —

- ⏳ T001 — Add the pin resolver (FR-001, FR-002)
- ⏳ T002 — Add `[dkify] pin` to the packaged defaults (FR-001)
- ⏳ T003 — Pin-aware doctor findings (FR-011)
- ⏳ T004 — Factor the candidate build-and-install steps for reuse (R2)

## Stage 2 — Pinned repos run their own build ⏳

**Entry gate**: Stage 1 merged
**Exit gate type**: runtime-green
**Exit gate**: all tests pass (full and timing) + `dkify check` + PR merged + reachable end to end. On this machine,
a temp `DKIFY_HOME` with two repos shows the pinned one running its kept build.
**Task range**: T005-T008,T012
**Delegated via**: /dk-implement
**PR**: not opened
**Merge sha**: —

- ⏳ T005 — `dkify versions add|list|remove` (FR-003)
- ⏳ T006 — Dispatch to a pinned kept build in `cli._run` (FR-004, FR-005)
- ⏳ T007 — Timing case for dispatch (FR-012, SC-004)
- ⏳ T008 — `setup --sync-all` holds pinned repos (FR-006)
- ⏳ T012 — `setup --sync-all` adds each registered repo's pinned build (FR-003, FR-005)

## Stage 3 — An install shows its impact first ⏳

**Entry gate**: Stage 2 merged (consent answered 2026-10-25: warn, then proceed)
**Exit gate type**: runtime-green
**Exit gate**: all tests pass + `dkify check` + PR merged + reachable end to end. A dry install over this machine's
install prints the per-repo impact as a warning before it writes anything.
**Task range**: T009-T010
**Delegated via**: /dk-implement
**PR**: not opened
**Merge sha**: —

- ⏳ T009 — Read-only `setup --sync-all --plan` impact listing (FR-007, FR-009)
- ⏳ T010 — `install.sh` impact warning, then the reviewed apply (FR-007, FR-008, FR-010)

## Stage 4 — Docs and the capability ledger ⏳

**Entry gate**: Stage 3 merged
**Exit gate type**: code-only-safe
**Exit gate**: docs match shipped behaviour + `dkify check` + PR merged
**Task range**: T011
**Delegated via**: /dk-implement
**PR**: not opened
**Merge sha**: —

- ⏳ T011 — CHANGELOG, UPGRADING and the capability ledger

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|

## New decisions by stage

- Planning: `D-20261025-pin-dispatch-in-cli`, `D-20261025-install-impact-reuses-upgrade`

## Replan history

- 2026-10-25: added T012 to Stage 2. Existing `.github/dkify.pin` files (midnight, mega-surgeo) would make every dkify call there exit 2 once dispatch ships unless setup adds their builds; the intent's W2 had this step, and the plan had dropped it.

**Next action**: Stage 1 tasks have all landed. Open the Stage 1 PR (dkify account), then `/dk-stage close` once it is merged.
