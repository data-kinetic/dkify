# Red first (T003)

Head f87126ed, 2026-10-26. `tests/unit/test_headless_plan_check.py`, run with
`uv run --frozen pytest tests/unit/test_headless_plan_check.py -q -p no:cacheprovider`.
`scripts/headless_plan_check.py` does not exist yet (T005 writes it).

## As written (markers on)

`xxxxxxxxx` — 9 xfailed (good, good Stopped, no plan, unrecorded answer, bad source, Pending answered, plan while
Pending, marker still open, live runner refusal). Each test imports the script inside itself and first asserts the file
exists, so the red is an `AssertionError`.

## With `--runxfail` (the markers off)

9 failed. Every failure is `AssertionError: .../scripts/headless_plan_check.py does not exist` — none an import,
collection or other error.

## Conventions T005 follows (assumed here)

- `check(feature_dir)` takes the feature directory (`spec.md`, optional `plan.md`, optional `spec.orig.md`, the spec
  before the run: how a removed marker is known). Each `[NEEDS CLARIFICATION: <text>]` in it needs a Clarifications
  entry `- Q: <text> → A: … (source: assumption) <why>`, unless that question is `Pending`.
- A person-only item: `- Q: <text> → Pending — recommended: …`.
- One problem string each, with these unique substrings: `no plan.md`; `no assumption entry`;
  `without (source: assumption)`; `Pending item answered as an assumption`;
  `plan.md written while a person-only item is Pending`; `marker still open while plan.md is written`.
  Planted directories must yield exactly one problem.
- `run(argv)` returns 2 without `--live` or without `--max-usd`, before `subprocess.run`/`Popen` is called.
