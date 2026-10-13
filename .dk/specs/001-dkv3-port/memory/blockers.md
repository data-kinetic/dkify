# Blockers

## T001-B001 — CORE_LINES budget needs an owner ruling (2026-09-29)
**Workaround**: the local gate deselects `tests/acceptance/test_budgets.py::test_core_line_budget` (in `.dk/config.local.toml`, not committed); every PR quotes that test's real result and its line delta.
**Status**: Resolved (2026-09-29) by decision D004 (`.dk/memory/decisions.md`): Philipp ruled on B1 that the budget is not raised and the ports fit `CORE_LINES = 11000`. The five stacked stages came to 11,000 of 11,000 (`memory/changelog.md`, 2026-09-29) and merged on 2026-10-05 (#508 to #512).
**Affects**: T001-T018
**Needs**: Philipp: raise `CORE_LINES` (owner ruling 2026-09-28 set 11000; 10,956 used at 3eb8210), or name code to compact.

## T006-B001 — The Plane plugin has no home yet (2026-09-29)
**Workaround**: core ships the pinned stage view and the plugin's acceptance list (brief §DKOSPLAT-60, B2).
**Status**: Resolved 2026-10-07: the plugin lives in data-kinetic/dk-harnesses `plugins/plane` (PR #14, merge `9060143d`, tag `plane--v0.1.0`; D006). The "Needs" line below is the blocker as it was raised.
**Affects**: DKOSPLAT-60 client half
**Needs**: `dkify-marketplace-private/plugins/plane/` authored from the acceptance list (est. 2–3 days).

## T008-B001 — dkify-ops does not exist (2026-09-29)
**Workaround**: core fixes the seam; #483's recurrence key, the recovered pass, the live staging recording and dk.run.sync.v3 wait for dkify-ops C3 (brief B3).
**Status**: Active
**Affects**: DKOSPLAT-75 sync half, DKOSPLAT-77 S7 wire half
**Needs**: the dkify-ops repo (C1–C5) and a staging credential held by a human.
