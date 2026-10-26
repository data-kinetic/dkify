# Red first (T002)

Head f87126ed, 2026-10-26. `tests/unit/test_headless_plan_guidance.py`, run with
`uv run --frozen pytest tests/unit/test_headless_plan_guidance.py -q -p no:cacheprovider`.

## As written (markers on)

`xxxx....` — 4 xfailed (the two behaviour tests, claude and codex), 4 passed (budget control x2, unchanged control x2: dk-auto, dk-clarify).

## With `--runxfail` (the markers off)

4 failed, 4 passed. Every failure is an `AssertionError`, none an import or other error:

- `test_dk_plan_answers_open_markers_when_no_one_can_ask[claude|codex]`: `AssertionError: (source: assumption)` — step 2 on this head only says "stop and name them: run `/dk-clarify` first" (`$dk-clarify` for codex).
- `test_dk_plan_reports_its_assumptions[claude|codex]`: `AssertionError: assert 'Assumptions:' in '## Output ...'` — the Output block has no `Assumptions:` line.

Controls that pass now: `test_dk_plan_body_stays_within_the_command_budget` (4534 bytes <= 9216), `test_dk_auto_and_dk_clarify_are_unchanged` (sha256 e1b226c3... for dk-auto.md, 5975cbe5... for dk-clarify.md).
