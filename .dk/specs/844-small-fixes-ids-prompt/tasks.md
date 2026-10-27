# Tasks: 844-small-fixes-ids-prompt

**Issues**: closes data-kinetic/dkify#878 (and its duplicate #850 is already closed); refs data-kinetic/dkify#826 (it does not close it: that waits on spec 837's numbers).

<!--
Planned on 2026-10-27 against origin/main aac4d8c5 (dkify 3.10.1). Row grammar: `dkify path templates/tasks.md`.

One stage, one PR. The baseline and its reproduction are recorded with the red-first tests (T001), so the stage pays one gate run less. Lanes: tests and code on mid with premium as the fallback; docs on fast; the proof on mid.

Red-first: new tests carry `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T002: …")`. Core lines: estimate +4 on 18,542. Never edit `tests/acceptance/test_budgets.py`. No doctor code, no configuration key. Skill bodies stay within 9 KiB (`test_skill_lint.py`).

Gate: `uv run --frozen dkify task verify <T>` through the solo-run wrapper. Never run `dkify sync` here.
-->

## Phase 1 — Red-first tests

- [x] T001 [US1] [US2] [kind:test] [model:mid] [fallback:premium] Write the tests, red first. In `tests/unit/test_memory_ids.py`: `test_every_id_writer_states_the_format_rule` (parametrised over the eight bodies: `commands/dk-plan.md`, `dk-constitution.md`, `dk-build.md`, `dk-stage.md`, `lessons-learned.md`, `memory/decisions.md`, `memory/lessons.md`, `templates/stage-status.md`; each contains `the format the file's existing headings use` and still names `D-YYYYMMDD-<slug>` or `L-YYYYMMDD-<slug>` as the fallback) and `test_the_seeds_keep_the_date_example` (unmarked; passes now). In `tests/acceptance/test_hooks.py`: `test_an_ordinary_prompt_never_imports_nudge` (a subprocess calls `hooks.prompt` on `{"session_id": "s-1", "prompt": "fix the tests"}` and prints whether `dkify.nudge` is in `sys.modules`: expects no; and a `/dk-build` prompt does import it and claims `nudge.auto`; the first part fails by assertion on main), and `test_prompt_p95_latency` (`@pytest.mark.timing`, next to the plan-gate and tag-gate p95 tests, same 20-run shape, `HOOK_P95_MS * SLACK`; unmarked, it may pass on main on a warm machine, so say so). Record the baseline (core 18,542; the two test files pass on main), the red run, and whether the p95 test passed on main, in `research/red-first-T001.md` (FR-001–FR-004) — `tests/unit/test_memory_ids.py`, `tests/acceptance/test_hooks.py`, `.dk/specs/844-small-fixes-ids-prompt/research/red-first-T001.md`

## Phase 2 — Code and guidance

- [ ] T002 [US1] [US2] [needs:T001] [kind:code] [model:mid] [fallback:premium] Make both fixes (plan.md, Design; D-20261027-id-follows-the-file, D-20261027-build-prompt-pattern-in-hooks): add `BUILD_PROMPT` and the early return to `hooks.prompt`, and have `nudge.on_prompt` read the same constant; write the rule into the eight bodies (the seeds' header text; their example comments stay on the date form); update the old `test_memory_ids.py` assertions that pin the replaced wording (`an existing `D###` keeps its id, never renumber it`). Remove T001's markers. Keep `dk-build.md` under 9,216 bytes. Record the core count in the commit message (FR-001–FR-004) — `src/dkify/hooks.py`, `src/dkify/nudge.py`, `src/dkify/share/commands/dk-plan.md`, `src/dkify/share/commands/dk-constitution.md`, `src/dkify/share/commands/dk-build.md`, `src/dkify/share/commands/dk-stage.md`, `src/dkify/share/commands/lessons-learned.md`, `src/dkify/share/memory/decisions.md`, `src/dkify/share/memory/lessons.md`, `src/dkify/share/templates/stage-status.md`, `tests/unit/test_memory_ids.py`, `tests/acceptance/test_hooks.py`

## Phase 3 — Docs and proof

- [ ] T003 [kind:docs] [model:fast] [fallback:mid] Record the change: `CHANGELOG.md` `## Unreleased` one bullet (the skills tell an agent to give a new decision or lesson id the format the file's existing headings use, with `D-YYYYMMDD-<slug>` only for a file with no ids or date ids, so a project's own gate no longer refuses them, #878; `hook prompt` no longer imports the nudge module for a prompt that is not `/dk-build`, refs #826); `capabilities.toml` a `[memory-id-format]` row and a `[prompt-hook-light]` row (status green, stage L13) with T001's test ids — `CHANGELOG.md`, `capabilities.toml`
- [ ] T004 [needs:T002,T003] [kind:test] [model:mid] [fallback:premium] [intent:verify] Local proof: the row's own verify is the full gate; `test_core_line_budget` and the measured delta; the two red-first tests fail on an extract of aac4d8c5 and pass on this head; `uv run --frozen pytest tests/unit/test_skill_lint.py -q` and the `dk-build.md` byte count; a before/after of `python -X importtime` or `hook prompt` timing on an ordinary prompt — `.dk/specs/844-small-fixes-ids-prompt/research/local-proof.md`
