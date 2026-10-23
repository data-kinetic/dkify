---
id: "010"
title: "Plan: plan-gate judges a branch as itself, and a quoted `>` is no write (2026-10-20)"
version: "1.0.0"
created: "2026-10-20"
updated: "2026-10-21"
status: "imported"
owner: "Nick King"
repository: "data-kinetic/dkify"
legacy_path: ".dk/plans/2026-10-20-plan-gate-branch-and-quotes.md"
---

# Plan: plan-gate judges a branch as itself, and a quoted `>` is no write (2026-10-20)

**Branch**: `fix/plan-gate-branch-and-quotes`   **Owner ask**: "fix them" (2026-10-20), local incident c5e4b1d9.

## Problems

1. **Stale feature.** `features.active()` falls back to `.dk/runs/active-feature` on any branch that is no feature.
   After `dkify feature new 792-…` and a switch to `runners-gh-and-dkav3-slot`, plan-gate still judged every write
   by 792's missing plan.md ("branch 792-… is a dkify feature … or switch branch for an unrelated fix") although the
   branch had been switched. It even blocked fixing itself.
2. **Quoted `>`.** `shell_targets('git commit -m "… RUNNER_LABELS_<n> gives slot"')` returned `['gives']`: the lexer was
   right, but the legacy floor reader read the raw text, because only a data reader's `'…'` was blanked; `> gives` inside
   `"…"` looked like a redirect.

## Changes

- `features.set_active` records the branch on a second line; `features.active` honours the pointer only on that branch
  (or without git). A one-line pointer from before keeps holding anywhere. `features.rename` reads the first line.
- `hooks.py` and its TS mirror `share/hooks/omp-dkify.ts`: a data reader's `"…"` literal text is blanked for the legacy
  reader like its `'…'` (inside quotes `>` redirects nothing; `$(…)`/backticks are already sub-scripts).

## Tests

- `tests/unit/test_active_feature.py`: switch away drops the pointer, switch back restores it; a one-line pointer still
  holds; `plan_gate_reason` follows.
- `tests/fixtures/omp/shell_targets.json`: three rows with what real bash wrote (a quoted `<n> gives` writes nothing; a
  `$(… > src/x.py)` inside `"…"` is still a target; `"a > b" > out.txt` is `out.txt`), shared with the TS mirror.
- `test_feature_rename.py` reads the pointer's first line.
