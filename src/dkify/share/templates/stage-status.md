# Feature NNN-name — Stage Status (as of YYYY-MM-DD)

**Branch**: NNN-name
**Feature dir**: .dk/specs/NNN-name/
**Pipeline state**: init
**Current stage pointer**: Stage 1
**Last updated by**: /dk-stage init at YYYY-MM-DDTHH:MMZ

<!--
Read by `dkify stage status|next|close`. The parser reads these exact lines:
  **Pipeline state**: init | in-progress | closing | done
  **Current stage pointer**: Stage N
  ## Stage N — Title <glyph>          glyph: ⏳ open, 🔄 in progress, ✅ closed, ⏸ deferred, ⛔ blocked
  **Task range**: T001-T009,T040      spans and single ids, comma separated
  **Closed by**: <sha> · CI <url> · <conclusion> · recorded <ts> · source: gh|actions|manual
                                      written by /dk-stage close; `stage status --json` reports it (closed_by)
  - ⏸ T043 — <tag>: reason — natural reschedule: …   (a deferral, under its stage)
  verification/<TID>.md lines `- [ ] Due <ISO time> — <what>` are listed by `stage status` (due, overdue)
Invariants: stage numbers never change; a ✅ stage is immutable; the production-state
table is append-only (each close adds a row, or the sentinel "no runtime state changed");
a deferral's tag is one of hardware-block, operator-sign-off, dependent-task, scope-split,
risk-defer (operator-sign-off also needs verification/<TID>.md with **Signed-off-by**:);
the **Next action** line is ALWAYS the last line and never empty.
-->

## Dashboard

Stage 1 ⏳  Stage 2 ⏳

---

## Stage 1 — Setup and foundation ⏳

**Entry gate**: spec, plan and tasks analysed (/dk-analyze clean)
**Exit gate type**: code-only-safe
**Exit gate**: all tests pass + PR merged
**Task range**: T001-T009
**Delegated via**: /dk-implement
**PR**: not opened
**Merge sha**: —

- ⏳ T001 — Set up the package skeleton
- ⏳ T002 — Add the config loader

## Stage 2 — First user story ⏳

**Entry gate**: Stage 1 merged + post-merge validation passed
**Exit gate type**: runtime-green
**Exit gate**: all tests pass + PR merged + reachable end to end
**Task range**: T010-T020
**Delegated via**: /dk-swarm
**PR**: not opened
**Merge sha**: —

**Deferred from Stage 2** (with explicit reason + natural reschedule):
- ⏸ T019 — operator-sign-off: production token scope — natural reschedule: after ops approves — preconditions doc: verification/T019.md

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|

## New decisions by stage

<!-- cite each by its id in .dk/memory/decisions.md: the format the file's existing headings use, else `D-YYYYMMDD-<slug>` (an old `D###` stays as it is) -->

## Replan history

**Next action**: Run `/dk-stage status` to confirm the stages, then `/dk-implement` for Stage 1.
