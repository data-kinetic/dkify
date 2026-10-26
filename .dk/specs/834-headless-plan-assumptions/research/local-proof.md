# Local proof (T007), 2026-10-26, head b870fd37 (T001-T006 landed)

- Gates: `dkify task verify T007` runs the project's gate on this head through the verify-slot wrapper; its result is this row's commit. Rows T001-T006 passed the same gate.
- Core lines (SC-003): 18397 non-blank Python lines in `src/dkify`, equal to f87126ed's 18,397; `git diff origin/main -- src/dkify` lists only `share/commands/dk-plan.md` (no `.py`).
- Live check, before (SC-001): `scripts/headless_plan_check.py --live --max-usd 3 --model sonnet` run from an extract of f87126ed (so its `dk-plan.md` and `dkify init` are main's): claude exit 0, `plan.md` absent, 0 entries, 2 problems, exit 1. That is #802: a successful exit with no plan. `live-before.log`.
- Live check, after: the same command from this checkout: claude exit 0, `plan.md` present, 1 assumption entry recorded, no problems, exit 0. `live-after.log`.
- One correction made on the way: my first "after" run wrote the plan and recorded one assumption, but `check()` matched entries to markers by exact question text and the model had reworded the question. `check()` now falls back to the closest reworded question (difflib, 0.6) and has a test for it; a marker with no entry at all still fails. The kept log is the second "after" run. Each live run printed counts and file presence only; the model's text is never printed.
- Both live runs were made once each, so they show the direction, not a rate. Cost was capped at 3 USD per run; the runs used the machine's Claude usage.
