# Feature memory: 739-feature-rename

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles: plan before code, verify before done, small changes, say what you could not do, leave the tree clean (`.dk/memory/principles.md`). No principle tags are active in this repo; its rules are its tests (budgets, capability ledger, skill lint).
- AGENTS.md: stdlib only; `emit` for every state change; features through `features.resolve`; attempts only through `runlog.record_attempt`, adding fields, never renaming; writes temp then `os.replace`; exit codes 0, 1, 2 (this command's refusals exit 1, as v3.9's do).
- **Core budget, a hard gate**: `src/dkify` is 15,075 against `CORE_LINES = 15100` at 36690320. Those 25 lines are shared with 740–743 and #792. This feature nets about +22 (plan § Core budget). Measure before every code row. Stop before a row that would go over, and report. Never edit the budget.
- The branch merged origin/main (v3.9.0) at fe07f95e. Use this checkout's dkify (`uv run --frozen dkify`), never `dkify sync`. `dkify tasks` prints NOT VERIFIED until a green `dkify gates run` on this head (T013).

## Important context

- v3.9 ships `feature rename` (7446f0e5, `features.py:150-208`). It stages the move, rewrites only the folder's own Markdown, and keeps `tasks.jsonl` under the old name. This feature adds only what it leaves undone (research R11). T006 is forgotten; its attempts stay as history.
- I reproduced on v3.9 that after a rename:
  - a `blocked` task and an `awaiting_merge` task show `runnable`;
  - the attempt count restarts;
  - the old branch names no feature;
  - the templates' backticked `**Feature**:` value is missed;
  - `rename 003 004` makes `003-004`;
  - a `task verify` before the move is committed splits it.
- D-20261020-rename-lists-matches: keep v3.9's rule and staged move; add the template header and titles; list everything else by group; print the commit and branch commands.
- D-20261020-rename-carries-latest-attempts: append each task's latest attempt under the new name with `renamed_from`; the next attempt number is the highest recorded plus one; `report.attempt_lines` skips carried lines; the already-moved path serves other checkouts.
- The gate is red on this branch until T014: `test_json_result_and_branch_commands` raises `KeyError` on v3.9's result.

## Open questions

- [ ] Should `rename` commit the move itself? Nick (plan § For Nick).
- [ ] What the stack does about the core budget: trims, or an ask that Philipp approves before it goes to Nick. The stack's plan, not this feature's.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Research: `research.md` (R11, R12) · Contract: `contracts/cli.md` · Data model: `data-model.md` · Quickstart: `quickstart.md`
- Blockers: `memory/blockers.md`
